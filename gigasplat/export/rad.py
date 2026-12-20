"""RAD export through Spark ``build-lod`` (never auto-installed). The tool's command line is UNVERIFIED (not
installed during the build): it is called as ``build-lod <merged.ply>`` in the export directory and the newest
``*.rad`` there is taken as the output."""
from __future__ import annotations

import subprocess
from pathlib import Path

from gigasplat.export import ExportToolMissing, find_tool, merged_ply

TOOL = "build-lod"


def export_rad(workdir, frame: str = "atlas", timeout_s: float = 1800.0) -> Path:
    tool = find_tool(TOOL)
    if tool is None:
        raise ExportToolMissing("RAD export needs Spark build-lod (not installed; never installed automatically): "
                                "install Spark's tools locally, then rerun")
    src = merged_ply(workdir, frame)
    subprocess.run([tool, str(src)], check=True, capture_output=True, timeout=timeout_s, cwd=src.parent)
    rads = sorted(src.parent.glob("*.rad"), key=lambda p: p.stat().st_mtime)
    if not rads:
        raise RuntimeError(f"build-lod wrote no .rad next to {src}")
    return rads[-1]
