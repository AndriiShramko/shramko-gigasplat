#!/usr/bin/env python3
"""One round picture of the sky from all pictures of a scene.

  python scripts/scene/sky/sky_picture.py SCENE --marks SKY2 --out sky.png [--first 000 010]

Every request of a generator draws its own stars and its own small clouds. A training averages them to grey. But the requests agree about the large picture: where
the sky is light, where the Milky Way or the evening glow lies. So:

- The tone is the mean of all requests.
- The drawing (stars, clouds) of every direction comes from one source only. The person's own photos go first, then the request that adds most. Fine lines change
  the source at a sharp border, soft shapes slowly, so no seam is seen and no star is there twice.
- Where the drawing begins is measured, not assumed: the script compares the requests at 2, 4, 8, 16 and 32 degrees and takes as tone only what they agree
  about. By night this may be 2 degrees, with clouds that every request drew elsewhere it is 16 or more. --tone sets it by hand.
- Near the horizon there is only the tone: mist, and the lamps and tree tops that were taken for sky stay out.
- Where nobody looked, a turned piece of the same sky is put in, without its moon.

The result is a usual 360 degree picture. The middle looks where the first own photo looks. Look at it before you go on; what is wrong here is wrong in the scene.
A graphics card is used when there is one; a processor does it too.

--first NAME ...  own photos (their names) or requests (their numbers) that go first, in this order
--leave NAME ...  sources that must not give any drawing (their tone still counts), for example a request with a second moon
--w               width of the picture; without it as fine as the pictures of the scene are, 8192 at most
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sky_io as sky  # noqa: E402
from sky_io import CELL, F, io, torch  # noqa: E402

FINE = 0.7                                                     # degrees: what is smaller changes its source at a sharp border
SCALES = (2.0, 4.0, 8.0, 16.0, 32.0)                           # degrees: where the tone may begin
LEAST = 0.002                                                  # a source that adds less than this share of the picture is not used
BACK = 0.4                                                     # degrees: a step back from leaves and roofs
DROP = 0.15                                                    # a fine line may be so much darker than its ground, in every colour; darker is a wire that was left over
TILE = 512


def paint(scene, A, frames, w, dev, less=1):
    """The sky of one source as a round picture (3, h, w) and where it is known (1, h, w). Every direction comes from the picture that sees it nearest to its
    middle; a mean of two pictures would lose the stars. ``less``: the pictures are read so many times smaller."""
    h = sky.rows(w)
    out, best = torch.zeros(3, h, w, device=dev), torch.full((h, w), -1.0, device=dev)
    A = torch.tensor(A, dtype=torch.float32, device=dev)
    step = max(1, min(TILE, w) // 8)
    coarse = torch.cat([sky.directions(w, r, r + 1, 0, w, dev)[:, step // 2::step] for r in range(0, h, step)]) @ A
    size = 8 * step
    for f in frames:
        if not f["mark"]:
            continue
        a, b = max(8, round(f["w"] / less)), max(8, round(f["h"] / less))
        m = sky.read_mark(f, a, b)
        if (m > 0.9).mean() < 5e-4:
            continue
        M = torch.tensor(f["M"][:3, :3], dtype=torch.float32, device=dev)

        def project(d):
            q = d @ M
            z = -q[..., 2]
            gx = (f["fl_x"] * q[..., 0] / z.clamp_min(1e-4) + f["cx"]) / f["w"] * 2 - 1
            gy = (-f["fl_y"] * q[..., 1] / z.clamp_min(1e-4) + f["cy"]) / f["h"] * 2 - 1
            return gx, gy, z

        gx, gy, z = project(coarse)
        near = 2.5 * step * 2 * math.pi / w * max(f["fl_x"] / f["w"], f["fl_y"] / f["h"]) * 2
        r, c = torch.nonzero((z > 0.05) & (gx.abs() < 1 + near) & (gy.abs() < 1 + near), as_tuple=True)
        if not len(r):
            continue
        s = torch.tensor(m, device=dev)[None, None]
        k = 2 * max(1, round(BACK * sky.per_degree(f, a))) + 1
        s = -F.max_pool2d(-s, k, 1, k // 2)
        im = torch.tensor(io.picture(Path(scene) / f["file_path"], a, b), device=dev).permute(2, 0, 1)[None].float() / 255
        for y, x in torch.unique(torch.stack([r // 8, c // 8], 1), dim=0).tolist():
            r0, c0 = y * size, x * size
            r1, c1 = min(h, r0 + size), min(w, c0 + size)
            gx, gy, z = project(sky.directions(w, r0, r1, c0, c1, dev) @ A)
            g = torch.stack([gx, gy], -1)[None]
            known = F.grid_sample(s, g, align_corners=False)[0, 0]
            z = torch.where((z > 0.1) & (gx.abs() < 0.99) & (gy.abs() < 0.99) & (known > 0.9), z, torch.full_like(z, -1))
            take = z > best[r0:r1, c0:c1]
            if take.any():
                colour = F.grid_sample(im, g, mode="bicubic", align_corners=False)[0].clamp(0, 1)
                best[r0:r1, c0:c1] = torch.where(take, z, best[r0:r1, c0:c1])
                out[:, r0:r1, c0:c1] = torch.where(take[None], colour, out[:, r0:r1, c0:c1])
    return out, (best > 0)[None].float()


class Source:
    """One source ``k`` times smaller: colour times weight, weight, and its sky made soft by some degrees."""

    def __init__(self, p, m, k=CELL):
        self.q, self.c = F.avg_pool2d((p * m)[None], k)[0], F.avg_pool2d(m[None], k)[0]

    def soft(self, degrees):
        both = sky.blur(torch.cat([self.q, self.c]), degrees)
        c = both[3:].clamp(0, 1)
        return both[:3] / c.clamp_min(1e-3) * (c > 1e-3), c


def agreement(sources, area, high):
    """For every scale: how much of what the sources draw between this scale and twice of it is the same in all of them (0: nothing, 1: all)."""
    out = {}
    for s in SCALES:
        total, square, n = (torch.zeros_like(area) for _ in range(3))
        for x in sources:
            (a, c), (b, _) = x.soft(s), x.soft(2 * s)
            known = ((c[0] > 0.7) & (x.c[0] > 0.5) & high).float()
            d = (a - b).mean(0) * known
            total, square, n = total + d, square + d * d, n + known
        two = n > 1
        pair = ((total ** 2 - square) / (n * (n - 1)).clamp_min(1) * area)[two].sum()
        each = (square / n.clamp_min(1) * area)[two].sum()
        out[s] = float(pair / each) if float((two * area).sum() / area.sum()) > 0.005 and each > 0 else None
    return out


def where_tone_begins(same):
    known = [s for s in SCALES if same[s] is not None]
    if not known:
        print("no two sources show the same piece of sky; the tone begins at 8 degrees")
        return 8.0
    at = next((s for s in known if same[s] >= 0.5), SCALES[-1])
    print("the sources agree about shapes of " + ", ".join(f"{s:g} degrees: {100 * max(0.0, same[s]):.0f} %" for s in known) + f"; the tone begins at {at:g} degrees")
    return at


def fill(x, n, start=0.05):
    """Holes of a soft picture get the mean of what is round them, wider and wider."""
    for degrees in (6, 18, 50, 90):
        have = (n > start).float()
        q = sky.blur(torch.cat([x * have, have]), degrees)
        x = torch.where(n > start, x, q[:3] / q[3:].clamp_min(1e-4))
        n = torch.where(n > start, n, (q[3:] > 0.02).float())
    return x


class Drawing:
    """All that is finer than the tone, put together from one source after the other."""

    def __init__(self, h, w, tone, dev):
        self.scales = [FINE, *[s for s in SCALES if s <= tone]] if tone > FINE else [FINE]
        if self.scales[-1] < tone:
            self.scales.append(tone)
        self.fine, self.have = torch.zeros(3, h, w, device=dev), torch.zeros(1, h, w, device=dev)
        small = (h // CELL, w // CELL)
        self.sum = [torch.zeros(3, *small, device=dev) for _ in self.scales[1:]]
        self.n = [torch.zeros(1, *small, device=dev) for _ in self.scales[1:]]

    def add(self, fine, take, bands, known):
        """``take``: where this source gives the drawing; its soft shapes fade out over their own size round that place (``known``: where it has any)."""
        take = take * (1 - self.have)
        self.fine += fine * take
        self.have += take
        small = F.avg_pool2d(take[None], CELL)[0]
        for i, (s, b) in enumerate(zip(self.scales, bands)):
            weight = sky.blur(small, s) * known[i]
            self.sum[i] += b * weight
            self.n[i] += weight

    def bands(self):
        return [a / n.clamp_min(0.15) for a, n in zip(self.sum, self.n)]


def drawing_of(p, m, scales):
    """What Drawing.add wants to know of a round picture: the fine part, where it is good, the soft shapes and where these are known."""
    x = Source(p, m)
    grounds = [x.soft(s) for s in scales]
    ground, c = sky.larger(grounds[0][0]), sky.larger(grounds[0][1])
    d = p - ground
    light = ground.max(0, keepdim=True).values
    drop = light - p.max(0, keepdim=True).values
    d = d * torch.where(drop > DROP * light, DROP * light / drop.clamp_min(1e-4), torch.ones_like(drop))
    bands = [a - b for (a, _), (b, _) in zip(grounds, grounds[1:])]
    return d * m, m * (c > 0.6), bands, [(c * 3).clamp(0, 1) for _, c in grounds[:-1]]


def bodies(shape, w):
    """The moon and the sun of a drawing: compact spots with much more light than the other spots have. These must not be copied to another place.
    ``shape``: how much lighter than the tone the drawing is, at the small size."""
    lab, n = ndimage.label(shape > 0.12)
    out = np.zeros(shape.shape, bool)
    if not n:
        return out
    degree = w / CELL / 360
    light = ndimage.sum(shape, lab, np.arange(1, n + 1))
    usual = np.quantile(light, 0.8) if n > 3 else 0
    for i, (a, b) in enumerate(ndimage.find_objects(lab)):
        lat = 90 - (a.start + a.stop) / 2 / degree
        size = max(a.stop - a.start, (b.stop - b.start) * math.cos(math.radians(min(lat, 88)))) / degree
        if light[i] > 5 * usual and size < 4:
            out[a, b] |= lab[a, b] == i + 1
    return ndimage.binary_dilation(out, iterations=max(1, round(degree)))


def turned(rng):
    """A turn of the sky: round the vertical, over to one side by 60 degrees at most, and round again."""
    def about(axis, t):
        i, j = [k for k in range(3) if k != axis]
        R = np.eye(3)
        R[i, i] = R[j, j] = math.cos(t)
        R[i, j], R[j, i] = -math.sin(t), math.sin(t)
        return R
    return about(2, rng.uniform(0, 2 * math.pi)) @ about(0, math.radians(rng.uniform(0, 60))) @ about(2, rng.uniform(0, 2 * math.pi))


def fill_holes(D, area, w, dev, most=10):
    """Puts turned copies of the finished drawing where nobody looked."""
    rng, h = np.random.default_rng(0), D.fine.shape[1]
    small = sky.directions(w // CELL, 0, h // CELL, 0, w // CELL, dev)
    lat = torch.rad2deg(torch.asin(small[..., 2].clamp(-1, 1)))
    seen = F.avg_pool2d(D.have[None], CELL)[0]
    bands = D.bands()
    shape = (sum(b.mean(0) for b in bands) if bands else 0) + F.avg_pool2d(D.fine[None], CELL)[0].mean(0)
    good = (seen > 0.9) & ~torch.tensor(bodies(shape.cpu().numpy(), w), device=dev) & (lat > 10)
    good = good.float()
    fine, turns = D.fine.clone(), [torch.tensor(turned(rng), dtype=torch.float32, device=dev) for _ in range(40)]
    for _ in range(most):
        hole = (F.avg_pool2d(D.have[None], CELL)[0] < 0.5) & (lat > 4)
        gain = [float(((sky.look_up(good, small @ R)[0] > 0.9) * hole * area).sum() / area.sum()) for R in turns]
        i = int(np.argmax(gain))
        if gain[i] < LEAST:
            break
        R = turns[i]
        parts = []
        for r in range(0, h, 256):
            d = sky.directions(w, r, min(h, r + 256), 0, w, dev) @ R
            parts.append(torch.cat([sky.look_up(fine, d, mode="bicubic"), (sky.look_up(good, d) > 0.9).float()]))
        x = torch.cat(parts, 1)
        known = sky.look_up(good, small @ R)
        D.add(x[:3], x[3:], [sky.look_up(b, small @ R) for b in bands], [known] * len(bands))


def with_horizon(tone, drawing, w, dev):
    """Near the horizon the drawing fades out and the tone goes over into one soft ring."""
    h = tone.shape[1]
    lat = sky.heights(w, h, dev)
    ring = tone[:, (lat > 8) & (lat < 13)].median(1, keepdim=True).values
    x = torch.arange(w, device=dev, dtype=torch.float32) - w // 2
    k = torch.fft.ifftshift(torch.exp(-(x / (30 / 360 * w)) ** 2 / 2))
    ring = torch.fft.irfft(torch.fft.rfft(ring) * torch.fft.rfft(k / k.sum()), n=w)
    high = ((lat - 3) / 9).clamp(0, 1)[None, :, None]
    return tone * high + ring * (1 - high) + drawing * high


def make(scene, frames, A, w, first=(), leave=(), tone=None, dev="cpu"):
    """The round picture (3, h, w) of the sky of a scene."""
    groups = {}
    for f in frames:
        groups.setdefault(f["source"], []).append(f)
    plain = {n: n.split(" ", 1)[1] for n in groups}
    for n in [*first, *leave]:
        if n not in plain and n not in plain.values():
            io.die(f"{n} is no own photo and no request of this scene")
    first = [next(k for k in plain if n in (k, plain[k])) for n in first]
    leave = {k for k in plain if k in leave or plain[k] in leave}
    X = {}
    for n, g in groups.items():
        p, m = paint(scene, A, g, w // 4, dev, less=4)
        x = Source(p, m, CELL // 4)
        if float((x.c > 0.5).float().mean()) > LEAST / 4:
            X[n] = x
    if not X:
        io.die("no picture has sky higher than 12 degrees under the horizon: this scene needs no sky step")
    h, small_h, small_w = sky.rows(w), sky.rows(w) // CELL, w // CELL
    lat = sky.heights(small_w, small_h, dev)
    area = torch.cos(torch.deg2rad(lat))[:, None].expand(-1, small_w)
    if tone is None:
        tone = where_tone_begins(agreement(X.values(), area, (lat > 10)[:, None])) if len(X) > 1 else 8.0
    S, N, own = 0, 0, {}
    for n, x in X.items():
        t, c = x.soft(tone)
        S, N, own[n] = S + t * c, N + c, (t, c)
    base = S / N.clamp_min(1e-3)
    off = {n: 255 * float(((t - base).abs().mean(0) * c[0]).sum() / c.sum()) for n, (t, c) in own.items()}
    print(f"{len(X)} sources with sky; their tone is {np.median(list(off.values())):.1f} of 255 away from the mean (middle one), most "
          + ", ".join(f"{n} ({off[n]:.0f})" for n in sorted(off, key=off.get)[::-1][:3]))
    base = fill(base, N)
    del own

    D = Drawing(h, w, tone, dev)
    left, order, seen = {n: ((x.soft(FINE)[1] > 0.6) & (x.c > 0.5)).cpu() for n, x in X.items() if n not in leave}, [], torch.zeros(1, small_h, small_w, dtype=torch.bool)
    weight = (area / area.sum()).cpu()
    while left:
        def rank(n):
            place = 2 * len(first) - first.index(n) if n in first else 1 if n.startswith("photo ") else 0
            return 2 * place + float((left[n] & ~seen).float().mul(weight).sum())
        n = max(left, key=rank)
        mask = left.pop(n)
        gain = float((mask & ~seen).float().mul(weight).sum())
        if gain < LEAST:
            if n in first or n.startswith("photo "):
                continue
            break
        p, m = paint(scene, A, groups[n], w, dev)
        D.add(*drawing_of(p, m, D.scales))
        del p, m
        seen |= mask
        order.append(f"{n} {100 * gain:.0f} %")
    hole = float(((lat > 4)[:, None] * (F.avg_pool2d(D.have[None], CELL)[0, 0] < 0.5) * area).sum() / ((lat > 4)[:, None] * area).sum())
    print("the drawing comes from: " + ", ".join(order))
    print(f"nobody looked at {100 * hole:.0f} % of the sky" + ("; turned pieces of the same sky go there" if hole > LEAST else ""))
    if hole > LEAST and order:
        fill_holes(D, area, w, dev)
    full = D.fine
    for b in D.bands():
        full = full + sky.larger(b)
    return with_horizon(sky.larger(base), full, w, dev)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--marks", type=Path, required=True, help="folder with the sky marks (sky_marks.py)")
    ap.add_argument("--out", type=Path, required=True, help="sky.png")
    ap.add_argument("--first", nargs="*", default=[])
    ap.add_argument("--leave", nargs="*", default=[])
    ap.add_argument("--tone", type=float, help="degrees: larger shapes are the mean of all sources")
    ap.add_argument("--w", type=int, help="width of the picture")
    ap.add_argument("--own", nargs="*", default=[], help="names of the person's own pictures, when views.json does not say it")
    a = ap.parse_args(argv)
    frames = sky.pictures(a.scene, a.marks, a.own)
    lev = sky.level(a.scene, frames)
    print(f"up is {np.round(lev['A'][2], 3).tolist()}, from {lev['how']}")
    w = a.w or int(np.clip(2 * math.pi * 1.3 * np.median([f["fl_x"] for f in frames]), 2048, 8192))
    w = max(1, w // sky.WHOLE) * sky.WHOLE
    x = make(a.scene, frames, lev["A"], w, a.first, a.leave, a.tone, sky.device())
    sky.save_round(a.out, x)
    print(f"written: {a.out}, {w} x {w // 2}. Look at it before the next step: one moon, no twigs, no borders")
    return 0


if __name__ == "__main__":
    sys.exit(main())
