"""SPZ export with our writer (``geometry/spz.py``, version 2). The SPZ encoder needs the whole cloud in memory."""
from __future__ import annotations

from pathlib import Path

from gigasplat.export import out_path, tile_paths, to_frame
from gigasplat.geometry.ply import read_ply
from gigasplat.geometry.splats import Splats
from gigasplat.geometry.spz import write_spz


def export_spz(workdir, frame: str = "atlas") -> Path:
    tiles, man = tile_paths(workdir)
    if not tiles:
        raise ValueError("master has no tiles")
    s = to_frame(Splats.concat([read_ply(p) for p in tiles]), frame)
    path = out_path(workdir, man, "spz" if frame == "atlas" else f"{frame}.spz")
    write_spz(path, s)
    return path
