#!/usr/bin/env python3
"""One drawing for a whole scene, led outward from the person's own photos. Any scene, inside or outside.

  python scripts/scene/even/carry_drawing.py SCENE --out NEW_SCENE --ply TRIAL.ply --marks MARKS [--light light.json] [--sheet carried.jpg]

A generator draws bark, plaster, gravel and grass anew in every request. The shapes agree, the fine lines do not; the training averages them, and a sharp frame
stays visible round every photo. Here every place of a surface gets the drawing of the first picture that saw it, counted from the person's own photos. Each later
picture gets that drawing laid over it by depth and adds its own only where nobody has drawn yet. Where the earlier picture saw the place from farther away, its
colours and large lines are taken and the fine lines of the new picture are kept, if the shapes of both agree; from then on these are the drawing. Next comes
always the picture of which most is drawn already, so every step into the unseen is small.

Nothing is led over water, glass, mirrors, screens and sky (--marks), over places without depth, over crumbs and loose leaves (their depth jumps from pixel to
pixel), nor where the large lines of two pictures differ: that is another thing, not another drawing.

--ply FILE       a scene trained once from these pictures (.ply), a short trial of some minutes is enough: its depth is used for all of them, so that they lie on
                 each other. Needs an NVIDIA card and gsplat.
--own-depth      instead of --ply: lay every picture by the depth it came with. Only when that depth is exact (a drawn scene, a scan). The depth a generator gives
                 is off by a percent or two; led by it, the lines of our forest agreed less with the photos than if nothing had been done.
--marks DIR ...  the folder of mark_surfaces.py, or folders of PNG files named as the pictures, 255 = no drawing may be led here
--light FILE     light.json of one_light.py: the pictures are brought into one light first. Not needed when SCENE is what --apply wrote.
--sheet FILE     some pictures as they were, with one drawing, and where a drawing was led (white). **Look at it before you train.**
--only N         stop after N pictures: look at the first 300 to 500 of a large scene, then start again without it; what is done is not done again.

It does not help every scene: compare both folders with same_drawing.py and train on the one whose pictures agree better.

NEW_SCENE is a scene folder that the trainer takes; SCENE stays as it is. images_one/ holds the new pictures, drawn/ where a drawing was led; a mask of vote.py is
opened there, because the place shows the common drawing now. Pictures that votes.json does not trust are neither changed nor asked. Pictures that are kept out for
judging stay as they were. Needs torch.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import even_io as even  # noqa: E402
from even_io import io  # noqa: E402

try:
    import torch
    import torch.nn.functional as T
except ImportError as e:
    io.die(f"{e}. This script needs torch; an NVIDIA card makes it fast, a processor is enough for a small scene")

DEV = "cuda" if torch.cuda.is_available() else "cpu"
SAME = 0.025                                                   # two depths are one surface when they differ by less than this share
STEEP = 8.3                                                    # a surface may lean so much away from the camera (tangent, 83 degrees); a greater step of depth is an edge
COLOUR = (0.035, 0.15)                                         # so much may the colours of a place differ (0 to 1): a fixed part and a share of its light
# Is it one thing, only drawn anew? Then its shapes agree at least so well, or there are only shapes weaker than this. First for a picture that saw the place about as finely,
# then for one from farther away, whose large lines go under our own fine ones.
ANEW, WEAK = 0.5, 0.02
ALIKE, NOTHING = 0.5, 0.006
MARKED = 0.35                                                  # from here on a mark counts
FINER = (0.92, 0.6, 0.36, 0.22)                                # rounds: first pictures that saw the place as finely as this one, then coarser and coarser ones


class Few(OrderedDict):
    """Keeps the last few results, the rest is made again when it is asked for."""

    def __init__(self, make, most):
        super().__init__()
        self.make, self.most = make, most

    def of(self, i):
        if i not in self:
            self.put(i, self.make(i))
        self.move_to_end(i)
        return self[i]

    def put(self, i, value):
        self[i] = value
        while len(self) > self.most:
            self.popitem(last=False)


def t32(x):
    return torch.as_tensor(np.asarray(x), dtype=torch.float32, device=DEV)


def blur(x, k):
    """Mean over 2k + 1 pixels both ways of a picture (h, w, colours)."""
    return T.avg_pool2d(T.pad(x.permute(2, 0, 1)[None], (k, k, k, k), mode="replicate"), 2 * k + 1, 1)[0].permute(1, 2, 0)


def shapes(a, b, m):
    """The shapes of 7 to 25 pixels in two pictures, round every place: how well they agree (correlation, -1 to 1) and how strong the stronger ones are (colours 0 to 1)."""
    a, b = ((blur(x.mean(-1, keepdim=True), 3) - blur(x.mean(-1, keepdim=True), 12)) * m for x in (a, b))
    ab, aa, bb = blur(a * b, 12), blur(a * a, 12), blur(b * b, 12)
    return (ab / (aa * bb).sqrt().clamp_min(1e-9))[..., 0], (torch.maximum(aa, bb) / blur(m, 12).clamp_min(1e-3)).sqrt()[..., 0]


def flat(z, focal):
    """Where a depth (inf = nothing known) is a surface and not an edge, a crumb or a leaf: how much it may change over 5 x 5 pixels depends on their size."""
    q = torch.where(torch.isfinite(z), z, torch.full_like(z, 1e9))[None, None]
    far, near = T.max_pool2d(q, 5, 1, 2)[0, 0], -T.max_pool2d(-q, 5, 1, 2)[0, 0]
    return torch.isfinite(z) & (far - near < min(0.1, 4 * STEEP / focal) * near)


class Scene:
    """The pictures that take part, their cameras, depth and marks."""

    def __init__(self, folder, F, out, light=None, marks=(), ply=None):
        self.folder, self.F, self.out, self.light, self.marks = Path(folder), F, Path(out), light or {}, list(marks)
        self.M = t32(np.stack([f["M"] for f in F]))
        self.splats = self.near = None
        if ply:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "growth"))
            import splat_depth
            self.renderer, self.splats = splat_depth, splat_depth.load(ply)
            z = [np.asarray(even.raw_depth(folder, f), np.float32) for f in F[::max(1, len(F) // 12)]]
            z = np.concatenate([q[np.isfinite(q) & (q > 0)][::97] for q in z])
            self.near = 0.02 * float(np.median(z)) if len(z) else 0.01
        size = max(f["w"] * f["h"] for f in F)
        free = (torch.cuda.mem_get_info()[0] - 1.8 * 2**30) * 0.9 if DEV == "cuda" else 1.5 * 2**30
        most = max(24, int(free / (size * (5 if DEV == "cuda" else 7))))
        self.depths, self.drawn, self.saving = Few(self._depth, most), Few(self._drawn, most), {}

    def path(self, i):
        return self.out / "images_one" / f"{even.stem(self.F[i])}.jpg"

    def _depth(self, i):
        f = self.F[i]
        if self.splats is not None:
            z = self.renderer.depth(self.splats, self.M[i:i + 1], (f["fl_x"], f["fl_y"], f["cx"], f["cy"]), f["w"], f["h"], self.near)[0]
        else:
            z = np.asarray(even.raw_depth(self.folder, f), np.float32)
            z = t32(io.pick(z, f["w"], f["h"]))
            z = torch.where(torch.isfinite(z) & (z > 0), z, torch.full_like(z, float("inf")))
        return z.half() if DEV == "cuda" and float(z[torch.isfinite(z)].max() if torch.isfinite(z).any() else 0) < 60000 else z

    def as_it_was(self, i):
        """The picture in the light of the scene, before any drawing is led over it."""
        f = self.F[i]
        x = np.asarray(Image.open(self.folder / f["file_path"]).convert("RGB"), np.float32) / 255
        t = None if f["walk"] else self.light.get(f["file_path"])
        return even.apply_light(x, t) if t else x

    def _drawn(self, i):
        if self.F[i]["walk"]:
            x = (self.as_it_was(i) * 255 + 0.5).astype(np.uint8)
        else:
            if i in self.saving:
                self.saving.pop(i).result()
            x = np.asarray(Image.open(self.path(i)))
        return torch.as_tensor(np.array(x), device=DEV)

    def solid(self, i):
        """1 where a drawing may be led, 0 on water, glass, mirrors and sky. Also says whether any mark of this picture is known."""
        f, ok, known = self.F[i], None, False
        ok = torch.ones(f["h"], f["w"], device=DEV)
        for d in self.marks:
            p = d / f"{even.stem(f)}.png"
            if p.is_file():
                m = t32(np.asarray(Image.open(p).convert("L"), np.float32) / 255)[None, None]
                ok, known = torch.minimum(ok, (T.interpolate(m, (f["h"], f["w"]), mode="bilinear")[0, 0] < MARKED).float()), True
        return ok, known


def who_sees_what(S, points):
    """Places drawn from the depth of every picture and how finely each picture sees them (pixels for one unit of length, 0 = hidden or outside)."""
    F, n, rng, P = S.F, len(S.F), np.random.default_rng(0), []
    each = max(4, min(44, points // n))
    for i, f in enumerate(F):
        z = np.asarray(even.raw_depth(S.folder, f))
        u, v = rng.random(each), rng.random(each)
        z = np.asarray(z[(v * z.shape[0]).astype(int), (u * z.shape[1]).astype(int)], np.float32)
        k = np.isfinite(z) & (z > 0)
        z, u, v = z[k], u[k] * f["w"], v[k] * f["h"]
        P.append(np.stack([(u - f["cx"]) / f["fl_x"] * z, -(v - f["cy"]) / f["fl_y"] * z, -z], -1) @ f["M"][:3, :3].T + f["M"][:3, 3])
    P = t32(np.concatenate(P))
    if not len(P):
        io.die("the pictures have no depth anywhere; without it nothing can be laid on anything")
    V = torch.zeros((n, len(P)), device=DEV)
    for i, f in enumerate(F):
        r = (P - S.M[i, :3, 3]) @ S.M[i, :3, :3]
        z = -r[:, 2]
        zz = z.clamp_min(1e-6)
        u, v = r[:, 0] / zz * f["fl_x"] + f["cx"], -r[:, 1] / zz * f["fl_y"] + f["cy"]
        ok = (z > 0) & (u > 3) & (v > 3) & (u < f["w"] - 3) & (v < f["h"] - 3)
        d = S.depths.of(i).float()[v.long().clamp(0, f["h"] - 1), u.long().clamp(0, f["w"] - 1)]
        V[i] = torch.where(ok & ((d - z).abs() < 0.03 * z), f["fl_x"] / zz, torch.zeros_like(z))
    return V


def make_order(V, walk):
    """The person's own pictures first; then always the picture of which most is drawn already, at least two thirds as finely as it sees the place itself.
    Returns the order and the share that was drawn when each added picture had its turn."""
    see = V > 0
    order = [i for i, w in enumerate(walk) if w]
    best = V[order].amax(0)
    left = torch.tensor([not w for w in walk], device=DEV)
    done = (see & (best[None] > V * 0.66)).sum(1).float()
    total, share = see.sum(1).clamp_min(1).float(), []
    for _ in range(int(left.sum())):
        s = torch.where(left, done / total, torch.full_like(done, -1.0))
        i = int(s.argmax())
        order.append(i)
        share.append(float(s[i]))
        left[i] = False
        new = (V[i] > best).nonzero()[:, 0]
        if len(new):
            v, was, now = V[:, new], best[new], V[i][new]
            done += ((v > 0) & (now[None] > v * 0.66)).sum(1) - ((v > 0) & (was[None] > v * 0.66)).sum(1)
            best[new] = now
    return order, share


def lay(S, s, t):
    """Picture s as camera t sees it, where both see the same surface, and how many pixels of s fall on one of t."""
    f, h = S.F[t], S.F[s]
    yy, xx = torch.meshgrid(torch.arange(f["h"], device=DEV) + 0.5, torch.arange(f["w"], device=DEV) + 0.5, indexing="ij")
    z, ds = S.depths.of(t).float(), S.depths.of(s).float()
    known = torch.isfinite(z)
    q = torch.where(known, z, torch.ones_like(z))
    p = torch.stack([(xx - f["cx"]) / f["fl_x"] * q, -(yy - f["cy"]) / f["fl_y"] * q, -q], -1) @ S.M[t, :3, :3].T + S.M[t, :3, 3]
    o = (p - S.M[s, :3, 3]) @ S.M[s, :3, :3]
    d = -o[..., 2]
    dd = d.clamp_min(1e-6)
    at = torch.stack([(o[..., 0] / dd * h["fl_x"] + h["cx"]) / h["w"] * 2 - 1, (-o[..., 1] / dd * h["fl_y"] + h["cy"]) / h["h"] * 2 - 1], -1)[None]

    def look(x, mode):
        return T.grid_sample(x[None], at, mode=mode, align_corners=False)[0]

    there = look(torch.where(torch.isfinite(ds), ds, torch.zeros_like(ds))[None], "nearest")[0]
    ok = known & (at[0].abs().amax(-1) < 0.985) & (d > 0) & (there > 0) & ((there - d).abs() < SAME * d) & (look(flat(ds, h["fl_x"])[None].float(), "nearest")[0] > 0.5) \
        & flat(z, f["fl_x"])
    return look(S.drawn.of(s).permute(2, 0, 1).float() / 255, "bicubic").permute(1, 2, 0).clamp(0, 1), ok, (h["fl_x"] / dd) / (f["fl_x"] / q)


def lead_into(S, t, sources, solid):
    """Picture t with the drawing of the earlier pictures ``sources`` (the earliest first). Returns the picture and where a drawing was led."""
    im = t32(S.as_it_was(t))
    base, got = im.clone(), torch.zeros(im.shape[:2], device=DEV)
    fine, finer, laid = im - blur(im, 3), im - blur(im, 1), {}
    for least in FINER:
        for s in sources:
            if float(got.mean()) > 0.985:
                break
            if s not in laid:
                laid[s] = lay(S, s, t)
            L, ok, size = laid[s]
            ok = ok & (size > least) & (got < 0.5) & (solid > 0.5)
            if float(ok.float().mean()) < 1e-4:
                continue
            m = ok.float()[..., None]
            weight = blur(m, 9).clamp_min(1e-3)
            mine = blur(im * m, 9) / weight
            ok = ok & ((blur(L * m, 9) / weight - mine).abs().mean(-1) < COLOUR[0] + COLOUR[1] * mine.mean(-1))          # the same thing, only drawn anew?
            agree, strong = shapes(L, im, m)
            ok = ok & torch.where(size > 0.6, (agree > ANEW) | (strong < WEAK), (agree > ALIKE) | (strong < NOTHING))      # and not another thing at the same place
            if least < 0.9:                                                                                   # coarser: its large lines, our own fine ones
                L = L + torch.where((size > 0.6)[..., None], finer * ((1 - size) * 2.5).clamp(0, 1)[..., None], fine)
            base = torch.where(ok[..., None], L, base)
            got = torch.where(ok, torch.ones_like(got), got)
    soft = (T.avg_pool2d(got[None, None], 7, 1, 3)[0, 0] * got)[..., None]
    return (base * soft + im * (1 - soft)).clamp(0, 1), got


def write(S, i, picture, got):
    """The picture last and in one move: a stopped run goes on where it stood."""
    f, p = S.F[i], S.path(i)
    Image.fromarray(got).save(S.out / "drawn" / f"{even.stem(f)}.png")
    if f.get("mask_path") and (S.folder / f["mask_path"]).is_file():
        m = np.asarray(Image.open(S.folder / f["mask_path"]).convert("L").resize((f["w"], f["h"]), Image.NEAREST))
        Image.fromarray(np.maximum(m, got)).save(S.out / "masks_one" / f"{even.stem(f)}.png", compress_level=1)
    part = p.with_suffix(".part")
    Image.fromarray(picture).save(part, format="JPEG", quality=95, subsampling=0)
    part.replace(p)


def carry(S, order, share, seen, sources=16, only=0):
    """All added pictures, in order. Returns the numbers of those that are done and how much of each was led over (None: done in an earlier run)."""
    own = sum(f["walk"] for f in S.F)
    rank, done, blind, t0 = {i: k for k, i in enumerate(order)}, {}, 0, time.time()
    pool = ThreadPoolExecutor(6)
    todo = order[own:own + only] if only else order[own:]
    fresh = []
    for k, t in enumerate(todo, 1):
        if S.path(t).is_file():
            done[t] = None
            continue
        near = [int(s) for s in np.argsort(-seen[t], kind="stable") if rank[int(s)] < rank[t] and seen[t, s] > 0][:sources]
        solid, known = S.solid(t)
        blind += not known
        x, got = lead_into(S, t, sorted(near, key=rank.get), solid)
        x = (x * 255 + 0.5).to(torch.uint8)
        S.saving[t] = pool.submit(write, S, t, x.cpu().numpy(), (got * 255).to(torch.uint8).cpu().numpy())
        S.drawn.put(t, x)
        done[t] = float(got.mean())
        fresh.append(done[t])
        for i in [i for i, job in S.saving.items() if job.done()] + (list(S.saving)[:1] if len(S.saving) > 24 else []):
            if i in S.saving:
                S.saving.pop(i).result()
        if k % 100 == 0 or k == len(todo):
            print(f"  {k} of {len(todo)}, {(time.time() - t0) / len(fresh):.2f} s each; a drawing led over {np.mean(fresh[-100:]):.0%} of the last hundred", flush=True)
    for job in S.saving.values():
        job.result()
    S.saving.clear()
    pool.shutdown()
    if S.marks and blind:
        print(f"note: {blind} pictures have no marks at all; everything in them was taken for solid")
    return done


def sheet(S, done, to, rows=8, w=600):
    """As it was in one light | with one drawing | where it was led; from the start of the order to its end."""
    at = list(done)
    tiles = []
    for i in at[::max(1, len(at) // rows)][:rows]:
        a, b, m = (S.as_it_was(i) * 255 + 0.5).astype(np.uint8), np.asarray(Image.open(S.path(i))), np.asarray(Image.open(S.out / "drawn" / f"{even.stem(S.F[i])}.png"))
        row = np.concatenate([a, b, np.repeat(m[..., None], 3, 2)], 1)
        tiles.append(np.asarray(Image.fromarray(row).resize((3 * w, round(3 * w * row.shape[0] / row.shape[1])), Image.LANCZOS)))
    to.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate(tiles)).save(to, quality=90)


def mark_folders(given):
    out = []
    for d in given:
        if not d.is_dir():
            io.die(f"--marks: there is no folder {d}")
        inside = [d / n for n in ("not_solid", "sky") if (d / n).is_dir()]
        out += inside or [d]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="the new scene folder")
    ap.add_argument("--marks", type=Path, nargs="*", default=[])
    ap.add_argument("--light", type=Path)
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--ply", type=Path, help="a scene trained once from these pictures")
    how.add_argument("--own-depth", action="store_true", help="the depth of the pictures is exact: a drawn scene or a scan")
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--only", type=int, default=0)
    ap.add_argument("--own", nargs="*", default=[], help="names of the person's own pictures, when views.json does not say it")
    ap.add_argument("--sources", type=int, default=16, help="earlier pictures that may give a drawing to one picture")
    a = ap.parse_args(argv)
    if a.out.resolve() == a.scene.resolve():
        io.die("--out must be a new folder: the scene itself stays as it is")
    _, everything = even.pictures(a.scene, a.own)
    even.need_own(everything)
    F = [f for f in everything if f["trusted"]]
    if all(f["walk"] for f in F):
        io.die("there are no added pictures here, only the person's own: nothing has to be led anywhere")
    light, marks = io.read_json(a.light) if a.light else {}, mark_folders(a.marks)
    if not marks:
        print("note: no --marks. Water, glass, mirrors and sky are taken for solid surfaces; mark_surfaces.py finds them. Go on only when the scene has none.")
    if light and not any(f["file_path"] in light for f in F):
        io.die(f"{a.light} speaks of other pictures than {a.scene}")
    for d in ("images_one", "drawn", "masks_one"):
        (a.out / d).mkdir(parents=True, exist_ok=True)
    made_with = dict(scene=str(a.scene.resolve()), light=str(a.light), ply=str(a.ply), marks=[str(m) for m in marks], pictures=len(F), sources=a.sources)
    note = a.out / "carried.json"
    if note.is_file() and io.read_json(note).get("made_with") != made_with:
        io.die(f"{a.out} holds pictures made with other settings; give another folder, or delete that one")
    with torch.no_grad():
        S, t0 = Scene(a.scene, F, a.out, light, marks, a.ply), time.time()
        V = who_sees_what(S, 110_000)
        order, share = make_order(V, [f["walk"] for f in F])
        see = (V > 0).float()
        seen = (see @ see.T).cpu().numpy()
        del V, see
        print(f"{len(F)} pictures, {sum(f['walk'] for f in F)} of them the person's own; order made in {time.time() - t0:.0f} s. Drawn already when their turn comes: "
              f"half of them more than {np.median(share):.0%}, the worst tenth less than {np.quantile(share, 0.1):.0%}", flush=True)
        io.write_json(note, dict(made_with=made_with, order=[F[i]["file_path"] for i in order]))
        done = carry(S, order, share, seen, a.sources, a.only)
        if a.sheet:
            sheet(S, done, a.sheet)
            print(f"look at it before you train: {a.sheet}")
    if a.only and len(done) < len(F) - sum(f["walk"] for f in F):
        print(f"stopped after {len(done)} pictures as asked; start again without --only for the rest. {a.out} is no scene folder yet.")
        return 0
    new, masks = {}, {}
    for i in done:
        for n in F[i]["names"]:
            new[n] = f"images_one/{even.stem(F[i])}.jpg"
            if (a.out / "masks_one" / f"{even.stem(F[i])}.png").is_file():
                masks[n] = f"masks_one/{even.stem(F[i])}.png"
    even.write_scene(a.scene, a.out, new, masks)
    print(f"written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
