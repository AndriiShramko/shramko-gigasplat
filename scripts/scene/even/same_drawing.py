#!/usr/bin/env python3
"""Do the pictures of a scene show the same drawing? Measured before and after a step that changes pictures. Any scene, inside or outside.

  python scripts/scene/even/same_drawing.py SCENE --ply TRAINED.ply                  how well the pictures agree, by the angle between the cameras
  python scripts/scene/even/same_drawing.py SCENE SCENE-ONE --ply TRAINED.ply        and whether another folder of the same pictures agrees better

A generator draws bark, plaster and gravel anew. Where two pictures of one place show other lines, the training averages them and the scene gets soft; more pictures make that worse, not
better. Pairs of pictures are laid over each other by the depth of a trained scene. A place counts as **alike** when the lines in a window of 15 x 15 pixels go together (correlation over
0.7) after a shift of at most 2 pixels, so a camera that stands a little wrong is not taken for another drawing. Smooth places do not count. All folders are asked about the same pairs.

--ply FILE      a scene trained from these pictures (.ply), for its depth. Needs an NVIDIA card and gsplat. Always the same file for all folders.
--own-depth     instead of --ply: the depth that came with the pictures, only when it is exact (a drawn scene, a scan)
--pairs N       how many pairs (default 60, about a minute on a card). A second digit needs more than 200.
--json FILE     every pair with its numbers

Reads only. **A step that lowers the number is left out: train on the folder as it was.** Needs torch.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import carry_drawing as carry  # noqa: E402
import even_io as even  # noqa: E402
from even_io import io  # noqa: E402

torch, T, DEV = carry.torch, carry.T, carry.DEV
ANGLES = ((0, 8), (8, 16), (16, 35))                           # degrees between the two looks at one place
ALIKE, SHIFT, HALF = 0.7, 2, 7                                 # correlation, pixels, half a window
LINES = 0.01                                                   # weaker lines than this (colours 0 to 1) are a smooth place
LEAST = 0.08                                                   # so much of the picture must show the same places


class Pictures(carry.Scene):
    """The pictures of one folder as they are; ``drawn`` is what carry_drawing.lay() takes."""

    def __init__(self, folder, F, ply=None):
        super().__init__(folder, F, folder, ply=ply)
        self.depths.most = self.drawn.most = 8                  # the pairs are drawn by lot, an old picture is seldom asked again: leave the card to others

    def _drawn(self, i):
        return torch.as_tensor(np.array(Image.open(self.folder / self.F[i]["file_path"]).convert("RGB")), device=DEV)


def alike(a, b, ok):
    """Share of the places with lines where picture b, moved by at most SHIFT pixels, shows the lines of picture a. None: too little in common."""
    a, b, m = a.mean(-1)[None, None], b.mean(-1)[None, None], ok.float()[None, None]
    mean = lambda x: T.avg_pool2d(x, 2 * HALF + 1, 1, HALF)                                      # noqa: E731
    a, whole = a * m, mean(m) > 0.999
    ma = mean(a)
    va = mean(a * a) - ma ** 2
    best = torch.full_like(a, -1.0)
    for dy in range(-SHIFT, SHIFT + 1):
        for dx in range(-SHIFT, SHIFT + 1):
            q = torch.roll(b * m, (dy, dx), (2, 3))
            mb = mean(q)
            best = torch.maximum(best, (mean(a * q) - ma * mb) / (va * (mean(q * q) - mb ** 2)).clamp_min(1e-10).sqrt())
    inside = -T.max_pool2d(-whole.float(), 2 * SHIFT + 1, 1, SHIFT) > 0.5                       # a shifted window must not reach over the border
    k = inside & (va > LINES ** 2)
    return float((best[k] > ALIKE).float().mean()) if float(k.float().mean()) > LEAST / 2 else None


def angles_to(S, t, rng):
    """The angle under which every other picture sees a place that picture t sees (NaN: not at all), judged by the cameras alone."""
    f, z = S.F[t], S.depths.of(t).float()
    v, u = np.argwhere(torch.isfinite(z).cpu().numpy()).T
    if not len(v):
        return np.full(len(S.F), np.nan)
    i = rng.integers(len(v))
    d = float(z[v[i], u[i]])
    p = f["M"][:3, :3] @ [(u[i] + 0.5 - f["cx"]) / f["fl_x"] * d, -(v[i] + 0.5 - f["cy"]) / f["fl_y"] * d, -d] + f["M"][:3, 3]
    out, mine = np.full(len(S.F), np.nan), (p - f["M"][:3, 3]) / d
    for j, g in enumerate(S.F):
        r = p - g["M"][:3, 3]
        x, y, b = r @ g["M"][:3, :3]
        if j != t and b < 0 and abs(-x / b * g["fl_x"] + g["cx"] - g["w"] / 2) < 0.4 * g["w"] and abs(y / b * g["fl_y"] + g["cy"] - g["h"] / 2) < 0.4 * g["h"]:
            out[j] = np.degrees(np.arccos(np.clip(mine @ r / np.linalg.norm(mine) / np.linalg.norm(r), -1, 1)))
    return out


def measure(folders, ply=None, pairs=60, seed=0):
    """A list of {a, b, angle, one_request, alike: [one number for each folder]}."""
    F = even.pictures(folders[0])[1]
    request = {n["file"]: n.get("request") for n in io.notes_of(folders[0])["frames"]}
    S, all_of = Pictures(folders[0], F, ply), []
    for d in folders:
        G = {even.stem(f): f for f in even.pictures(d)[1]}
        if lost := [even.stem(f) for f in F if even.stem(f) not in G]:
            io.die(f"{d} has no picture named {', '.join(lost[:3])}: the folders must hold the same pictures")
        all_of.append(Pictures(d, [G[even.stem(f)] for f in F]))
        all_of[-1].depths = S.depths                            # one depth for all folders, so that only the pictures differ
    rng, out, seen = np.random.default_rng(seed), [], set()
    for n in range(pairs * 12):
        if len(out) >= pairs:
            break
        t, (lo, hi) = int(rng.integers(len(F))), ANGLES[n % len(ANGLES)]
        a = angles_to(S, t, rng)
        with np.errstate(invalid="ignore"):
            near = np.nonzero((a >= lo) & (a < hi))[0]
        if not len(near) or (t, s := int(rng.choice(near))) in seen:
            continue
        seen.add((t, s))
        got, angle = [], None
        for P in all_of:
            L, ok, size = carry.lay(P, s, t)
            ok = ok & (size > 0.5) & (size < 2)
            if float(ok.float().mean()) < LEAST:
                break
            got.append(alike(P.drawn.of(t).float() / 255, L, ok))
        if len(got) < len(all_of) or None in got:
            continue
        angle = float(a[s])
        ra, rb = (request.get(F[i]["file_path"]) for i in (t, s))
        out.append(dict(a=F[t]["file_path"], b=F[s]["file_path"], angle=angle, one_request=None if ra is None or rb is None else ra == rb, alike=got))
    return out


def table(R, names):
    print(f"{'places alike, median of the pairs':44s} pairs  " + "  ".join(f"{n[-18:]:>18s}" for n in names))
    for lo, hi in ANGLES:
        for one, words in ((True, "one request"), (False, "two requests"), (None, "request not known")):
            r = [x["alike"] for x in R if lo <= x["angle"] < hi and x["one_request"] is one]
            if r:
                print(f"{f'{lo} to {hi} degrees, {words}':44s} {len(r):5d}  " + "  ".join(f"{m:17.0%} " for m in np.median(r, 0)))
    print(f"{'all':44s} {len(R):5d}  " + "  ".join(f"{m:17.0%} " for m in np.median([x["alike"] for x in R], 0)))
    for i, n in enumerate(names[1:], 1):
        d = np.array([x["alike"][i] - x["alike"][0] for x in R])
        up, down = int((d > 0.01).sum()), int((d < -0.01).sum())
        print(f"{n}: better in {up} pairs, worse in {down}. " + ("It agrees better." if up > 1.5 * down else f"It does not agree clearly better: train on {names[0]}."))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", type=Path, nargs="+", metavar="SCENE")
    ap.add_argument("--ply", type=Path)
    ap.add_argument("--own-depth", action="store_true")
    ap.add_argument("--pairs", type=int, default=60)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    if bool(a.ply) == a.own_depth:
        ap.error("say which depth lays the pictures over each other: --ply TRAINED.ply, or --own-depth when the depth of the pictures is exact")
    R = measure(a.scenes, a.ply, a.pairs)
    if len(R) < 5:
        io.die(f"only {len(R)} pairs of pictures show the same places; nothing can be said")
    table(R, [d.name or str(d) for d in a.scenes])
    if a.json:
        io.write_json(a.json, R)
    return 0


if __name__ == "__main__":
    sys.exit(main())
