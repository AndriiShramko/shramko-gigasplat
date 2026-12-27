#!/usr/bin/env python3
"""Cleaned drives and bought pictures become one training folder, so that two drawings of one place never meet.

  python scripts/scene/clean/mix_frames.py SCENE PACKS CLEANED --out SCENE-MIXED

Training on the cleaned drives alone makes a scene FORGET every place no drive goes through: there dirt grows again. Training on all pictures brings the quarrel of the bought ones back.
So a cleaned frame teaches what it shows, and a bought picture is masked wherever a cleaned frame shows the same place from the same side (40 degrees) and with a pixel not much larger.

--coarse X   how many times as large the pixel of the cleaned frame may be (default 2.5)
--share S    the cleaned frames are repeated until they are about this share of a round (default 0.5)
--keep N     every N-th cleaned frame is kept out of the training for the score (default 10; 0: none). They stand in transforms_kept_out.json
--depth-step scene units in one step of the depth pictures (default: views.json of the folder, else 0.0025). A wrong step shows at once: hardly anything is masked
--walk       the person's own photos are masked too. Without it they teach everything they show

SCENE is the folder of the training so far, PACKS and CLEANED are those of plan_drives.py and run_worldverse.py. Drives that are not complete are left out. A processor is enough. Go on from
the trained scene, do not begin from nothing: see README.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
import scene_io as io  # noqa: E402

FLIP = np.diag([1.0, -1, -1, 1])
SMALL = 16                                                     # visibility is asked at every 16th pixel
SIDE, SAME = 0.766, 0.06                                       # within 40 degrees; the depths fit so well
LEAST = 0.04                                                   # a bought picture that teaches less than this share is left out


def cut_of(size, whole):
    """The model does not squeeze a frame into another shape, it cuts the middle out. Scale and the corner of the cut, in pixels of the scaled frame."""
    (w, h), (pw, ph) = size, whole
    k = max(w / pw, h / ph)
    rw, rh = round(pw * k), round(ph * k)
    return rw / pw, rh / ph, (rw - w) // 2, (rh - h) // 2


def cleaned(packs, folder, to):
    """The cleaned frames as frames of a scene folder, and for each the depth of the drawn frame at the small size."""
    out = []
    for d in sorted(p for p in Path(folder).iterdir() if p.is_dir()):
        pack = Path(packs) / d.name
        if not (pack / "cameras.npz").is_file():
            continue
        c, names = np.load(pack / "cameras.npz"), sorted(d.glob("*.png"))
        if len(names) != len(c["target_poses"]):
            print(f"{d.name}: {len(names)} of {len(c['target_poses'])} frames, left out")
            continue
        drawn = np.load(pack / "rendering.npy", mmap_mode="r")
        whole = drawn.shape[2], drawn.shape[1]
        with Image.open(names[0]) as im:
            size = im.size
        sx, sy, ox, oy = cut_of(size, whole)
        for i, n in enumerate(names):
            q = c["target_intrinsics"][i]
            f = dict(file_path=Path(os.path.relpath(n, to)).as_posix(), transform_matrix=(c["target_poses"][i].astype(float) @ FLIP).tolist(), w=size[0], h=size[1],
                     fl_x=float(q[0, 0] * sx), fl_y=float(q[1, 1] * sy), cx=float(q[0, 2] * sx - ox), cy=float(q[1, 2] * sy - oy))
            out.append((f, np.asarray(drawn[i, SMALL // 2::SMALL, SMALL // 2::SMALL, 3], np.float32), (sx * SMALL, sy * SMALL, ox / sx / SMALL, oy / sy / SMALL)))
    return out


def taught(X, eye, focal, frames, coarse):
    """Which points X does a cleaned frame show as this picture shows them?"""
    r0 = X - eye
    d0 = np.linalg.norm(r0, axis=1)
    done = np.zeros(len(X), bool)
    for f, z, (kx, ky, left, top) in frames:
        M = np.asarray(f["transform_matrix"])
        r = X - M[:3, 3]
        y = r @ M[:3, :3]
        q = -y[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            a = (f["fl_x"] * y[:, 0] / q + f["cx"]) / kx + left  # pixel of the small drawn depth
            b = (-f["fl_y"] * y[:, 1] / q + f["cy"]) / ky + top
            ok = ~done & (q > 0) & (a >= left) & (b >= top) & (a < z.shape[1] - left) & (b < z.shape[0] - top)
        if not ok.any():
            continue
        i = np.nonzero(ok)[0]
        i = i[np.abs(z[b[i].astype(int), a[i].astype(int)] - q[i]) < SAME * q[i]]
        d = np.linalg.norm(r[i], axis=1)
        done[i[((r[i] * r0[i]).sum(1) > SIDE * d * d0[i]) & (d / f["fl_x"] < coarse * d0[i] / focal)]] = True
    return done


def run(scene, packs, folder, out, coarse=2.5, share=0.5, keep=10, walk=False, depth_step=None):
    scene, out = Path(scene), Path(out)
    (out / "masks").mkdir(parents=True, exist_ok=True)
    C, F, notes = cleaned(packs, folder, out), io.frames_of(scene), io.notes_of(scene)
    if not C:
        io.die(f"no complete drive in {folder}")
    top, own = io.read_json(scene / "transforms.json"), {n["file"] for n in notes["frames"] if n.get("walk")}
    step = depth_step or notes.get("depth_step", io.DEPTH_STEP)
    held = [f for i, (f, _, _) in enumerate(C) if keep and i % keep == keep // 2]
    teach = [c for i, c in enumerate(C) if not (keep and i % keep == keep // 2)]
    once = {}
    for f in F:
        once.setdefault(f["file_path"], f)
    rel = lambda p: Path(os.path.relpath(p, out)).as_posix()                                     # noqa: E731

    def one(item):
        n, f = item
        g = {k: v for k, v in f.items() if k != "M"} | dict(file_path=rel(scene / f["file_path"]))
        for k in ("depth_file_path", "mask_path"):
            if f.get(k):
                g[k] = rel(scene / f[k])
        if not f.get("depth_file_path") or (f["file_path"] in own and not walk):
            return g, 1.0
        full = scene / "depths_full" / f["depth_file_path"]
        z = io.read_depth(full if full.is_file() else scene / f["depth_file_path"], step)
        s = max(1, f["w"] // 96)
        v, u = np.mgrid[s // 2:z.shape[0]:s, s // 2:z.shape[1]:s]
        d = z[v, u]
        k = (f["fl_x"], f["fl_y"], f["cx"], f["cy"])
        free = np.ones(d.shape, bool)
        on = d > 0
        free[on] = ~taught(io.lift(u[on], v[on], d[on], k, f["M"]), f["M"][:3, 3], f["fl_x"], teach, coarse)
        mask = np.asarray(Image.fromarray(free).resize((f["w"], f["h"]), Image.NEAREST))
        if f.get("mask_path"):
            mask = mask & (np.asarray(Image.open(scene / f["mask_path"]).convert("L")) > 127)
        p = out / "masks" / f"{n:05d}.png"
        Image.fromarray((mask * 255).astype(np.uint8)).save(p)
        return {**g, "mask_path": rel(p)}, float(mask.mean())

    with ThreadPoolExecutor(8) as pool:
        done = list(pool.map(one, enumerate(once.values())))
    kept = [g for g, left in done if left >= LEAST]
    times = max(1, round(share / max(1 - share, 0.05) * len(kept) / len(teach)))
    head = {k: v for k, v in top.items() if k not in ("frames", *io.INTRINSICS)}
    if head.get("ply_file_path"):
        head["ply_file_path"] = rel(scene / head["ply_file_path"])
    (out / "transforms.json").write_text(json.dumps({**head, "frames": [f for f, _, _ in teach] * times + kept}), encoding="utf-8")
    (out / "transforms_kept_out.json").write_text(json.dumps({**head, "frames": held}), encoding="utf-8")
    print(f"{len(teach)} cleaned frames, each {times} times in a round, {len(held)} kept out; {len(kept)} of {len(done)} pictures still teach something, on average "
          f"{np.mean([x for _, x in done]):.0%} of a picture")
    if np.mean([x for _, x in done]) > 0.9:
        print("NOTE: hardly anything is masked. Few drives, or is the step of the depth pictures wrong (--depth-step)?")
    return dict(cleaned=len(teach), times=times, kept_out=len(held), pictures=len(kept), left=[x for _, x in done])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("packs", type=Path)
    ap.add_argument("cleaned", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--coarse", type=float, default=2.5)
    ap.add_argument("--share", type=float, default=0.5)
    ap.add_argument("--keep", type=int, default=10)
    ap.add_argument("--depth-step", type=float)
    ap.add_argument("--walk", action="store_true")
    a = ap.parse_args(argv)
    run(a.scene, a.packs, a.cleaned, a.out, a.coarse, a.share, a.keep, a.walk, a.depth_step)
    return 0


if __name__ == "__main__":
    sys.exit(main())
