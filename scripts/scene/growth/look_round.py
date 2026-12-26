#!/usr/bin/env python3
"""The first request of a scene made from one photo: from the photo's place the drawing is led outward to all sides at once. Before any ring round a thing.

  python scripts/scene/growth/look_round.py SCENE --out PLAN [--photo NAME]

A sharp frame stays visible round the first photo when several requests draw what lies beyond its border, each in its own way. Here one request sees the whole
border: a level row every 24 degrees, a row 40 degrees up and a row 40 degrees down every 45 degrees, 85 degrees wide, 31 views. Every camera stands a little
behind the photo's place, so that neighbours cross and depth can be told. Lengths are shares of the scene's reach, so the size of the scene does not matter.

SCENE        a scene folder with the photo in it (transforms.json, views.json); its walk gives level and reach
--photo      name of the picture to start from; default: the first of the person's own
Writes PLAN/growth.json and PLAN/request-1-cameras.json, the ``targetCameras`` of the request. Free: nothing is sent.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_scale import frames, io, measure, request_camera, turn  # noqa: E402

ROWS = ((0, 15, 12.0), (40, 8, 22.5), (-40, 8, 22.5))             # pitch, views, first turn: the photo's own direction lies between two views of every row
FOV = 85.0


def cameras(M, A, reach, back=0.06):
    """31 cameras (right, up, back) -> world round the place of camera ``M``, from the photo's direction outward: [(turn, pitch, 4x4)]."""
    M, A = np.asarray(M, float), np.asarray(A, float)
    look, at = A.T @ -M[:3, 2], A.T @ M[:3, 3]
    yaw0 = np.degrees(np.arctan2(-look[0], look[1]))
    out = []
    for pitch, n, first in ROWS:
        for k in range(n):
            az = (first + 360 / n * k + 180) % 360 - 180
            q = np.radians(yaw0 + az)
            c = np.eye(4)
            c[:3, :3] = A @ turn(yaw0 + az, pitch)
            c[:3, 3] = A @ (at - back * reach * np.array([-np.sin(q), np.cos(q), 0]))
            out.append((round(float(az), 1), pitch, c))
    return sorted(out, key=lambda v: abs(v[0]) + abs(v[1]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--photo")
    ap.add_argument("--back", type=float, default=0.06, help="how far behind the photo's place, share of reach")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    a = ap.parse_args(argv)
    F, D = frames(a.scene)[:2]
    own = [f for f in F if f.get("walk")] or F
    if a.photo:
        own = [f for f in F if Path(f["file_path"]).name == a.photo or Path(f["file_path"]).stem == a.photo]
        if not own:
            io.die(f"{a.photo} is not a picture of this scene")
    m = measure(F, D)
    V = cameras(own[0]["M"], m["A"], m["reach"], a.back)
    a.out.mkdir(parents=True, exist_ok=True)
    views = [dict(az=az, el=-pitch, share=1.0, c2w_world=c.round(7).tolist()) for az, pitch, c in V]
    io.write_json(a.out / "growth.json", dict(fov=FOV, width=a.width, height=a.height, A=np.asarray(m["A"]).tolist(), reach=float(m["reach"]), groups=[dict(thing=0, part=0, views=views)]))
    io.write_json(a.out / "request-1-cameras.json", [request_camera(v["c2w_world"], FOV, a.width, a.height) for v in views])
    print(f"{len(V)} views in one request, from {own[0]['file_path']}; look at them before anything else is asked for")
    return 0


if __name__ == "__main__":
    sys.exit(main())
