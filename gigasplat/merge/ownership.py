"""Ownership rules of the master (spec §5.3).

A splat of chunk C is kept only if its centre is in ``C.box``. Ownership is half-open, ``lo ≤ p < hi``, so a splat
on a face shared by two chunks of one level goes to exactly one of them (no duplicate rows). A kept splat of level l
inside the (closed) ``core_box`` of any chunk of a finer level is removed; inside that chunk's margin (its box minus
its core) its linear opacity is multiplied by ``min over such chunks of (distance outside the core / m)``: 0 at the
core edge, 1 at the box edge. The distance is the Chebyshev (L∞) distance to the core box, which is exactly m on every
face of the box (the box is the core grown by m along each axis). Weight 0 = removed. Boxes are axis-aligned (the
planner's ROIs carry the identity rotation, U7).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

IDENTITY_XYZW = np.array([0.0, 0.0, 0.0, 1.0])


@dataclass(frozen=True)
class Region:
    """One chunk's box, core and margin, axis-aligned (world units)."""

    lo: np.ndarray
    hi: np.ndarray
    core_lo: np.ndarray
    core_hi: np.ndarray
    margin: float

    @classmethod
    def from_chunk_boxes(cls, box, core_box, margin: float) -> "Region":
        for b in (box, core_box):
            if not np.allclose(np.asarray(b.rotation_xyzw, np.float64), IDENTITY_XYZW):
                raise ValueError("merge supports axis-aligned boxes only (identity rotation)")
        return cls(np.asarray(box.lo, np.float64), np.asarray(box.hi, np.float64), np.asarray(core_box.lo, np.float64),
                   np.asarray(core_box.hi, np.float64), float(margin))

    def intersects(self, other: "Region") -> bool:
        return bool(np.all(self.lo <= other.hi) and np.all(other.lo <= self.hi))


def owned(region: Region, pos) -> np.ndarray:
    """Centre in the chunk box, half-open ``[lo, hi)``."""
    p = np.asarray(pos, np.float64).reshape(-1, 3)
    return np.all((p >= region.lo) & (p < region.hi), axis=1)


def core_distance(region: Region, pos) -> np.ndarray:
    """Chebyshev distance from each point to the core box (0 inside)."""
    p = np.asarray(pos, np.float64).reshape(-1, 3)
    d = np.maximum(np.maximum(region.core_lo - p, p - region.core_hi), 0.0)
    return d.max(axis=1)


def finer_weight(pos, finer: list[Region]) -> np.ndarray:
    """Opacity factor per point from the chunks of finer levels: 1 outside all of them, 0 inside any core."""
    p = np.asarray(pos, np.float64).reshape(-1, 3)
    w = np.ones(len(p))
    for r in finer:
        inside = np.all((p >= r.lo) & (p <= r.hi), axis=1)
        if not inside.any():
            continue
        d = core_distance(r, p[inside])
        wr = np.clip(d / r.margin, 0.0, 1.0) if r.margin > 0 else np.zeros(len(d))
        w[inside] = np.minimum(w[inside], wr)
    return w


def keep_and_weight(own: Region, finer: list[Region], pos) -> tuple[np.ndarray, np.ndarray]:
    """(kept mask, opacity factor of the kept points): owned and not inside a finer core."""
    keep = owned(own, pos)
    w = np.ones(int(keep.sum()))
    if finer and keep.any():
        w = finer_weight(np.asarray(pos, np.float64).reshape(-1, 3)[keep], finer)
        sub = w > 0.0
        idx = np.nonzero(keep)[0]
        keep[idx[~sub]] = False
        w = w[sub]
    return keep, w
