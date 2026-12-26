#!/usr/bin/env python3
"""The far water of a scene under water is its sky. Also for a coast, where the open sea and the sky run into each other.

  python scripts/scene/sky/far_water.py SCENE --marks MARKS --out FAR [--sheet look.jpg]

A network that names what it sees calls the blue deep behind sunken houses "water", and rightly so. But no request draws it like the last one, no depth of it means
anything, and nothing stands there: for the splats it is a sky. Left as water it is not exchanged, and stays as grey streaks over the scene.
MARKS is what mark_surfaces.py wrote (MARKS/sky and MARKS/not_solid_seen). A place marked as water goes into the sky when

- no depth is known there, or
- the other pictures look through it: they see something farther away behind it, or again only water without depth. A depth on which the pictures agree is a pond, a
  river or a wall that was taken for water, and stays what it was.

FAR/NAME.png is the old sky mark and the far water together. Go on with ``sky_marks.py SCENE --marks FAR``.
Not for a place where all water lies on the ground or stands in a glass: windows and mirrors often have no depth either. Look at the sheet.
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "even"))
import even_io as even  # noqa: E402
from even_io import io  # noqa: E402

WIDE = 480                                                     # the pictures are compared at this width


def small(z, W, H):
    return z[((np.arange(H) + 0.5) * z.shape[0] / H).astype(int)][:, ((np.arange(W) + 0.5) * z.shape[1] / W).astype(int)]


def mark_of(folder, f, size):
    p = Path(folder) / f"{even.stem(f)}.png"
    return np.asarray(Image.open(p).convert("L").resize(size, Image.BILINEAR), np.float32) / 255 if p.is_file() else np.zeros(size[::-1], np.float32)


def looked_through(scene, F, water, most=24, near=0.08, width=WIDE):
    """For every picture, small (h, w): is the water there far water? True as well where nothing is marked as water and no depth is known."""
    import torch
    import torch.nn.functional as T
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    N, W, H = len(F), width, max(8, round(width * F[0]["h"] / F[0]["w"]))
    D, M = torch.zeros(N, H, W, device=dev), torch.zeros(N, H, W, dtype=torch.bool, device=dev)

    def read(f):
        z = small(np.asarray(even.raw_depth(scene, f), np.float32), W, H)
        return np.where(np.isfinite(z) & (z > 0), z, 0), mark_of(water, f, (W, H)) > 0.5
    with ThreadPoolExecutor(8) as pool:
        for i, (z, m) in enumerate(pool.map(read, F)):
            D[i], M[i] = torch.tensor(z), torch.tensor(m)
    K = torch.tensor([[f["fl_x"] * W / f["w"], f["fl_y"] * H / f["h"], f["cx"] * W / f["w"], f["cy"] * H / f["h"]] for f in F], dtype=torch.float32, device=dev)
    P = torch.tensor(np.stack([f["M"] for f in F]), dtype=torch.float32, device=dev)
    V, voice = torch.linalg.inv(P), torch.tensor([bool(f["trusted"]) for f in F], device=dev)
    everyone = torch.arange(N, device=dev)
    for i in range(N):
        v, u = torch.nonzero(M[i] & (D[i] > 0), as_tuple=True)
        far = D[i] <= 0
        if len(u):
            d = D[i, v, u]
            x = torch.stack([(u + 0.5 - K[i, 2]) / K[i, 0] * d, -(v + 0.5 - K[i, 3]) / K[i, 1] * d, -d, torch.ones_like(d)], -1) @ P[i].T

            def seen(J, x):                                    # places x in the pictures J: depth from there, column, row, is it in the picture
                c = torch.einsum("nij,pj->npi", V[J], x)
                z = -c[..., 2]
                a = c[..., 0] / z.clamp_min(1e-6) * K[J, 0, None] + K[J, 2, None]
                b = -c[..., 1] / z.clamp_min(1e-6) * K[J, 1, None] + K[J, 3, None]
                return z, a, b, (z > 0) & (a >= 0) & (a < W) & (b >= 0) & (b < H)
            share = seen(everyone, x[:: max(1, len(x) // 200)])[3].float().mean(1) * voice
            share[i] = 0
            J = share.topk(min(most, N)).indices
            J = J[share[J] > 0.02]
            z, a, b, ok = seen(J, x)
            q, r = b.long().clamp(0, H - 1), a.long().clamp(0, W - 1)
            e, m = D[J[:, None], q, r], M[J[:, None], q, r]
            there = (ok & (e > 0) & ((e - z).abs() < near * z)).sum(0)
            behind = (ok & ((e > (1 + near) * z) | ((e <= 0) & m))).sum(0)
            far[v, u] = behind > there
        # a lonely pixel follows its neighbours
        yield T.avg_pool2d(far[None, None].float(), 5, 1, 2)[0, 0].cpu().numpy() > 0.5


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--marks", type=Path, required=True, help="the folder mark_surfaces.py wrote")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sheet", type=Path)
    a = ap.parse_args(argv)
    sky, water = a.marks / "sky", a.marks / "not_solid_seen"
    if not sky.is_dir() or not water.is_dir():
        io.die(f"{a.marks} holds no sky and not_solid_seen: it must be the folder that mark_surfaces.py wrote")
    if a.out.resolve() in (sky.resolve(), water.resolve()):
        io.die("--out must be another folder: the marks you have stay as they are")
    F = [f for f in even.pictures(a.scene)[1] if (sky / f"{even.stem(f)}.png").is_file()]
    if not F:
        io.die(f"no picture of the scene has a mark in {sky}")
    a.out.mkdir(parents=True, exist_ok=True)

    def one(i, f, far):
        size = Image.open(sky / f"{even.stem(f)}.png").size
        s, w = mark_of(sky, f, size), mark_of(water, f, size)
        far = np.asarray(Image.fromarray((far * 255).astype(np.uint8)).resize(size, Image.BILINEAR), np.float32) / 255
        new = np.maximum(s, w * far)
        Image.fromarray((new * 255 + 0.5).astype(np.uint8)).save(a.out / f"{even.stem(f)}.png", compress_level=1)
        tile = None
        if a.sheet and i % max(1, len(F) // 24) == 0 and i // max(1, len(F) // 24) < 24:
            c = np.asarray(Image.open(a.scene / f["file_path"]).convert("RGB").resize((480, 270)), np.float32)
            x, y = (np.asarray(Image.fromarray((k * 255).astype(np.uint8)).resize((480, 270)), np.float32)[..., None] / 255 for k in (new, np.where(new <= 0.5, w, 0)))
            tile = c * (1 - 0.6 * np.maximum(x, y)) + 0.6 * (x * [255, 40, 40] + y * [40, 90, 255])
        return (s > 0.5).mean(), (new > 0.5).mean(), ((w > 0.5) & (new <= 0.5)).mean(), tile
    with ThreadPoolExecutor(8) as pool:
        done = [j.result() for j in [pool.submit(one, i, f, far) for i, (f, far) in enumerate(zip(F, looked_through(a.scene, F, water)))]]
    was, now, kept = (np.mean([d[k] for d in done]) for k in range(3))
    tiles = [d[3] for d in done if d[3] is not None]
    print(f"sky of {len(F)} pictures: {was:.1%} before, {now:.1%} with the far water; {kept:.1%} stays water on the ground or in a glass")
    if tiles:
        while len(tiles) % 4:
            tiles.append(np.zeros((270, 480, 3)))
        a.sheet.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.clip(np.concatenate([np.concatenate(tiles[k:k + 4], 1) for k in range(0, len(tiles), 4)]), 0, 255).astype(np.uint8)).save(a.sheet, quality=85)
        print(f"look at {a.sheet}: red is the sky now, blue stays water")
    print(f"written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
