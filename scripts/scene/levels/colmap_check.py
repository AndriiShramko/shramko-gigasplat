#!/usr/bin/env python3
"""Is an archive in the layout of COLMAP whole, and does it lie where the handed-over scene lies? Its reader is its own: it shares nothing with colmap_out.py, which wrote the archive.

  python scripts/scene/levels/colmap_check.py NAME-colmap.zip NAME.ply [--no-card]

1. Every byte (checksums). Every picture of images.bin is there and opens at the size of its camera, none is there that images.bin does not know, masks fit their pictures.
2. Every look at a point is known to both sides (images.bin and points3D.bin), lies before the camera and in the picture, and the point is drawn on the very pixel that is stored.
3. The points lie on splats of NAME.ply: the two files have one world.
4. NAME.ply is drawn from cameras of the archive (NVIDIA card with gsplat) and must look clearly more like its picture than like the same picture turned by half a circle or mirrored.

Exit code 0: whole; 1: something is wrong, one line for each; 2: wrong input.
"""
from __future__ import annotations

import argparse
import io as memory
import struct
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

PIXEL = 0.01                                                   # a look may lie so far from its stored pixel
CLEAR = 2.0                                                    # dB by which the picture must win over its turned and mirrored copies
SHOWN = 8                                                      # cameras drawn


def rotation(q):
    """World to camera from a quaternion with w first."""
    w, v = q[0], np.asarray(q[1:])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + 2 * w * K + 2 * K @ K


def read(z):
    """The three files of sparse/0 as dictionaries: camera id -> (model, w, h, parameters), image id -> dict, point id -> (place, track)."""
    b, at = z.read("sparse/0/cameras.bin"), 8
    cameras = {}
    for _ in range(struct.unpack_from("<Q", b)[0]):
        i, kind, w, h = struct.unpack_from("<iiQQ", b, at)
        cameras[i] = (kind, w, h, struct.unpack_from("<4d", b, at + 24))
        at += 56
    if at != len(b):
        raise ValueError("cameras.bin is longer or shorter than it says")
    b, at, images = z.read("sparse/0/images.bin"), 8, {}
    for _ in range(struct.unpack_from("<Q", b)[0]):
        i, *p, camera = struct.unpack_from("<i7di", b, at)
        end = b.index(b"\0", at + 64)
        n = struct.unpack_from("<Q", b, end + 1)[0]
        flat = np.frombuffer(b, np.uint8, 24 * n, end + 9).reshape(n, 24)
        if i in images:
            raise ValueError(f"images.bin has the number {i} twice")
        images[i] = dict(q=p[:4], t=np.array(p[4:]), camera=camera, name=b[at + 64:end].decode(), xy=flat[:, :16].copy().view("<f8"), ids=flat[:, 16:].copy().view("<i8")[:, 0])
        at = end + 9 + 24 * n
    if at != len(b):
        raise ValueError("images.bin is longer or shorter than it says")
    b, at, points = z.read("sparse/0/points3D.bin"), 8, {}
    for _ in range(struct.unpack_from("<Q", b)[0]):
        i, x, y, v = struct.unpack_from("<Q3d", b, at)
        n = struct.unpack_from("<Q", b, at + 43)[0]
        points[i] = ((x, y, v), np.frombuffer(b, "<i4", 2 * n, at + 51).reshape(n, 2))
        at += 51 + 8 * n
    if at != len(b):
        raise ValueError("points3D.bin is longer or shorter than it says")
    return cameras, images, points


def size_of(z, name):
    """The size of a picture, after all of it was unpacked."""
    with Image.open(memory.BytesIO(z.read(name))) as im:
        im.load()
        return im.size


def on_splats(X, ply, some=2000):
    """How far the points lie from the nearest splat of a scene, as a share of their distance from the middle: the worst of ``some`` of them (at most 1, when there is none near)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from gigasplat.geometry.ply import raw_records
    rec = raw_records(ply)
    S = np.stack([rec[k] for k in "xyz"], 1).astype(np.float64)
    S = S[np.argsort(S[:, 0])]
    X = X[np.linspace(0, len(X) - 1, min(some, len(X))).astype(int)]
    size, worst = np.maximum(np.linalg.norm(X, axis=1), 1e-9), 0.0
    for x, r in zip(X, size):
        a, b = np.searchsorted(S[:, 0], (x[0] - 1e-4 * r, x[0] + 1e-4 * r))
        worst = max(worst, float(np.linalg.norm(S[a:b] - x, axis=1).min() / r) if b > a else 1.0)
    return worst


def check(path, ply=None, cores=4):
    """(what is wrong, as sentences; the numbers in one line)"""
    try:
        with zipfile.ZipFile(path) as z:
            return _check(z, ply, cores)
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, struct.error) as e:
        return [f"cannot be read: {type(e).__name__} {e}"], ""


def _check(z, ply, cores):
    bad, names, broken = [], z.namelist(), z.testzip()
    if broken:
        return [f"{broken} is damaged (its checksum is wrong)"], ""
    if len({n.lower() for n in names}) != len(names):
        bad.append("a file is in it twice")
    cameras, images, points = read(z)
    if not images or not points:
        return [*bad, f"it holds {len(images)} pictures and {len(points)} points"], ""
    named = [i["name"] for i in images.values()]
    if len({n.lower() for n in named}) != len(named):
        low = [n.lower() for n in named]
        bad.append(f"two pictures have one name: {next(n for n in low if low.count(n) > 1)}")
    there = {n[7:] for n in names if n.startswith("images/")}
    bad += [f"{n} has a camera and no picture" for n in sorted(set(named) - there)[:3]] + [f"images/{n} has no camera" for n in sorted(there - set(named))[:3]]
    fits = {}
    for i in images.values():
        c = cameras.get(i["camera"])
        if c is None or c[0] != 1:
            bad.append(f"{i['name']}: its camera is missing or no PINHOLE")
        elif i["name"] in there:
            fits[f"images/{i['name']}"] = (c[1], c[2])
            if f"masks/{i['name']}.png" in names:
                fits[f"masks/{i['name']}.png"] = (c[1], c[2])
    alone = [n for n in names if n.startswith("masks/") and n not in fits]
    if alone:
        bad.append(f"{alone[0]} belongs to no picture")
    with ThreadPoolExecutor(cores) as pool:
        for n, have in zip(fits, pool.map(lambda n: size_of(z, n), fits)):
            if have != fits[n]:
                bad.append(f"{n} is {have[0]} x {have[1]}, its camera {fits[n][0]} x {fits[n][1]}")
    held = z.read("test.txt").decode().split("\n")[:-1] if "test.txt" in names else []
    if set(held) - set(named):
        bad.append(f"test.txt names {sorted(set(held) - set(named))[0]}, which is not there")

    X = {i: p for i, (p, _) in points.items()}
    looks, tracks, worst, one_sided = 0, sum(len(t) for _, t in points.values()), 0.0, 0
    for i, m in images.items():
        looks += len(m["ids"])
        if not len(m["ids"]) or m["camera"] not in cameras:
            continue
        if any(int(j) not in X for j in m["ids"]):
            bad.append(f"{m['name']} sees a point that is not there")
            continue
        _, w, h, (fx, fy, cx, cy) = cameras[m["camera"]]
        if abs(np.linalg.norm(m["q"]) - 1) > 1e-6:
            bad.append(f"{m['name']}: its quaternion has not the length 1")
        x = np.array([X[int(j)] for j in m["ids"]]) @ rotation(m["q"]).T + m["t"]
        if (x[:, 2] <= 0).any():
            bad.append(f"{m['name']}: {int((x[:, 2] <= 0).sum())} of its points lie behind the camera")
            continue
        uv = np.stack([fx * x[:, 0] / x[:, 2] + cx, fy * x[:, 1] / x[:, 2] + cy], 1)
        worst = max(worst, float(np.abs(uv - m["xy"]).max()))
        if ((uv < 0) | (uv > [w, h])).any():
            bad.append(f"{m['name']}: points lie outside of the picture")
    for i, (_, t) in points.items():
        if len(t) < 2 or len(np.unique(t[:, 0])) != len(t):
            one_sided += 1
        else:
            one_sided += any(a not in images or k >= len(images[a]["ids"]) or images[a]["ids"][k] != i for a, k in t.tolist())
    if looks != tracks or one_sided:
        bad.append(f"images.bin holds {looks} looks, points3D.bin {tracks}, and {one_sided} points do not agree with their pictures")
    if worst > PIXEL:
        bad.append(f"a point is drawn {worst:.2f} pixels beside its stored place")
    facts = f"{len(images)} pictures ({len(held)} held back), {sum(n.startswith('masks/') for n in names)} masks, {len(cameras)} cameras, {len(points):,} points, {looks:,} looks, " \
            f"{looks / len(points):.1f} for a point, worst error {worst:.1e} pixels"
    if ply is not None:
        far = on_splats(np.array(list(X.values())), ply)
        facts += f", points at most {far:.1e} of their distance beside a splat"
        if far > 1e-5:
            bad.append(f"its points do not lie on the splats of {Path(ply).name} (up to {far:.1e} of their distance beside them): the two files have not one world")
    return bad, facts


def look(path, ply):
    """Draws the handed-over scene from cameras of the archive. (what is wrong, the numbers in one line)"""
    import level_card as L
    torch = L.torch
    L.need_card()
    s, won = L.load(ply), []
    with zipfile.ZipFile(path) as z, torch.no_grad():
        cameras, images, points = read(z)
        names = set(z.namelist())
        some = [i for i in images.values() if len(i["ids"]) > 20]
        for m in [some[k] for k in np.unique(np.linspace(0, len(some) - 1, min(SHOWN, len(some))).astype(int))] if some else []:
            _, w, h, (fx, fy, cx, cy) = cameras[m["camera"]]
            V = np.eye(4)
            V[:3, :3], V[:3, 3] = rotation(m["q"]), m["t"]
            near = float(np.median((np.array([points[int(j)][0] for j in m["ids"]]) @ V[:3, :3].T + V[:3, 3])[:, 2])) * L.NEAR
            q = max(1, round(w / 640))
            x = L.rasterization(s["means"], s["turn"], s["size"].exp(), s["solid"].sigmoid(), (s["colour"] * L.SH + 0.5).clamp_min(0), L.card(V)[None],
                                L.card([[fx / q, 0, cx / q], [0, fy / q, cy / q], [0, 0, 1]])[None], w // q, h // q, sh_degree=None, near_plane=near, far_plane=1e10, packed=True)[0][0]
            x = x.clamp(0, 1).cpu().numpy()

            def small(name, mode):
                with Image.open(memory.BytesIO(z.read(name))) as im:
                    return np.asarray(im.convert(mode).crop((0, 0, q * (w // q), q * (h // q))).resize((w // q, h // q), Image.BOX), np.float64) / 255
            y = small(f"images/{m['name']}", "RGB")
            mask = small(f"masks/{m['name']}.png", "L") > 0.99 if f"masks/{m['name']}.png" in names else np.ones(y.shape[:2], bool)
            db = []
            for turned in (lambda v: v, lambda v: v[::-1, ::-1], lambda v: v[:, ::-1], lambda v: v[::-1]):
                on = mask & turned(mask)
                db.append(-10 * np.log10(max(((x - turned(y))[on] ** 2).mean(), 1e-10)) if on.any() else np.nan)
            won.append(db)
    if not won:
        return ["no picture of it sees enough points to be drawn"], ""
    r = np.nanmean(won, 0)
    facts = f"{r[0]:.1f} dB against {len(won)} pictures; turned by half a circle {r[1]:.1f}, mirrored {r[2]:.1f}, upside down {r[3]:.1f}"
    return ([] if r[0] >= r[1:].max() + CLEAR else [f"{Path(ply).name}, drawn from its cameras, does not look like its pictures: {facts}. The turn or an axis is wrong"]), facts


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archive", type=Path)
    p.add_argument("ply", type=Path)
    p.add_argument("--cores", type=int, default=4)
    p.add_argument("--no-card", action="store_true", help="without the fourth check")
    a = p.parse_args(argv)
    for f in (a.archive, a.ply):
        if not f.is_file():
            print(f"error: {f} does not exist", file=sys.stderr)
            return 2
    bad, facts = check(a.archive, a.ply, a.cores)
    print(facts)
    if not bad and not a.no_card:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        bad, facts = look(a.archive, a.ply)
        print(facts)
    for x in bad:
        print(f"error: {x}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
