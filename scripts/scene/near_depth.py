#!/usr/bin/env python3
"""Leave the depth of a scene only where it can be trusted: near by.

Generated views agree about a tree five steps away and not about one at the horizon: the picture there is much the same, the depth is another
one in every view. A trainer that follows such a depth puts the far tree in ten places. Beyond --within the depth is taken out (0 = not known),
and there the pictures from several places decide the shape. The person's own frames are treated the same way.

  python scripts/scene/near_depth.py SCENE --within 15        (scene units; without --within it is the middle depth of the walk, or of all frames)
  python scripts/scene/near_depth.py SCENE --undo

Run it after vote.py and before the training. The full depth is kept in SCENE/depths_full/, so another --within can be tried at any time.
Needs numpy and Pillow, no graphics card.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import scene_io as io


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--within", type=float, help="scene units, measured along the view")
    ap.add_argument("--undo", action="store_true", help="put the full depth back")
    ap.add_argument("--depth-step", type=float, help="scene units per step of a 16-bit depth (default: from views.json, else 0.0025)")
    a = ap.parse_args(argv)
    notes, full = io.notes_of(a.scene), a.scene / "depths_full"
    names = sorted({f["depth_file_path"] for f in io.frames_of(a.scene) if f.get("depth_file_path")})
    if not names:
        io.die("no frame of transforms.json has a depth_file_path")
    if any(Path(n).is_absolute() or ".." in Path(n).parts for n in names):
        io.die("a depth_file_path points out of the scene folder")
    if a.undo:
        if not full.is_dir():
            io.die(f"{full} does not exist: the depth of this scene was not cut")
        for f in (f for f in full.rglob("*") if f.is_file()):
            shutil.copy2(f, a.scene / f.relative_to(full))
        shutil.rmtree(full)
        print("the full depth is back")
        return 0
    for n in names:                                            # copied first, all of them: a stop half-way loses nothing
        if not (full / n).is_file():
            (full / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a.scene / n, full / n)
    step = a.depth_step or notes.get("depth_step", io.DEPTH_STEP)
    if a.within is None:
        walk = {n["file"] for n in notes["frames"] if n.get("walk")}
        ask = sorted({f["depth_file_path"] for f in io.frames_of(a.scene) if f.get("depth_file_path") and f["file_path"] in walk}) or names
        middle = [float(np.median(z[z > 0])) for z in (io.read_depth(full / n, step) for n in ask) if (z > 0).any()]
        if not middle:
            io.die("no depth is known in this scene")
        a.within = round(float(np.median(middle)), 2)
    if a.within <= 0:
        io.die("--within must be more than 0")
    gone = []
    for n in names:
        if n.endswith(".npy"):
            raw = np.load(full / n)
            keep = np.isfinite(raw) & (raw > 0) & (raw <= a.within)
            np.save(a.scene / n, np.where(keep, raw, 0).astype(raw.dtype))
        else:
            raw = np.asarray(Image.open(full / n))
            keep = (raw > 0) & (raw * np.float64(step) <= a.within)
            Image.fromarray(np.where(keep, raw, 0).astype(np.uint16)).save(a.scene / n, compress_level=1)
        gone.append(float(((raw > 0) & ~keep).mean()))
    print(f"{len(names)} depth maps: known only within {a.within:g} scene units now; {np.mean(gone):.0%} of the picture lost its depth, and its picture stays")
    if np.mean(gone) > 0.7:
        print("NOTE that is most of the picture: a larger --within leaves the trainer more shape to hold on to")
    return 0


if __name__ == "__main__":
    sys.exit(main())
