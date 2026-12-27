#!/usr/bin/env python
"""Find the fine woven grid on generated pictures and take it out.

    python ungrid.py IN --out OUT                     every picture of the folder IN (jpg, png, webp) goes to OUT
    python ungrid.py IN --out OUT --from 5            clean only from 5 % woven area on (default 3)
    python ungrid.py IN --out OUT --fade NEAR FAR     leave far things alone, by the depth in NAME-depth.exr next to NAME.jpg

A generated wall that nobody has seen from near can carry a grid of thin straight lines in two directions, like cloth.
The table printed is: name, woven area before, after, in per cent of the solid surface (black and empty parts do not count).
A picture under the limit is copied unchanged, byte for byte. IN is never written to. A processor is enough; needs
numpy, scipy and OpenCV. Sizes are in pixels and were set on pictures of 1280 x 720. Fine dots can stay behind.

Real regular things (fine brickwork, a far row of columns, a mesh fence) can look like the grid: look at the result,
and with a depth use --fade (full strength up to NEAR, nothing beyond FAR, in the units of the depth).

How it finds: in small round tiles the picture is summed along straight lines of 90 directions. Cloth has lines
everywhere in the tile in two directions; a joint between stones is one line, a fluted column many lines in one, cracks
have none. How it removes: nothing is blurred. Subtracted is only the part of the fine drawing that stays the same along
a line of about 60 pixels in one of the two directions found there, and only where that line is weak (a joint is strong
and stays); then the single sharp peaks of the local spectrum, which are the lattice of dots left over.
"""
import argparse
import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"

import cv2
import numpy as np
from scipy import fft, ndimage, sparse

S, STEP, N, LIMIT = 72, 24, 90, 1.42          # tile, step between tiles, directions, from this ratio on a tile is woven
LEN, TOP, WEAK = 17.0, 10.0, 0.16             # half length (sigma) of the line; what counts as fine (sigma); above this strength (log) a line is a real thing
PICTURES = {".jpg", ".jpeg", ".png", ".webp"}


@lru_cache(maxsize=None)
def _projector():
    """rows: direction x line, columns: pixels of a tile; the values make white noise come out with size 1"""
    y, x = np.mgrid[0:S, 0:S] - (S - 1) / 2
    disc = np.hypot(x, y).ravel() < S / 2
    bins = S // 2 + 8
    r, c, v = [], [], []
    for a in range(N):
        t = np.pi * a / N
        b = np.round((x * np.cos(t) + y * np.sin(t)).ravel()).astype(int) + bins // 2
        ok = disc & (b >= 0) & (b < bins)
        n = np.bincount(b[ok], minlength=bins)
        i = np.flatnonzero(ok)
        r.append(a * bins + b[ok])
        c.append(i)
        v.append(1 / np.sqrt(n[b[ok]]))
    m = sparse.csr_matrix((np.concatenate(v).astype(np.float32), (np.concatenate(r), np.concatenate(c))), shape=(N * bins, S * S))
    return m, bins


def _drawing(img):
    """the fine drawing alone, everywhere of the same strength; how strong it was; the grey picture"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    l = np.log(g + 6)
    h = l - cv2.GaussianBlur(l, (0, 0), 5)
    s = np.sqrt(cv2.GaussianBlur(h * h, (0, 0), 16))
    return np.tanh(h / (s + 0.012) / 1.2), s, g


def _tiles(img):
    """per tile: how woven it is, whether it is solid surface, and its two directions in degrees"""
    matrix, bins = _projector()
    h, s, g = _drawing(img)
    H, W = h.shape
    ys, xs = np.arange(0, H - S + 1, STEP), np.arange(0, W - S + 1, STEP)
    T = np.lib.stride_tricks.sliding_window_view(h, (S, S))[::STEP, ::STEP].reshape(-1, S * S)
    T = T - T.mean(1, keepdims=True)
    T = T / (T.std(1, keepdims=True) + 1e-3)
    P = np.asarray(matrix @ T.T).reshape(N, bins, -1)
    size = np.median(np.abs(P), axis=1)                                   # direction x tile
    side = np.mean([np.roll(size, k, 0) for k in (-7, -6, -5, -4, 4, 5, 6, 7)], axis=0)     # cloth is sharp in direction, grown stone is broad
    size = size / (np.maximum(side, np.median(size, axis=0)) + 1e-6)
    size = size.reshape(N, len(ys), len(xs))                              # neighbouring directions together say it more surely
    size = np.stack([cv2.GaussianBlur(q, (3, 3), 0.8) for q in size.astype(np.float32)]).reshape(N, -1)
    one = size.argmax(0)
    far = np.abs((np.arange(N)[:, None] - one[None] + N // 2) % N - N // 2) >= round(35 * N / 180)
    two = np.where(far, size, 0)
    r = two.max(0).reshape(len(ys), len(xs))                              # the weaker of the two best directions
    solid = (cv2.blur(s, (S, S)) > 0.03) & (cv2.blur(g, (S, S)) > 6)
    solid = solid[S // 2:H - S // 2 + 1:STEP, S // 2:W - S // 2 + 1:STEP][:len(ys), :len(xs)]
    return r, solid, one.reshape(r.shape) * 180 / N, two.argmax(0).reshape(r.shape) * 180 / N


def _up(m, size):
    """a value per tile back to a value per pixel"""
    move = np.float32([[STEP, 0, S / 2], [0, STEP, S / 2]])
    return cv2.warpAffine(m.astype(np.float32), move, (size[1], size[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def weave(img):
    """-> (woven area in % of the solid surface, mask of the picture's size, 0..1, 0.5 is the limit). img: BGR, at least 72 x 72."""
    r, solid, _, _ = _tiles(img)
    on = np.where(solid, np.clip((r - 1) / (LIMIT - 1) / 2, 0, 1), 0).astype(np.float32)
    score = 100 * float((on >= 0.5).sum()) / max(int(solid.sum()), 40)
    return score, _up(on, img.shape[:2])


def _fields(img):
    """for each direction found its weight at every pixel, and the weight of the removal as a whole"""
    r, solid, a, b = _tiles(img)
    size = img.shape[:2]
    g = np.where(solid, np.clip((r - 1.2) / 0.18, 0, 1), 0)               # from 1.20 (nothing) to 1.38 (all of it)
    g = cv2.dilate(g.astype(np.float32), np.ones((3, 3), np.uint8))
    vote = np.zeros((N, *r.shape), np.float32)                            # calm directions: each tile votes among its neighbours with its strength
    yy, xx = np.indices(r.shape)
    strength = np.where(solid, np.clip(r - 1.15, 0, 0.8), 0) + 1e-4
    for q in (a, b):
        vote[np.round(q * N / 180).astype(int) % N, yy, xx] += strength
    vote = np.stack([cv2.GaussianBlur(v, (5, 5), 1.1) for v in vote])
    vote = vote + 0.6 * (np.roll(vote, 1, 0) + np.roll(vote, -1, 0))
    one = vote.argmax(0)
    far = np.abs((np.arange(N)[:, None, None] - one[None] + N // 2) % N - N // 2) >= round(35 * N / 180)
    pair = np.stack([one, np.where(far, vote, 0).argmax(0)])
    fields = {k * 180 / N: _up((pair == k).any(0) * g, size) for k in np.unique(pair)}
    return fields, _up(g, size)


@lru_cache(maxsize=None)
def _line_spectrum(deg, ph, pw):
    """the filter that averages along a line of this direction, as a spectrum"""
    n = 2 * int(2.2 * LEN) + 1
    y, x = np.mgrid[0:n, 0:n] - n // 2
    t = np.deg2rad(deg)
    across, along = x * np.cos(t) + y * np.sin(t), -x * np.sin(t) + y * np.cos(t)
    k = np.clip(1 - abs(across), 0, 1) * np.exp(-along * along / 2 / LEN ** 2)
    p = np.zeros((ph, pw), np.float32)
    p[:n, :n] = k / k.sum()
    return fft.rfft2(np.roll(p, (-(n // 2), -(n // 2)), (0, 1))).real.astype(np.float32)


def _lines(l, fields):
    """the weak part of the fine drawing that stays the same along a line"""
    H, W = l.shape[:2]
    h = l - cv2.GaussianBlur(l, (0, 0), TOP)
    y = h.mean(2)
    sd = np.sqrt(cv2.GaussianBlur(y * y, (0, 0), 14)) + 0.01
    ok = (np.exp(-(y / (1.8 * sd)) ** 4) + 0.02).astype(np.float32)
    h = l - cv2.GaussianBlur(l * ok[..., None], (0, 0), TOP) / cv2.GaussianBlur(ok, (0, 0), TOP)[..., None]   # the ground without the joints, else they get a bright rim
    y = h.mean(2)
    ok = np.exp(-(y / (2.2 * sd)) ** 2).astype(np.float32)                # cracks and joints do not vote
    ph, pw = fft.next_fast_len(H + 80, real=True), fft.next_fast_len(W + 80, real=True)    # room for the line at the border
    B = np.stack([ok] + [h[..., c] * ok for c in range(3)])
    F = fft.rfft2(np.pad(B, ((0, 0), (0, ph - H), (0, pw - W))).astype(np.float32))
    rem = np.zeros_like(l)
    for deg, m in fields.items():
        on = m > 0.08
        if on.sum() < 1500:
            continue
        ys, xs = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
        box = np.s_[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
        q = fft.irfft2(F * _line_spectrum(deg, ph, pw)[None], (ph, pw))[(slice(None), *box)]
        line = q[1:] / (np.maximum(q[0], 0) + 0.02)
        line *= np.exp(-(line.mean(0) / WEAK) ** 4) * m[box]
        rem[box] += np.moveaxis(line, 0, 2)
    return rem


def _dots(l, g, n=64, hop=21, high=9.0):
    """what is left is a lattice of fine dots: single sharp peaks of the local spectrum. Cracks and grain are broad there and stay."""
    H, W = l.shape[:2]
    win = np.hanning(n + 1)[:n].astype(np.float32)
    win = np.sqrt(np.outer(win, win))
    f = np.hypot(fft.fftfreq(n)[:, None], fft.rfftfreq(n)[None])
    use = (f > 0.07) & (f < 0.45)
    ring = (f * n).round().astype(int)
    p = cv2.copyMakeBorder(l, n, n, n, n, cv2.BORDER_REFLECT)
    G = cv2.copyMakeBorder(g, n, n, n, n, cv2.BORDER_REFLECT)
    out = np.zeros_like(p)
    wt = np.zeros(p.shape[:2], np.float32)
    for y in range(0, H + n, hop):
        xs = [x for x in range(0, W + n, hop) if G[y + n // 2, x + n // 2] > 0.05]
        if not xs:
            continue
        T = np.stack([p[y:y + n, x:x + n] for x in xs])
        F = fft.rfft2((T - T.mean((1, 2), keepdims=True)) * win[None, ..., None], axes=(1, 2))
        P = (abs(F) ** 2).mean(3)
        med = np.zeros_like(P)
        for r in range(4, n // 2 + 1):
            med[:, ring == r] = np.median(P[:, abs(ring - r) <= 1], axis=1)[:, None]
        cut = np.where(use[None], np.clip(np.sqrt(high * 0.5 * med / (P + 1e-12)), 0, 1), 1)
        cut = np.where(P > high * med, cut, 1)
        d = fft.irfft2(F * (1 - cut)[..., None], (n, n), axes=(1, 2)) * win[None, ..., None]
        for t, x in zip(d, xs):
            out[y:y + n, x:x + n] += t
            wt[y:y + n, x:x + n] += win * win
    return out[n:-n, n:-n] / np.maximum(wt[n:-n, n:-n, None], 0.3)


def _even(r):
    """what is taken out must not change the light of a place"""
    return r - cv2.GaussianBlur(r, (0, 0), 24)


def _nearness(depth, near, far):
    """1 up to `near`, 0 from `far` on; a pixel without depth takes the nearest one that has it"""
    ok = np.isfinite(depth) & (depth > 0)
    if not ok.any():
        return np.ones(depth.shape, np.float32)
    at = ndimage.distance_transform_edt(~ok, return_distances=False, return_indices=True)
    d = depth[at[0], at[1]].astype(np.float32)
    return cv2.GaussianBlur(np.clip((far - cv2.medianBlur(d, 5)) / (far - near), 0, 1).astype(np.float32), (0, 0), 1.2)


def unweave(img, keep=None):
    """img: BGR 8 bit. keep: optional weight 0..1 of the picture's size, 0 = leave this pixel as it is."""
    l = np.log(img.astype(np.float32) + 6)
    fields, g = _fields(img)
    if keep is not None:
        g = g * keep
        fields = {a: m * keep for a, m in fields.items()}
    l = l - 0.9 * _even(_lines(l, fields))
    l = l - 0.7 * _even(_lines(l, fields))
    l = l - _dots(l, g) * g[..., None]
    return np.clip(np.exp(l) - 6, 0, 255).round().astype(np.uint8)


def _read(path, flags):
    return cv2.imdecode(np.fromfile(path, np.uint8), flags)       # also for names that are not plain ASCII


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("IN", type=Path, help="folder of pictures")
    ap.add_argument("--out", type=Path, required=True, help="folder for the result")
    ap.add_argument("--from", dest="limit", type=float, default=3.0, help="clean from this woven area in %% on (default 3)")
    ap.add_argument("--fade", type=float, nargs=2, metavar=("NEAR", "FAR"), help="needs NAME-depth.exr next to each picture")
    a = ap.parse_args(argv)
    if not a.IN.is_dir():
        ap.error(f"{a.IN} is not a folder")
    if a.out.resolve() == a.IN.resolve():
        ap.error("--out must be another folder than IN")
    if a.fade and a.fade[1] <= a.fade[0]:
        ap.error("--fade: FAR must be larger than NEAR")
    pictures = sorted(p for p in a.IN.iterdir() if p.suffix.lower() in PICTURES)
    if not pictures:
        ap.error(f"no jpg, png or webp in {a.IN}")
    a.out.mkdir(parents=True, exist_ok=True)
    print(f"{'name':40s} {'before':>6s} {'after':>6s}")
    cleaned = 0
    for p in pictures:
        raw = _read(p, cv2.IMREAD_UNCHANGED)
        img = _read(p, cv2.IMREAD_COLOR)
        if img is None or raw.dtype != np.uint8 or min(img.shape[:2]) < S:
            shutil.copy2(p, a.out / p.name)
            print(f"{p.name:40s} copied: not an 8-bit picture of at least {S} x {S}")
            continue
        before = weave(img)[0]
        if before < a.limit:
            shutil.copy2(p, a.out / p.name)
            print(f"{p.name:40s} {before:6.1f} {before:6.1f}")
            continue
        keep = None
        if a.fade:
            z = p.with_name(p.stem + "-depth.exr")
            depth = _read(z, cv2.IMREAD_UNCHANGED) if z.is_file() else None
            if depth is None or depth.shape[:2] != img.shape[:2]:
                sys.exit(f"--fade: no depth of the size of {p.name} in {z.name}")
            keep = _nearness(depth if depth.ndim == 2 else depth[..., 0], *a.fade)
        out = unweave(img, keep)
        after = weave(out)[0]
        if raw.ndim == 3 and raw.shape[2] == 4:
            out = np.dstack([out, raw[..., 3]])
        quality = {".jpg": [cv2.IMWRITE_JPEG_QUALITY, 97], ".jpeg": [cv2.IMWRITE_JPEG_QUALITY, 97], ".webp": [cv2.IMWRITE_WEBP_QUALITY, 97]}
        ok, data = cv2.imencode(p.suffix.lower(), out, quality.get(p.suffix.lower(), []))
        if not ok:
            sys.exit(f"could not write {p.name}")
        data.tofile(a.out / p.name)
        cleaned += 1
        print(f"{p.name:40s} {before:6.1f} {after:6.1f}")
    print(f"{cleaned} of {len(pictures)} pictures cleaned, the rest copied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
