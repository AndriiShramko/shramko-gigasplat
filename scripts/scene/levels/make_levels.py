#!/usr/bin/env python3
"""Make the four files that a finished scene hands over: the scene itself, the scene packed small, levels of detail for weak phones, and its pictures and cameras for further training.

  python scripts/scene/levels/make_levels.py SCENE.ply DATA --out FOLDER --name NAME --turn 0,0,180

SCENE.ply   the finished scene as it came out of the training: not turned, not resized, not packed. Plain colours only (no f_rest_*).
DATA        the folder of that training with the pictures and transforms.json, or images/ and sparse/0/ of COLMAP (real photos; without distortion). A frame may have mask_path (white = teaches), sky_path (white = sky; or --sky with
            one mark per picture, as sky_marks.py writes them) and weight (how often it is taken; 1 when it is not there).

FOLDER/NAME.ply       all splats, every value as trained, only turned
FOLDER/NAME.sog       the same scene, all splats, packed small: one file for a viewer on a good computer
FOLDER/NAME-lod.zip   all levels (Streamed SOG, lod-meta.json in the root): superspl.at, also on weak phones
FOLDER/NAME-colmap.zip   the pictures, their cameras and points with tracks in the layout of COLMAP, in the world of NAME.ply: to train on, or anew in another program

How a level is made: neighbouring splats of the level above are joined until half as many are left, then all of them are trained shortly at that size. Half of the looks
are the pictures, with the scene itself painted in where a picture teaches nothing; half are looks of the scene from free cameras between the pictures. So every level looks
like the scene also where nobody took a picture, and nothing jumps when a viewer changes the level.

Four parts, one after the other: read (processor), train (NVIDIA card with gsplat), pack (processor, splat-transform), colmap (card, some minutes). --only runs one of them, for a card that others
use too; --minutes gives the card back after so many minutes. The same command goes on where it stopped: a level that is there is not made again.

--turn is for the hand-over only and has no default, because only you know which way your scene lies: SuperSplat and superspl.at show a file turned by half a circle round z.
0,0,180 for a scene whose up is +y (most scenes made with this guide), 0,0,0 for +y down (often COLMAP), -90,0,0 for +z up (many scans). The program compares it with
the heads of your cameras and says so when the scene would stand upside down. Never train on from the turned NAME.ply with the cameras of DATA: they no longer fit. Go on from SCENE.ply, or from NAME.ply with NAME-colmap.zip, which is turned with it.

Exit code 0: all four files are there and checked, or the part of --only is done; 1: a check failed; 2: wrong input; 3: the time of --minutes is over, call again; 4: the card is too slow or too full, call
again later; 9: another run is at work in this folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):    # before numpy: it would take every core of a computer that others use too
    os.environ.setdefault(name, "2")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import colmap_out  # noqa: E402
import level_files as files  # noqa: E402
from level_files import io  # noqa: E402

TOGETHER = ("scene_sum", "data_sum", "counts", "width", "free_looks", "steps")     # a folder belongs to one scene and one way of making it


def say(message):
    print(time.strftime("%H:%M:%S"), message, flush=True)


# --- the folder of the run -----------------------------------------------------------------------------------------
class OneRun:
    """Only one run in a folder. The system takes the lock away when the program ends, however it ends."""

    def __init__(self, path):
        self.f = open(path, "a+b")
        self.f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            print(f"error: another run is at work in {Path(path).parent}. Two of them would write over each other's levels: wait for it", file=sys.stderr)
            sys.exit(9)

    def close(self):
        self.f.close()


class State:
    """What is known about the run, in state.json beside the levels."""

    def __init__(self, folder):
        self.folder, self.path = folder, folder / "state.json"
        self.d = io.read_json(self.path) if self.path.is_file() else {}

    def __getitem__(self, k):
        return self.d[k]

    def get(self, k, other=None):
        return self.d.get(k, other)

    def put(self, **more):
        self.d.update(more)
        part = self.path.with_suffix(".part")
        io.write_json(part, self.d)
        part.replace(self.path)

    def level(self, k):
        return self.folder / f"level-{k}.ply"

    def ready(self, k):
        try:
            return files.count_of(self.level(k)) == self.d["counts"][k]
        except (OSError, ValueError):
            return False

    def same(self, new):
        """A folder that was begun with another scene or other settings is not gone on with: its levels would be taken for those of this one."""
        other = [k for k in TOGETHER if self.d and self.d.get(k) != new[k]]
        if other:
            io.die(f"{self.folder} was begun with another {', '.join(k.replace('_sum', '').replace('_', ' ') for k in other)}. Take another --name or --out, or delete that folder")
        self.put(**new)


def fingerprint(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while part := f.read(1 << 24):
            h.update(part)
    return h.hexdigest()


# --- part 1: the pictures ------------------------------------------------------------------------------------------
class Book:
    """The pictures of the training and their cameras, at the size they are learnt at."""

    def __init__(self, data, width, sky=None):
        self.data, self.F = Path(data), []
        for f in files.frames_of(data):
            w, h, k = io.small(f, width) if width else (int(f["w"]), int(f["h"]), np.array([f["fl_x"], f["fl_y"], f["cx"], f["cy"]]))
            mark = Path(sky) / (Path(f["file_path"]).stem + ".png") if sky else self.data / f["sky_path"] if f.get("sky_path") else None
            self.F.append(dict(M=f["M"], k=[float(x) for x in k], w=w, h=h, size=(int(f["w"]), int(f["h"])), file=self.data / f["file_path"], weight=float(f.get("weight", 1.0)),
                               mask=self.data / f["mask_path"] if f.get("mask_path") else None, sky=mark if mark is not None and mark.is_file() else None))
        if min(f["weight"] for f in self.F) < 0 or not sum(f["weight"] for f in self.F):
            io.die("a weight in transforms.json is how often a picture is taken; it cannot be negative, and not all can be 0")
        self.at = np.cumsum([0, *(f["w"] * f["h"] * 3 for f in self.F)], dtype=np.int64)
        self.bits = np.cumsum([0, *(-(-f["w"] * f["h"] // 8) for f in self.F)], dtype=np.int64)

    def ups(self):
        return [f["M"][:3, 1] for f in self.F]

    def one(self, i, A, B):
        f = self.F[i]
        try:
            with Image.open(f["file"]) as im:
                if im.size != f["size"]:
                    io.die(f"{f['file']} is {im.size[0]} x {im.size[1]}, transforms.json says {f['size'][0]} x {f['size'][1]}")
                im = im.convert("RGB")
                A[self.at[i]:self.at[i + 1]] = np.asarray(im if im.size == (f["w"], f["h"]) else im.resize((f["w"], f["h"]), Image.BOX), np.uint8).reshape(-1)
            m = np.ones((f["h"], f["w"]), bool)
            for p, white in ((f["mask"], True), (f["sky"], False)):
                if p is not None:
                    with Image.open(p) as im:
                        m &= (np.asarray(im.convert("L").resize((f["w"], f["h"]), Image.BOX)) > 127) == white
        except OSError as e:
            io.die(f"a picture cannot be read: {e}")
        B[self.bits[i]:self.bits[i + 1]] = np.packbits(m)
        return m.mean()

    def read(self, work, cores):
        """Every picture and what of it teaches, unpacked into two files. The processor does it, so that the card is not held meanwhile."""
        A = np.memmap(work / "pictures.u8", np.uint8, "w+", shape=(int(self.at[-1]),))
        B = np.memmap(work / "teach.u1", np.uint8, "w+", shape=(int(self.bits[-1]),))
        with ThreadPoolExecutor(cores) as pool:
            share = list(pool.map(lambda i: self.one(i, A, B), range(len(self.F))))
        A.flush()
        B.flush()
        return float(np.mean(share))

    def teaches(self, work, i):
        """Where picture i teaches."""
        f = self.F[i]
        b = np.fromfile(work / "teach.u1", np.uint8, int(self.bits[i + 1] - self.bits[i]), offset=int(self.bits[i]))
        return np.unpackbits(b)[:f["h"] * f["w"]].reshape(f["h"], f["w"]).astype(bool)


def read(book, state, a):
    if state.get("read"):
        return
    need = book.at[-1] * (1 + a.free_looks / len(book.F)) + 3 * Path(state["scene"]).stat().st_size
    free = shutil.disk_usage(state.folder).free
    if need > free:
        io.die(f"about {need / 1e9:.0f} GB are needed for the pictures and the levels while the program works, {free / 1e9:.0f} GB are free in {state.folder}. A smaller --width needs less")
    t = time.time()
    share = book.read(state.folder, a.cores)
    state.put(read=True, painted=False)
    say(f"{len(book.F)} pictures read, {share:.0%} of their area teaches; {time.time() - t:.0f} s")


# --- parts 3 and 4: the files -------------------------------------------------------------------------------------
def names_of(a):
    return {"archive": a.out / f"{a.name}-lod.zip", "sog": a.out / f"{a.name}.sog", "ply": a.out / f"{a.name}.ply", "colmap": a.out / f"{a.name}-colmap.zip"}


def stamp(path):
    s = path.stat()
    return [s.st_size, s.st_mtime_ns]


def foreign(state, a):
    """The first of the names that is taken by a file this folder did not make: it may be somebody's only scene."""
    return next((p for k, p in names_of(a).items() if p.exists() and (state.get("files") or {}).get(k) != stamp(p)), None)


def packed(state, a, key, make, check, again=None):
    """One of the files: made under another name, checked, and only then given its name. ``again``: the check of a file that was there already."""
    out, t = names_of(a)[key], time.time()
    known = state.get("files") or {}
    if out.exists() and known.get(key) == stamp(out):
        bad = (again or check)(out)
        say(f"{out} was there{', and is checked again: OK' if not bad else ''}")
    else:
        part = out.with_name(f"{out.stem}.part{out.suffix}")
        make(part)
        bad = check(part)
        if not bad:
            state.put(files={**known, key: stamp(part)})
            part.replace(out)
            say(f"{out}: {out.stat().st_size / 1e6:.1f} MB, checked: OK; {time.time() - t:.0f} s")
    for x in bad[:10]:
        print(f"error: {out.name}: {x}", file=sys.stderr)
    return not bad


def anew(state, a, name, way, keys):
    """Made another way than it is wanted now, turned for instance: these files go and are made again. The levels stay as they are."""
    if state.get(name) != way:
        for k in keys:
            names_of(a)[k].unlink(missing_ok=True)
        state.put(**{name: way, "files": {k: v for k, v in (state.get("files") or {}).items() if k not in keys}})


def colmap(state, a, F):
    """The fourth file. It is held against NAME.ply, so that one must be there."""
    import colmap_check
    ply = names_of(a)["ply"]
    if not ply.is_file():
        io.die(f"{ply} is not there yet, and the cameras are checked against it: run the part 'pack' first")
    anew(state, a, "colmap_way", dict(turn=list(a.turn), points=[a.points, a.per_picture, a.least, a.agree], held=[fingerprint(p) for p in (a.held, a.held_from, a.data / colmap_out.KEPT) if p and p.is_file()]), ("colmap",))
    good = packed(state, a, "colmap", lambda part: colmap_out.build(Path(state["scene"]), F, part, a.name, a.turn, a, state.get("distance"), say), lambda p: colmap_out.proof(p, ply, a, say),
                  lambda p: colmap_check.check(p, ply, a.cores)[0])
    return 0 if good else 1


def pack(state, a, start):
    counts, turn, work = state["counts"], ",".join(f"{x:g}" for x in a.turn), state.folder
    missing = [k for k in range(1, len(counts)) if not state.ready(k)]
    if missing:
        io.die(f"level {missing[0]} is not made yet: run the part 'train' first")
    way = dict(turn=turn, pieces=[a.piece_splats, a.piece_size, a.piece_smallest])
    anew(state, a, "way", way, ("archive", "sog", "ply"))
    where = files.extent(state["scene"], a.turn)
    sources = [Path(state["scene"]), *(state.level(k) for k in range(1, len(counts)))]
    near = [work / f"near-{k}.ply" for k in range(len(counts))]
    run = lambda *x: files.pack(start, x, a.cores, a.node_memory)  # noqa: E731

    def order(ks):
        for k in ks:
            if not (near[k].exists() and near[k].stat().st_size == sources[k].stat().st_size):
                part = near[k].with_suffix(".part")
                files.in_order(sources[k], part)
                part.replace(near[k])

    def archive(part):
        t, streamed = time.time(), work / "streamed"
        order(range(len(counts)))
        say(f"neighbours put side by side in {len(counts)} files, {time.time() - t:.0f} s; now the archive, the longest part of the packing")
        shutil.rmtree(streamed, ignore_errors=True)
        inputs = [x for k, p in enumerate(near) for x in (p, "-r", turn, "-l", k)]
        large = ("--lod-chunk-extent", f"{a.piece_size * state['distance']:.4g}") if state.get("distance") else ()      # levels from elsewhere: the 16 units of splat-transform
        run(*inputs, "--lod-chunk-count", a.piece_splats, *large, "--lod-chunk-min", a.piece_smallest, streamed / "lod-meta.json")
        files.zip_up(streamed, part)
        shutil.rmtree(streamed, ignore_errors=True)

    def sog(part):
        order([0])
        run(near[0], "-r", turn, part)

    good = [packed(state, a, "archive", archive, lambda p: files.check_archive(p, counts, where)), packed(state, a, "sog", sog, lambda p: files.check_sog(p, counts[0], where)),
            packed(state, a, "ply", lambda p: run(sources[0], "-r", turn, p), lambda p: files.check_ply(sources[0], p, a.turn))]
    if all(good):
        for p in near:
            p.unlink(missing_ok=True)
        size = names_of(a)["archive"].stat().st_size
        if size > files.UPLOAD:
            say(f"NOTE the archive has {size / 1024 ** 3:.1f} GB; superspl.at takes 10 in one file")
    return 0 if all(good) else 1


# --- the command -------------------------------------------------------------------------------------------------
def three(text):
    v = tuple(float(x) for x in text.split(","))
    if len(v) != 3:
        raise argparse.ArgumentTypeError("three angles in degrees, such as 0,0,180")
    return v


def four(text):
    v = [int(x) for x in text.split(",")]
    if len(v) != 4 or min(v) < 1:
        raise argparse.ArgumentTypeError("four numbers of steps, such as 3000,4000,6000,6000")
    return v


def options(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scene", type=Path)
    p.add_argument("data", type=Path)
    p.add_argument("--out", type=Path, required=True, help="the folder of the four files; the work lies in FOLDER/NAME-work and may be deleted afterwards")
    p.add_argument("--name", help="how the files are called; as the scene when it is left out")
    p.add_argument("--turn", type=three, required=True, help="degrees round x, y, z that make the scene stand upright in the viewer, see above. Write --turn=-90,0,0 when the first is negative")
    p.add_argument("--only", choices=("read", "train", "pack", "colmap"), help="only this part")
    p.add_argument("--minutes", type=float, default=0, help="no new level is begun when it would end later than this, and the program ends with code 3; 0 = no limit. A level takes 2 to 4 minutes on an RTX 4090")
    p.add_argument("--cores", type=int, default=min(8, max(1, (os.cpu_count() or 2) // 2)), help="threads of the processor for reading and packing; half of what is here and at most 8, so that the computer stays usable")
    g = p.add_argument_group("the levels")
    g.add_argument("--step", type=float, default=0.5, help="each level holds so many of the splats of the one above. Finer steps showed 1%% more splats at best, for nearly twice the levels to train")
    g.add_argument("--smallest", type=int, default=100_000, help="the last level holds at most so many: a viewer always loads it whole before the first picture")
    g.add_argument("--steps", type=four, default=[3000, 4000, 6000, 6000], help="training steps of a level of over 6 million, over 3 million, over 800,000 and fewer splats. 3,000 -> 8,000 steps gave the "
                   "small ones 0.4 dB")
    g.add_argument("--width", type=int, default=1280, help="wider pictures are made smaller before they are learnt; 0 = never. A level is looked at from afar: full width and a quarter of it taught the same "
                   "to 0.1 dB, and 1,000 pictures of 1280 x 720 take 3 GB of the disk")
    g.add_argument("--free-looks", type=int, default=900, help="looks of the scene from cameras between the pictures. Half of the training steps take one: they agree with each other, which pictures do not. "
                   "A small level gained about 0.3 dB, also against the real pictures")
    g.add_argument("--sky", type=Path, help="folder with one sky mark for each picture (NAME.png, white = sky), as sky_marks.py writes them: there the scene itself is the teacher")
    g = p.add_argument_group("the card")
    g.add_argument("--slow", type=float, default=0.5, help="seconds for one training step after which the program gives up with code 4 (looked at after 200 steps): an RTX 4090 needs 0.02 to 0.04, "
                   "so half a second means a card that others fill, or one too small for the scene; 0 = never")
    g.add_argument("--most-memory", type=float, default=0.9, help="share of the card's memory after which it gives up: a full card does not fail, it crawls")
    g = p.add_argument_group("the packing")
    g.add_argument("--splat-transform", help="the program of PlayCanvas, when it is not on the PATH: the command or its cli.mjs")
    g.add_argument("--node", help="the Node.js (22 or newer) that runs cli.mjs")
    g.add_argument("--node-memory", type=int, default=16_000, help="MB that Node.js may take at most; without this it stops at about 4,000 by itself")
    g.add_argument("--piece-splats", type=int, default=256, help="thousand splats in one piece of the archive. A viewer chooses the level piece by piece, so smaller pieces follow the eye better and make more files")
    g.add_argument("--piece-size", type=float, default=2.3, help="how large a piece may be, in middle viewing distances of the scene: 16 units in the scene it was tried on")
    g.add_argument("--piece-smallest", type=int, default=16, help="thousand splats under which a piece is not cut further for its size")
    colmap_out.add_options(p.add_argument_group("the pictures and cameras (NAME-colmap.zip)"))
    a = p.parse_args(argv)
    colmap_out.tidy(a, p)
    if not 0.05 <= a.step <= 0.95:
        p.error("--step lies between 0.05 and 0.95")
    if min(a.smallest, a.cores, a.piece_splats, a.piece_smallest, a.node_memory) < 1 or a.free_looks < 0 or a.width < 0 or not a.piece_size > 0:
        p.error("numbers must be positive")
    a.name = a.name or a.scene.stem
    if any(c in a.name for c in '/\\:*?"<>| '):
        p.error("--name: letters, digits and hyphens; some programs cannot open other names")
    return a


def main(argv=None):
    a = options(argv)
    n = files.look_into(a.scene)
    book = Book(a.data, a.width, a.sky)
    F = colmap_out.gather(a.data, a.held, a.held_from) if a.only in (None, "colmap") else None      # a doubled name is said now, not after hours
    start = files.find_packer(a.splat_transform, a.node) if a.only in (None, "pack") else None
    work = a.out / f"{a.name}-work"
    work.mkdir(parents=True, exist_ok=True)
    run = OneRun(work / "lock")
    try:
        state = State(work)
        state.same(dict(scene=str(a.scene.resolve()), scene_sum=fingerprint(a.scene), data_sum=fingerprint(files.cameras_file(a.data)), counts=files.counts_of(n, a.step, a.smallest), width=a.width,
                        free_looks=a.free_looks, steps=a.steps))
        taken = foreign(state, a)
        if taken:
            io.die(f"{taken} is there already and was not made by this run. Take another --name, or move that file away")
        height, best = files.stands(book.ups(), a.turn)
        say(f"{n:,} splats -> levels of {', '.join(f'{x:,}' for x in state['counts'][1:])}. For the hand-over the scene is turned by {a.turn[0]:g},{a.turn[1]:g},{a.turn[2]:g} degrees; "
            f"the heads of the cameras then point {'up' if height > 0.5 else 'DOWN' if height < -0.5 else 'to the SIDE'}")
        if height < 0.5:
            say(f"NOTE the scene will not stand upright in SuperSplat. By the cameras of its pictures --turn={','.join(map(str, best))} would do it. If it is right as it is, go on")
        trained = all(state.ready(k) for k in range(1, len(state["counts"])))
        if a.only in (None, "read") and not trained:
            read(book, state, a)
        if a.only in (None, "train") and not trained:
            if not state.get("read"):
                io.die("the pictures are not read yet: run the part 'read' first")
            import level_card
            code = level_card.make(book, state, a, say)
            if code:
                return code
            trained = True
        if trained:                                            # they are large, and nobody needs them any more
            for x in ("pictures.u8", "teach.u1"):
                (work / x).unlink(missing_ok=True)
        if a.only in (None, "pack"):
            code = pack(state, a, start)
            if code:
                return code
        if a.only in (None, "colmap"):
            code = colmap(state, a, F)
            if code:
                return code
        if a.only in (None, "pack", "colmap"):
            there = [str(p) for p in names_of(a).values() if p.exists()]
            say(f"{len(there)} of 4 files are there: {', '.join(there)}. Train on from {a.scene}, or from the turned {a.name}.ply with {a.name}-colmap.zip, never from the turned one with the old cameras. "
                + (f"{work} may be deleted" if len(there) == 4 else f"Not finished: {', '.join(p.name for p in names_of(a).values() if not p.exists())} is missing"))
        return 0
    finally:
        run.close()


if __name__ == "__main__":
    sys.exit(main())
