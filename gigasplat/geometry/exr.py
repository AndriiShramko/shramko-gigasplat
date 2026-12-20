"""Depth EXR IO (spec §3 Depth): float32 channel ``Z``, world units, NaN = no data.

Reader rule (U12): channel ``Z``, else the only channel, else an error.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import OpenEXR


def write_depth(path, depth) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    z = np.ascontiguousarray(np.asarray(depth, dtype=np.float32))
    if z.ndim != 2:
        raise ValueError(f"depth must be H×W, got {z.shape}")
    OpenEXR.File({"type": OpenEXR.scanlineimage, "compression": OpenEXR.ZIP_COMPRESSION}, {"Z": z}).write(str(path))
    return path


def read_depth(path) -> np.ndarray:
    with OpenEXR.File(str(path), separate_channels=True) as f:
        channels = f.channels()
        if "Z" in channels:
            name = "Z"
        elif len(channels) == 1:
            name = next(iter(channels))
        else:
            raise ValueError(f"{path}: no Z channel among {sorted(channels)}")
        return np.array(channels[name].pixels, dtype=np.float32)
