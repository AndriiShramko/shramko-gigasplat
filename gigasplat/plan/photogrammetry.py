"""S17: photogrammetry rules shared by the mould planner (``mould_plan``) and the requirement checks
(``tree_requirements``). Nothing here is ours where a published rule exists:

- pair term: Smith, Moehrle, Goesele, Heidrich 2018, "Aerial Path Planning for Urban Scene Reconstruction", ACM TOG
  37(6): w1 = 1 / (1 + e^(-32 (a - pi/16))), w3 = 1 - 1 / (1 + e^(-8 (a - pi/4))) (k1 32, 11.25 deg; k3 8, 45 deg);
  reconstructability R(s) = sum over pairs of the first K = 8 views of w1 w3 min(q_u, q_v), target R* = 2;
- incidence: Koch et al. 2019, Remote Sensing 11(13):1550: q = 1 up to 15 deg, cosine taper to 0 at 75 deg;
- spacing: Pix4D 75 / 60 % overlap, footprint and step as QGroundControl ``CameraCalc.cc``:
  b(D) = (1 - o_side) 2 D tan(fov / 2), o_side = 0.6.

The formulas are copied in form from branch view-planning-v2b, ``docs/design/view-planning-v2.md`` §2.5 (commit
b59bd65), not imported (that branch is not merged)."""
import math

import numpy as np

from gigasplat.plan import tree_plan as tp

O_SIDE = 0.6            # Pix4D side overlap
R_STAR = 2.0            # Smith 2018 / v2 §2.5 target
PAIR_K = 8              # v2 §2.5: pairs among the first K views of a cell
DEPTH_EL = (-60.0, 20.0)  # S17: the median depth D of a spot is taken over these elevations (where cameras look)


def smith_w(alpha):
    """w1 * w3 of Smith 2018 for the angle(s) ``alpha`` (radians) between two view directions."""
    a = np.asarray(alpha, np.float64)
    w1 = 1.0 / (1.0 + np.exp(-32.0 * (a - math.pi / 16)))
    w3 = 1.0 - 1.0 / (1.0 + np.exp(-8.0 * (a - math.pi / 4)))
    return w1 * w3


def incidence_q(cosv):
    """Koch 2019 incidence weight from cos(angle between the surface normal and the direction to the camera)."""
    th = np.degrees(np.arccos(np.clip(np.asarray(cosv, np.float64), -1.0, 1.0)))
    return np.where(th <= 15.0, 1.0, np.where(th <= 75.0, 0.5 * (1.0 + np.cos(math.pi * (th - 15.0) / 60.0)), 0.0))


def baseline(D, fov_deg, o_side=O_SIDE):
    """Pix4D / QGroundControl station spacing for a surface at distance D seen with horizontal FOV ``fov_deg``."""
    return (1.0 - o_side) * 2.0 * np.asarray(D, np.float64) * np.tan(np.radians(np.asarray(fov_deg, np.float64)) / 2)


SPACING_CLAMP = (0.2, 0.6)   # S17b D4: r(D) within 0.2 D .. 0.6 D (Smith 2018 11-45 deg pair angle; 0.6 is ours)


def spacing(D, fov_deg, o_side=O_SIDE):
    """S17b D4 station spacing r(D) = clamp(b_overlap(D), 0.2 D, 0.6 D), b_overlap the Pix4D side spacing
    (``baseline``). With a 120 deg view b_overlap is ~1.4 D, too far apart for neighbours to share content."""
    D = np.asarray(D, np.float64)
    return np.clip(baseline(D, fov_deg, o_side), SPACING_CLAMP[0] * D, SPACING_CLAMP[1] * D)


_DDIRS = None


def depth_dirs():
    global _DDIRS
    if _DDIRS is None:
        d = tp.fib_dirs(320)
        lo, hi = (math.sin(math.radians(x)) for x in DEPTH_EL)
        _DDIRS = d[(d[:, 2] >= lo) & (d[:, 2] <= hi)]
    return _DDIRS


def local_depth(grid, P, max_dist, maxit=tp.MARCH_MAXIT, chunk=2000):
    """D per point: the median distance to the first surface over the ``DEPTH_EL`` band of directions; rays with no
    surface within ``max_dist`` count as ``max_dist`` (a view's cells beyond it do not count either)."""
    P = np.atleast_2d(np.asarray(P, np.float64))
    D = depth_dirs()
    out = np.full(len(P), float(max_dist))
    for s in range(0, len(P), chunk):
        Q = P[s:s + chunk]
        hit, t = grid.march(np.repeat(Q, len(D), 0), np.tile(D, (len(Q), 1)), tmax=max_dist, maxit=maxit)
        t = np.where(hit >= 0, np.minimum(t, max_dist), max_dist).reshape(len(Q), len(D))
        out[s:s + chunk] = np.median(t, axis=1)
    return out


def station_depth(grid, P, hag, cam_height, max_dist):
    """D of a station: ``local_depth`` below 2 x cam_height over the ground; above it the height over the ground
    (Pix4D's flight height), capped at max_dist."""
    hag = np.asarray(hag, np.float64)
    D = np.minimum(np.maximum(hag, 0.5), max_dist)
    low = ~(hag >= 2 * cam_height - 1e-6)
    if low.any():
        D[low] = local_depth(grid, np.atleast_2d(np.asarray(P, np.float64))[low], max_dist)
    return D


def view_dirs(R, fov):
    return tp._base_rays(float(fov)) @ np.asarray(R, np.float64).T


def cast_views(grid, O, R, FOV, max_dist, max_incidence=75.0, maxit=tp.MARCH_MAXIT, chunk=40):
    """Every view's RAYS_W x RAYS_H rays: ``cell`` (n, nr; -1 = no surface within max_dist), ``valid`` (hit at
    incidence <= max_incidence; a flat-field normal counts as valid, as in ``_Planner.cast``), ``cosv`` (cos of the
    incidence) and ``dirs`` (n, nr, 3)."""
    n, nr = len(O), tp.RAYS_W * tp.RAYS_H
    cell = np.full((n, nr), -1, np.int64)
    valid = np.zeros((n, nr), bool)
    cosv = np.zeros((n, nr), np.float32)
    dirs = np.zeros((n, nr, 3), np.float32)
    ci = math.cos(math.radians(max_incidence))
    for s in range(0, n, chunk):
        idx = range(s, min(n, s + chunk))
        d = np.concatenate([view_dirs(R[k], FOV[k]) for k in idx])
        o = np.repeat(np.asarray([O[k] for k in idx], np.float64), nr, 0)
        hit, t = grid.march(o, d, tmax=max_dist, maxit=maxit)
        c = np.full(len(o), -1, np.int64)
        v = np.zeros(len(o), bool)
        cv = np.zeros(len(o), np.float32)
        h = np.flatnonzero(hit >= 0)
        if len(h):
            c[h] = grid.cell_of(hit[h])
            nrm = grid.view_normals(o[h], d[h], t[h])
            flat = np.linalg.norm(nrm, axis=1) < 1e-6
            cvh = np.where(flat, 1.0, -(nrm * d[h]).sum(1))
            cv[h] = cvh
            v[h] = cvh >= ci - 1e-9
        k0, k1 = s, s + len(idx)
        cell[k0:k1], valid[k0:k1] = c.reshape(-1, nr), v.reshape(-1, nr)
        cosv[k0:k1], dirs[k0:k1] = cv.reshape(-1, nr), d.reshape(-1, nr, 3)
    return cell, valid, cosv, dirs


def pair_R(cell, view, U, Q, K=PAIR_K):
    """Smith reconstructability per cell. Inputs are one row per (cell, view) observation, ``view`` an order key
    (earlier first), ``U`` the unit direction from the cell to the camera, ``Q`` its incidence weight. Returns the
    cells (sorted) and R of each over its first K views."""
    cell, view = np.asarray(cell, np.int64), np.asarray(view, np.int64)
    if not len(cell):
        return np.zeros(0, np.int64), np.zeros(0)
    o = np.lexsort((view, cell))
    c, U, Q = cell[o], np.asarray(U, np.float64)[o], np.asarray(Q, np.float64)[o]
    start = np.r_[True, c[1:] != c[:-1]]
    gid = np.cumsum(start) - 1
    first = np.flatnonzero(start)
    rank = np.arange(len(c)) - first[gid]
    keep = rank < K
    G = len(first)
    UU = np.zeros((G, K, 3))
    QQ = np.zeros((G, K))
    UU[gid[keep], rank[keep]] = U[keep]
    QQ[gid[keep], rank[keep]] = Q[keep]
    R = np.zeros(G)
    for a in range(K):
        for b in range(a + 1, K):
            m = (QQ[:, a] > 0) & (QQ[:, b] > 0)
            if not m.any():
                continue
            ang = np.arccos(np.clip((UU[m, a] * UU[m, b]).sum(1), -1.0, 1.0))
            R[m] += smith_w(ang) * np.minimum(QQ[m, a], QQ[m, b])
    return c[first], R


def observations(cell, valid, cosv, dirs, order_key):
    """One row per (cell, view) of the valid hits: (cell, view key, unit direction cell -> camera, incidence q)."""
    n, nr = cell.shape
    vk = np.repeat(np.asarray(order_key, np.int64), nr).reshape(n, nr)
    m = valid & (cell >= 0)
    c, k = cell[m], vk[m]
    u = -dirs[m].astype(np.float64)
    q = incidence_q(cosv[m])
    key = c * (int(k.max()) + 1 if len(k) else 1) + k
    _, first = np.unique(key, return_index=True)
    return c[first], k[first], u[first], q[first]
