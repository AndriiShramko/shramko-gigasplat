"""SH-T2b: readable view labels at whole-path scale (no bpy; the t2 builder and the panel's overlay use it).

The «тест 2» window shows a walk plan of ~85 views strung along one ~45 m path: the builder's labels («gen·k», above
each frustum base) piled on each other there. Here: short texts «request·index», a direction arrow per view, label
centres pushed apart in the ground plane (leader lines join them to their arrows), and the rule that decides when a
flat 3D number needs the overlay's screen-space copy (his numbers 000-010 from the side)."""
from __future__ import annotations

import math

import numpy as np

FRUSTUM_EXT_K = 0.026  # plan frustum depth = this x the plan's XY extent (t2: 34 m -> 0.88 m, ~22 px in the top view)
LABEL_R_K = 0.65       # label disc radius = this x the frustum depth (t2: 0.57 m: «2·17» ~11 px high in the top view)
ARROW_K = 1.3          # arrow tip = apex + this x depth along the view's ground direction
SEP = 2.15             # label centres at least SEP x radius apart (discs do not touch)
FLAT_READ = 0.85       # a flat number reads when the eye looks down at it steeper than this (|cos| to the vertical)
MARK_MIN_PX = 16       # his numbers: drawn by the overlay at this size unless the flat 3D one reads at least as large


def short_texts(entries) -> list[str]:
    """«request·index» per view in order: ``entries`` [(order, request)]; a view without a request (the photo) gets
    «фото». Index counts within its request, from 1, by order."""
    seen: dict = {}
    out = []
    for _, r in sorted(entries, key=lambda e: e[0]):
        if r is None:
            out.append("фото")
            continue
        seen[r] = seen.get(r, 0) + 1
        out.append(f"{int(r)}·{seen[r]}")
    return out


def ground_dir(c2w) -> np.ndarray | None:
    """The view's forward projected on the ground (unit XY), None when it looks almost straight up or down."""
    f = -np.asarray(c2w, float)[:3, 2]
    h = math.hypot(f[0], f[1])
    return None if h < 0.2 else np.array([f[0] / h, f[1] / h])


def arrow(c2w, d: float):
    """(apex xyz, tip xyz, head base xyz, head half-width) of the flat direction arrow at the apex's height, or None."""
    M = np.asarray(c2w, float)
    g = ground_dir(M)
    if g is None:
        return None
    a = M[:3, 3]
    tip = a + ARROW_K * d * np.array([g[0], g[1], 0.0])
    back = a + (ARROW_K - 0.4) * d * np.array([g[0], g[1], 0.0])
    return a, tip, back, 0.22 * d


def anchor(c2w, d: float, r: float, hh: float) -> np.ndarray:
    """Where a label wants to sit: beyond the arrow tip along the view's ground direction (the frustum base for a
    view looking straight up or down), above the frustum."""
    M = np.asarray(c2w, float)
    a = M[:3, 3]
    base = M[:3, :3] @ [0.0, 0.0, -d] + a
    g = ground_dir(M)
    xy = base[:2] if g is None else a[:2] + (ARROW_K * d + 1.1 * r) * g
    z = max(a[2], base[2] + hh) + 0.3 * d
    return np.array([xy[0], xy[1], z])


def spread(anchors_xy, r: float, fixed_xy=(), fixed_r: float = 0.0, sep: float = SEP, iters: int = 800,
           pull: float = 0.03) -> np.ndarray:
    """Label centres in the ground plane, at least ``sep`` x ``r`` apart and ``sep/2 x r + fixed_r`` from each fixed
    point (his numbers), as near their anchors as that allows. Deterministic: coincident anchors are split by a golden-
    angle turn per index; pairs push apart by half their overlap each, a weak pull keeps labels near their anchors and
    stops for the last 30 % of the iterations so the result is separated."""
    A = np.asarray(anchors_xy, float).reshape(-1, 2)
    n = len(A)
    ang = np.arange(n) * 2.399963
    X = A + 0.05 * r * np.c_[np.cos(ang), np.sin(ang)]
    F = np.asarray(fixed_xy, float).reshape(-1, 2)
    D, Df = sep * r, 0.5 * sep * r + fixed_r
    for it in range(iters):
        diff = X[:, None] - X[None]
        dist = np.linalg.norm(diff, axis=2)
        np.fill_diagonal(dist, np.inf)
        over = np.clip(D - dist, 0.0, None)
        u = diff / np.where(np.isfinite(dist) & (dist > 1e-9), dist, 1.0)[..., None]
        X = X + (0.5 * over[..., None] * u).sum(1)
        if len(F):
            df = X[:, None] - F[None]
            dn = np.linalg.norm(df, axis=2)
            of = np.clip(Df - dn, 0.0, None)
            X = X + (of[..., None] * df / np.where(dn > 1e-9, dn, 1.0)[..., None]).sum(1)
        if it < 0.7 * iters:
            X = X + pull * (A - X)
        elif not over.any() and (not len(F) or not of.any()):
            break
    return X


def plan_labels(views, d: float, fixed_xy=(), fixed_r: float = 0.0) -> dict:
    """The whole layout of a walk plan's labels: ``views`` (the generated views with ``order``, ``request``, ``c2w``,
    ``fov_h_deg``, ``w``, ``h``) -> {r, texts, anchors (n x 3), arrows, xy (n x 2)} in the views' order."""
    vs = sorted(views, key=lambda v: v["order"])
    r = LABEL_R_K * d
    texts = short_texts([(v["order"], v.get("request")) for v in vs])
    anchors, arrows = [], []
    for v in vs:
        hh = d * math.tan(math.radians(float(v["fov_h_deg"])) / 2) * v["h"] / v["w"]
        anchors.append(anchor(v["c2w"], d, r, hh))
        arrows.append(arrow(v["c2w"], d))
    A = np.asarray(anchors, float).reshape(-1, 3)
    return dict(r=r, texts=texts, anchors=A, arrows=arrows, xy=spread(A[:, :2], r, fixed_xy, fixed_r), ids=[v["id"] for v in vs])


def min_gap(X, r: float) -> float:
    """The smallest centre distance over the radius (> 2 = discs do not touch)."""
    X = np.asarray(X, float).reshape(-1, 2)
    if len(X) < 2:
        return math.inf
    dist = np.linalg.norm(X[:, None] - X[None], axis=2)
    np.fill_diagonal(dist, np.inf)
    return float(dist.min() / r)


def path_theta(points) -> float:
    """The top view's turn about Z that lays a path (first point -> last) along the screen's X, start on the left."""
    P = np.asarray(points, float)
    v = P[-1, :2] - P[0, :2]
    return math.atan2(v[1], v[0])


def mark_overlay(view_dir_z: float, px_3d: float, min_px: float = MARK_MIN_PX) -> bool:
    """A flat (lying) 3D number reads only from above and large enough: draw its screen-space copy otherwise
    (``view_dir_z``: z of the unit ray from the eye to the number; ``px_3d``: its size on screen)."""
    return abs(view_dir_z) < FLAT_READ or px_3d < min_px
