"""S2 synthetic canal (spec §4.1): areas, splat count, nothing below the water, splat shape, input camera."""
import math

import numpy as np
import pytest

from gigasplat.examples import synthetic_canal as canal
from gigasplat.geometry.camera import look_at
from gigasplat.geometry.normals import splat_normals


def test_part_areas_are_the_spec_table():
    areas = canal.part_areas()
    assert areas == {"water": 3984.0, "walls": 1600.0, "banks": 7880.0, "boat": 36.0, "tombs": 520.0}
    assert sum(areas.values()) == canal.VISIBLE_AREA_M2 == 14_020.0


def test_splat_count_matches_area_and_nothing_below_water():
    s, labels = canal.make_canal(density_per_m2=2.0, labels=True)
    assert abs(len(s) / 2.0 - 14_020) / 14_020 < 0.01
    assert s.pos[:, 1].min() >= 0.0
    assert math.isclose(s.pos[:, 1].max(), 6.0)  # tomb tops
    walls = s.pos[labels == "walls"]
    assert walls[:, 1].max() <= 4.0 and np.isin(np.abs(walls[:, 2]), [10.0]).all()


def test_splat_shape_and_face_normals():
    s, labels = canal.make_canal(density_per_m2=2.0, labels=True)
    sigma = 1 / math.sqrt(2.0)
    assert np.allclose(s.scale_lin(), [sigma, sigma, sigma / 10], rtol=1e-6)
    assert np.allclose(s.opacity_lin(), 0.9, atol=1e-6)
    n, iso = splat_normals(s.quat, s.log_scale)
    assert not iso.any()
    wall_pos = s.pos[:, 2] == 10.0
    assert np.allclose(n[(labels == "walls") & wall_pos], [0, 0, -1], atol=1e-6)  # faces the canal
    assert np.allclose(n[labels == "water"], [0, 1, 0], atol=1e-6)


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_seeded_and_panel_colour():
    a, b = canal.make_canal(2.0), canal.make_canal(2.0)
    assert np.array_equal(a.pos, b.pos)
    s = canal.make_canal(200.0)
    on = (s.pos[:, 2] == -1.0) & (s.pos[:, 0] > 23.3) & (s.pos[:, 0] < 24.7) & (s.pos[:, 1] > 0.5) & (s.pos[:, 1] < 0.7)
    assert on.sum() > 10
    rgb = 0.5 + 0.28209479 * s.f_dc[on]
    assert np.allclose(rgb, canal.COLOURS["panel"], atol=1e-5)


def test_input_camera_looks_plus_x():
    cam = canal.input_camera()
    assert cam.id == "L0-00000" and (cam.width, cam.height) == (1280, 720)
    assert np.allclose(cam.c2w[:3, 2], [-1, 0, 0], atol=1e-4)  # rub: forward = −Z column
    assert np.allclose(cam.c2w, look_at((-5, 3, 0), (10, 3, 0)), atol=1e-4)
    assert math.isclose(cam.fx, 1280 / (2 * math.tan(math.radians(30))))
    u, v, z = cam.project([[10, 3, 0]])
    assert np.allclose([u[0], v[0], z[0]], [640, 360, 15])
