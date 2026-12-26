#!/usr/bin/env python3
"""New pictures of a place the trained scene does not know: let the training begin where they already stand in the scene. Any scene, inside or outside.

  python scripts/scene/start_points.py SCENE --requests 31 32 --out start.ply                       only the new pictures
  python scripts/scene/start_points.py SCENE --requests 31 32 --base TRAINED.ply --out start.ply    and the trained scene around them

A few pictures of a new room among a thousand old ones get few steps each: the trainer fills the space before their cameras with fog and never finds the walls. Here every pixel of the new
pictures becomes a small flat splat at its own depth, one for each cell of space, from the picture that shows the cell largest. Splats of the old scene that hang in space which a
new picture looks through, and fog right before the new cameras, are taken away; where the old scene has a surface already, it keeps its own. The trainer starts from the file:

  spirula train 3dgs --init-ply start.ply --means-lr 0.00006 --means-lr-final 0.000002 --noise-lr 0.5 --noise-lr-final 0.02 ...

--requests N ..   numbers of the new requests (views.json). Without it, all pictures of the scene are new.
--most N          at most so many new splats (default 4,000,000); the cells grow until it fits
--cell SIZE       edge of the smallest cell in scene units (default: what three pixels cover at the median depth of the new pictures)
--times N         write SCENE/transforms_times.json too, where the new pictures come N times: they need as many steps each as the old ones had

The .ply is no finished scene: it has gaps and a torn surface, and only the training closes them. Needs numpy and Pillow, no graphics card.
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
import scene_io as io  # noqa: E402
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402
from gigasplat.geometry.splats import Splats  # noqa: E402

EVERY = 3                                                     # every third pixel of a line and of a column becomes a splat
COARSE = 2                                                    # what covers more than so many cells is left to the pictures that stand nearer
STEEP = 0.12                                                  # a surface seen flatter than this (cosine) has no depth to trust
EDGE = 0.12                                                   # neighbours farther apart than this share of the depth: the edge of a thing
IN_FRONT, ON = 0.93, 0.04                                     # a splat before 93 % of the depth hangs in free space; within 4 % it lies on the surface
ROOM = 0.25                                                   # fog is looked for so near before a camera, as a share of the depth it sees in the middle
C0 = 0.28209479177387814


def new_frames(scene, requests):
    """The pictures of the new requests, each once. A picture voted down counts too: the old pictures of a new place are what it is there to correct."""
    F, of = io.frames_of(scene), {n["file"]: n.get("request") for n in io.notes_of(scene)["frames"]}
    F = [F[g[0]] for g in io.groups(F, scene)]
    F = [f for f in F if not requests or of.get(f["file_path"]) in requests]
    if not F:
        io.die("no picture of these requests is in the scene" if requests else "the scene has no pictures")
    if any(not f.get("depth_file_path") for f in F):
        io.die("a new picture has no depth; without it nobody knows where its pixels stand")
    return F


def depth_of(scene, f, step):
    return io.read_depth(Path(scene) / f["depth_file_path"], step)


def intrinsics(f):
    return [f["fl_x"], f["fl_y"], f["cx"], f["cy"]]


def pixels(scene, f, step):
    """Places, colours, outward sides, the width one splat has to cover, and how coarse the place is seen."""
    z = depth_of(scene, f, step)
    h, w = z.shape
    v, u = np.mgrid[EVERY // 2:h:EVERY, EVERY // 2:w:EVERY]
    v, u = v.ravel(), u.ravel()
    e = 2
    keep = (v >= e) & (u >= e) & (v < h - e) & (u < w - e)
    v, u = v[keep], u[keep]
    d = z[v, u]
    a, b, c, g = z[v, u - e], z[v, u + e], z[v - e, u], z[v + e, u]
    ok = (d > 0) & (np.minimum.reduce([a, b, c, g]) > 0) & (np.maximum(abs(b - a), abs(g - c)) < EDGE * d)
    v, u, d, a, b, c, g = (x[ok] for x in (v, u, d, a, b, c, g))
    k, M = intrinsics(f), f["M"]
    X = io.lift(u, v, d, k, M)
    n = np.cross(io.lift(u + e, v, b, k, M) - io.lift(u - e, v, a, k, M), io.lift(u, v + e, g, k, M) - io.lift(u, v - e, c, k, M))
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    look = M[:3, 3] - X
    look /= np.linalg.norm(look, axis=1, keepdims=True)
    s = (look * n).sum(1)
    n, s = n * np.sign(s)[:, None], abs(s)
    ok = s > STEEP
    rgb = np.array(Image.open(Path(scene) / f["file_path"]).convert("RGB"))[v, u] / 255.0
    wide = d / f["fl_x"] * EVERY
    return [x[ok].astype(np.float32) for x in (X, rgb, n, wide, wide / s.clip(0.2))], float(np.median(d)) if len(d) else 0.0


def finest(X, coarse, cell):
    """For every cell of space the number of the point that is seen finest."""
    k = np.floor((X - X.min(0)) / cell).astype(np.int64)
    n = k.max(0) + 1
    k = (k[:, 0] * n[1] + k[:, 1]) * n[2] + k[:, 2]
    o = np.argsort(coarse, kind="stable")
    return o[np.unique(k[o], return_index=True)[1]]


def known(X, old, cell):
    """Which places lie in or beside a cell where the old scene has a solid splat."""
    lo, hi = np.minimum(X.min(0), old.min(0) if len(old) else X.min(0)) - 2 * cell, np.maximum(X.max(0), old.max(0) if len(old) else X.max(0)) + 2 * cell
    n = np.floor((hi - lo) / cell).astype(np.int64) + 2
    key = lambda c: (c[..., 0] * n[1] + c[..., 1]) * n[2] + c[..., 2]                            # noqa: E731
    have, k, hit = np.unique(key(np.floor((old - lo) / cell).astype(np.int64))), np.floor((X - lo) / cell).astype(np.int64), np.zeros(len(X), bool)
    for d in np.concatenate([np.zeros((1, 3), int), np.eye(3, dtype=int), -np.eye(3, dtype=int)]):
        c = key(k + d)
        j = np.minimum(np.searchsorted(have, c), max(len(have) - 1, 0))
        hit |= have[j] == c if len(have) else False
    return hit


def lie_flat(n):
    """Quaternions (w, x, y, z) that turn the short third axis of a splat to the side n."""
    q = np.stack([1 + n[:, 2], -n[:, 1], n[:, 0], np.zeros(len(n))], 1)
    q[np.linalg.norm(q, axis=1) < 1e-4] = (0, 1, 0, 0)
    return (q / np.linalg.norm(q, axis=1, keepdims=True)).astype(np.float32)


def in_the_way(base, scene, F, step, middle):
    """Which splats of the old scene hang where a new picture looks through, or are fog right before a new camera."""
    X, size, solid = np.ascontiguousarray(base.pos), np.exp(base.log_scale).max(1), 1 / (1 + np.exp(-base.logit_opacity))
    front, on, near = np.zeros(len(X), np.int32), np.zeros(len(X), np.int32), np.full(len(X), np.inf, np.float32)
    with ThreadPoolExecutor(4) as pool:                        # only the reading runs side by side: four large matrix products at once crash some builds of numpy
        for f, z in zip(F, pool.map(lambda f: depth_of(scene, f, step), F)):
            u, v, d = io.project(X, intrinsics(f), f["M"])
            np.minimum(near, np.linalg.norm(X - f["M"][:3, 3].astype(np.float32), axis=1), out=near)
            i = np.nonzero((d > 1e-6) & (u >= 0) & (v >= 0) & (u < z.shape[1]) & (v < z.shape[0]))[0]
            t, d = z[v[i].astype(int), u[i].astype(int)], d[i]
            front[i] += (t > 0) & (d < IN_FRONT * t)
            on[i] += (t > 0) & (abs(d - t) < ON * t)
    fog = (near < ROOM * middle + 3 * size) & ((size > 0.03 * middle) | (solid < 0.3))
    return ((front > 0) & (front > on)) | fog


def start(scene, out, requests=(), base=None, cell=None, times=1, most=4_000_000):
    step = io.notes_of(scene).get("depth_step", io.DEPTH_STEP)
    F = new_frames(scene, set(requests))
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda f: pixels(scene, f, step), F))
    X, rgb, n, wide, coarse = (np.concatenate(x) for x in zip(*[g[0] for g in got]))
    if not len(X):
        io.die("the new pictures have no depth that can be trusted")
    middle = float(np.median([m for _, m in got]))
    cell = cell or float(np.median(wide))
    near, old, say = wide < COARSE * cell, None, ""
    if base:
        old = read_ply(base)
        gone = in_the_way(old, scene, F, step, middle)
        kept = np.nonzero(~gone)[0]
        near &= ~known(X, old.pos[kept[old.logit_opacity[kept] > 0]], cell)
        say = f"; {int(gone.sum()):,} of the {len(old):,} old ones hung in the way and are gone"
    near = np.nonzero(near)[0]
    if not len(near):
        io.die("the old scene has a surface at every place of the new pictures: train on without a new start")
    i = near[finest(X[near], coarse[near], cell)]
    while len(i) > most:                                       # a surface: twice the edge, a quarter of the cells
        cell *= max(1.05, (len(i) / most) ** 0.5)
        i = near[finest(X[near], coarse[near], cell)]
    r = np.log(0.55 * np.maximum(wide[i], cell))
    new = Splats(pos=X[i], log_scale=np.stack([r, r, r + np.log(0.15)], 1).astype(np.float32), quat=lie_flat(n[i]), logit_opacity=np.full(len(i), 1.4, np.float32),
                 f_dc=((rgb[i] - 0.5) / C0).astype(np.float32), f_rest=np.zeros((len(i), 0), np.float32))
    say = f"{len(F)} new pictures: {len(new):,} splats, one for every cell of {cell:.3g}" + say
    if base:
        rest = np.zeros((len(new), old.f_rest.shape[1]), np.float32)
        new = Splats(**{q: np.concatenate([getattr(old, q)[kept], rest if q == "f_rest" else getattr(new, q)])
                        for q in ("pos", "log_scale", "quat", "logit_opacity", "f_dc", "f_rest")}, sh_degree=old.sh_degree)
    write_ply(out, new)
    print(f"{say}; {out} has {len(new):,}")
    if times > 1:
        top, names = io.read_json(Path(scene) / "transforms.json"), {f["file_path"] for f in F}
        top["frames"] += [f for f in top["frames"] if f["file_path"] in names] * (times - 1)
        io.write_json(Path(scene) / "transforms_times.json", top)
        print(f"{Path(scene) / 'transforms_times.json'}: the new pictures come {times} times, {len(top['frames'])} entries; the trainer reads transforms.json, so put it there in a copy of the folder")
    return new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--out", required=True)
    ap.add_argument("--requests", type=int, nargs="+", default=[])
    ap.add_argument("--base")
    ap.add_argument("--cell", type=float)
    ap.add_argument("--most", type=int, default=4_000_000)
    ap.add_argument("--times", type=int, default=1)
    a = ap.parse_args(argv)
    start(a.scene, a.out, a.requests, a.base, a.cell, a.times, a.most)
    return 0


if __name__ == "__main__":
    sys.exit(main())
