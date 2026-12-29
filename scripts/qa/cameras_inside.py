#!/usr/bin/env python3
"""Find cameras that stand inside something other frames drew. Depth maps and cameras only, before any training.

A generated world grows request by request. A camera planned in free air can end up inside a trunk that a later request drew. The
votes between frames compare surfaces and do not see it. Here every frame's depth map is turned into points, and for each camera we count
the other frames that put a real piece of surface within RADIUS of it.

Usage: cameras_inside.py DATASET_DIR [--radius R] [--frames 4]
DATASET_DIR holds transforms.json (OpenGL cameras; fl_x, fl_y, cx, cy, w, h per frame or once at the top; depth_file_path to a .npy of z-depth in
scene units or to a 16-bit picture, 0 where unknown): the folder of scripts/scene/atlas_to_scene.py fits. The radius is in scene units; without --radius it is the free room that every
planned camera keeps, a share of the reach (scripts/scene/growth/scene_scale.py, "clear"), so it fits a room and a valley alike. Look at the marked frames by eye; the check does not find all.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "scene"), str(Path(__file__).resolve().parents[1] / "scene" / "growth")]


def points_of(z, f, stride=6, far=60.0):
    """World points of one depth map, and the area of surface each of them stands for."""
    h, w = z.shape
    k = w / f["w"]
    yy, xx = np.mgrid[0:h:stride, 0:w:stride]
    d = z[yy, xx]
    ok = (d > 0) & (d < far)
    d, xx, yy = d[ok], xx[ok], yy[ok]
    cam = np.stack([(xx - f["cx"] * k) / (f["fl_x"] * k) * d, -(yy - f["cy"] * k) / (f["fl_y"] * k) * d, -d], 1)
    M = np.asarray(f["transform_matrix"], float)
    return cam @ M[:3, :3].T + M[:3, 3], (d * stride / (f["fl_x"] * k)) ** 2


def count_inside(frames, depth_of, radius=1.0, share=0.3):
    """For each camera: how many OTHER frames show at least ``share`` * radius^2 of surface within ``radius`` of it."""
    C = np.array([np.asarray(f["transform_matrix"], float)[:3, 3] for f in frames])
    n = np.zeros(len(frames), int)
    for j, f in enumerate(frames):
        X, area = points_of(np.asarray(depth_of(f), np.float32).squeeze(), f, far=60 * radius)
        for i in np.nonzero(np.all((C > X.min(0) - radius) & (C < X.max(0) + radius), axis=1))[0] if len(X) else ():
            if i != j:
                near = ((X - C[i]) ** 2).sum(1) < radius ** 2
                n[i] += area[near].sum() > share * radius ** 2
    return n


def load(folder):
    top = json.loads((Path(folder) / "transforms.json").read_text(encoding="utf-8"))
    shared = {k: top[k] for k in ("fl_x", "fl_y", "cx", "cy", "w", "h") if k in top}
    return [{**shared, **f} for f in top["frames"]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--radius", type=float, help="scene units (default: measured from the scene)")
    ap.add_argument("--frames", type=int, default=4, help="mark a camera when at least this many other frames see surface there")
    a = ap.parse_args(argv)
    fs = [f for f in load(a.folder) if f.get("depth_file_path")]
    import scene_io as io
    if not fs:
        io.die(f"no frame of {a.folder} has a depth")
    radius = a.radius
    if not radius:
        from scene_scale import frames, measure
        radius = measure(*frames(a.folder))["clear"]
    step = io.notes_of(a.folder).get("depth_step", io.DEPTH_STEP)
    n = count_inside(fs, lambda f: io.read_depth(Path(a.folder) / f["depth_file_path"], step), radius)
    for i in np.argsort(-n):
        if n[i] >= a.frames:
            print(f"{n[i]:4d} frames see surface at the camera of {fs[i]['file_path']}")
    print(f"{(n >= a.frames).sum()} of {len(fs)} cameras to look at (surface within {radius:.3g} units)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
