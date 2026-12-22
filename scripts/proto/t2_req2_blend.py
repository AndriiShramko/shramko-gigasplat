# SH-T2g: the bought request 2 in the open «t2» window. Run (after ``t2_req2.py prep``) by
#   python -X utf8 -m gigasplat blender exec scripts/proto/t2_req2_blend.py --work work/studio_show_t2
# or in background Blender on a copy (the test): runpy.run_path(this, init_globals=dict(SAVE=False, OUT_JSON=...)).
# Adds (replacing an earlier copy of) two collections:
#   «запрос 2 · виды»: the 28 bought cameras coloured by verdict exactly like «запрос 1 · виды» (green / yellow / red,
#     0.6 m), numbers «2·01»-«2·28», each camera with its generated picture as background, off;
#   «запрос 2 · точки»: «Запрос 2 точки», the real depth points of the accepted views (points_window.npz) drawn by the
#     window's own importer; the face attribute gs_view = index into the object's gs_views (view names).
# Hides (keeps) by the eye icon plan_j's planned request 2 and two older layers whose big labels cover the bought views:
# plan_i (its request 1 is the bought request 1 again, planned) and its grey copy drops. Saves the file unless SAVE=False; BUILD=False only dumps.
# Optional globals: POINTS_NPZ (another point file, the test's mutation). Writes the dump (t2_req2.problems input).
import json
import sys
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
if "__file__" in globals():
    CODE = Path(__file__).resolve().parents[2]            # the tree this script stands in; ROOT is the data
else:                                                     # `gigasplat blender exec`: the Studio's own tree
    import gigasplat
    CODE = Path(gigasplat.__file__).resolve().parents[1]
for _p in (str(CODE), str(CODE / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import show_sh1_blend as sb  # noqa: E402
import t2_window_j as pj  # noqa: E402
import t2_req2 as r2  # noqa: E402
from gigasplat.blender import bl  # noqa: E402

SAVE = globals().get("SAVE", True)
BUILD = globals().get("BUILD", True)
OUT_JSON = Path(globals().get("OUT_JSON", str(r2.WINDOW_JSON)))
POINTS_NPZ = str(globals().get("POINTS_NPZ", r2.NPZ))
FRUSTUM_M = 0.6            # as «запрос 1 · виды» (t2_draft_blend.py)
HIDE_TAG = "SH-T2g: запрос 2 куплен"
STALE = ("План прогулки (plan_i)", "walk · отброшены")
sc = bpy.context.scene
vl = bpy.context.view_layer


def drop(name):
    c = bpy.data.collections.get(name)
    if c is None:
        return
    for ch in list(c.children):
        drop(ch.name)
    for ob in list(c.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if data is not None and data.users == 0:
            for coll in (bpy.data.meshes, bpy.data.cameras, bpy.data.curves):
                if data.name in coll and coll[data.name] == data:
                    coll.remove(data)
                    break                 # ``data`` is gone: its name can no longer be read
    bpy.data.collections.remove(c)


def layer_colls(lc=None):
    lc = lc or vl.layer_collection
    yield lc
    for ch in lc.children:
        yield from layer_colls(ch)


def planned():
    """plan_j's planned request 2 (its layer collection)."""
    return next((lc for lc in layer_colls() if lc.collection.get("gs_request") == 2), None)


def stale():
    return [lc for lc in vl.layer_collection.children if lc.name.startswith(STALE)]


def build():
    for n in [r2.VIEWS, r2.POINTS] + [c.name for c in bpy.data.collections if c.name.startswith(r2.VIEWS + " · ")]:
        drop(n)
    info = json.loads(r2.VIEWS_JSON.read_text(encoding="utf-8"))
    theta = json.loads(sc["gs_view"])["euler"][2] if "gs_view" in sc else 0.0
    groups = []
    for verdict, rgb in info["verdict_rgb"].items():
        vs = [v for v in info["views"] if v["verdict"] == verdict]
        if not vs:
            continue
        label = f"{r2.VIEWS} · {info['verdict_ru'][verdict]} ({len(vs)})"
        items = [(v["label"], v["c2w"], 2 * np.degrees(np.arctan(v["intr"]["width"] / 2 / v["intr"]["fx"])),
                  v["intr"]["width"], v["intr"]["height"]) for v in vs]
        groups.append(sb.plain_frusta(label, items, FRUSTUM_M, theta, tuple(rgb)).name)
        for v in vs:
            cam = bpy.data.objects[f"{label} {v['label']} камера"]
            cam["gs_view_name"], cam["gs_verdict"], cam["gs_bought_request"] = v["name"], verdict, 2
            bg = cam.data.background_images.new()
            bg.image, bg.alpha, bg.display_depth = bpy.data.images.load(v["image"], check_existing=True), 1.0, "FRONT"
            cam.data.show_background_images = False
    sb.regroup(r2.VIEWS, groups)

    plan = next(p for p in json.loads((r2.OUT / "build.json").read_text(encoding="utf-8"))["plans"].values()
                if p.get("active"))
    obj, n = sb.npz_points(POINTS_NPZ, dict(tree=plan["tree"], frustum_m=plan["frustum_m"]), bl.collection(r2.POINTS))
    obj.name = obj.data.name = r2.POINTS_OBJ
    for m in obj.data.materials:
        m.name = f"{r2.POINTS_OBJ} цвет"
    with np.load(POINTS_NPZ) as z:
        obj.data.attributes.new("gs_view", "INT", "FACE").data.foreach_set("value", z["V"].astype(np.int32))
    obj["gs_views"] = json.dumps([v["name"] for v in info["views"]])
    for lc in [planned()] + stale():
        lc.hide_viewport = True
        lc.collection["gs_hidden_by"] = HIDE_TAG


def dump():
    lcs = {lc.collection.name: lc for lc in layer_colls()}
    shown = {n: n in lcs and not lcs[n].hide_viewport for n in (r2.VIEWS, r2.POINTS)}
    views, right, on = {}, 0, 0
    vc = bpy.data.collections.get(r2.VIEWS)
    for o in (vc.all_objects if vc else []):
        if o.type != "CAMERA":
            continue
        # the verdict as the viewer sees it: the colour of the frame, not the tag
        rgb = bpy.data.objects[o.name.replace(" камера", " рамка")].data.materials[0].diffuse_color[:3]
        key = min(r2.td.VERDICT_RGB, key=lambda k: float(np.abs(np.asarray(rgb) - bl.srgb_to_linear(
            np.asarray(r2.td.VERDICT_RGB[k], float))).sum()))
        views.setdefault(key, []).append(str(o["gs_view_name"]))
        bgs = [b.image.filepath for b in o.data.background_images if b.image]
        right += len(bgs) == 1 and Path(bgs[0]).stem == o["gs_view_name"]
        on += bool(o.data.show_background_images)
    per, n, sample = {}, 0, []
    ob = bpy.data.objects.get(r2.POINTS_OBJ)
    if ob is not None:
        me = ob.data
        n = len(me.polygons)
        V = np.empty(n, np.int32)
        me.attributes["gs_view"].data.foreach_get("value", V)
        names = json.loads(ob["gs_views"])
        per = {names[k]: int(c) for k, c in zip(*np.unique(V, return_counts=True))}
        co = np.empty(9 * n, np.float32)
        me.vertices.foreach_get("co", co)
        pick = np.random.default_rng(1).choice(n, min(n, 4000), replace=False)
        C = co.reshape(-1, 3, 3)[pick].mean(1) @ np.asarray(ob.matrix_world)[:3, :3].T
        C = C + np.asarray(ob.matrix_world)[:3, 3]
        sample = [[names[V[i]], *p] for i, p in zip(pick, C.round(5).tolist())]
    r1 = {}
    for o in bpy.data.objects:
        if o.type == "CAMERA" and "gs_verdict" in o and o.get("gs_bought_request", 1) == 1:
            r1[o["gs_verdict"]] = r1.get(o["gs_verdict"], 0) + 1
    lc = planned()
    return dict(views=views, views_shown=shown[r2.VIEWS], points=n, points_shown=shown[r2.POINTS], points_per_view=per,
                backgrounds=dict(right=right, shown=on), request_1=r1, sample=sample, file=bpy.data.filepath,
                stale_hidden=[bool(lc.hide_viewport) for lc in stale()],
                planned_request_2=None if lc is None else dict(
                    cameras=sum(o.type == "CAMERA" for o in lc.collection.objects), hidden=bool(lc.hide_viewport)))


if BUILD:
    build()
res = dump()
if BUILD and SAVE:
    bpy.ops.wm.save_mainfile()
    res["saved"] = bpy.data.filepath
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
OUT_JSON.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
print(json.dumps(dict(views={k: len(v) for k, v in res["views"].items()}, request_1=res["request_1"],
                      points=res["points"], from_views=len(res["points_per_view"]), backgrounds=res["backgrounds"],
                      planned=res["planned_request_2"], problems=r2.problems(res)), ensure_ascii=False))
