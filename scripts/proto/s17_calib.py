"""S17 calibration (docs/wip/s17-calibration.md): the maintainer's 65-frame web world as the R reference.

  python -X utf8 scripts/proto/s17_calib.py c1 [--web DIR] [--grid G.npz]     same scene? Atlas -> grid transform
  venv:   s17_calib.py spzdump --spz-cache X.npz      SPZ centres + depth samples (zstandard, OpenEXR)
  system: s17_calib.py c1sim --spz-cache X.npz        similarity fit SPZ <-> PLY (scipy), then the depth check
  system: s17_calib.py c1alt --spz-cache X.npz --alt A.ply B.ply   which PLY holds his world (no fit)
  c2 / c3 / c4: his set as a tree.json + R-table, the comparison checks, the pictures (only after C1 chose a
  transform; c4 needs matplotlib, the system Python). Run with PYTHONPATH = this worktree.

Frames (gigasplat/plan/tree_plan.py docstring): raw PLY (x, y, z) -> S15 "current" (x, z, -y) -> corrected
``frame_fix @ current`` (+Z up), the frame of the planner grid. An Atlas frame (web-import work/web/frames.json,
``coordinateSystem`` "rub": camera looks -Z, +Y up) is mapped Atlas world -> raw PLY by a candidate ``T`` and then
by the fixed chain above. C1 checks a candidate by marching a 32 x 18 ray subsample of 8 frames through the grid and
comparing the hit distance with the frame's Atlas depth map at the same pixels.

His images, depth maps and splats are free-tier World Labs output: they are read in place, never copied into the
repository; only numbers derived from them are written (under work/, which git ignores).
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from gigasplat.plan import tree_plan as tp

WEB = Path(r"C:\dev\gigasplat-wt\web-import\work\web")
GRID = Path(r"C:\dev\gigasplat-wt\growth-planner\work\tree\grid_e3841e927e63.npz")
PLY = r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\splats-1.ply"
MEXICA = r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply"   # his world (C1)
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "work" / "s17_calib"
GRID_DIR = OUT / "grid"
M_CUR = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])     # raw PLY -> S15 current: (x, y, z) -> (x, z, -y)
RDF = np.diag([1.0, -1.0, -1.0])                                # OpenCV camera <-> OpenGL / rub camera
NX, NY = 32, 18
TMAX = 300.0
MAXIT = 4000
ACCEPT_ERR, ACCEPT_HIT = 0.10, 0.70


def quat_xyzw(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_frames(web=WEB):
    return json.load(open(Path(web) / "frames.json", encoding="utf-8"))["frames"]


def atlas_c2w(f):
    e = f["camera"]["extrinsics"]
    assert e.get("coordinateSystem", "rub") == "rub", e.get("coordinateSystem")
    m = np.eye(4)
    m[:3, :3] = quat_xyzw(e["quaternion"])
    m[:3, 3] = e["position"]
    return m


def hfov_of(f):
    i = f["camera"]["intrinsics"]
    return math.degrees(2 * math.atan(i["width"] / 2 / i["fx"]))


def read_depth(path):
    import Imath
    import OpenEXR
    f = OpenEXR.InputFile(str(path))
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    ch = next(iter(f.header()["channels"]))
    a = np.frombuffer(f.channel(ch, Imath.PixelType(Imath.PixelType.FLOAT)), np.float32).reshape(h, w)
    return a.astype(np.float64)


def local_rays(f, nx=NX, ny=NY):
    """Pixel centres of an nx x ny subsample, their rub camera-local ray (not normalised) and (row, col)."""
    i = f["camera"]["intrinsics"]
    W, H = i["width"], i["height"]
    u = (np.arange(nx) + 0.5) * W / nx
    v = (np.arange(ny) + 0.5) * H / ny
    U, V = np.meshgrid(u, v)
    U, V = U.ravel(), V.ravel()
    loc = np.c_[(U - i["cx"]) / i["fx"], -(V - i["cy"]) / i["fy"], -np.ones(len(U))]
    return loc, np.minimum(V.astype(int), H - 1), np.minimum(U.astype(int), W - 1)


def raw_to_grid(grid):
    return np.asarray(grid.meta["frame_fix"], np.float64)[:3, :3] @ M_CUR


def march(grid, o, d, tmax=TMAX):
    """Hit distance (m, NaN = none) of unit rays d from o; rays starting outside the grid box enter it first."""
    lo, hi = grid.bounds()
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = 1.0 / np.where(np.abs(d) < 1e-12, 1e-12, d)
    t1, t2 = (lo - o) * inv, (hi - o) * inv
    tn, tf = np.minimum(t1, t2).max(1), np.maximum(t1, t2).min(1)
    ok = (tn <= tf) & (tf > 0)
    t0 = np.maximum(tn, 0.0) + 1e-4
    out = np.full(len(o), np.nan)
    if not ok.any():
        return out
    idx = np.flatnonzero(ok)
    hit, t = grid.march(o[idx] + d[idx] * t0[idx, None], d[idx], tmax=tmax, maxit=MAXIT)
    h = hit >= 0
    out[idx[h]] = t0[idx[h]] + t[h]
    return out


def t_scale(T):
    return float(abs(np.linalg.det(np.asarray(T, np.float64)[:3, :3])) ** (1 / 3))


def view_to_grid(T, camflip, A, c2w_atlas):
    """Atlas c2w (rub) -> (origin, rotation whose columns are the rub camera axes) in the grid frame; ``T`` may be a
    similarity (its scale is taken out of the rotation)."""
    m = T @ c2w_atlas
    return A @ m[:3, 3], A @ (m[:3, :3] / t_scale(T)) @ camflip


def candidates(c2w0):
    """(name, T Atlas world -> raw PLY (4 x 4), camera-local flip)."""
    rots = {"identity": np.eye(3), "rot180X (flip Y,Z)": np.diag([1.0, -1, -1]), "rot180Z": np.diag([-1.0, -1, 1]),
            "rot180Y": np.diag([-1.0, 1, -1]), "y-down (flip Y, mirror)": np.diag([1.0, -1, 1])}
    out = []
    p0 = c2w0[:3, 3]
    for name, Rw in rots.items():
        for tname, t in (("", np.zeros(3)), (" + cam0 at origin", -Rw @ p0)):
            T = np.eye(4)
            T[:3, :3], T[:3, 3] = Rw, t
            out.append((name + tname, T, np.eye(3)))
            if name in ("identity", "rot180X (flip Y,Z)"):
                out.append((name + tname + " + OpenCV camera", T, RDF))
    inv0 = np.linalg.inv(c2w0)
    out.append(("world -> cam0 (rub)", inv0, np.eye(3)))
    R4 = np.eye(4)
    R4[:3, :3] = RDF
    out.append(("world -> cam0 (OpenCV rdf)", R4 @ inv0, np.eye(3)))
    return out


def eval_candidate(grid, A, T, camflip, cams):
    """Pooled and per-camera depth agreement of one candidate over the prepared cameras."""
    rel_r, rel_z, sc_r, n_hit, n_val, per = [], [], [], 0, 0, []
    s = t_scale(T)
    for c in cams:
        o, R = view_to_grid(T, camflip, A, c["c2w"])
        dl = c["loc"] / np.linalg.norm(c["loc"], axis=1)[:, None]
        d = dl @ R.T
        t = march(grid, np.repeat(o[None], len(d), 0), d, tmax=TMAX * s) / s     # in Atlas units
        dep = c["depth"]
        val = np.isfinite(dep) & (dep > 0) & (dep <= TMAX)
        hit = val & np.isfinite(t)
        cz = np.abs(dl[:, 2])
        er = np.abs(t[hit] - dep[hit]) / dep[hit]
        ez = np.abs(t[hit] * cz[hit] - dep[hit]) / dep[hit]
        rel_r.append(er)
        rel_z.append(ez)
        sc_r.append(t[hit] / dep[hit])
        n_hit += int(hit.sum())
        n_val += int(val.sum())
        per.append({"frame": c["n"], "hit": round(float(hit.sum() / max(1, val.sum())), 3),
                    "err_ray": round(float(np.median(er)), 3) if len(er) else None,
                    "err_z": round(float(np.median(ez)), 3) if len(ez) else None})
    er, ez, sc = np.concatenate(rel_r), np.concatenate(rel_z), np.concatenate(sc_r)
    res = {"hit_share": round(n_hit / max(1, n_val), 4), "rays_valid": n_val,
           "err_ray": round(float(np.median(er)), 4) if len(er) else None,
           "err_z": round(float(np.median(ez)), 4) if len(ez) else None,
           "scale_ray": round(float(np.median(sc)), 4) if len(sc) else None, "per_camera": per}
    best = min((x for x in (res["err_ray"], res["err_z"]) if x is not None), default=None)
    res["err"] = best
    res["depth_kind"] = None if best is None else ("ray" if best == res["err_ray"] else "z")
    res["accept"] = bool(best is not None and best <= ACCEPT_ERR and res["hit_share"] >= ACCEPT_HIT)
    return res


def prep_cams(fr, web, picks, nx=NX, ny=NY, cache=None):
    """Depth samples of the picked frames; ``cache`` (an npz written by ``spzdump`` in the venv, which has OpenEXR)
    serves the system Python."""
    z = np.load(cache) if cache and Path(cache).exists() else None
    cams = []
    for k in picks:
        f = fr[k]
        loc, r, c = local_rays(f, nx, ny)
        key = f"d{int(f['n'])}_{nx}x{ny}"
        if z is not None and key in z.files:
            dep = z[key]
        else:
            dep = read_depth(Path(web) / "frames" / f"{int(f['n']):03d}-depth.exr")[r, c]
        cams.append({"n": int(f["n"]), "c2w": atlas_c2w(f), "loc": loc, "depth": dep})
    return cams


def picks_of(fr):
    return np.unique(np.linspace(0, len(fr) - 1, 8).round().astype(int))


def cmd_c1(a):
    grid = tp.load_grid(a.grid)
    A = raw_to_grid(grid)
    fr = load_frames(a.web)
    picks = picks_of(fr)
    cams = prep_cams(fr, a.web, picks)
    rows = []
    cands = candidates(atlas_c2w(fr[0]))
    for s in a.scales or []:        # G2 diagnostic: identity axes, Atlas world scaled by s about its origin
        cands.append((f"identity x {s:g}", np.diag([s, s, s, 1.0]), np.eye(3)))
    for name, T, flip in cands:
        res = eval_candidate(grid, A, T, flip, cams)
        res.update(name=name, T=T.round(6).tolist(), camflip=flip.tolist())
        rows.append(res)
        print(f"{name:48s} hit {res['hit_share']:.3f}  err ray {res['err_ray']}  err z {res['err_z']}  "
              f"scale {res['scale_ray']}  {'ACCEPT' if res['accept'] else ''}", flush=True)
    acc = [r for r in rows if r["accept"]]
    best = min(acc or rows, key=lambda r: (not r["accept"], r["err"] if r["err"] is not None else 9))
    out = {"frames_checked": picks.tolist(), "rays_per_frame": NX * NY, "tmax_m": TMAX,
           "accept_rule": f"median relative depth error <= {ACCEPT_ERR} and hit share >= {ACCEPT_HIT}",
           "grid": str(a.grid), "raw_to_grid": A.tolist(), "chosen": best["name"] if best["accept"] else None,
           "best": best, "candidates": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(a.c1, "w", encoding="utf-8"), indent=1)
    print("chosen:", out["chosen"], "| best:", best["name"], "| per camera:", best["per_camera"])


def cmd_zbuf(a):
    """G2 ceiling: is the Atlas depth consistent with ANY splat cloud of this world? Splat centres (opacity >= 0.3)
    of his own SPZ and of the PLY, Atlas world -> cloud by identity, projected into the 8 C1 frames; per 64 x 36 bin
    the nearest centre's planar depth against the full-resolution Atlas depth at its pixel (median relative error,
    share of bins with a centre). Venv: OpenEXR and zstandard."""
    from gigasplat.geometry.spz import read_spz
    s = read_spz(a.spz)
    keep = np.flatnonzero(1 / (1 + np.exp(-np.asarray(s.logit_opacity, np.float64))) >= 0.3)
    clouds = {"his SPZ": np.asarray(s.pos, np.float64)[keep]}
    del s
    clouds["PLY " + Path(a.ply).name] = ply_xyz(a.ply, 2_000_000)[0]
    fr = load_frames(a.web)
    res = {}
    for nm, Pw in clouds.items():
        er_all, per = [], []
        for k in picks_of(fr):
            f = fr[k]
            i = f["camera"]["intrinsics"]
            W, H = i["width"], i["height"]
            dep = read_depth(Path(a.web) / "frames" / f"{int(f['n']):03d}-depth.exr")
            if dep.shape != (H, W):
                raise SystemExit(f"depth {dep.shape} != image {(H, W)}")
            m = atlas_c2w(f)
            pc = (Pw - m[:3, 3]) @ m[:3, :3]
            z = -pc[:, 2]
            ok = z > 0.05
            U = i["cx"] + i["fx"] * pc[ok, 0] / z[ok]
            V = i["cy"] - i["fy"] * pc[ok, 1] / z[ok]
            z = z[ok]
            inb = (U >= 0) & (U < W) & (V >= 0) & (V < H)
            U, V, z = U[inb].astype(int), V[inb].astype(int), z[inb]
            b = (V * 36 // H) * 64 + (U * 64 // W)
            o = np.lexsort((z, b))
            first = o[np.r_[True, b[o][1:] != b[o][:-1]]]
            d = dep[V[first], U[first]]
            v = np.isfinite(d) & (d > 0) & (d <= TMAX)
            er = np.abs(z[first][v] - d[v]) / d[v]
            er_all.append(er)
            per.append({"frame": int(f["n"]), "bins_with_centre": round(len(first) / (64 * 36), 3),
                        "err_z": round(float(np.median(er)), 3), "ratio": round(float(np.median(z[first][v] / d[v])), 3)})
        er = np.concatenate(er_all)
        res[nm] = {"centres": len(Pw), "err_z_median": round(float(np.median(er)), 4),
                   "share_err_le_0.10": round(float((er <= 0.10).mean()), 4), "per_frame": per}
        print(nm, {k: v for k, v in res[nm].items() if k != "per_frame"}, flush=True)
        print("   ", per, flush=True)
    c1 = json.load(open(a.c1, encoding="utf-8"))
    c1["zbuffer_ceiling"] = {"how": cmd_zbuf.__doc__, "results": res}
    json.dump(c1, open(a.c1, "w", encoding="utf-8"), indent=1)


# ------------------------------------------------------------------------------ G1: the planning grid of his scene
def cmd_grid(a):
    """G1: the grid of ``--ply`` (his scene) the way growth_tree_s16 ``up`` + ``grid`` built grid_e3841e927e63: the
    same loader, GRID_DEFAULTS and build_grid; this scene's own up axis (detect_up) and frame_fix, the check_up gate
    before / after. Writes work/s17_calib/grid/grid_<key>.npz, grid.json and up.json."""
    import time
    sys.path.insert(0, str(REPO / "scripts" / "proto"))
    import growth_tree as gt
    import growth_tree_s16 as s16
    t0 = time.perf_counter()
    h = tp.file_hash(a.ply)
    # his scene is ~2.5 x splats-1 (median radius 52.3 m against 20.4 m): at vox 0.15 / pct 99.5 the grid is 3.5 G
    # voxels, which no 3 GB limit holds; --vox / --pct override GRID_DEFAULTS (the rest stays as for e3841e927e63)
    params = {k: v for k, v in (("vox", a.vox), ("pct", a.pct)) if v is not None}
    key = tp.grid_key(h, params)
    GRID_DIR.mkdir(parents=True, exist_ok=True)
    path = GRID_DIR / f"grid_{key}.npz"
    print(f"ply sha1 {h[:12]}, key {key}, hash {time.perf_counter() - t0:.1f} s", flush=True)
    if path.exists():
        print("cached:", path)
        return
    t = time.perf_counter()
    scene, info = gt.load_scene(Path(a.ply))
    t_load = time.perf_counter() - t
    cur = s16.current_points(scene)
    keep = scene.op > tp.GRID_DEFAULTS["min_opacity"]
    det = tp.detect_up(cur[keep])
    fix = tp.frame_fix_from_up(det["up"])
    R = fix[:3, :3]
    before = tp.check_up(cur[keep], up=[0.0, 0.0, 1.0])
    after = tp.check_up(cur[keep] @ R.T.astype(np.float32), up=[0.0, 0.0, 1.0])
    # independent evidence for up: his 65 camera up vectors (rub +Y), Atlas -> raw PLY identity (C1 c1alt)
    cu = np.array([fix[:3, :3] @ M_CUR @ atlas_c2w(f)[:3, 1] for f in load_frames(a.web)])
    ang = np.degrees(np.arccos(np.clip(cu[:, 2], -1, 1)))
    cam_up = {"assumes": "Atlas world -> raw PLY identity (C1 c1alt NN 2.96 m)", "cameras": len(cu),
              "median_angle_to_up_deg": round(float(np.median(ang)), 2), "max_angle_deg": round(float(ang.max()), 2),
              "share_within_30deg": round(float((ang <= 30).mean()), 4)}
    up = {"ply": str(a.ply), "ply_sha1": h, "scene": info, "load_s": round(t_load, 1), "detect": det,
          "frame_fix": fix.tolist(), "gate_before": before, "gate_after": after, "ground_level": after["ground_level"],
          "his_camera_up": cam_up}
    json.dump(up, open(GRID_DIR / "up.json", "w", encoding="utf-8"), indent=1, default=float)
    print("detect", json.dumps(det, default=float))
    print("gate before:", before["ok"], before["problems"], "| after:", after["ok"], after["problems"], flush=True)
    print("his camera up vs corrected +Z:", cam_up, flush=True)
    if not after["ok"]:
        # the gate's own plane after the turn is then not the ground (it may be a wall): take the ground level of
        # detect_up's plane, turned into the corrected frame
        up["ground_level"] = round(float((R @ np.asarray(det["ground_level_point"]))[2]), 4)
        up["ground_level_source"] = "detect_up plane (check_up failed after frame_fix)"
        json.dump(up, open(GRID_DIR / "up.json", "w", encoding="utf-8"), indent=1, default=float)
        print("NOTE: check_up fails after frame_fix; the grid is built anyway (calibration; the gate result is kept), "
              f"ground level {up['ground_level']} from detect_up's plane", flush=True)
    pos = cur @ R.T.astype(np.float32)
    del cur
    cov = s16.corrected_cov6(scene.cov6, R)
    t = time.perf_counter()
    g = tp.build_grid(pos, cov, scene.op, params=params, ground_level=up["ground_level"],
                      meta={"up": det["up"], "frame_fix": fix.tolist(), "ply": str(a.ply), "ply_sha1": h, "key": key},
                      log=lambda s: print(s, flush=True))
    g.meta["build_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter()
    tp.save_grid(g, path)
    g.meta["save_s"] = round(time.perf_counter() - t, 1)
    json.dump(dict(g.meta, path=str(path), shape=list(g.shape), total_s=round(time.perf_counter() - t0, 1)),
              open(GRID_DIR / "grid.json", "w", encoding="utf-8"), indent=1, default=float)
    print(f"grid {g.shape}, build {g.meta['build_s']} s, saved {path} ({path.stat().st_size / 1e6:.0f} MB); up_check "
          f"{json.dumps({k: g.meta['up_check'].get(k) for k in ('ok', 'up_share', 'deep_share', 'far_up_share', 'plane_share', 'ground_level')})}")


# ------------------------------------------------------------------------------ C1 step 4: similarity SPZ <-> PLY
def ply_xyz(path, k, min_opacity=0.3, seed=0):
    """x, y, z of a binary little-endian 3DGS PLY (memory-mapped), opacity >= min_opacity, k random points."""
    with open(path, "rb") as f:
        head = b""
        while not head.endswith(b"end_header\n"):
            head += f.readline()
    lines = head.decode("ascii").splitlines()
    assert any("binary_little_endian" in s for s in lines), "binary little-endian PLY expected"
    n = next(int(s.split()[2]) for s in lines if s.startswith("element vertex"))
    tmap = {"float": "<f4", "double": "<f8", "uchar": "u1", "int": "<i4", "uint": "<u4", "short": "<i2"}
    dt = np.dtype([(s.split()[2], tmap[s.split()[1]]) for s in lines if s.startswith("property")])
    v = np.memmap(path, dt, "r", offset=len(head), shape=(n,))
    keep = np.flatnonzero(1 / (1 + np.exp(-np.asarray(v["opacity"], np.float64))) >= min_opacity)
    sel = np.sort(np.random.default_rng(seed).choice(keep, min(k, len(keep)), replace=False))
    return np.c_[v["x"][sel], v["y"][sel], v["z"][sel]].astype(np.float64), n


def spz_xyz(path, k, min_opacity=0.3, seed=0, cache=None):
    """SPZ splat centres (opacity >= min_opacity, k random). The SPZ reader needs zstandard (the venv) and the fit
    needs scipy (the system Python): ``spzdump`` in the venv writes ``cache`` (outside the repository) first."""
    if cache and Path(cache).exists():
        z = np.load(cache)
        return z["pos"][:k], int(z["n"])
    from gigasplat.geometry.spz import read_spz
    s = read_spz(path)
    keep = np.flatnonzero(1 / (1 + np.exp(-np.asarray(s.logit_opacity, np.float64))) >= min_opacity)
    sel = np.random.default_rng(seed).choice(keep, min(k, len(keep)), replace=False)
    return np.asarray(s.pos, np.float64)[sel], len(s.pos)


def umeyama(A, B, det_sign=1.0):
    """s, R, t minimising |s R A + t - B|^2 with det R = det_sign."""
    ma, mb = A.mean(0), B.mean(0)
    A0, B0 = A - ma, B - mb
    U, S, Vt = np.linalg.svd(B0.T @ A0 / len(A))
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(U @ Vt)) * det_sign])
    R = U @ D @ Vt
    s = float(np.trace(np.diag(S) @ D) / ((A0 ** 2).sum() / len(A)))
    return s, R, mb - s * R @ ma


def signed_perms():
    import itertools
    out = []
    for p in itertools.permutations(range(3)):
        for sg in itertools.product((1.0, -1.0), repeat=3):
            M = np.zeros((3, 3))
            M[range(3), p] = sg
            out.append(M)
    return out


def icp(src, dst_tree, dst, s, R, t, iters=30, keep_q=70.0):
    for _ in range(iters):
        d, j = dst_tree.query(src @ (s * R).T + t)
        m = d <= np.percentile(d, keep_q)
        s, R, t = umeyama(src[m], dst[j[m]], np.sign(np.linalg.det(R)))
    d, _ = dst_tree.query(src @ (s * R).T + t)
    return s, R, t, float(np.median(d)), float(np.percentile(d, 70))


def backproject(cams, kind):
    """Atlas depth samples -> Atlas-world points; ``kind`` "z" (planar depth) or "ray" (distance along the ray)."""
    P = []
    for c in cams:
        dep = c["depth"]
        ok = np.isfinite(dep) & (dep > 0) & (dep <= TMAX)
        loc = c["loc"][ok]
        loc = loc * dep[ok, None] if kind == "z" else loc / np.linalg.norm(loc, axis=1)[:, None] * dep[ok, None]
        P.append(loc @ c["c2w"][:3, :3].T + c["c2w"][:3, 3])
    return np.concatenate(P)


def cmd_c1sim(a):
    from scipy.spatial import cKDTree
    ply, n_ply = ply_xyz(a.ply, 80000)
    spz, n_spz = spz_xyz(a.spz, 20000, cache=a.spz_cache)
    out = {"ply": str(a.ply), "ply_splats": n_ply, "spz": str(a.spz), "spz_splats": n_spz}
    for name, P in (("ply", ply), ("spz", spz)):
        c = np.median(P, 0)
        out[name + "_stats"] = {"median": c.round(2).tolist(), "p5": np.percentile(P, 5, 0).round(2).tolist(),
                                "p95": np.percentile(P, 95, 0).round(2).tolist(),
                                "median_radius": round(float(np.median(np.linalg.norm(P - c, axis=1))), 3)}
    cp, cs = np.median(ply, 0), np.median(spz, 0)
    s0 = out["ply_stats"]["median_radius"] / out["spz_stats"]["median_radius"]
    tree = cKDTree(ply)
    icp_file = OUT / "c1_icp.json"
    if icp_file.exists():
        fits = json.load(open(icp_file, encoding="utf-8"))
    else:
        fits = []
        for P in signed_perms():
            s, R, t, med, p70 = icp(spz, tree, ply, s0, P, cp - s0 * P @ cs)
            fits.append({"init": P.astype(int).tolist(), "scale": round(s, 5), "det": int(round(np.linalg.det(R))),
                         "median_nn": round(med, 4), "p70_nn": round(p70, 4), "R": R.tolist(), "t": t.tolist()})
        fits.sort(key=lambda f: f["median_nn"])
        json.dump(fits, open(icp_file, "w", encoding="utf-8"))
    best = fits[0]
    out["similarity_fits_top5"] = [{k: f[k] for k in ("init", "scale", "det", "median_nn", "p70_nn")} for f in fits[:5]]
    T_sp = np.eye(4)
    T_sp[:3, :3], T_sp[:3, 3] = best["scale"] * np.asarray(best["R"]), best["t"]
    out["T_spz_to_ply"] = T_sp.tolist()
    # SPZ <-> Atlas world: Atlas depth back-projections against the SPZ points
    fr = load_frames(a.web)
    cams = prep_cams(fr, a.web, picks_of(fr), 64, 36, cache=a.spz_cache)
    stree = cKDTree(spz)
    sa = {}
    for kind in ("z", "ray"):
        Q = backproject(cams, kind)
        for nm, M in (("identity", np.eye(3)), ("rot180X", np.diag([1.0, -1, -1]))):
            sa[f"{kind} {nm}"] = round(float(np.median(stree.query(Q @ M.T)[0])), 4)
    out["atlas_to_spz_median_nn"] = sa
    key = min(sa, key=sa.get)
    T_as = np.eye(4)
    if key.endswith("rot180X"):
        T_as[:3, :3] = np.diag([1.0, -1, -1])
    out["atlas_to_spz"] = key
    T = T_sp @ T_as
    # direct check, independent of the SPZ: Atlas back-projections vs the PLY under T
    Q = backproject(cams, key.split()[0])
    out["atlas_to_ply_median_nn"] = round(float(np.median(tree.query(Q @ T[:3, :3].T + T[:3, 3])[0])), 4)
    grid = tp.load_grid(a.grid)
    A = raw_to_grid(grid)
    res = eval_candidate(grid, A, T, np.eye(3), prep_cams(fr, a.web, picks_of(fr), cache=a.spz_cache))
    res.update(name="similarity SPZ->PLY @ Atlas->SPZ", T=T.round(6).tolist())
    out["depth_check"] = res
    c1 = json.load(open(OUT / "c1.json", encoding="utf-8"))
    c1["similarity"] = out
    if res["accept"]:
        c1["chosen"], c1["best"] = res["name"], res
    json.dump(c1, open(OUT / "c1.json", "w", encoding="utf-8"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "depth_check"}, indent=None)[:2500])
    print("depth check:", {k: res[k] for k in ("hit_share", "err_ray", "err_z", "scale_ray", "accept")})
    print("per camera:", res["per_camera"])


def cmd_c1alt(a):
    """Which PLY is his world: Atlas depth back-projections (8 frames, 64 x 36, planar depth) against each PLY's
    points under the axis candidates, scale 1, no fit (system Python: scipy; depth from the spzdump cache)."""
    from scipy.spatial import cKDTree
    fr = load_frames(a.web)
    Q = backproject(prep_cams(fr, a.web, picks_of(fr), 64, 36, cache=a.spz_cache), "z")
    rots = {"identity": np.eye(3), "rot180X (y-down)": np.diag([1.0, -1, -1]), "rot180Z": np.diag([-1.0, -1, 1]),
            "flipY": np.diag([1.0, -1, 1])}
    res = {}
    for p in a.alt:
        P, n = ply_xyz(p, 80000)
        tr_ = cKDTree(P)
        res[p] = {"splats": n, "median_radius": round(float(np.median(np.linalg.norm(P - np.median(P, 0), axis=1))), 2),
                  "median_nn_m": {k: round(float(np.median(tr_.query(Q @ M.T)[0])), 3) for k, M in rots.items()}}
        print(Path(p).name, res[p], flush=True)
    c1 = json.load(open(OUT / "c1.json", encoding="utf-8"))
    c1["which_ply"] = {"how": cmd_c1alt.__doc__, "atlas_points": len(Q), "results": res}
    json.dump(c1, open(OUT / "c1.json", "w", encoding="utf-8"), indent=1)


# ------------------------------------------------------------------------------------------ C2 his set as a plan
B120 = Path(r"C:\dev\gigasplat-wt\growth-planner\work\tree_s17_b120\tree.json")
S17 = Path(r"C:\dev\gigasplat-wt\growth-planner\work\tree_s17\tree.json")


def chosen_transform(path=OUT / "c1.json"):
    c1 = json.load(open(path, encoding="utf-8"))
    if not c1.get("chosen"):
        raise SystemExit("C1 chose no transform: not the same scene, C2-C4 do not apply")
    b = c1["best"]
    return np.asarray(b["T"], np.float64), np.asarray(b.get("camflip", np.eye(3)), np.float64), b["name"]


def order_source(fr, web):
    """His generation order: the operation times of index.json (frames.json maps every frame to its operation)."""
    ix = {o["id"]: o for o in json.load(open(Path(web) / "index.json", encoding="utf-8"))}
    t = [ix[f["op"]]["createdAtSecs"] if f["op"] in ix else None for f in fr]
    if all(x is not None for x in t):
        order = sorted(range(len(fr)), key=lambda k: (t[k], k))
        ops = len({f["op"] for f in fr})
        return order, {"source": "index.json operation times (createdAtSecs) via frames.json op ids",
                       "same_as_frame_index": order == list(range(len(fr))), "operations": ops,
                       "frames_per_operation": len(fr) / ops}
    return list(range(len(fr))), {"source": "frame index (operation times missing)"}


def his_tree(grid, fr, web, T, camflip, settings):
    from gigasplat.plan.tree_order import geo_field
    order, osrc = order_source(fr, web)
    A = raw_to_grid(grid)
    S = tp.normalize_settings(settings)
    fr = [fr[k] for k in order]
    ops = []
    for f in fr:
        if f["op"] not in ops:
            ops.append(f["op"])
    gen_of = {op: i + 1 for i, op in enumerate(ops)}
    poses = [view_to_grid(T, camflip, A, atlas_c2w(f)) for f in fr]
    P = np.array([p[0] for p in poses])
    field, geo_src = geo_from(grid, P[0], S)
    geo = field.at(P)
    hag = P[:, 2] - grid.walk_at(P)
    gnd = P[:, 2] - grid.ground_below(P)
    clr = grid.clearance(P, cap=S["clearance_m"] + 0.25)
    nodes, views, gens = [], [], {}
    for k, f in enumerate(fr):
        o, R = poses[k]
        fov = round(hfov_of(f), 3)
        g = gen_of[f["op"]]
        parent = None if k == 0 else f"W{int(fr[int(np.argmin(np.linalg.norm(P[:k] - o, axis=1)))]['n']):02d}"
        h = float(hag[k]) if np.isfinite(hag[k]) else float(gnd[k]) if np.isfinite(gnd[k]) else None
        tier = 0 if h is None or h < 2 * S["cam_height"] - 1e-6 else int(round(math.log2(h / S["cam_height"])))
        nid = f"W{int(f['n']):02d}"
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = R, o
        gd = round(float(geo[k]), 3) if np.isfinite(geo[k]) else None
        nodes.append({"id": nid, "parent": parent, "position": o.round(6).tolist(), "forward": (-R[:, 2]).round(6).tolist(),
                      "fov_h_deg": fov, "height_above_ground": None if h is None else round(h, 3),
                      "height_above_walkable": round(float(hag[k]), 3) if np.isfinite(hag[k]) else None,
                      "height_above_surface_below": round(float(gnd[k]), 3) if np.isfinite(gnd[k]) else None,
                      "clearance": round(float(clr[k]), 3), "tier": tier, "gen": g, "geo_dist": gd, "frame": int(f["n"])})
        views.append({"id": nid + "-F", "node": nid, "dir": "F", "order": k + 1, "c2w": c2w.round(7).tolist(),
                      "fov_h_deg": fov, "w": f["camera"]["intrinsics"]["width"], "h": f["camera"]["intrinsics"]["height"],
                      "gen": g, "request": 1, "gen_k": 1, "round": 0, "tier": tier, "geo_dist": gd,
                      "pitch_deg": round(math.degrees(math.asin(float(np.clip(-R[2, 2], -1, 1)))), 2),
                      "frame": int(f["n"]), "op": f["op"], "time": f["time"], "ctx_frames": len(f.get("ctx") or [])})
        gens.setdefault(g, []).append(nid + "-F")
    return {"version": tp.VERSION, "frame": "corrected (+Z up) = frame_fix @ S15 Blender frame",
            "source": "the maintainer's web world (web-import work/web/frames.json), mapped by C1",
            "order_source": osrc, "up": grid.meta.get("up"), "frame_fix": grid.meta.get("frame_fix"),
            "settings": settings, "nodes": nodes, "views": views,
            "generations": [{"gen": g, "band": g, "round": 0, "requests": [v]} for g, v in sorted(gens.items())],
            "grid": {"path": str(grid.meta.get("path", GRID)), "key": grid.meta.get("key")},
            "geo_source": geo_src, "_field": field}


def geo_from(grid, p, S):
    """The geodesic field (tree_order.geo_field) from ``p``; when ``p`` is outside the walkable band (his cameras on
    the mexica bridge stand 10-60 m over the walk map, which is the valley floor), from the walkable point under it
    at cam_height. Returns (field, {"source", "point"})."""
    from gigasplat.plan.tree_order import geo_field
    try:
        return geo_field(grid, p, S), {"source": "his first camera", "point": np.round(p, 3).tolist()}
    except ValueError as e:
        q = np.array([p[0], p[1], float(grid.walk_at(np.asarray(p)[None])[0]) + S["cam_height"]])
        return geo_field(grid, q, S), {"source": f"walk map under his first camera + cam_height ({e})",
                                       "point": np.round(q, 3).tolist()}


def per_view(tree, grid):
    """Coverage of the lattice-visible cells along the order and the known share of each view at its turn (the R5
    and R4 definitions of tree_requirements, kept per view)."""
    from gigasplat.plan import photogrammetry as pg
    from gigasplat.plan import tree_requirements as tr
    S = tp.normalize_settings(tree.get("settings") or {})
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    C = [np.asarray(v["c2w"], np.float64) for v in gen]
    cell, valid, _, _ = pg.cast_views(grid, np.array([c[:3, 3] for c in C]), [c[:3, :3] for c in C],
                                      [float(v["fov_h_deg"]) for v in gen], S["max_dist"], S["max_incidence"])
    LV = tr.lattice_visible(grid, S)
    seen, cov = np.zeros(len(grid.surf), bool), np.zeros(len(grid.surf), bool)
    known, curve = [], []
    for k in range(len(gen)):
        c = cell[k]
        h = c >= 0
        known.append(1.0 if k == 0 or h.mean() < tr.SKY_HITS else float(seen[c[h]].mean()))
        seen[c[h]] = True
        cc = np.unique(c[valid[k] & h])
        cov[cc[LV[cc]]] = True
        curve.append(float(cov.sum() / max(1, LV.sum())))
    return np.round(curve, 4).tolist(), np.round(known, 3).tolist()


def check_tree(tree, grid, label):
    from gigasplat.plan import tree_requirements as tr
    rep = tr.check_requirements(tree, grid, field=tree.get("_field"))
    curve, known = per_view(tree, grid)
    rep["coverage_curve"], rep["known_per_view"] = curve, known
    print(f"{label}: failed {rep['failed']} ({rep['check_s']} s)", flush=True)
    return rep


def cmd_c2(a):
    from gigasplat.plan import tree_requirements as tr
    T, flip, name = chosen_transform(a.c1)
    grid = tp.load_grid(a.grid)
    grid.meta["path"] = str(Path(a.grid).resolve())
    fr = load_frames(a.web)
    S = dict(json.load(open(B120, encoding="utf-8"))["settings"], max_views=0)
    out = OUT / "web65"
    out.mkdir(parents=True, exist_ok=True)
    tree = his_tree(grid, fr, a.web, T, flip, S)
    tree["transform"] = name
    json.dump({k: v for k, v in tree.items() if k != "_field"}, open(out / "tree.json", "w", encoding="utf-8"), indent=1)
    rep = check_tree(tree, grid, "web65 (planner max_dist)")
    rep["geo_source"] = tree["geo_source"]
    P = np.array([n["position"] for n in tree["nodes"]])
    F = np.array([n["forward"] for n in tree["nodes"]])
    rep["his"] = {"order_source": tree["order_source"], "camera_set": tr.camera_set_stats(P, F, [0, 0, 1.0]),
                  "height_above_ground": [n["height_above_ground"] for n in tree["nodes"]],
                  "height_above_walkable": [n["height_above_walkable"] for n in tree["nodes"]],
                  "height_above_surface_below": [n["height_above_surface_below"] for n in tree["nodes"]],
                  "pitch_deg": [v["pitch_deg"] for v in tree["views"]], "fov_h_deg": [v["fov_h_deg"] for v in tree["views"]]}
    json.dump(rep, open(out / "requirements.json", "w", encoding="utf-8"), indent=1, default=str)
    # his views reach far beyond the planner's 20 m ray cap; the same check with a reach that fits his heights
    tree2 = dict(tree, settings=dict(S, max_dist=a.his_dist))
    rep2 = check_tree(tree2, grid, f"web65 (max_dist {a.his_dist:g})")
    json.dump(rep2, open(out / f"requirements_d{int(a.his_dist)}.json", "w", encoding="utf-8"), indent=1, default=str)
    print(tr.table(rep))
    print("max_dist", a.his_dist, "->", tr.table(rep2).splitlines()[2:], sep="\n")
    print(json.dumps(rep["measures"]))
    print(json.dumps({k: v for k, v in rep["his"].items() if k in ("order_source", "camera_set")}))


def cmd_c3(a):
    grid = tp.load_grid(a.grid)
    grid.meta["path"] = str(Path(a.grid).resolve())
    for lab, path in (("b120", B120), ("s17", S17)):
        tree = json.load(open(path, encoding="utf-8"))
        assert tree["grid"]["key"] == grid.meta["key"], (lab, tree["grid"]["key"])
        rep = check_tree(tree, grid, lab)
        json.dump(rep, open(OUT / f"requirements_{lab}.json", "w", encoding="utf-8"), indent=1, default=str)


# ------------------------------------------------------------------------------------------------ C4 pictures
def cmd_c4(a):
    """Top view of his cameras by order (numbers = order, arrows = view direction) over the ground height map, and a
    side view of their heights above the walkable ground against the XY distance from his first camera; our b120
    stations in grey for scale. Matplotlib: the system Python."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    grid = tp.load_grid(a.grid)
    t = json.load(open(OUT / "web65" / "tree.json", encoding="utf-8"))
    b = json.load(open(B120, encoding="utf-8"))
    P = np.array([n["position"] for n in t["nodes"]])
    F = np.array([n["forward"] for n in t["nodes"]])
    order = np.array([v["order"] for v in t["views"]])
    if a.ours:
        b = json.load(open(a.ours, encoding="utf-8"))
    blab = Path(a.ours).parent.name if a.ours else "b120"
    bst = {v["node"] for v in b["views"] if v.get("order")}
    BP = np.array([n["position"] for n in b["nodes"] if n["id"] in bst]).reshape(-1, 3)
    if (b.get("grid") or {}).get("key") != grid.meta.get("key"):
        BP = np.zeros((0, 3))           # ours on another scene: nothing to draw for scale
    BP_all = np.r_[P, BP]
    show = OUT / "show"
    show.mkdir(parents=True, exist_ok=True)
    lo, hi = grid.bounds()
    cmap = plt.get_cmap("turbo")
    col = cmap((order - 1) / max(1, order.max() - 1))
    fig, ax = plt.subplots(figsize=(13, 11))
    ax.imshow(grid.ground.T, origin="lower", extent=(lo[0], hi[0], lo[1], hi[1]), cmap="Greys_r", alpha=0.75)
    if len(BP):
        ax.scatter(BP[:, 0], BP[:, 1], s=10, c="#9a9a9a", marker="s", label=f"our {blab} stations ({len(BP)})")
    ax.plot(P[:, 0], P[:, 1], "-", color="k", lw=0.5, alpha=0.4)
    ax.quiver(P[:, 0], P[:, 1], F[:, 0], F[:, 1], color=col, scale=28, width=0.003)
    ax.scatter(P[:, 0], P[:, 1], s=55, c=col, edgecolors="k", linewidths=0.6, zorder=3,
               label=f"his web world, {len(P)} views")
    for p, o in zip(P, order):
        ax.annotate(str(o), (p[0], p[1]), xytext=(4, 4), textcoords="offset points", fontsize=8, weight="bold")
    pad = 15
    ax.set_xlim(BP_all[:, 0].min() - pad, BP_all[:, 0].max() + pad)
    ax.set_ylim(BP_all[:, 1].min() - pad, BP_all[:, 1].max() + pad)
    ax.set_aspect("equal")
    ax.set_xlabel("x, m (grid frame)")
    ax.set_ylabel("y, m")
    ax.set_title("His 65 Atlas views from above: colour and number = generation order (blue first, red last); "
                 "arrows = view direction", fontsize=10)
    ax.legend(loc="lower right")
    fig.colorbar(plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(1, order.max())), ax=ax, shrink=0.6,
                 label="order")
    fig.tight_layout()
    fig.savefig(show / "web65_top.png", dpi=110)
    plt.close(fig)
    h = np.array([np.nan if n["height_above_ground"] is None else n["height_above_ground"] for n in t["nodes"]])
    d = np.linalg.norm(P[:, :2] - P[0, :2], axis=1)
    fig, ax = plt.subplots(figsize=(13, 6.5))
    if len(BP):
        bh = BP[:, 2] - grid.walk_at(BP)
        bd = np.linalg.norm(BP[:, :2] - P[0, :2], axis=1)
        ax.scatter(bd, bh, s=12, c="#9a9a9a", marker="s", label=f"our {blab} stations ({len(BP)})")
    ax.scatter(d, h, s=55, c=col, edgecolors="k", linewidths=0.6, zorder=3, label="his views")
    for x, y, o in zip(d, h, order):
        ax.annotate(str(o), (x, y), xytext=(4, 3), textcoords="offset points", fontsize=8, weight="bold")
    for y in (1.6, 3.2, 6.4, 12.8, 25.6, 51.2):
        ax.axhline(y, color="#cccccc", lw=0.7, zorder=0)
        ax.text(ax.get_xlim()[0] if False else 0, y, f" {y:g} m", va="bottom", fontsize=7, color="#888888")
    ax.set_xlabel("XY distance from his first view, m")
    ax.set_ylabel("height above the walkable ground, m")
    ax.set_title("Heights above the walkable ground (grey lines: the E6 layer heights 1.6 x 2^k); colour and number = "
                 "his order", fontsize=10)
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(show / "web65_side.png", dpi=110)
    plt.close(fig)
    print("wrote", show / "web65_top.png", show / "web65_side.png")


# --------------------------------------------------------------------------- G4: our planner on his scene, G3 table
def cmd_g4(a):
    """G4: ``tree_plan.plan(method="mould")`` of this worktree (S17c level) on his grid, trunk = his frame 0 pose
    (his first photo, mapped by the C1 transform), settings of growth-planner work/tree_s17 (read-only); uncapped
    -> ours_mexica, max_views 65 -> ours_mexica_b65; then check_requirements and the per-view curves."""
    import subprocess
    import time
    T, flip, name = chosen_transform(a.c1)
    grid = tp.load_grid(a.grid)
    grid.meta["path"] = str(Path(a.grid).resolve())
    fr = load_frames(a.web)
    f0 = next(f for f in fr if int(f["n"]) == 0)
    o, R = view_to_grid(T, flip, raw_to_grid(grid), atlas_c2w(f0))
    c2w = np.eye(4)
    c2w[:3, :3], c2w[:3, 3] = R, o
    photo = {"c2w": c2w.tolist(), "hfov": hfov_of(f0)}
    S0 = json.load(open(S17.parent / "settings.json", encoding="utf-8"))
    rev = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                         text=True).stdout.strip()
    for tag, mv in (("ours_mexica", 0), ("ours_mexica_b65", 65)):
        if a.only and tag not in a.only:
            continue
        out = OUT / tag
        out.mkdir(parents=True, exist_ok=True)
        S = tp.normalize_settings(dict(S0, max_views=mv, growth="mould"))
        st = {}
        t = time.perf_counter()
        tree = tp.plan(grid, S, photo, state=st, method="mould")
        t_plan = time.perf_counter() - t
        tree["photo"] = {"file": f"his web frame {f0['n']} (first photo)", "c2w": np.round(c2w, 7).tolist(),
                         "hfov": photo["hfov"], "transform": name}
        tree["grid"] = {"path": grid.meta["path"], "key": grid.meta.get("key"), "shape": list(grid.shape),
                        "vox": grid.vox, "reachable_cells": grid.n_reach, "format": grid.meta.get("format")}
        tree["ply"] = str(grid.meta.get("ply"))
        tree["code"] = f"s17-calib worktree {rev} (S17c level), settings of growth-planner work/tree_s17, max_views {mv}"
        json.dump(tree, open(out / "tree.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=float)
        json.dump(S, open(out / "settings.json", "w", encoding="utf-8"), indent=1)
        gv = sum(1 for v in tree["views"] if v.get("order"))
        print(f"{tag}: plan {t_plan:.1f} s, views {gv}, nodes {len(tree['nodes'])}, coverage {tree.get('coverage_total')}"
              f" of {tree.get('reachable_cells')}, stop {tree.get('stop_reason')}", flush=True)
        rep = check_tree(tree, grid, tag)
        rep["plan_s"] = round(t_plan, 1)
        json.dump(rep, open(out / "requirements.json", "w", encoding="utf-8"), indent=1, default=str)


def _rv(rep, R, k):
    r = next((x for x in rep["rows"] if x["R"] == R), None)
    return None if r is None else r["value"].get(k)


TABLE_ROWS = [
    ("views", lambda r: r["measures"]["views"]), ("stations", lambda r: r["measures"]["stations"]),
    ("coverage of lattice-visible (R5)", lambda r: _rv(r, "R5", "coverage_lattice_visible")),
    ("views for 0.5", lambda r: r["measures"]["views_for_0.5"]),
    ("views for 0.8", lambda r: r["measures"]["views_for_0.8"]),
    ("R3 visible close pairs / gen gap > 1", lambda r: f"{_rv(r, 'R3', 'visible_pairs_closer_than_r')} / "
                                                     f"{_rv(r, 'R3', 'gen_gap_gt_1')}"),
    ("R4 known min / median / p10", lambda r: f"{_rv(r, 'R4', 'min_known')} / {_rv(r, 'R4', 'median_known')} / "
                                              f"{_rv(r, 'R4', 'p10_known')}"),
    ("R4 views < 0.25 / < 0.5", lambda r: f"{_rv(r, 'R4', 'views_below_gate')} / "
                                          f"{_rv(r, 'R4', 'views_below_half_known')}"),
    ("R7 CV NN/b / min NN/b", lambda r: f"{_rv(r, 'R7', 'cv_nn_over_b')} / {_rv(r, 'R7', 'min_nn_over_b')}"),
    ("R7 pairs < b/2 / max views per station", lambda r: f"{_rv(r, 'R7', 'visible_pairs_closer_than_half_b')} / "
                                                         f"{_rv(r, 'R7', 'max_views_per_station')}"),
    ("R8 tops from above / aerial views", lambda r: f"{_rv(r, 'R8', 'tops_seen_from_above')} / "
                                                    f"{_rv(r, 'R8', 'aerial_views')}"),
    ("R9 share R >= 2 / median R", lambda r: f"{_rv(r, 'R9', 'covered_with_R_ge_2')} / {_rv(r, 'R9', 'median_R')}"),
    ("R9 consecutive overlap >= 0.3 share / median",
     lambda r: f"{_rv(r, 'R9', 'consecutive_overlap_ge_0.3')} / {_rv(r, 'R9', 'consecutive_overlap_median')}"),
    ("pitch mix", lambda r: r["measures"]["pitch_mix"]), ("failed", lambda r: " ".join(r["failed"]) or "none"),
]


def cmd_table(a):
    """Markdown tables from the requirement files: C3 (his 65 vs our splats-1 plans: shares and R values only, the
    scenes differ) and G4 (his 65 vs ours on his scene)."""
    cols = {"his 65 (d20)": OUT / "web65" / "requirements.json",
            f"his 65 (d{int(a.his_dist)})": OUT / "web65" / f"requirements_d{int(a.his_dist)}.json",
            "ours b65, his scene": OUT / "ours_mexica_b65" / "requirements.json",
            "ours uncapped, his scene": OUT / "ours_mexica" / "requirements.json",
            "b120, splats-1": OUT / "requirements_b120.json", "s17 uncapped, splats-1": OUT / "requirements_s17.json"}
    reps = {k: json.load(open(p, encoding="utf-8")) for k, p in cols.items() if Path(p).exists()}
    lines = ["| value | " + " | ".join(reps) + " |", "|---|" + "---|" * len(reps)]
    for lab, f in TABLE_ROWS:
        cells = []
        for r in reps.values():
            try:
                v = f(r)
            except (KeyError, TypeError, StopIteration):
                v = None
            cells.append(json.dumps(v).replace("|", "/") if isinstance(v, dict) else str(v))
        lines.append(f"| {lab} | " + " | ".join(cells) + " |")
    txt = "\n".join(lines)
    (OUT / "table.md").write_text(txt + "\n", encoding="utf-8")
    print(txt)


# --------------------------------------------------------- M1-M6: v2b viewer coverage (lead decision after G1-G3)
VIEW_DIR = OUT / "viewer"
WEB65 = OUT / "web65" / "tree.json"


def _trunk(tree):
    """The first generated view's node (his frame 0; our N0)."""
    v = min((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    node = next(n for n in tree["nodes"] if n["id"] == v["node"])
    return np.asarray(node["position"], np.float64), node["id"]


def _zone_file(tag):
    return VIEW_DIR / f"zone_{tag}.npz"


def cmd_m1(a):
    """M1: the viewer zone flood-filled from the trunk's ground column; where his (or our) cameras stand over it."""
    from gigasplat.plan import viewer_cover as vc
    grid = tp.load_grid(a.grid)
    tree = json.load(open(a.tree, encoding="utf-8"))
    S = tp.normalize_settings(tree.get("settings") or {})
    trunk, nid = _trunk(tree)
    Z, st = vc.viewer_zone(grid, trunk)
    st["trunk_node"] = nid
    VIEW_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(_zone_file(a.tag), Z=Z)
    ii, jj = np.nonzero(np.isfinite(Z))
    xy = grid.origin[:2] + (np.c_[ii, jj] + 0.5) * grid.vox
    P = np.array([v["c"] for v in vc.view_list(tree)])
    k = np.array([int(np.argmin(np.linalg.norm(xy - p[:2], axis=1))) for p in P])
    dxy = np.linalg.norm(xy[k] - P[:, :2], axis=1)
    h = P[:, 2] - Z[ii[k], jj[k]]
    near = dxy <= 2.0
    st["cameras"] = {"n": int(len(P)), "xy_dist_to_zone_m_min_med_max": np.round(np.percentile(dxy, [0, 50, 100]), 2).tolist(),
                     "within_2m": int(near.sum()), "within_5m": int((dxy <= 5.0).sum()),
                     "height_over_zone_m_min_med_max_within_2m": np.round(np.percentile(h[near], [0, 50, 100]), 2).tolist()
                     if near.any() else None, "inside_occupied": int(grid.occupied(P).sum())}
    vps, tier = vc.zone_viewpoints(grid, Z, tiers_up=S["tiers_up"], cam_height=S["cam_height"])
    st["viewpoints"] = {"tiers_up": S["tiers_up"], "eye": int((tier == 0).sum()), "all": int(len(vps))}
    json.dump(st, open(VIEW_DIR / f"zone_{a.tag}.json", "w", encoding="utf-8"), indent=1)
    print(json.dumps(st))


def cmd_cover(a):
    """M3 / M4: v2b viewer coverage of a tree's generated views in their order, test viewpoints over the M1 zone."""
    import time
    from gigasplat.plan import viewer_cover as vc
    grid = tp.load_grid(a.grid)
    tree = json.load(open(a.tree, encoding="utf-8"))
    S = tp.normalize_settings(tree.get("settings") or {})
    Z = np.load(_zone_file(a.tag))["Z"]
    views = vc.view_list(tree)
    sfx = "" if a.need_factor == 1 else f"_n{a.need_factor:g}"
    out = {"tree": str(a.tree), "grid": str(a.grid), "views": len(views), "need_factor": a.need_factor,
           "need": {"alpha": vc.ALPHA, "g_min_mm": vc.G_MIN_MM, "base_mm": vc.BASE_MM, "octaves": vc.HOLE_OCTAVES},
           "view_centres_inside_occupied": int(grid.occupied(np.array([v["c"] for v in views])).sum())}
    for tu in a.tiers:
        t0 = time.perf_counter()
        vps, tier = vc.zone_viewpoints(grid, Z, tiers_up=tu, cam_height=S["cam_height"])
        tg = vc.Targets(grid, vps, tier)
        tg.need = tg.need * a.need_factor
        t1 = time.perf_counter()
        sample = None
        if a.max_targets and len(tg) > a.max_targets:
            sample = np.sort(np.random.default_rng(0).choice(len(tg), a.max_targets, replace=False))
        rep, cov, pair = vc.evaluate(grid, tg, views, sample)
        rep.update(viewpoints=int(len(tg.vps)), dropped_enclosed=tg.dropped_enclosed, targets_all=int(len(tg)),
                   sampled=None if sample is None else int(len(sample)), rays=tg.rays,
                   seconds={"targets": round(t1 - t0, 1), "cover": round(time.perf_counter() - t1, 1)})
        rep["diagnosis"] = vc.diagnose(tg, views, cov, sample)
        out[f"tiers{tu}"] = rep
        np.savez_compressed(VIEW_DIR / f"cover_{a.tag}{sfx}_t{tu}.npz", pos=tg.pos.astype(np.float32), weight=tg.weight,
                            covered=cov, pair=pair, up=tg.normal @ vc.UP > vc.TOP_COS, vps=tg.vps, tier=tg.tier,
                            sample=np.zeros(0, np.int64) if sample is None else sample)
        print(f"tiers {tu}:", json.dumps({k: v for k, v in rep.items() if k != "curve"}), flush=True)
    json.dump(out, open(VIEW_DIR / f"cover_{a.tag}{sfx}.json", "w", encoding="utf-8"), indent=1)


def cmd_show(a):
    """M6 pictures (system Python, matplotlib): the zone with the cameras, and covered / uncovered targets, from above."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from gigasplat.plan import viewer_cover as vc
    grid = tp.load_grid(a.grid)
    tree = json.load(open(a.tree, encoding="utf-8"))
    views = vc.view_list(tree)
    P = np.array([v["c"] for v in views])
    F = np.array([-v["R"][:, 2] for v in views])
    Z = np.load(_zone_file(a.tag))["Z"]
    c = np.load(VIEW_DIR / f"cover_{a.tag}_t{a.tier}.npz")
    lo, hi = grid.bounds()
    ext = (lo[0], hi[0], lo[1], hi[1])
    ii, jj = np.nonzero(np.isfinite(Z))
    zx, zy = lo[0] + (ii + 0.5) * grid.vox, lo[1] + (jj + 0.5) * grid.vox
    X = np.r_[zx, P[:, 0]]
    Y = np.r_[zy, P[:, 1]]
    lim = ((X.min() - 10, X.max() + 10), (Y.min() - 10, Y.max() + 10))
    col = plt.get_cmap("turbo")(np.linspace(0, 1, len(P)))
    show = OUT / "show"
    show.mkdir(parents=True, exist_ok=True)
    rep = json.load(open(VIEW_DIR / f"cover_{a.tag}.json", encoding="utf-8"))[f"tiers{a.tier}"]

    def cams(ax, numbers=True):
        ax.quiver(P[:, 0], P[:, 1], F[:, 0], F[:, 1], color=col, scale=30, width=0.003)
        ax.scatter(P[:, 0], P[:, 1], s=40, c=col, edgecolors="k", linewidths=0.6, zorder=3,
                   label=f"{a.label}: {len(P)} views (colour = order)")
        if numbers and len(P) <= 150:
            for k, p in enumerate(P):
                ax.annotate(str(k + 1), (p[0], p[1]), xytext=(3, 3), textcoords="offset points", fontsize=7)

    fig, ax = plt.subplots(figsize=(13, 11))
    ax.imshow(grid.ground.T, origin="lower", extent=ext, cmap="Greys_r", alpha=0.55)
    im = ax.imshow(np.ma.masked_invalid(Z.T), origin="lower", extent=ext, cmap="viridis")
    fig.colorbar(im, ax=ax, shrink=0.6, label="zone height z, m")
    vp = c["vps"][c["tier"] == 0]
    ax.scatter(vp[:, 0], vp[:, 1], s=14, marker="x", c="w", linewidths=0.8, label=f"test viewpoints at eye height ({len(vp)})")
    cams(ax)
    ax.set_xlim(*lim[0])
    ax.set_ylim(*lim[1])
    ax.set_aspect("equal")
    ax.legend(loc="lower right", fontsize=8)
    ax.set_title(f"Viewer zone flood-filled from the trunk's ground column (coloured by height; grey = all ground), "
                 f"{a.label}", fontsize=10)
    fig.tight_layout()
    fig.savefig(show / f"viewer_zone_{a.tag}.png", dpi=110)
    plt.close(fig)

    pos, w, cov = c["pos"], c["weight"], c["covered"]
    keep = np.ones(len(pos), bool) if not len(c["sample"]) else np.isin(np.arange(len(pos)), c["sample"])
    b = 1.0
    xe = np.arange(lim[0][0], lim[0][1] + b, b)
    ye = np.arange(lim[1][0], lim[1][1] + b, b)
    Ht, _, _ = np.histogram2d(pos[keep, 0], pos[keep, 1], [xe, ye], weights=w[keep])
    Hc, _, _ = np.histogram2d(pos[keep & cov, 0], pos[keep & cov, 1], [xe, ye], weights=w[keep & cov])
    with np.errstate(invalid="ignore", divide="ignore"):
        share = np.where(Ht > 0, Hc / Ht, np.nan)
    fig, ax = plt.subplots(figsize=(13, 11))
    ax.imshow(grid.ground.T, origin="lower", extent=ext, cmap="Greys_r", alpha=0.35)
    im = ax.imshow(np.ma.masked_invalid(share.T), origin="lower", extent=(xe[0], xe[-1], ye[0], ye[-1]),
                   cmap="RdYlGn", vmin=0, vmax=1)
    fig.colorbar(im, ax=ax, shrink=0.6, label="covered share of what viewers see in this 1 m column (solid-angle weighted)")
    cams(ax, numbers=False)
    ax.set_xlim(*lim[0])
    ax.set_ylim(*lim[1])
    ax.set_aspect("equal")
    ax.legend(loc="lower right", fontsize=8)
    ax.set_title(f"Surface targets seen from the zone, covered (green) or not (red) by {a.label}: coverage "
                 f"{rep['coverage']}, pairs {rep['pair_share']}, tops {rep['tops_share']}", fontsize=10)
    fig.tight_layout()
    fig.savefig(show / f"viewer_cover_{a.tag}.png", dpi=110)
    plt.close(fig)
    print("wrote", show / f"viewer_zone_{a.tag}.png", show / f"viewer_cover_{a.tag}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["c1", "spzdump", "c1sim", "c1alt", "zbuf", "grid", "c2", "c3", "c4", "g4", "table",
                                    "m1", "cover", "show"])
    ap.add_argument("--tree", default=str(WEB65), help="m1 / cover / show: the tree.json whose views are measured")
    ap.add_argument("--tag", default="mexica", help="m1 / cover / show: name of the zone and result files")
    ap.add_argument("--label", default="his web world")
    ap.add_argument("--tiers", type=int, nargs="*", default=[3, 0], help="cover: tiers_up values of the test viewpoints")
    ap.add_argument("--tier", type=int, default=3, help="show: which cover run to draw")
    ap.add_argument("--need-factor", type=float, default=1.0, help="cover: scale of the v2b GSD need (diagnosis)")
    ap.add_argument("--max-targets", type=int, default=0, help="cover: random target sample (seed 0), 0 = all")
    ap.add_argument("--c1", default=str(OUT / "c1.json"), help="C1 result: c1 writes it, c2 / g4 read the transform")
    ap.add_argument("--ours", help="c4: a tree.json of ours on the same grid, drawn in grey")
    ap.add_argument("--only", nargs="*", help="g4: ours_mexica and / or ours_mexica_b65 (default both)")
    ap.add_argument("--scales", type=float, nargs="*", help="c1: extra candidates identity x s (uniform scale)")
    ap.add_argument("--vox", type=float, help="grid: voxel size override (default GRID_DEFAULTS 0.15)")
    ap.add_argument("--pct", type=float, help="grid: central extent percentile override (default 99.5)")
    ap.add_argument("--his-dist", type=float, default=80.0)
    ap.add_argument("--alt", nargs="*", default=[])
    ap.add_argument("--spz-cache", help="npz of SPZ centres outside the repository (spzdump writes it)")
    ap.add_argument("--web", default=str(WEB))
    ap.add_argument("--grid", default=str(GRID))
    ap.add_argument("--ply", default=PLY)
    ap.add_argument("--spz", default=str(WEB / "splats" / "refined_2000000_7cc0f05a.spz"))
    a = ap.parse_args()
    if a.cmd == "spzdump":
        pos, n = spz_xyz(a.spz, 20000)
        fr = load_frames(a.web)
        dep = {f"d{c['n']}_{nx}x{ny}": c["depth"] for nx, ny in ((NX, NY), (64, 36))
               for c in prep_cams(fr, a.web, picks_of(fr), nx, ny)}
        np.savez(a.spz_cache, pos=pos, n=n, **dep)
        return
    {"c1": cmd_c1, "c1sim": cmd_c1sim, "c1alt": cmd_c1alt, "zbuf": cmd_zbuf, "grid": cmd_grid, "c2": cmd_c2, "c3": cmd_c3, "c4": cmd_c4,
     "g4": cmd_g4, "table": cmd_table, "m1": cmd_m1, "cover": cmd_cover, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
