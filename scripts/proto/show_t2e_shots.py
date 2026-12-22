# SH-T2e: shots of the open «t2» window with the draft splat and the request-1 views (after t2_draft_blend.py).
#   python -X utf8 -m gigasplat blender exec scripts/proto/show_t2e_shots.py --work work/studio_show_t2
# ``bpy``, ``area``, ``rv3d``, ``shot`` come from the bridge. For the shots only the draft, the 28 views, his path and
# the photo are shown (his point cloud and the plan layers hidden), then everything is restored and the window is
# left in the top view. Optional globals: ONLY = ("top", "start", "red"), START_K / RED_DIST / LENS overrides.
import json
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
out = ROOT / "work" / "show" / "t2"
KEEP = ("запрос 1 · виды", "черновой сплав", "Путь Андрея", "Фото Андрея")
ONLY = globals().get("ONLY", ("top", "start", "red"))
sc = bpy.context.scene
space = area.spaces.active
vl = bpy.context.view_layer


def look(eye, target):
    eye, target = Vector(eye), Vector(target)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = (target - eye).length


def top_view():
    top = json.loads(sc["gs_view"])
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler(top["euler"], "XYZ").to_quaternion()
    rv3d.view_location = Vector(top["centre"])
    rv3d.view_distance = top["distance"]


saved_lc = {lc.name: lc.hide_viewport for lc in vl.layer_collection.children}
his_cloud = bpy.data.objects.get("Сцена точки")
saved_cloud = his_cloud.hide_get() if his_cloud else None
saved_lens = space.lens
res = {}
try:
    for lc in vl.layer_collection.children:
        lc.hide_viewport = not lc.name.startswith(KEEP)
    if his_cloud is not None:
        his_cloud.hide_set(True)
    photo = next(o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Фото Андрея"))
    M = np.asarray(photo.matrix_world)
    p = M[:3, 3]
    fwd = -M[:3, 2]
    fwd[2] = 0.0
    fwd /= np.linalg.norm(fwd)
    sh = space.shading                     # light background: the dark forest points and the holes both read
    saved_bg = (sh.background_type, tuple(sh.background_color))
    sh.background_type, sh.background_color = "VIEWPORT", (0.82, 0.82, 0.82)
    if "top" in ONLY:                      # the start of his path (the 28 views, the draft's dense part), path direction
        space.lens = globals().get("LENS", 50.0)
        top_view()
        rv3d.view_location = Vector((p + globals().get("TOP_AHEAD", 7.0) * fwd).tolist())
        rv3d.view_distance = float(globals().get("TOP_DIST", 32.0))
        res["top"] = shot(str(out / "t2d_top.png"), None, False)
    if "start" in ONLY:
        space.lens = 24.0
        k = globals().get("START_K", 5.0)
        views_lc = next(lc for lc in vl.layer_collection.children if lc.name == "запрос 1 · виды")
        views_lc.hide_viewport = True      # the 28 frusta at the photo hide the coverage ahead
        look(p - k * fwd + np.array([0.0, 0.0, 0.4 * k]), p + 8.0 * fwd)
        res["start"] = shot(str(out / "t2d_start.png"), None, False)
        views_lc.hide_viewport = False
    sh.background_type, sh.background_color = saved_bg[0], saved_bg[1]
    if "red" in ONLY:
        rj = json.loads((out / "draft" / "renders.json").read_text(encoding="utf-8"))["discs"]["red"]
        red, cam = np.asarray(rj["centre_world"]), np.asarray(rj["camera"])[:3, 3]
        dirn = (cam - red) / np.linalg.norm(cam - red)
        space.lens = 35.0
        look(red + globals().get("RED_DIST", 3.0) * dirn, red)
        res["red"] = shot(str(out / "t2d_red.png"), None, False)
        res["red_centre"], res["cam27"] = red.round(2).tolist(), cam.round(2).tolist()
finally:
    for lc in vl.layer_collection.children:
        if lc.name in saved_lc:
            lc.hide_viewport = saved_lc[lc.name]
    if his_cloud is not None:
        his_cloud.hide_set(saved_cloud)
    space.lens = saved_lens
    if "saved_bg" in globals():
        sh.background_type, sh.background_color = saved_bg[0], saved_bg[1]
    top_view()
print(json.dumps(dict(res, layers=list(saved_lc)), ensure_ascii=False, default=str)[:900])
