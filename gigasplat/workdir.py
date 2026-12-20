"""Where a scene work directory keeps what the preview and depth commands read (spec §1 work tree).

``plan`` writes ``plan/level_<l>.json``, ``plan/samples.npz`` (sample id, position, target GSD) and the L0 it planned
on: ``plan/l0.ply`` (synthetic canal or an SPZ scan) or ``plan/l0_source.json`` ``{"ply": path}`` (a PLY input is not
copied). Once the driver (S7) writes ``state.json`` with ``l0_hash``, ``../L0/<l0_hash>/l0.ply`` takes precedence.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from gigasplat.geometry.camera import Camera


class WorkdirError(RuntimeError):
    pass


def plan_dir(workdir) -> Path:
    return Path(workdir) / "plan"


def plan_levels(workdir) -> list[int]:
    return sorted(int(p.stem.split("_")[1]) for p in plan_dir(workdir).glob("level_*.json"))


def level_doc(workdir, level: int) -> dict:
    path = plan_dir(workdir) / f"level_{level}.json"
    if not path.is_file():
        raise WorkdirError(f"{path} missing: run `gigasplat plan <scene.yaml>` first")
    return json.loads(path.read_text(encoding="utf-8"))


def cameras_from_json(items) -> list[Camera]:
    return [Camera(c["id"], c["level"], np.asarray(c["c2w"]), c["fx"], c["fy"], c["cx"], c["cy"], c["width"],
                   c["height"]) for c in items]


def level_cameras(workdir, level: int) -> list[Camera]:
    return cameras_from_json(level_doc(workdir, level).get("cameras", []))


def l0_ply(workdir) -> Path:
    workdir = Path(workdir)
    state = workdir / "state.json"
    if state.is_file():
        h = json.loads(state.read_text(encoding="utf-8")).get("l0_hash")
        p = workdir.parent / "L0" / str(h) / "l0.ply"
        if h and p.is_file():
            return p
    src = plan_dir(workdir) / "l0_source.json"
    if src.is_file():
        p = Path(json.loads(src.read_text(encoding="utf-8"))["ply"])
        if p.is_file():
            return p
    p = plan_dir(workdir) / "l0.ply"
    if p.is_file():
        return p
    raise WorkdirError(f"{workdir}: no L0 PLY (state.json L0, plan/l0_source.json or plan/l0.ply); "
                       "run `gigasplat plan <scene.yaml>` first")


def world_plys(workdir, level: int) -> list[Path]:
    """Splats seen by level ``level``'s cameras: L0 for levels 0 and 1, else the merged master tiles (S7)."""
    if level <= 1:
        return [l0_ply(workdir)]
    tiles = sorted((Path(workdir) / "master" / "tiles").glob("*.ply"))
    if not tiles:
        raise WorkdirError(f"{workdir}: level {level} renders the merged level {level - 1}, but master/tiles/ is empty "
                           "(`gigasplat run` merges levels)")
    return tiles


def write_samples(workdir, ids, pos, g_mm, s_world: float) -> Path:
    path = plan_dir(workdir) / "samples.npz"
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, id=np.asarray(ids, np.int64), pos=np.asarray(pos, np.float32),
                        g_mm=np.asarray(g_mm, np.float32), s_world=np.float64(s_world))
    return path


def read_samples(workdir) -> dict:
    path = plan_dir(workdir) / "samples.npz"
    if not path.is_file():
        raise WorkdirError(f"{path} missing: run `gigasplat plan <scene.yaml>` first")
    with np.load(path) as z:
        return {k: z[k] for k in z.files}
