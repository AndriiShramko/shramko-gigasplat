"""S20 (docs/wip/s20-decisions.md, Z1, Z2, Z4, Z5, Z6): the viewer planner on the bridge deck of test_order_zone_s18
(one up layer, no pruning, no budget). Z6 the GSD floor is a per-scene setting, default 0; Z2 no generated view at the
photo's station and the first request >= 0.5 b from it; Z1 at most 2 stations in a 0.5 b XY disk, the second on
another tier; Z4 / Z5 no view into the sky or a wall (R13 / R14). The negative controls against 28d3755 are in the
Status of s20-decisions.md."""
import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import heaps
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan import viewer_plan as vp

EYE = DECK_Z + 1.6
PHOTO = {"position": [4.0, 10.0, EYE], "heading": 0.0, "pitch": 0.0, "hfov": 81.0}
BASE = {"growth": "mould", "objective": "viewer", "tiers_up": 1, "prune": False, "max_views": 0,
        "z2b_photo_views": 0}                                  # S20d: these tests pin S20a's Z2 (Z2b: s20d)


@pytest.fixture(scope="module")
def bridge():
    return make_grid(bridge_points())


@pytest.fixture(scope="module")
def tree(bridge):
    return tp.plan(bridge, dict(BASE), dict(PHOTO, position=np.array(PHOTO["position"])))


def test_z6_gsd_floor_is_a_per_scene_setting_default_off(bridge, tree):
    off = vc.tree_measure(bridge, dict(tree, settings=dict(tree["settings"], gsd_floor_mm=0.0)))[0]
    on = vc.tree_measure(bridge, dict(tree, settings=dict(tree["settings"], gsd_floor_mm=30.0)))[0]
    assert on["vppd15_share_of_covered"] < off["vppd15_share_of_covered"], (on, off)   # near views: the floor binds
    assert off["vppd15_share_of_covered_floor30"] == on["vppd15_share_of_covered"]
    assert tp.normalize_settings({})["gsd_floor_mm"] == 0.0 and float(tree["settings"]["gsd_floor_mm"]) == 0.0


def _r7_b(grid, S, P, fov):
    P = np.atleast_2d(np.asarray(P, np.float64))
    return pg.spacing(pg.station_depth(grid, P, P[:, 2] - grid.walk_at(P), S["cam_height"], S["max_dist"]), fov)


@pytest.mark.parametrize("widen", [False, True])
def test_z2_no_generated_view_at_the_photo_station_first_request_half_b_away(bridge, tree, widen):
    t = tp.plan(bridge, dict(BASE, trunk_widen=True, fov_deg=100.0), dict(PHOTO, position=np.array(PHOTO["position"]))) \
        if widen else tree
    kept = [v for v in t["views"] if v["order"]]
    first = min(kept, key=lambda v: v["order"])
    at = [v for v in kept if v["node"] == first["node"]]
    assert len(at) == 1, [v["dir"] for v in at]                 # the photo, or trunk_widen's one wide view
    if widen:
        assert float(first["fov_h_deg"]) == pytest.approx(100.0)
    nodes = {n["id"]: n for n in t["nodes"]}
    p0 = np.asarray(nodes[first["node"]]["position"], np.float64)
    g2 = [v for v in kept if v.get("gen") == 2]
    assert g2
    for v in g2:
        p = np.asarray(nodes[v["node"]]["position"], np.float64)
        b = float(_r7_b(bridge, t["settings"], p, [v["fov_h_deg"]])[0])
        assert np.linalg.norm(p[:2] - p0[:2]) >= 0.5 * b - 1e-6, (v["id"], b)


def _z1(bridge, existing, cand, tier):
    """spacing_ok of one candidate (b 4 m) against fake stations (pos, tier), all b 4 m, ring 1."""
    pl = vp.ViewerMould(bridge, tp.normalize_settings(dict(BASE)))
    pl.band_w = 0.0
    q = np.array([15.0, 10.0, 20.0])
    pl.nodes = [{"id": f"N{k}", "pos": q + np.asarray(d, np.float64), "b": 4.0, "ring": 1, "g0": 3, "tier": t}
                for k, (d, t) in enumerate(existing)]
    C = {"pos": (q + np.asarray(cand, np.float64))[None], "b": np.array([4.0]), "band": np.array([1]),
         "tier": np.array([tier])}
    return bool(pl.spacing_ok(C, 0, None, None))


def test_z1a_a_station_is_refused_only_when_it_completes_a_heap(bridge):
    # S20 Z1a: a heap is 3 stations pairwise closer than 0.5 max(b_i, b_j) in XY (here b 4 m: 2 m); every 3D
    # distance below is >= 0.5 b (2 m), so Y2 alone lets each candidate through
    assert _z1(bridge, [((0, 0, 0), 0)], (0.8, 0, 2.5), 0)                         # a pair, any tier: allowed
    assert _z1(bridge, [((0, 0, 0), 0)], (0.8, 0, 2.5), 1)
    assert not _z1(bridge, [((0, 0, 0), 0), ((0, 0, 2.5), 1)], (0.5, 0, -2.5), -1)  # the third of a heap
    assert _z1(bridge, [((0, 0, 0), 0), ((1.5, 0, 2.5), 1)], (3.0, 0, 5.0), 2)      # a chain A-B-C is no heap
    assert _z1(bridge, [((0, 0, 0), 0)], (2.5, 0, 0.0), 0)                          # outside the disk


def test_z1a_planner_and_picture_check_share_one_heap_rule(bridge):
    """The planner's z_ok accepts a station exactly when the shared rule (heaps.completes_heap, which s19_y7pics
    counts with heaps.heap_groups) says it completes no heap; local b per station, any tier."""
    rng = np.random.default_rng(7)
    n = 80
    P, b, tier = rng.uniform(0.0, 8.0, (n, 2)), rng.uniform(0.8, 5.0, n), rng.integers(-1, 3, n)
    pl = vp.ViewerMould(bridge, tp.normalize_settings(dict(BASE)))
    acc = []
    for k in range(n):
        want = not heaps.completes_heap(P[acc], b[acc], P[k], b[k])
        assert pl.z_ok(np.r_[P[k], 20.0], float(b[k]), int(tier[k]), None) == want, k
        if want:
            acc.append(k)
            pl.nodes.append({"id": f"N{k}", "pos": np.r_[P[k], 20.0], "b": float(b[k]), "tier": int(tier[k])})
    T, groups = heaps.heap_groups(P[acc], b[acc])
    assert T == [] and groups == []
    assert 20 <= len(acc) < n


def test_z4_z5_no_view_into_the_sky_or_a_wall(bridge, tree):
    """Measured here on the views' own 48 x 27 rays to 300 m (independent of the planner's numbers)."""
    for v in tree["views"]:
        if not v["order"] or v["order"] == 1:
            continue
        c2w = np.asarray(v["c2w"], np.float64)
        d = tp._base_rays(float(v["fov_h_deg"]), tp.RAYS_W, tp.RAYS_H) @ c2w[:3, :3].T
        hit, t = bridge.march(np.repeat(c2w[:3, 3][None], len(d), 0), d, tmax=300.0, maxit=tp.MARCH_MAXIT)
        h = hit >= 0
        sky = float((~h & (d[:, 2] >= -1e-9)).mean())
        near = float((h & (t < 0.5)).mean())
        assert sky <= 0.25 + 1e-9, (v["id"], v["dir"], sky)
        assert near <= 0.30 + 1e-9 and h.any() and float(np.median(t[h])) >= 1.0 - 1e-9, (v["id"], near)


def test_r13_r14_rows(bridge, tree):
    rep = tr.check_requirements(tree, bridge, viewer=False)
    rows = {r["R"]: r for r in rep["rows"]}
    assert rows["R13"]["pass"] and rows["R14"]["pass"], (rows["R13"]["value"], rows["R14"]["value"])
    sh = [v["sky_share"] for v in tree["views"] if v["order"] and v["order"] > 1]
    assert sh and max(sh) <= 0.25 + 1e-9                           # the planner's own numbers, in tree.json
