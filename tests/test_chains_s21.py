"""S21 Z13a (docs/wip/z13-ladder.md): goal-driven chains on a synthetic L-shaped corridor. The photo stands at the
west end of arm A (x 0-20, y 0-4) looking east; arm B (x 16-20, y 4-24) turns north behind the corner. A straight
Z8a step from arm A toward arm B lands in the wall block between the arms; a chain must go round the corner along
the free-space path, one rung per generation, each rung a move <= 1/3 of its parent's median depth or a turn
<= 1/2 FOV, never both. Old code (5122f5a): no chain, arm B's far end holds no station."""
import math

import numpy as np
import pytest
from test_tree_plan_s16 import _plane, make_grid

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_plan as vp
from gigasplat.plan.tree_order import los_free

H = 3.0
WAVE_X = 12.0
ARM_A = (0.0, 20.0, 0.0, 4.0)
ARM_B = (16.0, 20.0, 4.0, 24.0)
PHOTO = {"position": [2.0, 2.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}
BASE = {"growth": "mould", "objective": "viewer", "tiers_up": 0, "prune": False, "max_views": 0,
        "z2b_photo_views": 0}


def l_points(step=0.1):
    z0 = np.zeros
    P = []
    for x0, x1, y0, y1 in (ARM_A, ARM_B):
        for z in (0.0, H):
            P.append(_plane(x0, x1, y0, y1, step, lambda a, b, z=z: np.c_[a, b, np.full(len(a), z)]))
    walls_y = ((0.0, 0.0, 20.0), (4.0, 0.0, 16.0), (24.0, 16.0, 20.0))     # y = c, x in [a, b]
    walls_x = ((0.0, 0.0, 4.0), (20.0, 0.0, 24.0), (16.0, 4.0, 24.0))     # x = c, y in [a, b]
    for c, a0, a1 in walls_y:
        P.append(_plane(a0, a1, 0.0, H, step, lambda a, b, c=c: np.c_[a, np.full(len(a), c), b]))
    for c, a0, a1 in walls_x:
        P.append(_plane(a0, a1, 0.0, H, step, lambda a, b, c=c: np.c_[np.full(len(a), c), a, b]))
    P.append(np.c_[z0(1) + 10.0, z0(1) + 2.0, z0(1) + 0.0])
    return np.concatenate(P)


def yaw(v):
    return float(v["yaw_deg"] if "yaw_deg" in v else v["yaw"])


def inside_l(xy):
    x, y = xy[0], xy[1]
    return (0 < x < 20 and 0 < y < 4) or (16 < x < 20 and 4 <= y < 24)


@pytest.fixture(scope="module")
def l_grid():
    return make_grid(l_points())


@pytest.fixture(scope="module")
def l_tree(l_grid):
    """The wave is held west of x = WAVE_X (its band candidates there only, no Z8 fallback), so the chain starts in
    arm A where a straight step toward arm B lands in the wall block (without the hold the wave itself goes round)."""
    orig = vp.ViewerMould.band_views

    def west(self, C, sts):
        sts = np.asarray(sts, np.int64)
        return orig(self, C, sts[C["pos"][sts, 0] < WAVE_X])

    vp.ViewerMould.band_views = west
    try:
        return tp.plan(l_grid, dict(BASE, frontier_fallback=False), dict(PHOTO, position=np.array(PHOTO["position"])))
    finally:
        vp.ViewerMould.band_views = orig


@pytest.mark.xfail(strict=True, reason="S21b: Z13b in code gives 2 rungs on the L (moves, turned 30 deg each), then "
                   "the gain floor (the start station's only view faces west, back along arm A) and Y2 spacing stop "
                   "the chain; see Status of z13-ladder.md")
def test_z13a_chain_goes_round_the_corner_where_a_straight_step_hits_the_wall(l_grid, l_tree):
    """Z13a with Z13b: every rung is a move to a new station <= 1/3 depth (the new station may turn <= FOV / 2;
    rungs are out of the 0.85 upper bound; behind a wall per goal cell)."""
    t = l_tree
    nodes = {n["id"]: n for n in t["nodes"]}
    seen = {v["node"] for v in t["views"]}
    far_b = [n for n in t["nodes"] if n["id"] in seen and n["position"][1] > 12.0]
    assert far_b, "no station with a view in the far half of arm B"
    ch = t["viewer"]["chains"]
    rungs = [v for v in t["views"] if v.get("chain")]
    assert ch["on"] and ch["rungs"] >= 2 and len(rungs) == ch["rungs"]
    c0 = ch["chains"][0]
    start, goal = np.asarray(c0["start"]), np.asarray(c0["goal_xy"])
    assert not inside_l(0.5 * (start[:2] + goal)), "the straight half step should land in the wall block"
    by_chain = {}
    for v in sorted(rungs, key=lambda v: (v["chain"], v["rung"])):
        by_chain.setdefault(v["chain"], []).append(v)
    views = {f"{v['node']}-{v['dir']}": v for v in t["views"]}
    turned = moved = 0
    vmax = t["settings"]["node_views_max"]
    for cid, vs in by_chain.items():
        rn = [v["node"] for v in vs]
        assert len(set(rn)) == len(rn), "a rung added a view to an earlier rung's station"
        for v in vs:
            assert sum(w["node"] == v["node"] for w in t["views"]) <= vmax, "a rung station holds too many views"
        for a, b in zip(vs, vs[1:]):
            pa, pb = np.asarray(nodes[a["node"]]["position"]), np.asarray(nodes[b["node"]]["position"])
            d = float(np.linalg.norm(pb - pa))
            dyaw = abs((yaw(b) - yaw(a) + 180.0) % 360.0 - 180.0)
            assert d > 1e-6, "a rung did not move to a new station"
            moved += 1
            assert d <= a["depth_median_m"] / 3.0 + 1e-3
            assert los_free(l_grid, pa[None], pb[None]).all(), "a rung step crosses a wall"
            turned += dyaw > 1e-6
            assert dyaw <= 0.5 * min(a["fov_h_deg"], b["fov_h_deg"]) + 1e-3
            assert inside_l(pb[:2])
    assert moved >= 1 and turned >= 1
    req = t["requests"]
    gate = [q for q in req if q.get("check_gate")]
    assert gate and all(len(q["views"]) == 1 for q in gate)
    order = [views[q["views"][0]]["rung"] for q in gate if q["chain"] == [1]]
    assert order == sorted(order)
    assert t["order_check"]["ok"]
    assert math.isfinite(t["viewer"]["chains"]["b_eff_m"])
