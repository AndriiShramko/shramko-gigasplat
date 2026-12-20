import math

import pytest

from gigasplat import units


def test_mm_world_with_factor():
    # factor = metres per world unit; 10 mm at factor 2 = 0.01 m = 0.005 world units
    assert units.mm_to_world(10.0, 2.0) == pytest.approx(0.005)
    assert units.world_to_mm(0.005, 2.0) == pytest.approx(10.0)
    assert units.gsd_mm_to_world(2.0, 0.5) == pytest.approx(0.004)
    assert units.gsd_world_to_mm(0.004, 0.5) == pytest.approx(2.0)


def test_m_world_with_factor():
    assert units.m_to_world(4.0, 2.0) == pytest.approx(2.0)
    assert units.world_to_m(2.0, 2.0) == pytest.approx(4.0)
    assert units.m_to_world(3.0) == 3.0  # default factor 1.0 (U1)


def test_round_trips():
    for factor in (0.1, 1.0, 3.7):
        for mm in (0.5, 2.0, 50.0, 500.0):
            assert units.world_to_mm(units.mm_to_world(mm, factor), factor) == pytest.approx(mm)
    assert units.m_to_mm(units.mm_to_m(13.5)) == pytest.approx(13.5)


def test_factor_from_points():
    assert units.factor_from_points((0, 0, 0), (3, 4, 0), 10.0) == pytest.approx(2.0)
    with pytest.raises(ValueError):
        units.factor_from_points((1, 1, 1), (1, 1, 1), 1.0)
    with pytest.raises(ValueError):
        units.factor_from_points((0, 0, 0), (1, 0, 0), 0.0)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.inf, math.nan])
def test_bad_factor(bad):
    with pytest.raises(ValueError):
        units.mm_to_world(1.0, bad)


def test_credits_to_usd():
    assert units.credits_to_usd(5000) == pytest.approx(5.0)
