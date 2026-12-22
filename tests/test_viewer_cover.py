"""S17 M1-M2: the viewer zone follows the trunk's surface, and v2b coverage on the planner grid."""
import numpy as np
import pytest
from test_tree_plan_s16 import box_points, hall_points, make_grid

from gigasplat.plan import viewer_cover as vc

DECK = (5.0, 15.0, 3.0, 7.0, 0.0, 2.0)       # a raised deck (x0, x1, y0, y1, z0, z1) in a 20 x 10 m hall


@pytest.fixture(scope="module")
def hall():
    return make_grid(np.concatenate([hall_points(L=20.0, W=10.0, H=3.0), box_points(*DECK)]))


def _view(c, fwd, hfov=60.0):
    f = np.asarray(fwd, float) / np.linalg.norm(fwd)
    Z = -f
    Y = np.array([0.0, 0.0, 1.0])
    X = np.cross(Y, Z)
    X /= np.linalg.norm(X)
    Y = np.cross(Z, X)
    return {"id": "t", "c": np.asarray(c, float), "R": np.c_[X, Y, Z], "hfov": hfov, "w": 480, "h": 270,
            "pitch": float(np.degrees(np.arcsin(f[2])))}


def test_zone_follows_the_trunk_surface(hall):
    top, st_top = vc.viewer_zone(hall, [10.0, 5.0, DECK[5] + 1.6])
    floor, st_floor = vc.viewer_zone(hall, [2.0, 5.0, 1.6])
    # trunk on the deck: the zone is the deck top (10 x 4 m), not the floor 2 m below
    assert abs(st_top["z_median"] - DECK[5]) < 0.3
    assert 30.0 < st_top["area_m2"] < 50.0
    # trunk on the floor: the floor without the deck
    assert abs(st_floor["z_median"]) < 0.3
    assert st_floor["area_m2"] > 120.0
    assert not np.any(np.isfinite(top) & np.isfinite(floor))


def test_camera_facing_away_covers_nothing(hall):
    Z, _ = vc.viewer_zone(hall, [2.0, 5.0, 1.6])
    vps, tier = vc.zone_viewpoints(hall, Z)
    tg = vc.Targets(hall, vps, tier)
    c = np.array([3.0, 1.5, 1.6])
    ahead = np.flatnonzero(tg.pos[:, 0] > c[0] + 1.0)
    ci, si = vc.cover_pairs(hall, tg, [_view(c, [1.0, 0.0, 0.0])], ahead)
    assert len(np.unique(si)) > 20                 # facing the targets: covers some
    ci, si = vc.cover_pairs(hall, tg, [_view(c, [-1.0, 0.0, 0.0])], ahead)
    assert len(si) == 0                            # negative control: facing away covers 0
    rep, cov, pair = vc.evaluate(hall, tg, [_view(c, [1.0, 0.0, 0.0]), _view(c + [0.0, 3.0, 0.0], [1.0, 0.0, 0.0])])
    assert 0.0 < rep["coverage"] < 1.0 and rep["pair_share"] <= rep["coverage"]
