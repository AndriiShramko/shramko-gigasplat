#!/usr/bin/env python3
"""Cameras for a place that is only seen from outside: the passage behind a row of columns, a side aisle, a corridor behind an arch, the path behind a hedge. The visitor will walk there.

  python scripts/scene/growth/walk_behind.py SCENE --out PLAN                                         a map with a grid: read the passage from it
  python scripts/scene/growth/walk_behind.py SCENE --out PLAN --way=-9.5,-19 --way=-9.2,-42 --wall left

A camera of the walk looks into such a passage from the side and shows a slice of it; rings do not get in at all. Here one request goes in and walks through: three looks lead from the open side
through the first opening, so that the first new picture still sees what is known. Then at every station one look goes on along the way, one to the wall, one to the back of the columns
and what lies behind them, and at every second station one back. All of them are drawn together, so wall, floor, ceiling and the backs of the columns fit each other.

--way=X,Y     a corner of the middle line of the passage, in the grid of the map; two or more, in the order of walking. A long way is cut into requests of at most 32 views
--wall        on which side of the walker the closed wall lies (left or right); the other side is where the columns and the known open place are
--eye H       height of the eyes over the floor (default: that of the walk, at most a fifth of the reach)

SCENE is the folder that atlas_to_scene.py made; no graphics card is needed. Writes map.jpg, growth.json and request-N-cameras.json; next comes pick_context.py. Free: nothing is sent.
After such a request the training must begin with it: scripts/scene/start_points.py. Else the few new pictures get lost among the old ones, and the passage stays fog.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_scale import frames, io, measure, points, request_camera  # noqa: E402

STATION, FOV, MOST = 2.5, 85.0, 32                            # steps of the way in heights of the eyes; degrees; views of a request
EYE = 0.2                                                     # the eyes are at most so high, as a share of the reach
CROWD = 40                                                    # so many known points within the clear room: the camera would stand in a thing


def floor_at(X, p, r):
    """Height of the floor at a place: the lowest level where many points lie."""
    away = abs(X[:, :2] - p[:2]).max(1)
    for wide in (1, 2, 4):                                     # few pictures look in there: then a wider piece of floor
        z = X[away < wide * r, 2]
        if len(z) >= 30:
            break
    else:
        return None
    n, e = np.histogram(z, bins=np.arange(z.min(), z.max() + 0.2 * r, 0.1 * r))
    i = int(np.nonzero(n >= 0.3 * n.max())[0][0])
    return float((e[i] + e[i + 1]) / 2)


def look(p, q):
    """A level camera (right, up, back) at p that looks at q, in the level frame."""
    b = np.asarray(p, float) - np.asarray(q, float)
    b /= np.linalg.norm(b)
    r = np.cross([0, 0, 1.0], b)
    r /= np.linalg.norm(r)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, np.cross(b, r), b, p
    return M


def stations(way, step):
    """Places along the way and the direction of walking there."""
    way = np.asarray(way, float)
    leg = np.linalg.norm(np.diff(way, axis=0), axis=1)
    if len(way) < 2 or leg.min() <= 0:
        io.die("the way needs two or more different corners")
    at = np.concatenate([[0], np.cumsum(leg)])
    t = np.linspace(0, at[-1], max(2, int(round(at[-1] / step)) + 1))
    i = np.clip(np.searchsorted(at, t, side="right") - 1, 0, len(leg) - 1)
    on = np.diff(way, axis=0)[i] / leg[i, None]
    return way[i] + on * (t - at[i])[:, None], on


def walk(P, on, z, e, wall):
    """Views of one request, [(what, camera)]. P: stations, on: directions, z: floors, e: height of the eyes, wall: +1 left, -1 right."""
    to_wall = np.stack([-on[:, 1], on[:, 0]], 1) * wall
    at = lambda i, a, w, h: np.append(P[i] + on[i] * a * e + to_wall[i] * w * e, z[i] + h * e)            # noqa: E731
    V = [("in", look(at(0, -0.75 * (1 - f), -3 * (1 - f), 1 - 0.15 * (1 - f)), at(0, 1.75, 1.5, 0.9))) for f in (0.0, 0.4, 0.75)]
    half = STATION / 2
    for i in range(len(P)):
        V.append(("on", look(at(i, 0, 0, 1), at(i, 3, 0.6, 0.95))))
        V.append(("wall", look(at(i, half, -0.4, 1), at(i, half + 1, 2.5, 1.1))))
        V.append(("columns", look(at(i, half, 0.4, 1), at(i, half + 1, -2.5, 1.0))))
        if i % 2:
            V.append(("back", look(at(i, 0, 0, 1), at(i, -3, -0.4, 0.95))))
    return V


def chart(path, X, s, e, floor, way=None, groups=()):
    """From above, with a grid: white stands at the height of the eyes, yellow is the walk. Returns where the picture lies."""
    r = s["reach"]
    lo, hi = s["path"][:, :2].min(0) - 2 * r, s["path"][:, :2].max(0) + 2 * r
    k = 1400 / (hi - lo).max()
    W, H = (((hi - lo) * k).astype(int) + 1).tolist()
    g = X[(X[:, 2] > floor + 0.4 * e) & (X[:, 2] < floor + 1.4 * e) & (X[:, :2] > lo).all(1) & (X[:, :2] < hi).all(1)]
    n = np.zeros((H, W))
    np.add.at(n, (((hi[1] - g[:, 1]) * k).astype(int), ((g[:, 0] - lo[0]) * k).astype(int)), 1)
    im = Image.fromarray(np.repeat((230 * np.minimum(n / max(np.percentile(n[n > 0], 80) if (n > 0).any() else 1, 1), 1)).astype(np.uint8)[..., None], 3, 2))
    dr, px = ImageDraw.Draw(im), lambda p: ((p[0] - lo[0]) * k, (hi[1] - p[1]) * k)                     # noqa: E731
    d = 10.0 ** np.floor(np.log10(r))
    d *= 5 if r / d >= 5 else 2 if r / d >= 2 else 1
    for a in np.arange(np.ceil(lo[0] / d), hi[0] / d):
        dr.line([px((a * d, lo[1])), px((a * d, hi[1]))], fill=(40, 70, 90))
        dr.text((px((a * d, 0))[0] + 3, 3), f"x {a * d:g}", fill=(120, 200, 255))
    for a in np.arange(np.ceil(lo[1] / d), hi[1] / d):
        dr.line([px((lo[0], a * d)), px((hi[0], a * d))], fill=(40, 70, 90))
        dr.text((3, px((0, a * d))[1] + 2), f"y {a * d:g}", fill=(120, 200, 255))
    dr.line([px(p) for p in s["path"]], fill=(255, 200, 60), width=3)
    if way is not None:
        dr.line([px(p) for p in way], fill=(0, 230, 160), width=2)
    for i, V in enumerate(groups):
        for _, M in V:
            x, y = px(M[:3, 3])
            dr.line([x, y, x - 12 * M[0, 2], y + 12 * M[1, 2]], fill=((90, 160, 255), (255, 120, 200))[i % 2], width=2)
    im.save(path, quality=90)
    return np.array([lo[0], hi[1]]), k                         # the upper left corner and pixels in a unit


def run(scene, out, way=(), wall="left", eye=None):
    F, D = frames(scene)
    s = measure(F, D)
    X, r, A, out = points(F, D) @ s["A"], s["reach"], s["A"], Path(out)
    out.mkdir(parents=True, exist_ok=True)
    under = [(p[2] - f) for p in s["path"] if (f := floor_at(X, p, 0.1 * r)) is not None]
    e = eye or min(float(np.median(under)) if under and np.median(under) > 0.02 * r else EYE * r, EYE * r)
    ground = float(np.median(s["path"][:, 2])) - (float(np.median(under)) if under else e)
    if not len(way):
        chart(out / "map.jpg", X, s, e, ground)
        print(f"eyes {e:.3g} over the floor, reach {r:.3g}; read the corners of the passage from {out / 'map.jpg'} and give them with --way=X,Y")
        return None
    P, on = stations(way, STATION * e)
    z = [floor_at(X, p, 0.1 * r) for p in P]
    known = [v for v in z if v is not None]
    if not known:
        io.die("no floor is known along this way; look at the map: is the passage where you say?")
    i = [k for k, v in enumerate(z) if v is not None]
    z = np.interp(np.arange(len(z)), i, known)
    most = next(n for n in range(12, 0, -1) if 3 + 3 * n + n // 2 <= MOST)          # stations of one request
    parts = np.array_split(np.arange(len(P)), int(np.ceil(len(P) / most)))
    groups = [walk(P[k], on[k], z[k], e, 1 if wall == "left" else -1) for k in parts]
    inside = sum(int((np.linalg.norm(X - M[:3, 3], axis=1) < 0.25 * e).sum() > CROWD) for V in groups for _, M in V)
    world = np.eye(4)
    world[:3, :3] = A
    res = dict(fov=FOV, width=1280, height=720, A=A.tolist(), reach=r,
               groups=[dict(views=[dict(what=w, pos=M[:3, 3].round(6).tolist(), c2w_world=(world @ M).round(7).tolist()) for w, M in V]) for V in groups])
    (out / "growth.json").write_text(json.dumps(res), encoding="utf-8")
    for f in out.glob("request-*.json"):
        f.unlink()
    for n, g in enumerate(res["groups"], 1):
        io.write_json(out / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], FOV, 1280, 720) for v in g["views"]])
    chart(out / "map.jpg", X, s, e, float(np.median(z)), way, groups)
    print(f"{len(P)} stations {STATION * e:.3g} apart, eyes {e:.3g} over the floor; views of the requests: {', '.join(str(len(V)) for V in groups)}")
    if inside:
        print(f"NOTE {inside} cameras stand in a thing that is already known: look at {out / 'map.jpg'} and move the way")
    print(f"next: python scripts/scene/growth/pick_context.py SCENE --model scene.ply --plan {out / 'growth.json'} --group 1")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--out", required=True)
    ap.add_argument("--way", action="append", default=[], metavar="X,Y", type=lambda t: tuple(map(float, t.split(","))))
    ap.add_argument("--wall", choices=("left", "right"), default="left")
    ap.add_argument("--eye", type=float)
    a = ap.parse_args(argv)
    run(a.scene, a.out, a.way, a.wall, a.eye)
    return 0


if __name__ == "__main__":
    sys.exit(main())
