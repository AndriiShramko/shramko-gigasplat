# SH-T2i: shots of the open «t2» window with request 3 part 1 by verdict (after t2_req3_blend.py).
#   python -X utf8 -m gigasplat blender exec scripts/proto/show_t2i_shots.py --work work/studio_show_t2
#   TWICE: the first run only hides the «Рост деревом» sidebar (drawn over the view, gone with the next redraw), the
#   second takes the shots on the whole view, brings the sidebar back and saves the file;
#   then: python -X utf8 scripts/proto/t2_req3.py caption work/show/t2/t2m_<kind>_raw.png <kind>   (the strip)
# ``bpy``, ``area``, ``region``, ``rv3d``, ``shot`` come from the bridge. «top» = his path 000-008 from above with the
# legend, «start» = from behind his photo along the path, «red» = the two views 3·09 and 3·13 with his frame 006 (every
# other camera hidden for the shot), «through» = THROUGH the window camera of 3·10 with its picture half transparent over
# the points (the frame convention seen by eye). For «start» and «red» the numbers face the eye. Afterwards layers,
# objects, background and lens are restored and the window is left in the top view. Optional globals (a file that sets
# them and runs this one): ONLY, BG, TOP_FILL, START_K, START_UP, START_AHEAD, START_LENS, START_LEFT, START_SIZE, RED_SIDE, RED_UP, RED_ALONG,
# RED_FILL, THROUGH.
import importlib
import json
import sys
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
CODE = Path(__file__).resolve().parents[2] if "__file__" in globals() else ROOT    # ROOT is the data
if str(CODE / "scripts" / "proto") not in sys.path:
    sys.path.insert(0, str(CODE / "scripts" / "proto"))
import t2_window as tw  # noqa: E402

importlib.reload(tw)
from gigasplat.studio import label_layout as ll  # noqa: E402
G = globals()
out = ROOT / "work" / "show" / "t2"
R3 = "запрос 3 · часть 1"
HIS = "Путь Андрея: 11 кадров "
KEEP = {"top": (R3, "запрос 1 · виды", "запрос 2 · виды", "запрос 2 · точки", "Путь Андрея", "Фото Андрея", "план k"),
        "start": (R3, "запрос 1 · виды", "запрос 2 · виды", "запрос 2 · точки", "Путь Андрея", "Фото Андрея", "план k"),
        "red": (R3, "запрос 2 · точки", "Путь Андрея"), "through": (R3,)}
ONLY = G.get("ONLY", ("top", "start", "red", "through"))
sc = bpy.context.scene
vl = bpy.context.view_layer
view = tw.View(area, region, rv3d)
space = view.space
hidden, turned_obs = [], []


def box(pred):
    vl.update()                     # objects of a layer just switched on still stand at identity
    P = []
    for o in bpy.data.objects:
        if o.type in ("CURVE", "FONT", "MESH") and pred(o.name):
            M = np.asarray(o.matrix_world)
            # real points: the world box of a line along his diagonal path is far wider than the line
            Q = ([p.co[:3] for s in o.data.splines for p in s.points] if o.type == "CURVE" else
                 [v.co for v in o.data.vertices] if o.type == "MESH" and len(o.data.vertices) < 1000 else o.bound_box)
            P += [M[:3, :3] @ np.asarray(c) + M[:3, 3] for c in Q]
    return np.asarray(P)


def his(k):
    M = np.asarray(bpy.data.objects[f"{HIS}{k} камера"].matrix_world)
    return M[:3, 3]


def axes():
    u = (his("010") - his("000")) * [1.0, 1.0, 0.0]
    u = u / np.linalg.norm(u)
    return u, np.array([-u[1], u[0], 0.0]), np.array([0.0, 0.0, 1.0])


def hide(pred):
    for o in vl.objects:
        if pred(o.name) and not o.hide_get():
            o.hide_set(True)
            hidden.append(o)


def face_eye(size, r_px):
    """The flat numbers of request 3 turned to the eye, ``size`` times their size, pushed apart on the screen by about
    ``r_px`` (his numbers, drawn there by the panel, stay); all restored afterwards."""
    rv3d.update()
    q = rv3d.view_rotation.to_euler()
    R, U = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0)), rv3d.view_rotation @ Vector((0.0, 1.0, 0.0))
    every = [o for o in bpy.data.collections[R3].all_objects if not o.hide_get()]
    obs = [o for o in every if o.type == "FONT" and o.name.endswith("номер")]
    tags = [o for o in every if "подпись" in o.name]                       # the lines' labels and their plates
    at = view.proj([o.location for o in obs])
    X = ll.spread(at, r_px, view.proj([his(f"{k:03d}") for k in range(3, 11)]), r_px) if r_px else at
    for o in tags:
        turned_obs.append((o, o.rotation_euler.copy(), o.location.copy(), o.scale.copy()))
        o.rotation_euler, o.scale = q, (0.8,) * 3
    for o, a, x in zip(obs, at, X):
        turned_obs.append((o, o.rotation_euler.copy(), o.location.copy(), o.scale.copy()))
        ppm = float(np.linalg.norm(np.diff(view.proj([o.location, o.location + R]), axis=0)))
        o.location = o.location + R * float((x - a)[0] / ppm) + U * float((x - a)[1] / ppm)
        o.rotation_euler, o.scale = q, (size,) * 3


def top():
    P = box(lambda n: n.startswith((R3, "план k 3B", "план k 3C")) and "точки" not in n)
    P = np.vstack([P, [his(k) for k in ("000", "007", "008")]])
    lo, hi = P.min(0), P.max(0)
    space.lens = 50.0
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler((0.0, 0.0, json.loads(sc["gs_view"])["euler"][2]), "XYZ").to_quaternion()
    rv3d.view_location = Vector(((lo + hi) / 2).tolist())
    rv3d.view_distance = 1.5 * float(np.linalg.norm((hi - lo)[:2]))
    return view.fit(P, G.get("TOP_FILL", 0.95)), view.inside(P), len(P)


def start():
    u, left, up = axes()
    p = his("000")
    hide(lambda n: n.startswith(R3 + " легенда") or n.startswith(R3) and n.endswith("выноска"))    # edge-on from here
    space.lens = G.get("START_LENS", 40.0)
    view.look(p - G.get("START_K", 1.0) * u + G.get("START_LEFT", 7.0) * left + G.get("START_UP", 11.0) * up,
              p + G.get("START_AHEAD", 16.0) * u + 1.5 * up)
    face_eye(G.get("START_SIZE", 1.0), 24.0)
    P = box(lambda n: n.startswith(R3) and n.endswith("рамка"))
    return view.inside(P), len(P)


def red():
    u, left, up = axes()
    two = ("3·09", "3·13")
    hide(lambda n: n.startswith(R3) and "точки" not in n and not any(f"{R3} {t} " in n or f"спор {t} " in n for t in two))
    hide(lambda n: n.startswith("Путь Андрея") and not n.startswith(HIS + "006"))     # his path line too: also orange
    hide(lambda n: n.startswith(R3) and n.endswith("выноска"))
    P = box(lambda n: any(n.startswith((f"{R3} {t} ", f"{R3} спор {t} ")) for t in two) or n == f"{HIS}006 рамка")
    c = (P.min(0) + P.max(0)) / 2
    space.lens = 50.0
    view.look(c + 8.0 * (G.get("RED_SIDE", -1.0) * left + G.get("RED_UP", 0.55) * up + G.get("RED_ALONG", 0.0) * u), c)
    r = view.fit(P, G.get("RED_FILL", 0.7))
    face_eye(0.55, 0.0)
    return r, view.inside(P), len(P)


def through():
    cam = next(o for o in bpy.data.collections[R3].all_objects if o.type == "CAMERA"
               and o.name == f"{R3} {G.get('THROUGH', '3·10')} камера")
    hide(lambda n: n.startswith(R3) and "точки" not in n and n != cam.name)
    cam.data.show_background_images = True
    cam.data.background_images[0].alpha = 0.5
    sc.camera = cam
    rv3d.view_perspective = "CAMERA"
    rv3d.view_camera_zoom, rv3d.view_camera_offset = 20.0, (0.0, 0.0)
    return cam.name


def restore_objects():
    for o in hidden:
        o.hide_set(False)
    for o, e, at, s in turned_obs:
        o.rotation_euler, o.location, o.scale = e, at, s
    hidden.clear()
    turned_obs.clear()
    for o in bpy.data.collections[R3].all_objects:
        if o.type == "CAMERA":
            o.data.show_background_images = False
            o.data.background_images[0].alpha = 1.0


if space.show_region_ui:
    bpy.app.driver_namespace["t2g_sidebar"] = next((r.width for r in area.regions if r.type == "UI"), 0)
    space.show_region_ui = False
    print("sidebar hidden: run again for the shots")
else:
    saved_lc = {lc.name: lc.hide_viewport for lc in tw.layer_colls()}
    cloud = bpy.data.objects.get("Сцена точки")
    saved_cloud = cloud.hide_get() if cloud else None
    sh = space.shading
    saved = (space.lens, sh.background_type, tuple(sh.background_color), sc.camera, tuple(o.name for o in bpy.context.selected_objects))
    res = {}
    try:
        if cloud is not None:
            cloud.hide_set(True)
        sh.background_type, sh.background_color = "VIEWPORT", tuple([G.get("BG", 0.55)] * 3)
        for kind in ONLY:
            for lc in vl.layer_collection.children:
                lc.hide_viewport = not lc.name.startswith(tuple(KEEP[kind]))
            for lc in tw.layer_colls():                      # requests 4 and 5 are not the subject of these shots
                if lc.collection.get("gs_plan_k_request") in (4, 5) or "gs_context_of_part" in lc.collection:
                    lc.hide_viewport = True
            try:
                res[kind + "_view"] = dict(top=top, start=start, red=red, through=through)[kind]()
                res[kind] = shot(str(out / f"t2m_{kind}_raw.png"), None, False)["bytes"]
            finally:
                restore_objects()
    finally:
        for lc in tw.layer_colls():
            if lc.name in saved_lc:
                lc.hide_viewport = saved_lc[lc.name]
        if cloud is not None:
            cloud.hide_set(saved_cloud)
        sc.camera = saved[3]
        space.show_region_ui = True
        top()
        space.lens, sh.background_type, sh.background_color = saved[:3]
        bpy.ops.wm.save_mainfile()
    print(json.dumps(res, ensure_ascii=False, default=str)[:900])
