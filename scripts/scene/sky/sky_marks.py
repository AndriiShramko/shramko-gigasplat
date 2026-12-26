#!/usr/bin/env python3
"""Better sky marks: twigs out, the moon in.

  python scripts/scene/sky/sky_marks.py SCENE --marks MARKS/sky --out SKY2 [--sheet look.jpg]

A network that marks the sky is good at large shapes and blind for thin ones: twigs, wires, masts and leaves before the sky are marked as sky. A moon or the
sun is often a hole in the mark. The picture itself knows better. Four things are done for every picture:

1. The mark is made even. Some networks are sure (255) in one picture and careful (120) in the next; what counts is the strength against the rest of the same
   picture. A picture whose best mark is under --unsure says nothing: it gets no file, and the next steps leave it out.
2. What is clearly darker than the sky round it is a thing. "Darker" means darker in every colour, so blue between white clouds stays sky; stars, clouds and
   a glow are brighter and stay too. The sky round it is measured in the same picture, so this works by day and by night.
3. A lit thing before a dark sky is lighter than it: a mast at night, a spire or a trident under water. It goes when three things come together: its colour is not that of
   the sky round it, the network is less sure there than right beside it, and it is held by something that stands. Stars and clouds are not held by anything.
4. A small bright spot with sky all round it (the moon, the sun, a lamp in the air) is sky.

MARKS holds one 8-bit PNG for each picture, named like it (000.jpg -> 000.png), 255 = sky, any size. SKY2 gets the same names in the size of the pictures.

--dark 0.30     so much darker than the sky round it is a thing. Smaller takes more twigs, and at some point dark clouds too
--sheet FILE    twelve pictures with the marks before and after, to look at (--show NAME ... chooses them)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sky_io as sky  # noqa: E402
from sky_io import F, even, io, torch  # noqa: E402

ROUND, PART = 2.5, 0.35                                        # the sky round a pixel: so many degrees, and the tone that this part of it stays under
BODY = 2.5                                                     # degrees: a bright spot larger than this is not put into the sky
STEP = 4 / 255                                                 # a smaller difference is the noise of a JPEG
DOUBT, OTHER = (0.97, 0.90), (0.15, 0.35)                      # lit things: how sure the network is against its surest place beside it; how far the colour is from the sky's


def strength(m):
    """How sure the mark of this picture is where it is most sure; None when it marks nothing at all."""
    p = m[m > 0.1]
    return float(np.quantile(p, 0.9)) if len(p) > 0.002 * m.size else None


def soft(x, s):
    r = max(1, int(3 * s))
    t = torch.arange(-r, r + 1, device=x.device, dtype=torch.float32)
    g = torch.exp(-t ** 2 / (2 * s * s))
    g = g / g.sum()
    x = F.conv2d(F.pad(x.flatten(0, 1)[:, None], (r, r, 0, 0), mode="replicate"), g[None, None, None])
    return F.conv2d(F.pad(x, (0, 0, r, r), mode="replicate"), g[None, None, :, None])[:, 0][None]


def tone_round(v, m, degree):
    """The usual dark tone of the sky round every pixel: 35 % of the marked sky there is darker. A mean would follow the clouds and the stars."""
    h, w = v.shape[2:]
    k = max(1, round(degree / 2))                              # cells of half a degree
    part = F.avg_pool2d(m, k, ceil_mode=True)
    cell = F.avg_pool2d(v * m, k, ceil_mode=True) / part.clamp_min(1e-3)
    steps = torch.logspace(-2.2, 0, 64, device=v.device)       # 8 % from one to the next
    share = soft(part * (cell <= steps[None, :, None, None]), ROUND * degree / k) / soft(part, ROUND * degree / k).clamp_min(1e-4)
    i = (share < PART).sum(1, keepdim=True).clamp(1, 63)
    a, b = share.gather(1, i - 1), share.gather(1, i)
    t = ((PART - a) / (b - a).clamp_min(1e-4)).clamp(0, 1)
    return F.interpolate(steps[i - 1] * (1 - t) + steps[i] * t, (h, w), mode="bilinear", align_corners=False)


def things_before(v, m, degree, dark=0.30):
    """How much a thing stands before the sky, 0 to 1, and the tone of the sky. ``v``: the brightest of the three colours, ``m``: the mark, both (1, 1, h, w);
    ``degree``: pixels per degree."""
    w = m
    for _ in range(2):                                         # the second time without the things that the first one found
        tone = tone_round(v, w, degree)
        w = m * (v > tone * (1 - 0.6 * dark))
    d = tone - soft(v, 0.8)
    t = ((d / tone - 0.7 * dark) / (0.6 * dark)).clamp(0, 1) * (d > STEP)
    r = max(1, round(0.06 * degree))
    return F.max_pool2d(t, 2 * r + 1, 1, r), tone


def lit_things(rgb, m, degree):
    """How much a thing lighter than the sky, or of another colour, stands before it, 0 to 1. ``rgb``: 0 to 1 (1, 3, h, w), ``m``: the mark (1, 1, h, w)."""
    r = max(1, round(1.5 * degree))
    most = F.max_pool2d(F.max_pool2d(m, (2 * r + 1, 1), 1, (r, 0)), (1, 2 * r + 1), 1, (0, r))
    doubt = ((DOUBT[0] - m / most.clamp_min(1e-3)) / (DOUBT[0] - DOUBT[1])).clamp(0, 1) * (most > 0.5)
    k = max(1, round(degree / 2))
    sure = (m > DOUBT[0] * most).float() * (most > 0.5) * m
    w = F.avg_pool2d(sure, k, ceil_mode=True)
    c = F.avg_pool2d(rgb * sure, k, ceil_mode=True)
    around = soft(w, ROUND * degree / k)
    sky_colour = torch.cat([soft(c[:, i:i + 1], ROUND * degree / k) / around.clamp_min(1e-4) for i in range(3)], 1)
    sky_colour = F.interpolate(sky_colour, m.shape[2:], mode="bilinear", align_corners=False)
    known = F.interpolate((around > 0.02).float(), m.shape[2:], mode="nearest")
    smooth = torch.cat([soft(rgb[:, i:i + 1], 0.8) for i in range(3)], 1)
    off = (smooth - sky_colour).abs().amax(1, keepdim=True) / sky_colour.amax(1, keepdim=True).clamp_min(4 * STEP)
    t = doubt * ((off - OTHER[0]) / (OTHER[1] - OTHER[0])).clamp(0, 1) * known
    piece, n = ndimage.label(((t > 0.3) | (m < 0.5))[0, 0].cpu().numpy(), np.ones((3, 3)))
    held = np.zeros(n + 1, bool)
    held[np.unique(piece[(m < 0.5)[0, 0].cpu().numpy()])] = True             # it hangs on something that no one takes for sky
    small = np.bincount(piece.ravel(), weights=(m < 0.5)[0, 0].cpu().numpy().ravel(), minlength=n + 1) < (0.5 * degree) ** 2
    held[small] = held[0] = False
    t = t * torch.tensor(held[piece], device=t.device)
    r = max(1, round(0.06 * degree))
    return F.max_pool2d(t, 2 * r + 1, 1, r)


def bright_spots(v, m, tone, degree):
    """Holes of the mark that are small, have sky all round and are brighter than it."""
    hole, n = ndimage.label(m < 0.5)
    if not n:
        return np.zeros(m.shape, bool)
    h, w = m.shape
    light = ndimage.mean(v / np.maximum(tone, 1e-3), hole, np.arange(1, n + 1))
    good = np.zeros(n + 1, bool)
    for i, (a, b) in enumerate(ndimage.find_objects(hole)):
        inside = a.start > 0 and b.start > 0 and a.stop < h and b.stop < w
        good[i + 1] = inside and light[i] > 1.15 and max(a.stop - a.start, b.stop - b.start) < BODY * degree
    return good[hole]


def better(rgb, m, degree, dark=0.30, dev="cpu"):
    """The new mark of one picture. ``rgb``: 0 to 255 (h, w, 3), ``m``: the even mark, 0 to 1 (h, w). Returns (mark, share taken out, share put in)."""
    v = torch.tensor(rgb.max(-1), device=dev, dtype=torch.float32)[None, None] / 255
    was = torch.tensor(m, device=dev, dtype=torch.float32)[None, None]
    spots = bright_spots(v[0, 0].cpu().numpy(), m, tone_round(v, was, degree)[0, 0].cpu().numpy(), degree)
    full = torch.maximum(was, torch.tensor(spots, device=dev, dtype=torch.float32))
    t, _ = things_before(v, full, degree, dark)
    lit = lit_things(torch.tensor(rgb, device=dev, dtype=torch.float32).permute(2, 0, 1)[None] / 255, full, degree)
    new = full * (1 - torch.maximum(t, lit))
    return new[0, 0].cpu().numpy(), float((full - new).sum() / full.sum().clamp_min(1)), float((full - was).sum() / full.sum().clamp_min(1))


def tile(rgb, *marks, wide=480):
    red = np.array([255, 40, 40.0])
    row = np.concatenate([rgb] + [rgb * (1 - 0.6 * k[..., None]) + red * 0.6 * k[..., None] for k in marks], 1)
    return np.asarray(Image.fromarray(np.clip(row, 0, 255).astype(np.uint8)).resize((wide * (1 + len(marks)), round(wide * rgb.shape[0] / rgb.shape[1]))))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--marks", type=Path, required=True, help="folder with a sky mark for each picture")
    ap.add_argument("--out", type=Path, required=True, help="folder for the better marks")
    ap.add_argument("--dark", type=float, default=0.30)
    ap.add_argument("--unsure", type=float, default=0.12, help="a picture whose best mark is under this share of 255 is left out")
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--show", nargs="*", default=[])
    ap.add_argument("--own", nargs="*", default=[], help="names of the person's own pictures, when views.json does not say it")
    a = ap.parse_args(argv)
    frames, dev = [f for f in sky.pictures(a.scene, a.marks, a.own) if f["mark"]], sky.device()
    if a.out.resolve() == a.marks.resolve():
        io.die("--out must be another folder: the marks you have stay as they are")
    a.out.mkdir(parents=True, exist_ok=True)
    show = set(a.show) or {even.stem(f) for f in frames[::max(1, len(frames) // 12)][:12]}
    gone, back, unsure, tiles, some = [], [], [], [], 0
    for f in frames:
        w, h, name = int(f["w"]), int(f["h"]), even.stem(f)
        m = sky.read_mark(f, w, h)
        s = strength(m)
        if s is not None and s < a.unsure:
            unsure.append(name)
            (a.out / f"{name}.png").unlink(missing_ok=True)
            continue
        old = m
        if s is None:
            m = np.zeros_like(m)
        else:
            some += 1
            rgb = np.asarray(Image.open(a.scene / f["file_path"]).convert("RGB").resize((w, h)))
            old = np.clip(m / s, 0, 1)
            m, x, y = better(rgb, old, sky.per_degree(f), a.dark, dev)
            gone.append((x, name))
            back.append((y, name))
            if a.sheet and name in show:
                tiles.append(tile(rgb, old, m))
        Image.fromarray((m * 255 + 0.5).astype(np.uint8)).save(a.out / f"{name}.png", compress_level=1)
    if not some:
        for f in frames:
            (a.out / f"{even.stem(f)}.png").unlink(missing_ok=True)
        io.die(f"no sky is marked in any of the {len(frames)} pictures: this scene needs no sky step")
    print(f"{some} pictures with sky, {len(frames) - some - len(unsure)} without, {len(unsure)} not sure and left out"
          + (": " + ", ".join(unsure[:8]) if unsure else ""))
    for what, x in (("things taken out of the sky", gone), ("bright spots put into it", back)):
        print(f"{what}: {100 * np.mean([s for s, _ in x]):.1f} % of the sky; most in " + ", ".join(f"{n} ({100 * s:.0f} %)" for s, n in sorted(x)[::-1][:5]))
    if a.sheet and tiles:
        a.sheet.parent.mkdir(parents=True, exist_ok=True)
        wide = max(t.shape[1] for t in tiles)
        Image.fromarray(np.concatenate([np.pad(t, ((0, 0), (0, wide - t.shape[1]), (0, 0))) for t in tiles])).save(a.sheet, quality=88)
        print(f"look at {a.sheet}: picture, mark before, mark after")
    return 0


if __name__ == "__main__":
    sys.exit(main())
