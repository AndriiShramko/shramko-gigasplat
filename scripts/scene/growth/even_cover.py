#!/usr/bin/env python3
"""The smallest set of new cameras for everything a walking person sees and no picture has shown from near. Even over the whole scene, any scene.

  python scripts/scene/growth/even_cover.py SCENE --out PLAN                       how much is known, how much every next request would add, and a map
  python scripts/scene/growth/even_cover.py SCENE --out PLAN --requests 5          five requests of 32 views, ready for pick_context.py

Rings give every side of a thing, and rounds show the walk; between them a scene has places that ten pictures show and places that none does. Here the walker is asked: from a grid of
places on the floor, wherever one can stand, he looks to all sides. A spot he sees is known when a picture shows it from not more than 1.6 times as far and within 60 degrees of
his own look. The other spots are the demand. Cameras are then taken from the same places one by one, each where it shows most of what is still missing, and the table says what each
request brings. The pictures brought about two thirds of the promise in our one test: they show some places otherwise than the known points. **Stop where the gain gets small**: one more picture of a known surface makes it softer, not sharper. The cameras of a request stand in one band across the walk, so its views fit each other.

--within R     how far from the walk a visitor may go, in scene units (default: the reach that scene_scale.py measures)
--step S       distance of the places (default: 1.5 heights of the eyes)
--eye H        height of the eyes over the floor (default: that of the walk, at most a fifth of the reach)
--across A B   only places with A < across < B in the level frame of the map, for example to leave out what lies behind a wall

SCENE is the folder that atlas_to_scene.py made; needs numpy and Pillow, no graphics card. Writes map.jpg (green: known, red: not; blue: the new cameras), growth.json and request-N-cameras.json.
Free: nothing is sent. A place where nothing is known yet is not in the plan: no camera jumps into the unknown. When the new views are there, let them vote, and run it again.
Look at every new view that goes out of the scene: there the service makes things up. Afterwards the training begins with the new pictures: scripts/scene/start_points.py.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_scale import frames, io, measure, points, request_camera  # noqa: E402
from walk_behind import EYE, chart, floor_at, look  # noqa: E402

FOV, MOST = 85.0, 32                                          # degrees; views of a request
SIDES, TILT = 5, (-12, 16)                                    # looks from one place, and how far down and up they go
FARTHER, BESIDE = 1.6, 0.5                                    # a picture knows a spot from so many times the distance, within 60 degrees (cosine)
W, H, SPOTS = 96, 54, 200                                     # size of a small look, spots asked in each
MANY = 1_000_000                                              # known points that are asked; more only take time
CLEAR, LOOSE = 0.35, 8                                        # free room round a camera, in heights of the eyes; so many points in it are still no wall


def confirmed(X, F, D):
    """The known points that the pictures agree on. A stray point close to a camera would stand in the plan as a wall, and what lies behind it as unseen."""
    yes, no = np.zeros(len(X), np.float32), np.zeros(len(X), np.float32)
    for g, z in zip(F, D):
        u, v, d = io.project(X, g["k"], g["M"])
        i = np.nonzero((d > 1e-3) & (u >= 0) & (v >= 0) & (u < z.shape[1]) & (v < z.shape[0]))[0]
        t, d = z[v[i].astype(int), u[i].astype(int)], d[i]
        w = 1 / d ** 2                                        # who stands nearer sees better
        yes[i] += w * ((t > 0) & (abs(t - d) < 0.06 * d))
        no[i] += w * (t > 1.15 * d)
    return X[yes > no]


def small_look(X, M, f):
    """Depth of the known points from a new camera; the gaps between points are closed by their neighbours. 0: nothing known."""
    u, v, d = io.project(X, [f, f, W / 2, H / 2], M)
    i = np.nonzero((d > 1e-3) & (u >= 0) & (u < W) & (v >= 0) & (v < H))[0]
    z = np.full(W * H, np.inf, np.float32)
    np.minimum.at(z, v[i].astype(int) * W + u[i].astype(int), d[i].astype(np.float32))
    z = z.reshape(H, W)
    z[np.isinf(z)] = 0
    near = io.around(z)[0]
    return np.where(near > 0, near, 0)


def sees(M, k, z, X, look_, far, slack):
    """Which spots a picture shows, from near enough and from the side the walker sees."""
    u, v, d = io.project(X, k, M)
    h, w = z.shape
    ok = (d > 1e-3) & (u >= 1) & (v >= 1) & (u < w - 1) & (v < h - 1)
    i = np.nonzero(ok)[0]
    t = z[v[i].astype(int), u[i].astype(int)]
    q = M[:3, 3] - X[i]
    e = np.linalg.norm(q, axis=1)
    good = (t > 0) & (d[i] < t * (1 + slack)) & (d[i] > t * (1 - 2 * slack)) & (e < FARTHER * far[i]) & ((q * look_[i]).sum(1) > BESIDE * e)
    out = np.zeros(len(X), bool)
    out[i[good]] = True
    return out


def places(X, s, e, step, within, turn):
    """Where a visitor can stand: over a known floor, near the walk, with free room round the head."""
    P = s["path"][:, :2]
    lo, hi = P.min(0) - within, P.max(0) + within
    G = np.stack(np.meshgrid(np.arange(lo[0], hi[0] + step, step), np.arange(lo[1], hi[1] + step, step)), -1).reshape(-1, 2)
    away = np.array([np.sqrt(((P - g) ** 2).sum(1)).min() for g in G])
    G = G[(away <= within) & (G[:, 0] > turn[0]) & (G[:, 0] < turn[1])]
    base, out = float(np.median(s["path"][:, 2])) - e, []
    near = X[(X[:, 2] > base - 2 * e) & (X[:, 2] < base + 4 * e)]
    for g in G:
        here = near[(abs(near[:, :2] - g) < step).all(1)]
        best, room = None, CLEAR * e
        for c in g + step / 3 * np.array([(x, y) for x in (0, -1, 1) for y in (0, -1, 1)]):       # in every cell the freest place: a passage is narrower than the grid
            under = (abs(here[:, :2] - c) < 0.25 * step).all(1).sum() >= 30                 # nothing seen right here: behind a wall
            z = floor_at(here, c, 0.25 * step) if under else None
            if z is None or abs(z - base) > 1.5 * e:
                continue
            p = np.append(c, z + e)
            d = ((here - p) ** 2).sum(1)
            free = float(np.partition(d, LOOSE)[LOOSE]) ** 0.5 if len(d) > LOOSE else step      # a few loose points are no wall
            if free > 1.05 * room:
                best, room = p, free
        if best is not None:
            out.append(best)
    return np.array(out)


def bands(V, chosen, n):
    """Cut the cameras into n bands along the walk, each in the order of a short way."""
    along = np.argsort([V[i][1, 3] for i in chosen], kind="stable")
    out = []
    for part in np.array_split(np.array(chosen)[along], n):
        left, way = list(part), []
        while left:
            j = 0 if not way else int(np.argmin([np.linalg.norm(V[i][:3, 3] - V[way[-1]][:3, 3]) for i in left]))
            way.append(left.pop(j))
        out.append(way)
    return out


def run(scene, out, requests=0, within=None, step=None, eye=None, turn=(-np.inf, np.inf)):
    F, D = frames(scene)
    s = measure(F, D)
    A, r, X, out = s["A"], s["reach"], points(F, D), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if len(X) > MANY:
        X = X[np.random.default_rng(0).choice(len(X), MANY, replace=False)]
    X = (confirmed(X, F, D) @ A).astype(np.float32)
    under = [p[2] - f for p in s["path"] if (f := floor_at(X, p, 0.1 * r)) is not None]
    e = eye or min(float(np.median(under)) if under and np.median(under) > 0.02 * r else EYE * r, EYE * r)
    step, rng = step or 1.5 * e, np.random.default_rng(0)
    P = places(X, s, e, step, within or r, turn)
    if not len(P):
        io.die("there is no known floor to stand on beside the walk; is --within too small?")
    V = []
    for p in P:
        first = rng.uniform(0, 360 / SIDES)
        for i in range(SIDES):
            a, t = np.radians(first + 360 / SIDES * i), np.radians(rng.uniform(*TILT))
            M = np.eye(4)
            M[:4, :4] = look(p, p + np.array([np.cos(a) * np.cos(t), np.sin(a) * np.cos(t), np.sin(t)]))
            V.append(M)
    f = W / 2 / np.tan(np.radians(FOV) / 2)
    with ThreadPoolExecutor(4) as pool:
        Z = list(pool.map(lambda M: small_look(X, M, f), V))
    S, L, R, O = [], [], [], []
    for i, (M, z) in enumerate(zip(V, Z)):
        v, u = np.nonzero((z > CLEAR * e) & (z < 3 * r))
        j = rng.permutation(len(v))[:SPOTS]
        x = io.lift(u[j] + 0.5, v[j] + 0.5, z[v[j], u[j]], [f, f, W / 2, H / 2], M)
        q = M[:3, 3] - x
        d = np.linalg.norm(q, axis=1)
        S.append(x), L.append(q / d[:, None]), R.append(d), O.append(np.full(len(x), i))
    S, L, R, O = np.concatenate(S), np.concatenate(L), np.concatenate(R), np.concatenate(O)
    turned = [np.block([[A.T @ g["M"][:3, :3], (A.T @ g["M"][:3, 3])[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]]) for g in F]
    with ThreadPoolExecutor(4) as pool:
        known = np.zeros(len(S), bool)
        for k in pool.map(lambda x: sees(x[0], x[1]["k"], x[2], S, L, R, 0.06), zip(turned, F, D)):
            known |= k
        missing = np.nonzero(~known)[0]
        gives = np.array(list(pool.map(lambda x: sees(x[0], [f, f, W / 2, H / 2], x[1], S[missing], L[missing], R[missing], 0.06), zip(V, Z))))
    print(f"{len(P)} places, {len(V)} looks: {known.mean():.0%} of what a walker sees is known from near; new cameras could bring {(known.sum() + gives.any(0).sum()) / len(S):.0%}")
    left, chosen, now = np.ones(len(missing), np.float32), [], known.mean()
    most = min(len(V), MOST * (requests or 10))
    for n in range(most):
        g = gives.astype(np.float32) @ left
        i = int(g.argmax())
        if g[i] < 1:
            break
        chosen.append(i)
        left[gives[i]] = 0
        if (n + 1) % MOST == 0 or n + 1 == most:
            then = 1 - left.sum() / len(S)
            print(f"  request {(n + 1) // MOST or 1}: {then:.0%} known (+{then - now:.0%})")
            now = then
    share = [1 - known[O == i].mean() if (O == i).any() else 1.0 for i in range(len(V))]
    parts = bands(V, chosen, requests) if requests and chosen else []
    path = out / "map.jpg"
    lo, k = chart(path, X, s, e, float(np.median(P[:, 2])) - e)
    im = Image.open(path)
    dr = ImageDraw.Draw(im)
    for i, M in list(enumerate(V)) + [(None, V[i]) for way in parts for i in way]:
        x, y = (M[0, 3] - lo[0]) * k, (lo[1] - M[1, 3]) * k
        c = (70, 130, 255) if i is None else (int(255 * share[i]), int(200 * (1 - share[i])), 40)
        dr.line([x, y, x - M[0, 2] * step * k * (0.45 if i is None else 0.3), y + M[1, 2] * step * k * (0.45 if i is None else 0.3)], fill=c, width=4 if i is None else 2)
    im.save(path, quality=90)
    print(f"look at {path}: red looks are not known, blue ones are the new cameras")
    if not parts:
        return None
    world = np.eye(4)
    world[:3, :3] = A
    res = dict(fov=FOV, width=1280, height=720, A=A.tolist(), reach=r,
               groups=[dict(views=[dict(what="even", pos=V[i][:3, 3].round(6).tolist(), c2w_world=(world @ V[i]).round(7).tolist()) for i in way]) for way in parts])
    (out / "growth.json").write_text(json.dumps(res), encoding="utf-8")
    for old in out.glob("request-*.json"):
        old.unlink()
    for n, g in enumerate(res["groups"], 1):
        io.write_json(out / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], FOV, 1280, 720) for v in g["views"]])
    print(f"{len(parts)} requests of {', '.join(str(len(w)) for w in parts)} views. Send every second band first, let the views vote, then the bands between them: they hold on to both sides")
    print(f"next: python scripts/scene/growth/pick_context.py SCENE --model scene.ply --plan {out / 'growth.json'} --group 1")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--out", required=True)
    ap.add_argument("--requests", type=int, default=0)
    ap.add_argument("--within", type=float)
    ap.add_argument("--step", type=float)
    ap.add_argument("--eye", type=float)
    ap.add_argument("--across", type=float, nargs=2, default=(-np.inf, np.inf), metavar=("A", "B"))
    a = ap.parse_args(argv)
    run(a.scene, a.out, a.requests, a.within, a.step, a.eye, a.across)
    return 0


if __name__ == "__main__":
    sys.exit(main())
