#!/usr/bin/env python3
"""Takes the old sky out of a trained scene and puts the one sky behind it.

  python scripts/scene/sky/put_sky.py SCENE SCENE.ply sky.ply --marks SKY2 --out NEW.ply

SCENE is the folder the splats were trained with (its pictures say what the scene has to look like), SCENE.ply lies in the coordinates of that folder.

1. The paint is weighed. Cutting by place does not work: scraps of mist hang before the sky at every distance. So every picture is drawn once, and the
   gradient tells for each splat how much paint it puts on sky and how much on things. Sky under 2 to 8 degrees is mist by right and does not count.
2. The pictures correct each other's marks: where the splats of a "sky" paint things in the other pictures, the mark is wrong and is taken off (a cap or a roof
   that was taken for sky once); where they are sky for the others and nothing stands there, a missing mark is put on. The paint is weighed again.
3. Splats that put more than --share of their paint on sky go. What was hidden behind them shows now, so the rest is weighed once or twice more. The new sky
   stands behind what is left and never changes.
4. The rest is fitted gently: only how solid a splat is, its colour and its size. Nothing moves, nothing is born. The pictures get the new sky into their
   marks, and what still hangs before the sky pays for it, so it fades; a twig is held by the pictures that show it.

--steps     3,000 are about one look at each picture of a large scene. 0 only exchanges the sky, without the fit
--cover     the price for hanging before the sky. Larger clears more mist, and thin twigs with it
--most      weigh with so many pictures at most, chosen evenly (all of them without it)
--paint     where the weighed paint is kept (NEW_paint.npz without it). When the file fits the scene, it is taken and steps 1 and 2 are left out: so you can try
            another --share, --cover or sky quickly. The corrected marks lie in NEW_marks

Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sky_io as sky  # noqa: E402
import sky_marks  # noqa: E402
from sky_io import F, even, io, torch  # noqa: E402

WEIGH, FIT = 640, 1280                                         # width of the pictures while weighing and while fitting
MIST = (2.0, 8.0)                                              # degrees: under the first all is mist by right, over the second nothing is
SURE = 0.25                                                    # one kind of paint must beat the other by so much to correct a mark
SWELL = 0.4                                                    # no splat may grow by more than exp(this) to fill a hole
BLOCK = 500_000


def load(path):
    """A splat file on the card, read in blocks: a large scene must not need its size in memory twice."""
    from gigasplat.geometry.ply import iter_ply, read_header
    if not Path(path).is_file():
        io.die(f"{path} does not exist")
    try:
        head = read_header(path)
        n, k = head.count, (head.sh_degree + 1) ** 2
        s = dict(means=torch.empty(n, 3, device="cuda"), turn=torch.empty(n, 4, device="cuda"), size=torch.empty(n, 3, device="cuda"),
                 solid=torch.empty(n, device="cuda"), colour=torch.empty(n, 1, 3, device="cuda"), rest=torch.empty(n, k - 1, 3, device="cuda"))
        at = 0
        for b in iter_ply(path, BLOCK):
            part = dict(means=b.pos, turn=b.quat, size=b.log_scale, solid=b.logit_opacity, colour=b.f_dc[:, None],
                        rest=b.f_rest.reshape(len(b.pos), 3, k - 1).transpose(0, 2, 1))
            for key, v in part.items():
                s[key][at:at + len(v)] = torch.from_numpy(np.ascontiguousarray(v))
            at += len(b.pos)
    except ValueError as e:
        io.die(str(e))
    return s


def save(path, scenes):
    """Writes splats one after the other; colours that depend on the direction are 0 where a part has none."""
    from gigasplat.geometry.ply import PlyWriter
    from gigasplat.geometry.splats import Splats
    k = max(s["rest"].shape[1] for s in scenes)
    degree = round(math.sqrt(k + 1)) - 1
    path = Path(path)
    part = path.with_suffix(".part")
    with PlyWriter(part, sum(len(s["means"]) for s in scenes), degree) as w:
        for s in scenes:
            for i in range(0, len(s["means"]), BLOCK):
                g = {key: v[i:i + BLOCK].detach().float().cpu().numpy() for key, v in s.items()}
                rest = np.zeros((len(g["means"]), k, 3), np.float32)
                rest[:, :g["rest"].shape[1]] = g["rest"]
                w.write(Splats(g["means"], g["size"], g["turn"], g["solid"], g["colour"][:, 0], rest.transpose(0, 2, 1).reshape(len(rest), 3 * k), degree))
    part.replace(path)


class Pictures:
    """The pictures of the scene, their marks and how high every pixel looks."""

    def __init__(self, scene, frames, up):
        self.scene, self.frames, self.up = Path(scene), frames, torch.tensor(up, dtype=torch.float32, device="cuda")

    def camera(self, f, width):
        w, h, k = io.small(f, width)
        V = np.eye(4)
        V[:3, :3] = (f["M"][:3, :3] * [1, -1, -1]).T           # gsplat wants the axes right, down, ahead
        V[:3, 3] = -V[:3, :3] @ f["M"][:3, 3]
        K = np.array([[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1]])
        return torch.tensor(V, dtype=torch.float32, device="cuda")[None], torch.tensor(K, dtype=torch.float32, device="cuda")[None], w, h

    def high(self, f, width):
        """0 for a pixel that looks lower than the mist reaches, 1 over it."""
        w, h, k = io.small(f, width)
        y, x = torch.meshgrid(torch.arange(h, device="cuda") + 0.5, torch.arange(w, device="cuda") + 0.5, indexing="ij")
        ray = torch.stack([(x - k[2]) / k[0], -(y - k[3]) / k[1], -torch.ones_like(x)], -1) @ torch.tensor(f["M"][:3, :3].T, dtype=torch.float32, device="cuda")
        up = torch.rad2deg(torch.asin((ray @ self.up / ray.norm(dim=-1)).clamp(-1, 1)))
        return ((up - MIST[0]) / (MIST[1] - MIST[0])).clamp(0, 1)

    def mark(self, f, w, h):
        return torch.tensor(sky.read_mark(f, w, h), device="cuda")

    def colours(self, f, w, h):
        return torch.tensor(io.picture(self.scene / f["file_path"], w, h), device="cuda").float() / 255


def draw(raster, s, colour, cam, degree=None):
    """Drawing (h, w, 3) and cover (h, w) of splats. ``colour``: one plain colour for each splat, or with ``degree`` its colours by direction."""
    V, K, w, h = cam
    o, a, _ = raster(s["means"], s["turn"], torch.exp(s["size"]), torch.sigmoid(s["solid"]), colour, V, K, w, h, sh_degree=degree,
                     near_plane=0.05, far_plane=1e10, packed=True)
    return o[0], a[0, ..., 0]


def weigh(raster, s, P, f, mark, paint):
    """Adds to ``paint`` (n, 2) what every splat puts on sky and on things in this picture."""
    cam = P.camera(f, WEIGH)
    m = F.interpolate(mark[None, None], (cam[3], cam[2]), mode="area")[0, 0]
    c = torch.zeros(len(paint), 3, device="cuda", requires_grad=True)
    o, _ = draw(raster, s, c, cam)
    (o[..., 0] * m * P.high(f, WEIGH) + o[..., 1] * (1 - m)).sum().backward()
    paint += c.grad[:, :2]


def corrected(raster, s, P, f, share, mark):
    """The mark of one picture in the eyes of all others. ``share``: which part of its paint a splat puts on sky; ``mark``: the own mark or None."""
    cam = P.camera(f, WEIGH)
    with torch.no_grad():
        o, _ = draw(raster, s, torch.stack([1 - share, share, share], -1), cam)
    w, h = int(f["w"]), int(f["h"])

    def most(x, k):
        return F.interpolate(F.avg_pool2d(x.float()[None, None], k, 1, k // 2), (h, w), mode="bilinear", align_corners=False)[0, 0]
    thing = most(most_of(o[..., 0] - o[..., 1] > SURE, 5), 1)
    free = most((o[..., 1] - o[..., 0] > SURE) & (P.high(f, WEIGH) > 0.5), 9) > 0.6
    new = torch.zeros(h, w, device="cuda") if mark is None else mark * (1 - thing)
    taken = 0.0 if mark is None else float((mark - new).mean())
    if float((free & (new < 0.5)).float().mean()) > 1e-3:
        rgb = P.colours(f, w, h)
        v = rgb.max(-1).values
        tone = sky_marks.tone_round(v[None, None], free.float()[None, None], sky.per_degree(f))[0, 0]
        free = free & (v < tone + 0.35)                        # a lit cap or a lamp that the splats do not know
        m, _, _ = sky_marks.better((rgb * 255).byte().cpu().numpy(), free.float().cpu().numpy(), sky.per_degree(f), dev="cuda")
        put = torch.tensor(m, device="cuda")
        added = float((put - new).clamp_min(0).mean())
        return torch.maximum(new, put), taken, added
    return new, taken, 0.0


def most_of(x, k):
    """True where more than half of the k x k pixels round a pixel are."""
    return F.avg_pool2d(x.float()[None, None], k, 1, k // 2)[0, 0] > 0.5


def weigh_all(raster, s, P, frames, folder):
    """Steps 1 and 2: the paint of every splat (n, 2), and the corrected marks of ``frames`` in ``folder``."""
    paint, t0 = torch.zeros(len(s["means"]), 2, device="cuda"), time.time()
    for f in frames:
        if f["mark"]:
            weigh(raster, s, P, f, P.mark(f, int(f["w"]), int(f["h"])), paint)
    print(f"weighed with {sum(1 for f in frames if f['mark'])} pictures, {time.time() - t0:.0f} s", flush=True)
    share = paint[:, 0] / paint.sum(1).clamp_min(1e-6)
    paint, off, on = torch.zeros_like(paint), [], []
    folder.mkdir(parents=True, exist_ok=True)
    for f in frames:
        new, a, b = corrected(raster, s, P, f, share, P.mark(f, int(f["w"]), int(f["h"])) if f["mark"] else None)
        name = even.stem(f)
        Image.fromarray((new * 255 + 0.5).byte().cpu().numpy()).save(folder / f"{name}.png", compress_level=1)
        off.append((a, name))
        on.append((b, name))
        if f["mark"]:
            weigh(raster, s, P, f, new, paint)
    for what, x in (("taken off", off), ("put on", on)):
        most = ", ".join(f"{n} ({100 * v:.0f} %)" for v, n in sorted(x)[::-1][:6])
        print(f"marks {what}: {100 * np.mean([v for v, _ in x]):.1f} % of the pictures; most in {most}")
    print(f"marks corrected and weighed again, {time.time() - t0:.0f} s", flush=True)
    return paint


def without_hidden(raster, s, P, share, first, rounds=2):
    """Step 3, second part: scraps that hid behind the splats of the old sky go too. ``first``: how many went at first."""
    for _ in range(rounds):
        t0, paint = time.time(), torch.zeros(len(s["means"]), 2, device="cuda")
        for f in P.frames:
            weigh(raster, s, P, f, P.mark(f, int(f["w"]), int(f["h"])), paint)
        go = paint[:, 0] / paint.sum(1).clamp_min(1e-6) > share
        n = int(go.sum())
        print(f"{n} splats that were hidden behind them go too, {time.time() - t0:.0f} s", flush=True)
        s = {k: v[~go] for k, v in s.items()}
        del paint, go
        torch.cuda.empty_cache()
        if n < 0.02 * first:
            break
    return s


def ssim(a, b):
    """How alike two pictures (h, w, 3) are in their small structure, 1 = the same."""
    t = torch.arange(11, device=a.device, dtype=torch.float32) - 5
    g = torch.exp(-t ** 2 / 4.5)
    g = g / g.sum()

    def m(x):
        return F.conv2d(F.conv2d(x, g[None, None, None], padding=(0, 5)), g[None, None, :, None], padding=(5, 0))
    x, y = a.permute(2, 0, 1)[:, None], b.permute(2, 0, 1)[:, None]
    p, q = m(x), m(y)
    xx, yy, xy = m(x * x) - p * p, m(y * y) - q * q, m(x * y) - p * q
    return (((2 * p * q + 1e-4) * (2 * xy + 9e-4)) / ((p * p + q * q + 1e-4) * (xx + yy + 9e-4))).mean()


def fit(raster, s, d, P, steps, cover, photos):
    """Step 4. ``s``: the scene, ``d``: the sky. The sky is behind everything, so it is drawn by itself and shows as far as the scene lets it through."""
    names = ["solid", "colour", "size"]
    free, _ = torch.cuda.mem_get_info()
    if s["rest"].shape[1] and 16 * s["rest"].numel() < 0.4 * free:
        names.append("rest")
    elif s["rest"].shape[1]:
        print("NOTE the card has no room to fit the colours that depend on the direction; they stay as they are")
    first = s["size"].clone()
    T = {k: torch.nn.Parameter(s[k]) if k in names else s[k] for k in s}
    rates = dict(solid=0.02, colour=0.0015, rest=0.0015, size=0.002)
    opt = torch.optim.Adam([dict(params=[T[k]], lr=rates[k]) for k in names], eps=1e-15)
    rng, bag, seen, t0 = np.random.default_rng(0), [], [], time.time()
    own, rest = ([f for f in P.frames if f["walk"] == w] for w in (True, False))
    degree = round(math.sqrt(s["rest"].shape[1] + 1)) - 1
    for i in range(steps):
        if not bag:
            bag = [(rest or own)[j] for j in rng.permutation(len(rest or own))]
        f = own[rng.integers(len(own))] if own and rng.random() < photos else bag.pop()
        cam = P.camera(f, FIT)
        w, h = cam[2:]
        im, m = P.colours(f, w, h), P.mark(f, w, h) * P.high(f, FIT)
        with torch.no_grad():
            behind = draw(raster, d, d["colour"], cam, 0)[0].clamp(0, 1)
            y = im * (1 - m[..., None]) + behind * m[..., None]
            ok = torch.ones(h, w, device="cuda")
            if f.get("mask_path"):                             # 0: not trained with, so the picture is no judge there; its sky is
                ok = (P.mark({"mark": P.scene / f["mask_path"]}, w, h) > 0.5).float()
            ok = torch.maximum(ok, (m > 0.9).float())[..., None]
        x, a = draw(raster, T, torch.cat([T["colour"], T["rest"]], 1), cam, degree)
        x = x + (1 - a[..., None]) * behind
        loss = 0.8 * ((x - y).abs() * ok).mean() + 0.2 * (1 - ssim(x * ok, y * ok)) + cover * (a * m).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        with torch.no_grad():
            T["size"].copy_(torch.minimum(T["size"], first + SWELL))
            seen.append((float(loss), float((a * m).sum() / m.sum()) if m.mean() > 0.01 else np.nan))
        for g in opt.param_groups:
            g["lr"] *= 0.1 ** (1 / steps)
        if i % 250 == 249 or i in (20, steps - 1):
            last = np.array(seen[-250:])
            c = last[:, 1][np.isfinite(last[:, 1])]
            print(f"  step {i + 1}: error {last[:, 0].mean():.4f}, cover before the sky {c.mean() if len(c) else 0:.3f}, {time.time() - t0:.0f} s", flush=True)
    return {k: v.detach() for k, v in T.items()}


def kept_paint(path, n, ply):
    """The paint of an earlier run, when it was weighed for this file."""
    if not path.is_file() or path.stat().st_mtime < Path(ply).stat().st_mtime:
        return None
    with np.load(path) as z:
        return torch.tensor(z["paint"], device="cuda") if len(z["paint"]) == n else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path, help="scene folder with transforms.json")
    ap.add_argument("ply", type=Path, help="the trained scene")
    ap.add_argument("sky", type=Path, help="sky.ply of sky_splats.py")
    ap.add_argument("--marks", type=Path, required=True, help="folder with the sky marks (sky_marks.py)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--share", type=float, default=0.5)
    ap.add_argument("--steps", type=int, default=3000)
    ap.add_argument("--cover", type=float, default=0.3)
    ap.add_argument("--photos", type=float, default=0.15, help="this part of the looks goes to the person's own photos")
    ap.add_argument("--most", type=int)
    ap.add_argument("--paint", type=Path)
    ap.add_argument("--own", nargs="*", default=[], help="names of the person's own pictures, when views.json does not say it")
    a = ap.parse_args(argv)
    frames = sky.pictures(a.scene, a.marks, a.own)
    raster = sky.need_card("put_sky.py")
    if a.out.resolve() in (a.ply.resolve(), a.sky.resolve()):
        io.die("--out must be a new file: the scene you have stays as it is")
    lev = sky.level(a.scene, frames)
    print(f"up is {np.round(lev['A'][2], 3).tolist()}, from {lev['how']}")
    if a.most and a.most < len(frames):
        some = set(np.linspace(0, len(frames) - 1, a.most).round().astype(int).tolist())
        frames = [f for i, f in enumerate(frames) if i in some or f["walk"]]
    P = Pictures(a.scene, frames, lev["A"][2])
    s, d = load(a.ply), load(a.sky)
    eye = torch.tensor(lev["eye"], dtype=torch.float32, device="cuda")
    radius = float((d["means"] - eye).norm(dim=1).quantile(0.01)) if len(d["means"]) < 10_000_000 else float((d["means"] - eye).norm(dim=1).min())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    paint_file, folder = a.paint or a.out.with_name(a.out.stem + "_paint.npz"), a.out.with_name(a.out.stem + "_marks")
    paint = kept_paint(paint_file, len(s["means"]), a.ply)
    if paint is None:
        paint = weigh_all(raster, s, P, frames, folder)
        np.savez(paint_file, paint=paint.cpu().numpy(), marks=str(folder.resolve()))
    else:
        with np.load(paint_file) as z:
            folder = Path(str(z["marks"]))
        print(f"the paint is taken from {paint_file}, the marks from {folder}")
    for f in frames:
        m = folder / f"{even.stem(f)}.png"
        f["mark"] = m if m.is_file() else None
    P.frames = [f for f in frames if f["mark"]]
    if not P.frames:
        io.die(f"no corrected mark in {folder}: delete {paint_file} and start again")
    share = paint[:, 0] / paint.sum(1).clamp_min(1e-6)
    beyond = (s["means"] - eye).norm(dim=1) > 0.95 * radius
    hidden = float(paint[beyond, 1].sum() / paint[:, 1].sum().clamp_min(1e-6))
    if hidden > 0.01:
        io.die(f"{100 * hidden:.0f} % of the things stand farther away than the new sky ({radius:.0f} units), it would hide them: "
               "make the sky again with a larger --radius")
    keep = (share <= a.share) & ~beyond
    print(f"{int((~keep).sum())} splats of the old sky go ({int(beyond.sum())} of them stood behind the new one), {int(keep.sum())} stay; "
          f"{int((paint.sum(1) < 1).sum())} paint nothing in these pictures")
    first = int((~keep).sum())
    s = {k: v[keep] for k, v in s.items()}
    del paint, share, beyond, keep
    torch.cuda.empty_cache()
    s = without_hidden(raster, s, P, a.share, first)
    if a.steps:
        s = fit(raster, s, d, P, a.steps, a.cover, a.photos)
        solid = torch.sigmoid(s["solid"]) > 0.01
        print(f"faded away: {int((~solid).sum())} splats")
        s = {k: v[solid] for k, v in s.items()}
    save(a.out, [s, d])
    print(f"written: {a.out}, {len(s['means'])} splats of the scene and {len(d['means'])} of the sky")
    return 0


if __name__ == "__main__":
    sys.exit(main())
