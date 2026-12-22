"""S16 stage 9 (docs/wip/growth-tree-s16.md, S16f L1): upper-tier nodes are parents of ground-tier nodes. Synthetic
scene only; the negative control (a parent rule limited to ground-tier parents) is recorded in the brief's Status."""
import numpy as np
import pytest
from test_tree_plan_s16 import _plane, box_points, make_grid
from test_tree_wave_s16d import WROOM

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import check_order, los_free

H, E, LIP, L, W, POLE = 2.0, 16.0, 1.6, 28.0, 12.0, 5.0   # plateau 2 m high from x = 16, 1.6 m lip, 5 m poles


def plateau_points(step=0.1, WH=3.0):
    """Low floor z = 0 (x < 16); a raised plateau z = 2 (x > 16), walkable through a side ramp (y 10..12, x 16..22);
    a 1.6 m lip along the plateau edge hides the plateau ground from the eyes of the low-floor nodes (1.6 m); open top,
    3 m walls. Four thin 5 m corner poles make the grid tall enough for the up tier over the low floor (4.1 m) but not
    over the plateau (6.1 m), so the plateau ground is left to ground-tier nodes, which only an up-tier node sees."""
    z = np.zeros
    P = [_plane(0, E, 0, W, step, lambda a, b: np.c_[a, b, z(len(a))]),
         _plane(E, L, 0, 10, step, lambda a, b: np.c_[a, b, np.full(len(a), H)]),
         _plane(E + 6, L, 10, W, step, lambda a, b: np.c_[a, b, np.full(len(a), H)]),
         _plane(E, E + 6, 10, W, step, lambda a, b: np.c_[a, b, (a - E) * H / 6]),
         _plane(0, 10, 0, H, step, lambda a, b: np.c_[np.full(len(a), E), a, b]),
         _plane(E, E + 6, 0, H, step, lambda a, b: np.c_[a, np.full(len(a), 10.0), b]),
         _plane(0, 10, H, H + LIP, step, lambda a, b: np.c_[np.full(len(a), E + 0.1), a, b])]
    for x in (0.0, L):
        P.append(_plane(0, W, 0, WH, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
    for y in (0.0, W):
        P.append(_plane(0, L, 0, WH, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
    for x, y in ((0.2, 0.2), (L - 0.2, 0.2), (0.2, W - 0.2), (L - 0.2, W - 0.2)):
        P.append(box_points(x - 0.1, x + 0.1, y - 0.1, y + 0.1, 0.0, POLE))
    return np.concatenate(P)


PHOTO = {"position": [3.0, 5.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}


@pytest.fixture(scope="module")
def plateau():
    return make_grid(plateau_points())


def test_ground_node_on_the_plateau_grows_from_an_upper_tier_node(plateau):
    g = plateau
    w = g.walk_at(np.array([[21.0, 5.0, 0.0], [26.0, 5.0, 0.0], [5.0, 5.0, 0.0]]))
    assert abs(w[0] - H) < 0.4 and abs(w[1] - H) < 0.4 and abs(w[2]) < 0.4, w     # scene: the plateau is walkable
    t = tp.plan(g, dict(WROOM, tier_density_up=1.0), PHOTO)
    ids = {n["id"]: n for n in t["nodes"]}
    low0 = np.array([n["position"] for n in t["nodes"] if n.get("tier") == 0 and n["position"][0] < E])
    hits = []
    for n in t["nodes"]:
        p = np.array(n["position"])
        if n.get("tier") != 0 or p[0] < E + 1.0 or p[1] > 10.0 or p[2] < H + 1.0:
            continue                                              # ground-tier nodes on the plateau top only
        par = ids[n["parent"]]
        d = np.linalg.norm(low0 - p, axis=1)
        J = np.flatnonzero(d <= t["settings"]["max_dist"])
        # scene check: no ground node on the low floor sees this spot, so only an upper-tier node could parent it
        if len(J) and los_free(g, low0[J], np.repeat(p[None], len(J), 0)).any():
            continue
        hits.append((n["id"], par["id"], par.get("tier")))
    assert hits, [(n["id"], n.get("tier"), np.round(n["position"], 1).tolist(), n["parent"]) for n in t["nodes"]]
    assert any(pt >= 1 for _, _, pt in hits), hits
    assert check_order(t, g)["ok"]
