"""S17 calibration (docs/wip/s17-calibration.md): the maintainer's 65-frame web world as the R reference.

  python -X utf8 scripts/proto/s17_calib.py c1 [--web DIR] [--grid G.npz]     same scene? Atlas -> grid transform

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
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "work" / "s17_calib"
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


def prep_cams(fr, web, picks, nx=NX, ny=NY):
    cams = []
    for k in picks:
        f = fr[k]
        loc, r, c = local_rays(f, nx, ny)
        dep = read_depth(Path(web) / "frames" / f"{int(f['n']):03d}-depth.exr")
        cams.append({"n": int(f["n"]), "c2w": atlas_c2w(f), "loc": loc, "depth": dep[r, c]})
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
    for name, T, flip in candidates(atlas_c2w(fr[0])):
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
    json.dump(out, open(OUT / "c1.json", "w", encoding="utf-8"), indent=1)
    print("chosen:", out["chosen"], "| per camera:", best["per_camera"])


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


def spz_xyz(path, k, min_opacity=0.3, seed=0):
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
    spz, n_spz = spz_xyz(a.spz, 20000)
    out = {"ply": str(a.ply), "ply_splats": n_ply, "spz": str(a.spz), "spz_splats": n_spz}
    for name, P in (("ply", ply), ("spz", spz)):
        c = np.median(P, 0)
        out[name + "_stats"] = {"median": c.round(2).tolist(), "p5": np.percentile(P, 5, 0).round(2).tolist(),
                                "p95": np.percentile(P, 95, 0).round(2).tolist(),
                                "median_radius": round(float(np.median(np.linalg.norm(P - c, axis=1))), 3)}
    cp, cs = np.median(ply, 0), np.median(spz, 0)
    s0 = out["ply_stats"]["median_radius"] / out["spz_stats"]["median_radius"]
    tree = cKDTree(ply)
    fits = []
    for P in signed_perms():
        s, R, t, med, p70 = icp(spz, tree, ply, s0, P, cp - s0 * P @ cs)
        fits.append({"init": P.astype(int).tolist(), "scale": round(s, 5), "det": int(round(np.linalg.det(R))),
                     "median_nn": round(med, 4), "p70_nn": round(p70, 4), "R": R.tolist(), "t": t.tolist()})
    fits.sort(key=lambda f: f["median_nn"])
    best = fits[0]
    out["similarity_fits_top5"] = [{k: f[k] for k in ("init", "scale", "det", "median_nn", "p70_nn")} for f in fits[:5]]
    T_sp = np.eye(4)
    T_sp[:3, :3], T_sp[:3, 3] = best["scale"] * np.asarray(best["R"]), best["t"]
    out["T_spz_to_ply"] = T_sp.tolist()
    # SPZ <-> Atlas world: Atlas depth back-projections against the SPZ points
    fr = load_frames(a.web)
    cams = prep_cams(fr, a.web, picks_of(fr), 64, 36)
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
    res = eval_candidate(grid, A, T, np.eye(3), prep_cams(fr, a.web, picks_of(fr)))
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["c1", "c1sim"])
    ap.add_argument("--web", default=str(WEB))
    ap.add_argument("--grid", default=str(GRID))
    ap.add_argument("--ply", default=PLY)
    ap.add_argument("--spz", default=str(WEB / "splats" / "refined_2000000_7cc0f05a.spz"))
    a = ap.parse_args()
    {"c1": cmd_c1, "c1sim": cmd_c1sim}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
