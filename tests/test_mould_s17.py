"""S17a (docs/wip/growth-tree-s16.md, "Decisions S17"): the mould planner, synthetic scenes only. Each test carries
its own contrast (the same plan with the rule switched off must fail the assert); the brief's Status names the
negative control against the S16 code."""
import math

import numpy as np
import pytest
from test_tree_plan_s16 import box_points, hall_points, make_grid

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan.tree_order import check_order, los_free

BLOCK = (11.0, 14.0, 6.0, 10.0, 0.0, 4.0)
PHOTO = {"position": [3.0, 8.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}
MS = {"min_new_cells": 10, "max_dist": 20.0, "objective": "reach"}   # S18: these pin the S17 reach objective


@pytest.fixture(scope="module")
def hall():
    return make_grid(np.concatenate([hall_points(L=24.0, W=16.0, H=8.0), box_points(*BLOCK)]))


@pytest.fixture(scope="module")
def mould(hall):
    return tp.plan(hall, MS, PHOTO)


def _block_top_cells(g):
    x0, x1, y0, y1, _, z1 = BLOCK
    X, Y = np.meshgrid(np.arange(x0 + 0.2, x1 - 0.1, 0.3), np.arange(y0 + 0.2, y1 - 0.1, 0.3))
    P = np.c_[X.ravel(), Y.ravel(), np.full(X.size, z1 - 0.05)]
    q = g.ijk(P)
    return np.unique(g.cell_of(g.flat(q)))


def _seen_from_above(g, t, cells):
    gen = [v for v in t["views"] if v["order"]]
    C2W = [np.array(v["c2w"]) for v in gen]
    cell, valid, _, dirs = pg.cast_views(g, [c[:3, 3] for c in C2W], [c[:3, :3] for c in C2W],
                                         [v["fov_h_deg"] for v in gen], t["settings"]["max_dist"])
    down = valid & (cell >= 0) & (dirs[..., 2] < -0.17)
    return float(np.isin(cells, cell[down]).mean())


def test_mould_is_the_default_and_wave_greedy_stay_callable(hall, mould):
    assert mould["settings"]["growth"] == "mould" and mould["wave"]["method"] == "mould"
    w = tp.plan(hall, dict(MS, growth="wave", ring_m=4.0, node_gap=4.0), PHOTO)
    assert w["settings"]["growth"] == "wave" and w["n_generated"] > 0
    assert tp.plan(hall, dict(MS, max_nodes=2), PHOTO, method="greedy")["settings"]["growth"] == "greedy"


def test_upper_layer_stations_see_the_top_of_the_tall_block(hall, mould):
    cells = _block_top_cells(hall)
    tiers = {n["id"]: n["tier"] for n in mould["nodes"]}
    assert any(tiers[v["node"]] >= 1 and v["pitch_deg"] <= -40 for v in mould["views"] if v["order"])
    share = _seen_from_above(hall, mould, cells)
    assert share >= 0.8, share
    flat = tp.plan(hall, dict(MS, tiers_up=0), PHOTO)           # contrast: no up layers
    assert _seen_from_above(hall, flat, cells) < share


def _close_visible_pairs(g, t, S):
    nodes = [n for n in t["nodes"] if n["generated"]]
    P = np.array([n["position"] for n in nodes])
    hag = P[:, 2] - g.walk_at(P)
    b = pg.spacing(pg.station_depth(g, P, hag, S["cam_height"], S["max_dist"]), [n["fov_h_deg"] for n in nodes])  # D4
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.25 * (b[:, None] + b[None]), 1))
    return int(los_free(g, P[I], P[J]).sum()) if len(I) else 0


def test_no_two_visible_stations_closer_than_half_b(hall, mould, monkeypatch):
    assert _close_visible_pairs(hall, mould, mould["settings"]) == 0
    dense = dict(MS, prune=False)               # S17b D4: the clamped r spaces the candidates themselves; candidates
    monkeypatch.setattr(mp, "POISSON_R", 0.3)   # sampled at 0.3 r make the rule do the work
    t = tp.plan(hall, dense, PHOTO)
    assert _close_visible_pairs(hall, t, t["settings"]) == 0
    monkeypatch.setattr(mp, "NN_MIN", 0.0)     # contrast: the S2 0.5 r rule off (the band-gap rule stays, check (c))
    monkeypatch.setattr(mp, "F1_GAP", 10 ** 9)   # and S17d F1 off (it refuses the same close pairs from older generations)
    loose = tp.plan(hall, dense, PHOTO)
    assert _close_visible_pairs(hall, loose, loose["settings"]) > 0


def test_same_spot_same_surface_gains_nothing(hall):
    S = tp.normalize_settings(dict(MS, growth="mould"))
    P = mp.MouldPlanner(hall, S)
    o = np.array([5.0, 8.0, 1.6])
    R = tp.cam_rot(0.0, 0.0)
    A = P.cast_rays([o, o + [0.0, 0.05, 0.0]], [R, R], [90.0, 90.0], tp.RAYS_W, tp.RAYS_H)
    g0 = float(P.gains(A, [0])[0])
    assert g0 > S["min_new_cells"]
    P.observe(A, 0)
    assert float(P.gains(A, [0])[0]) == 0.0                    # the same view again
    assert float(P.gains(A, [1])[0]) < 0.05 * g0               # 5 cm aside, same surface: no parallax, no new cell
    o2 = np.array([5.0, 4.0, 1.6])                             # 4 m aside, looking at the same wall at ~25 deg
    R2 = tp.cam_rot(math.degrees(math.atan2(4.0, 19.0)), 0.0)
    B = P.cast_rays([o2], [R2], [90.0], tp.RAYS_W, tp.RAYS_H)
    assert float(P.gains(B, [0])[0]) > 0.2 * g0                # a real parallax partner does gain


def test_every_view_half_known_at_its_turn(hall, mould, monkeypatch):
    rep = tr.check_requirements(mould, hall)
    r4 = next(r for r in rep["rows"] if r["R"] == "R4")
    # S19: R4's pass is the viewer planner's window [0.30, 0.85]; the reach mould keeps its S17 gate (>= GATE)
    assert r4["value"]["min_known"] >= mp.GATE - 1e-9, r4
    # S19: the S17 contrast (GATE 0 gives views under half known) no longer separates on R4's per-generation known
    # (min 0.255 with GATE 0); dropped, see the brief's Status (S19 step 1)


def test_check_order_passes(hall, mould):
    rep = check_order(mould, hall, settings=mould["settings"])
    assert rep["ok"], rep["problems"]
    assert mould["order_check"]["ok"]
    gen = sorted((v for v in mould["views"] if v["order"]), key=lambda v: v["order"])
    rings = [v["ring"] for v in gen]
    assert rings == sorted(rings) and len(set(rings)) >= 3
    per = {}
    for v in gen:
        per[v["node"]] = per.get(v["node"], 0) + 1
    trunk = next(n["id"] for n in mould["nodes"] if n["parent"] is None)
    assert max(c for n, c in per.items() if n != trunk) <= 3


# ---------------------------------------------------------------- S17b D1-D5 (each fails on the S17a code, bd94a99)
CPHOTO = {"position": [1.5, 1.5, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}


@pytest.fixture(scope="module")
def corridor():
    return make_grid(hall_points(L=30.0, W=3.0, H=3.0))


def test_d1_a_later_round_uses_what_the_first_round_made_known(hall, monkeypatch):
    monkeypatch.setattr(mp, "GATE", 0.5)          # the S17a gate, under which one round per band starved
    t = tp.plan(hall, dict(MS, prune=False), PHOTO)
    assert t["order_check"]["ok"], t["order_check"]["problems"]
    gen = sorted((v for v in t["views"] if v["order"]), key=lambda v: v["order"])
    C2W = [np.array(v["c2w"]) for v in gen]
    cell, _, _, _ = pg.cast_views(hall, [c[:3, 3] for c in C2W], [c[:3, :3] for c in C2W],
                                  [v["fov_h_deg"] for v in gen], t["settings"]["max_dist"])
    ring = np.array([v["ring"] for v in gen])
    rnd = np.array([v["round"] or 0 for v in gen])

    def share(k, mask):
        h = cell[k] >= 0
        return float(np.isin(cell[k][h], cell[mask][cell[mask] >= 0]).mean())

    late = [k for k in range(len(gen)) if rnd[k] >= 2]
    assert late
    used = [k for k in late if share(k, ring < ring[k]) < 0.5 <= share(k, (ring < ring[k]) |
                                                                      ((ring == ring[k]) & (rnd < rnd[k])))]
    assert used, "no later-round view needed what an earlier round of its band made known"


def test_d2_gate_passes_0_3_known_and_rejects_0_2(hall):
    S = tp.normalize_settings(dict(MS, growth="mould"))
    P = mp.MouldPlanner(hall, S)
    A = P.cast_rays([np.array([5.0, 8.0, 1.6])], [tp.cam_rot(0.0, 0.0)], [90.0], tp.RAYS_W, tp.RAYS_H)
    gain = float(P.gains(A, [0])[0])
    assert gain >= S["min_new_cells"]
    c = A["c"][0][A["c"][0] >= 0]
    cells, cnt = np.unique(c, return_counts=True)
    cum = np.cumsum(cnt) / len(c)
    got = {}
    for target, n in ((0.3, int(np.searchsorted(cum, 0.3)) + 1), (0.2, int(np.searchsorted(cum, 0.2, side="right")))):
        P.known_prev[:] = False
        P.known_prev[cells[:n]] = True
        kf = float(P.known_frac(A, [0])[0][0])
        got[target] = (kf, bool(mp.admit(kf, gain, S["min_new_cells"])))
    assert 0.3 <= got[0.3][0] < 0.35 and got[0.3][1], got
    assert 0.15 < got[0.2][0] <= 0.2 and not got[0.2][1], got
    assert math.isclose(float(mp.score(gain, 0.3)), 0.6 * gain) and math.isclose(float(mp.score(gain, 0.7)), gain)


@pytest.mark.parametrize("narrow", [1, 3])
def test_d3_trunk_grows_in_a_corridor_with_at_most_trunk_narrow_narrow_views(corridor, narrow):
    t = tp.plan(corridor, dict(MS, trunk_narrow=narrow, prune=False), CPHOTO)
    assert t["order_check"]["ok"], t["order_check"]["problems"]
    ring0 = [v for v in t["views"] if v["order"] and v["ring"] == 0]
    assert len(ring0) >= 3, [v["id"] for v in ring0]                # the photo alone does not open a corridor
    fill = t["settings"]["trunk_fill_fov"]
    assert sum(1 for v in ring0 if v["node"] == "N0" and v["fov_h_deg"] < fill - 0.5) <= narrow
    steps = {v["node"] for v in ring0} - {"N0"}
    assert steps and all(v["fov_h_deg"] >= fill - 0.5 for v in ring0 if v["node"] in steps)
    D = t["wave"]["trunk"]["photo_depth_m"]
    p0 = np.array(next(n for n in t["nodes"] if n["id"] == "N0")["position"])
    for n in t["nodes"]:
        if n["id"] in steps:
            d = np.array(n["position"]) - p0
            assert np.hypot(d[0], d[1]) <= D / 3 + 0.05                 # Atlas: about a third of the depth
            assert abs(math.degrees(math.atan2(d[1], d[0]))) <= 30.0  # inside the photo frustum (heading 0, 60 deg)


def test_d4_station_spacing_stays_clamped(mould):
    D = np.array([1.0, 5.0, 10.0])
    assert np.allclose(pg.spacing(D, 120.0), 0.6 * D)               # unclamped ~1.39 D
    assert np.allclose(pg.spacing(D, 10.0), 0.2 * D)                # unclamped ~0.07 D
    assert np.allclose(pg.spacing(D, 70.0), pg.baseline(D, 70.0))   # 0.56 D: inside the clamp
    lo, hi = mould["wave"]["candidates"]["r_over_D"]
    assert 0.2 - 1e-9 <= lo and hi <= 0.6 + 1e-9


def test_d5_pruned_views_are_marked(hall, mould):
    pr = [v for v in mould["views"] if v["skip_reason"] == "pruned"]
    assert pr and all(v["order"] is None and v["skipped"] and v["image"] is None for v in pr)
    assert mould["wave"]["prune"]["views_pruned"] == len(pr)
    orders = sorted(v["order"] for v in mould["views"] if v["order"])
    assert orders == list(range(1, len(orders) + 1))
    off = tp.plan(hall, dict(MS, prune=False), PHOTO)
    assert not any(v["skip_reason"] == "pruned" for v in off["views"])
    assert len([v for v in off["views"] if v["order"]]) > len(orders)


# ---------------------------------------------------------------- S17c E1-E5 (each fails on the S17b code, ae86639)
def _first_u(A, k):
    m = A["v"][k] & (A["c"][k] >= 0)
    cu, f = np.unique(A["c"][k][m], return_index=True)
    return cu, A["u"][k][m][f]


def test_e1_a_cell_with_R_1_still_pays(hall):
    S = tp.normalize_settings(dict(MS, growth="mould"))
    P = mp.MouldPlanner(hall, S)
    R = tp.cam_rot(180.0, 0.0)                                  # three views of the wall x = 0 from x = 10
    A = P.cast_rays([np.array([10.0, y, 1.6]) for y in (4.0, 12.0, 8.0)], [R] * 3, [90.0] * 3, tp.RAYS_W, tp.RAYS_H)
    P.observe(A, 0)
    P.observe(A, 1)
    ca, ua = _first_u(A, 0)
    cb, ub = _first_u(A, 1)
    both, ia, ib = np.intersect1d(ca, cb, return_indices=True)
    w = pg.smith_w(np.arccos(np.clip((ua[ia] * ub[ib]).sum(1), -1, 1)))
    one_pair = both[w >= mp.GOOD_PAIR]                          # a good first partner: R about 0.5-1, under 2
    assert len(one_pair) > 50
    C = {k: A[k][2:3].copy() for k in A}
    C["c"] = np.where(np.isin(C["c"], one_pair), C["c"], -1)
    full = float(((C["v"] & (C["c"] >= 0)) * C["q"] * C["a"]).sum())
    assert full > S["min_new_cells"]
    assert float(P.gains(C, [0])[0]) >= 0.8 * full               # the third view still pays on those cells


def _cone_view(k, nd, th_deg, cells):
    th, a = math.radians(th_deg), math.radians(120.0 * k)
    u = np.array([math.sin(th) * math.cos(a), math.sin(th) * math.sin(a), math.cos(th)])
    return {"hu": cells, "hcnt": np.full(len(cells), 5), "cu": cells, "nhit": 5 * len(cells), "photo": k == 0,
            "node": nd, "cu_u": np.tile(u, (len(cells), 1)).astype(np.float32),
            "cu_q": np.ones(len(cells), np.float32)}


def test_e2_a_view_whose_removal_drops_a_cell_under_R2_is_kept(hall):
    S = tp.normalize_settings(dict(MS, growth="mould", prune_min_cells=10))
    cells = np.arange(100, 200)
    kept = {}
    for th in (17.4, 2.0):                    # pairwise 30 deg (R 2.67, one pair 0.89) / 3.5 deg (no good pair)
        P = mp.MouldPlanner(hall, S)
        P.nodes = [{"id": f"N{k}", "views": []} for k in range(3)]
        gen = [_cone_view(k, P.nodes[k], th, cells) for k in range(3)]
        kept[th] = P.prune_mould(gen).tolist()
    assert kept[17.4] == [True, True, True], kept
    assert kept[2.0] == [True, False, False], kept               # contrast: no pair to lose, H10 prunes as before


def test_e3_no_two_stations_closer_than_r_in_3d_across_layers(hall, mould):
    S = mould["settings"]
    nodes = [n for n in mould["nodes"] if n["generated"] and n["ring"] > 0]
    P = np.array([n["position"] for n in nodes])
    hag = P[:, 2] - hall.walk_at(P)
    r = pg.spacing(pg.station_depth(hall, P, hag, S["cam_height"], S["max_dist"]), [n["fov_h_deg"] for n in nodes])
    tier = np.array([n["tier"] for n in nodes])
    assert len(set(tier.tolist())) >= 2
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < np.minimum(r[:, None], r[None]) - 1e-6, 1))
    assert not len(I), [(nodes[i]["id"], nodes[j]["id"], int(tier[i]), int(tier[j]), round(float(d[i, j]), 2))
                        for i, j in zip(I[:6], J[:6])]
    pl = mp.MouldPlanner(hall, tp.normalize_settings(dict(MS, growth="mould"))).run(PHOTO)   # the candidate stations
    C = pl.C
    rc = mp.POISSON_R * C["b"]                                    # tier densities 1 (defaults)
    dc = np.linalg.norm(C["pos"][:, None] - C["pos"][None], axis=2)
    I, J = np.nonzero(np.triu(dc < np.minimum(rc[:, None], rc[None]) - 1e-6, 1))
    assert not len(I), [(int(C["tier"][i]), int(C["tier"][j]), round(float(dc[i, j]), 2)) for i, j in zip(I[:6], J[:6])]
    near = np.triu(dc < 2 * np.minimum(rc[:, None], rc[None]), 1) & (C["tier"][:, None] != C["tier"][None])
    assert near.any()                                             # layers do meet within 2 r


def test_e5_the_budget_is_hit_exactly(hall, mould):
    gen = sorted((v for v in mould["views"] if v["order"]), key=lambda v: v["order"])
    unit = [(v["ring"], v["round"] or 0) for v in gen] + [None]
    starts = [j for j in range(1, len(gen)) if unit[j] != unit[j - 1]]
    big = [j for j in starts if j + 3 < len(gen) and unit[j + 3] == unit[j]]     # a generation of >= 4 views
    assert big
    mv = big[0] + 2
    t = tp.plan(hall, dict(MS, max_views=mv), PHOTO)
    assert t["order_check"]["ok"], t["order_check"]["problems"]
    assert t["n_generated"] == mv, (t["n_generated"], mv, t["wave"]["budget_cut"])


def test_e4_requests_hold_at_most_12_views_that_see_each_other(mould):
    chain = [np.arange(10 * i, 10 * i + 30) for i in range(25)]      # 25 views, neighbours share 2/3: one component
    lone = [np.arange(1000 + 50 * i, 1000 + 50 * i + 20) for i in range(5)]
    hus = chain[:10] + lone[:2] + chain[10:] + lone[2:]
    reqs = mp.group_requests(hus)
    assert sorted(i for r in reqs for i in r) == list(range(30))
    assert sorted(len(r) for r in reqs) == [1, 1, 1, 1, 1, 8, 8, 9]   # 25 split into 3 runs in order, the 5 alone
    assert reqs[0] == list(range(9)) and reqs[1] == [9, 12, 13, 14, 15, 16, 17, 18]
    gens = mould["generations"]
    gen = [v for v in mould["views"] if v["order"]]
    assert [g["gen"] for g in gens] == list(range(1, len(gens) + 1)) and len(gens) >= 3
    ids = {v["id"]: v for v in gen}
    seen = []
    for g in gens:
        assert sum(len(r) for r in g["requests"]) == g["views"]
        for q, r in enumerate(g["requests"], 1):
            assert 1 <= len(r) <= mp.REQ_MAX
            assert all(ids[i]["gen"] == g["gen"] and ids[i]["request"] == q for i in r)
            assert all((ids[i]["ring"], ids[i]["round"] or 0) == (g["band"], g["round"]) for i in r)
            seen += r
    assert sorted(seen) == sorted(ids)
    orders = [v["gen"] for v in sorted(gen, key=lambda v: v["order"])]
    assert orders == sorted(orders)                                  # generations grow with the order
    byn = {n["id"]: n for n in mould["nodes"]}
    assert all(byn[v["node"]]["gen"] <= v["gen"] for v in gen)


def test_e4_r3_on_generations_fails_on_a_hand_built_bad_plan(hall, mould):
    import copy
    t = copy.deepcopy(mould)
    st = [n for n in t["nodes"] if n["generated"] and n["ring"] and n["ring"] > 0 and n["clearance"] >= 0.6]
    a, b = st[0], st[1]
    b["position"] = (np.array(a["position"]) + [0.3, 0.0, 0.0]).tolist()   # 0.3 m apart, the same band
    b["ring"] = a["ring"]
    for g_b, bad in ((a["gen"] + 3, True), (a["gen"] + 1, False)):
        b["gen"] = g_b
        for v in t["views"]:
            if v["node"] == b["id"] and v.get("gen") is not None:
                v["gen"] = g_b
        r3 = next(r for r in tr.check_requirements(t, hall)["rows"] if r["R"] == "R3")
        pair = any({x[0], x[1]} == {a["id"], b["id"]} for x in r3["value"].get("examples", []))
        assert pair == bad, (g_b, r3)
        if bad:
            assert r3["pass"] is False


# ---------------------------------------------------------------- S17d F1-F3
def test_f1_a_station_within_r_of_a_visible_station_two_generations_older_is_refused(hall, mould):
    P = mp.MouldPlanner(hall, tp.normalize_settings(dict(MS, growth="mould")))
    P.band_w = b = 2.0
    a = np.array([5.0, 4.0, 1.6])
    P.nodes = [{"id": "N0", "pos": a, "b": b, "ring": 3, "g0": 3, "views": []}]
    q = a + [0.75 * b, 0.0, 0.0]                    # between 0.5 r and r, the same band: only F1 can refuse it
    assert los_free(hall, a[None], q[None])[0]
    assert not P.spacing_at(q, b, 3, 5)             # generation 3 <= 5 - 2, they see each other: refused
    assert P.spacing_at(q, b, 3, 4)                 # one generation apart: allowed
    assert P.spacing_at(a + [1.2 * b, 0.0, 0.0], b, 3, 9)    # beyond r: allowed
    r3 = next(r for r in tr.check_requirements(mould, hall)["rows"] if r["R"] == "R3")
    assert r3["pass"], r3                           # the hall plan keeps R3 on generations


def test_f2_the_trunk_views_get_generations_1_2_3(mould):
    gen = sorted((v for v in mould["views"] if v["order"]), key=lambda v: v["order"])
    trunk = [v for v in gen if v["ring"] == 0]
    assert len(trunk) >= 2, len(trunk)
    assert [v["gen"] for v in trunk] == list(range(1, len(trunk) + 1))
    assert gen[len(trunk)]["gen"] == len(trunk) + 1           # band 1 round 1 follows the last trunk step


def _prune_losses(pl):
    """Cells that had coverage / R >= 2 over all generated views and lost it over the kept ones. The order before
    pruning is rebuilt from ``pruned_from`` (the kept views fill the other slots in their order)."""
    allv = [e for nd in pl.nodes + pl.pruned_nodes for e in nd["views"]]
    pr = {e["pruned_from"]: e for e in allv if e["reason"] == "pruned"}
    kv = sorted((e for e in allv if e["reason"] is None), key=lambda e: e["order"])
    free = [o for o in range(1, len(allv) + 1) if o not in pr]
    seq = sorted([(o, e) for o, e in pr.items()] + list(zip(free, kv)), key=lambda x: x[0])
    allv = [e for _, e in seq]
    book = mp.PairBook([e["cu"] for e in allv], [e["cu_u"] for e in allv], [e["cu_q"] for e in allv])
    kept = np.array([e["reason"] is None for e in allv])
    Rk = book.r_of(np.arange(len(book.s0)), kept, -1)
    g, _ = book.seg_views(np.arange(len(book.s0)), kept) if hasattr(book, "seg_views") else (None, None)
    if g is None:                                   # the old PairBook: count the kept views per cell by hand
        g = np.concatenate([book.segs_of[j] for j in np.flatnonzero(kept)])
    cov_lost = int((np.bincount(g, minlength=len(book.s0)) == 0).sum())
    return int((~kept).sum()), int(((book.R >= mp.R_STAR - 1e-9) & (Rk < mp.R_STAR - 1e-9)).sum()), cov_lost


def test_f3_pruning_never_lowers_a_cells_R2_or_coverage(hall):
    pl = mp.MouldPlanner(hall, tp.normalize_settings(dict(MS, growth="mould"))).run(PHOTO)
    pruned, r2_lost, cov_lost = _prune_losses(pl)
    assert pruned > 0 and r2_lost == 0 and cov_lost == 0, (pruned, r2_lost, cov_lost, pl.prune_info)
    ag = mp.MouldPlanner(hall, tp.normalize_settings(dict(MS, growth="mould", prune="aggressive",
                                                          prune_min_cells=200))).run(PHOTO)
    a_pruned, a_r2, a_cov = _prune_losses(ag)                 # contrast: the aggressive setting may lose them
    assert a_pruned > pruned and a_r2 > 0, (a_pruned, a_r2, a_cov, ag.prune_info)
