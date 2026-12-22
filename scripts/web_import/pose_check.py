"""Pose check: does a frame's camera agree with its images and with the camera the walk gave it?

Run from the worktree root under the memory guard:
    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/web_import/pose_check.py \
        --out work/web_t2 [--pairs 0-1,1-2] [--json NAME]

1. Context audit: every atlasGenerate request lists its context frames with the camera the generator was told.
   For each of our frames: angle and offset between our camera (cameras.json) and every context camera given for
   the same image asset.
2. Rotation between two frames from the images alone (intrinsics only; numpy, the venv has no OpenCV): Harris
   corners, 15x15 NCC patches, mutual best matches; RANSAC essential matrix (8-point, Sampson) -> R, and a RANSAC
   rotation-only fit (Kabsch) on the far matches (depth of the first frame >= FAR) -> R. Reported as the second
   frame's yaw (left +) / pitch (up +) / total angle relative to the first, against the same numbers from the poses.
3. Reprojection of the first frame's confident depth into the second with three poses of the first frame: ours,
   the walk's context camera, and the image-derived rotation (position kept): share landing inside, median relative
   depth disagreement with the second frame's depth, mean grey difference, mean pixel distance to the image pose.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.exr import read_depth  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

W = wi_out.out_dir()
ARGS = sys.argv[1:]
PAIRS = [tuple(int(x) for x in p.split("-")) for p in
         (ARGS[ARGS.index("--pairs") + 1] if "--pairs" in ARGS else "0-1,1-2").split(",")]
OUT_NAME = ARGS[ARGS.index("--json") + 1] if "--json" in ARGS else "pose_check.json"
THR_PX = float(ARGS[ARGS.index("--thr") + 1]) if "--thr" in ARGS else 1.5   # inlier threshold, pixels
SCALE, NFEAT, PATCH, NCC_MIN, FAR_MIN, CONF = 2, 2500, 7, 0.8, 10.0, 0.3
S = np.diag([1.0, -1.0, -1.0])                                  # OpenGL (rub) camera <-> OpenCV camera
rng = np.random.default_rng(0)

memguard.require_free("pose check")
frames = json.loads((W / "frames.json").read_text(encoding="utf-8"))["frames"]
man = json.loads((W / "cameras.json").read_text(encoding="utf-8"))["frames"]
index = json.loads((W / "index.json").read_text(encoding="utf-8"))


def quat_xyzw(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def angle(Ra, Rb):
    return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(Ra.T @ Rb) - 1) / 2))))


def rel_view(Rrel):
    """Second camera's forward in the first camera's (rub) frame -> yaw (left +), pitch (up +), total angle."""
    f = Rrel @ np.array([0.0, 0.0, -1.0])
    tot = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(Rrel) - 1) / 2))))
    return {"yaw_left_deg": round(math.degrees(math.atan2(-f[0], -f[2])), 2),
            "pitch_up_deg": round(math.degrees(math.asin(max(-1.0, min(1.0, f[1])))), 2), "total_deg": round(tot, 2)}


def scalar_image(path):
    im = Image.open(path)
    a = np.asarray(im, dtype=np.float32)
    a = a[..., 0] if a.ndim == 3 else a
    return a / (65535.0 if im.mode.startswith("I;16") or a.max() > 255 else 255.0)


# --- 1. context audit ---------------------------------------------------------------------------------------------
by_image = {f["image"]: f["n"] for f in frames}
ctx_cams = {}                                                   # frame n -> [(op id, camera), ...]
for i in index:
    if i["task"] != "atlasGenerate":
        continue
    rq = json.loads((W / "ops" / f"{i['id']}.trace.json").read_text(encoding="utf-8"))["request"]
    for c in rq.get("contextFrames") or []:
        n = by_image.get((c.get("imageAsset") or {}).get("assetId"))
        if n is not None and c.get("camera"):
            ctx_cams.setdefault(n, []).append((i["id"], c["camera"]))
audit = []
for f, item in zip(frames, man):
    e = item["camera"]["extrinsics"]
    R, p = quat_xyzw(e["quaternion"]), np.asarray(e["position"], float)
    cs = ctx_cams.get(f["n"], [])
    if not cs:
        continue
    angs = [angle(R, quat_xyzw(c["extrinsics"]["quaternion"])) for _, c in cs]
    offs = [float(np.linalg.norm(p - np.asarray(c["extrinsics"]["position"], float))) for _, c in cs]
    R0 = quat_xyzw(cs[0][1]["extrinsics"]["quaternion"])
    spread = max(angle(R0, quat_xyzw(c["extrinsics"]["quaternion"])) for _, c in cs)
    audit.append({"n": f["n"], "task": f["task"], "uses_as_context": len(cs), "max_angle_ours_vs_context_deg":
                  round(max(angs), 3), "max_offset_ours_vs_context": round(max(offs), 5),
                  "context_cameras_spread_deg": round(spread, 3),
                  "context_vs_ours": rel_view(R.T @ R0)})
bad = [a for a in audit if a["max_angle_ours_vs_context_deg"] > 0.1 or a["max_offset_ours_vs_context"] > 1e-3]
print(f"context audit: {len(audit)} frames used as context; ours != walk context (> 0.1 deg or > 1e-3): "
      f"{[(a['n'], a['task'], a['max_angle_ours_vs_context_deg']) for a in bad]}")


# --- 2. image rotation -------------------------------------------------------------------------------------------
def blur(a, s):
    r = max(1, int(3 * s + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k /= k.sum()
    p = np.pad(a, r, mode="edge")
    h, w = a.shape
    t = sum(k[i] * p[i:i + h, :] for i in range(2 * r + 1))
    return sum(k[j] * t[:, j:j + w] for j in range(2 * r + 1))


def grey_in(path, ks, kt):
    """Grey image (0..1) resampled from intrinsics ks to kt, same orientation (pinhole; identity when equal)."""
    g = np.asarray(Image.open(path).convert("L"), np.float32) / 255.0
    if all(abs(ks[c] - kt[c]) < 1e-6 for c in ("fx", "fy", "cx", "cy", "width", "height")):
        return g
    v, u = np.mgrid[0:kt["height"], 0:kt["width"]].astype(np.float32)
    us = (u + 0.5 - kt["cx"]) / kt["fx"] * ks["fx"] + ks["cx"] - 0.5
    vs = (v + 0.5 - kt["cy"]) / kt["fy"] * ks["fy"] + ks["cy"] - 0.5
    u0, v0 = np.clip(np.floor(us).astype(int), 0, g.shape[1] - 2), np.clip(np.floor(vs).astype(int), 0, g.shape[0] - 2)
    fu, fv = np.clip(us - u0, 0, 1), np.clip(vs - v0, 0, 1)
    return ((1 - fv) * ((1 - fu) * g[v0, u0] + fu * g[v0, u0 + 1]) + fv * ((1 - fu) * g[v0 + 1, u0] + fu * g[v0 + 1, u0 + 1]))


def features(gfull):
    h, w = gfull.shape
    g = np.asarray(Image.fromarray(gfull).resize((w // SCALE, h // SCALE), Image.BILINEAR), np.float32)
    g1 = blur(g, 1.0)
    gy, gx = np.gradient(g1)
    a, b, c = blur(gx * gx, 2.0), blur(gy * gy, 2.0), blur(gx * gy, 2.0)
    resp = a * b - c * c - 0.04 * (a + b) ** 2
    m = PATCH + 2
    resp[:m], resp[-m:], resp[:, :m], resp[:, -m:] = -1, -1, -1, -1
    cell = 6
    H, Wd = (resp.shape[0] // cell) * cell, (resp.shape[1] // cell) * cell
    blk = resp[:H, :Wd].reshape(H // cell, cell, Wd // cell, cell).transpose(0, 2, 1, 3).reshape(H // cell, Wd // cell, -1)
    arg = blk.argmax(-1)
    val = blk.max(-1)
    yy = (np.arange(H // cell)[:, None] * cell + arg // cell).ravel()
    xx = (np.arange(Wd // cell)[None, :] * cell + arg % cell).ravel()
    val = val.ravel()
    keep = np.argsort(-val)[:NFEAT]
    keep = keep[val[keep] > 1e-6]
    yy, xx = yy[keep], xx[keep]
    off = np.arange(-PATCH, PATCH + 1)
    pat = g1[yy[:, None, None] + off[None, :, None], xx[:, None, None] + off[None, None, :]].reshape(len(yy), -1)
    pat = pat - pat.mean(1, keepdims=True)
    nrm = np.linalg.norm(pat, axis=1)
    ok = nrm > 0.02
    return xx[ok], yy[ok], pat[ok] / nrm[ok, None]


def match(fa, fb):
    xa, ya, da = fa
    xb, yb, db = fb
    D = da @ db.T
    j = D.argmax(1)
    i2 = D.argmax(0)
    mutual = i2[j] == np.arange(len(j))
    good = mutual & (D[np.arange(len(j)), j] >= NCC_MIN)
    ia, ib = np.nonzero(good)[0], j[good]
    to_full = lambda v: (v + 0.5) * SCALE                       # noqa: E731  (continuous full-res coordinate)
    return to_full(xa[ia]), to_full(ya[ia]), to_full(xb[ib]), to_full(yb[ib])


def bearings_cv(u, v, k):
    x = np.stack(((u - k["cx"]) / k["fx"], (v - k["cy"]) / k["fy"], np.ones_like(u)), 1)
    return x


def eight_point(x0, x1):
    A = np.stack([x1[:, 0] * x0[:, 0], x1[:, 0] * x0[:, 1], x1[:, 0], x1[:, 1] * x0[:, 0], x1[:, 1] * x0[:, 1],
                  x1[:, 1], x0[:, 0], x0[:, 1], np.ones(len(x0))], 1)
    E = np.linalg.svd(A)[2][-1].reshape(3, 3)
    U, _, Vt = np.linalg.svd(E)
    return U @ np.diag([1.0, 1.0, 0.0]) @ Vt


def sampson(E, x0, x1):
    Ex0, Etx1 = x0 @ E.T, x1 @ E
    num = np.einsum("ij,ij->i", x1, Ex0) ** 2
    return num / (Ex0[:, 0] ** 2 + Ex0[:, 1] ** 2 + Etx1[:, 0] ** 2 + Etx1[:, 1] ** 2 + 1e-30)


def triangulate_depths(R, t, x0, x1):
    """Depths of the points in both cameras (OpenCV), linear least squares per point."""
    d0 = np.empty(len(x0))
    d1 = np.empty(len(x0))
    for k in range(len(x0)):
        A = np.stack((R @ x0[k], -x1[k]), 1)
        s = np.linalg.lstsq(A, -t, rcond=None)[0]
        d0[k], d1[k] = s
    return d0, d1


def essential_rotation(x0, x1, thr):
    best, best_in = None, None
    for _ in range(3000):
        s = rng.choice(len(x0), 8, replace=False)
        E = eight_point(x0[s], x1[s])
        inl = sampson(E, x0, x1) < thr * thr
        if best_in is None or inl.sum() > best_in.sum():
            best, best_in = E, inl
    E = eight_point(x0[best_in], x1[best_in])
    inl = sampson(E, x0, x1) < thr * thr
    U, _, Vt = np.linalg.svd(E)
    if np.linalg.det(U) < 0:
        U = -U
    if np.linalg.det(Vt) < 0:
        Vt = -Vt
    Wm = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    cands = [(U @ Wm @ Vt, U[:, 2]), (U @ Wm @ Vt, -U[:, 2]), (U @ Wm.T @ Vt, U[:, 2]), (U @ Wm.T @ Vt, -U[:, 2])]
    scored = []
    for R, t in cands:
        d0, d1 = triangulate_depths(R, t, x0[inl], x1[inl])
        scored.append(((d0 > 0) & (d1 > 0)).sum())
    R, t = cands[int(np.argmax(scored))]
    return R, t, int(inl.sum())


def kabsch(a, b):
    """R with b ~ R a (rows are unit vectors)."""
    U, _, Vt = np.linalg.svd(b.T @ a)
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(U @ Vt))])
    return U @ D @ Vt


def rotation_only(b0, b1, thr):
    best_in = None
    for _ in range(2000):
        s = rng.choice(len(b0), 2, replace=False)
        R = kabsch(b0[s], b1[s])
        inl = np.einsum("ij,ij->i", b0 @ R.T, b1) > math.cos(thr)
        if best_in is None or inl.sum() > best_in.sum():
            best_in = inl
    R = kabsch(b0[best_in], b1[best_in])
    inl = np.einsum("ij,ij->i", b0 @ R.T, b1) > math.cos(thr)
    return kabsch(b0[inl], b1[inl]), int(inl.sum())


def frame_data(n):
    item = man[n]
    cam = item["camera"]
    return {"k": cam["intrinsics"], "R": quat_xyzw(cam["extrinsics"]["quaternion"]),
            "p": np.asarray(cam["extrinsics"]["position"], float),
            "img": W / item["imageAsset"]["localPath"],
            "depth": W / item["depth"]["depthAsset"]["localPath"],
            "conf": W / item["depth"]["confidenceAsset"]["localPath"]}


def project(X, R, p, k):
    xc = (X - p) @ R
    d = -xc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = xc[:, 0] / d * k["fx"] + k["cx"] - 0.5
        v = -xc[:, 1] / d * k["fy"] + k["cy"] - 0.5
    return u, v, d


report = {"out": str(W), "context_audit": audit, "context_mismatch_frames": [a["n"] for a in bad], "pairs": []}
for na, nb in PAIRS:
    A, B = frame_data(na), frame_data(nb)
    ka = A["k"]
    if abs(ka["fx"] - B["k"]["fx"]) > 1e-3 * ka["fx"]:          # different FOV: both to one pinhole, geometric mean f
        ft = math.sqrt(ka["fx"] * B["k"]["fx"])
        kt = {"fx": ft, "fy": ft, "cx": ka["width"] / 2, "cy": ka["height"] / 2, "width": ka["width"],
              "height": ka["height"]}
    else:
        kt = ka
    ua, va, ub, vb = match(features(grey_in(A["img"], ka, kt)), features(grey_in(B["img"], B["k"], kt)))
    x0, x1 = bearings_cv(ua, va, kt), bearings_cv(ub, vb, kt)
    thr = THR_PX / kt["fx"]
    Rcv, tcv, n_e = essential_rotation(x0, x1, thr)
    Rrel_e = (S @ Rcv @ S).T                                    # b's axes in a's rub camera frame
    da = read_depth(A["depth"]).astype(np.float32)
    ua_n, va_n = x0[:, 0] * ka["fx"] + ka["cx"], x0[:, 1] * ka["fy"] + ka["cy"]
    dm = da[np.clip(va_n.astype(int), 0, da.shape[0] - 1), np.clip(ua_n.astype(int), 0, da.shape[1] - 1)]
    far_thr = max(FAR_MIN, float(np.nanpercentile(dm, 60)))
    far = np.isfinite(dm) & (dm >= far_thr)
    b0 = x0[far] / np.linalg.norm(x0[far], axis=1, keepdims=True)
    b1 = x1[far] / np.linalg.norm(x1[far], axis=1, keepdims=True)
    Rcv_r, n_r = rotation_only(b0, b1, thr)
    Rrel_r = (S @ Rcv_r @ S).T
    Rrel_pose = A["R"].T @ B["R"]
    pa_ctx = ctx_cams.get(na, [])
    Ra_ctx = quat_xyzw(pa_ctx[0][1]["extrinsics"]["quaternion"]) if pa_ctx else None
    # t direction (cv, a -> b in b's frame) vs poses: travel direction of b seen from a
    t_dir_a = -(Rcv.T @ tcv)                                     # b's centre in a's cv frame (up to scale)
    t_dir_a = S @ t_dir_a / np.linalg.norm(t_dir_a)
    pose_dir = A["R"].T @ (B["p"] - A["p"])
    pose_dir = pose_dir / max(np.linalg.norm(pose_dir), 1e-12)
    ent = {"a": na, "b": nb, "matches": len(ua), "essential_inliers": n_e, "far_depth_min": round(far_thr, 2),
           "far_matches": int(far.sum()), "rotation_only_inliers": n_r,
           "images_essential": rel_view(Rrel_e), "images_rotation_far": rel_view(Rrel_r),
           "poses_ours": rel_view(Rrel_pose),
           "poses_walk_context": rel_view(Ra_ctx.T @ B["R"]) if Ra_ctx is not None else None,
           "images_essential_vs_rotation_far_deg": round(angle(Rrel_e, Rrel_r), 2),
           "images_vs_poses_ours_deg": round(angle(Rrel_e, Rrel_pose), 2),
           "images_vs_poses_walk_context_deg": round(angle(Rrel_e, Ra_ctx.T @ B["R"]), 2) if Ra_ctx is not None
           else None,
           "travel_dir_images_in_a_rub": t_dir_a.round(3).tolist(),
           "travel_dir_ours_in_a_rub": pose_dir.round(3).tolist(),
           "travel_dir_walk_context_in_a_rub": (lambda v: (v / max(np.linalg.norm(v), 1e-12)).round(3).tolist())(
               Ra_ctx.T @ (B["p"] - A["p"])) if Ra_ctx is not None else None}
    # --- 3. reprojection of a's depth into b with three poses of a -------------------------------------------------
    ca = scalar_image(A["conf"])
    db, cb = read_depth(B["depth"]).astype(np.float32), scalar_image(B["conf"])
    ga = np.asarray(Image.open(A["img"]).convert("L"), np.float32)
    gb = np.asarray(Image.open(B["img"]).convert("L"), np.float32)
    k = A["k"]
    yy, xx = np.mgrid[0:da.shape[0]:4, 0:da.shape[1]:4]
    d = da[yy, xx]
    ok = np.isfinite(d) & (d > 0) & (ca[yy, xx] >= CONF)
    xx, yy, d = xx[ok], yy[ok], d[ok]
    loc = np.stack(((xx + 0.5 - k["cx"]) / k["fx"] * d, -(yy + 0.5 - k["cy"]) / k["fy"] * d, -d), 1)
    hyps = {"ours": A["R"], "images": B["R"] @ Rrel_e.T}
    if Ra_ctx is not None:
        hyps["walk_context"] = Ra_ctx
    proj = {}
    rep = {}
    for name, Ra in hyps.items():
        X = loc @ Ra.T + A["p"]
        u, v, dz = project(X, B["R"], B["p"], B["k"])
        proj[name] = (u, v)
        ui, vi = np.round(u).astype(int), np.round(v).astype(int)
        ins = (dz > 0) & (ui >= 0) & (vi >= 0) & (ui < db.shape[1]) & (vi < db.shape[0])
        ui, vi = ui[ins], vi[ins]
        Db = db[vi, ui]
        use = np.isfinite(Db) & (Db > 0) & (cb[vi, ui] >= CONF)
        rel = np.abs(dz[ins][use] - Db[use]) / Db[use]
        rep[name] = {"inside_share": round(float(ins.mean()), 3), "median_rel_depth_diff": round(float(np.median(rel)), 3)
                     if len(rel) else None, "mean_rel_depth_diff": round(float(rel.mean()), 3) if len(rel) else None,
                     "mean_abs_grey_diff": round(float(np.abs(ga[yy[ins], xx[ins]] - gb[vi, ui]).mean()), 1)}
    for name in hyps:
        du = np.hypot(proj[name][0] - proj["images"][0], proj[name][1] - proj["images"][1])
        rep[name]["mean_px_to_images_pose"] = round(float(np.nanmean(du)), 1)
    ent["reprojection_a_into_b"] = rep
    report["pairs"].append(ent)
    print(f"{na:03d}->{nb:03d}: matches {len(ua)}, E inliers {n_e}, far {int(far.sum())} (rot-only inliers {n_r}); "
          f"images E {ent['images_essential']}, images far-rot {ent['images_rotation_far']}; poses ours "
          f"{ent['poses_ours']}, walk context {ent['poses_walk_context']}")
    print(f"   travel dir in a (rub): images {ent['travel_dir_images_in_a_rub']}, ours {ent['travel_dir_ours_in_a_rub']},"
          f" walk context {ent['travel_dir_walk_context_in_a_rub']}")
    for name, r in rep.items():
        print(f"   reproject a->b with a's pose = {name}: {r}")

(W / OUT_NAME).write_text(json.dumps(report, indent=1), encoding="utf-8")
print("written", W / OUT_NAME)
