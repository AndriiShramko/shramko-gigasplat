"""S4a view GSD (spec §4.3, §4.4): hand values, d <-> GSD round trip, agreement with the camera's fx."""
import math

import numpy as np
import pytest

from gigasplat.geometry.camera import Camera, look_at
from gigasplat.plan.gsd import distance_for_gsd, pair_gsd_m, view_gsd_m


def test_hand_values():
    # 60°, 1280 px, 10 m: 2·10·tan(30°)/1280 = 9.0211 mm per pixel
    assert view_gsd_m(10.0, 60.0, 1280) == pytest.approx(0.0090210970, abs=1e-9)
    # 2 mm per pixel at 60°/1280: d = 0.002·1280/(2·tan 30°) = 2.217025 m
    assert distance_for_gsd(0.002, 60.0, 1280) == pytest.approx(2.2170250, abs=1e-6)
    # 90°, 528 px, 4 m: 2·4·1/528
    assert view_gsd_m(4.0, 90.0, 528) == pytest.approx(8.0 / 528, rel=1e-12)


def test_round_trip_and_factor():
    g = np.array([0.0005, 0.002, 0.0135, 0.5])
    for hfov in (40.0, 60.0, 90.0):
        for width in (528, 960, 1280):
            for factor in (1.0, 2.5):
                d = distance_for_gsd(g, hfov, width, factor)
                np.testing.assert_allclose(view_gsd_m(d, hfov, width, factor), g, rtol=1e-12)
    # one world unit = 2 m: the same GSD needs half the world distance
    assert distance_for_gsd(0.002, 60.0, 1280, 2.0) == pytest.approx(distance_for_gsd(0.002, 60.0, 1280) / 2)


def test_matches_camera_focal_length():
    for hfov, width, height in ((60.0, 1280, 720), (75.0, 960, 720)):
        cam = Camera.from_hfov("L1-00000", 1, look_at((0.0, 0.0, 5.0), (0.0, 0.0, 0.0)), hfov, width, height)
        assert view_gsd_m(5.0, hfov, width) == pytest.approx(5.0 / cam.fx, rel=1e-12)
        assert pair_gsd_m([[0.0, 0.0, 5.0]], [[0.0, 0.0, 0.0]], hfov, width)[0] == pytest.approx(5.0 / cam.fx)
        # one pixel step at the image centre spans exactly that GSD on a fronto-parallel plane at z = 5
        p = 5.0 * cam.pixel_rays([cam.cx + 1.0], [cam.cy])[0] @ cam.c2w[:3, :3].T + cam.centre
        q = 5.0 * cam.pixel_rays([cam.cx], [cam.cy])[0] @ cam.c2w[:3, :3].T + cam.centre
        assert np.linalg.norm(p - q) == pytest.approx(view_gsd_m(5.0, hfov, width), rel=1e-9)
    assert math.isclose(view_gsd_m(0.0, 60.0, 1280), 0.0)
