#!/usr/bin/env python3
"""What some pictures know, all pictures know: the pictures of a scene vote on marks (water, glass, mirrors, or anything else that stands at a place).

  python scripts/scene/even/vote_marks.py SCENE MARKS --out VOTED

MARKS/NAME.png is the mark of picture NAME, 255 = marked, any size, made by a network, by hand or by another program. A recogniser names a window in one picture and
takes it for trees in the next. So every place of a picture is looked up, by depth, in the pictures that see the same place. It is marked when at least --least of
them say so; a lonely mark is dropped, a forgotten one is put in. Places without depth keep the mark of their own picture. Pictures that votes.json does not trust
have no voice. mark_surfaces.py does this by itself.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import even_io as even  # noqa: E402
from even_io import io  # noqa: E402


def vote(scene, F, marks, out, most=48, least=0.3, near=0.08, width=480):
    """Writes the voted marks to ``out``. ``most``: voices asked for a picture; ``near``: depths that differ less (share of the distance) are one place."""
    import torch
    import torch.nn.functional as T
    device = "cuda" if torch.cuda.is_available() else "cpu"
    F = [f for f in F if (marks / f"{even.stem(f)}.png").is_file()]
    if not F:
        io.die(f"{marks} holds no marks: they are PNG files named as the pictures are (a picture images/7.jpg has the mark 7.png)")
    N, out = len(F), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    W, H = width, max(8, round(width * F[0]["h"] / F[0]["w"]))
    if device == "cuda":                                       # a very large scene is looked at a little coarser instead of failing
        k = min(1.0, (torch.cuda.mem_get_info()[0] * 0.6 / (N * W * H * 3)) ** 0.5)
        W, H = int(W * k), int(H * k)
    D = torch.zeros(N, H, W, dtype=torch.float16 if device == "cuda" else torch.float32, device=device)
    M = torch.zeros(N, H, W, dtype=torch.uint8, device=device)
    K = torch.zeros(N, 4, device=device)
    P = torch.tensor(np.stack([f["M"] for f in F]), dtype=torch.float32, device=device)
    unit = 1.0
    for i, f in enumerate(F):
        z = np.asarray(even.raw_depth(scene, f), np.float32)
        z = np.where(np.isfinite(z) & (z > 0), z, 0)
        z = z[((np.arange(H) + 0.5) * z.shape[0] / H).astype(int)][:, ((np.arange(W) + 0.5) * z.shape[1] / W).astype(int)]
        if i == 0 and (z > 0).any():
            unit = float(np.median(z[z > 0]))                  # half precision holds a depth to a thousandth only when the numbers are near 1
        D[i] = torch.tensor(np.minimum(z / unit, 60000))
        x, y = W / f["w"], H / f["h"]
        K[i] = torch.tensor([f["fl_x"] * x, f["fl_y"] * y, f["cx"] * x, f["cy"] * y])
        M[i] = torch.tensor(np.asarray(Image.open(marks / f"{even.stem(f)}.png").convert("L").resize((W, H), Image.BILINEAR)))
    P[:, :3, 3] /= unit
    voice = torch.tensor([f["trusted"] for f in F], device=device)
    yy, xx = torch.meshgrid(torch.arange(H, device=device) + 0.5, torch.arange(W, device=device) + 0.5, indexing="ij")
    V = torch.linalg.inv(P)

    def world(i, step=1):
        d = D[i, ::step, ::step].float()
        u, v = xx[::step, ::step], yy[::step, ::step]
        return torch.stack([(u - K[i, 2]) / K[i, 0] * d, -(v - K[i, 3]) / K[i, 1] * d, -d, torch.ones_like(d)], -1) @ P[i].T, d > 0

    learned = dropped = 0.0
    for i in range(N):
        w, ok = world(i, 12)
        q, J = w[ok], []
        if len(q):
            c = torch.einsum("nij,pj->npi", V, q)
            z = -c[..., 2]
            u = c[..., 0] / z.clamp_min(1e-3) * K[:, None, 0] + K[:, None, 2]
            v = -c[..., 1] / z.clamp_min(1e-3) * K[:, None, 1] + K[:, None, 3]
            sees = ((z > 0) & (u > 0) & (u < W) & (v > 0) & (v < H)).float().mean(1) * voice
            sees[i] = -1
            best = sees.topk(min(most, N - 1)).indices if N > 1 else sees[:0].long()
            J = best[sees[best] > 0.03].tolist()
        w, ok = world(i)
        own = M[i].float() / 255
        said, voices = own.clone(), torch.ones_like(own)
        for j in J:
            c = w @ V[j].T
            z = -c[..., 2]
            at = torch.stack([(c[..., 0] / z.clamp_min(1e-3) * K[j, 0] + K[j, 2]) / W * 2 - 1, (-c[..., 1] / z.clamp_min(1e-3) * K[j, 1] + K[j, 3]) / H * 2 - 1], -1)[None]
            dj = T.grid_sample(D[j][None, None].float(), at, mode="nearest", align_corners=False)[0, 0]
            m = T.grid_sample(M[j][None, None].float(), at, mode="bilinear", align_corners=False)[0, 0] / 255
            same = ok & (z > 0) & (dj > 0) & ((dj - z).abs() < near * z)
            said += m * same
            voices += same
        r = torch.where(ok & (voices > 1), said / voices, own)
        learned += float(((r > least) & (own < 0.35)).float().mean())
        dropped += float(((r <= least) & (own >= 0.35)).float().mean())
        e = T.interpolate((r > least).float()[None, None], (H * 2, W * 2), mode="bilinear")[0, 0]
        Image.fromarray((e * 255).byte().cpu().numpy()).save(out / f"{even.stem(F[i])}.png", compress_level=1)
    print(f"the vote of {N} pictures: learned from others {learned / N:.1%} of a picture, dropped {dropped / N:.1%}", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("marks", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--most", type=int, default=48, help="voices asked for one picture")
    ap.add_argument("--least", type=float, default=0.3, help="share of the voices that makes a mark")
    ap.add_argument("--near", type=float, default=0.08, help="two depths are one place when they differ by less than this share")
    a = ap.parse_args(argv)
    if a.out.resolve() == a.marks.resolve():
        io.die("--out must be another folder: the marks you gave stay as they are")
    vote(a.scene, even.pictures(a.scene)[1], a.marks, a.out, a.most, a.least, a.near)
    print(f"written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
