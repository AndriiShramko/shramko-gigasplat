"""S18b (docs/wip/growth-tree-s16.md, Status "Stage S18b" step 1): the order check of a viewer-objective tree seeds
its geodesic field in the trunk's M1 zone, not in the band over the walk map. Scene: a deck 8 m over a valley floor
(the mexica bridge in small); the walk map is the floor, the trunk stands on the deck."""
import numpy as np
import pytest
from test_tree_plan_s16 import _plane, make_grid

from gigasplat.plan import tree_order as to

DECK_Z = 8.0


def bridge_points(L=30.0, W=20.0, y0=8.0, y1=12.0, H=14.0, step=0.1):
    """Valley floor z = 0, its two side walls up to ``H`` (room above the deck), a deck at DECK_Z across it."""
    floor = _plane(0, L, 0, W, step, lambda a, b: np.c_[a, b, np.zeros(len(a))])
    deck = _plane(0, L, y0, y1, step, lambda a, b: np.c_[a, b, np.full(len(a), DECK_Z)])
    walls = [_plane(0, L, 0, H, step, lambda a, b, y=y: np.c_[a, np.full(len(a), y), b]) for y in (0.0, W)]
    return np.concatenate([floor, deck] + walls)


@pytest.fixture(scope="module")
def bridge():
    return make_grid(bridge_points())


def _tree(zone=True):
    trunk, child = [4.0, 10.0, DECK_Z + 1.6], [12.0, 10.0, DECK_Z + 1.6]
    t = {"settings": {"growth": "mould", "objective": "viewer", "tiers_up": 0, "cam_height": 1.6},
         "nodes": [{"id": "t", "parent": None, "position": trunk}, {"id": "c", "parent": "t", "position": child}],
         "views": [{"order": 1, "node": "t"}, {"order": 2, "node": "c"}]}
    if zone:
        t["viewer"] = {"zone": {"trunk": trunk}}
    return t


def test_order_check_seeds_in_the_trunk_zone_on_a_bridge(bridge):
    w = float(bridge.walk_at(np.array([[4.0, 10.0, DECK_Z + 1.6]]))[0])
    assert w < 1.0, w                                   # the walk map under the deck is the valley floor
    with pytest.raises(ValueError, match="no free band cell"):
        to.check_order(_tree(zone=False), bridge)       # contrast: seeded over the walk map, the trunk is outside
    rep = to.check_order(_tree(), bridge)
    assert rep["geo_unreached_nodes"] == 0, rep
    assert rep["d"]["children_not_farther"] == 0, rep["d"]
    g = to.node_geo(_tree(), to.geo_field(to.order_ground(bridge, _tree()), np.array(_tree()["nodes"][0]["position"]),
                                          _tree()["settings"]))[1]
    assert 7.0 < g[1] < 10.0, g                         # along the deck, not down through the valley
