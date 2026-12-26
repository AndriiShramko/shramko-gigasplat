"""What the scripts of this folder share: the pictures of a scene, each once, which of them are the person's own, their marks, and a new scene folder
with other pictures in it."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[3])]
import scene_io as io  # noqa: E402

LIGHT = np.array([0.3, 0.59, 0.11], np.float32)               # how light a colour looks
TOE = 0.07                                                    # under this light a correction presses together instead of cutting off


def pictures(scene, own=()):
    """(top of transforms.json, frames). A picture that is in the scene several times comes once, with ``names`` of all its entries. ``walk``: it is the
    person's own (views.json or votes.json say so, or --own names it). ``trusted``: votes.json does not speak against it."""
    scene = Path(scene)
    top, F, notes = io.read_json(scene / "transforms.json"), io.frames_of(scene), io.notes_of(scene)
    votes = io.read_json(scene / "votes.json") if (scene / "votes.json").is_file() else {}
    walk = {n.get("file") for n in [*notes["frames"], *votes.get("views", [])] if n.get("walk")}
    bad, own = set(votes.get("not_trusted", [])), set(own)
    out = []
    for g in sorted(io.groups(F, scene)):
        names = [F[i]["file_path"] for i in g]
        mine = any(n in walk or Path(n).name in own or Path(n).stem in own for n in names)
        out.append({**F[g[0]], "names": names, "walk": mine, "trusted": mine or not bad.intersection(names),
                    "depth_step": notes.get("depth_step", io.DEPTH_STEP)})
    stems = [stem(f) for f in out]
    if len(set(stems)) < len(stems):
        io.die("two different pictures of the scene have the same file name; marks and results are kept by that name")
    return top, out


def need_own(F):
    if not any(f["walk"] for f in F):
        io.die("none of the person's own pictures is known: name them with --own (the work starts from them)")


def stem(f):
    return Path(f["file_path"]).stem


def raw_depth(scene, f):
    """Depth in scene units. A .npy comes as it is (not finite or <= 0 where nothing is known), a 16-bit picture with 0 there."""
    n = f.get("depth_file_path")
    if not n:
        io.die(f"{f['file_path']} has no depth; this step needs the depth of every picture")
    full = Path(scene) / "depths_full" / n                    # near_depth.py keeps here what it took away
    p = full if full.is_file() else Path(scene) / n
    return np.load(p).squeeze() if n.endswith(".npy") else io.read_depth(p, f.get("depth_step", io.DEPTH_STEP))


def apply_light(x, t):
    """Gain and shift of a picture (colours 0 to 1); what would fall under black is pressed together under TOE, so dark places keep their drawing."""
    y = x * np.array(t["gain"], np.float32) + np.array(t["shift"], np.float32)
    return np.where(y < TOE, TOE * np.exp(np.minimum(y / TOE - 1, 0)), y).clip(0, 1).astype(np.float32)


def link(a, b):
    b.parent.mkdir(parents=True, exist_ok=True)
    b.unlink(missing_ok=True)
    try:
        os.link(a, b)
    except OSError:
        shutil.copyfile(a, b)


def write_scene(scene, out, new, masks=None):
    """A scene folder like ``scene`` in ``out``, with other pictures where ``new`` says so: old file_path -> picture already written below ``out``; ``masks`` the same.
    Depth, masks and start points are linked, views.json and votes.json speak of the new names. Kept-out pictures stay as they were."""
    scene, out = Path(scene), Path(out)
    if out.resolve() == scene.resolve():
        io.die("the new scene must be another folder: the scene itself stays as it is")
    out.mkdir(parents=True, exist_ok=True)

    def take(name):
        f = io.read_json(scene / name)
        for e in f["frames"]:
            old = e["file_path"]
            e["file_path"] = new.get(old, old)
            if old in (masks or {}):
                e["mask_path"] = masks[old]
            for key in ("file_path", "mask_path", "depth_file_path"):
                if e.get(key) and (scene / e[key]).is_file() and not (key == "file_path" and old in new) and not (key == "mask_path" and old in (masks or {})):
                    link(scene / e[key], out / e[key])
        if f.get("ply_file_path") and (scene / f["ply_file_path"]).is_file():
            link(scene / f["ply_file_path"], out / f["ply_file_path"])
        io.write_json(out / name, f)

    take("transforms.json")
    if (scene / "transforms_kept_out.json").is_file():
        take("transforms_kept_out.json")
    for name in ("views.json", "votes.json"):
        if (scene / name).is_file():
            f = io.read_json(scene / name)
            for key in ("frames", "views"):
                for e in f.get(key, []):
                    if isinstance(e, dict) and e.get("file") in new:
                        e["file"] = new[e["file"]]
            if "not_trusted" in f:
                f["not_trusted"] = [new.get(n, n) for n in f["not_trusted"]]
            io.write_json(out / name, f)
    if (scene / "kept_out.json").is_file():
        link(scene / "kept_out.json", out / "kept_out.json")
