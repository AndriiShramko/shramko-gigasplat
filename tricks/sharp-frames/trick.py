#!/usr/bin/env python3
"""From the frames of a video, take the sharpest of every few neighbours and copy them to a new folder.

  python tricks/sharp-frames/trick.py frames --out sharp --every 5
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
from PIL import Image


def sharpness(picture: Image.Image, width: int = 640) -> float:
    """How strongly neighbouring pixels differ (the spread of the Laplacian). Only good for comparing pictures of nearly the same view."""
    if picture.width > width:
        picture = picture.resize((width, max(3, round(picture.height * width / picture.width))), Image.Resampling.BOX)
    g = np.asarray(picture.convert("L"), dtype=np.float32)
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def pick(scores: list[float], every: int) -> list[int]:
    """The place of the best score in each group of `every` neighbours. Neighbours show the same thing, so their scores can be compared."""
    return [max(range(i, min(i + every, len(scores))), key=scores.__getitem__) for i in range(0, len(scores), every)]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("frames", type=Path, help="folder with the frames, the names in the order of the video")
    p.add_argument("--out", type=Path, required=True, help="a new folder for the chosen frames")
    p.add_argument("--every", type=int, default=5, help="keep one of so many neighbours (5)")
    a = p.parse_args(argv)
    files = sorted(f for f in a.frames.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not files or a.every < 1:
        p.error("no .jpg or .png in this folder, or --every is below 1")
    scores = []
    for f in files:
        with Image.open(f) as picture:
            scores.append(sharpness(picture))
    a.out.mkdir(parents=True)          # stops if it is there: nothing is overwritten
    chosen = pick(scores, a.every)
    for i in chosen:
        shutil.copy2(files[i], a.out / files[i].name)
    print(f"{len(chosen)} of {len(files)} frames copied to {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
