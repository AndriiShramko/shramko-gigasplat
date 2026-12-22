"""S17: the maintainer's requirements R1-R12 (docs/wip/growth-tree-s16.md, "Decisions S17", table R) checked by
code on a tree.json (contract v3) and its grid. ``check_requirements(tree, grid)`` re-casts every generated view on
the grid (48 x 27 rays to ``max_dist``) and returns one row per R with pass / fail and the measured numbers, plus
``measures`` (views, stations per layer, views per station, nearest-neighbour stats, pitch mix, coverage curve).

Definitions that the table leaves open (ours, stated here and in the rows' ``how``):
- lattice-visible cells (R5, R6): reachable cells (``Grid.reach``) seen within ``max_dist`` at incidence below
  ``max_incidence`` from a valid 2 m probe of ``Grid.lat`` (the S16h diag's denominator);
- covered: hit by a generated view's ray within ``max_dist`` at incidence <= ``max_incidence``;
- b(D) (R3, R7): ``photogrammetry.spacing`` (S17b D4: the Pix4D baseline clamped to 0.2-0.6 D) at the station's FOV
  with D = ``station_depth`` (as the planner);
- known (R4): the share of a view's rays that hit something whose cell an earlier view (by order) hit; rays with no
  surface within ``max_dist`` are left out; a view with < 5 % hits is sky and passes; the photo view (order 1) is the
  source;
- tops (R8): the cell of each column's top voxel (``Grid.ground``) standing ``TOP_MIN_M``..``TOP_MAX_M`` above the
  walkable ground; seen from above = covered by a ray pointing >= 10 deg down; aerial = a station >= 2 x
  ``cam_height`` over its ground with a view pitched <= -40 deg;
- neighbours in order (R9): the share of a view's hit cells that the view just before it in order also hit."""
import math
import time
from collections import Counter

import numpy as np

from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_cover as vc

TOP_MIN_M, TOP_MAX_M = 1.0, 30.0
SKY_HITS = 0.05
WEB_FRAMES = 65          # the maintainer's web world (web-import work/web/cameras.json)
SPEARMAN_R2 = 0.95
KNOWN_LO, KNOWN_HI = 0.30, 0.85       # S19 Y3 (P3): every view's known share in this window (second looks above it)
KNOWN_MED = (0.40, 0.70)              # S19 Y3: the median known share
# S18d X2 (amended by the lead, 2026-12-21): CV_MAX stays 0.35 on X1 from first principles (a Poisson-disk sample
# gives about 0.1-0.2, uniform random points about 0.52: 0.35 means "more even than random"). His 65 is not a
# reference; X1 of his 65 (0.355) and of the rejected S16w tree (0.006) are reported in the brief only.
CV_MAX = 0.35
NN_CAP_B = 2.0           # S18d X1: NN / b counts up to 2 (a gap is R5's job)
NN_MIN_B = 0.5
VIEWS_PER_STATION_MAX = 3
LAYER_KEYS = ("tiers_up", "tiers_down", "tier_density_up", "tier_density_down")
STATION_KEYS = ("node_views_min", "node_views_max")


SKY_MAX = 0.25                        # S20 Z4 (P14): a view's sky share at most this
NEAR_M, NEAR_MAX, DEPTH_MIN_M = 0.5, 0.30, 1.0   # S20 Z5: near share (hits within NEAR_M) and median hit depth
SHARE_TMAX = 300.0                    # the viewer planner's full casts (viewer_plan.VIEW_TMAX): "leaves the grid"


def ray_shares(hit, t, dz):
    """S20 Z4 / Z5 of casts (views x rays): hit mask, hit distance, ray direction z. -> (sky share = rays with no hit
    at or above the horizon, near share = rays hitting within NEAR_M, median hit depth; inf without hits)."""
    hit, t, dz = np.atleast_2d(hit).astype(bool), np.atleast_2d(t), np.atleast_2d(dz)
    nr = max(1, hit.shape[1])
    sky = (~hit & (dz >= -1e-9)).sum(1) / nr
    near = (hit & (t < NEAR_M)).sum(1) / nr
    med = np.array([float(np.median(tt[h])) if h.any() else np.inf for tt, h in zip(t, hit)])
    return sky, near, med


def shares_ok(sky, near, med):
    """S20 Z4 / Z5: sky <= SKY_MAX, near <= NEAR_MAX and median depth >= DEPTH_MIN_M."""
    return ((np.asarray(sky) <= SKY_MAX + 1e-12) & (np.asarray(near) <= NEAR_MAX + 1e-12)
            & (np.asarray(med) >= DEPTH_MIN_M - 1e-12))


def view_shares(grid, O, R, FOV, w=None, h=None):
    """``ray_shares`` of views (origins O, rotations R, horizontal FOV) on the planner's full ray grid to SHARE_TMAX."""
    w, h = w or tp.RAYS_W, h or tp.RAYS_H
    if not len(O):
        return np.zeros(0), np.zeros(0), np.zeros(0)
    d = np.concatenate([tp._base_rays(float(f), w, h) @ np.asarray(r, np.float64).T for r, f in zip(R, FOV)])
    o = np.repeat(np.asarray(O, np.float64).reshape(-1, 3), w * h, 0)
    hit, t = grid.march(o, d, tmax=SHARE_TMAX, maxit=tp.MARCH_MAXIT)
    n = len(O)
    h = (hit >= 0).reshape(n, -1)
    t = np.asarray(t, np.float64).reshape(n, -1)
    sky, near, med = ray_shares(h, t, d[:, 2].reshape(n, -1))
    kocc = getattr(grid, "known_occ", None)
    if kocc is not None:
        # N1j W17: a path scene's grid carries ``known_occ``; unknown space is stored blocked (the W10 tube wall), and
        # is not a wall: near share and median depth count seen-occupied hits only. Sky keeps every hit (unknown is
        # not open sky, W10).
        seen = h & np.asarray(kocc, bool)[np.where(hit >= 0, hit, 0)].reshape(n, -1)
        _, near, med = ray_shares(seen, t, d[:, 2].reshape(n, -1))
    return sky, near, med


def _row(r, ok, value, how):
    return {"R": r, "pass": None if ok is None else bool(ok), "value": value, "how": how}


def lattice_visible(grid, S):
    """Reachable cells seen from a valid lattice probe within max_dist (bool over the coverage cells)."""
    P = tp._Planner(grid, S)
    L = grid.lat
    lv = P.validate(L["pos"].astype(np.float64))[0]
    m = lv[L["pp"]] & (L["pt"].astype(np.float32) <= S["max_dist"]) & grid.reach[L["pc"]]
    vis = np.zeros(len(grid.surf), bool)
    vis[L["pc"][m].astype(np.int64)] = True
    return vis & grid.reach


def top_cells(grid):
    """Cells holding a column's top voxel TOP_MIN_M..TOP_MAX_M over the walkable ground (sorted unique)."""
    gz, wz = grid.ground, grid.walk
    h = gz - wz
    ok = np.isfinite(h) & (h >= TOP_MIN_M) & (h <= TOP_MAX_M)
    I, J = np.nonzero(ok)
    K = np.floor((gz[I, J] - grid.origin[2]) / grid.vox + 1e-6).astype(np.int64) - 1
    m = (K >= 0) & (K < grid.shape[2])
    f = (I[m] * grid.shape[1] + J[m]) * grid.shape[2] + K[m]
    c = np.unique(grid.cell_of(f))
    return c[grid.surf[c]]


def pitch_of(c2w):
    f = -np.asarray(c2w, np.float64)[:3, 2]
    return math.degrees(math.asin(float(np.clip(f[2], -1, 1))))


def pitch_mix(pitches):
    p = np.asarray(pitches, np.float64)
    return {"up >+10": int((p > 10).sum()), "level": int((np.abs(p) <= 10).sum()),
            "oblique -10..-60": int(((p < -10) & (p >= -60)).sum()), "nadir <-60": int((p < -60).sum())}


def nn_stats(P):
    P = np.asarray(P, np.float64)
    if len(P) < 2:
        return {"n": len(P)}
    out = {"n": len(P)}
    for name, Q in (("3d", P), ("xy", P[:, :2])):
        d = np.linalg.norm(Q[:, None] - Q[None], axis=2)
        np.fill_diagonal(d, np.inf)
        nn = d.min(1)
        out[name] = {"min": round(float(nn.min()), 2), "median": round(float(np.median(nn)), 2),
                     "max": round(float(nn.max()), 2)}
    return out


VIEWER_R5, VIEWER_R9 = 0.60, 0.35      # S18 V3 (calibration M5: his 0.703 / 0.447 minus 0.10)


def trunk_phase_gens(tree):
    """S18c W3: T, the generations of the trunk phase (band 0: the photo, then the trunk steps); None for a tree
    without generations."""
    gs = [int(g["gen"]) for g in (tree.get("generations") or []) if int(g.get("band", -1)) == 0]
    return max(gs) if gs else None


def phase_of(g, T):
    """S18c W3: generations 1..T count as one phase (1); generation T + 1 is phase 2, and so on."""
    g = np.asarray(g, np.float64)
    return g if T is None else np.where(g <= T, 1.0, g - T + 1.0)


def station_b(tree, grid, S):
    """Stations (nodes with >= 1 generated view) -> (node indices, positions, b(D) as R3 / R7 use it, D, layer).
    b: ``pg.spacing`` at the station's FOV with D = ``station_depth`` over the original walk map (S18c W2); the
    layer is the node's tier (0 ground, > 0 up, < 0 down)."""
    nodes = tree["nodes"]
    used = Counter(v["node"] for v in tree["views"] if v.get("order"))
    stations = [k for k, n in enumerate(nodes) if used.get(n["id"], 0) > 0]
    SP = np.array([nodes[k]["position"] for k in stations], np.float64).reshape(-1, 3)
    fov = np.array([float(nodes[k].get("fov_h_deg") or 90.0) for k in stations])
    hag = SP[:, 2] - grid.walk_at(SP)
    D = pg.station_depth(grid, SP, hag, S["cam_height"], S["max_dist"])
    layer = np.array([int(nodes[k].get("tier", 0)) for k in stations], np.int64)
    return stations, SP, pg.spacing(D, fov), D, layer


def evenness_cv(SP, b, layer, cap=NN_CAP_B):
    """S18d X1: CV of min(NN / b, ``cap``) per layer (NN within the layer), the mean over layers weighted by station
    count. A layer with one station has no NN within it and is left out. A gap is R5's job, so an isolated station
    counts as ``cap`` b at most; a heap (some stations at ~0.5 b, others spread) still raises the CV.
    -> (cv, {layer: {"n", "cv", "median"}})."""
    SP, b, layer = np.asarray(SP, np.float64).reshape(-1, 3), np.asarray(b, np.float64), np.asarray(layer)
    per, num, den = {}, 0.0, 0
    for t in sorted(set(layer.tolist())):
        m = layer == t
        n = int(m.sum())
        if n < 2:
            per[int(t)] = {"n": n, "cv": None, "median": None}
            continue
        P = SP[m]
        d = np.linalg.norm(P[:, None] - P[None], axis=2)
        np.fill_diagonal(d, np.inf)
        x = np.minimum(d.min(1) / np.maximum(b[m], 1e-6), cap)
        cv = float(x.std() / x.mean()) if x.mean() > 0 else 0.0
        per[int(t)] = {"n": n, "cv": round(cv, 3), "median": round(float(np.median(x)), 3)}
        num, den = num + n * cv, den + n
    return (num / den if den else 0.0), per


def r7_cv_ok(cv):
    """R7's evenness clause: X1 <= CV_MAX (S18d X2); None: the clause is report-only."""
    return CV_MAX is None or cv <= CV_MAX


def tree_evenness(tree, grid, settings=None):
    """X1 of a tree.json on its grid (the same stations and b as R7), without the rest of the check."""
    S = tp.normalize_settings(dict(tree.get("settings") or {}, **(settings or {})))
    _, SP, b, D, layer = station_b(tree, grid, S)
    cv, per = evenness_cv(SP, b, layer)
    dd = np.linalg.norm(SP[:, None] - SP[None], axis=2)
    np.fill_diagonal(dd, np.inf)
    ratio = dd.min(1) / np.maximum(b, 1e-6)
    return {"x1_cv": round(cv, 3), "per_layer": per, "stations": len(SP),
            "old_cv_nn_over_b": round(float(ratio.std() / ratio.mean()), 3), "min_nn_over_b": round(float(ratio.min()), 3),
            "max_nn_over_b": round(float(ratio.max()), 3), "b_median_m": round(float(np.median(b)), 2)}


def check_requirements(tree, grid, settings=None, panel_src=None, field=None, viewer=True, ref=None,
                       viewer_report=None) -> dict:
    """R1-R12 on ``tree`` (tree.json dict) over ``grid``. ``panel_src``: text of the panel source(s) for R11 (None:
    the panel part is not checked). S18 V3: R5, R8 and R9 on the viewer measure (``viewer_cover.tree_measure``; the
    S17 cell numbers stay in the report-only row "R5old"); ``viewer`` False skips it (R5 / R8 / R9 then report None).
    ``ref`` (R6): {"views_for_0.5": n, "views_for_R5": m} = the reference to beat (mexica: his 46 and 65); without it R6
    passes when R5's bar is reached at all. Returns {"rows", "ok", "failed", "measures", "check_s"}."""
    t0 = time.perf_counter()
    S = tp.normalize_settings(dict(tree.get("settings") or {}, **(settings or {})))
    md, mi = S["max_dist"], S["max_incidence"]
    nodes = tree["nodes"]
    nid = {n["id"]: k for k, n in enumerate(nodes)}
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    C2W = [np.asarray(v["c2w"], np.float64) for v in gen]
    O = np.array([c[:3, 3] for c in C2W])
    R = [c[:3, :3] for c in C2W]
    FOV = [float(v["fov_h_deg"]) for v in gen]
    order = np.array([v["order"] for v in gen], np.int64)
    cell, valid, cosv, dirs = pg.cast_views(grid, O, R, FOV, md, mi)
    nv, nr = cell.shape
    rows, M = [], {}

    # ---------------------------------------------------------------- R1 placement
    pos = np.array([n["position"] for n in nodes], np.float64)
    st_gen = Counter(v["node"] for v in gen)
    stations = [k for k, n in enumerate(nodes) if st_gen.get(n["id"], 0) > 0]
    SP = pos[stations]
    occ_st = int(grid.occupied(SP).sum())
    occ_cam = int(grid.occupied(O).sum()) if nv else 0
    clr = grid.clearance(SP, cap=S["clearance_m"] + 0.25)
    low_clr = int((clr < S["clearance_m"] - 1e-6).sum())
    from gigasplat.plan.tree_order import geo_field, order_ground
    gw = order_ground(grid, tree)      # S18b: a viewer tree stands on its trunk's M1 zone where that zone is defined
    wz = gw.walk_at(np.r_[SP, O])
    under = int((~(np.r_[SP, O][:, 2] > wz)).sum())
    rows.append(_row("R1", occ_st + occ_cam + low_clr + under == 0,
                     {"inside_occupied": occ_st + occ_cam, "stations_clearance_lt": low_clr,
                      "min_clearance_m": round(float(clr.min()), 3) if len(clr) else None,
                      "not_above_walkable": under},
                     f"stations and camera origins not occupied and above the walkable ground; station clearance >= "
                     f"{S['clearance_m']:g} m"))

    # ---------------------------------------------------------------- R2 order
    from gigasplat.plan.tree_order import check_order, los_free, spearman
    if field is None:
        trunk = next(n for n in nodes if n.get("parent") is None)
        field = geo_field(gw, np.array(trunk["position"], np.float64), S)
    rep = check_order(tree, grid, field=field, settings=S)
    vgen = np.array([float(v["gen"]) if v.get("gen") is not None else float(v.get("ring") or 0) for v in gen])
    vgeo = np.array([float(v["geo_dist"]) if v.get("geo_dist") is not None else np.nan for v in gen])
    fin = np.isfinite(vgeo)
    T = trunk_phase_gens(tree)                     # S18c W3: R2 and R3 on the collapsed numbering
    vgen = phase_of(vgen, T)
    rho = round(spearman(vgen[fin], vgeo[fin]), 4) if fin.any() else 0.0
    rows.append(_row("R2", rep["ok"] and rho >= SPEARMAN_R2,
                     {"a_split": rep["a"]["nodes_split"], "b_late": rep["b"]["views_after_a_higher_ring_started"],
                      "c_ring_gap": rep["c"]["ring_gap_gt_1"], "d_not_farther": rep["d"]["children_not_farther"],
                      "spearman_gen": rho, "spearman_order": rep["e"]["spearman"]},
                     f"check_order (a)-(d) ok and Spearman(generation, geodesic distance) >= {SPEARMAN_R2} (S17c E4)"))

    # ---------------------------------------------------------------- b(D) per station
    _, _, b, Dst, layer_st = station_b(tree, grid, S)   # S17b D4: the station spacing r(D) the planner uses
    dd = np.linalg.norm(SP[:, None] - SP[None], axis=2)
    np.fill_diagonal(dd, np.inf)
    bij = 0.5 * (b[:, None] + b[None])
    ring = np.array([int(nodes[k]["ring"]) if nodes[k].get("ring") is not None else -1 for k in stations])

    def visible_pairs(mask):
        I, J = np.nonzero(np.triu(mask, 1))
        if not len(I):
            return I, J
        vis = los_free(grid, SP[I], SP[J])
        return I[vis], J[vis]

    # ---------------------------------------------------------------- R3 close numbers only behind a wall
    vg = {}
    for v in gen:
        if v.get("gen") is not None:
            vg[v["node"]] = min(vg.get(v["node"], v["gen"]), v["gen"])
    sgen = np.array([int(nodes[k]["gen"]) if nodes[k].get("gen") is not None
                     else vg.get(nodes[k]["id"], ring[j]) for j, k in enumerate(stations)])
    I, J = visible_pairs(dd < bij)
    sph = phase_of(sgen, T)
    far3 = np.abs(sph[I] - sph[J]) > 1 if len(I) else np.zeros(0, bool)
    rows.append(_row("R3", not far3.any(),
                     {"visible_pairs_closer_than_r": int(len(I)), "gen_gap_gt_1": int(far3.sum()),
                      "trunk_phase_gens": T,
                      "band_gap_gt_1": int((np.abs(ring[I] - ring[J]) > 1).sum()) if len(I) else 0,
                      "examples": [[nodes[stations[i]]["id"], nodes[stations[j]]["id"], int(sgen[i]), int(sgen[j]),
                                    round(float(dd[i, j]), 2)] for i, j in zip(I[far3][:8], J[far3][:8])]},
                     "mutually visible stations closer than r = b(D) differ by <= 1 generation (S17c E4; ring when a "
                     "tree has no generations)"))

    # ---------------------------------------------------------------- R4 Atlas: half known at its turn
    # S19 Y3 / Y4: known at its turn = against the views of earlier generations (a round is one request and sees
    # none of its own views); a tree without generations counts each view as its own generation (his set)
    seen = np.zeros(len(grid.surf), bool)
    kfrac, sky, bad4, second, pend, low = [], 0, [], 0, [], []
    hop_on = bool((tree.get("settings") or {}).get("one_hop", False))   # S20 Z11 (older trees: no hop)
    gk = [v["gen"] if v.get("gen") is not None else ("order", v["order"]) for v in gen]
    for k in range(nv):
        if k and gk[k] != gk[k - 1]:
            for c in pend:
                seen[c] = True
            pend = []
        c = cell[k]
        h = c >= 0
        if k == 0:
            kfrac.append(1.0)
        elif h.mean() < SKY_HITS:                  # mostly sky: no depth to share (P14), never in the window
            sky += 1
            kfrac.append(0.0)
            bad4.append(gen[k]["id"])
        else:
            kfrac.append(float(seen[c[h]].mean()))
            hi = kfrac[-1] > KNOWN_HI + 1e-9
            second += int(hi and bool(gen[k].get("second_look")))
            if kfrac[-1] < KNOWN_LO - 1e-9 and hop_on:
                low.append(k)                      # S20 Z11: judged below, against its own generation
            elif kfrac[-1] < KNOWN_LO - 1e-9 or (hi and not gen[k].get("second_look")):
                bad4.append(gen[k]["id"])
        pend.append(c[h])
    hops = []
    for k in low:                                  # S20 Z11: one hop = overlap >= KNOWN_LO with a window view of the
        a_ = [a for a in range(nv) if a != k and gk[a] == gk[k]     # same generation (request), never a chain
              and KNOWN_LO - 1e-9 <= kfrac[a] <= KNOWN_HI + 1e-9]
        ck = cell[k][cell[k] >= 0]
        ov = max([float(np.isin(ck, cell[a][cell[a] >= 0]).mean()) for a in a_], default=0.0)
        if ov >= KNOWN_LO - 1e-9:
            hops.append([gen[k]["id"], round(kfrac[k], 3), round(ov, 3)])
        else:
            bad4.append(gen[k]["id"])
    kf = np.array(kfrac)
    med4 = float(np.median(kf[1:])) if nv > 1 else 0.5
    rows.append(_row("R4", not bad4 and KNOWN_MED[0] <= med4 <= KNOWN_MED[1],
                     {"views_out_of_window": len(bad4), "views_below_lo": int((kf[1:] < KNOWN_LO - 1e-9).sum()),
                      "views_above_hi": int((kf[1:] > KNOWN_HI + 1e-9).sum()), "second_looks_above_hi": second,
                      "min_known": round(float(kf[1:].min()), 3) if nv > 1 else None,
                      "max_known": round(float(kf[1:].max()), 3) if nv > 1 else None,
                      "median_known": round(med4, 3), "one_hop_views": len(hops), "one_hop": hops[:40],
                      "p10_known": round(float(np.percentile(kf[1:], 10)), 3) if nv > 1 else None,
                      "p90_known": round(float(np.percentile(kf[1:], 90)), 3) if nv > 1 else None, "sky_views": sky,
                      "examples": bad4[:6]},
                     f"every view known in [{KNOWN_LO}, {KNOWN_HI}] against the earlier generations (above only as a "
                     f"flagged second look), median in [{KNOWN_MED[0]}, {KNOWN_MED[1]}] (S19 Y3; the photo is the "
                     "source and is left out)"))

    # ---------------------------------------------------------------- R5 / R6 coverage
    LV = lattice_visible(grid, S)
    n_lv = int(LV.sum())
    # cumulative coverage of the lattice-visible cells, by order
    cov2 = np.zeros(len(grid.surf), bool)
    cum, n_cov = [], 0
    for k in range(nv):
        c = np.unique(cell[k][valid[k] & (cell[k] >= 0)])
        new = c[LV[c] & ~cov2[c]]
        cov2[new] = True
        n_cov += len(new)
        cum.append(n_cov / max(1, n_lv))
    cum = np.array(cum)
    cov_lv = float(cum[-1]) if nv else 0.0
    vfor = {x: (int(np.argmax(cum >= x)) + 1 if nv and (cum >= x).any() else None) for x in (0.5, 0.8)}
    capped = S["max_views"] > 0
    vr = None
    if viewer and nv:
        vr = dict(viewer_report) if viewer_report is not None else vc.tree_measure(grid, tree)[0]
        k = np.flatnonzero(np.asarray(vr["curve"]) >= VIEWER_R5)
        vr["views_for_R5"] = int(k[0]) + 1 if len(k) else None
    rows.append(_row("R5", None if vr is None else vr["coverage"] >= VIEWER_R5,
                     None if vr is None else {"coverage": vr["coverage"], "targets": vr["targets"],
                                              "targets_all": vr["targets_all"], "zone_m2": vr["zone_m2"],
                                              "capped": capped},
                     f"viewer coverage >= {VIEWER_R5} (need x {vc.NEED_FACTOR:g}, S19 Y6; frames 1,280 px, zone from the trunk, tiers 3)"))
    v5, vR = (None, None) if vr is None else (vr["views_for_0.5"], vr["views_for_R5"])
    ok6 = None if vr is None else (vR is not None if not ref else
                                    (v5 is not None and v5 <= ref["views_for_0.5"] and vR is not None
                                     and vR <= ref["views_for_R5"]))
    rows.append(_row("R6", ok6, {"views": nv, "views_for_0.5": v5, "views_for_0.6": None if vr is None else
                                 vr["views_for_0.6"], "views_for_R5": vR, "ref": ref, "web_world": WEB_FRAMES},
                     "viewer coverage 0.5 / R5 within the reference's views (mexica: his 46 / 65); without a "
                     "reference: R5 reached at all"))
    rows.append(_row("R5old", None, {"coverage_lattice_visible": round(cov_lv, 4), "lattice_visible": n_lv,
                                     "views_for_0.5": vfor[0.5], "views_for_0.8": vfor[0.8]},
                     "S17 reference only: coverage of the 20 m lattice-visible cells (old R5 / R6); old R8 / R9 in "
                     "the measures"))

    # ---------------------------------------------------------------- R7 evenly, no heaps
    nn = dd.min(1) if len(SP) > 1 else np.array([np.inf])
    ratio = nn / np.maximum(b, 1e-6)
    cvr = float(ratio.std() / ratio.mean()) if len(SP) > 1 else 0.0
    x1, x1_layers = evenness_cv(SP, b, layer_st)           # S18d X1
    I7, J7 = np.nonzero(np.triu(dd < NN_MIN_B * bij, 1))    # S19 Y2: in 3D, any layers, seen or not
    trunk_id = next(n["id"] for n in nodes if n.get("parent") is None)
    per_st = [st_gen[nodes[k]["id"]] for k in stations if nodes[k]["id"] != trunk_id]
    vmax = max(per_st) if per_st else 0
    vlim = min(VIEWS_PER_STATION_MAX, int(S["node_views_max"]))
    rows.append(_row("R7", len(I7) == 0 and r7_cv_ok(x1) and vmax <= vlim,
                     {"pairs_closer_than_half_b_3d": int(len(I7)), "views_per_station_limit": vlim,
                      "min_nn_over_b": round(float(ratio.min()), 3) if len(SP) > 1 else None,
                      "x1_cv": round(x1, 3), "x1_per_layer": x1_layers, "cv_max": CV_MAX,
                      "cv_nn_over_b_all": round(cvr, 3), "max_views_per_station": vmax,
                      "b_median_m": round(float(np.median(b)), 2) if len(b) else None},
                     f"no station pair closer than {NN_MIN_B} b(D) in 3D (S19 Y2); X1 = CV of min(NN / b, {NN_CAP_B:g}) per "
                     f"layer (NN within the layer, weighted by stations) <= {CV_MAX} (S18d: more even than random); <= "
                     f"min({VIEWS_PER_STATION_MAX}, node_views_max) views per station (trunk excepted)"))

    # ---------------------------------------------------------------- R8 tops from above
    tops = top_cells(grid)
    down = valid & (cell >= 0) & (dirs[..., 2] < -math.sin(math.radians(10)))
    above = np.zeros(len(grid.surf), bool)
    above[cell[down]] = True
    share8 = float(above[tops].mean()) if len(tops) else 1.0
    hag = {k: float(pos[k, 2] - grid.walk_at(pos[k][None])[0]) for k in stations}
    aerial_views = sum(1 for k, v in enumerate(gen)
                       if hag.get(nid[v["node"]], 0.0) >= 2 * S["cam_height"] - 1e-6 and pitch_of(C2W[k]) <= -40)
    old8 = {"tops_seen_from_above": round(share8, 4), "top_cells": int(len(tops)), "aerial_views": aerial_views}
    rows.append(_row("R8", None, None if vr is None else
                     {"tops_share": vr["tops_share"], "up_facing_share": vr["up_facing_share"],
                      "views_down_le_-20": vr["views_down_le_-20"]},
                     "report only (S18 V3): share of up-facing viewer targets covered by a camera above them "
                     "(the camera-to-target ray descends >= 20 deg)"))

    # ---------------------------------------------------------------- R9 pairs and overlap in order
    oc, ok_, ou, oq = pg.observations(cell, valid, cosv, dirs, order)
    m = LV[oc]
    pc_, Rv = pg.pair_R(oc[m], ok_[m], ou[m], oq[m])
    covered_lv = cov2 & LV
    good = float((Rv >= pg.R_STAR).sum() / max(1, int(covered_lv.sum())))
    ov = []
    prev = None
    for k in range(nv):
        c = np.unique(cell[k][cell[k] >= 0])
        if prev is not None and len(c):
            ov.append(len(np.intersect1d(c, prev, assume_unique=True)) / len(c))
        prev = c
    ov = np.array(ov) if ov else np.zeros(0)
    ov_ok = float((ov >= 0.3).mean()) if len(ov) else 1.0
    old9 = {"covered_with_R_ge_2": round(good, 4), "median_R": round(float(np.median(Rv)), 3) if len(Rv) else 0.0,
            "consecutive_overlap_ge_0.3": round(ov_ok, 4),
            "consecutive_overlap_median": round(float(np.median(ov)), 3) if len(ov) else None}
    rows.append(_row("R9", None if vr is None else vr["pair_share"] >= VIEWER_R9, None if vr is None else
                     {"pair_share": vr["pair_share"], "pair_share_of_covered": vr["pair_share_of_covered"],
                      "consecutive_overlap_ge_0.3": round(ov_ok, 4)},
                     f"share of viewer targets with a good pair (11.25-45 deg) >= {VIEWER_R9} (S18 V3)"))

    # ---------------------------------------------------------------- R10 trunk narrow
    tgen = [v for v in gen if v["node"] == trunk_id]
    narrow = sum(1 for v in tgen if float(v["fov_h_deg"]) < S["trunk_fill_fov"] - 0.5)
    rows.append(_row("R10", narrow <= S["trunk_narrow"],
                     {"trunk_narrow_views": narrow, "trunk_views": len(tgen), "trunk_narrow_setting": S["trunk_narrow"]},
                     "trunk views narrower than trunk_fill_fov <= trunk_narrow"))

    # ---------------------------------------------------------------- R11 / R12 settings
    raw = tree.get("settings") or {}
    have11 = [k for k in LAYER_KEYS if k in raw]
    panel = None if panel_src is None else [k for k in LAYER_KEYS if k in panel_src]
    rows.append(_row("R11", len(have11) == len(LAYER_KEYS) and (panel is None or len(panel) == len(LAYER_KEYS)),
                     {"settings": have11, "panel_reads": panel if panel is not None else "not checked"},
                     "up / down layer count and density are settings (and the panel reads them)"))
    have12 = [k for k in STATION_KEYS if k in raw]
    rows.append(_row("R12", len(have12) == len(STATION_KEYS), {"settings": have12},
                     "per-station min / max views are settings"))

    # ---------------------------------------------------------------- R13 / R14 sky and walls (S20 Z4 / Z5)
    sky, near, med = view_shares(grid, O, R, FOV)
    ids = [v["id"] for v in gen]
    rest = order > 1                   # the photo (order 1, or trunk_widen's view in its place) is reported only
    s13 = rest & (sky > SKY_MAX + 1e-12)
    rows.append(_row("R13", not s13.any(),
                     {"views_over": int(s13.sum()), "sky_max": round(float(sky[rest].max()), 4) if rest.any() else None,
                      "sky_median": round(float(np.median(sky[rest])), 4) if rest.any() else None,
                      "photo_sky": round(float(sky[0]), 4) if nv else None,
                      "examples": [[ids[i], round(float(sky[i]), 3)] for i in np.flatnonzero(s13)[:5]]},
                     f"every view's sky share (rays with no hit to {SHARE_TMAX:g} m at or above the horizon, "
                     f"{tp.RAYS_W} x {tp.RAYS_H}) <= {SKY_MAX} (P14); the photo reported"))
    s14 = rest & ((near > NEAR_MAX + 1e-12) | (med < DEPTH_MIN_M - 1e-12))
    rows.append(_row("R14", not s14.any(),
                     {"views_over": int(s14.sum()),
                      "near_max": round(float(near[rest].max()), 4) if rest.any() else None,
                      "depth_median_min_m": round(float(med[rest].min()), 3) if rest.any() else None,
                      "photo_near": round(float(near[0]), 4) if nv else None,
                      "examples": [[ids[i], round(float(near[i]), 3), round(float(med[i]), 2)]
                                   for i in np.flatnonzero(s14)[:5]]},
                     f"every view's near share (hits within {NEAR_M} m) <= {NEAR_MAX} and median hit depth >= "
                     f"{DEPTH_MIN_M} m; the photo reported"
                     + ("; seen-occupied hits only (W17: path scene)" if getattr(grid, "known_occ", None) is not None
                        else "")))

    # ---------------------------------------------------------------- measures
    tiers = Counter(int(nodes[k].get("tier", 0)) for k in stations)
    hist = Counter(per_st)
    M = {"views": nv, "stations": len(stations), "stations_per_layer": dict(sorted(tiers.items())),
         "layer_height_median_m": {t: round(float(np.median([hag[k] for k in stations
                                                              if int(nodes[k].get("tier", 0)) == t])), 2)
                                   for t in sorted(tiers)},
         "views_per_station": dict(sorted(hist.items())), "trunk_views": len(tgen), "nn": nn_stats(SP),
         "pitch_mix": pitch_mix([pitch_of(c) for c in C2W]), "coverage_lattice_visible": round(cov_lv, 4),
         "views_for_0.5": vfor[0.5], "views_for_0.8": vfor[0.8],
         "D_median_m": round(float(np.median(Dst)), 2) if len(Dst) else None, "old_R8": old8, "old_R9": old9,
         "fov_mix": dict(sorted(Counter(round(f) for f in FOV).items())),
         "viewer": None if vr is None else {k: v for k, v in vr.items() if k != "curve"},
         "viewer_curve": None if vr is None else vr["curve"]}    # S19c: coverage after k views (Y8 sweep: at 65 / 120)
    gens = tree.get("generations") or []
    rs = [len(r) for g in gens for r in g["requests"]]
    if tree.get("requests") is not None:                # S20 Z12: the requests formed at export
        rs = [len(q["views"]) for q in tree["requests"]]
    M.update(generations=len(gens), requests=len(rs),
             request_size={"min": min(rs), "median": float(np.median(rs)), "max": max(rs),
                           "singletons": sum(1 for x in rs if x == 1)} if rs else None)
    failed = [r["R"] for r in rows if r["pass"] is False]
    return {"rows": rows, "ok": not failed, "failed": failed, "measures": M, "check_s": round(time.perf_counter() - t0, 2)}


def table(rep):
    """Markdown table of the rows."""
    out = ["| R | pass | measured |", "|---|---|---|"]
    for r in rep["rows"]:
        v = r["value"]
        txt = ", ".join(f"{k} {v[k]}" for k in v if k != "examples") if isinstance(v, dict) else str(v)
        out.append(f"| {r['R']} | {'PASS' if r['pass'] else 'FAIL' if r['pass'] is False else '-'} | {txt} |")
    return "\n".join(out)


def camera_set_stats(P, F, up):
    """Spacing and pitch mix of a plain camera set (positions P, forward unit vectors F, ``up`` unit vector):
    stations = positions merged within 0.5 m."""
    P, F, up = np.asarray(P, np.float64), np.asarray(F, np.float64), np.asarray(up, np.float64)
    st, lab = [], np.zeros(len(P), np.int64)
    for i, p in enumerate(P):
        for j, s in enumerate(st):
            if np.linalg.norm(p - s) < 0.5:
                lab[i] = j
                break
        else:
            lab[i] = len(st)
            st.append(p)
    S_ = np.array(st)
    h = S_ @ up
    flat = S_ - np.outer(h, up)
    e1 = np.cross(up, [1.0, 0, 0] if abs(up[0]) < 0.9 else [0, 1.0, 0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up, e1)
    XY = np.c_[flat @ e1, flat @ e2]
    pitch = np.degrees(np.arcsin(np.clip(F @ up, -1, 1)))
    d = np.linalg.norm(XY[:, None] - XY[None], axis=2)
    np.fill_diagonal(d, np.inf)
    return {"frames": len(P), "stations": len(S_), "views_per_station": dict(sorted(Counter(Counter(lab).values()).items())),
            "nn": nn_stats(np.c_[XY, h]), "extent_m": np.round(XY.max(0) - XY.min(0), 1).tolist(),
            "height_m": {"min": round(float(h.min()), 2), "median": round(float(np.median(h)), 2),
                         "max": round(float(h.max()), 2)}, "pitch_mix": pitch_mix(pitch),
            "pitch_deg": {"min": round(float(pitch.min()), 1), "median": round(float(np.median(pitch)), 1),
                          "max": round(float(pitch.max()), 1)},
            "path_step_m": round(float(np.median(np.linalg.norm(np.diff(P, axis=0), axis=1))), 2)}
