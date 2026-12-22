"""S20 Z7a (b_eff per station under a cap) on lane T's kitchen2 (test-bed worktree, read-only), plan A at budget 24
(max_views 25 with the photo). Old code (113c42c): each station spaced by its own b only."""
import math

import numpy as np
import pytest

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp

from test_kitchen2_s20 import GRID, photo_pose, pytestmark  # noqa: F401  (skip without the test-bed files)


@pytest.fixture(scope="module")
def plan_z7():
    grid = tp.load_grid(str(GRID))
    return grid, tp.plan(grid, {"max_views": 25}, photo_pose())


@pytest.mark.xfail(strict=True, reason="Z7a cap: b_cap_m is 0.145 m off the floor recomputed from the zone "
                                       "area; docs/wip/known-issues.md")
def test_z7a_stations_keep_y2_spacing_by_b_eff_under_a_cap(plan_z7):
    """Z7a: under a cap of 24 generated views every pair of kept stations keeps Y2 (>= NN_MIN x the mean of the two
    spacings, 3D) with b_eff_i = max(b_i, sqrt(A_zone / (2.6 x 24))); the rule bites (some station's own b is under
    the floor), and the plan reports the floor."""
    grid, tree = plan_z7
    S = tree["settings"]
    A = float(tree["viewer"]["zone"]["area_m2"])
    floor = math.sqrt(A / (2.6 * 24))
    nodes = {n["id"]: n for n in tree["nodes"]}
    used = sorted({v["node"] for v in tree["views"] if v["order"]})
    P = np.array([nodes[i]["position"] for i in used], np.float64)
    b = np.asarray(pg.spacing(pg.station_depth(grid, P, P[:, 2] - grid.walk_at(P), S["cam_height"], S["max_dist"]),
                              [nodes[i]["fov_h_deg"] for i in used]), np.float64)   # each station's own b
    assert (b < floor).sum() >= 3
    be = np.maximum(b, floor)
    d3 = np.linalg.norm(P[:, None] - P[None], axis=2)
    np.fill_diagonal(d3, np.inf)
    short = d3 < mp.NN_MIN * 0.5 * (be[:, None] + be[None]) - 1e-3
    trunk = used.index(next(n["id"] for n in tree["nodes"] if n.get("parent") is None))
    short[trunk, :] = short[:, trunk] = False         # Z2b: the photo station's turned views share its position
    assert not short.any(), [(used[i], used[j], round(float(d3[i, j]), 3)) for i, j in zip(*np.nonzero(short))][:6]
    z = tree["viewer"]["z7a"]
    assert z["on"] and z["cap"] == 24 and abs(z["b_cap_m"] - floor) < 1e-3
