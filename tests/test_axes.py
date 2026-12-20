"""S6 axes (spec §3): Atlas Y-up ↔ Blender Z-up, round trip, +Y → +Z, cameras keep their local axes."""
import math

import numpy as np

from gigasplat.blender.axes import A4, camera_to_blender, from_blender, matrix_from_blender, matrix_to_blender, to_blender
from gigasplat.geometry.camera import Camera, look_at


def test_round_trip_points_and_matrices():
    rng = np.random.default_rng(0)
    p = rng.normal(size=(100, 3)) * 50
    assert np.allclose(from_blender(to_blender(p)), p)
    assert np.allclose(to_blender(from_blender(p)), p)
    m = look_at([1, 2, 3], [4, -1, 0])
    assert np.allclose(matrix_from_blender(matrix_to_blender(m)), m)


def test_up_is_up_and_right_handed():
    assert np.allclose(to_blender([0, 1, 0]), [0, 0, 1])  # Atlas up → Blender up
    assert np.allclose(to_blender([1, 0, 0]), [1, 0, 0])
    assert np.allclose(to_blender([0, 0, 1]), [0, -1, 0])  # Atlas +Z (towards the default viewer) → Blender −Y
    assert np.allclose(to_blender([2, 3, 4]), [2, -4, 3])
    assert math.isclose(np.linalg.det(A4[:3, :3]), 1.0)
    # matrices transform like points
    m = look_at([1, 2, 3], [4, -1, 0])
    assert np.allclose(matrix_to_blender(m)[:3, 3], to_blender(m[:3, 3]))


def test_camera_to_blender():
    cam = Camera.from_hfov("L1-00001", 1, np.eye(4), 60.0, 1280, 720)
    d = camera_to_blender(cam)
    assert np.allclose(d["matrix"], A4)
    view = np.asarray(d["matrix"]) @ [0, 0, -1, 0]  # the Blender camera looks along its local −Z
    assert np.allclose(view[:3], to_blender([0, 0, -1])) and np.allclose(view[:3], [0, 1, 0])
    assert math.isclose(d["lens_mm"], cam.fx * 36.0 / 1280)
    assert math.isclose(2 * math.degrees(math.atan(36.0 / 2 / d["lens_mm"])), 60.0)
    assert d["shift_x"] == 0 and d["shift_y"] == 0
    off = Camera("L1-00002", 1, np.eye(4), cam.fx, cam.fy, 640 + 64, 360 - 32, 1280, 720)
    d2 = camera_to_blender(off)
    assert math.isclose(d2["shift_x"], -0.05) and math.isclose(d2["shift_y"], -0.025)
