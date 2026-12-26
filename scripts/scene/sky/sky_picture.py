#!/usr/bin/env python3
"""One round picture of the sky from all pictures of a scene.

  python scripts/scene/sky/sky_picture.py SCENE --marks SKY2 --out sky.png [--first 000 010]

Every request of a generator draws its own stars and its own small clouds. A training averages them to grey. But the requests agree about the large picture:
where the sky is light, where the Milky Way or the evening glow lies. So:

- The tone is the mean of all requests.
- The drawing (stars, clouds) of every direction comes from one source only. The person's own photos go first, in their order, then the request that adds
  most. Stars change the source at a sharp border, clouds slowly, so no seam is seen and no star is there twice.
- Where the drawing begins is measured, not assumed: the script compares the requests at 2, 4, 8, 16 and 32 degrees and takes as tone only what they agree
  about. By night this may be 2 degrees, with clouds that every request drew elsewhere it is 16 or more. --tone sets it by hand.
- Near the horizon there is only the tone: mist, and the lamps and tree tops that were taken for sky stay out.
- Where nobody looked, a turned piece of the same sky is put in, without its moon.

The result is a usual 360 degree picture. The middle looks where the first own photo looks. Look at it before you go on; what is wrong here is wrong in the
scene. A graphics card is used when there is one; a processor does it too.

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
SAME = 4.0                                                     # degrees: a tone that begins here or lower means that all draw the same sky
SLOW = 12.0                                                    # degrees: over so much a source comes into the common tone
LEAST = 0.002                                                  # a source that adds less than this share of the picture is not used
BACK = 0.4                                                     # degrees: a step back from leaves and roofs
DROP = 0.15                                                    # a fine line may be so much darker than its ground, in every colour; darker is a wire
NARROW = 1.6                                                   # degrees: a gap narrower than this is closed by what is round it
GAP = 4.0                                                      # degrees: sky in narrower gaps between things gives no stars and clouds, only tone
TILE = 512


def paint(scene, A, frames, w, dev, less=1, ground=None):
    """The sky of one source as a round picture (3, h, w), where it is known (1, h, w), and the number of the picture that gave each direction (h, w). That is
    the picture which sees it nearest to its middle; a mean of two pictures would lose the stars. ``less``: the pictures are read so many times smaller.
    ``ground``: the soft tone of the whole source (tone_of). Every picture gets it instead of its own, or the haze and the dark corners of single pictures
    would show as borders inside the source."""
    h = sky.rows(w)
    out, best = torch.zeros(3, h, w, device=dev), torch.full((h, w), -1.0, device=dev)
    A = torch.as_tensor(A, dtype=torch.float32, device=dev)
    step = max(1, min(TILE, w) // 8)
    coarse = torch.cat([sky.directions(w, r, r + 1, 0, w, dev)[:, step // 2::step] for r in range(0, h, step)]) @ A
    size = 8 * step
    who = torch.zeros(h, w, dtype=torch.int32, device=dev)
    for number, f in enumerate(frames, 1):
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
        shift = ground - view(scene, A, f, 8 * ground.shape[2], dev).soft(FINE)[0] if ground is not None and len(frames) > 1 else None
        im = torch.tensor(io.picture(Path(scene) / f["file_path"], a, b), device=dev).permute(2, 0, 1)[None].float() / 255
        for y, x in torch.unique(torch.stack([r // 8, c // 8], 1), dim=0).tolist():
            r0, c0 = y * size, x * size
            r1, c1 = min(h, r0 + size), min(w, c0 + size)
            d = sky.directions(w, r0, r1, c0, c1, dev)
            gx, gy, z = project(d @ A)
            g = torch.stack([gx, gy], -1)[None]
            known = F.grid_sample(s, g, align_corners=False)[0, 0]
            z = torch.where((z > 0.1) & (gx.abs() < 0.99) & (gy.abs() < 0.99) & (known > 0.9), z, torch.full_like(z, -1))
            take = z > best[r0:r1, c0:c1]
            if take.any():
                colour = F.grid_sample(im, g, mode="bicubic", align_corners=False)[0].clamp(0, 1)
                if shift is not None:
                    colour = colour + sky.look_up(shift, d)
                who[r0:r1, c0:c1] = torch.where(take, number, who[r0:r1, c0:c1])
                best[r0:r1, c0:c1] = torch.where(take, z, best[r0:r1, c0:c1])
                out[:, r0:r1, c0:c1] = torch.where(take[None], colour, out[:, r0:r1, c0:c1])
    return out, (best > 0)[None].float(), who


class Source:
    """One source ``k`` times smaller: colour times weight, weight, and its sky made soft by some degrees."""

    bad = None                                                 # where it shows a thing instead of the sky, see strangers()

    def __init__(self, p, m, k=CELL):
        self.q, self.c = F.avg_pool2d((p * m)[None], k)[0], F.avg_pool2d(m[None], k)[0]

    def soft(self, degrees):
        both = sky.blur(torch.cat([self.q, self.c]), degrees)
        c = both[3:].clamp(0, 1)
        return both[:3] / c.clamp_min(1e-3) * (c > 1e-3), c


def view(scene, A, f, w, dev):
    """The sky of one picture as a small Source."""
    p, m, _ = paint(scene, A, [f], w // 4, dev, less=4)
    return Source(p, m, CELL // 4)


def tone_of(scene, A, frames, w, dev):
    """The sky of one source without its drawing, as a small Source, or None. Its pictures go over into each other slowly: each one
    counts less towards its edge."""
    S = N = cover = 0
    for f in frames:
        x = view(scene, A, f, w, dev) if f["mark"] else None
        if x is None or not x.c.any():
            continue
        weight = (x.soft(2.0)[1] * 2 - 1).clamp_min(0) + 1e-3 * x.soft(FINE)[1]
        S, N, cover = S + x.soft(FINE)[0] * weight, N + weight, torch.maximum(x.c, cover * torch.ones_like(x.c))
    if not torch.is_tensor(cover):
        return None
    out = Source.__new__(Source)
    out.ground, out.c = S / N.clamp_min(1e-9), cover
    out.q = out.ground * cover
    return out


def strangers(X, lat):
    """Large bright or dark things that one source took for sky, a roof or the cap of a mushroom: there its colour is far from that of most others.
    Takes them out of the sources. With fewer than three sources nobody can tell, and where every source has its own clouds this must not be asked."""
    names, h, w = list(X), *next(iter(X.values())).c.shape[1:]
    T = torch.full((len(X), 3, h, w), float("nan"), device=lat.device)
    for i, n in enumerate(names):
        t, c = X[n].soft(2.0)
        T[i] = torch.where((c > 0.5) & (lat > 3)[None, :, None], t, T[i])
    many = (~torch.isnan(T[:, 0])).sum(0) >= 3
    if not many.any():
        return
    middle = torch.cat([T[:, :, r:r + 32].nanmedian(0).values for r in range(0, h, 32)], 1)
    away = T - middle
    away = (away - away.flatten(2).nanmedian(2).values[:, :, None, None]).abs().mean(1)
    away = torch.where(many[None], away, torch.full_like(away, float("nan")))
    limit = max(0.1, 5 * float(away.nanmedian()))
    r = max(1, round(2 * w / 360))
    out = {}
    for i, n in enumerate(names):
        bad = (torch.nan_to_num(away[i]) > limit).float()
        if bad.any():
            bad = F.max_pool2d(F.pad(bad[None, None], (r, r, 0, 0), mode="circular"), 2 * r + 1, 1, (r, 0))[0]
            out[n] = float((bad * X[n].c).sum() / X[n].c.sum())
            X[n].q, X[n].c, X[n].bad = X[n].q * (1 - bad), X[n].c * (1 - bad), bad
    if out:
        print("not like the sky of the others, so taken out: " + ", ".join(f"{100 * out[n]:.0f} % of {n}" for n in sorted(out, key=out.get)[::-1][:6]))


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
    print("the sources agree about shapes of " + ", ".join(f"{s:g} degrees: {100 * max(0.0, same[s]):.0f} %" for s in known)
          + f"; the tone begins at {at:g} degrees")
    return at


def common_tone(X, tone, area, rounds=6):
    """The mean tone of all sources (3, h, w), how well it is known (1, h, w), and how far each source is from it, of 255. A source that is lighter or browner
    as a whole is first brought to the light of the others, and it counts less towards its edge. Without both the mean would jump where a source begins."""
    own = {}
    for n, x in X.items():
        t, c = x.soft(tone)
        own[n] = t, c, c * (((x.soft(max(tone, SLOW))[1] - 0.5) * 2).clamp(0, 1) + 1e-3)
    def mean(shift):
        S = N = 0
        for n, (t, _, weight) in own.items():
            S, N = S + (t - shift[n]) * weight, N + weight
        return S / N.clamp_min(1e-9)
    shift = {n: torch.zeros(3, 1, 1, device=area.device) for n in own}
    plain = mean(shift)
    off = {n: 255 * float(((t - plain).abs().mean(0) * c[0]).sum() / c.sum()) for n, (t, c, _) in own.items()}
    size = {n: (weight * area).sum() for n, (_, _, weight) in own.items()}
    base = plain
    for _ in range(rounds):
        shift = {n: ((t - base) * weight * area).sum((1, 2), keepdim=True) / size[n].clamp_min(1e-9) for n, (t, _, weight) in own.items()}
        middle = sum(shift[n] * size[n] for n in own) / sum(size.values()).clamp_min(1e-9)
        shift = {n: v - middle for n, v in shift.items()}      # together they keep their light
        base = mean(shift)
    return base, sum(c for _, c, _ in own.values()), off


def fill(x, n, start=0.05):
    """Holes of a soft picture get the mean of what is round them, wider and wider."""
    for degrees in (6, 18, 50, 90):
        have = (n > start).float()
        q = sky.blur(torch.cat([x * have, have]), degrees)
        x = torch.where(n > start, x, q[:-1] / q[-1:].clamp_min(1e-4))
        n = torch.where(n > start, n, (q[-1:] > 0.02).float())
    return x


def points(fine):
    """1 where a fine drawing has a point of light (a star, a lamp), 0 where it has a cloud or nothing."""
    v = fine.mean(0)[None, None]
    k = 2 * max(1, round(0.2 * v.shape[-1] / 360)) + 1
    ground = F.max_pool2d(-F.max_pool2d(-v, k, 1, k // 2), k, 1, k // 2)
    return F.max_pool2d(((v - ground - 0.04) / 0.04).clamp(0, 1), 5, 1, 2)[0]


class Drawing:
    """All that is finer than the tone, put together from one source after the other."""

    def __init__(self, h, w, tone, dev):
        self.scales = [FINE, *[s for s in SCALES if s <= tone]] if tone > FINE else [FINE]
        if self.scales[-1] < tone:
            self.scales.append(tone)
        self.fine = torch.zeros(3, h, w, device=dev)
        self.have, self.even = torch.zeros(1, h, w, device=dev), torch.zeros(1, h, w, device=dev)
        small = (h // CELL, w // CELL)
        self.who = torch.zeros(small, dtype=torch.int32, device=dev)                # which piece gave the drawing, at the small size
        self.sum = [torch.zeros(3, *small, device=dev) for _ in self.scales[1:]]
        self.n = [torch.zeros(1, *small, device=dev) for _ in self.scales[1:]]

    def add(self, fine, m, bands, known, who):
        """``m``: where this source is good. Points of light change the source at a sharp border: a star is whole or not there. The rest of the fine drawing
        fades over FINE degrees, and the soft shapes over their own size (``known``: where the source has any)."""
        c = sky.larger(sky.blur(F.avg_pool2d(m[None], CELL)[0], FINE))
        sharp = m * (c > 0.6) * (1 - self.have)
        slow = m * ((c - 0.5) * 2).clamp(0, 1) * (1 - self.even)
        p = points(fine)
        self.fine += fine * (p * sharp + (1 - p) * slow)
        self.have += sharp
        self.even += slow
        small = F.avg_pool2d(sharp[None], CELL)[0]
        half = CELL // 2
        self.who = torch.where(sharp[0, half::CELL, half::CELL] > 0, who[half::CELL, half::CELL] if who.dim() else who, self.who)
        for i, (s, b) in enumerate(zip(self.scales[1:], bands)):
            weight = sky.blur(small, s) * known[i]
            self.sum[i] += b * weight
            self.n[i] += weight

    def bands(self):
        return [a / n.clamp_min(0.15) for a, n in zip(self.sum, self.n)]


def drawing_of(p, m, scales):
    """What Drawing.add wants to know of a round picture: the fine part, where it is good, the soft shapes and where these are known."""
    x = Source(p, m)
    grounds = [x.soft(s) for s in scales]
    ground = sky.larger(grounds[0][0])
    d = p - ground
    light = ground.max(0, keepdim=True).values
    drop = light - p.max(0, keepdim=True).values
    d = d * torch.where(drop > DROP * light, DROP * light / drop.clamp_min(1e-4), torch.ones_like(drop)) * m
    d = d - sky.larger(Source(d, m).soft(FINE)[0])             # its mean stays 0, or skies with more stars would get another tone
    bands = [a - b for (a, _), (b, _) in zip(grounds, grounds[1:])]
    return d * m, m, bands, [(c * 3).clamp(0, 1) for _, c in grounds[:-1]]


def bodies(fine):
    """Where the moon and the sun of a drawing are, at the small size: round spots of half a degree to four degrees with much more light than the usual star or
    scrap of cloud. These must not be copied to another place."""
    w, h, k = fine.shape[2], fine.shape[1], CELL // 2
    v = F.avg_pool2d(fine[None], k)[0].mean(0).cpu().numpy()
    lab, n = ndimage.label(v > 0.1)
    out = np.zeros((h // CELL, w // CELL), bool)
    if not n:
        return out
    light = ndimage.sum(v, lab, np.arange(1, n + 1))
    usual = np.median(light) if n > 3 else 0
    for i, (a, b) in enumerate(ndimage.find_objects(lab)):
        lat = 90 - (a.start + a.stop) / 2 * k * 360 / w
        high, wide = (a.stop - a.start) * k * 360 / w, (b.stop - b.start) * k * 360 / w * math.cos(math.radians(min(lat, 88)))
        if light[i] > 5 * usual and 0.4 < min(high, wide) and max(high, wide) < min(4, 4 * min(high, wide)):
            out[a.start * k // CELL:a.stop * k // CELL + 1, b.start * k // CELL:b.stop * k // CELL + 1] = True
    return ndimage.binary_dilation(out, iterations=max(1, round(2 * w / CELL / 360)))


def moon_again(have, fine):
    """The sources draw one moon at slightly different places. Where a source has a moon near one that is drawn already (small size, True), it is left out."""
    old, new = bodies(have), bodies(fine)
    if not old.any() or not new.any():
        return np.zeros_like(new)
    near = sky.blur(torch.tensor(old, dtype=torch.float32)[None], 4.0)[0].numpy() > 1e-3
    lab, n = ndimage.label(new)
    again = [i for i in range(1, n + 1) if near[lab == i].any()]
    return np.isin(lab, again) & (lab > 0)


def turned(rng):
    """A turn of the sky: round the vertical, over to one side by 60 degrees at most, and round again."""
    def about(axis, t):
        i, j = [k for k in range(3) if k != axis]
        R = np.eye(3)
        R[i, i] = R[j, j] = math.cos(t)
        R[i, j], R[j, i] = -math.sin(t), math.sin(t)
        return R
    return about(2, rng.uniform(0, 2 * math.pi)) @ about(0, math.radians(rng.uniform(0, 60))) @ about(2, rng.uniform(0, 2 * math.pi))


def open_sky(c, gap):
    """Where the sky is open (1, h, w). Sky between leaves, in gaps narrower than ``gap`` degrees, is left out: its drawing is full of what the leaves left."""
    if not gap:
        return c
    deep = (sky.blur(c, gap / 3) > 0.93).float()               # so far from every edge
    return c * (sky.blur(deep, gap / 3) > 0.07)


def fill_holes(D, area, w, dev, most=10):
    """Puts turned copies of the finished drawing where nobody looked, best such as are like the sky round the gap: as many stars, as much cloud. A narrow gap,
    where a twig was, gets no copy: the soft shapes round it close it."""
    rng, h = np.random.default_rng(0), D.fine.shape[1]
    small = sky.directions(w // CELL, 0, h // CELL, 0, w // CELL, dev)
    lat = torch.rad2deg(torch.asin(small[..., 2].clamp(-1, 1)))
    seen = F.avg_pool2d(D.have[None], CELL)[0]
    good = ((seen > 0.9) & ~torch.tensor(bodies(D.fine), device=dev) & (lat > 10)).float()
    r = max(1, round(NARROW / 2 * w / CELL / 360))
    closed = F.max_pool2d((seen > 0.5).float()[None], 2 * r + 1, 1, r)
    wide = 1 - (-F.max_pool2d(-closed, 2 * r + 1, 1, r))[0]
    allowed = sky.larger(wide) > 0.5
    fine, bands = D.fine.clone(), D.bands()
    turns = [torch.tensor(turned(rng), dtype=torch.float32, device=dev) for _ in range(120)]
    busy = F.avg_pool2d((fine ** 2).mean(0)[None, None], CELL)[0] + sum((b ** 2).mean(0, keepdim=True) for b in bands)
    known = sky.blur(seen, 4.0)
    busy = (sky.blur(busy * seen, 4.0) / known.clamp_min(1e-3)).clamp_min(1e-9).log2() / 2         # how strong the drawing is, in doublings
    round_it = sky.blur(busy * (known > 0.5), SLOW) / sky.blur((known > 0.5).float(), SLOW).clamp_min(1e-3)
    round_it = fill(round_it, sky.blur((known > 0.5).float(), SLOW))
    unlike = [(sky.look_up(busy, small @ R) - round_it).abs() for R in turns]
    for turn in range(most):
        hole = (F.avg_pool2d(D.have[None], CELL)[0] < 0.5) & (wide > 0.5) & (lat > 4)
        fits = [(sky.look_up(good, small @ R) > 0.9) * hole * area / area.sum() for R in turns]
        gain = [float(x.sum()) for x in fits]
        i = int(np.argmax([g * 2 ** (-3 * float((x * u).sum()) / max(g, 1e-9)) for g, x, u in zip(gain, fits, unlike)]))
        if gain[i] < LEAST:
            break
        R = turns[i]
        parts = []
        for r in range(0, h, 256):
            d = sky.directions(w, r, min(h, r + 256), 0, w, dev) @ R
            parts.append(torch.cat([sky.look_up(fine, d, mode="bicubic"), (sky.look_up(good, d) > 0.9).float()]))
        x = torch.cat(parts, 1)
        D.add(x[:3], x[3:] * allowed, [sky.look_up(b, small @ R) for b in bands], [sky.look_up(good, small @ R)] * len(bands),
              torch.tensor(1_000_000 + turn, dtype=torch.int32, device=dev))


def borders(x, who, lat):
    """How much the mean tone jumps where one piece of the drawing ends and the next begins, of 255: (middle, one in ten is larger), and the same at places
    with no border, because a sky is never quite even. ``x``: the picture at the small size (3, h, w), ``who``: the number of the piece."""
    n = max(2, round(1.4 * x.shape[2] / 360))                  # 1.4 degrees on both sides
    x, who = x[:, (lat > 12) & (lat < 80)], who[(lat > 12) & (lat < 80)]

    def jumps(label, real):
        out = []
        for y, a, b in ((x, label, real), (x.transpose(1, 2), label.T, real.T)):
            def run(t, i):
                return t[..., i:t.shape[-1] - 2 * n + 1 + i]
            same = torch.ones_like(run(a, 0), dtype=torch.bool)
            for i in range(1, n):
                same &= (run(a, i) == run(a, 0)) & (run(a, n + i) == run(a, n))
            edge = same & (run(a, 0) != run(a, n)) & (run(a, 0) > 0) & (run(a, n) > 0)
            if b is not a:                                     # a made-up border must not lie on a real one
                for i in range(1, 2 * n):
                    edge &= run(b, i) == run(b, 0)
            left, right = (sum(run(y, k + i) for i in range(n)) / n for k in (0, n))
            out.append((left - right).abs().mean(0)[edge])
        v = torch.cat(out) * 255
        return (float(v.median()), float(v.quantile(0.9))) if len(v) > 50 else (0.0, 0.0)
    made_up = [jumps(torch.roll(who, int(k * x.shape[2]), 1), who) for k in (0.05, 0.11, 0.17)]
    return jumps(who, who), tuple(np.mean(made_up, 0))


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
        x = tone_of(scene, A, g, w, dev)
        if x is not None and float((x.c > 0.5).float().mean()) > LEAST / 4:
            X[n] = x
    if not X:
        io.die("no picture has sky higher than 12 degrees under the horizon: this scene needs no sky step")
    h, small_h, small_w = sky.rows(w), sky.rows(w) // CELL, w // CELL
    lat = sky.heights(small_w, small_h, dev)
    area = torch.cos(torch.deg2rad(lat))[:, None].expand(-1, small_w)
    if tone is None:
        tone = where_tone_begins(agreement(X.values(), area, (lat > 10)[:, None])) if len(X) > 1 else 8.0
    if tone <= SAME:
        strangers(X, lat)
    base, N, off = common_tone(X, tone, area)
    print(f"{len(X)} sources with sky; their tone is {np.median(list(off.values())):.1f} of 255 away from the mean (middle one), most "
          + ", ".join(f"{n} ({off[n]:.0f})" for n in sorted(off, key=off.get)[::-1][:3]))
    base = fill(base, N)

    D = Drawing(h, w, tone, dev)
    gap = GAP if sum(float((open_sky(x.c, GAP) * area).sum()) for x in X.values()) > 0.5 * sum(float((x.c * area).sum()) for x in X.values()) else 0.0
    whole = set(first) or {next((n for n in X if n.startswith("photo ") and n not in leave), "")}              # their moon may stand between leaves
    left = {n: ((x.soft(FINE)[1] > 0.6) & (open_sky(x.c, 0 if n in whole else gap) > 0.5)).cpu() for n, x in X.items() if n not in leave}
    order, seen = [], torch.zeros(1, small_h, small_w, dtype=torch.bool)
    weight = (area / area.sum()).cpu()
    order_of = [*first, *(n for n in left if n.startswith("photo ") and n not in first)]
    while left:
        def rank(n):
            return -order_of.index(n) if n in order_of else float((left[n] & ~seen).float().mul(weight).sum()) - len(order_of)
        n = max(left, key=rank)
        mask = left.pop(n)
        gain = float((mask & ~seen).float().mul(weight).sum())
        if n in order_of and gain < LEAST / 10:
            continue
        if n not in order_of and gain < LEAST:
            break
        p, m, who = paint(scene, A, groups[n], w, dev, ground=X[n].ground)
        if X[n].bad is not None:
            m = m * (sky.larger(X[n].bad) < 0.5)
        if n not in whole:
            m = m * (sky.larger(open_sky(F.avg_pool2d(m[None], CELL)[0], gap)) > 0.5)
        fine, m, bands, known = drawing_of(p, m, D.scales)
        if order:
            m = m * (1 - sky.larger(torch.tensor(moon_again(D.fine, fine), device=dev)[None].float()))
        D.add(fine, m, bands, known, who + 1000 * (len(order) + 1))
        del p, m, who
        seen |= mask
        order.append(f"{n} ({100 * gain:.1f} %)")
    hole = float(((lat > 4)[:, None] * (F.avg_pool2d(D.have[None], CELL)[0, 0] < 0.5) * area).sum() / ((lat > 4)[:, None] * area).sum())
    print("the drawing comes from: " + ", ".join(order))
    print(f"nobody looked at {100 * hole:.0f} % of the sky" + ("; turned pieces of the same sky go there" if hole > LEAST else ""))
    if hole > LEAST and order:
        fill_holes(D, area, w, dev)
    full = D.fine
    for b in D.bands():
        full = full + sky.larger(b)
    x = with_horizon(sky.larger(base), full, w, dev)
    real, none = borders(F.avg_pool2d(x[None], CELL)[0], D.who, lat)
    print(f"where one piece ends the tone jumps by {real[0]:.1f} of 255 (one in ten: {real[1]:.1f}); "
          f"where nothing ends it changes by {none[0]:.1f} ({none[1]:.1f})")
    return x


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
    fine = max(np.median([f["fl_x"] for f in frames if f["walk"] == own] or [0]) for own in (True, False))
    w = a.w or int(np.clip(2 * math.pi * 1.3 * fine, 2048, 8192))
    w = max(1, w // sky.WHOLE) * sky.WHOLE
    x = make(a.scene, frames, lev["A"], w, a.first, a.leave, a.tone, sky.device())
    sky.save_round(a.out, x)
    print(f"written: {a.out}, {w} x {w // 2}. Look at it before the next step: one moon, no twigs, no borders")
    return 0


if __name__ == "__main__":
    sys.exit(main())
