"""Chunks of a level (spec §4.5, §5 ``Box``/``Chunk``).

An octree over the level's samples: root = their AABB grown by the margin ``m = max(0.25 m, 2·v)``. Cell estimate
``E = Σ k·area/G_l²`` (metres). A cell is split while ``E > 0.8·roi_share·splats_per_run`` or its frames exceed the
recon frame limit (refined 512, draft 32): each axis whose halves stay ≥ ``4·m`` is halved (so a thin layer is never
cut through its thickness); no such axis → leaf. Children without samples are dropped. Leaf = chunk: ``box`` = the
cell, ``core_box`` = box shrunk by m. Frames = level cameras that see ≥ 1 sample of the
cell (a frame may feed several chunks). ROI = AABB of the box and its frames' camera centres, identity rotation.
Children are visited in octant order (x bit lowest); chunk ids ``L{l}-C{n:04d}`` follow that depth-first order.
"""
from __future__ import annotations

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

    def to_json(self) -> dict:
        return {"id": self.id, "level": self.level, "box": self.box.to_json(), "core_box": self.core_box.to_json(),
                "margin": self.margin, "frame_ids": self.frame_ids, "expected_splats": self.expected_splats,
                "roi": self.roi, "samples": int(len(self.samples)), "over_limit": self.over_limit}


def recon_frame_limit(quality: str) -> int:
    lim = api_data()["limits"]
    return int(lim["recon_frames_refined" if quality == "refined" else "recon_frames_draft"][1])


def split_threshold() -> float:
    """``0.8 · roi_share · splats_per_run`` (U5, U9)."""
    data = api_data()
    return SPLIT_FRACTION * data["calibration"]["roi_share"] * data["limits"]["splats_per_run"]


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
        axes = np.nonzero((hi - lo) / 2.0 >= min_edge)[0]
        if reasons and len(axes):
            mid = (lo + hi) / 2.0
            bits = np.zeros(len(idx), np.int64)
            for j, ax in enumerate(axes):
                bits |= (pos[idx, ax] >= mid[ax]).astype(np.int64) << j
            children = []
            for o in range(1 << len(axes)):
                sel = idx[bits == o]
                if len(sel):
                    clo, chi = lo.copy(), hi.copy()
                    for j, ax in enumerate(axes):
                        if (o >> j) & 1:
                            clo[ax] = mid[ax]
                        else:
                            chi[ax] = mid[ax]
                    children.append((clo, chi, sel))
            stack.extend(reversed(children))
            continue
        box = Box.from_minmax(lo, hi)
        f_ids = [cam_ids[i] for i in frames]
        pts = np.concatenate([[lo, hi], cam_centres[frames]]) if len(frames) else np.array([lo, hi])
        roi = Box.from_minmax(pts.min(0), pts.max(0)).to_roi()
        out.append(Chunk(chunk_id(level, len(out)), level, box, box.shrink(margin), margin, sorted(f_ids), e, roi,
                         idx, "+".join(reasons)))
    return out
