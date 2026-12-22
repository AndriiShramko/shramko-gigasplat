"""The walk planner's occupancy grid for a walk without splats, built from his depth maps. Offline, numpy.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/web_import/depth_grid.py \
        --out work/web_t2 --planner C:/dev/gigasplat-wt/walk-plan

Reads <out>/splat_like.npz, tree_his.json, cameras.json, frames/ (path_report.py). Uses the planner's own code
(`gigasplat.plan.tree_plan` of the --planner worktree, imported read-only, no bytecode written there):
1. tree_plan.build_grid on the depth points as small isotropic splats -> occupancy, ground map, surface cells;
2. seen space: every 4th pixel of every frame casts a ray from his camera to its depth (sky: to the grid edge),
   the voxels it crosses (+1 voxel around, outside the occupancy) are seen free;
3. space no frame saw stays UNKNOWN, not free: in the grid format the planner reads (occupied <=> dist 0) unknown
   voxels get dist 0 like occupied ones (no camera inside, rays stop there); the distance field is recomputed, the
   ground map and the surface cells stay from the seen occupancy only, then tree_plan.finish_grid (walk, reach).
Writes <out>/grid_t2.npz (tree_plan.save_grid format, tree_plan.load_grid reads it), <out>/grid_known.npz (packed
`seen_occupied`, `seen_free`, shape: the three states apart) and <out>/grid_report.json.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import time

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="work/web")
ap.add_argument("--planner", default="C:/dev/gigasplat-wt/walk-plan")
ap.add_argument("--stride", type=int, default=4)
a = ap.parse_args()
W = pathlib.Path(a.out)
sys.dont_write_bytecode = True                      # the planner worktree is read-only for us
sys.path.insert(0, str(pathlib.Path(a.planner).resolve()))
from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan import walk_plan as wp  # noqa: E402
from gigasplat.geometry.exr import read_depth  # noqa: E402

t0 = time.perf_counter()
z = np.load(W / "splat_like.npz")
his = json.loads((W / "tree_his.json").read_text(encoding="utf-8"))
man = json.loads((W / "cameras.json").read_text(encoding="utf-8"))["frames"]
ff = np.asarray(his["frame_fix"], np.float64)

# the planner's own chain must put his cameras where tree_his.json says
fr = wp.load_atlas_walk(W / "cameras.json", ff)
P = np.array([f["position"] for f in fr])
Q = np.array([np.asarray(v["c2w"])[:3, 3] for v in his["views"]])
chain_err = float(np.abs(P - Q).max())
assert chain_err < 1e-3, chain_err

g = tp.build_grid(z["pos"], z["cov6"], z["opacity"], ground_level=his["ground_level"],
                  meta={"source": "depth maps of his web walk (no splats), web-import depth_grid.py",
                        "frame_fix": ff.tolist(), "up": [0.0, 0.0, 1.0]})
shape, vox, lo = g.shape, g.vox, g.origin
occ = (g.dist == 0).reshape(shape)                 # seen occupancy
print(f"grid {shape}, vox {vox}, {np.prod(shape) / 1e6:.1f} M voxels, occupied {int(occ.sum())}", flush=True)

# --- seen free space: rays from his cameras to their depth -------------------------------------------------------
seen = np.zeros(int(np.prod(shape)), bool)
far = float(np.linalg.norm(np.array(shape) * vox))
step = vox
S = a.stride
n_rays = 0
for f, item in zip(fr, man):
    k = item["camera"]["intrinsics"]
    d = read_depth(W / item["depth"]["depthAsset"]["localPath"]).astype(np.float64)[::S, ::S]
    h, w = d.shape
    y, x = np.indices((h, w), dtype=np.float64)
    x, y = x * S + 0.5, y * S + 0.5
    loc = np.stack(((x - k["cx"]) / k["fx"], -(y - k["cy"]) / k["fy"], -np.ones_like(x)), -1).reshape(-1, 3)
    norm = np.linalg.norm(loc, axis=1)
    dirs = (loc / norm[:, None]) @ f["c2w"][:3, :3].T
    dd = d.reshape(-1)
    t_end = np.where(np.isfinite(dd) & (dd > 0), dd * norm - vox, far)
    c = f["c2w"][:3, 3]
    for s in range(0, len(dirs), 2048):
        dr, te = dirs[s:s + 2048], t_end[s:s + 2048]
        ts = np.arange(0.5 * step, min(float(te.max()), far), step)
        if not len(ts):
            continue
        for u in range(0, len(ts), 256):
            tt = ts[u:u + 256]
            pts = c + dr[:, None, :] * tt[None, :, None]
            m = tt[None, :] < te[:, None]
            q = np.floor((pts[m] - lo) / vox).astype(np.int64)
            ok = np.all((q >= 0) & (q < np.array(shape)), axis=1)
            q = q[ok]
            seen[(q[:, 0] * shape[1] + q[:, 1]) * shape[2] + q[:, 2]] = True
    n_rays += len(dirs)
seen = seen.reshape(shape)
seen_free = tp._dilate(seen, cube=True) & ~occ
unknown = ~seen_free & ~occ
n = occ.size
known = {"voxels": int(n), "seen_occupied": int(occ.sum()), "seen_free": int(seen_free.sum()),
         "unknown": int(unknown.sum()), "seen_occupied_share": round(float(occ.mean()), 4),
         "seen_free_share": round(float(seen_free.mean()), 4), "unknown_share": round(float(unknown.mean()), 4),
         "known_share": round(float(1 - unknown.mean()), 4), "rays": n_rays, "ray_stride_px": S}
print("known:", known, flush=True)

# --- unknown is not free: dist 0 there, distance field again; ground and surface stay from the seen occupancy ---
blocked = occ | unknown
cap = int(g.meta["params"]["dist_cap"])
dist = np.full(shape, cap, np.uint8)
dist[blocked] = 0
cur = blocked
for s in range(1, cap):
    nxt = tp._dilate(cur, cube=bool(s % 2))
    dist[nxt & ~cur] = s
    cur = nxt
del cur, nxt
g.dist = dist.ravel()
g.meta.update({"known": known, "unknown_as": "dist 0 (blocked like occupied); ground and surface cells from the "
               "seen occupancy only; seen_occupied / seen_free in grid_known.npz", "occupied": int(blocked.sum())})
tp.finish_grid(g, g.meta["params"])
tp.save_grid(g, W / "grid_t2.npz")
np.savez_compressed(W / "grid_known.npz", shape=np.array(shape), origin=lo, vox=vox,
                    seen_occupied=np.packbits(occ.ravel()), seen_free=np.packbits(seen_free.ravel()))

# --- read it back the planner's way and place his cameras in it (walk_run.place numbers) -------------------------
G = tp.load_grid(str(W / "grid_t2.npz"))
R = [f["c2w"][:3, :3] for f in fr]
F = [f["fov"] for f in fr]
wk, gb = G.walk_at(P), G.ground_below(P)
fw = np.array([-r[:, 2] for r in R])


def q3(x):
    x = np.asarray(x, np.float64)
    x = x[np.isfinite(x)]
    return [round(float(v), 2) for v in np.percentile(x, [10, 50, 90])] if len(x) else None


rep = {"grid_file": "grid_t2.npz", "shape": list(G.shape), "vox": G.vox, "origin": G.origin.round(4).tolist(),
       "extent": (np.array(G.shape) * G.vox).round(2).tolist(), "chain_err_m": chain_err, "known": known,
       "up_check": {k: G.meta["up_check"].get(k) for k in ("ok", "problems", "plane_normal", "plane_d")
                    if k in G.meta["up_check"]},
       "walk": G.meta.get("walk"), "probes": G.meta.get("probes"), "reachable_cells": G.meta.get("reachable_cells"),
       "surface_cells": int(G.surf.sum()),
       "his_cameras": {"n": len(P), "inside_blocked": int(G.occupied(P).sum()),
                       "clearance_p10_50_90": q3(G.clearance(P)), "over_walk_map_p10_50_90": q3(P[:, 2] - wk),
                       "no_walk_map": int((~np.isfinite(wk)).sum()), "over_surface_below_p10_50_90": q3(P[:, 2] - gb),
                       "pitch_deg_p10_50_90": q3(np.degrees(np.arcsin(np.clip(fw[:, 2], -1, 1))))},
       "planner_commit_note": "built with the --planner worktree's tree_plan (read-only)",
       "seconds": round(time.perf_counter() - t0, 1)}
(W / "grid_report.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
print(json.dumps(rep, default=float))
