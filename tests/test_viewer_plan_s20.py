"""S20 (docs/wip/s20-decisions.md, Z1, Z2, Z4, Z5, Z6): the viewer planner on the bridge deck of test_order_zone_s18
(one up layer, no pruning, no budget). Z6 the GSD floor is a per-scene setting, default 0; Z2 no generated view at the
photo's station and the first request >= 0.5 b from it; Z1 at most 2 stations in a 0.5 b XY disk, the second on
another tier; Z4 / Z5 no view into the sky or a wall (R13 / R14). The negative controls against 28d3755 are in the
Status of s20-decisions.md."""
import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_cover as vc

EYE = DECK_Z + 1.6
PHOTO = {"position": [4.0, 10.0, EYE], "heading": 0.0, "pitch": 0.0, "hfov": 81.0}
BASE = {"growth": "mould", "objective": "viewer", "tiers_up": 1, "prune": False, "max_views": 0}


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
