"""Proxy of a splat scene (spec §4.2, D23): sparse occupancy voxels and surface samples.

All lengths here are in the units of the splat positions (world units); ``voxel_size`` and ``sample_spacing`` take
metres as the spec states them, so callers convert with ``gigasplat.units`` first.

- Occupancy: sorted int64 keys of voxels of edge ``v`` holding >= 1 centre with opacity_lin >= 0.1;
  membership by ``searchsorted``.
- Samples: one per cell of a grid of spacing ``s`` holding >= 1 such centre: centroid of the centres, area ``s²``,
  normal = mean splat normal in the cell (smallest-scale axis; PCA of the cell's centres for splats whose three
  scales are within 10 %), signed towards the nearest L0 camera centre (towards +Y when no camera is given).
Both grids start at ``origin`` (default the world origin).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from gigasplat.geometry.normals import orient_towards, pca_normals, splat_normals
from gigasplat.geometry.splats import Splats, logit

MIN_OPACITY = 0.1
VIS_SPACING_FACTOR = 2.0  # lead (S4c): visibility voxel = max(v, 2 × median nearest-neighbour splat spacing)
NN_QUERIES = 4096  # query points of the spacing estimate
NN_BLOCK = 1024  # queries per hash-grid round (bounds the candidate temporaries)
KEY_BITS = 21
_KEY_OFF = 1 << (KEY_BITS - 1)
_KEY_MASK = (1 << KEY_BITS) - 1


def voxel_size(g_min_scene_m: float) -> float:
    """``v = clamp(min(0.25, 50·G_min), 0.02, 0.25)`` metres."""
    return float(np.clip(min(0.25, 50.0 * g_min_scene_m), 0.02, 0.25))


def sample_spacing(g_min_scene_m: float, overlap: float, width_px: int) -> float:
    """``s = clamp(0.5·(1 − overlap)·G_min·W, 0.05, 0.5)`` metres."""
    return float(np.clip(0.5 * (1.0 - overlap) * g_min_scene_m * width_px, 0.05, 0.5))


def cell_index(points, origin, size: float) -> np.ndarray:
    return np.floor((np.asarray(points, np.float64) - np.asarray(origin, np.float64)) / size).astype(np.int64)


def pack_keys(ijk: np.ndarray) -> np.ndarray:
    """N×3 int64 cell indices -> int64 keys (21 bits per axis, ±2^20 cells); sorting keys sorts i, j, k."""
    c = np.asarray(ijk, np.int64) + _KEY_OFF
    if c.size and (c.min() < 0 or c.max() > _KEY_MASK):
        raise ValueError(f"cell index outside ±{_KEY_OFF}: scene too large for this voxel size")
    return (c[:, 0] << (2 * KEY_BITS)) | (c[:, 1] << KEY_BITS) | c[:, 2]


def unpack_keys(keys) -> np.ndarray:
    k = np.asarray(keys, np.int64)
    return np.stack([(k >> (2 * KEY_BITS)) & _KEY_MASK, (k >> KEY_BITS) & _KEY_MASK, k & _KEY_MASK], 1) - _KEY_OFF


@dataclass
class Proxy:
    v: float
    origin: np.ndarray
    occupied: np.ndarray  # sorted unique int64 keys
    s: float
    pos: np.ndarray = field(repr=False)  # samples N×3
    normal: np.ndarray = field(repr=False)  # N×3 unit
    area: np.ndarray = field(repr=False)  # N
    id: np.ndarray = field(repr=False)  # N int64
    spacing: float = 0.0  # median nearest-neighbour distance of the opaque splat centres (0 = unknown)
    vis_v: float = 0.0  # visibility voxel max(v, 2·spacing); 0 = use v and ``occupied``
    vis_occupied: np.ndarray | None = field(repr=False, default=None)  # sorted keys of the vis_v grid

    def __len__(self) -> int:
        return len(self.pos)

    def occupied_at(self, points) -> np.ndarray:
        """True where a point falls in an occupied voxel."""
        keys = pack_keys(cell_index(np.asarray(points, float).reshape(-1, 3), self.origin, self.v))
        i = np.clip(np.searchsorted(self.occupied, keys), 0, max(len(self.occupied) - 1, 0))
        return (self.occupied[i] == keys) if len(self.occupied) else np.zeros(len(keys), bool)


def _group_sum(inv, values, m):
    values = np.asarray(values, np.float64)
    if values.ndim == 1:
        return np.bincount(inv, weights=values, minlength=m)
    return np.stack([np.bincount(inv, weights=values[:, j], minlength=m) for j in range(values.shape[1])], 1)


def build_proxy(splats: Splats, v: float, s: float, cam_centres=None, origin=(0.0, 0.0, 0.0),
                min_opacity: float = MIN_OPACITY) -> Proxy:
    origin = np.asarray(origin, np.float64)
    opaque = np.asarray(splats.logit_opacity, np.float64) >= float(logit(min_opacity))
    pos = np.asarray(splats.pos, np.float64)[opaque]
    occupied = np.unique(pack_keys(cell_index(pos, origin, v)))

    keys, inv = np.unique(pack_keys(cell_index(pos, origin, s)), return_inverse=True)
    m = len(keys)
    counts = np.bincount(inv, minlength=m).astype(np.float64)
    centroid = _group_sum(inv, pos, m) / counts[:, None] if m else np.zeros((0, 3))

    if cam_centres is not None and len(cam_centres):
        cams = np.asarray(cam_centres, np.float64).reshape(-1, 3)
        d2 = ((centroid[:, None, :] - cams[None, :, :]) ** 2).sum(-1)
        target = cams[np.argmin(d2, axis=1)]
    else:
        target = centroid + np.array([0.0, 1.0, 0.0])
    towards = target - centroid
    towards /= np.maximum(np.linalg.norm(towards, axis=1, keepdims=True), 1e-12)

    n, iso = splat_normals(np.asarray(splats.quat)[opaque], np.asarray(splats.log_scale)[opaque])
    if iso.any():
        d = pos - centroid[inv]
        cov = _group_sum(inv, (d[:, :, None] * d[:, None, :]).reshape(-1, 9), m).reshape(m, 3, 3)
        iso_cells = np.unique(inv[iso])
        cell_n = towards.copy()  # fewer than 3 centres: no plane, face the camera
        ok = iso_cells[counts[iso_cells] >= 3]
        cell_n[ok] = pca_normals(cov[ok] / counts[ok, None, None])
        n[iso] = cell_n[inv[iso]]
    n = orient_towards(n, centroid[inv], centroid[inv] + towards[inv])
    mean_n = _group_sum(inv, n, m)
    norm = np.linalg.norm(mean_n, axis=1, keepdims=True)
    normal = np.where(norm > 1e-9, mean_n / np.maximum(norm, 1e-12), towards)
    spacing = median_nn_spacing(pos, h0=0.5 * s * np.sqrt(m / max(len(pos), 1))) if len(pos) > 1 else 0.0
    vis_v = max(float(v), VIS_SPACING_FACTOR * spacing)
    vis_occupied = occupied if vis_v == float(v) else np.unique(pack_keys(cell_index(pos, origin, vis_v)))
    return Proxy(v=float(v), origin=origin, occupied=occupied, s=float(s), pos=centroid, normal=normal,
                 area=np.full(m, s * s), id=np.arange(m, dtype=np.int64), spacing=spacing, vis_v=vis_v,
                 vis_occupied=vis_occupied)


def median_nn_spacing(pos, h0: float, max_queries: int = NN_QUERIES) -> float:
    """Median nearest-neighbour distance of the points ``pos`` (world units), over at most ``max_queries`` evenly
    strided query points (every point when there are fewer). Hash grid of cell h: the 27 cells around a query hold
    every point within h, so a query whose nearest neighbour is ≤ h is exact; the others retry with h doubled.
    ``h0`` = first cell edge (the caller passes about half the mean spacing)."""
    pos = np.asarray(pos, np.float64).reshape(-1, 3)
    n = len(pos)
    if n < 2:
        return 0.0
    q = np.arange(0, n, max(1, n // max_queries))[:max_queries]
    best = np.full(len(q), np.inf)
    todo = np.arange(len(q))
    span = float(np.max(pos.max(0) - pos.min(0)))
    h = max(float(h0), span * 2.0 ** -(KEY_BITS - 2), 1e-12)
    offs = np.stack(np.meshgrid(*[np.arange(-1, 2)] * 3, indexing="ij"), -1).reshape(-1, 3)
    while todo.size:
        origin = pos.min(0)
        keys = pack_keys(cell_index(pos, origin, h))
        order = np.argsort(keys, kind="stable")
        skeys = keys[order]
        for b0 in range(0, len(todo), NN_BLOCK):
            t = todo[b0:b0 + NN_BLOCK]
            qi = q[t]
            qijk = cell_index(pos[qi], origin, h)
            for o in offs:
                k = pack_keys(qijk + o)
                a, b = np.searchsorted(skeys, k, "left"), np.searchsorted(skeys, k, "right")
                cnt = b - a
                tot = int(cnt.sum())
                if not tot:
                    continue
                rep = np.repeat(np.arange(len(t)), cnt)
                flat = np.repeat(a - np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt) + np.arange(tot)
                cand = order[flat]
                d = np.linalg.norm(pos[cand] - pos[qi[rep]], axis=1)
                d[cand == qi[rep]] = np.inf
                np.minimum.at(best, t[rep], d)
        todo = todo[best[todo] > h]
        if h > span:  # every point lies within h of every other: the rest have no neighbour at all
            break
        h *= 2.0
    best = best[np.isfinite(best)]
    return float(np.median(best)) if len(best) else 0.0
