"""S20 Z8 / Z8a frontier fallback on lane T's kitchen2 (test-bed worktree, read-only), plan A at budget 24 (max_views 25
with the photo), default settings. Old code (efe3c4b): no fallback station, no ``viewer.frontier`` report."""
import numpy as np
import pytest

from gigasplat.plan import heaps as hp
from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_plan as vp

from test_kitchen2_s20 import GRID, photo_pose, pytestmark  # noqa: F401  (skip without the test-bed files)


@pytest.fixture(scope="module")
def plan_e():
    grid = tp.load_grid(str(GRID))
    return grid, tp.plan(grid, {"max_views": 25, "known_lo": 0.30}, photo_pose())   # S22b: pinned to known_lo 0.30


def test_z8a_fallback_stations_step_a_fraction_of_the_way_to_the_nearest_empty_cell(plan_e):
    """Z8a: every fallback station stands at 1/2 or 1/4 of the XY distance from its source station to that station's
    nearest empty cell; Y2 spacing (0.5 x mean b in 3D) and the Z1a heap rule hold for it; the plan passes the order
    law (plan() raises otherwise) and reports the fallback."""
    grid, tree = plan_e
    S = tree["settings"]
    fr = tree["viewer"]["frontier"]
    assert fr["on"] and fr["views"] >= 1 and fr["stations_tried"] >= 1
    nodes = {n["id"]: n for n in tree["nodes"]}
    fviews = [v for v in tree["views"] if v.get("frontier") and v["node"] in nodes]   # pruned stations are not exported
    assert fviews, "no exported view at a fallback station"
    for v in fviews:
        src, t, d = v["frontier"]
        assert t in vp.Z8_STEPS and d > 0
        p, q = np.asarray(nodes[v["node"]]["position"]), np.asarray(src)   # src: the source station's position
        assert abs(np.linalg.norm(p[:2] - q[:2]) - t * d) < 2e-3
    used = sorted({v["node"] for v in tree["views"] if v["order"]})
    P = np.array([nodes[i]["position"] for i in used], np.float64)
    b = pg.spacing(pg.station_depth(grid, P, P[:, 2] - grid.walk_at(P), S["cam_height"], S["max_dist"]),
                   [nodes[i]["fov_h_deg"] for i in used])          # each station's own b, as s19_y7pics
    for v in fviews:
        if not v["order"]:
            continue
        i = used.index(v["node"])
        d3 = np.linalg.norm(P - P[i], axis=1)
        d3[i] = np.inf
        assert (d3 >= mp.NN_MIN * 0.5 * (b + b[i]) - 1e-3).all()
    assert hp.heap_groups(P, b)[1] == []
