"""Brief N1c (docs/wip/walk-plan.md, "## N1c"): W6 pruning keeps the pairs it counts, W4 the cap sweep and Z14
packing beyond 32 targets, W5 his web frames as fusion-only frames in the export."""
import math

import numpy as np

from gigasplat.plan import viewer_plan as vp


def _dir(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a), 0.0])


# ---------------------------------------------------------------- W6: the pruning's pair accounting
def test_prune_keeps_a_view_that_holds_the_only_pair_of_targets_seen_three_times():
    """V4 prunes a view only while its removal costs < prune_min_weight of covered-or-paired weight. The cost of the
    pairs (``crit``) reads each target's pair edges by ``searchsorted`` on the edge target ids; the edges were built
    per number of covering views (2, 3, ...), so the ids were not sorted and targets seen by 3+ views lost their
    edges: a view holding their only good pair cost 0 and was pruned (mexica foot N1b: 14 views pruned at < 0.002
    each, paired weight 0.447 -> 0.356)."""
    T = 20
    tpos = np.zeros((T, 3))
    W = np.full(T, 1.0 / T)
    # targets 0..9 (A): views 0, 1, 2; the only good pair is (0, 1) at 30 deg, view 2 stands 90 deg off both
    # targets 10..19 (B): views 3, 4, a good pair at 20 deg
    cams = np.array([10 * _dir(0), 10 * _dir(30), 10 * _dir(120), 10 * _dir(200), 10 * _dir(220)])
    tcs = [np.arange(10), np.arange(10), np.arange(10), np.arange(10, 20), np.arange(10, 20)]
    kept, info = vp.prune_viewer(tcs, cams, tpos, W, 0.01, fixed=[0])
    assert kept[1] and kept[3] and kept[4], (kept, info)
    assert not kept[2]                                # no unique target, no pair: the one free view goes
    assert info["weight_paired_after"] == info["weight_paired_before"] == 1.0
    # the invariant: every step costs < min_w, so the loss is below steps x min_w
    loss = (info["weight_covered_before"] - info["weight_covered_after"] +
            info["weight_paired_before"] - info["weight_paired_after"])
    assert loss <= info["steps"] * 0.01 + 1e-9


def test_prune_loss_stays_under_steps_times_the_floor_on_random_views():
    rng = np.random.default_rng(3)
    T, n = 400, 30
    tpos = rng.normal(size=(T, 3))
    cams = rng.normal(size=(n, 3)) * 6
    W = rng.random(T)
    W /= W.sum()
    tcs = [np.sort(rng.choice(T, rng.integers(20, 90), replace=False)) for _ in range(n)]
    for mw in (0.002, 0.01, 0.03):
        kept, info = vp.prune_viewer(tcs, cams, tpos, W, mw, fixed=[0])
        loss = (info["weight_covered_before"] - info["weight_covered_after"] +
                info["weight_paired_before"] - info["weight_paired_after"])
        assert loss <= info["steps"] * mw + 1e-3, (mw, loss, info)
