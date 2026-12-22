"""S21d Z13d (docs/wip/z13-ladder.md), the lead's two decisions on the S21c questions.
1. A goal cell counts as unseen for the order-law waiver unless an earlier view saw it from within b_eff (seen only
   from farther is seen without the needed detail, vppd law). kitchen2 (test-bed, read-only) plan A at cap 24: the
   goal west of the kitchen (about (-3.1, -6.5)) was seen only from afar, so its rungs face unseen cells and pass.
   Old code (6a123d3): every kitchen2 rung refused by the order law, 0 rungs.
2. Rung views are never pruned one by one: a chain is kept or dropped as a whole, kept when its goal views add more
   needed coverage per paid view than the worst kept non-chain view. Synthetic L corridor (test_chains_s21), prune on.
   Old code (6a123d3): per-view pruning keeps 7 of the 12 rungs at prune_min_weight 0.01."""
import numpy as np
import pytest
import test_chains_s21 as L

from gigasplat.plan import tree_plan as tp


def test_z13d_1_goal_seen_only_from_afar_counts_as_unseen():
    """kitchen2 A at cap 24 with the default settings (as work/s21c, work/s21d runs). Old code: both chains refused by
    the order law 9 times each (the goals' cells were seen, from afar). Z13d: the east yard chain (goal x > 6) faces
    cells unseen within b_eff, so the order law no longer refuses it (spacing does, a separate rule)."""
    from test_kitchen2_s20 import GRID, photo_pose
    if not GRID.exists():
        pytest.skip("test-bed kitchen2 grid not present")
    t = tp.plan(tp.load_grid(str(GRID)), {"max_views": 25, "chains": True}, photo_pose())   # S22: chains off by default
    ch = t["viewer"]["chains"]["chains"]
    east = [c for c in ch if c["goal_xy"][0] > 6.0 and c.get("start")]
    assert east, [(c["goal_xy"], c["stop"]) for c in ch]
    assert all(c["refused"].get("order", 0) == 0 for c in east), [(c["goal_xy"], c["refused"]) for c in east]
    assert sum(c["refused"].get("order", 0) for c in ch) < 9
    assert all(v.get("behind_wall") for v in t["views"] if v.get("chain"))


def _l_plan(grid, w):
    orig = L.vp.ViewerMould.band_views

    def west(self, C, sts):
        sts = np.asarray(sts, np.int64)
        return orig(self, C, sts[C["pos"][sts, 0] < L.WAVE_X])

    L.vp.ViewerMould.band_views = west
    try:
        return tp.plan(grid, dict(L.BASE, frontier_fallback=False, prune=True, prune_min_weight=w),
                       dict(L.PHOTO, position=np.array(L.PHOTO["position"])))
    finally:
        L.vp.ViewerMould.band_views = orig


@pytest.mark.parametrize("w,keep", [
    pytest.param(0.01, True, marks=pytest.mark.xfail(strict=True, reason="the chain's weight per view 0.01902 is under the "
                                                     "worst kept view's 0.020259; docs/wip/known-issues.md")),
    (0.03, False)])
def test_z13d_2_chain_kept_or_dropped_whole(w, keep):
    t = _l_plan(L.make_grid(L.l_points()), w)
    rungs = [v for v in t["views"] if v.get("chain")]
    kept = [v for v in rungs if v.get("order")]
    assert len(rungs) >= 4
    assert len(kept) in (0, len(rungs)), f"rungs pruned one by one: kept {sorted(v['rung'] for v in kept)}"
    rep = t["wave"]["prune"]["chains"]
    c = rep["chains"][0]
    assert c["views"] == len(rungs) and c["goal_views"] >= 1
    assert c["kept"] == (c["per_view_w"] > rep["worst_view_w"]) == keep
    assert bool(kept) == keep
