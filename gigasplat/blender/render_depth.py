"""Depth (and RGB) renders in Blender at our cameras (spec §7, E1, U15).

Host side: ``render_depth(plys, cameras, out_dir)`` writes ``depth/<camera_id>.exr`` (channel ``Z``, float32 z-depth
along the optical axis, world units, NaN = no data) and with ``rgb`` ``rgb/<camera_id>.png`` (EEVEE), returns
``RenderedFrame``s (source ``blender``) and logs per camera which geometry gave the depth (``depth/blender.json``).
Blender side (run as a script): imports the PLYs with ``wm.ply_import``, builds one quad per opaque splat (method
``splats``) or cubes on the occupied voxels (``voxels``), renders Cycles' Z pass to multilayer EXRs that the host
converts. ``auto`` = splats when the import carries scale and rotation; a camera whose splat depth is empty is
rendered again from the voxels.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

MIN_OPACITY = 0.1  # same filter as the occupancy (spec §4.2)
METHODS = ("auto", "splats", "voxels")
BATCH = 40  # cameras per Blender run in the `depth` command (each run stays under 2 minutes)


def _read_raw(path) -> tuple[np.ndarray, np.ndarray]:
    """Z and alpha of a Blender multilayer EXR (parts ``<layer>.Combined`` and ``<layer>.Depth``)."""
    import OpenEXR

    z = a = None
    with OpenEXR.File(str(path), separate_channels=True) as f:
        for part in f.parts:
            for name, ch in part.channels.items():
                if name.endswith("Depth.Z"):
                    z = np.array(ch.pixels, dtype=np.float32)
                elif name.endswith("Combined.A"):
                    a = np.array(ch.pixels, dtype=np.float32)
    if z is None or a is None:
        raise RuntimeError(f"{path}: no Depth.Z / Combined.A channel")
    return z, a


def raw_to_depth(z, alpha) -> np.ndarray:
    """Background (alpha 0 or Cycles' 1e10 miss value) → NaN."""
    return np.where((alpha > 0.5) & (z < 1e9), z, np.nan).astype(np.float32)


def _run(plys, cams, out_dir: Path, rgb: bool, method: str, voxel_m, timeout_s, blender, tag) -> dict:
    from gigasplat.blender.axes import A4, camera_to_blender
    from gigasplat.blender.run import run_script

    args = {"plys": [str(Path(p).resolve()) for p in plys], "cameras": [camera_to_blender(c) for c in cams],
            "raw_dir": str((out_dir / "blender_raw").resolve()),
            "rgb_dir": str((out_dir / "rgb").resolve()) if rgb else None,
            "method": method, "voxel_m": voxel_m, "min_opacity": MIN_OPACITY, "axes": A4.tolist()}
    return run_script(Path(__file__), args, out_dir / "blender_logs", timeout_s, blender, tag)


def render_depth(plys, cameras, out_dir, rgb: bool = False, method: str = "auto", voxel_m: float | None = None,
                 timeout_s: float | None = None, blender=None) -> list:
    from gigasplat.blender.run import DEFAULT_TIMEOUT_S
    from gigasplat.geometry.exr import write_depth
    from gigasplat.geometry.render import RenderedFrame

    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    out_dir, cams = Path(out_dir), list(cameras)
    timeout_s = DEFAULT_TIMEOUT_S if timeout_s is None else timeout_s
    raw_dir = out_dir / "blender_raw"
    res = _run(plys, cams, out_dir, rgb, method, voxel_m, timeout_s, blender, "render_depth")
    per = {c["id"]: c for c in res["cameras"]}
    depth = {c.id: raw_to_depth(*_read_raw(raw_dir / f"{c.id}.exr")) for c in cams}
    runs = [{k: res.get(k) for k in ("method", "import_type", "splats", "opaque", "voxels", "voxel_m", "seconds",
                                     "wall_seconds", "blender", "log")}]
    empty = [c for c in cams if per[c.id]["method"] == "splats" and not np.isfinite(depth[c.id]).any()]
    if method == "auto" and empty:
        res2 = _run(plys, empty, out_dir, False, "voxels", voxel_m, timeout_s, blender, "render_depth_voxels")
        runs.append({k: res2.get(k) for k in runs[0]})
        for c in res2["cameras"]:
            per[c["id"]] = c
        for c in empty:
            depth[c.id] = raw_to_depth(*_read_raw(raw_dir / f"{c.id}.exr"))
    log_path = out_dir / "depth" / "blender.json"
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.is_file() else {"runs": [], "cameras": {}}
    log["runs"] += runs  # cumulative over calls into the same out_dir (the CLI renders a level in batches)
    frames = []
    for c in cams:
        path = write_depth(out_dir / "depth" / f"{c.id}.exr", depth[c.id])
        (raw_dir / f"{c.id}.exr").unlink(missing_ok=True)
        rgb_path = out_dir / "rgb" / f"{c.id}.png" if rgb else None
        frames.append(RenderedFrame(c.id, rgb_path, path, "blender"))
        log["cameras"][c.id] = {"method": per[c.id]["method"], "hits": int(np.isfinite(depth[c.id]).sum()),
                                "seconds": per[c.id]["seconds"]}
    if raw_dir.is_dir() and not any(raw_dir.iterdir()):
        raw_dir.rmdir()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(log, indent=1), encoding="utf-8")
    return frames


def depth_log(out_dir) -> dict:
    return json.loads((Path(out_dir) / "depth" / "blender.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Blender side
def _blender_main(args: dict) -> dict:
    import bpy

    from gigasplat.blender import bl

    scene = bpy.context.scene
    bl.clear_scene()
    coll = bl.collection("splats")
    objs = [bl.import_ply(p, coll, f"import {i}", args["axes"]) for i, p in enumerate(args["plys"])]
    arrays = [bl.splat_arrays(o) for o in objs]
    for o in objs:
        o.hide_render = True  # Cycles would draw the point cloud as spheres
    method = args["method"]
    if method == "auto":
        method = "splats" if objs and all(a is not None for a in arrays) else "voxels"
    out = {"method": method, "import_type": objs[0].type if objs else None, "voxels": None, "voxel_m": None}
    if method == "splats":
        if any(a is None for a in arrays):
            raise RuntimeError("method splats needs a 3DGS point cloud import (scale, rotation, radiance:base)")
        keep = [a["opacity"] >= args["min_opacity"] for a in arrays]
        cat = {k: np.concatenate([a[k][m] for a, m in zip(arrays, keep)]) for k in ("pos", "scale", "rot", "rgb")}
        me = bl.splat_quads("splat quads", cat["pos"], cat["scale"], cat["rot"], cat["rgb"])
        out.update(splats=int(sum(len(a["pos"]) for a in arrays)), opaque=int(len(cat["pos"])))
    else:
        pos, scales = [], []
        for o, a in zip(objs, arrays):
            if a is None:
                pos.append(bl.positions(o))
            else:
                m = a["opacity"] >= args["min_opacity"]
                pos.append(a["pos"][m])
                scales.append(3.0 * a["scale"][m].max(axis=1))
        pos = np.concatenate(pos) if pos else np.zeros((0, 3))
        v = args["voxel_m"]
        if v is None:  # the oracle disc radius, else the scene default voxel 0.1
            v = float(np.median(np.concatenate(scales))) if scales and sum(map(len, scales)) else 0.1
        me, n_vox = bl.voxel_cubes("voxels", pos, v)
        out.update(splats=int(len(pos)), opaque=int(len(pos)), voxels=int(n_vox), voxel_m=float(v))
    geo = bl.add_object(me.name, me, coll, args["axes"])
    geo.data.materials.append(bl.emission_material("splat colour"))
    cam_coll = bl.collection("cameras")
    cams = [bl.camera(d, cam_coll) for d in args["cameras"]]
    raw_dir = Path(args["raw_dir"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    bl.cycles_depth(scene)
    per = []
    for d, co in zip(args["cameras"], cams):
        t = time.perf_counter()
        bl.render(scene, co, d["width"], d["height"], raw_dir / f"{d['id']}.exr")
        per.append({"id": d["id"], "method": method, "seconds": round(time.perf_counter() - t, 3)})
    if args["rgb_dir"]:
        bl.png_output(scene, "BLENDER_EEVEE")
        for d, co in zip(args["cameras"], cams):
            bl.render(scene, co, d["width"], d["height"], Path(args["rgb_dir"]) / f"{d['id']}.png")
    out["cameras"] = per
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from gigasplat.blender import bl as _bl

    _bl.main(_blender_main)
