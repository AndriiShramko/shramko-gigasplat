# SH-T2g: shots of the open «t2» window with the bought requests 1 and 2 (after t2_req2_blend.py).
#   python -X utf8 -m gigasplat blender exec scripts/proto/show_t2g_shots.py --work work/studio_show_t2
#   TWICE: the first run only hides the «Рост деревом» sidebar (it is drawn over the view and goes with the next redraw),
#   the second takes the shots on the whole view and brings the sidebar back;
#   then: python -X utf8 scripts/proto/t2_req2.py caption work/show/t2/t2k_<kind>_raw.png <kind>   (the strip)
# ``bpy``, ``area``, ``region``, ``rv3d``, ``shot`` come from the bridge. For the shots only the bought views, the points
# of request 2, his path and the photo are shown on a mid-grey background; kind «top_draft» is «top» with the draft
# splat instead of the points (the comparison), «window» = the window as it stands (every layer, its background). Then the layers, background and lens are restored and the window is left
# in a top view of the bought part and saved. Optional globals: ONLY, BG, TOP_FILL, START_K, START_UP, START_AHEAD, LENS_START.
import json
from pathlib import Path

import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Euler, Vector

out = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend") / "work" / "show" / "t2"
KEEP = ("запрос 1 · виды", "запрос 2 · виды", "Путь Андрея", "Фото Андрея")
G = globals()
ONLY = G.get("ONLY", ("top", "top_draft", "start", "window"))
sc = bpy.context.scene
space = area.spaces.active
vl = bpy.context.view_layer


def look(eye, target):
    eye, target = Vector(eye), Vector(target)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = (target - eye).length


def proj(P):
    q = [location_3d_to_region_2d(region, rv3d, Vector(np.asarray(x, float).tolist())) for x in P]
    return np.asarray([(v.x, v.y) for v in q if v is not None])


def free():
    """The 3D view between the tool bar and the «Рост деревом» sidebar, px."""
    ui = next((r for r in area.regions if r.type == "UI"), None)
    tl = next((r for r in area.regions if r.type == "TOOLS"), None)
    w = max(ui.width if ui is not None else 0, bpy.app.driver_namespace.get("t2g_sidebar", 0))
    return (tl.width if tl is not None and tl.width > 1 else 0, region.width - (w if space.show_region_ui else 0))


def fit(P, frac):
    x0, x1 = free()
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
    return [round(float(s), 3), round(float(dx), 1), round(float(dy), 1)]


def bought():
    return np.asarray([np.asarray(o.matrix_world)[:3, 3] for o in bpy.data.objects
                       if o.type == "CAMERA" and "gs_verdict" in o])


def top_bought():
    P = bought()
    lo, hi = P.min(0), P.max(0)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler((0.0, 0.0, json.loads(sc["gs_view"])["euler"][2]), "XYZ").to_quaternion()
    rv3d.view_location = Vector(((lo + hi) / 2).tolist())
    rv3d.view_distance = 1.5 * float(np.linalg.norm((hi - lo)[:2]))
    return fit(P, G.get("TOP_FILL", 0.86))


def layers(*names):
    for lc in vl.layer_collection.children:
        lc.hide_viewport = not lc.name.startswith(names)


if space.show_region_ui:
    bpy.app.driver_namespace["t2g_sidebar"] = next((r.width for r in area.regions if r.type == "UI"), 0)
    space.show_region_ui = False
    print("sidebar hidden: run again for the shots")
else:
    saved_lc = {lc.name: lc.hide_viewport for lc in vl.layer_collection.children}
    his_cloud = bpy.data.objects.get("Сцена точки")
    saved_cloud = his_cloud.hide_get() if his_cloud else None
    sh = space.shading
    saved = (space.lens, sh.background_type, tuple(sh.background_color))
    res = {}
    try:
        if his_cloud is not None:
            his_cloud.hide_set(True)
        sh.background_type, sh.background_color = "VIEWPORT", tuple([G.get("BG", 0.55)] * 3)
        photo = next(o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Фото Андрея"))
        M = np.asarray(photo.matrix_world)
        p, fwd = M[:3, 3], -M[:3, 2] * [1.0, 1.0, 0.0]
        fwd = fwd / np.linalg.norm(fwd)
        up = np.array([0.0, 0.0, 1.0])
        for kind in ONLY:
            if kind == "window":
                continue
            layers(*KEEP, "черновой сплав" if kind.endswith("_draft") else "запрос 2 · точки")
            if kind.startswith("top"):
                space.lens = 50.0
                res[kind + "_fit"] = top_bought()
            else:
                space.lens = G.get("LENS_START", 32.0)
                look(p - G.get("START_K", 8.0) * fwd + G.get("START_UP", 8.0) * up,
                     p + G.get("START_AHEAD", 8.0) * fwd)
                rv3d.update()
                x0, x1 = free()
                q = proj(bought())
                res[kind + "_inside"] = int(((q[:, 0] > x0) & (q[:, 0] < x1) & (q[:, 1] > 0)
                                             & (q[:, 1] < region.height)).sum())
            res[kind] = shot(str(out / f"t2k_{kind}_raw.png"), None, False)["bytes"]
    finally:
        for lc in vl.layer_collection.children:
            if lc.name in saved_lc:
                lc.hide_viewport = saved_lc[lc.name]
        if his_cloud is not None:
            his_cloud.hide_set(saved_cloud)
        space.lens, sh.background_type, sh.background_color = saved
        top_bought()
        if "window" in ONLY:
            res["window"] = shot(str(out / "t2k_window_raw.png"), None, False)["bytes"]
        space.show_region_ui = True
        top_bought()
        bpy.ops.wm.save_mainfile()
    res["layers"] = {k: not v for k, v in saved_lc.items()}
    print(json.dumps(res, ensure_ascii=False, default=str)[:900])
