"""His path in numbers and the planner input of a web walk without splats (depth clouds instead). Offline, numpy.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/web_import/path_report.py --out work/web_t2

Needs frames.json, cameras.json, frames/ and source/ from download.py. The up axis is measured, not assumed: a
RANSAC plane through the points of the lower third of every frame, its normal turned toward the cameras; the
planner frame is F @ (x, -z, y) of the Atlas "rub" world, F the smallest rotation that takes the measured normal
to +Z. walk_plan.rub_to_plan applies frame_fix @ (x, z, -y) (its PLY-flip chain), so the stored frame_fix is
F @ diag(1, -1, -1) (mexica's is close to diag(1, -1, -1) too). Writes <out>/:
- path_report.json: up check, heights over the ground plane and the local surface, steps, turns, FOV, length,
  lines, frame 000 against the posed photo;
- points.npz: P (float32, planner frame) and C (uint8 RGB) of the confident depth points (walk_run's POINTS format);
- splat_like.npz: pos, cov6, opacity, rgb of the same points as small isotropic splats (tree_plan.build_grid input);
- tree_his.json: {"frame_fix", "up", "views"} with his cameras as views (order, c2w in the planner frame,
  fov_h_deg, w, h, pitch_deg, frame, op), the fields walk_run / s18_run read from web65/tree.json.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.exr import read_depth  # noqa: E402

W = wi_out.out_dir()
S, CONF, MAX_POINTS = 4, 0.3, 300_000
A = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)  # rub -> Z-up before the fix (walk_plan.rub_to_plan, fix = I)
memguard.require_free("path report")
frames = json.loads((W / "frames.json").read_text(encoding="utf-8"))["frames"]
man = json.loads((W / "cameras.json").read_text(encoding="utf-8"))["frames"]


def quat_xyzw(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def scalar_image(path):
    im = Image.open(path)
    a = np.asarray(im, dtype=np.float32)
    a = a[..., 0] if a.ndim == 3 else a
    return a / (65535.0 if im.mode.startswith("I;16") or a.max() > 255 else 255.0)


# --- cameras and confident points in the A frame -----------------------------------------------------------------
Rs, Ps, hf, vf, pts, rgbs, low, nums = [], [], [], [], [], [], [], []
for f, item in zip(frames, man):
    cam = item["camera"]
    e, k = cam["extrinsics"], cam["intrinsics"]
    assert e["coordinateSystem"] == "rub", e["coordinateSystem"]
    R, p = A @ quat_xyzw(e["quaternion"]), A @ np.asarray(e["position"], float)
    Rs.append(R), Ps.append(p)
    hf.append(math.degrees(2 * math.atan(k["width"] / 2 / k["fx"])))
    vf.append(math.degrees(2 * math.atan(k["height"] / 2 / k["fy"])))
    d = read_depth(W / item["depth"]["depthAsset"]["localPath"]).astype(np.float32)
    c = scalar_image(W / item["depth"]["confidenceAsset"]["localPath"])
    rgb = np.asarray(Image.open(W / item["imageAsset"]["localPath"]).convert("RGB"))
    h, w = d.shape
    y, x = np.indices((h, w), dtype=np.float32)
    loc = np.stack(((x + 0.5 - k["cx"]) / k["fx"] * d, -(y + 0.5 - k["cy"]) / k["fy"] * d, -d), -1)
    ok = (np.isfinite(d) & (d > 0) & (c >= CONF))[::S, ::S]
    q = loc[::S, ::S][ok] @ R.T + p
    pts.append(q), rgbs.append(rgb[::S, ::S][ok]), nums.append(np.full(len(q), f["n"]))
    low.append((y[::S, ::S] > 2 * h / 3)[ok])
P_all, C_all, low, nums = np.concatenate(pts), np.concatenate(rgbs), np.concatenate(low), np.concatenate(nums)
Pc, Rs = np.array(Ps), np.array(Rs)

# --- ground plane (RANSAC on the lower thirds), its normal toward the cameras ------------------------------------
G = P_all[low]
rng = np.random.default_rng(0)
scale = float(np.median(np.linalg.norm(P_all - Pc.mean(0), axis=1)))
thr = 0.02 * scale
best = (0, None, None)
for _ in range(600):
    a, b, c = G[rng.choice(len(G), 3, replace=False)]
    n = np.cross(b - a, c - a)
    if np.linalg.norm(n) < 1e-9:
        continue
    n /= np.linalg.norm(n)
    inl = int((np.abs((G - a) @ n) < thr).sum())
    if inl > best[0]:
        best = (inl, n, a)
_, n, a = best
inl = np.abs((G - a) @ n) < thr
cen = G[inl].mean(0)
n = np.linalg.svd(G[inl] - cen, full_matrices=False)[2][2]       # refit on the inliers
if np.median((Pc - cen) @ n) < 0:
    n = -n
axes = {"+X": [1, 0, 0], "-X": [-1, 0, 0], "+Y": [0, 1, 0], "-Y": [0, -1, 0], "+Z": [0, 0, 1], "-Z": [0, 0, -1]}
ang = {k: round(math.degrees(math.acos(np.clip(n @ np.array(v, float), -1, 1))), 2) for k, v in axes.items()}
rub_axes = {"+X": "+X", "-X": "-X", "+Y": "-Z", "-Y": "+Z", "+Z": "+Y", "-Z": "-Y"}  # A-frame axis -> rub axis
up_A = min(ang, key=ang.get)
hP = (P_all - cen) @ n
cam_up = Rs[:, :, 1]                                              # image up of every camera
up_check = {
    "ground_normal_A": n.round(4).tolist(), "angle_to_axes_A_deg": ang, "up_axis_A": up_A,
    "up_axis_rub": rub_axes[up_A], "ransac_inliers": int(inl.sum()), "lower_third_points": int(len(G)),
    "inlier_band": round(thr, 4), "cameras_above_plane": int(((Pc - cen) @ n > 0).sum()), "cameras": len(Pc),
    "points_below_plane_by_more_than_band_share": round(float((hP < -thr).mean()), 4),
    "points_above_band_share": round(float((hP > thr).mean()), 4),
    "content_height_p50_p90_p99": [round(float(x), 3) for x in np.percentile(hP[hP > thr], [50, 90, 99])],
    "camera_image_up_vs_normal_deg_p50_max": [round(float(x), 2) for x in (
        np.median(np.degrees(np.arccos(np.clip(cam_up @ n, -1, 1)))),
        np.degrees(np.arccos(np.clip(cam_up @ n, -1, 1))).max())]}

# frame fix: smallest rotation taking n to +Z (180 about X if n points down)
z = np.array([0.0, 0.0, 1.0])
v, cth = np.cross(n, z), float(n @ z)
if cth < -0.999999:
    F = np.diag([1.0, -1.0, -1.0])
else:
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    F = np.eye(3) + vx + vx @ vx / (1 + cth)
frame_fix = np.eye(4)
frame_fix[:3, :3] = F @ np.diag([1.0, -1.0, -1.0])                # walk_plan chain: frame_fix @ (x, z, -y)
P_all, Pc, Rs = P_all @ F.T, Pc @ F.T, np.einsum("ij,njk->nik", F, Rs)
g0 = float((cen @ F.T)[2])                                         # ground plane height in the planner frame

# --- heights, steps, turns -------------------------------------------------------------------------------------
steps = np.linalg.norm(np.diff(Pc, axis=0), axis=1)
r_loc = max(1.0, float(np.median(steps)))
loc_h = []
lowP = P_all[low]
for p in Pc:
    m = np.linalg.norm(lowP[:, :2] - p[:2], axis=1) < r_loc
    below = lowP[m][lowP[m][:, 2] < p[2]]
    loc_h.append(float(p[2] - np.median(np.sort(below[:, 2])[:max(1, len(below) // 3)])) if len(below) >= 20
                 else float("nan"))
fw = -Rs[:, :, 2]
heading = np.degrees(np.arctan2(fw[:, 1], fw[:, 0]))
pitch = np.degrees(np.arcsin(np.clip(fw[:, 2], -1, 1)))
roll = np.degrees(np.arctan2(-Rs[:, 2, 0], Rs[:, 2, 1]))         # image x axis tilt against the horizon


def wrap(a):
    return (np.asarray(a) + 180.0) % 360.0 - 180.0


mv = np.diff(Pc, axis=0)
travel = np.degrees(np.arctan2(mv[:, 1], mv[:, 0]))
lines, cur = [], [0]
for i in range(1, len(Pc)):
    j = int(np.argmin(np.linalg.norm(Pc[:i] - Pc[i], axis=1)))
    if j == cur[-1]:
        cur.append(i)
    else:
        lines.append(cur)
        cur = [j, i]
lines.append(cur)

# --- frame 000 against the posed photo -------------------------------------------------------------------------
photo = next((W / "source").glob(f"*_{frames[0]['source_image'][-8:]}.*"))
im0 = Image.open(W / man[0]["imageAsset"]["localPath"]).convert("RGB")
ph = Image.open(photo).convert("RGB")
a0 = np.asarray(im0, np.float32)
a1 = np.asarray(ph.resize(im0.size, Image.LANCZOS), np.float32)
e0 = man[0]["camera"]["extrinsics"]
photo_check = {"photo_file": photo.relative_to(W).as_posix(), "photo_size": list(ph.size),
               "frame000_size": list(im0.size), "photo_aspect": round(ph.size[0] / ph.size[1], 4),
               "frame_aspect": round(im0.size[0] / im0.size[1], 4),
               "mean_abs_diff_0_255": round(float(np.abs(a0 - a1).mean()), 2),
               "correlation": round(float(np.corrcoef(a0.ravel(), a1.ravel())[0, 1]), 4),
               "frame000_position_rub": e0["position"], "frame000_quaternion_xyzw": e0["quaternion"],
               "frame000_hfov_deg": round(hf[0], 3)}


def q(a, p=(0, 10, 50, 90, 100)):
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    return [round(float(x), 3) for x in np.percentile(a, p)] if len(a) else None


rep = {"units": "Atlas world units (metric scale of the generator, about metres; not measured)",
       "frames": len(Pc), "up": up_check, "frame_fix": frame_fix.round(6).tolist(),
       "height_over_ground_plane": [round(float(p[2] - g0), 3) for p in Pc],
       "height_over_local_surface": [round(h, 3) for h in loc_h], "local_radius": round(r_loc, 3),
       "steps": [round(float(s), 3) for s in steps], "steps_min_p10_p50_p90_max": q(steps),
       "path_length": round(float(steps.sum()), 3),
       "straight_distance_first_last": round(float(np.linalg.norm(Pc[-1] - Pc[0])), 3),
       "extent_xyz": (Pc.max(0) - Pc.min(0)).round(3).tolist(),
       "hfov_deg": sorted(set(round(x, 2) for x in hf)), "vfov_deg": sorted(set(round(x, 2) for x in vf)),
       "heading_deg": heading.round(1).tolist(), "pitch_deg": pitch.round(1).tolist(), "roll_deg": roll.round(1).tolist(),
       "view_turn_per_step_deg": wrap(np.diff(heading)).round(1).tolist(),
       "view_turn_total_deg": round(float(wrap(np.diff(heading)).sum()), 1),
       "travel_heading_deg": travel.round(1).tolist(),
       "travel_turn_per_step_deg": wrap(np.diff(travel)).round(1).tolist(),
       "view_vs_travel_deg": wrap(heading[1:] - travel).round(1).tolist(),
       "lines": lines, "photo": photo_check, "points": int(len(P_all)),
       "positions": Pc.round(4).tolist()}
(W / "path_report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")

# --- planner input -------------------------------------------------------------------------------------------
keep = np.sort(rng.choice(len(P_all), min(MAX_POINTS, len(P_all)), replace=False))
np.savez_compressed(W / "points.npz", P=P_all[keep].astype(np.float32), C=C_all[keep].astype(np.uint8))
dist = np.empty(len(P_all), np.float32)
for i, f in enumerate(frames):
    m = nums == f["n"]
    dist[m] = np.linalg.norm(P_all[m] - Pc[i], axis=1)
pix = dist * S / np.array([man[i]["camera"]["intrinsics"]["fx"] for i in range(len(man))])[
    np.searchsorted([f["n"] for f in frames], nums)]                       # footprint of one sampled pixel
cov6 = np.zeros((len(P_all), 6), np.float32)
cov6[:, 0] = cov6[:, 3] = cov6[:, 5] = (pix / 2) ** 2
np.savez_compressed(W / "splat_like.npz", pos=P_all.astype(np.float32), cov6=cov6,
                    opacity=np.ones(len(P_all), np.float32), rgb=C_all.astype(np.uint8))
views = []
for i, f in enumerate(frames):
    c2w = np.eye(4)
    c2w[:3, :3], c2w[:3, 3] = Rs[i], Pc[i]
    views.append({"id": f"T{f['n']:02d}", "order": i + 1, "frame": f["n"], "c2w": c2w.round(6).tolist(),
                  "fov_h_deg": round(hf[i], 3), "w": man[i]["camera"]["intrinsics"]["width"],
                  "h": man[i]["camera"]["intrinsics"]["height"], "pitch_deg": round(float(pitch[i]), 1),
                  "op": f["op"], "time": f["time"], "ctx_frames": len(f["ctx"])})
(W / "tree_his.json").write_text(json.dumps({
    "source": "web walk (World Labs, new account), path_report.py", "frame": "planner (Z up, measured)",
    "frame_fix": frame_fix.round(6).tolist(), "up": up_check, "ground_level": round(g0, 4), "views": views},
    indent=1, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k: rep[k] for k in ("frames", "points", "path_length", "steps_min_p10_p50_p90_max", "hfov_deg",
                                      "vfov_deg", "lines")}))
print("up:", up_A, "(A) =", rub_axes[up_A], "(rub); angles", ang, "; cams above", up_check["cameras_above_plane"],
      "; below-plane share", up_check["points_below_plane_by_more_than_band_share"], "; inliers",
      up_check["ransac_inliers"], "of", len(G), "; image-up vs normal", up_check["camera_image_up_vs_normal_deg_p50_max"])
print("height over plane:", rep["height_over_ground_plane"])
print("height over local:", rep["height_over_local_surface"], "r", rep["local_radius"])
print("steps:", rep["steps"])
print("pitch:", rep["pitch_deg"], "roll:", rep["roll_deg"])
print("view turn:", rep["view_turn_per_step_deg"], "total", rep["view_turn_total_deg"])
print("travel turn:", rep["travel_turn_per_step_deg"], "view vs travel:", rep["view_vs_travel_deg"])
print("photo:", {k: photo_check[k] for k in ("photo_size", "mean_abs_diff_0_255", "correlation",
                                             "frame000_position_rub", "frame000_quaternion_xyzw")})
