#!/usr/bin/env python3
"""Cut the splats that hang in the air, by the votes of the depth maps of the scene's own pictures.

  python scripts/scene/cut_by_depth.py good.ply --scene SCENE --out cut.ply [--margin auto|0.05] [--witnesses 3] [--times 4] [--dry]

good.ply   a finished scene that is good already, with a veil or streaks in the air.
SCENE      the folder with transforms.json, the pictures and a depth for each of them (depth_file_path; 16-bit PNG or .npy, 0 = not known), the same
           that cut_floaters.py reads. Works for a room, a thing on a table, a street, a valley: every length is a share of the distance.

1. The scale. The scene is drawn small from about 20 of the cameras by a plain numpy program, each splat with its true size, shape and opacity. Where
   the light of a pixel ends is the depth of the scene there. It is divided by the depth of the picture; the middle must lie between 0.95 and 1.05.
   Otherwise the vote would cut true surfaces: the program stops and writes nothing (--force goes on).
2. The margin, from your own pictures (--margin auto): how often does one picture look through a surface that another picture shows? The smallest
   margin of a short list at which this happens in at most 2.5 % of the pairs is taken. --margin 0.05 = 5 % of the distance, not measured.
3. The votes. Every picture is asked about every splat whose centre it has in view:
     through   its surface lies more than the margin behind the splat, also in the two pixels around, so that the rim of a thin thing is not called air
     here      its surface lies within the margin of the splat
     no voice  its surface lies before the splat; or the pixel has no depth, or is black in the mask (mask_path)
   A splat goes when at least --witnesses pictures look through it, and they are more than --times as many as those that have a surface there.
   A picture that is in the folder several times has one voice.
4. The splats that stay are written with everything they had. --dry counts and writes nothing.

The cut alone costs sharpness. A short training must follow, about 4,000 steps from the new file.
The other one, cut_floaters.py, is for thick scraps, the sky, and a thin thing with a ring of pictures round it. This one is finer: it takes what
hangs close before a surface, and little else, about one splat of a hundred.

No graphics card is used. Needs numpy and Pillow. Exit code 0: done; 1: refused; 2: wrong input.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cut_floaters as cf  # noqa: E402
import scene_io as io  # noqa: E402

FITS = (0.95, 1.05)                                            # depth of the scene / depth of the pictures
MARGINS = (0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20)
WRONG = 0.025                                                  # the share of the pairs that may look through a true surface
FAR = 5.0                                                      # surfaces farther than so many times the middle depth do not count for the margin: sky
JUMP = 3                                                       # near and far depth of a pixel differ by more than so many margins: two surfaces, not a slanted one
BLOCK = 16_384                                                 # splats that are asked together
DRAWN = 160                                                    # width of the drawings for the scale


class Look:
    """One picture as a witness: its depth, and the nearest and the farthest depth within two pixels."""

    def __init__(self, scene, f, step, width):
        path = scene / f["depth_file_path"]
        own = np.load(path, mmap_mode="r").squeeze().shape[1] if path.suffix == ".npy" else Image.open(path).size[0]
        (self.w, self.h, self.k, self.M), self.z = cf.frame_depth(scene, f, step, min(width, own))
        near, far = io.around(self.z)
        self.near, self.far = io.around(near)[0], io.around(far)[1]

    def at(self, X):
        """The places of X with a known depth in this picture: (their numbers, their distance, depth of the pixel, nearest, farthest around it)."""
        u, v, d = io.project(X, self.k.astype(np.float32), self.M)
        j = np.flatnonzero((d > 0) & (u >= 0) & (u < self.w) & (v >= 0) & (v < self.h))
        p = v[j].astype(np.int32) * self.w + u[j].astype(np.int32)
        z = self.z.ravel()[p]
        ok = z > 0
        j, p = j[ok], p[ok]
        return j, d[j], z[ok], self.near.ravel()[p], self.far.ravel()[p]


def through(d, near, m):
    return near > d * (1 + m)


def here(d, z, near, far, m):
    beside = lambda s: (d * (1 + m) >= s) & (d <= s * (1 + m))  # noqa: E731
    slanted = (far <= near * (1 + JUMP * m)) & (d * (1 + m) >= near) & (d <= far * (1 + m))
    return slanted | beside(z) | beside(near) | beside(far)


def hangs(through_, here_, witnesses, times):
    return (through_ >= witnesses) & (through_ > times * here_.astype(np.float64))


def spread(F, most):
    return [F[i] for i in np.unique(np.linspace(0, len(F) - 1, min(most, len(F))).round().astype(int))]


def drawn(S, cam, z, unit):
    """Depth of the scene / depth of the picture, in the middle over the pixels where the scene shows one solid surface; None when there are too few."""
    lo, hi = np.quantile(z[z > 0], (0.05, 0.8))                # the farthest fifth is left out: sky
    T, edge = cf.layers(S, cam, cf.edges(lo * unit / 3, hi * unit * 3))
    middle = np.sqrt(edge[1:] * edge[:-1])
    at = lambda left: middle[(T >= -np.log(left)).argmax(1)]  # noqa: E731  how far one sees until this share of the light is left
    z = z.ravel()
    ok = (T[:, -1] >= -np.log(0.1)) & (at(0.8) > cf.ONE * at(0.3)) & (z >= lo) & (z <= hi)
    return float(np.median(at(0.5)[ok] / z[ok])) if ok.sum() > max(20, 0.005 * len(z)) else None


def scale(S, scene, F, step, workers):
    """The same for each of about 20 pictures. A scene of quite another size is looked for in steps, so that the number says how far off it is."""
    views = [(cam, z) for cam, z in (cf.frame_depth(scene, f, step, DRAWN) for f in spread(F, 20)) if (z > 0).any()]
    unit = 1.0
    with ThreadPoolExecutor(min(workers, 3)) as pool:
        for _ in range(8):
            r = [x for x in pool.map(lambda v: drawn(S, *v, unit), views) if x]
            if not r or 0.4 < np.median(r) / unit < 2.5:
                break
            unit = float(np.median(r))
    return np.array(r)


def agreement(F, look, pool, most=400, points=300):
    """For each margin the share of the pairs in which a picture looks through a surface point of another; and how many pairs there were."""
    some = spread(F, most)

    def surface(i):
        L, rng = look(some[i]), np.random.default_rng(i)
        v, u = np.nonzero((L.z > 0) & (L.far < 1.1 * L.near))   # not at the rim of a thing
        n = rng.choice(len(v), min(points, len(v)), replace=False)
        v, u = v[n], u[n]
        return io.lift(u, v, L.z[v, u], L.k, L.M).astype(np.float32), L.z[v, u]

    got = list(pool.map(surface, range(len(some))))
    X, z = (np.concatenate(p) for p in zip(*got))
    of = np.repeat(np.arange(len(got)), [len(p[1]) for p in got])
    if len(z):
        ok = z < FAR * np.median(z)
        X, of = X[ok], of[ok]

    def ask(i):
        j, d, _, near, _ = look(some[i]).at(X)
        other = of[j] != i
        return [int((through(d, near, m) & other).sum()) for m in MARGINS] + [int(other.sum())]

    n = np.sum(list(pool.map(ask, range(len(some)))), 0)
    return n[:-1] / max(n[-1], 1), int(n[-1])


def blocks(X):
    """An order in which splats that are near each other stand together, cut into blocks: (order, start and end of each, middle and radius of its ball)."""
    order, todo, done = np.arange(len(X)), [(0, len(X))], []
    while todo:
        a, b = todo.pop()
        P = X[order[a:b]]
        lo, hi = P.min(0), P.max(0)
        if b - a <= BLOCK:
            c = (lo + hi) / 2
            done.append((a, b, *c, np.sqrt(((P - c) ** 2).sum(1).max())))
            continue
        half = (b - a) // 2
        order[a:b] = order[a:b][np.argpartition(P[:, (hi - lo).argmax()], half)]
        todo += [(a, a + half), (a + half, b)]
    done = np.array(sorted(done))
    return order, done[:, :2].astype(int), done[:, 2:5], done[:, 5] * 1.0001


def in_view(L, C, r, m):
    """The blocks of which a part may lie in the picture and not wholly behind its farthest surface."""
    q = (C - L.M[:3, 3]) @ L.M[:3, :3]
    d, (fx, fy, cx, cy) = -q[:, 2], L.k
    ok = (d > -r) & (d - r < L.z.max() * (1 + 2 * m))
    for x, f, a, b in ((q[:, 0], fx, cx, L.w - cx), (-q[:, 1], fy, cy, L.h - cy)):
        ok &= (x * f + d * a >= -r * np.hypot(f, a)) & (x * f - d * b <= r * np.hypot(f, b))
    return np.flatnonzero(ok)


def votes(X, F, look, m, pool):
    """How many pictures look through each splat, and how many have their surface there."""
    X = np.array(X, np.float32)
    lost = ~np.isfinite(X).all(1)
    X[lost] = 0
    order, ends, C, r = blocks(X)
    X = X[order]
    no, yes, lock = np.zeros(len(X), np.uint16), np.zeros(len(X), np.uint16), threading.Lock()
    t0 = last = time.time()

    def ask(f):
        L = look(f)
        for a, b in ends[in_view(L, C, r, m)]:
            j, d, z, near, far = L.at(X[a:b])
            t, s = np.zeros((2, b - a), bool)
            t[j], s[j] = through(d, near, m), here(d, z, near, far, m)
            with lock:
                no[a:b] += t
                yes[a:b] += s

    for i, _ in enumerate(pool.map(ask, F), 1):
        if time.time() - last > 30:
            last = time.time()
            print(f"  {i} of {len(F)} pictures asked, about {(last - t0) * (len(F) - i) / i:.0f} s to go", flush=True)
    out = np.zeros((2, len(X)), np.uint16)
    out[0, order], out[1, order] = no, yes
    out[:, lost] = 0
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path, metavar="good.ply")
    ap.add_argument("--scene", type=Path, required=True, help="folder with transforms.json")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--margin", default="auto", help="auto (default: from the pictures), or a share of the distance such as 0.05")
    ap.add_argument("--witnesses", type=int, default=3, help="at least so many pictures must look through a splat (default 3)")
    ap.add_argument("--times", type=float, default=4.0, help="and more than so many times as many as have a surface there (default 4); less cuts more")
    ap.add_argument("--dry", action="store_true", help="count, but write nothing")
    ap.add_argument("--depth-step", type=float, help="scene units per step of a 16-bit depth of the pictures (default: from views.json, else 0.0025)")
    ap.add_argument("--width", type=int, default=1280, help="a wider depth is read at this width (default 1280)")
    ap.add_argument("--force", action="store_true", help="go on although the scale does not fit")
    ap.add_argument("--workers", type=int, default=4, help="pictures asked at the same time (default 4)")
    a = ap.parse_args(argv)
    try:
        margin = None if a.margin == "auto" else float(a.margin)
    except ValueError:
        margin = -1.0
    if margin is not None and not 0 < margin < 1:
        io.die(f"--margin {a.margin}: give auto, or a share of the distance between 0 and 1, such as 0.05")
    if a.witnesses < 1 or a.times < 0:
        io.die("--witnesses must be at least 1 and --times not below 0")
    if not (a.out or a.dry):
        io.die("nothing to do: give --out FILE.ply, or --dry")
    if a.ply.suffix.lower() != ".ply":
        io.die(f"{a.ply}: the scene to cut must be a .ply")
    if a.out and a.out.exists() and a.out.resolve() == a.ply.resolve():
        io.die("--out must not be the scene itself")
    t0 = time.time()
    F = cf.with_depth(a.scene, io.frames_of(a.scene))
    if len(F) < a.witnesses:
        io.die(f"only {len(F)} pictures have depth; a splat goes only when at least {a.witnesses} look through it")
    step = a.depth_step or io.notes_of(a.scene).get("depth_step", io.DEPTH_STEP)
    S = cf.Splats(a.ply)
    if not len(S):
        io.die(f"{a.ply} has no splats")
    print(f"{len(S)} splats, {len(F)} pictures with depth ({time.time() - t0:.0f} s to read)", flush=True)

    r = scale(S, a.scene, F, step, a.workers)
    middle = float(np.median(r)) if len(r) else 0.0
    said = f"the scene lies at {middle:.3g} times the depth of the pictures (middle of {len(r)} pictures, from {r.min():.3g} to {r.max():.3g})" if len(r) else \
        "the scene shows no solid surface where the pictures have depth"
    if FITS[0] <= middle <= FITS[1]:
        print(f"scale: {said}. It fits ({time.time() - t0:.0f} s)", flush=True)
    elif not a.force:
        print(f"REFUSED, nothing written: {said}; it must be {FITS[0]} to {FITS[1]}, or the vote would cut true surfaces. "
              "Do scene and pictures lie in the same coordinates? Is the depth step right (--depth-step)? --force goes on anyway")
        return 1
    else:
        print(f"NOTE {said}; it should be {FITS[0]} to {FITS[1]}. Going on because of --force", flush=True)
    X = S.pos
    del S

    look = lambda f: Look(a.scene, f, step, a.width)  # noqa: E731
    with ThreadPoolExecutor(a.workers) as pool:
        if margin is None:
            share, pairs = agreement(F, look, pool)
            if not pairs:
                io.die("no two pictures show the same place, so the margin cannot be measured; give it with --margin")
            print(f"a picture looks through a surface that another one shows ({pairs} pairs, {time.time() - t0:.0f} s):")
            print("  margin " + "".join(f"{m:7.0%}" for m in MARGINS) + "\n  pairs  " + "".join(f"{s:7.1%}" for s in share), flush=True)
            good = np.flatnonzero(share <= WRONG)
            if not len(good):
                print(f"REFUSED, nothing written: the pictures do not agree about the surfaces, at no margin it is under {WRONG:.1%}. "
                      "Let vote.py mask what does not fit the others first, or give --margin yourself")
                return 1
            margin = MARGINS[good[0]]
        print(f"margin {margin:.0%} of the distance, {a.witnesses} witnesses, {a.times:g} times", flush=True)
        no, yes = votes(X, F, look, margin, pool)
    gone, silent = hangs(no, yes, a.witnesses, a.times), (no == 0) & (yes == 0)
    print(f"splats before {len(gone)}, cut {gone.sum()} ({gone.mean():.2%}), kept {(~gone).sum()}; no picture had a voice about {silent.sum()} ({silent.mean():.1%}), "
          f"they stay ({time.time() - t0:.0f} s)", flush=True)
    if a.dry:
        print("--dry: nothing written")
        return 0
    cf.write_cut(a.ply, a.out, ~gone)
    print(f"{a.out} written. Now train a short time from this file, about 4,000 steps: the cut alone costs sharpness")
    return 0


if __name__ == "__main__":
    sys.exit(main())
