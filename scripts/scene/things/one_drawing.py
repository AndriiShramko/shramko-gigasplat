#!/usr/bin/env python3
"""Before the training: every thing with a closed ring gets one drawing. Pictures that drew it otherwise say nothing where it stands.

  python scripts/scene/things/one_drawing.py SCENE --things things [--times 6]

Run thing_trust.py with --ring first: trust.json then names the things with a ring and the pictures that show the same drawing. Two requests that drew one
crown from two sides drew two crowns; a trainer averages them to mush, however good each picture is. In a picture of the other drawing this script closes
(black in its mask) what lies on the thing or behind it, and nothing that stands before it. Pictures of the ring show their whole thing, also where
vote.py had outvoted it. The person's own pictures keep every pixel.
--times N  puts every picture of a ring in N times. Rings are few among the pictures of a large scene, and a picture that gets too few looks in the
           training leaves its thing as mush; the script prints how many steps give each of them 100 looks.
Writes masks_one_drawing/ and the new mask_path into transforms.json, points3d.ply without start points of the other drawings (only when
atlas_to_scene.py made the scene), and one_drawing.jpg: look at it, red must cover the whole thing. The masks of vote.py stay in masks/; run vote.py again
to go back to them, run this script again after every vote.py. Needs numpy and Pillow, no graphics card.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "growth"))
from scene_scale import io, small_depths  # noqa: E402

UP, OUT, VOTES = 0.05, 0.62, 3                                 # how far over the floor a thing begins (share of reach); its outline from the middle (share of its width); pictures of a ring that make a cube
SLACK = 2.0                                                    # cubes: a surface so near before the thing is still the thing
MASKS, AGAIN = "masks_one_drawing", re.compile(r"_ring\d+$")   # where the new masks go; the name of a picture that is in once more


def cubes_of(f, z, grid, A):
    """The cubes a picture puts a surface in."""
    v, u = np.nonzero(z > 0)
    q = np.floor((io.lift(u, v, z[v, u], f["k"], f["M"]) @ A - grid["lo"]) / grid["cube"]).astype(int)
    return np.unique(q[((q >= 0) & (q < grid["name"].shape)).all(1)], axis=0)


def volume(t, grid, F, D, ring, s):
    """The cubes of a thing: those known before (leaves of another drawing hang where the ring shows air) and those that three pictures of its ring show
    inside its outline."""
    votes, name = np.zeros(grid["name"].shape, np.uint16), grid["name"]
    for i in ring:
        votes[tuple(cubes_of(F[i], D[i], grid, s["A"]).T)] += 1
    p = np.argwhere((votes >= VOTES) & ((name == 0) | (name == t["n"])))      # what belongs to a neighbour stays the neighbour's
    x = grid["lo"] + (p + 0.5) * grid["cube"]
    p = p[(np.linalg.norm(x[:, :2] - t["at"][:2], axis=1) < OUT * t["wide"]) & (x[:, 2] > grid["floor"][p[:, 0], p[:, 1]] + UP * s["reach"])]
    G = name == t["n"]
    G[tuple(p.T)] = True
    return G


def looked_at(G, F, D, few, grid, s):
    """The cubes of ``G`` that at least VOTES of the pictures ``few`` look at: they put a surface there or see farther. What the ring never looks at, roots
    that hang high over a tree, stays with the pictures that do: closed there too it would be a hole."""
    p = np.argwhere(G)
    X, n = (grid["lo"] + (p + 0.5) * grid["cube"]) @ s["A"].T, np.zeros(len(p), int)
    for i in few:
        u, v, z = io.project(X, F[i]["k"], F[i]["M"])
        h, w = io.small(F[i], D.shape[2])[1::-1]
        j = np.nonzero((z > 0) & (u >= 0) & (u < w) & (v >= 0) & (v < h))[0]
        d = D[i][v[j].astype(int), u[j].astype(int)]
        n[j[(d <= 0) | (d > z[j] - 1.5 * grid["cube"])]] += 1
    out = np.zeros_like(G)
    out[tuple(p[n >= min(VOTES, len(few))].T)] = True
    return out


def swell(G):
    """One cube more all round."""
    out = np.pad(G, 1)
    for axis in range(3):
        out = out | np.roll(out, 1, axis) | np.roll(out, -1, axis)
    return out[1:-1, 1:-1, 1:-1]


def closed(G, f, z, grid, A):
    """Small pixels where a picture shows the thing or what is behind it: every ray walks through the cubes until it meets the thing."""
    out, box = np.zeros(z.shape, bool), np.argwhere(G)
    if not len(box):
        return out
    h, w = np.mgrid[0:z.shape[0], 0:z.shape[1]]
    M = f["M"]
    ray = io.lift(w.ravel(), h.ravel(), np.ones(z.size), f["k"], np.vstack([np.c_[M[:3, :3], np.zeros(3)], [0, 0, 0, 1]])) @ A / grid["cube"]      # cubes for one unit of depth
    at = (M[:3, 3] @ A - grid["lo"]) / grid["cube"]
    with np.errstate(divide="ignore", invalid="ignore"):       # where a ray enters and leaves the box round the thing
        a, b = (box.min(0) - at) / ray, (box.max(0) + 1 - at) / ray
    t0, t1 = np.fmax.reduce(np.fmin(a, b), axis=1).clip(0), np.fmin.reduce(np.fmax(a, b), axis=1)
    j = np.nonzero(t0 < t1)[0]
    if not len(j):
        return out
    near, st = np.full(len(j), np.inf), grid["cube"] / 2
    for i in range(int(np.ceil((t1[j] - t0[j]).max() / st)) + 1):
        go = np.nonzero(np.isinf(near) & (t0[j] + i * st <= t1[j]))[0]
        t = t0[j[go]] + i * st
        q = np.floor(at + ray[j[go]] * t[:, None]).astype(int)
        ok = ((q >= 0) & (q < G.shape)).all(1)
        ok[ok] = G[tuple(q[ok].T)]
        near[go[ok]] = t[ok]
    d = z.ravel()[j]
    out.ravel()[j] = np.isfinite(near) & ((d <= 0) | (d > near - SLACK * grid["cube"]))
    return out


def without_repeats(scene, top, notes):
    """The entries as they were before an earlier run put pictures in several times."""
    again = {f["file_path"] for f in top["frames"] if AGAIN.search(Path(f["file_path"]).stem)}
    top["frames"] = [f for f in top["frames"] if f["file_path"] not in again]
    notes["frames"] = [n for n in notes["frames"] if n["file"] not in again]


def run(scene, things, times=1, workers=4):
    t0, scene, things = time.time(), Path(scene), Path(things)
    trust = {int(n): v for n, v in io.read_json(things / "trust.json").items() if v.get("ring")}
    if not trust:
        io.die(f"{things / 'trust.json'} knows no thing with a ring; run thing_trust.py {scene} --things {things} --ring THING:REQUESTS first")
    J = io.read_json(things / "things.json")
    s = dict(J["scale"], A=np.array(J["scale"]["A"]))
    with np.load(things / "things.npz") as z:
        grid = {k: z[k] for k in ("name", "lo", "cube", "floor")}
    grid["cube"] = float(grid["cube"])
    top, notes = io.read_json(scene / "transforms.json"), io.notes_of(scene)
    without_repeats(scene, top, notes)
    F = [{**{k: top[k] for k in io.INTRINSICS if k in top}, **f, "M": np.asarray(f["transform_matrix"], np.float64)} for f in top["frames"]]
    D, k = small_depths(scene, F, notes.get("depth_step", io.DEPTH_STEP))
    F = [{**f, "k": x} for f, x in zip(F, k)]
    about = {n["file"]: n for n in notes["frames"]}
    walk = [bool(about.get(f["file_path"], {}).get("walk")) for f in F]
    of = [about.get(f["file_path"], {}).get("request") for f in F]
    ring = {n: [i for i, f in enumerate(F) if of[i] in v["ring"] and not walk[i] and f["file_path"] not in v["other"]] for n, v in trust.items()}
    same = {n: {*v["trusted"], *(F[i]["file_path"] for i in ring[n])} for n, v in trust.items()}
    for n in ring:
        if not ring[n]:
            io.die(f"thing {n}: no picture of its ring (requests {trust[n]['ring']}) is in transforms.json; make trust.json again with this scene folder")
    G = {}
    for t in (t for t in J["things"] if t["n"] in ring):
        G[t["n"]] = volume(t, grid, F, D, ring[t["n"]], s)
        print(f"thing {t['n']}: {len(ring[t['n']])} pictures of its ring, {int((grid['name'] == t['n']).sum())} cubes known before, {int(G[t['n']].sum())} with those the ring shows")
        near = looked_at(G[t["n"]], F, D, [i for i, f in enumerate(F) if walk[i] or f["file_path"] in same[t["n"]]], grid, s)
        if near.sum() < G[t["n"]].sum():
            open_ = 1 - near.sum() / G[t["n"]].sum()
            print(f"  {100 * open_:.0f} % of them no picture of this drawing looks at: they stay open to all" + (". That is much: request the higher rings of the plan too, or two drawings meet there" if open_ > 0.15 else ""))
        G[t["n"]] = swell(near)
    (scene / MASKS).mkdir(exist_ok=True)

    def one(i):
        """Small picture of the new mask, the share that was closed, the start points."""
        f, (h, w) = F[i], io.small(F[i], D.shape[2])[1::-1]
        stem, z = Path(f["file_path"]).stem, D[i][:h, :w]
        old = f.get("mask_path") or ""
        if old.startswith(MASKS):                              # an earlier run of this script: begin again from the mask of vote.py
            old = f"masks/{stem}.png"
        full = np.asarray(Image.open(scene / old).convert("L")) > 127 if old and (scene / old).is_file() else np.ones((int(f["h"]), int(f["w"])), bool)
        mask, share = full, 0.0
        if not walk[i]:
            at = {n: closed(G[n], f, z, grid, s["A"]) for n in G}
            own = np.any([at[n] for n in G if i in ring[n]] + [np.zeros_like(z, bool)], 0)
            shut = np.any([at[n] for n in G if f["file_path"] not in same[n]] + [np.zeros_like(z, bool)], 0)
            grow = lambda x: np.asarray(Image.fromarray(x).convert("L").resize(full.shape[::-1], Image.NEAREST)) > 127      # noqa: E731
            mask, share = (full | grow(own)) & ~grow(shut), float(shut.mean())
        Image.fromarray(mask).convert("L").save(scene / MASKS / f"{stem}.png", compress_level=1)
        m = io.pick(mask, w, h)
        v, u = np.nonzero((z > 0) & m)
        rgb = io.picture(scene / f["file_path"], w, h) if (scene / f["file_path"]).is_file() else np.full((h, w, 3), 128, np.uint8)
        tile = np.where(m[..., None], rgb, rgb * 0.3 + np.array([120, 0, 0])).astype(np.uint8) if i in show else None
        return share, io.lift(u, v, z[v, u], f["k"], f["M"]).astype(np.float32), rgb[v, u], tile

    others = [i for i, f in enumerate(F) if not walk[i] and any(f["file_path"] not in same[n] for n in G)]
    show = set(others[::max(1, -(-len(others) // 35))])
    with ThreadPoolExecutor(workers) as pool:
        done = list(pool.map(one, range(len(F))))
    if notes.get("made_by") == "atlas_to_scene.py":
        first = [g[0] for g in io.groups(F, scene)]
        io.write_points(scene / "points3d.ply", *io.thin_out(*(np.concatenate([done[i][x] for i in first]) for x in (1, 2)), notes.get("points", 600_000)))
    else:
        print("NOTE atlas_to_scene.py did not make this scene, so the start points stay as they are, with those of the other drawings")
    for i, f in enumerate(top["frames"]):
        f["mask_path"] = f"{MASKS}/{Path(f['file_path']).stem}.png"
    again = sorted({i for r in ring.values() for i in r})
    for i in again:
        for t in range(2, times + 1):                          # trainers want a name of its own for each entry
            e = dict(top["frames"][i])
            for key in ("file_path", "depth_file_path", "mask_path"):
                if e.get(key):
                    p = Path(e[key])
                    e[key] = f"{p.parent.as_posix()}/{p.stem}_ring{t}{p.suffix}"
                    shutil.copyfile(scene / p, scene / e[key])
            top["frames"].append(e)
            notes["frames"].append({**about.get(F[i]["file_path"], {}), "file": e["file_path"], "repeat_of": F[i]["file_path"]})
    io.write_json(scene / "transforms.json", top)
    if (scene / "views.json").is_file():
        io.write_json(scene / "views.json", notes)
    tiles = [done[i][3] for i in sorted(show)]
    if tiles:
        h, w = np.max([t.shape[:2] for t in tiles], 0)
        im = np.zeros((-(-len(tiles) // 5) * h, 5 * w, 3), np.uint8)
        for i, t in enumerate(tiles):
            im[i // 5 * h:i // 5 * h + t.shape[0], i % 5 * w:i % 5 * w + t.shape[1]] = t
        Image.fromarray(im).save(scene / "one_drawing.jpg", quality=88)
    shut = [done[i][0] for i in others]
    n = len(top["frames"])
    print(f"{len(others)} of {len(F)} pictures drew a thing otherwise or do not see it: on average {100 * np.mean(shut or [0]):.1f} % of a picture closed, at most {100 * max(shut or [0]):.0f} %")
    print(f"{len(again)} pictures of rings, each {times} times among {n} entries: 100 looks for each need {round(100 * n / times)} looks in all "
          f"(steps x pictures per step). With clearly fewer than 80 looks each the finest parts of a thing stay mush")
    print(f"look at {scene / 'one_drawing.jpg'}: red must cover the whole thing; {time.time() - t0:.0f} s")
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--things", type=Path, required=True, help="the folder of find_things.py, with trust.json of thing_trust.py --ring")
    ap.add_argument("--times", type=int, default=1, help="put every picture of a ring in so many times (default 1)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    if a.times < 1:
        io.die("--times must be at least 1")
    run(a.scene, a.things, a.times, a.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
