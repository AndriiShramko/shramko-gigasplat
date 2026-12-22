# SH-T2e: paid request 1 views and the paid draft splat in the open «t2» window. Run (after `t2_draft.py prep`) by
#   python -X utf8 -m gigasplat blender exec scripts/proto/t2_draft_blend.py --work work/studio_show_t2
# ``bpy`` comes from the bridge. Adds (replacing earlier copies of) two collections:
#   «запрос 1 · виды»: the 28 cameras at their real poses, frusta coloured by verdict (pass green, warn yellow, fail red),
#     numbered 01-28, each camera with its generated image as background (Camera > Background Images), shown off;
#   «черновой сплав»: draft.spz centres (opacity >= 0.15) through the window's own importer for his world
#     (show_sh1_blend.npz_points: the builder's coloured triangles, the plan's frame), object «Черновой сплав точки».
# Saves the file (the window's t2.blend). Prints one JSON line.
import json
import sys
from pathlib import Path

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
from gigasplat.blender import bl  # noqa: E402

D = ROOT / "work" / "show" / "t2" / "draft"
T2 = ROOT / "work" / "show" / "t2"
VIEWS = "запрос 1 · виды"
DRAFT = "черновой сплав"
DRAFT_OBJ = "Черновой сплав точки"
FRUSTUM_M = 0.6
SAVE = globals().get("SAVE", True)


def drop(name):
    """Remove a collection of an earlier run with everything in it (children first)."""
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


sc = bpy.context.scene
for n in (VIEWS, DRAFT):
    drop(n)
for c in [c for c in bpy.data.collections if c.name.startswith(VIEWS + " · ")]:
    drop(c.name)

info = json.loads((D / "views.json").read_text(encoding="utf-8"))
theta = json.loads(sc["gs_view"])["euler"][2] if "gs_view" in sc else 0.0
groups = []
for verdict, rgb in info["verdict_rgb"].items():
    items = [(v["name"][:2], v["c2w"], 2 * np.degrees(np.arctan(v["intr"]["width"] / 2 / v["intr"]["fx"])),
              v["intr"]["width"], v["intr"]["height"]) for v in info["views"] if v["verdict"] == verdict]
    if not items:
        continue
    label = f"{VIEWS} · {info['verdict_ru'][verdict]} ({len(items)})"
    coll = sb.plain_frusta(label, items, FRUSTUM_M, theta, tuple(rgb))
    groups.append(coll.name)
    for v in (v for v in info["views"] if v["verdict"] == verdict):
        cam = bpy.data.objects[f"{label} {v['name'][:2]} камера"]
        cam["gs_view_name"], cam["gs_verdict"] = v["name"], verdict
        img = bpy.data.images.load(v["image"], check_existing=True)
        bg = cam.data.background_images.new()
        bg.image, bg.alpha, bg.display_depth = img, 1.0, "FRONT"
        cam.data.show_background_images = False
parent, moved = sb.regroup(VIEWS, groups)

build = json.loads((T2 / "build.json").read_text(encoding="utf-8"))
plan = next(p for p in build["plans"].values() if p.get("active"))
dc = bl.collection(DRAFT)
before = set(bpy.data.objects)
obj, n = sb.npz_points(str(D / "draft_window.npz"), dict(tree=plan["tree"], frustum_m=plan["frustum_m"]), dc)
obj.name = DRAFT_OBJ
obj.data.name = DRAFT_OBJ
for m in obj.data.materials:
    m.name = f"{DRAFT_OBJ} цвет"
his = bpy.data.objects.get("Сцена точки")
res = dict(views=sum(len(bpy.data.collections[g].objects) for g in groups), groups=groups, parent=parent.name,
           draft_obj=obj.name, draft_points=int(n), draft_verts=len(obj.data.vertices),
           his_matrix_identity=bool(his is not None and np.allclose(np.asarray(his.matrix_world), np.eye(4))),
           draft_matrix_identity=bool(np.allclose(np.asarray(obj.matrix_world), np.eye(4))),
           cameras=sum(1 for o in bpy.data.objects if o.type == "CAMERA" and "gs_verdict" in o))
if SAVE:
    bpy.ops.wm.save_mainfile()
    res["saved"] = bpy.data.filepath
print(json.dumps(res, ensure_ascii=False))
