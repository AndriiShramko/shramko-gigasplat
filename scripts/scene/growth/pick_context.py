#!/usr/bin/env python3
"""Which known pictures go along with a request: those that show the same surfaces from the nearest angle.

  python scripts/scene/growth/pick_context.py SCENE --model scene.ply --plan growth/growth.json --group N [--room 90]
  python scripts/scene/growth/pick_context.py SCENE --model things/things.npz --plan rings/rings.json --group N [--also 2 3]

For every surface the new views of group N look at, a known picture is worth more the nearer its angle and the nearer it stood. The pictures are taken
one by one, each where it adds most over all new views. The walk always goes along; views that votes.json does not trust never do. To choose by distance
alone is not enough: for an arc round a trunk it leaves the pictures of the arc's own end at home.
SCENE may be newer than the plan: after each request make the folder again with the new views, let the frames vote, and pick for the next group.
Prints the names (file_path in the scene folder; views.json tells the request and the name of each) and writes them to request-N-context.json beside
the plan. Prints for every new view how far the nearest known look at its surfaces is. Some views of a request must be within 15 degrees; the others hold
on to them, for the service draws them together. When none is, the request jumps into the unknown: do not send it.
The second line is for the rings of scripts/scene/things: there the pictures that drew another thing stay at home, and --also names the requests of the
same ring that came before (numbers of views.json); they count even when older pictures of the other drawing have voted them down.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from blind_sides import angle, shown
from scene_scale import frames, io, measure
from splat_depth import depth, load, torch


def looks(views, m, s, fov, W, H):
    """Points, looks, distances and the number of the view, for everything the new views will see near by."""
    f = W / 2 / np.tan(np.radians(fov) / 2)
    v, u = torch.meshgrid(torch.arange(H, device="cuda") + 0.5, torch.arange(W, device="cuda") + 0.5, indexing="ij")
    ray = torch.stack([(u - W / 2) / f, -(v - H / 2) / f, -torch.ones_like(u)], -1)
    n, out = ray.norm(dim=-1), []
    for i, x in enumerate(views):
        M = torch.tensor(x["c2w_world"], dtype=torch.float32, device="cuda")
        z = depth(m, M[None], (f, f, W / 2, H / 2), W, H, 0.02 * s["reach"])[0]
        g, r = z * n < 2 * s["far"], ray @ M[:3, :3].T
        out.append(torch.cat([(M[:3, 3] + r * z[..., None])[g], (r / n[..., None])[g], (z * n)[g][:, None], torch.full((int(g.sum()), 1), float(i), device="cuda")], 1))
    return torch.cat(out)


def worth(Q, F, D, s):
    """(pictures, looks): how good a witness every picture is for every look, and the angle."""
    X, look, dist = Q[:, :3], Q[:, 3:6], Q[:, 6]
    S = torch.zeros((len(F), len(X)), device="cuda", dtype=torch.half)
    G = torch.full((len(F), len(X)), 180.0, device="cuda", dtype=torch.half)
    for i, at, j, e in shown(X, F, D, s["tol"]):
        a = angle(at, X[j], look[j])
        S[i, j] = (1 / (1 + (a / 15) ** 2) * (dist[j] / e).clamp(max=1.0)).half()
        G[i, j] = a.half()
    return S, G


def pick(S, weight, first, room):
    """Numbers of the pictures: ``first``, then always the one that adds most, until the room is full or nothing adds anything."""
    chosen = list(first)
    best = S[chosen].amax(0).float() if chosen else torch.zeros(S.shape[1], device="cuda")
    while len(chosen) < room:
        gain = torch.cat([((x.float() - best).clamp(min=0) * weight).sum(1) for x in S.split(100)])
        gain[chosen] = -1
        c = int(gain.argmax())
        if gain[c] <= 0:
            break
        chosen.append(c)
        best = torch.maximum(best, S[c].float())
    return chosen


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--model", type=Path, required=True, help="the trained splats of this scene, .ply, or things.npz of find_things.py")
    ap.add_argument("--plan", type=Path, required=True, help="growth.json of plan_growth.py or rings.json of plan_rings.py")
    ap.add_argument("--group", type=int, required=True, help="number of the request, as on growth.jpg")
    ap.add_argument("--room", type=int, default=90, help="at most so many pictures, the walk among them (default 90)")
    ap.add_argument("--also", type=int, nargs="*", default=[], metavar="REQUEST", help="requests whose pictures count although votes.json does not trust them")
    a = ap.parse_args(argv)
    p = io.read_json(a.plan)
    if not 1 <= a.group <= len(p["groups"]):
        io.die(f"--group {a.group}: the plan has the groups 1 to {len(p['groups'])}")
    views = p["groups"][a.group - 1]["views"]
    F, D = frames(a.scene, a.also)
    leave = set(p["groups"][a.group - 1].get("leave_out", []))
    use = [i for i, f in enumerate(F) if f["walk"] or f["file_path"] not in leave]
    if len(use) < len(F):
        print(f"{len(F) - len(use)} pictures drew another thing and stay at home")
    F, D = [F[i] for i in use], D[use]
    s = measure(F, D, p["reach"])
    Q = looks(views, load(a.model), s, p["fov"], 48, round(48 * p["height"] / p["width"]))
    if not len(Q):
        io.die("the new views see no surface near by; is scene.ply in the coordinates of this scene folder?")
    S, G = worth(Q, F, D, s)
    walk = [i for i, f in enumerate(F) if f["walk"]]
    if len(walk) > a.room:
        print(f"NOTE the walk alone has {len(walk)} pictures, more than --room {a.room}; the best of them are picked like all others")
    c = pick(S, 1 / Q[:, 6].clamp(min=s["close"]), walk if len(walk) <= a.room else [], a.room)
    names = [F[i]["file_path"] for i in c]
    out = a.plan.parent / f"request-{a.group}-context.json"
    io.write_json(out, names)
    print(f"{len(names)} of {len(F)} known pictures go along with request {a.group}, {sum(F[i]['walk'] for i in c)} of them the walk:\n{' '.join(names)}")
    near = G[c].amin(0).float() if c else torch.full((len(Q),), 180.0, device="cuda")
    print(f"nearest known look at what each new view sees (within {s['far']:.3g}): middle, share over 30 degrees")
    for i in range(len(views)):
        g = near[(Q[:, 7] == i) & (Q[:, 6] < s["far"])]
        print(f"  {i + 1}: {float(g.median()):.0f} deg, {100 * float((g > 30).float().mean()):.0f} %" if len(g) else f"  {i + 1}: nothing near", end="")
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
