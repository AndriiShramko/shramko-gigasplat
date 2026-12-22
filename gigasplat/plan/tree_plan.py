"""S16 growth tree on an occupancy grid (docs/wip/growth-tree-s16.md). Pure numpy: importable in Blender's Python.

Frames. "current" = the Blender frame the S15 planner and points.npz used: raw PLY (x, y, z) -> (x, z, -y), which
assumed the PLY is OpenCV y-down (growth_tree.py line 14: "assumed, to be confirmed with the pose"; never confirmed).
"corrected" = ``frame_fix @ current``: +Z up, found from the geometry (E1). The grid, the plan and tree.json v3 are in
the corrected frame. Cameras are ``rub`` (look -Z, +Y up), like Blender cameras.

E1  ``detect_up`` (RANSAC ground plane, content side), ``frame_fix_from_up``, ``check_up`` (hard gate).
E2  ``build_grid`` (occupancy from splats, distance field, ground map, surface and reachable cells), ``Grid``,
    ``save_grid`` / ``load_grid``.
E3-E6 ``plan`` (in the second half of this file).
"""
from __future__ import annotations

import hashlib
import heapq
import json
import math
import time
from pathlib import Path

import numpy as np

VERSION = 3

# ------------------------------------------------------------------------------------------------- E1: up axis
UP_VOX = 0.25                    # voxel of the downsampled cloud the ground plane is fitted on
PLANE_TOL = 0.3                  # RANSAC inlier distance, m (World Labs ground is a ~1 m thick layer)
PLANE_ITERS = 1200
PLANE_MIN_SHARE = 0.02           # the dominant plane must hold at least this share of the occupied voxels
PLANE_UP_COS = math.cos(math.radians(20.0))   # the ground plane's normal within 20 deg of up
OFF_PLANE_M = 1.0                # voxels farther than this from the plane count as "content" (thick ground layer)
# Gate thresholds, measured on splats-1.ply (21.12.2026, voxels 0.25 m): corrected frame up 0.75 / deep 0.16 /
# far 0.87; the S15 (upside-down) frame 0.21 / 0.62 / 0.12. The lead's first numbers (up >= 0.80, deep "near
# empty") reject the real, correctly oriented scene, whose terrain falls away at the edges; these sit between.
UP_SHARE_MIN = 0.60              # gate: of the content voxels, share on the up side
DEEP_M = 2.0                     # "under the ground" = deeper than this below the ground plane
DEEP_SHARE_MAX = 0.30            # gate: share of all occupied voxels that lie deeper than DEEP_M under the ground
FAR_Q = 99.0                     # far voxels: beyond this percentile of the distance from the ground plane's centre
FAR_UP_MIN = 0.70                # gate: share of the far (sky, distant) voxels on the up side
NODE_CLEAR_MIN = 0.5             # gate: every node clears occupied voxels by this, m


class UpAxisError(RuntimeError):
    """The scene's up axis failed ``check_up``: nothing is planned."""


def _unit(v):
    v = np.asarray(v, np.float64).reshape(3)
    return v / max(np.linalg.norm(v), 1e-12)


def voxel_down(points, vox=UP_VOX):
    """Centres of the occupied voxels of a point cloud (one point per voxel)."""
    p = np.asarray(points, np.float64)
    k = np.floor(p / vox).astype(np.int64)
    lo = k.min(0)
    k -= lo
    dims = k.max(0) + 1
    key = np.unique((k[:, 0] * dims[1] + k[:, 1]) * dims[2] + k[:, 2])
    ijk = np.stack(np.unravel_index(key, tuple(int(d) for d in dims)), 1)
    return (ijk + lo + 0.5) * vox


def fit_plane(pts, tol=PLANE_TOL, iters=PLANE_ITERS, seed=0, sample=60000):
    """RANSAC plane n.x + d = 0 (|n| = 1) with the most inliers, refined by least squares; (n, d, inlier mask)."""
    pts = np.asarray(pts, np.float64)
    rng = np.random.default_rng(seed)
    P = pts if len(pts) <= sample else pts[rng.choice(len(pts), sample, replace=False)]
    tri = rng.integers(0, len(P), (iters, 3))
    a, b, c = P[tri[:, 0]], P[tri[:, 1]], P[tri[:, 2]]
    n = np.cross(b - a, c - a)
    nn = np.linalg.norm(n, axis=1)
    ok = nn > 1e-9
    n, a = n[ok] / nn[ok, None], a[ok]
    d = -(n * a).sum(1)
    best, bi = -1, 0
    for s in range(0, len(n), 64):
        cnt = (np.abs(P @ n[s:s + 64].T + d[s:s + 64]) < tol).sum(0)
        j = int(np.argmax(cnt))
        if cnt[j] > best:
            best, bi = int(cnt[j]), s + j
    n, d = n[bi], d[bi]
    m = np.abs(pts @ n + d) < tol
    for _ in range(3):
        q = pts[m]
        if len(q) < 3:
            break
        c0 = q.mean(0)
        n = np.linalg.svd(q - c0, full_matrices=False)[2][2]
        d = -float(n @ c0)
        m = np.abs(pts @ n + d) < tol
    return n, float(d), m


def _side_stats(V, n, d):
    """Signed heights of voxel centres over the plane (n oriented by the caller)."""
    h = V @ n + d
    above, below = int((h > OFF_PLANE_M).sum()), int((h < -OFF_PLANE_M).sum())
    return h, above, below


def detect_up(points, vox=UP_VOX, far_q=99.0):
    """E1: the true up from geometry. The dominant planar layer of the voxel-downsampled cloud; its normal points to
    the side where the content stands. Cross-check: the far sparse points (beyond the ``far_q`` percentile of the
    distance from the plane's centre) lie on the up side."""
    V = voxel_down(points, vox)
    n, d, inl = fit_plane(V)
    h, above, below = _side_stats(V, n, d)
    if below > above:
        n, d, h, above, below = -n, -d, -h, below, above
    centre = V[inl].mean(0)
    p = np.asarray(points, np.float64)
    r = np.linalg.norm(p - centre, axis=1)
    far = p[r > np.percentile(r, far_q)]
    hf = far @ n + d
    return {"up": n.tolist(), "plane_d": d, "ground_level_point": (centre - (centre @ n + d) * n).tolist(),
            "voxels": int(len(V)), "plane_inliers": int(inl.sum()), "plane_share": round(float(inl.mean()), 4),
            "content_up": above, "content_down": below,
            "up_share": round(above / max(1, above + below), 4),
            "far_points": int(len(far)), "far_up_share": round(float((hf > 0).mean()) if len(far) else 0.0, 4)}


def _rot_a_to_b(a, b):
    a, b = _unit(a), _unit(b)
    v, c = np.cross(a, b), float(a @ b)
    s = np.linalg.norm(v)
    if s < 1e-12:
        return np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K * ((1 - c) / s ** 2)


def frame_fix_from_up(up):
    """4x4 rotation current -> corrected (+Z up). Up on the -Z side: 180 deg about X first (so an exactly upside-down
    scene gets (x, y, z) -> (x, -y, -z)), then the smallest tilt that brings up onto +Z."""
    u = _unit(up)
    F = np.eye(3)
    if u[2] < 0:
        F = np.diag([1.0, -1.0, -1.0])
        u = F @ u
    M = np.eye(4)
    M[:3, :3] = _rot_a_to_b(u, [0.0, 0.0, 1.0]) @ F
    return M


def check_up(grid_or_points, up=None, nodes=None, base=None, tiers=None):
    """Hard gate of the up axis. ``grid_or_points``: a ``Grid`` (corrected frame, ``up`` default +Z) or an N x 3 cloud
    (``up`` in its frame). Checks: a dominant ground plane exists and is perpendicular to up; >= UP_SHARE_MIN of the
    occupied voxels off the plane lie on the up side; <= DEEP_SHARE_MAX lie deeper than 2 m under it; >= FAR_UP_MIN
    of the far voxels lie on the up side; every node (positions, optional) is above the plane and, on a Grid, above
    its local ground with clearance >= 0.5 m. ``base``: an earlier report on the same data, whose plane part is
    reused (only the nodes are checked). Returns a report with ``ok`` and ``problems``."""
    grid = grid_or_points if isinstance(grid_or_points, Grid) else None
    u = _unit(up if up is not None else [0.0, 0.0, 1.0])
    if base is not None:
        rep = dict(base, problems=[p for p in base["problems"] if not p.startswith("node ")], nodes=[])
        n, d = np.array(base["plane_normal"], np.float64), float(base["plane_d"])
    else:
        pts = grid.occupied_centres() if grid is not None else np.asarray(grid_or_points, np.float64)
        V = voxel_down(pts)
        n, d, inl = fit_plane(V)
        if n @ u < 0:
            n, d = -n, -d
        h, above, below = _side_stats(V, n, d)
        centre = V[inl].mean(0) if inl.any() else V.mean(0)
        r = np.linalg.norm(V - centre, axis=1)
        far = r > np.percentile(r, FAR_Q)
        rep = {"up": u.tolist(), "plane_normal": n.tolist(), "plane_d": d, "plane_share": round(float(inl.mean()), 4),
               "plane_cos_up": round(float(n @ u), 4), "up_share": round(above / max(1, above + below), 4),
               "deep_share": round(float((h < -DEEP_M).mean()), 4),
               "far_up_share": round(float((h[far] > 0).mean()) if far.any() else 0.0, 4),
               "ground_level": round(float(centre @ u - (centre @ n + d) * (n @ u)), 4), "problems": [], "nodes": []}
    P = rep["problems"]
    if base is None:
        if rep["plane_share"] < PLANE_MIN_SHARE:
            P.append(f"no dominant ground plane (best plane holds {rep['plane_share']:.1%} of the voxels)")
        if rep["plane_cos_up"] < PLANE_UP_COS:
            P.append(f"the dominant plane is not perpendicular to up (cos {rep['plane_cos_up']:.2f})")
        if rep["up_share"] < UP_SHARE_MIN:
            P.append(f"only {rep['up_share']:.0%} of the content stands on the up side (need {UP_SHARE_MIN:.0%}): "
                     f"the scene is upside down or up is wrong")
        if rep["deep_share"] > DEEP_SHARE_MAX:
            P.append(f"{rep['deep_share']:.0%} of the occupied voxels lie > {DEEP_M:g} m under the ground "
                     f"(allowed {DEEP_SHARE_MAX:.0%})")
        if rep["far_up_share"] < FAR_UP_MIN:
            P.append(f"only {rep['far_up_share']:.0%} of the far (sky) voxels lie on the up side "
                     f"(need {FAR_UP_MIN:.0%})")
    for k, p in enumerate(np.asarray(nodes if nodes is not None else [], np.float64).reshape(-1, 3)):
        hp = float(p @ n + d)
        row = {"node": k, "above_plane": round(hp, 3)}
        bad = hp <= 0
        if grid is not None:
            # with a walkable-ground map (seeded on this plane, following the terrain) the node must stand above its
            # own walkable ground: terrain that falls away under the global plane is not "under the ground"
            walk = grid.walk is not None
            g = float((grid.walk_at(p[None]) if walk else grid.ground_below(p[None]))[0])
            if walk and ((tiers is not None and int(tiers[k]) < 0) or not np.isfinite(g)):
                # S16d H4: down tiers and nodes over a drop stand over the ground below them, not over the walk map
                g = float(grid.ground_below(p[None])[0])
            row["height_above_ground"] = None if not np.isfinite(g) else round(float(p[2] - g), 3)
            row["clearance"] = round(float(grid.clearance(p[None])[0]), 3)
            bad = (bad and not walk) or not np.isfinite(g) or p[2] - g <= 0 or \
                row["clearance"] < NODE_CLEAR_MIN - 1e-6 or float(grid.ground_below(p[None])[0]) >= p[2]
        rep["nodes"].append(row)
        if bad:
            P.append(f"node {k} at {np.round(p, 2).tolist()} is under the ground or inside an object: {row}")
    rep["ok"] = not P
    return rep


# --------------------------------------------------------------------------------------------------- E2: grid
GRID_DEFAULTS = {"vox": 0.15, "min_opacity": 0.3, "sigma": 2.0, "pct": 99.5, "margin": 1.0, "cell": 4,
                 "dist_cap": 16, "max_raster_r": 6, "probe_step": 2.0, "probe_rays": 1024, "probe_height": 1.6,
                 "probe_range": 20.0, "probe_incidence": 75.0, "probe_clear": 0.5, "pair_range": 40.0,
                 "walk_coarse": 4, "walk_seed_tol": 0.75, "walk_step_tol": 0.5, "walk_min_cols": 4, "walk_fill_m": 8.0}
GRID_FORMAT = 3                  # 2: walkable-ground map ``walk``; reach from probes over it (S16 stage 2)
                                 # 3: the probe lattice and its (probe, cell, distance) pairs to pair_range (stage 4)
_OFF26 = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)])


OPEN_CHUNK = 16384          # points per open_share batch (x 64 rays)


def fib_dirs(n):
    """n evenly spread unit directions (Fibonacci sphere), z from +1 to -1."""
    i = np.arange(n) + 0.5
    z = 1.0 - 2.0 * i / n
    r = np.sqrt(np.clip(1.0 - z * z, 0.0, None))
    phi = math.pi * (3.0 - math.sqrt(5.0)) * i
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], axis=1)


class Grid:
    """Occupancy grid in the corrected frame (+Z up). occ / dist are flat C-order arrays over ``shape``; ``dist`` is
    the capped distance to the nearest occupied voxel in voxel steps (alternating cube / cross dilation, about
    Euclidean); ``ground`` is the top-down height map (top face of the highest occupied voxel, NaN = none);
    ``surf`` / ``reach`` are flat arrays over the coverage cells (``cell`` voxels a side); ``walk`` (sx x sy, NaN =
    none within ``walk_fill_m``) is the walkable ground (``build_walk``): the ground every height rule uses."""

    def __init__(self, origin, vox, shape, occ, dist, ground, surf, reach, cell, meta, walk=None):
        """``occ`` is not kept (S16b memory): occupied <=> ``dist == 0`` (build_grid writes dist 0 on occupied
        voxels), so the grid holds one byte per voxel. ``occ`` may be None."""
        self.origin = np.asarray(origin, np.float64)
        self.vox = float(vox)
        self.shape = tuple(int(s) for s in shape)
        self.dist, self.ground = dist, ground
        if occ is not None and dist is not None and occ.shape == dist.shape and int(occ.sum()) != int(
                np.count_nonzero(dist == 0)):
            raise ValueError("dist must be 0 exactly on the occupied voxels")
        self.surf, self.reach, self.cell, self.meta = surf, reach, int(cell), meta
        self.walk = walk
        self.lat = None          # format 3: probe lattice {"pos", "ij", "pp", "pc", "pt"} (build_reach)
        self.cshape = tuple(-(-s // self.cell) for s in self.shape)
        self.n_reach = int(reach.sum())

    def walk_at(self, p):
        """Walkable ground z under each point's xy (NaN outside the grid or where there is none)."""
        p = np.atleast_2d(np.asarray(p, np.float64))
        i = np.floor((p[:, 0] - self.origin[0]) / self.vox).astype(np.int64)
        j = np.floor((p[:, 1] - self.origin[1]) / self.vox).astype(np.int64)
        ok = (i >= 0) & (i < self.shape[0]) & (j >= 0) & (j < self.shape[1])
        out = np.full(len(p), np.nan)
        out[ok] = self.walk[i[ok], j[ok]]
        return out

    @property
    def occ(self):
        """Flat occupancy, computed on demand (a temporary of one byte per voxel; build-time code only)."""
        return self.dist == 0

    # ------------------------------------------------------------------ indices
    def ijk(self, p):
        return np.floor((np.asarray(p, np.float64) - self.origin) / self.vox).astype(np.int64)

    def inb(self, q):
        s = self.shape
        return (q[:, 0] >= 0) & (q[:, 0] < s[0]) & (q[:, 1] >= 0) & (q[:, 1] < s[1]) & (q[:, 2] >= 0) & (q[:, 2] < s[2])

    def flat(self, q):
        return (q[:, 0] * self.shape[1] + q[:, 1]) * self.shape[2] + q[:, 2]

    def unflat(self, f):
        return np.stack(np.unravel_index(f, self.shape), 1)

    def cell_of(self, f):
        q = self.unflat(f) // self.cell
        return (q[:, 0] * self.cshape[1] + q[:, 1]) * self.cshape[2] + q[:, 2]

    def centre(self, q):
        return self.origin + (np.asarray(q, np.float64) + 0.5) * self.vox

    def occupied_centres(self, max_n=600000, seed=0):
        f = np.concatenate([np.flatnonzero(self.dist[a:a + (1 << 24)] == 0) + a for a in range(0, len(self.dist), 1 << 24)])
        if len(f) > max_n:
            f = np.sort(np.random.default_rng(seed).choice(f, max_n, replace=False))
        return self.centre(self.unflat(f))

    def bounds(self):
        return self.origin, self.origin + np.array(self.shape) * self.vox

    # ------------------------------------------------------------------ queries
    def occupied(self, p):
        q = self.ijk(np.atleast_2d(p))
        ok = self.inb(q)
        out = np.zeros(len(q), bool)
        out[ok] = self.dist[self.flat(q[ok])] == 0
        return out

    def clearance(self, p, cap=1.5):
        """Distance (m) from each point to the nearest occupied voxel (its cube), exact within ``cap``."""
        p = np.atleast_2d(np.asarray(p, np.float64))
        r = int(math.ceil(cap / self.vox)) + 1
        ax = np.arange(-r, r + 1)
        off = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
        out = np.full(len(p), cap)
        q0 = self.ijk(p)
        for s in range(0, len(p), 64):
            q = q0[s:s + 64, None, :] + off[None]
            qq = q.reshape(-1, 3)
            ok = self.inb(qq)
            occ = np.zeros(len(qq), bool)
            occ[ok] = self.dist[self.flat(qq[ok])] == 0
            occ = occ.reshape(q.shape[:2])
            c = self.origin + (q + 0.5) * self.vox
            gap = np.maximum(np.abs(p[s:s + 64, None, :] - c) - 0.5 * self.vox, 0.0)
            dd = np.where(occ, np.linalg.norm(gap, axis=2), np.inf)
            out[s:s + 64] = np.minimum(dd.min(1), cap)
        return out

    def ground_below(self, p, z_from=None):
        """Top face z of the first occupied voxel going down from each point (or from ``z_from``); NaN if none."""
        p = np.atleast_2d(np.asarray(p, np.float64))
        z0 = p[:, 2] if z_from is None else np.broadcast_to(np.asarray(z_from, np.float64), len(p))
        q = self.ijk(np.c_[p[:, :2], z0])
        out = np.full(len(p), np.nan)
        sx, sy, sz = self.shape
        ok = (q[:, 0] >= 0) & (q[:, 0] < sx) & (q[:, 1] >= 0) & (q[:, 1] < sy) & (q[:, 2] >= 0)
        if not ok.any():
            return out
        idx = np.flatnonzero(ok)
        kk = np.minimum(q[idx, 2], sz - 1)
        cols = self.dist.reshape(sx, sy, sz)[q[idx, 0], q[idx, 1]] == 0     # (m, sz)
        mask = cols & (np.arange(sz)[None] <= kk[:, None])
        has = mask.any(1)
        top = sz - 1 - np.argmax(mask[:, ::-1], axis=1)
        out[idx[has]] = self.origin[2] + (top[has] + 1) * self.vox
        return out

    def column_tops(self, x, y):
        """z of the top faces of the occupied runs in the column at (x, y), bottom to top."""
        q = self.ijk([[x, y, self.origin[2]]])[0]
        sx, sy, sz = self.shape
        if not (0 <= q[0] < sx and 0 <= q[1] < sy):
            return np.array([])
        col = self.dist.reshape(sx, sy, sz)[q[0], q[1]] == 0
        k = np.flatnonzero(col & ~np.r_[col[1:], False])
        return self.origin[2] + (k + 1) * self.vox

    def segment_free(self, a, b):
        """True where the segment a[i] -> b[i] crosses no occupied voxel (samples every vox / 3)."""
        a, b = np.atleast_2d(a).astype(np.float64), np.atleast_2d(b).astype(np.float64)
        L = np.linalg.norm(b - a, axis=1)
        n = max(2, int(math.ceil(L.max() / (self.vox / 3))) + 1)
        t = np.linspace(0, 1, n)
        pts = a[:, None, :] + (b - a)[:, None, :] * t[None, :, None]
        return ~self.occupied(pts.reshape(-1, 3)).reshape(len(a), n).any(1)

    def open_share(self, p, n=64, reach=2.0):
        """Share of n rays from each point that travel >= reach without hitting an occupied voxel."""
        p = np.atleast_2d(np.asarray(p, np.float64))
        D = fib_dirs(n)
        out = np.empty(len(p))
        for s in range(0, len(p), OPEN_CHUNK):        # N1d: in chunks (t2's 181k zone points = 11.6M rays, > 3 GB)
            q = p[s:s + OPEN_CHUNK]
            hit, t = self.march(np.repeat(q, n, 0), np.tile(D, (len(q), 1)), tmax=reach)
            out[s:s + len(q)] = ((hit < 0) | (t >= reach)).reshape(len(q), n).mean(1)
        return out

    def march(self, o, d, tmax=np.inf, maxit=1000):
        """Sphere-traced rays through the grid: (flat index of the first occupied voxel or -1, distance)."""
        # S16b F4: the active rays are kept compacted (position, direction, t in voxel units) instead of being
        # gathered from the full arrays every step; float32 positions and int32 indices (grids < 2^31 voxels); same
        # stepping rule as S16 stage 2.
        o, d = np.asarray(o, np.float64), np.asarray(d, np.float64)
        n = len(o)
        hit, tout = np.full(n, -1, np.int64), np.zeros(n)
        inv, (s0, s1, s2) = 1.0 / self.vox, self.shape
        dist, vox = self.dist, self.vox
        idx = np.arange(n, dtype=np.int32 if n < 2 ** 31 else np.int64)
        P = ((o - self.origin) * inv).astype(np.float32)
        D = d.astype(np.float32)
        t = np.zeros(n, np.float32)
        tm = np.float32(min(tmax * inv, 3.0e38))

        lut = _STEP_LUT
        for _ in range(maxit):
            if not idx.size:
                break
            q = P.astype(np.intp)                  # truncation: (-1, 0) maps to 0, half a voxel at the grid edge
            qu = q.view(np.uintp)                  # negative -> huge: one comparison per axis
            ok = (qu[:, 0] < s0) & (qu[:, 1] < s1) & (qu[:, 2] < s2)
            f = (q[:, 0] * s1 + q[:, 1]) * s2 + q[:, 2]
            allok = ok.all()
            if not allok:
                f[~ok] = 0
            kk = dist[f]                           # one random gather: occupied <=> dist 0 (build_grid)
            oc = kk == 0
            if not allok:
                oc &= ok
            if oc.any():
                hit[idx[oc]] = f[oc]
            step = lut[kk]
            tn = t + step
            live = tn <= tm
            live &= ~oc
            if not allok:
                live &= ok
            if not live.all():                     # hits, rays out of the grid or past tmax: t before this step
                dead = ~live
                tout[idx[dead]] = t[dead] * vox
                idx, P, D, tn, step = idx[live], P[live], D[live], tn[live], step[live]
            P += D * step[:, None]
            t = tn
        if idx.size:                               # still marching after maxit steps: no hit
            tout[idx] = t * vox
        return hit, tout

    def view_normals(self, o, d, t):
        """Surface normals on the viewer's side (S16 stage 2): the distance-field gradient at the free point just
        before each hit. Unlike ``normals`` it is right on one-voxel-thin surfaces and in floor-wall corners (there
        the 26-neighbour estimate tilts away from the viewer and failed the incidence rule). Zero where flat."""
        p = np.asarray(o, np.float64) + np.asarray(d, np.float64) * np.maximum(np.asarray(t) - 0.5 * self.vox,
                                                                              0.0)[:, None]
        q = np.clip(self.ijk(p), 1, np.array(self.shape) - 2)
        g = np.zeros((len(p), 3))
        for ax in range(3):
            e = np.zeros(3, np.int64)
            e[ax] = 1
            g[:, ax] = self.dist[self.flat(q + e)].astype(np.float64) - self.dist[self.flat(q - e)]
        n = np.linalg.norm(g, axis=1)
        return np.where(n[:, None] > 1e-6, g / np.maximum(n, 1e-9)[:, None], 0.0)

    def normals(self, f):
        """Outward normals of occupied voxels (from their 26 neighbours); zero where undefined."""
        q = self.unflat(f)
        acc = np.zeros((len(f), 3))
        for off in _OFF26:
            qq = q + off
            ok = self.inb(qq)
            o = np.zeros(len(f), bool)
            o[ok] = self.dist[self.flat(qq[ok])] == 0
            acc -= o[:, None] * (off / np.linalg.norm(off))
        nn = np.linalg.norm(acc, axis=1)
        return np.where(nn[:, None] > 1e-6, acc / np.maximum(nn, 1e-9)[:, None], 0.0)


# march step per distance-field value (voxels): dist >= 2 means no occupied voxel among the 26 neighbours, so a
# 1-voxel step cannot skip one (S16b F4); dist 1: half a voxel; larger: dist - 2 (stage 2)
_STEP_LUT = np.array([0.5, 0.5] + [max(k - 2.0, 1.0) for k in range(2, 256)], np.float32)


def _dilate(a, cube):
    if cube:
        out = a
        for ax in range(3):
            b = out.copy()
            sl = [slice(None)] * 3
            sl2 = [slice(None)] * 3
            sl[ax], sl2[ax] = slice(1, None), slice(None, -1)
            b[tuple(sl)] |= out[tuple(sl2)]
            b[tuple(sl2)] |= out[tuple(sl)]
            out = b
        return out
    b = a.copy()
    for ax in range(3):
        sl = [slice(None)] * 3
        sl2 = [slice(None)] * 3
        sl[ax], sl2[ax] = slice(1, None), slice(None, -1)
        b[tuple(sl)] |= a[tuple(sl2)]
        b[tuple(sl2)] |= a[tuple(sl)]
    return b


def _inv_sym3(c):
    """Inverse of symmetric 3x3 matrices given as (xx, xy, xz, yy, yz, zz) -> same layout."""
    a, b, cc, d, e, f = (c[:, i] for i in range(6))
    A = d * f - e * e
    B = -(b * f - e * cc)
    C = b * e - d * cc
    D = a * f - cc * cc
    E = -(a * e - b * cc)
    F = a * d - b * b
    det = a * A + b * B + cc * C
    return np.stack([A, B, C, D, E, F], 1) / det[:, None]


def build_grid(pos, cov6, opacity, params=None, ground_level=None, meta=None, log=print):
    """E2: occupancy grid (corrected frame) from splats: opacity > min_opacity, each splat rasterised by its
    ``sigma``-sigma ellipsoid (voxel centres within Mahalanobis ``sigma`` of a covariance widened by (vox/4)^2, plus
    its own voxel), inside the central ``pct`` % extent per axis (+ margin). Then the distance field, the top-down
    ground map, surface cells, and reachable cells (hit by rays from probes at ``probe_height`` over the ground on a
    ``probe_step`` lattice, within ``probe_range``)."""
    P = dict(GRID_DEFAULTS, **(params or {}))
    t0 = time.perf_counter()
    vox = P["vox"]
    keep = np.asarray(opacity) > P["min_opacity"]
    pos = np.asarray(pos, np.float64)[keep]
    cov6 = np.asarray(cov6, np.float64)[keep]
    q = (100.0 - P["pct"]) / 2.0
    lo = np.percentile(pos, q, axis=0) - P["margin"]
    hi = np.percentile(pos, 100.0 - q, axis=0) + P["margin"]
    shape = tuple(int(x) for x in np.ceil((hi - lo) / vox))
    inside = np.all((pos >= lo) & (pos < lo + np.array(shape) * vox), axis=1)
    pos, cov6 = pos[inside], cov6[inside]
    occ = np.zeros(shape, bool)
    q0 = np.floor((pos - lo) / vox).astype(np.int64)
    occ[q0[:, 0], q0[:, 1], q0[:, 2]] = True
    ext = P["sigma"] * np.sqrt(np.maximum(cov6[:, [0, 3, 5]], 0.0))
    r = np.minimum(np.ceil(ext / vox - 0.5).astype(np.int64).max(1), P["max_raster_r"])
    w = (vox / 4.0) ** 2
    ci = _inv_sym3(cov6 + np.array([w, 0, 0, w, 0, w]))
    hist = {}
    lim = P["sigma"] ** 2
    for R in range(1, int(r.max()) + 1 if len(r) else 1):
        g = np.flatnonzero(r == R)
        hist[R] = int(len(g))
        if not len(g):
            continue
        ax = np.arange(-R, R + 1)
        offs = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
        offs = offs[np.any(offs != 0, axis=1)]
        for s in range(0, len(g), 200000):
            gg = g[s:s + 200000]
            qg, pg, cg = q0[gg], pos[gg], ci[gg]
            for off in offs:
                qq = qg + off
                dv = lo + (qq + 0.5) * vox - pg
                m = (cg[:, 0] * dv[:, 0] ** 2 + cg[:, 3] * dv[:, 1] ** 2 + cg[:, 5] * dv[:, 2] ** 2 +
                     2 * (cg[:, 1] * dv[:, 0] * dv[:, 1] + cg[:, 2] * dv[:, 0] * dv[:, 2] +
                          cg[:, 4] * dv[:, 1] * dv[:, 2])) <= lim
                qq = qq[m]
                ok = np.all((qq >= 0) & (qq < np.array(shape)), axis=1)
                qq = qq[ok]
                occ[qq[:, 0], qq[:, 1], qq[:, 2]] = True
    del ci, cov6
    t_rast = time.perf_counter() - t0
    log(f"grid {shape} = {np.prod(shape) / 1e6:.1f} M voxels, {len(pos)} splats, raster radius histogram {hist}, "
        f"occupied {int(occ.sum())}, {t_rast:.1f} s")
    # distance field (capped, voxel steps)
    cap = int(P["dist_cap"])
    dist = np.full(shape, cap, np.uint8)
    dist[occ] = 0
    cur = occ
    for s in range(1, cap):
        nxt = _dilate(cur, cube=bool(s % 2))
        dist[nxt & ~cur] = s
        cur = nxt
    del cur, nxt
    t_dist = time.perf_counter() - t0
    # ground map (top-down)
    has = occ.any(2)
    top = shape[2] - 1 - np.argmax(occ[:, :, ::-1], axis=2)
    ground = np.where(has, lo[2] + (top + 1) * vox, np.nan).astype(np.float32)
    # surface voxels -> surface cells
    inner = occ.copy()
    for ax in range(3):
        sl, sl2 = [slice(None)] * 3, [slice(None)] * 3
        sl[ax], sl2[ax] = slice(1, None), slice(None, -1)
        inner[tuple(sl)] &= occ[tuple(sl2)]
        inner[tuple(sl2)] &= occ[tuple(sl)]
        edge = [slice(None)] * 3
        edge[ax] = 0
        inner[tuple(edge)] = False
        edge[ax] = -1
        inner[tuple(edge)] = False
    surf_v = occ & ~inner
    del inner
    cell = int(P["cell"])
    cs = tuple(-(-x // cell) for x in shape)
    pad = np.zeros((cs[0] * cell, cs[1] * cell, cs[2] * cell), bool)
    pad[:shape[0], :shape[1], :shape[2]] = surf_v
    surf = pad.reshape(cs[0], cell, cs[1], cell, cs[2], cell).any(axis=(1, 3, 5)).ravel()
    n_surf_vox = int(surf_v.sum())
    del pad, surf_v
    meta = dict(meta or {})
    meta.update({"format": GRID_FORMAT, "params": P, "ground_level": ground_level, "n_splats": int(len(pos)),
                 "raster_hist": hist, "occupied": int(occ.sum()), "surface_voxels": n_surf_vox})
    g = Grid(lo, vox, shape, occ.ravel(), dist.ravel(), ground, surf, np.zeros(len(surf), bool), cell, meta)
    del occ, dist
    t_ground = time.perf_counter() - t0
    g.meta.update({"surface_cells": int(surf.sum()),
                   "times_s": {"raster": round(t_rast, 1), "dist": round(t_dist - t_rast, 1),
                               "ground_surface": round(t_ground - t_dist, 1)}})
    finish_grid(g, P, log=log)
    t_all = time.perf_counter() - t0
    g.meta["times_s"]["total"] = round(t_all, 1)
    log(f"grid built in {t_all:.1f} s: {g.meta['times_s']}, probes {g.meta['probes']}, surface cells "
        f"{int(surf.sum())}, reachable {g.n_reach}")
    return g


def _top_keys(g, chunk=64):
    """Sorted flat indices (column * sz + k) of the top voxels of the occupied runs (occupied, free above)."""
    sx, sy, sz = g.shape
    dist3 = g.dist.reshape(sx, sy, sz)            # occupied <=> dist 0, one chunk at a time
    out = []
    for i0 in range(0, sx, chunk):
        o = dist3[i0:i0 + chunk] == 0
        t = o.copy()
        t[:, :, :-1] &= ~o[:, :, 1:]
        out.append(np.flatnonzero(t) + i0 * sy * sz)
    return np.concatenate(out)


def _top_in_band(keys, sz, col, klo, khi):
    """Per column: the highest run-top voxel index k with klo <= k <= khi, else -1."""
    klo, khi = np.maximum(klo, 0), np.minimum(khi, sz - 1)
    idx = np.searchsorted(keys, col * sz + khi, side="right") - 1
    kk = keys[np.maximum(idx, 0)]
    ok = (idx >= 0) & (khi >= klo) & (kk >= col * sz + klo)
    return np.where(ok, kk - col * sz, -1)


def _nsum(A):
    """Sum over the 8 neighbours of each entry of a 2D array (zero outside)."""
    P = np.pad(A, 1)
    sx, sy = A.shape
    return sum(P[1 + a:1 + a + sx, 1 + b:1 + b + sy] for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b)


def build_walk(g, n, d, params=None):
    """Walkable ground (S16 stage 2): the lowest large connected surface through the ground plane n.x + d = 0.

    Coarse cells of ``walk_coarse`` x ``walk_coarse`` columns. Seeds: cells where >= ``walk_min_cols`` columns have
    an occupied-run top within ``walk_seed_tol`` of the plane (value: the median of each column's highest such top).
    Growth: a cell next to known cells takes, the same way, the tops within ``walk_step_tol`` of its known
    neighbours' mean (so the surface follows sloping terrain but does not climb object sides: the column under an
    object is one run whose top is the object's top). Cells not reached are filled from their neighbours up to
    ``walk_fill_m`` away (under objects), else NaN. Per column: the highest top within ``walk_step_tol`` of its cell's
    value, else the cell's value. Not "the first free voxel going up": a table or an object top is not ground."""
    P = dict(GRID_DEFAULTS, **(params or {}))
    sx, sy, sz = g.shape
    vox, oz = g.vox, g.origin[2]
    n = _unit(n)
    keys = _top_keys(g)
    c = int(P["walk_coarse"])
    CX, CY = -(-sx // c), -(-sy // c)
    offi, offj = np.repeat(np.arange(c), c), np.tile(np.arange(c), c)

    def cells(I, J, ref, tol):
        i, j = I[:, None] * c + offi[None], J[:, None] * c + offj[None]
        ok = (i < sx) & (j < sy)
        col = np.where(ok, i * sy + j, 0).ravel()
        r = np.broadcast_to(np.asarray(ref, np.float64)[:, None], i.shape).ravel()
        klo = np.ceil((r - tol - oz) / vox).astype(np.int64) - 1
        khi = np.floor((r + tol - oz) / vox).astype(np.int64) - 1
        k = _top_in_band(keys, sz, col, klo, khi).reshape(i.shape)
        z = np.where(ok & (k >= 0), oz + (k + 1) * vox, np.nan)
        cnt = np.isfinite(z).sum(1)
        good = cnt >= int(P["walk_min_cols"])
        val = np.full(len(I), np.nan)
        if good.any():
            val[good] = np.nanmedian(z[good], axis=1)
        return val

    I, J = (a.ravel() for a in np.meshgrid(np.arange(CX), np.arange(CY), indexing="ij"))
    xc = g.origin[0] + (I * c + c / 2) * vox
    yc = g.origin[1] + (J * c + c / 2) * vox
    G = cells(I, J, -(d + n[0] * xc + n[1] * yc) / n[2], P["walk_seed_tol"]).reshape(CX, CY)
    seeds = int(np.isfinite(G).sum())
    tried = np.zeros((CX, CY), np.int64)
    iters = 0
    while True:
        K = np.isfinite(G)
        s, m = _nsum(np.where(K, G, 0.0)), _nsum(K.astype(np.int64))
        front = ~K & (m > tried)
        if not front.any():
            break
        fi, fj = np.nonzero(front)
        G[fi, fj] = cells(fi, fj, s[front] / m[front], P["walk_step_tol"])
        tried[fi, fj] = m[front]
        iters += 1
    grown = int(np.isfinite(G).sum())
    for _ in range(int(math.ceil(P["walk_fill_m"] / (c * vox)))):
        K = np.isfinite(G)
        if K.all():
            break
        s, m = _nsum(np.where(K, G, 0.0)), _nsum(K.astype(np.int64))
        f = ~K & (m > 0)
        G[f] = s[f] / m[f]
    ii, jj = (a.ravel() for a in np.meshgrid(np.arange(sx), np.arange(sy), indexing="ij"))
    ref = G[ii // c, jj // c]
    walk = np.full(sx * sy, np.nan)
    fin = np.flatnonzero(np.isfinite(ref))
    r = ref[fin]
    k = _top_in_band(keys, sz, ii[fin] * sy + jj[fin], np.ceil((r - P["walk_step_tol"] - oz) / vox).astype(np.int64) - 1,
                     np.floor((r + P["walk_step_tol"] - oz) / vox).astype(np.int64) - 1)
    walk[fin] = np.where(k >= 0, oz + (k + 1) * vox, r)
    stats = {"coarse_cells": int(CX * CY), "seed_cells": seeds, "grown_cells": grown, "grow_iters": iters,
             "filled_cells": int(np.isfinite(G).sum()), "run_tops": int(len(keys))}
    return walk.reshape(sx, sy).astype(np.float32), stats


def build_reach(g, params=None):
    """Reachable surface cells: hit within ``probe_range`` at incidence < ``probe_incidence`` by a ray from at least
    one probe, a free point at ``probe_height`` over the walkable ground (``probe_step`` lattice, clearance >=
    ``probe_clear`` by the distance field). Cells seen only from above objects or only at grazing angles are not
    reachable for a camera at that height. Stage 4 (format 3): the rays run to ``pair_range`` (40 m) and every
    (probe, surface cell, nearest distance) seen at incidence < ``probe_incidence`` is kept, with the probes' lattice
    indices (``Grid.lat``): ``plan`` counts coverage against the cells seen from valid probes joined to the trunk."""
    P = dict(GRID_DEFAULTS, **(params or {}))
    lo, hi = g.bounds()
    xs = np.arange(lo[0] + P["probe_step"] / 2, hi[0], P["probe_step"])
    ys = np.arange(lo[1] + P["probe_step"] / 2, hi[1], P["probe_step"])
    I, J = (a.ravel() for a in np.meshgrid(np.arange(len(xs)), np.arange(len(ys)), indexing="ij"))
    X, Y = xs[I], ys[J]
    wz = g.walk_at(np.c_[X, Y, np.zeros(len(X))])
    fin = np.isfinite(wz)
    pr, ij = np.c_[X, Y, wz + P["probe_height"]][fin], np.c_[I, J][fin]
    qq = g.ijk(pr)
    inb = g.inb(qq)
    pr, qq, ij = pr[inb], qq[inb], ij[inb]
    keep = g.dist[g.flat(qq)] >= int(math.ceil(P["probe_clear"] / g.vox))
    pr, ij = pr[keep], ij[keep]
    D = fib_dirs(int(P["probe_rays"]))
    cos_inc = math.cos(math.radians(P["probe_incidence"]))
    reach = np.zeros(len(g.surf), bool)
    rng = max(P["probe_range"], P.get("pair_range", 0.0))
    pp, pc, pt = [], [], []
    for s in range(0, len(pr), 48):
        o = np.repeat(pr[s:s + 48], len(D), 0)
        dd = np.tile(D, (len(pr[s:s + 48]), 1))
        hit, t = g.march(o, dd, tmax=rng)
        h = np.flatnonzero(hit >= 0)
        nrm = g.view_normals(o[h], dd[h], t[h])
        ok = (np.linalg.norm(nrm, axis=1) < 1e-6) | (-(nrm * dd[h]).sum(1) >= cos_inc)
        h = h[ok]
        c = g.cell_of(hit[h])
        sf = g.surf[c]
        h, c = h[sf], c[sf]
        reach[c[t[h] <= P["probe_range"]]] = True
        pid = s + h // len(D)
        order = np.lexsort((t[h], c, pid))           # per (probe, cell) the nearest hit
        k = pid[order] * len(g.surf) + c[order]
        first = np.r_[True, k[1:] != k[:-1]]
        pp.append(pid[order][first].astype(np.int32))
        pc.append(c[order][first].astype(np.int32))
        pt.append(t[h][order][first].astype(np.float16))
    lat = {"pos": pr.astype(np.float32), "ij": ij.astype(np.int32), "pp": np.concatenate(pp) if pp else
           np.zeros(0, np.int32), "pc": np.concatenate(pc) if pc else np.zeros(0, np.int32),
           "pt": np.concatenate(pt) if pt else np.zeros(0, np.float16), "step": float(P["probe_step"])}
    return reach & g.surf, int(len(pr)), lat


def finish_grid(g, params=None, log=print):
    """The plane-dependent part of a grid: ``check_up`` (kept in meta), the walkable ground and the reachable cells.
    ``build_grid`` calls it; ``plan`` calls it on a grid that lacks ``walk`` (older cache)."""
    P = dict(GRID_DEFAULTS, **(params or g.meta.get("params") or {}))
    t0 = time.perf_counter()
    uc = g.meta.get("up_check") or check_up(g)
    g.meta["up_check"] = uc
    t1 = time.perf_counter()
    g.walk, wst = build_walk(g, uc["plane_normal"], uc["plane_d"], P)
    t2 = time.perf_counter()
    g.reach, npr, g.lat = build_reach(g, P)
    g.n_reach = int(g.reach.sum())
    t3 = time.perf_counter()
    g.meta.setdefault("times_s", {}).update({"check_up": round(t1 - t0, 1), "walk": round(t2 - t1, 1),
                                              "probes": round(t3 - t2, 1)})
    g.meta.update({"params": P, "format": GRID_FORMAT, "walk": wst, "probes": npr, "reachable_cells": g.n_reach,
                   "lattice_pairs": int(len(g.lat["pp"]))})
    log(f"walkable ground {wst} in {t2 - t1:.1f} s; probes {npr}, reachable cells {g.n_reach} in {t3 - t2:.1f} s")
    return g


def grid_key(ply_hash, params=None):
    P = dict(GRID_DEFAULTS, **(params or {}))
    blob = json.dumps({"ply": ply_hash, "params": P, "format": GRID_FORMAT}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:12]


def file_hash(path, chunk=1 << 22):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def save_grid(g, path):
    np.savez_compressed(path, origin=g.origin, vox=g.vox, shape=np.array(g.shape), occ=np.packbits(g.occ),
                        dist=g.dist, ground=g.ground, surf=np.packbits(g.surf), reach=np.packbits(g.reach),
                        cell=g.cell, meta=json.dumps(g.meta),
                        **({"walk": g.walk} if g.walk is not None else {}),
                        **({"lat_" + k: v for k, v in g.lat.items()} if g.lat is not None else {}))


def load_grid(path) -> Grid:
    """E7: the cached grid (npz written by ``save_grid``). S16b memory: the packed occupancy in the file is not
    read (occupied <=> dist 0); the grid in memory is the uint8 distance field plus small per-column / per-cell maps."""
    with np.load(path, allow_pickle=False) as z:
        shape = tuple(int(s) for s in z["shape"])
        cell = int(z["cell"])
        nc = int(np.prod([-(-s // cell) for s in shape]))
        dist = z["dist"]
        if dist.dtype != np.uint8:
            dist = dist.astype(np.uint8)
        g = Grid(z["origin"], float(z["vox"]), shape, None, dist, z["ground"],
                 np.unpackbits(z["surf"], count=nc).astype(bool), np.unpackbits(z["reach"], count=nc).astype(bool),
                 cell, json.loads(str(z["meta"])), walk=z["walk"] if "walk" in z.files else None)
        if "lat_pp" in z.files:
            g.lat = {k: (float(z["lat_step"]) if k == "step" else z["lat_" + k])
                     for k in ("pos", "ij", "pp", "pc", "pt", "step")}
        return g


# ------------------------------------------------------------------------------------- settings and the layout
DEFAULT_FOV_SCHEDULE = "photo:1,90:1,120:*"   # maintainer 21.12.2026: trunk = photo FOV, branch 1 = 90, deeper = 120
OFFSET = 0.3                     # parallax offset of a node's views toward their direction (S15)
RAYS_W, RAYS_H = 48, 27          # E6: ray grid of a view
CAND_RAYS = 768                  # rays of a candidate node's sphere (its new-surface estimate)
SKY = 0.97                       # a view this empty is skipped as sky
FIB_N = 2000
GREY = [0.55, 0.55, 0.55]


def parse_fov_schedule(text):
    """'photo:1,90:1,120:*' -> [['photo', 1], [90, 1], [120, None]] ('*' only in the last entry)."""
    parts = [p.strip() for p in str(text).split(",") if p.strip()]
    if not parts:
        raise ValueError("empty FOV schedule")
    out = []
    for i, p in enumerate(parts):
        fov, sep, n = (s.strip().lower() for s in p.partition(":"))
        if not sep:
            raise ValueError(f"{p!r}: expected FOV:levels")
        if fov != "photo":
            f = float(fov)
            if not 1.0 <= f <= 170.0:
                raise ValueError(f"{p!r}: FOV must be 1..170 deg")
            fov = int(f) if f.is_integer() else f
        if n == "*":
            if i != len(parts) - 1:
                raise ValueError("'*' is allowed only in the last entry")
            out.append([fov, None])
        else:
            if int(n) < 1:
                raise ValueError(f"{p!r}: levels must be >= 1")
            out.append([fov, int(n)])
    return out


def schedule_text(schedule):
    return ",".join(f"{f}:{'*' if n is None else n}" for f, n in schedule)


def fov_for_depth(schedule, depth, photo_fov):
    level, fov = 0, schedule[-1][0]
    for f, n in schedule:
        if n is None or depth < level + n:
            fov = f
            break
        level += n
    return float(photo_fov) if fov == "photo" else float(fov)


def settings_defaults() -> dict:
    """E7: S15 settings (skip_known is kept for old files and not used) plus the S16 ones."""
    # S16b: max_views is a budget (0 = until no view gains; MAX_VIEWS_SAFETY still stops it), long steps (F1),
    # min_new_cells (F3); max_nodes is only a safety cap now (views cost credits, nodes do not); S16f L2: 1500.
    return {"fov_schedule": parse_fov_schedule(DEFAULT_FOV_SCHEDULE), "overlap": 0.5, "row_overlap": 0.2,
            "skip_known": 0.9, "max_depth": 99, "max_nodes": 1500, "max_views": 0, "render_w": 480,
            "render_h": 270, "cam_height": 1.6, "step_m": [2.0, 4.0, 6.0, 8.0, 10.0], "min_node_gap": 0.75,
            "min_new": 0.05, "min_new_cells": 40, "min_overlap": 0.4, "target_coverage": 0.95, "max_dist": 20.0,
            "clearance_m": 0.5, "height_range": [0.4, 3.0], "open_min": 0.6, "min_gain_cells": None,
            "max_incidence": 75.0, "trunk_search_m": 20.0, "jump_m": 0.0,
            # S16d: the wave (H2-H4); "greedy" = the S16b/S16c order, kept for comparison and its tests
            # S16e K2 (stage 7 sweep on the real grid, 4 / 6 / 8 / 10 m): 10 m needs the fewest kept views for every
            # coverage level all values reach (0.1 / 0.2 / 0.25) and leads at 120 views; none reaches 0.5
            "growth": "mould", "ring_m": 10.0, "node_gap": 10.0, "cand_step": 0.0, "tiers_up": 1, "tiers_down": 1,
            "tier_dz_up": 2.5, "tier_dz_down": 3.0, "tier_density_up": 0.5, "tier_density_down": 0.5,
            # S16d H7: the trunk generates the photo view plus trunk_narrow - 1 narrow views beside it, the rest of
            # its sphere at trunk_fill_fov
            "trunk_narrow": 1, "trunk_fill_fov": 120.0,
            # S16d H8-H10 and H2 shrink: views per node, retraction after the wave (prune_min_cells 0 = 2 x
            # min_new_cells), local shrink of the ring step where a node's views would not overlap its parent ring
            "node_views_min": 1, "node_views_max": 4, "prune": True, "prune_min_cells": 0, "ring_shrink": True,
            # S18 V1 / V4: the mould plans on the viewer measure ("viewer", viewer_plan.py) or on the S16 reach cells
            # ("reach"); growth floor and pruning floor as shares of the total viewer-target weight
            "objective": "viewer", "min_gain_weight": 0.001, "prune_min_weight": 0.002,
            # S19 Y1 / Y4 / Y8 (viewer planner): one FOV (0 = from the photo), rounds of <= 12 views with 6 anchors
            "fov_deg": 0.0, "fov_up": 0.0, "fov_down": 0.0, "round_views_max": 12, "round_anchors": 6,
            "trunk_widen": False,
            # S20 Z6: the per-scene GSD floor in mm/px (0 = off; the 30 mm/px of S19 Y6 was a measured property of
            # the mexica world, not a planning law): needs and the vppd of the viewer measure are floored at it
            "gsd_floor_mm": 0.0,
            # S20 Z10: switches of the S20 rules in the viewer planner (Z1 heaps, Z2 photo station, Z4 sky, Z5 walls),
            # for the regression split; all on by default
            "z1_heaps": True, "z2_photo": True, "z4_sky": True, "z5_walls": True,
            # S20 Z3 / Z11: requests of request_size_min..request_size_max views (only the last smaller); one hop
            # inside a request; every new station in space the photo and earlier requests show as empty
            "request_size_min": 6, "request_size_max": 12, "one_hop": True, "station_empty": True,
            # S20 Z12: known share per generation ("generation", as S19c; requests are merged from consecutive
            # generations at export) or per request ("request", S20c's Z3 / Z11, where request_size_min, one_hop and
            # station_empty apply); Z2b: up to z2b_photo_views turned level views at the photo station (0 = Z2)
            "anchor_mode": "generation", "z2b_photo_views": 3,
            # S20 Z8 / Z8a: at the end of each band, step from the stations nearest the empty zone cells (farther than
            # b) at 1/2, then 1/4 of the distance to their nearest empty cell
            "frontier_fallback": True,
            # S20 Z8b: a fallback station takes its source station's ring + 1; its views are out of the order law (b)
            # and (c) when the empty cell it steps toward is unseen by every earlier view
            "z8b_behind_wall": True,
            # S20 Z7a: under a cap (max_views > 0) each station's spacing is b_eff_i = max(b_i, sqrt(A_zone / (2.6 cap))),
            # cap = max_views - 1 (the photo is not planned)
            "z7a_b_eff": True,
            # S21 Z13a: after the wave, chains of one-view generations (rungs) along the shortest free-space path from
            # the nearest station to each empty-zone cluster larger than b_eff^2; a rung moves <= 1/3 of the parent's
            # median depth or turns <= 1/2 FOV; chain_rungs_max rungs per chain
            # S22 Z14 4 (Z13e 1): chains are off by default (the paid test T2b showed no gain from rungs)
            "chains": False, "chain_rungs_max": 24, "zone_reach": True,
            # S21d Z13d: a goal cell is unseen for the order-law waiver unless seen from within b_eff; chains are
            # pruned as a whole (kept when their goal views add more needed coverage per paid view than the worst view)
            "chain_seen_near": True, "chain_prune_whole": True,
            # S21 Z13a: an optional viewer-zone ring of goal_ring_n stations goal_ring_h m over the scene centre's
            # ground, looking inward and down (off for a walking viewer)
            "goal_ring": False, "goal_ring_h": 12.0, "goal_ring_n": 6,
            # S22 Z14 4 (Z13e 2): the ring places its views directly at the ring stations; true = S21d's climb
            "goal_ring_climb": False,
            # S22 Z14 1: requests packed at export ("z14"): request_targets_max targets per request (the returnDepth
            # limit), request 1 with the photo as context, each later one with the photo + request_context_max
            # earlier views that overlap its targets most; "z12" = S20's per-generation forming
            "request_packing": "z14", "request_targets_max": 32, "request_context_max": 10,
            # N1c W7: "patch" cuts the requests as compact patches next to generated space with an overlap band
            # (request_overlap: aimed share of a request's hit cells already generated); "plain" = every 32 in order
            "request_cut": "patch", "request_overlap": 0.3,
            # S22 Z14 3 (T2b): copy check at export: a view is flagged when one context frame holds >= copy_known1 of
            # its hits, or looks within copy_heading_deg of its heading from within 1/3 of the frame's median depth;
            # copy_drop drops flagged views before export
            "copy_known1": 0.5, "copy_heading_deg": 5.0, "copy_drop": True,
            # S22b Z14b (lead): the known-share lower bound is off by default (0); None = tree_requirements.KNOWN_LO
            # (0.30, S19 Y3), or any number to set it
            "known_lo": 0.0}


MIN_GAIN_SHARE, MIN_GAIN_FLOOR = 0.001, 50   # auto min_gain_cells = max(50, 0.1 % of the reachable cells)


def min_gain_cells(S, n_reach):
    """Growth stops when no valid frontier candidate adds this many new reachable cells (S16 stage 2)."""
    v = S.get("min_gain_cells")
    return float(v) if v else float(max(MIN_GAIN_FLOOR, round(MIN_GAIN_SHARE * n_reach)))


# S17: the mould planner's defaults where they differ from S16's (applied when growth is "mould" and the caller did
# not set the key): three up layers at cam x 2^k, full layer density, at most 3 views per station (R7)
MOULD_DEFAULTS = {"tiers_up": 3, "tier_density_up": 1.0, "tier_density_down": 1.0, "node_views_max": 3}
# S18 V2: on the viewer objective the schedule is the photo, then 144 deg (the maintainer's reference frames)
# S19 Y1 / Y2: one FOV (resolved from the photo in viewer_plan), one view per station, no narrow trunk views
# S22 Z14 2: capped at 32 generated views (max_views counts the photo), so a world is one coherent request
VIEWER_DEFAULTS = {"fov_schedule": "photo:1,144:*", "trunk_fill_fov": 144.0, "node_views_min": 1, "node_views_max": 1,
                   "trunk_narrow": 0, "max_views": 33,
                   # walk plan (walk_plan.WALK_DEFAULTS): stations along his web walk; off while walk_variant is None
                   "walk_variant": None, "walks": None, "walk_frames": None, "walk_bought": None,   # N1o bought views
                   "walk_refused": None, "walk_node_prefix": None,       # N1p failed / holdout poses, new node ids
                   "walk_tiers_m": [3.0, 12.0, 48.0],
                   "walk_station_factor": 2.0, "walk_weight_power": 1.0, "walk_weight_r": 0.0,
                   "walk_context": "poses", "walk_ring": True, "walk_reach": "walk",
                   # N1d walk_height (was not registered: normalize_settings dropped it); N1e W10 walk_scene
                   "walk_height": "ground", "walk_scene": None, "walk_path_views": 1,
                   "walk_photo_sphere": True, "walk_sphere_w9": 0.9,   # N1h W15
                   # N1k W18, row C; N1l: C (outside-in sphere + path pull-back 2 m) is the path-scene default (both
                   # are read in path scenes only: non-path plans are unchanged)
                   "walk_photo_sphere_mode": "outside", "walk_pullback_m": 2.0,
                   "walk_second_look": "pair",                                   # N1k row D
                   "walk_end_sphere": True,                                      # N1l W21, N1m default
                   "walk_view_budget": None, "walk_budget_tie": "pair"}          # N1m budget trim
STATION_ALIASES = (("views_per_station_min", "node_views_min"), ("views_per_station_max", "node_views_max"))


def normalize_settings(settings=None) -> dict:
    S = settings_defaults()
    if str((settings or {}).get("growth") or S["growth"]).lower() == "mould":
        S.update(MOULD_DEFAULTS)
        if str((settings or {}).get("objective") or S["objective"]).lower() == "viewer":
            S.update(VIEWER_DEFAULTS)
    S.update({k: v for k, v in (settings or {}).items() if k in S and v is not None})
    for al, k in STATION_ALIASES:                 # S19 Y2: the brief's names for node_views_min / max
        if (settings or {}).get(al) is not None:
            S[k] = (settings or {})[al]
    S["fov_schedule"] = parse_fov_schedule(S["fov_schedule"] if isinstance(S["fov_schedule"], str)
                                           else schedule_text(S["fov_schedule"]))
    for k in ("overlap", "row_overlap", "skip_known", "cam_height", "min_node_gap", "min_new", "min_overlap",
              "target_coverage", "max_dist", "clearance_m", "open_min", "max_incidence", "trunk_search_m", "jump_m",
              "ring_m", "node_gap", "cand_step", "tier_dz_up", "tier_dz_down", "tier_density_up", "tier_density_down",
              "trunk_fill_fov", "min_gain_weight", "prune_min_weight", "fov_deg", "fov_up", "fov_down", "gsd_floor_mm",
              "copy_known1", "copy_heading_deg"):
        S[k] = float(S[k])
    S["objective"] = str(S["objective"]).lower()
    if S["objective"] not in ("viewer", "reach") or not (0.0 <= S["min_gain_weight"] < 1.0
                                                          and 0.0 <= S["prune_min_weight"] < 1.0):
        raise ValueError("objective must be 'viewer' or 'reach'; min_gain_weight and prune_min_weight in [0, 1)")
    mg = S["min_gain_cells"]
    S["min_gain_cells"] = None if mg in (None, 0, "0", "auto", "") else int(float(mg))
    for k in ("max_depth", "max_nodes", "max_views", "render_w", "render_h", "min_new_cells", "tiers_up", "tiers_down",
              "trunk_narrow", "node_views_min", "node_views_max", "prune_min_cells", "round_views_max", "round_anchors",
              "request_size_min", "request_size_max", "z2b_photo_views", "chain_rungs_max", "goal_ring_n",
              "request_targets_max", "request_context_max"):
        S[k] = int(S[k])
    for k in ("prune", "ring_shrink", "trunk_widen", "z1_heaps", "z2_photo", "z4_sky", "z5_walls", "one_hop",
              "station_empty", "frontier_fallback", "z8b_behind_wall", "z7a_b_eff", "chains", "goal_ring", "zone_reach",
              "chain_seen_near", "chain_prune_whole", "goal_ring_climb", "copy_drop"):
        if k == "prune" and str(S[k]).strip().lower() == "aggressive":
            S[k] = "aggressive"           # S17d F3: the mould prunes views under prune_min_cells too (lossy)
            continue
        S[k] = S[k] if isinstance(S[k], bool) else str(S[k]).strip().lower() not in ("0", "false", "no", "off", "")
    if not (1 <= S["node_views_min"] <= S["node_views_max"] <= 64) or S["prune_min_cells"] < 0:
        raise ValueError("need 1 <= node_views_min <= node_views_max <= 64 and prune_min_cells >= 0")
    S["step_m"] = sorted(float(x) for x in (S["step_m"] if isinstance(S["step_m"], (list, tuple))
                                            else str(S["step_m"]).split(",")))
    S["height_range"] = [float(x) for x in S["height_range"]]
    S["growth"] = str(S["growth"]).lower()
    if S["growth"] not in ("mould", "wave", "greedy"):
        raise ValueError("growth must be 'mould', 'wave' or 'greedy'")
    if not (0 <= S["trunk_narrow"] <= 4 and 1.0 <= S["trunk_fill_fov"] <= 170.0):
        raise ValueError("trunk_narrow must be 0..4 and trunk_fill_fov 1..170 deg")
    if S["objective"] == "viewer" and S["growth"] == "mould" and S["node_views_max"] > 3:
        raise ValueError("S19 Y2: views_per_station_max (node_views_max) is at most 3")
    if not (1 <= S["round_anchors"] <= S["round_views_max"] <= 64 and 0.0 <= S["fov_deg"] <= 170.0):
        raise ValueError("need 1 <= round_anchors <= round_views_max and fov_deg in 0..170")
    if not (0 <= S["tiers_up"] <= 5 and 0 <= S["tiers_down"] <= 3):      # S17d F4 (S17c E6): up to 5 up layers
        raise ValueError("tiers_up must be 0..5 and tiers_down 0..3")
    if not (0.0 < S["tier_density_up"] <= 1.0 and 0.0 < S["tier_density_down"] <= 1.0):
        raise ValueError("tier densities must be in (0, 1]")
    if min(S["ring_m"], S["node_gap"], S["tier_dz_up"], S["tier_dz_down"]) <= 0:
        raise ValueError("ring_m, node_gap and the tier steps must be positive")
    if not (0.0 <= S["overlap"] <= 0.9 and 0.0 <= S["row_overlap"] <= 0.9):
        raise ValueError("overlap and row_overlap must be 0..0.9")
    if not S["step_m"] or min(S["step_m"]) <= 0:
        raise ValueError("step_m must be positive")
    if min(S["max_nodes"], S["render_w"], S["render_h"]) < 1 or S["max_views"] < 0 or S["min_new_cells"] < 0:
        raise ValueError("max_nodes and render size must be positive, max_views and min_new_cells >= 0")
    return S


def _rx(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _ry(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _rz(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def vfov(hfov, aspect=16 / 9):
    return math.degrees(2 * math.atan(math.tan(math.radians(hfov) / 2) / aspect))


def _fib_y(n=FIB_N):
    """Fibonacci sphere in the S15 node frame (forward -Z, up +Y)."""
    d = fib_dirs(n)
    return np.stack([d[:, 0], d[:, 2], d[:, 1]], 1)


def _in_view(dirs, yaw, pitch, fov_h, aspect=16 / 9):
    c = np.asarray(dirs, float) @ (_ry(yaw) @ _rx(pitch))
    z = -c[:, 2]
    th = math.tan(math.radians(fov_h) / 2)
    return (z > 1e-9) & (np.abs(c[:, 0]) <= th * z + 1e-9) & (np.abs(c[:, 1]) <= th / aspect * z + 1e-9)


def ring_count(fov_h, overlap=0.5):
    n = max(2, math.ceil(360.0 / (fov_h * (1.0 - overlap)) - 1e-9))
    return n + n % 2


def _row_rule(pitch, fov_h, overlap):
    s = math.sin(math.radians(fov_h * (1.0 - overlap)) / 2) / max(math.cos(math.radians(pitch)), 1e-9)
    return max(1, math.ceil(360.0 / (2 * math.degrees(math.asin(min(1.0, s)))) - 1e-9))


def _row(prefix, pitch, n):
    step = 360.0 / n
    out = [(prefix + "F", 0.0, pitch)]
    for k in range(1, n // 2 + 1):
        for side, sgn in (("R", -1.0), ("L", 1.0)):
            if len(out) == n:
                break
            yaw = sgn * k * step
            if abs(abs(yaw) - 180.0) < 1e-6:
                out.append((prefix + "B", 180.0, pitch))
            else:
                out.append((prefix + side + ("" if k == 1 else str(k)), yaw, pitch))
    return out


def _hemisphere(fov_h, overlap, row_overlap, pts, covered, sign):
    fv = vfov(fov_h)
    step_p = fv * (1.0 - row_overlap)
    el = sign * np.degrees(np.arcsin(np.clip(pts[:, 1], -1, 1)))
    hemi = el > 1e-9
    cap = "U" if sign > 0 else "D"
    views, prev, k = [], 0.0, 1
    while not covered[hemi].all():
        if prev + step_p >= 90.0 - 1e-9:
            m = _in_view(pts, 0.0, sign * 90.0, fov_h)
            if (covered | m)[hemi].all():
                views.append((cap, 0.0, sign * 90.0))
                covered = covered | m
                break
        p = min(prev + step_p, 90.0)
        band = hemi if p + fv / 2 >= 90.0 else hemi & (el <= p + 1e-9)
        for n in range(_row_rule(p, fov_h, overlap), 65):
            row = _row(f"{cap}{k}", sign * p, n)
            m = np.zeros(len(pts), bool)
            for _, y, q in row:
                m |= _in_view(pts, y, q, fov_h)
            if (covered | m)[band].all():
                break
        else:
            raise RuntimeError(f"no row at pitch {p:.1f} closes the band for FOV {fov_h}")
        views += row
        covered = covered | m
        prev, k = p, k + 1
    return views, covered


_LAYOUTS = {}


def sphere_views(fov_h, overlap=0.5, row_overlap=0.2):
    """S15 D1 + D2: [(dir, yaw, pitch)] relative to the node's forward (+ yaw = left, + pitch = up): ring F R L ... B,
    upper rows and U, lower rows and D; every direction of the Fibonacci sphere falls in a view."""
    key = (round(float(fov_h), 4), round(float(overlap), 4), round(float(row_overlap), 4))
    if key not in _LAYOUTS:
        pts = _fib_y()
        ring = _row("", 0.0, ring_count(fov_h, overlap))
        covered = np.zeros(len(pts), bool)
        for _, y, p in ring:
            covered |= _in_view(pts, y, p, fov_h)
        up, covered = _hemisphere(fov_h, overlap, row_overlap, pts, covered, +1)
        down, covered = _hemisphere(fov_h, overlap, row_overlap, pts, covered, -1)
        _LAYOUTS[key] = ring + up + down
    return list(_LAYOUTS[key])


def sphere_layout(fov_h, overlap=0.5, row_overlap=0.2):
    return [(y, p) for _, y, p in sphere_views(fov_h, overlap, row_overlap)]


def is_ring_dir(d):
    return d in ("F", "FW", "B") or (d[:1] in ("R", "L") and (len(d) == 1 or d[1:].isdigit()))


def node_layout(fov, S, photo=None):
    """[(dir, yaw, pitch, fov)]; ``photo`` = (pitch, hfov) at the trunk: view 1, in place of F when the trunk FOV is
    the photo's, else followed by FW."""
    lay = [(d, y, p, float(fov)) for d, y, p in sphere_views(float(fov), S["overlap"], S["row_overlap"])]
    if photo is None:
        return lay
    ph = ("F", 0.0, float(photo[0]), float(photo[1]))
    if abs(float(fov) - float(photo[1])) < 0.5:
        return [ph] + lay[1:]
    return [ph, ("FW",) + lay[0][1:]] + lay[1:]


def cam_rot(heading, pitch):
    """rub rotation (columns right, up, back) in the corrected frame: heading about +Z (0 = +X, + = left), pitch up."""
    h, p = math.radians(heading), math.radians(pitch)
    f = np.array([math.cos(p) * math.cos(h), math.cos(p) * math.sin(h), math.sin(p)])
    right = np.array([math.sin(h), -math.cos(h), 0.0])
    up = np.cross(right, f)
    return np.stack([right, up, -f], 1)


def heading_of(v):
    return math.degrees(math.atan2(v[1], v[0]))


def view_rays(R, fov_h, w=RAYS_W, h=RAYS_H):
    th = math.tan(math.radians(fov_h) / 2)
    tv = th * h / w * (16 / 9) / (w / h) if False else th / (16 / 9)
    x = ((np.arange(w) + 0.5) / w * 2 - 1) * th
    y = (1 - (np.arange(h) + 0.5) / h * 2) * tv
    X, Y = np.meshgrid(x, y)
    d = np.stack([X.ravel(), Y.ravel(), -np.ones(w * h)], 1)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d @ np.asarray(R).T


def _in_frustum(dirs, R, fov_h, aspect=16 / 9):
    c = np.asarray(dirs, float) @ np.asarray(R, float)
    z = -c[:, 2]
    th = math.tan(math.radians(fov_h) / 2)
    return (z > 1e-9) & (np.abs(c[:, 0]) <= th * z + 1e-9) & (np.abs(c[:, 1]) <= th / aspect * z + 1e-9)


def turbo(t):
    t = float(np.clip(t, 0.0, 1.0))
    r = 0.13572138 + t * (4.61539260 + t * (-42.66032258 + t * (132.13108234 + t * (-152.94239396 + t * 59.28637943))))
    g = 0.09140261 + t * (2.19418839 + t * (4.84296658 + t * (-14.18503333 + t * (4.27729857 + t * 2.82956604))))
    b = 0.10667330 + t * (12.64194608 + t * (-60.58204836 + t * (110.36276771 + t * (-89.90310912 + t * 27.34824973))))
    return [round(float(np.clip(c, 0, 1)), 4) for c in (r, g, b)]


def colour_of(order, n):
    return turbo(0.0 if n <= 1 else (order - 1) / (n - 1))


# -------------------------------------------------------------------------------------------------- E3-E6: plan
EST_SAFETY = 1.5         # S16b: a child's view whose sphere estimate x this is below min_new_cells is not queued
MAX_VIEWS_SAFETY = 1500  # S16b: max_views = 0 (until no view gains) still stops here
CALIB_ON, CALIB = False, []   # profiling switch (scripts set CALIB_ON = True)
_BASE_RAYS = {}


LO_W, LO_H = 16, 9       # S16b F4: the coarse ray grid that ranks views in the queue (48 x 27 decides and counts)
LO_SCALE0 = 3.0          # first guess of new cells at 48 x 27 per new cell at 16 x 9 (then the running median)
PREFETCH = 4             # queue entries looked at to fill one march batch
MARCH_MAXIT = 64         # march steps per planner cast: rays still marching (grazing a surface) count as no hit
COARSE_SAFETY = 1.2      # a coarse-ranked view whose rank x this is below min_new_cells is dropped


def _base_rays(fov, w=RAYS_W, h=RAYS_H):
    """view_rays of a camera looking -Z (identity rotation), cached per FOV and grid."""
    k = (round(float(fov), 4), w, h)
    if k not in _BASE_RAYS:
        _BASE_RAYS[k] = view_rays(np.eye(3), fov, w, h)
    return _BASE_RAYS[k]


class _Planner:
    """S16b. The trunk closes its sphere (S15 order, E5). Then one lazy-greedy queue over the views of the whole tree
    (F2): the views of real nodes and of candidate children, best first by the new reachable cells a view adds. A
    candidate child (F1) is spawned along every generated horizontal view: the longest valid step whose sphere still
    overlaps the generated views by ``min_overlap``. Its views are queued with an estimate from that sphere; the
    first pop marches all the node's views at once (exact hit sets, cached); later pops only recount the cached cells
    against ``covered`` (gains only shrink). A child becomes a real node when its first view is generated."""

    def __init__(self, grid, S):
        self.g, self.S = grid, S
        self.covered = np.zeros(len(grid.reach), bool)      # reachable cells seen within max_dist, incidence ok
        self.known = np.zeros(len(grid.reach), bool)        # cells hit within max_dist by a generated view
        self.n_cov = 0
        self.cos_inc = math.cos(math.radians(S["max_incidence"]))
        self.nodes, self.views, self.log, self.curve = [], [], [], []
        self.n_gen, self.rays, self.n_marched, self.n_children = 0, 0, 0, 0
        self.cand_dirs = fib_dirs(CAND_RAYS)
        self.fib = fib_dirs(FIB_N)
        self.cell_area = (grid.vox * grid.cell) ** 2
        self.ground_level = grid.meta.get("ground_level")
        self.budget = S["max_views"] if S["max_views"] > 0 else MAX_VIEWS_SAFETY
        self.heap, self.waiting, self.seq = [], [], 0
        self.need = min_gain_cells(S, grid.n_reach)
        self.photo_hfov = 60.0
        self.calib = CALIB if CALIB_ON else None   # profiling: (coarse rank, exact new cells) of marched views
        self.lo_scale, self.lo_ratios, self.n_lo = LO_SCALE0, [], 0
        self.reach, self.n_reach = grid.reach, grid.n_reach   # stage 4: the trunk-joined cells (setup_lattice)
        self.lat, self.lat_info, self.cand_pos, self.n_jumps = None, {}, [], 0

    # ---------------------------------------------------------------- rays
    def cast(self, o, d, tmax=np.inf):
        """(cell or -1, distance, coverage-valid) of each ray."""
        g = self.g
        hit, t = g.march(o, d, tmax=tmax, maxit=MARCH_MAXIT)
        self.rays += len(o)
        cell = np.full(len(o), -1, np.int64)
        valid = np.zeros(len(o), bool)
        h = np.flatnonzero(hit >= 0)
        if len(h):
            cell[h] = g.cell_of(hit[h])
            n = g.view_normals(o[h], d[h], t[h])
            cosv = -(n * d[h]).sum(1)
            inc_ok = (np.linalg.norm(n, axis=1) < 1e-6) | (cosv >= self.cos_inc)
            valid[h] = inc_ok & (t[h] <= self.S["max_dist"]) & self.reach[cell[h]]
        return cell, t, valid

    def sphere(self, P):
        """CAND_RAYS rays to max_dist from each point: cells, distances, coverage-valid, each (k, CAND_RAYS)."""
        n = len(self.cand_dirs)
        P = np.atleast_2d(P)
        cell, t, valid = self.cast(np.repeat(P, n, 0), np.tile(self.cand_dirs, (len(P), 1)), tmax=self.S["max_dist"])
        return cell.reshape(len(P), n), t.reshape(len(P), n), valid.reshape(len(P), n)

    def sphere_new_area(self, cell, t, valid):
        """Per ray: the new reachable surface it stands for, in cells (solid angle x t^2 / cell area)."""
        new = valid & ~self.covered[np.maximum(cell, 0)]
        return np.where(new, (4 * math.pi / len(self.cand_dirs)) * t ** 2 / self.cell_area, 0.0)

    def score(self, P):
        """New surface (in cells) each point's sphere would see (stage-2 estimate, kept for callers)."""
        return self.sphere_new_area(*self.sphere(P)).sum(1)

    # ---------------------------------------------------------------- validity (E2)
    def validate(self, P, parent=None):
        """mask, clearance (capped at clearance_m + 0.25 m), height above ground, reason per candidate."""
        g, S = self.g, self.S
        P = np.atleast_2d(P)
        k = len(P)
        ok = np.ones(k, bool)
        why = np.array([""] * k, dtype=object)
        q = g.ijk(P)
        inb = g.inb(q)
        why[~inb] = "outside"
        ok &= inb
        gz = np.full(k, np.nan)
        gz[ok] = g.walk_at(P[ok])                  # the walkable ground (build_walk), not the first voxel below
        hag = P[:, 2] - gz
        lo, hi = S["height_range"]
        bad = ok & ~(np.isfinite(hag) & (hag >= lo - 1e-6) & (hag <= hi + 1e-6))
        why[bad] = "height"
        ok &= ~bad
        if ok.any():                               # cheap reject: the distance field says an occupied voxel is near
            idx = np.flatnonzero(ok)
            near = g.dist[g.flat(q[idx])] < max(1, int(S["clearance_m"] / g.vox) - 1)
            why[idx[near]] = "clearance"
            ok[idx[near]] = False
        clr = np.zeros(k)
        if ok.any():                               # S16b F4: a small window (exact up to clearance_m + 0.25 m)
            clr[ok] = g.clearance(P[ok], cap=S["clearance_m"] + 0.25)
        bad = ok & (clr < S["clearance_m"] - 1e-6)
        why[bad] = "clearance"
        ok &= ~bad
        if ok.any():
            op = np.zeros(k)
            op[ok] = g.open_share(P[ok])
            bad = ok & (op < S["open_min"])
            why[bad] = "enclosed"
            ok &= ~bad
        if parent is not None and ok.any():
            idx = np.flatnonzero(ok)
            free = g.segment_free(np.repeat(np.atleast_2d(parent), len(idx), 0), P[idx])
            why[idx[~free]] = "path blocked"
            ok[idx[~free]] = False
        return ok, clr, hag, why

    def place_trunk(self, p0):
        """The photo position if valid; else at the photo xy, ``cam_height`` over the walkable ground; else the
        nearest valid spot at ``cam_height`` over the walkable ground, searched on rings outward (0.25 m steps)."""
        S, g = self.S, self.g
        ok, clr, hag, why = self.validate(p0[None])
        if ok[0]:
            return p0, float(clr[0]), float(hag[0]), "photo position is valid"
        w = float(g.walk_at(p0[None])[0])
        if np.isfinite(w):
            c = np.array([p0[0], p0[1], w + S["cam_height"]])
            ok, clr, hag, why2 = self.validate(c[None])
            if ok[0]:
                return c, float(clr[0]), float(hag[0]), (f"{why[0]} at the photo position: moved to cam_height over "
                                                          f"the walkable ground at the photo xy")
            why = [f"{why[0]} at the photo position, {why2[0]} at cam_height over its walkable ground"]
        for r in np.arange(0.25, S["trunk_search_m"] + 1e-9, 0.25):
            m = max(8, int(2 * math.pi * r / 0.25))
            a = np.linspace(0, 2 * math.pi, m, endpoint=False)
            X, Y = p0[0] + r * np.cos(a), p0[1] + r * np.sin(a)
            gz = g.walk_at(np.c_[X, Y, np.zeros(m)])
            fin = np.isfinite(gz)
            if not fin.any():
                continue
            C = np.c_[X, Y, gz + S["cam_height"]][fin]
            ok, clr, hag, _ = self.validate(C)
            if ok.any():
                i = int(np.flatnonzero(ok)[0])
                return C[i], float(clr[i]), float(hag[i]), f"{why[0]}: moved {r:.2f} m sideways to the nearest valid spot"
        raise RuntimeError(f"no valid trunk position within {S['trunk_search_m']:g} m of {np.round(p0, 2).tolist()}")

    # ---------------------------------------------------------------- views (E5, F3)
    def make_views(self, node, lay, photo=None):
        trunk = node["depth"] == 0
        seen = np.zeros(FIB_N, bool)
        E = []
        for i, (d, yaw, pitch, fov) in enumerate(lay):
            R = cam_rot(node["heading"] + yaw, pitch)
            ph = trunk and photo is not None and d == "F"
            m = _in_frustum(self.fib, R, fov)
            covers = float((m & ~seen).mean())
            seen |= m
            E.append({"i": i, "dir": d, "yaw": yaw, "pitch": pitch, "fov": fov, "R": R,
                      "o": node["pos"] + (0.0 if ph else OFFSET) * (-R[:, 2]), "covers": covers, "photo": ph,
                      "ring": is_ring_dir(d) and abs(pitch) < 1e-9, "node": node, "order": None, "reason": None,
                      "marched": False, "lo_marched": False, "queued": False, "est": None, "kv": -1})
        node["coverage"] = float(seen.mean())
        node["views"] = E
        return E

    def march_views(self, E, lo=False):
        """All not yet marched views of ``E`` in one batch (F4): unique hit cells and coverage-valid cells, cached.
        ``lo``: the coarse 16 x 9 grid (keys ``lo_*``) that only ranks views in the queue."""
        p, w, h = ("lo_", LO_W, LO_H) if lo else ("", RAYS_W, RAYS_H)
        E = [e for e in E if not e[p + "marched"] and not (lo and e["marched"])]
        if not E:
            return
        nr = w * h
        o = np.repeat(np.array([e["o"] for e in E]), nr, 0)
        d = np.concatenate([_base_rays(e["fov"], w, h) @ e["R"].T for e in E])
        cell, t, valid = self.cast(o, d, tmax=self.S["max_dist"])
        cell, valid = cell.reshape(len(E), nr), valid.reshape(len(E), nr)
        for k, e in enumerate(E):
            c, v = cell[k], valid[k]
            hit = c >= 0
            e[p + "nhit"] = int(hit.sum())
            e[p + "empty"] = 1.0 - e[p + "nhit"] / nr  # F3: no hit within max_dist counts as empty (sky, far ground)
            e[p + "hu"], e[p + "hcnt"] = np.unique(c[hit], return_counts=True)
            e[p + "cu"], e[p + "ccnt"] = np.unique(c[v], return_counts=True)
            e[p + "marched"] = True
            if not lo and e["lo_marched"]:         # calibrate the coarse ranking against the full grid
                lo_new = int((~self.covered[e["lo_cu"]]).sum())
                full = int((~self.covered[e["cu"]]).sum())
                if lo_new >= 5:
                    self.lo_ratios.append(full / lo_new)
                    if len(self.lo_ratios) >= 5:
                        self.lo_scale = float(np.median(self.lo_ratios[-200:]))
                if self.calib is not None:
                    self.calib.append((lo_new * self.lo_scale, full))
        if lo:
            self.n_lo += len(E)
        else:
            self.n_marched += len(E)

    def lo_gain(self, e):
        """Queue rank of a view marched only on the coarse grid: its new coarse cells x the running scale."""
        return float((~self.covered[e["lo_cu"]]).sum()) * self.lo_scale

    def measure(self, e):
        """new_cells (unique new reachable cells), new_frac (share of the rays on them), overlap_frac (share of the
        hits on cells the generated views already hit); returns new_cells. A view never marched on the full grid is
        measured on the coarse one (new_cells scaled, ``res`` "16x9")."""
        p, nr = ("", RAYS_W * RAYS_H) if e["marched"] else ("lo_", LO_W * LO_H)
        newm = ~self.covered[e[p + "cu"]]
        n = int(newm.sum())
        e["new_cells"] = n if not p else int(round(n * self.lo_scale))
        e["new_frac"] = float(e[p + "ccnt"][newm].sum()) / nr
        e["overlap_frac"] = float(e[p + "hcnt"][self.known[e[p + "hu"]]].sum()) / max(1, e[p + "nhit"])
        e["empty"] = e[p + "empty"]
        e["res"] = f"{RAYS_W}x{RAYS_H}" if not p else f"{LO_W}x{LO_H}"
        return e["new_cells"]

    def rule(self, e, overlap=True):
        S = self.S
        if e["photo"]:
            return None
        if e["empty"] > SKY:
            return "sky"
        if e["new_frac"] < S["min_new"] or e["new_cells"] < S["min_new_cells"]:
            return "nothing new"
        if overlap and e["overlap_frac"] < S["min_overlap"]:
            return "no overlap"
        return None

    def generate(self, e):
        newm = ~self.covered[e["cu"]]
        self.n_cov += int(newm.sum())
        self.covered[e["cu"]] = True
        self.known[e["hu"]] = True
        self.n_gen += 1
        e["order"], e["reason"] = self.n_gen, None
        self.curve.append([self.n_gen, round(self.n_cov / max(1, self.n_reach), 5)])

    def trunk_layout(self, node, photo):
        """The trunk's views: the S15 sphere at the trunk FOV (S16d H7 replaces it in the wave planner)."""
        return node_layout(node["fov"], self.S, photo)

    def grow_trunk(self, node, photo=None):
        """The trunk closes its sphere in the S15 order: only sky and "nothing new" are skipped; views below
        min_overlap wait and go one at a time, the one overlapping the generated set most first."""
        E = self.make_views(node, self.trunk_layout(node, photo), photo)
        self.march_views(E)
        deferred = []
        for e in E:
            self.measure(e)
            if self.n_gen >= self.budget:
                e["reason"] = "view cap"
                continue
            r = self.rule(e)                       # S16b: the ring too; deferred views go in overlap order
            if r == "no overlap":
                deferred.append(e)
            elif r:
                e["reason"] = r
            else:
                self.generate(e)
        while deferred and self.n_gen < self.budget:
            for e in list(deferred):
                self.measure(e)
                r = self.rule(e, overlap=False)
                if r:
                    e["reason"] = r
                    deferred.remove(e)
            if not deferred:
                break
            e = max(deferred, key=lambda x: (x["overlap_frac"], -x["i"]))
            deferred.remove(e)
            self.generate(e)
        for e in deferred:
            e["reason"] = "view cap"

    # ---------------------------------------------------------------- children (F1)
    def step_choice(self, pos, heading):
        """F1: candidate steps ``step_m`` along ``heading`` at cam_height over the walkable ground. Each row: step,
        reason ("" = usable), overlap (share of its sphere's hits on cells the generated views hit). The chosen row
        is the longest usable step: valid (E2, free path from ``pos``), not within min_node_gap x step of a node, and
        its sphere overlaps >= min_overlap."""
        g, S = self.g, self.S
        h = math.radians(heading)
        fh = np.array([math.cos(h), math.sin(h)])
        rows = []
        for s in S["step_m"]:
            xy = np.asarray(pos, np.float64)[:2] + s * fh
            gz = float(g.walk_at(np.r_[xy, 0.0][None])[0])
            r = {"step": float(s), "reason": "", "overlap": 0.0}
            if np.isfinite(gz):
                r["pos"] = np.r_[xy, gz + S["cam_height"]]
            else:
                r["reason"] = "no ground"
            rows.append(r)
        idx = [k for k, r in enumerate(rows) if "pos" in r]
        if idx:
            ok, clr, hag, why = self.validate(np.array([rows[k]["pos"] for k in idx]), parent=pos)
            NP = np.array([n["pos"] for n in self.nodes]) if self.nodes else np.zeros((0, 3))
            for k, o_, cl, hg, wy in zip(idx, ok, clr, hag, why):
                r = rows[k]
                r.update(clearance=float(cl), hag=float(hg))
                if not o_:
                    r["reason"] = str(wy)
                elif len(NP) and np.linalg.norm(NP - r["pos"], axis=1).min() < S["min_node_gap"] * r["step"] - 1e-9:
                    r["reason"] = "gap"
        idx = sorted((k for k, r in enumerate(rows) if "pos" in r and not r["reason"]), key=lambda k: -rows[k]["step"])
        chosen = None
        for batch in (idx[:1], idx[1:]):           # F4: the longest valid step alone first, then the rest at once
            if chosen is not None or not batch:
                continue
            cell, t, valid = self.sphere(np.array([rows[k]["pos"] for k in batch]))
            for j, k in enumerate(batch):
                c = cell[j]
                hit = c >= 0
                ov = float(self.known[c[hit]].mean()) if hit.any() else 0.0
                rows[k].update(overlap=ov, cell=c, t=t[j], valid=valid[j])
                if ov < S["min_overlap"]:
                    rows[k]["reason"] = "overlap"
                elif chosen is None:
                    chosen = rows[k]
        for k in idx:
            if rows[k] is not chosen and not rows[k]["reason"]:
                rows[k]["reason"] = "shorter" if "cell" not in rows[k] else "shorter (also usable)"
        return {"rows": rows, "chosen": chosen}

    def spawn_child(self, node, e):
        """F1: the candidate child along the generated horizontal view ``e`` of the real node ``node``; its views
        are queued with estimates from its sphere."""
        S = self.S
        if node["depth"] + 1 > S["max_depth"]:
            return None
        f = -e["R"][:, 2]
        heading = heading_of(f)
        info = self.step_choice(node["pos"], heading)
        trials = [[r["step"], r["reason"] or "ok", round(r["overlap"], 3)] for r in info["rows"]]
        node.setdefault("step_trials", {})[e["dir"]] = trials
        c = info["chosen"]
        vid = f"{node['id']}-{e['dir']}"
        if c is None:
            self.log.append(f"{vid}: no usable step " + ", ".join(f"{s:g} {w}" for s, w, _ in trials))
            return None
        w = self.sphere_new_area(c["cell"], c["t"], c["valid"])
        total = float(w.sum())
        if total < self.need:
            self.log.append(f"{vid} +{c['step']:g} m: sphere adds {total:.0f} < {self.need:.0f} cells")
            return None
        depth = node["depth"] + 1
        child = {"id": None, "parent": node["id"], "depth": depth, "via_view": vid, "pos": c["pos"],
                 "heading": heading, "fov": fov_for_depth(S["fov_schedule"], depth, self.photo_hfov),
                 "clearance": c["clearance"], "hag": c["hag"], "step": c["step"], "est_new": total, "real": False,
                 "step_overlap": c["overlap"], "sphere": (c["cell"], c["t"], c["valid"])}
        for v in self.make_views(child, node_layout(child["fov"], S)):
            v["emask"] = _in_frustum(self.cand_dirs, v["R"], v["fov"])
            v["est"] = float(w[v["emask"]].sum())
            if v["est"] * EST_SAFETY >= S["min_new_cells"]:
                self.push(v, v["est"])
        self.n_children += 1
        self.cand_pos.append(child["pos"])
        return child

    # ---------------------------------------------------------------- stage 4: lattice, jumps, joined reach
    def setup_lattice(self, trunk):
        """The probe lattice of the grid (format 3) at cam_height over the walkable ground: E2-valid points, free
        moves between 8-neighbours, the component joined to the trunk. The coverage cells become the surface cells
        a joined valid point sees within max_dist at incidence < max_incidence (``reach``); cells no free path from
        the trunk leads to (islands) and cells no valid position sees are not counted."""
        g, S = self.g, self.S
        L = g.lat
        if L is None or not len(L["pos"]):
            return
        t0 = time.perf_counter()
        P = L["pos"].astype(np.float64)
        P[:, 2] = g.walk_at(P) + S["cam_height"]
        ok = np.isfinite(P[:, 2])
        clr, hag = np.zeros(len(P)), np.zeros(len(P))
        if ok.any():
            idx = np.flatnonzero(ok)
            ok[idx], clr[idx], hag[idx], _ = self.validate(P[idx])
        ij = L["ij"].astype(np.int64)
        W = int(ij[:, 1].max()) + 3
        key = (ij[:, 0] + 1) * W + ij[:, 1] + 1
        order = np.argsort(key)
        A, B = [], []
        for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1)):
            tk = key + di * W + dj
            pos = np.clip(np.searchsorted(key[order], tk), 0, len(key) - 1)
            hit = key[order][pos] == tk
            A.append(np.flatnonzero(hit))
            B.append(order[pos[hit]])
        A, B = np.concatenate(A), np.concatenate(B)
        m = ok[A] & ok[B]
        A, B = A[m], B[m]
        if len(A):
            f = g.segment_free(P[A], P[B])
            A, B = A[f], B[f]
        lab = np.arange(len(P))
        while len(A):                               # connected components: label propagation + pointer jumping
            mn = np.minimum(lab[A], lab[B])
            new = lab.copy()
            np.minimum.at(new, A, mn)
            np.minimum.at(new, B, mn)
            new = new[new]
            if np.array_equal(new, lab):
                break
            lab = new
        link = L["step"] * 1.5
        d0 = np.linalg.norm(P - trunk, axis=1)
        src = np.flatnonzero(ok & (d0 <= link))
        if len(src):
            src = src[g.segment_free(np.repeat(trunk[None], len(src), 0), P[src])]
        joined = np.isin(lab, np.unique(lab[src])) & ok if len(src) else np.zeros(len(P), bool)
        EA, EB = np.r_[A, B], np.r_[B, A]
        o = np.argsort(EA, kind="stable")
        self.lat = {"P": P, "ok": ok, "clr": clr, "hag": hag, "joined": joined, "link": link,
                    "indptr": np.r_[0, np.cumsum(np.bincount(EA, minlength=len(P)))], "nbr": EB[o],
                    "w": np.linalg.norm(P[EA[o]] - P[EB[o]], axis=1)}
        near = L["pt"].astype(np.float32) <= S["max_dist"]
        rj, rv = np.zeros(len(g.surf), bool), np.zeros(len(g.surf), bool)
        rj[L["pc"][joined[L["pp"]] & near]] = True
        rv[L["pc"][ok[L["pp"]] & near]] = True
        rj &= g.surf
        rv &= g.surf
        # stage 4 run 1: the trunk's lattice component held only 1,112 of 1,831 valid points (fragmented by
        # segment_free on 2 m moves), so the counted cells are those any valid lattice point sees (lead's rule)
        if rv.any():
            self.reach, self.n_reach = rv, int(rv.sum())
        self.lat_info = {"points": int(len(P)), "valid": int(ok.sum()), "moves": int(len(A)),
                         "components": int(len(np.unique(lab[ok]))), "joined": int(joined.sum()),
                         "trunk_links": int(len(src)), "reach_joined": int(rj.sum()), "reach_valid": int(rv.sum()),
                         "reach_grid": int(g.n_reach), "s": round(time.perf_counter() - t0, 3)}

    def spawn_jumps(self, nd):
        """Stage 4 (G1): candidate children reached from a real node along free lattice moves (Dijkstra up to
        ``jump_m`` of path), not only straight along its generated ring views. Per 45 deg sector the farthest
        lattice point that keeps ``min_node_gap`` x its distance from every node and candidate and whose sphere
        overlaps the generated views by >= min_overlap; its sphere must add >= the growth floor."""
        L, S, g = self.lat, self.S, self.g
        if L is None or S["jump_m"] <= 0 or nd["depth"] + 1 > S["max_depth"]:
            return
        p = nd["pos"]
        P = L["P"]
        d0 = np.linalg.norm(P - p, axis=1)
        src = np.flatnonzero(L["ok"] & (d0 <= L["link"]))   # any component: F1 steps cross between them
        if len(src):
            src = src[g.segment_free(np.repeat(p[None], len(src), 0), P[src])]
        if not len(src):
            return
        dist = {int(k): float(d0[k]) for k in src}
        prev = {int(k): -1 for k in src}
        heap = [(v, k) for k, v in dist.items()]
        heapq.heapify(heap)
        ip, nb, w = L["indptr"], L["nbr"], L["w"]
        while heap:
            dk, k = heapq.heappop(heap)
            if dk > dist[k]:
                continue
            for j in range(ip[k], ip[k + 1]):
                q, nd_ = int(nb[j]), dk + w[j]
                if nd_ <= S["jump_m"] and nd_ < dist.get(q, math.inf):
                    dist[q], prev[q] = nd_, k
                    heapq.heappush(heap, (nd_, q))
        K = np.fromiter(dist.keys(), np.int64)
        V = P[K] - p
        s = np.hypot(V[:, 0], V[:, 1])
        keep = s >= min(S["step_m"])
        others = [n["pos"] for n in self.nodes] + self.cand_pos
        if others and keep.any():
            O = np.array(others)
            md = np.full(len(K), np.inf)
            for a in range(0, len(O), 256):
                md = np.minimum(md, np.linalg.norm(P[K][:, None, :2] - O[None, a:a + 256, :2], axis=2).min(1))
            keep &= md >= S["min_node_gap"] * s - 1e-9
        if not keep.any():
            return
        K, V, s = K[keep], V[keep], s[keep]
        sector = (np.floor((np.degrees(np.arctan2(V[:, 1], V[:, 0])) + 22.5) / 45.0).astype(np.int64)) % 8
        tries = {}
        for k in np.argsort(-s):
            lst = tries.setdefault(int(sector[k]), [])
            if len(lst) < 3 and (not lst or s[k] <= s[lst[-1]] - 2.0):
                lst.append(int(k))
        chosen = {}
        for r in range(3):
            batch = [(sec, lst[r]) for sec, lst in tries.items() if sec not in chosen and len(lst) > r]
            if not batch:
                break
            cell, t, valid = self.sphere(P[K[[k for _, k in batch]]])
            for j, (sec, k) in enumerate(batch):
                c = cell[j]
                hit = c >= 0
                ov = float(self.known[c[hit]].mean()) if hit.any() else 0.0
                if ov >= S["min_overlap"]:
                    chosen[sec] = (k, ov, c, t[j], valid[j])
        for sec, (k, ov, c, t, valid) in sorted(chosen.items()):
            wv = self.sphere_new_area(c, t, valid)
            total = float(wv.sum())
            vid = f"{nd['id']}-J{sec}"
            if total < self.need:
                self.log.append(f"{vid} +{s[k]:.1f} m: sphere adds {total:.0f} < {self.need:.0f} cells")
                continue
            lk = int(K[k])
            path = [lk]
            while prev[path[-1]] >= 0:
                path.append(prev[path[-1]])
            depth = nd["depth"] + 1
            child = {"id": None, "parent": nd["id"], "depth": depth, "via_view": vid, "pos": P[lk].copy(),
                     "heading": heading_of(np.r_[V[k, :2], 0.0]), "fov": fov_for_depth(S["fov_schedule"], depth,
                                                                                       self.photo_hfov),
                     "clearance": float(L["clr"][lk]), "hag": float(L["hag"][lk]), "step": float(s[k]),
                     "est_new": total, "real": False, "step_overlap": ov, "sphere": (c, t, valid), "jump": True,
                     "path": [p.copy()] + [P[q].copy() for q in path[::-1]]}
            for v in self.make_views(child, node_layout(child["fov"], S)):
                v["emask"] = _in_frustum(self.cand_dirs, v["R"], v["fov"])
                v["est"] = float(wv[v["emask"]].sum())
                if v["est"] * EST_SAFETY >= S["min_new_cells"]:
                    self.push(v, v["est"])
            self.n_children += 1
            self.n_jumps += 1
            self.cand_pos.append(child["pos"])

    def refresh_est(self, nd):
        """Estimates of the node's unmarched views against the current coverage (its cached sphere, no marching)."""
        w = self.sphere_new_area(*nd["sphere"])
        for v in nd["views"]:
            if not v["marched"]:
                v["est"] = float(w[v["emask"]].sum())

    def gap_ok(self, nd):
        P = np.array([n["pos"] for n in self.nodes])
        return bool(np.linalg.norm(P - nd["pos"], axis=1).min() >= self.S["min_node_gap"] * nd["step"] - 1e-9)

    def realize(self, nd):
        nd["id"], nd["real"] = f"N{len(self.nodes)}", True
        nd["clearance"] = float(self.g.clearance(nd["pos"][None])[0])
        self.nodes.append(nd)
        self.march_views(nd["views"], lo=True)      # views whose estimate was too low to queue: coarse rank now
        for v in nd["views"]:
            if not v["queued"] and not v["order"] and not v["reason"]:
                pr = self.measure(v) if v["marched"] else self.lo_gain(v)
                if pr * EST_SAFETY >= self.S["min_new_cells"]:
                    self.push(v, pr)
        self.spawn_jumps(nd)

    def coverage(self):
        return float(self.n_cov / max(1, self.n_reach))

    # ---------------------------------------------------------------- the queue (F2)
    def push(self, e, prio):
        e["queued"] = True
        heapq.heappush(self.heap, (-float(prio), e["node"]["depth"], self.seq, e))
        self.seq += 1

    def release(self):
        """Views waiting for overlap whose (stale, upper-bound) gain beats the queue's top are re-checked once per
        change of the generated set; those that overlap now go back to the queue."""
        if not self.waiting:
            return
        top = -self.heap[0][0] if self.heap else -math.inf
        keep = []
        while self.waiting and -self.waiting[0][0] >= top:
            item = heapq.heappop(self.waiting)
            e = item[2]
            if e["node"].get("dead"):
                continue
            if e["kv"] == self.n_gen:
                keep.append(item)
                continue
            e["kv"] = self.n_gen
            g = self.measure(e)
            r = self.rule(e)
            if r == "no overlap":
                keep.append((-g, item[1], e))
            elif r:
                e["reason"] = r
            else:
                self.push(e, g)
        for it in keep:
            heapq.heappush(self.waiting, it)

    def greedy(self):
        S = self.S
        while True:
            if self.n_gen >= self.budget:
                return f"view budget {S['max_views']}" if S["max_views"] > 0 else f"view safety cap {MAX_VIEWS_SAFETY}"
            if self.coverage() >= S["target_coverage"]:
                return f"target coverage {S['target_coverage']:.2f} reached"
            self.release()
            if not self.heap:
                return (f"no view adds >= {S['min_new_cells']} new reachable cells and >= {S['min_new']:.0%} of its "
                        f"rays with overlap >= {S['min_overlap']:.2f} ({len(self.waiting)} views wait for overlap)")
            _, _, _, e = heapq.heappop(self.heap)
            nd = e["node"]
            if nd.get("dead") or e["order"] or e["reason"]:
                continue
            if not e["marched"]:                   # ranked by an estimate: refresh it (cheap) before marching
                if e["lo_marched"]:
                    pr = self.lo_gain(e)
                else:
                    self.refresh_est(nd)
                    pr = e["est"]
                if pr * (COARSE_SAFETY if e["lo_marched"] else EST_SAFETY) < S["min_new_cells"]:
                    e["queued"] = False            # dropped; measured if its node becomes real
                    continue
                if self.heap and pr < -self.heap[0][0]:
                    self.push(e, pr)
                    continue
                # F4: one march call per batch; the batch also takes the views in the same state among the next
                # PREFETCH queue entries (in an uncapped plan nearly every queued view is marched sooner or later)
                top = [it[3] for it in heapq.nsmallest(PREFETCH, self.heap) if not it[3]["node"].get("dead")]
                if not e["lo_marched"]:            # sphere estimate on top: the queued views of its node, coarse
                    nds = {id(nd): nd}
                    nds.update((id(v["node"]), v["node"]) for v in top if not v["lo_marched"] and not v["marched"])
                    batch = []
                    for n_ in nds.values():
                        if n_ is not nd:
                            self.refresh_est(n_)
                        batch += [v for v in n_["views"] if v["queued"] and not v["lo_marched"] and not v["marched"]
                                  and (v["est"] or 0.0) * EST_SAFETY >= S["min_new_cells"]]
                    self.march_views(batch, lo=True)
                    self.push(e, self.lo_gain(e))
                    continue
                self.march_views([e] + [v for v in top if v["lo_marched"] and not v["marched"]])
            g = self.measure(e)
            r = self.rule(e, overlap=False)
            if r:                                  # sky, or nothing new: final (gains only shrink)
                e["reason"] = r
                continue
            if self.heap and g < -self.heap[0][0]:
                self.push(e, g)                    # lazy greedy: no longer the best
                continue
            if e["overlap_frac"] < S["min_overlap"]:
                e["kv"] = self.n_gen
                heapq.heappush(self.waiting, (-float(g), self.seq, e))
                self.seq += 1
                continue
            if not nd["real"]:
                if not self.gap_ok(nd):
                    nd["dead"] = True
                    self.log.append(f"candidate via {nd['via_view']} +{nd['step']:g} m: too close to a node, dropped")
                    continue
                if len(self.nodes) >= S["max_nodes"]:
                    self.push(e, g)
                    return f"node cap {S['max_nodes']}"
                self.realize(nd)
            self.generate(e)
            if e["ring"]:
                self.spawn_child(nd, e)

    def run(self, photo_pose):
        S = self.S
        c2w = np.asarray(photo_pose.get("c2w", np.eye(4)), np.float64)
        p0 = np.asarray(photo_pose.get("position", c2w[:3, 3]), np.float64)
        f = -c2w[:3, 2]
        heading = float(photo_pose.get("heading", heading_of(f) if np.hypot(f[0], f[1]) > 1e-6 else 0.0))
        pitch = float(photo_pose.get("pitch", math.degrees(math.asin(np.clip(f[2], -1, 1)))))
        hfov = float(photo_pose.get("hfov", 60.0))
        pos, clr, hag, how = self.place_trunk(p0)
        self.trunk_moved = float(np.linalg.norm(pos - p0))
        self.trunk_moved_xy = float(np.linalg.norm(pos[:2] - p0[:2]))
        self.photo_position = p0
        self.trunk_how = how
        self.log.append(f"trunk: {how}; moved {self.trunk_moved:.2f} m")
        self.photo_hfov = hfov
        if S["jump_m"] > 0:                        # stage 4, experimental: off by default (see the brief's Status)
            self.setup_lattice(pos)
            self.need = min_gain_cells(S, self.n_reach)
        root = {"id": "N0", "parent": None, "depth": 0, "via_view": None, "pos": pos, "heading": heading,
                "fov": fov_for_depth(S["fov_schedule"], 0, hfov), "clearance": clr, "hag": hag, "step": None,
                "real": True}
        root["clearance"] = float(self.g.clearance(pos[None])[0])
        self.nodes.append(root)
        self.grow_trunk(root, photo=(pitch, hfov))
        for e in root["views"]:
            if e["order"] and e["ring"] and self.n_gen < self.budget:
                self.spawn_child(root, e)
        if self.n_gen < self.budget:
            self.spawn_jumps(root)
        self.stop = self.greedy()
        self.finalize()
        return self

    def finalize(self):
        """Every view of a real node gets its final numbers and reason (generated views keep theirs)."""
        st = self.stop
        tail = ("view cap" if st.startswith("view") else "target reached" if st.startswith("target")
                else "node cap" if st.startswith("node") else "not picked")
        for nd in self.nodes:
            self.march_views(nd["views"], lo=True)     # never fully marched: final numbers on the coarse grid
            for e in nd["views"]:
                if "new_frac" not in e:
                    self.measure(e)
                if e["order"] or e["reason"]:
                    continue
                self.measure(e)
                e["reason"] = self.rule(e, overlap=not (nd["depth"] == 0 and e["ring"])) or tail
            nd["generated"] = sum(1 for e in nd["views"] if e["order"])
        self.views = [dict(e, node=nd["id"], level=nd["depth"], id=f"{nd['id']}-{e['dir']}")
                      for nd in self.nodes for e in nd["views"]]


def _level_stats(P):
    out = {}
    for n in P.nodes:
        s = out.setdefault(str(n["depth"]), {"fov": round(n["fov"], 2), "nodes": 0, "views": 0, "generated": 0,
                                              "skipped": 0, "skip_reasons": {}})
        mine = [v for v in P.views if v["node"] == n["id"]]
        s["nodes"] += 1
        s["views"] += len(mine)
        s["generated"] += sum(1 for v in mine if v["order"])
        for v in mine:
            if not v["order"]:
                s["skipped"] += 1
                s["skip_reasons"][v["reason"]] = s["skip_reasons"].get(v["reason"], 0) + 1
    return out


def plan(grid, settings=None, photo_pose=None, state=None, method=None) -> dict:
    """E7: the growth tree on ``grid`` (corrected frame). ``photo_pose``: {"c2w": 4x4 rub in the corrected frame,
    "hfov": deg} (or "position" / "heading" / "pitch"); None = origin, heading +X, 60 deg. Returns tree.json v3.
    Raises UpAxisError (and plans nothing) when ``check_up`` fails on the grid or on the planned nodes. ``state``: a
    dict that receives the coverage arrays ("covered", "known": bool over the grid's coverage cells)."""
    t0 = time.perf_counter()
    settings = dict(settings or {})
    method = str(method or settings.get("growth") or "mould").lower()   # S17: the mould planner is the default
    settings["growth"] = method
    S = normalize_settings(settings)
    if grid.walk is None or (grid.lat is None and S["jump_m"] > 0):
        finish_grid(grid, log=lambda s: None)
    gate = grid.meta.get("up_check") or check_up(grid)
    if not gate["ok"]:
        raise UpAxisError("up-axis check failed, nothing planned: " + "; ".join(gate["problems"]))
    t_gate = time.perf_counter() - t0
    wave = S["growth"] in ("wave", "mould")       # both number views outward and pass check_order
    if S["growth"] == "wave":
        from gigasplat.plan.tree_wave import WavePlanner as Cls
    elif S["growth"] == "mould" and S["objective"] == "viewer" and S.get("walk_variant"):
        from gigasplat.plan.walk_plan import WalkMould as Cls           # walk plan: stations along his walk
    elif S["growth"] == "mould" and S["objective"] == "viewer":
        from gigasplat.plan.viewer_plan import ViewerMould as Cls       # S18 V1
    elif S["growth"] == "mould":
        from gigasplat.plan.mould_plan import MouldPlanner as Cls
    else:
        Cls = _Planner
    P = Cls(grid, S).run(photo_pose or {"position": [0.0, 0.0, 0.0], "heading": 0.0,
                                                                        "pitch": 0.0, "hfov": 60.0})
    t_plan = time.perf_counter() - t0 - t_gate
    node_gate = check_up(grid, nodes=[n["pos"] for n in P.nodes], base=gate, tiers=[n.get("tier", 0) for n in P.nodes])
    if not node_gate["ok"]:
        raise UpAxisError("planned nodes failed the up-axis check: " + "; ".join(node_gate["problems"][:5]))
    if state is not None:
        state.update(covered=P.covered.copy(), known=P.known.copy(), reach=(grid.reach if wave else P.reach).copy())
    gen = sorted((v for v in P.views if v["order"]), key=lambda v: v["order"])
    n = len(gen)
    views = []
    by_id = {nd["id"]: nd for nd in P.nodes + getattr(P, "pruned_nodes", [])}
    for v in P.views:
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = v["R"], v["o"]
        views.append({"id": v["id"], "node": v["node"], "dir": v["dir"], "order": v["order"],
                      "skipped": v["order"] is None, "skip_reason": v["reason"],
                      "known": round(v["overlap_frac"], 4), "empty": round(v["empty"], 4),
                      "new_frac": round(v["new_frac"], 4), "overlap_frac": round(v["overlap_frac"], 4),
                      "fov_h_deg": round(float(v["fov"]), 4), "w": S["render_w"], "h": S["render_h"],
                      "c2w": np.round(c2w, 7).tolist(),
                      "image": f"views/{v['order']:03d}_{v['id']}.png" if v["order"] else None,
                      "color": colour_of(v["order"], n) if v["order"] else GREY, "level": v["level"],
                      "yaw_deg": round(float(v["yaw"]), 4), "pitch_deg": round(float(v["pitch"]), 4),
                      "covers": round(v["covers"], 4), "new_cells": int(v["new_cells"]), "res": v.get("res"),
                      "grown_order": v.get("grown"), "round": v.get("round"),
                      **{k: v[k] for k in ("anchor", "round_pick", "second_look", "look_back", "behind_wall", "chain", "rung", "rung_kind", "goal_view", "ring_goal", "one_hop", "hop_overlap", "frontier", "req", "station_shown_empty", "sky_share", "near_share",
                                                   "depth_median_m") if k in v},
                      **({"gen": v.get("gen"), "request": v.get("request"), "gen_k": v.get("gen_k")}
                         if method == "mould" else {}),
                      "ring": by_id[v["node"]].get("ring"), "tier": by_id[v["node"]].get("tier", 0),
                      "geo_dist": None if by_id[v["node"]].get("geo") is None else round(by_id[v["node"]]["geo"], 3)})
    nodes = []
    for nd in P.nodes:
        h = math.radians(nd["heading"])
        nodes.append({"id": nd["id"], "parent": nd["parent"], "depth": nd["depth"], "level": nd["depth"],
                      "via_view": nd["via_view"], "position": np.round(nd["pos"], 6).tolist(),
                      "forward": [round(math.cos(h), 7), round(math.sin(h), 7), 0.0],
                      "fov_h_deg": round(float(nd["fov"]), 4), "coverage": round(nd.get("coverage", 0.0), 4),
                      "height_above_ground": round(float(nd["hag"]), 3), "clearance": round(float(nd["clearance"]), 3),
                      "step_m": nd["step"], "generated": nd.get("generated", 0),
                      "est_new": round(float(nd.get("est_new", 0.0)), 1),
                      "step_overlap": None if nd.get("step_overlap") is None else round(nd["step_overlap"], 3),
                      "step_trials": nd.get("step_trials", {}), "jump": bool(nd.get("jump", False)),
                      "tier": nd.get("tier", 0), "ring": nd.get("ring"),
                      "geo_dist": None if nd.get("geo") is None else round(nd["geo"], 3),
                      **({"gen": nd.get("gen")} if method == "mould" else {}),
                      **({"path": np.round(np.array(nd["path"]), 3).tolist()} if nd.get("path") else {})})
    up = grid.meta.get("up", [0.0, 0.0, 1.0])
    tree = {"version": VERSION, "frame": "corrected (+Z up) = frame_fix @ S15 Blender frame",
            "up": up, "frame_fix": grid.meta.get("frame_fix", np.eye(4).tolist()),
            "trunk_moved_m": round(P.trunk_moved, 3), "trunk_moved_xy_m": round(P.trunk_moved_xy, 3),
            "trunk_note": P.trunk_how, "photo_position": np.round(P.photo_position, 4).tolist(),
            "coverage_total": round(P.coverage(), 4),
            **({"viewer": P.viewer_info()} if hasattr(P, "viewer_info") else {}),
            "coverage_of": ("reachable surface cells joined to the trunk: seen within max_dist at incidence < "
                            "max_incidence from a valid lattice point that free moves join to the trunk"
                            if P.lat is not None else "reachable surface cells (Grid.reach)"),
            "coverage_grid_reach": round(float((P.covered & grid.reach).sum()) / max(1, grid.n_reach), 4),
            "reachable_cells": P.n_reach, "lattice": P.lat_info,
            "stop_reason": P.stop, "min_gain_cells": P.need, "settings": S,
            "fov_schedule": S["fov_schedule"], "n_generated": n, "points": "points.npz", "nodes": nodes,
            "views": views, "curve": P.curve, "curve_of": "[generated views, coverage_total after that view]",
            "up_check": {k: gate.get(k) for k in ("ok", "up_share", "deep_share", "far_up_share", "plane_share",
                                                  "ground_level")},
            "summary": {"plan_s": round(t_plan, 2), "gate_s": round(t_gate, 2), "rays": P.rays,
                        "nodes": len(P.nodes), "generated": n, "marched_views": P.n_marched, "coarse_views": P.n_lo,
                        "lo_scale": round(P.lo_scale, 3),
                        "children_spawned": P.n_children, "jumps_spawned": P.n_jumps,
                        "jump_nodes": sum(1 for x in P.nodes if x.get("jump")), "reachable_cells": P.n_reach,
                        "reachable_cells_grid": grid.n_reach,
                        "levels": _level_stats(P), "log": P.log[-400:]}}
    if wave:
        from gigasplat.plan.tree_order import OrderError, check_order
        tree["coverage_of"] = ("reachable surface cells (Grid.reach); a view's new cells count over every surface "
                               "cell, so up tiers get credit for tops the 1.6 m probes do not see")
        tree["wave"] = P.info()
        if method == "mould":
            tree["generations"] = P.generations       # S17c E4: [{gen, band, round, views, requests: [[view ids]]}]
            if getattr(P, "requests_out", None) is not None:
                tree["requests"] = P.requests_out     # S20 Z12: the requests at export [{request, gens, views}]
            if getattr(P, "fusion_out", None) is not None:
                tree["fusion"] = P.fusion_out         # N1c W5: every frame of the fusion, fusion-only frames apart
        t1 = time.perf_counter()
        rep = check_order(tree, grid, field=P.field)
        tree["order_check"] = rep
        tree["summary"]["order_check_s"] = round(time.perf_counter() - t1, 2)
        if not rep["ok"]:
            raise OrderError("order check failed: " + "; ".join(rep["problems"]))
    return tree
