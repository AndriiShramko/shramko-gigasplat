"""Step 3b: which web cameras to keep, remove or regenerate, and which new views the path needs. Local, free.

Usage (under the memory guard, from the worktree root):
    python -m gigasplat.memguard --limit-gb 2 -- python -X utf8 scripts/web_import/analyze.py work/web
Needs work/web/frames.json, work/web/analysis_np/*.npz (light_prep.py) and the splats SPZ; writes
work/web/analysis_np/triage.json. Numpy only, one camera at a time; no Blender.

Method (after view-planning-v2 scripts/proto/vp2_holes.py, adapted to cameras that carry their own depth):
- World: consensus voxels (VOX) in which at least 2 different frames put a confident depth point (see the grid
  comment for why not the splat centres). Eyes: every camera centre of his path and the midpoint of every step. Rays: Fibonacci sphere per eye.
  A ray ends on the first occupied voxel (surface) or leaves the grid (far / sky).
- A camera COVERS a surface ray when the end point is inside its image, seen within MAX_ANGLE of the viewer's line
  of sight, no farther than 2x the viewer's distance (detail), its own depth at that pixel lands on the same surface
  (|own - |E-c|| <= max(3 VOX, 20 %)) and its confidence there >= CONF. A far ray is covered when the direction is
  inside the image with confidence >= CONF.
- Smallest subset: exact greedy set multicover (need = min(K_REQ, cameras covering the ray), reverse pass) is
  printed; it keeps every camera here, so the subset used is the greedy prefix that keeps >= KEEP1 of the
  single-view and >= KEEP2 of the two-view coverage of the full set (two views: splat quality).
- Regenerate = needed by the subset but unhealthy (low confidence, strong roll, poor agreement with the splats,
  mostly sky; thresholds relative to the walk's own medians). New views = greedy cameras (HFOV 144) at path eyes
  over the rays no camera covers: first below 45 deg (level), then the whole sphere (tilted up as needed).
"""
from __future__ import annotations

import collections
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

W = wi_out.out_dir()
A = W / "analysis_np"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.spz import read_spz  # noqa: E402

memguard.require_free("web camera analysis")
N_DIRS, MAX_ANGLE, CONF, K_REQ = 600, 45.0, 0.3, 2
CONF_BAD, ROLL_BAD, AGREE_BAD, FAR_BAD = 0.35, 20.0, 0.5, 0.6
COST_PER_SLOT, SPLATS_REFINED = 40, 5000  # docs/build-spec.md §6: unknown price = 40 x slots, printed ">="

meta = json.loads((W / "frames.json").read_text(encoding="utf-8"))["frames"]
cams = [dict(np.load(A / f"{f['n']:03d}.npz")) for f in meta]
n_cam = len(cams)
C2W = np.stack([c["c2w"] for c in cams])
POS, FWD, UP, RIGHT = C2W[:, :3, 3], -C2W[:, :3, 2], C2W[:, :3, 1], C2W[:, :3, 0]
GRID_SHAPE = [(int(c["h"]) // int(c["stride"]), int(c["w"]) // int(c["stride"])) for c in cams]
med_depth = np.array([float(np.nanmedian(c["depth"])) for c in cams])
VOX = float(np.clip(np.median(med_depth) / 40, 0.05, 2.0))


def project(k, x):
    """World points x (m, 3) -> pixel u, v (floats), distance, in-front mask, for camera k."""
    c = cams[k]
    loc = (x - POS[k]) @ C2W[k, :3, :3]
    z = -loc[:, 2]
    zs = np.where(z > 1e-6, z, np.nan)
    u = float(c["cx"]) + float(c["fx"]) * loc[:, 0] / zs
    v = float(c["cy"]) - float(c["fy"]) * loc[:, 1] / zs
    return u, v, np.linalg.norm(x - POS[k], axis=1), z > 0.05


# --- self-check of the projection convention on each camera's own points ------------------------------------------
errs = []
for k in (0, 1, n_cam - 1):
    c = cams[k]
    s = int(c["stride"])
    gh, gw = GRID_SHAPE[k]
    jj, ii = np.meshgrid(np.arange(gw), np.arange(gh))
    pts = c["pts"].reshape(gh, gw, 3)
    ok = np.isfinite(pts).all(2)
    u, v, _, _ = project(k, pts[ok])
    errs.append(float(np.nanmax(np.hypot(u - (jj[ok] * s + 0.5), v - (ii[ok] * s + 0.5)))))
print("projection self-check, max pixel error:", [round(e, 2) for e in errs])


def sample(k, u, v, arr):
    s = int(cams[k]["stride"])
    gh, gw = GRID_SHAPE[k]
    i = np.clip((np.nan_to_num(v, nan=-1) // s).astype(int), 0, gh - 1)
    j = np.clip((np.nan_to_num(u, nan=-1) // s).astype(int), 0, gw - 1)
    return arr.reshape(gh, gw, *arr.shape[1:])[i, j] if arr.ndim > 1 and arr.shape[0] == gh * gw else arr[i, j]


# --- world grid ----------------------------------------------------------------------------------------------------
# Measured: rays from a camera through its own pixels hit the splat-centre grid at ~0.7 of its own depth (floaters;
# median own/T 1.42-1.47 for every opacity-free density threshold), the grid of all frame points at ~0.5. The
# consensus grid, voxels that at least 2 different frames put a confident point in, gives 1.18 (41 % within 20 %):
# the world here is that consensus. The splat grid (dilated) is kept for the per-camera agreement figure only.
_rub = read_spz(next((W / "splats").glob("refined_*.spz"))).pos.astype(np.float64)
sp = np.stack([_rub[:, 0], -_rub[:, 2], _rub[:, 1]], 1)  # RUB -> Blender, as Blender's SPZ importer does
del _rub
_old = W / "analysis" / "splats.npz"  # positions Blender's importer produced, dumped before the rebuild
if _old.exists():
    print("splat centres vs Blender's importer: max diff", float(np.abs(np.load(_old)["position"][:5000] - sp[:5000]).max()))
lo, hi = np.percentile(sp, 0.2, 0) - 2 * VOX, np.percentile(sp, 99.8, 0) + 2 * VOX
shape = np.ceil((hi - lo) / VOX).astype(int)
occ = np.zeros(shape, bool)
ijk = ((sp - lo) / VOX).astype(int)
inb = np.all((ijk >= 0) & (ijk < shape), 1)
occ[tuple(ijk[inb].T)] = True
splat_d = occ.copy()
for ax in range(3):
    splat_d |= np.roll(occ, 1, ax) | np.roll(occ, -1, ax)
lin_all, fid_all = [], []
for k, c in enumerate(cams):
    p = c["pts"][np.isfinite(c["pts"]).all(1) & (c["conf"].reshape(-1) >= CONF)]
    q = ((p - lo) / VOX).astype(int)
    ok = np.all((q >= 0) & (q < shape), 1)
    lin_all.append(np.ravel_multi_index(tuple(q[ok].T), shape))
    fid_all.append(np.full(int(ok.sum()), k))
pairs = np.unique(np.stack([np.concatenate(lin_all), np.concatenate(fid_all)], 1), axis=0)
n_frames_vox = np.bincount(pairs[:, 0], minlength=int(np.prod(shape))).reshape(shape)
occ_d = n_frames_vox >= 2
print(f"VOX {VOX:.2f}, grid {shape.tolist()}, splat voxels {occ.sum()}, consensus voxels {occ_d.sum()}")


def march(o, d, t_max):
    out = np.full(len(o), np.inf)
    ts = np.arange(0.5 * VOX, t_max, 0.5 * VOX)
    for a in range(0, len(o), 128):
        p = o[a:a + 128, None] + d[a:a + 128, None] * ts[None, :, None]
        q = ((p - lo) / VOX).astype(int)
        inside = np.all((q >= 0) & (q < shape), 2)
        h = np.zeros(inside.shape, bool)
        h[inside] = occ_d[tuple(q[inside].T)]
        first = np.where(h.any(1), h.argmax(1), -1)
        out[a:a + 128] = np.where(first >= 0, ts[np.maximum(first, 0)], np.inf)
    return out


def fib(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = math.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)  # Z-up


# --- per-camera health ---------------------------------------------------------------------------------------------
health = []
for k, c in enumerate(cams):
    pts = c["pts"]
    ok = np.isfinite(pts).all(1)
    conf = c["conf"].reshape(-1)
    q = ((pts[ok] - lo) / VOX).astype(int)
    inside = np.all((q >= 0) & (q < shape), 1)
    hit = np.zeros(len(q), bool)
    hit[inside] = splat_d[tuple(q[inside].T)]
    others = np.zeros(len(q), bool)  # another frame put a point in the same voxel
    good = inside & (conf[ok] >= CONF)
    others[good] = n_frames_vox[tuple(q[good].T)] >= 2
    dist = np.linalg.norm(pts[ok] - POS[k], axis=1)
    near = dist < 3 * np.median(med_depth)
    far_share = float(1 - np.mean(inside))  # points outside the splats' box: sky or far background
    roll = math.degrees(math.atan2(RIGHT[k, 2], UP[k, 2]))
    pitch = math.degrees(math.asin(np.clip(FWD[k, 2], -1, 1)))
    yaw = math.degrees(math.atan2(FWD[k, 1], FWD[k, 0]))
    health.append({"conf_mean": float(np.mean(conf[ok])), "conf_low_share": float(np.mean(conf[ok] < CONF)),
                   "splat_agree": float(np.mean(hit[near & inside])) if (near & inside).any() else 0.0,
                   "confirmed": float(np.mean(others[good & near])) if (good & near).any() else 0.0,
                   "far_share": far_share, "roll": roll, "pitch": pitch, "yaw": yaw})
# outliers against the walk itself (the frames are generated and only roughly agree with each other)
med_conf = float(np.median([h["conf_mean"] for h in health]))
med_confirmed = float(np.median([h["confirmed"] for h in health]))
CONF_BAD, AGREE_BAD = min(CONF_BAD, 0.6 * med_conf), 0.5 * med_confirmed
print(f"median confidence {med_conf:.2f}, median confirmed-by-another-frame {med_confirmed:.2f} "
      f"-> flags below {CONF_BAD:.2f} / {AGREE_BAD:.2f}")

# --- rays from his path --------------------------------------------------------------------------------------------
mids = (POS[1:] + POS[:-1]) / 2
eyes = np.concatenate([POS, mids])
dirs = fib(N_DIRS)
E = np.repeat(eyes, N_DIRS, 0)
D = np.tile(dirs, (len(eyes), 1))
t_max = float(np.linalg.norm(hi - lo))
T = march(E, D, t_max)
hit = np.isfinite(T)
END = E + D * np.where(hit, T, 0)[:, None]
print(f"eyes {len(eyes)}, rays {len(E)}, surface {hit.mean():.2f}, far {1 - hit.mean():.2f}")

cos_max = math.cos(math.radians(MAX_ANGLE))
COV = np.zeros((n_cam, len(E)), bool)
for k, c in enumerate(cams):
    gh, gw = GRID_SHAPE[k]
    pts_g = c["pts"].reshape(gh, gw, 3)
    conf_g = c["conf"].reshape(gh, gw)
    w, h = int(c["w"]), int(c["h"])
    # surface rays
    idx = np.flatnonzero(hit)
    u, v, dist, front = project(k, END[idx])
    inimg = front & (u >= 0) & (u < w) & (v >= 0) & (v < h)
    vv = (END[idx] - POS[k]) / np.maximum(dist, 1e-9)[:, None]
    ang_ok = np.einsum("mk,mk->m", vv, D[idx]) >= cos_max
    detail_ok = dist <= 2 * T[idx] + 5 * VOX
    cand = inimg & ang_ok & detail_ok
    ci = idx[cand]
    own = sample(k, u[cand], v[cand], pts_g)
    own_d = np.linalg.norm(own - POS[k], axis=1)
    same = np.abs(own_d - dist[cand]) <= np.maximum(3 * VOX, 0.2 * dist[cand])
    cf = sample(k, u[cand], v[cand], conf_g) >= CONF
    COV[k, ci[same & cf]] = True
    # far rays: the direction inside the image with confidence
    idx = np.flatnonzero(~hit)
    u, v, _, front = project(k, POS[k] + D[idx])
    inimg = front & (u >= 0) & (u < w) & (v >= 0) & (v < h)
    cf = np.zeros(len(idx), bool)
    cf[inimg] = sample(k, u[inimg], v[inimg], conf_g) >= CONF
    COV[k, idx[inimg & cf]] = True

n_full = COV.sum(0)
covered = n_full > 0
print(f"covered by the full set: {covered.mean():.3f} of rays (surface {covered[hit].mean():.3f}, "
      f"far {covered[~hit].mean():.3f}); >=2 views: {(n_full >= 2).mean():.3f}")


def score(k):  # tie-break: healthier cameras first
    hh = health[k]
    return hh["conf_mean"] + 0.5 * hh["confirmed"] - abs(hh["roll"]) / 90


def multicover(kreq):
    need = np.minimum(kreq, n_full).astype(int)
    chosen = []
    left = need.copy()
    while left.sum() > 0:
        gain = (COV & (left > 0)[None]).sum(1).astype(float)
        gain[chosen] = -1
        best = int(np.argmax(gain + 1e-3 * np.array([score(k) for k in range(n_cam)])))
        if gain[best] <= 0:
            break
        chosen.append(best)
        left = np.maximum(left - COV[best], 0)
    # reverse pass: drop what the rest can spare, weakest first
    for k in sorted(chosen, key=score):
        rest = [j for j in chosen if j != k]
        if np.all(COV[rest].sum(0) >= need):
            chosen = rest
    return sorted(chosen), need


sub1, _ = multicover(1)
sub2, need2 = multicover(K_REQ)
print(f"exact subset: K_REQ=1 -> {len(sub1)} cameras, K_REQ={K_REQ} -> {len(sub2)} cameras")
others_cov = COV.sum(0)
unique = [int(np.sum(COV[k] & (others_cov - COV[k] < need2))) for k in range(n_cam)]
print("unique rays per camera, percent of rays: p10/50/90", np.percentile(unique, [10, 50, 90]).round(0) / len(E) * 100)
# Exact cover keeps every camera: each one is the only view of a few rays near its own eye, because the generated
# frames agree with each other only roughly. Practical subset: greedy (1 per first view, 0.5 per second view), the
# shortest prefix that keeps >= KEEP1 of the single-view and >= KEEP2 of the two-view coverage of the full set.
KEEP1, KEEP2 = 0.97, 0.90
full1, full2 = int((n_full >= 1).sum()), int((n_full >= 2).sum())
order, cnt, curve = [], np.zeros(len(E), int), []
while len(order) < n_cam:
    g = (COV & (cnt == 0)[None]).sum(1) + 0.5 * (COV & (cnt == 1)[None]).sum(1) + 1e-3 * np.array([score(k) for k in range(n_cam)])
    g[order] = -1
    b = int(np.argmax(g))
    order.append(b)
    cnt += COV[b]
    curve.append(((cnt >= 1).sum() / full1, (cnt >= 2).sum() / full2))
n_sub = next(i + 1 for i, (a, b) in enumerate(curve) if a >= KEEP1 and b >= KEEP2)
sub2 = sorted(order[:n_sub])
print(f"practical subset: {n_sub} cameras keep {curve[n_sub - 1][0]:.3f} of single and {curve[n_sub - 1][1]:.3f} of "
      f"two-view coverage; curve at 20/30/40/50: " + ", ".join(f"{curve[i - 1][0]:.2f}/{curve[i - 1][1]:.2f}"
                                                                 for i in (20, 30, 40, 50)))

# near-duplicate poses
dups = collections.defaultdict(list)
for i in range(n_cam):
    for j in range(i + 1, n_cam):
        d = np.linalg.norm(POS[i] - POS[j])
        ang = math.degrees(math.acos(np.clip(FWD[i] @ FWD[j], -1, 1)))
        if d < 0.1 * min(med_depth[i], med_depth[j]) and ang < 15:
            dups[i].append(j)
            dups[j].append(i)

used_as_ctx = collections.Counter(c for f in meta for c in f["ctx"])
rows, classes = [], collections.Counter()
for k, f in enumerate(meta):
    hh = health[k]
    bad = []
    if hh["conf_mean"] < CONF_BAD:
        bad.append(f"low depth confidence {hh['conf_mean']:.2f}")
    if abs(hh["roll"]) > ROLL_BAD:
        bad.append(f"rolled {hh['roll']:.0f} deg")
    if hh["confirmed"] < AGREE_BAD:
        bad.append(f"only {hh['confirmed']:.0%} of its geometry confirmed by another frame")
    if hh["far_share"] > FAR_BAD:
        bad.append(f"{hh['far_share']:.0%} sky or far")
    if not f["in_splats"]:
        bad.append("not used by the splats run")
    needed = k in sub2
    if k == 0:
        cls, why = "keep", "his own photo, the anchor of the walk"
    elif needed and not bad:
        cls, why = "keep", f"needed for coverage: {unique[k]} rays only it covers"
    elif needed:
        cls, why = "regenerate", "needed for coverage, but " + "; ".join(bad)
    else:
        why = (f"redundant: the kept cameras cover what it shows except {unique[k] / len(E):.2%} of the rays" +
               (f"; near-duplicate of {', '.join(f'{j:03d}' for j in dups[k])}" if dups[k] else "") +
               ("; " + "; ".join(bad) if bad else ""))
        cls = "remove"
    classes[cls] += 1
    rows.append({"n": k, "time": f["time"][11:19], "pos": POS[k].round(2).tolist(), "fwd": FWD[k].round(3).tolist(),
                 "yaw": round(hh["yaw"], 1), "pitch": round(hh["pitch"], 1), "roll": round(hh["roll"], 1),
                 "hfov": f["hfov"], "n_ctx": len(f["ctx"]), "used_as_ctx": used_as_ctx[k], "in_splats": f["in_splats"],
                 "median_depth": round(float(med_depth[k]), 1), "conf_mean": round(hh["conf_mean"], 2),
                 "splat_agree": round(hh["splat_agree"], 2), "confirmed": round(hh["confirmed"], 2), "far_share": round(hh["far_share"], 2),
                 "rays_covered": int(COV[k].sum()), "unique_rays": unique[k], "in_subset_k1": k in sub1,
                 "in_subset_k2": needed, "near_duplicates": dups[k], "class": cls, "reason": why,
                 "c2w": C2W[k].round(5).tolist()})

# --- holes and new views -------------------------------------------------------------------------------------------
keep_set = [r["n"] for r in rows if r["class"] in ("keep", "regenerate")]
holes = ~covered
elev = np.degrees(np.arcsin(np.clip(D[:, 2], -1, 1)))
band = {"up (>45 deg)": elev > 45, "down (<-45 deg)": elev < -45, "around": np.abs(elev) <= 45}
print("holes:", f"{holes.mean():.3f} of rays;", {k: f"{np.mean(holes & m) / max(np.mean(m), 1e-9):.3f}" for k, m in band.items()})


def look_at(eye, fwd):
    f = fwd / np.linalg.norm(fwd)
    r = np.cross(f, [0, 0, 1.0])
    r = r / np.linalg.norm(r) if np.linalg.norm(r) > 1e-6 else np.array([1.0, 0, 0])
    u = np.cross(r, f)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = r, u, -f, eye
    return m


th_h = math.tan(math.radians(144) / 2)  # new views: 1280 x 720 at HFOV 144, as most web-app steps
th_v = th_h * 720 / 1280
step_med = float(np.median(np.linalg.norm(np.diff(POS, axis=0), axis=1)))
eye_of_ray = np.repeat(np.arange(len(eyes)), N_DIRS)
low = elev <= 45
bands = {"sky (>45 deg up)": elev > 45, "horizon (+-45 deg)": np.abs(elev) <= 45, "ground (>45 deg down)": elev < -45}


def band_share(mask):
    return {k: float((mask & m).sum() / max(m.sum(), 1)) for k, m in bands.items()} | {"sphere": float(mask.mean())}


EYE_NEAR = [np.flatnonzero(np.linalg.norm(E - p, axis=1) <= 1.5 * step_med) for p in eyes]  # once per eye


def frustum_hits(e, fd, mask):
    idx = EYE_NEAR[e][mask[EYE_NEAR[e]]]
    loc = D[idx] @ look_at(eyes[e], fd)[:3, :3]
    z = -loc[:, 2]
    return idx[(z > 0) & (np.abs(loc[:, 0]) <= th_h * z) & (np.abs(loc[:, 1]) <= th_v * z)]


def grow(select_mask, left_all, dirs, stop, cap, phase):
    """Greedy views at path eyes over the rays in ``select_mask``; every pick also clears what it covers in
    ``left_all``. Stops when select_mask has <= stop rays, a pick gains < 0.2 % of the rays, or at ``cap`` views."""
    picks = []
    while select_mask.sum() > stop and len(new_views) + len(picks) < cap:
        best = None
        for e in np.unique(eye_of_ray[select_mask]):
            for fd in dirs:
                hit = frustum_hits(e, fd, select_mask)
                if best is None or len(hit) > len(best[2]):
                    best = (e, fd, hit)
        if best is None or len(best[2]) < 0.002 * len(E):
            break
        e, fd, hit = best
        select_mask[hit] = False
        left_all[frustum_hits(e, fd, left_all)] = False
        pitch = round(math.degrees(math.asin(np.clip(fd[2], -1, 1))), 0)
        picks.append({"eye_index": int(e), "c2w": look_at(eyes[e], fd).round(5).tolist(), "hole_rays": int(len(hit)),
                      "near_camera": int(e) if e < n_cam else f"{e - n_cam:03d}-{e - n_cam + 1:03d} midpoint",
                      "pitch": pitch, "hfov": 144, "kind": "sky" if pitch > 30 else "ground", "phase": phase})
    return picks


left_all = holes.copy()
before = band_share(holes)
# phase 1 (as shown to him as N01-N20): holes below 45 deg, level-ish candidates
cand_low = fib(200)
cand_low = cand_low[np.abs(cand_low[:, 2]) < 0.97]
new_views = []
left_low = holes & low
new_views += grow(left_low, left_all, cand_low, 0.02 * low.sum(), 24, "below 45")
after_ground = band_share(left_all)
# phase 2 (no holes: the budget lowers detail, never coverage): the whole sphere, tilted up as far as needed
new_views += grow(left_all.copy(), left_all, fib(200), 0.02 * len(E), 60, "whole sphere")
after_all = band_share(left_all)
print("holes before :", {k: round(v, 3) for k, v in before.items()})
print("after ground :", {k: round(v, 3) for k, v in after_ground.items()})
print("after all    :", {k: round(v, 3) for k, v in after_all.items()})
print(f"new views: {len(new_views)} (phase 1 {sum(v['phase'] == 'below 45' for v in new_views)}, phase 2 "
      f"{sum(v['phase'] == 'whole sphere' for v in new_views)}; sky-tilted (pitch > 30) "
      f"{sum(v['kind'] == 'sky' for v in new_views)})")

# --- cost (build-spec §6: unknown price = 40 per slot, slots = targets + context, printed ">=") --------------------
n_regen, n_new = classes["regenerate"], len(new_views)
targets = n_regen + n_new
ctx = len([r for r in rows if r["class"] == "keep"])
n_req = math.ceil(targets / (128 - ctx))  # extension and API: context + targets <= 128 per request
batched = COST_PER_SLOT * (targets + n_req * ctx)
per_step = COST_PER_SLOT * targets * (1 + ctx)
ctx_free = COST_PER_SLOT * targets
walk_model = sum(COST_PER_SLOT * (1 + len(f["ctx"])) for f in meta if f["task"] == "atlasGenerate")
print(f"classes: {dict(classes)}; new views {n_new}; targets {targets}, context {ctx}, requests {n_req}")
print(f"cost model >=: batched {batched}, one view per request {per_step}; if context is free: {ctx_free}; "
      f"refined splats {SPLATS_REFINED} (documented). The same model prices his free web walk at {walk_model}.")
for r in rows:
    if r["class"] != "keep" or r["n"] == 0:
        print(f"{r['n']:03d} {r['class']:10s} {r['reason'][:150]}")
out = {"params": {"N_DIRS": N_DIRS, "MAX_ANGLE": MAX_ANGLE, "CONF": CONF, "K_REQ": K_REQ, "VOX": VOX,
                  "eyes": len(eyes), "rays": int(len(E))},
       "coverage": {"full": float(covered.mean()), "two_views": float((n_full >= 2).mean()),
                    "subset_k1": len(sub1), "subset_k2": len(sub2), "holes": float(holes.mean()),
                    "holes_before": before, "holes_after_ground": after_ground, "holes_after_all": after_all},
       "classes": dict(classes), "cameras": rows, "new_views": new_views,
       "cost": {"targets": targets, "context": ctx, "requests_batched": n_req, "batched_ge": batched,
                "per_step_ge": per_step, "context_free": ctx_free, "splats_refined": SPLATS_REFINED,
                "walk_model": walk_model},
       "near_duplicate_pairs": sum(len(v) for v in dups.values()) // 2,
       "greedy_order": order, "greedy_curve": curve, "n_subset": n_sub}
print("near-duplicate pose pairs:", out["near_duplicate_pairs"])
(A / "triage.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
