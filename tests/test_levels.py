"""S4a levels (spec §4.3): membership, targets and level count on a two-sample case; achieved GSD median."""
import numpy as np
import pytest

from gigasplat.plan.gsd import view_gsd_m
from gigasplat.plan.levels import (PlanParams, achieved_gsd, counts, in_level, l0_achieved_gsd, level_target,
                                   n_levels)

G = np.array([0.001, 0.001])  # field target, m/px
A = np.array([0.008, 0.003])  # achieved by L0, m/px (ratios 8 and 3)


def test_two_sample_membership():
    assert in_level(G, A, 1).tolist() == [True, True]  # 8 > 1.001, 3 > 1.001
    assert in_level(G, A, 2).tolist() == [True, True]  # 4, 1.5
    assert in_level(G, A, 3).tolist() == [True, False]  # 2, 0.75
    assert in_level(G, A, 4).tolist() == [False, False]  # 8/8 = 1 is not > 1.001
    with pytest.raises(ValueError):
        in_level(G, A, 0)


def test_two_sample_targets_and_count():
    np.testing.assert_allclose(level_target(G, A, 1), [0.004, 0.0015])
    np.testing.assert_allclose(level_target(G, A, 2), [0.002, 0.001])
    np.testing.assert_allclose(level_target(G, A, 3), [0.001, 0.001])
    assert n_levels(G, A, 6) == 3  # ceil(log2 8)
    assert n_levels(G[1:], A[1:], 6) == 2  # ceil(log2 3)
    assert n_levels(G, A, 2) == 2  # max_levels caps
    assert n_levels([0.001], [0.001], 6) == 0  # already at target
    # within 0.1 % above a power of two: the 1.001 tolerance of membership, no empty level
    assert n_levels([0.001], [0.0020005], 6) == 1 and not in_level([0.001], [0.0020005], 2)[0]


def test_counting_view():
    assert counts([0.00125, 0.0012501], [0.001, 0.001]).tolist() == [True, False]


def test_achieved_median_and_l0_fallback():
    p = PlanParams()
    pos = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0]])
    centres = np.array([[10.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 40.0], [0.0, 0.0, 15.0]])
    ach = achieved_gsd([0, 1, 2], [0, 0, 0], centres, pos, p)
    assert ach[0] == pytest.approx(view_gsd_m(20.0, 60.0, 1280))  # median of 10, 20, 40
    assert np.isnan(ach[1])
    even = achieved_gsd([0, 1], [0, 0], centres, pos, p)
    assert even[0] == pytest.approx(view_gsd_m(15.0, 60.0, 1280))
    l0 = l0_achieved_gsd([0, 1, 2], [0, 0, 0], centres, pos, p)
    assert l0[0] == ach[0]
    assert l0[1] == pytest.approx(view_gsd_m(90.0, 60.0, 1280))  # nearest centre (10, 0, 0), no visibility
    p2 = PlanParams(factor=2.0)
    assert achieved_gsd([0], [0], centres, pos, p2)[0] == pytest.approx(2 * view_gsd_m(10.0, 60.0, 1280))
