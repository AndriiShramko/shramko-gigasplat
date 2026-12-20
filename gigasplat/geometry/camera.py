"""Pinhole camera (spec §3, §5 `Camera`): c2w 4×4 float64 in ``rub`` (looks −Z, up +Y), intrinsics from hfov.

``fx = fy = W / (2·tan(hfov/2))``, ``cx = W/2``, ``cy = H/2``. Pixel (i, j) spans [i, i+1) × [j, j+1); its centre is
(i + 0.5, j + 0.5); image rows go down. Depth is z along the optical axis (positive in front).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

_ID = re.compile(r"^L(\d+)-(\d{5})$")


def camera_id(level: int, n: int) -> str:
    return f"L{level}-{n:05d}"


def look_at(eye, target, up=(0.0, 1.0, 0.0)) -> np.ndarray:
    """c2w (rub) at ``eye`` looking at ``target``; ``up`` is a hint (+Z is used when it is parallel to the view)."""
    eye, target = np.asarray(eye, float), np.asarray(target, float)
    fwd = target - eye
    fwd /= np.linalg.norm(fwd)
    up = np.asarray(up, float)
    if abs(np.dot(fwd, up / np.linalg.norm(up))) > 0.99:
        up = np.array([0.0, 0.0, 1.0])
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    true_up = np.cross(right, fwd)
    c2w = np.eye(4)
    c2w[:3, 0], c2w[:3, 1], c2w[:3, 2], c2w[:3, 3] = right, true_up, -fwd, eye
    return c2w


@dataclass
class Camera:
    id: str
    level: int
    c2w: np.ndarray
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    def __post_init__(self):
        self.c2w = np.asarray(self.c2w, dtype=np.float64)
        if self.c2w.shape != (4, 4):
            raise ValueError("c2w must be 4×4")
        m = _ID.match(self.id)
        if not m or int(m.group(1)) != self.level:
            raise ValueError(f"camera id {self.id!r} must be L{self.level}-nnnnn")

    @classmethod
    def from_hfov(cls, id: str, level: int, c2w, hfov_deg: float, width: int, height: int) -> "Camera":
        f = width / (2.0 * math.tan(math.radians(hfov_deg) / 2.0))
        return cls(id, level, c2w, f, f, width / 2.0, height / 2.0, int(width), int(height))

    @property
    def centre(self) -> np.ndarray:
        return self.c2w[:3, 3].copy()

    @property
    def hfov_deg(self) -> float:
        return math.degrees(2.0 * math.atan(self.width / (2.0 * self.fx)))

    def world_to_cam(self, points) -> np.ndarray:
        p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        r, t = self.c2w[:3, :3], self.c2w[:3, 3]
        return (p - t) @ r

    def project(self, points):
        """World points -> (u, v, z): pixel coordinates (continuous) and z-depth; z <= 0 means behind."""
        pc = self.world_to_cam(points)
        z = -pc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = self.cx + self.fx * pc[:, 0] / z
            v = self.cy - self.fy * pc[:, 1] / z
        return u, v, z

    def pixel_rays(self, u, v) -> np.ndarray:
        """Unit-z camera-frame directions (x, y, −1) for pixel coordinates; z-depth d gives the point d·ray."""
        u, v = np.asarray(u, float), np.asarray(v, float)
        return np.stack([(u - self.cx) / self.fx, -(v - self.cy) / self.fy, -np.ones_like(u)], axis=-1)
