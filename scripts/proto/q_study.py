"""Lane Q (docs/wip/quality-study.md): what makes a World Labs world sharp or blurry, measured on the splat itself.

Stages (system Python: numpy, scipy, sklearn, matplotlib; heavy ones under gigasplat.memguard):
  targets  viewer targets of the mexica world (viewer_cover zone, eye height) and the per-target factors of his
           65 views: px per viewer degree, GSD, views, parallax, incidence, frame position, FOV, first view, ...
  splat    Q1 splat blur at each target (opacity-weighted median of the gaussians' projected sigma, seen from the
           nearest viewpoint, in display px at 1280 px / 90 deg), Q1b sample spacing, Q1c colour detail,
           Q2 haze (opacity of gaussians in grid-free voxels along the viewer's sight line)
  analyze  binned medians, plots in work/q/show, gradient-boosted model with spatial hold-out, thresholds
  render   Q3: EWA alpha renders (growth_tree.alpha_render, SH0) at his frame poses vs the frames: residual and
           Laplacian sharpness ratio, per frame and per 16 px block (mapped back to targets)
Frames: grid frame = frame_fix @ M_CUR @ raw PLY; Atlas world = raw PLY (identity, s17-calib G2).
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

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts" / "proto"))
from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan import viewer_cover as vc  # noqa: E402

GRID = Path(r"C:\dev\gigasplat-wt\s17-calib\work\s17_calib\grid\grid_4062001b4651.npz")
TREE = Path(r"C:\dev\gigasplat-wt\s17-calib\work\s17_calib\web65\tree.json")
PLY = r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply"
WEB = Path(r"C:\dev\gigasplat-wt\web-import\work\web")
OUT = REPO / "work" / "q"
SHOW = OUT / "show"
M_CUR = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])
W, H = 1280, 720
DISP_PPD = 1280 / 90.0          # display px per degree (1280 px over 90 deg)
INC_MAX = 85.0
KNN = 8
HAZE_MAX_M = 60.0
FACTORS = ["vppd", "cam_ppd", "gsd_mm", "n_views", "n_good", "par_any", "par_good", "inc", "edge", "theta",
           "fov", "d_cam", "first", "src", "d_src", "view_dist"]


def to_grid_matrix(grid):
    return np.asarray(grid.meta["frame_fix"], np.float64)[:3, :3] @ M_CUR


def read_ply(path=PLY):
    with open(path, "rb") as f:
        head = b""
        while not head.endswith(b"end_header\n"):
            head += f.readline()
    lines = head.decode("ascii").splitlines()
    n = next(int(s.split()[2]) for s in lines if s.startswith("element vertex"))
    dt = np.dtype([(s.split()[2], "<f4") for s in lines if s.startswith("property")])
    return np.memmap(path, dt, "r", offset=len(head), shape=(n,))


def quat_R(q):
    w, x, y, z = (q[:, i].astype(np.float64) for i in range(4))
    n = np.sqrt(w * w + x * x + y * y + z * z) + 1e-12
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], 1)


def cov_of(v, idx, A=None):
    """3x3 covariances of splats ``idx`` (turned by A when given)."""
    R = quat_R(np.c_[v["rot_0"][idx], v["rot_1"][idx], v["rot_2"][idx], v["rot_3"][idx]])
    if A is not None:
        R = A[None] @ R
    s = np.exp(np.c_[v["scale_0"][idx], v["scale_1"][idx], v["scale_2"][idx]].astype(np.float64))
    M = R * s[:, None, :]
    return M @ np.transpose(M, (0, 2, 1))


# ------------------------------------------------------------------------------------------------ targets
def cmd_targets(a):
    t0 = time.perf_counter()
    grid = tp.load_grid(GRID)
    tree = json.load(open(TREE, encoding="utf-8"))
    views = [dict(v, w=W, h=H) for v in vc.view_list(tree)]
    v0 = min((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    trunk = next(np.asarray(n["position"], np.float64) for n in tree["nodes"] if n["id"] == v0["node"])
    Z, zst = vc.viewer_zone(grid, trunk)
    vps, tier = vc.zone_viewpoints(grid, Z, tiers_up=0)
    tg = vc.Targets(grid, vps, tier)
    pos, nrm = tg.pos, tg.normal
    T, V = len(tg), len(views)
    print(f"zone {zst['area_m2']:.0f} m2, viewpoints {len(tg.vps)}, targets {T}, views {V} "
          f"({time.perf_counter() - t0:.1f} s)", flush=True)
    flat = np.linalg.norm(nrm, axis=1) < 1e-6
    vis = np.zeros((V, T), bool)
    gsd = np.full((V, T), np.inf, np.float32)
    inc = np.full((V, T), np.nan, np.float32)
    theta = np.full((V, T), np.nan, np.float32)
    edge = np.full((V, T), np.nan, np.float32)
    dirs = np.zeros((V, T, 3), np.float32)
    for k, v in enumerate(views):
        th = math.tan(math.radians(v["hfov"]) / 2)
        tv = th * H / W
        f = (W / 2) / th
        rel = pos - v["c"]
        d = np.linalg.norm(rel, axis=1)
        loc = rel @ v["R"]
        z = -loc[:, 2]
        e = np.maximum(np.abs(loc[:, 0]) / (th * np.maximum(z, 1e-9)), np.abs(loc[:, 1]) / (tv * np.maximum(z, 1e-9)))
        ok = (z > 1e-6) & (e <= 1 - vc.BORDER)
        ci = -np.einsum("ij,ij->i", rel, nrm) / np.maximum(d, 1e-9)
        ok &= flat | (ci >= math.cos(math.radians(INC_MAX)))
        i = np.flatnonzero(ok)
        if len(i):
            dd = d[i]
            h, t = grid.march(np.repeat(v["c"][None], len(i), 0), rel[i] / dd[:, None], tmax=float(dd.max()) + 1.0,
                              maxit=vc.MAXIT)
            reach = (h < 0) | (t >= dd - vc.HIT_TOL_VOX * grid.vox)
            i = i[reach]
        vis[k, i] = True
        cth = np.clip(z[i] / d[i], 1e-6, 1.0)
        feff = f / cth ** 1.5                            # geometric mean of radial f/cos^2 and tangential f/cos
        gsd[k, i] = d[i] / feff
        inc[k, i] = np.where(flat[i], np.nan, np.degrees(np.arccos(np.clip(ci[i], -1, 1))))
        theta[k, i] = np.degrees(np.arccos(cth))
        edge[k, i] = e[i]
        dirs[k, i] = (-rel[i] / d[i, None]).astype(np.float32)
    print(f"visibility {vis.sum()} pairs ({time.perf_counter() - t0:.1f} s)", flush=True)
    n_views = vis.sum(0)
    seen = n_views > 0
    best = np.argmin(gsd, axis=0)
    ar = np.arange(T)
    bg = np.where(seen, gsd[best, ar], np.nan)
    fov = np.array([v["hfov"] for v in views])
    fx = (W / 2) / np.tan(np.radians(fov) / 2)
    good = vis & (gsd <= 2 * np.where(seen, bg, np.inf)[None])
    par_any = np.zeros(T, np.float32)
    par_good = np.zeros(T, np.float32)
    for i in range(V):
        if not vis[i].any():
            continue
        for j in range(i + 1, V):
            m = vis[i] & vis[j]
            if not m.any():
                continue
            ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", dirs[i, m], dirs[j, m]), -1, 1)))
            par_any[m] = np.maximum(par_any[m], ang)
            mg = good[i, m] & good[j, m]
            idx = np.flatnonzero(m)[mg]
            par_good[idx] = np.maximum(par_good[idx], ang[mg])
    C = np.array([v["c"] for v in views])
    from scipy.spatial import cKDTree
    d_cam = cKDTree(C).query(pos)[0]
    src = vis[0]
    d_src = cKDTree(pos[src]).query(pos)[0] if src.any() else np.full(T, np.nan)
    first = np.where(seen, np.argmax(vis, axis=0), V)
    out = dict(pos=pos, normal=nrm, weight=tg.weight, view_dir=tg.view_dir, view_dist=tg.view_dist, vps=tg.vps,
               n_views=n_views, n_good=good.sum(0), seen=seen, best=np.where(seen, best, -1),
               gsd_mm=bg * 1000, vppd=tg.view_dist * (math.pi / 180) / bg,
               cam_ppd=np.where(seen, (math.pi / 180) * bg ** -1 * np.where(seen, np.linalg.norm(
                   pos - C[best], axis=1), np.nan), np.nan),
               inc=np.where(seen, inc[best, ar], np.nan), theta=np.where(seen, theta[best, ar], np.nan),
               edge=np.where(seen, edge[best, ar], np.nan), fov=np.where(seen, fov[best], np.nan),
               par_any=np.where(seen, par_any, np.nan), par_good=np.where(seen, par_good, np.nan),
               d_cam=d_cam, first=first, src=src.astype(np.int8), d_src=d_src, cam_c=C, cam_fov=fov, cam_fx=fx)
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT / "targets.npz", **out)
    np.savez_compressed(OUT / "vis.npz", vis=np.packbits(vis, axis=1), T=T)
    print(json.dumps({"targets": T, "seen": int(seen.sum()), "src_sees": int(src.sum()),
                      "median_views_seen": float(np.median(n_views[seen])),
                      "vppd_med": float(np.nanmedian(out["vppd"])), "s": round(time.perf_counter() - t0, 1)}))


# ------------------------------------------------------------------------------------------------ splat measures
def cmd_splat(a):
    from scipy.spatial import cKDTree
    t0 = time.perf_counter()
    grid = tp.load_grid(GRID)
    A = to_grid_matrix(grid)
    tz = dict(np.load(OUT / "targets.npz"))
    v = read_ply()
    op = 1 / (1 + np.exp(-np.asarray(v["opacity"], np.float64)))
    P = np.c_[v["x"], v["y"], v["z"]].astype(np.float64) @ A.T
    occ = grid.occupied(P)
    inb = grid.inb(grid.ijk(P))
    surf = np.flatnonzero(op >= 0.3)
    print(f"splats {len(op)}, op>=0.3 {len(surf)}, in occupied voxels {occ[surf].mean():.4f} of them, "
          f"in grid box {inb.mean():.4f} ({time.perf_counter() - t0:.1f} s)", flush=True)
    pos, u, r = tz["pos"], tz["view_dir"], tz["view_dist"]
    kd = cKDTree(P[surf])
    dist, nb = kd.query(pos, k=KNN, distance_upper_bound=10.0)
    have = np.isfinite(dist)
    nb_s = np.where(have, nb, 0)
    gi = surf[nb_s]
    uniq, inv = np.unique(gi[have], return_inverse=True)
    S = cov_of(v, uniq, A)
    c6 = np.zeros((len(uniq), 6))
    c6[:, 0], c6[:, 1], c6[:, 2], c6[:, 3], c6[:, 4], c6[:, 5] = (S[:, 0, 0], S[:, 0, 1], S[:, 0, 2], S[:, 1, 1],
                                                                 S[:, 1, 2], S[:, 2, 2])
    del S
    lut = np.zeros(gi.shape, np.int64)
    lut[have] = inv
    ref = np.where(np.abs(u[:, 2:3]) < 0.9, [[0.0, 0, 1]], [[1.0, 0, 0]])
    e1 = np.cross(u, ref)
    e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
    e2 = np.cross(u, e1)

    def quad(p, q, c):
        return (p[:, 0] * q[:, 0] * c[:, 0] + p[:, 1] * q[:, 1] * c[:, 3] + p[:, 2] * q[:, 2] * c[:, 5] +
                (p[:, 0] * q[:, 1] + p[:, 1] * q[:, 0]) * c[:, 1] + (p[:, 0] * q[:, 2] + p[:, 2] * q[:, 0]) * c[:, 2] +
                (p[:, 1] * q[:, 2] + p[:, 2] * q[:, 1]) * c[:, 4])

    sig = np.full(gi.shape, np.nan)
    for j in range(KNN):
        c = c6[lut[:, j]]
        m11, m12, m22 = quad(e1, e1, c), quad(e1, e2, c), quad(e2, e2, c)
        sig[:, j] = np.maximum(m11 * m22 - m12 * m12, 0) ** 0.25
    sig[~have] = np.nan
    w = np.where(have, op[gi], 0.0)
    o = np.argsort(np.where(have, sig, np.inf), axis=1)
    sv, wv = np.take_along_axis(sig, o, 1), np.take_along_axis(w, o, 1)
    cw = np.cumsum(wv, 1)
    ii = np.minimum((cw < 0.5 * cw[:, -1:]).sum(1), KNN - 1)
    blur_m = sv[np.arange(len(sv)), ii]
    nh = have.sum(1)
    blur_m[nh < 3] = np.nan
    r8 = np.where(nh == KNN, dist[:, -1], np.nan)
    spacing_m = r8 * math.sqrt(math.pi / KNN)
    dc = np.stack([np.asarray(v[f"f_dc_{c}"], np.float32)[gi] for c in range(3)], -1) * 0.28209479
    dc[~have] = np.nan
    detail = np.nanmean(np.nanstd(dc, axis=1), axis=1)
    detail[nh < 3] = np.nan

    def px(x_m):
        return np.degrees(np.arctan2(x_m, r)) * DISP_PPD

    print(f"Q1 done ({time.perf_counter() - t0:.1f} s)", flush=True)
    free = np.flatnonzero(inb & ~occ & (op >= 0.02))
    fk = grid.flat(grid.ijk(P[free]))
    keys, kinv = np.unique(fk, return_inverse=True)
    mass = np.bincount(kinv, weights=op[free])
    haze = np.zeros(len(pos))
    vx = grid.vox
    o_v = pos - u * r[:, None]
    L = np.minimum(r, HAZE_MAX_M) - 3 * vx
    ns = np.maximum(np.ceil(L / vx).astype(np.int64), 0)
    steps = (np.arange(int(ns.max())) + 0.5) * vx
    for s in range(0, len(pos), 3000):
        sl = slice(s, s + 3000)
        q = o_v[sl, None, :] + u[sl, None, :] * steps[None, :, None]
        valid = np.arange(len(steps))[None] < ns[sl, None]
        ijk = grid.ijk(q.reshape(-1, 3))
        ok = grid.inb(ijk) & valid.reshape(-1)
        fl = np.full(len(ijk), -1, np.int64)
        fl[ok] = grid.flat(ijk[ok])
        p_ = np.clip(np.searchsorted(keys, fl), 0, len(keys) - 1)
        hit = ok & (keys[p_] == fl)
        haze[sl] = np.where(hit, mass[p_], 0.0).reshape(q.shape[:2]).sum(1)
    # Q2 floaters: the viewer's first hit is a thin isolated blob (occupied run <= 0.6 m along the sight line, then
    # >= 1 m of free space, <= 25 occupied voxels in the 7^3 cube around it); thickness = plane-fit residual (m)
    stp = (np.arange(1, 21) * vx / 2)
    run = np.full(len(pos), stp[-1])
    for s in range(0, len(pos), 20000):
        sl = slice(s, s + 20000)
        q = pos[sl, None, :] + u[sl, None, :] * stp[None, :, None]
        oc = grid.occupied(q.reshape(-1, 3)).reshape(q.shape[:2])
        fr = ~oc
        run[sl] = np.where(fr.any(1), stp[np.argmax(fr, 1)], stp[-1])
    qx = pos + u * run[:, None]
    hh, tt = grid.march(qx, u, tmax=60.0, maxit=vc.MAXIT)
    gap = np.where(hh >= 0, tt, np.inf)
    ax_ = np.arange(-3, 4)
    off = np.stack(np.meshgrid(ax_, ax_, ax_, indexing="ij"), -1).reshape(-1, 3)
    q0 = grid.ijk(pos)
    local = np.zeros(len(pos), np.int64)
    for s in range(0, len(pos), 4000):
        qq = (q0[s:s + 4000, None, :] + off[None]).reshape(-1, 3)
        okb = grid.inb(qq)
        oc = np.zeros(len(qq), bool)
        oc[okb] = grid.dist[grid.flat(qq[okb])] == 0
        local[s:s + 4000] = oc.reshape(-1, len(off)).sum(1)
    floater = (run <= 0.6) & (gap >= 1.0) & (local <= 25)
    d32, n32 = kd.query(pos, k=32, distance_upper_bound=0.6)
    h32 = np.isfinite(d32)
    g32 = surf[np.where(h32, n32, 0)]
    w32 = np.where(h32, op[g32], 0.0)
    p32 = P[g32]
    sw = np.maximum(w32.sum(1), 1e-12)
    mu = (p32 * w32[..., None]).sum(1) / sw[:, None]
    dd = p32 - mu[:, None]
    cv = np.einsum("tk,tki,tkj->tij", w32, dd, dd) / sw[:, None, None]
    thick = np.sqrt(np.maximum(np.linalg.eigvalsh(cv)[:, 0], 0))
    thick[h32.sum(1) < 8] = np.nan
    out = dict(blur_m=blur_m, blur_px=px(blur_m), spacing_m=spacing_m, spacing_px=px(spacing_m), detail=detail,
               haze=haze, n_nb=nh, floater=floater.astype(np.float32), run=run, gap=gap, local=local,
               thick_m=thick, thick_px=px(thick))
    np.savez_compressed(OUT / "quality.npz", **out)
    print(json.dumps({"free_splats": int(len(free)), "free_mass": round(float(mass.sum()), 1),
                      "blur_px_med": float(np.nanmedian(out["blur_px"])),
                      "spacing_px_med": float(np.nanmedian(out["spacing_px"])),
                      "haze_med": float(np.median(haze)), "haze_p90": float(np.percentile(haze, 90)),
                      "floater_share": round(float(floater.mean()), 4), "thick_px_med": float(np.nanmedian(px(thick))),
                      "nan_blur": int(np.isnan(blur_m).sum()), "s": round(time.perf_counter() - t0, 1)}))


# ------------------------------------------------------------------------------------------------ analysis
def binned(x, y, nb=10, stat=np.median):
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    if len(x) < 50:
        return []
    ux = np.unique(x)
    if len(ux) <= nb + 2:
        edges = np.r_[ux, ux[-1] + 1]
    else:
        edges = np.unique(np.quantile(x, np.linspace(0, 1, nb + 1)))
        edges[-1] += 1e-9
    b = np.clip(np.searchsorted(edges, x, "right") - 1, 0, len(edges) - 2)
    rows = []
    for k in range(len(edges) - 1):
        yy, xx = y[b == k], x[b == k]
        if len(yy) < 30:
            continue
        rows.append([float(np.median(xx)), int(len(yy)), float(stat(yy)), float(np.percentile(yy, 25)),
                     float(np.percentile(yy, 75))])
    return rows


def halving(rows, logx=False):
    """From the best bin (lowest median blur), the factor value on each side where the median doubles (lin. interp.)."""
    if not rows:
        return None
    x = np.array([r[0] for r in rows])
    y = np.array([r[2] for r in rows])
    kb = int(np.argmin(y))
    best = y[kb]
    res = {"best_x": round(float(x[kb]), 3), "best_med": round(float(best), 3), "lo": None, "hi": None,
           "worst_ratio": round(float(y.max() / best), 2)}
    for side, rng in (("lo", range(kb - 1, -1, -1)), ("hi", range(kb + 1, len(x)))):
        prev = kb
        for k in rng:
            if y[k] >= 2 * best:
                f = (2 * best - y[prev]) / max(y[k] - y[prev], 1e-12)
                xa, xb = (np.log(x[prev]), np.log(x[k])) if logx and x[prev] > 0 and x[k] > 0 else (x[prev], x[k])
                xv = xa + f * (xb - xa)
                res[side] = round(float(np.exp(xv) if logx and x[prev] > 0 and x[k] > 0 else xv), 3)
                break
            prev = k
    return res


def cmd_analyze(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.stats import spearmanr
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.inspection import partial_dependence, permutation_importance
    tz = dict(np.load(OUT / "targets.npz"))
    qz = dict(np.load(OUT / "quality.npz"))
    q3 = dict(np.load(OUT / "q3_targets.npz")) if (OUT / "q3_targets.npz").exists() else {}
    seen = tz["seen"]
    meas = {"blur_px": qz["blur_px"], "spacing_px": qz["spacing_px"], "detail_inv": 1 / np.maximum(qz["detail"], 1e-4),
            "thick_px": qz["thick_px"], "floater": qz["floater"]}
    meas.update({k: v for k, v in q3.items() if k.startswith("q3_")})
    rep = {"targets": int(len(seen)), "seen": int(seen.sum())}
    names = list(meas)
    sp = {}
    for i, p in enumerate(names):
        for q in names[i + 1:]:
            m = np.isfinite(meas[p]) & np.isfinite(meas[q])
            if m.sum() > 100:
                sp[f"{p}~{q}"] = round(float(spearmanr(meas[p][m], meas[q][m])[0]), 3)
    rep["spearman_measures"] = sp
    rep["seen_vs_unseen"] = {k: [round(float((np.nanmean if k == "floater" else np.nanmedian)(v[seen])), 4),
                                 round(float((np.nanmean if k == "floater" else np.nanmedian)(v[~seen])), 4)]
                             for k, v in meas.items()}
    tabs, halves = {}, {}
    logx = {"vppd", "cam_ppd", "gsd_mm", "d_cam", "d_src", "view_dist"}
    for f in FACTORS:
        x = np.asarray(tz[f], np.float64)
        tabs[f], halves[f] = {}, {}
        for mname, y in meas.items():
            rows = binned(np.where(seen, x, np.nan) if f not in ("d_cam", "first", "src", "d_src", "view_dist")
                          else x, y, stat=np.mean if mname == "floater" else np.median)
            tabs[f][mname] = rows
            halves[f][mname] = halving(rows, f in logx) if mname != "detail_inv" else None
    rep["binned"] = tabs
    rep["halving"] = halves
    # model: log blur from the factors; spatial hold-out (x halves both ways)
    X = np.c_[[np.asarray(tz[f], np.float64) for f in FACTORS]].T
    xm = np.median(tz["pos"][:, 0])
    left = tz["pos"][:, 0] < xm
    rep["model"] = {}
    for mname in ("blur_px", "spacing_px", "thick_px", "floater") + tuple(k for k in meas if k.startswith("q3_")):
        y = np.log(np.maximum(meas[mname], 1e-3)) if mname != "floater" else np.asarray(meas[mname], np.float64)
        ok = np.isfinite(y)
        r2 = []
        imp = np.zeros(len(FACTORS))
        for tr_m in (left, ~left):
            tr, te = ok & tr_m, ok & ~tr_m
            if tr.sum() < 500 or te.sum() < 500:
                continue
            est = HistGradientBoostingRegressor(max_iter=200, min_samples_leaf=200, random_state=0).fit(X[tr], y[tr])
            r2.append(round(float(est.score(X[te], y[te])), 3))
            sub = np.random.default_rng(0).choice(np.flatnonzero(te), min(15000, te.sum()), replace=False)
            pi = permutation_importance(est, X[sub], y[sub], n_repeats=3, random_state=0)
            imp += pi.importances_mean
        if not r2:
            continue
        est = HistGradientBoostingRegressor(max_iter=200, min_samples_leaf=200, random_state=0).fit(X[ok], y[ok])
        pdh = {}
        for f in ("vppd", "n_views", "par_good", "edge", "first", "d_cam", "d_src", "inc"):
            k = FACTORS.index(f)
            sub = np.random.default_rng(1).choice(np.flatnonzero(ok & seen), min(8000, int((ok & seen).sum())),
                                                  replace=False)
            pdr = partial_dependence(est, X[sub], [k], grid_resolution=25, kind="average")
            gx, gy = np.asarray(pdr["grid_values"][0]), np.asarray(pdr["average"][0])
            yy = np.exp(gy) if mname != "floater" else np.maximum(gy, 1e-4)
            pdh[f] = halving([[float(xx), 1, float(v_), 0, 0] for xx, v_ in zip(gx, yy)], f in logx)
            pdh[f]["curve"] = [[round(float(xx), 3), round(float(v_), 3)] for xx, v_ in zip(gx, yy)]
        rep["model"][mname] = {"r2_spatial_holdout": r2,
                               "perm_importance": dict(sorted(((f, round(float(v_ / len(r2)), 4)) for f, v_ in
                                                               zip(FACTORS, imp)), key=lambda t: -t[1])),
                               "partial_dependence_halving": pdh}
    json.dump(rep, open(OUT / "report.json", "w", encoding="utf-8"), indent=1)
    # plots: each measure relative to its own overall median, per factor
    SHOW.mkdir(parents=True, exist_ok=True)
    col = {"blur_px": "C0", "spacing_px": "C1", "floater": "C2", "thick_px": "C7", "detail_inv": "C4"}
    col.update({k: c for k, c in zip([k for k in meas if k.startswith("q3_")], ("C3", "C5", "C6"))})
    groups = [("q01_resolution", ["vppd", "gsd_mm", "cam_ppd", "d_cam"]),
              ("q02_frame_geometry", ["edge", "theta", "inc", "fov"]),
              ("q03_views_parallax", ["n_views", "n_good", "par_any", "par_good"]),
              ("q04_drift", ["first", "d_src", "src", "view_dist"])]
    for name, fs in groups:
        fig, axs = plt.subplots(2, 2, figsize=(12, 8))
        for ax, f in zip(axs.ravel(), fs):
            for mname, rows in tabs[f].items():
                if not rows:
                    continue
                ref = (np.nanmean if mname == "floater" else np.nanmedian)(meas[mname][seen])
                xx = [r[0] for r in rows]
                ax.plot(xx, [r[2] / ref for r in rows], "o-", color=col.get(mname, "k"), label=mname)
                if mname == "blur_px":
                    ax.fill_between(xx, [r[3] / ref for r in rows], [r[4] / ref for r in rows], color="C0", alpha=0.15)
            if f in logx:
                ax.set_xscale("log")
            ax.axhline(1.0, color="grey", lw=0.5)
            ax.axhline(2.0, color="red", lw=0.5, ls="--")
            ax.set_yscale("log")
            ax.set_xlabel(f)
            ax.set_ylabel("median / overall median (lower = sharper)")
            ax.legend(fontsize=7)
        fig.suptitle(f"mexica, {int(seen.sum())} seen targets: {name}")
        fig.tight_layout()
        fig.savefig(SHOW / f"{name}.png", dpi=90)
        plt.close(fig)
    fig, axs = plt.subplots(1, 2, figsize=(14, 6))
    p = tz["pos"]
    sc = axs[0].scatter(p[:, 0], p[:, 1], c=np.log2(np.clip(qz["blur_px"], 0.25, 64)), s=0.3, cmap="turbo")
    axs[0].plot(tz["cam_c"][:, 0], tz["cam_c"][:, 1], "k.", ms=4)
    axs[0].plot(tz["cam_c"][0, 0], tz["cam_c"][0, 1], "m*", ms=14)
    axs[0].set_aspect("equal")
    plt.colorbar(sc, ax=axs[0], label="log2 blur px (display 1280/90deg)")
    axs[0].set_title("blur at viewer targets; black = his cameras, star = frame 000")
    mi = rep["model"].get("blur_px", {}).get("perm_importance", {})
    axs[1].barh(list(mi)[::-1], list(mi.values())[::-1])
    axs[1].set_title(f"permutation importance, log blur (R2 hold-out {rep['model'].get('blur_px', {}).get('r2_spatial_holdout')})")
    fig.tight_layout()
    fig.savefig(SHOW / "q05_map_importance.png", dpi=90)
    plt.close(fig)
    print(json.dumps({"spearman": sp, "seen_vs_unseen": rep["seen_vs_unseen"],
                      "model": {k: {"r2": v["r2_spatial_holdout"], "imp": dict(list(v["perm_importance"].items())[:6])}
                                for k, v in rep["model"].items()}}, indent=0))


# ------------------------------------------------------------------------------------------------ Q3 renders
def lap_var_blocks(g, bs):
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    lap = np.pad(lap, 1)
    hb, wb = g.shape[0] // bs, g.shape[1] // bs
    return (lap[:hb * bs, :wb * bs] ** 2).reshape(hb, bs, wb, bs).mean((1, 3)), lap


def cmd_render(a):
    from PIL import Image
    import growth_tree as gt
    t0 = time.perf_counter()
    v = read_ply()
    op = 1 / (1 + np.exp(-np.asarray(v["opacity"], np.float64)))
    keep = np.flatnonzero(op >= 0.05)
    S = cov_of(v, keep)
    cov6 = np.stack([S[:, 0, 0], S[:, 0, 1], S[:, 0, 2], S[:, 1, 1], S[:, 1, 2], S[:, 2, 2]], 1).astype(np.float32)
    smax = np.exp(np.c_[v["scale_0"][keep], v["scale_1"][keep], v["scale_2"][keep]].max(1)).astype(np.float32)
    del S
    scene = SimpleNamespace(pos=np.c_[v["x"][keep], v["y"][keep], v["z"][keep]].astype(np.float64), _s=smax,
                            f_dc=np.c_[v["f_dc_0"][keep], v["f_dc_1"][keep], v["f_dc_2"][keep]].astype(np.float32),
                            op=op[keep].astype(np.float32), cov6=cov6)
    frames = json.load(open(WEB / "frames.json", encoding="utf-8"))["frames"]
    import s17_calib as s17
    w, h, bs = a.w, a.w * 9 // 16, a.block
    picks = [int(x) for x in a.frames.split(",")] if a.frames else list(range(len(frames)))
    res = json.load(open(OUT / "q3_frames.json", encoding="utf-8")) if (OUT / "q3_frames.json").exists() else {}
    blocks = dict(np.load(OUT / "q3_blocks.npz")) if (OUT / "q3_blocks.npz").exists() else {}
    for k in picks:
        if str(k) in res:
            continue
        f = frames[k]
        it = f["camera"]["intrinsics"]
        sc = w / it["width"]
        cam = SimpleNamespace(width=w, height=h, fx=it["fx"] * sc, fy=it["fy"] * sc, cx=it["cx"] * sc, cy=it["cy"] * sc,
                              c2w=s17.atlas_c2w(f))
        t1 = time.perf_counter()
        img, dep = gt.alpha_render(scene, cam, rcap=a.rcap)
        ref = np.asarray(Image.open(WEB / f["image_file"]).convert("RGB").resize((w, h), Image.BOX), np.float64) / 255
        gr, gf = img.mean(2), ref.mean(2)
        cov = np.isfinite(dep)
        lr, _ = lap_var_blocks(gr, bs)
        lf, _ = lap_var_blocks(gf, bs)
        hb, wb = lr.shape
        resid = np.abs(img - ref).mean(2)[:hb * bs, :wb * bs].reshape(hb, bs, wb, bs).mean((1, 3))
        cb = cov[:hb * bs, :wb * bs].reshape(hb, bs, wb, bs).mean((1, 3))
        blocks[f"f{k}_sharp"] = (lr / np.maximum(lf, 1e-6)).astype(np.float32)
        blocks[f"f{k}_resid"] = resid.astype(np.float32)
        blocks[f"f{k}_cov"] = cb.astype(np.float32)
        m = cb > 0.9
        res[str(k)] = {"hfov": round(s17.hfov_of(f), 1), "covered": round(float(cov.mean()), 3),
                       "resid_l1": round(float(resid[m].mean()), 4) if m.any() else None,
                       "sharp_ratio_med": round(float(np.median(lr[m] / np.maximum(lf[m], 1e-6))), 3) if m.any() else None,
                       "lapvar_render": round(float(lr[m].mean()), 6) if m.any() else None,
                       "lapvar_frame": round(float(lf[m].mean()), 6) if m.any() else None,
                       "s": round(time.perf_counter() - t1, 1)}
        if k in (0, 1, 20, 40, 64) or a.save_all:
            SHOW.mkdir(parents=True, exist_ok=True)
            Image.fromarray((np.clip(np.concatenate([ref, img], 1), 0, 1) * 255).astype(np.uint8)).save(
                SHOW / f"q3_f{k:03d}.png")
        print(k, json.dumps(res[str(k)]), flush=True)
        json.dump(res, open(OUT / "q3_frames.json", "w", encoding="utf-8"), indent=1)
        np.savez_compressed(OUT / "q3_blocks.npz", **blocks)
    print(f"render done {time.perf_counter() - t0:.1f} s")


def cmd_q3map(a):
    """Per target: the Q3 block values in its best view (when that frame was rendered)."""
    tz = dict(np.load(OUT / "targets.npz"))
    bl = dict(np.load(OUT / "q3_blocks.npz"))
    tree = json.load(open(TREE, encoding="utf-8"))
    views = vc.view_list(tree)
    T = len(tz["pos"])
    sharp, resid = np.full(T, np.nan), np.full(T, np.nan)
    for k, v in enumerate(views):
        if f"f{k}_sharp" not in bl:
            continue
        m = np.flatnonzero(tz["best"] == k)
        if not len(m):
            continue
        sb, rb, cb = bl[f"f{k}_sharp"], bl[f"f{k}_resid"], bl[f"f{k}_cov"]
        hb, wb = sb.shape
        th = math.tan(math.radians(v["hfov"]) / 2)
        loc = (tz["pos"][m] - v["c"]) @ v["R"]
        z = -loc[:, 2]
        uu = (0.5 + 0.5 * loc[:, 0] / (th * z)) * wb
        vv = (0.5 - 0.5 * loc[:, 1] / (th * H / W * z)) * hb
        bi, bj = np.clip(vv.astype(int), 0, hb - 1), np.clip(uu.astype(int), 0, wb - 1)
        ok = cb[bi, bj] > 0.9
        sharp[m[ok]] = sb[bi, bj][ok]
        resid[m[ok]] = rb[bi, bj][ok]
    np.savez_compressed(OUT / "q3_targets.npz", q3_blur=1 / np.maximum(sharp, 1e-4), q3_resid=resid)
    print(json.dumps({"mapped": int(np.isfinite(sharp).sum()), "sharp_med": float(np.nanmedian(sharp)),
                      "resid_med": float(np.nanmedian(resid))}))


def cmd_law(a):
    """Does the splat follow the frames? log sigma_m ~ log gsd_m (slope 1 = blur set by the best view's pixels);
    blur in best-view frame px (sigma / gsd) against the non-distance factors; blur_px = k / vppd^b; contact sheet."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.inspection import partial_dependence, permutation_importance
    tz = dict(np.load(OUT / "targets.npz"))
    qz = dict(np.load(OUT / "quality.npz"))
    s = tz["seen"] & np.isfinite(qz["blur_m"]) & (qz["blur_m"] > 0)
    lg, ls = np.log(tz["gsd_mm"][s] / 1000), np.log(qz["blur_m"][s])
    rep = {}
    b, k0 = np.polyfit(lg, ls, 1)
    rep["log_sigma_vs_log_gsd"] = {"slope": round(float(b), 3), "r": round(float(np.corrcoef(lg, ls)[0, 1]), 3)}
    for lo, hi in ((0, 10), (10, 30), (30, 1e9)):          # the same slope inside viewer-distance bands
        m = (tz["view_dist"][s] >= lo) & (tz["view_dist"][s] < hi)
        bb = np.polyfit(lg[m], ls[m], 1)[0]
        rep["log_sigma_vs_log_gsd"][f"view_dist {lo}-{hi:g} m"] = round(float(bb), 3)
    lv, lb = np.log(tz["vppd"][s]), np.log(qz["blur_px"][s])
    bv, kv = np.polyfit(lv, lb, 1)
    rep["blur_px_vs_vppd"] = {"exponent": round(float(bv), 3), "k": round(float(np.exp(kv)), 2),
                              "vppd_for_blur_px": {str(t): round(float(np.exp((np.log(t) - kv) / bv)), 1)
                                                   for t in (1, 2, 3, 5)}}
    fpx = qz["blur_m"] / (tz["gsd_mm"] / 1000)             # sigma in best-view frame pixels
    rep["sigma_frame_px"] = {"median": round(float(np.nanmedian(fpx[s])), 2),
                             "iqr": np.round(np.nanpercentile(fpx[s], [25, 75]), 2).tolist()}
    fs = ["gsd_mm", "n_views", "n_good", "par_any", "par_good", "inc", "edge", "theta", "fov", "d_cam", "first",
          "src", "d_src"]
    X = np.c_[[np.asarray(tz[f], np.float64) for f in fs]].T[s]
    y = np.log(fpx[s])
    left = tz["pos"][s, 0] < np.median(tz["pos"][s, 0])
    r2, imp = [], np.zeros(len(fs))
    for trm in (left, ~left):
        est = HistGradientBoostingRegressor(max_iter=200, min_samples_leaf=200, random_state=0).fit(X[trm], y[trm])
        r2.append(round(float(est.score(X[~trm], y[~trm])), 3))
        sub = np.random.default_rng(0).choice(np.flatnonzero(~trm), 15000, replace=False)
        imp += permutation_importance(est, X[sub], y[sub], n_repeats=3, random_state=0).importances_mean
    est = HistGradientBoostingRegressor(max_iter=200, min_samples_leaf=200, random_state=0).fit(X, y)
    sub = np.random.default_rng(1).choice(len(X), 8000, replace=False)
    pdh, tabs = {}, {}
    logx = {"gsd_mm", "d_cam", "d_src"}
    for f in fs:
        tabs[f] = binned(X[:, fs.index(f)], np.exp(y))
        if f in ("fov", "src"):
            continue
        pdr = partial_dependence(est, X[sub], [fs.index(f)], grid_resolution=25, kind="average")
        gx, gy = np.asarray(pdr["grid_values"][0]), np.exp(np.asarray(pdr["average"][0]))
        pdh[f] = halving([[float(u_), 1, float(v_), 0, 0] for u_, v_ in zip(gx, gy)], f in logx)
        pdh[f]["range"] = [round(float(gy.min()), 2), round(float(gy.max()), 2)]
    rep["frame_px_model"] = {"r2_spatial_holdout": r2,
                             "perm_importance": dict(sorted(((f, round(float(v_ / 2), 4)) for f, v_ in zip(fs, imp)),
                                                            key=lambda t: -t[1])),
                             "pd_halving": pdh, "binned": tabs}
    json.dump(rep, open(OUT / "law.json", "w", encoding="utf-8"), indent=1)
    fig, axs = plt.subplots(2, 3, figsize=(15, 8))
    hb = axs[0, 0].hexbin(np.exp(lg) * 1000, np.exp(ls) * 1000, xscale="log", yscale="log", bins="log", gridsize=50)
    xx = np.array([5, 500])
    axs[0, 0].plot(xx, xx * np.median(fpx[s]), "r--", label=f"sigma = {np.median(fpx[s]):.1f} x GSD")
    axs[0, 0].set_xlabel("best-view GSD mm/px")
    axs[0, 0].set_ylabel("splat sigma mm")
    axs[0, 0].set_title(f"slope {b:.2f}")
    axs[0, 0].legend()
    axs[0, 1].hexbin(np.exp(lv), np.exp(lb), xscale="log", yscale="log", bins="log", gridsize=50)
    vv = np.array([0.5, 60])
    axs[0, 1].plot(vv, np.exp(kv) * vv ** bv, "r--", label=f"blur = {np.exp(kv):.0f} / vppd^{-bv:.2f}")
    axs[0, 1].axhline(1, color="w")
    axs[0, 1].set_xlabel("best view: frame px per viewer degree")
    axs[0, 1].set_ylabel("blur, display px (1280/90)")
    axs[0, 1].legend()
    for ax, f in zip(list(axs[0, 2:]) + list(axs[1]), ("n_views", "first", "d_cam", "par_good")):
        rows = tabs[f]
        ax.plot([r[0] for r in rows], [r[2] for r in rows], "o-")
        ax.fill_between([r[0] for r in rows], [r[3] for r in rows], [r[4] for r in rows], alpha=0.2)
        if f in logx:
            ax.set_xscale("log")
        ax.set_xlabel(f)
        ax.set_ylabel("sigma in best-view frame px")
    fig.suptitle(f"mexica: does the splat follow the frames? sigma/GSD model R2 hold-out {r2}")
    fig.tight_layout()
    SHOW.mkdir(parents=True, exist_ok=True)
    fig.savefig(SHOW / "q06_law.png", dpi=90)
    plt.close(fig)
    ims = [Image.open(p).convert("RGB") for p in sorted(SHOW.glob("q0*.png"))]
    tw = 900
    ims = [im.resize((tw, int(im.height * tw / im.width))) for im in ims]
    sheet = Image.new("RGB", (2 * tw, sum(im.height for im in ims[::2]) + 10), "white")
    yy = [0, 0]
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % 2) * tw, yy[i % 2]))
        yy[i % 2] += im.height
    sheet.save(SHOW / "sheet.png")
    print(json.dumps({k: v for k, v in rep.items() if k != "frame_px_model"}),
          json.dumps({k: v for k, v in rep["frame_px_model"].items() if k not in ("binned",)})[:2500])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["targets", "splat", "analyze", "render", "q3map", "law"])
    p.add_argument("--frames", default="")
    p.add_argument("--w", type=int, default=640)
    p.add_argument("--rcap", type=int, default=8)
    p.add_argument("--block", type=int, default=16)
    p.add_argument("--save-all", action="store_true")
    a = p.parse_args()
    {"targets": cmd_targets, "splat": cmd_splat, "analyze": cmd_analyze, "render": cmd_render, "q3map": cmd_q3map, "law": cmd_law}[a.cmd](a)


if __name__ == "__main__":
    main()
