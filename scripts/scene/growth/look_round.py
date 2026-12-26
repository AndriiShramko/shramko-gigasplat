#!/usr/bin/env python3
"""The first request of a scene made from one photo: from the photo's place the drawing is led outward to all sides at once. Before any ring round a thing.

  python scripts/scene/growth/look_round.py SCENE --out PLAN [--photo NAME]
  python scripts/scene/growth/look_round.py SCENE --out PLAN --along          the same round at every step of the whole walk, one request each

A sharp frame stays visible round the first photo when several requests draw what lies beyond its border, each in its own way. Here one request sees the whole
border: a level row every 24 degrees, a row 40 degrees up and a row 40 degrees down every 45 degrees, 85 degrees wide, 31 views. Every camera stands a little
behind the photo's place, so that neighbours cross and depth can be told. Lengths are shares of the scene's reach, so the size of the scene does not matter.

--along places the rounds by itself. It starts at the first photo and creeps along the walk, forwards, backwards and into every branch; the next place is always the
one nearest to a place that has its round already. The step is 0.9 of the distance at which the things begin there (a quarter of what the photo taken there
shows is nearer), but at least half and at most the whole of the reach: short between trees or in a corridor, long on a square. Between photos that stand farther apart a
place is put in where a photo has looked through the air. Send the requests one after the other: each takes the views of the ones before along.

SCENE        a scene folder with the photo in it (transforms.json, views.json); its walk gives level and reach
--photo      name of the picture to start from; default: the first of the person's own
Writes PLAN/growth.json and PLAN/request-N-cameras.json, the ``targetCameras`` of request N. Free: nothing is sent.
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
EVERY, SHORT, LONG = 0.9, 0.5, 1.0                                # step of the walk: share of the distance where things begin; least and most, shares of reach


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


def gap(near, reach, every=EVERY):
    """How far the next round may stand from the last one, for the distance at which things begin there."""
    return np.clip(every * np.asarray(near, float), SHORT * reach, LONG * reach)


def stops(P, near, reach, free=None, start=0, every=EVERY):
    """Places of the rounds, nearest first: [(place, number of the photo it belongs to)]. ``P``: places of the walk's photos, ``near``: the distance at which things begin
    in each of them, ``free(x)``: has a photo looked through this place? Every photo and every place between two neighbours of the walk may get a round."""
    P, near = np.asarray(P, float), np.asarray(near, float)
    joined, spots = [start], [(P[start], start)]
    while len(joined) < len(P):                                    # the walk as a tree: each photo hangs on its nearest one, branches and ways back too
        rest = [i for i in range(len(P)) if i not in joined]
        d = np.linalg.norm(P[rest][:, None] - P[joined][None], axis=2)
        i, j = np.unravel_index(np.argmax(d <= d.min() + 1e-6 * reach), d.shape)      # of equals the first, whatever way the world is turned
        a, b, n = joined[j], rest[i], int(d[i, j] / (0.1 * reach) + 1e-6)
        for t in np.linspace(0, 1, n + 2)[1:-1]:
            x = P[a] + t * (P[b] - P[a])
            if free is None or free(x):
                spots.append((x, a if t < 0.5 else b))
        spots.append((P[b], b))
        joined.append(b)
    X, wide = np.array([x for x, _ in spots]), gap(near, reach, every)[[i for _, i in spots]]
    took = [0]
    while True:
        d = np.linalg.norm(X[:, None] - X[took][None], axis=2).min(1)
        open_ = np.nonzero(d >= wide - 1e-6 * reach)[0]
        if not len(open_):
            return [spots[i] for i in took]
        took.append(int(open_[np.argmax(d[open_] <= d[open_].min() + 1e-6 * reach)]))


def looked_through(F, D):
    """free(x) in the world: some picture sees farther than x where x lies in it."""
    def free(x):
        for f, z in zip(F, D):
            c = (x - f["M"][:3, 3]) @ f["M"][:3, :3]
            if c[2] < 0:
                k, d = f["k"], -c[2]
                u, v = int(k[0] * c[0] / d + k[2]), int(k[3] - k[1] * c[1] / d)
                if 0 <= u < z.shape[1] and 0 <= v < z.shape[0] and z[v, u] > 1.1 * d:
                    return True
        return False
    return free


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--photo")
    ap.add_argument("--along", action="store_true", help="a round at every step of the whole walk, one request each")
    ap.add_argument("--every", type=float, default=EVERY, help="with --along: the step, a share of the distance at which things begin (default 0.9)")
    ap.add_argument("--back", type=float, default=0.06, help="how far behind the photo's place, share of reach")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    a = ap.parse_args(argv)
    F, D = frames(a.scene)[:2]
    own = [i for i, f in enumerate(F) if f.get("walk")] or list(range(len(F)))
    first = own[0]
    if a.photo:
        named = [i for i, f in enumerate(F) if a.photo in (Path(f["file_path"]).name, Path(f["file_path"]).stem)]
        if not named:
            io.die(f"{a.photo} is not a picture of this scene")
        first = named[0]
    m = measure(F, D)
    at = [(F[first]["M"], F[first]["file_path"])]
    if a.along:
        own = own if first in own else [first, *own]
        near = [float(np.percentile(z[z > 0], 25)) if (z > 0).any() else m["reach"] for z in (np.asarray(D[i]) for i in own)]
        at = []
        for x, i in stops([F[i]["M"][:3, 3] for i in own], near, m["reach"], looked_through([F[i] for i in own], [D[i] for i in own]), own.index(first), a.every):
            M = np.array(F[own[i]]["M"], float)
            M[:3, 3] = x
            at.append((M, F[own[i]]["file_path"]))
    a.out.mkdir(parents=True, exist_ok=True)
    for f in a.out.glob("request-*.json"):                         # of an older plan
        f.unlink()
    groups, before = [], []
    for n, (M, photo) in enumerate(at, 1):
        V = cameras(M, m["A"], m["reach"], a.back)
        views = [dict(az=az, el=-pitch, share=1.0, c2w_world=c.round(7).tolist()) for az, pitch, c in V]
        groups.append(dict(thing=0, part=n - 1, views=views))
        io.write_json(a.out / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], FOV, a.width, a.height) for v in views])
        far = min((np.linalg.norm(M[:3, 3] - b) for b in before), default=0.0) / m["reach"]
        before.append(M[:3, 3])
        print(f"request {n}: {len(V)} views at {photo}" + (f", {far:.2f} of the reach from the nearest round before" if n > 1 else ""))
    io.write_json(a.out / "growth.json", dict(fov=FOV, width=a.width, height=a.height, A=np.asarray(m["A"]).tolist(), reach=float(m["reach"]), groups=groups))
    print(f"{len(groups)} request{'s' * (len(groups) > 1)}, {sum(io.FIRST + io.NEXT * (len(g['views']) - 1) for g in groups)} credits by the rate card; look at the views of each before the next is sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
