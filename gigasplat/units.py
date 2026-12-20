"""The only place that converts units (spec §0 Units, D18).

Code works in world units, seconds and credits. One world unit = ``factor`` metres, where
``factor`` = ``scale_hint.factor`` (metres per world unit, default 1.0, UNVERIFIED U1).
User-facing GSD is millimetres per pixel; internal GSD is world units per pixel.
"""
from __future__ import annotations

import math
from typing import Sequence

MM_PER_M = 1000.0


def _check_factor(factor: float) -> float:
    if not (factor > 0 and math.isfinite(factor)):
        raise ValueError(f"scale factor must be a positive finite number, got {factor!r}")
    return float(factor)


def m_to_world(metres, factor: float = 1.0):
    """Metres -> world units (world = metres / factor)."""
    return metres / _check_factor(factor)


def world_to_m(world, factor: float = 1.0):
    """World units -> metres (metres = world * factor)."""
    return world * _check_factor(factor)


def mm_to_world(mm, factor: float = 1.0):
    """Millimetres (or mm per pixel) -> world units (or world units per pixel)."""
    return mm / MM_PER_M / _check_factor(factor)


def world_to_mm(world, factor: float = 1.0):
    """World units (or world units per pixel) -> millimetres (or mm per pixel)."""
    return world * _check_factor(factor) * MM_PER_M


# GSD names for readability at call sites; same maths as the length conversions.
gsd_mm_to_world = mm_to_world
gsd_world_to_mm = world_to_mm


def mm_to_m(mm):
    return mm / MM_PER_M


def m_to_mm(metres):
    return metres * MM_PER_M


def factor_from_points(p1: Sequence[float], p2: Sequence[float], length_m: float) -> float:
    """``scale_hint.points`` + ``length_m`` -> factor (metres per world unit)."""
    d = math.dist(p1, p2)
    if d <= 0:
        raise ValueError("scale_hint.points must be distinct")
    if not length_m > 0:
        raise ValueError("scale_hint.length_m must be > 0")
    return float(length_m) / d


def credits_to_usd(credits: float, credits_per_usd: float = 1000.0) -> float:
    """Atlas credits -> USD (1000 credits = $1, ``worldlabs_api.json`` ``credits_per_usd``)."""
    return credits / credits_per_usd
