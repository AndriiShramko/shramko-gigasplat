#!/usr/bin/env python3
"""Is the new scene better than the one before? One command after every training: BETTER, WORSE, MIXED or SAME, for the whole scene and by kind of place.

  python scripts/scene/score.py NEW.ply --was OLD.ply --scene SCENE [--note "what was changed"] [--was-scene FOLDER] [--out score]
  python scripts/scene/score.py --margin-from RUN1.ply RUN2.ply --scene SCENE      how much two trainings differ that differ only in their lot (once for a scene)
  python scripts/scene/score.py --prove NEW.ply --scene SCENE                      does the test see on YOUR scene what it must see?
  python scripts/scene/score.py --table                                            all comparisons so far

SCENE is the folder with transforms.json, the pictures and a depth for each of them. The pictures of two sorts are looked at:
  test pictures   transforms_kept_out.json: no training has seen them (atlas_to_scene.py --keep-out writes it). They say what a visitor sees.
  older ones      a fixed lot from transforms.json (--older 60). They say whether something that was good got lost.
A picture that only one of the two scenes was trained on is unfair and stays out; the program names it. --was-scene is the folder the old scene was trained
from, when it is another one; the same camera means the same picture.

The numbers, each with a meaning of its own:
  dB, LPIPS, tint   likeness (LPIPS: needs the package lpips; tint: how far the mean colour is off)
  lines             the fine drawing of the picture that the scene really has. A blurred scene loses here, and noise gains nothing
  haze              light from splats that stand before the surface the picture shows
  holes             light from behind that surface, or from nowhere
  flicker           the part of the fine drawing that does not travel with the surface when the camera moves a small step
  places            every picture is cut into 16 x 9 pieces: in how many pictures did pieces break (a hole, wrong colours), in how many did they heal? One broken
                    place drowns in a mean and is still the first thing a visitor sees
  noise             fine drawing that the picture does not have; shown, not judged

The word: the two scenes are compared picture by picture, and how sure the difference is comes from these pairs themselves. A kind of place is WORSE when
the whole interval (99 of 100 draws) lies on the wrong side by more than the margin, or when places broke in more pictures than chance explains. Less flicker
and fewer holes are no gain where fine drawing was lost: larger, blurred splats buy both, and a blurred scene never wins. The scene is BETTER only when nothing is WORSE; MIXED means that something
was paid for the gain: look at the sheet. Kinds of place: "place" of a frame, or --places FILE.json {picture: kind}; without them the program parts
the pictures into areas by where the cameras stand.

Out (folder --out): NEW_vs_OLD.txt, NEW_vs_OLD.jpg (the 6 pictures that lost most and the 6 that won most: picture | before | after), history.jsonl, history.md.
Exit code 0: BETTER or SAME; 1: WORSE or MIXED (--prove: something was not seen); 2: wrong input.

With an NVIDIA card and gsplat the pictures are drawn at --width 1280. When the card is too small for that, both scenes are drawn at half of it, and so on.
Without a card a plain program on the processor draws them 320 wide and takes only 24 test pictures and 24 older ones: good for likeness, haze and holes, but the
finest drawing cannot be seen at this size. The program says what it left out.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import scene_io as io  # noqa: E402

HARM = dict(db=-1, lpips=1, tint=1, lines=-1, noise=1, haze=1, holes=1, flicker=1)                # +1: more of it is worse
GROUPS = dict(likeness=("db", "lpips", "tint"), sharpness=("lines",), haze=("haze",), holes=("holes",), steadiness=("flicker",))
MARGIN = dict(db=0.5, lpips=0.015, tint=0.01, lines=0.025, noise=0.05, haze=0.015, holes=0.01, flicker=0.02, places=0.01)
# of ONE picture; over n pictures it is smaller by the root of n. Used until --margin-from has measured your own. places: the share of the pictures that break by chance
FRONT, BACK = 0.88, 1.15                                       # a splat stands before the surface, or behind it: share of the distance
FAR = 6.0                                                      # surfaces farther than so many times the middle depth of the picture say nothing about haze and holes
STEP = 8 / 1280                                                # the small step of the camera moves the middle of the picture by this share of its width
PIECES = (9, 16)                                               # rows and columns of the pieces of a picture
HOLE, SEEN, PALE = 0.15, 0.015, 0.06                           # a piece is broken when its colours are so much farther off (PALE), or when so much more
#                                                                light comes through it (HOLE) and the colours show it as well (SEEN)
FEW = 4                                                        # fewer pairs than this are no verdict
T99 = (0, 63.7, 9.92, 5.84, 4.60, 4.03, 3.71, 3.50, 3.36, 3.25, 3.17, 3.11, 3.05, 3.01, 2.98, 2.95, 2.92, 2.90, 2.88, 2.86, 2.85)      # Student, by pairs less one
VERSION = 1                                                    # counted up when a number changes its meaning: numbers kept from before are measured again


# ------------------------------------------------------------------ the scenes

class Scene:
    """The splats of a file as tensors: x, q (w first), size, solid, rgb; sh when the colours depend on the side."""

    def __init__(self, path, device):
        from gigasplat.geometry.ply import read_ply
        if not Path(path).is_file():
            io.die(f"{path} does not exist")
        try:
            s = read_ply(path)
        except ValueError as e:
            io.die(f"{path}: {e}")
        if not len(s):
            io.die(f"{path} has no splats")
        put = lambda a: torch.tensor(np.ascontiguousarray(a), dtype=torch.float32, device=device)  # noqa: E731
        self.x, self.q, self.size, self.solid = put(s.pos), F.normalize(put(s.quat), dim=1), put(s.log_scale).exp(), put(s.logit_opacity).sigmoid()
        self.rgb, self.degree = (put(s.f_dc) * 0.28209479177387814 + 0.5).clamp_min(0), s.sh_degree
        if self.degree:
            self.sh = put(np.concatenate([s.f_dc[:, None], s.f_rest.reshape(len(s), 3, -1).transpose(0, 2, 1)], 1))

    def but(self, **changes):
        """The same scene with something changed; what is not named is shared, not copied."""
        s = Scene.__new__(Scene)
        s.__dict__.update({**self.__dict__, **changes})
        return s


def camera(M, device):
    V = np.eye(4)
    V[:3, :3] = (M[:3, :3] * [1, -1, -1]).T                    # gsplat wants the axes right, down, ahead
    V[:3, 3] = -V[:3, :3] @ M[:3, 3]
    return torch.tensor(V, dtype=torch.float32, device=device)


def by_card(s, P, M, extra):
    """(colours, the light of each column of ``extra``, how much is covered), drawn by gsplat."""
    from gsplat import rasterization
    k = P["k"]
    V, K = camera(M, s.x.device)[None], torch.tensor([[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1]], dtype=torch.float32, device=s.x.device)[None]
    draw = lambda c, deg: rasterization(s.x, s.q, s.size, s.solid, c, V, K, P["w"], P["h"], sh_degree=deg, near_plane=P["near"], far_plane=1e10, packed=True)  # noqa: E731
    if s.degree:
        rgb = draw(s.sh, s.degree)[0][0]
        c, a, _ = draw(extra, None)
        return rgb, c[0], a[0, ..., 0]
    c, a, _ = draw(torch.cat([s.rgb, extra], 1), None)
    return c[0][..., :3], c[0][..., 3:], a[0, ..., 0]


def no_card():
    """Why the card cannot draw; "" when it can. One splat is drawn: gsplat may be there and still not start."""
    if not torch.cuda.is_available():
        return "torch sees no NVIDIA card"
    try:
        s = Scene.__new__(Scene)
        s.x, s.q, s.size, s.solid, s.rgb = (torch.tensor([a], device="cuda") for a in ([0, 0, -1.0], [1.0, 0, 0, 0], [0.1] * 3, 0.9, [1.0] * 3))
        s.degree = 0
        by_card(s, dict(w=16, h=16, k=[16.0, 16.0, 8.0, 8.0], near=0.01), np.eye(4), torch.ones(1, 1, device="cuda"))
        return ""
    except Exception as e:                                     # noqa: BLE001  whatever it is, the processor can go on
        return f"gsplat does not draw ({type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}); scripts/scene/check_tools.py says what is missing"


def by_processor(s, P, M, extra, band=24, at_once=4_000_000):
    """The same without a card, for small pictures: every splat as a bell curve on its pixels, laid over each other from the nearest to the farthest.
    Colours that depend on the side are taken without that part."""
    w, h, k = P["w"], P["h"], P["k"]
    V = camera(M, s.x.device)
    p = s.x @ V[:3, :3].T + V[:3, 3]
    z = p[:, 2]
    reach = 3 * s.size.max(1).values
    n = torch.nonzero((z > P["near"]) & (z > 0.3 * reach) & ((p[:, 0].abs() - reach) * k[0] < z * max(k[2], w - k[2])) & ((p[:, 1].abs() - reach) * k[1] < z * max(k[3], h - k[3]))
                      & (s.solid > 0.004))[:, 0]
    n = n[z[n].argsort()]                                      # from here on a smaller number is nearer
    values = torch.cat([s.rgb[n], extra[n]], 1)
    out, cover = torch.zeros(h * w, values.shape[1]), torch.zeros(h * w)
    if len(n):
        p, z, solid = p[n], z[n], s.solid[n]
        a, b, c, d = s.q[n].unbind(1)
        R = torch.stack([1 - 2 * (c * c + d * d), 2 * (b * c - a * d), 2 * (b * d + a * c), 2 * (b * c + a * d), 1 - 2 * (b * b + d * d), 2 * (c * d - a * b),
                         2 * (b * d - a * c), 2 * (c * d + a * b), 1 - 2 * (b * b + c * c)], 1).view(-1, 3, 3)
        A = V[:3, :3] @ (R * s.size[n][:, None, :])            # half axes in the camera, one per column
        u, v = p[:, 0] / z, p[:, 1] / z
        U, W = k[0] * (A[:, 0] - u[:, None] * A[:, 2]) / z[:, None], k[1] * (A[:, 1] - v[:, None] * A[:, 2]) / z[:, None]
        aa, bb, cc = (U * U).sum(1) + 0.3, (U * W).sum(1), (W * W).sum(1) + 0.3        # 0.3: the width of a pixel, as gsplat adds it
        det = aa * cc - bb * bb
        u, v = k[0] * u + k[2], k[1] * v + k[3]
        ru, rv = 3 * aa.sqrt(), 3 * cc.sqrt()
        for top in range(0, h, band):
            end, bits = min(h, top + band), []
            y0, y1 = (v - rv).ceil().clamp(top, end).int(), (v + rv).floor().clamp(top - 1, end - 1).int() + 1
            x0, x1 = (u - ru).ceil().clamp(0, w).int(), (u + ru).floor().clamp(-1, w - 1).int() + 1
            m = torch.nonzero((y1 > y0) & (x1 > x0))[:, 0]
            many = ((y1 - y0) * (x1 - x0))[m].long()
            for part in torch.split(m, max(1, int(len(m) * at_once / max(int(many.sum()), at_once)))) if len(m) else ():
                wide, tall = (x1 - x0)[part].long(), (y1 - y0)[part].long()
                i = torch.repeat_interleave(part, wide * tall)
                first = torch.cumsum(wide * tall, 0) - wide * tall
                j = torch.arange(len(i)) - torch.repeat_interleave(first, wide * tall)
                ww = torch.repeat_interleave(wide, wide * tall)
                px, py = x0[i] + j % ww, y0[i] + j // ww
                dx, dy = px + 0.5 - u[i], py + 0.5 - v[i]
                t = solid[i] * torch.exp(-0.5 * (cc[i] * dx * dx - 2 * bb[i] * dx * dy + aa[i] * dy * dy) / det[i])
                ok = t > 1 / 512
                bits.append(((py[ok] * w + px[ok]).long(), i[ok], t[ok].clamp_max(0.9999)))
            if not bits:
                continue
            at, i, t = (torch.cat(q) for q in zip(*bits))
            o = (at * len(n) + i).argsort()
            at, i, t = at[o], i[o], t[o].double()
            left = torch.log1p(-t)
            behind = torch.cumsum(left, 0) - left              # light that is left before each bit, still over all pixels
            new = torch.ones(len(at), dtype=torch.bool)
            new[1:] = at[1:] != at[:-1]
            behind = behind - behind[new][torch.cumsum(new, 0) - 1]
            light = (torch.exp(behind) * t).float()
            out.index_add_(0, at, light[:, None] * values[i])
            cover.index_add_(0, at, light)
    out = out.view(h, w, -1)
    return out[..., :3], out[..., 3:], cover.view(h, w)


# ------------------------------------------------------------------ what one picture says about one scene

def read(f, scene, step, width):
    """One picture from the disk at the small size: colours, mask, depth, camera."""
    w, h, k = io.small(f, width)
    y = io.picture(scene / f["file_path"], w, h)
    z = io.pick(io.read_depth(scene / f["depth_file_path"], step), w, h) if f.get("depth_file_path") and (scene / f["depth_file_path"]).is_file() else np.zeros((h, w), np.float32)
    m = io.pick(np.asarray(Image.open(scene / f["mask_path"]).convert("L")), w, h) > 127 if f.get("mask_path") else np.ones((h, w), bool)
    known = z[z > 0]
    return dict(name=f["name"], y=torch.from_numpy(np.array(y)), m=torch.from_numpy(np.array(m)), z=torch.from_numpy(z.copy()), M=f["M"], k=[float(a) for a in k], w=w, h=h,
                middle=float(np.median(known)) if len(known) else 0.0, near=0.01 * float(np.median(known)) if len(known) else 1e-3)


def fine(q):
    """The fine drawing: what is left of a picture without its mean over 9 x 9 pixels."""
    return q - F.avg_pool2d(F.pad(q, (4, 4, 4, 4), mode="reflect"), 9, 1)


def around(z, r):
    """The nearest and the farthest known depth within r pixels."""
    far = F.max_pool2d(z, 2 * r + 1, 1, r)
    return -F.max_pool2d(-torch.where(z > 0, z, torch.full_like(z, 1e9)), 2 * r + 1, 1, r), far


def sides(s, P, lo, hi):
    """For every splat: does its middle stand before the surface of the picture, or behind it? (n, 2) of 0 and 1"""
    V, k, w, h = camera(P["M"], s.x.device), P["k"], P["w"], P["h"]
    p = s.x @ V[:3, :3].T + V[:3, 3]
    z = p[:, 2]
    e = z.clamp_min(1e-6)
    u, v = (k[0] * p[:, 0] / e + k[2]).floor().clamp(-1, w), (k[1] * p[:, 1] / e + k[3]).floor().clamp(-1, h)
    i = torch.nonzero((z > P["near"]) & (u >= 0) & (v >= 0) & (u < w) & (v < h))[:, 0]
    j = v[i].long() * w + u[i].long()
    out = torch.zeros(len(z), 2, device=z.device)
    out[i, 0] = ((z[i] < FRONT * lo.reshape(-1)[j]) & (hi.reshape(-1)[j] > 0)).float()
    out[i, 1] = ((z[i] > BACK * hi.reshape(-1)[j]) & (hi.reshape(-1)[j] > 0)).float()
    return out


@torch.no_grad()
def look(s, P, draw, lpips=None):
    """(all numbers of one picture, the drawing 3 x h x w)"""
    dev, w, h = s.x.device, P["w"], P["h"]
    y, m, z = P["y"].to(dev).permute(2, 0, 1)[None].float() / 255, P["m"].to(dev), P["z"].to(dev)
    if not m.any():
        return {}, None
    zz = z[None, None]
    lo, hi = around(zz, 1)
    x, light, cover = draw(s, P, P["M"], sides(s, P, lo[0, 0], hi[0, 0]))
    x = x.permute(2, 0, 1)[None].clamp(0, 1)
    y = torch.where(m, y, x)                                   # where the picture has no word, the scene is taken as right
    n = m.sum()
    r = dict(db=float(-10 * torch.log10((((x - y) ** 2).sum() / n / 3).clamp_min(1e-9))), tint=float(((x - y).sum((0, 2, 3)) / n).abs().mean()))
    if lpips is not None:
        r["lpips"] = float(lpips(x * 2 - 1, y * 2 - 1))
    small = lambda q: F.adaptive_avg_pool2d(q, PIECES)[0, 0]  # noqa: E731
    pale = small((F.avg_pool2d(x, 5, 1, 2) - F.avg_pool2d(y, 5, 1, 2)).abs().mean(1, keepdim=True))
    through, known = torch.zeros(PIECES), torch.zeros(PIECES)
    whole = (F.avg_pool2d(m[None, None].float(), 9, 1, 4) > 0.999 * F.avg_pool2d(torch.ones_like(zz), 9, 1, 4)).float()
    A, B = fine(x.mean(1, keepdim=True)) * whole, fine(y.mean(1, keepdim=True)) * whole
    aa, ab, bb = (A * A).sum(), (A * B).sum(), (B * B).sum()
    if bb > 1e-6 * n:                                          # a picture without any drawing (open sky, a white wall) says nothing here
        r["lines"], r["noise"] = float(ab / bb), float((aa / bb - (ab / bb) ** 2).clamp_min(0).sqrt())
    ok = (z > 0) & (z < FAR * P["middle"]) & m
    if ok.sum() > 0.05 * w * h:
        r["haze"], r["holes"] = float(light[..., 0][ok].mean()), float((light[..., 1] + 1 - cover)[ok].mean())
        o = ok[None, None].float()
        known = small(o).cpu()
        through = small((light[..., 1] + 1 - cover)[None, None] * o).cpu() / known.clamp_min(1e-6)
        step = STEP * w * P["middle"] / P["k"][0]              # to the right: in the second drawing a pixel of depth z stands fx * step / z farther to the left
        M = P["M"].copy()
        M[:3, 3] += M[:3, 0] * step
        x2 = draw(s, P, M, torch.zeros(len(s.x), 1, device=dev))[0].permute(2, 0, 1)[None].clamp(0, 1)
        u = torch.arange(w, device=dev)[None] + 0.5 - P["k"][0] * step / z.clamp_min(1e-6)
        v = torch.arange(h, device=dev)[:, None].expand(h, w) + 0.5
        back = F.grid_sample(x2, torch.stack([u * 2 / w - 1, v * 2 / h - 1], -1)[None], mode="bicubic", align_corners=False)
        lo, hi = around(zz, max(2, round(6 * w / 1280)))       # not at the rim of a thing: what the step uncovers there is no fault of the scene
        g = ((hi < 1.15 * lo) & ok & (u > 6) & (u < w - 6)).float()
        A, B = fine(x.mean(1, keepdim=True)) * g, fine(back.mean(1, keepdim=True)) * g
        if g.sum() > 0.05 * w * h and (A * A).sum() > 1e-6 * g.sum():
            r["flicker"] = float(1 - (A * B).sum() / ((A * A).sum() * (B * B).sum()).clamp_min(1e-12).sqrt())
    r = {a: round(b, 5) for a, b in r.items()}
    r["pieces"] = [[round(float(a), 3) if b > 0.3 else -1 for a, b in zip(through.reshape(-1), known.reshape(-1))], [round(float(a), 3) for a in pale.reshape(-1)]]
    return r, x[0]


# ------------------------------------------------------------------ from the numbers to a word

def interval(d, draws=4000):
    """(mean, low, high) of the differences: 99 of 100 means of pictures drawn again by lot; with few pictures as much wider as Student's rule says."""
    d = np.asarray(d, float)
    n, c = len(d), float(np.mean(d))
    lo, hi = np.quantile(d[np.random.default_rng(1).integers(0, n, (draws, n))].mean(1), (0.005, 0.995))
    wide = (T99[n - 1] / 2.576 if n <= len(T99) else 1.0) * math.sqrt(n / (n - 1))
    return c, c + (lo - c) * wide, c + (hi - c) * wide


def cell(new, was, names, k, margin):
    """One number over the pictures ``names``, or None when there are too few of them."""
    pairs = [(new[n][k], was[n][k]) for n in names if k in new.get(n, {}) and k in was.get(n, {})]
    if len(pairs) < FEW:
        return None
    a, b = np.array(pairs).T
    c, lo, hi = interval(a - b)
    worst, best = (lo, hi) if HARM[k] > 0 else (-hi, -lo)      # both as harm: the least and the most of it
    m = margin[k] / math.sqrt(len(pairs))
    word = "WORSE" if worst > m else "BETTER" if best < -m else "SAME"
    return dict(n=len(pairs), was=round(float(b.mean()), 4), new=round(float(a.mean()), 4), d=round(c, 4), lo=round(lo, 4), hi=round(hi, 4), word=word,
                margins=round(HARM[k] * c / max(m, 1e-6), 1))


def pieces(new, was):
    """([pieces that broke], [pieces that healed]) of one picture, counted along the rows."""
    if not ("pieces" in new and "pieces" in was):
        return [], []
    (hn, en), (hw, ew) = new["pieces"], was["pieces"]
    return tuple([i for i in range(len(en)) if s * (en[i] - ew[i]) > PALE or (min(hn[i], hw[i]) >= 0 and s * (hn[i] - hw[i]) > HOLE and s * (en[i] - ew[i]) > SEEN)] for s in (1, -1))


def by_chance(k, expected):
    """How likely k or more are when so many are expected (Poisson)."""
    if k < 1:
        return 1.0
    p = total = math.exp(-expected)
    for i in range(1, k):
        p *= expected / i
        total += p
    return max(0.0, 1 - total)


def places_of(new, was, names, rate):
    """The pictures in which at least two pieces more broke than healed, and those in which two more healed. WORSE: chance gives so many broken ones in less than 2 of
    100 cases, when as many are expected as healed here (with the chance on top), or as two trainings that differ only in their lot break (``rate``: of one picture)."""
    both = {n: pieces(new.get(n, {}), was.get(n, {})) for n in names}
    broke, healed = ([n for n in names if s * (len(both[n][0]) - len(both[n][1])) > 1] for s in (1, -1))
    expected = lambda other: max(rate * len(names), len(other) + math.sqrt(len(other)), 0.5)  # noqa: E731
    return dict(broke=broke, healed=healed, word="WORSE" if by_chance(len(broke), expected(healed)) < 0.02 else "BETTER" if by_chance(len(healed), expected(broke)) < 0.02 else "SAME")


def one_word(words):
    words = set(words)
    return "MIXED" if {"WORSE", "BETTER"} <= words or "MIXED" in words else "WORSE" if "WORSE" in words else "BETTER" if "BETTER" in words else "SAME"


def compare(new, was, places, margin):
    """new, was: picture -> its numbers; places: picture -> kind of place, only pictures that are fair to both scenes."""
    kinds = {k: [n for n in places if places[n] == k] for k in sorted(set(places.values()))}
    kinds["whole scene"] = list(places)
    out = {}
    for k, names in kinds.items():
        cells = {m: c for m in HARM if (c := cell(new, was, names, m, margin))}
        groups = {g: ("WORSE" if "WORSE" in w else "BETTER" if "BETTER" in w else "SAME") for g, ms in GROUPS.items() if (w := [cells[m]["word"] for m in ms if m in cells])}
        p = places_of(new, was, names, margin["places"])
        if groups:
            groups["places"] = p["word"]
        if groups.get("sharpness") == "WORSE":                 # larger, blurred splats flicker less and close holes: that is no gain
            groups.update({g: "SAME" for g in ("steadiness", "holes", "places") if groups.get(g) == "BETTER"})
        out[k] = dict(pictures=len(names), cells=cells, groups=groups, broke=p["broke"], healed=p["healed"], word=one_word(groups.values()) if groups else "TOO FEW")
    bad, good = ([(k, g) for k, o in out.items() for g, w in o["groups"].items() if w == word] for word in ("WORSE", "BETTER"))
    first = sorted(((c["margins"], k, m, c["d"]) for k, o in out.items() for m, c in o["cells"].items() if m != "noise" and c["word"] == "WORSE"), reverse=True)
    word = "TOO FEW" if not out["whole scene"]["cells"] else "MIXED" if bad and good else "WORSE" if bad else "BETTER" if good else "SAME"
    return dict(word=word, kinds=out, worse=bad, better=good, first=[dict(kind=k, number=m, margins=s, d=d) for s, k, m, d in first[:6]])


def harm(new, was, names, margin):
    """How much worse every single picture is: the mean of the groups, each in margins of 25 pictures, none of them more than 20; and the pieces that broke."""
    out = {}
    for n in names:
        g = [np.mean([HARM[m] * (new[n][m] - was[n][m]) / max(margin[m] / 5, 1e-6) for m in ms if m in new[n] and m in was[n]] or [0]) for ms in GROUPS.values()]
        broke, healed = pieces(new[n], was[n])
        out[n] = float(np.clip(g, -20, 20).mean() + np.clip(len(broke) - len(healed), -20, 20))
    return out


# ------------------------------------------------------------------ which pictures

def key(f):
    """The same camera is the same picture, whatever its file is called."""
    return np.round(f["M"], 4).tobytes(), round(float(f["fl_x"]) / float(f["w"]), 4)


def short(name):
    return name.rsplit("/", 1)[-1]


def with_names(frames):
    return [{**f, "name": Path(f["file_path"]).with_suffix("").as_posix()} for f in frames]


def areas(frames, most=6, least=10):
    """Without names of places: the cameras are parted in two at the middle of the longest side, again and again, while an area keeps ``least`` of them."""
    eye = np.array([f["M"][:3, 3] for f in frames])
    parts = [np.arange(len(frames))]
    while len(parts) < most:
        size = lambda i: float(np.ptp(eye[i], 0).max()) if len(i) >= 2 * least else -1.0  # noqa: E731
        i = max(parts, key=size)
        if size(i) <= 0:
            break
        i = i[np.argsort(eye[i][:, np.ptp(eye[i], 0).argmax()], kind="stable")]
        parts = [p for p in parts if set(p) != set(i)] + [i[:len(i) // 2], i[len(i) // 2:]]
    out = {}
    for a, i in enumerate(sorted(parts, key=lambda i: tuple(eye[i].mean(0))), 1):
        for j in i:
            out[frames[j]["name"]] = f"area {a} round ({', '.join(f'{c:.3g}' for c in eye[i].mean(0))})"
    return out


def choose(scene, older, tests, places):
    """The pictures of the test: all that were kept out (at most ``tests``) and a fixed lot of ``older`` ones with depth; each with its kind of place."""
    lot = lambda fs, n: sorted(sorted(fs, key=lambda f: hashlib.sha256(f["name"].encode()).hexdigest())[:n], key=lambda f: f["name"])  # noqa: E731
    seen, held, old = set(), [], []
    if (scene / "transforms_kept_out.json").is_file():
        for f in with_names(io.frames_of(scene, "transforms_kept_out.json")):
            if key(f) not in seen:
                seen.add(key(f))
                held.append({**f, "part": "test"})
    for f in with_names(io.frames_of(scene)):
        if key(f) not in seen and f.get("depth_file_path"):
            seen.add(key(f))
            old.append({**f, "part": "older"})
    out = lot(held, tests) + lot(old, older)
    kinds = {n if Path(n).suffix == "" else Path(n).with_suffix("").as_posix(): k for n, k in (io.read_json(places) if places else {}).items()}
    named = {f["name"]: kinds.get(f["name"]) or f.get("place") for f in out}
    if not any(named.values()):
        named = areas(out)
    return [{**f, "place": str(named[f["name"]] or "no kind given")} for f in out]


def fair(frames, new, was):
    """(names of the pictures both scenes can be judged on, {why not: names}). new, was: keys of the pictures each scene was trained on."""
    good, left = [], {}
    for f in frames:
        a, b = key(f) in new, key(f) in was
        if a == b:
            good.append(f["name"])
        else:
            left.setdefault("only the new scene was trained on them" if a else "only the old scene was trained on them", []).append(f["name"])
    return good, left


# ------------------------------------------------------------------ measuring

class Gauge:
    """Draws and measures. ``width`` goes down by half when the card is too small, and then holds for every scene."""

    def __init__(self, scene, frames, width, processor=False, step=None, say=print):
        self.scene, self.frames, self.say = scene, frames, say
        self.step = step or io.notes_of(scene).get("depth_step", io.DEPTH_STEP)
        self.device, self.draw, self.lpips = "cpu", by_processor, None
        why = "--processor" if processor else no_card()
        if not why:
            self.device, self.draw = "cuda", by_card
        self.width = width or (1280 if self.device == "cuda" else 320)
        if self.device == "cpu":
            say(f"no card is used: {why}. Left out: finest drawing, for the pictures are drawn only {self.width} wide")
        try:
            import lpips
            self.lpips = lpips.LPIPS(net="vgg", verbose=False).to(self.device).requires_grad_(False)
        except ImportError:
            say("left out: LPIPS (the package lpips is not installed; pip install lpips). dB and the lines are judged")

    def scenes(self, *paths):
        """The numbers of several scenes, all at one width. -> [(name -> numbers, name -> drawing 640 wide, splats)]"""
        while True:
            try:
                return [self.one(Scene(p, self.device), Path(p).stem) for p in paths]
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if self.width < 300:
                    io.die("the card is too small for this scene; try --processor")
                self.width //= 2
                self.say(f"the card is too small: every scene is drawn {self.width} wide")

    def one(self, s, title=""):
        t0, numbers, pictures = time.time(), {}, {}
        with ThreadPoolExecutor(8) as pool:
            for i in range(0, len(self.frames), 16):
                for P in pool.map(lambda f: read(f, self.scene, self.step, self.width), self.frames[i:i + 16]):
                    r, x = look(s, P, self.draw, self.lpips)
                    numbers[P["name"]] = r
                    if x is not None:
                        pictures[P["name"]] = (F.interpolate(x[None], (max(1, round(640 * P["h"] / P["w"])), 640), mode="area")[0].permute(1, 2, 0) * 255).byte().cpu().numpy()
                if not i and time.time() - t0 > 120:
                    self.say(f"slow: {(time.time() - t0) / 16:.0f} s for a picture; --older and --tests take fewer of them")
        if title:
            self.say(f"{title}: {len(s.x)} splats, {len(numbers)} pictures in {time.time() - t0:.0f} s")
        return numbers, pictures, len(s.x)


# ------------------------------------------------------------------ what is written

def lines(R, names, test=None):
    """The table of a comparison as text."""
    show = [m for m in HARM if any(m in o["cells"] for o in R["kinds"].values())]
    out = [f"{names[0]} against {names[1]}: {R['word']}", "", f"{'kind of place':34s}   n  " + " ".join(f"{g:10s}" for g in [*GROUPS, "places"]) + " | " + "  ".join(f"{m:>15s}" for m in show)]
    for k, o in [*R["kinds"].items(), *([("test pictures only", test)] if test else [])]:
        value = lambda m: "-" if m not in o["cells"] else (f"{o['cells'][m]['new']:.2f} ({o['cells'][m]['d']:+.2f})" if m == "db" else f"{o['cells'][m]['new']:.3f} ({o['cells'][m]['d']:+.3f})")  # noqa: E731, B023
        out.append(f"{k[:34]:34s} {o['pictures']:3d}  " + " ".join(f"{o['groups'].get(g, '-'):10s}" for g in [*GROUPS, "places"]) + " | " + "  ".join(f"{value(m):>15s}" for m in show))
    p = R["kinds"]["whole scene"]
    out += ["", f"places that broke: in {len(p['broke'])} pictures ({', '.join(map(short, p['broke'][:10])) or '-'}); that healed: in {len(p['healed'])}"]
    if R["first"]:
        out += ["", "worst first (how many margins): " + "; ".join(f"{f['kind']} {f['number']} {f['d']:+.3f} ({f['margins']:.0f})" for f in R["first"])]
    return out


def sheet(path, rows, scene, frames, new, was, names):
    """rows: [(picture, how much worse)] -> picture | before | after"""
    F_ = {f["name"]: f for f in frames}
    out = []
    for n, bad in rows:
        w, h = 640, new[1][n].shape[0]
        row = Image.new("RGB", (3 * w, h + 18))
        d = ImageDraw.Draw(row)
        numbers = lambda r: " ".join(f"{m} {r[m]:.1f}" if m == "db" else f"{m} {r[m]:.2f}" for m in ("db", "lpips", "lines", "haze", "holes") if m in r)  # noqa: E731
        for i, (im, words) in enumerate(((io.picture(scene / F_[n]["file_path"], w, h), f"{short(n)}, {F_[n]['place']}: {'LOST' if bad > 0 else 'WON'}"),
                                         (was[1][n], f"{names[1]}: {numbers(was[0][n])}"), (new[1][n], f"{names[0]}: {numbers(new[0][n])}"))):
            row.paste(Image.fromarray(im), (i * w, 18))
            if i == 2:                                         # red: this piece broke; green: it healed
                for some, colour in zip(pieces(new[0][n], was[0][n]), ((255, 60, 60), (80, 220, 80))):
                    for j in some:
                        y, x = divmod(j, PIECES[1])
                        d.rectangle([i * w + x * w // PIECES[1], 18 + y * h // PIECES[0], i * w + (x + 1) * w // PIECES[1] - 1, 17 + (y + 1) * h // PIECES[0]], outline=colour)
            d.text((i * w + 4, 3), words.encode("latin-1", "replace").decode("latin-1")[:100], fill=(255, 255, 0))
        out.append(row)
    if out:
        whole = Image.new("RGB", (out[0].width, sum(r.height for r in out)))
        y = 0
        for r in out:
            whole.paste(r, (0, y))
            y += r.height
        whole.save(path, quality=88)


def table(folder):
    """history.jsonl as a table, also written to history.md."""
    p = folder / "history.jsonl"
    H = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.is_file() else []
    show = ("db", "lpips", "lines", "haze", "holes", "flicker")
    out = ["# Which change helped", "", "Each line: was > is, the mean over the pictures that are fair to both scenes of that line. Compare within a line, not between lines.", "",
           "| scene | against | what was changed | word | better | worse | " + " | ".join(show) + " | splats |", "|" + "---|" * (7 + len(show))]
    for h in H:
        c, part = h["whole"], lambda L: "; ".join(f"{k}: {', '.join(g for q, g in L if q == k)}" for k in dict.fromkeys(q for q, _ in L)) or "-"
        out.append(f"| {h['scene']} | {h['was']} | {h['note'] or '-'} | **{h['word']}** | {part(h['better'])} | {part(h['worse'])} | "
                   + " | ".join(f"{c[m]['was']:.3g} > {c[m]['new']:.3g}" if m in c else "-" for m in show) + f" | {h['splats']:,} |")
    if H:
        (folder / "history.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return "\n".join(out)


# ------------------------------------------------------------------ does the test see what it must see

SPOILED = dict(same=(None, "nothing is changed"), large=("sharpness", "every splat 1.4 times larger"), hang=("haze", "1 of 100 splats moved off its surface"),
               hole=("holes", "5 of 100 splats of one kind of place deleted in patches"), tint=("likeness", "the colours moved by 3 of 100"))


def spoil(s, how, P, seed=4):
    """A copy of the scene, spoiled in one way. P: the pictures (read) of the place that gets holes."""
    g = torch.Generator().manual_seed(seed)
    dev, n, unit = s.x.device, len(s.x), float(np.median([p["middle"] for p in P if p["middle"]] or [1.0]))
    if how == "large":
        return s.but(size=s.size * 1.4)
    if how == "tint":
        t = torch.tensor([0.03, 0.0, -0.03], device=dev)
        return s.but(rgb=(s.rgb + t).clamp_min(0), **(dict(sh=torch.cat([s.sh[:, :1] + t / 0.28209479177387814, s.sh[:, 1:]], 1)) if s.degree else {}))
    if how == "hang":
        i = torch.nonzero(torch.rand(n, generator=g) < 0.01)[:, 0].to(dev)
        away = F.normalize(torch.randn(len(i), 3, generator=g), dim=1) * unit * (0.08 + 0.2 * torch.rand(len(i), 1, generator=g))
        x = s.x.clone()
        x[i] += away.to(dev)
        return s.but(x=x)
    if how == "hole":
        there = torch.zeros(n, dtype=torch.bool, device=dev)
        for p in P:                                            # the splats on the surfaces these pictures show
            V, k = camera(p["M"], dev), p["k"]
            q = s.x @ V[:3, :3].T + V[:3, 3]
            e = q[:, 2].clamp_min(1e-6)
            u, v = (k[0] * q[:, 0] / e + k[2]).floor().clamp(-1, p["w"]), (k[1] * q[:, 1] / e + k[3]).floor().clamp(-1, p["h"])
            i = torch.nonzero((q[:, 2] > p["near"]) & (u >= 0) & (v >= 0) & (u < p["w"]) & (v < p["h"]))[:, 0]
            d = p["z"].to(dev)[v[i].long(), u[i].long()]
            there[i[(d > 0) & (d < 2 * unit) & ((q[i, 2] - d).abs() < 0.1 * d)]] = True
        i = torch.nonzero(there)[:, 0]
        solid, left = s.solid.clone(), int(0.05 * len(i))
        while left > 0:
            c = s.x[i[int(torch.randint(len(i), (1,), generator=g))]]
            j = i[(s.x[i] - c).norm(dim=1) < 0.06 * unit][:left]
            solid[j] = 0
            left -= max(1, len(j))
        return s.but(solid=solid)
    return s


def prove(G, path, margin):
    """Spoiled copies of a scene against the scene itself. -> how many were not seen"""
    s, places = Scene(path, G.device), {f["name"]: f["place"] for f in G.frames}
    real, missed = G.one(s)[0], 0
    count = {k: list(places.values()).count(k) for k in places.values()}
    where = max(sorted(count), key=count.get)
    P = [read(f, G.scene, G.step, G.width) for f in G.frames if f["place"] == where]
    for how, (want, words) in SPOILED.items():
        R = compare(G.one(spoil(s, how, P))[0], real, places, margin)
        seen = R["word"] == "SAME" if want is None else any(g == want for _, g in R["worse"])
        missed += not seen
        print(f"{'seen    ' if seen else 'NOT SEEN'} {how:6s} {words}{f' ({where})' if how == 'hole' else ''}: {R['word']}" + (f", {want} looked for" if want else "")
              + (f"; worse: {', '.join(' '.join(x) for x in R['worse'][:8])}" if R["worse"] else ""), flush=True)
    return missed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("new", type=Path, nargs="?", metavar="NEW.ply")
    ap.add_argument("--was", type=Path, metavar="OLD.ply", help="the scene before")
    ap.add_argument("--scene", type=Path, help="folder with transforms.json the new scene was trained from")
    ap.add_argument("--was-scene", type=Path, help="the folder the old scene was trained from, when it is another one")
    ap.add_argument("--note", default="", help="what was changed; stands in the history")
    ap.add_argument("--places", type=Path, help="JSON {picture: kind of place}")
    ap.add_argument("--older", type=int, default=0, help="so many pictures of the training (default 60; 24 without a card)")
    ap.add_argument("--tests", type=int, default=0, help="at most so many test pictures (default 200; 24 without a card)")
    ap.add_argument("--out", type=Path, default=Path("score"), help="folder for the results and the history (default: score)")
    ap.add_argument("--width", type=int, default=0, help="width of the drawings (default 1280; 320 without a card)")
    ap.add_argument("--processor", action="store_true", help="do not use the card")
    ap.add_argument("--depth-step", type=float, help="scene units per step of a 16-bit depth (default: from views.json, else 0.0025)")
    ap.add_argument("--margin-from", type=Path, nargs=2, metavar=("RUN1.ply", "RUN2.ply"), help="two trainings that differ only in their lot: what they differ by is no news. Writes margins.json")
    ap.add_argument("--prove", type=Path, metavar="SCENE.ply", help="spoil copies of a scene and say which of them the test sees")
    ap.add_argument("--table", action="store_true", help="print the history")
    a = ap.parse_args(argv)
    if a.table:
        print(table(a.out))
        return 0
    if sum(map(bool, (a.new, a.margin_from, a.prove))) != 1 or bool(a.new) != bool(a.was) or not a.scene:
        io.die("give NEW.ply --was OLD.ply --scene FOLDER, or --margin-from, --prove with --scene, or --table")
    for p in filter(None, (a.new, a.was, a.prove, *(a.margin_from or ()))):
        if not p.is_file():
            io.die(f"{p} does not exist")
    t0, card = time.time(), not a.processor and not no_card()
    frames = choose(a.scene, a.older or (60 if card else 24), a.tests or (200 if card else 24), a.places)
    a.out.mkdir(parents=True, exist_ok=True)
    m = a.out / "margins.json"
    margin = {**MARGIN, **(io.read_json(m).get("margin", {}) if m.is_file() else {})}
    G = Gauge(a.scene, frames, a.width, a.processor, a.depth_step, say=lambda *x: print(*x, flush=True))
    if not any(f["part"] == "test" for f in frames):
        print("WARNING: no transforms_kept_out.json: every picture was seen by the training. The word says what the scene remembers, not what a visitor sees beside it")
    if a.prove:
        return 1 if prove(G, a.prove, margin) else 0
    if a.margin_from:
        (x, _, _), (y, _, _) = G.scenes(*a.margin_from)
        kinds = {f["place"]: [g["name"] for g in frames if g["place"] == f["place"]] for f in frames}
        mean = lambda k, ns: (lambda d: abs(float(np.mean(d))) * math.sqrt(len(d)) if len(d) >= FEW else 0.0)([x[n][k] - y[n][k] for n in ns if k in x[n] and k in y[n]])  # noqa: E731
        margin = {k: round(max(mean(k, ns) for ns in [*kinds.values(), [f["name"] for f in frames]]), 5) for k in HARM}
        margin = {k: v or MARGIN[k] for k, v in margin.items()}
        p = places_of(x, y, [f["name"] for f in frames], 0)
        margin["places"] = round(max(MARGIN["places"], (len(p["broke"]) + len(p["healed"])) / 2 / len(frames)), 5)
        io.write_json(m, dict(margin=margin, runs=[str(p) for p in a.margin_from], width=G.width, how="of one picture: the largest mean difference of any kind of place between two trainings that differ only in their lot, times the root of its number of pictures"))
        print("margins:", " ".join(f"{k} {v}" for k, v in margin.items()), f"-> {m}")
        return 0

    trained = lambda folder: {key(f) for f in io.frames_of(folder)}  # noqa: E731
    new_, was_ = trained(a.scene), trained(a.was_scene or a.scene)
    good, left = fair(frames, new_, was_)
    names = [a.new.stem, a.was.stem] if a.new.stem != a.was.stem else [f"{a.new.parent.name}-{a.new.stem}", f"{a.was.parent.name}-{a.was.stem}"]
    new, was = G.scenes(a.new, a.was)
    places = {f["name"]: f["place"] for f in frames}
    R = compare(new[0], was[0], {n: places[n] for n in good}, margin)
    test = [f["name"] for f in frames if f["part"] == "test" and f["name"] in set(good) and key(f) not in new_]
    T = compare(new[0], was[0], {n: places[n] for n in test}, margin)["kinds"]["whole scene"] if test else None
    out = lines(R, names, T)
    out[1:1] = [f"judged on {len(good)} pictures: {len(test)} no training has seen, {len(good) - len(test)} both were trained on"] + [f"  left out, {len(v)}: {k}" for k, v in left.items()]
    lost = [f["name"] for f in frames if f["part"] == "test" and (key(f) in new_ or key(f) in was_)]
    if lost:
        out.insert(1, f"WARNING: {len(lost)} TEST pictures were trained on ({', '.join(map(short, lost[:5]))}): they prove nothing about new places any more")
    if not m.is_file():
        out.append("margins: the ones the program came with. --margin-from measures your own")
    H = harm(new[0], was[0], [n for n in good if n in new[1] and n in was[1]], margin)
    order = sorted(H, key=H.get)
    rows = [(n, H[n]) for n in order[::-1][:6] if H[n] > 0] + [(n, H[n]) for n in order[:6] if H[n] < 0]
    base = a.out / f"{names[0]}_vs_{names[1]}"
    if rows:
        sheet(f"{base}.jpg", rows, a.scene, frames, new, was, names)
        out.append(f"lost most: {', '.join(short(n) for n, h in rows if h > 0) or '-'}; won most: {', '.join(short(n) for n, h in rows if h < 0) or '-'}; sheet: {base}.jpg")
    Path(f"{base}.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    line = dict(when=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), scene=names[0], was=names[1], note=a.note, word=R["word"], worse=R["worse"], better=R["better"], broke=R["kinds"]["whole scene"]["broke"], healed=R["kinds"]["whole scene"]["healed"], splats=new[2],
                megabytes=round(a.new.stat().st_size / 1e6), pictures=len(good), width=G.width, whole=R["kinds"]["whole scene"]["cells"], version=VERSION,
                kinds={k: {m: [c["new"], c["d"], c["lo"], c["hi"], c["n"]] for m, c in o["cells"].items()} for k, o in R["kinds"].items() if k != "whole scene"})
    p = a.out / "history.jsonl"
    kept = [x for x in p.read_text(encoding="utf-8").splitlines() if x.strip() and (json.loads(x)["scene"], json.loads(x)["was"]) != (names[0], names[1])] if p.is_file() else []
    p.write_text("\n".join([*kept, json.dumps(line)]) + "\n", encoding="utf-8")      # the same comparison again takes the place of the first one
    table(a.out)
    print(f"{R['word']}" + (f"; worse: {', '.join(' '.join(x) for x in R['worse'][:8])}" if R["worse"] else "")
          + (f"; better: {', '.join(' '.join(x) for x in R['better'][:8])}" if R["better"] else "") + f" ({time.time() - t0:.0f} s)")
    return 0 if R["word"] in ("BETTER", "SAME") else 1


if __name__ == "__main__":
    sys.exit(main())
