#!/usr/bin/env python3
"""The smallest set of new cameras for everything a walking person sees and no picture has shown from near. Even over the whole scene, any scene.

  python scripts/scene/growth/even_cover.py SCENE --out PLAN                       how much is known, how much every next request would add, and a map
  python scripts/scene/growth/even_cover.py SCENE --out PLAN --requests 5          five requests of 32 views, ready for pick_context.py
  python scripts/scene/growth/even_cover.py SCENE --out cover --levels --gate      before the full training and before you show a scene: READY or NOT READY

Rings give every side of a thing, and rounds show the walk; between them a scene has places that ten pictures show and places that none does. Here the walker is asked: from a grid of
places on the floor, wherever one can stand, he looks to all sides. A spot he sees is known when a picture shows it from near enough and from a side like his own. The other spots are
the demand. Cameras are then taken from the same places one by one, each where it shows most of what is still missing, and the table says what each request brings.
A part of every promise gets lost, because some views do not come home whole. "Count on" has this in it: it takes the share of the generated views that votes.json trusts, two thirds at
most. **Stop where the gain gets small**: one more picture of a known surface makes it softer, not sharper. The cameras of a request stand in one band across the walk, so its views fit each other.

A spot is known when a picture shows it from at most 1.5 times as far as the walker and within 37 degrees of his look. A camera is planned only when at least a third of what it will see is
known, from pictures or from a camera planned before it: the plan creeps, it does not jump. --old-rule: 1.6 times as far and 60 degrees, only to compare with numbers of before 29 December 2026.

--levels       places on every known floor, not only that of the walk: galleries, terraces, stairs, a lower court. A floor counts when it is as wide as three places, the head has free room
               and a picture has looked through the air there. Each level gets its own numbers and its own map
--gate [SHARE] the last line says READY or NOT READY with the worst level, the worst height there and the requests that are missing; exit code 1 when not ready. SHARE (default 0.8) is a part
               of the ceiling, of what cameras in free air can show at all. Every level must have it: a good street does not hide an empty gallery
--within R     how far from the walk a visitor may go, in scene units (default: the reach that scene_scale.py measures)
--step S       distance of the places (default: 1.5 heights of the eyes)
--eye H        height of the eyes over the floor (default: that of the walk, at most a fifth of the reach)
--across A B   only places with A < across < B in the level frame of the map, for example to leave out what lies behind a wall

SCENE is the folder that atlas_to_scene.py made; needs numpy and Pillow, no graphics card. Writes map.jpg (green: known, red: not; blue: the new cameras), cover.json with all numbers,
and for --requests growth.json and request-N-cameras.json.
Free: nothing is sent. When it says that a part "needs a jump", send what is planned, let the views vote, and run it again: what they show for the first time counts from then on, and the
next plan goes on from their edge. "From nothing" is the whole bill, had no picture been taken yet. It knows only the shape that the pictures have shown so far.
Look at every new view that goes out of the scene: there the service makes things up. Afterwards the training begins with the new pictures: scripts/scene/start_points.py.
"""
from __future__ import annotations

import argparse
import heapq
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
RULE = (1.5, 0.8)                                             # a picture knows a spot from so many times the distance, within 37 degrees (cosine)
OLD_RULE = (1.6, 0.5)                                         # --old-rule: within 60 degrees
HOLD = 1 / 3                                                  # so much of what a new camera sees has to be known before: of 480 bought views those that knew 30 to 50 % came home as good as the others
GATE = 0.8                                                    # a scene is ready when the pictures show so much of what cameras in free air can show
KEPT, JUDGED = 0.67, 32                                       # so much of a promise comes true at most; with so many judged views the scene's own share counts, when it is lower
WANTED = (0.5, 0.7, 0.85)                                     # shares that the forecast names
W, H, SPOTS = 96, 54, 200                                     # size of a small look, spots asked in each
MANY = 1_000_000                                              # known points that are asked; more only take time
CLEAR, LOOSE = 0.35, 8                                        # free room round a camera, in heights of the eyes; so many points in it are still no wall
BAND, STOREY, FEW = 1.5, 1.2, 3                               # floor of the walk: so many heights of the eyes up and down; room between two floors; places that make a level


def blocks(X, far=None):
    """The points sorted into small boxes: a camera then asks only the boxes that lie before it. ``order`` says where each point was."""
    lo, hi = np.percentile(X, [1, 99], 0)
    c = np.clip((X - lo) / max(float((hi - lo).max()), 1e-9) * 32, -1, 32).astype(int) + 1
    key = (c[:, 0] * 34 + c[:, 1]) * 34 + c[:, 2]
    if far is not None:
        key += 34 ** 3 * np.log2(far / far.min()).astype(int)
    order = np.argsort(key, kind="stable")
    X, first = X[order], np.nonzero(np.diff(key[order], prepend=-1))[0]
    n = np.diff(first, append=len(X))
    centre = np.add.reduceat(X, first).astype(float) / n[:, None]
    wide = np.maximum.reduceat(np.linalg.norm(X - np.repeat(centre, n, 0), axis=1), first)
    return dict(X=X, order=order, n=n, centre=centre, wide=wide * 1.001, far=None if far is None else np.maximum.reduceat(far[order], first))


def before(B, M, k, shape, farther=None):
    """Numbers of the points in the boxes that this camera may see."""
    c = (B["centre"] - M[:3, 3]) @ M[:3, :3]
    x, y, d, r = c[:, 0], c[:, 1], -c[:, 2], B["wide"]
    ok = d > -r
    for side, f, m in ((x, k[0], k[2]), (-x, k[0], shape[1] - k[2]), (-y, k[1], k[3]), (y, k[1], shape[0] - k[3])):
        ok &= f * side + m * d > -r * np.hypot(f, m)
    if farther:
        ok &= np.linalg.norm(c, axis=1) - r < farther * B["far"]
    return np.nonzero(np.repeat(ok, B["n"]))[0]


def confirmed(X, F, D):
    """The known points that the pictures agree on. A stray point close to a camera would stand in the plan as a wall, and what lies behind it as unseen."""
    B = blocks(X)
    yes, no = np.zeros(len(X), np.float32), np.zeros(len(X), np.float32)

    def vote(x):
        g, z = x
        i = before(B, g["M"], g["k"], z.shape)
        u, v, d = io.project(B["X"][i], g["k"], g["M"])
        j = np.nonzero((d > 1e-3) & (u >= 0) & (v >= 0) & (u < z.shape[1]) & (v < z.shape[0]))[0]
        t, d = z[v[j].astype(int), u[j].astype(int)], d[j]
        w = 1 / d ** 2                                        # who stands nearer sees better
        return i[j], w * ((t > 0) & (abs(t - d) < 0.06 * d)), w * (t > 1.15 * d)

    with ThreadPoolExecutor(4) as pool:
        for i, a, b in pool.map(vote, zip(F, D)):
            yes[i] += a
            no[i] += b
    keep = np.zeros(len(X), bool)
    keep[B["order"]] = yes > no
    return X[keep]


def small_look(B, M, f):
    """Depth of the known points from a new camera; the gaps between points are closed by their neighbours. 0: nothing known."""
    k = [f, f, W / 2, H / 2]
    u, v, d = io.project(B["X"][before(B, M, k, (H, W))], k, M)
    i = np.nonzero((d > 1e-3) & (u >= 0) & (u < W) & (v >= 0) & (v < H))[0]
    z = np.full(W * H, np.inf, np.float32)
    np.minimum.at(z, v[i].astype(int) * W + u[i].astype(int), d[i].astype(np.float32))
    z = z.reshape(H, W)
    z[np.isinf(z)] = 0
    near = io.around(z)[0]
    return np.where(near > 0, near, 0)


def sees(M, k, z, B, look_, far, rule, slack=0.06):
    """Numbers of the spots that a picture shows, from near enough and from the side the walker sees."""
    i = before(B, M, k, z.shape, rule[0])
    X = B["X"][i]
    u, v, d = io.project(X, k, M)
    h, w = z.shape
    j = np.nonzero((d > 1e-3) & (u >= 1) & (v >= 1) & (u < w - 1) & (v < h - 1))[0]
    i, t, d = i[j], z[v[j].astype(int), u[j].astype(int)], d[j]
    q = M[:3, 3] - X[j]
    e = np.linalg.norm(q, axis=1)
    good = (t > 0) & (d < t * (1 + slack)) & (d > t * (1 - 2 * slack)) & (e < rule[0] * far[i]) & ((q * look_[i]).sum(1) > rule[1] * e)
    return i[good].astype(np.int32)


def how_many(turned, D, B, look_, far, rule):
    """How many pictures show each spot from near and from a like side."""
    n = np.zeros(len(B["X"]), int)
    with ThreadPoolExecutor(4) as pool:
        for i in pool.map(lambda x: sees(*x[0], x[1], B, look_, far, rule), zip(turned, D)):
            n[i] += 1
    return n


def cells(s, step, within, turn):
    """The middle of every square of the grid that is near enough to the walk."""
    P = s["path"][:, :2]
    lo, hi = P.min(0) - within, P.max(0) + within
    G = np.stack(np.meshgrid(np.arange(lo[0], hi[0] + step, step), np.arange(lo[1], hi[1] + step, step)), -1).reshape(-1, 2)
    away = np.array([np.sqrt(((P - g) ** 2).sum(1)).min() for g in G])
    return G[(away <= within) & (G[:, 0] > turn[0]) & (G[:, 0] < turn[1])]


def columns(X, G, step):
    """For every square the known points in and round it, and the nine spots in it where a visitor may stand: a passage is narrower than the grid."""
    X = X[np.argsort(X[:, 0], kind="stable")]
    for n, (g, i, j) in enumerate(zip(G, np.searchsorted(X[:, 0], G[:, 0] - step), np.searchsorted(X[:, 0], G[:, 0] + step, side="right"))):
        here = X[i:j]
        yield n, here[(abs(here[:, :2] - g) < step).all(1)], g + step / 3 * np.array([(x, y) for x in (0, -1, 1) for y in (0, -1, 1)])


def free_room(here, p, step):
    """How far the head is from the next thing; a few loose points are no wall."""
    d = ((here - p) ** 2).sum(1)
    return float(np.partition(d, LOOSE)[LOOSE]) ** 0.5 if len(d) > LOOSE else step


def places(X, s, e, step, G):
    """Where a visitor can stand on the floor of the walk: over a known floor, with free room round the head. Gives the places and the square of each."""
    base, out, cell = float(np.median(s["path"][:, 2])) - e, [], []
    for n, here, spots in columns(X[(X[:, 2] > base - 2 * e) & (X[:, 2] < base + 4 * e)], G, step):
        best, room = None, CLEAR * e
        for c in spots:                                                                     # in every square the freest place
            under = (abs(here[:, :2] - c) < 0.25 * step).all(1).sum() >= 30                 # nothing seen right here: behind a wall
            z = floor_at(here, c, 0.25 * step) if under else None
            if z is None or abs(z - base) > BAND * e:
                continue
            p = np.append(c, z + e)
            free = free_room(here, p, step)
            if free > 1.05 * room:
                best, room = p, free
        if best is not None:
            out.append(best), cell.append(n)
    return np.array(out).reshape(-1, 3), np.array(cell, int)


def floors_over(box, c, half, e):
    """Heights of all level things in a small column: many points in a thin layer that covers half of the column. A wall is a line in it, a tree fills it at every height."""
    if len(box) < 30:
        return []
    low = box[:, 2].min()
    b = ((box[:, 2] - low) / (0.1 * e)).astype(int)
    x, y = np.clip(((box[:, :2] - c) / half + 1) * 2, 0, 3).astype(int).T
    n = np.zeros((b.max() + 6, 16), int)
    np.add.at(n, (b + 1, x * 4 + y), 1)
    n = n.cumsum(0)
    layer = n[5:] - n[:-5]                                                                  # row i: the points from i to i + 5 tenths of the eyes
    many, full, out = layer.sum(1), (layer > 0).sum(1), []
    for i in np.argsort(-many, kind="stable"):
        if full[i] < 8 or many[i] < 10:
            continue
        z = float(np.median(box[(b >= i) & (b < i + 5), 2]))
        if many[i] >= 0.5 * (abs(box[:, 2] - z) < e).sum() and all(abs(z - o) >= STOREY * e for o in out):
            out.append(z)
    return out


def air(P, turned, D):
    """Which heads stand in air that a picture has looked through. Behind a ceiling or a wall there is none. Three pictures with nothing known there (the sky) count as one."""
    n = np.zeros(len(P))
    for (M, k), z in zip(turned, D):
        u, v, d = io.project(P, k, M)
        i = np.nonzero((d > 1e-3) & (u >= 0) & (v >= 0) & (u < min(z.shape[1], 2 * k[2])) & (v < min(z.shape[0], 2 * k[3])))[0]
        t = z[v[i].astype(int), u[i].astype(int)]
        n[i] += (t > 1.06 * d[i]) + (t == 0) / 3
    return n > 0.99


def other_floors(X, s, e, step, G, P, cell, turned, D):
    """Standing places over every other known floor: a gallery, a terrace, stairs, a lower court."""
    base = float(np.median(s["path"][:, 2])) - e
    low, top = np.percentile(X[:, 2], [0.1, 99.9])
    walk, found = dict(zip(cell.tolist(), P[:, 2] - e)), []
    for n, here, spots in columns(X[(X[:, 2] >= low) & (X[:, 2] <= top)], G, step):
        for c in spots:
            for z in floors_over(here[(abs(here[:, :2] - c) < 0.25 * step).all(1)], c, 0.25 * step, e):
                p = np.append(c, z + e)
                if p[2] <= top and (abs(z - walk[n]) >= STOREY * e if n in walk else abs(z - base) > BAND * e):
                    free = free_room(here, p, step)
                    if free > 1.05 * CLEAR * e:
                        found.append((n, free, p))
    if not found:
        return P
    keep, seen = {}, air(np.array([p for _, _, p in found]), turned, D)
    for n, free, p in sorted((f for f, ok in zip(found, seen) if ok), key=lambda f: (f[0], -f[1])):
        if all(abs(p[2] - q[2]) >= STOREY * e for q in keep.get(n, [])):
            keep.setdefault(n, []).append(p)
    Q = np.array([p for ps in keep.values() for p in ps]).reshape(-1, 3)
    left, big = set(range(len(Q))), []                                                      # an awning or the roof of a car is no floor: it takes places side by side
    while left:
        part, new = [], [left.pop()]
        while new:
            i = new.pop()
            part.append(i)
            near = [j for j in left if (abs(Q[j, :2] - Q[i, :2]) < 1.9 * step).all() and abs(Q[j, 2] - Q[i, 2]) < 1.1 * e]
            left.difference_update(near)
            new += near
        big += part if len(part) >= FEW else []
    return np.concatenate([P, Q[sorted(big)]])


def levels_of(h):
    """Sort the places into levels, h: heights in heights of the eyes. Again and again the slice, one height of the eyes thick, that holds most of the rest."""
    left, middle = np.ones(len(h), bool), []
    while left.any():
        z = np.sort(h[left])
        n = np.searchsorted(z, z + 1.0001, side="right") - np.arange(len(z))
        i = int(n.argmax())
        if n[i] < max(FEW, 0.01 * len(h)) and middle:                                       # so few join the nearest level
            break
        middle.append(float(np.median(z[i:i + n[i]])))
        left &= (h < z[i]) | (h > z[i + n[i] - 1])
    middle = np.sort(middle)
    return middle, abs(h[:, None] - middle).argmin(1)


def choose(gives, left):
    """The cameras one by one, each where it shows most of what is left. Gives (number of the camera, the spots it adds)."""
    left = left.copy()
    heap = [(-int(left[g].sum()), i) for i, g in enumerate(gives)]
    heapq.heapify(heap)
    while heap:
        most, i = heapq.heappop(heap)
        new = gives[i][left[gives[i]]]
        if len(new) == -most and most:
            left[new] = False
            yield i, new
        elif len(new):                                                                      # others have taken a part of it: ask again when it is its turn
            heapq.heappush(heap, (-len(new), i))


def grow(gives, known, own, looks):
    """The same, but only cameras that see at least HOLD of what is known by then. own: the camera that every spot was found by, looks: how many cameras there are.
    Gives (number of the camera, the spots it adds); it ends when all that is left needs a jump."""
    known, most = known.copy(), np.array([len(g) for g in gives])                           # most: never less than what a camera still adds
    seen = np.maximum(np.bincount(own, minlength=looks), 1)
    share = np.bincount(own, known, looks) / seen
    while True:
        order = np.where(share >= HOLD, most, 0)
        best, new = None, None
        while True:
            i = int(order.argmax())
            if best is not None and most[best] >= order[i]:
                break
            if not order[i]:
                return
            x = gives[i][~known[gives[i]]]
            most[i] = order[i] = len(x)
            if best is None or len(x) > most[best]:
                best, new = i, x
            order[i] = 0
        if not len(new):
            continue
        known[new] = True
        most[best] = 0
        share = np.bincount(own, known, looks) / seen
        yield best, new


def kept(scene):
    """The part of a promise that comes true: the share of generated views that came home whole, never more than KEPT."""
    votes = Path(scene) / "votes.json"
    v = [x["trusted"] for x in io.read_json(votes).get("views", []) if not x.get("walk")] if votes.is_file() else []
    return min(KEPT, max(sum(v) / len(v), 0.1)) if len(v) >= JUDGED else KEPT


def bill(views, part=KEPT):
    """What so many views cost, and how many to count on, as a part of every promise gets lost."""
    def cost(n):
        r = -(-n // MOST)
        return dict(views=n, requests=r, credits=r * io.FIRST + (n - r) * io.NEXT)
    return {**cost(views), "count_on": cost(int(np.ceil(views / part)))}


def in_words(c):
    return ", ".join(f"{c[x]:,} {x[:-1] if c[x] == 1 else x}" for x in ("requests", "views", "credits"))


def table(times, can, which):
    """How many pictures show the spots of a part, and what cameras could show of them."""
    n = max(int(which.sum()), 1)
    t = np.bincount(np.minimum(times[which], 3), minlength=4) / n
    return dict(spots=int(which.sum()), shown_by={"0": t[0], "1": t[1], "2": t[2], "3+": t[3]}, shown=1 - t[0], ceiling=can[which].sum() / n)


def of_ceiling(t):
    return t["shown"] / t["ceiling"] if t["ceiling"] else 1.0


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


def judge(S, eyes, times, gives, level, on, heights, order, fresh, gate, part=KEPT):
    """All numbers of cover.json. S: the spots, eyes: height of the eyes that look at each, times: how many pictures show it, gives: what every new
    camera would show, level: from which level a spot is looked at, on: the level of every place, order: the new cameras in the order of the choice,
    [(camera, new spots)], fresh: the same as if there were no picture yet."""
    could = np.zeros(len(S), bool)
    for i in gives:
        could[i] = True
    known = times > 0
    can = known | could
    z, names = S[:, 2], ("lowest third", "middle third", "highest third")
    lo, hi = np.percentile(z, [1, 99])
    third = np.clip((z - lo) / max(hi - lo, 1e-9) * 3, 0, 2).astype(int)
    parts = {**{n: third == i for i, n in enumerate(names)}, "over the eyes": z > eyes}
    res = {"all": table(times, can, np.ones(len(S), bool)), "heights": {k: table(times, can, w) for k, w in parts.items()}, "levels": []}
    for i, h in enumerate(heights):
        here = level == i
        res["levels"].append({"height": round(float(h), 2), "places": int((on == i).sum()), **table(times, can, here), "heights": {k: table(times, can, w & here) for k, w in parts.items()}})

    def of_levels(which):
        return np.bincount(level[which], minlength=len(heights))

    def enough(order, have, share, goal):
        """How many of the cameras show ``share`` of all spots, and on every level so many as ``goal`` says. None: never."""
        for m, new in enumerate([[]] + [x for _, x in order]):
            have = have + of_levels(np.asarray(new, int))
            if have.sum() >= share * len(S) and (have >= goal).all():
                return m
        return None

    res["need"] = []
    for share in WANTED:
        m = enough(order, of_levels(known), share, 0)
        res["need"].append(dict(share=share, reached=m == 0, **({} if m is None else bill(m, part)), **({"ceiling": res["all"]["ceiling"]} if m is None else {})))
    worst = min(res["levels"], key=of_ceiling)
    where = min((k for k, v in worst["heights"].items() if v["spots"] >= 0.02 * worst["spots"]), key=lambda k: of_ceiling(worst["heights"][k]))
    res["gate"] = dict(wanted=gate, ready=bool(of_ceiling(worst) >= gate and of_ceiling(res["all"]) >= gate), of_ceiling=of_ceiling(res["all"]), worst_level=worst["height"],
                       worst_level_of_ceiling=of_ceiling(worst), worst_height=where, worst_height_of_ceiling=of_ceiling(worst["heights"][where]),
                       missing=bill(enough(order, of_levels(known), 0, gate * of_levels(can)), part))
    res["from_nothing"] = bill(enough(fresh, 0, 0, gate * of_levels(could)), part)
    return res


def signed(h):
    """The name of a level; the floor of the walk is +0.0, never -0.0."""
    return f"{round(float(h), 1) + 0.0:+.1f}"


def tell(res, levels):
    """The numbers as a table and as sentences."""
    if levels:
        print("levels, over the floor of the walk in heights of the eyes: " + ", ".join(f"{signed(t['height'])} ({t['places']} places)" for t in res["levels"]))
    print(f"{'pictures that show it, near and from a like side':<50}" + "".join(f"{x:>6}" for x in ("0", "1", "2", "3+")) + "   can be shown")
    rows = [("everything", res["all"])] + [(f"seen from level {signed(t['height'])}", t) for t in res["levels"] if levels]
    rows += [(k if k.startswith("over") else f"{k} of the height", t) for k, t in res["heights"].items()]
    for name, t in rows:
        print(f"  {name:<48}" + "".join(f"{x:>6.0%}" for x in t["shown_by"].values()) + f"{t['ceiling']:>10.0%}")
    for x in res["need"]:
        print(f"{x['share']:.0%} shown at least once: " + (f"not from these places, the ceiling is {x['ceiling']:.0%}" if "ceiling" in x else "reached" if x["reached"] else f"{in_words(x)} more; count on {in_words(x['count_on'])}"))
    b = res["from_nothing"]
    print(f"from nothing, for {res['gate']['wanted']:.0%} of the ceiling on every level: {in_words(b)}; count on {in_words(b['count_on'])}, that is {b['count_on']['views'] / res['places']:.1f} views for each place")


def verdict(res, levels):
    g, a = res["gate"], res["all"]
    text = f"{a['shown']:.0%} shown of {a['ceiling']:.0%} that cameras can show, that is {g['of_ceiling']:.0%}"
    if not levels:
        text += " (only the floor of the walk was asked, --levels asks all)"
    if g["ready"]:
        return f"READY: {text}; {g['wanted']:.0%} are wanted, the worst level {signed(g['worst_level'])} has {g['worst_level_of_ceiling']:.0%}"
    return (f"NOT READY: {text}; {g['wanted']:.0%} are wanted on every level. Worst: level {signed(g['worst_level'])} with {g['worst_level_of_ceiling']:.0%}, "
            f"there {g['worst_height']}{'' if g['worst_height'].startswith('over') else ' of the height'} with {g['worst_height_of_ceiling']:.0%}. Missing: {in_words(g['missing']['count_on'])}")


def run(scene, out, requests=0, within=None, step=None, eye=None, turn=(-np.inf, np.inf), levels=False, gate=None, old_rule=False):
    F, D = frames(scene)
    s = measure(F, D)
    A, r, X, out = s["A"], s["reach"], points(F, D), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if len(X) > MANY:
        X = X[np.random.default_rng(0).choice(len(X), MANY, replace=False)]
    X = (confirmed(X, F, D) @ A).astype(np.float32)
    under = [p[2] - f for p in s["path"] if (f := floor_at(X, p, 0.1 * r)) is not None]
    e = eye or min(float(np.median(under)) if under and np.median(under) > 0.02 * r else EYE * r, EYE * r)
    step, rng, rule = step or 1.5 * e, np.random.default_rng(0), OLD_RULE if old_rule else RULE
    turned = [(np.block([[A.T @ g["M"][:3, :3], (A.T @ g["M"][:3, 3])[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]]), g["k"]) for g in F]
    G = cells(s, step, within or r, turn)
    P, cell = places(X, s, e, step, G)
    zero = float(np.median(P[:, 2])) if len(P) else float(np.median(s["path"][:, 2]))      # the eyes on the floor of the walk
    if levels:
        P = other_floors(X, s, e, step, G, P, cell, turned, D)
    if not len(P):
        io.die("there is no known floor to stand on beside the walk; is --within too small?")
    heights, on = levels_of((P[:, 2] - zero) / e) if levels else (np.zeros(1), np.zeros(len(P), int))
    V = []
    for p in P:
        first = rng.uniform(0, 360 / SIDES)
        for i in range(SIDES):
            a, t = np.radians(first + 360 / SIDES * i), np.radians(rng.uniform(*TILT))
            V.append(look(p, p + np.array([np.cos(a) * np.cos(t), np.sin(a) * np.cos(t), np.sin(t)])))
    f = W / 2 / np.tan(np.radians(FOV) / 2)
    k = [f, f, W / 2, H / 2]
    B = blocks(X)
    with ThreadPoolExecutor(4) as pool:
        Z = list(pool.map(lambda M: small_look(B, M, f), V))
    S, L, R, O = [], [], [], []
    for i, (M, z) in enumerate(zip(V, Z)):
        v, u = np.nonzero((z > CLEAR * e) & (z < 3 * r))
        j = rng.permutation(len(v))[:SPOTS]
        x = io.lift(u[j] + 0.5, v[j] + 0.5, z[v[j], u[j]], k, M)
        q = M[:3, 3] - x
        d = np.linalg.norm(q, axis=1)
        S.append(x), L.append(q / d[:, None]), R.append(d), O.append(np.full(len(x), i))
    S, L, R, O = np.concatenate(S), np.concatenate(L), np.concatenate(R), np.concatenate(O)
    if not len(S):
        io.die("nothing is known round these places")
    B = blocks(S, R)
    S, L, R, O = B["X"], L[B["order"]], R[B["order"]], O[B["order"]]
    times = how_many(turned, D, B, L, R, rule)
    with ThreadPoolExecutor(4) as pool:
        gives = list(pool.map(lambda x: sees(x[0], k, x[1], B, L, R, rule), zip(V, Z)))
    known = times > 0
    order, fresh, now = list(choose(gives, ~known)), list(choose(gives, np.ones(len(S), bool))), known.mean()
    res = dict(rule=dict(times_as_far=rule[0], cosine=rule[1]), eye=e, step=step, reach=r, pictures=len(F), places=len(P), looks=len(V),
               **judge(S, P[O // SIDES, 2], times, gives, on[O // SIDES], on, heights, order, fresh, gate or GATE, part := kept(scene)))
    print(f"{len(P)} places, {len(V)} looks: {now:.0%} of what a walker sees is known from near; new cameras could bring {res['all']['ceiling']:.0%}")
    grown = list(grow(gives, known, O, len(V)))
    res.update(kept=part, needs_a_jump=round(sum(len(x) for _, x in order) / len(S) - sum(len(x) for _, x in grown) / len(S), 3))
    chosen, then = [i for i, _ in grown[:MOST * (requests or 10)]], now
    for n, (_, new) in enumerate(grown[:len(chosen)], 1):
        then += len(new) / len(S)
        if n % MOST == 0 or n == len(chosen):
            print(f"  request {-(-n // MOST)}: {then:.0%} known (+{then - now:.0%})")
            now = then
    print(f"count on {part:.0%} of this" + ("" if part == KEPT else ", the share of your views that came home whole")
          + (f"; {res['needs_a_jump']:.0%} of all spots still need a jump, plan again from what comes home" if res["needs_a_jump"] >= 0.01 else ""))
    tell(res, levels)
    io.write_json(out / "cover.json", res)
    share = 1 - np.bincount(O, known, len(V)) / np.maximum(np.bincount(O, minlength=len(V)), 1)
    parts = bands(V, chosen, requests) if requests and chosen else []
    walk = int(abs(heights).argmin())
    for old in out.glob("map[+-]*.jpg"):
        old.unlink()
    for n in range(len(heights)):
        path = out / ("map.jpg" if n == walk else f"map{signed(heights[n])}.jpg")
        lo, scale = chart(path, X, s, e, float(np.median(P[on == n, 2])) - e)
        im = Image.open(path)
        dr = ImageDraw.Draw(im)
        for i, M in list(enumerate(V)) + [(None, V[i]) for way in parts for i in way if on[i // SIDES] == n]:
            if i is not None and on[i // SIDES] != n:
                continue
            x, y = (M[0, 3] - lo[0]) * scale, (lo[1] - M[1, 3]) * scale
            c = (70, 130, 255) if i is None else (int(255 * share[i]), int(200 * (1 - share[i])), 40)
            dr.line([x, y, x - M[0, 2] * step * scale * (0.45 if i is None else 0.3), y + M[1, 2] * step * scale * (0.45 if i is None else 0.3)], fill=c, width=4 if i is None else 2)
        im.save(path, quality=90)
    print(f"look at {out / 'map.jpg'}: red looks are not known, blue ones are the new cameras" + ("; every other level has its own map" if len(heights) > 1 else ""))
    plan = None
    if parts:
        world = np.eye(4)
        world[:3, :3] = A
        plan = dict(fov=FOV, width=1280, height=720, A=A.tolist(), reach=r,
                    groups=[dict(views=[dict(what="even", pos=V[i][:3, 3].round(6).tolist(), c2w_world=(world @ V[i]).round(7).tolist()) for i in way]) for way in parts])
        (out / "growth.json").write_text(json.dumps(plan), encoding="utf-8")
        for old in out.glob("request-*.json"):
            old.unlink()
        for n, g in enumerate(plan["groups"], 1):
            io.write_json(out / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], FOV, 1280, 720) for v in g["views"]])
        print(f"{len(parts)} requests of {', '.join(str(len(w)) for w in parts)} views. Bands side by side wait for each other: send every second one, let the views vote, then plan again")
        print(f"next: python scripts/scene/growth/pick_context.py SCENE --model scene.ply --plan {out / 'growth.json'} --group 1")
    if gate:
        print(verdict(res, levels))
    return plan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--out", required=True)
    ap.add_argument("--requests", type=int, default=0)
    ap.add_argument("--within", type=float)
    ap.add_argument("--step", type=float)
    ap.add_argument("--eye", type=float)
    ap.add_argument("--across", type=float, nargs=2, default=(-np.inf, np.inf), metavar=("A", "B"))
    ap.add_argument("--levels", action="store_true")
    ap.add_argument("--old-rule", action="store_true", help="count as before 29 December 2026: 1.6 times as far, 60 degrees")
    ap.add_argument("--gate", type=float, nargs="?", const=GATE, metavar="SHARE")
    a = ap.parse_args(argv)
    if a.gate is not None and not 0 < a.gate <= 1:
        ap.error("--gate is a share, more than 0 and at most 1")
    run(a.scene, a.out, a.requests, a.within, a.step, a.eye, a.across, a.levels, a.gate, a.old_rule)
    return 0 if a.gate is None or io.read_json(Path(a.out) / "cover.json")["gate"]["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
