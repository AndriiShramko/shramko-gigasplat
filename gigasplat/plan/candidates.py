"""Candidate cameras of a level (spec §4.4).

Level-l samples are thinned to one per cell of edge ``(1 − overlap)·G_l·W`` (lowest sample id wins). The edge varies
with G_l, so it is rounded down to a power of two in metres and each power has its own grid from the world origin.
Per kept sample: ``d = G_l·W/(2·tan(hfov/2))`` and 5 directions, n and n tilted ±side_angle about each tangent axis
(t0 = normalise(Y − (Y·n)n), X instead of Y when |n·Y| > 0.99; t1 = n × t0); the camera sits at x + d·dir and looks at
the sample, up hint +Y (+Z when |dir·Y| > 0.99). A centre is rejected in or within v of an occupied voxel, below
``water_plane_y_m + 0.1 m``, inside a ``keep_out`` box, or outside ``plan.camera_y_range_m``.
Candidate id = row index (kept samples by ascending sample id, then direction 0 … 4).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from gigasplat import units
from gigasplat.geometry.camera import Camera, camera_id
from gigasplat.geometry.proxy import cell_index, pack_keys
from gigasplat.plan.gsd import distance_for_gsd
from gigasplat.plan.levels import PlanParams

WATER_CLEARANCE_M = 0.1
N_DIRECTIONS = 5
_Y = np.array([0.0, 1.0, 0.0])
_X = np.array([1.0, 0.0, 0.0])


def tangent_frame(normal):
    """N×3 unit normals -> (t0, t1): t0 = normalise(Y − (Y·n)n) (X when |n·Y| > 0.99), t1 = n × t0."""
    n = np.asarray(normal, np.float64).reshape(-1, 3)
    ref = np.where((np.abs(n @ _Y) > 0.99)[:, None], _X, _Y)
    t0 = ref - np.sum(ref * n, axis=1, keepdims=True) * n
    t0 /= np.linalg.norm(t0, axis=1, keepdims=True)
    return t0, np.cross(n, t0)


def look_at_many(eye, target) -> np.ndarray:
    """Vectorised ``geometry.camera.look_at``: M×4×4 c2w (rub) at ``eye`` looking at ``target``, up hint +Y (+Z when
    the view is within 0.99 of vertical)."""
    eye, target = np.asarray(eye, np.float64).reshape(-1, 3), np.asarray(target, np.float64).reshape(-1, 3)
    fwd = target - eye
    fwd /= np.linalg.norm(fwd, axis=1, keepdims=True)
    up = np.where((np.abs(fwd @ _Y) > 0.99)[:, None], np.array([0.0, 0.0, 1.0]), _Y)
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right, axis=1, keepdims=True)
    c2w = np.zeros((len(eye), 4, 4))
    c2w[:, :3, 0], c2w[:, :3, 1], c2w[:, :3, 2], c2w[:, :3, 3] = right, np.cross(right, fwd), -fwd, eye
    c2w[:, 3, 3] = 1.0
    return c2w


def thin(pos, ids, edge_m, factor: float = 1.0) -> np.ndarray:
    """Bool mask: one sample per cell (lowest id wins); cell edge = ``edge_m`` rounded down to a power of two."""
    pos, ids = np.asarray(pos, np.float64).reshape(-1, 3), np.asarray(ids, np.int64)
    power = np.floor(np.log2(np.asarray(edge_m, np.float64)) + 1e-9).astype(np.int64)
    keep = np.zeros(len(pos), bool)
    for p in np.unique(power):
        sel = np.nonzero(power == p)[0]
        edge_world = units.m_to_world(2.0 ** float(p), factor)
        keys = pack_keys(cell_index(pos[sel], np.zeros(3), edge_world))
        order = np.lexsort((ids[sel], keys))
        first = np.ones(len(order), bool)
        first[1:] = keys[order][1:] != keys[order][:-1]
        keep[sel[order[first]]] = True
    return keep


@dataclass
class Candidates:
    c2w: np.ndarray  # M×4×4 rub
    sample: np.ndarray  # M, row of the proxy samples the camera was made for
    direction: np.ndarray  # M, 0 = normal, 1/2 = ±side angle about t0, 3/4 = about t1
    d: np.ndarray  # M, distance to the sample (world)
    rejected: dict = field(default_factory=dict)  # reason -> count

    def __len__(self) -> int:
        return len(self.sample)

    @property
    def centres(self) -> np.ndarray:
        return self.c2w[:, :3, 3]

    def cameras(self, rows, level: int, params: PlanParams) -> list[Camera]:
        """Cameras ``L{level}-nnnnn`` for the given candidate rows, numbered in the given order."""
        return [Camera.from_hfov(camera_id(level, n), level, self.c2w[r], params.hfov_deg, params.width,
                                 params.height) for n, r in enumerate(rows)]


def _tilt(n, axis, angle: float):
    """Rotate n about a unit axis perpendicular to it."""
    return n * math.cos(angle) + np.cross(axis, n) * math.sin(angle)


def make_candidates(proxy, idx, g_l_m, params: PlanParams, occ_near) -> Candidates:
    """Candidates for the level samples ``idx`` (rows of ``proxy``) with targets ``g_l_m`` (m/px, same order).
    ``occ_near`` is ``Occupancy.from_proxy(proxy, dilate=1)`` (in or within v of an occupied voxel)."""
    idx = np.asarray(idx, np.int64)
    g_l_m = np.asarray(g_l_m, np.float64)
    order = np.argsort(proxy.id[idx], kind="stable")
    idx, g_l_m = idx[order], g_l_m[order]
    keep = thin(proxy.pos[idx], proxy.id[idx], (1.0 - params.overlap) * g_l_m * params.width, params.factor)
    rows, g = idx[keep], g_l_m[keep]
    x, n = proxy.pos[rows], proxy.normal[rows]
    d = distance_for_gsd(g, params.hfov_deg, params.width, params.factor)
    t0, t1 = tangent_frame(n)
    a = math.radians(params.side_angle_deg)
    dirs = np.stack([n, _tilt(n, t0, a), _tilt(n, t0, -a), _tilt(n, t1, a), _tilt(n, t1, -a)], axis=1)
    centres = (x[:, None, :] + d[:, None, None] * dirs).reshape(-1, 3)
    sample = np.repeat(rows, N_DIRECTIONS)
    direction = np.tile(np.arange(N_DIRECTIONS), len(rows))
    dist = np.repeat(d, N_DIRECTIONS)

    reasons = {"occupied": occ_near.at(centres)}
    y = centres[:, 1]
    if params.water_y is not None:
        reasons["water"] = y < params.water_y + units.m_to_world(WATER_CLEARANCE_M, params.factor)
    if params.keep_out:
        ko = np.zeros(len(centres), bool)
        for lo, hi in params.keep_out:
            ko |= np.all((centres >= np.asarray(lo)) & (centres <= np.asarray(hi)), axis=1)
        reasons["keep_out"] = ko
    if params.camera_y_range is not None:
        reasons["camera_y_range"] = (y < params.camera_y_range[0]) | (y > params.camera_y_range[1])
    bad = np.zeros(len(centres), bool)
    rejected = {}
    for name, mask in reasons.items():
        rejected[name] = int(np.sum(mask & ~bad))
        bad |= mask
    ok = ~bad
    c2w = look_at_many(centres[ok], x.repeat(N_DIRECTIONS, axis=0)[ok]) if ok.any() else np.zeros((0, 4, 4))
    return Candidates(c2w, sample[ok], direction[ok], dist[ok], rejected)
