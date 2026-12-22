"""E1 (Egypt photo): the planned L0 rig in Blender, for the maintainer to check before anything is paid.

Builds, from ``scripts/e1_corridor.py`` output: the photo on its corridor relief (sky drawn at SKY_M, no depth), the
input camera (white), every L0 candidate camera as a numbered frustum (kept: coloured by its atlasGenerate batch,
dolly yellow; dropped: grey, short), and the three E1 primitives (inscription red, ride path green, drone volume blue).
Renders the views with Blender itself (EEVEE, burnt-in note), saves the .blend and, in the GUI, a window screenshot.
Atlas → Blender axes: (x, y, z) → (x, −z, y) (spec §3).

    set GIGASPLAT_E1_IMAGE=<photo>
    blender --factory-startup --python scripts/e1_rig_blender.py -- [work/e1]

Without ``-b`` Blender stays open on the built scene, viewport through the overview camera.
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gigasplat.blender import bl  # noqa: E402

A4 = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
SKY_M = 150.0
PITCH_LABEL = {-15.0: 0.7, 0.0: 1.0, 15.0: 1.3}  # labels of one yaw at different depths, readable from the top
STEP = 4  # relief vertex every STEP pixels of the 640 × 360 depth
W, H = 1280, 720
COLOURS = {"input": (1.0, 1.0, 1.0), "batch": [(1.0, 0.55, 0.1), (0.2, 0.85, 1.0), (0.7, 0.4, 1.0)],
           "dolly": (1.0, 0.92, 0.2), "dropped": (0.45, 0.45, 0.45), "inscription": (1.0, 0.1, 0.1),
           "path": (0.2, 1.0, 0.3), "volume": (0.3, 0.5, 1.0)}


def to_b(p):
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


def photo_material(path: str):
    mat = bpy.data.materials.new("photo")
    nt = mat.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(path)
    img.pack()  # the .blend opens without the private file next to it (work/ is gitignored)
    tex.image = img
    tex.extension = "CLIP"
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def relief_meshes(relief: dict, mat, coll) -> None:
    depth = relief["depth"]
    h, w = depth.shape
    c2w = np.asarray(relief["c2w"], float)
    f = w / (2 * math.tan(math.radians(float(relief["hfov_deg"])) / 2))
    us = np.arange(0, w + 1, STEP).clip(0, w - 1)
    vs = np.arange(0, h + 1, STEP).clip(0, h - 1)
    uu, vv = np.meshgrid(us, vs)
    d = depth[vv, uu].astype(float)
    ray = np.stack([(uu + 0.5 - w / 2) / f, -(vv + 0.5 - h / 2) / f, -np.ones_like(d)], -1)
    sky = ~np.isfinite(d)
    zsky = SKY_M / np.linalg.norm(ray, axis=-1)
    pts = ray * np.where(sky, zsky, d)[..., None]
    world = pts @ c2w[:3, :3].T + c2w[:3, 3]
    uv = np.stack([(uu + 0.5) / w, 1 - (vv + 0.5) / h], -1)
    ny, nx = d.shape
    for name, want_sky in (("photo relief (corridor model)", False), ("photo sky (no depth, drawn at 150 m)", True)):
        faces = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                q = [(j, i), (j + 1, i), (j + 1, i + 1), (j, i + 1)]
                s = [sky[a] for a in q]
                # the corridor has no occlusion edge: every all-depth quad is surface (grazing water included)
                if (want_sky and all(s)) or (not want_sky and not any(s)):
                    faces.append([a * nx + b for a, b in q])
        me = bpy.data.meshes.new(name)
        me.from_pydata(to_b(world.reshape(-1, 3)).tolist(), [], faces)
        uvl = me.uv_layers.new(name="UVMap")
        flat = uv.reshape(-1, 2)
        for loop in me.loops:
            uvl.data[loop.index].uv = flat[loop.vertex_index]
        me.materials.append(mat)
        bl.add_object(name, me, coll)


def tube(name: str, polylines, rgb, coll, radius: float):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 1
    for pl in polylines:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pl) - 1)
        for k, p in enumerate(to_b(np.asarray(pl, float))):
            sp.points[k].co = (*p, 1.0)
    cu.materials.append(bl.emission_material(f"{name} colour", rgb=rgb, strength=1.5))
    return bl.add_object(name, cu, coll)


def frustum_lines(c2w, length: float, hfov_deg: float, label_at: float = 1.0):
    t = math.tan(math.radians(hfov_deg) / 2)
    tv = t * H / W
    c2w = np.asarray(c2w, float)
    o = c2w[:3, 3]
    cs = [c2w[:3, :3] @ (np.array([sx * t, sy * tv, -1.0]) * length) + o for sx, sy in
          ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    up = c2w[:3, :3] @ (np.array([0, tv * 1.35, -1.0]) * length) + o
    lines = [[o, c] for c in cs] + [cs + [cs[0]], [cs[3], up, cs[2]]]
    centre = c2w[:3, :3] @ np.array([0, 0, -1.08 * length * label_at]) + o
    return lines, centre


def label(text: str, at_atlas, rgb, size: float, coll, target):
    cu = bpy.data.curves.new(f"label {text}", "FONT")
    cu.body = text
    cu.size = size
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.materials.append(bl.emission_material(f"label {text} colour", rgb=rgb, strength=2.0))
    obj = bl.add_object(f"label {text}", cu, coll)
    obj.location = Vector(to_b(at_atlas).tolist())
    for kind in ("COPY_ROTATION", "COPY_SCALE"):  # face the shot camera: the target carries its rotation and a scale
        obj.constraints.new(kind).target = target
    return obj


def make_camera(name: str, coll, c2w_b=None, lens: float = 35.0, ortho: float | None = None):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, lens
    cd.clip_start, cd.clip_end, cd.display_size = 0.05, 2000.0, 0.6
    if ortho:
        cd.type, cd.ortho_scale = "ORTHO", ortho
    return bl.add_object(name, cd, coll, None if c2w_b is None else c2w_b)


def look_at(eye_atlas, target_atlas):
    eye, tgt = Vector(to_b(eye_atlas).tolist()), Vector(to_b(target_atlas).tolist())
    m = (tgt - eye).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    m.translation = eye
    return m


def build(out: Path) -> dict:
    rig = json.loads((out / "rig.json").read_text(encoding="utf-8"))
    rel = np.load(out / "relief.npz")
    photo = os.environ.get("GIGASPLAT_E1_IMAGE", "")
    if not photo or not Path(photo).is_file():
        raise SystemExit("set GIGASPLAT_E1_IMAGE to the Egypt photo")
    bl.clear_scene()
    for blk in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights, bpy.data.curves):
        for b in list(blk):
            blk.remove(b)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    photo_c = bl.collection("photo on the corridor relief")
    rig_c = bl.collection("L0 rig (numbered frustums)")
    drop_c = bl.collection("L0 dropped (not generated)")
    prim_c = bl.collection("E1 primitives")
    vol_c = bl.collection("E1 drone volume")
    shot_c = bl.collection("shot cameras")
    relief_meshes({"depth": rel["depth"], "c2w": rel["c2w"], "hfov_deg": float(rel["hfov_deg"])},
                  photo_material(photo), photo_c)

    target = bpy.data.objects.new("label target (labels copy its rotation)", None)
    shot_c.objects.link(target)
    hfov = float(rig["input"]["hfov_deg"])
    lens = 36.0 / (2 * math.tan(math.radians(hfov) / 2))
    inp = make_camera("L0-00000 input (the photo)", rig_c, Matrix((A4 @ np.asarray(rig["input"]["c2w"])).tolist()),
                      lens)
    lines, ctr = frustum_lines(rig["input"]["c2w"], 6.0, hfov)
    tube("frustum L0-00000 input", lines, COLOURS["input"], rig_c, 0.04)
    label("0 input", ctr + np.array([0.0, 1.6, 0.0]), COLOURS["input"], 0.6, rig_c, target)
    cams = {"L0-00000": inp}
    for c in rig["candidates"]:
        n = int(c["id"].split("-")[1])
        at = PITCH_LABEL.get(c["pitch_deg"], 1.0)
        m = Matrix((A4 @ np.asarray(c["c2w"])).tolist())
        if c["kept"]:
            rgb = COLOURS["dolly"] if c["kind"] != "rotation" else COLOURS["batch"][min(c["batch"], 2)]
            lines, ctr = frustum_lines(c["c2w"], 4.0, hfov, at)
            tube(f"frustum {c['id']}", lines, rgb, rig_c, 0.03)
            label(str(n), ctr, rgb, 0.8, rig_c, target)
            cams[c["id"]] = make_camera(f"{c['id']} batch {c['batch'] + 1}", rig_c, m, lens)
        else:
            lines, ctr = frustum_lines(c["c2w"], 2.5, hfov, at)
            tube(f"frustum {c['id']} dropped", lines, COLOURS["dropped"], drop_c, 0.012)
            label(str(n), ctr, COLOURS["dropped"], 0.35, drop_c, target)
            cams[c["id"]] = make_camera(f"{c['id']} dropped", drop_c, m, lens)

    # E1 primitives (examples/egypt-real): inscription point, ride path, drone volume
    me = bpy.data.meshes.new("inscription")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=0.3)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(bl.emission_material("inscription colour", rgb=COLOURS["inscription"], strength=2.0))
    ins = bl.add_object("hero-boat: inscription [-4, -1.5, -12]", me, prim_c)
    ins.location = Vector(to_b([-4.0, -1.5, -12.0]).tolist())
    tube("canal-ride: centre-line path", [[[0, -0.4, -6], [0, -0.4, -78]]], COLOURS["path"], prim_c, 0.06)
    lo, hi = np.array([-10, 0, -80.0]), np.array([10, 20, 0.0])

    def ring(y):
        return [[lo[0], y, lo[2]], [hi[0], y, lo[2]], [hi[0], y, hi[2]], [lo[0], y, hi[2]], [lo[0], y, lo[2]]]

    box = [ring(lo[1]), ring(hi[1])] + [[[x, lo[1], z], [x, hi[1], z]] for x in (lo[0], hi[0]) for z in (lo[2], hi[2])]
    tube("drone: flight volume", box, COLOURS["volume"], vol_c, 0.05)

    over = make_camera("shot overview", shot_c, look_at([9.0, 6.5, 12.0], [-1.0, -0.5, -14.0]), 26.0)
    close = make_camera("shot rig close-up", shot_c, look_at([4.0, 9.0, 9.0], [-1.0, -1.5, -9.0]), 22.0)
    # straight down; image right = Atlas -Z (forward) = Blender +Y, image up = Blender -X (Atlas -X, the left bank)
    top_m = Matrix(((0, -1, 0, 0), (1, 0, 0, 9.0), (0, 0, 1, 80.0), (0, 0, 0, 1)))
    top = make_camera("shot top (orthographic)", shot_c, top_m, ortho=34.0)
    return {"scene": scene, "cams": cams, "over": over, "close": close, "top": top, "target": target, "rig": rig,
            "collections": {"rig": rig_c, "drop": drop_c, "prim": prim_c, "vol": vol_c, "photo": photo_c}}


def shots(b: dict, out: Path) -> list:
    scene = b["scene"]
    bl.png_output(scene, "BLENDER_EEVEE", samples=8)
    scene.world.color = (0.035, 0.04, 0.05)
    if scene.world.node_tree is not None:
        for n in scene.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                n.inputs["Color"].default_value = (0.035, 0.04, 0.05, 1.0)
                n.inputs["Strength"].default_value = 1.0
    r = scene.render
    r.use_stamp = True
    for k in ("use_stamp_date", "use_stamp_time", "use_stamp_render_time", "use_stamp_frame", "use_stamp_scene",
              "use_stamp_filename", "use_stamp_lens", "use_stamp_marker", "use_stamp_memory", "use_stamp_hostname",
              "use_stamp_camera", "use_stamp_frame_range", "use_stamp_sequencer_strip"):
        if hasattr(r, k):
            setattr(r, k, False)
    r.use_stamp_note = True
    r.stamp_font_size = 22
    d = out / "shots"
    d.mkdir(parents=True, exist_ok=True)
    rig = b["rig"]
    cand = {c["id"]: c for c in rig["candidates"]}
    kept = [c for c in rig["candidates"] if c["kept"]]
    nk = sum(c["kind"] == "rotation" for c in kept)
    nd = len(kept) - nk
    allc = ["rig", "drop", "prim", "vol", "photo"]

    def hide(names, v):
        for n in names:
            b["collections"][n].hide_render = v

    plan = [("01_overview", b["over"], [], f"E1 L0 rig: {nk} of 36 rotations + {nd} dolly kept (orange/yellow, one "
             f"atlasGenerate batch), grey = dropped; white = photo camera; red = inscription, green = ride, blue = drone"),
            ("02_rig_closeup", b["close"], ["drop", "vol"], f"kept L0 cameras only: numbers = camera ids; 1-3 look "
             f"ahead, 4-6 turn 30 deg left, 34-36 turn 30 deg right (pitch -15/0/+15), 37-39 move forward"),
            ("03_top", b["top"], [], "top view, forward (-Z) to the right, left bank on top; canal 11 m wide; "
             "photo relief = corridor model fitted on the photo"),
            ("04_input_view", b["cams"]["L0-00000"], ["rig", "drop", "vol"], "L0-00000 = the photo itself; red dot = "
             "hero-boat inscription point, green = ride path (check: dot on the boat cabin)")]
    for cid, why in (("L0-00005", "kept"), ("L0-00039", "kept"), ("L0-00008", "dropped")):
        c = cand[cid]
        what = (f"yaw {c['yaw_deg']:.0f} pitch {c['pitch_deg']:+.0f}" if c["kind"] == "rotation"
                else f"dolly step {c['step']:.0f} forward")
        hf = f", probe {c['hit_fraction']:.0%} on the photo relief" if c.get("hit_fraction") is not None else ""
        verdict = (f"kept, batch {c['batch'] + 1}" if c["kept"] else "dropped (< 25 %), Atlas is not asked for it")
        plan.append((f"0{len(plan) + 1}_{cid}_{why}", b["cams"][cid], ["rig", "drop", "vol"],
                     f"{cid} {what}{hf}: {verdict}; dark = nothing from the photo, Atlas generates it"))
    paths = []
    for name, cam, hidden, note in plan:
        hide(allc, False)
        hide(hidden, True)
        b["target"].matrix_world = cam.matrix_world.copy()
        b["target"].scale = (1.3, 1.3, 1.3) if name == "03_top" else (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()
        r.stamp_note_text = note
        p = d / f"{name}.png"
        bl.render(scene, cam, W, H, p)
        paths.append(str(p))
    hide(allc, False)
    r.use_stamp = False
    return paths


def gui_setup(b: dict, out: Path, result: dict) -> None:
    def first():
        scene = b["scene"]
        scene.camera = b["over"]
        b["target"].matrix_world = b["over"].matrix_world.copy()
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    sp = area.spaces.active
                    sp.shading.type = "MATERIAL"
                    sp.clip_end = 2000.0
                    sp.region_3d.view_perspective = "CAMERA"
                    sp.overlay.show_floor = False
        bpy.app.timers.register(second, first_interval=3.0)
        return None

    def second():
        win = bpy.context.window_manager.windows[0]
        p = out / "shots" / "00_blender_window.png"
        try:
            with bpy.context.temp_override(window=win, screen=win.screen):
                bpy.ops.screen.screenshot(filepath=str(p), check_existing=False)
            result["window_screenshot"] = str(p)
        except Exception as e:  # noqa: BLE001 - the renders are the deliverable; the window shot is a bonus
            result["window_screenshot_error"] = repr(e)
        (out / "blender_result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        return None

    bpy.app.timers.register(first, first_interval=1.0)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = Path(argv[0]) if argv else ROOT / "work" / "e1"
    out = out if out.is_absolute() else ROOT / out
    b = build(out)
    paths = shots(b, out)
    b["scene"].camera = b["over"]
    blend = out / "e1_l0_rig.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), check_existing=False)
    result = {"blend": str(blend), "shots": paths, "blender": bpy.app.version_string}
    (out / "blender_result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    if not bpy.app.background:
        gui_setup(b, out, result)


main()
