"""S5a (spec §3 Pose IO): Atlas CoordinateFrame <-> internal rub c2w, quaternions x y z w on the wire.

Doc examples (docs/research/04-atlas-schemas-and-conventions.md): a 30° right turn in the Y-up rub world is
[0, -0.2588, 0, 0.9659]; the rdf camera at [0, 1.6, 4] with q [0, 0, 0, 1] is the rub q ±[1, 0, 0, 0] at the same
position. The random round trip also rotates vectors with an independent x y z w Hamilton formula."""
import math

import numpy as np

from gigasplat.api import convert
from gigasplat.examples.synthetic_canal import input_camera
from gigasplat.geometry.camera import look_at
from gigasplat.geometry.normals import quat_wxyz_to_matrix


def test_doc_30_degree_right_turn():
    a = math.radians(30)
    c2w = look_at([0, 1.6, 0], [math.sin(a), 1.6, -math.cos(a)])
    frame = convert.c2w_to_frame(c2w)
    np.testing.assert_allclose(frame.quaternion, [0, -0.2588, 0, 0.9659], atol=1e-4)
    assert frame.coordinateSystem == "rub"
    np.testing.assert_allclose(convert.frame_to_c2w(frame), c2w, atol=1e-12)


def test_doc_rdf_camera_becomes_rub():
    c2w = convert.frame_to_c2w({"position": [0, 1.6, 4], "quaternion": [0, 0, 0, 1], "coordinateSystem": "rdf"})
    np.testing.assert_allclose(c2w[:3, 3], [0, 1.6, 4])
    q = np.asarray(convert.c2w_to_frame(c2w).quaternion)
    assert abs(abs(q @ [1, 0, 0, 0]) - 1) < 1e-9
    np.testing.assert_allclose(-c2w[:3, 2], [0, 0, 1], atol=1e-12)  # rdf looks along +Z: the rub view is −Z_cam


def _rotate_xyzw(q, v):
    """v' = v + 2w (u×v) + 2 u×(u×v), u = (x, y, z): independent of every helper under test."""
    u, w = np.asarray(q[:3]), q[3]
    t = 2 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def test_random_round_trip_in_xyzw_order():
    rng = np.random.default_rng(5)
    for _ in range(50):
        r = quat_wxyz_to_matrix(rng.normal(size=4))[0]
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = r, rng.normal(size=3) * 10
        frame = convert.c2w_to_frame(c2w)
        np.testing.assert_allclose(convert.frame_to_c2w(frame), c2w, atol=1e-9)
        v = rng.normal(size=3)
        np.testing.assert_allclose(_rotate_xyzw(frame.quaternion, v), r @ v, atol=1e-9)
        assert frame.quaternion[3] >= 0
    q = np.array([[0.1, 0.2, 0.3, 0.4]])
    np.testing.assert_array_equal(convert.wxyz_to_xyzw(q), [[0.2, 0.3, 0.4, 0.1]])
    np.testing.assert_array_equal(convert.xyzw_to_wxyz(convert.wxyz_to_xyzw(q)), q)


def test_camera_pinhole_round_trip_and_roi():
    cam = input_camera()
    pc = convert.camera_to_pinhole(cam)
    assert (pc.intrinsics.width, pc.intrinsics.height) == (cam.width, cam.height)
    back = convert.pinhole_to_camera(pc.model_dump(mode="json"), cam.id, cam.level)
    np.testing.assert_allclose(back.c2w, cam.c2w, atol=1e-12)
    assert (back.fx, back.fy, back.cx, back.cy) == (cam.fx, cam.fy, cam.cx, cam.cy)
    s = math.sin(math.radians(22.5))
    roi = {"frame": {"position": [10, 0, 0], "quaternion": [0, s, 0, math.cos(math.radians(22.5))]},
           "halfExtents": [2, 1, 0.5]}  # 45° about +Y
    d = np.array([math.cos(math.radians(45)), 0, -math.sin(math.radians(45))])  # local +X in world
    pts = np.array([[10, 0, 0], 10 * np.eye(3)[0] + 1.9 * d, 10 * np.eye(3)[0] + 2.1 * d, [10, 1.1, 0]])
    np.testing.assert_array_equal(convert.roi_contains(roi, pts), [True, True, False, False])
