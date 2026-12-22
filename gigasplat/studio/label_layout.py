"""SH-T2b: readable view labels at whole-path scale (no bpy; the t2 builder and the panel's overlay use it).

The «тест 2» window shows a walk plan of ~85 views strung along one ~45 m path: the builder's labels («gen·k», above
each frustum base) piled on each other there. Here: short texts «request·index», a direction arrow per view, label
centres pushed apart in the ground plane (leader lines join them to their arrows), and the rule that decides when a
flat 3D number needs the overlay's screen-space copy (his numbers 000-010 from the side)."""
from __future__ import annotations

import math

import numpy as np

FRUSTUM_EXT_K = 0.026  # plan frustum depth = this x the plan's XY extent (t2: 34 m -> 0.88 m, ~22 px in the top view)
LABEL_R_K = 0.8        # label disc radius = this x the frustum depth (t2: 0.71 m: «2·17» ~13 px high in the top view)
ARROW_K = 1.3          # arrow tip = apex + this x depth along the view's ground direction
SEP = 2.15             # label centres at least SEP x radius apart (discs do not touch)
MARK_MIN_PX = 16       # his numbers (overlay, facing the eye): font px, at least
MARK_MAX_PX = 30       # ... and at most


def short_texts(entries) -> list[str]:
    """«request·index» per view in order: ``entries`` [(order, request[, is_photo])]. Index counts within its request,
    from 1, by order. A view without a request is «фото» only when it IS the photo (``is_photo``, see ``at_photo``);
    else «0·k» (no request: the walk planner's root view N0-F sits 2.2 m ahead of t2's photo, same direction, and
    labelled «фото» it read as a second photo)."""
    seen: dict = {}
    out = []
    for e in sorted(entries, key=lambda e: e[0]):
        r, photo = e[1], (e[2] if len(e) > 2 else True)
        if r is None and photo:
            out.append("фото")
            continue
        key = 0 if r is None else int(r)
        seen[key] = seen.get(key, 0) + 1
        out.append(f"{key}·{seen[key]}")
    return out


def at_photo(c2w, photo_c2w, tol_m: float = 0.05, tol_deg: float = 1.0) -> bool:
    """The view's camera is the photo's: same place (``tol_m``) and the same forward (``tol_deg``)."""
    if photo_c2w is None:
        return True
    A, B = np.asarray(c2w, float), np.asarray(photo_c2w, float)
    cos = float(np.clip(-A[:3, 2] @ -B[:3, 2], -1.0, 1.0))
    return bool(np.linalg.norm(A[:3, 3] - B[:3, 3]) <= tol_m and math.degrees(math.acos(cos)) <= tol_deg)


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


def plan_labels(views, d: float, fixed_xy=(), fixed_r: float = 0.0, photo_c2w=None) -> dict:
    """The whole layout of a walk plan's labels: ``views`` (the generated views with ``order``, ``request``, ``c2w``,
    ``fov_h_deg``, ``w``, ``h``) -> {r, texts, anchors (n x 3), arrows, xy (n x 2)} in the views' order."""
    vs = sorted(views, key=lambda v: v["order"])
    r = LABEL_R_K * d
    photo = [v.get("request") is None and at_photo(v["c2w"], photo_c2w) for v in vs]
    texts = short_texts([(v["order"], v.get("request"), ph) for v, ph in zip(vs, photo)])
    anchors, arrows = [], []
    for v in vs:
        hh = d * math.tan(math.radians(float(v["fov_h_deg"])) / 2) * v["h"] / v["w"]
        anchors.append(anchor(v["c2w"], d, r, hh))
        arrows.append(arrow(v["c2w"], d))
    A = np.asarray(anchors, float).reshape(-1, 3)
    return dict(r=r, texts=texts, anchors=A, arrows=arrows, xy=spread(A[:, :2], r, fixed_xy, fixed_r),
                ids=[v["id"] for v in vs], photo=photo)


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


def mark_px(px_3d: float) -> float:
    """His numbers are drawn only by the overlay, facing the eye (a flat 3D number read edge-on from the side, and its
    overlay copy over it read as a smear): the font follows the number's 3D size on screen (``px_3d``), clamped to
    MARK_MIN_PX..MARK_MAX_PX, so it stays readable far away and grows a little close up."""
    return float(min(max(px_3d, MARK_MIN_PX), MARK_MAX_PX))
