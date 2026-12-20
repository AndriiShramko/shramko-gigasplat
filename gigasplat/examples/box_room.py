"""Closed box room for planner tests (S4a): splats on the six inner faces (normals facing in), [0, size] per axis;
the input camera sits at the centre and looks +X (hfov 60°, 1280×720). Splats as the synthetic canal (§4.1):
uniform seeded positions, ``scale_lin = (σ, σ, σ/10)``, σ = 1/sqrt(density), opacity 0.9."""
from __future__ import annotations

import math

import numpy as np

from gigasplat.examples.synthetic_canal import Face
from gigasplat.geometry.camera import Camera, look_at
from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.splats import Splats

ROOM_SIZE = (20.0, 8.0, 20.0)


def faces(size=ROOM_SIZE) -> list[Face]:
    out = []
    for axis in range(3):
        a, b = [k for k in range(3) if k != axis]
        out.append(Face("room", axis, 0.0, (0.0, 0.0), (size[a], size[b]), +1.0))
        out.append(Face("room", axis, float(size[axis]), (0.0, 0.0), (size[a], size[b]), -1.0))
    return out


def make_room(size=ROOM_SIZE, density_per_m2: float = 20.0, seed: int = 0) -> Splats:
    rng = np.random.default_rng(seed)
    sigma = 1.0 / math.sqrt(density_per_m2)
    pos_l, rot_l = [], []
    for f in faces(size):
        n = int(round(f.full_area() * density_per_m2))
        a, b = f.other
        p = np.empty((n, 3))
        p[:, f.axis] = f.value
        p[:, a] = rng.uniform(f.lo[0], f.hi[0], n)
        p[:, b] = rng.uniform(f.lo[1], f.hi[1], n)
        pos_l.append(p)
        rot_l.append(np.repeat(f.rotation()[None], n, axis=0))
    pos = np.concatenate(pos_l)
    scale = np.tile([sigma, sigma, sigma / 10.0], (len(pos), 1))
    return Splats.from_linear(pos, scale, matrix_to_quat_wxyz(np.concatenate(rot_l)), 0.9, (0.6, 0.6, 0.6))


def room_camera(size=ROOM_SIZE) -> Camera:
    c = np.asarray(size, np.float64) / 2.0
    return Camera.from_hfov("L0-00000", 0, look_at(c, c + [1.0, 0.0, 0.0]), 60.0, 1280, 720)
