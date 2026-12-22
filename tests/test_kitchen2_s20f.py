"""S20 Z8b (close numbers only behind a wall) on lane T's kitchen2 (test-bed worktree, read-only), plan A at budget 24
(max_views 25 with the photo), default settings. Old code (d6fc3c9): fallback stations take the current band as ring,
no ``behind_wall`` view, no exemption in the order law."""
import copy

import numpy as np
import pytest

from gigasplat.plan import tree_order as to
from gigasplat.plan import tree_plan as tp

from test_kitchen2_s20 import GRID, photo_pose, pytestmark  # noqa: F401  (skip without the test-bed files)


@pytest.fixture(scope="module")
def plan_f():
    grid = tp.load_grid(str(GRID))
    return grid, tp.plan(grid, {"max_views": 25}, photo_pose())


def test_z8b_fallback_ring_is_source_plus_one_and_behind_wall_views_are_out_of_b_and_c(plan_f):
    """Z8b: a fallback station takes its source station's ring + 1; a view whose target no earlier view saw is
    flagged ``behind_wall``; check_order leaves those views out of (b) and their nodes out of (c), and the plan passes
    it (plan() raises otherwise) while the same tree without the flags does not."""
    grid, tree = plan_f
    fr = tree["viewer"]["frontier"]
    assert fr["on"] and "refused_order_b" in fr and fr["behind_wall_views"] >= 1
    nodes = {n["id"]: n for n in tree["nodes"]}
    bw = [v for v in tree["views"] if v.get("behind_wall") and v["node"] in nodes]
    assert bw, "no exported behind-wall view"
    checked = 0
    for v in [v for v in tree["views"] if v.get("frontier") and v["node"] in nodes]:
        src = np.asarray(v["frontier"][0], np.float64)
        same = [n for n in tree["nodes"] if np.linalg.norm(np.asarray(n["position"]) - src) < 2e-3]
        if same:                                      # the source station may have been pruned
            assert nodes[v["node"]]["ring"] == same[0]["ring"] + 1
            checked += 1
    assert checked >= 1
    rep = tree["order_check"]
    assert rep["ok"] and rep["c"]["behind_wall_pairs"] >= 1
    bare = copy.deepcopy(tree)
    for v in bare["views"]:
        v.pop("behind_wall", None)
    assert not to.check_order(bare, grid)["ok"]
