"""Planted defects on real frames (working resolution) for the tests and the calibration of gen_checks.

Each function changes a Frame in place (call it on a clone) and returns the boolean mask of the changed pixels
(None for pose changes)."""
from __future__ import annotations

import math

import numpy as np


def _ellipse(f, box):
    h, w = f.depth.shape
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, max((x1 - x0) / 2, 1), max((y1 - y0) / 2, 1)
    return ((xx + 0.5 - cx) / rx) ** 2 + ((yy + 0.5 - cy) / ry) ** 2 <= 1.0


def paste_object(f, box_to, box_from=None, depth_factor=0.4):
    """Paste the pixels of box_from (fractions x0, y0, x1, y1 of the frame, same size as box_to) into an ellipse in
    box_to, placed at depth_factor x the local median depth (in front of what was there), confident. box_from None:
    the box of the same size, among 9 positions on the frame, whose mean colour differs most from box_to's."""
    h, w = f.depth.shape
    m = _ellipse(f, box_to)
    if box_from is None:
        bw, bh = box_to[2] - box_to[0], box_to[3] - box_to[1]
        here = f.rgb[m].mean(axis=0)
        best = None
        for fx in (0.02, 0.5 - bw / 2, 0.98 - bw):
            for fy in (0.02, 0.5 - bh / 2, 0.98 - bh):
                cand = (fx, fy, fx + bw, fy + bh)
                mm = _ellipse(f, cand)
                dcol = float(np.abs(f.rgb[mm].mean(axis=0) - here).mean())
                if best is None or dcol > best[0]:
                    best = (dcol, cand)
        box_from = best[1]
    ys, xs = np.nonzero(m)
    dx = int(round((box_from[0] - box_to[0]) * w))
    dy = int(round((box_from[1] - box_to[1]) * h))
    sy, sx = np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)
    local = f.depth[m & f.valid]
    d0 = float(np.median(local)) if local.size else float(np.nanmedian(f.depth[f.valid]))
    f.rgb[ys, xs] = f.rgb[sy, sx]
    f.depth[ys, xs] = d0 * depth_factor
    f.conf[ys, xs] = 1.0
    f.derive()
    return m


def push_depth(f, box, factor=1.35):
    """Same pixels, the surface in an ellipse put factor x farther: the frames then place one surface twice."""
    m = _ellipse(f, box) & f.valid
    f.depth[m] *= factor
    f.derive()
    return m


def copy_content(dst, src):
    """dst keeps its pose but gets src's image, depth and confidence (a copy of a context frame at another pose)."""
    dst.rgb, dst.depth, dst.conf = src.rgb.copy(), src.depth.copy(), src.conf.copy()
    dst.derive()
    return np.ones(dst.depth.shape, bool)


def turn(f, deg=30.0):
    """Turn the camera about its own up axis (yaw left for positive deg)."""
    t = math.radians(deg)
    ry = np.array([[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]])
    f.R = f.R @ ry
    return None
