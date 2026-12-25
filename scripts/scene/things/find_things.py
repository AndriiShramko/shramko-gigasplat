#!/usr/bin/env python3
"""The things of a scene, found where the points of its pictures crowd: a tree, an arch, a table, a statue. No list of kinds, no trained scene needed.

  python scripts/scene/things/find_things.py SCENE --out things [--reach R]

SCENE is the folder of atlas_to_scene.py and vote.py.
1. Every known picture votes for the small cubes its depth touches; a cube is solid when half of the pictures that look there agree, or three.
2. Floor, water, ceiling and outer walls are no things: a wall has one side that can be seen.
3. What stands on the floor is cut where the crowd gets thin, seen from above. Parts joined by a thick piece are one thing again, unless it gets wider
   than one ring of cameras can hold.
4. For every thing: how often does one picture look through a place where another one puts a surface? Two pictures of the front and of the back never
   share a surface, but they share the outline; so a crown that was invented twice is found.
Writes things.jpg (map from above: look at it first), things.json and things.npz (the cubes; pick_context.py takes this file as --model).
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import shapes
from cubes import FAR, FONT, cams, card, compare, cube_of, deepen, frames, measure, places, seen_through, skies, torch

VOTES, WIDE = 3, 1.3                                           # pictures that are always enough; how far from the walk things are looked for (shares of reach)


def votes(F, D, M, k, s):
    """The solid cubes of a box round the walk, its corner in the level frame, and the side of a cube."""
    P, r = s["path"], s["reach"]
    c = r * shapes.CUBE
    lo, hi = P.min(0) - WIDE * r, P.max(0) + WIDE * r
    n = tuple(np.ceil((hi - lo) / c).astype(int).tolist())
    A, L = card(s["A"]), card(lo)
    hit, near = torch.zeros(n, device="cuda"), torch.zeros(n, device="cuda")
    for f, z in zip(F, D):
        _, i = cube_of(places(f, z, FAR * r), A, L, c, n)
        g = torch.zeros_like(hit)
        g[i[:, 0], i[:, 1], i[:, 2]] = 1
        hit += g
        near += torch.nn.functional.max_pool3d(g[None, None], 3, 1, 1)[0, 0]
    X = (hit > 0).nonzero()                                    # how many pictures look at a cube at all: a walk with long steps shows a place once, a dense one twenty times
    x, could = ((X + 0.5) * c + L) @ A.T, torch.zeros(len(X), device="cuda")
    D = card(D)
    for i in range(len(F)):
        q = (x - M[i, :3, 3]) @ M[i, :3, :3]
        z = -q[:, 2]
        u, v = k[i, 0] * q[:, 0] / z + k[i, 2], -k[i, 1] * q[:, 1] / z + k[i, 3]
        j = ((z > 0) & (z < FAR * r) & (u >= 0) & (u < k[i, 4]) & (v >= 0) & (v < k[i, 5])).nonzero()[:, 0]
        e = D[i, v[j].long(), u[j].long()]
        could[j[(e <= 0) | (e > 0.97 * z[j] - c)]] += 1
    on = torch.zeros(n, dtype=torch.bool, device="cuda")
    j = X[:, 0], X[:, 1], X[:, 2]
    on[j] = torch.where(could < 2 * VOTES, near[j], hit[j]) >= (could / 2).ceil().clamp(1, VOTES)      # few pictures: the pixels of a far one lie wider apart than the cubes, a neighbour's hit is a vote too
    return on.cpu().numpy(), lo, c


def find(F, D, M, k, s):
    """The things, biggest first, the number of the thing in every cube, and the grid."""
    on, lo, c = votes(F, D, M, k, s)
    floor, lab = shapes.parts(on)
    deep = card(D)

    def wall(p):
        ends = shapes.ends_of_a_strip(p)
        return ends is not None and not all(bool(seen_through(card((lo + (Q + 0.5) * c) @ s["A"].T), M, k, deep).any()) for Q in ends)

    X = [(i, np.argwhere(lab == i)) for i in np.unique(lab) if i]
    X = sorted(((i, p) for i, p in X if len(p) * shapes.CUBE ** 2 > shapes.SMALL and not wall(p)), key=lambda t: -len(t[1]))      # a skin of cubes: a surface, not a volume
    things, name = [], np.zeros(lab.shape, np.int16)
    for n, (i, p) in enumerate(X, 1):
        name[lab == i] = n
        x = lo + (p + 0.5) * c
        a, b = np.percentile(x[:, :2], 3, 0), np.percentile(x[:, :2], 97, 0)
        m = (a + b) / 2
        things.append(dict(n=n, at=[*m.tolist(), float(lo[2] + floor[p[:, 0], p[:, 1]].mean() * c)], top=float(np.percentile(x[:, 2], 98)), wide=float(np.linalg.norm(b - a)), cubes=len(p),
                           aside=float(np.linalg.norm(m - s["path"][:, :2], axis=1).min())))
    return things, dict(name=name, solid=on, floor=lo[2] + floor * c, lo=lo, cube=c, A=s["A"])


def against(F, D, sky, M, k, s, things, z):
    """For every thing, third of its height and angle between two pictures (under 60 degrees, over): looks that agree and looks that contradict."""
    deep, lo, c, A, C = deepen(card(D), sky), card(z["lo"]), z["cube"], card(s["A"]), M[:, :3, 3]
    N = torch.tensor(z["name"].astype(np.int64), device="cuda")
    T = torch.zeros((len(things) + 1) * 3 * 2 * 2, device="cuda")
    base, high = card([0] + [t["at"][2] for t in things]), card([1] + [t["top"] - t["at"][2] for t in things])
    for i in range(len(F)):
        X = places(F[i], D[i], FAR * s["reach"], 2)
        j, q = cube_of(X, A, lo, c, N.shape)
        X, t = X[j], N[q[:, 0], q[:, 1], q[:, 2]]
        X, t, q = X[t > 0], t[t > 0], q[t > 0]
        if not len(X):
            continue
        up = ((lo[2] + (q[:, 2] + 0.5) * c - base[t]) / high[t] * 3).long().clamp(0, 2)
        J = ((C - C[i]).norm(dim=1) > 0.02 * s["reach"]).nonzero()[:, 0]
        a, b, *says = compare(X, M[J], k[J], deep[J], s)
        look = [torch.nn.functional.normalize(X[b] - p, dim=1) for p in (C[i], C[J[a]])]
        apart = ((look[0] * look[1]).sum(1) < 0.5).long()
        for m, y in enumerate(says):
            T += torch.bincount((((t[b[y]] * 3 + up[b[y]]) * 2 + apart[y]) * 2 + m), minlength=len(T))
    return T.view(-1, 3, 2, 2).cpu().numpy()


def chart(path, s, z, things):
    """The things from above, each with its number, and the walk."""
    top, lo, c = z["name"].max(2), z["lo"], z["cube"]
    k = max(4, 1500 // max(top.shape))
    im = np.full((*top.shape, 3), 24, np.uint8)
    im[(top == 0) & (z["solid"] & (np.arange(z["solid"].shape[2]) * c + lo[2] > z["floor"][..., None] + shapes.LOW * c)).any(2)] = 70
    for t in things:
        im[top == t["n"]] = [int(255 * v) for v in colorsys.hsv_to_rgb((t["n"] * 0.381) % 1, 0.55, 0.75)]
    im = Image.fromarray(im.transpose(1, 0, 2)[::-1]).resize((top.shape[0] * k, top.shape[1] * k), 0)
    dr = ImageDraw.Draw(im)

    def at(x):
        return (x[0] - lo[0]) / c * k, (top.shape[1] - (x[1] - lo[1]) / c) * k

    dr.line([at(p) for p in s["path"]], fill=(255, 200, 60), width=4)
    for t in things:
        dr.text(at(t["at"]), str(t["n"]), fill=(255, 255, 255), font=FONT, anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
    im.save(path, quality=90)


def run(scene, out, reach=None):
    t0, out = time.time(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    F, D = frames(scene)
    s = measure(F, D, reach)
    M, k = cams(F)
    things, z = find(F, D, M, k, s)
    T = against(F, D, skies(scene, F, D), M, k, s, things, z)

    def share(x):
        return round(float(100 * x[..., 1].sum() / max(1, x.sum())), 1)

    for t in things:
        x = T[t["n"]]
        t["near"], t["apart"], t["by_height"] = share(x[:, 0]), share(x[:, 1]), [share(x[h, 1]) for h in range(3)]
    (out / "things.json").write_text(json.dumps(dict(things=things, scale={k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in s.items()}), indent=1), encoding="utf-8")
    np.savez_compressed(out / "things.npz", **z)
    chart(out / "things.jpg", s, z, things)
    print(f"{len(things)} things from {len(F)} known pictures; reach {s['reach']:.4g} scene units, up from {s['up_from']}; {time.time() - t0:.0f} s")
    if things:
        print("thing  aside  wide  high (shares of reach)   looks that contradict: pictures under 60 degrees apart, over 60 | low, middle, top third")
    for t in things[:40]:
        print(f"{t['n']:5}  {t['aside'] / s['reach']:5.2f} {t['wide'] / s['reach']:5.2f} {(t['top'] - t['at'][2]) / s['reach']:5.2f}   {t['near']:5.1f} % {t['apart']:5.1f} % | " + " ".join(f"{v:5.1f}" for v in t["by_height"]))
    print(f"look at {out / 'things.jpg'}; next: python scripts/scene/things/thing_trust.py {scene} --things {out}")
    return things


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="folder for the things")
    ap.add_argument("--reach", type=float, help="how far a visitor may leave the walk, in scene units (default: measured, see growth/scene_scale.py)")
    a = ap.parse_args(argv)
    run(a.scene, a.out, a.reach)
    return 0


if __name__ == "__main__":
    sys.exit(main())
