# SH-T2f: plan_j (P_full) requests 2-5 in the open «t2» window. Run by
#   python -X utf8 -m gigasplat blender exec scripts/proto/t2_plan_j_blend.py --work work/studio_show_t2
# or in background Blender on a copy (the test): runpy.run_path(this, init_globals=dict(SAVE=False, OUT_JSON=...)).
# Adds (replacing an earlier copy) the collection «план j · запросы 2–5»: one child per request (request 2 bright
# red-orange and bold, requests 3-5 dimmer, each its own colour; numbers «r·kk»), probes with a cyan outline, holdout
# views with a white outline, and «план j · контекст запроса 2 (11, розовые)»: pink frames on the window cameras that
# request 2 sends as context (the photo, his frames, the bought views of request 1). Hides plan_i's view collections
# «#NNN id» of requests 2-4 by the eye icon (kept, never deleted). Saves the file unless SAVE=False; BUILD=False only
# dumps. Writes the dump (t2_window_j.problems input) to OUT_JSON and prints it.
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
if "__file__" in globals():
    CODE = Path(__file__).resolve().parents[2]            # the tree this script stands in; ROOT is the data
else:                                                     # `gigasplat blender exec`: the Studio's own tree
    import gigasplat
    CODE = Path(gigasplat.__file__).resolve().parents[1]
for _p in (str(CODE), str(CODE / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_blend as gb  # noqa: E402
import t2_window_j as pj  # noqa: E402
from gigasplat.blender import bl  # noqa: E402

SAVE = globals().get("SAVE", True)
BUILD = globals().get("BUILD", True)
OUT_JSON = Path(globals().get("OUT_JSON", str(pj.WINDOW_JSON)))
D = float(globals().get("FRUSTUM_M", 0.952))   # plan_i's frustum depth in this window (build.json), same plan scale
CTX_D = 1.0
HIDE_TAG = "SH-T2f: план j"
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


def rect(hw, hh, d):
    c = [(-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d)]
    return [(c[i], c[(i + 1) % 4]) for i in range(4)]


def frustum(label, name, M, fov_h, aspect, d, thick, mat, coll, yaw, outline=(), camera=True):
    """Camera (optional) + frustum + number; ``outline``: [(scale, material)] rectangles around the frustum base."""
    hw = d * math.tan(math.radians(fov_h) / 2)
    hh = hw * aspect
    cam = None
    if camera:
        cd = bpy.data.cameras.new(f"{label} {name}")
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov_h) / 2)
        cd.display_size = 0.25 * d
        cam = bl.add_object(f"{label} {name} камера", cd, coll, M)
    gb.lines(f"{label} {name} рамка", gb.frustum_segs(hw, hh, d), thick * d, mat, coll, M)
    for k, (s, m) in enumerate(outline):
        gb.lines(f"{label} {name} обводка {k}", rect(s * hw, s * hh, d), 0.035 * d, m, coll, M)
    A = np.asarray(M)
    base = A[:3, :3] @ [0.0, 0.0, -d] + A[:3, 3]
    gb.text(f"{label} {name} номер", name, base + np.array([0.0, 0.0, hh + 0.3 * d]), yaw, 0.4 * d, mat, coll)
    return cam


def plan_i_views():
    """plan_i's view collections «#NNN id» (under its «Дерево генерации») with the request of each id."""
    top = next((c for c in sc.collection.children if c.name.startswith("План прогулки (plan_i)")), None)
    if top is None:
        return []
    gen = next((c for c in top.children if c.name.startswith("Дерево генерации")), None)
    req = {v["id"]: v.get("request") for v in json.loads(Path(sc["gs_tree"]).read_text(encoding="utf-8"))["views"]
           if not v.get("skipped")}
    return [(c, req.get(c.name.split(" ", 1)[1])) for c in (gen.children if gen else []) if c.name.startswith("#")]


def window_cam(kind, key):
    if kind != "bought":
        return bpy.data.objects.get(key)
    return next((o for o in bpy.data.objects if o.type == "CAMERA" and "gs_verdict" in o
                 and str(o.get("gs_view_name", "")).split("_", 1)[-1] == key), None)


def build(sp):
    drop(pj.PARENT)
    theta = json.loads(sc["gs_view"])["euler"][2] if "gs_view" in sc else 0.0
    parent = bl.collection(pj.PARENT)
    parent["gs_plan"] = sp["plan"]
    probe_m = gb.colour_mat("план j проба цвет", pj.PROBE_RGB)
    hold_m = gb.colour_mat("план j контроль цвет", pj.HOLD_RGB)
    for q in sp["requests"]:
        r = q["request"]
        coll = bl.collection(pj.coll_name(r, len(q["views"])), parent)
        coll["gs_request"], coll["gs_quote"] = r, q["quote"]
        mat = gb.colour_mat(f"план j запрос {r} цвет", pj.RGB[r])
        label = f"план j · запрос {r}"
        for v in q["views"]:
            outline = ([(1.18, probe_m)] if v["probe"] else []) + ([(1.4, hold_m)] if v["holdout"] else [])
            cam = frustum(label, v["label"], Matrix(np.asarray(v["c2w"], float).tolist()), v["fov_h"], v["h"] / v["w"],
                          D, pj.THICK[r], mat, coll, theta, outline)
            cam["gs_view_name"], cam["gs_request"] = v["id"], r
            cam["gs_probe"], cam["gs_holdout"] = bool(v["probe"]), bool(v["holdout"])
    q2 = next(q for q in sp["requests"] if q["request"] == 2)
    ctx = bl.collection(pj.context_name(len(q2["context"])), parent)
    ctx["gs_context_of"] = 2
    cmat = gb.colour_mat("план j контекст 2 цвет", pj.CTX_RGB)
    for cid in q2["context"]:
        kind, key = pj.context_target(cid)
        cam = window_cam(kind, key)
        if cam is None:
            continue
        tag = {"photo": "фото", "his": cid[4:]}.get(kind, "1·" + str(cam.get("gs_view_name", "??"))[:2])
        frustum("контекст 2", f"К2 {tag}", cam.matrix_world.copy(), math.degrees(cam.data.angle_x), 9 / 16, CTX_D,
                0.06, cmat, ctx, theta, [(1.25, cmat)], camera=False)
        o = bpy.data.objects[f"контекст 2 К2 {tag} рамка"]
        o["gs_context_of"], o["gs_context_id"], o["gs_on_camera"] = 2, cid, cam.name
    hidden = 0
    for c, r in plan_i_views():
        c["gs_plan_i_request"] = int(r or 0)
        if r in (2, 3, 4):
            lc = next(lc for lc in layer_colls() if lc.collection == c)
            lc.hide_viewport = True
            c["gs_hidden_by"] = HIDE_TAG
            hidden += 1
    return hidden


def dump(sp):
    par = bpy.data.collections.get(pj.PARENT)
    lcs = {lc.collection.name: lc for lc in layer_colls()}
    req = {}
    ctx = dict(found=0, missing=[], on=[])
    if par is not None:
        for c in par.children:
            if "gs_request" in c:
                cams = [o for o in c.objects if o.type == "CAMERA"]
                req[str(c["gs_request"])] = dict(
                    collection=c.name, cameras=len(cams), probes=sum(bool(o.get("gs_probe")) for o in cams),
                    holdout=sum(bool(o.get("gs_holdout")) for o in cams),
                    ids=sorted(str(o.get("gs_view_name")) for o in cams), shown=not lcs[c.name].hide_viewport)
            if "gs_context_of" in c:
                marks = [o for o in c.objects if "gs_context_id" in o]
                ctx["found"] = len(marks)
                ctx["on"] = [f"{o['gs_context_id']} -> {o['gs_on_camera']}" for o in marks]
        q2 = next(q for q in sp["requests"] if q["request"] == 2)
        ctx["missing"] = sorted(set(q2["context"]) - {c.split(" -> ")[0] for c in ctx["on"]})
    pi = {}
    for c, r in plan_i_views():
        e = pi.setdefault(str(int(r or 0)), dict(present=0, hidden=0))
        e["present"] += 1
        e["hidden"] += int(lcs[c.name].hide_viewport)
    diffs = []
    for vid, c2w in sp["bought"].items():
        cam = window_cam("bought", vid)
        if cam is not None:
            diffs.append(float(np.linalg.norm(np.asarray(cam.matrix_world)[:3, 3] - np.asarray(c2w)[:3, 3])))
    return dict(requests=req, context2=ctx, plan_i=pi, parent_shown=bool(par and not lcs[par.name].hide_viewport),
                bought_matched=len(diffs), bought_pose_diff_m=round(max(diffs), 4) if diffs else None,
                file=bpy.data.filepath)


sp = pj.spec()
res = {}
if BUILD:
    res["plan_i_hidden_now"] = build(sp)
res.update(dump(sp))
if BUILD and SAVE:
    bpy.ops.wm.save_mainfile()
    res["saved"] = bpy.data.filepath
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
short = {k: v for k, v in res.items() if k not in ("requests", "context2")}
short["requests"] = {r: (v["cameras"], v["probes"], v["holdout"]) for r, v in res["requests"].items()}
short["context2"] = (res["context2"]["found"], res["context2"]["missing"])
print(json.dumps(short, ensure_ascii=False))
