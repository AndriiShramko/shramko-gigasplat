"""Visibility (spec §4.4) and the voxel ray march it shares with the L0 probe (§2).

Sample x is visible from camera c when it projects inside the image with a 2 % border, angle(n, c − x) ≤ 85°, and a
march from ``x + 1.5·v·n`` to c in steps of v/2 meets no occupied voxel. Only samples within ``max_dist`` (the caller
passes 1.5·d_max) of c are tested. Cameras with the same centre share one march per sample. All lengths are world.

Lead decisions (S4b, S4c): the planner marches on ``visibility_occupancy`` (built once per proxy and cached): voxel
``max(v, 2 × median nearest-neighbour splat spacing)`` (``proxy.vis_v``), dilated by one voxel over the 26 neighbours,
so sparse surfaces (mock density 20 at v = 0.1 m) do not leak sightlines. The march start moves out by the dilation:
``x + (1.5 + dilate)·v_vis·n``, so a sample does not hit the dilated layer of its own surface.
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat.geometry.proxy import cell_index, pack_keys, unpack_keys

BORDER = 0.02
MAX_ANGLE_DEG = 85.0
START_OFFSET = 1.5  # × v along the normal
DENSE_MAX = 1 << 27  # cells of the dense bool occupancy grid (128 MB); larger scenes use the sorted keys
STEP_BLOCK = 64  # march steps evaluated per round (rays that hit leave early)
RAY_CHUNK = 1 << 14
DIST_CAP = 8  # Chebyshev distance field cap (voxels) for the empty-space skip of the march


def _dilate_axis(g: np.ndarray, ax: int) -> np.ndarray:
    out = g.copy()
    a, b = [slice(None)] * 3, [slice(None)] * 3
    a[ax], b[ax] = slice(1, None), slice(None, -1)
    out[tuple(a)] |= g[tuple(b)]
    out[tuple(b)] |= g[tuple(a)]
    return out


def _dilate_faces(g: np.ndarray) -> np.ndarray:
    """One ring over the 6 face neighbours (each axis shifted from the undilated grid)."""
    out = g.copy()
    for ax in range(3):
        a, b = [slice(None)] * 3, [slice(None)] * 3
        a[ax], b[ax] = slice(1, None), slice(None, -1)
        out[tuple(a)] |= g[tuple(b)]
        out[tuple(b)] |= g[tuple(a)]
    return out


def _offsets(dilate: int, faces: bool) -> np.ndarray:
    rng = np.arange(-dilate, dilate + 1)
    offs = np.stack(np.meshgrid(rng, rng, rng, indexing="ij"), -1).reshape(-1, 3)
    return offs[np.abs(offs).sum(1) <= dilate] if faces else offs


class Occupancy:
    """Occupied voxels for fast point lookup. ``dilate=1`` also marks the 26 neighbours of every occupied voxel, so a
    point is "in" iff it lies within one voxel (Chebyshev) of an occupied one; with ``faces=True`` only the 6 face
    neighbours per ring (L1 ball)."""

    def __init__(self, keys, v: float, origin, dilate: int = 0, faces: bool = False):
        self.v = float(v)
        self.origin = np.asarray(origin, np.float64)
        self.dilate = int(dilate)
        self.faces = bool(faces)
        ijk = unpack_keys(np.asarray(keys, np.int64))
        self.empty = len(ijk) == 0
        self.grid = self.keys = None
        if self.empty:
            self.lo, self.hi = np.zeros(3, np.int64), -np.ones(3, np.int64)
            return
        self.lo, self.hi = ijk.min(0) - dilate, ijk.max(0) + dilate
        shape = self.hi - self.lo + 1
        if int(np.prod(shape)) <= DENSE_MAX:
            g = np.zeros(tuple(int(s) for s in shape), bool)
            r = ijk - self.lo
            g[r[:, 0], r[:, 1], r[:, 2]] = True
            for _ in range(dilate):
                if faces:
                    g = _dilate_faces(g)
                else:
                    for ax in range(3):
                        g = _dilate_axis(g, ax)
            self.grid = g
        else:
            if dilate:
                ijk = (ijk[:, None, :] + _offsets(dilate, faces)[None]).reshape(-1, 3)
            self.keys = np.unique(pack_keys(ijk))

    @classmethod
    def from_proxy(cls, proxy, dilate: int = 0, faces: bool = False) -> "Occupancy":
        return cls(proxy.occupied, proxy.v, proxy.origin, dilate, faces)

    @property
    def start_offset(self) -> float:
        """March start distance along the normal in voxels: 1.5 outside the (dilated) surface layer."""
        return START_OFFSET + self.dilate

    def distance_field(self) -> np.ndarray | None:
        """Chebyshev distance (voxels, capped at ``DIST_CAP``) of every grid cell to the nearest occupied cell;
        0 = occupied. Dense grids only, built on first use."""
        if self.grid is None:
            return None
        if getattr(self, "_dist", None) is None:
            dist = np.full(self.grid.shape, DIST_CAP, np.uint8)
            cur = self.grid
            dist[cur] = 0
            for r in range(1, DIST_CAP):
                nxt = cur
                for ax in range(3):
                    nxt = _dilate_axis(nxt, ax)
                dist[nxt & ~cur] = r
                cur = nxt
                if cur.all():
                    break
            self._dist = dist
        return self._dist

    def distance_at(self, points) -> np.ndarray:
        """Lower bound of the Chebyshev voxel distance of each point's cell to the nearest occupied cell (0 = occupied);
        outside the grid box the distance to the box."""
        p = np.asarray(points, np.float64).reshape(-1, 3)
        ijk = cell_index(p, self.origin, self.v)
        out_d = np.maximum(np.maximum(self.lo - ijk, ijk - self.hi), 0).max(1)
        inside = out_d == 0
        d = out_d.astype(np.int64)
        r = ijk[inside] - self.lo
        d[inside] = self.distance_field()[r[:, 0], r[:, 1], r[:, 2]]
        return d

    @property
    def bounds(self):
        """World AABB (min, max) of the occupied (dilated) voxels."""
        return self.origin + self.lo * self.v, self.origin + (self.hi + 1) * self.v

    def at(self, points) -> np.ndarray:
        p = np.asarray(points, np.float64).reshape(-1, 3)
        out = np.zeros(len(p), bool)
        if self.empty or not len(p):
            return out
        ijk = cell_index(p, self.origin, self.v)
        inside = np.all((ijk >= self.lo) & (ijk <= self.hi), axis=1)
        if self.grid is not None:
            r = ijk[inside] - self.lo
            out[inside] = self.grid[r[:, 0], r[:, 1], r[:, 2]]
        else:
            k = pack_keys(ijk[inside])
            i = np.clip(np.searchsorted(self.keys, k), 0, len(self.keys) - 1)
            out[inside] = self.keys[i] == k
        return out


VIS_DILATE = 1  # lead: dilated occupancy for visibility (one ring, 26 neighbours since S4c)


def visibility_occupancy(proxy) -> Occupancy:
    """The occupancy every planner visibility test marches on: the ``proxy.vis_v`` grid (``max(v, 2·spacing)``; the
    plain v grid for a proxy without one) dilated by ``VIS_DILATE`` over the 26 neighbours, built once per proxy and
    cached on it."""
    occ = proxy.__dict__.get("_vis_occupancy")
    if occ is None:
        vis_v = getattr(proxy, "vis_v", 0.0)
        if vis_v and getattr(proxy, "vis_occupied", None) is not None:
            occ = Occupancy(proxy.vis_occupied, vis_v, proxy.origin, dilate=VIS_DILATE)
        else:
            occ = Occupancy.from_proxy(proxy, dilate=VIS_DILATE)
        proxy.__dict__["_vis_occupancy"] = occ
    return occ


def first_hit(occ: Occupancy, start, direction, n_steps, step: float) -> np.ndarray:
    """Index k of the first occupied point ``start + k·step·direction`` with k < n_steps; −1 where none."""
    start = np.asarray(start, np.float64).reshape(-1, 3)
    direction = np.asarray(direction, np.float64).reshape(-1, 3)
    n_steps = np.broadcast_to(np.asarray(n_steps, np.int64), (len(start),))
    first = np.full(len(start), -1, np.int64)
    if occ.empty:
        return first
    if occ.grid is not None:
        return _first_hit_skip(occ, start, direction, n_steps, step, first)
    for c0 in range(0, len(start), RAY_CHUNK):
        idx = np.arange(c0, min(c0 + RAY_CHUNK, len(start)))
        idx = idx[n_steps[idx] > 0]
        k0 = 0
        while idx.size:
            ks = np.arange(k0, k0 + STEP_BLOCK)
            pts = start[idx, None, :] + (ks[None, :, None] * step) * direction[idx, None, :]
            hit = occ.at(pts.reshape(-1, 3)).reshape(len(idx), STEP_BLOCK) & (ks[None, :] < n_steps[idx, None])
            got = hit.any(1)
            first[idx[got]] = k0 + np.argmax(hit[got], axis=1)
            idx = idx[~got & (n_steps[idx] > k0 + STEP_BLOCK)]
            k0 += STEP_BLOCK
    return first


def _first_hit_skip(occ: Occupancy, start, direction, n_steps, step: float, first) -> np.ndarray:
    """Same points as the plain march, but points that lie within ``(D − 1)·v`` (L∞) of an evaluated point whose cell
    is D voxels (Chebyshev) from the nearest occupied cell are skipped: they cannot be occupied."""
    occ.distance_field()
    linf = np.max(np.abs(direction), axis=1)
    for c0 in range(0, len(start), RAY_CHUNK):
        idx = np.arange(c0, min(c0 + RAY_CHUNK, len(start)))
        idx = idx[n_steps[idx] > 0]
        k = np.zeros(len(idx), np.int64)
        while idx.size:
            pts = start[idx] + (k * step)[:, None] * direction[idx]
            d = occ.distance_at(pts)
            hit = d == 0
            first[idx[hit]] = k[hit]
            skip = np.ceil((d - 1) * occ.v / (step * linf[idx]) - 1e-6).astype(np.int64)
            k = k + np.maximum(skip, 1)
            go = ~hit & (k < n_steps[idx])
            idx, k = idx[go], k[go]
    return first


def segment_blocked(occ: Occupancy, start, end, step: float) -> np.ndarray:
    """True where a march from ``start`` to ``end`` (points k·step, k = 0 … floor(L/step)) meets an occupied voxel."""
    start = np.asarray(start, np.float64).reshape(-1, 3)
    d = np.asarray(end, np.float64).reshape(-1, 3) - start
    length = np.linalg.norm(d, axis=1)
    direction = d / np.maximum(length, 1e-300)[:, None]
    return first_hit(occ, start, direction, np.floor(length / step).astype(np.int64) + 1, step) >= 0


class SampleGrid:
    """Uniform hash grid over sample positions for radius queries."""

    def __init__(self, pos, cell: float):
        self.pos = np.asarray(pos, np.float64).reshape(-1, 3)
        self.cell = float(cell)
        self.origin = self.pos.min(0) if len(self.pos) else np.zeros(3)
        ijk = cell_index(self.pos, self.origin, self.cell)
        self.max_ijk = ijk.max(0) if len(ijk) else np.zeros(3, np.int64)
        keys = pack_keys(ijk)
        self.order = np.argsort(keys, kind="stable")
        self.keys = keys[self.order]

    def query(self, c, r: float) -> np.ndarray:
        """Sorted indices of samples within distance r of point c."""
        c = np.asarray(c, np.float64)
        lo = np.maximum(cell_index(c - r, self.origin, self.cell), 0)
        hi = np.minimum(cell_index(c + r, self.origin, self.cell), self.max_ijk)
        if len(self.pos) == 0 or np.any(lo > hi):
            return np.zeros(0, np.int64)
        axes = [np.arange(a, b + 1) for a, b in zip(lo, hi)]
        cells = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
        keys = pack_keys(cells)
        a, b = np.searchsorted(self.keys, keys, "left"), np.searchsorted(self.keys, keys, "right")
        idx = np.concatenate([self.order[i:j] for i, j in zip(a, b)]) if len(a) else np.zeros(0, np.int64)
        idx = idx[np.linalg.norm(self.pos[idx] - c, axis=1) <= r]
        return np.sort(idx)


def visible_pairs(c2w, hfov_deg: float, width: int, height: int, occ: Occupancy, pos, normal, max_dist=None,
                  border: float = BORDER, max_angle_deg: float = MAX_ANGLE_DEG):
    """-> (camera index, sample index) int64 arrays of visible pairs, sorted by camera then sample.

    ``c2w`` M×4×4 (rub), intrinsics from ``hfov_deg``/``width``/``height`` (spec §3); ``pos``/``normal`` N×3 world.
    """
    c2w = np.asarray(c2w, np.float64).reshape(-1, 4, 4)
    pos = np.asarray(pos, np.float64).reshape(-1, 3)
    normal = np.asarray(normal, np.float64).reshape(-1, 3)
    f = width / (2.0 * math.tan(math.radians(hfov_deg) / 2.0))
    cx, cy = width / 2.0, height / 2.0
    u_lo, u_hi, v_lo, v_hi = border * width, (1 - border) * width, border * height, (1 - border) * height
    cos_max = math.cos(math.radians(max_angle_deg))
    grid = SampleGrid(pos, max_dist) if max_dist is not None and len(pos) else None
    centres = c2w[:, :3, 3]
    _, group = np.unique(np.round(centres, 9), axis=0, return_inverse=True)
    group = np.asarray(group).reshape(-1)
    out_c, out_s = [], []
    for g in range(int(group.max()) + 1 if len(group) else 0):
        members = np.nonzero(group == g)[0]
        c = centres[members[0]]
        near = grid.query(c, max_dist) if grid is not None else np.arange(len(pos))
        if not near.size:
            continue
        x = pos[near]
        to = c - x
        dist = np.linalg.norm(to, axis=1)
        facing = np.einsum("ij,ij->i", normal[near], to) >= cos_max * dist
        masks = []
        for m in members:
            pc = (x - c) @ c2w[m, :3, :3]
            z = -pc[:, 2]
            with np.errstate(divide="ignore", invalid="ignore"):
                u, v = cx + f * pc[:, 0] / z, cy - f * pc[:, 1] / z
            masks.append(facing & (z > 0) & (u >= u_lo) & (u <= u_hi) & (v >= v_lo) & (v <= v_hi))
        need = np.any(masks, axis=0)
        free = np.zeros(len(near), bool)
        sel = near[need]
        start = pos[sel] + occ.start_offset * occ.v * normal[sel]
        free[need] = ~segment_blocked(occ, start, np.broadcast_to(c, start.shape), occ.v / 2.0)
        for m, mask in zip(members, masks):
            s = near[mask & free]
            out_c.append(np.full(len(s), m, np.int64))
            out_s.append(s.astype(np.int64))
    if not out_c:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    ci, si = np.concatenate(out_c), np.concatenate(out_s)
    order = np.lexsort((si, ci))
    return ci[order], si[order]
