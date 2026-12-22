"""S18 (docs/wip/growth-tree-s16.md, "Decisions S18"): the mould on the viewer measure, synthetic scenes only.
V1 far wide beats near narrow, V2 the 144 deg candidate wins when it covers more, V3 R8 counts a level view from
above, V4 pruning by the weight floor. The brief's Status names the negative control against 07fdd7d."""
import numpy as np
import pytest
from test_tree_plan_s16 import hall_points, make_grid

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan import viewer_plan as vp


@pytest.fixture(scope="module")
def long_hall():
    return make_grid(hall_points(L=40.0, W=12.0, H=6.0))


@pytest.fixture(scope="module")
def planner(long_hall):
    S = tp.normalize_settings({"tiers_up": 0})
    assert S["objective"] == "viewer" and S["fov_schedule"][-1][0] == 144.0      # V2 default: photo, then 144
    pl = vp.ViewerMould(long_hall, S)
    pl.place_trunk(np.array([3.0, 6.0, 1.6]))         # the M1 zone and the targets
    return pl


def _cast(pl, P, yaw_pitch, fovs):
    Rs = [tp.cam_rot(y, p) for y, p in yaw_pitch]
    O = [np.asarray(P, float) + tp.OFFSET * (-R[:, 2]) for R in Rs]
    return pl.cast_rays(O, Rs, list(fovs), mp.LO_W, mp.LO_H)


def test_v1_a_far_wide_view_beats_a_near_narrow_one(planner):
    far = _cast(planner, [2.0, 6.0, 1.6], [(0.0, 0.0)], [144.0])      # 2 m from one end, down the 40 m hall
    near = _cast(planner, [30.0, 6.0, 1.6], [(0.0, 0.0)], [90.0])     # 10 m from the other end wall
    g_far, g_near = planner.gains(far, [0])[0], planner.gains(near, [0])[0]
    assert g_far > 1.5 * g_near > 0, (g_far, g_near)


@pytest.mark.skip(reason="S18 V2 per-view FOV candidates superseded by S19 Y1 (test_viewer_plan_s19 Y1)")
def test_v2_the_144_candidate_is_chosen_when_it_covers_more(planner):
    C = {"tier": np.array([0]), "fov": np.array([144.0])}
    vst, vy, vpi, vf = planner.band_views(C, [0])
    assert sorted(set(vf)) == [90.0, 120.0, 144.0]
    A = _cast(planner, [12.0, 6.0, 1.6], list(zip(vy, vpi)), vf)
    g = planner.gains(A, np.arange(len(vf)))
    best = int(np.argmax(g))
    assert vf[best] == 144.0
    same = [k for k in range(len(vf)) if (vy[k], vpi[k]) == (vy[best], vpi[best])]
    assert g[best] > max(g[k] for k in same if k != best)          # it covers more than 90 / 120 the same way
    # contrast: a schedule of 120 offers no 144 candidate
    assert max(planner.band_views({"tier": np.array([0]), "fov": np.array([120.0])}, [0])[3]) == 120.0


def test_v3_r8_counts_a_level_view_from_above(long_hall):
    Z, _ = vc.viewer_zone(long_hall, [3.0, 6.0, 1.6])
    vps, tier = vc.zone_viewpoints(long_hall, Z)
    tg = vc.Targets(long_hall, vps, tier)
    c = np.array([3.0, 6.0, 4.5])
    view = {"id": "v", "c": c, "R": tp.cam_rot(0.0, 0.0), "hfov": 120.0, "w": 1280, "h": 720, "pitch": 0.0}
    rep, _, _ = vc.evaluate(long_hall, tg, [view])
    assert rep["views_down_le_-20"] == 0
    assert rep["tops_share"] > 0.05, rep["tops_share"]             # the floor ahead, seen from 4.5 m up
    low = dict(view, c=np.array([3.0, 6.0, 0.4]))                   # contrast: a level view near the floor
    assert vc.evaluate(long_hall, tg, [low])[0]["tops_share"] < 0.2 * rep["tops_share"]


def test_v4_a_view_under_the_weight_floor_is_pruned_and_one_above_is_kept():
    tpos = np.array([[10.0, 0, 0], [10.0, 1, 0], [10.0, 2, 0], [10.0, 3, 0], [0, 10.0, 0], [0, 10.0, 1]])
    W = np.array([0.3, 0.3, 0.2, 0.001, 0.01, 0.05])
    cams = np.array([[0.0, 0, 0], [0.0, 0, 0.01], [0.0, 20, 0], [3.0, -1.5, 0]])
    tcs = [np.array([0, 1, 2]), np.array([0, 1, 3]), np.array([4, 5]), np.array([0])]
    # v1 alone holds 0.001 (< 0.002) and makes no pair (same spot as v0): pruned. v2 alone holds 0.06: kept.
    # v3 holds nothing alone, but it is target 0's only good pair partner (~16 deg from v0; 0.3): kept.
    kept, info = vp.prune_viewer(tcs, cams, tpos, W, 0.002, fixed=[0])
    assert kept.tolist() == [True, False, True, True], info
    assert info["weight_paired_after"] == pytest.approx(0.3)
    kept2, _ = vp.prune_viewer(tcs, cams, tpos, W, 0.0005, fixed=[0])   # contrast: a lower floor keeps v1
    assert kept2.tolist() == [True, True, True, True]
