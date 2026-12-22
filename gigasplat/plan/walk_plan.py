"""Walk plan (lane walk-plan, docs/wip/walk-plan.md): the world planned along the maintainer's own walk.

He walks the path he wants most detailed in the World Labs web app (step, generate, step again; several lines to the
places that need more). ``WalkMould`` is the viewer planner (``viewer_plan.ViewerMould``) with one change of input:
its candidate stations stand on his lines instead of the whole walk lattice.

- Lines: one or more walks, each a list of camera positions in the planner frame, in walk order (``walks``).
  ``walk_lines`` splits one web walk into lines at its branch points (a step that starts from an earlier frame).
- Stations: the lines are sampled every ``SAMPLE_M``; foot variant at ``cam_height`` over the ground under the line
  (the viewer zone, else the first surface under his camera); drone variant adds ``walk_tiers_m`` (3, 12, 48 m) over
  the same ground and the viewer-zone goal ring (``goal_ring``, direct). Spacing: one Poisson sample per tier,
  outward by geodesic distance, radius r_i = s0 / w_i ** ``walk_weight_power`` (w = how densely he walked there:
  his cameras within ``walk_weight_r`` of the sample, mean 1, clipped to [1/3, 3] x s0); s0 is set so each tier has
  ``walk_station_factor`` x (max_views - 1) / node_views_max candidate stations, so the plan fits the cap with room
  for the gain choice. ``b`` = 2 r (the planner's 0.5 b station rule = the line spacing).
- Views: as the planner does (bands outward, gain over the whole sphere, the Y3 window, Z4 / Z5, pruning to
  ``max_views``, Z14 packing, copy check). The frontier fallback is off (its stations leave his lines); in the drone
  variant the 0.5 b rule and Z1 heaps count stations of the same tier only (the tiers stack by design).
- His frames (``walk_frames``: id, c2w, fov) and ``walk_context``: "poses" (default) uses his poses only; "frames"
  puts his frames first in every request's context (most overlapping, up to ``request_context_max``) and the copy
  check runs against them. Both modes report how many kept targets would copy one of his frames (``copy_vs_his``).
- Reach (N1b W1, ``walk_reach``): "walk" (default) seeds the geodesic field at the photo and along his walk (his
  cameras and his segments free of voxels; drone at his heights, foot at eye height under them), so every place he
  walked is reachable; "photo" = the field from the photo only (N1).
"""
from __future__ import annotations

import copy
import json
import math
import pathlib

import numpy as np

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan import viewer_plan as vpl
from gigasplat.plan.tree_order import band_of, geo_field, los_free
from gigasplat.plan.viewer_plan import ViewerMould, copy_flags

# N1e W10, a path scene without a splat (``walk_scene: path``; the grid carries ``known_occ``, the seen-occupied
# voxels; unknown space is stored blocked like occupied): corridor known targets + shell targets, tube for standing
CORRIDOR_M = 15.0           # known targets count within this horizontal distance of his path line
SHELL_STEP_M, SHELL_R_M, SHELL_ELEV_DEG, SHELL_NDIR = 2.0, 6.0, 60.0, 256
TUBE_M = 1.5                # stations may stand in unknown space within this radius of his path line (he walked there)
HIS_MIN_M = 0.5             # no new view within this distance of one of his frames (Atlas 422: a pure rotation)
SHELL_KEY_M = 0.25          # shell visibility cached per station bin (planning approximation)
START_M = 6.0               # N1f: the path start reported apart (the first metres of his walk from the photo)
PAD_M = 10.0                # N1g W14: a path scene's grid covers his path tube plus this much on every side
# N1h W15: the photo view sphere (cameras this far from the photo, first that is free; elevations; azimuth step)
SPHERE_R_M = (0.75, 1.0, 0.55)
SPHERE_PITCH = (-50.0, -25.0, 0.0, 25.0, 50.0)
SPHERE_YAW_DEG = 30.0
# N1k W18: the outside-in sphere (camera at photo - R d, looking along d through the photo; the largest R that stands)
SPHERE_OUT_R_M = (3.0, 2.5, 2.0, 1.5, 1.0, 0.5)
GROUND_MIN_M = 0.3          # W18 / row C: a pulled camera stands at least this high over the seen ground
PULL_R_M = (2.0, 1.5, 1.0, 0.5)   # row C: path views pulled back along their view (largest that stays in the tube)
W9_NEAR_M = 4.0             # W9 / W20: views (and his frames) within this distance count for a station
BUDGET_W9_SLACK = 0.03      # N1m: the budget trim may lower W9 at the last station by this much (floor walk_sphere_w9)

SAMPLE_M = 0.5              # line sampling step (m)
CLIP = 3.0                  # station radius within [s0 / CLIP, s0 * CLIP]
WALK_DEFAULTS = {"walk_variant": None, "walks": None, "walk_frames": None, "walk_bought": None,   # N1o
                 # N1p: bought views that are not known (failed, holdout: [{id, c2w, fov, why}]), never planned again;
                 # the letter of new node ids (default N), so a re-plan never reuses the id of a bought view
                 "walk_refused": None, "walk_node_prefix": None,
                 "walk_tiers_m": [3.0, 12.0, 48.0],
                 "walk_station_factor": 2.0, "walk_weight_power": 1.0, "walk_weight_r": 0.0,
                 "walk_context": "poses", "walk_ring": True, "walk_reach": "walk",
                   # N1d walk_height (was not registered: normalize_settings dropped it); N1e W10 walk_scene
                   "walk_height": "ground", "walk_scene": None,
                   # N1f W12: views per station in a path scene (the viewer's node_views_max 1 elsewhere); opt-in:
                   # 3 raised t2 W9 at caps 96 / 128 but lowered foot3 64 and the cone's shell coverage (N1f)
                   "walk_path_views": 1,
                   # N1h W15: the photo view sphere in a path scene, until W9 at station 0 reaches walk_sphere_w9
                   "walk_photo_sphere": True, "walk_sphere_w9": 0.9,
                   # N1k W18: "inside" (W15: cameras 0.55-1 m out along the view) or "outside" (cameras behind the
                   # photo, looking through it); row C: path views pulled back along their view up to this (m).
                   # N1l (lead): row C is the default; both are read in path scenes only (non-path plans unchanged)
                   "walk_photo_sphere_mode": "outside", "walk_pullback_m": 2.0,
                   # N1k row D: "pair" (Y3: a second look needs a near-pair gain) or "w9" (it also passes when it adds
                   # >= SECOND_W9_SHARE of the W9 direction set at its own camera)
                   "walk_second_look": "pair",
                   # N1l W21: the outside-in sphere at the last station of his path, in the last request; N1m (lead):
                   # on by default (the pick C+W21), read in path scenes only
                   "walk_end_sphere": True,
                   # N1m: at most this many new views (None: off), trimmed by least objective loss (budget_trim)
                   "walk_view_budget": None,
                   # N1m: tie-break of the trim among views of equal objective loss: "pair" (the weight it holds as a
                   # second view first, then its own W9 directions) or "w9" (W9 first)
                   "walk_budget_tie": "pair"}
REFUSED_SAME_DEG = 22.5     # N1p: a camera within HIS_MIN_M of a failed / holdout one and this close in axis is its pose
SPHERE_SAME_DEG = 12.5      # N1p: half the sphere's pitch step: the same sphere direction, whatever the radius
SECOND_W9_SHARE = 0.05      # row D: the new W9 direction share that lets a second look pass


# ---------------------------------------------------------------- his web walk -> the planner frame
def rub_to_plan(frame_fix) -> np.ndarray:
    """Atlas "rub" world (= the raw PLY frame, S17 G2) -> the planner's corrected frame: frame_fix @ (x, z, -y).
    The same chain as ``growth_tree_show.ply_to_tree_frame`` (PLY flip, then Y-up -> Z-up) under the scene's
    frame_fix (SH2: his frame 000 lands on the planner's photo pose at 0 mm)."""
    from gigasplat.blender.axes import to_blender

    ff = np.asarray(frame_fix, np.float64)[:3, :3]
    return ff @ (np.asarray(to_blender(np.eye(3)), np.float64).T @ np.diag([1.0, -1.0, -1.0]))


def quat_xyzw(q) -> np.ndarray:
    x, y, z, w = np.asarray(q, np.float64) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_atlas_walk(cameras_json, frame_fix) -> list:
    """web-import ``cameras.json`` (Atlas frames, rub, quaternion x y z w; frame 0 = the posed photo) -> frames in
    the planner frame: [{"id", "c2w" (4x4, rub columns), "fov" (deg), "position"}] in file (creation) order."""
    frames = json.loads(pathlib.Path(cameras_json).read_text(encoding="utf-8"))["frames"]
    M = rub_to_plan(frame_fix)
    out = []
    for n, f in enumerate(frames):
        e, k = f["camera"]["extrinsics"], f["camera"]["intrinsics"]
        if e.get("coordinateSystem", "rub") != "rub":
            raise ValueError(f"frame {n}: coordinate system {e.get('coordinateSystem')}")
        c2w = np.eye(4)
        c2w[:3, :3] = M @ quat_xyzw(e["quaternion"])
        c2w[:3, 3] = M @ np.asarray(e["position"], np.float64)
        out.append({"id": n, "c2w": c2w, "fov": math.degrees(2 * math.atan(k["width"] / 2 / k["fx"])),
                    "position": c2w[:3, 3].copy()})
    return out


def walk_lines(P) -> list:
    """One web walk (positions in creation order) -> lines (lists of indices). Each step starts from the nearest
    earlier camera (the web app steps from the current view); a step whose start is not the previous camera opens
    a new line from that start (a branch)."""
    P = np.asarray(P, np.float64)
    if len(P) == 0:
        return []
    lines, cur = [], [0]
    for i in range(1, len(P)):
        j = int(np.argmin(np.linalg.norm(P[:i] - P[i], axis=1)))
        if j == cur[-1]:
            cur.append(i)
        else:
            lines.append(cur)
            cur = [j, i]
    lines.append(cur)
    return lines


def walk_settings(frames, lines=None, variant="foot") -> dict:
    """Settings for ``tp.plan`` from his frames: walks (positions per line) and walk_frames (generated frames, not
    the photo, for the context modes and the copy report)."""
    P = np.array([f["position"] for f in frames])
    lines = walk_lines(P) if lines is None else lines
    return {"walk_variant": variant, "walks": [P[ln].round(4).tolist() for ln in lines],
            "walk_frames": [{"id": int(f["id"]), "c2w": np.round(f["c2w"], 7).tolist(), "fov": round(float(f["fov"]), 4)}
                            for f in frames if int(f["id"]) != 0]}


def _poisson(P, r, order):
    acc, ar, keep = np.zeros((len(P), 3)), np.zeros(len(P)), []
    na = 0
    for i in order:
        if na and (np.linalg.norm(acc[:na] - P[i], axis=1) < np.minimum(r[i], ar[:na])).any():
            continue
        acc[na], ar[na] = P[i], r[i]
        na += 1
        keep.append(i)
    return np.asarray(keep, np.int64)


def _q(a):
    a = np.asarray(a, np.float64)
    a = a[np.isfinite(a)]
    return [round(float(x), 2) for x in np.percentile(a, [10, 50, 90])] if len(a) else None


# ---------------------------------------------------------------- N1d W9: "all directions" as a metric
def path_stations(lines, step=2.0) -> np.ndarray:
    """Points every ``step`` m along each of his lines (his camera heights interpolated) and each line's end."""
    out = []
    for L in lines:
        L = np.asarray(L, np.float64).reshape(-1, 3)
        if len(L) < 2:
            out.append(L)
            continue
        sl = np.linalg.norm(np.diff(L, axis=0), axis=1)
        ca = np.r_[0.0, np.cumsum(sl)]
        a = np.r_[np.arange(0.0, ca[-1], step), ca[-1]]
        out.append(np.stack([np.interp(a, ca, L[:, i]) for i in range(3)], axis=1))
    return np.concatenate(out) if out else np.zeros((0, 3))


def direction_cover(stations, views, near=4.0, elev=60.0, ndir=4000) -> dict:
    """N1d W9: per station, the share of the view sphere between -``elev`` and +``elev`` deg elevation (directions
    of ``tp.fib_dirs``, the planner's candidate sphere; uniform in solid angle) that falls inside the frustum of a
    view whose camera stands within ``near`` m (directions from the view's own camera). ``views``: [{"c2w" 4x4 (rub
    columns, forward -z), "fov_h", "fov_v"} deg]. -> {"stations", "mean", "min", "worst" [[i, xyz, share]] x 3,
    "shares"}"""
    S = np.asarray(stations, np.float64).reshape(-1, 3)
    D = tp.fib_dirs(int(ndir))
    D = D[np.abs(D[:, 2]) <= math.sin(math.radians(elev)) + 1e-12]
    C = [np.asarray(v["c2w"], np.float64) for v in views]
    O = np.array([c[:3, 3] for c in C]).reshape(-1, 3)
    sh = np.zeros(len(S))
    for i, p in enumerate(S):
        cov = np.zeros(len(D), bool)
        for j in np.flatnonzero(np.linalg.norm(O - p, axis=1) <= near) if len(O) else []:
            dc = D @ C[j][:3, :3]
            f = -dc[:, 2]
            hh, hv = math.radians(float(views[j]["fov_h"])) / 2, math.radians(float(views[j]["fov_v"])) / 2
            cov |= (f > 1e-9) & (np.abs(np.arctan2(dc[:, 0], f)) <= hh) & (np.abs(np.arctan2(dc[:, 1], f)) <= hv)
        sh[i] = cov.mean()
    w = np.argsort(sh, kind="stable")[:3]
    return {"stations": int(len(S)), "near_m": near, "elev_deg": elev, "dirs": int(len(D)), "views": int(len(C)),
            "mean": round(float(sh.mean()), 4) if len(S) else None, "min": round(float(sh.min()), 4) if len(S) else None,
            "worst": [[int(i), np.round(S[i], 2).tolist(), round(float(sh[i]), 4)] for i in w],
            "shares": np.round(sh, 4).tolist()}


def his_w9_views(frames, w=None, h=None) -> list:
    """N1k W20: his web frames (``walk_frames``: id, c2w, fov; the photo = his 000 included) as ``direction_cover``
    views (Atlas aspect). They are in the fusion (N1c W5), so W9 counts them like R9 does (N1f W13)."""
    out = []
    for f in frames or []:
        fh = float(f["fov"])
        fv = math.degrees(2 * math.atan(math.tan(math.radians(fh) / 2) * float(h or vc.ATLAS_H) / float(w or vc.ATLAS_W)))
        out.append({"c2w": np.asarray(f["c2w"], np.float64), "fov_h": fh, "fov_v": fv, "id": f"his-{int(f['id']):03d}"})
    return out


def frame_w9_views(S) -> list:
    """N1o: the frames already in the fusion before this plan: his web frames and the bought views (``walk_bought``:
    id, c2w, fov) as ``direction_cover`` views; W9 counts both."""
    out = his_w9_views(S.get("walk_frames") or [])
    for b in S.get("walk_bought") or []:
        v = his_w9_views([{"id": 0, "c2w": b["c2w"], "fov": b["fov"]}])[0]
        out.append(dict(v, id=str(b["id"])))
    return out


def w9_cover(lines, views, frames=None, step=2.0) -> dict:
    """N1k W20: W9 over his path stations every ``step`` m, his frames counted as views (``his_w9_views``)."""
    return direction_cover(path_stations(lines, step), list(views) + his_w9_views(frames), W9_NEAR_M, 60.0, 4000)


def w9_dirs(elev=60.0, ndir=4000) -> np.ndarray:
    """The W9 direction set (``direction_cover``): ``tp.fib_dirs`` between -``elev`` and +``elev`` deg."""
    D = tp.fib_dirs(int(ndir))
    return D[np.abs(D[:, 2]) <= math.sin(math.radians(elev)) + 1e-12]


def frustum_mask(D, R, fov_h, fov_v) -> np.ndarray:
    """Which directions ``D`` fall inside the frustum of a camera with rotation ``R`` (rub columns, forward -z)."""
    dc = np.asarray(D, np.float64) @ np.asarray(R, np.float64)
    f = -dc[:, 2]
    a, b = math.radians(float(fov_h)) / 2, math.radians(float(fov_v)) / 2
    return (f > 1e-9) & (np.abs(np.arctan2(dc[:, 0], f)) <= a) & (np.abs(np.arctan2(dc[:, 1], f)) <= b)


def new_dir_share(o, R, fov_h, fov_v, views, near=W9_NEAR_M, D=None) -> float:
    """N1k row D: the share of the W9 direction set inside the frustum of a candidate camera at ``o`` that no view of
    ``views`` (``direction_cover`` dicts: emitted views, his frames) standing within ``near`` m already holds."""
    D = w9_dirs() if D is None else D
    m = frustum_mask(D, R, fov_h, fov_v)
    o = np.asarray(o, np.float64)
    for v in views:
        if not m.any():
            break
        c = np.asarray(v["c2w"], np.float64)
        if float(np.linalg.norm(c[:3, 3] - o)) <= near:
            m &= ~frustum_mask(D, c[:3, :3], v["fov_h"], v["fov_v"])
    return float(m.sum()) / max(1, len(D))


# ---------------------------------------------------------------- N1k W19: comparison metrics
def nmv_share(tpos, ci, si, cams, sel, deg=8.0) -> dict:
    """W19 NMV over the targets ``sel``: the share seen by >= 2 (and >= 3) covering views whose viewing directions
    (target -> camera) spread by >= ``deg`` (the largest pairwise angle). ``ci``, ``si``: covering (view, target)
    pairs (``vc.cover_pairs``); ``cams``: view centres."""
    sel = np.asarray(sel, np.int64)
    if not len(sel):
        return {"targets": 0, "ge2": None, "ge3": None, "deg": deg}
    C = np.asarray(cams, np.float64).reshape(-1, 3)
    m = np.isin(si, sel)
    ci, si = np.asarray(ci)[m], np.asarray(si)[m]
    o = np.lexsort((ci, si))
    ci, si = ci[o], si[o]
    st = np.flatnonzero(np.r_[True, si[1:] != si[:-1]]) if len(si) else np.zeros(0, np.int64)
    en = np.r_[st[1:], len(si)]
    cos_d = math.cos(math.radians(deg))
    n2 = n3 = 0
    for a, b in zip(st, en):
        cc = np.unique(ci[a:b])
        if len(cc) < 2:
            continue
        u = C[cc] - np.asarray(tpos[si[a]], np.float64)
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-12)
        if float((u @ u.T).min()) <= cos_d + 1e-12:
            n2 += 1
            n3 += int(len(cc) >= 3)
    n = len(sel)
    return {"targets": int(n), "ge2": round(n2 / n, 4), "ge3": round(n3 / n, 4), "deg": deg}


def anchor_share(g, kocc, views, w=32, h=18, tmax=300.0) -> dict:
    """W19 ANCHOR: per view (``direction_cover`` dicts), the share of its ``w`` x ``h`` rays whose first hit is a
    seen-occupied voxel (``kocc``: what the photo and his frames saw; unknown space is stored blocked, so a first hit
    there or no hit is not anchored). -> {"per_view", "median", "min"}"""
    kocc = np.asarray(kocc, bool)
    per = []
    for v in views:
        m = np.asarray(v["c2w"], np.float64)
        th = math.tan(math.radians(float(v["fov_h"])) / 2)
        tv = math.tan(math.radians(float(v["fov_v"])) / 2)
        xs = ((np.arange(w) + 0.5) / w * 2 - 1) * th
        ys = ((np.arange(h) + 0.5) / h * 2 - 1) * tv
        X, Y = np.meshgrid(xs, ys)
        loc = np.stack([X.ravel(), Y.ravel(), -np.ones(X.size)], 1)
        d = loc @ m[:3, :3].T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        hit, _ = g.march(np.repeat(m[:3, 3][None], len(d), 0), d, tmax=tmax)
        hit = np.asarray(hit)
        ok = hit >= 0
        a = np.zeros(len(d), bool)
        a[ok] = kocc[hit[ok]]
        per.append(round(float(a.mean()), 4))
    return {"per_view": per, "views": len(per), "rays": [w, h],
            "median": round(float(np.median(per)), 4) if per else None, "min": round(float(min(per)), 4) if per else None}


# ---------------------------------------------------------------- N1e W10: a path scene without a splat
def seg_dist(P, lines, horizontal=False) -> np.ndarray:
    """Distance of each point to the nearest segment of his lines (xy only with ``horizontal``)."""
    P = np.atleast_2d(np.asarray(P, np.float64))
    k = 2 if horizontal else 3
    out = np.full(len(P), np.inf)
    for L in lines:
        L = np.asarray(L, np.float64).reshape(-1, 3)[:, :k]
        for a, b in (zip(L[:-1], L[1:]) if len(L) > 1 else [(L[0], L[0])]):
            ab = b - a
            t = np.clip(((P[:, :k] - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
            out = np.minimum(out, np.linalg.norm(P[:, :k] - (a + t[:, None] * ab), axis=1))
    return out


def carve_tube(g, known, lines, r=TUBE_M) -> int:
    """W10 standing: unknown voxels (blocked, not seen-occupied) within ``r`` m of his path line (his heights) become
    free space (dist 1, a safe sphere-tracing step; the rest of the field stays conservative). Seen-occupied voxels
    stay. Mutates ``g.dist``. -> voxels carved."""
    top, n = np.array(g.shape) - 1, 0
    for L in lines:
        L = np.asarray(L, np.float64).reshape(-1, 3)
        for a, b in (zip(L[:-1], L[1:]) if len(L) > 1 else [(L[0], L[0])]):
            q0 = np.clip(g.ijk(np.minimum(a, b) - r), 0, top)
            q1 = np.clip(g.ijk(np.maximum(a, b) + r), 0, top)
            Q = np.stack(np.meshgrid(*[np.arange(q0[d], q1[d] + 1) for d in range(3)], indexing="ij"), -1).reshape(-1, 3)
            f = g.flat(Q[seg_dist(g.centre(Q), [[a, b]]) <= r])
            m = (g.dist[f] == 0) & ~known[f]
            g.dist[f[m]] = 1
            n += int(m.sum())
    return n


def fill_walk(g, lines, hag, r=TUBE_M) -> int:
    """N1f W11: in a path scene the standing tube needs no seen ground. Walk-map columns within ``r`` m (xy) of his
    path line that have no walkable ground get his camera height at the nearest point of the line (interpolated
    along the segment) minus ``hag`` (his median height over the seen ground). Mutates ``g.walk``. -> columns."""
    n, top = 0, np.array(g.walk.shape) - 1
    for L in lines:
        L = np.asarray(L, np.float64).reshape(-1, 3)
        for a, b in (zip(L[:-1], L[1:]) if len(L) > 1 else [(L[0], L[0])]):
            q0 = np.clip(np.floor((np.minimum(a, b)[:2] - r - g.origin[:2]) / g.vox).astype(np.int64), 0, top)
            q1 = np.clip(np.floor((np.maximum(a, b)[:2] + r - g.origin[:2]) / g.vox).astype(np.int64), 0, top)
            ii, jj = (x.ravel() for x in np.meshgrid(np.arange(q0[0], q1[0] + 1), np.arange(q0[1], q1[1] + 1),
                                                     indexing="ij"))
            X = np.c_[g.origin[0] + (ii + 0.5) * g.vox, g.origin[1] + (jj + 0.5) * g.vox]
            ab = (b - a)[:2]
            t = np.clip(((X - a[:2]) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
            k = (np.linalg.norm(X - (a[:2] + t[:, None] * ab), axis=1) <= r) & ~np.isfinite(g.walk[ii, jj])
            g.walk[ii[k], jj[k]] = a[2] + t[k] * (b[2] - a[2]) - hag
            n += int(k.sum())
    return n


def pad_grid(g, points, margin=TUBE_M + PAD_M):
    """N1g W14: the grid of a path scene grown to cover ``points`` (his path cameras) plus ``margin`` m on every
    side. New voxels are unknown space as the depth grid stores it: blocked (dist 0), not seen-occupied (``known_occ``
    False, so transparent for the shell targets; ``carve_tube`` frees the tube in them), no ground, no walk map, no
    surface / reach cell. Each low side grows by whole coverage cells, so old voxels and cells keep their world
    positions; the old distance field is clamped to the distance to a grown face (the blocked voxels next to it). The
    probe lattice's cell indices are renumbered. ``g`` is not changed. -> (grid, info)."""
    P = np.asarray(points, np.float64).reshape(-1, 3)
    c, old = int(g.cell), np.array(g.shape, np.int64)
    lo = np.maximum(0, np.ceil((g.origin - (P.min(0) - margin)) / g.vox - 1e-9)).astype(np.int64)
    lo = -(-lo // c) * c
    hi = np.maximum(0, np.ceil(((P.max(0) + margin) - (g.origin + old * g.vox)) / g.vox - 1e-9)).astype(np.int64)
    info = {"margin_m": round(float(margin), 3), "pad_lo_vox": lo.tolist(), "pad_hi_vox": hi.tolist(),
            "shape_old": old.tolist()}
    if not (lo.any() or hi.any()):
        return g, dict(info, shape=old.tolist())
    new = old + lo + hi
    sl = tuple(slice(int(a), int(a + n)) for a, n in zip(lo, old))
    d3 = np.zeros(tuple(new), np.uint8)
    d3[sl] = g.dist.reshape(tuple(old))
    D, cap = d3[sl], int(min(255, max(1, int(g.dist.max()))))
    for a in range(3):
        w = int(min(old[a], cap))
        sh = [1, 1, 1]
        sh[a] = w
        for grown, part, ramp in ((lo[a], slice(0, w), np.arange(1, w + 1)),
                                  (hi[a], slice(int(old[a]) - w, int(old[a])), np.arange(w, 0, -1))):
            if grown:
                ix = [slice(None)] * 3
                ix[a] = part
                v = D[tuple(ix)]
                np.minimum(v, ramp.astype(np.uint8).reshape(sh), out=v)
    k3 = np.zeros(tuple(new), bool)
    if getattr(g, "known_occ", None) is not None:
        k3[sl] = np.asarray(g.known_occ, bool).reshape(tuple(old))

    def cols(m):
        if m is None:
            return None
        out = np.full((int(new[0]), int(new[1])), np.nan, np.asarray(m).dtype)
        out[sl[0], sl[1]] = m
        return out

    oc, nc, co = -(-old // c), -(-new // c), lo // c
    csl = tuple(slice(int(a), int(a + n)) for a, n in zip(co, oc))

    def cells(m):
        out = np.zeros(tuple(nc), bool)
        out[csl] = np.asarray(m, bool).reshape(tuple(oc))
        return out.ravel()

    meta = dict(g.meta, w14_pad=info)
    G = tp.Grid(g.origin - lo * g.vox, g.vox, tuple(new), None, d3.ravel(), cols(g.ground), cells(g.surf),
                cells(g.reach), c, meta, walk=cols(g.walk))
    G.known_occ = k3.ravel()
    if g.lat is not None:
        G.lat = dict(g.lat)
        if len(g.lat["pc"]):
            q = np.unravel_index(np.asarray(g.lat["pc"], np.int64), tuple(oc))
            G.lat["pc"] = np.ravel_multi_index(tuple(q[a] + co[a] for a in range(3)), tuple(nc)).astype(
                np.asarray(g.lat["pc"]).dtype)
    info.update(shape=new.tolist(), voxels_added=int(np.prod(new) - np.prod(old)))
    return G, info


class Shell:
    """W10 "to generate" targets: at path samples every ``step`` m (his heights), the directions of ``tp.fib_dirs``
    within +-``elev`` deg whose ray from the sample meets unknown space (or leaves the grid) before any seen-occupied
    voxel: a direction his frames never saw; one target per direction at ``radius`` m. Seeing them: unknown voxels
    are transparent, seen-occupied ones block (``visible``). The need is a known target's at ``radius`` m."""

    def __init__(self, g, known, lines, step=SHELL_STEP_M, radius=SHELL_R_M, elev=SHELL_ELEV_DEG, ndir=SHELL_NDIR):
        self.g, self.known = g, known
        st = path_stations(lines, step)
        D = tp.fib_dirs(int(ndir))
        D = D[np.abs(D[:, 2]) <= math.sin(math.radians(elev)) + 1e-12]
        o, d = np.repeat(st, len(D), 0), np.tile(D, (len(st), 1))
        hit, _ = g.march(o, d, tmax=vpl.VIEW_TMAX, maxit=vc.MAXIT)
        keep = (hit < 0) | ~known[np.maximum(hit, 0)]
        self.pos, self.dir = o[keep] + radius * d[keep], d[keep]
        self.sample = np.repeat(np.arange(len(st)), len(D))[keep]
        self.need = float(np.clip(1000.0 * vc.ALPHA * radius, vc.G_MIN_MM, vc.BASE_MM) / 1000.0 * 2 ** vc.HOLE_OCTAVES)
        self.info = {"samples": int(len(st)), "dirs_per_sample": int(len(D)), "candidates": int(len(o)),
                     "targets": int(keep.sum()), "seen_dropped": int((~keep).sum()), "radius_m": radius,
                     "need_m_per_px": round(self.need, 4)}

    def __len__(self):
        return len(self.pos)

    def free(self, o, ids):
        """True where the segment o -> target crosses no seen-occupied voxel (samples every voxel)."""
        g, out = self.g, np.ones(len(ids), bool)
        rel = self.pos[ids] - o
        dist = np.linalg.norm(rel, axis=1)
        u = rel / np.maximum(dist, 1e-12)[:, None]
        for a in range(0, len(ids), 512):
            dd, uu = dist[a:a + 512], u[a:a + 512]
            s = (np.arange(int(math.ceil(dd.max() / g.vox)) + 1) + 0.5) * g.vox
            q = g.ijk((o + uu[:, None, :] * s[None, :, None]).reshape(-1, 3))
            ok = g.inb(q)
            blk = np.zeros(len(q), bool)
            blk[ok] = self.known[g.flat(q[ok])]
            out[a:a + 512] = ~(blk.reshape(len(dd), len(s)) & (s[None, :] < dd[:, None] - g.vox)).any(1)
        return out

    def visible(self, o, gpx=vpl.GPX_FLOOR, ids=None):
        """Shell targets a camera at ``o`` sees: within the need at ``gpx`` m per px per m, incidence on the shell
        (the camera ray within INC_DEG of the shell direction), no seen-occupied voxel on the way. ``ids``: test
        only these. -> (ids, rel float32, dist float32)."""
        o = np.asarray(o, np.float64)
        c = np.arange(len(self)) if ids is None else np.asarray(ids, np.int64)
        rel = self.pos[c] - o
        d = np.linalg.norm(rel, axis=1)
        k = (gpx * d <= self.need) & (d > 1e-6) & (np.einsum("ij,ij->i", rel, self.dir[c])
                                                  >= math.cos(math.radians(vc.INC_DEG)) * d)
        c, rel, d = c[k], rel[k], d[k]
        if ids is None and len(c):
            f = self.free(o, c)
            c, rel, d = c[f], rel[f], d[f]
        return c, rel.astype(np.float32), d.astype(np.float32)

    def covered(self, views):
        """Shell targets inside a view's frame (border, Atlas aspect), at the frame's GSD within the need, seen
        (``visible``). ``views``: vc.view_list dicts (c, R, hfov, w, h). -> bool per target."""
        cov = np.zeros(len(self), bool)
        for v in views:
            ids, rel, d = self.visible(v["c"], gpx=2.0 * math.tan(math.radians(v["hfov"]) / 2) / v["w"])
            loc = rel.astype(np.float64) @ np.asarray(v["R"], np.float64)
            z, th = -loc[:, 2], math.tan(math.radians(v["hfov"]) / 2) * (1 - vc.BORDER)
            m = (z > 1e-6) & (np.abs(loc[:, 0]) <= th * z) & (np.abs(loc[:, 1]) <= th * v["h"] / v["w"] * z)
            cov[ids[m]] = True
        return cov


def his_view_list(frames, w=None, h=None) -> list:
    """N1f W13: his web frames (``walk_frames``: id, c2w, fov) as vc.view_list dicts (Atlas aspect)."""
    out = []
    for f in frames or []:
        m = np.asarray(f["c2w"], np.float64)
        out.append({"id": f"his-{int(f['id']):03d}", "c": m[:3, 3], "R": m[:3, :3], "hfov": float(f["fov"]),
                    "w": int(w or vc.ATLAS_W), "h": int(h or vc.ATLAS_H),
                    "pitch": math.degrees(math.asin(float(np.clip(-m[2, 2], -1.0, 1.0))))})
    return out


def w10_measure(g, known, tree, lines, his_pos, corridor=CORRIDOR_M, max_targets=100_000, his_frames=None,
                nmv_at=None, nmv_m=8.0):
    """The W10 row of a planned tree: corridor known coverage (the viewer measure's targets, tiers 3, on seen-occupied
    voxels within ``corridor`` m of his line; its report feeds the R checks), shell coverage, their mean (the
    objective), and how close the new views stand to his frames. N1f W13: his fusion-only frames (``his_frames``,
    the photo excluded: it is in the tree) are in the fusion, so they count as views in the pair share (R9); the
    coverage stays our views'. ``pair_share_own_views`` keeps the old value. -> (corridor report, w10 dict)."""
    views = [dict(v, w=vc.ATLAS_W, h=vc.ATLAS_H) for v in vc.view_list(tree)]
    v0 = min((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    trunk = next(np.asarray(n["position"], np.float64) for n in tree["nodes"] if n["id"] == v0["node"])
    Z, zst = vc.viewer_zone(g, trunk)
    vps, tier = vc.zone_viewpoints(g, Z, tiers_up=vc.EVAL_TIERS, cam_height=vc.EYE_M)
    tg = vc.Targets(g, vps, tier)
    tg.need = tg.need * vc.NEED_FACTOR
    on_known = known[tg.voxel]
    dk = seg_dist(tg.pos, lines, horizontal=True)
    inside = np.flatnonzero(on_known & (dk <= corridor))
    if len(inside) > max_targets:
        inside = np.sort(np.random.default_rng(0).choice(inside, max_targets, replace=False))
    rep, cov, pair = vc.evaluate(g, tg, views, inside)
    own = rep["pair_share"]
    hv = his_view_list([f for f in his_frames or [] if int(f["id"]) != 0])
    if hv:                                              # W13: his fusion-only frames pair with ours and each other
        rep["pair_share"] = vc.evaluate(g, tg, views + hv, inside)[0]["pair_share"]
    rep.update(pair_share_own_views=own, his_frames_in_pairs=len(hv))
    rep.update(zone_m2=zst["area_m2"], viewpoints=int(len(tg.vps)), targets_all=int(len(tg)),
               sampled=int(len(inside)), tiers_up=vc.EVAL_TIERS, need_factor=vc.NEED_FACTOR, corridor_m=corridor)
    W = tg.weight
    sh = Shell(g, known, lines)
    scov = sh.covered(views)
    new = [v for v in tree["views"] if (v.get("order") or 0) > 1]        # order 1 = the photo (his 000)
    P = np.array([np.asarray(v["c2w"], np.float64)[:3, 3] for v in new]).reshape(-1, 3)
    H = np.asarray(his_pos, np.float64).reshape(-1, 3)
    dh = np.linalg.norm(P[:, None] - H[None], axis=2).min(1) if len(P) and len(H) else np.zeros(0)
    kc, sc = rep["coverage"], round(float(scov.mean()), 4) if len(sh) else 0.0
    out = {"known_coverage": kc, "shell_coverage": sc, "objective": round(0.5 * (kc + sc), 4),
           "known_pair_share": rep["pair_share"], "known_pair_share_own_views": own, "his_frames_in_pairs": len(hv),
           "targets_all": int(len(tg)), "on_unknown": int((~on_known).sum()),
           "known_outside_corridor": int((on_known & (dk > corridor)).sum()), "corridor_targets": int(len(inside)),
           "weight_share_corridor": round(float(W[on_known & (dk <= corridor)].sum() / W.sum()), 4),
           "shell": dict(sh.info, covered=int(scov.sum())),
           "views_within_his_min": int((dh < HIS_MIN_M).sum()),
           "min_dist_to_his_m": round(float(dh.min()), 3) if len(dh) else None}
    if nmv_at is not None:                              # N1k W19: NMV near the given stations, all fusion views
        A = np.asarray(nmv_at, np.float64).reshape(-1, 3)
        near = np.linalg.norm(tg.pos[inside][:, None] - A[None], axis=2).min(1) <= nmv_m
        sel = inside[near]
        allv = views + hv
        ci, si = vc.cover_pairs(g, tg, allv, targets=sel)
        out["nmv"] = dict(nmv_share(tg.pos, ci, si, [v["c"] for v in allv], sel), near_m=nmv_m, views=len(allv))
    return rep, out


# ---------------------------------------------------------------- the planner
class WalkMould(ViewerMould):
    def __init__(self, grid, S):
        # N1e W10: a path scene (no splat; unknown space stored blocked): the tube along his line is free to stand in
        self.path = str(S.get("walk_scene") or "").strip().lower() == "path"
        self.kocc = getattr(grid, "known_occ", None) if self.path else None   # not self.known (planner cells)
        if self.path and self.kocc is None:
            raise ValueError("walk_scene path: the grid carries no known_occ (seen-occupied voxels)")
        tube = carve_tube(grid, self.kocc, S.get("walks") or [], TUBE_M) if self.path else 0
        super().__init__(grid, S)
        self.w10 = {"tube_m": TUBE_M, "tube_carved_voxels": tube} if self.path else None
        self._shell, self._shell_cache, self._vis10 = None, {}, {}
        self.variant = str(S.get("walk_variant") or "foot").strip().lower()
        if self.variant not in ("foot", "drone"):
            raise ValueError(f"walk_variant {self.variant!r}: foot or drone")
        self.lines = [np.asarray(ln, np.float64).reshape(-1, 3) for ln in (S.get("walks") or []) if len(ln)]
        if not self.lines:
            raise ValueError("walk plan: no walks")
        self.ctx_mode = str(S.get("walk_context") or "poses").strip().lower()
        if self.ctx_mode not in ("poses", "frames"):
            raise ValueError(f"walk_context {self.ctx_mode!r}: poses or frames")
        self.reach = str(S.get("walk_reach") or "walk").strip().lower()
        if self.reach not in ("walk", "photo"):
            raise ValueError(f"walk_reach {self.reach!r}: walk or photo")
        # N1d: "ground" (eye height / tiers over the ground under his line) or "his" (tier 0 at his own camera
        # height along the line, ``walk_tiers_m`` over it; «тест 2»: his foot path 1.1-5.5 m over the ground)
        self.height_mode = str(S.get("walk_height") or "ground").strip().lower()
        if self.height_mode not in ("ground", "his"):
            raise ValueError(f"walk_height {self.height_mode!r}: ground or his")
        self.z8 = False                               # the frontier fallback's stations leave his lines
        if self.path:                                 # N1f W11: the photo end gets stations like the rest: the copy
            self.z2 = False                           # distance HIS_MIN_M from the photo and his frames replaces Z2
            # N1f W12: more views per station along his path (one station = one stack = one request, Atlas 422)
            self.vmax = max(1, int(S.get("walk_path_views") or 1))
            self.S["node_views_max"] = self.vmax
            self.stack_by_node = True
            self.w10["views_per_station"] = self.vmax
        if self.variant == "drone":
            self.z1 = False                           # the tiers stack over his line by design
            self.ring_on = bool(S.get("walk_ring", True))
            self.chain_info["goal_ring"] = self.ring_on
        self._his = None
        self._bought = None                             # N1o: the bought views (``walk_bought``), cast once
        self.walk_info = {"variant": self.variant, "context": self.ctx_mode, "lines": len(self.lines)}

    # ---- stations along his lines
    def grow_steps(self, st, pitch, hfov, D_photo):
        """No trunk steps: they stand inside the photo frustum, off his lines; his walk is the way out of the photo
        (the photo station's own views, Z2b, stay)."""
        self.walk_info["trunk_steps"] = "off (his line leaves the photo)"

    def candidates(self, trunk_pos, trunk_fov):
        self.trunk_T = int(self.gen_cnt)
        S, g = self.S, self.g
        if not S.get("fov_deg"):
            self.resolve_fov(trunk_fov)
        Q, lid, arc, sfree, cam, nseg, nfree = self.line_samples(trunk_pos)
        self._cand_rest(Q, lid, arc, sfree, cam, nseg, nfree, trunk_pos, trunk_fov)
        return self._C

    def line_samples(self, trunk_pos):
        """His lines sampled every SAMPLE_M: points, line id, arc length along his walk from the photo, free segment,
        his camera flag, segment counts."""
        g = self.g
        Q, lid, arc, sfree, cam = [], [], [], [], []
        seen = np.zeros((0, 3))                       # W1: arc length along his walk from the photo, per camera
        seen_arc = np.zeros(0)
        nseg = nfree = 0
        for k, L in enumerate(self.lines):
            if len(seen):
                j = int(np.argmin(np.linalg.norm(seen - L[0], axis=1)))
                a0 = float(seen_arc[j] + np.linalg.norm(seen[j] - L[0]))
            else:
                a0 = float(np.linalg.norm(L[0] - trunk_pos))
            sl = np.linalg.norm(np.diff(L, axis=0), axis=1)
            ca = a0 + np.r_[0.0, np.cumsum(sl)]
            fr = los_free(g, L[:-1], L[1:]) if len(L) > 1 else np.zeros(0, bool)
            nseg, nfree = nseg + len(fr), nfree + int(np.sum(fr))
            for s, (a, b) in enumerate(zip(L[:-1], L[1:])):
                n = max(1, int(math.ceil(sl[s] / SAMPLE_M)))
                t = np.arange(n) / n
                Q.append(a + t[:, None] * (b - a))
                lid += [k] * n
                arc.append(ca[s] + t * sl[s])
                sfree += [bool(fr[s])] * n
                cam += [True] + [False] * (n - 1)
            Q.append(L[-1:])
            lid.append(k)
            arc.append(ca[-1:])
            sfree.append(False)
            cam.append(True)
            seen, seen_arc = np.r_[seen, L], np.r_[seen_arc, ca]
        Q, lid, arc = np.concatenate(Q), np.asarray(lid), np.concatenate(arc)
        return Q, lid, arc, np.asarray(sfree, bool), np.asarray(cam, bool), nseg, nfree

    def _cand_rest(self, Q, lid, arc, sfree, cam, nseg, nfree, trunk_pos, trunk_fov):
        S, g = self.S, self.g
        V = np.concatenate(self.lines)
        steps = np.concatenate([np.linalg.norm(np.diff(L, axis=0), axis=1) for L in self.lines if len(L) > 1] or
                               [np.zeros(0)])
        r_w = float(S.get("walk_weight_r") or 0.0) or (2.0 * float(np.median(steps)) if len(steps) else 10.0)
        cnt = np.array([(np.linalg.norm(V - q, axis=1) < r_w).sum() for q in Q], np.float64)
        w = cnt / max(cnt.mean(), 1e-9)
        # the ground under his line: the viewer zone (else the walk map), else the first surface under his camera
        gz = g.walk_at(Q)
        if self.path:                                  # N1f W11: the tube needs no seen ground
            gz = self.path_ground(Q, gz, arc)
        src = np.where(np.isfinite(gz), 0, 1)
        gb = g.ground_below(Q)
        gz = np.where(np.isfinite(gz), gz, gb)
        self.walk_info["reach"] = {"mode": self.reach, "segments": nseg, "segments_free": nfree}
        if self.reach == "walk":
            self.walk_reach(Q, gz, arc, cam, sfree, trunk_pos)
        his_h = self.height_mode == "his"
        tiers = [float(h) for h in S.get("walk_tiers_m") or []] if self.variant == "drone" else []
        heights = [0.0] + tiers if his_h else [float(S["cam_height"])] + tiers
        cap = max(1, int(S.get("max_views") or 33) - 1)
        # N1f W12: in a path scene the views per station add directions; they do not thin the station supply (with
        # node_views_max 3 in the divisor, foot3 64 lost stations: s0 0.05 -> 0.258 m, objective 0.618 -> 0.564)
        nvm = 1 if self.path else max(1, int(S["node_views_max"]))
        n_t = max(1, int(round(float(S.get("walk_station_factor") or 2.0) * cap / nvm)))
        pw = float(S.get("walk_weight_power") if S.get("walk_weight_power") is not None else 1.0)
        deep = tp.fov_for_depth(S["fov_schedule"], 99, trunk_fov)
        out = {k: [] for k in ("pos", "tier", "geo", "r", "w", "hag", "D", "line", "arc")}
        info = {"samples": int(len(Q)), "length_m": round(float(sum(steps)) if len(steps) else 0.0, 1),
                "weight_r_m": round(r_w, 2), "weight_p10_50_90": _q(w), "ground_from_zone": int((src == 0).sum()),
                "ground_below_camera": int(((src == 1) & np.isfinite(gb)).sum()), "no_ground": int((~np.isfinite(gz)).sum()),
                "drop_below_line_m": _q(Q[:, 2] - gz), "target_per_tier": n_t, "tiers": []}
        s_ref = None
        for t, h in enumerate(heights):
            ok = np.isfinite(gz)
            P, wt, li, q0 = np.c_[Q[ok, :2], (Q[ok, 2] if his_h else gz[ok]) + h], w[ok], lid[ok], int(ok.sum())
            G, AR = gz[ok], arc[ok]
            T = np.full(len(P), t, np.int64)
            k = self.valid(P)
            P, T, wt, li, G, AR = P[k], T[k], wt[k], li[k], G[k], AR[k]
            k = self.node_ok(P, T)
            P, T, wt, li, G, AR = P[k], T[k], wt[k], li[k], G[k], AR[k]
            geo = self.field.at(P)
            hi_ = ~np.isfinite(geo) & ((T > 0) | his_h)   # high tiers above the geodesic field: the band of the eye
            if hi_.any():                              # point under them (the same place on his line)
                E = P[hi_].copy()
                E[:, 2] = G[hi_] + float(S["cam_height"])
                geo[hi_] = self.field.at(E)
            k = np.isfinite(geo) & (np.linalg.norm(P - trunk_pos, axis=1) > 0.25)
            if self.path:                              # W10: no view within HIS_MIN_M of one of his frames (422)
                k &= self.his_dist(P) >= HIS_MIN_M
            ti = {"tier": t, "height_m": h, "with_ground": q0, "valid": int(len(P)), "reachable": int(k.sum())}
            if self.path and len(AR):                  # N1j step 2: how far along his line the stations reach
                ti.update(arc_max_valid=round(float(AR.max()), 2),
                          arc_max_reachable=round(float(AR[k].max()), 2) if k.any() else None,
                          his_min_refused_last_6m=int((~(self.his_dist(P) >= HIS_MIN_M) & (AR > AR.max() - 6)).sum()))
            P, T, wt, li, geo, AR = P[k], T[k], wt[k], li[k], geo[k], AR[k]
            if not len(P):
                info["tiers"].append(dict(ti, stations=0))
                continue
            order = np.argsort(geo, kind="stable")
            rel = np.clip(1.0 / np.maximum(wt, 1e-6) ** pw, 1.0 / CLIP, CLIP)
            lo, hi = 0.05, max(1.0, float(np.ptp(P, axis=0).max()) * 2.0)
            for _ in range(30):                       # s0: the largest radius that still gives n_t stations
                mid = math.sqrt(lo * hi)
                if len(_poisson(P, mid * rel, order)) >= n_t:
                    lo = mid
                else:
                    hi = mid
            if lo <= 0.05 + 1e-9 and s_ref:            # too few points for n_t: the eye tier's spacing
                lo = s_ref
            s_ref = s_ref or lo
            keep = _poisson(P, lo * rel, order)
            hag = P[keep, 2] - g.walk_at(P[keep])
            out["pos"].append(P[keep])
            out["tier"].append(T[keep])
            out["geo"].append(geo[keep])
            out["r"].append(lo * rel[keep])
            out["w"].append(wt[keep])
            out["hag"].append(hag)
            out["D"].append(self.station_depth(P[keep], hag))
            out["line"].append(li[keep])
            out["arc"].append(AR[keep])
            info["tiers"].append(dict(ti, stations=int(len(keep)), s0_m=round(lo, 3)))
        if not out["pos"]:
            raise ValueError("walk plan: no station on his lines passed the planner's station tests")
        C = {k: np.concatenate(v) for k, v in out.items()}
        T = C["tier"]
        b0 = pg.spacing(C["D"], deep)
        self.band_w = float(np.median(b0[T == 0])) if (T == 0).any() else float(np.median(b0))
        C["band"] = (np.floor(C["geo"] / self.band_w) + 1).astype(np.int64)
        C["fov"] = np.where(T > 0, S["fov_up"] or S["fov_deg"], S["fov_deg"]).astype(np.float64)
        C["b"] = 2.0 * C["r"]
        # the planner's own keys only (the ring's chain_station extends every key of C); his weight and line apart
        self.walk_extra = {k: C.pop(k) for k in ("r", "w", "line", "arc")}
        a0 = float(arc.min()) if len(arc) else 0.0     # N1f: the stations of the path start (arc from his line start)
        st = np.flatnonzero(self.walk_extra["arc"] - a0 < START_M)
        info["start"] = {"m": START_M, "samples": int((arc - a0 < START_M).sum()),
                         "samples_with_ground_w11": int(((arc - a0 < START_M) & np.isfinite(gz)).sum()),
                         "stations": [[int(T[i]), np.round(C["pos"][i], 2).tolist(),
                                       round(float(self.walk_extra["arc"][i] - a0), 2)] for i in st]}
        self.cinfo = {"stations": int(len(T)), "per_tier": {int(t): int((T == t).sum()) for t in np.unique(T)},
                      "band_m": round(self.band_w, 3), "walk": True}
        info["stations"] = int(len(T))
        if self.path and s_ref:                       # N1h start rule: N0 carries the path station spacing, not
            w16 = self.walk_info.setdefault("w16", {})  # Z7a's cap spacing (ring clause / F1 of spacing_at)
            w16.update(trunk_b_cap_m=round(float(self.nodes[0]["b"]), 3), trunk_b_m=round(2.0 * float(s_ref), 3))
            self.nodes[0]["b"] = 2.0 * float(s_ref)
        self.walk_info.update(info)
        self._C = C

    # ---- N1e W10: a path scene without a splat
    def path_ground(self, Q, gz, arc):
        """N1f W11: the ground under his path where no seen ground lies under it: his camera height (interpolated
        along the line) minus his median height over the seen ground, written into the walk map within the tube
        (planner copy and the original grid: the node test, check_up and R1 read the walk map). N1g: "seen ground" is
        the original grid's walk map (``g0``): after W14 the viewer zone reached the padded path start, so the planner
        copy had ground there while the original map, which the node test reads, stayed empty. N1h W16: it runs once,
        before the trunk (``place_trunk``); a later call reads the filled map. -> gz."""
        if self.w10.get("w11") is not None:
            gz = self.g.walk_at(Q)
            self.w10["w11"]["still_without_at_stations"] = int((~np.isfinite(gz)).sum())
            return gz
        g0z = self.g0.walk_at(Q) if self.g0.walk is not None else gz
        fin = np.isfinite(g0z)
        rep = {"samples_without_seen_ground": int((~fin).sum()), "columns_filled": 0}
        if fin.any() and not fin.all():
            hag = float(np.median(Q[fin, 2] - g0z[fin]))
            for g in {id(x): x for x in (self.g, self.g0)}.values():
                rep["columns_filled"] += fill_walk(g, self.lines, hag, TUBE_M)
            gz = self.g.walk_at(Q)
            rep.update(his_median_height_m=round(hag, 3), still_without=int((~np.isfinite(gz)).sum()),
                       first_m=[round(float(a - arc.min()), 2) for a in arc[~fin][:12]])
        self.w10["w11"] = rep
        return gz

    # ---- N1h W16: in a path scene the trunk stands at the photo
    def zone_source(self, p0):
        z = getattr(self, "_zsrc", None)
        return z if z is not None else super().zone_source(p0)

    def place_trunk(self, p0):
        """N1h W16: in a path scene N0 stands at the photo position (his frame 000): W11 runs first, so the ground
        under the photo is his height minus his median height over the seen ground. The viewer zone keeps the source
        the old rule picks on the unfilled walk map (the holed start has no voxel under the photo). Other scenes:
        the old trunk rule."""
        if not self.path:
            return super().place_trunk(p0)
        p0 = np.asarray(p0, np.float64)
        self._zsrc = super().zone_source(p0)          # by the old rule, before W11 fills the walk map
        Q, _, arc, _, _, _, _ = self.line_samples(p0)
        self.path_ground(Q, self.g.walk_at(Q), arc)
        pos, _, _, how = super().place_trunk(p0)
        w11 = self.w10["w11"]
        hag = w11.get("his_median_height_m")
        if hag is None:
            hag = float(p0[2] - self.g.walk_at(p0[None])[0])
        self.walk_info["w16"] = {"trunk": "the photo position", "rule_on_w11_map": how,
                                 "rule_on_w11_map_moved_m": round(float(np.linalg.norm(np.asarray(pos) - p0)), 3),
                                 "zone_source": str(self._zsrc[1]), "ground_m": round(float(p0[2] - hag), 3),
                                 "hag_m": round(float(hag), 3)}
        return p0, float(self.g.clearance(p0[None])[0]), float(hag), "W16: the photo position (path scene)"

    # ---- N1h W15: the photo view sphere, the trunk's first generation after the photo
    def grow_trunk_mould(self, st, photo):
        if self.S.get("walk_node_prefix"):            # N1p: the photo station too (its sphere views are new ids)
            st["id"] = f"{self.S['walk_node_prefix']}{st['id'][1:]}"
        super().grow_trunk_mould(st, photo)
        if self.path and self.S.get("walk_photo_sphere", True):
            self.photo_sphere(st)

    def photo_sphere(self, st):
        """W15: views from cameras SPHERE_R_M from the photo (Atlas 422: not a pure rotation of the photo), looking
        out on every azimuth at elevations SPHERE_PITCH, chosen greedily by the W9 directions (-60..+60 deg, the
        metric of ``direction_cover``) they add at station 0 until W9 there reaches ``walk_sphere_w9``; then one up
        and one down when ``view_ok`` allows them. Out of the gain floor, the spacing rule and the order check (the
        trunk's own ring, one generation, first after the photo, first in request 1); kept: the copy check against
        the photo (and his frames when they are context) and HIS_MIN_M from the photo and his frames. Pruning and
        the known gate keep them (``sphere``)."""
        S, g = self.S, self.g
        target = float(S.get("walk_sphere_w9") or 0.9)
        p0, h0 = np.asarray(st["pos"], np.float64), float(st["heading"])
        fov = float(S["fov_deg"])
        fv = math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * float(S["render_h"]) / float(S["render_w"])))
        D = tp.fib_dirs(4000)
        D = D[np.abs(D[:, 2]) <= math.sin(math.radians(60.0)) + 1e-12]
        lay = [(float(y), float(p)) for p in SPHERE_PITCH for y in np.arange(0.0, 360.0, SPHERE_YAW_DEG)]
        lay += [(0.0, 90.0), (0.0, -90.0)]
        mode = str(S.get("walk_photo_sphere_mode") or "inside").strip().lower()
        if mode not in ("inside", "outside"):
            raise ValueError(f"walk_photo_sphere_mode {mode!r}: inside or outside")
        rep = {"mode": mode, "candidates": len(lay), "blocked": 0, "his_min": 0, "bought": 0, "copy": 0, "view_ok": 0,
               "target_w9": target}
        ph = st["views"][0]
        frames = [ph] + (self.his_views() if self.ctx_mode == "frames" else [])
        k1, deg = float(S.get("copy_known1", 0.5)), float(S.get("copy_heading_deg", 5.0))
        keep, O, Rs = [], [], []
        if mode == "outside":                         # N1k W18
            keep, O, Rs = self.outside_sphere(lay, p0, h0, fov, rep, frames, k1, deg)
        for y, p in (lay if mode == "inside" else []):
            R = tp.cam_rot(h0 + y, p)
            o, why = None, "blocked"
            for r in SPHERE_R_M:
                q = p0 + r * (-R[:, 2])
                if g.occupied(q[None])[0] or not los_free(g, p0[None], q[None])[0]:
                    continue
                if self.his_dist(q[None])[0] < HIS_MIN_M:
                    why = "his_min"
                    continue
                if self.sphere_bought(p0, -R[:, 2]) or self.refused_pose(q[None], -R[None, :, 2])[0]:     # N1p
                    why = "bought"
                    continue
                o = q
                break
            if o is None:
                rep[why] += 1
                continue
            keep.append((y, p))
            O.append(o)
            Rs.append(R)
        if not keep:
            self.walk_info["w15"] = dict(rep, views=0)
            return
        # N1k W20: his frames within W9_NEAR_M of the photo (the photo = his 000 included) are in the fusion and count
        # for W9 at station 0, so the sphere only adds the directions they miss
        hv = [v for v in frame_w9_views(S)
              if float(np.linalg.norm(v["c2w"][:3, 3] - p0)) <= W9_NEAR_M]
        cov = np.zeros(len(D), bool)
        for v in hv:
            cov |= frustum_mask(D, v["c2w"][:3, :3], v["fov_h"], v["fov_v"])
        rep.update(his_frames_near=len(hv), w9_station0_his=round(float(cov.mean()), 4))
        mv = int(S.get("max_views") or 0)             # the cap holds (the budget cut would drop the rest)
        room = max(0, mv - len(st["views"])) if mv > 0 else 10 ** 6
        pick, share, n_ring = self.sphere_take(st, keep, O, Rs, frames, k1, deg, D, cov, target, room, fov, fv, h0, rep)
        rep["w9_station0_sphere"] = share
        rep["ring_views_to_target"] = n_ring
        st["generated"] = len(st["views"])
        rep.update(views=len(pick), up_down=int(sum(abs(keep[i][1]) >= 90.0 - 1e-9 for i in pick)),
                   camera_m=[round(float(np.linalg.norm(O[i] - p0)), 2) for i in pick], fov_deg=fov,
                   fov_v_deg=round(fv, 2))
        self.walk_info["w15"] = rep

    def sphere_take(self, st, keep, O, Rs, frames, k1, deg, D, cov, target, room, fov, fv, h0, rep, order0=None,
                    prefix="S", flags=None):
        """W15 / W18 / W21: cast the standing sphere views ``keep`` (yaw offset, pitch) from cameras ``O``, drop copies
        of ``frames`` and refused poles (``rep`` copy / view_ok), take ring views greedily by the W9 directions ``D``
        they add to ``cov`` until its share reaches ``target`` (at most ``room`` views), then up / down while room is
        left; emit them at station ``st`` as one generation (order ``self.n_gen``, or ``order0`` + k), dir
        ``prefix``<yaw>P<pitch>, ``sphere`` True (prune and the known gate keep them) plus ``flags``.
        -> (picked indices of keep, W9 share reached, ring views taken)"""
        A = self.cast_rays(O, Rs, [fov] * len(O), tp.RAYS_W, tp.RAYS_H)
        ok = np.ones(len(keep), bool)
        for i, (y, p) in enumerate(keep):
            if self.sphere_copy(A, i, h0 + y, p, O[i], frames, k1, deg):
                ok[i] = False
                rep["copy"] += 1
            elif abs(p) >= 90.0 - 1e-9 and not self.sphere_pole_ok(A, i):
                ok[i] = False
                rep["view_ok"] += 1
        M = [frustum_mask(D, R, fov, fv) for R in Rs]
        ring = [i for i in range(len(keep)) if ok[i] and abs(keep[i][1]) < 90.0 - 1e-9]
        cov, pick = np.asarray(cov, bool).copy(), []
        while cov.mean() < target - 1e-12 and ring and len(pick) < room:
            add = [int((M[i] & ~cov).sum()) for i in ring]
            j = int(np.argmax(add))
            if add[j] <= 0:
                break
            pick.append(ring.pop(j))
            cov |= M[pick[-1]]
        n_ring = len(pick)
        pick.sort(key=lambda i: (keep[i][0] % 360.0, keep[i][1]))
        pick += [i for i in range(len(keep)) if ok[i] and abs(keep[i][1]) >= 90.0 - 1e-9][:max(0, room - len(pick))]
        g_new = self.gen_cnt + 1
        for k, i in enumerate(pick, 1):
            y, p = keep[i]
            kf, hits = self.known_frac(A, [i])
            e = self.emit(st, h0 + y, p, fov, A, i, float(self.gains(A, [i])[0]), float(kf[0]), float(hits[0]), 0)
            e["o"] = np.asarray(O[i], np.float64)
            e.update(dict(dict(dir=f"{prefix}{int(round(y)) % 360}P{int(round(p))}", sphere=True,
                                    order=self.n_gen if order0 is None else int(order0) + k, g0=g_new, round=0),
                               **(flags or {})))
        if pick:
            self.gen_cnt = g_new
            self.commit_known()
        return pick, round(float(cov.mean()), 4), n_ring

    # ---- N1l W21: the end sphere at the last station of his path
    def grow_bands(self, C):
        stop = super().grow_bands(C)
        if self.path and self.S.get("walk_end_sphere"):
            stop += f"; W21 end sphere: {self.end_sphere()} views"
        return stop

    def end_his(self, pe, n):
        """His ``n`` frames nearest the point ``pe`` (``his_views`` dicts): the end sphere's copy check and the last
        request's context."""
        his = self.his_views()
        return sorted(his, key=lambda h: (float(np.linalg.norm(np.asarray(h["o"], np.float64) - pe)), h["dir"]))[:n]

    def end_sphere(self):
        """W21 (N1l): the viewer stops at the end of his path and looks around. The last station of his path (the last
        point of ``path_stations``: his last camera) gets W18's outside-in sphere (cameras behind the station, looking
        through it), taken by the W9 directions they add there until ``walk_sphere_w9``; the emitted views and his
        frames within W9_NEAR_M seed that cover. Out of the second-look rule and the gain floor like W15; kept: the
        copy check (against the photo and his frames nearest the station, which ``pack`` makes the last request's
        context) and HIS_MIN_M from his frames. A new station node after the wave, one generation, last in order, views
        ``E<yaw>P<pitch>`` with ``end_sphere``; ``pack`` puts them into the last request. -> views emitted"""
        S, g = self.S, self.g
        target = float(S.get("walk_sphere_w9") or 0.9)
        pe = path_stations(self.lines, 2.0)[-1].astype(np.float64)
        L = self.lines[-1]
        # the node must pass the planner's node gate (clearance >= NODE_CLEAR_MIN; t2: his last camera clears 0.48 m):
        # the centre walks back along his last line in 0.25 m steps (up to 3 m) to the first point that clears it
        back = path_stations([L], 0.25)[::-1][:13]
        clr = self.g.clearance(back)
        ok = np.flatnonzero(clr >= tp.NODE_CLEAR_MIN + 1e-6)
        end_m = 0.0
        if len(ok):
            end_m = round(float(np.linalg.norm(back[ok[0]] - pe)), 2)
            pe = back[ok[0]].astype(np.float64)
        else:
            self.walk_info["w21"] = {"views": 0, "why": "no point within 3 m of the end clears NODE_CLEAR_MIN",
                                     "end": np.round(pe, 2).tolist()}
            return 0
        seg = L[-1] - L[-2] if len(L) >= 2 else np.array([1.0, 0.0, 0.0])
        h0 = tp.heading_of(seg) if np.hypot(seg[0], seg[1]) > 1e-6 else float(self.nodes[0]["heading"])
        fov = float(S["fov_deg"])
        fv = math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * float(S["render_h"]) / float(S["render_w"])))
        lay = [(float(y), float(p)) for p in SPHERE_PITCH for y in np.arange(0.0, 360.0, SPHERE_YAW_DEG)]
        lay += [(0.0, 90.0), (0.0, -90.0)]
        k1, deg = float(S.get("copy_known1", 0.5)), float(S.get("copy_heading_deg", 5.0))
        near_his = self.end_his(pe, max(0, int(S.get("request_context_max", 10))))
        # the copy check against the photo and his nearest frames; ``pack`` keeps the views a sphere view would copy
        # out of the last request's context (checking against every emitted view here refused too much: synthetic
        # path W9 at the end 0.46)
        frames = [self.nodes[0]["views"][0]] + near_his
        rep = {"mode": "outside", "station": np.round(pe, 2).tolist(), "back_from_end_m": end_m,
               "clearance_m": round(float(self.g.clearance(pe[None])[0]), 2), "heading_deg": round(float(h0), 1),
               "candidates": len(lay), "blocked": 0, "his_min": 0, "bought": 0, "copy": 0, "view_ok": 0,
               "target_w9": target,
               "copy_frames_his": [h["dir"] for h in near_his]}
        D = w9_dirs()
        cov = np.zeros(len(D), bool)
        own = [e for nd in self.nodes for e in nd["views"] if e.get("order")
               and float(np.linalg.norm(np.asarray(e["o"], np.float64) - pe)) <= W9_NEAR_M]
        # only views pruning keeps seed the cover (the photo, a sphere): the path views near the end may be pruned once
        # the sphere sees their cells (synthetic path: 2 of 4 were, W9 at the end 0.90 planned, 0.86 kept)
        for e in [e for e in own if e["photo"] or e.get("sphere")]:
            fe = float(e["fov"])
            cov |= frustum_mask(D, e["R"], fe, math.degrees(2 * math.atan(math.tan(math.radians(fe) / 2) *
                                                                          float(S["render_h"]) / float(S["render_w"]))))
        hv = [v for v in frame_w9_views(S) if float(np.linalg.norm(v["c2w"][:3, 3] - pe)) <= W9_NEAR_M]
        for v in hv:
            cov |= frustum_mask(D, v["c2w"][:3, :3], v["fov_h"], v["fov_v"])
        # the cap: the views emitted so far are not the views kept (t2 cap 160: 187 emitted, 108 kept after pruning),
        # so the sphere is not limited by them; the budget cut at finalize holds the cap (whole generations in order:
        # the end sphere, the last generation, goes first when the cap binds)
        n_all = sum(1 for nd in self.nodes for e in nd["views"] if e.get("order"))
        mv = int(S.get("max_views") or 0)
        room = max(0, mv - 1) if mv > 0 else 10 ** 6
        rep.update(own_views_near=len(own), seed_views=int(sum(bool(e["photo"] or e.get("sphere")) for e in own)),
                   his_frames_near=len(hv), w9_end_before=round(float(cov.mean()), 4), emitted_before=n_all)
        keep, O, Rs = self.outside_sphere(lay, pe, h0, fov, rep, frames, k1, deg)
        if not keep:
            self.walk_info["w21"] = dict(rep, views=0)
            return 0
        geo = float(np.asarray(self.field.at(pe)).reshape(-1)[0])
        if not np.isfinite(geo):
            geo = max([float(n["geo"]) for n in self.nodes if np.isfinite(n.get("geo", np.inf))] + [0.0])
        gz = float(self.seen_ground(pe[None])[0])
        nd = self.new_node(pe.copy(), h0, fov, pe[2] - gz if np.isfinite(gz) else 0.0, 0,
                           max(int(n["ring"]) for n in self.nodes), geo, float(self.nodes[-1].get("b") or self.nodes[0]["b"]),
                           g0=self.gen_cnt + 1)
        nd["end_sphere"] = True
        order0 = max([int(e["order"] or 0) for n in self.nodes for e in n["views"]] + [0])
        rnd = max([int(e.get("round") or 0) for n in self.nodes for e in n["views"]] + [0])   # check_order (b): the
        pick, share, n_ring = self.sphere_take(nd, keep, O, Rs, frames, k1, deg, D, cov, target, room, fov, fv, h0, rep,
                                               order0=order0, prefix="E", flags={"end_sphere": True, "round": rnd})
        # last round of the last ring (it closes the walk like the look-back round)
        if not pick:
            self.nodes.remove(nd)
        nd["generated"] = len(nd["views"])
        rep.update(node=nd["id"] if pick else None, views=len(pick), w9_end_sphere=share, ring_views_to_target=n_ring,
                   up_down=int(sum(abs(keep[i][1]) >= 90.0 - 1e-9 for i in pick)),
                   camera_m=[round(float(np.linalg.norm(O[i] - pe)), 2) for i in pick])
        self.walk_info["w21"] = rep
        return len(pick)

    def sphere_pole_ok(self, A, i):
        """N1i: may the photo sphere take its up / down view ``i`` of cast ``A``? ``view_ok`` (Z4 sky, Z5 near and
        median depth), with Z5 on seen-occupied hits only in a path scene: the sphere's cameras stand inside the W10
        tube (TUBE_M), whose wall is unknown space, blocked for standing but not a wall in front of the camera. On
        «тест 2» every up / down ray hit that wall about 0.8 m out (median depth under DEPTH_MIN_M), so both were
        refused although nothing seen stands there. Z4 keeps every hit: unknown space is not open sky."""
        if not (self.path and self.kocc is not None and "t" in A and "sky" in A):
            return bool(np.atleast_1d(self.view_ok(A, [i]))[0])
        g = self.g
        hit = np.asarray(A["c"][i]) >= 0
        t = np.asarray(A["t"][i], np.float64)
        d = -np.asarray(A["u"][i], np.float64)
        P = np.asarray(A["o"][i], np.float64)[None] + (t[hit] + 0.5 * float(g.vox))[:, None] * d[hit]
        q = g.ijk(P)
        inb = g.inb(q)
        kn = np.zeros(len(P), bool)
        kn[inb] = np.asarray(self.kocc)[g.flat(q[inb])]
        seen = hit.copy()
        seen[hit] = kn
        _, near, med = tr.ray_shares(seen, t, d[:, 2])
        ok = True
        if self.z4:
            ok &= float(A["sky"][i]) <= tr.SKY_MAX + 1e-12
        if self.z5:
            ok &= float(near[0]) <= tr.NEAR_MAX + 1e-12 and float(med[0]) >= tr.DEPTH_MIN_M - 1e-12
        return bool(ok)

    def emit(self, *a, **k):
        e = super().emit(*a, **k)
        if getattr(self, "_pull_o", None) is not None:   # row C: the view stands where its exact cast was made
            e["o"] = self._pull_o.copy()
        return e

    def sphere_copy(self, A, i, yaw, pitch, o, frames, k1, deg):
        """The export copy check of sphere view ``i`` of cast ``A`` against the photo (and his context frames)."""
        c = np.asarray(A["c4"][i])
        hu, hc = np.unique(c[c >= 0], return_counts=True)
        e = {"hu4": hu, "hcnt4": hc, "nhit4": int((c >= 0).sum()), "yaw": yaw, "pitch": pitch, "o": o}
        return bool(copy_flags(e, frames, k1, deg, lambda f: self.chain_step_m(f["node"], f)))

    def outside_sphere(self, lay, p0, h0, fov, rep, frames, k1, deg):
        """N1k W18: per direction d of ``lay`` the camera stands at p0 - R d and looks along d, through the photo.
        R = the largest of SPHERE_OUT_R_M whose camera stands (``stand_ok``: free voxel = the tube or seen-free,
        >= GROUND_MIN_M over the seen ground), is >= HIS_MIN_M from his frames and the photo, sees the photo over a
        segment free of seen-occupied voxels, and passes the copy check (up / down: and ``sphere_pole_ok``).
        All standing radii are cast in one batch. -> keep [(yaw, pitch)], O, Rs."""
        cand, why_n = [], {}
        for k, (y, p) in enumerate(lay):
            R = tp.cam_rot(h0 + y, p)
            d = -R[:, 2]
            Q = p0[None] - np.asarray(SPHERE_OUT_R_M)[:, None] * d[None]
            ok, why = self.stand_ok(Q), np.full(len(Q), "blocked", object)
            ok &= self.seen_seg_free(Q, np.repeat(p0[None], len(Q), 0))
            hm = self.his_dist(Q) < HIS_MIN_M
            why[ok & hm] = "his_min"
            ok &= ~hm
            bp = self.sphere_bought(p0, d) | self.refused_pose(Q, np.repeat(d[None], len(Q), 0))      # N1p
            why[ok & bp] = "bought"
            ok &= ~bp
            for j in np.flatnonzero(ok):
                cand.append((k, R, Q[j], float(SPHERE_OUT_R_M[j])))
            if not ok.any():
                why_n[k] = str(why[-1])
        for k, w in why_n.items():
            rep[w] += 1
        if not cand:
            return [], [], []
        A = self.cast_rays([c[2] for c in cand], [c[1] for c in cand], [fov] * len(cand), tp.RAYS_W, tp.RAYS_H)
        keep, O, Rs, radius, done = [], [], [], [], set()
        for i, (k, R, q, r) in enumerate(cand):       # radii descend within a direction: the first that passes
            if k in done:
                continue
            y, p = lay[k]
            if self.sphere_copy(A, i, h0 + y, p, q, frames, k1, deg):
                continue
            if abs(p) >= 90.0 - 1e-9 and not self.sphere_pole_ok(A, i):
                continue
            done.add(k)
            keep.append((y, p))
            O.append(q)
            Rs.append(R)
            radius.append(r)
        left = {c[0] for c in cand} - done            # every standing radius a copy (or a refused pole)
        rep["copy_or_pole_all_radii"] = len(left)
        rep["radius_m"] = radius
        return keep, O, Rs

    def seen_ground(self, P, depth=30.0):
        """Top of the first seen-occupied voxel under each point (within ``depth`` m); else the walk map; else the
        ground under the photo (W16); else -inf."""
        g, P = self.g, np.atleast_2d(np.asarray(P, np.float64))
        nz = max(1, int(round(depth / float(g.vox))))
        q = g.ijk(P)
        Q = q[:, None, :] - np.array([0, 0, 1])[None, None, :] * np.arange(nz + 1)[None, :, None]
        inb = g.inb(Q.reshape(-1, 3)).reshape(len(P), -1)
        kn = np.zeros(inb.shape, bool)
        kn[inb] = np.asarray(self.kocc)[g.flat(Q[inb])]
        out = np.full(len(P), -np.inf)
        has = kn.any(1)
        k = np.argmax(kn, axis=1)
        out[has] = g.origin[2] + (q[has, 2] - k[has] + 1) * float(g.vox)
        wa = g.walk_at(P)
        m = ~has & np.isfinite(wa)
        out[m] = wa[m]
        g0 = (self.walk_info.get("w16") or {}).get("ground_m")
        if g0 is not None:
            out[~has & ~np.isfinite(out)] = float(g0)
        return out

    def stand_ok(self, Q):
        """N1k: may a pulled camera stand at Q: inside the grid, on a free voxel (the W10 tube or seen-free space),
        >= GROUND_MIN_M over the ground (``seen_ground``)."""
        g, Q = self.g, np.atleast_2d(np.asarray(Q, np.float64))
        ok = g.inb(g.ijk(Q)) & ~g.occupied(Q)
        return ok & (Q[:, 2] - self.seen_ground(Q) >= GROUND_MIN_M - 1e-9)

    def seen_seg_free(self, A, B):
        """True where the segment A[i] -> B[i] crosses no seen-occupied voxel (sampled every half voxel)."""
        g = self.g
        A, B = np.atleast_2d(A).astype(np.float64), np.atleast_2d(B).astype(np.float64)
        out = np.ones(len(A), bool)
        kocc = np.asarray(self.kocc)
        for i in range(len(A)):
            n = max(2, int(np.ceil(np.linalg.norm(B[i] - A[i]) / (0.5 * float(g.vox)))) + 1)
            P = A[i][None] + np.linspace(0.0, 1.0, n)[:, None] * (B[i] - A[i])[None]
            q = g.ijk(P)
            m = g.inb(q)
            out[i] = not kocc[g.flat(q[m])].any()
        return out

    def pull_back(self, O, R, pmax):
        """Row C (N1k): a path view's camera moved back along its view by the largest of PULL_R_M (<= ``pmax``)
        that stays in the W10 tube (TUBE_M of his line), stands (``stand_ok``) and sees its old origin over a
        segment free of seen-occupied voxels. -> the new origin (or O)."""
        O = np.asarray(O, np.float64)
        d = -np.asarray(R, np.float64)[:, 2]
        rs = [r for r in PULL_R_M if r <= pmax + 1e-9]
        if not rs:
            return O
        Q = O[None] - np.asarray(rs)[:, None] * d[None]
        ok = (seg_dist(Q, self.lines) <= TUBE_M) & self.stand_ok(Q)
        for j in np.flatnonzero(ok):
            if self.seen_seg_free(Q[j], O)[0]:
                return Q[j]
        return O

    def his_dist(self, P):
        """Distance of each point to the nearest of his frame positions (his line points without frames) and the
        photo (his frame 000; N1f W11: the trunk may stand away from it)."""
        fr = self.S.get("walk_frames") or []
        H = (np.array([np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]) if fr else np.concatenate(self.lines))
        bo = self.S.get("walk_bought") or []         # N1o: a bought view in the context is a context frame too
        if bo:
            H = np.r_[H, np.array([np.asarray(b["c2w"], np.float64)[:3, 3] for b in bo])]
        if getattr(self, "photo_position", None) is not None:
            H = np.r_[H, np.asarray(self.photo_position, np.float64).reshape(1, 3)]
        P = np.atleast_2d(np.asarray(P, np.float64))
        return np.linalg.norm(P[:, None, :] - H[None], axis=2).min(1)

    def refused_pose(self, O, F):
        """N1p: cameras (origins ``O``, unit view axes ``F``) that repeat a failed or holdout bought pose
        (``walk_refused``): within HIS_MIN_M of it and REFUSED_SAME_DEG of its axis. The accepted bought cameras are
        kept off by ``his_dist`` in every direction."""
        O, F = np.atleast_2d(np.asarray(O, np.float64)), np.atleast_2d(np.asarray(F, np.float64))
        bad = np.zeros(len(O), bool)
        for r in self.S.get("walk_refused") or []:
            M = np.asarray(r["c2w"], np.float64)
            bad |= ((np.linalg.norm(O - M[:3, 3], axis=1) < HIS_MIN_M) &
                    (F @ -M[:3, 2] >= math.cos(math.radians(REFUSED_SAME_DEG)) - 1e-12))
        return bad

    def sphere_bought(self, p0, d):
        """N1p: does an accepted bought view already hold the direction ``d`` of a sphere around ``p0``: its axis within
        SPHERE_SAME_DEG of ``d`` and its line through ``p0`` (HIS_MIN_M) from at most the largest sphere radius? Such a
        direction at another radius was the view «тест 2» bought twice (N0-S0P-90)."""
        rmax = max(SPHERE_OUT_R_M) + HIS_MIN_M
        for b in self.S.get("walk_bought") or []:
            M = np.asarray(b["c2w"], np.float64)
            f, v = -M[:3, 2], np.asarray(p0, np.float64) - M[:3, 3]
            if float(f @ d) >= math.cos(math.radians(SPHERE_SAME_DEG)) and float(np.linalg.norm(v)) <= rmax and \
                    float(np.linalg.norm(v - (v @ f) * f)) <= HIS_MIN_M:
                return True
        return False

    def new_node(self, *a, **k):
        nd = super().new_node(*a, **k)
        pre = self.S.get("walk_node_prefix")
        if pre:
            nd["id"] = f"{pre}{nd['id'][1:]}"
        return nd

    def trunk_pick_ok(self, st, yaw, pitch, fov, kind):
        """W10: the photo station is his frame 000; a view there is a pure rotation of a context frame (Atlas 422)."""
        if self.path:
            self.w10["photo_station_views"] = "off (his frame 000)"
            return False
        return super().trunk_pick_ok(st, yaw, pitch, fov, kind)

    def setup_targets(self, Z):
        """W10: known targets only on seen-occupied voxels within CORRIDOR_M (xy) of his line, plus the shell
        targets; weights half and half (coverage = mean of the corridor known and shell coverage)."""
        super().setup_targets(Z)
        if not self.path:
            return
        g = self.g
        f = g.flat(np.clip(g.ijk(self.tpos), 0, np.array(g.shape) - 1))
        on_known = self.kocc[f]
        dk = seg_dist(self.tpos, self.lines, horizontal=True)
        ins = on_known & (dk <= CORRIDOR_M)
        sh = self._shell = Shell(g, self.kocc, self.lines)
        self.n_known, ns = int(ins.sum()), len(sh)
        wk = self.tW[ins] / max(float(self.tW[ins].sum()), 1e-12)
        ws = np.full(ns, 1.0 / max(ns, 1))
        a = 0.5 if (self.n_known and ns) else 1.0
        self.tW = np.r_[wk * (a if self.n_known else 0.0), ws * (a if ns else 0.0)]
        self.tpos = np.r_[self.tpos[ins], sh.pos]
        self.tnrm = np.r_[self.tnrm[ins], -sh.dir]
        self.tvd = np.r_[self.tvd[ins], sh.dir]
        self.tneed = np.r_[self.tneed[ins], np.full(ns, sh.need)]
        self.tflat = np.r_[self.tflat[ins], np.zeros(ns, bool)]
        T = len(self.tpos)
        self.vis_tmax = float(min(vpl.VIEW_TMAX, self.tneed.max() / vpl.GPX_FLOOR + 1.0)) if T else vpl.VIEW_TMAX
        self.tcov, self.tpair = np.zeros(T, bool), np.zeros(T, bool)
        self.tobs, self.tnobs = np.zeros((T, vpl.PAIR_OBS, 3), np.float32), np.zeros(T, np.int64)
        self.vis_cache = {}
        self.w10.update(corridor_m=CORRIDOR_M, known_sampled=int(len(ins)), known_on_unknown=int((~on_known).sum()),
                        known_outside_corridor=int((on_known & (dk > CORRIDOR_M)).sum()), known_kept=self.n_known,
                        known_max_xy_m=round(float(dk[ins].max()), 2) if self.n_known else None,
                        shell=sh.info, weights={"known": round(float(self.tW[:self.n_known].sum()), 4),
                                                "shell": round(float(self.tW[self.n_known:].sum()), 4)})
        self.vinfo["targets_plan"] = int(T)
        self.observe_bought()

    def bought_views(self):
        """N1o: the bought views (``walk_bought``) as context / copy entries (cast once, like ``his_views``): node =
        the id before the first "-", dir = the rest, so the export names them by their id."""
        if self._bought is None:
            bo = self.S.get("walk_bought") or []
            self._bought = []
            if bo:
                O = [np.asarray(b["c2w"], np.float64)[:3, 3] for b in bo]
                R = [np.asarray(b["c2w"], np.float64)[:3, :3] for b in bo]
                A = self.cast_rays(O, R, [float(b["fov"]) for b in bo], tp.RAYS_W, tp.RAYS_H)
                for i, b in enumerate(bo):
                    c = np.asarray(A["c4"][i])
                    hu, hc = np.unique(c[c >= 0], return_counts=True)
                    fw = -R[i][:, 2]
                    node, _, d = str(b["id"]).partition("-")
                    self._bought.append({"node": {"id": node, "pos": O[i], "views": [], "ring": 0}, "dir": d,
                                         "yaw": tp.heading_of(fw), "R": R[i], "fov": float(b["fov"]),
                                         "pitch": math.degrees(math.asin(float(np.clip(fw[2], -1, 1)))),
                                         "o": O[i], "photo": False, "bought": True, "hu4": hu, "hcnt4": hc,
                                         "nhit4": int((c >= 0).sum()), "tc": np.asarray(A["tc"][i], np.int64)})
        return self._bought

    def observe_bought(self):
        """N1o: the bought views cover their targets before growth (their gain is spent) and again after the
        final recount (``finalize_mould``). Targets change with ``setup_targets``, so their target lists are
        recomputed here."""
        B = self.bought_views() if self.path else []
        if not B:
            return
        T = self.view_targets(np.array([b["o"] for b in B]), [b["R"] for b in B], [b["fov"] for b in B])
        for b, tc in zip(B, T):
            b["tc"] = np.asarray(tc, np.int64)
            self.observe_targets(b["tc"], b["o"])
        self.walk_info["bought"] = {"views": len(B), "targets_covered": int(self.tcov.sum()),
                                    "coverage_before_growth": round(self.coverage(), 4)}

    def finalize_mould(self):
        """N1o: the final recount starts from the bought views' coverage (the base recount starts empty)."""
        super().finalize_mould()
        if not (self.path and self.bought_views()):
            return
        kgen = sorted((e for nd in self.nodes for e in nd["views"] if e["order"]), key=lambda e: e["order"])
        self.tcov[:] = False
        self.tpair[:] = False
        self.tnobs[:] = 0
        for b in self.bought_views():
            self.observe_targets(b["tc"], b["o"])
        self.curve = []
        for e in kgen:
            self.observe_targets(e["tc"], e["o"])
            self.curve.append([e["order"], round(self.coverage(), 5)])
        self.prune_info["coverage_after"] = round(self.coverage(), 4)

    def view_ok(self, A, idx):
        """W10 on the view's camera origin (N1f: the origin stands tp.OFFSET ahead of its station, so the station
        filter alone let a view come 0.36 m from one of his frames): no view within HIS_MIN_M of his frames or the
        photo."""
        ok = super().view_ok(A, idx)
        if self.path and "o" in A:
            idx = np.atleast_1d(np.asarray(idx, np.int64))
            near = self.his_dist(np.asarray(A["o"], np.float64).reshape(-1, 3)[idx]) < HIS_MIN_M
            self.w10["his_min_refused"] = self.w10.get("his_min_refused", 0) + int((near & ok).sum())
            ok = ok & ~near
            if self.S.get("walk_refused") and "u" in A:       # N1p: a failed or holdout pose is not planned again
                F = -np.asarray(A["u"], np.float64)[idx].mean(1)
                F /= np.maximum(np.linalg.norm(F, axis=1, keepdims=True), 1e-12)
                rp = self.refused_pose(np.asarray(A["o"], np.float64).reshape(-1, 3)[idx], F)
                self.w10["bought_pose_refused"] = self.w10.get("bought_pose_refused", 0) + int((rp & ok).sum())
                ok = ok & ~rp
        return ok

    def cast_rays(self, O, R, FOV, w, h):
        """W10: unknown is not sky. A ray that leaves the depth grid through a side or the bottom (or stops in its
        free space) went where no frame looked; only rays leaving through the top face count as sky (Z4)."""
        A = super().cast_rays(O, R, FOV, w, h)
        if self.path and "sky" in A:
            d = -np.asarray(A["u"], np.float64)
            end_z = np.asarray(A["o"], np.float64)[:, None, 2] + d[..., 2] * np.asarray(A["t"], np.float64)
            top = self.g.origin[2] + self.g.shape[2] * self.g.vox
            hit = (np.asarray(A["c"]) >= 0) | (end_z < top - 2.0 * self.g.vox)
            A["sky"] = tr.ray_shares(hit, A["t"], d[..., 2])[0]
            if getattr(self, "kocc", None) is not None and "near" in A:
                # N1j W17: Z5 (near share, median depth) on seen-occupied hits only: the tube wall is not a wall
                g, c = self.g, np.asarray(A["c"]) >= 0
                t = np.asarray(A["t"], np.float64)
                P = np.asarray(A["o"], np.float64)[:, None, :] + (t + 0.5 * float(g.vox))[..., None] * d
                q = g.ijk(P[c])
                inb = g.inb(q)
                kn = np.zeros(len(q), bool)
                kn[inb] = np.asarray(self.kocc)[g.flat(q[inb])]
                seen = c.copy()
                seen[c] = kn
                _, A["near"], A["dmed"] = tr.ray_shares(seen, t, d[..., 2])
        return A

    def near_pair_gain(self, F, i=0):
        """Row D (N1k, ``walk_second_look: w9``): a second look (known > KNOWN_HI) without a near-pair gain still
        passes when it adds >= SECOND_W9_SHARE of the W9 direction set at its own camera (directions in no frustum of
        an emitted view or his frame within W9_NEAR_M). Why: Y3 counts new cells only, the goal is every direction at
        every station; at the path end the forward views see known cells yet are the only ones facing forward."""
        g = super().near_pair_gain(F, i)
        c = getattr(self, "_second_cand", None)
        need = self.S["min_new_cells"]
        if c is None or g >= need:
            return g
        O, R, f, geo = c
        if getattr(self, "_w9_D", None) is None:
            self._w9_D = w9_dirs()
            self._his_w9 = frame_w9_views(self.S)
        fv = math.degrees(2 * math.atan(math.tan(math.radians(f) / 2) * float(self.S["render_h"]) /
                                        float(self.S["render_w"])))
        own = []
        for nd in self.nodes:
            for e in nd["views"]:
                m = np.eye(4)
                m[:3, :3], m[:3, 3] = e["R"], e["o"]
                fe = float(e["fov"])
                own.append({"c2w": m, "fov_h": fe, "fov_v": math.degrees(2 * math.atan(
                    math.tan(math.radians(fe) / 2) * float(self.S["render_h"]) / float(self.S["render_w"])))})
        share = new_dir_share(O, R, f, fv, own + self._his_w9, W9_NEAR_M, self._w9_D)
        info = self.w10.setdefault("second_w9", {"tested": 0, "passed": 0, "min_share": SECOND_W9_SHARE,
                                                 "passed_by_geo4": {}})
        info["tested"] += 1
        if share >= SECOND_W9_SHARE - 1e-12:
            info["passed"] += 1
            b = str(int(float(geo) // 4) * 4 if np.isfinite(geo) else -1)
            info["passed_by_geo4"][b] = info["passed_by_geo4"].get(b, 0) + 1
            return float(need)
        return g

    def try_emit(self, C, s, *a, **k):
        """N1j step 2: in a path scene, count each exact view test by the station's geodesic 4 m band and its outcome
        (emitted or the refusal reason) in ``w10["emit_by_geo4"]``: where along his path views were refused, and why."""
        if not self.path:
            return super().try_emit(C, s, *a, **k)
        pb = float(self.S.get("walk_pullback_m") or 0.0)
        if pb > 0 and a:                              # row C (N1k): the exact cast and the view from the pulled camera
            a = list(a)
            a[0] = self.pull_back(a[0], a[1], pb)
            self._pull_o = np.asarray(a[0], np.float64)
            self.w10.setdefault("pullback", {"tested": 0, "max_m": pb})["tested"] += 1
        sl = str(self.S.get("walk_second_look") or "pair").strip().lower()
        if sl not in ("pair", "w9"):
            raise ValueError(f"walk_second_look {sl!r}: pair or w9")
        if sl == "w9" and len(a) >= 5:                # row D: the candidate's camera for near_pair_gain
            self._second_cand = (np.asarray(a[0], np.float64), np.asarray(a[1], np.float64), float(a[4]), C["geo"][s])
        b0, h0 = dict(self.emit_refused), self.req_info.get("hop_refused", 0)
        try:
            v = super().try_emit(C, s, *a, **k)
        finally:
            self._pull_o = None
            self._second_cand = None
        if pb > 0 and v is not None:
            pl = self.w10["pullback"]
            m = float(np.linalg.norm(np.asarray(v["o"]) - (np.asarray(v["node"]["pos"]) + tp.OFFSET * (-v["R"][:, 2]))))
            pl["emitted"] = pl.get("emitted", 0) + 1
            pl["emitted_moved"] = pl.get("emitted_moved", 0) + int(m > 1e-6)
            pl.setdefault("moved_m", []).append(round(m, 2))
        why = "emitted" if v is not None else next((n for n in self.emit_refused if self.emit_refused[n] > b0[n]),
                                                   "hop" if self.req_info.get("hop_refused", 0) > h0 else "other")
        g = float(C["geo"][s])
        row = self.w10.setdefault("emit_by_geo4", {}).setdefault(str(int(g // 4) * 4 if np.isfinite(g) else -1), {})
        row[why] = row.get(why, 0) + 1
        return v

    def station_vis(self, P):
        """W10: known targets as the planner sees them (unknown blocks), shell targets through unknown space."""
        if not self.path:
            return super().station_vis(P)
        k = self.n_known
        full = (self.tpos, self.tnrm, self.tvd, self.tneed, self.tflat)
        self.tpos, self.tnrm, self.tvd, self.tneed, self.tflat = (x[:k] for x in full)
        try:
            base = super().station_vis(P)
        finally:
            self.tpos, self.tnrm, self.tvd, self.tneed, self.tflat = full
        out = []
        for p, b in zip(np.asarray(P, np.float64).reshape(-1, 3), base):
            key = tuple(np.round(p, 2))
            if key not in self._vis10 or self._vis10[key][0] is not b:
                bk = tuple(np.round(p / SHELL_KEY_M).astype(np.int64))
                if bk not in self._shell_cache:
                    self._shell_cache[bk] = self._shell.visible(p)[0]
                ids, rel, d = self._shell.visible(p, ids=self._shell_cache[bk])
                self._vis10[key] = (b, (np.r_[b[0], ids + k], np.r_[b[1], rel], np.r_[b[2], d]))
            out.append(self._vis10[key][1])
        if len(self._vis10) > vpl.CACHE_MAX:
            for x in list(self._vis10)[:len(self._vis10) - vpl.CACHE_MAX]:
                del self._vis10[x]
        return out

    # ---- N1b W1: reach follows his walk
    def walk_reach(self, Q, gz, arc, cam, sfree, trunk_pos):
        """The geodesic field seeded at the photo and along his walk (replaces the photo-only field). Seeds: his
        cameras and the samples of his segments that are free of voxels, each at its arc length along his walk from
        the photo. Drone: at his position (a point above the field's band drops straight down to the band top when
        that vertical path is free); foot: at eye height over the ground under the sample when the vertical path from
        his line down to it is free. Columns under his line without walk map take the ground under it, so the band
        holds the seeds there."""
        g, S = self.g, self.S
        c, cs = g.cell, g.cell * g.vox
        ok = (cam | sfree) & np.isfinite(gz)
        E = np.c_[Q[:, :2], gz + float(S["cam_height"])]
        if self.variant == "drone" or self.height_mode == "his":
            E[:, 2] = np.minimum(Q[:, 2], gz + band_of(S)[1] - 0.75 * cs)
        idx = np.flatnonzero(ok)
        mv = np.abs(E[idx, 2] - Q[idx, 2]) > 1e-6
        vfree = np.ones(len(idx), bool)
        if mv.any():
            vfree[mv] = los_free(g, Q[idx[mv]], E[idx[mv]])
        idx = idx[vfree]
        d0 = arc[idx] + np.linalg.norm(E[idx] - Q[idx], axis=1)
        g2 = copy.copy(g)
        g2.walk = np.array(g.walk, copy=True)
        nw = np.flatnonzero(np.isfinite(gz) & ~np.isfinite(g.walk_at(Q)))
        ci = np.floor((Q[nw, :2] - np.asarray(g.origin[:2])) / cs).astype(np.int64) * c + c // 2
        k = (ci >= 0).all(1) & (ci[:, 0] < g.walk.shape[0]) & (ci[:, 1] < g.walk.shape[1])
        nw, ci = nw[k], ci[k]
        k = ~np.isfinite(g2.walk[ci[:, 0], ci[:, 1]])
        g2.walk[ci[k, 0], ci[k, 1]] = gz[nw[k]]
        self.field = geo_field(g2, np.asarray(trunk_pos, np.float64), S, seeds=(E[idx], d0))
        self.walk_info["reach"].update(seed_points=int(ok.sum()), vertical_blocked=int((~vfree).sum()),
                                       seeds=int(len(idx)), seeds_in_band=self.field.info.get("seeds_in_band", 0),
                                       walk_columns_added=int(k.sum()),
                                       reached_cells=self.field.info["reached_cells"])

    # ---- drone: the 0.5 b rule and Z1 within a tier
    def spacing_at(self, p, b, band, gen=None, tier=0, ring_rule=True):
        if self.variant != "drone":
            return super().spacing_at(p, b, band, gen, tier=tier, ring_rule=ring_rule)
        if not self.z_ok(p, b, tier, gen):
            return False
        ns = [n for n in self.nodes if n.get("b") is not None]
        if not ns:
            return True
        p = np.asarray(p, np.float64)
        Q = np.array([n["pos"] for n in ns], np.float64)
        bb = 0.5 * (np.array([n["b"] for n in ns]) + b)
        same = np.array([int(n.get("tier", 0)) == int(tier) for n in ns])
        rg = np.array([n["ring"] for n in ns])
        g0 = np.array([n.get("g0") or 0 for n in ns])
        wall = np.array([bool(n.get("behind_wall")) for n in ns])
        d = np.linalg.norm(Q - p, axis=1)
        if ((d < mp.NN_MIN * bb) & same).any():       # Y2 within the tier
            return False
        far = (d < np.maximum(bb, self.band_w or 0.0)) & (rg < band - 1) & ~wall & bool(ring_rule)
        if gen is not None:
            far |= (d < bb) & (self.phase(g0) <= self.phase(gen) - mp.F1_GAP)
        close = np.flatnonzero(far)
        if not len(close):
            return True
        return not los_free(self.g, np.repeat(p[None], len(close), 0), Q[close]).any()

    # ---- his frames: context ("frames") and the copy report
    def his_views(self):
        if self._his is None:
            fr = self.S.get("walk_frames") or []
            self._his = []
            if fr:
                O = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]
                R = [np.asarray(f["c2w"], np.float64)[:3, :3] for f in fr]
                A = self.cast_rays(O, R, [float(f["fov"]) for f in fr], tp.RAYS_W, tp.RAYS_H)
                for i, f in enumerate(fr):
                    c = np.asarray(A["c4"][i])
                    hu, hc = np.unique(c[c >= 0], return_counts=True)
                    fw = -R[i][:, 2]
                    dm = float(A["dmed"][i]) if "dmed" in A and np.isfinite(A["dmed"][i]) else None
                    self._his.append({"node": {"id": "his", "pos": O[i], "views": []}, "dir": f"{int(f['id']):03d}",
                                      "yaw": tp.heading_of(fw), "pitch": math.degrees(math.asin(float(np.clip(fw[2], -1, 1)))),
                                      "o": O[i], "photo": False, "hu4": hu, "hcnt4": hc, "nhit4": int((c >= 0).sum()),
                                      "depth_median_m": dm})
        return self._his

    def pack(self, kgen):
        """N1o: with bought views every request's context is chosen from the boundary: greedy largest shared visible
        area with the request's targets (``patch_context``) over his frames, the bought views and the views of the
        earlier requests (not the latest in time); the last request's pool leaves out frames its end-sphere views
        would be copies of (as ``_pack_w21``). Without bought views: ``_pack_w21``."""
        reqs, ctx = self._pack_w21(kgen)
        B = self.bought_views() if self.path else []
        if not B:
            return reqs, ctx
        cmax = max(0, int(self.S.get("request_context_max", 10)))
        his = self.his_views() if self.ctx_mode == "frames" else []
        k1, deg = float(self.S.get("copy_known1", 0.5)), float(self.S.get("copy_heading_deg", 5.0))
        out = []
        for q, vs in enumerate(reqs):
            pool = list(his) + list(B) + [e for r in reqs[:q] for e in r]
            E = [e for e in vs if e.get("end_sphere")]
            if E:
                pool = [c for c in pool if not any(copy_flags(e, [c], k1, deg, lambda f: self.chain_step_m(
                    f["node"], f)) for e in E)]
            out.append(vpl.patch_context(vs, pool, cmax) if vs else [])
        self.walk_info.setdefault("bought", {})["context"] = [
            [f"{c['node']['id']}-{c['dir']}" for c in cx] for cx in out]
        return reqs, out

    def _pack_w21(self, kgen):
        """W21 (N1l): the end sphere goes into the last request, with the views nearest to it (whole height stacks, up
        to the balanced request size) and his frames nearest the end station first in its context (then the earlier
        views that border it, ``patch_context``, at least half the slots when there are any); the rest packs as
        before (``pack_his``)."""
        E = [e for e in kgen if e.get("end_sphere") and not e["photo"]]
        if not E:
            return self.pack_his(kgen)
        S = self.S
        tmax = max(1, int(S.get("request_targets_max") or 32))
        cmax = max(0, int(S.get("request_context_max", 10)))
        ids = {id(e) for e in E}
        vs = [e for e in kgen if id(e) not in ids and not e["photo"]]
        n = len(vs) + len(E)
        size = -(-n // -(-n // tmax))
        pe = np.asarray(E[0]["node"]["pos"], np.float64)
        stk = vpl.height_stacks(vs, bool(getattr(self, "stack_by_node", False))) if vs else []
        dist = [min(float(np.linalg.norm(np.asarray(vs[j]["o"], np.float64) - pe)) for j in s) for s in stk]
        last = list(E)
        for k in np.argsort(dist, kind="stable"):
            if len(last) + len(stk[k]) <= min(size, tmax):
                last += [vs[j] for j in stk[k]]
        lid = {id(e) for e in last}
        reqs, ctx = self.pack_his([e for e in kgen if id(e) not in lid]) if len(last) < len(vs) + len(E) else ([], [])
        reqs, ctx = list(reqs), list(ctx)
        last.sort(key=lambda e: (e["order"] or 0))
        # bordering context without the views an end-sphere view would be a copy of (the export copy check runs
        # against the context; synthetic path: E180P25 was dropped as a copy of a path view in the context)
        k1, deg = float(S.get("copy_known1", 0.5)), float(S.get("copy_heading_deg", 5.0))
        prev = [c for r in reqs for c in r
                if not any(copy_flags(e, [c], k1, deg, lambda f: self.chain_step_m(f["node"], f)) for e in E)]
        cx = vpl.patch_context(last, prev, cmax) if prev else []
        U = np.unique(np.concatenate([np.asarray(e["hu4"], np.int64) for e in last]))
        nh = cmax - min(len(cx), cmax // 2)
        his = [h for h in self.end_his(pe, len(self.his_views())) if np.isin(h["hu4"], U).any()][:nh]
        reqs.append(last)
        ctx.append((his + list(cx))[:cmax])
        self.walk_info.setdefault("w21", {})["last_request"] = {"targets": len(last), "end_sphere": len(E),
                                                                "his_context": [h["dir"] for h in his],
                                                                "context": min(cmax, len(his) + len(cx))}
        return reqs, ctx

    def pack_his(self, kgen):
        reqs, ctx = super().pack(kgen)
        if self.ctx_mode != "frames" or not self.his_views():
            return reqs, ctx
        cmax, his, out = max(0, int(self.S.get("request_context_max", 10))), self.his_views(), []
        H = np.array([np.asarray(h["o"], np.float64) for h in his])
        for vs, cx in zip(reqs, ctx):
            U = np.unique(np.concatenate([np.asarray(e["hu4"], np.int64) for e in vs])) if vs else np.zeros(0, np.int64)
            ov = [int(np.isin(h["hu4"], U).sum()) for h in his]
            # N1d W8: his frames nearest the patch (that see its cells) first; our bordering views keep at least
            # half the slots when there are any (request 1 has none: his frames may fill all)
            O = np.array([np.asarray(e["o"], np.float64) for e in vs]).reshape(-1, 3)
            dn = [float(np.min(np.linalg.norm(O - H[j], axis=1))) if len(O) else 0.0 for j in range(len(his))]
            nh = cmax - min(len(cx), cmax // 2)
            top = sorted((j for j in range(len(his)) if ov[j] > 0), key=lambda j: (dn[j], j))[:nh]
            out.append(([his[j] for j in top] + list(cx))[:cmax])
        return reqs, out

    def fusion_extra(self):
        """N1c W5: his web frames go into the fusion as fusion-only frames (``his-NNN``), never as context in the
        default mode (N1: as context they make copies)."""
        return ([f"his-{int(f['id']):03d}" for f in (self.S.get("walk_frames") or [])] +
                [str(b["id"]) for b in (self.S.get("walk_bought") or [])])      # N1o: bought views, as bought

    # ---- N1m: the view budget (lead, 22.12: 10 000 credits = 5 000 fusion + 500 draft + 112 views x 40, 6 for probes)
    def copy_check(self, kgen):
        """The copy check, then the budget trim (``budget_trim``) on the views it kept, then the copy check again: the
        trimmed set packs into new requests whose contexts may differ (the dropped views of both passes count). When
        the second check drops views (t2: 106 -> 104), the trim reruns from the checked set with that many more views
        (at most 3 times) and keeps the largest result within the budget."""
        kgen = super().copy_check(kgen)
        if self.S.get("walk_view_budget") is None:
            return kgen
        first = dict(self.copy_info)
        B = max(0, int(self.S["walk_view_budget"]))
        snap = [(e, e["order"], e["reason"]) for e in kgen]

        def run(b):
            for e, o, r in snap:
                e["order"], e["reason"] = o, r
                e.pop("budget_trim_from", None)
                e.pop("copy_from", None)
            out = super(WalkMould, self).copy_check(self.budget_trim(kgen, b))
            return out, sum(1 for e in out if not e["photo"])

        b, best, tries = B, None, []
        for _ in range(4):
            out, n = run(b)
            tries.append([b, n])
            if n > B:
                break
            best = (b, out)
            if n == B or b >= len(kgen):
                break
            b += B - n
        if best is None or best[0] != tries[-1][0]:
            out, n = run(best[0] if best else B)
        info = self.copy_info
        self.walk_info["budget_trim"]["tries"] = tries
        self.copy_info = dict(info, flagged=first["flagged"] + info["flagged"], dropped=first["dropped"] + info["dropped"],
                              rounds=first["rounds"] + info["rounds"], after_budget_trim=info["dropped"])
        return out

    def make_generations(self, kgen):
        if self.S.get("walk_view_budget") is not None and not (self.packing and not self.req_mode):
            kgen = self.budget_trim(kgen)              # no copy check runs in this mode
        self._make_generations(kgen)

    def budget_trim(self, kgen, budget=None):
        """N1m (lead, 22.12): at most ``walk_view_budget`` new views (the photo is not one). After pruning and the
        copy check, remove one view at a time: the one whose removal lowers the planner objective least (the target
        weight ``tW`` only it covers: the mean of corridor known and shell coverage, W10; ties: the weight it holds
        as a second view, then the W9 directions it alone gives over all path stations, then the later order). Kept:
        W9 at station 0 (the photo) >= min(walk_sphere_w9, untrimmed) and at the last station >= min(walk_sphere_w9,
        untrimmed - BUDGET_W9_SLACK) (his frames count, W20); the photo, rungs and the goal ring are never removed.
        Removed views: ``order`` None, reason "budget_trim"; orders renumbered 1..n (requests form on the trimmed
        set, so order and context hold). Report ``walk.budget_trim``; if the W9 floors block the budget it stops and
        says how many views it could not remove. -> the kept views"""
        S = self.S
        B = max(0, int(S["walk_view_budget"] if budget is None else budget))
        w9_first = str(S.get("walk_budget_tie") or "pair").strip().lower() == "w9"
        new = [j for j, e in enumerate(kgen) if not e["photo"]]
        rep = {"budget": B, "views_before": len(new)}
        if len(new) <= B:
            self.walk_info["budget_trim"] = dict(rep, removed=0, views_after=len(new))
            return kgen
        W = self.tW
        tcs = [np.unique(np.asarray(e.get("tc", []), np.int64)) for e in kgen]
        cnt = np.zeros(len(W), np.int64)
        for t in tcs:
            cnt[t] += 1
        st = path_stations(self.lines, 2.0)
        D = w9_dirs()
        asp = float(S["render_h"]) / float(S["render_w"])
        M = np.zeros((len(kgen), len(st), len(D)), bool)
        for j, e in enumerate(kgen):
            fe = float(e["fov"])
            fv = math.degrees(2 * math.atan(math.tan(math.radians(fe) / 2) * asp))
            near = np.flatnonzero(np.linalg.norm(st - np.asarray(e["o"], np.float64), axis=1) <= W9_NEAR_M)
            if len(near):
                m = frustum_mask(D, e["R"], fe, fv)
                M[j, near] = m
        dc = M.sum(0).astype(np.int64)
        for v in frame_w9_views(S):
            near = np.flatnonzero(np.linalg.norm(st - v["c2w"][:3, 3], axis=1) <= W9_NEAR_M)
            if len(near):
                dc[near] += frustum_mask(D, v["c2w"][:3, :3], v["fov_h"], v["fov_v"])
        w9 = (dc > 0).mean(1)
        tgt = float(S.get("walk_sphere_w9") or 0.9)
        ends = (0, len(st) - 1)
        floor = (min(tgt, float(w9[0])), min(tgt, float(w9[-1]) - BUDGET_W9_SLACK))
        cov0 = float(W[cnt > 0].sum())
        alive = np.ones(len(kgen), bool)
        cand = [j for j in new if not kgen[j].get("chain") and not kgen[j].get("ring_goal")]
        removed, lost, blocked = [], 0.0, {}
        while int(alive[new].sum()) > B:
            best, why = None, {}
            for j in cand:
                if not alive[j]:
                    continue
                bad = [s for s, f in zip(ends, floor) if M[j, s].any() and ((dc[s] - M[j, s]) > 0).mean() < f - 1e-12]
                if bad:
                    why[j] = "photo" if bad[0] == 0 else "last"
                    continue
                t = tcs[j]
                p, w = float(W[t[cnt[t] == 2]].sum()), int((M[j] & (dc == 1)).sum())
                key = (float(W[t[cnt[t] == 1]].sum()),) + ((w, p) if w9_first else (p, w)) + (-int(kgen[j]["order"] or 0),)
                if best is None or key < best[0]:
                    best = (key, j)
            if best is None:
                blocked = {"views_left_over_budget": int(alive[new].sum()) - B,
                           "why": "every remaining view lowers W9 at station 0 or the last station under its floor",
                           "by_station": {k: int(sum(1 for x in why.values() if x == k)) for k in ("photo", "last")}}
                break
            u, j = best[0][0], best[1]
            p = float(W[tcs[j][cnt[tcs[j]] == 2]].sum())
            alive[j] = False
            cnt[tcs[j]] -= 1
            dc -= M[j]
            lost += u
            e = kgen[j]
            si = int(np.argmin(np.linalg.norm(st - np.asarray(e["o"], np.float64), axis=1)))
            kind = "end_sphere" if e.get("end_sphere") else "sphere" if e.get("sphere") else "path"
            removed.append({"view": f"{e['node']['id']}-{e['dir']}", "order": int(e["order"]), "kind": kind,
                            "station": si, "ring": int(e["node"]["ring"]), "pitch": round(float(e["pitch"]), 1),
                            "unique_w": round(u, 6), "second_w": round(p, 6)})
        for j, e in enumerate(kgen):
            if not alive[j]:
                e["budget_trim_from"], e["order"], e["reason"] = e["order"], None, "budget_trim"
        out = [e for j, e in enumerate(kgen) if alive[j]]
        for o, e in enumerate(out, 1):
            e["order"] = o
        full = np.zeros(len(W), bool)
        for j in np.flatnonzero(alive):
            full[tcs[j]] = True
        w9a = (dc > 0).mean(1)
        rep.update(tie="w9" if w9_first else "pair", removed=len(removed), views_after=int(alive[new].sum()), floors=[round(f, 4) for f in floor],
                   w9_station0=[round(float(w9[0]), 4), round(float(w9a[0]), 4)],
                   w9_last=[round(float(w9[-1]), 4), round(float(w9a[-1]), 4)],
                   w9_mean=[round(float(w9.mean()), 4), round(float(w9a.mean()), 4)],
                   objective_plan=[round(cov0, 5), round(cov0 - lost, 5)],
                   objective_full_recompute=round(float(W[full].sum()), 5), views=removed, blocked=blocked or None)
        self.walk_info["budget_trim"] = rep
        return out

    def _make_generations(self, kgen):
        super().make_generations(kgen)
        if self.S.get("walk_bought") or self.S.get("walk_refused"):      # N1p: must stay empty (tests)
            new = [e for e in kgen if e.get("order") and not e["photo"]]
            O = np.array([np.asarray(e["o"], np.float64) for e in new]).reshape(-1, 3)
            F = np.array([-np.asarray(e["R"], np.float64)[:, 2] for e in new]).reshape(-1, 3)
            bad = (self.his_dist(O) < HIS_MIN_M) | self.refused_pose(O, F) if len(new) else []
            self.walk_info.setdefault("bought", {})["replanned"] = [
                f"{e['node']['id']}-{e['dir']}" for e, b in zip(new, bad) if b]
        his = self.his_views()
        if not his:
            return
        k1, deg = float(self.S.get("copy_known1", 0.5)), float(self.S.get("copy_heading_deg", 5.0))
        kept = [e for e in kgen if e.get("order") and not e["photo"]]
        fl = [(f"{e['node']['id']}-{e['dir']}", copy_flags(e, his, k1, deg, lambda c: self.chain_step_m(c["node"], c)))
              for e in kept]
        self.walk_info["copy_vs_his"] = {"targets": len(kept), "flagged": int(sum(bool(f) for _, f in fl)),
                                         "examples": [[v, [[k, c["dir"], x] for k, c, x in f][:2]] for v, f in fl if f][:8]}

    def viewer_info(self):
        d = super().viewer_info()
        nodes = [n for n in self.nodes[1:]]
        if nodes:
            V = np.concatenate(self.lines)
            dxy = [float(np.min(np.linalg.norm(V[:, :2] - np.asarray(n["pos"])[:2], axis=1))) for n in nodes]
            self.walk_info["node_xy_to_his_cameras_m"] = _q(dxy)
        if self.w10 is not None:
            self.walk_info["w10"] = self.w10
        d["walk"] = self.walk_info
        return d
