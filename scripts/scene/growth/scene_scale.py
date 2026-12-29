#!/usr/bin/env python3
"""What the planners need to know about a scene, measured from its pictures: which way is up, how large it is, how far a visitor may go.

  python scripts/scene/growth/scene_scale.py SCENE [--reach R]

SCENE is the folder that atlas_to_scene.py made and vote.py judged. The other scripts of this folder call this one themselves; run it alone to see
whether "up" and "reach" make sense. No number of one scene may live in a script: a room of 3 metres, a square of 100 and a world without metres go
through the same code. The one length is ``reach``: the distance of the nearest quarter of what the first photos show (a visitor who goes that far
stands at the things). Every other length is a share of it, everything else is an angle. tests/test_growth_kinds.py holds this: a scene turned,
moved and made 25 times larger gives the same plan. Needs numpy and Pillow, no graphics card.
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[3])]
import scene_io as io  # noqa: E402
from gigasplat.geometry.normals import matrix_to_quat_wxyz  # noqa: E402

SHARES = dict(step=1 / 8,                                      # of reach: grid of places (15 degrees round a thing half a reach away)
              far=1.2,                                         # surfaces nearer than this count
              clear=0.09,                                      # free room round a camera
              tol=0.015,                                       # slack of a depth
              close=0.2)                                       # nearer than this nothing gets more weight
WIDE = 160                                                     # the depth of every picture is read this many pixels wide


def small_depths(scene, F, step):
    """The depth of frames at the small size, 0 where nothing is known, and ``k`` of each, its intrinsics at that size."""
    def depth(f):
        w, h, k = io.small(f, WIDE)
        n = f.get("depth_file_path")
        if not n:
            return np.zeros((h, w), np.float32), k
        full = Path(scene) / "depths_full" / n                 # near_depth.py keeps here what it took away
        return io.pick(io.read_depth(full if full.is_file() else Path(scene) / n, step), w, h), k

    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(depth, F))
    D = np.zeros((len(F), *np.max([z.shape for z, _ in got], 0)), np.float32)
    for i, (z, _) in enumerate(got):
        D[i, :z.shape[0], :z.shape[1]] = z
    return D, [k for _, k in got]


def frames(scene, also=()):
    """The known pictures of a scene folder, each once, and their depth at the small size (0: not known).

    Known are the person's own frames (``walk``) and all views, kept out of the training or not, that votes.json does not call "not trusted".
    ``also``: numbers of requests (views.json) whose pictures count although they were voted down: a new ring round a thing that older pictures drew otherwise.
    Each frame gets ``k``, its intrinsics at the small size, and ``request``, the number of its request (None: not known)."""
    scene = Path(scene)
    notes, held, votes = io.notes_of(scene), scene / "transforms_kept_out.json", scene / "votes.json"
    votes = io.read_json(votes) if votes.is_file() else {}
    walk = {n["file"] for n in [*notes["frames"], *votes.get("views", [])] if n.get("walk")}
    train = io.frames_of(scene)
    F = [train[g[0]] for g in io.groups(train, scene)] + (io.frames_of(scene, held.name) if held.is_file() and io.read_json(held)["frames"] else [])
    of = {n["file"]: n.get("request") for n in notes["frames"]}
    F = [f for f in F if f["file_path"] in walk or f["file_path"] not in votes.get("not_trusted", []) or of.get(f["file_path"]) in also]
    D, k = small_depths(scene, F, notes.get("depth_step", io.DEPTH_STEP))
    return [{**f, "k": k, "walk": f["file_path"] in walk, "request": of.get(f["file_path"])} for f, k in zip(F, k)], D


def points(F, D, every=3):
    """World points of every third small pixel."""
    out = []
    for f, z in zip(F, D):
        v, u = (x * every for x in np.nonzero(z[::every, ::every]))
        out.append(io.lift(u, v, z[v, u], f["k"], f["M"]))
    return np.concatenate(out)


def upright(M, X, P, near):
    """Up of the world and how it was found. Photos are rarely rolled, so their right-hand sides are level; when all of them look the same way that
    leaves the tilt open, and the floor closes it: the plane with the most points under the cameras."""
    rough = M[:, :3, 1].mean(0)
    rough /= np.linalg.norm(rough)
    _, s, Vt = np.linalg.svd(M[:, :3, 0])
    if len(s) > 1 and s[1] > 0.3 * s[0]:                       # a single photo has one side only
        return Vt[2] * np.sign(Vt[2] @ rough), "the level sides of the photos"
    side = Vt[0]                                               # the common right-hand side: up is square to it, one angle is open
    rough = rough - (rough @ side) * side
    rough /= np.linalg.norm(rough)
    if len(X) < 200_000:
        X = X[np.min([np.linalg.norm(X - p, axis=1) for p in P], 0) < 1.5 * near]
    else:
        X = X[np.random.default_rng(0).choice(len(X), 200_000, replace=False)]
    ahead = np.cross(side, rough)
    most, tilt = 0, 0.0
    for a in np.radians(np.arange(-25, 25.01, 0.5)):
        n = np.cos(a) * rough + np.sin(a) * ahead
        h = X @ n - (P @ n).min()
        c = np.histogram(h[h < 0], bins=np.arange(-1.5 * near, 0.02 * near, 0.02 * near))[0].max()
        most, tilt = max((most, tilt), (int(c), float(a)))
    if most > 0.05 * len(X):
        return np.cos(tilt) * rough + np.sin(tilt) * ahead, "the floor under the photos"
    return rough, "the upright of the photos alone: check it by eye"


def measure(F, D, reach=None):
    """The scale of the scene. ``A`` turns the level frame (right, on, up) into the world; ``path`` is the walk in the level frame."""
    own = [i for i, f in enumerate(F) if f["walk"]] or list(range(len(F)))
    z = D[own]
    if not (z > 0).any():
        io.die("no depth is known in the person's own frames, so the size of the scene cannot be measured")
    near, middle = np.percentile(z[z > 0], [25, 50])
    M = np.array([F[i]["M"] for i in own])
    P = M[:, :3, 3]
    up, how = upright(np.array([f["M"] for f in F]), points([F[i] for i in own], z), P, near)
    on = P[-1] - P[0] if len(P) > 1 else -M[0, :3, 2]          # the map lies with the walk upwards
    on = on - (on @ up) * up
    if np.linalg.norm(on) < 1e-6 * near:
        on = np.cross(up, [1.0, 0, 0] if abs(up[0]) < 0.8 else [0, 1.0, 0])
    on /= np.linalg.norm(on)
    A = np.stack([np.cross(on, up), on, up], 1)
    r = float(reach or near)
    return dict(A=A, path=P @ A, up_from=how, reach=r, reach_from="given" if reach else "the nearest quarter of what the first photos show",
                median_depth=float(middle), pictures=len(F), walk=len(own), **{k: r * v for k, v in SHARES.items()})


def turn(yaw, pitch):
    """Camera (right, up, back) -> level frame (right, on, up), degrees; yaw 0 looks along the walk, to the left is positive."""
    y, p = np.radians(yaw), np.radians(pitch)
    f = np.array([-np.sin(y) * np.cos(p), np.cos(y) * np.cos(p), np.sin(p)])
    r = np.array([np.cos(y), np.sin(y), 0])
    return np.stack([r, np.cross(r, f), -f], 1)


def request_camera(M, fov, width, height):
    """A camera the way ``targetCameras`` of a request wants it. M: camera (right, up, back) -> world, fov: degrees from side to side."""
    M = np.asarray(M, float)
    f = width / 2 / np.tan(np.radians(fov) / 2)
    return {"extrinsics": {"position": M[:3, 3].tolist(), "quaternion": matrix_to_quat_wxyz(M[None, :3, :3])[0][[1, 2, 3, 0]].tolist(), "coordinateSystem": "rub"},
            "intrinsics": {"fx": f, "fy": f, "cx": width / 2, "cy": height / 2, "width": width, "height": height}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--reach", type=float, help="how far a visitor may leave the walk, in scene units (default: measured)")
    a = ap.parse_args(argv)
    s = measure(*frames(a.scene), a.reach)
    print(f"{s['pictures']} known pictures, {s['walk']} of them the walk")
    print(f"up is {s['A'][:, 2].round(3).tolist()}, from {s['up_from']}")
    print(f"reach {s['reach']:.4g} scene units ({s['reach_from']}); middle depth {s['median_depth']:.4g}; " + ", ".join(f"{k} {s[k]:.3g}" for k in SHARES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
