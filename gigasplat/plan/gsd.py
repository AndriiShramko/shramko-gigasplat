"""View GSD (spec §4.3, §4.4).

``g_c(x) = 2·|c − x|·tan(hfov/2)/W`` metres per pixel for a camera at distance |c − x|; the inverse, the distance that
gives GSD G, is ``d = G·W/(2·tan(hfov/2))``. The same as ``dist/fx`` with ``fx = W/(2·tan(hfov/2))`` (spec §3).
Distances are in world units and converted to metres with ``gigasplat.units``.
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat import units


def half_tan(hfov_deg: float) -> float:
    """tan(hfov/2)."""
    return math.tan(math.radians(hfov_deg) / 2.0)


def view_gsd_m(dist_world, hfov_deg: float, width: int, factor: float = 1.0):
    """Metres per pixel seen by a camera at distance ``dist_world`` (world units)."""
    return 2.0 * units.world_to_m(np.asarray(dist_world, np.float64), factor) * half_tan(hfov_deg) / width


def distance_for_gsd(gsd_m, hfov_deg: float, width: int, factor: float = 1.0):
    """World distance at which a camera sees ``gsd_m`` metres per pixel."""
    return units.m_to_world(np.asarray(gsd_m, np.float64) * width / (2.0 * half_tan(hfov_deg)), factor)


def pair_gsd_m(centres, points, hfov_deg: float, width: int, factor: float = 1.0):
    """g_c for matching rows of camera centres and points (both world)."""
    d = np.linalg.norm(np.asarray(centres, np.float64) - np.asarray(points, np.float64), axis=-1)
    return view_gsd_m(d, hfov_deg, width, factor)
