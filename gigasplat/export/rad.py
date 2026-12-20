"""RAD export through Spark ``build-lod`` (never installed automatically).

``build-lod`` is a Rust binary of the official Spark source (``rust/build-lod``, ``npm run build-lod`` there runs
``cargo run``); npm ships no build of it. ``tools/spark-build-lod.pin.json`` pins the source and the build command;
the local build goes to ``work/tools/bin/build-lod[.exe]`` (or ``GIGASPLAT_BUILD_LOD``, or PATH: see ``find_tool``).

``build-lod --rad <name>.ply`` (cwd = the export directory) writes ``<name minus its last extension>-lod.rad``
(Spark v2.4.0 ``main.rs``: ``rfind('.')`` → ``-lod``); it is renamed to ``export/<scene>[.<frame>].rad``.
A RAD file starts with ``RAD0`` (u32 LE ``0x30444152``), a u32 LE metadata length and the JSON metadata.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path

from gigasplat.export import ExportToolMissing, find_tool, merged_ply

TOOL = "build-lod"
RAD_MAGIC = b"RAD0"


def export_rad(workdir, frame: str = "atlas", timeout_s: float = 1800.0) -> Path:
    tool = find_tool(TOOL)
    if tool is None:
        raise ExportToolMissing("RAD export needs Spark build-lod (not installed; never installed automatically): "
                                "build it locally from tools/spark-build-lod.pin.json, then rerun")
    src = merged_ply(workdir, frame)
    out = src.parent / (src.name.split(".")[0] + ("" if frame == "atlas" else f".{frame}") + ".rad")
    produced = src.with_name(src.stem + "-lod.rad")
    r = subprocess.run([tool, "--rad", src.name], capture_output=True, timeout=timeout_s, cwd=src.parent)
    if r.returncode != 0 or not produced.is_file():
        tail = (r.stderr or r.stdout).decode("utf-8", "replace").strip().splitlines()[-3:]
        raise RuntimeError(f"build-lod exit {r.returncode}, no {produced.name}: {' | '.join(tail)}")
    os.replace(produced, out)
    return out


def read_rad_meta(path) -> dict:
    """The JSON metadata of a RAD file (``RAD0``, u32 LE length, JSON)."""
    with open(path, "rb") as fh:
        head = fh.read(8)
        if len(head) < 8 or head[:4] != RAD_MAGIC:
            raise ValueError(f"{path}: not a RAD file (magic {head[:4]!r})")
        (n,) = struct.unpack("<I", head[4:])
        return json.loads(fh.read(n))
