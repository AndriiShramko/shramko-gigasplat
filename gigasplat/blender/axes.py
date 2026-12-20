"""Atlas world (Y-up) ↔ Blender world (Z-up), spec §3: ``to_blender(x, y, z) = (x, −z, y)`` and its inverse.

Used only in the Blender bridge. The camera's local axes need no change: our ``rub`` camera looks −Z with +Y up, and so
does a Blender camera, so a c2w goes over as ``A4 @ c2w``. Numpy only (this module is also imported inside Blender).
"""
from __future__ import annotations

import numpy as np

A = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])  # p_blender = A @ p_atlas (rotation +90° about X)
A4 = np.eye(4)
A4[:3, :3] = A

SENSOR_MM = 36.0


def to_blender(p) -> np.ndarray:
    """(x, y, z) Atlas → (x, −z, y) Blender; works on (3,) and (N, 3)."""
    p = np.asarray(p, dtype=np.float64)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], axis=-1)


def from_blender(p) -> np.ndarray:
    """(x, y, z) Blender → (x, z, −y) Atlas."""
    p = np.asarray(p, dtype=np.float64)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


def matrix_to_blender(m) -> np.ndarray:
    """A 4×4 object-to-world (or c2w) matrix in the Atlas world → the same object in the Blender world."""
    return A4 @ np.asarray(m, dtype=np.float64)


def matrix_from_blender(m) -> np.ndarray:
    return A4.T @ np.asarray(m, dtype=np.float64)


def camera_to_blender(cam) -> dict:
    """Blender camera settings for a ``geometry.camera.Camera``: horizontal sensor fit (36 mm), lens from fx, the
    principal point as lens shift (units of the larger image side; +shift_x moves the view right, so cx moves left)."""
    if abs(cam.fx - cam.fy) > 1e-6 * cam.fx:
        raise ValueError(f"{cam.id}: fx != fy is not supported by the Blender bridge")
    big = float(max(cam.width, cam.height))
    return {"id": cam.id, "level": int(cam.level), "matrix": matrix_to_blender(cam.c2w).tolist(),
            "width": int(cam.width), "height": int(cam.height), "sensor_mm": SENSOR_MM,
            "lens_mm": float(cam.fx) * SENSOR_MM / cam.width,
            "shift_x": (cam.width / 2.0 - float(cam.cx)) / big, "shift_y": (float(cam.cy) - cam.height / 2.0) / big}
