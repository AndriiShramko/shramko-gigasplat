# SH-T2f: shots of the open «t2» window with plan_j requests 2-5 (after t2_plan_j_blend.py).
#   python -X utf8 -m gigasplat blender exec scripts/proto/show_t2f_shots.py --work work/studio_show_t2
#   then: python -X utf8 scripts/proto/t2_window_j.py caption work/show/t2/t2j_<kind>_raw.png <kind>  (the strip)
# ``bpy``, ``area``, ``rv3d``, ``shot`` come from the bridge. For the shots only plan_j, the bought request 1, the draft
# splat, his path and the photo are shown (his point cloud, plan_i and the dropped copies hidden), on a mid-grey
# background; then the layers, the background and the lens are restored and the window is left in the whole-path
# top view. Optional globals: ONLY, BG, TOP_FILL, REQ2_K, REQ2_SIDE, REQ2_FILL, START_K, START_UP, START_AHEAD,
# LENS_TOP, LENS_START. The 3D view under the «Рост деревом» sidebar is left out of the fit.
import json
from pathlib import Path

import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Euler, Vector

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
out = ROOT / "work" / "show" / "t2"
KEEP = ("запрос 1 · виды", "черновой сплав", "Путь Андрея", "Фото Андрея", "план j · запросы 2–5")
ONLY = globals().get("ONLY", ("top", "req2", "start"))
sc = bpy.context.scene
space = area.spaces.active
vl = bpy.context.view_layer
G = globals()


def look(eye, target):
    eye, target = Vector(eye), Vector(target)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = (target - eye).length


def cams(pred):
    return np.asarray([np.asarray(o.matrix_world)[:3, 3] for o in bpy.data.objects if o.type == "CAMERA" and pred(o)])


def proj(P):
    q = [location_3d_to_region_2d(region, rv3d, Vector(np.asarray(x, float).tolist())) for x in P]
    return np.asarray([(v.x, v.y) for v in q if v is not None])


def fit(P, frac):
    """Distance and centre (rotation kept) so the points fill ``frac`` of the 3D view left free by the tool bar
    and the «Рост деревом» sidebar (it overlaps the view: the region runs under it)."""
    ui = next((r for r in area.regions if r.type == "UI"), None)
    tl = next((r for r in area.regions if r.type == "TOOLS"), None)
    x0 = tl.width if tl is not None and tl.width > 1 else 0
    x1 = region.width - (ui.width if ui is not None and ui.width > 1 and space.show_region_ui else 0)
    for _ in range(6):
        rv3d.update()
        q = proj(P)
        s = max(np.ptp(q[:, 0]) / (x1 - x0), np.ptp(q[:, 1]) / region.height) / frac
        rv3d.view_distance = rv3d.view_distance * float(s)
        rv3d.update()
        q = proj(P)
        L = rv3d.view_location.copy()
        R, U = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0)), rv3d.view_rotation @ Vector((0.0, 1.0, 0.0))
        ab = proj([L, L + R])
        ppm = float(np.linalg.norm(ab[1] - ab[0]))
        dx = (q[:, 0].min() + q[:, 0].max()) / 2 - (x0 + x1) / 2
        dy = (q[:, 1].min() + q[:, 1].max()) / 2 - region.height / 2
        rv3d.view_location = L + R * (dx / ppm) + U * (dy / ppm)
    return dict(scale=round(float(s), 3), free_px=[int(x0), int(x1)], off_px=[round(float(dx), 1), round(float(dy), 1)])


def top_whole():
    """Straight down, the panel's yaw (path along the long side), fitted to everything plan-related."""
    P = np.vstack([cams(lambda o: "gs_request" in o or "gs_verdict" in o), cams(lambda o: o.name.startswith("Путь"))])
    lo, hi = P.min(0), P.max(0)
    c = (lo + hi) / 2
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler((0.0, 0.0, json.loads(sc["gs_view"])["euler"][2]), "XYZ").to_quaternion()
    rv3d.view_location = Vector(c.tolist())
    rv3d.view_distance = float(np.linalg.norm((hi - lo)[:2]))
    return dict(centre=c.round(2).tolist(), extent=(hi - lo).round(1).tolist(), last_scale=fit(P, G.get("TOP_FILL", 0.86)))


saved_lc = {lc.name: lc.hide_viewport for lc in vl.layer_collection.children}
his_cloud = bpy.data.objects.get("Сцена точки")
saved_cloud = his_cloud.hide_get() if his_cloud else None
saved_lens = space.lens
sh = space.shading
saved_bg = (sh.background_type, tuple(sh.background_color))
res = {}
try:
    for lc in vl.layer_collection.children:
        lc.hide_viewport = not lc.name.startswith(KEEP)
    if his_cloud is not None:
        his_cloud.hide_set(True)
    sh.background_type, sh.background_color = "VIEWPORT", tuple([G.get("BG", 0.55)] * 3)
    photo = next(o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Фото Андрея"))
    M = np.asarray(photo.matrix_world)
    p = M[:3, 3]
    fwd = -M[:3, 2]
    fwd[2] = 0.0
    fwd /= np.linalg.norm(fwd)
    up = np.array([0.0, 0.0, 1.0])
    if "top" in ONLY:
        space.lens = G.get("LENS_TOP", 50.0)
        res["top_frame"] = top_whole()
        res["top"] = shot(str(out / "t2j_top_raw.png"), None, False)
    if "req2" in ONLY:
        P2 = cams(lambda o: o.get("gs_request") == 2)
        PC = np.asarray([np.asarray(bpy.data.objects[o["gs_on_camera"]].matrix_world)[:3, 3]
                         for o in bpy.data.objects if "gs_context_id" in o])
        P = np.vstack([P2, PC])
        c = (P.min(0) + P.max(0)) / 2
        R = float(np.linalg.norm(P.max(0) - P.min(0))) / 2
        k = G.get("REQ2_K", 1.6)
        side = np.cross(fwd, up) * G.get("REQ2_SIDE", 1.0)
        space.lens = 35.0
        look(c + k * R * side + 0.8 * k * R * up, c)     # from the side: the path runs across the picture
        res["req2_fit"] = fit(P, G.get("REQ2_FILL", 0.72))
        res["req2"] = shot(str(out / "t2j_req2_raw.png"), None, False)
        res["req2_frame"] = dict(centre=c.round(2).tolist(), radius=round(R, 2))
    if "start" in ONLY:
        space.lens = G.get("LENS_START", 40.0)
        k = G.get("START_K", 18.0)
        look(p - k * fwd + G.get("START_UP", 13.0) * up, p + G.get("START_AHEAD", 17.0) * fwd)
        res["start"] = shot(str(out / "t2j_start_raw.png"), None, False)
finally:
    for lc in vl.layer_collection.children:
        if lc.name in saved_lc:
            lc.hide_viewport = saved_lc[lc.name]
    if his_cloud is not None:
        his_cloud.hide_set(saved_cloud)
    sh.background_type, sh.background_color = saved_bg[0], saved_bg[1]
    space.lens = G.get("LENS_TOP", 50.0)
    top_whole()
print(json.dumps(dict(res, layers=list(saved_lc)), ensure_ascii=False, default=str)[:1200])
