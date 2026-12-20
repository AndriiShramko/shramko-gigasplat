"""Master tiles (spec §5.3): one PLY tile per chunk, written streaming.

Inputs are chunk reconstructions (SPZ from ``posedImages2Splats``, or the L0 PLY as chunk ``L0-C0000`` whose box is
the scene AABB). Each input is read block by block twice (count, then write; a PLY header needs the count first);
an SPZ input is one block kept between the passes. Finer chunks are known only as a list of regions, so the whole
scene is never in RAM. Stats per chunk: input, kept, removed, ramped; ``Σ tiles = Σ inputs − removed``.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

import numpy as np

from gigasplat.geometry.splats import Splats, logit
from gigasplat.merge.ownership import Region, keep_and_weight

BLOCK = 1_000_000
L0_CHUNK = "L0-C0000"


@dataclass
class ChunkInput:
    chunk_id: str
    level: int
    region: Region
    path: Path


@dataclass
class TileStats:
    chunk_id: str
    level: int
    input: int = 0
    kept: int = 0
    removed: int = 0
    ramped: int = 0
    file: str | None = None  # relative to the master directory; None when nothing was kept
    bbox_min: list = field(default_factory=list)
    bbox_max: list = field(default_factory=list)
    sh_degree: int = 0
    sha256: str | None = None

    def to_json(self) -> dict:
        return asdict(self)


def iter_input(path, block: int = BLOCK) -> Iterator[Splats]:
    path = Path(path)
    if path.suffix.lower() == ".spz":
        from gigasplat.geometry.spz import read_spz
        yield read_spz(path)
        return
    from gigasplat.geometry.ply import iter_ply
    yield from iter_ply(path, block)


def scene_region(path, block: int = BLOCK) -> Region:
    """The L0 box: AABB of the L0 splats, upper faces one ulp up so the half-open ownership keeps every L0 splat."""
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for s in iter_input(path, block):
        if len(s):
            p = s.pos.astype(np.float64)
            lo, hi = np.minimum(lo, p.min(0)), np.maximum(hi, p.max(0))
    if not np.all(np.isfinite(lo)):
        lo = hi = np.zeros(3)
    hi = np.nextafter(hi, np.inf)
    return Region(lo, hi, lo.copy(), hi.copy(), 0.0)


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _apply(s: Splats, keep: np.ndarray, w: np.ndarray) -> Splats:
    out = s.take(np.nonzero(keep)[0])
    ramp = w < 1.0
    if ramp.any():
        op = out.opacity_lin().astype(np.float64)
        op[ramp] *= w[ramp]
        out.logit_opacity[ramp] = logit(op[ramp]).astype(np.float32)
    return out


def merge_tile(inp: ChunkInput, finer: list[Region], tiles_dir: Path, block: int = BLOCK) -> TileStats:
    from gigasplat.geometry.ply import PlyWriter

    st = TileStats(inp.chunk_id, inp.level)
    single = Path(inp.path).suffix.lower() == ".spz"
    cached = list(iter_input(inp.path, block)) if single else None
    blocks = (lambda: iter(cached)) if single else (lambda: iter_input(inp.path, block))
    for s in blocks():
        keep, w = keep_and_weight(inp.region, finer, s.pos)
        st.input += len(s)
        st.kept += int(keep.sum())
        st.ramped += int((w < 1.0).sum())
        st.sh_degree = s.sh_degree
    st.removed = st.input - st.kept
    if not st.kept:
        return st
    path = tiles_dir / f"{inp.chunk_id}.ply"
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    with PlyWriter(path, st.kept, st.sh_degree) as wr:
        for s in blocks():
            keep, w = keep_and_weight(inp.region, finer, s.pos)
            if keep.any():
                out = _apply(s, keep, w)
                wr.write(out)
                lo, hi = np.minimum(lo, out.pos.min(0)), np.maximum(hi, out.pos.max(0))
    st.file = f"tiles/{path.name}"
    st.bbox_min, st.bbox_max = [float(x) for x in lo], [float(x) for x in hi]
    st.sha256 = sha256_file(path)
    return st


def merge_master(inputs: list[ChunkInput], master_dir, block: int = BLOCK) -> list[TileStats]:
    """Rebuild ``master_dir/tiles`` from every chunk input (old tiles removed first); stats in input order."""
    tiles_dir = Path(master_dir) / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    for old in tiles_dir.glob("*.ply"):
        old.unlink()
    out = []
    for inp in inputs:
        finer = [o.region for o in inputs if o.level > inp.level and o.region.intersects(inp.region)]
        out.append(merge_tile(inp, finer, tiles_dir, block))
    return out


def totals(stats: list[TileStats]) -> dict:
    return {k: int(sum(getattr(s, k) for s in stats)) for k in ("input", "kept", "removed", "ramped")}
