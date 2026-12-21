"""S18c (docs/wip/growth-tree-s16.md, "Decisions S18c"): the viewer planner keeps the mould's rules.
W1 the gate is R4's known share and a mostly-sky view never enters; W2 the spacing b is R7's b, so two visible stations
closer than 0.5 b never both exist; W3 the trunk phase is one step for R2 / R3, so trunk N0 against ring 1 is not a
gap. Scene: the deck over a valley of test_order_zone_s18 (the mexica bridge in small). The brief's Status names the
negative control against 8984b0e."""
import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_plan as vp
from gigasplat.plan.tree_order import geo_field, los_free

EYE = DECK_Z + 1.6


@pytest.fixture(scope="module")
def bridge():
    return make_grid(bridge_points())


@pytest.fixture(scope="module")
def planner(bridge):
    S = tp.normalize_settings({"tiers_up": 0})
    pl = vp.ViewerMould(bridge, S)
    pos = np.array([4.0, 10.0, EYE])
    pl.place_trunk(pos)
    pl.field = geo_field(pl.g, pos, pl.S)
    return pl


def _full(pl, P, yaw_pitch, fovs):
    Rs = [tp.cam_rot(y, p) for y, p in yaw_pitch]
    O = [np.asarray(P, float) + tp.OFFSET * (-R[:, 2]) for R in Rs]
    return pl.cast_rays(O, Rs, list(fovs), tp.RAYS_W, tp.RAYS_H), O, Rs


def test_w1_a_mostly_sky_view_never_enters_and_the_gate_is_r4(planner, bridge):
    A, O, Rs = _full(planner, [15.0, 10.0, EYE], [(0.0, 90.0), (0.0, -45.0), (180.0, -45.0)], [90.0, 120.0, 120.0])
    kf, _ = planner.known_frac(A, [0, 1, 2])
    assert kf[0] == 0.0, kf                                   # straight up from the deck: sky, known 0 (R4 would say 1)
    assert not mp.admit(kf[0], 1e9, 0)[()]                    # never enters, whatever its gain
    planner.observe(A, 1)                                     # view 1 becomes known for the next views
    planner.commit_known()
    kf, _ = planner.known_frac(A, [2])
    cell = pg.cast_views(bridge, [O[1], O[2]], Rs[1:], [120.0, 120.0], planner.S["max_dist"],
                         planner.S["max_incidence"])[0]
    seen = np.zeros(len(bridge.surf), bool)
    seen[cell[0][cell[0] >= 0]] = True
    h = cell[1] >= 0
    assert h.mean() >= tr.SKY_HITS
    assert kf[0] == pytest.approx(float(seen[cell[1][h]].mean()), abs=1e-12)   # exactly R4's known at its turn


def test_w2_visible_stations_closer_than_half_r7_b_never_both_exist(planner, bridge):
    C = planner.candidates(np.array([4.0, 10.0, EYE]), 81.0)
    P = C["pos"]
    assert len(P) >= 2
    b7 = pg.spacing(pg.station_depth(bridge, P, P[:, 2] - bridge.walk_at(P), planner.S["cam_height"],
                                     planner.S["max_dist"]), C["fov"])
    assert np.allclose(C["b"], b7), (C["b"][:4], b7[:4])     # the planner spaces with R7's b
    s = 0
    real = np.zeros(len(P), bool)
    planner.new_node(P[s], 0.0, 144.0, C["hag"][s], C["tier"][s], int(C["band"][s]), C["geo"][s], C["b"][s], ci=s,
                     g0=2)
    real[s] = True
    q = P[s] + np.array([2.0 if P[s][0] < 15.0 else -2.0, 0.0, 0.0])
    assert los_free(bridge, P[s][None], q[None])[0] and 2.0 < 0.5 * b7[s]
    assert not planner.spacing_at(q, float(C["b"][s]), int(C["band"][s]), 2)
    d = np.linalg.norm(P - P[s], axis=1)
    close = [t for t in range(len(P)) if t != s and d[t] < 0.25 * (b7[s] + b7[t])
             and los_free(bridge, P[s][None], P[t][None])[0]]
    for t in close:
        assert not planner.spacing_ok(C, t, real, 2), t


def _view(vid, node, order, pos, gen, geo):
    c2w = np.eye(4)
    c2w[:3, :3] = tp.cam_rot(0.0, 0.0)
    c2w[:3, 3] = pos
    return {"id": vid, "node": node, "order": order, "c2w": c2w.tolist(), "fov_h_deg": 120.0, "gen": gen,
            "geo_dist": geo}


def test_w3_trunk_n0_against_ring_1_is_not_a_gap(bridge):
    p0, p1, p2 = [4.0, 10.0, EYE], [6.0, 10.0, EYE], [9.0, 10.0, EYE]     # N0 and its trunk step, a ring-1 station
    tree = {"settings": {"growth": "mould", "objective": "viewer", "tiers_up": 0, "cam_height": 1.6},
            "viewer": {"zone": {"trunk": p0}},
            "nodes": [{"id": "N0", "parent": None, "position": p0, "ring": 0, "gen": 1, "fov_h_deg": 81.0},
                      {"id": "N1", "parent": "N0", "position": p1, "ring": 0, "gen": 2, "fov_h_deg": 144.0},
                      {"id": "N2", "parent": "N0", "position": p2, "ring": 1, "gen": 3, "fov_h_deg": 120.0}],
            "views": [_view("N0-F", "N0", 1, p0, 1, 0.0), _view("N1-W0P0", "N1", 2, p1, 2, 2.0),
                      _view("N2-Y0P0", "N2", 3, p2, 3, 5.0)],
            "generations": [{"gen": 1, "band": 0, "round": 0, "views": 1, "requests": [["N0-F"]]}, {"gen": 2, "band": 0, "round": 0, "views": 1, "requests": [["N1-W0P0"]]},
                            {"gen": 3, "band": 1, "round": 1, "views": 1, "requests": [["N2-Y0P0"]]}]}
    rep = tr.check_requirements(tree, bridge, viewer=False)
    r3 = next(r for r in rep["rows"] if r["R"] == "R3")
    assert r3["value"]["visible_pairs_closer_than_r"] >= 2, r3      # N0-N2 (5 m) and N1-N2 are closer than r
    assert r3["value"]["gen_gap_gt_1"] == 0 and r3["pass"], r3     # gen 1 vs gen 3 across the trunk phase: adjacent
