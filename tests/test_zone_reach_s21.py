"""S21 Z13c (docs/wip/z13-ladder.md): the viewer zone keeps a cell only when a camera station can reach it from the
source (its nearest station-free cell is connected to the source's cell on the chains' free-space grid). kitchen2
(test-bed, read-only) plan A at cap 24, chains off: the indoor passage west of the kitchen (x -4.4..-2.2, a pinch
narrower than the station envelope) and the room north of it (y 10-14) leave the zone, and with them Z7a's zone area
(b_cap). Old code (2607429): the zone keeps them (Z7a zone 218.8 m2, no ``viewer.zone.z13c``); new code 186.3 m2."""
import numpy as np
import pytest
from test_kitchen2_s20 import GRID, photo_pose, pytestmark  # noqa: F401  (skips without the test-bed files)

from gigasplat.plan import tree_plan as tp


@pytest.fixture(scope="module")
def k2():
    grid = tp.load_grid(str(GRID))
    tree = tp.plan(grid, {"max_views": 25, "z2b_photo_views": 0, "chains": False}, photo_pose())
    return grid, tree


def test_z13c_zone_drops_the_passage_no_station_reaches(k2):
    grid, tree = k2
    za = tree["viewer"]["z7a"]
    rep = tree["viewer"]["zone"].get("z13c", {})
    print("z13c", {k: rep.get(k) for k in ("on", "cells", "dropped", "dropped_m2")}, "z7a", za)
    assert za["zone_m2"] < 200.0, "the zone still holds the passage and the room behind it"
    assert rep.get("on") and rep["dropped"] > 0
    assert 25.0 <= rep["dropped_m2"] <= 45.0
    v2 = float(grid.vox) ** 2
    assert za["zone_m2"] == pytest.approx((rep["cells"] - rep["dropped"]) * v2, abs=0.02)
    ij = np.asarray(rep["drop_ij"], np.float64)
    xy = np.asarray(grid.origin[:2], np.float64) + (ij + 0.5) * float(grid.vox)
    print("dropped xy min", xy.min(0).round(2), "max", xy.max(0).round(2))
    corr = (xy[:, 0] > -10.5) & (xy[:, 0] < -1.0) & (xy[:, 1] > 1.5) & (xy[:, 1] < 14.5)
    assert corr.mean() > 0.85, "most dropped cells are not the passage and the room north of it"
    assert corr.sum() * v2 >= 25.0
    assert (xy[corr, 1] > 10.0).mean() > 0.3, "the room north of the passage is not dropped"
    nodes = np.array([n["position"] for n in tree["nodes"] if any(v["node"] == n["id"] for v in tree["views"])])
    d = np.hypot(*(nodes[:, None, :2] - xy[None]).transpose(2, 0, 1)).min(1)
    assert (d > 0.5).all(), "a station with a view stands in the dropped part"
