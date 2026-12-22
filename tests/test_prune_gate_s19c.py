"""S19c (docs/wip/growth-tree-s16.md, Status S19b 1c): pruning's gate is the exact per-generation known, so after
pruning the exact gate (Y4 / R4) has nothing left to drop. Before the fix (42db54d) pruning counted views of the same
generation as known and the exact gate then dropped kept views in a cascade (mexica from his frame 0: 106 grown, 55
kept by pruning, 26 more dropped by the exact gate). The bridge deck of test_order_zone_s18 is too small for the
cascade (8-10 views; old and new code both drop 0 at prune_min_weight 0.002-0.1), so this plans mexica (about 50 s,
slow; the grid lives in the s17-calib worktree, skipped when absent). The brief's Status names the negative control
against 42db54d."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import s18_run  # noqa: E402

from gigasplat.plan import tree_plan as tp  # noqa: E402

pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(not s18_run.MEXICA_GRID.exists() or not s18_run.HIS_TREE.exists(),
                                 reason="mexica grid / his tree not on this machine")]


@pytest.fixture(scope="module")
def pruned():
    grid, _, pose = s18_run.mexica()
    tree = tp.plan(grid, {}, pose)                              # as s18_run.py: default settings, the viewer planner
    return tree["wave"]["prune"]


def test_pruning_leaves_the_exact_gate_nothing_to_drop(pruned):
    assert pruned.get("views_pruned", 0) > 0, pruned           # pruning acted on this plan
    assert pruned["exact_gate_dropped"] == 0, pruned
