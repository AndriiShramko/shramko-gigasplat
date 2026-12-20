"""Chunks of a level (spec §4.5, §5 ``Box``/``Chunk``).

A kd tree over the level's samples (lead decision S4c 1, replaces the S4b octree): root cell = their AABB grown by the
margin ``m = max(0.25 m, 2·v)``. Cell estimate ``E = Σ k·area/G_l²`` (metres). A cell is split while
``E > T = 0.8·roi_share·splats_per_run`` or its frames exceed the recon frame limit (refined 512, draft 32): one cut
across the longest axis of the cell's *sample* AABB, at the weight fraction ``floor(n/2)/n`` of the expected splats
with ``n = max(2, ceil(E/T))`` (the weighted median when n is even; for E = 2.1·T it gives 3 leaves, the plain median
4), moved to the nearest gap between distinct sample coordinates, clamped so both cells keep an edge ≥ ``4·m``. An
axis that cannot be cut (cell edge < 8·m, no gap, one side empty) passes to the next longest; none → leaf.
Two leaves of one parent always sum to the parent, which did not fit, so the sibling merge has nothing to merge.
Leaf = chunk: ``box`` = the cell (leaves tile the grown AABB), ``core_box`` = box shrunk by m. Frames = level cameras
that see ≥ 1 sample of the cell (a frame may feed several chunks). ROI = AABB of the box and its frames' camera
centres, identity rotation. Chunk ids ``L{l}-C{n:04d}`` follow the depth-first order, lower side first.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from gigasplat import units
from gigasplat.jobs.prices import api_data

SPLIT_FRACTION = 0.8
MIN_EDGE_MARGINS = 4.0
MARGIN_MIN_M = 0.25


def chunk_id(level: int, n: int) -> str:
    return f"L{level}-C{n:04d}"


def margin_world(v_world: float, factor: float = 1.0) -> float:
    """``m = max(0.25 m, 2·v)`` in world units."""
    return max(units.m_to_world(MARGIN_MIN_M, factor), 2.0 * v_world)


@dataclass
class Box:
    center: np.ndarray
    rotation_xyzw: np.ndarray
    half_extents: np.ndarray

    @classmethod
    def from_minmax(cls, lo, hi) -> "Box":
        lo, hi = np.asarray(lo, np.float64), np.asarray(hi, np.float64)
        return cls((lo + hi) / 2.0, np.array([0.0, 0.0, 0.0, 1.0]), (hi - lo) / 2.0)

    @property
    def lo(self) -> np.ndarray:
        return self.center - self.half_extents

    @property
    def hi(self) -> np.ndarray:
        return self.center + self.half_extents

    def shrink(self, m: float) -> "Box":
        return Box(self.center.copy(), self.rotation_xyzw.copy(), np.maximum(self.half_extents - m, 0.0))

    def contains(self, points) -> np.ndarray:
        p = np.asarray(points, np.float64).reshape(-1, 3)
        return np.all((p >= self.lo) & (p <= self.hi), axis=1)

    def to_roi(self) -> dict:
        """``OrientedBoundingBox{frame: CoordinateFrame{position, quaternion [x,y,z,w], coordinateSystem}, halfExtents}``."""
        return {"frame": {"position": [float(x) for x in self.center],
                          "quaternion": [float(x) for x in self.rotation_xyzw], "coordinateSystem": "rub"},
                "halfExtents": [float(x) for x in self.half_extents]}

    def to_json(self) -> dict:
        return {"center": self.center.tolist(), "rotation_xyzw": self.rotation_xyzw.tolist(),
                "half_extents": self.half_extents.tolist()}


@dataclass
class Chunk:
    id: str
    level: int
    box: Box
    core_box: Box
    margin: float
    frame_ids: list
    expected_splats: float
    roi: dict
    samples: np.ndarray = field(repr=False, default=None)  # level-sample indices in the chunk
    over_limit: str = ""  # "splats" / "frames" when the minimum edge stopped the split
    quality: str = "refined"  # recon quality used for this chunk (scene ``recon.quality``)
    draftable: bool = False  # ``auto`` would draft it: ≤ draft frame limit and a finer level refines its region

    def to_json(self) -> dict:
        return {"id": self.id, "level": self.level, "box": self.box.to_json(), "core_box": self.core_box.to_json(),
                "margin": self.margin, "frame_ids": self.frame_ids, "expected_splats": self.expected_splats,
                "roi": self.roi, "samples": int(len(self.samples)), "over_limit": self.over_limit,
                "quality": self.quality, "draftable": self.draftable}


def recon_frame_limit(quality: str) -> int:
    """Frames per chunk: draft 32, refined (and ``auto``, which drafts only chunks that already fit 32) 512."""
    lim = api_data()["limits"]
    return int(lim["recon_frames_draft" if quality == "draft" else "recon_frames_refined"][1])


def assign_quality(chunks, quality: str, finer, draft_limit: int | None = None) -> None:
    """Set ``draftable`` and ``quality`` per chunk (lead S4c 2). ``finer``: bool per chunk — some sample of the chunk
    is also in the next level, i.e. its level is not the finest of its region."""
    draft_limit = recon_frame_limit("draft") if draft_limit is None else draft_limit
    for ch, f in zip(chunks, finer):
        ch.draftable = bool(f) and len(ch.frame_ids) <= draft_limit
        ch.quality = "draft" if quality == "draft" or (quality == "auto" and ch.draftable) else "refined"


def split_threshold() -> float:
    """``0.8 · roi_share · splats_per_run`` (U5, U9)."""
    data = api_data()
    return SPLIT_FRACTION * data["calibration"]["roi_share"] * data["limits"]["splats_per_run"]


def kd_cut(p, w, lo, hi, e: float, threshold: float, min_edge: float):
    """-> (axis, cut coordinate, bool mask of the lower side) or None. See the module docstring."""
    n_parts = max(2, math.ceil(e / threshold - 1e-12)) if threshold > 0 else 2
    frac = (n_parts // 2) / n_parts
    ext = p.max(0) - p.min(0)
    for ax in np.argsort(-ext, kind="stable"):
        if ext[ax] <= 0:
            break
        if hi[ax] - lo[ax] < 2.0 * min_edge:
            continue
        order = np.argsort(p[:, ax], kind="stable")
        c = p[order, ax]
        gaps = np.nonzero(np.diff(c) > 0)[0] + 1  # k samples on the lower side, c[k−1] < c[k]
        cum = np.cumsum(w[order])
        k = int(np.searchsorted(cum, frac * cum[-1], "left")) + 1
        k = int(gaps[np.argmin(np.abs(gaps - k))])
        cut = min(max((c[k - 1] + c[k]) / 2.0, lo[ax] + min_edge), hi[ax] - min_edge)
        left = p[:, ax] < cut
        if left.any() and not left.all():
            return int(ax), float(cut), left
    return None


def make_chunks(level: int, pos, expected, pair_cam, pair_sample, cam_ids, cam_centres, margin: float,
                frame_limit: int, threshold: float | None = None) -> list[Chunk]:
    """Chunks of one level. ``pos``: level samples (world); ``expected``: k·area/G_l² per sample (splats);
    ``pair_cam``/``pair_sample``: visible pairs (camera row, level-sample index) of the level cameras."""
    pos = np.asarray(pos, np.float64).reshape(-1, 3)
    expected = np.asarray(expected, np.float64)
    threshold = split_threshold() if threshold is None else float(threshold)
    if not len(pos):
        return []
    pc, ps = np.asarray(pair_cam, np.int64), np.asarray(pair_sample, np.int64)
    order = np.argsort(ps, kind="stable")
    pc, ps = pc[order], ps[order]
    ptr = np.searchsorted(ps, np.arange(len(pos) + 1))
    cam_centres = np.asarray(cam_centres, np.float64).reshape(-1, 3)

    def frames_of(idx: np.ndarray) -> np.ndarray:
        if not len(idx):
            return np.zeros(0, np.int64)
        a, b = ptr[idx], ptr[idx + 1]
        n = b - a
        if not n.sum():
            return np.zeros(0, np.int64)
        flat = np.repeat(a - np.concatenate([[0], np.cumsum(n)[:-1]]), n) + np.arange(n.sum())
        return np.unique(pc[flat])

    lo_all, hi_all = pos.min(0) - margin, pos.max(0) + margin
    min_edge = MIN_EDGE_MARGINS * margin
    out = []
    stack = [(lo_all, hi_all, np.arange(len(pos)))]
    while stack:
        lo, hi, idx = stack.pop()
        e = float(expected[idx].sum())
        frames = frames_of(idx)
        reasons = [r for r, bad in (("splats", e > threshold), ("frames", len(frames) > frame_limit)) if bad]
        cut = kd_cut(pos[idx], expected[idx], lo, hi, e, threshold, min_edge) if reasons else None
        if cut is not None:
            ax, c, left = cut
            l_hi, r_lo = hi.copy(), lo.copy()
            l_hi[ax] = r_lo[ax] = c
            stack.append((r_lo, hi, idx[~left]))
            stack.append((lo, l_hi, idx[left]))
            continue
        box = Box.from_minmax(lo, hi)
        f_ids = [cam_ids[i] for i in frames]
        pts = np.concatenate([[lo, hi], cam_centres[frames]]) if len(frames) else np.array([lo, hi])
        roi = Box.from_minmax(pts.min(0), pts.max(0)).to_roi()
        out.append(Chunk(chunk_id(level, len(out)), level, box, box.shrink(margin), margin, sorted(f_ids), e, roi,
                         idx, "+".join(reasons)))
    return out
