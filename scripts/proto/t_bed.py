"""Lane T (docs/wip/test-bed.md): a controlled test location with ground truth from a real 3DGS scan.

  inv                          candidates: splat counts, up axis, floor, extents, a top view and four eye renders each
  grid  --tag T                detect_up / frame_fix / check_up gate and the occupancy grid (tree_plan.build_grid)
  zone  --tag T --trunk X,Y    viewer zone (viewer_cover.viewer_zone, M1) from a trunk point (grid frame, metres)
  photo --tag T --at X,Y --yaw D [--pitch D]   the source photo: 1280 x 720, 72 deg hfov, eye level; cameras.json
  gt    --tag T                held-out viewer points over the zone; ground-truth renders 1280 x 720 at 80 deg with
                               depth and the mask of the pixels seen in the source photo (resumable)
  repick --tag T               replace GT views covering < 0.3 of the frame (nearest zone point, a yaw covering >= 0.6)
  sheet --tag T [--picks i,j,k,l]  pictures for Status: top view with the photo and the GT points, 4 sample GT views,
                               a contact sheet of every GT view (show/gt_all.png)
Renderer: the GPU (gsplat, scripts/proto/gpu_render.py, full SH from the PLY) is the default and needs the venv
C:/dev/gigasplat-wt/.venv-gpu; `--numpy` selects the old numpy EWA renderer (SH0, square artefacts from its rcap cut;
system Python); `--sh dc` gives SH0 on the GPU. Full SH on the GPU needs ~5.7 GB commit (CUDA memory counts under
WDDM), so its heavy stages run under
  python -m gigasplat.memguard --limit-gb 7.5 --min-free-gb 2 -- C:/dev/gigasplat-wt/.venv-gpu/Scripts/python.exe
      -X utf8 scripts/proto/t_bed.py ...
and numpy runs under --limit-gb 3. `sheet` renders nothing and runs on the system Python.
Frames: raw PLY (x, y, z) = Atlas world (rub cameras: look -Z, +Y up); grid frame = frame_fix @ M_CUR @ raw (+Z up),
the chain of s17_calib / q_study. Scans are read in place (read-only); everything written goes under work/t_bed.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts" / "proto"))
from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan import viewer_cover as vc  # noqa: E402

DL = Path(r"C:\Users\andri\Downloads")
CANDS = {   # trained PortalCam (XGRIDS LCC) exports; the !scans folders hold only raw .xbin captures
    "n46a": DL / "New folder (46)" / "PLY" / "PLY" / "point_cloud" / "iteration_100" / "point_cloud.ply",
    "n46b": DL / "New folder (46)" / "PLY (1)" / "PLY" / "point_cloud" / "iteration_100" / "point_cloud.ply",
    "kitchen2": DL / "TUTOR" / "LCC_PLY_USDZ" / "PLY" / "point_cloud" / "iteration_100" / "point_cloud_2.ply",
}
_KIT = DL / "TUTOR" / "LCC_PLY_USDZ" / "PLY" / "point_cloud" / "iteration_100"
CANDS.update({"kitchen2_l0": _KIT / "point_cloud.ply", "kitchen2_l1": _KIT / "point_cloud_1.ply"})
# raw-frame box kept of a scan (the LCC bounding box is 155 x 111 x 23 m of sparse surroundings; the splats' p0.5 ..
# p99.5 box is x -7.1 .. 7.7, y -20.8 .. 11.5, z -0.5 .. 7.6): the scan plus >= 5 m margins
CROP = {"kitchen2_l0": ((-15.0, -30.0, -4.0), (16.0, 20.0, 13.0)), "kitchen2_l1": ((-15.0, -30.0, -4.0), (16.0, 20.0, 13.0))}
OUT = Path(os.environ.get("T_BED_WORK") or REPO / "work" / "t_bed")   # T_BED_WORK: another worktree's data
GPU = None                 # the gpu_render module under --gpu (render() is then gpu_render.render)
SH_PLY = False             # --sh ply: full SH from the PLY on the GPU (default SH0, as the numpy renderer)
SHOW = OUT / "show"
M_CUR = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])     # raw PLY -> S15 current: (x, y, z) -> (x, z, -y)
MIN_OP = 0.05
W, H = 1280, 720
PHOTO_HFOV, GT_HFOV = 72.0, 80.0
EYE = float(vc.EYE_M)
UP_H, DOWN_H = EYE + 1.0, 0.9          # GT tiers above the zone ground
N_EYE, N_UP, N_DOWN = 44, 4, 4
SEEN_TOL = (0.05, 0.03)                # seen in the photo: |depth diff| <= a + b * depth (m)
TYPES = {"float": "<f4", "float32": "<f4", "double": "<f8", "float64": "<f8", "uchar": "u1", "uint8": "u1",
         "int": "<i4", "int32": "<i4", "uint": "<u4", "uint32": "<u4"}


def jdump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), indent=1,
              default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o))


def read_ply(path):
    with open(path, "rb") as f:
        head = b""
        while not head.endswith(b"end_header\n"):
            line = f.readline()
            if not line:
                raise ValueError(f"{path}: no end_header")
            head += line
    lines = head.decode("ascii").splitlines()
    if not any("binary_little_endian" in s for s in lines):
        raise ValueError(f"{path}: not binary little endian")
    n = next(int(s.split()[2]) for s in lines if s.startswith("element vertex"))
    dt = np.dtype([(s.split()[2], TYPES[s.split()[1]]) for s in lines if s.startswith("property")])
    return np.memmap(path, dt, "r", offset=len(head), shape=(n,))


def quat_R(q):
    w, x, y, z = (q[:, i].astype(np.float64) for i in range(4))
    n = np.sqrt(w * w + x * x + y * y + z * z) + 1e-12
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], 1)


def c6_of(C):
    return np.stack([C[:, 0, 0], C[:, 0, 1], C[:, 0, 2], C[:, 1, 1], C[:, 1, 2], C[:, 2, 2]], 1)


def scene_from_rows(r, min_op=MIN_OP, cov_scale=1.0):
    """Renderer scene (raw frame) of structured PLY rows with opacity >= min_op; cov_scale multiplies the linear
    size of every splat (the blurred copy of the self-test)."""
    op = 1 / (1 + np.exp(-np.asarray(r["opacity"], np.float64)))
    k = op >= min_op
    r = r[k]
    R = quat_R(np.c_[r["rot_0"], r["rot_1"], r["rot_2"], r["rot_3"]])
    sc = np.exp(np.c_[r["scale_0"], r["scale_1"], r["scale_2"]].astype(np.float64)) * cov_scale
    M = R * sc[:, None, :]
    return dict(pos=np.c_[r["x"], r["y"], r["z"]].astype(np.float64), smax=sc.max(1).astype(np.float32),
                f_dc=np.c_[r["f_dc_0"], r["f_dc_1"], r["f_dc_2"]].astype(np.float32), op=op[k].astype(np.float32),
                cov6=c6_of(M @ np.transpose(M, (0, 2, 1))).astype(np.float32))


def load_ply_scene(path, min_op=MIN_OP, cov_scale=1.0, chunk=1_000_000, crop=None):
    v = read_ply(path)
    parts = []
    for a in range(0, len(v), chunk):
        r = np.array(v[a:a + chunk])
        if crop is not None:
            lo, hi = crop
            r = r[(r["x"] >= lo[0]) & (r["x"] <= hi[0]) & (r["y"] >= lo[1]) & (r["y"] <= hi[1]) &
                  (r["z"] >= lo[2]) & (r["z"] <= hi[2])]
        parts.append(scene_from_rows(r, min_op, cov_scale))
    d = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    return SimpleNamespace(pos=d["pos"], _s=d["smax"], f_dc=d["f_dc"], op=d["op"], cov6=d["cov6"], n_all=len(v))


def load_scene(tag, ply=None, sh=True):
    ply = Path(ply or CANDS[tag])
    cache = OUT / f"scene_{tag}.npz"
    if cache.exists() and cache.stat().st_mtime > ply.stat().st_mtime:
        z = np.load(cache)
        s = SimpleNamespace(pos=z["pos"], _s=z["smax"], f_dc=z["f_dc"], op=z["op"], cov6=z["cov6"],
                            n_all=int(z["n_all"]))
    else:
        s = load_ply_scene(ply, crop=CROP.get(tag))
        OUT.mkdir(parents=True, exist_ok=True)
        np.savez(cache, pos=s.pos, smax=s._s, f_dc=s.f_dc, op=s.op, cov6=s.cov6, n_all=s.n_all)
    if GPU is not None and SH_PLY and sh:     # sh=False: nothing is rendered (sheet), skip the 1.4 GB of SH
        s.sh = GPU.load_sh(ply, CROP.get(tag), MIN_OP, n=len(s.op))
        assert s.sh is None or len(s.sh) == len(s.op), "SH rows do not line up with the cached scene"
    return s


def rot_cov6(c6, A, chunk=500_000):
    out = np.empty_like(c6)
    for s in range(0, len(c6), chunk):
        c = c6[s:s + chunk].astype(np.float64)
        C = np.stack([c[:, [0, 1, 2]], c[:, [1, 3, 4]], c[:, [2, 4, 5]]], 1)
        out[s:s + chunk] = c6_of(A @ C @ A.T)
    return out


def frame_of(sc, max_pts=3_000_000, seed=0, up=None):
    """detect_up on the S15 current frame (or a given up, current frame), frame_fix, the check_up gate in the
    corrected frame and the ground level."""
    idx = np.flatnonzero(sc.op >= 0.3)
    if len(idx) > max_pts:
        idx = np.sort(np.random.default_rng(seed).choice(idx, max_pts, replace=False))
    cur = (sc.pos[idx] @ M_CUR.T).astype(np.float32)
    det = tp.detect_up(cur)
    if up is not None:
        det = dict(det, detected_up=det["up"], up=list(up))
    fix = tp.frame_fix_from_up(det["up"])
    A = fix[:3, :3] @ M_CUR
    before = tp.check_up(cur, up=[0.0, 0.0, 1.0])
    chk = tp.check_up((sc.pos[idx] @ A.T).astype(np.float32), up=[0.0, 0.0, 1.0])
    ground = chk["ground_level"] if chk["ok"] else float(fix[:3, :3] @ np.asarray(det["ground_level_point"]) @ [0, 0, 1])
    return SimpleNamespace(A=A, fix=fix, det=det, before=before, chk=chk, ground=float(ground))


def mat_quat_xyzw(R):
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [(R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, 0.25 * s]
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(1.0 + R[i, i] - R[j, j] - R[k, k]) * 2
        q = [0.0] * 4
        q[i] = 0.25 * s
        q[j] = (R[j, i] + R[i, j]) / s
        q[k] = (R[k, i] + R[i, k]) / s
        q[3] = (R[k, j] - R[j, k]) / s
    q = np.asarray(q)
    return (q / np.linalg.norm(q)).tolist()


def cam_at(p_grid, yaw, pitch, hfov, A, w=W, h=H):
    """rub camera at a grid-frame point looking at (yaw from +X towards +Y, pitch up), c2w in the raw (Atlas) frame."""
    y, p = math.radians(yaw), math.radians(pitch)
    f = np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])
    r = np.cross(f, [0.0, 0.0, 1.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    c2w = np.eye(4)
    c2w[:3, :3] = A.T @ np.c_[r, u, -f]
    c2w[:3, 3] = A.T @ np.asarray(p_grid, np.float64)
    fx = (w / 2) / math.tan(math.radians(hfov) / 2)
    return SimpleNamespace(width=w, height=h, fx=fx, fy=fx, cx=w / 2, cy=h / 2, c2w=c2w, hfov=hfov,
                           p_grid=np.asarray(p_grid, np.float64), yaw=yaw, pitch=pitch)


def atlas_frame(cam, image_file=None):
    return {"camera": {"extrinsics": {"coordinateSystem": "rub", "position": cam.c2w[:3, 3].tolist(),
                                      "quaternion": mat_quat_xyzw(cam.c2w[:3, :3])},
                       "intrinsics": {"cx": cam.cx, "cy": cam.cy, "fx": cam.fx, "fy": cam.fy, "height": cam.height,
                                      "width": cam.width}},
            "image_file": image_file, "hfov": cam.hfov}


def cam_from_atlas(fr):
    e, it = fr["camera"]["extrinsics"], fr["camera"]["intrinsics"]
    x, y, z, w = e["quaternion"]
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    c2w = np.eye(4)
    c2w[:3, :3], c2w[:3, 3] = R, e["position"]
    return SimpleNamespace(width=it["width"], height=it["height"], fx=it["fx"], fy=it["fy"], cx=it["cx"],
                           cy=it["cy"], c2w=c2w, hfov=fr.get("hfov"))


def alpha_render(scene, cam, rcap=None, near=0.3):
    """growth_tree.alpha_render copied verbatim (the lane Q renderer; growth_tree itself needs OpenEXR, which the
    system Python lacks): numpy EWA splatting with front-to-back alpha, SH0; rgb H x W x 3 in [0, 1] and the median
    depth (camera z where transmittance falls below 0.5; NaN where it never does). rcap default as growth_tree
    (16 px at its 480 px width, scaled with the width)."""
    w, h, f = cam.width, cam.height, cam.fx
    rcap = rcap or max(3, int(16 * w / 480))
    Rc, t = cam.c2w[:3, :3], cam.c2w[:3, 3]
    pc = (scene.pos - t) @ Rc
    z = -pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = cam.cx + f * pc[:, 0] / z
        v = cam.cy - f * pc[:, 1] / z
        rr = np.minimum(3.0 * scene._s * f / z, rcap) + 1
    ok = (z > near) & (u + rr >= 0) & (u - rr < w) & (v + rr >= 0) & (v - rr < h)
    idx = np.nonzero(ok)[0]
    x, y, z, u, v = pc[idx, 0], pc[idx, 1], z[idx], u[idx], v[idx]
    ja = np.stack([f / z, np.zeros_like(z), f * x / z ** 2], 1) @ Rc.T      # d(u)/d(world)
    jb = np.stack([np.zeros_like(z), -f / z, -f * y / z ** 2], 1) @ Rc.T    # d(v)/d(world)
    c = scene.cov6[idx].astype(np.float64)

    def quad(p, q):
        return (p[:, 0] * q[:, 0] * c[:, 0] + p[:, 1] * q[:, 1] * c[:, 3] + p[:, 2] * q[:, 2] * c[:, 5] +
                (p[:, 0] * q[:, 1] + p[:, 1] * q[:, 0]) * c[:, 1] + (p[:, 0] * q[:, 2] + p[:, 2] * q[:, 0]) * c[:, 2] +
                (p[:, 1] * q[:, 2] + p[:, 2] * q[:, 1]) * c[:, 4])

    a, b, cc = quad(ja, ja) + 0.3, quad(ja, jb), quad(jb, jb) + 0.3
    det = a * cc - b * b
    ia, ib, ic = cc / det, -b / det, a / det
    lmax = 0.5 * (a + cc) + np.sqrt(np.maximum(0.25 * (a - cc) ** 2 + b * b, 0))
    r = np.minimum(np.ceil(3.0 * np.sqrt(lmax)), rcap)
    o = np.argsort(r)
    r, u, v, z, ia, ib, ic = r[o], u[o], v[o], z[o], ia[o], ib[o], ic[o]
    op, col = scene.op[idx][o].astype(np.float64), np.clip(0.5 + 0.28209479 * scene.f_dc[idx][o], 0, 1)
    pi0, pj0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    R_ = int(r.max()) if len(r) else 0
    pix, zs, al, who = [], [], [], []
    for dj in range(-R_, R_ + 1):
        for di in range(-R_, R_ + 1):
            s0 = np.searchsorted(r, max(abs(di), abs(dj)))
            if s0 >= len(r):
                continue
            pi, pj = pi0[s0:] + di, pj0[s0:] + dj
            dx, dy = pi + 0.5 - u[s0:], pj + 0.5 - v[s0:]
            al_ = op[s0:] * np.exp(-0.5 * (ia[s0:] * dx * dx + 2 * ib[s0:] * dx * dy + ic[s0:] * dy * dy))
            m = (al_ >= 1 / 255) & (pi >= 0) & (pi < w) & (pj >= 0) & (pj < h)
            pix.append((pj[m] * w + pi[m]).astype(np.int32)); zs.append(z[s0:][m].astype(np.float32))
            al.append(np.minimum(al_[m], 0.99).astype(np.float32)); who.append((np.nonzero(m)[0] + s0).astype(np.int32))
    img = np.zeros((h * w, 3))
    dep = np.full(h * w, np.nan, np.float32)
    if pix:
        pix, zs, al, who = (np.concatenate(p) for p in (pix, zs, al, who))
        o = np.lexsort((zs, pix))
        pix, zs, al, who = pix[o], zs[o], al[o], who[o]
        del o
        lg = np.log1p(-al.astype(np.float64))
        before = np.cumsum(lg)
        before -= lg
        start = np.r_[True, pix[1:] != pix[:-1]]
        before -= before[start][np.cumsum(start) - 1]     # log transmittance in front of each entry
        wgt = np.exp(before) * al
        for ch in range(3):
            img[:, ch] = np.bincount(pix, weights=wgt * col[who, ch], minlength=h * w)
        cross = (before > math.log(0.5)) & (before + lg <= math.log(0.5))
        dep[pix[cross]] = zs[cross]
    return img.reshape(h, w, 3), dep.reshape(h, w)


def render(sc, cam, strips=None, rcap=None):
    """alpha_render in horizontal strips (same pixels, bounded fragment memory: a 15 M splat scan at 1280 x 720 has
    ~50 M fragments). rcap stays that of the full width."""
    rcap = rcap or max(3, int(16 * cam.width / 480))
    Rc, t, f = cam.c2w[:3, :3], cam.c2w[:3, 3], cam.fx
    keep, frags = [], 0.0
    for s in range(0, len(sc.op), 2_000_000):     # cull once to the full frustum, estimate the fragment count
        pc = (sc.pos[s:s + 2_000_000] - t) @ Rc
        z = -pc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = cam.cx + f * pc[:, 0] / z
            v = cam.cy - f * pc[:, 1] / z
            rr = np.minimum(3.0 * sc._s[s:s + 2_000_000] * f / z, rcap) + 1
        ok = (z > 0.3) & (u + rr >= 0) & (u - rr < cam.width) & (v + rr >= 0) & (v - rr < cam.height)
        keep.append(np.flatnonzero(ok) + s)
        frags += float(((2 * rr[ok] + 1) ** 2).sum()) * 0.4
    idx = np.concatenate(keep)
    sub = SimpleNamespace(pos=sc.pos[idx], _s=sc._s[idx], f_dc=sc.f_dc[idx], op=sc.op[idx], cov6=sc.cov6[idx])
    del keep
    strips = strips or max(1, int(math.ceil(frags / 2.5e6)))   # the estimate runs up to ~4x low in near views
    if strips == 1:
        return alpha_render(sub, cam, rcap=rcap)
    out = []
    todo = [(int(a), int(b)) for a, b in zip(*(lambda r: (r[:-1], r[1:]))(
        np.linspace(0, cam.height, strips + 1).round().astype(int)))]
    while todo:                       # a strip that runs out of memory is split in two and retried
        a, b = todo.pop(0)
        try:
            out.append(alpha_render(sub, SimpleNamespace(**dict(vars(cam), height=b - a, cy=cam.cy - a)), rcap=rcap))
        except MemoryError:
            if b - a < 2:
                raise
            m = (a + b) // 2
            todo[:0] = [(a, m), (m, b)]
    return np.concatenate([o[0] for o in out], 0), np.concatenate([o[1] for o in out], 0)


def to_u8(img):
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


def save_png(img, path):
    from PIL import Image
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(to_u8(img) if img.dtype != np.uint8 else img).save(path)


def label(im, text, xy=(6, 4)):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    d.rectangle([xy[0] - 3, xy[1] - 2, xy[0] + 7 * len(text) + 4, xy[1] + 13], fill=(0, 0, 0))
    d.text(xy, text, fill=(255, 255, 0))
    return im


def top_view(sc, A, ground, lo=None, hi=None, px=700, band=(0.1, 2.2)):
    """Plan view (grid frame, +X right, +Y up) of the splats between band[0] and band[1] above the ground; the
    opacity-weighted colour per pixel. -> (PIL image, xy -> pixel function)."""
    from PIL import Image
    G = sc.pos @ A.T
    rel = G[:, 2] - ground
    m = (rel > band[0]) & (rel < band[1]) & (sc.op >= 0.2)
    if lo is None:
        lo, hi = np.percentile(G[m, :2], 1, axis=0) - 1.0, np.percentile(G[m, :2], 99, axis=0) + 1.0
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    res = float((hi - lo).max()) / px
    nx, ny = int(math.ceil((hi[0] - lo[0]) / res)), int(math.ceil((hi[1] - lo[1]) / res))
    ij = np.floor((G[m, :2] - lo) / res).astype(np.int64)
    ok = (ij[:, 0] >= 0) & (ij[:, 0] < nx) & (ij[:, 1] >= 0) & (ij[:, 1] < ny)
    flat = (ny - 1 - ij[ok, 1]) * nx + ij[ok, 0]
    wgt = sc.op[m][ok].astype(np.float64)
    col = np.clip(0.5 + 0.28209479 * sc.f_dc[m][ok], 0, 1)
    acc = np.bincount(flat, weights=wgt, minlength=nx * ny)
    img = np.stack([np.bincount(flat, weights=wgt * col[:, c], minlength=nx * ny) for c in range(3)], 1)
    img = img / np.maximum(acc, 1e-9)[:, None] * np.minimum(acc / 2.0, 1)[:, None]
    im = Image.fromarray(to_u8(img.reshape(ny, nx, 3)))

    def to_px(xy):
        xy = np.atleast_2d(xy)
        return np.c_[(xy[:, 0] - lo[0]) / res, ny - 1 - (xy[:, 1] - lo[1]) / res]
    return im, to_px, (lo, hi, res)


def draw_cam(d, to_px, p, yaw, hfov, colour, L=2.5):
    c = to_px(p[:2])[0]
    for a in (yaw - hfov / 2, yaw + hfov / 2):
        e = to_px(np.asarray(p[:2]) + L * np.array([math.cos(math.radians(a)), math.sin(math.radians(a))]))[0]
        d.line([tuple(c), tuple(e)], fill=colour, width=2)
    d.ellipse([c[0] - 4, c[1] - 4, c[0] + 4, c[1] + 4], outline=colour, width=2)


# ------------------------------------------------------------------------------------------------ inventory
def cmd_inv(a):
    from PIL import Image, ImageDraw
    rows = json.load(open(OUT / "inventory.json", encoding="utf-8")) if (OUT / "inventory.json").exists() else {}
    for tag in (a.tags.split(",") if a.tags else CANDS):
        if tag in rows:
            continue
        t0 = time.perf_counter()
        sc = load_scene(tag)
        fr = frame_of(sc)
        G = sc.pos @ fr.A.T
        rel = G[:, 2] - fr.ground
        solid = sc.op >= 0.3
        band = solid & (rel > -0.3) & (rel < 2.5)
        floor = solid & (np.abs(rel) < 0.15)
        cells, cnt = np.unique(np.floor(G[floor, :2] / 0.5).astype(np.int64), axis=0, return_counts=True)
        eye = np.median(G[floor, :2], axis=0)
        row = {"ply": str(CANDS[tag]), "splats": sc.n_all, "drawn_op005": int(len(sc.op)), "solid_op03": int(solid.sum()),
               "up": fr.det["up"], "gate_before": fr.before["ok"], "gate_after": fr.chk["ok"],
               "problems_after": fr.chk["problems"], "ground": round(fr.ground, 3),
               "xy_p2_p98_m": np.round(np.percentile(G[band, :2], [2, 98], axis=0), 2).tolist(),
               "extent_xy_m": np.round(np.ptp(np.percentile(G[band, :2], [2, 98], axis=0), axis=0), 1).tolist(),
               "height_p98_m": round(float(np.percentile(rel[solid], 98)), 2),
               "floor_m2": float((cnt >= 3).sum() * 0.25),
               "scale_med_mm": round(float(np.median(sc._s[solid])) * 1000, 1), "eye_xy": np.round(eye, 2).tolist()}
        tv, to_px, _ = top_view(sc, fr.A, fr.ground)
        d = ImageDraw.Draw(tv)
        c = to_px(eye)[0]
        d.ellipse([c[0] - 6, c[1] - 6, c[0] + 6, c[1] + 6], outline=(255, 0, 0), width=3)
        tiles, rs = [], []
        for yaw in (0, 90, 180, 270):
            cam = cam_at([eye[0], eye[1], fr.ground + EYE], yaw, 0.0, 90.0, fr.A, 480, 270)
            t1 = time.perf_counter()
            img, dep = render(sc, cam)
            rs.append(time.perf_counter() - t1)
            tiles.append(label(Image.fromarray(to_u8(img)), f"yaw {yaw}"))
        grid4 = Image.new("RGB", (960, 540))
        for k, t in enumerate(tiles):
            grid4.paste(t, ((k % 2) * 480, (k // 2) * 270))
        tv = tv.resize((int(tv.width * 540 / tv.height), 540))
        panel = Image.new("RGB", (tv.width + 960, 540))
        panel.paste(tv, (0, 0))
        panel.paste(grid4, (tv.width, 0))
        label(panel, f"{tag}: {sc.n_all} splats, extent {row['extent_xy_m']} m, floor {row['floor_m2']} m2, "
                     f"gate {fr.chk['ok']}", (6, 520))
        SHOW.mkdir(parents=True, exist_ok=True)
        panel.save(SHOW / f"inv_{tag}.png")
        row["render_480_s"] = round(float(np.mean(rs)), 1)
        row["s"] = round(time.perf_counter() - t0, 1)
        rows[tag] = row
        jdump(rows, OUT / "inventory.json")
        print(tag, json.dumps(row, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)), flush=True)


def cmd_look(a):
    """Top view (band over --ground) and four horizontal renders at --at X,Y (grid frame), eye height over --ground."""
    from PIL import Image, ImageDraw
    sc = load_scene(a.tag)
    fr = frame_of(sc)
    g = a.ground if a.ground is not None else fr.ground
    x, y = (float(s) for s in a.at.split(","))
    tv, to_px, _ = top_view(sc, fr.A, g)
    d = ImageDraw.Draw(tv)
    c = to_px([x, y])[0]
    d.ellipse([c[0] - 6, c[1] - 6, c[0] + 6, c[1] + 6], outline=(255, 0, 0), width=3)
    w, h = a.w, a.w * 9 // 16
    tiles, rs = [], []
    for yaw in (0, 90, 180, 270):
        cam = cam_at([x, y, g + EYE], yaw, 0.0, 90.0, fr.A, w, h)
        t1 = time.perf_counter()
        img, _d = render(sc, cam, rcap=a.rcap)
        rs.append(round(time.perf_counter() - t1, 1))
        tiles.append(label(Image.fromarray(to_u8(img)), f"yaw {yaw}"))
    grid4 = Image.new("RGB", (2 * w, 2 * h))
    for k, t in enumerate(tiles):
        grid4.paste(t, ((k % 2) * w, (k // 2) * h))
    tv = tv.resize((int(tv.width * 2 * h / tv.height), 2 * h))
    panel = Image.new("RGB", (tv.width + 2 * w, 2 * h))
    panel.paste(tv, (0, 0))
    panel.paste(grid4, (tv.width, 0))
    label(panel, f"{a.tag}: {sc.n_all} splats ({len(sc.op)} drawn), at {x},{y}, ground {g}", (6, 2 * h - 18))
    SHOW.mkdir(parents=True, exist_ok=True)
    panel.save(SHOW / f"look_{a.tag}_{a.name}.png")
    print(json.dumps({"tag": a.tag, "splats": sc.n_all, "drawn": int(len(sc.op)), "up": fr.det["up"],
                      "gate_after": fr.chk["ok"], "det_ground": fr.ground, "render_s": rs}))


# ------------------------------------------------------------------------------------------------ grid and zone
def up_file(tag):
    return OUT / f"up_{tag}.json"


def load_up(tag):
    u = json.load(open(up_file(tag), encoding="utf-8"))
    return np.asarray(u["A"], np.float64), float(u["ground"]), u


def cmd_grid(a):
    t0 = time.perf_counter()
    ply = Path(a.ply or CANDS[a.tag])
    sc = load_scene(a.tag, ply)
    fd = frame_of(sc)
    print("detected up", np.round(fd.det["up"], 4).tolist(), "tilt from raw +Z (deg)",
          round(math.degrees(math.acos(min(1.0, abs(fd.det["up"][1])))), 2), "| gate", fd.chk["ok"], fd.chk["problems"],
          "ground", round(fd.ground, 3), flush=True)
    # --up rawz: the scanner's gravity axis (PortalCam LiDAR + IMU: raw +Z), which is current +Y
    fr = frame_of(sc, up=[0.0, 1.0, 0.0]) if a.up == "rawz" else fd
    fr.det["gate_with_detected_up"] = {"ok": fd.chk["ok"], "problems": fd.chk["problems"], "ground": fd.ground}
    gate_ground = fr.ground
    if a.ground is not None:     # the gate's plane is not the main floor (multi-level scan): the floor given
        fr.ground = float(a.ground)
        G = sc.pos[sc.op >= 0.3] @ fr.A.T
        fr.chk["share_above_given_ground"] = round(float((G[:, 2] > fr.ground - 0.15).mean()), 4)
    jdump({"ply": str(ply), "A": fr.A, "frame_fix": fr.fix, "detect": fr.det, "gate_before": fr.before,
           "gate_after": fr.chk, "gate_ground": gate_ground, "ground": fr.ground,
           "ground_source": "--ground (main floor)" if a.ground is not None else "check_up / detect_up"}, up_file(a.tag))
    print("detect up", fr.det["up"], "| gate before", fr.before["ok"], fr.before["problems"], "| after", fr.chk["ok"],
          fr.chk["problems"], "| ground", round(fr.ground, 3), flush=True)
    h = tp.file_hash(str(ply))
    params = {}
    key = tp.grid_key(h, params)
    keep = sc.op >= tp.GRID_DEFAULTS["min_opacity"]       # build_grid drops the rest anyway; frees ~1 GB
    pos = (sc.pos[keep] @ fr.A.T).astype(np.float32)
    cov = rot_cov6(sc.cov6[keep], fr.A)
    op = sc.op[keep]
    del sc, keep
    g = tp.build_grid(pos, cov, op, params=params, ground_level=fr.ground,
                      meta={"up": fr.det["up"], "frame_fix": fr.fix.tolist(), "A_raw_to_grid": fr.A.tolist(),
                            "ply": str(ply), "ply_sha1": h, "key": key}, log=lambda s: print(s, flush=True))
    tp.save_grid(g, OUT / f"grid_{a.tag}.npz")
    occ = int((g.dist == 0).sum())
    print(json.dumps({"key": key, "shape": list(g.shape), "vox": g.vox, "occupied": occ,
                      "s": round(time.perf_counter() - t0, 1)}), flush=True)


def load_zone(tag):
    z = np.load(OUT / f"zone_{tag}.npz")
    return z["Z"]


def zone_xy(grid, Z):
    ii, jj = np.nonzero(np.isfinite(Z))
    return np.c_[grid.origin[0] + (ii + 0.5) * grid.vox, grid.origin[1] + (jj + 0.5) * grid.vox], Z[ii, jj]


def cmd_zone(a):
    from PIL import Image, ImageDraw
    grid = tp.load_grid(OUT / f"grid_{a.tag}.npz")
    A, ground, _ = load_up(a.tag)
    x, y = (float(s) for s in a.trunk.split(","))
    # the trunk must stand over the floor, not over a table or a plant: lattice points (0.5 m) within 3 m of the
    # given point, nearest first, whose ground lies within -0.6 .. +0.4 m of the floor; the first zone >= 50 m2 wins
    off = np.array([(i, j) for i in np.arange(-3, 3.01, 0.5) for j in np.arange(-3, 3.01, 0.5) if i * i + j * j <= 9])
    off = off[np.argsort(np.hypot(off[:, 0], off[:, 1]), kind="stable")]
    best, tried = None, []
    for dx, dy in off:
        t = np.array([x + dx, y + dy, ground + EYE])
        if grid.occupied(t[None])[0]:
            continue
        zg = float(grid.ground_below(t[None])[0])
        if not (np.isfinite(zg) and ground - 0.6 <= zg <= ground + 0.4):
            continue
        Z, st = vc.viewer_zone(grid, t)
        m2 = float(np.isfinite(Z).sum() * grid.vox ** 2)
        tried.append((round(float(t[0]), 2), round(float(t[1]), 2), round(zg, 2), round(m2, 1)))
        if best is None or m2 > best[0]:
            best = (m2, t, Z, st)
        if m2 >= 50:
            break
    m2, trunk, Z, st = best
    st["trunk_search"] = {"given": [x, y], "tried_x_y_ground_m2": tried}
    np.savez_compressed(OUT / f"zone_{a.tag}.npz", Z=Z)
    xy, zz = zone_xy(grid, Z)
    vps, tier = vc.zone_viewpoints(grid, Z, tiers_up=0)
    st.update({"trunk": trunk.tolist(), "zone_m2": round(len(xy) * grid.vox ** 2, 1),
               "zone_extent_m": np.round(np.ptp(xy, axis=0), 1).tolist(),
               "zone_height_range_m": np.round([zz.min() - ground, zz.max() - ground], 2).tolist(),
               "eye_viewpoints": int(len(vps))})
    jdump(st, OUT / f"zone_{a.tag}.json")
    sc = load_scene(a.tag)
    tv, to_px, _ = top_view(sc, A, ground)
    ov = Image.new("RGBA", tv.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    pp = to_px(xy)
    r = max(1, grid.vox / _[2] / 2)
    for u, v in pp:
        d.rectangle([u - r, v - r, u + r, v + r], fill=(0, 160, 255, 90))
    c = to_px(trunk[:2])[0]
    d.ellipse([c[0] - 7, c[1] - 7, c[0] + 7, c[1] + 7], outline=(255, 0, 0, 255), width=3)
    tv = Image.alpha_composite(tv.convert("RGBA"), ov).convert("RGB")
    label(tv, f"{a.tag}: zone {st['zone_m2']} m2, extent {st['zone_extent_m']} m, trunk red")
    tv.save(SHOW / f"zone_{a.tag}.png")
    print(json.dumps(st, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)))


# ------------------------------------------------------------------------------------------------ source photo
def cmd_photo(a):
    grid = tp.load_grid(OUT / f"grid_{a.tag}.npz")
    A, ground, _ = load_up(a.tag)
    Z = load_zone(a.tag)
    x, y = (float(s) for s in a.at.split(","))
    i, j = (int(v) for v in grid.ijk(np.array([[x, y, ground]]))[0, :2])
    zg = Z[i, j] if np.isfinite(Z[i, j]) else float(grid.ground_below(np.array([[x, y, ground + EYE]]))[0])
    p = np.array([x, y, zg + EYE])
    cam = cam_at(p, a.yaw, a.pitch, PHOTO_HFOV, A)
    t0 = time.perf_counter()
    sc = load_scene(a.tag)
    img, dep = render(sc, cam)
    d = OUT / "photo"
    save_png(img, d / "photo.png")
    np.save(d / "photo_depth.npy", dep.astype(np.float32))
    fr = atlas_frame(cam, "photo.png")
    jdump({"frames": [fr]}, d / "cameras.json")
    info = {"tag": a.tag, "grid_pos": p, "yaw_deg": a.yaw, "pitch_deg": a.pitch, "hfov_deg": PHOTO_HFOV,
            "in_zone": bool(np.isfinite(Z[i, j])), "ground_here": float(zg), "occupied": bool(grid.occupied(p[None])[0]),
            "covered": round(float(np.isfinite(dep).mean()), 4),
            "depth_m_p10_p50_p90": np.round(np.nanpercentile(dep, [10, 50, 90]), 2).tolist(),
            "atlas": fr, "render_s": round(time.perf_counter() - t0, 1)}
    jdump(info, d / "photo.json")
    print(json.dumps(info, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)))


def unproject(cam, dep):
    """World (raw frame) points of the finite-depth pixels; dep is the camera z depth (alpha_render)."""
    v, u = np.nonzero(np.isfinite(dep))
    z = dep[v, u].astype(np.float64)
    loc = np.c_[(u + 0.5 - cam.cx) / cam.fx * z, -(v + 0.5 - cam.cy) / cam.fy * z, -z]
    return v, u, loc @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]


def seen_mask(cam, dep, pcam, pdep, tol=SEEN_TOL):
    """Pixels of (cam, dep) whose surface point is in the source photo's frustum and not hidden there."""
    seen = np.zeros(dep.shape, bool)
    v, u, X = unproject(cam, dep)
    pc = (X - pcam.c2w[:3, 3]) @ pcam.c2w[:3, :3]
    zp = -pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        up = pcam.cx + pcam.fx * pc[:, 0] / zp
        vp = pcam.cy - pcam.fy * pc[:, 1] / zp
    ok = (zp > 0.3) & (up >= 0) & (up < pcam.width) & (vp >= 0) & (vp < pcam.height)
    k = np.flatnonzero(ok)
    dp = pdep[vp[k].astype(np.int64), up[k].astype(np.int64)]
    vis = np.isfinite(dp) & (np.abs(dp - zp[k]) <= tol[0] + tol[1] * zp[k])
    seen[v[k[vis]], u[k[vis]]] = True
    return seen


def load_photo():
    d = OUT / "photo"
    return cam_from_atlas(json.load(open(d / "cameras.json", encoding="utf-8"))["frames"][0]), np.load(d / "photo_depth.npy")


# ------------------------------------------------------------------------------------------------ ground truth
def gt_points(grid, A, ground, Z, photo):
    """Held-out viewer points: farthest-point sampling over the zone's eye viewpoints (none within 1 m of the photo),
    N_EYE at eye level, then N_UP higher (looking down 20 deg) and N_DOWN low (looking up 8 deg); yaw = the free
    direction (>= 2.5 m to the first hit) nearest a golden-angle preference, so the set looks every way."""
    vps, _t = vc.zone_viewpoints(grid, Z, step_m=1.0, tiers_up=0)     # VP_STEP_M 5 m gives only 27 here
    pg = A @ photo.c2w[:3, 3]
    far = np.linalg.norm(vps[:, :2] - pg[:2], axis=1) > 1.0
    P = vps[far]
    order = [int(np.argmax(np.linalg.norm(P[:, :2] - pg[:2], axis=1)))]
    dmin = np.linalg.norm(P[:, :2] - P[order[0], :2], axis=1)
    while len(order) < min(len(P), N_EYE + N_UP + N_DOWN + 20):
        k = int(np.argmax(dmin))
        order.append(k)
        dmin = np.minimum(dmin, np.linalg.norm(P[:, :2] - P[k, :2], axis=1))
    yaws = np.arange(0, 360, 15.0)
    dirs = np.c_[np.cos(np.radians(yaws)), np.sin(np.radians(yaws)), np.zeros(len(yaws))]
    pts, n = [], {"eye": 0, "up": 0, "down": 0}
    for k in order:
        tier = "eye" if n["eye"] < N_EYE else "up" if n["up"] < N_UP else "down" if n["down"] < N_DOWN else None
        if tier is None:
            break
        z0 = P[k, 2] - EYE
        p = np.array([P[k, 0], P[k, 1], z0 + {"eye": EYE, "up": UP_H, "down": DOWN_H}[tier]])
        if grid.occupied(p[None])[0]:
            continue
        hh, tt = grid.march(np.repeat(p[None], len(dirs), 0), dirs, tmax=40.0, maxit=vc.MAXIT)
        free = np.where(hh >= 0, tt, 40.0)
        pref = (len(pts) * 137.508) % 360
        cand = np.flatnonzero(free >= 2.5) if (free >= 2.5).any() else np.arange(len(yaws))
        dyaw = np.abs((yaws[cand] - pref + 180) % 360 - 180)
        yaw = float(yaws[cand[int(np.argmin(dyaw))]])
        pitch = {"eye": 0.0, "up": -20.0, "down": 8.0}[tier]
        pts.append({"tier": tier, "grid_pos": p.tolist(), "yaw": yaw, "pitch": pitch,
                    "free_m": float(free[int(np.argmin(np.abs(yaws - yaw)))])})
        n[tier] += 1
    return pts


def cmd_gt(a):
    grid = tp.load_grid(OUT / f"grid_{a.tag}.npz")
    A, ground, _ = load_up(a.tag)
    Z = load_zone(a.tag)
    photo, pdep = load_photo()
    d = OUT / "gt"
    d.mkdir(parents=True, exist_ok=True)
    vf = d / "views.json"
    if vf.exists():
        views = json.load(open(vf, encoding="utf-8"))
    else:
        views = gt_points(grid, A, ground, Z, photo)
        for k, v in enumerate(views):
            v["id"] = f"v{k:02d}"
            v["atlas"] = atlas_frame(cam_at(v["grid_pos"], v["yaw"], v["pitch"], GT_HFOV, A), f"{v['id']}.png")
        jdump(views, vf)
        jdump({"frames": [v["atlas"] for v in views]}, d / "cameras.json")
    sc = getattr(a, "scene", None) or load_scene(a.tag)
    for v in views:
        if (d / f"{v['id']}.npz").exists() and "seen_share" in v:
            continue
        t0 = time.perf_counter()
        cam = cam_from_atlas(v["atlas"])
        img, dep = render(sc, cam)
        seen = seen_mask(cam, dep, photo, pdep)
        save_png(img, d / f"{v['id']}.png")
        np.savez_compressed(d / f"{v['id']}.npz", depth=dep.astype(np.float32), seen=seen)
        v.update(covered=round(float(np.isfinite(dep).mean()), 4), seen_share=round(float(seen.mean()), 4),
                 depth_med=round(float(np.nanmedian(dep)), 2) if np.isfinite(dep).any() else None,
                 render_s=round(time.perf_counter() - t0, 1), backend="numpy" if GPU is None else "gpu")
        if GPU is not None:
            v["gpu_temp_c"], v["gpu_sm_mhz"] = GPU.gpu_temp()
        jdump(views, vf)
        print(v["id"], v["tier"], v["covered"], v["seen_share"], v["render_s"], v.get("gpu_temp_c", ""),
              v.get("gpu_sm_mhz", ""), flush=True)
    sv = np.array([v["seen_share"] for v in views])
    print(json.dumps({"views": len(views), "tiers": {t: sum(v["tier"] == t for v in views) for t in ("eye", "up", "down")},
                      "seen_share_med": float(np.median(sv)), "views_with_seen_gt_5pct": int((sv > 0.05).sum()),
                      "covered_min": min(v["covered"] for v in views)}))


def cmd_repick(a):
    """Replace every GT view covering < --min-cover of the frame: the nearest zone viewpoint (same tier height and
    pitch; not occupied; > 1 m from the photo and from every other view) with a free yaw (>= 2.5 m to the first hit,
    nearest the old yaw first) whose 320 x 180 render covers >= --want. The old pose stays in `repicked_from`; then the
    replaced views are rendered at full size by cmd_gt (same scene, no second load)."""
    grid = tp.load_grid(OUT / f"grid_{a.tag}.npz")
    A, _ground, _ = load_up(a.tag)
    Z = load_zone(a.tag)
    photo, _p = load_photo()
    d = OUT / "gt"
    views = json.load(open(d / "views.json", encoding="utf-8"))
    weak = [v for v in views if v["covered"] < a.min_cover]
    print("weak:", [(v["id"], v["covered"]) for v in weak], flush=True)
    if not weak:
        return
    sc = load_scene(a.tag)
    vps, _t = vc.zone_viewpoints(grid, Z, step_m=1.0, tiers_up=0)
    pg = A @ photo.c2w[:3, 3]
    yaws = np.arange(0, 360, 15.0)
    dirs = np.c_[np.cos(np.radians(yaws)), np.sin(np.radians(yaws)), np.zeros(len(yaws))]
    for v in weak:
        old = np.array(v["grid_pos"])
        others = np.array([u["grid_pos"] for u in views if u is not v])[:, :2]
        dist = np.linalg.norm(vps[:, :2] - old[:2], axis=1)
        ok = ((dist <= a.radius) & (np.linalg.norm(vps[:, :2] - pg[:2], axis=1) > 1.0) &
              (np.linalg.norm(vps[:, None, :2] - others[None], axis=2).min(1) > 1.0))
        dz = {"eye": 0.0, "up": UP_H - EYE, "down": DOWN_H - EYE}[v["tier"]]
        found, tried = None, 0
        for k in np.flatnonzero(ok)[np.argsort(dist[ok])]:
            p = vps[k] + np.array([0.0, 0.0, dz])
            if grid.occupied(p[None])[0]:
                continue
            hh, tt = grid.march(np.repeat(p[None], len(dirs), 0), dirs, tmax=40.0, maxit=vc.MAXIT)
            free = np.where(hh >= 0, tt, 40.0)
            cand = np.flatnonzero(free >= 2.5)
            for j in cand[np.argsort(np.abs((yaws[cand] - v["yaw"] + 180) % 360 - 180))]:
                _img, dep = render(sc, cam_at(p, float(yaws[j]), v["pitch"], GT_HFOV, A, w=320, h=180))
                tried += 1
                if np.isfinite(dep).mean() >= a.want:
                    found = (p, float(yaws[j]), float(free[j]), float(np.isfinite(dep).mean()))
                    break
            if found:
                break
        if found is None:
            print(v["id"], "no replacement within", a.radius, "m after", tried, "renders", flush=True)
            continue
        p, yaw, fm, cov = found
        v["repicked_from"] = {"grid_pos": v["grid_pos"], "yaw": v["yaw"], "covered": v["covered"]}
        v.update(grid_pos=p.tolist(), yaw=yaw, free_m=fm,
                 atlas=atlas_frame(cam_at(p, yaw, v["pitch"], GT_HFOV, A), f"{v['id']}.png"))
        v.pop("seen_share", None)
        print(v["id"], "->", np.round(p, 2).tolist(), "yaw", yaw, "moved", round(float(np.linalg.norm((p - old)[:2])), 2),
              "m, covered at 320 px", round(cov, 3), "after", tried, "renders", flush=True)
    jdump(views, d / "views.json")
    jdump({"frames": [v["atlas"] for v in views]}, d / "cameras.json")
    a.scene = sc
    cmd_gt(a)


def cmd_sheet(a):
    from PIL import Image, ImageDraw
    A, ground, _ = load_up(a.tag)
    views = json.load(open(OUT / "gt" / "views.json", encoding="utf-8"))
    photo, _p = load_photo()
    sc = load_scene(a.tag, sh=False)
    tv, to_px, _ = top_view(sc, A, ground)
    d = ImageDraw.Draw(tv)
    pg = A @ photo.c2w[:3, 3]
    pj = json.load(open(OUT / "photo" / "photo.json", encoding="utf-8"))
    for v in views:
        col = {"eye": (0, 200, 255), "up": (255, 0, 255), "down": (255, 160, 0)}[v["tier"]]
        draw_cam(d, to_px, v["grid_pos"], v["yaw"], GT_HFOV, col, L=1.2)
    draw_cam(d, to_px, pg, pj["yaw_deg"], PHOTO_HFOV, (255, 0, 0), L=4.0)
    label(tv, f"{a.tag}: photo red, GT eye cyan / up magenta / down orange ({len(views)})")
    tv.save(SHOW / "gt_map.png")
    picks = [int(x) for x in a.picks.split(",")] if a.picks else [0, len(views) // 3, N_EYE, N_EYE + N_UP]
    tiles = []
    for k in picks:
        v = views[k]
        im = Image.open(OUT / "gt" / f"{v['id']}.png").convert("RGB").resize((640, 360))
        seen = np.load(OUT / "gt" / f"{v['id']}.npz")["seen"]
        sm = Image.fromarray((seen * 255).astype(np.uint8)).resize((640, 360))
        im = Image.composite(Image.blend(im, Image.new("RGB", im.size, (255, 0, 0)), 0.35), im, sm)
        tiles.append(label(im, f"{v['id']} {v['tier']} yaw {v['yaw']:.0f} pitch {v['pitch']:.0f}; red tint = seen in photo"))
    sheet = Image.new("RGB", (1280, 720))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % 2) * 640, (k // 2) * 360))
    sheet.save(SHOW / "gt_samples.png")
    cols, tw, th = 8, 240, 135                 # contact sheet of every GT view, to pick the ones worth showing
    allv = Image.new("RGB", (cols * tw, -(-len(views) // cols) * th))
    for k, v in enumerate(views):
        im = Image.open(OUT / "gt" / f"{v['id']}.png").convert("RGB").resize((tw, th))
        allv.paste(label(im, f"{v['id']} {v['tier'][0]} c{v['covered']:.2f}", (3, 2)), ((k % cols) * tw, (k // cols) * th))
    allv.save(SHOW / "gt_all.png")
    print("wrote", SHOW / "gt_map.png", SHOW / "gt_samples.png", SHOW / "gt_all.png", [views[k]["id"] for k in picks])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inv")
    p.add_argument("--tags")
    p = sub.add_parser("look")
    p.add_argument("--tag", required=True)
    p.add_argument("--at", required=True)
    p.add_argument("--ground", type=float)
    p.add_argument("--w", type=int, default=640)
    p.add_argument("--rcap", type=int)
    p.add_argument("--name", default="a")
    p = sub.add_parser("grid")
    p.add_argument("--tag", required=True)
    p.add_argument("--ply")
    p.add_argument("--ground", type=float)
    p.add_argument("--up", choices=["detect", "rawz"], default="detect")
    p = sub.add_parser("zone")
    p.add_argument("--tag", required=True)
    p.add_argument("--trunk", required=True)
    p = sub.add_parser("photo")
    p.add_argument("--tag", required=True)
    p.add_argument("--at", required=True)
    p.add_argument("--yaw", type=float, required=True)
    p.add_argument("--pitch", type=float, default=0.0)
    p = sub.add_parser("gt")
    p.add_argument("--tag", required=True)
    p = sub.add_parser("repick")
    p.add_argument("--tag", required=True)
    p.add_argument("--min-cover", type=float, default=0.3)
    p.add_argument("--want", type=float, default=0.6)
    p.add_argument("--radius", type=float, default=8.0)
    p = sub.add_parser("sheet")
    p.add_argument("--tag", required=True)
    p.add_argument("--picks")
    for p in sub.choices.values():
        add_backend_args(p)
    a = ap.parse_args()
    use_backend(a.numpy, a.sh)
    globals()["cmd_" + a.cmd](a)


def add_backend_args(p):
    p.add_argument("--numpy", action="store_true", help="the old numpy EWA renderer (SH0, system Python); the default "
                   r"is the gsplat GPU backend (scripts/proto/gpu_render.py, venv C:\dev\gigasplat-wt\.venv-gpu)")
    p.add_argument("--gpu", action="store_true", help="the default; kept so old command lines still run")
    p.add_argument("--sh", choices=["dc", "ply"], default="ply", help="GPU colour: full SH from the PLY, or SH0")


def use_backend(numpy_=False, sh="ply"):
    """Select the renderer: the GPU (default) swaps render() for gpu_render.render; --numpy keeps alpha_render."""
    if numpy_:
        globals().update(GPU=None, SH_PLY=False)
        return
    import gpu_render
    globals().update(GPU=gpu_render, render=gpu_render.render, SH_PLY=sh == "ply")


if __name__ == "__main__":
    main()
