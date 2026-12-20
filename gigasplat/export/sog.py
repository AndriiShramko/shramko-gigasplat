"""SOG export through PlayCanvas ``splat-transform`` (``npm ci`` installs it locally; never auto-installed)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from gigasplat.export import ExportToolMissing, find_tool, merged_ply

TOOL = "splat-transform"


def export_sog(workdir, frame: str = "atlas", timeout_s: float = 600.0) -> Path:
    tool = find_tool(TOOL)
    if tool is None:
        raise ExportToolMissing("SOG export needs splat-transform: run `npm ci` in the repo root (Node.js); "
                                "it is never installed automatically")
    src = merged_ply(workdir, frame)
    out = src.parent / (src.name.split(".")[0] + ("" if frame == "atlas" else f".{frame}") + ".sog")
    subprocess.run([tool, "-q", "-w", str(src), str(out)], check=True, capture_output=True, timeout=timeout_s)
    return out
