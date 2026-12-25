#!/usr/bin/env python3
"""How well does a trained scene show ONE thing, or the upper part of it, in pictures the training never saw? The score of whole pictures hides this.

  python scripts/scene/things/thing_score.py SCENE --things things --thing N [--part 0.45 1] NAME=scene.ply [NAME=other.ply ...]

Only the rectangle round the thing counts, in the kept-out pictures (transforms_kept_out.json); --part 0.45 1 takes the upper 55 % of its height, the
crown of a tree. When trust.json knows the thing, only pictures that show the trusted drawing are asked: a picture of another drawing is no judge.
Printed for each model, the middle picture of all: dB, LPIPS (lower is better; needs the package ``lpips``), and "detail", the fine detail of the scene
against that of the picture, 100 % = as sharp. "Mush" counts the pictures with less than half of the detail. The .ply must be in the coordinates of the
scene folder. Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from cubes import card, io, load, torch

WIDTH, LEAST = 832, 40                                         # pictures are compared so many pixels wide; a thing smaller than so many pixels is not judged


def colours(path):
    """A function (camera -> world, fx fy cx cy, w, h, near) -> picture (h, w, 3) from 0 to 1 of a trained scene."""
    from gigasplat.geometry.ply import read_ply
    from gsplat import rasterization
    if not Path(path).is_file():
        io.die(f"{path} does not exist")
    s = read_ply(path)
    n, d = len(s), s.sh_degree
    sh = card(np.concatenate([s.f_dc[:, None], s.f_rest.reshape(n, 3, -1).transpose(0, 2, 1)] if d else [s.f_dc[:, None]], 1))
    x, q, size, solid = card(s.pos), card(s.quat), card(s.log_scale).exp(), card(s.logit_opacity).sigmoid()

    def draw(M, k, w, h, near):
        V = np.eye(4)
        V[:3, :3] = (M[:3, :3] * [1, -1, -1]).T                # gsplat wants the axes right, down, ahead
        V[:3, 3] = -V[:3, :3] @ M[:3, 3]
        K = card([[[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1]]])
        with torch.no_grad():
            return rasterization(x, q, size, solid, sh, card(V[None]), K, w, h, sh_degree=d, near_plane=near, far_plane=1e10)[0][0, ..., :3].clamp(0, 1)
    return draw


def detail(x):
    return float((x[1:, 1:] - x[1:, :-1]).abs().mean() + (x[1:, 1:] - x[:-1, 1:]).abs().mean())


def perceptual():
    """LPIPS between two pictures, or None when the package is not there."""
    try:
        import lpips
    except ImportError:
        print("NOTE the package lpips is not installed; LPIPS is left out")
        return None
    net = lpips.LPIPS(net="alex", verbose=False).to("cuda").eval()

    def far(a, b):
        with torch.no_grad():
            return float(net(a.permute(2, 0, 1)[None] * 2 - 1, b.permute(2, 0, 1)[None] * 2 - 1))
    return far


def rectangle(X, f, near):
    """The picture at the small size and the rectangle in it that holds the places X, or None when they are not in it."""
    w, h, k = io.small(f, WIDTH)
    u, v, z = io.project(X, k, f["M"])
    u, v = u[z > near], v[z > near]
    if not len(u):
        return None
    x0, x1, y0, y1 = (int(np.clip(np.quantile(c, q), 0, l)) for c, q, l in ((u, .02, w), (u, .98, w), (v, .02, h), (v, .98, h)))
    return (w, h, k, slice(y0, y1), slice(x0, x1)) if x1 - x0 >= LEAST and y1 - y0 >= LEAST else None


def run(scene, things, thing, models, part=(0.0, 1.0)):
    scene = Path(scene)
    T, z, s = load(things)
    t = next((t for t in T if t["n"] == thing), None) or io.die(f"--thing {thing}: there is no such thing in {things}")
    g = (np.argwhere(z["name"] == thing) + 0.5) * float(z["cube"]) + z["lo"]
    up = (g[:, 2] - t["at"][2]) / (t["top"] - t["at"][2])
    X = g[(up >= part[0]) & (up <= part[1] + 0.05)] @ s["A"].T
    F = io.frames_of(scene, "transforms_kept_out.json")
    trust = io.read_json(Path(things) / "trust.json").get(str(thing)) if (Path(things) / "trust.json").is_file() else None
    judges = [f for f in F if trust is None or f["file_path"] in trust["trusted"]]
    near = 0.02 * s["reach"]
    cut = [(f, r) for f, r in ((f, rectangle(X, f, near)) for f in judges) if r]
    if not cut:
        io.die(f"none of the {len(F)} kept-out pictures shows this part of thing {thing} in the trusted drawing; keep more views out (atlas_to_scene.py --keep-out 6)")
    print(f"thing {thing}, {part[0]:g} to {part[1]:g} of its height: {len(cut)} of {len(F)} kept-out pictures judge")
    far, out = perceptual(), {}
    for name, ply in models:
        draw, rows = colours(ply), []
        for f, (w, h, k, y, x) in cut:
            with Image.open(scene / f["file_path"]) as im:
                b = card(np.asarray(im.convert("RGB").resize((w, h), Image.LANCZOS)))[y, x] / 255
            a = draw(f["M"], k, w, h, near)[y, x]
            rows.append((-10 * float(torch.log10(((a - b) ** 2).mean().clamp(min=1e-10))), far(a, b) if far else np.nan, detail(a) / max(detail(b), 1e-9)))
        r = np.array(rows)
        out[name] = m = dict(db=float(np.median(r[:, 0])), lpips=float(np.median(r[:, 1])), detail=float(np.median(r[:, 2])), mush=int((r[:, 2] < 0.5).sum()), pictures=len(r))
        print(f"{name:16} {m['db']:6.2f} dB   LPIPS {m['lpips']:.3f}   detail {100 * m['detail']:3.0f} %   mush in {m['mush']} of {m['pictures']}")
        del draw
        torch.cuda.empty_cache()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--things", type=Path, required=True, help="the folder of find_things.py")
    ap.add_argument("--thing", type=int, required=True, help="number of the thing")
    ap.add_argument("--part", type=float, nargs=2, default=[0.0, 1.0], metavar=("FROM", "TO"), help="shares of its height, 0 = floor (default 0 1)")
    ap.add_argument("models", nargs="+", metavar="NAME=PLY")
    a = ap.parse_args(argv)
    wrong = [m for m in a.models if "=" not in m]
    if wrong:
        io.die(f"{wrong[0]}: write NAME=scene.ply")
    run(a.scene, a.things, a.thing, [m.split("=", 1) for m in a.models], a.part)
    return 0


if __name__ == "__main__":
    sys.exit(main())
