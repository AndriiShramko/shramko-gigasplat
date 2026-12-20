"""Synthetic Egypt canal (spec §4.1): Y-up, metres, visible area 14,020 m².

Splats: ``density_per_m2`` (default 20; tests use 2) uniform random positions per face from one generator seeded
with ``seed`` (faces drawn in a fixed order; holes rejected), ``scale_lin = (σ, σ, σ/10)``, σ = 1/sqrt(density),
local z = face normal, opacity_lin 0.9, one colour per part (the inscription panel has its own colour on the boat
face z = −1). The real Egypt L0 replaces this canal after experiment E1.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from gigasplat.geometry.camera import Camera
from gigasplat.geometry.normals import matrix_to_quat_wxyz, quat_wxyz_to_matrix
from gigasplat.geometry.splats import Splats

VISIBLE_AREA_M2 = 14_020.0
PARTS = ("water", "walls", "banks", "boat", "tombs")
COLOURS = {"water": (0.15, 0.35, 0.45), "walls": (0.75, 0.62, 0.42), "banks": (0.86, 0.76, 0.55),
           "boat": (0.45, 0.28, 0.15), "panel": (0.95, 0.80, 0.20), "tombs": (0.70, 0.60, 0.45)}
WALL_HEIGHT_M = 4.0
BOAT = ((20.0, 0.0, -3.0), (28.0, 1.0, -1.0))  # min, max
PANEL = ((23.25, 0.45), (24.75, 0.75))  # x, y on the boat face z = −1
TOMB_SIZE = (3.0, 2.0, 2.0)
TOMB_X = tuple(10.0 + 20.0 * i for i in range(10))
TOMB_Z = (14.0, -14.0)
BANK_Y = 4.0


@dataclass
class Face:
    """Axis-aligned rectangle: ``axis`` constant at ``value``; ranges on the two other axes (ascending order)."""
    part: str
    axis: int
    value: float
    lo: tuple
    hi: tuple
    normal_sign: float
    holes: list = field(default_factory=list)  # [(lo_a, hi_a, lo_b, hi_b)] removed (open interior)

    @property
    def other(self):
        return [a for a in range(3) if a != self.axis]

    def full_area(self) -> float:
        return (self.hi[0] - self.lo[0]) * (self.hi[1] - self.lo[1])

    def area(self) -> float:
        return self.full_area() - sum((h[1] - h[0]) * (h[3] - h[2]) for h in self.holes)

    def rotation(self) -> np.ndarray:
        n = np.zeros(3)
        n[self.axis] = self.normal_sign
        u = np.zeros(3)
        u[self.other[0]] = 1.0
        return np.stack([u, np.cross(n, u), n], axis=1)  # columns: local x, y, z (= normal)


def _box_faces(part, lo, hi, holes_bottom=False):
    """Five faces of a box (no bottom), normals outwards."""
    faces = [Face(part, 1, hi[1], (lo[0], lo[2]), (hi[0], hi[2]), +1.0)]
    for axis, (a, b) in ((0, (1, 2)), (2, (0, 1))):
        for value, sign in ((lo[axis], -1.0), (hi[axis], +1.0)):
            faces.append(Face(part, axis, value, (lo[a], lo[b]), (hi[a], hi[b]), sign))
    return faces


def faces(wall_height: float = WALL_HEIGHT_M) -> list[Face]:
    (bx0, by0, bz0), (bx1, by1, bz1) = BOAT
    out = [Face("water", 1, 0.0, (0.0, -10.0), (200.0, 10.0), +1.0, [(bx0, bx1, bz0, bz1)])]
    out += [Face("walls", 2, 10.0, (0.0, 0.0), (200.0, wall_height), -1.0),
            Face("walls", 2, -10.0, (0.0, 0.0), (200.0, wall_height), +1.0)]
    tx, ty, tz = TOMB_SIZE
    for zc, (z0, z1) in zip(TOMB_Z, ((10.0, 30.0), (-30.0, -10.0))):
        holes = [(x - tx / 2, x + tx / 2, zc - tz / 2, zc + tz / 2) for x in TOMB_X]
        out.append(Face("banks", 1, BANK_Y, (0.0, z0), (200.0, z1), +1.0, holes))
    out += _box_faces("boat", BOAT[0], BOAT[1])
    for zc in TOMB_Z:
        for x in TOMB_X:
            out += _box_faces("tombs", (x - tx / 2, BANK_Y, zc - tz / 2), (x + tx / 2, BANK_Y + ty, zc + tz / 2))
    return out


def part_areas(wall_height: float = WALL_HEIGHT_M) -> dict[str, float]:
    areas = dict.fromkeys(PARTS, 0.0)
    for f in faces(wall_height):
        areas[f.part] += f.area()
    return areas


def make_canal(density_per_m2: float = 20.0, seed: int = 0, labels: bool = False):
    """-> Splats (and, with ``labels=True``, an array of part names per splat)."""
    rng = np.random.default_rng(seed)
    sigma = 1.0 / math.sqrt(density_per_m2)
    pos_l, rot_l, col_l, lab_l = [], [], [], []
    for f in faces():
        n = int(round(f.full_area() * density_per_m2))
        a, b = f.other
        p = np.empty((n, 3))
        p[:, f.axis] = f.value
        p[:, a] = rng.uniform(f.lo[0], f.hi[0], n)
        p[:, b] = rng.uniform(f.lo[1], f.hi[1], n)
        keep = np.ones(n, bool)
        for h in f.holes:
            keep &= ~((p[:, a] > h[0]) & (p[:, a] < h[1]) & (p[:, b] > h[2]) & (p[:, b] < h[3]))
        p = p[keep]
        col = np.tile(COLOURS[f.part], (len(p), 1))
        if f.part == "boat" and f.axis == 2 and f.value == BOAT[1][2]:
            (px0, py0), (px1, py1) = PANEL
            on = (p[:, 0] >= px0) & (p[:, 0] <= px1) & (p[:, 1] >= py0) & (p[:, 1] <= py1)
            col[on] = COLOURS["panel"]
        pos_l.append(p)
        rot_l.append(np.repeat(f.rotation()[None], len(p), axis=0))
        col_l.append(col)
        lab_l.append(np.full(len(p), f.part))
    pos = np.concatenate(pos_l)
    quat = matrix_to_quat_wxyz(np.concatenate(rot_l))
    scale = np.tile([sigma, sigma, sigma / 10.0], (len(pos), 1))
    s = Splats.from_linear(pos, scale, quat, 0.9, np.concatenate(col_l))
    return (s, np.concatenate(lab_l)) if labels else s


# Input camera (spec §4.1): position (−5, 3, 0), API quaternion [x, y, z, w] = [0, −0.70711, 0, 0.70711] in `rub`
# (looks +X), hfov 60°, 1280×720. Written here as w x y z; the API conversion itself lives only in api/convert.py.
INPUT_CAMERA_POS = (-5.0, 3.0, 0.0)
INPUT_CAMERA_QUAT_WXYZ = (0.70711, 0.0, -0.70711, 0.0)
INPUT_HFOV_DEG, INPUT_W, INPUT_H = 60.0, 1280, 720


def reduced_canal(x_max: float = 40.0, density_per_m2: float = 20.0, seed: int = 0) -> Splats:
    """The canal of ``make_canal`` cut to ``x < x_max`` (the fast test scene: the boat, the input camera, both banks
    and two pairs of tombs at x_max 40)."""
    s = make_canal(density_per_m2, seed)
    return s.take(np.nonzero(s.pos[:, 0] < x_max)[0])


def input_camera() -> Camera:
    c2w = np.eye(4)
    c2w[:3, :3] = quat_wxyz_to_matrix(INPUT_CAMERA_QUAT_WXYZ)[0]
    c2w[:3, 3] = INPUT_CAMERA_POS
    return Camera.from_hfov("L0-00000", 0, c2w, INPUT_HFOV_DEG, INPUT_W, INPUT_H)
