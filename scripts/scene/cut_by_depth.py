#!/usr/bin/env python3
"""Cut the splats that hang in the air, by the votes of the depth maps of the scene's own pictures.

  python scripts/scene/cut_by_depth.py good.ply --scene SCENE --out cut.ply [--margin auto|0.05] [--witnesses 3] [--times 4] [--dry]

good.ply   a finished scene that is good already, with a veil or streaks in the air.
SCENE      the folder with transforms.json, the pictures and a depth for each of them (depth_file_path; 16-bit PNG or .npy, 0 = not known), the same
           that cut_floaters.py reads. Works for a room, a thing on a table, a street, a valley: every length is a share of the distance.

1. The scale. The scene is drawn small in the middle of about 20 of the pictures by a plain numpy program, each splat with its true size, shape and opacity. Where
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
hangs close before a surface, and little else: about one splat of a hundred in a scene with much haze, one of a thousand in a cleaner one.

No graphics card is used. 13.8 million splats and 2,327 pictures took 7 minutes and 4 GB of memory with --workers 8.
Needs numpy and Pillow. Exit code 0: done; 1: refused; 2: wrong input.
"""
from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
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
MANY = 1e8                                                     # splats x pictures from which on several processes share the work
TILE = 40                                                      # pixels of one tile in which only the farthest depth is kept
DRAWN = 160                                                    # width of the drawings for the scale


class Look:
    """One picture as a witness: its depth, and the nearest and the farthest depth within two pixels."""

    def __init__(self, f, scene, step, width):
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

    def says(self, X, m):
        """The voice about the places of X: (their numbers, it looks through, it has its surface there). Both false: hidden behind the surface."""
        j, d, z, near, far = self.at(X)
        return j, through(d, near, m), here(d, z, near, far, m)


def through(d, near, m):
    return near > d * (1 + m)


def here(d, z, near, far, m):
    beside = lambda s: (d * (1 + m) >= s) & (d <= s * (1 + m))  # noqa: E731
    slanted = (far <= near * (1 + JUMP * m)) & (d * (1 + m) >= near) & (d <= far * (1 + m))
    return slanted | beside(z) | beside(near) | beside(far)


def hangs(through_, here_, witnesses, times):
    return (through_ >= witnesses) & (through_ > times * here_.astype(np.float64))


class Blocks:
    """The splats in an order in which neighbours stand together, cut into blocks with a ball round each: what is out of view is passed over as a whole."""

    def __init__(self, X):
        X = np.array(X, np.float32)
        lost = ~np.isfinite(X).all(1)
        X[lost] = 0
        lo, hi = np.quantile(X[::max(1, len(X) // 100_000)], (0.005, 0.995), axis=0).astype(np.float32)      # a few splats very far out do not spoil the grid
        code = np.zeros(len(X), np.uint32)
        for axis in range(3):                                  # 1024 cells along each axis, the bits of the three numbers in turn: near in space is near in the order
            c = np.clip((X[:, axis] - lo[axis]) / max(float((hi - lo).max()), 1e-30) * 1023, 0, 1023).astype(np.uint32)
            for shift, mask in ((16, 0x030000FF), (8, 0x0300F00F), (4, 0x030C30C3), (2, 0x09249249)):
                c = (c | (c << shift)) & mask
            code |= c << axis
        self.order, self.lost = np.argsort(code), lost
        self.X = X = X[self.order]
        self.ends = np.array([(a, min(a + BLOCK, len(X))) for a in range(0, len(X), BLOCK)])
        lo, hi = (f.reduceat(X, self.ends[:, 0]).astype(np.float64) for f in (np.minimum, np.maximum))
        self.middle, self.radius = (lo + hi) / 2, np.sqrt(((hi - lo) ** 2).sum(1)) / 2 * 1.0001

    def in_view(self, cam, far, reach=0.0):
        """Start and end of the blocks of which a part may lie in the picture and before the distance ``far``."""
        w, h, (fx, fy, cx, cy), M = cam
        q, r = (self.middle - M[:3, 3]) @ M[:3, :3], self.radius + reach
        d = -q[:, 2]
        ok = (d > -r) & (d - r < far)
        for x, f, a, b in ((q[:, 0], fx, cx, w - cx), (-q[:, 1], fy, cy, h - cy)):
            ok &= (x * f + d * a >= -r * np.hypot(f, a)) & (x * f - d * b <= r * np.hypot(f, b))
        return self.ends[ok]

    def not_hidden(self, L, m):
        """The blocks that a picture can say something about: in view, and not wholly behind the farthest surface that it shows in front of them."""
        cam = (L.w, L.h, (fx, fy, cx, cy), M) = (L.w, L.h, L.k, L.M)
        rows, cols = np.arange(0, L.h, TILE), np.arange(0, L.w, TILE)
        far = np.maximum.reduceat(np.maximum.reduceat(L.far, rows, 0), cols, 1) * (1 + 2 * m)
        n = self.in_view(cam, float(far.max()))[:, 0] // BLOCK
        q, r = (self.middle[n] - M[:3, 3]) @ M[:3, :3], self.radius[n]
        d = -q[:, 2]
        out = d - r <= 0                                       # the camera is within reach of the block: it may be anywhere in the picture
        near, back = np.maximum(d - r, 1e-9), d + r
        span = []
        for x, f, c, size in ((q[:, 0], fx, cx, L.w), (-q[:, 1], fy, cy, L.h)):
            lo, hi = x - r, x + r
            a, b = f * np.where(lo < 0, lo / near, lo / back) + c, f * np.where(hi > 0, hi / near, hi / back) + c
            span += [np.clip(a, 0, size - 1).astype(int) // TILE, np.clip(b, 0, size - 1).astype(int) // TILE + 1]
        for i in np.flatnonzero(~out):
            x0, x1, y0, y1 = (int(e[i]) for e in span)
            out[i] = d[i] - r[i] < far[y0:y1, x0:x1].max()
        return self.ends[n[out]]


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


def scale(S, B, scene, F, step, workers):
    """The same for each of about 20 pictures. A scene of quite another size is looked for in steps, so that the number says how far off it is."""
    views = []
    for f in spread(F, 20):
        (w, h, k, M), z = cf.frame_depth(scene, f, step, DRAWN)
        x, y = w // 4, h // 4                                  # only the middle of the picture: a quarter of the work
        z = z[y:h - y, x:w - x]
        if (z > 0).any():
            views.append(((w - 2 * x, h - 2 * y, k - [0, 0, x, y], M), z))
    unit, reach = 1.0, np.maximum.reduceat(3 * S.size, B.ends[:, 0])

    def ask(view):
        near = [np.arange(a, b) for a, b in B.in_view(view[0], np.inf, reach)]
        return drawn(S.take(np.concatenate(near)), *view, unit) if near else None

    with ThreadPoolExecutor(min(workers, 3)) as pool:
        for _ in range(8):
            r = [x for x in pool.map(ask, views) if x]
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


def count(B, F, where, m):
    """How many of the pictures F look through each splat, and how many have their surface there, in the order of the blocks."""
    out = np.zeros((2, len(B.X)), np.uint16)
    for f in F:
        L = Look(f, *where)
        for a, b in B.not_hidden(L, m):
            j, *said = L.says(B.X[a:b], m)
            for n, s in zip(out, said):
                n[a + j[s]] += 1
    return out


def child(places, balls, F, where, m):
    """The same in a process of its own; the splats lie in a file that all of them read."""
    B = Blocks.__new__(Blocks)
    B.X, (B.ends, B.middle, B.radius) = np.load(places, mmap_mode="r"), balls
    return count(B, F, where, m)


def votes(B, F, where, m, workers=1):
    """How many pictures look through each splat, and how many have their surface there, in the order of the file."""
    if workers < 2 or len(F) * len(B.X) < MANY:
        no, yes = count(B, F, where, m)
    else:
        no, yes = np.zeros((2, len(B.X)), np.uint16)
        parts, t0, last, asked = max(workers, len(F) // 50), time.time(), time.time(), 0
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")     # for the processes that start now: each uses one core
        with tempfile.TemporaryDirectory() as folder:
            np.save(Path(folder) / "places.npy", B.X)
            with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
                jobs = {pool.submit(child, Path(folder) / "places.npy", (B.ends, B.middle, B.radius), F[i::parts], where, m): len(F[i::parts]) for i in range(parts)}
                for job in as_completed(jobs):
                    n, y = job.result()
                    no, yes, asked = no + n, yes + y, asked + jobs.pop(job)        # popped, so that its votes leave the memory
                    if time.time() - last > 30:
                        last = time.time()
                        print(f"  {asked} of {len(F)} pictures asked, about {(last - t0) * (len(F) - asked) / asked:.0f} s to go", flush=True)
    out = np.zeros((2, len(B.X)), np.uint16)
    out[0, B.order], out[1, B.order] = no, yes
    out[:, B.lost] = 0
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

    B = Blocks(S.pos)
    S = S.take(B.order)
    S.pos = B.X
    r = scale(S, B, a.scene, F, step, a.workers)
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
    del S

    where = (a.scene, step, a.width)
    if margin is None:
        with ThreadPoolExecutor(a.workers) as pool:
            share, pairs = agreement(F, lambda f: Look(f, *where), pool)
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
    no, yes = votes(B, F, where, margin, a.workers)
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
