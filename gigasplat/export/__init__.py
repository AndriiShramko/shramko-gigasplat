"""Exports of the master tiles (spec §8 ``export``): SPZ (own writer), SOG (``splat-transform``), RAD (Spark
``build-lod``). External tools are never installed automatically: absent → ``ExportToolMissing`` with a message.

Outputs go to ``<workdir>/export/<scene>.<ext>``. ``--frame blender`` rotates positions and splat rotations into
Blender's Z-up axes (``blender/axes.py``); higher SH bands would need an SH rotation, so it is refused for
``sh_degree > 0``.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np

from gigasplat.geometry.splats import Splats

ROOT = Path(__file__).resolve().parents[2]


class ExportToolMissing(RuntimeError):
    pass


def find_tool(name: str) -> str | None:
    """``GIGASPLAT_<NAME>`` (e.g. ``GIGASPLAT_BUILD_LOD``) if it names a file, else ``node_modules/.bin/<name>`` of the
    repo (needs Node.js), else the local build ``work/tools/bin/<name>[.exe]``, else ``<name>`` on PATH."""
    env = os.environ.get("GIGASPLAT_" + name.upper().replace("-", "_"))
    if env and Path(env).is_file():
        return env
    if shutil.which("node"):
        for n in (f"{name}.cmd", name):
            p = ROOT / "node_modules" / ".bin" / n
            if p.exists():
                return str(p)
    for n in (f"{name}.exe", name):
        p = ROOT / "work" / "tools" / "bin" / n
        if p.is_file():
            return str(p)
    return shutil.which(name)


def to_frame(s: Splats, frame: str) -> Splats:
    if frame == "atlas":
        return s
    if frame != "blender":
        raise ValueError(f"frame must be atlas or blender, got {frame!r}")
    if s.sh_degree > 0:
        raise ValueError("--frame blender with sh_degree > 0 needs an SH rotation (not built); export --frame atlas")
    from gigasplat.api.convert import matrix_to_xyzw
    from gigasplat.blender.axes import A4

    r = np.asarray(A4, np.float64)[:3, :3]
    qx, qy, qz, qw = matrix_to_xyzw(r)
    q = s.quat.astype(np.float64)
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    out = np.stack([qw * w - qx * x - qy * y - qz * z, qw * x + qx * w + qy * z - qz * y,
                    qw * y - qx * z + qy * w + qz * x, qw * z + qx * y - qy * x + qz * w], 1)
    return Splats((s.pos.astype(np.float64) @ r.T).astype(np.float32), s.log_scale.copy(), out.astype(np.float32),
                  s.logit_opacity.copy(), s.f_dc.copy(), s.f_rest.copy(), s.sh_degree)


def tile_paths(workdir) -> tuple[list[Path], dict]:
    from gigasplat.merge.manifest import check_tiles, read_manifest

    master = Path(workdir) / "master"
    man = read_manifest(master)
    bad = check_tiles(master, man)
    if bad:
        raise ValueError(f"master tiles differ from manifest.json: {', '.join(bad[:5])}")
    return [master / t["file"] for t in man["tiles"]], man


def out_path(workdir, man: dict, ext: str) -> Path:
    p = Path(workdir) / "export" / f"{man['scene']}.{ext}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def merged_ply(workdir, frame: str = "atlas") -> Path:
    """All tiles in one PLY in ``frame``, streamed tile by tile (input of the external tools)."""
    from gigasplat.geometry.ply import PlyWriter, iter_ply

    tiles, man = tile_paths(workdir)
    if not tiles:
        raise ValueError("master has no tiles")
    degrees = {t["sh_degree"] for t in man["tiles"]}
    if len(degrees) != 1:
        raise ValueError(f"tiles mix SH degrees {sorted(degrees)}")
    path = out_path(workdir, man, f"{frame}.ply")
    with PlyWriter(path, sum(t["count"] for t in man["tiles"]), degrees.pop()) as w:
        for p in tiles:
            for s in iter_ply(p):
                w.write(to_frame(s, frame))
    return path
