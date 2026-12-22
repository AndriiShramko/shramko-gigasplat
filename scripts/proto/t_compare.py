"""Lane T step 5: score a candidate splat world against the test bed's ground truth (docs/wip/test-bed.md).

  python -X utf8 scripts/proto/t_compare.py --ply CAND.ply [--align T.json] [--name N] [--views v00,v07 | --n K]
  python -X utf8 scripts/proto/t_compare.py --selftest [--n K]      the scan against itself (perfect), a blurred copy
                                                                    (every splat x2) and a copy with 20 % dropped

The candidate (raw PLY, aligned to the scan's raw frame by --align: a JSON 4 x 4 "T" or {"s", "R", "t"}; identity by
default) is rendered with the ground truth's renderer (t_bed.render: the gsplat GPU backend with the PLY's full SH by
default, in the venv C:/dev/gigasplat-wt/.venv-gpu; --numpy / --sh dc as in t_bed.py) at every held-out view of
work/t_bed/gt/views.json, 1280 x 720 at 80 deg. Per view and split into the pixels SEEN in the source photo and the
GENERATED rest (both only where the ground truth has a surface):
  psnr, ssim (gaussian 11 px / 1.5 on luma), lpips (only if the lpips package is already installed),
  sharp = variance of the 4-neighbour Laplacian of luma (candidate and truth; ratio candidate / truth),
  depth_rel = median |d - d_gt| / d_gt where both have depth, cover = share of truth pixels the candidate covers,
  floater_px = share of pixels whose candidate depth stands >= 20 % + 0.2 m in front of the truth.
The generated part has no exact truth for colour: read its psnr / ssim as plausibility only; its sharpness, floaters
and depth (against the scan's real geometry) are the measures. Floater mass in free space: the candidate's splat
opacity in the viewer zone's air (zone columns, 0.3 .. 2.5 m over the zone ground) in grid voxels >= 2 voxels from
any occupied voxel of the scan. Heavy: run under python -m gigasplat.memguard --limit-gb 7.5 --min-free-gb 2 (GPU,
full SH: ~5.7 GB commit) or --limit-gb 3 (--numpy). With --align, a rotated candidate keeps its SH bands unrotated
(view-dependent colour is slightly off; use --sh dc to compare SH0 only).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import t_bed as tb  # noqa: E402

TAG = "kitchen2_l1"
GT = tb.OUT / "gt"
CMP = tb.OUT / "compare"
FLOAT_REL, FLOAT_ABS = 0.2, 0.2
AIR = (0.3, 2.5)


def luma(img):
    return img @ np.array([0.299, 0.587, 0.114])


def blur(x, sigma=1.5):
    try:
        from scipy.ndimage import gaussian_filter
        return gaussian_filter(x, sigma, truncate=3.5)
    except ImportError:          # separable gaussian by numpy convolution (venv without scipy)
        r = int(3.5 * sigma + 0.5)
        k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
        k /= k.sum()
        x = np.apply_along_axis(lambda v: np.convolve(np.pad(v, r, mode="reflect"), k, "valid"), 0, x)
        return np.apply_along_axis(lambda v: np.convolve(np.pad(v, r, mode="reflect"), k, "valid"), 1, x)


def ssim_map(a, b, L=1.0):
    c1, c2 = (0.01 * L) ** 2, (0.03 * L) ** 2
    ma, mb = blur(a), blur(b)
    va, vb, cab = blur(a * a) - ma * ma, blur(b * b) - mb * mb, blur(a * b) - ma * mb
    return ((2 * ma * mb + c1) * (2 * cab + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))


def lap(g):
    out = np.zeros_like(g)
    out[1:-1, 1:-1] = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return out


def mvar(x, m):
    return float(x[m].var()) if m.sum() > 16 else None


def get_lpips():
    try:
        import lpips  # noqa: F401
        import torch
        net = lpips.LPIPS(net="alex", verbose=False)

        def f(a, b, m):
            ta, tb_ = (torch.from_numpy(x.transpose(2, 0, 1)[None]).float() * 2 - 1 for x in (a, b))
            with torch.no_grad():
                d = net(ta, tb_, normalize=False, retPerLayer=False).item() if m is None else None
            return d
        return f
    except Exception:
        return None


def score_view(img, dep, gimg, gdep, seen, lp=None):
    """img / gimg float H x W x 3 in [0, 1] (both quantised to 8 bit like the stored truth), depths camera z."""
    has = np.isfinite(gdep)
    parts = {"seen": has & seen, "generated": has & ~seen}
    ya, yb = luma(img), luma(gimg)
    se = ((img - gimg) ** 2).mean(2)
    ss = ssim_map(ya, yb)
    la, lb = lap(ya), lap(yb)
    both = has & np.isfinite(dep)
    rel = np.full(dep.shape, np.nan)
    rel[both] = np.abs(dep[both] - gdep[both]) / gdep[both]
    front = both & (dep < gdep * (1 - FLOAT_REL) - FLOAT_ABS)
    row = {"gt_empty": round(float((~has).mean()), 4)}
    for name, m in parts.items():
        n = int(m.sum())
        if n < 64:
            row[name] = {"px": n}
            continue
        mse = float(se[m].mean())
        sa, sb = mvar(la, m), mvar(lb, m)
        mb = m & both
        row[name] = {"px": n, "psnr": round(10 * math.log10(1 / mse), 3) if mse > 0 else float("inf"),
                     "ssim": round(float(ss[m].mean()), 5), "sharp": sa, "sharp_gt": sb,
                     "sharp_ratio": round(sa / sb, 4) if sa is not None and sb else None,
                     "cover": round(float(mb.sum() / n), 4),
                     "depth_rel": round(float(np.median(rel[mb])), 5) if mb.sum() else None,
                     "floater_px": round(float(front[m].sum() / n), 5)}
    if lp is not None:
        row["lpips_all"] = round(float(lp(img, gimg, None)), 4)
    return row


def summary(rows):
    out = {}
    for part in ("seen", "generated"):
        rs = [r[part] for r in rows if "psnr" in r[part]]
        s = {"views": len(rs)}
        for k in ("psnr", "ssim", "sharp_ratio", "cover", "depth_rel", "floater_px"):
            v = np.array([r[k] for r in rs if r.get(k) is not None], np.float64)
            s[k + "_med"] = (float("inf") if np.isinf(np.median(v)) else round(float(np.median(v)), 4)) if len(v) else None
        out[part] = s
    if rows and "lpips_all" in rows[0]:
        out["lpips_all_med"] = round(float(np.median([r["lpips_all"] for r in rows])), 4)
    return out


def floater_mass(sc_grid_pos, op, grid, Z):
    ijk = grid.ijk(sc_grid_pos)
    inb = grid.inb(ijk)
    k = np.flatnonzero(inb & (op >= 0.02))
    zg = Z[ijk[k, 0], ijk[k, 1]]
    h = sc_grid_pos[k, 2] - zg
    air = np.isfinite(zg) & (h >= AIR[0]) & (h <= AIR[1])
    k = k[air]
    far = grid.dist[grid.flat(ijk[k])] >= 2
    zone_m2 = float(np.isfinite(Z).sum() * grid.vox ** 2)
    m = float(op[k[far]].sum())
    return {"floater_mass": round(m, 2), "floater_splats": int(far.sum()), "zone_m2": round(zone_m2, 1),
            "floater_mass_per_m2": round(m / zone_m2, 4)}


def align(sc, T):
    """Similarity (s, R, t) applied to a raw-frame scene in place."""
    if T is None:
        return sc
    if "T" in T:
        M = np.asarray(T["T"], np.float64)
        s = float(np.cbrt(np.linalg.det(M[:3, :3])))
        R, t = M[:3, :3] / s, M[:3, 3]
    else:
        s, R, t = float(T.get("s", 1.0)), np.asarray(T["R"], np.float64), np.asarray(T["t"], np.float64)
    sc.pos = s * sc.pos @ R.T + t
    sc.cov6 = tb.rot_cov6(sc.cov6, R) * np.float32(s * s)
    sc._s = sc._s * np.float32(s)
    return sc


def scaled(sc, k):
    """A blurred copy: every splat k times larger (covariance x k^2)."""
    return SimpleNamespace(pos=sc.pos, _s=sc._s * np.float32(k), f_dc=sc.f_dc, op=sc.op,
                           cov6=sc.cov6 * np.float32(k * k), n_all=sc.n_all, sh=getattr(sc, "sh", None))


def dropped(sc, frac, seed=0):
    """A thinned copy: a random share frac of the splats removed (opacity 0: both renderers skip alpha < 1/255 and
    floater_mass skips op < 0.02), so the 1.4 GB of SH is shared, not copied."""
    op = sc.op.copy()
    op[np.random.default_rng(seed).random(len(op)) < frac] = 0
    return SimpleNamespace(pos=sc.pos, _s=sc._s, f_dc=sc.f_dc, op=op, cov6=sc.cov6, n_all=sc.n_all,
                           sh=getattr(sc, "sh", None))


def run(sc, name, views, lp=None):
    from PIL import Image
    A, _g, _u = tb.load_up(TAG)
    grid = tb.tp.load_grid(tb.OUT / f"grid_{TAG}.npz")
    Z = tb.load_zone(TAG)
    fm = floater_mass(sc.pos @ A.T, sc.op, grid, Z)
    rows = []
    for v in views:
        t0 = time.perf_counter()
        cam = tb.cam_from_atlas(v["atlas"])
        img, dep = tb.render(sc, cam)
        img = tb.to_u8(img).astype(np.float64) / 255
        gimg = np.asarray(Image.open(GT / f"{v['id']}.png").convert("RGB"), np.float64) / 255
        g = np.load(GT / f"{v['id']}.npz")
        r = score_view(img, dep, gimg, g["depth"], g["seen"], lp)
        r.update(id=v["id"], tier=v["tier"], s=round(time.perf_counter() - t0, 1))
        rows.append(r)
        print(name, v["id"], json.dumps({k: r[k] for k in ("seen", "generated") if "psnr" in r[k]}), flush=True)
    res = {"name": name, "views": len(rows), "summary": summary(rows), "free_space": fm, "rows": rows,
           "backend": "numpy" if tb.GPU is None else "gpu" + ("_sh" if tb.SH_PLY else "_dc")}
    if tb.GPU is not None:
        res["gpu_temp_c"], res["gpu_sm_mhz"] = tb.GPU.gpu_temp()
        print(name, "gpu temp C / SM MHz after the run:", res["gpu_temp_c"], res["gpu_sm_mhz"], flush=True)
    tb.jdump(res, CMP / f"{name}.json")
    return res


def pick(views, a):
    if a.views:
        want = set(a.views.split(","))
        return [v for v in views if v["id"] in want]
    if a.n:
        idx = np.unique(np.linspace(0, len(views) - 1, a.n).round().astype(int))
        return [views[i] for i in idx]
    return views


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ply")
    ap.add_argument("--align")
    ap.add_argument("--name")
    ap.add_argument("--views")
    ap.add_argument("--n", type=int)
    ap.add_argument("--min-op", type=float, default=tb.MIN_OP)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--blur", type=float, default=2.0)
    ap.add_argument("--drop", type=float, default=0.2)
    tb.add_backend_args(ap)
    a = ap.parse_args()
    tb.use_backend(a.numpy, a.sh)
    views = pick(json.load(open(GT / "views.json", encoding="utf-8")), a)
    lp = get_lpips()
    print("lpips:", "yes" if lp else "not installed (skipped)", "| views:", len(views), flush=True)
    if a.selftest:
        sc = tb.load_scene(TAG)
        same = run(sc, "selftest_same", views, lp)
        blurred = run(scaled(sc, a.blur), f"selftest_blur{a.blur:g}", views, lp)
        thin = run(dropped(sc, a.drop), f"selftest_drop{a.drop:g}", views, lp)
        S, B, D = same["summary"], blurred["summary"], thin["summary"]
        ok_same = all(S[p]["psnr_med"] in (None, float("inf")) and S[p]["ssim_med"] in (None, 1.0) and
                      S[p]["depth_rel_med"] in (None, 0.0) for p in ("seen", "generated"))
        ok_blur = all(B[p]["psnr_med"] is None or (B[p]["psnr_med"] < 60 and B[p]["ssim_med"] < S[p]["ssim_med"] and
                                                   B[p]["sharp_ratio_med"] < 1.0) for p in ("seen", "generated"))
        ok_drop = all(D[p]["psnr_med"] is None or (D[p]["psnr_med"] < 60 and D[p]["ssim_med"] < S[p]["ssim_med"])
                      for p in ("seen", "generated"))
        print(json.dumps({"same": S, "same_free": same["free_space"], "blur": B, "blur_free": blurred["free_space"],
                          "drop": D, "drop_free": thin["free_space"], "self_perfect": ok_same, "blur_worse": ok_blur,
                          "drop_worse": ok_drop}, default=float))
        sys.exit(0 if ok_same and ok_blur and ok_drop else 1)
    sc = tb.load_ply_scene(a.ply, min_op=a.min_op)
    if tb.GPU is not None and tb.SH_PLY:
        sc.sh = tb.GPU.load_sh(a.ply, None, a.min_op, n=len(sc.op))
    sc = align(sc, json.load(open(a.align, encoding="utf-8")) if a.align else None)
    res = run(sc, a.name or Path(a.ply).stem, views, lp)
    print(json.dumps({"summary": res["summary"], "free_space": res["free_space"]}))


if __name__ == "__main__":
    main()
