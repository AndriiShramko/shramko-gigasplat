"""T1c / T1d (docs/wip/test-bed.md, Stage T1 step 6): plans A, B, C, D, D-wide and E on the test bed, their stats,
and the T2 export.

  blender-panel venv, PYTHONPATH = this worktree, under memguard 3 GB:
  python -X utf8 scripts/proto/t_plans.py plan [A B C D D-wide E] [--budget 24] [--set key=value ...]
  python -X utf8 scripts/proto/t_plans.py export      (no World Labs call: writes work/t_bed/plans/t2_requests.json)
  python -X utf8 scripts/proto/t_plans.py remake --budget 24   (plan all six + stats + export + top views)
  system python (pictures): python scripts/proto/s18_show.py work/t_bed/plans/<V> work/t_bed/grid_kitchen2_l1.npz

Variants (all from the source photo's camera, work/t_bed/photo/cameras.json, grid frame = raw PLY frame, z up):
- A: the S19 default (fov_deg 0 = the photo's 72 deg, one view per station, known 0.30-0.85, rounds of <= 12 outward);
- B: the same at 120 deg with ``trunk_widen`` (the first view replaces the photo in place);
- C: the maintainer's manual style: 144 deg, level (no tiers, pitch 0 only), one target per request
  (``round_views_max`` 1), so every request chains from all earlier frames;
- E: plan A's views in ONE request (Atlas orders them itself; Atlas paper: hierarchical rollouts over keyframes);
- D: skeleton first. Request 1: budget/2 stations by farthest-point sampling over the viewer zone (eye height, walkable
  zone ground, clear of matter), each at the photo FOV and pitch 0 with the yaw that covers the most viewer-target
  weight among the yaws within the sky / near limits. Request 2: budget/2 fill-in views picked greedily by viewer
  coverage gain at need x 1 (photo + skeleton known), 0.5 b spacing to every station, same limits;
- D-wide: D's skeleton stations at 120 deg (yaw re-picked at 120 under the same limits), ``context_only``: sent as
  context, left out of the fused splat. The fill-in follows D's rule with only the photo counted as known (the
  skeleton is not fused), spacing against every station including the skeleton.
D and D-wide place stations with the scan's free space: an ORACLE (from one photo the far free space is unknown).
"Budget" is the number of generated target views (the photo is not a target); max_views counts the photo when it
stays in the plan, so A and C get budget + 1. Writes work/t_bed/plans/<V>/tree.json, summary.json (+ req.json for A-C)."""
import argparse
import copy
import inspect
import json
import math
import sys
import textwrap
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

from gigasplat.api.convert import matrix_to_xyzw, xyzw_to_matrix  # noqa: E402
from gigasplat.plan import mould_plan as mp           # noqa: E402
from gigasplat.plan import photogrammetry as pg       # noqa: E402
from gigasplat.plan import tree_plan as tp            # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402
from gigasplat.plan import viewer_cover as vc         # noqa: E402

TB = ROOT / "work" / "t_bed"
GRID = TB / "grid_kitchen2_l1.npz"
PHOTO = TB / "photo" / "cameras.json"
OUT = TB / "plans"
ATLAS_W, ATLAS_H = 1280, 720
CREDITS_PER_VIEW = 40
VARIANTS = {
    "A": {},
    "B": {"fov_deg": 120.0, "trunk_widen": True},
    # C: the maintainer's chain, one target per request (T1f lead decision: Z12 would otherwise merge its one-view
    # generations into requests of <= 12 at export)
    "C": {"fov_deg": 144.0, "tiers_up": 0, "tiers_down": 0, "round_views_max": 1, "round_anchors": 1,
          "request_size_max": 1},
}
LEVEL = {"C"}
ALL = ["A", "B", "C", "D", "D-wide", "E"]
ORDER = ["A", "B", "E", "D", "D-wide", "C"]       # E reads A; C's level patch is process-wide: last

# S20 Z4 / Z5 shares, as tree_requirements defines them on growth-planner (used from there once merged)
SKY_MAX = getattr(tr, "SKY_MAX", 0.25)
NEAR_M, NEAR_MAX, DEPTH_MIN_M = getattr(tr, "NEAR_M", 0.5), getattr(tr, "NEAR_MAX", 0.30), getattr(tr, "DEPTH_MIN_M", 1.0)
SHARE_TMAX = 300.0
# D / D-wide (ours)
CAND_STEP_M = 1.0                      # station lattice over the zone (eye height over the zone ground)
YAWS = np.arange(0.0, 360.0, 30.0)
FILL_PITCHES = (0.0, -45.0, 30.0)      # the planner's ground-layer pitches (mould_plan.PITCH[0])
SKEL_WIDE_FOV = 120.0
SEL_TARGETS = 30_000                   # the planner's VIEWER_SAMPLE; seed 1 (the measure samples 100k with seed 0)


def _val(s):
    try:
        return json.loads(s)
    except ValueError:
        return s


def level_only():
    """C is level. The planner has no setting for it, so patch it in memory for this process only (the planner is
    the lead's, S20): every layer offers pitch 0 only, the trunk steps drop their -45 layer, the look-back view is
    held level. Fails loudly when the planner's source no longer matches."""
    from gigasplat.plan import viewer_plan as vp
    mp.PITCH = {0: (0.0,), 1: (0.0,), -1: (0.0,)}
    for mod, cls, name, old, new in (
            (mp, mp.MouldPlanner, "grow_steps", "{round(float(pitch), 3), -45.0}", "{round(float(pitch), 3)}"),
            (vp, vp.ViewerMould, "look_back", "-45.0, 30.0)", "0.0, 0.0)")):
        src = textwrap.dedent(inspect.getsource(getattr(cls, name)))
        if src.count(old) != 1:
            raise SystemExit(f"level patch: {cls.__name__}.{name} changed, re-check t_plans.level_only")
        ns = dict(vars(mod))
        exec(compile(src.replace(old, new), f"<t_plans level {name}>", "exec"), ns)
        setattr(cls, name, ns[name])


def photo_pose():
    fr = json.loads(PHOTO.read_text(encoding="utf-8"))["frames"][0]
    e, k = fr["camera"]["extrinsics"], fr["camera"]["intrinsics"]
    assert e["coordinateSystem"] == "rub"
    c2w = np.eye(4)
    c2w[:3, :3] = xyzw_to_matrix(e["quaternion"])
    c2w[:3, 3] = e["position"]
    f = -c2w[:3, 2]
    hfov = math.degrees(2 * math.atan(k["width"] / 2 / k["fx"]))
    return {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))), "hfov": hfov}, fr


def gen_views(tree):
    return sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])


def is_photo(v, pose):
    return (v["dir"] == "F" and abs(float(v["fov_h_deg"]) - pose["hfov"]) < 1e-3
            and np.allclose(np.asarray(v["c2w"])[:3, 3], pose["position"], atol=1e-3))


def norm_angles(yaw, pitch):
    """(yaw, pitch) in degrees -> the same direction with yaw in [0, 360) and pitch in [-90, 90] (T1e: the planner
    leaves some skipped views at yaw 363-399 or -121, which the Blender panel refuses). A pitch past a pole is folded
    back over it and the yaw turned by 180."""
    p = (float(pitch) + 180.0) % 360.0 - 180.0
    y = float(yaw)
    if p > 90.0:
        p, y = 180.0 - p, y + 180.0
    elif p < -90.0:
        p, y = -180.0 - p, y + 180.0
    y %= 360.0
    if y >= 360.0:                        # -1e-14 % 360 == 360.0
        y -= 360.0
    return y + 0.0, p + 0.0               # + 0.0 drops a -0.0


def norm_tree_angles(tree):
    """Every view's ``yaw_deg`` / ``pitch_deg`` (skipped ones too) and the photo pose normalised, in place."""
    for v in tree.get("views", []):
        if "yaw_deg" in v or "pitch_deg" in v:
            v["yaw_deg"], v["pitch_deg"] = norm_angles(v.get("yaw_deg", 0.0), v.get("pitch_deg", 0.0))
    pp = tree.get("photo_pose")
    if pp and "heading" in pp:
        pp["heading"], pp["pitch"] = norm_angles(pp["heading"], pp.get("pitch", 0.0))
    return tree


def requests_of(tree, pose):
    """[(label, [target views])] in plan order. S20 Z12 trees carry the requests formed at export (``tree["requests"]``,
    consecutive generations merged into <= 12 views; the label is their generations); older trees and ours (D, D-wide)
    use ``generations[*].requests`` (S19 Y4: one request per generation). The photo is a source, never a target."""
    by_id = {v["id"]: v for v in gen_views(tree)}
    out = []
    if tree.get("requests") is not None:
        for q in tree["requests"]:
            T = [by_id[i] for i in q["views"] if i in by_id and not is_photo(by_id[i], pose)]
            if T:
                out.append((list(q.get("gens", [])), T))
        # trunk_widen (B): the planner flags its widened view at the photo pose as the photo and leaves it out of the
        # export, but Atlas has to generate it, from the photo. T1f: it joins the first request (alone it would be a
        # request whose cameras all stand at the photo position, which the export check refuses)
        sent = {v["id"] for _, T in out for v in T}
        miss = [v for v in by_id.values() if not is_photo(v, pose) and v["id"] not in sent]
        if miss:
            assert all(int(v["gen"]) == 1 for v in miss), [v["id"] for v in miss]
            if out:
                out[0] = (sorted({1, *out[0][0]}), miss + out[0][1])
            else:
                out.append(([1], miss))
    else:
        for g in tree["generations"]:
            for ids in g["requests"]:
                T = [by_id[i] for i in ids if i in by_id and not is_photo(by_id[i], pose)]
                if T:
                    out.append((int(g["gen"]), T))
    n = sum(len(T) for _, T in out)
    assert n == sum(not is_photo(v, pose) for v in by_id.values()), "a planned view is in no request"
    return out


def _dump(p, obj):
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


def _pose_json(pose):
    return {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v) for k, v in pose.items()}


# ------------------------------------------------------------------------------------------------ shares, cover
def view_shares(grid, O, R, FOV, chunk=400):
    """S20 Z4 / Z5 ``tree_requirements.view_shares`` (growth-planner; its copy until merged): per view the sky share
    (rays with no hit at or above the horizon), near share (hits within NEAR_M) and median hit depth, on the planner's
    48 x 27 ray grid to SHARE_TMAX."""
    if hasattr(tr, "view_shares"):
        return tr.view_shares(grid, O, R, FOV)
    sky, near, med = [], [], []
    w, h = tp.RAYS_W, tp.RAYS_H
    for a in range(0, len(O), chunk):
        o_, r_, f_ = O[a:a + chunk], R[a:a + chunk], FOV[a:a + chunk]
        d = np.concatenate([tp._base_rays(float(f), w, h) @ np.asarray(r, np.float64).T for r, f in zip(r_, f_)])
        o = np.repeat(np.asarray(o_, np.float64).reshape(-1, 3), w * h, 0)
        hit, t = grid.march(o, d, tmax=SHARE_TMAX, maxit=tp.MARCH_MAXIT)
        n = len(o_)
        hit = (hit >= 0).reshape(n, -1)
        t = np.asarray(t, np.float64).reshape(n, -1)
        dz = d[:, 2].reshape(n, -1)
        nr = max(1, hit.shape[1])
        sky.append((~hit & (dz >= -1e-9)).sum(1) / nr)
        near.append((hit & (t < NEAR_M)).sum(1) / nr)
        med.append(np.array([float(np.median(tt[m])) if m.any() else np.inf for tt, m in zip(t, hit)]))
    cat = (lambda x: np.concatenate(x) if x else np.zeros(0))
    return cat(sky), cat(near), cat(med)


def shares_ok(sky, near, med):
    return ((np.asarray(sky) <= SKY_MAX + 1e-12) & (np.asarray(near) <= NEAR_MAX + 1e-12)
            & (np.asarray(med) >= DEPTH_MIN_M - 1e-12))


def cover_sets(grid, tg, views, sample):
    """Per view the targets (of ``sample``) it covers by the viewer measure (``vc.cover_pairs``)."""
    if not views:
        return []
    ci, si = vc.cover_pairs(grid, tg, views, sample)
    o = np.argsort(ci, kind="stable")
    ci, si = ci[o], si[o]
    cut = np.searchsorted(ci, np.arange(len(views) + 1))
    return [si[cut[k]:cut[k + 1]] for k in range(len(views))]


def b_of(grid, S, P, fov):
    """R7's b (``pg.spacing`` at ``pg.station_depth`` over the walk map), as s18_show / the planner use it."""
    P = np.atleast_2d(np.asarray(P, np.float64))
    D = pg.station_depth(grid, P, P[:, 2] - grid.walk_at(P), S["cam_height"], S["max_dist"])
    return np.asarray(pg.spacing(D, fov), np.float64).reshape(-1)


def _vw(c, yaw, pitch, fov):
    return {"c": np.asarray(c, np.float64), "R": tp.cam_rot(float(yaw), float(pitch)), "hfov": float(fov),
            "w": ATLAS_W, "h": ATLAS_H, "pitch": float(pitch), "yaw": float(yaw)}


def _shares_of(grid, vs):
    return view_shares(grid, [v["c"] for v in vs], [v["R"] for v in vs], [v["hfov"] for v in vs])


# ------------------------------------------------------------------------------------------------ D / D-wide
def skeleton_plan(grid, pose, budget, wide, log=print):
    S = tp.normalize_settings({})
    t0 = time.perf_counter()
    p0, hfov = np.asarray(pose["position"], np.float64), float(pose["hfov"])
    n_skel, n_fill = budget // 2, budget - budget // 2
    Z, zst = vc.viewer_zone(grid, p0)
    P, _ = vc.zone_viewpoints(grid, Z, step_m=CAND_STEP_M, tiers_up=0)
    P = P[grid.clearance(P) >= tp.NODE_CLEAR_MIN]
    vps, tier = vc.zone_viewpoints(grid, Z, tiers_up=vc.EVAL_TIERS)
    tg = vc.Targets(grid, vps, tier)
    tg.need = np.maximum(tg.need * vc.NEED_FACTOR, vc.GSD_FLOOR_M)
    samp = np.sort(np.random.default_rng(1).choice(len(tg), min(SEL_TARGETS, len(tg)), replace=False))
    W = tg.weight
    photo = {"c": p0, "R": np.asarray(pose["c2w"])[:3, :3], "hfov": hfov, "w": ATLAS_W, "h": ATLAS_H,
             "pitch": float(pose["pitch"]), "yaw": float(pose["heading"])}
    log(f"  zone {zst['area_m2']:.0f} m2, {len(P)} candidate stations, {len(samp)} selection targets")

    # request 1: skeleton stations by farthest-point sampling (xy) from the photo spot, over stations with a valid yaw
    cv = [_vw(p, y, 0.0, hfov) for p in P for y in YAWS]
    ok72 = shares_ok(*_shares_of(grid, cv)).reshape(len(P), len(YAWS))
    good = np.flatnonzero(ok72.any(1))
    dmin = np.linalg.norm(P[good, :2] - p0[:2], axis=1)
    st = []
    for _ in range(n_skel):
        k = int(np.argmax(dmin))
        st.append(int(good[k]))
        dmin = np.minimum(dmin, np.linalg.norm(P[good, :2] - P[good[k], :2], axis=1))
    fov_s = SKEL_WIDE_FOV if wide else hfov
    skel, flags = [], 0
    for s in st:
        yv = YAWS[ok72[s]]
        if wide:
            cw = [_vw(P[s], y, 0.0, fov_s) for y in YAWS]
            okw = shares_ok(*_shares_of(grid, cw))
            if okw.any():
                yv = YAWS[okw]
            else:
                flags += 1                 # no yaw within the limits at 120: keep the 72-deg yaws, flagged
        cand = [_vw(P[s], y, 0.0, fov_s) for y in yv]
        sets = cover_sets(grid, tg, cand, samp)
        k = int(np.argmax([W[x].sum() for x in sets]))
        skel.append(dict(cand[k], station=s))
    sk_sh = _shares_of(grid, skel)

    # request 2: greedy fill-in by viewer coverage gain at need x 1, 0.5 b spacing to every station, same limits
    fv = [_vw(p, y, pt, hfov) for p in P for y in YAWS for pt in FILL_PITCHES]
    fst = np.repeat(np.arange(len(P)), len(YAWS) * len(FILL_PITCHES))
    keep = shares_ok(*_shares_of(grid, fv))
    bP = b_of(grid, S, P, hfov)
    Q = np.r_[[p0], P[st]]
    bQ = np.r_[b_of(grid, S, p0, hfov), b_of(grid, S, P[st], fov_s)]

    def spaced(Qs, bs):
        d = np.linalg.norm(P[:, None] - Qs[None], axis=2)
        return (d >= mp.NN_MIN * 0.5 * (bP[:, None] + bs[None])).all(1)
    keep &= spaced(Q, bQ)[fst]
    idx = np.flatnonzero(keep)
    sets = cover_sets(grid, tg, [fv[i] for i in idx], samp)
    covered = np.zeros(len(tg), bool)
    for x in cover_sets(grid, tg, [photo] + ([] if wide else skel), samp):
        covered[x] = True
    alive = np.ones(len(idx), bool)
    fill = []
    for _ in range(n_fill):
        gain = np.array([W[x[~covered[x]]].sum() if a else -1.0 for x, a in zip(sets, alive)])
        if not len(gain) or gain.max() <= 0:
            break
        k = int(np.argmax(gain))
        i = int(idx[k])
        fill.append(dict(fv[i], station=int(fst[i]), gain=float(gain[k] / W[samp].sum())))
        covered[sets[k]] = True
        ok = spaced(P[fst[i]][None], bP[fst[i]][None])
        alive &= ok[fst[idx]]
    fl_sh = _shares_of(grid, fill)
    log(f"  skeleton {len(skel)} at {fov_s:.0f} deg ({flags} without a yaw in the limits), fill {len(fill)}, "
        f"selection coverage {W[samp][covered[samp]].sum() / W[samp].sum():.3f}, {time.perf_counter() - t0:.1f} s")

    # the tree (the s18_show / Blender panel subset): N0 = photo, S1.. skeleton, F1.. fill
    def c2w(v):
        m = np.eye(4)
        m[:3, :3], m[:3, 3] = v["R"], v["c"]
        return np.round(m, 7).tolist()
    nodes = [{"id": "N0", "parent": None, "depth": 0, "level": 0, "tier": 0, "gen": 1, "position": p0.round(6).tolist(),
              "fov_h_deg": hfov, "height_above_ground": float(p0[2] - grid.walk_at(p0[None])[0])}]
    views = [{"id": "N0-F", "node": "N0", "dir": "F", "order": 1, "fov_h_deg": hfov, "w": ATLAS_W, "h": ATLAS_H,
              "c2w": np.round(np.asarray(pose["c2w"]), 7).tolist(), "yaw_deg": round(float(pose["heading"]), 3),
              "pitch_deg": round(float(pose["pitch"]), 3), "gen": 1, "gen_k": 1, "request": 0, "skipped": False,
              "color": [0.2, 0.2, 0.2], "role": "photo"}]
    gens = [{"gen": 1, "band": 0, "round": 0, "views": 1, "requests": [["N0-F"]]}]
    for g, (role, L, sh, col) in enumerate((("skeleton", skel, sk_sh, [0.15, 0.35, 0.9]),
                                             ("fill", fill, fl_sh, [0.95, 0.5, 0.1])), 2):
        ids = []
        for k, v in enumerate(L, 1):
            nid = f"{role[0].upper()}{k}"
            p = np.asarray(v["c"])
            nodes.append({"id": nid, "parent": "N0", "depth": 1, "level": 0, "tier": 0, "gen": g,
                          "position": p.round(6).tolist(), "fov_h_deg": v["hfov"],
                          "height_above_ground": round(float(p[2] - grid.walk_at(p[None])[0]), 3)})
            vid = f"{nid}-Y{int(round(v['yaw'])) % 360}P{int(round(v['pitch']))}"
            ids.append(vid)
            views.append({"id": vid, "node": nid, "dir": vid.split("-", 1)[1], "order": len(views) + 1,
                          "fov_h_deg": v["hfov"], "w": ATLAS_W, "h": ATLAS_H, "c2w": c2w(v),
                          "yaw_deg": v["yaw"], "pitch_deg": v["pitch"], "gen": g, "gen_k": k, "request": g - 1,
                          "skipped": False, "color": col, "role": role,
                          "context_only": bool(wide and role == "skeleton"),
                          "sky": round(float(sh[0][k - 1]), 4), "near": round(float(sh[1][k - 1]), 4),
                          "depth_median": round(float(sh[2][k - 1]), 3),
                          **({"gain": round(v["gain"], 4)} if "gain" in v else {})})
        gens.append({"gen": g, "band": g - 1, "round": 0, "views": len(ids), "requests": [ids]})
    S = dict(S, fov_deg=0.0, trunk_widen=False)
    return {"version": 3, "kind": "t_bed skeleton plan (T1d)", "settings": S, "nodes": nodes, "views": views,
            "generations": gens, "viewer": {"zone": {"trunk": p0.round(6).tolist(), "area_m2": zst["area_m2"]}},
            "oracle": "stations placed with the scan's free space (from one photo the far free space is unknown)",
            "skeleton_fov": fov_s, "skeleton_no_yaw_in_limits": flags,
            "fill_known": "photo" if wide else "photo + skeleton", "n_candidate_stations": int(len(P)),
            "plan_s": round(time.perf_counter() - t0, 1)}


def one_request(tree, pose):
    """E: the same views as ``tree`` (A), all targets in ONE request after the photo."""
    t = copy.deepcopy(tree)
    gv = gen_views(t)
    ph = [v for v in gv if is_photo(v, pose)]
    T = [v for v in gv if not is_photo(v, pose)]
    t["generations"] = ([{"gen": 1, "band": 0, "round": 0, "views": 1, "requests": [[ph[0]["id"]]]}] if ph else []) + \
        [{"gen": 2, "band": 1, "round": 0, "views": len(T), "requests": [[v["id"] for v in T]]}]
    for k, v in enumerate(T, 1):
        v.update(gen=2, gen_k=k, request=1)
        if "req" in v:
            v["req"] = 1
    if t.get("requests") is not None:                   # S20 Z12: the export requests, now one
        t["requests"] = [{"request": 1, "gens": [2], "views": [v["id"] for v in T]}]
    pn = {v["node"] for v in ph}
    for n in t["nodes"]:
        if n.get("gen") is not None:
            n["gen"] = 1 if n["id"] in pn else 2
    return t


# ------------------------------------------------------------------------------------------------ stats
FLOOR30_M = 0.030                      # T1c/T1d's GSD floor (S19 Y6, mexica); S20 Z6 made the floor per scene, default 0


def measure(grid, tree, floor):
    return vc.tree_measure(grid, tree, gsd_floor_m=floor)[0]


def photo_spot_views(gv, pose, r=1.0):
    """(views on the photo's station, the photo included; views standing within ``r`` m (xy) of the photo spot). The
    planner's photo-station views stand about 0.3 m from the exact photo position (on the station's node)."""
    p = np.asarray(pose["position"], np.float64)[:2]
    d = np.array([float(np.linalg.norm(np.asarray(v["c2w"])[:2, 3] - p)) for v in gv])
    node0 = gv[int(d.argmin())]["node"]
    return sum(v["node"] == node0 for v in gv), int((d < r).sum())


def variant_stats(grid, tree, pose, V):
    """T1d stats, the same for all six: views, stations, requests, FOV and pitch mix, coverage at need x 1 (the
    worktree's GSD floor, as T1c), vppd >= 15 share at floor 0, max sky and near share of the targets. Context-only
    frames are left out of the measure (they are not fused); D-wide also reports coverage with them."""
    gv = gen_views(tree)
    T = [v for v in gv if not is_photo(v, pose)]
    reqs = requests_of(tree, pose)
    fused = dict(tree, views=[dict(v, order=None) if v.get("context_only") else v for v in tree["views"]])
    m = measure(grid, fused, FLOOR30_M)
    m0 = measure(grid, fused, 0.0)
    sky, near, med = view_shares(grid, [np.asarray(v["c2w"])[:3, 3] for v in T],
                                 [np.asarray(v["c2w"])[:3, :3] for v in T], [float(v["fov_h_deg"]) for v in T])
    st = {"variant": V, "views": len(gv), "targets": len(T), "photo_in_plan": len(gv) > len(T),
          "stations": len({v["node"] for v in gv}),
          "photo_spot_views": photo_spot_views(gv, pose)[0], "views_within_1m_of_photo": photo_spot_views(gv, pose)[1],
          "requests": len(reqs), "views_per_request": [len(t) for _, t in reqs],
          "fov_mix": dict(sorted(Counter(int(round(float(v["fov_h_deg"]))) for v in gv).items())),
          "pitch_mix": dict(sorted(Counter(int(round(float(v.get("pitch_deg", 0.0)))) for v in gv).items())),
          "coverage_x1": m["coverage"], "views_for_0.5": m["views_for_0.5"], "pair_share": m["pair_share"],
          "gsd_floor_m": FLOOR30_M, "coverage_x1_floor0": m0["coverage"],
          "vppd15_floor0": m0["vppd15_share_of_covered"], "vppd15_floor30": m["vppd15_share_of_covered"],
          "max_sky": round(float(sky.max()), 3), "max_near": round(float(near.max()), 3),
          "views_over_limits": int((~shares_ok(sky, near, med)).sum()),
          "context_only": [v["id"] for v in gv if v.get("context_only")]}
    if st["context_only"]:
        st["coverage_x1_with_context"] = measure(grid, tree, FLOOR30_M)["coverage"]
    return st


def cmd_plan(a):
    import s18_run
    grid = tp.load_grid(str(GRID))
    pose, _ = photo_pose()
    rows = []
    for V in [v for v in ORDER if v in a.variants]:
        out = OUT / V
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        if V in VARIANTS:
            S = dict(VARIANTS[V])
            S.update({k: _val(v) for k, v in (x.split("=", 1) for x in a.set)})
            S.setdefault("max_views", a.budget + (0 if S.get("trunk_widen") else 1))
            if V in LEVEL:
                level_only()
            tree = tp.plan(grid, S, pose)
            tree["t_bed_variant"] = {"variant": V, "settings": S, "level_patch": V in LEVEL}
        elif V == "E":
            tree = one_request(json.loads((OUT / "A" / "tree.json").read_text(encoding="utf-8")), pose)
            tree["t_bed_variant"] = {"variant": "E", "from": "A", "note": "A's views in one request"}
        else:
            print(f"{V}: skeleton plan", flush=True)
            tree = skeleton_plan(grid, pose, a.budget, V == "D-wide")
            tree["t_bed_variant"] = {"variant": V, "budget": a.budget, "skeleton_fov": tree["skeleton_fov"],
                                     "context_only_skeleton": V == "D-wide"}
        tree["photo_pose"] = _pose_json(pose)
        norm_tree_angles(tree)
        _dump(out / "tree.json", tree)
        st = {}
        if V in VARIANTS:
            rep = tr.check_requirements(tree, grid, ref=None)
            _dump(out / "req.json", rep)
            st = s18_run.stats(tree, rep)
        st.update(variant_stats(grid, tree, pose, V), settings=tree.get("t_bed_variant"),
                  total_s=round(time.perf_counter() - t0, 1))
        _dump(out / "summary.json", st)
        rows.append(st)
        print(json.dumps({k: st.get(k) for k in ("variant", "views", "targets", "stations", "photo_spot_views", "requests",
                                                  "views_per_request", "fov_mix", "pitch_mix", "coverage_x1",
                                                  "vppd15_floor0", "max_sky", "max_near", "context_only", "total_s")},
                         default=float), flush=True)
    print("| variant | views (targets) | stations | requests (views each) | FOV | pitch mix | cov x1 | "
          "vppd15 floor 0 | max sky | max near |")
    for s in sorted(rows, key=lambda s: ALL.index(s["variant"])):
        cov = f"{s['coverage_x1']}" + (f" ({s['coverage_x1_with_context']} with context)"
                                       if "coverage_x1_with_context" in s else "")
        print(f"| {s['variant']} | {s['views']} ({s['targets']}) | {s['stations']} | {s['requests']} "
              f"({','.join(map(str, s['views_per_request']))}) | {s['fov_mix']} | {s['pitch_mix']} | {cov} | "
              f"{s['vppd15_floor0']} | {s['max_sky']} | {s['max_near']} |")


def atlas_cam(c2w, fov_h):
    fx = ATLAS_W / 2 / math.tan(math.radians(fov_h) / 2)
    c2w = np.asarray(c2w, np.float64)
    return {"extrinsics": {"coordinateSystem": "rub", "position": [round(float(x), 6) for x in c2w[:3, 3]],
                           "quaternion": [round(float(x), 8) for x in matrix_to_xyzw(c2w[:3, :3])]},
            "intrinsics": {"fx": round(fx, 4), "fy": round(fx, 4), "cx": ATLAS_W / 2, "cy": ATLAS_H / 2,
                           "width": ATLAS_W, "height": ATLAS_H}}


ONE_POS_M = 1.0       # a request whose cameras (sources and targets) all stand within this of each other adds no base


def check_export(doc):
    """T1f: the problems of a T2 export (empty = valid): a target yaw outside [0, 360) or pitch outside [-90, 90], and a
    request whose cameras, its sources (the photo, earlier frames) and targets, all stand at one position (largest
    pairwise distance < ONE_POS_M). -> list of strings"""
    bad = []
    photo = np.asarray(doc["photo"]["camera"]["extrinsics"]["position"], np.float64)
    for V, d in doc["variants"].items():
        pos = {}
        for r in d["requests"]:
            P = []
            for s in r["sources"]:
                if s["frame"] == "photo":
                    P.append(photo)
                elif s["frame"] in pos:
                    P.append(pos[s["frame"]])
                else:
                    bad.append(f"{V} request {r['request']}: source {s['frame']} is not an earlier target")
            for t in r["targets"]:
                y, p = float(t["yaw_deg"]), float(t["pitch_deg"])
                if not (0.0 <= y < 360.0):
                    bad.append(f"{V} request {r['request']} {t['frame']}: yaw {y} not in [0, 360)")
                if not (-90.0 <= p <= 90.0):
                    bad.append(f"{V} request {r['request']} {t['frame']}: pitch {p} not in [-90, 90]")
                P.append(np.asarray(t["camera"]["extrinsics"]["position"], np.float64))
            P = np.array(P).reshape(-1, 3)
            spread = float(np.linalg.norm(P[:, None] - P[None], axis=2).max()) if len(P) else 0.0
            if spread < ONE_POS_M:
                bad.append(f"{V} request {r['request']}: all {len(P)} cameras within {spread:.2f} m of each other")
            for t in r["targets"]:
                pos[t["frame"]] = np.asarray(t["camera"]["extrinsics"]["position"], np.float64)
    return bad


def cmd_export(a):
    """Per variant the exact requests T2 would send: sources = the photo (unless trunk_widen dropped it after the
    first request) plus every frame of the earlier requests (Y4: known against the earlier rounds); targets = the
    request's views at 1280 x 720. Context-only frames are generated and sent as sources but not fused. Nothing is
    sent."""
    pose, fr = photo_pose()
    doc = {"note": "T1c/T1d export for T2; no World Labs call was made. Frames: grid = raw PLY frame, z up, rub c2w.",
           "credits_per_view": CREDITS_PER_VIEW, "target_size": [ATLAS_W, ATLAS_H],
           "photo": {"image": "work/t_bed/photo/photo.png", "camera": fr["camera"], "hfov": pose["hfov"]},
           "variants": {}}
    rows = []
    for V in a.variants:
        tree = json.loads((OUT / V / "tree.json").read_text(encoding="utf-8"))
        widen = bool(tree["settings"].get("trunk_widen"))
        reqs, done, out = requests_of(tree, pose), [], []
        for n, (rq, T) in enumerate(reqs, 1):
            src = ([] if (widen and n > 1) else [{"frame": "photo", "image": "work/t_bed/photo/photo.png"}])
            src += [{"frame": d, "from_request": k} for k, d in done]
            out.append({"request": n, "plan_request": rq, "sources": src, "n_sources": len(src),
                        "targets": [{"frame": v["id"], "order": v["order"], "fov_h_deg": float(v["fov_h_deg"]),
                                     **dict(zip(("yaw_deg", "pitch_deg"),
                                                norm_angles(v.get("yaw_deg", 0.0), v.get("pitch_deg", 0.0)))),
                                     "context_only": bool(v.get("context_only")),
                                     "camera": atlas_cam(v["c2w"], v["fov_h_deg"])} for v in T],
                        "n_targets": len(T), "credits": CREDITS_PER_VIEW * len(T),
                        "needs_earlier_frames": any("from_request" in s for s in src)})
            done += [(n, v["id"]) for v in T]
        if any(len(r["sources"]) + r["n_targets"] > 128 for r in out):
            raise SystemExit(f"{V}: a request exceeds the Atlas limit of 128 context + targets")
        views = sum(r["n_targets"] for r in out)
        seq = any(r["needs_earlier_frames"] for r in out)
        ctx = [t["frame"] for r in out for t in r["targets"] if t["context_only"]]
        doc["variants"][V] = {"fov_deg": tree["settings"].get("fov_deg"), "trunk_widen": widen,
                              "requests": out, "n_requests": len(out), "views": views,
                              "credits": CREDITS_PER_VIEW * views, "sequential": seq, "context_only_frames": ctx}
        rows.append((V, len(out), views, CREDITS_PER_VIEW * views, "yes" if seq else "no",
                     max(r["n_sources"] for r in out), len(ctx)))
    bad = check_export(doc)
    if bad:
        raise SystemExit("export check failed:\n  " + "\n  ".join(bad[:20]))
    nt = sum(len(r["targets"]) for d in doc["variants"].values() for r in d["requests"])
    print(f"export check: {nt} targets, yaw in [0, 360), pitch in [-90, 90], every request's cameras >= {ONE_POS_M} m apart")
    p = OUT / "t2_requests.json"
    p.write_text(json.dumps(doc, indent=1, default=float), encoding="utf-8")
    print("| variant | requests | views | credits | sequential | max sources | context-only |")
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")
    print(f"total credits {sum(r[3] for r in rows)}; wrote {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("plan", "export", "remake"))
    ap.add_argument("--show-python", default="python", help="remake: the system Python with matplotlib")
    ap.add_argument("variants", nargs="*", default=ALL)
    ap.add_argument("--budget", type=int, default=24, help="generated target views per variant")
    ap.add_argument("--set", nargs="*", default=[], help="extra settings key=value (JSON values), planner variants")
    a = ap.parse_args()
    a.variants = a.variants or list(ALL)
    if bad := [v for v in a.variants if v not in ALL]:
        raise SystemExit(f"unknown variants {bad}; known {ALL}")
    if a.cmd in ("plan", "remake"):
        cmd_plan(a)
    if a.cmd in ("export", "remake"):
        cmd_export(a)
    if a.cmd == "remake":                     # the top views need matplotlib: the system Python
        import os
        import subprocess
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        for V in a.variants:
            r = subprocess.run([a.show_python, "-X", "utf8", str(ROOT / "scripts" / "proto" / "s18_show.py"),
                                str(OUT / V), str(GRID)], env=env, capture_output=True, text=True)
            print(f"{V} show: " + ((r.stdout.strip().splitlines() or [""])[-1] if r.returncode == 0
                                   else f"FAILED {r.returncode}: {r.stderr.strip()[-300:]}"), flush=True)


if __name__ == "__main__":
    main()
