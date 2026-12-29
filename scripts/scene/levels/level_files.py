"""The files of make_levels.py: a scene put in order, three of the four files a finished scene hands over (colmap_out.py writes the fourth), and their checks. numpy only, no graphics card.

The packing itself does splat-transform of PlayCanvas (MIT). What it wrote is read back here before it gets its name: a file with its final name is a checked one.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[3])]
import scene_io as io  # noqa: E402
from gigasplat.geometry.ply import raw_records, read_header  # noqa: E402

TRIED = "3.8.0"                                                # of splat-transform
GET = (f"It is free (MIT) and needs Node.js 22 or newer. After the person's yes: npm install -g @playcanvas/splat-transform@{TRIED}\n"
       "Or name it: --splat-transform FOLDER/node_modules/@playcanvas/splat-transform/bin/cli.mjs, with --node for the Node.js it shall run with.")
SHOWN = np.diag([-1.0, -1.0, 1.0])                             # SuperSplat and superspl.at show a file turned by half a circle round z
BITS = 21                                                      # of each axis on the curve
MOST = 17.0                                                    # asinh of ten million times the size of the scene: farther out is no splat
AT_ONCE = 1_000_000
UPLOAD = 10 * 1024 ** 3                                        # bytes superspl.at takes in one file
PARTS = {"meta.json", "means_l.webp", "means_u.webp", "quats.webp", "scales.webp", "sh0.webp", "shN_centroids.webp", "shN_labels.webp"}
POSITION, COLOUR = ("x", "y", "z"), ("f_dc_0", "f_dc_1", "f_dc_2")
KEPT = COLOUR + ("opacity", "scale_0", "scale_1", "scale_2")   # what a turn of the scene does not touch
FIELDS = POSITION + KEPT + ("rot_0", "rot_1", "rot_2", "rot_3")


# --- the scene -----------------------------------------------------------------------------------------------------
def count_of(path):
    return read_header(path).count


def look_into(path):
    """The number of splats of a scene that levels can be made of; one clear line and code 2 for every other file."""
    if not Path(path).is_file():
        io.die(f"{path} does not exist")
    try:
        head = read_header(path)
    except ValueError as e:
        io.die(f"{e}. Wanted is the plain PLY of the training; splat-transform makes one of a .spz, .sog or compressed .ply")
    if head.n_rest:
        io.die(f"{path} has colours that change with the direction (f_rest_*, degree {head.sh_degree}). The levels are trained with plain colours only and would lose them, so nothing "
               "was made. If plain colours are good enough: splat-transform IN.ply -H 0 OUT.ply, look at OUT.ply, and give that one")
    if head.count < 2:
        io.die(f"{path} holds {head.count} splats")
    rec = raw_records(path)
    bad = 0
    for i in range(0, head.count, AT_ONCE):
        r = rec[i:i + AT_ONCE]
        good = np.ones(len(r), bool)
        for k in FIELDS:
            good &= np.isfinite(r[k])
        bad += int((~good | ((r["rot_0"] == 0) & (r["rot_1"] == 0) & (r["rot_2"] == 0) & (r["rot_3"] == 0))).sum())
    if bad:
        io.die(f"{bad} of the {head.count} splats have values that are no numbers, or no direction. Take them out first: splat-transform IN.ply --filter-nan OUT.ply")
    return head.count


def counts_of(n, step, smallest):
    """How many splats each level holds: every one ``step`` of the one above, until one holds at most ``smallest``. Always two at least, for one level is no level of detail."""
    out = [n]
    while len(out) < 2 or out[-1] > smallest:
        out.append(max(1, min(out[-1] - 1, round(out[-1] * step))))
    return out


def cameras_file(data):
    """Where the cameras of a training stand: transforms.json, or the folder of COLMAP that a scene from real photos has."""
    data = Path(data)
    there = [p for p in (data / "transforms.json", data / "sparse/0/images.bin", data / "sparse/images.bin") if p.is_file()]
    return there[0] if there else io.die(f"{data} has neither transforms.json nor sparse/0/images.bin")


def frames_of(data):
    """The pictures of a training and their cameras, as scene_io gives them (camera to world: right, up, back)."""
    data, at = Path(data), cameras_file(data)
    return io.frames_of(data) if at.name == "transforms.json" else _from_colmap(data, at.parent)


def _from_colmap(data, sparse):
    numbers = {0: 3, 1: 4, 2: 4, 3: 5, 4: 8, 5: 8, 6: 12, 7: 5, 8: 4, 9: 5, 10: 12}      # of each camera model
    b, at, cameras = (sparse / "cameras.bin").read_bytes(), 8, {}
    for _ in range(struct.unpack_from("<Q", b)[0]):
        i, kind, w, h = struct.unpack_from("<iiQQ", b, at)
        if kind not in numbers:
            io.die(f"{sparse / 'cameras.bin'}: unknown camera model {kind}")
        p = struct.unpack_from(f"<{numbers[kind]}d", b, at + 24)
        one = kind in (0, 2, 3)                                # one focal length for both directions
        if kind > 4 or any(abs(x) > 1e-9 for x in p[3 if one else 4:]):
            io.die("the cameras of COLMAP bend straight lines (camera model with distortion). Straighten the pictures first: colmap image_undistorter")
        cameras[i] = dict(zip(("fl_x", "fl_y", "cx", "cy"), (p[0], *p[:3]) if one else p[:4]), w=w, h=h)
        at += 24 + 8 * numbers[kind]
    b, at, out = (sparse / "images.bin").read_bytes(), 8, []
    for _ in range(struct.unpack_from("<Q", b)[0]):
        _, w, x, y, z, *t, camera = struct.unpack_from("<i7di", b, at)
        end = b.index(b"\0", at + 64)
        name, at = b[at + 64:end].decode(), end + 9 + 24 * struct.unpack_from("<Q", b, end + 1)[0]
        R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = R.T * [1.0, -1.0, -1.0], -R.T @ np.array(t)
        f = dict(cameras[camera], file_path=f"images/{name}", M=M)
        out.append(dict(f, mask_path=f"masks/{name}.png") if (data / f"masks/{name}.png").is_file() else f)
    return sorted(out, key=lambda f: f["file_path"]) or io.die(f"{sparse / 'images.bin'} has no pictures")


def curve(X, centre, size, shift=(0.0, 0.0, 0.0)):
    """The place of points along a line that keeps neighbours together (Morton), for numpy and torch alike. The axes are drawn together with asinh: near the centre
    the cells are a hundred-thousandth of ``size``, and a sky a thousand times farther away still falls into cells of its own."""
    here = isinstance(X, np.ndarray)
    o = 0
    for a in range(3):
        v = (X[:, a] - centre[a]) / size
        v = ((np.arcsinh(v) if here else v.asinh()) + MOST + shift[a]) / (3 * MOST) * 2 ** BITS
        v = v.clip(0, 2 ** BITS - 1)
        v = v.astype(np.int64) if here else v.long()
        for bits, mask in ((32, 0x1f00000000ffff), (16, 0x1f0000ff0000ff), (8, 0x100f00f00f00f00f), (4, 0x10c30c30c30c30c3), (2, 0x1249249249249249)):
            v = (v | (v << bits)) & mask
        o = o | (v << a)
    return o


def middle(X):
    """The centre of points, and the distance from it within which half of them lie: a far sky moves neither."""
    some = X[::max(1, len(X) // 200_000)]
    c = np.median(some, axis=0)
    return c, max(float(np.median(np.linalg.norm(some - c, axis=1))), 1e-12)


def in_order(src, out):
    """The same splats, neighbours in space next to each other in the file. splat-transform reads such a file many times faster than one in the order of a training."""
    head = read_header(src)
    with open(src, "rb") as f:
        top = f.read(head.offset)
    rec = np.fromfile(src, head.dtype, head.count, offset=head.offset)
    X = np.stack([rec[k] for k in POSITION], 1).astype(np.float32)
    o = np.argsort(curve(X, *middle(X)))
    with open(out, "wb") as f:
        f.write(top)
        for i in range(0, len(o), AT_ONCE):
            f.write(rec[o[i:i + AT_ONCE]].tobytes())


# --- which way is up -----------------------------------------------------------------------------------------------
def turning(turn):
    """The matrix that ``splat-transform -r X,Y,Z`` applies to the places in the file: it turns the scene as it is shown, round x, then y, then z."""
    a, b, c = np.radians(turn)
    X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return SHOWN @ Z @ Y @ X @ SHOWN


def stands(ups, turn):
    """How upright a turned scene is shown, by the cameras of its pictures: 1 = their heads are up, -1 = upside down. And the plain turn that would do it best."""
    up = np.mean(ups, axis=0)
    up = up / max(np.linalg.norm(up), 1e-9)
    height = lambda t: float((SHOWN @ turning(t) @ up)[1])  # noqa: E731
    return height(turn), max(((0, 0, 0), (0, 0, 180), (-90, 0, 0), (90, 0, 0)), key=height)


# --- splat-transform -----------------------------------------------------------------------------------------------
def find_packer(command=None, node=None):
    """How splat-transform is started here. Asked before the first step, so that nobody trains for an hour and then cannot pack."""
    command = command or shutil.which("splat-transform")
    if not command:
        io.die("splat-transform of PlayCanvas packs the files, and it is not here. " + GET)
    start = [str(command)]
    if str(command).endswith((".mjs", ".js", ".cjs")):
        node = node or shutil.which("node")
        if not node:
            io.die("Node.js is not here. " + GET)
        start = [str(node), str(command)]
    try:
        r = subprocess.run([*start, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        io.die(f"{' '.join(start)} does not start: {e}. {GET}")
    version = re.search(r"\d+\.\d+\.\d+", r.stdout + r.stderr)          # it says its version on the second channel
    if r.returncode or not version:
        io.die(f"{' '.join(start)} does not start: {(r.stderr or r.stdout).strip()[-300:]}\n{GET}")
    if version[0] != TRIED:
        print(f"NOTE splat-transform {version[0]}; this was tried with {TRIED}")
    return start


def pack(start, arguments, cores, memory):
    """One call of splat-transform, on the processor only (-g cpu), so that the card is free for others."""
    env = {**os.environ, "NODE_OPTIONS": f"{os.environ.get('NODE_OPTIONS', '')} --max-old-space-size={int(memory)}".strip()}
    r = subprocess.run([*start, "-w", "-q", "-g", "cpu", "--max-workers", str(cores), *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       stdin=subprocess.DEVNULL)
    if r.returncode:
        print("error: splat-transform failed: " + (r.stdout + r.stderr).strip()[-1500:], file=sys.stderr)
        sys.exit(1)


def zip_up(folder, out):
    """A folder with lod-meta.json as one archive: stored, not pressed (the pictures inside are packed already), lod-meta.json first and in the root."""
    files = sorted((p for p in Path(folder).rglob("*") if p.is_file()), key=lambda p: (p.name != "lod-meta.json", p.as_posix()))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for p in files:
            z.write(p, p.relative_to(folder).as_posix())


# --- the checks ---------------------------------------------------------------------------------------------------
def extent(scene, turn):
    """How far the turned scene reaches along each axis, as a SOG file says it (sign and log(1 + distance)): the lowest and the highest places."""
    rec, R, low, high = raw_records(scene), turning(turn), [], []
    for i in range(0, len(rec), AT_ONCE):
        x = np.stack([rec[k][i:i + AT_ONCE] for k in POSITION], 1).astype(np.float64) @ R.T
        low.append(x.min(0))
        high.append(x.max(0))
    x = np.array([np.min(low, 0), np.max(high, 0)])
    return np.sign(x) * np.log1p(np.abs(x))


def _lies(means, where):
    """Do the splats of these units reach as far as the scene does? A file that is turned another way, or not at all, does not."""
    have = np.array([np.min([m["mins"] for m in means], 0), np.max([m["maxs"] for m in means], 0)])
    return [] if np.abs(have - where).max() < 1e-3 else [f"it lies elsewhere than the turn puts it: from {have[0].round(2).tolist()} to {have[1].round(2).tolist()}, the scene {where.round(2).tolist()}"]


def check_archive(path, counts=None, where=None):
    """What is wrong with an archive of levels, as sentences; an empty list means that it is whole. It is read as superspl.at and a viewer will read it:
    every byte (checksums), lod-meta.json in the root, more than one level, counts that fall, every unit there and filled as the tree says, level 0 where the scene is (extent)."""
    try:
        with zipfile.ZipFile(path) as z:
            return _check(z, counts, where)
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
        return [f"cannot be read: {type(e).__name__} {e}"]


def _check(z, counts, where):
    bad, names, best, means = [], z.namelist(), set(), []
    broken = z.testzip()
    if broken:
        bad.append(f"{broken} is damaged (its checksum is wrong)")
    if len(set(names)) != len(names):
        bad.append("a name is in it twice")
    if any(i.compress_type != zipfile.ZIP_STORED for i in z.infolist()):
        bad.append("files in it are pressed; a viewer wants them stored")
    if "lod-meta.json" not in names:
        return [*bad, "lod-meta.json is not in its root"]
    odd = [n for n in names if n != "lod-meta.json" and (n.count("/") != 1 or n.split("/")[1] not in PARTS)]
    if odd:
        bad.append(f"{len(odd)} files that do not belong there, {odd[0]} first: superspl.at refuses such an archive")
    meta = json.loads(z.read("lod-meta.json"))
    have, units = meta["counts"], meta["filenames"]
    if len(have) != meta["lodLevels"] or meta["count"] != sum(have):
        bad.append("lod-meta.json contradicts itself about its levels")
    if len(have) < 2:
        bad.append("only one level: that is no level of detail")
    if any(b >= a for a, b in zip(have, have[1:])):
        bad.append(f"the levels do not get smaller: {have}")
    if counts is not None and list(counts) != have:
        bad.append(f"it holds {have}, made were {list(counts)}")

    held, ranges, todo = [0] * len(have), {}, [meta["tree"]]
    while todo:
        node = todo.pop()
        todo += node.get("children") or []
        for level, r in (node.get("lods") or {}).items():
            if 0 <= int(level) < len(have):
                held[int(level)] += r["count"]
            ranges.setdefault(r["file"], []).append((r["offset"], r["count"]))
            if int(level) == 0:
                best.add(r["file"])
    if held != have:
        bad.append(f"its tree holds {held}, its list says {have}")
    there = set(names)
    for i, unit in enumerate(units):
        if unit not in there:
            bad.append(f"the unit {unit} is missing")
            continue
        u, folder, at = json.loads(z.read(unit)), unit.rsplit("/", 1)[0], 0
        bad += [f"{folder}/{f} is missing" for v in u.values() if isinstance(v, dict) for f in v.get("files", []) if f"{folder}/{f}" not in there]
        if i in best:
            means.append(u["means"])
        for offset, n in sorted(ranges.get(i, [])):
            if offset != at:
                bad.append(f"{folder}: the tree leaves out or doubles splats from number {at}")
                break
            at = offset + n
        if at != u["count"]:
            bad.append(f"{folder} holds {u['count']} splats, the tree uses {at}")
    return bad + (_lies(means, where) if where is not None and means else [])


def check_sog(path, count, where=None):
    """What is wrong with a .sog file, as sentences."""
    try:
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read("meta.json"))
            bad = [f"{f} is missing" for v in meta.values() if isinstance(v, dict) for f in v.get("files", []) if f not in z.namelist()]
            if z.testzip():
                bad.append(f"{z.testzip()} is damaged (its checksum is wrong)")
            return bad + ([] if meta["count"] == count else [f"it holds {meta['count']} splats, the scene {count}"]) + ([] if where is None else _lies([meta["means"]], where))
    except (OSError, zipfile.BadZipFile, ValueError, KeyError) as e:
        return [f"cannot be read: {type(e).__name__} {e}"]


def check_ply(scene, path, turn):
    """What is wrong with the turned scene, as sentences: every splat there, colour, opacity and size bit for bit as trained, every place where the turn puts it."""
    try:
        a, b = raw_records(scene), raw_records(path)
    except (OSError, ValueError) as e:
        return [f"cannot be read: {e}"]
    if len(a) != len(b):
        return [f"it holds {len(b)} splats, the scene {len(a)}"]
    R, other, far, nan = turning(turn), set(), 0.0, 0
    for i in range(0, len(a), AT_ONCE):
        u, v = a[i:i + AT_ONCE], b[i:i + AT_ONCE]
        other |= {k for k in KEPT if not np.array_equal(u[k], v[k])}
        x, y = (np.stack([r[k] for k in POSITION], 1).astype(np.float64) for r in (u, v))
        nan += int((~np.isfinite(y)).sum())
        far = max(far, float((np.abs(x @ R.T - y).max(1) / np.maximum(np.linalg.norm(x, axis=1), 1e-6)).max()))
    return ([f"{nan} places are no numbers"] if nan else []) + ([f"other values than trained in {', '.join(sorted(other))}"] if other else []) + \
        ([f"splats lie elsewhere than the turn puts them, by up to {far:.1e} of their distance"] if not far < 1e-5 else [])
