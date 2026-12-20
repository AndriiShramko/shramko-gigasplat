"""Viewer zones (lead decision S4c 3): detail only where a viewer can see.

A primitive is a viewer zone when ``is_viewer_zone`` (path and point by default, volumes never). Probes sit
``viewer.eye_height_m`` above the zone: one above a point, one every ``PATH_PROBE_STEP_M`` of arc length along a path
(both ends included). A surface sample is visible from a probe when its normal is within 85° of the probe direction
and the march from ``x + start_offset·v·n`` to the probe on the visibility grid meets nothing. Samples whose field the
zones lower (``G < G without the zones``) and that no probe sees drop the zones: G = min(base, the other primitives),
i.e. the base GSD when every primitive is a zone. All positions are world units; heights and steps metres.
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat import units
from gigasplat.detail.field import DetailField

PATH_PROBE_STEP_M = 5.0
MAX_ANGLE_DEG = 85.0


def is_zone(p) -> bool:
    return bool(getattr(p, "is_viewer_zone", False))


def probe_points(primitives, eye_height_m: float, metres_per_unit: float = 1.0) -> np.ndarray:
    """Probe positions (world) of the viewer-zone primitives, in primitive order."""
    up = np.array([0.0, units.m_to_world(eye_height_m, metres_per_unit), 0.0])
    out = []
    for p in primitives:
        if not is_zone(p):
            continue
        if p.kind == "point":
            out.append(np.asarray(p.at_m, np.float64)[None] + up)
            continue
        poly = np.asarray(p.points_m, np.float64)
        seg = np.linalg.norm(np.diff(poly, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        step = units.m_to_world(PATH_PROBE_STEP_M, metres_per_unit)
        n = max(1, int(math.ceil(cum[-1] / step - 1e-9)))
        s = np.linspace(0.0, cum[-1], n + 1)
        pts = np.stack([np.interp(s, cum, poly[:, k]) for k in range(3)], 1)
        out.append(pts + up)
    return np.concatenate(out) if out else np.zeros((0, 3))


def seen_from(probes, pos, normal, occ, idx) -> np.ndarray:
    """Bool over ``idx``: the sample is visible from at least one probe (march on ``occ``)."""
    from gigasplat.plan.visibility import segment_blocked

    idx = np.asarray(idx, np.int64)
    seen = np.zeros(len(idx), bool)
    cos_max = math.cos(math.radians(MAX_ANGLE_DEG))
    for c in probes:
        todo = np.nonzero(~seen)[0]
        if not todo.size:
            break
        x, n = pos[idx[todo]], normal[idx[todo]]
        to = c - x
        facing = np.einsum("ij,ij->i", n, to) >= cos_max * np.linalg.norm(to, axis=1)
        sel = todo[facing]
        if not sel.size:
            continue
        start = pos[idx[sel]] + occ.start_offset * occ.v * normal[idx[sel]]
        free = ~segment_blocked(occ, start, np.broadcast_to(c, start.shape), occ.v / 2.0)
        seen[sel[free]] = True
    return seen


def viewer_field(field: DetailField, pos, normal, occ, eye_height_m: float):
    """-> (G mm per sample with hidden samples off the zones, hidden bool mask, stats dict)."""
    pos, normal = np.asarray(pos, np.float64).reshape(-1, 3), np.asarray(normal, np.float64).reshape(-1, 3)
    g = field.eval(pos)
    zones = [p for p in field.primitives if is_zone(p)]
    hidden = np.zeros(len(pos), bool)
    stats = {"zones": len(zones), "probes": 0, "affected": 0, "hidden": 0, "eye_height_m": float(eye_height_m)}
    if not zones or not len(pos):
        return g, hidden, stats
    rest = DetailField(field.base_gsd_mm, [p for p in field.primitives if not is_zone(p)], field.alpha, field.f)
    g_rest = rest.eval(pos)
    affected = np.nonzero(g < g_rest)[0]
    probes = probe_points(zones, eye_height_m, field.f)
    seen = seen_from(probes, pos, normal, occ, affected)
    hidden[affected[~seen]] = True
    g = np.where(hidden, g_rest, g)
    stats.update(probes=int(len(probes)), affected=int(len(affected)), hidden=int(hidden.sum()))
    return g, hidden, stats
