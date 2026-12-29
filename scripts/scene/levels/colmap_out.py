#!/usr/bin/env python3
"""The pictures and cameras of a finished scene as one archive in the layout of COLMAP, so that anybody can train on, or train anew in another program.

  python scripts/scene/levels/colmap_out.py SCENE.ply DATA --turn 0,0,180 --out FOLDER/NAME-colmap.zip [--held FILE [--held-from FILE]]

make_levels.py calls this as its last part; alone it is for a scene whose other files are there already.

SCENE.ply   the finished scene as it came out of the training, not turned
DATA        the folder of that training: transforms.json and the pictures, or images/ and sparse/0/ of COLMAP
--turn      the same three angles as for the handed-over NAME.ply, which must lie beside the archive (or --ply)

In the archive:
  images/NAME.jpg          every picture once, byte for byte, under its own ``name`` in transforms.json (files of two requests may be called alike)
  masks/NAME.jpg.png       only for pictures that hide something: white = use, black = do not
  sparse/0/cameras.bin, images.bin, points3D.bin   cameras (PINHOLE), poses, and points with their tracks
  test.txt                 the pictures the scene was not trained on (transforms_kept_out.json in DATA, or --held), one name in a line
  README.txt               what lies where

The world of the archive is the world of the turned NAME.ply: a training that begins from both needs nothing else.

The points come from the finished scene, not from matching pictures: solid splats, evenly spread as seen from the cameras, not where splats are dense. A picture has seen a point when the
depth drawn from the scene at its camera agrees with it, and its mask and sky mark do not hide it. Programs that cut a large scene into parts need these tracks.

Then colmap_check.py reads the archive back with a reader of its own, draws the turned scene from cameras of the archive and compares it with the pictures in it. Only then the archive gets its name.
Needs an NVIDIA card with gsplat. Exit code 0: done and checked; 1: a check failed; 2: wrong input.
"""
from __future__ import annotations

import argparse
import io as memory
import json
import os
import struct
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):   # before numpy, see make_levels.py
    os.environ.setdefault(_name, "2")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import level_files as files  # noqa: E402
from level_files import io  # noqa: E402

SOLID = 0.5                                                    # opacity from which a splat is a place and not haze
MORE = 3                                                       # so many times the wanted points are looked at: many splats lie inside of things, where no picture sees them
WIDE = 640                                                     # the depth is drawn about so wide
KEPT = "transforms_kept_out.json"                              # what atlas_to_scene.py --keep-out keeps back from the training, beside transforms.json
FULL = 0.7                                                     # so much of a pixel must be covered before its depth counts
BAD = set('\\:*?"<>|')


# --- the pictures --------------------------------------------------------------------------------------------------
def names_of(frames):
    """A name for every frame, without its ending: its own ``name``, otherwise its place under the folder that all pictures share."""
    parts = [Path(f["file_path"]).with_suffix("").parts for f in frames]
    same = 0
    while all(len(p) > same + 1 for p in parts) and len({p[same] for p in parts}) == 1:
        same += 1
    return [str(f.get("name") or "_".join(x for x in p[same:] if x not in ("..", "."))) for f, p in zip(frames, parts)]


def listed(file):
    """The names in a list of held-back pictures: a JSON list, the keys of a JSON object, or one name in a line. None when the file holds frames with cameras."""
    text = Path(file).read_text(encoding="utf-8") if Path(file).is_file() else io.die(f"{file} does not exist")
    try:
        d = json.loads(text)
    except ValueError:
        return [x.strip() for x in text.splitlines() if x.strip()]
    if isinstance(d, dict) and "frames" in d or isinstance(d, list) and d and isinstance(d[0], dict):
        return None
    return [str(x) for x in d]


def gather(data, held=None, held_from=None):
    """Every picture once: (name in the archive, file, mask, sky mark, camera to world, (fx, fy, cx, cy), w, h, held back or not)."""
    def read(folder, F):
        return [dict(f, file=Path(folder) / f["file_path"], mask=Path(folder) / f["mask_path"] if f.get("mask_path") else None, sky=Path(folder) / f["sky_path"] if f.get("sky_path") else None) for f in F]
    held = held or (Path(data) / KEPT if (Path(data) / KEPT).is_file() else None)
    names = listed(held) if held else []
    source = Path(held_from or held) if held_from or names is None else None
    F = read(data, files.frames_of(data))
    more = read(source.parent, io.frames_of(source.parent, source.name)) if source else []
    for f, n in zip(F + more, names_of(F + more)):             # both lists together, or two pictures without a name could get the same one
        f.update(name=n, held=False)
    if held:
        more = {f["name"]: f for f in more}
        names = list(more) if names is None else names
        have = {f["name"] for f in F}
        lost = [n for n in names if n not in have and n not in more]
        if lost:
            io.die(f"{len(lost)} held-back pictures have no camera, {lost[0]} first. --held-from FILE names the transforms.json, or list of frames, that knows them")
        for f in F:
            f["held"] = f["name"] in set(names)
        F += [dict(more[n], held=True) for n in names if n not in have]
    out, seen = [], {}
    for f in F:
        if BAD & set(f["name"]) or ".." in f["name"] or f["name"].startswith("/"):
            io.die(f"a picture is called {f['name']!r}: that cannot be the name of a file")
        R = f["M"][:3, :3]
        if np.abs(R @ R.T - np.eye(3)).max() > 1e-3 or np.linalg.det(R) < 0:
            io.die(f"the camera of {f['name']} is no turn: its axes are stretched or mirrored")
        twin = seen.get(f["name"].lower())
        if twin:
            if twin["file"] == f["file"] and np.allclose(twin["M"], f["M"]):
                continue                                       # put in several times so that it is learnt more often
            io.die(f"two pictures are called {f['name']}: {twin['file']} and {f['file']}. Give every frame a name of its own (\"name\" in transforms.json)")
        seen[f["name"].lower()] = f
        out.append(dict(name=f["name"] + f["file"].suffix, file=f["file"], mask=f["mask"], sky=f["sky"], M=f["M"], k=tuple(float(f[x]) for x in ("fl_x", "fl_y", "cx", "cy")), w=int(f["w"]), h=int(f["h"]),
                        held=f["held"]))
    return out


def white(path, w, h):
    """A mark as yes and no at the size of the picture."""
    with Image.open(path) as im:
        im = im.convert("L")
        return np.asarray(im if im.size == (w, h) else im.resize((w, h), Image.NEAREST)) > 127


def teaches(f, w, h):
    """Where a picture may have seen a point, at the size of the drawn depth."""
    m = np.ones((h, w), bool)
    if f["mask"]:
        m &= io.pick(white(f["mask"], f["w"], f["h"]), w, h)
    if f["sky"] and f["sky"].is_file():
        m &= ~io.pick(white(f["sky"], f["w"], f["h"]), w, h)
    return m


# --- points and what sees them (card) -----------------------------------------------------------------------------
def places(s, C, want, L):
    """The numbers of about ``want`` solid splats, one in every cell of a grid. The cells are of one size within a middle viewing distance of the nearest camera and twice as large with
    every doubling of the distance: so a wall far away gets as many points as it looks large, and a dense corner no more than its share."""
    torch = L.torch
    i = (s["solid"].sigmoid() > SOLID).nonzero()[:, 0]
    if len(i) <= want:
        return i
    X, w = s["means"][i], L.light({k: s[k][i] for k in L.KEYS})[0]
    far = torch.cat([torch.cdist(x, C).amin(1) for x in X.split(50_000)]).clamp(1, 2.0 ** 40).log2().floor()

    def cells(size):
        q = torch.floor(X / (size * 2 ** far)[:, None]).clamp(-2 ** 18, 2 ** 18 - 1).long() + 2 ** 18
        return ((far.long() * 2 ** 19 + q[:, 0]) * 2 ** 19 + q[:, 1]) * 2 ** 19 + q[:, 2]
    low, high = 1e-5, 10.0
    for _ in range(18):
        size = (low * high) ** 0.5
        n = len(cells(size).unique())
        if want <= n <= 1.05 * want:
            break
        low, high = (size, high) if n > want else (low, size)
    o = w.argsort(descending=True)                             # the splat that paints most speaks for its cell
    c, back = cells(size)[o].sort(stable=True)
    first = torch.ones(len(c), dtype=torch.bool, device=c.device)
    first[1:] = c[1:] != c[:-1]
    return i[o[back[first]]]


def watch(s, X, F, unit, agree, cores, L):
    """Which picture sees which of the points X: numbers of the picture and of the point, and the distance. The depth of the scene at the camera must agree within ``agree`` of the distance."""
    torch, out = L.torch, []
    with torch.no_grad(), ThreadPoolExecutor(cores) as pool:
        for a in range(0, len(F), 64):
            sizes = [(f["w"] // q, f["h"] // q, q) for f in F[a:a + 64] for q in (max(1, round(f["w"] / WIDE)),)]
            for i, (f, (w, h, q), m) in enumerate(zip(F[a:a + 64], sizes, pool.map(lambda x: teaches(x[0], *x[1][:2]), zip(F[a:a + 64], sizes))), a):
                M = L.card(f["M"])
                M[:3, 3] /= unit
                z = -((s["means"] - M[:3, 3]) @ M[:3, 2])
                d = L.draw(s, (M, f["k"], f["w"], f["h"]), q, torch.stack([z, torch.ones_like(z)], 1))[0][0]
                d = torch.where((d[1] > FULL) & torch.from_numpy(m).to(d.device), d[0] / d[1].clamp_min(1e-6), torch.full_like(d[0], -1.0))
                x = (X - M[:3, 3]) @ M[:3, :3]
                z = -x[:, 2]
                u, v = (f["k"][0] * x[:, 0] / z + f["k"][2]) / q, (f["k"][3] - f["k"][1] * x[:, 1] / z) / q
                j = ((z > L.NEAR) & (u > 0) & (u < w) & (v > 0) & (v < h)).nonzero()[:, 0]
                j = j[(d[v[j].long(), u[j].long()] - z[j]).abs() <= agree * z[j]]
                out.append((np.full(len(j), i, np.int32), j.cpu().numpy().astype(np.int32), z[j].cpu().numpy()))
    return tuple(np.concatenate(x) for x in zip(*out))


def place_in(group, order):
    """The number of each entry within its group, counted along ``order`` (sorted by group)."""
    g = group[order]
    start = np.flatnonzero(np.r_[True, g[1:] != g[:-1]]) if len(g) else np.zeros(0, int)
    n = np.empty(len(g), np.int64)
    n[order] = np.arange(len(g)) - np.repeat(start, np.diff(np.r_[start, len(g)]))
    return n


def choose(img, pt, z, want, most, least, seed=0):
    """Which observations are kept: at most ``most`` in a picture and ``want`` points, each seen by at least ``least`` pictures. The nearest looks at a point come first, then those of points
    that few pictures see: a point that everybody sees loses most of its looks and still has enough."""
    rng = np.random.default_rng(seed)
    n = np.bincount(pt) if len(pt) else np.zeros(1, int)
    good = np.flatnonzero(n >= least)
    if len(good) > want:
        good = rng.choice(good, want, replace=False)
    keep = np.isin(pt, good)
    img, pt, z = img[keep], pt[keep], z[keep]
    first = place_in(pt, np.lexsort((z, pt))) < least
    chance = rng.random(len(pt)) ** n[pt] + 2.0 * first
    keep = place_in(img, np.lexsort((-chance, img))) < most
    img, pt = img[keep], pt[keep]
    n = np.bincount(pt, minlength=1)
    keep = n[pt] >= least
    img, pt = img[keep], pt[keep]
    o = np.lexsort((pt, img))
    return img[o], pt[o]


# --- the files of COLMAP ------------------------------------------------------------------------------------------
def pose(M, R):
    """World to camera of COLMAP (right, down, ahead) from camera to world (right, up, back) in the turned world: quaternion with w first, and the shift."""
    U, _, V = np.linalg.svd(R @ M[:3, :3])
    A = (U @ V * [1.0, -1.0, -1.0]).T
    t = np.array([1 + A[0, 0] + A[1, 1] + A[2, 2], 1 + A[0, 0] - A[1, 1] - A[2, 2], 1 - A[0, 0] + A[1, 1] - A[2, 2], 1 - A[0, 0] - A[1, 1] + A[2, 2]])
    x, y, z = A[2, 1] - A[1, 2], A[0, 2] - A[2, 0], A[1, 0] - A[0, 1]
    a, b, c = A[0, 1] + A[1, 0], A[0, 2] + A[2, 0], A[1, 2] + A[2, 1]
    q = np.array([[t[0], x, y, z], [x, t[1], a, b], [y, a, t[2], c], [z, b, c, t[3]]])[int(t.argmax())]
    q = q / np.linalg.norm(q) * (1 if q[0] >= 0 else -1)
    w, x, y, z = q
    A = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                  [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])      # what a reader will make of q: the pixels are counted with this one
    return q, -A @ (R @ M[:3, 3]), A


def model(F, R, X, rgb, img, pt):
    """cameras.bin, images.bin and points3D.bin. X: the points in the turned world; img, pt: which picture sees which point, sorted by picture."""
    kinds = {}
    ids = [kinds.setdefault((f["w"], f["h"], *(round(k, 6) for k in f["k"])), len(kinds) + 1) for f in F]
    cameras = struct.pack("<Q", len(kinds)) + b"".join(struct.pack("<iiQQ4d", i, 1, *k) for k, i in kinds.items())      # 1 = PINHOLE
    used, number = np.unique(pt, return_inverse=True)
    X, rgb, images, at = X[used], rgb[used], [struct.pack("<Q", len(F))], np.searchsorted(img, np.arange(len(F) + 1))
    for i, f in enumerate(F):
        q, t, A = pose(f["M"], R)
        n = number[at[i]:at[i + 1]]
        x = X[n] @ A.T + t
        seen = np.empty(len(n), [("x", "<f8"), ("y", "<f8"), ("id", "<i8")])
        seen["x"], seen["y"], seen["id"] = f["k"][0] * x[:, 0] / x[:, 2] + f["k"][2], f["k"][1] * x[:, 1] / x[:, 2] + f["k"][3], n + 1
        images.append(struct.pack("<i7di", i + 1, *q, *t, ids[i]) + f["name"].encode() + b"\0" + struct.pack("<Q", len(n)) + seen.tobytes())
    o = np.argsort(number, kind="stable")
    track = np.stack([img[o] + 1, np.arange(len(img))[o] - at[img[o]]], 1).astype("<i4")
    start = np.searchsorted(number[o], np.arange(len(used) + 1))
    points = [struct.pack("<Q", len(used))]
    for j in range(len(used)):                                 # the error is 0 by right: the pixels are where the points are drawn, nobody measured them
        points.append(struct.pack("<Q3d3BdQ", j + 1, *X[j], *rgb[j], 0.0, start[j + 1] - start[j]) + track[start[j]:start[j + 1]].tobytes())
    return cameras, b"".join(images), b"".join(points)


README = """Pictures and cameras of the scene {name}, in the layout of COLMAP.

images/          {pictures} pictures
masks/           {masks} masks, called like their picture with .png behind it: white = use, black = do not. A picture without a mask is used whole
sparse/0/        cameras.bin (PINHOLE), images.bin, points3D.bin
{test}
World: the same place, size and turn as {name}.ply, so the two can be used together as they are. Poses are world to camera, camera axes right, down, ahead (COLMAP, OpenCV);
a pixel's middle is at .5, and the principal point is counted from the upper left corner.

Points: {points} solid places of the finished scene, evenly spread, with {tracks} looks at them. They were not found by matching pictures: a picture is said to see a point when the depth
of the finished scene agrees at its camera. So the error in points3D.bin is 0 by definition and says nothing about the cameras.
"""


def write_pictures(z, F):
    """images/ and masks/. Returns the number of masks."""
    n = 0
    for f in F:
        z.write(f["file"], f"images/{f['name']}")
        if f["mask"]:
            m = white(f["mask"], f["w"], f["h"])
            if not m.all():
                b = memory.BytesIO()
                Image.fromarray(m.astype(np.uint8) * 255).save(b, "PNG")
                z.writestr(f"masks/{f['name']}.png", b.getvalue())
                n += 1
    return n


def write(path, name, F, turn, s, unit, a, L, say=print):
    """The archive. ``s``: the scene on the card, not turned, in lengths of ``unit``."""
    t, R = time.time(), files.turning(turn)
    missing = [f["file"] for f in F for p in (f["file"], f["mask"]) if p and not p.is_file()]
    if missing:
        io.die(f"{len(missing)} pictures or masks are not there, {missing[0]} first")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED, allowZip64=True) as z, ThreadPoolExecutor(1) as pool:
        copied = pool.submit(write_pictures, z, F)             # the disk works while the card does
        C = L.card(np.array([f["M"][:3, 3] for f in F]) / unit)
        i = places(s, C, MORE * a.points, L)
        X = s["means"][i]
        img, pt, d = watch(s, X, F, unit, a.agree, a.cores, L)
        say(f"{len(i):,} places looked at from {len(F)} cameras: {len(img):,} looks agree in depth, {time.time() - t:.0f} s")
        img, pt = choose(img, pt, d, a.points, a.per_picture, a.least)
        if not len(pt):
            io.die("no picture sees a point of the scene: SCENE.ply and DATA do not belong together, or the scene was turned already")
        rgb = ((s["colour"][i] * L.SH + 0.5).clamp(0, 1) * 255).round().byte().cpu().numpy()
        three = model(F, R, (X.double().cpu().numpy() * unit) @ R.T, rgb, img, pt)
        masks = copied.result()
        for n, b in zip(("cameras", "images", "points3D"), three):
            z.writestr(f"sparse/0/{n}.bin", b)
        held = [f["name"] for f in F if f["held"]]
        if held:
            z.writestr("test.txt", "\n".join(held) + "\n")
        points = len(np.unique(pt))
        z.writestr("README.txt", README.format(name=name, pictures=len(F), masks=masks, points=f"{points:,}", tracks=f"{len(pt):,}",
                                               test=f"test.txt         the {len(held)} pictures that the scene was not trained on: measure with them\n" if held else ""))
    say(f"{len(F)} pictures, {len(held)} of them held back, {masks} masks, {points:,} points with {len(pt):,} looks, {time.time() - t:.0f} s")


def build(scene, F, part, name, turn, a, unit=None, say=print):
    """Writes the archive under the name ``part``. ``unit``: the middle viewing distance, when it is known."""
    import level_card as L
    L.need_card()
    L.torch.set_num_threads(a.cores)
    some = np.random.default_rng(3).choice(len(F), min(len(F), L.SHOT), replace=False)
    if not unit:
        unit = L.distance(L.load(scene), [(L.card(F[i]["M"]), F[i]["k"], F[i]["w"], F[i]["h"]) for i in some])
    write(part, name, F, turn, L.load(scene, unit), unit, a, L, say)


def proof(part, ply, a, say=print):
    """Reads the archive back and draws the handed-over scene from its cameras. Returns what is wrong, as sentences."""
    import colmap_check
    t = time.time()
    bad, facts = colmap_check.check(part, ply, a.cores)
    if not bad:
        say(f"read back: {facts}; {time.time() - t:.0f} s")
        bad, facts = colmap_check.look(part, ply)
        say(f"{Path(ply).name} drawn from cameras of the archive: {facts}")
    return bad


def add_options(g):
    g.add_argument("--held", type=Path, help="the pictures the scene was not trained on: a list of names (JSON or one in a line), or a file of frames with their cameras. They go in too and are listed in test.txt. "
                   "transforms_kept_out.json in DATA is taken by itself")
    g.add_argument("--held-from", type=Path, help="where the cameras of those names are, when DATA does not know them: a transforms.json or a list of frames")
    g.add_argument("--points", type=int, default=300_000, help="about so many points: enough to begin a training from, and few enough for programs that hold all tracks in memory")
    g.add_argument("--per-picture", type=int, default=2000, help="looks at points kept in one picture, about as many as COLMAP finds itself; 0 = all, which can make the archive a gigabyte larger")
    g.add_argument("--least", type=int, default=3, help="a point must be seen by so many pictures; two could agree by chance")
    g.add_argument("--agree", type=float, default=0.01, help="the depth drawn from the scene may differ by so much of the distance: more would let a picture see through thin walls")


def tidy(a, p):
    if a.points < 1 or a.per_picture < 0 or a.least < 2 or not 0 < a.agree < 0.2:
        p.error("--points and --per-picture must be positive, --least at least 2, --agree between 0 and 0.2")
    a.per_picture = a.per_picture or 2 ** 40


def main(argv=None):
    from make_levels import say, three
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scene", type=Path)
    p.add_argument("data", type=Path)
    p.add_argument("--turn", type=three, required=True, help="as for NAME.ply")
    p.add_argument("--out", type=Path, required=True, help="NAME-colmap.zip")
    p.add_argument("--ply", type=Path, help="the handed-over, turned scene; NAME.ply beside the archive when it is left out")
    p.add_argument("--cores", type=int, default=min(8, max(1, (os.cpu_count() or 2) // 2)))
    add_options(p)
    a = p.parse_args(argv)
    tidy(a, p)
    name = a.out.stem.removesuffix("-colmap")
    ply = a.ply or a.out.with_name(name + ".ply")
    files.look_into(a.scene)
    if not ply.is_file():
        io.die(f"{ply} is not there. The archive is checked against the handed-over scene: make_levels.py makes it")
    if a.out.exists():
        io.die(f"{a.out} is there already. Move it away first")
    F, t = gather(a.data, a.held, a.held_from), time.time()
    part = a.out.with_name(a.out.stem + ".part.zip")
    build(a.scene, F, part, name, a.turn, a, say=say)
    bad = proof(part, ply, a, say)
    for x in bad[:10]:
        print(f"error: {a.out.name}: {x}", file=sys.stderr)
    if bad:
        return 1
    part.replace(a.out)
    say(f"{a.out}: {a.out.stat().st_size / 1e6:.1f} MB, checked: OK; {time.time() - t:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
