"""Tilted-plane fixture for the depth tests (spec §7, S2 ``test_render``, S6 ``test_blender``).

Camera at the origin with identity c2w (``rub``: looks −Z), hfov 60°, square image. The plane passes through
(0, 0, −distance) with normal (0, sin t, cos t): tilted by ``tilt_deg`` about the camera x axis, its top recedes.
Flat red splats on a square grid cover the whole view.
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat.geometry.camera import Camera
from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.splats import Splats


def plane_camera(size_px: int = 128, hfov_deg: float = 60.0) -> Camera:
    return Camera.from_hfov("L0-00000", 0, np.eye(4), hfov_deg, size_px, size_px)


def plane_normal(tilt_deg: float = 30.0) -> np.ndarray:
    t = math.radians(tilt_deg)
    return np.array([0.0, math.sin(t), math.cos(t)])


def analytic_depth(cam: Camera, i, j, distance: float = 2.0, tilt_deg: float = 30.0):
    """z-depth of the plane at the centre of pixel (i, j) (column, row)."""
    ray = cam.pixel_rays(np.asarray(i) + 0.5, np.asarray(j) + 0.5)  # camera frame, z = −1
    n = plane_normal(tilt_deg)
    return (-distance * n[2]) / (ray @ n)


def tilted_plane(distance: float = 2.0, tilt_deg: float = 30.0, spacing: float = 0.015, sigma: float = 0.004,
                 rgb=(1.0, 0.0, 0.0), extent=((-2.0, 2.0), (-1.2, 2.2))) -> Splats:
    """Grid splats on the plane; ``extent`` = (along x, along the in-plane up axis) in metres from (0, 0, −d)."""
    t = math.radians(tilt_deg)
    n = plane_normal(tilt_deg)
    ux = np.array([1.0, 0.0, 0.0])
    vy = np.array([0.0, math.cos(t), -math.sin(t)])
    a = np.arange(extent[0][0], extent[0][1] + 1e-9, spacing)
    b = np.arange(extent[1][0], extent[1][1] + 1e-9, spacing)
    aa, bb = np.meshgrid(a, b, indexing="xy")
    pos = np.array([0.0, 0.0, -distance]) + aa.reshape(-1, 1) * ux + bb.reshape(-1, 1) * vy
    rot = np.stack([ux, vy, n], axis=1)
    quat = np.repeat(matrix_to_quat_wxyz(rot), len(pos), axis=0)
    scale = np.tile([sigma, sigma, sigma / 10.0], (len(pos), 1))
    return Splats.from_linear(pos, scale, quat, 0.9, np.tile(rgb, (len(pos), 1)))
