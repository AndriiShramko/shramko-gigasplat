"""S19c (docs/wip/growth-tree-s16.md, Status S19c step 3): R1 holds for camera origins, not only for stations. A
view's origin is tp.OFFSET (0.3 m) ahead of its station, so a station just beside a deck edge and below the deck
passed the station test while a view facing the deck had its origin under the deck (mexica S19: 2 origins, R1 failed).
The planner's ``node_ok`` now refuses such a station. Bridge deck of test_order_zone_s18 (deck y 8..12 at z 8, valley
floor z 0). The brief's Status names the negative control."""
import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_plan as vp


@pytest.fixture(scope="module")
def mould():
    g = make_grid(bridge_points())
    S = tp.normalize_settings({"tiers_up": 1, "prune": False, "max_views": 0})
    pl = vp.ViewerMould(g, S)
    pl.run({"position": np.array([4.0, 10.0, DECK_Z + 1.6]), "heading": 0.0, "pitch": 0.0, "hfov": 81.0})
    return pl


def test_a_station_whose_view_origin_would_be_under_the_deck_is_refused(mould):
    z = DECK_Z - 1.5                                          # a down-layer station, under the deck's height
    edge = np.array([[15.0, 7.9, z]])                         # 0.1 m off the deck edge: a view facing +y starts under it
    far = np.array([[15.0, 5.5, z]])                          # 2.5 m off the edge: every origin over the valley floor
    ahead = edge + [0.0, tp.OFFSET, -tp.OFFSET]
    assert mould.g.walk_at(edge)[0] < 1.0 and mould.g.walk_at(far)[0] < 1.0          # the station is above its ground
    assert mould.g.walk_at(ahead)[0] > ahead[0, 2]                                    # a view's origin is not
    assert bool(mould.node_ok(far, [-1])[0])                  # control: the same height away from the edge passes
    assert not bool(mould.node_ok(edge, [-1])[0])
