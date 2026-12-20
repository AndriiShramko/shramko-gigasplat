"""Levels (spec §4.3) and the planner parameters taken from a scene.

View GSD ``g_c(x)`` is in ``plan.gsd``. Achieved GSD of a level ``G_ach(x)`` = median g_c over the level's cameras that
see x; for L0 a sample no camera sees uses the nearest L0 camera centre without visibility. Level target
``G_l(x) = max(G(x), G_ach_L0(x)/2^l)``; x is in level l ≥ 1 iff ``G_ach_L0(x)/2^(l−1) > 1.001·G(x)``. A view counts
for x at level l only if ``g_c(x) ≤ 1.25·G_l(x)``. All GSD values here are metres per pixel.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from gigasplat.plan.gsd import pair_gsd_m, view_gsd_m

LEVEL_TOL = 1.001
COUNT_FACTOR = 1.25


@dataclass(frozen=True)
class PlanParams:
    hfov_deg: float = 60.0
    width: int = 1280
    height: int = 720
    overlap: float = 0.6
    min_views: int = 3
    side_angle_deg: float = 25.0
    max_levels: int = 6
    factor: float = 1.0  # metres per world unit
    water_y: float | None = None  # world
    keep_out: tuple = ()  # ((min xyz), (max xyz)) world boxes
    camera_y_range: tuple | None = None  # (min, max) world

    @classmethod
    def from_scene(cls, scene) -> "PlanParams":
        yr = scene.plan.camera_y_range_m
        return cls(float(scene.camera.hfov_deg), int(scene.camera.width), int(scene.camera.height),
                   float(scene.plan.overlap), int(scene.plan.min_views), float(scene.plan.side_angle_deg),
                   int(scene.plan.max_levels), float(scene.metres_per_unit), scene.water_plane_y_m,
                   tuple((tuple(k.box_min_m), tuple(k.box_max_m)) for k in scene.keep_out),
                   tuple(yr) if yr is not None else None)


def group_median(groups, values, n: int) -> np.ndarray:
    """Median of ``values`` per group id 0 … n−1; NaN for empty groups."""
    groups, values = np.asarray(groups, np.int64), np.asarray(values, np.float64)
    out = np.full(n, np.nan)
    if not len(groups):
        return out
    order = np.lexsort((values, groups))
    g, v = groups[order], values[order]
    ids = np.arange(n)
    start, end = np.searchsorted(g, ids, "left"), np.searchsorted(g, ids, "right")
    cnt = end - start
    has = cnt > 0
    out[has] = 0.5 * (v[start[has] + (cnt[has] - 1) // 2] + v[start[has] + cnt[has] // 2])
    return out


def achieved_gsd(cam_idx, sample_idx, centres, pos, params: PlanParams) -> np.ndarray:
    """``G_ach(x)`` (m/px) per sample: median g_c over the cameras that see it (pairs from ``visible_pairs``)."""
    centres, pos = np.asarray(centres, np.float64).reshape(-1, 3), np.asarray(pos, np.float64).reshape(-1, 3)
    cam_idx, sample_idx = np.asarray(cam_idx, np.int64), np.asarray(sample_idx, np.int64)
    g = pair_gsd_m(centres[cam_idx], pos[sample_idx], params.hfov_deg, params.width, params.factor)
    return group_median(sample_idx, g, len(pos))


def l0_achieved_gsd(cam_idx, sample_idx, centres, pos, params: PlanParams) -> np.ndarray:
    """L0 achieved GSD: as ``achieved_gsd``; a sample no L0 camera sees uses the nearest L0 centre (no visibility)."""
    centres, pos = np.asarray(centres, np.float64).reshape(-1, 3), np.asarray(pos, np.float64).reshape(-1, 3)
    out = achieved_gsd(cam_idx, sample_idx, centres, pos, params)
    miss = np.isnan(out)
    if miss.any():
        uniq = np.unique(centres, axis=0)
        d = np.min(np.linalg.norm(pos[miss][:, None, :] - uniq[None], axis=2), axis=1)
        out[miss] = view_gsd_m(d, params.hfov_deg, params.width, params.factor)
    return out


def level_target(g_m, g_ach_l0_m, level: int) -> np.ndarray:
    """``G_l(x) = max(G(x), G_ach_L0(x)/2^l)``."""
    return np.maximum(np.asarray(g_m, np.float64), np.asarray(g_ach_l0_m, np.float64) / 2.0 ** level)


def in_level(g_m, g_ach_l0_m, level: int) -> np.ndarray:
    """x is in level l ≥ 1 iff ``G_ach_L0(x)/2^(l−1) > 1.001·G(x)``."""
    if level < 1:
        raise ValueError("levels start at 1")
    return np.asarray(g_ach_l0_m, np.float64) / 2.0 ** (level - 1) > LEVEL_TOL * np.asarray(g_m, np.float64)


def n_levels(g_m, g_ach_l0_m, max_levels: int) -> int:
    """``min(max_levels, max_x ceil(log2(G_ach_L0/G)))`` with the 1.001 tolerance of ``in_level`` applied to the
    ratio, so the last level is never empty (a ratio within 0.1 % above a power of two adds no level)."""
    ratio = np.asarray(g_ach_l0_m, np.float64) / np.asarray(g_m, np.float64)
    if not ratio.size:
        return 0
    worst = float(np.max(ratio))
    if not worst > LEVEL_TOL:
        return 0
    return int(min(max_levels, math.ceil(math.log2(worst / LEVEL_TOL))))


def counts(g_c_m, g_l_m) -> np.ndarray:
    """A view counts for x at level l only if ``g_c(x) ≤ 1.25·G_l(x)``."""
    return np.asarray(g_c_m, np.float64) <= COUNT_FACTOR * np.asarray(g_l_m, np.float64)
