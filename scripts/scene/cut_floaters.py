#!/usr/bin/env python3
"""Cut out the splats that hang in the air. The judge is the pictures themselves, or a cleaner scene of the same place.

  python scripts/scene/cut_floaters.py SCENE.ply --scene scene/ --out cut.ply [--sky MARKS] [--outline 38 --around X Y Z R]
  python scripts/scene/cut_floaters.py SCENE.ply --judge CLEAN.ply --scene scene/ --out cut.ply [--measure]

Without --judge the frames alone decide, by their depth. --sky and --outline work in both ways:

--sky MARKS          folder with one mark for each picture (000.png, 255 = sky) in which thin things are spared (sky/sky_marks.py). What hangs before the sky goes, and so do the splats
                     that paint the sky: they are what veils a street and hangs round a mast. Put one common sky behind the scene afterwards (sky/README.md).
--outline N ..       these requests are one closed ring round a thin thing: a trident, a mast, a railing. Within R of X Y Z (scene coordinates) their word is final: what two of
--around X Y Z R     their pictures see outside the outline of the thing goes, whatever older pictures drew there. The pictures of the ring must have depth.

With a judge:

SCENE.ply  the sharp scene with scraps in the air.
CLEAN.ply  the judge: another scene from the same cameras that may be softer but knows where the air is free, for example a draft or refined run
           of `posedImages2Splats` (.spz works too) or a training with stronger penalties. Both must lie in the same coordinates.
scene/     the folder with transforms.json; its cameras are the places to look from, and the depth of its frames has the last word.

From each camera the judge is drawn small, in layers of depth, by a plain numpy program: each splat with its true size, shape and opacity. That tells
how far the judge's surface is on every pixel. A splat of SCENE nearer than 0.8 of that distance hangs in free air: a vote against it. A splat beside
the surface: a vote for it. A vote counts 1 / distance^2. A splat goes when the votes against it weigh more and at least three cameras saw through
it. Where the judge shows nothing solid, or matter at several distances (sky, holes, thin twigs before something), it has no word, and the splat stays.

A judge can lack things. Ours showed a low stump where the frames show a whole tree, and the first cut took half of the trunk away. So the frames are
asked too: their depth votes in the same way, and a splat with more votes for it than against it is never cut and never counted as rubbish. A pixel
without depth, or black in the mask that vote.py wrote, has no word. A folder without depth is said to be one, and then the judge decides alone.

--judge-alone  do not ask the frames.
--measure      also draws SCENE itself and prints which share of the drawn colour hangs before the judge's surface, before and after the cut.
               Without --out it only measures.
Refuses to write when more than 15 % of the splats would go, or when the two scenes or the depth of the frames do not fit (--force writes anyway).
Afterwards train a short time with fixed positions, so that colours and sizes close the small gaps; the command is printed at the end.
Then look at the scene before and after from the same places, also beside the walk: scores do not show a trunk that became thinner.
No graphics card is used. Needs numpy and Pillow. Exit code 0: done; 1: refused; 2: wrong input.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
import scene_io as io  # noqa: E402
from gigasplat.geometry.normals import quat_wxyz_to_matrix  # noqa: E402
from gigasplat.geometry.ply import read_header  # noqa: E402

NEARER, SAME, SAW = 0.8, 0.12, 3                               # free air: nearer than this share; beside a surface; so many cameras at least
ONE = 0.75                                                     # one surface: most of the light ends within so narrow a range of distances
LAYERS, SMALL, BLOCK = 128, 0.8, 200_000                       # layers of depth; half axis in pixels; evaluations at a time


class Splats:
    """What is needed to draw: centres, the three half axes, opacity."""

    def __init__(self, path, shapes=True):
        path = Path(path)
        if not path.is_file():
            io.die(f"{path} does not exist")
        try:
            if path.suffix.lower() == ".spz":
                from gigasplat.geometry.spz import read_spz
                s = read_spz(path)
                self.pos, scale, quat, op = s.pos, s.log_scale, s.quat, s.logit_opacity
            else:
                h = read_header(path)
                r = np.memmap(path, dtype=h.dtype, mode="r", offset=h.offset, shape=(h.count,))
                col = lambda *names: np.stack([np.asarray(r[n], np.float32) for n in names], 1)  # noqa: E731
                self.pos, op = col("x", "y", "z"), np.asarray(r["opacity"], np.float32)
                scale, quat = (col("scale_0", "scale_1", "scale_2"), col("rot_0", "rot_1", "rot_2", "rot_3")) if shapes else (None, None)
        except (ValueError, ImportError) as e:
            io.die(e if str(path.name) in str(e) else f"{path.name}: {e}")
        self.alpha = 1 / (1 + np.exp(-np.clip(op, -30, 30)))
        if shapes:
            self.axes = np.empty((len(self.pos), 3, 3), np.float32)
            for a in range(0, len(self.pos), 500_000):
                b = slice(a, a + 500_000)
                self.axes[b] = quat_wxyz_to_matrix(quat[b]) * np.exp(scale[b].astype(np.float64))[:, None, :]

            self.size = np.sqrt((self.axes ** 2).sum((1, 2)))

    def __len__(self):
        return len(self.pos)

    def take(self, keep):
        s = Splats.__new__(Splats)
        s.pos, s.axes, s.alpha, s.size = self.pos[keep], self.axes[keep], self.alpha[keep], self.size[keep]
        return s


def edges(near, far):
    return np.geomspace(max(near, far * 2e-3), far * 1.0001, LAYERS + 1)


def layers(S, cam, edge=None):
    """Optical depth of the splats summed up from the camera outwards: (pixels x layers, the edges of the layers)."""
    w, h, k, M = cam
    k = k.astype(np.float32)
    R = M[:3, :3].astype(np.float32)
    with io.ONE_AT_A_TIME:
        q = (S.pos - M[:3, 3].astype(np.float32)) @ R
    d = -q[:, 2]
    reach = 3 * S.size                                         # no splat reaches farther than this
    j = np.flatnonzero((d > 0.35 * reach) & (np.abs(q[:, 0]) - reach < d * max(k[2], w - k[2]) / k[0]) & (np.abs(q[:, 1]) - reach < d * max(k[3], h - k[3]) / k[1]))
    tau = np.zeros(w * h * LAYERS, np.float32)
    if not len(j):
        return tau.reshape(w * h, LAYERS), edges(1e-3, 1.0) if edge is None else edge
    q, d, al = q[j], d[j], S.alpha[j]
    with io.ONE_AT_A_TIME:
        A = S.axes[j].transpose(0, 2, 1) @ R                   # half axes in the camera, one per row
    x, y = q[:, 0] / d, q[:, 1] / d
    U = k[0] * (A[..., 0] + x[:, None] * A[..., 2]) / d[:, None]
    V = -k[1] * (A[..., 1] + y[:, None] * A[..., 2]) / d[:, None]
    a, b, c = (U * U).sum(1), (U * V).sum(1), (V * V).sum(1)
    u, v = k[0] * x + k[2], -k[1] * y + k[3]
    if edge is None:
        edge = edges(float(d.min()), float(d.max()))
    layer = np.clip(np.searchsorted(edge, d) - 1, 0, LAYERS - 1).astype(np.int32)
    big = np.sqrt((a + c) / 2 + np.sqrt((a - c) ** 2 / 4 + b * b))                     # the longer half axis in pixels

    def put(px, py, lay, t):
        np.add.at(tau, (py * w + px) * LAYERS + lay, -np.log1p(-np.minimum(t, 0.999)))

    # smaller than a pixel: what it covers is shared among the four pixels around its centre
    s = np.flatnonzero((big < SMALL) & (u > -0.5) & (u < w + 0.5) & (v > -0.5) & (v < h + 0.5))
    cover = al[s] * 2 * np.pi * np.sqrt(np.maximum(a[s] * c[s] - b[s] ** 2, 0))
    u0, v0 = np.floor(u[s] - 0.5).astype(np.int32), np.floor(v[s] - 0.5).astype(np.int32)
    fu, fv = u[s] - 0.5 - u0, v[s] - 0.5 - v0
    for ox, oy, part in ((0, 0, (1 - fu) * (1 - fv)), (1, 0, fu * (1 - fv)), (0, 1, (1 - fu) * fv), (1, 1, fu * fv)):
        px, py = u0 + ox, v0 + oy
        ok = (px >= 0) & (px < w) & (py >= 0) & (py < h)
        put(px[ok], py[ok], layer[s][ok], np.minimum(cover * part, al[s])[ok])
    # the others: the bell curve, widened by the pixel, at the middle of every pixel it reaches; very large ones at every fourth pixel
    for low, high, step in ((SMALL, 6.0, 1), (6.0, np.inf, 4)):
        n = np.flatnonzero((big >= low) & (big < high))
        a1, b1, c1, u1, v1 = (z[n] / step ** p for z, p in ((a, 2), (b, 2), (c, 2), (u, 1), (v, 1)))
        a1, c1 = a1 + 0.25, c1 + 0.25
        det = a1 * c1 - b1 * b1
        al1 = al[n] * np.sqrt(np.maximum((a1 - 0.25) * (c1 - 0.25) - b1 * b1, 0) / det)
        size, lay = np.ceil(2 * np.sqrt(np.maximum(a1, c1))).astype(int), layer[n]
        W, H = -(-w // step), -(-h // step)
        for r in np.unique(size):
            g = np.arange(-r, r + 1, dtype=np.int32)
            oy, ox = (o.ravel() for o in np.meshgrid(g, g, indexing="ij"))
            all_ = np.flatnonzero((size == r) & (al1 > 0.01))
            for i in range(0, len(all_), max(1, BLOCK // len(ox))):
                m = all_[i:i + max(1, BLOCK // len(ox))]
                px, py = np.floor(u1[m]).astype(np.int32)[:, None] + ox, np.floor(v1[m]).astype(np.int32)[:, None] + oy
                dx, dy = px + np.float32(0.5) - u1[m, None], py + np.float32(0.5) - v1[m, None]
                e = (c1[m, None] * dx * dx - 2 * b1[m, None] * dx * dy + a1[m, None] * dy * dy) / det[m, None]
                y1, x1 = np.nonzero((px >= 0) & (px < W) & (py >= 0) & (py < H) & (e < 6))
                t, px, py, lx = al1[m][y1] * np.exp(-0.5 * e[y1, x1]), px[y1, x1], py[y1, x1], lay[m][y1]
                if step == 1:
                    put(px, py, lx, t)
                    continue
                for ky in range(step):
                    for kx in range(step):
                        qx, qy = px * step + kx, py * step + ky
                        ok = (qx < w) & (qy < h)
                        put(qx[ok], qy[ok], lx[ok], t[ok])
    return np.cumsum(tau.reshape(w * h, LAYERS), 1), edge


def surface(S, cam):
    """Distance of the judge's surface on every pixel; 0 where it has no word: nothing solid there, or matter at several distances."""
    w, h = cam[:2]
    T, edge = layers(S, cam)
    middle = np.sqrt(edge[1:] * edge[:-1])
    at = lambda left: middle[(T >= -np.log(left)).argmax(1)]  # noqa: E731  how far one sees until this share of the light is left
    one = (T[:, -1] >= -np.log(0.1)) & (at(0.8) > ONE * at(0.3))
    return np.where(one, at(0.5), 0).astype(np.float32).reshape(h, w)


def choose(frames, most, width):
    """Up to ``most`` different cameras, spread over places and directions, each with its small picture size."""
    M = np.array([f["M"] for f in frames])
    _, i = np.unique(np.round(M, 6), axis=0, return_index=True)
    i = np.sort(i)
    X = np.concatenate([M[i, :3, 3] / max(float(M[i, :3, 3].std(0).max()), 1e-9), M[i, :3, 2]], 1)
    if len(i) > most:
        got, far = [0], ((X - X[0]) ** 2).sum(1)
        while len(got) < most:
            got.append(int(far.argmax()))
            far = np.minimum(far, ((X - X[got[-1]]) ** 2).sum(1))
        i = i[np.sort(got)]
    return [(*io.small(frames[n], width), frames[n]["M"]) for n in i]


def vote(X, cam, wall, close):
    """What one camera says about the centres: (numbers of the splats with a word, against or for, weight of the word)."""
    w, h, k, M = cam
    u, v, d = io.project(X, k.astype(np.float32), M)
    j = np.flatnonzero((d > 1e-4) & (u >= 1) & (u < w - 1) & (v >= 1) & (v < h - 1))
    at, d = v[j].astype(np.int64) * w + u[j].astype(np.int64), d[j]
    near, far = io.around(wall)
    gap = io.around((wall <= 0).astype(np.float32))[1] > 0     # beside a pixel without a word nothing is called free air
    near, far = near.ravel()[at], far.ravel()[at]
    against = ~gap.ravel()[at] & (d < NEARER * near)
    said = against | ((d > near * (1 - SAME)) & (d < far * (1 + SAME)))
    word = 1 / np.maximum(((X[j[said]] - M[:3, 3].astype(np.float32)) ** 2).sum(1), close)
    return j[said], against[said], word


def tally(count, jobs, ask, pool, at_once):
    """The votes of all jobs on ``count`` splats, a few jobs at a time: (weight against, weight for, how many saw through)."""
    no, yes, saw = np.zeros(count, np.float32), np.zeros(count, np.float32), np.zeros(count, np.int32)
    for a in range(0, len(jobs), at_once):
        for j, against, word in pool.map(ask, jobs[a:a + at_once]):
            no[j] += word * against
            yes[j] += word * ~against
            saw[j] += against
    return no, yes, saw


def with_depth(scene, frames):
    """The frames whose depth file is there, each picture once: a frame that is in several times has one voice."""
    F = [f for f in frames if f.get("depth_file_path") and (scene / f["depth_file_path"]).is_file()]
    return [F[g[0]] for g in io.groups([{**f, "file_path": f["depth_file_path"]} for f in F], scene)]


def frame_depth(scene, f, step, width):
    """(camera, depth) of a frame at the small size; 0 where the depth is not known or the mask is black: no word there."""
    w, h, k = io.small(f, width)
    z = io.pick(io.read_depth(scene / f["depth_file_path"], step), w, h)
    if f.get("mask_path"):
        if not (scene / f["mask_path"]).is_file():
            io.die(f"transforms.json names {f['mask_path']}, but the file is not there")
        z[io.pick(np.asarray(Image.open(scene / f["mask_path"]).convert("L")), w, h) < 128] = 0
    return (w, h, k, f["M"]), z


def against_judge(F, depth, cams, views):
    """How many times the distance of the judge's surface the depth of the frames is, in the middle over some frames: about 1 when both use one unit."""
    at = {c[3].tobytes(): i for i, c in enumerate(cams)}
    both = [(f, views[at[f["M"].tobytes()]]) for f in F if f["M"].tobytes() in at]
    r = [z[ok] / wall[ok] for f, wall in both[::max(1, len(both) // 20)] for z in [depth(f)[1]] for ok in [(z > 0) & (wall > 0)]]
    r = np.concatenate(r) if r else np.empty(0)
    return float(np.median(r)) if len(r) else 1.0


def in_front(S, rest, cam, wall):
    """Share of the drawn colour of S that comes from before the judge's surface, over the pixels where the judge shows one.
    Only the splats ``rest`` count, a part of S; the others, which the frames confirm, still hide what is behind them."""
    clear = wall.ravel() > 0
    if clear.mean() < 0.02:
        return None
    T, edge = layers(S, cam)
    T = T[clear]
    R = T if rest is S else layers(rest, cam, edge)[0][clear]
    n = np.searchsorted(edge, NEARER * wall.ravel()[clear], side="right") - 2          # the last layer that ends before the limit
    ends = -np.diff(np.exp(-T), axis=1, prepend=np.float32(1))                          # the share of the light that ends in each layer
    part = np.diff(R, axis=1, prepend=np.float32(0)) / np.maximum(np.diff(T, axis=1, prepend=np.float32(0)), 1e-9)
    return float((ends * part * (np.arange(LAYERS) <= n[:, None])).sum(1).mean())


def write_cut(src, dst, keep):
    """The same file without the splats that go: every property stays as it was."""
    h = read_header(src)
    with open(src, "rb") as f:
        head = f.read(h.offset)
    head, n = re.subn(rb"element vertex +\d+", b"element vertex %d" % int(keep.sum()), head)
    assert n == 1
    r = np.memmap(src, dtype=h.dtype, mode="r", offset=h.offset, shape=(h.count,))
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "wb") as f:
        f.write(head)
        for a in range(0, h.count, 500_000):
            f.write(r[a:a + 500_000][keep[a:a + 500_000]].tobytes())


def by_marks(a, X, frames, close, pool):
    """The splats that more pictures see before their sky than on a surface."""
    if not a.sky:
        return np.zeros(len(X), bool)
    F = [frames[g[0]] for g in io.groups(frames, a.scene)]
    F = [f for f in F if (a.sky / f"{Path(f['file_path']).stem}.png").is_file()]
    if not F:
        io.die(f"no mark in {a.sky} has the name of a picture of the scene")
    step = a.depth_step or io.notes_of(a.scene).get("depth_step", io.DEPTH_STEP)

    def ask(f):
        w, h, k = io.small(f, a.width)
        m = io.pick(np.asarray(Image.open(a.sky / f"{Path(f['file_path']).stem}.png").convert("L")), w, h) > 127
        sky = io.around((~m).astype(np.float32))[1] <= 0       # beside a thing nothing is called sky
        u, v, d = io.project(X, k.astype(np.float32), f["M"])
        j = np.flatnonzero((d > 1e-4) & (u >= 1) & (u < w - 1) & (v >= 1) & (v < h - 1))
        v, u, d = v[j].astype(int), u[j].astype(int), d[j]
        against, on = sky[v, u], np.zeros(len(j), bool)
        if f.get("depth_file_path") and (a.scene / f["depth_file_path"]).is_file():
            z = io.pick(io.read_depth(a.scene / f["depth_file_path"], step), w, h)[v, u]
            on = ~against & (z > 0) & (abs(d - z) < SAME * z)
        said = against | on
        return j[said], against[said], 1 / np.maximum(((X[j[said]] - f["M"][:3, 3].astype(np.float32)) ** 2).sum(1), close)

    no, yes, saw = tally(len(X), F, ask, pool, 2 * a.workers)
    gone = (no > yes) & (saw >= SAW)
    print(f"{gone.sum()} splats hang before the sky or paint it ({len(F)} marks)", flush=True)
    return gone


def by_outline(a, X, frames, gone):
    """Within the ball only the ring has a word: outside the outline in two of its pictures means gone, inside it means kept."""
    of = {n["file"]: n.get("request") for n in io.notes_of(a.scene)["frames"]}
    F = [f for f in with_depth(a.scene, frames) if of.get(f["file_path"]) in a.outline]
    if len(F) < 8:
        io.die(f"requests {a.outline} have {len(F)} pictures with depth in the scene; a ring needs at least 8 from all sides")
    step = a.depth_step or io.notes_of(a.scene).get("depth_step", io.DEPTH_STEP)
    ball = np.flatnonzero(((X - np.float32(a.around[:3])) ** 2).sum(1) < a.around[3] ** 2)
    outside = np.zeros(len(ball), np.int32)
    for f in F:                                                # in full size: a prong is a few pixels wide
        z = io.read_depth(a.scene / f["depth_file_path"], step)
        near = z
        for _ in range(3):
            near = io.around(near)[0]                          # 0: nothing stands within three pixels
        u, v, d = io.project(X[ball], [f["fl_x"], f["fl_y"], f["cx"], f["cy"]], f["M"])
        j = np.flatnonzero((d > 1e-4) & (u >= 0) & (u < z.shape[1]) & (v >= 0) & (v < z.shape[0]))
        t = near[v[j].astype(int), u[j].astype(int)]
        outside[j] += (t <= 0) | (d[j] < 0.9 * t)
    gone = gone.copy()
    gone[ball] = outside >= 2                                  # also what older pictures would cut stays when the ring shows it
    print(f"the ring ({len(F)} pictures) cuts {(outside >= 2).sum()} of the {len(ball)} splats round the thing", flush=True)
    return gone


def by_frames(a, frames, t0):
    """No judge: a splat goes when more frames look through it than see it on a surface."""
    F = with_depth(a.scene, frames)
    if len(F) < SAW:
        io.die(f"only {len(F)} pictures have depth; a splat goes only when at least {SAW} see through it. Give a cleaner scene as --judge")
    S, step = Splats(a.ply, shapes=False), a.depth_step or io.notes_of(a.scene).get("depth_step", io.DEPTH_STEP)
    print(f"{len(S)} splats, {len(F)} pictures with depth", flush=True)
    some = [z[z > 0] for _, z in (frame_depth(a.scene, f, step, 80) for f in F[::max(1, len(F) // 40)])]
    close = (0.1 * float(np.median(np.concatenate(some)))) ** 2
    with ThreadPoolExecutor(a.workers) as pool:
        no, yes, saw = tally(len(S), F, lambda f: vote(S.pos, *frame_depth(a.scene, f, step, a.width), close), pool, 2 * a.workers)
        gone, opaque = (no > yes) & (saw >= SAW), S.alpha > 0.5
        fits = float((yes > no)[opaque & (no + yes > 0)].mean()) if (opaque & (no + yes > 0)).any() else 0.0
        print(f"{gone.sum()} splats hang in free air; the pictures confirm {fits:.0%} of the opaque ones ({time.time() - t0:.0f} s)", flush=True)
        gone |= by_marks(a, S.pos, frames, close, pool)
    if a.around:
        gone = by_outline(a, S.pos, frames, gone)
    if (gone.mean() > a.most or fits < 0.5) and not a.force:
        print(f"REFUSED, nothing written: {gone.mean():.0%} of the splats would go and the pictures confirm {fits:.0%}. Do scene and pictures lie in the same place? Is the depth step right (--depth-step)? --force writes anyway")
        return 1
    write_cut(a.ply, a.out, ~gone)
    print(f"{a.out} written, {int((~gone).sum())} splats, {int(gone.sum())} are gone ({time.time() - t0:.0f} s). Look at it before and after from the same places"
          + ("; it has no sky of its own any more: put one behind it (sky/README.md)" if a.sky else ""))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path, metavar="SCENE.ply")
    ap.add_argument("--judge", type=Path, metavar="CLEAN.ply", help="a cleaner scene of the same place; without it the frames decide by their depth")
    ap.add_argument("--scene", type=Path, required=True, help="folder with transforms.json")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--sky", type=Path, metavar="MARKS", help="folder with the sky marks: what hangs before the sky goes too")
    ap.add_argument("--outline", type=int, nargs="+", default=[], metavar="N", help="requests that are one closed ring round a thin thing")
    ap.add_argument("--around", type=float, nargs=4, metavar=("X", "Y", "Z", "R"), help="where the thing of --outline stands, and how far it reaches")
    ap.add_argument("--measure", action="store_true", help="print the share of the drawn colour that hangs in the air")
    ap.add_argument("--judge-alone", action="store_true", help="do not ask the frames: what the judge lacks is cut too, also when every frame shows it")
    ap.add_argument("--depth-step", type=float, help="scene units per step of a 16-bit depth of the frames (default: from views.json, else 0.0025)")
    ap.add_argument("--cameras", type=int, default=240, help="look from at most so many of the cameras, spread out (default 240); fewer are faster and find less")
    ap.add_argument("--width", type=int, default=320, help="the judge is drawn this wide (default 320)")
    ap.add_argument("--most", type=float, default=0.15, help="refuse when a larger share of the splats would go (default 0.15)")
    ap.add_argument("--force", action="store_true", help="write in spite of a refusal")
    ap.add_argument("--workers", type=int, default=3, help="cameras drawn at the same time; each needs about 300 MB for a scene of two million splats")
    a = ap.parse_args(argv)
    if not (a.out or a.measure):
        io.die("nothing to do: give --out FILE.ply, or --measure, or both")
    if not a.judge and (a.measure or a.judge_alone):
        io.die("--measure and --judge-alone need a --judge")
    if bool(a.outline) != bool(a.around):
        io.die("--outline and --around belong together: which requests, and round which place")
    if a.ply.suffix.lower() != ".ply":
        io.die(f"{a.ply}: the scene to cut must be a .ply")
    if a.out and a.out.exists() and a.out.resolve() in (a.ply.resolve(), a.judge and a.judge.resolve()):
        io.die("--out must not be the scene or the judge itself")
    t0 = time.time()
    frames = io.frames_of(a.scene)
    if not a.judge:
        return by_frames(a, frames, t0)
    cams = choose(frames, a.cameras, a.width)
    J, S = Splats(a.judge), Splats(a.ply, shapes=a.measure)
    print(f"{len(S)} splats, judge {len(J)}, {len(cams)} cameras", flush=True)
    if len(cams) < SAW:
        io.die(f"only {len(cams)} different cameras; a splat goes only when at least {SAW} see through it")
    with ThreadPoolExecutor(a.workers) as pool:
        views = list(pool.map(lambda c: surface(J, c), cams))
        solid = np.mean([(z > 0).mean() for z in views])
        if solid == 0:
            io.die("the judge shows no surface from these cameras; do both scenes and transforms.json lie in the same coordinates?")
        close = (0.1 * float(np.median(np.concatenate([z[z > 0] for z in views])))) ** 2
        print(f"the judge shows one clear surface on {solid:.0%} of the pixels ({time.time() - t0:.0f} s)", flush=True)
        del J
        no, yes, saw = tally(len(S), range(len(cams)), lambda i: vote(S.pos, cams[i], views[i], close), pool, 2 * a.workers)
        gone = (no > yes) & (saw >= SAW)
        opaque = S.alpha > 0.5
        real, unit, F = np.zeros(len(S), bool), 1.0, [] if a.judge_alone else with_depth(a.scene, frames)
        if F:
            step = a.depth_step or io.notes_of(a.scene).get("depth_step", io.DEPTH_STEP)
            depth = lambda f: frame_depth(a.scene, f, step, a.width)  # noqa: E731
            unit = against_judge(F, depth, cams, views)
            ask = np.arange(len(S)) if a.measure else np.flatnonzero(gone)
            X = S.pos[ask]
            against, for_, _ = tally(len(ask), F, lambda f: vote(X, *depth(f), close), pool, 2 * a.workers)
            real[ask] = for_ > against
            print(f"the judge alone would cut {gone.sum()} splats ({gone.mean():.1%}). {(gone & real).sum()} of them are kept: the frames show them, the judge does not "
                  f"({len(F)} frames with depth, which is {unit:.2f} times the distance of the judge; {time.time() - t0:.0f} s)", flush=True)
            gone &= ~real
        gone |= by_marks(a, S.pos, frames, close, pool)
        if a.around:
            gone = by_outline(a, S.pos, frames, gone)
        if not F and not a.judge_alone:
            print("NOTE no frame of this folder has a depth file, so the judge decides alone: a thing that it lacks is cut, also when every frame shows it", flush=True)
        silent = (no + yes) == 0
        fits = float((yes > no)[opaque & ~silent].mean()) if (opaque & ~silent).any() else 0.0
        print(f"{gone.mean():.1%} of the splats hang in free air ({gone.sum()}), {gone[opaque].mean() if opaque.any() else 0:.1%} of the opaque ones; the judge has no word on "
              f"{silent.mean():.1%} and confirms {fits:.0%} of the opaque ones it can judge ({time.time() - t0:.0f} s)", flush=True)
        if a.measure:
            some = np.unique(np.linspace(0, len(cams) - 1, min(40, len(cams))).astype(int))
            for name, left in (("before the cut", ~np.zeros_like(gone)), ("after the cut", ~gone)) if a.out else (("in the scene", ~np.zeros_like(gone)),):
                T = S if left.all() else S.take(left)
                rest = S.take(left & ~real) if real.any() else T
                got = [x for x in pool.map(lambda i: in_front(T, rest, cams[i], views[i]), some) if x is not None]
                print(f"colour that hangs before the judge's surface, {name}: {np.mean(got):.1%} ({len(got)} cameras, {time.time() - t0:.0f} s)" if got else
                      "the judge shows no clear surface from these cameras, so nothing can be measured", flush=True)
    if not a.out:
        return 0
    refusal = f"{gone.mean():.0%} of the splats would go, more than {a.most:.0%}" if gone.mean() > a.most else \
        f"the judge confirms only {fits:.0%} of the opaque splats; the two scenes do not lie in the same place" if fits < 0.5 else \
        "" if 0.8 < unit < 1.25 else f"the depth of the frames is {unit:.2g} times the distance that the judge shows, so it protects nothing; is its step right (--depth-step)?"
    if refusal and not a.force:
        print(f"REFUSED, nothing written: {refusal}. Look at both scenes from the same camera first; --force writes anyway")
        return 1
    write_cut(a.ply, a.out, ~gone)
    steps = max(1200, 4 * len(frames))                         # about four looks at every picture; with one look new places stay dull
    print(f"{a.out} written, {int((~gone).sum())} splats. Now the repair with fixed positions; add the depth, mask and camera flags of your own training:")
    print(f"spirula train 3dgs --disable-viewer 1 --data {a.scene.as_posix()} --output-dir-prefix runs --output-dir-name repaired --init-ply {a.out.as_posix()} --means-lr 0 --means-lr-final 0 "
          f"--noise-lr 0 --noise-lr-final 0 --refine-start-iter 999999 --floater-suppression strong --num-iterations {steps}")
    print("Then look at the scene before and after from the same places, also from a few steps beside the walk: did a thing become thinner, or vanish? Scores do not show it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
