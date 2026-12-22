# SH-T2h: shots of the open «t2» window with plan_k (after t2_plan_k_blend.py).
#   python -X utf8 -m gigasplat blender exec scripts/proto/show_t2h_shots.py --work work/studio_show_t2
#   TWICE: the first run only hides the «Рост деревом» sidebar (drawn over the view, gone with the next redraw), the
#   second takes the shots on the whole view, brings the sidebar back and saves the file;
#   then: python -X utf8 scripts/proto/t2_window_k.py caption work/show/t2/t2l_<kind>_raw.png <kind>   (the strip)
# ``bpy``, ``area``, ``region``, ``rv3d``, ``shot`` come from the bridge. «top» = the whole path from above, «req3» =
# request 3 from the side. For the shots only plan_k, the bought views, his path, the photo and the draft splat are shown
# on a grey background; then the layers, background and lens are restored and the window is left in the whole-path top
# view. Optional globals (a file that sets them and runs this one): ONLY, BG, TOP_FILL, REQ3_FILL, REQ3_SIDE, REQ3_UP,
# REQ3_CTX (fit the pink context frames too), KEEP.
import importlib
import json
import sys
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
if "__file__" in globals():
    CODE = Path(__file__).resolve().parents[2]            # the tree this script stands in; ROOT is the data
else:                                                     # `gigasplat blender exec`: the Studio's own tree
    import gigasplat
    CODE = Path(gigasplat.__file__).resolve().parents[1]
if str(CODE / "scripts" / "proto") not in sys.path:
    sys.path.insert(0, str(CODE / "scripts" / "proto"))
import t2_window as tw  # noqa: E402

importlib.reload(tw)
G = globals()
out = ROOT / "work" / "show" / "t2"
KEEP = G.get("KEEP", ("план k · запросы 3–5", "запрос 1 · виды", "запрос 2 · виды", "Путь Андрея", "Фото Андрея",
                      "черновой сплав"))
ONLY = G.get("ONLY", ("top", "req3"))
sc = bpy.context.scene
vl = bpy.context.view_layer
view = tw.View(area, region, rv3d)
space = view.space


def corners(pred):
    """World points of the frusta (apex, base corners, number) of the frame objects ``pred`` accepts."""
    vl.update()                     # objects of a layer just switched on still stand at identity
    P = []
    for o in bpy.data.objects:
        if o.type in ("CURVE", "FONT") and pred(o):
            M = np.asarray(o.matrix_world)
            P += [M[:3, :3] @ np.asarray(c) + M[:3, 3] for c in o.bound_box]
    return np.asarray(P)


def top():
    mine = ("план k ", "запрос 1 · виды", "запрос 2 · виды", "Путь Андрея")
    P = corners(lambda o: o.name.startswith(mine) and not o.name.endswith("линия"))     # the line's box is far too wide
    lo, hi = P.min(0), P.max(0)
    space.lens = 50.0
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler((0.0, 0.0, json.loads(sc["gs_view"])["euler"][2]), "XYZ").to_quaternion()
    rv3d.view_location = Vector(((lo + hi) / 2).tolist())
    rv3d.view_distance = 1.5 * float(np.linalg.norm((hi - lo)[:2]))
    return view.fit(P, G.get("TOP_FILL", 0.95)), view.inside(P), len(P)


def req3():
    P = corners(lambda o: o.name.startswith("план k 3") or (G.get("REQ3_CTX", False) and o.name.startswith("план k К")))
    c = (P.min(0) + P.max(0)) / 2
    R = float(np.linalg.norm(P.max(0) - P.min(0))) / 2
    th = json.loads(sc["gs_view"])["euler"][2]                      # the path runs along the view's horizontal
    across = np.array([-np.sin(th), np.cos(th), 0.0]) * G.get("REQ3_SIDE", -1.0)
    space.lens = 35.0
    view.look(c + 1.6 * R * across + G.get("REQ3_UP", 1.9) * R * np.array([0.0, 0.0, 1.0]), c)
    return view.fit(P, G.get("REQ3_FILL", 0.9)), view.inside(P), len(P)


if space.show_region_ui:
    bpy.app.driver_namespace["t2g_sidebar"] = next((r.width for r in area.regions if r.type == "UI"), 0)
    space.show_region_ui = False
    print("sidebar hidden: run again for the shots")
else:
    saved_lc = {lc.name: lc.hide_viewport for lc in vl.layer_collection.children}
    cloud = bpy.data.objects.get("Сцена точки")
    saved_cloud = cloud.hide_get() if cloud else None
    sh = space.shading
    saved = (space.lens, sh.background_type, tuple(sh.background_color))
    res = {}
    try:
        for lc in vl.layer_collection.children:
            lc.hide_viewport = not lc.name.startswith(tuple(KEEP))
        if cloud is not None:
            cloud.hide_set(True)
        sh.background_type, sh.background_color = "VIEWPORT", tuple([G.get("BG", 0.55)] * 3)
        for kind in ONLY:
            res[kind + "_fit"] = dict(top=top, req3=req3)[kind]()
            res[kind] = shot(str(out / f"t2l_{kind}_raw.png"), None, False)["bytes"]
    finally:
        for lc in vl.layer_collection.children:
            if lc.name in saved_lc:
                lc.hide_viewport = saved_lc[lc.name]
        if cloud is not None:
            cloud.hide_set(saved_cloud)
        space.show_region_ui = True
        top()
        space.lens, sh.background_type, sh.background_color = saved
        bpy.ops.wm.save_mainfile()
    print(json.dumps(res, ensure_ascii=False, default=str)[:900])
