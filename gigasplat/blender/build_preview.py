"""``preview.blend`` of a planned scene (spec §7, §1): L0, cameras named by id in one collection per level, samples as
small octahedra coloured by log10 of the target GSD (viridis), uncovered samples in magenta, and ``thumbs/{top,oblique}.png``
(Cycles, emission only; L0 hidden from them, the samples lie on its surface) with a legend drawn on the host.

Host side: ``build_preview(workdir)`` reads what ``gigasplat plan`` wrote (``gigasplat.workdir``), writes the samples
and the camera markers as arrays, runs this file inside Blender, then draws the legend.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

# viridis, 8 stops (display sRGB): purple = fine, yellow = coarse
_VIRIDIS = np.array([[0.267004, 0.004874, 0.329415], [0.275191, 0.194905, 0.496005], [0.212395, 0.359683, 0.551710],
                     [0.153364, 0.497000, 0.557724], [0.122312, 0.633153, 0.530398], [0.288921, 0.758394, 0.428426],
                     [0.626579, 0.854645, 0.223353], [0.993248, 0.906157, 0.143936]])
_VIRIDIS_T = np.array([0.0, 1 / 7, 2 / 7, 3 / 7, 4 / 7, 5 / 7, 6 / 7, 1.0])
LEVEL_RGB = [(1.0, 1.0, 1.0), (0.0, 0.85, 1.0), (1.0, 0.55, 0.0), (0.55, 1.0, 0.2), (1.0, 1.0, 0.0), (0.6, 0.6, 1.0)]
UNCOVERED_RGB = (1.0, 0.0, 1.0)
THUMB_SIZE = 1600


def viridis(t) -> np.ndarray:
    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    return np.stack([np.interp(t, _VIRIDIS_T, _VIRIDIS[:, k]) for k in range(3)], axis=-1)


def gsd_colours(g_mm, lo: float | None = None, hi: float | None = None):
    """Viridis of log10(GSD mm) between ``lo`` (fine, purple) and ``hi`` (coarse, yellow); returns (rgb, lo, hi)."""
    g = np.asarray(g_mm, dtype=np.float64)
    lo = float(g.min()) if lo is None else lo
    hi = float(g.max()) if hi is None else hi
    span = math.log10(hi) - math.log10(lo)
    t = np.full(g.shape, 0.5) if span <= 0 else (np.log10(g) - math.log10(lo)) / span
    return viridis(t), lo, hi


def marker_corners(cam, h: float) -> np.ndarray:
    """A pyramid per camera (Atlas world): 4 sides with the apex repeated (degenerate quads) and the image rectangle at
    depth ``h``; (5, 4, 3)."""
    xs = np.array([-cam.cx, cam.width - cam.cx]) / cam.fx * h
    ys = -np.array([-cam.cy, cam.height - cam.cy]) / cam.fy * h  # image rows go down, camera +Y goes up
    base_cam = np.array([[xs[0], ys[0], -h], [xs[1], ys[0], -h], [xs[1], ys[1], -h], [xs[0], ys[1], -h]])
    base = base_cam @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]
    apex = cam.c2w[:3, 3]
    sides = [[apex, base[k], base[(k + 1) % 4], apex] for k in range(4)]
    return np.array(sides + [list(base)])


def _thumb_views(points_b: np.ndarray, size: int) -> list[dict]:
    """Top (orthographic, Blender −Z) and oblique (perspective 50°) views of the Blender-frame points."""
    from gigasplat.geometry.camera import look_at

    lo, hi = points_b.min(axis=0), points_b.max(axis=0)
    centre, ext = (lo + hi) / 2, np.maximum(hi - lo, 1e-3)
    w = size
    h = int(np.clip(round(size * ext[1] / ext[0]), size // 8, size))
    ortho = 1.05 * max(ext[0], ext[1] * w / h)
    top = np.eye(4)
    top[:3, 3] = [centre[0], centre[1], hi[2] + ext.max()]
    radius = 0.5 * float(np.linalg.norm(ext))
    hfov = 50.0
    direction = np.array([-0.55, -1.0, 0.75]) / np.linalg.norm([-0.55, -1.0, 0.75])
    eye = centre + direction * radius / math.sin(math.radians(hfov) / 2) * 0.9
    obl = look_at(eye, centre, up=(0.0, 0.0, 1.0))
    return [{"name": "top", "matrix": top.tolist(), "ortho_scale": ortho, "width": w, "height": h,
             "clip_end": float(2 * ext.max() + ext[2] + 10)},
            {"name": "oblique", "matrix": obl.tolist(), "lens_mm": 36.0 / (2 * math.tan(math.radians(hfov) / 2)),
             "width": 1280, "height": 720, "clip_end": float(4 * radius + 10)}]


def _legend(png: Path, lo: float, hi: float, levels: list[int], n_uncovered: int) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(png).convert("RGB")
    bar_h, pad = 70, 10
    out = Image.new("RGB", (max(img.width, 900), img.height + bar_h), (20, 20, 20))
    out.paste(img, (0, 0))
    d = ImageDraw.Draw(out)
    try:
        font = ImageFont.load_default(size=16)
    except TypeError:
        font = ImageFont.load_default()
    y0, gw = img.height + pad, 300
    grad = (viridis(np.linspace(0, 1, gw)) * 255).astype(np.uint8)
    out.paste(Image.fromarray(np.repeat(grad[None], 18, axis=0), "RGB"), (pad, y0))
    d.text((pad, y0 + 22), f"target GSD {lo:.1f} mm (fine)", fill=(230, 230, 230), font=font)
    d.text((pad + gw - 110, y0 + 22), f"{hi:.1f} mm", fill=(230, 230, 230), font=font)
    x = pad + gw + 30
    for lv in levels:
        rgb = tuple(int(c * 255) for c in LEVEL_RGB[lv % len(LEVEL_RGB)])
        d.rectangle([x, y0, x + 16, y0 + 16], fill=rgb)
        d.text((x + 22, y0), f"L{lv} cameras", fill=(230, 230, 230), font=font)
        x += 130
    d.rectangle([pad + gw + 30, y0 + 26, pad + gw + 46, y0 + 42], fill=(255, 0, 255))
    d.text((pad + gw + 52, y0 + 26), f"uncovered samples: {n_uncovered}", fill=(230, 230, 230), font=font)
    out.save(png)


def preview_args(workdir, size: int = THUMB_SIZE) -> tuple[dict, dict]:
    """Arrays (in ``<workdir>/preview_data``) and the args of the Blender side for a planned workdir; numpy only, so
    the Studio panel calls it inside Blender too. Returns (args, info with lo, hi, levels, cams, unc, tiles, l0)."""
    from gigasplat.blender.axes import A4, camera_to_blender, to_blender
    from gigasplat.workdir import WorkdirError, l0_ply, level_cameras, level_doc, plan_levels, read_samples

    workdir = Path(workdir)
    levels = plan_levels(workdir)
    if not levels:
        raise WorkdirError(f"{workdir}/plan has no level_<l>.json: run `gigasplat plan <scene.yaml>` first")
    samples, l0 = read_samples(workdir), l0_ply(workdir)
    data = workdir / "preview_data"
    data.mkdir(parents=True, exist_ok=True)
    pos, g = samples["pos"].astype(np.float64), samples["g_mm"].astype(np.float64)
    rgb, lo, hi = gsd_colours(g)
    r = 0.35 * float(samples["s_world"])
    unc_ids = set()
    for lv in levels:
        unc_ids.update(level_doc(workdir, lv).get("uncovered_ids", []))
    unc = np.isin(samples["id"], np.fromiter(unc_ids, np.int64, len(unc_ids)))
    np.save(data / "samples_pos.npy", pos)
    np.save(data / "samples_rgb.npy", rgb)
    np.save(data / "uncovered_pos.npy", pos[unc])
    cams = {lv: level_cameras(workdir, lv) for lv in levels}
    centres = np.array([c.c2w[:3, 3] for lv in levels for c in cams[lv]]).reshape(-1, 3)
    pts = np.vstack([pos, centres])
    h = max(1e-3, 0.006 * float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))))
    level_args = []
    for lv in levels:
        mpath = data / f"markers_L{lv}.npy"
        np.save(mpath, np.array([marker_corners(c, h) for c in cams[lv]]).reshape(-1, 4, 3))
        level_args.append({"level": lv, "cameras": [camera_to_blender(c) for c in cams[lv]], "markers": str(mpath.resolve()),
                           "rgb": LEVEL_RGB[lv % len(LEVEL_RGB)]})
    thumbs = workdir / "thumbs"
    tiles = sorted((workdir / "master" / "tiles").glob("*.ply"))  # merged levels (S7), viewing only like L0
    args = {"l0_ply": str(l0.resolve()), "master_plys": [str(p.resolve()) for p in tiles], "data_dir": str(data.resolve()), "sample_radius": r, "levels": level_args,
            "views": _thumb_views(to_blender(pts), size), "thumbs_dir": str(thumbs.resolve()),
            "blend": str((workdir / "preview.blend").resolve()), "axes": A4.tolist()}
    return args, {"lo": lo, "hi": hi, "levels": levels, "cams": cams, "unc": unc, "tiles": tiles, "l0": l0,
                  "pos": pos}


def build_preview(workdir, size: int = THUMB_SIZE, timeout_s: float | None = None, blender=None) -> dict:
    from gigasplat.blender.run import DEFAULT_TIMEOUT_S, run_script
    from gigasplat.geometry.ply import read_header

    workdir = Path(workdir)
    args, info = preview_args(workdir, size)
    lo, hi, levels, cams, unc, tiles, l0, pos = (info[k] for k in ("lo", "hi", "levels", "cams", "unc", "tiles", "l0",
                                                                   "pos"))
    thumbs = workdir / "thumbs"
    res = run_script(Path(__file__), args, workdir / "preview_logs",
                     DEFAULT_TIMEOUT_S if timeout_s is None else timeout_s, blender)
    pngs = [thumbs / f"{v['name']}.png" for v in args["views"]]
    for p in pngs:
        _legend(p, lo, hi, levels, int(unc.sum()))
    summary = {"blend": str(workdir / "preview.blend"), "thumbs": [str(p) for p in pngs], "l0_ply": str(l0),
               "l0_splats": read_header(l0).count, "master_tiles": len(tiles),
               "master_splats": sum(read_header(p).count for p in tiles), "master_points": res.get("master_points", 0),
               "samples": int(len(pos)), "uncovered": int(unc.sum()),
               "gsd_mm": [lo, hi], "levels": {f"L{lv}": len(cams[lv]) for lv in levels},
               "collections": res["collections"], "camera_names": res["cameras"], "seconds": res["seconds"], "wall_seconds": res["wall_seconds"],
               "blender": res["blender"]}
    (workdir / "preview.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


# ---------------------------------------------------------------- Blender side
def _l0_points(bl, path, coll, axes):
    """The L0 PLY as Blender imports it (a 3DGS point cloud), left as imported: viewing only, hidden in the thumbnails."""
    obj = bl.import_ply(path, coll, "L0 splats", axes)
    a = bl.splat_arrays(obj)
    return obj, (len(a["pos"]) if a is not None else None)


def _marker_points(bl, name, pos, r, rgb, coll, axes):
    me = bl.octahedra(name, pos, r, rgb)
    obj = bl.add_object(name, me, coll, axes)
    obj.data.materials.append(bl.emission_material(f"{name} colour"))
    return obj


# Blender collection colour tags per level (outliner), in the order of LEVEL_RGB: white-ish none, blue, orange, green,
# yellow, violet
LEVEL_TAGS = ("NONE", "COLOR_05", "COLOR_02", "COLOR_04", "COLOR_03", "COLOR_06")


def add_plan_objects(bl, args: dict, parent=None) -> tuple[int, dict]:
    """Heat map (samples coloured by log10 target GSD), uncovered samples, one camera collection per level (colour
    tag per level) and the camera markers, from ``preview_args``. Shared by ``preview.blend`` and the Studio panel."""
    axes = args["axes"]
    data, r = Path(args["data_dir"]), args["sample_radius"]
    pos = np.load(data / "samples_pos.npy")
    _marker_points(bl, "samples", pos, r, np.load(data / "samples_rgb.npy"),
                   bl.collection("samples (log10 GSD mm)", parent), axes)
    unc = np.load(data / "uncovered_pos.npy")
    if len(unc):
        _marker_points(bl, "uncovered", unc, 1.4 * r, (1.0, 0.0, 1.0), bl.collection("uncovered samples", parent), axes)
    markers = bl.collection("camera markers", parent)
    n_cams = {}
    for lv in args["levels"]:
        coll = bl.collection(f"cameras L{lv['level']}", parent)
        coll.color_tag = LEVEL_TAGS[lv["level"] % len(LEVEL_TAGS)]
        for d in lv["cameras"]:
            bl.camera(d, coll)
        n_cams[coll.name] = sorted(o.name for o in coll.objects)
        corners = np.load(lv["markers"])
        if len(corners):
            me = bl.quads_mesh(f"markers L{lv['level']}", corners, lv["rgb"])
            obj = bl.add_object(me.name, me, markers, axes)
            obj.data.materials.append(bl.emission_material(f"markers L{lv['level']} colour"))
    return int(len(pos)), n_cams


def _blender_main(args: dict) -> dict:
    import bpy

    from gigasplat.blender import bl

    scene = bpy.context.scene
    bl.clear_scene()
    axes = args["axes"]
    l0, n_l0 = _l0_points(bl, args["l0_ply"], bl.collection("L0"), axes)
    l0.hide_render = True  # in the .blend for viewing; the thumbnails show the heat map, which lies on the L0 surface
    n_master = 0
    if args.get("master_plys"):
        mcoll = bl.collection("master")
        for p in args["master_plys"]:
            obj = bl.import_ply(p, mcoll, f"master {Path(p).stem}", axes)
            obj.hide_render = True
            a = bl.splat_arrays(obj)
            n_master += len(a["pos"]) if a is not None else 0
    n_samples, n_cams = add_plan_objects(bl, args)
    views = bl.collection("thumb cameras")
    thumbs = Path(args["thumbs_dir"])
    thumbs.mkdir(parents=True, exist_ok=True)
    bl.png_output(scene, "CYCLES", samples=4)
    scene.cycles.filter_width = 1.0
    view_objs = []
    for v in args["views"]:
        cd = bpy.data.cameras.new(f"thumb {v['name']}")
        if "ortho_scale" in v:
            cd.type, cd.ortho_scale = "ORTHO", v["ortho_scale"]
        else:
            cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, v["lens_mm"]
        cd.clip_start, cd.clip_end = 0.01, v["clip_end"]
        obj = bl.add_object(f"thumb {v['name']}", cd, views, v["matrix"])
        bl.render(scene, obj, v["width"], v["height"], thumbs / f"{v['name']}.png")
        view_objs.append(obj)
    scene.camera = view_objs[-1]
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    return {"collections": [c.name for c in scene.collection.children], "l0_points": n_l0, "master_points": n_master,
            "samples": n_samples, "cameras": n_cams}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from gigasplat.blender import bl as _bl

    _bl.main(_blender_main)
