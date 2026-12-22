# SH-T2h: plan_k requests 3-5 in the open «t2» window. Run by
#   python -X utf8 -m gigasplat blender exec scripts/proto/t2_plan_k_blend.py --work work/studio_show_t2
# or in background Blender on a copy (the test): runpy.run_path(this, init_globals=dict(SAVE=False, OUT_JSON=...)).
# Adds (replacing an earlier copy) the collection «план k · запросы 3–5»: one child per request with one child per
# operation. Request 3 is bold and bright, a colour per part (A red-orange, goes first; B blue; C violet); requests 4
# and 5 are thin and dim (provisional). Numbers «3A·01», probes with a cyan outline, holdout views with a white one, and
# «план k · контекст части A (11, розовые)»: pink frames on the window cameras that part A sends as context.
# Hides (keeps) by the eye icon the whole «план j · запросы 2–5» with its pink context frames, and draws the bought
# cameras of requests 1 and 2 thinner, with smaller numbers (their sizes before are kept in gs_size0; the verdict
# colours stay). Saves the file unless SAVE=False; BUILD=False only dumps. Writes the dump (t2_window_k.problems input).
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
import importlib  # noqa: E402

import growth_tree_blend as gb  # noqa: E402
import t2_window_j as pj  # noqa: E402
import t2_window_k as pk  # noqa: E402
import t2_window as tw  # noqa: E402

importlib.reload(pk)          # the window keeps its modules between bridge calls: take the files as they are now
importlib.reload(tw)
from gigasplat.blender import bl  # noqa: E402

SAVE = globals().get("SAVE", True)
BUILD = globals().get("BUILD", True)
OUT_JSON = Path(globals().get("OUT_JSON", str(pk.WINDOW_JSON)))
PLAN = Path(globals().get("PLAN", str(pk.PLAN_K)))
D = 0.952                     # plan_j's frustum depth in this window
CTX_D, CTX_THICK = 1.0, 0.012      # context: thin frustum, the bold pink frame (outline) carries it
THIN, SMALL = 0.4, 0.6        # bought: line radius and number size against their own
HIDE_TAG = "SH-T2h: план k"
sc = bpy.context.scene


def window_cam(kind, key):
    if kind != "bought":
        return bpy.data.objects.get(key)
    return next((o for o in bpy.data.objects if o.type == "CAMERA" and "gs_verdict" in o
                 and str(o.get("gs_view_name", "")).split("_", 1)[-1] == key), None)


def bought_objects():
    for n in pk.BOUGHT:
        c = bpy.data.collections.get(n)
        yield from (c.all_objects if c else [])


def thin_bought():
    for o in bought_objects():
        field, k = {"CURVE": ("bevel_depth", THIN), "FONT": ("size", SMALL)}.get(o.type, (None, None))
        if field:
            if "gs_size0" not in o:
                o["gs_size0"] = float(getattr(o.data, field))
            setattr(o.data, field, k * o["gs_size0"])


def build(sp):
    tw.drop(pk.PARENT)
    theta = json.loads(sc["gs_view"])["euler"][2] if "gs_view" in sc else 0.0
    parent = bl.collection(pk.PARENT)
    parent["gs_plan"] = sp["plan"]
    probe_m = gb.colour_mat("план k проба цвет", pj.PROBE_RGB)
    hold_m = gb.colour_mat("план k контроль цвет", pj.HOLD_RGB)
    for q in sp["requests"]:
        r = q["request"]
        qc = bl.collection(pk.coll_name(q), parent)
        qc["gs_plan_k_request"], qc["gs_quote"], qc["gs_provisional"] = r, q["credits"], q["provisional"]
        for p in q["parts"]:
            key = pk.colour_key(r, p["part"])
            coll = bl.collection(pk.part_name(q, p), qc)
            coll["gs_plan_k_part"], coll["gs_quote"] = f"{r}{p['part']}", p["credits"]
            mat = gb.colour_mat(f"план k {r}{p['part']} цвет", pk.RGB[key])
            for v in p["views"]:
                outline = ([(1.18, probe_m)] if v["probe"] else []) + ([(1.4, hold_m)] if v["holdout"] else [])
                cam = tw.frustum("план k", v["label"], Matrix(np.asarray(v["c2w"], float).tolist()), v["fov_h"],
                                 v["h"] / v["w"], D, pk.THICK[key], mat, coll, theta, outline)
                cam["gs_view_name"], cam["gs_plan_k"] = v["id"], f"{r}{p['part']}"
                cam["gs_probe"], cam["gs_holdout"] = bool(v["probe"]), bool(v["holdout"])
    context = next(p for q in sp["requests"] if q["request"] == pk.MAIN for p in q["parts"] if p["part"] == "A")["context"]
    ctx = bl.collection(pk.context_name(len(context)), parent)
    ctx["gs_context_of_part"] = "3A"
    cmat = gb.colour_mat("план k контекст A цвет", pj.CTX_RGB)
    for cid in context:
        kind, key = pj.context_target(cid)
        cam = window_cam(kind, key)
        if cam is None:
            continue
        num = f"{cam.get('gs_bought_request', 1)}·{str(cam.get('gs_view_name', '??'))[:2]}"
        name = "КA " + {"photo": "фото", "his": cid[4:]}.get(kind, num)
        tw.frustum("план k", name, cam.matrix_world.copy(), math.degrees(cam.data.angle_x), 9 / 16, CTX_D, CTX_THICK,
                   cmat, ctx, theta, [(1.25, cmat)], camera=False, text=0.3)
        o = bpy.data.objects[f"план k {name} рамка"]
        o["gs_context_id"], o["gs_on_camera"] = cid, cam.name
    for lc in tw.layer_colls():
        if lc.collection.name == pj.PARENT:
            lc.hide_viewport = True
            lc.collection["gs_hidden_by"] = HIDE_TAG
    thin_bought()


def dump(sp):
    lcs = {lc.collection.name: lc for lc in tw.layer_colls()}
    pose = {v["id"]: v["c2w"] for q in sp["requests"] for p in q["parts"] for v in p["views"]}
    parts, ctx, radii3 = {}, [], []
    par = bpy.data.collections.get(pk.PARENT)
    for qc in (par.children if par else []):
        for c in qc.children:
            key = str(c.get("gs_plan_k_part"))
            cams = [o for o in c.objects if o.type == "CAMERA"]
            frames = [o for o in c.objects if o.name.endswith(" рамка")]
            want = bl.srgb_to_linear(np.asarray(pk.RGB[pk.colour_key(int(key[0]), key[1])], float))
            ok = all(np.allclose(o.data.materials[0].diffuse_color[:3], want, atol=1e-3) for o in frames)
            diff = [float(np.linalg.norm(np.asarray(o.matrix_world) - np.asarray(pose.get(o["gs_view_name"], 0.0))))
                    for o in cams]
            parts[key] = dict(cameras=len(cams), frames=len(frames), ids=sorted(str(o["gs_view_name"]) for o in cams),
                              probes=sorted(str(o["gs_view_name"]) for o in cams if o["gs_probe"]),
                              holdout=sorted(str(o["gs_view_name"]) for o in cams if o["gs_holdout"]),
                              outlines=sum(" обводка " in o.name for o in c.objects), colour_ok=bool(ok),
                              shown=not (lcs[c.name].hide_viewport or lcs[qc.name].hide_viewport
                                         or lcs[par.name].hide_viewport), pose_diff_m=round(max(diff, default=0.0), 5),
                              sent=str(c.get("gs_sent", "")))
            radii3 += [o.data.bevel_depth for o in frames if key[0] == "3"]
        ctx += [str(o["gs_context_id"]) for o in qc.objects if "gs_context_id" in o]
    pjc = bpy.data.collections.get(pj.PARENT)
    old = dict(present=pjc is not None, hidden=bool(pjc and lcs[pjc.name].hide_viewport), cameras={}, context=0)
    for c in (pjc.children if pjc else []):
        if "gs_request" in c:
            old["cameras"][str(c["gs_request"])] = sum(o.type == "CAMERA" for o in c.objects)
        if "gs_context_of" in c:
            old["context"] = sum("gs_context_id" in o for o in c.objects)
    b = {"1": 0, "2": 0, "verdicts": {}}
    for o in bought_objects():
        if o.type == "CAMERA":
            b[str(o.get("gs_bought_request", 1))] += 1
            b["verdicts"][o["gs_verdict"]] = b["verdicts"].get(o["gs_verdict"], 0) + 1
    b["shown"] = all(n in lcs and not lcs[n].hide_viewport for n in pk.BOUGHT)
    b["max_radius_m"] = round(max((o.data.bevel_depth for o in bought_objects() if o.type == "CURVE"), default=0.0), 5)
    off = []
    for cid, c2w in sp["bought"].items():
        cam = window_cam("bought", cid)
        if cam is not None:
            off.append(float(np.linalg.norm(np.asarray(cam.matrix_world)[:3, 3] - np.asarray(c2w)[:3, 3])))
    b["matched"], b["pose_diff_m"] = len(off), round(max(off, default=-1.0), 4)
    return dict(parts=parts, context_a=ctx, plan_j=old, bought=b, min_radius_3_m=round(min(radii3, default=0.0), 5),
                file=bpy.data.filepath)


sp = pk.spec(PLAN)
if BUILD:
    build(sp)
res = dump(sp)
if BUILD and SAVE:
    bpy.ops.wm.save_mainfile()
    res["saved"] = bpy.data.filepath
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(dict(parts={k: v["cameras"] for k, v in res["parts"].items()}, context_a=len(res["context_a"]),
                      plan_j=res["plan_j"], bought=res["bought"], saved=res.get("saved"),
                      problems=pk.problems(res, sp)), ensure_ascii=False))
