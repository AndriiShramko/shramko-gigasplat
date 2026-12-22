"""GPU backend for t_bed.render (lane GPU-render, docs/wip/gpu-render.md): gsplat `rasterization` on CUDA.

Drop-in: render(sc, cam, strips=None, rcap=None) -> (rgb H x W x 3 float64 in [0, 1], depth H x W float32 with NaN),
the same scene (t_bed.load_scene: pos, cov6, f_dc, op) and the same camera (rub c2w, fx fy cx cy, width height).
The splat model is the numpy renderer's: 3D covariance as given, 2D blur +0.3 px^2 (gsplat eps2d), alpha clamp 0.99,
skip below 1/255, front-to-back by camera z, black background, near plane 0.3 m. Colour is SH0 (clip(0.5 + C0 f_dc))
unless the scene carries `sh` (N x 16 x 3, load_sh), then gsplat evaluates the full SH per view.
Depth is gsplat's expected depth (alpha-weighted mean camera z), NaN where the accumulated alpha is below 0.5;
the numpy renderer gives the median depth (z where transmittance crosses 0.5), which has the same NaN pixels.
Differences to numpy: no rcap (numpy cuts a splat's footprint at 48 px at 1280 width; gsplat draws it whole), and
`strips` / `rcap` are accepted and ignored.
Needs the venv C:\\dev\\gigasplat-wt\\.venv-gpu (Python 3.10, torch 2.4.1+cu124, gsplat 1.5.3+pt24cu124).
"""
from __future__ import annotations

import subprocess

import numpy as np

C0 = 0.28209479177387814
_DEV = {}          # id(scene) -> tensors on the GPU (the scene is uploaded once and reused for every view)


def gpu_temp():
    """GPU temperature (deg C) and SM clock (MHz) from nvidia-smi; (None, None) if it is missing."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,clocks.sm", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.split(",")
        return int(out[0]), int(out[1])
    except Exception:  # noqa: BLE001
        return None, None


def _read_ply(path):
    with open(path, "rb") as f:
        head = b""
        while not head.endswith(b"end_header\n"):
            line = f.readline()
            if not line:
                raise ValueError(f"{path}: no end_header")
            head += line
    lines = head.decode("ascii").splitlines()
    n = next(int(s.split()[2]) for s in lines if s.startswith("element vertex"))
    types = {"float": "<f4", "double": "<f8", "uchar": "u1", "int": "<i4", "uint": "<u4"}
    dt = np.dtype([(s.split()[2], types[s.split()[1]]) for s in lines if s.startswith("property")])
    return np.memmap(path, dt, "r", offset=len(head), shape=(n,))


def load_sh(path, crop=None, min_op=0.05, chunk=1_000_000, n=None):
    """N x K x 3 SH coefficients (float32, f_dc first) of the PLY rows that t_bed.load_ply_scene keeps (same crop,
    same opacity cut, same order), so it lines up with the cached scene; None if the PLY has no f_rest."""
    v = _read_ply(path)
    rest = sorted((n for n in v.dtype.names if n.startswith("f_rest_")), key=lambda n: int(n[7:]))
    if not rest:
        return None
    k = len(rest) // 3
    out, at = None, 0
    for a in range(0, len(v), chunk):
        r = np.array(v[a:a + chunk])
        if crop is not None:
            lo, hi = crop
            r = r[(r["x"] >= lo[0]) & (r["x"] <= hi[0]) & (r["y"] >= lo[1]) & (r["y"] <= hi[1]) &
                  (r["z"] >= lo[2]) & (r["z"] <= hi[2])]
        r = r[1 / (1 + np.exp(-r["opacity"].astype(np.float64))) >= min_op]
        if out is None:     # filled in place: the scan's SH is 1.3 GB at 7.5 M splats, no second copy
            out = np.empty((n or len(v), k + 1, 3), np.float32)
        out[at:at + len(r), 0] = np.c_[r["f_dc_0"], r["f_dc_1"], r["f_dc_2"]]
        out[at:at + len(r), 1:] = np.stack([r[n_] for n_ in rest], 1).reshape(len(r), 3, k).transpose(0, 2, 1)
        at += len(r)
    return out[:at]


def _upload(sc):
    import torch
    key = id(sc)
    if key in _DEV and _DEV[key]["n"] == len(sc.op):
        return _DEV[key]
    _DEV.clear()
    torch.cuda.empty_cache()
    dev = torch.device("cuda")
    c = torch.from_numpy(np.ascontiguousarray(sc.cov6, np.float32)).to(dev)    # xx xy xz yy yz zz
    d = dict(n=len(sc.op),
             means=torch.from_numpy(np.ascontiguousarray(sc.pos, np.float32)).to(dev),
             covars=c[:, [0, 1, 2, 1, 3, 4, 2, 4, 5]].reshape(-1, 3, 3).contiguous(),     # gsplat 1.5.3: N x 3 x 3
             opac=torch.from_numpy(np.ascontiguousarray(sc.op, np.float32)).to(dev))
    sh = getattr(sc, "sh", None)
    if sh is not None:
        if not torch.is_tensor(sh):    # to the card once; the host copy (1.4 GB of commit) is dropped, and copies of
            sh = sc.sh = torch.from_numpy(np.ascontiguousarray(sh, np.float32)).to(dev)   # the scene share the tensor
        d["colors"] = sh
        d["sh_degree"] = int(round(np.sqrt(sh.shape[1]))) - 1
    else:
        d["colors"] = torch.from_numpy(np.clip(0.5 + C0 * np.asarray(sc.f_dc, np.float32), 0, 1)).to(dev)
        d["sh_degree"] = None
    _DEV[key] = d
    return d


def render(sc, cam, strips=None, rcap=None):  # noqa: ARG001  (strips, rcap: numpy-only knobs)
    return _rows(_upload(sc), cam, 0, int(cam.height))


def _rows(d, cam, r0, r1):
    """Rows r0..r1 of the view. Out of memory (on the card, or the process commit under memguard: CUDA memory counts
    under WDDM) splits the rows in two at a 16 px tile boundary and retries: the tile grid stays aligned, so the halves
    are the same pixels as one pass."""
    import torch
    try:
        return _raster(d, cam, r0, r1)
    except RuntimeError as e:      # torch.cuda.OutOfMemoryError is one; gsplat's call_cuda raises a plain RuntimeError
        if "out of memory" not in str(e) or r1 - r0 <= 32:
            raise
    torch.cuda.empty_cache()       # after the except block: the traceback no longer holds the failed pass's tensors
    m = r0 + ((r1 - r0) // 2 + 15) // 16 * 16
    print(f"gpu_render: out of memory at rows {r0}..{r1}, split at {m}", flush=True)
    a, b = _rows(d, cam, r0, m), _rows(d, cam, m, r1)
    return np.concatenate([a[0], b[0]]), np.concatenate([a[1], b[1]])


def _raster(d, cam, r0, r1):
    import torch
    from gsplat import rasterization
    c2w = np.asarray(cam.c2w, np.float64) @ np.diag([1.0, -1.0, -1.0, 1.0])     # rub -> OpenCV camera axes
    view = torch.from_numpy(np.linalg.inv(c2w).astype(np.float32))[None].cuda()
    K = torch.tensor([[cam.fx, 0.0, cam.cx], [0.0, cam.fy, cam.cy - r0], [0.0, 0.0, 1.0]],
                     dtype=torch.float32)[None].cuda()
    with torch.no_grad():
        out, alpha, _meta = rasterization(
            d["means"], None, None, d["opac"], d["colors"], view, K, int(cam.width), int(r1 - r0),
            near_plane=0.3, far_plane=1e10, eps2d=0.3, sh_degree=d["sh_degree"], packed=True,
            render_mode="RGB+ED", rasterize_mode="classic", covars=d["covars"])
    out, alpha = out[0].float().cpu().numpy(), alpha[0, ..., 0].float().cpu().numpy()
    del _meta
    torch.cuda.empty_cache()       # the cached blocks count as process commit under WDDM; memguard would see them
    img = np.clip(out[..., :3], 0, 1).astype(np.float64)
    dep = np.where(alpha >= 0.5, out[..., 3], np.nan).astype(np.float32)
    return img, dep
