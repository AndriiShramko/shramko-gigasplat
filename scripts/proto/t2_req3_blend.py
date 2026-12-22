# SH-T2i: request 3 part 1 by verdict in the open «t2» window. Run (after ``t2_req3.py prep``) by
#   python -X utf8 -m gigasplat blender exec scripts/proto/t2_req3_blend.py --work work/studio_show_t2
# or in background Blender on a copy (the test): runpy.run_path(this, init_globals=dict(SAVE=False, OUT_JSON=...)).
# Adds (replacing every trace of an earlier copy, also of a build that failed half-way) one collection
# «запрос 3 · часть 1» with four children: «· виды» (21 cameras by verdict, numbers «3·01»-«3·21» spread apart in the top
# view, white outline = holdout, each camera with its picture as background, off, as request 2), «· точки» (the accepted
# views' depth points, face attribute gs_view as in t2_req2_blend.py), «· споры» (a thin bowed line with a ball from every
# failed camera to the frame it disagrees with) and «· легенда» (Russian, beside the path).
# plan k: part A (sent) hidden by its eye icon, parts B and C named «не отправлено» and drawn thinner. A re-run of
# t2_plan_k_blend.py brings part A back: run this one after it. Saves the file unless SAVE=False; BUILD=False only dumps.
import importlib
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
import show_sh1_blend as sb  # noqa: E402
import t2_window_j as pj  # noqa: E402
import t2_window_k as pk  # noqa: E402
import t2_req2 as r2  # noqa: E402
import t2_req3 as r3  # noqa: E402
import t2_window as tw  # noqa: E402

for _m in (r2, pk, r3, tw):       # the window keeps its modules between bridge calls: take the files as they are now
    importlib.reload(_m)
from gigasplat.blender import bl  # noqa: E402
from gigasplat.studio import label_layout as ll  # noqa: E402

SAVE = globals().get("SAVE", True)
BUILD = globals().get("BUILD", True)
OUT_JSON = Path(globals().get("OUT_JSON", str(r3.WINDOW_JSON)))
POINTS_NPZ = str(globals().get("POINTS_NPZ", r3.NPZ))
FAIL_AFTER = globals().get("FAIL_AFTER")          # the test: raise after this step
D, THICK, TEXT = 0.95, 0.028, 0.46                # frustum depth, line radius per depth, number size (m)
LINE_R, BALL_R = 0.026, 0.1
BOW = (0.2, 0.29)                                 # sideways bow of a long line, share of its length
HIDE_TAG = "SH-T2i: часть 1 отправлена"
sc = bpy.context.scene
vl = bpy.context.view_layer


def mine(x):
    return x.name.startswith(r3.PARENT)


def purge():
    """Every collection, object and datablock of an earlier copy, whole or half built."""
    while True:
        c = next((c for c in bpy.data.collections if mine(c)), None)
        if c is None:
            break
        tw.drop(c.name)
    for o in [o for o in bpy.data.objects if mine(o)]:
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.cameras, bpy.data.materials, bpy.data.images):
        for d in [d for d in coll if mine(d) and d.users == 0]:
            coll.remove(d)


def path_axes():
    """Origin (his 000), unit vectors along the path, to its left and up."""
    a, b = (np.asarray(bpy.data.objects[pj.HIS_CAM.format(k)].matrix_world)[:3, 3] for k in ("000", "010"))
    u = (b - a) * [1.0, 1.0, 0.0]
    u = u / np.linalg.norm(u)
    return a, u, np.array([-u[1], u[0], 0.0]), np.array([0.0, 0.0, 1.0])


def build_views(info, parent, theta):
    coll = bl.collection(r3.VIEWS, parent)
    hold = gb.colour_mat(f"{r3.PARENT} контроль цвет", pj.HOLD_RGB)
    num = []
    for verdict, rgb in info["verdict_rgb"].items():
        vs = [v for v in info["views"] if v["verdict"] == verdict]
        sub = bl.collection(f"{r3.VIEWS} · {info['verdict_ru'][verdict]} ({len(vs)})", coll)
        mat = gb.colour_mat(f"{r3.PARENT} {verdict} цвет", rgb)
        for v in vs:
            i = v["intr"]
            cam = tw.frustum(r3.PARENT, v["label"], Matrix(v["c2w"]), 2 * math.degrees(math.atan(i["width"] / 2 / i["fx"])),
                             i["height"] / i["width"], D, THICK, mat, sub, theta, [(1.3, hold)] if v["holdout"] else [],
                             text=TEXT / D)
            cam["gs_view_name"], cam["gs_verdict"], cam["gs_bought_request"] = v["name"], verdict, 3
            cam["gs_holdout"] = v["holdout"]
            bg = cam.data.background_images.new()
            bg.image, bg.alpha, bg.display_depth = bpy.data.images.load(v["image"], check_existing=True), 1.0, "FRONT"
            cam.data.show_background_images = False
            num.append((bpy.data.objects[f"{r3.PARENT} {v['label']} номер"], mat, sub))
    # numbers apart in the ground plane (his numbers fixed), with a thin leader where one moved
    at = np.asarray([o.location for o, _, _ in num])
    X = ll.spread(at[:, :2], 0.45)
    for (o, mat, sub), a, x in zip(num, at, X):
        o.location = (x[0], x[1], a[2])
        o.show_in_front = True
        if np.linalg.norm(x - a[:2]) > 0.25:
            gb.lines(o.name.replace("номер", "выноска"), [(a.tolist(), (x[0], x[1], a[2]))], 0.008, mat, sub)


def build_points(parent):
    plan = next(p for p in json.loads((r3.OUT / "build.json").read_text(encoding="utf-8"))["plans"].values()
                if p.get("active"))
    obj, _ = sb.npz_points(POINTS_NPZ, dict(tree=plan["tree"], frustum_m=plan["frustum_m"]), bl.collection(r3.POINTS, parent))
    obj.name = obj.data.name = f"{r3.PARENT} точки"
    for m in obj.data.materials:
        m.name = f"{r3.PARENT} точки цвет"
        for nd in m.node_tree.nodes:
            if nd.type == "TEX_IMAGE":
                nd.image.name = f"{r3.PARENT} точки атлас"
    with np.load(POINTS_NPZ) as z:
        obj.data.attributes.new("gs_view", "INT", "FACE").data.foreach_set("value", z["V"].astype(np.int32))
        obj["gs_views"] = json.dumps([str(n) for n in z["names"]])


def partner_camera(x):
    """The window's own camera of the frame ``x`` disagrees with (the line ends where the viewer sees that camera)."""
    if x["partner"].startswith("web_t2/"):
        return bpy.data.objects[pj.HIS_CAM.format(x["partner"][-3:])]
    return next(o for o in bpy.data.objects if o.type == "CAMERA" and o.get("gs_view_name") == x["partner"][5:]
                and "gs_verdict" in o)


def build_lines(info, parent, theta):
    coll = bl.collection(r3.LINES, parent)
    white = gb.colour_mat(f"{r3.PARENT} спор текст", (1.0, 1.0, 1.0))
    mats = {k: gb.colour_mat(f"{r3.PARENT} спор {k} цвет", rgb) for k, rgb in r3.KIND_RGB.items()}
    _, _, left, up = path_axes()
    k_of = {}
    vl.update()
    for x in info["lines"]:
        a = np.asarray(x["start"])
        b = np.asarray(partner_camera(x).matrix_world)[:3, 3]
        L = float(np.linalg.norm(b - a))
        bow = np.zeros(3)
        if L > 4.0:                                  # along the path all lines would lie on one another and on his path
            k_of[x["kind"]] = k_of.get(x["kind"], -1) + 1
            bow = BOW[k_of[x["kind"]] % 2] * L * ((1.0 if x["kind"] == "orange" else -1.0) * left + 0.35 * up)
        t = np.linspace(0.0, 1.0, 33 if L > 4.0 else 2)[:, None]
        p = a + (b - a) * t + 4 * t * (1 - t) * bow
        name = f"{r3.PARENT} спор {x['label']} → {x['partner_label']}"
        ln = gb.lines(name, list(zip(p[:-1].tolist(), p[1:].tolist())), LINE_R, mats[x["kind"]], coll)
        ln["gs_view_name"], ln["gs_partner"], ln["gs_criterion"] = x["view"], x["partner"], x["criterion"]
        ball = gb.sphere(f"{name} конец", b.tolist(), BALL_R, mats[x["kind"]], coll)
        ln.show_in_front = True
        if ball is not None:
            ball.show_in_front = True
        if L > 4.0:
            m = p[len(p) // 2]                       # white text on a plate of the line's colour: read on any background
            tx = gb.text(f"{name} подпись", f"{x['label']} → {x['partner_label']}", m, theta, 0.55, white, coll)
            me = bpy.data.meshes.new(f"{name} подпись фон")
            me.from_pydata([(-1.75, -0.32, -0.03), (1.75, -0.32, -0.03), (1.75, 0.32, -0.03), (-1.75, 0.32, -0.03)], [],
                           [(0, 1, 2, 3)])
            me.materials.append(mats[x["kind"]])
            plate = bl.add_object(me.name, me, coll)
            plate.location, plate.rotation_euler = tx.location, tx.rotation_euler
            tx.show_in_front = plate.show_in_front = True


def build_legend(info, parent, theta):
    """A title and eight rows in two columns on a dark plate, right of the path (below it in the top view)."""
    coll = bl.collection(r3.LEGEND, parent)
    o, u, left, up = path_axes()
    white = gb.colour_mat(f"{r3.PARENT} легенда текст", (0.95, 0.95, 0.95))
    dark = gb.colour_mat(f"{r3.PARENT} легенда фон", (0.07, 0.07, 0.07))
    size, step, z = 0.62, 1.0, 5.0
    rows = [(f"Запрос 3, часть 1: {len(info['views'])} вид по вердикту", None)] + r3.legend_rows(info["views"], info["lines"])
    at = lambda s, w, dz=0.0: o + s * u + w * left + (z + dz) * up            # noqa: E731
    x0, w0 = 0.6, -5.4
    c = [at(s, w, -0.05) for s, w in ((x0 - 0.5, w0 + 0.9), (x0 + 31.4, w0 + 0.9), (x0 + 31.4, w0 - 4.8), (x0 - 0.5, w0 - 4.8))]
    me = bpy.data.meshes.new(f"{r3.PARENT} легенда фон")
    me.from_pydata([p.tolist() for p in c], [], [(3, 2, 1, 0)])
    me.materials.append(dark)
    bl.add_object(f"{r3.PARENT} легенда фон", me, coll).show_in_front = True
    for k, (body, rgb) in enumerate(rows):
        col, line = (0, 0) if k == 0 else ((k - 1) // 4, 1 + (k - 1) % 4)
        p = at(x0 + 14.3 * col, w0 - step * line)
        if rgb is not None:
            sq = gb.text(f"{r3.PARENT} легенда знак {k}", "■", p + 0.25 * u, theta, 1.3 * size,
                         gb.colour_mat(f"{r3.PARENT} легенда знак {k}", rgb), coll)
            sq.show_in_front = True
        t = gb.text(f"{r3.PARENT} легенда строка {k}", body, p + (0.0 if rgb is None else 0.85) * u, theta,
                    size * (1.15 if rgb is None else 1.0), white, coll)
        t.data.align_x = "LEFT"
        t.show_in_front = True


def plan_k_parts():
    """{«3A»: layer collection} of request 3 in plan k."""
    return {str(lc.collection["gs_plan_k_part"]): lc for lc in tw.layer_colls()
            if str(lc.collection.get("gs_plan_k_part", "")).startswith("3")}


def mark_plan_k():
    for key, lc in plan_k_parts().items():
        c = lc.collection
        if key == "3A":
            lc.hide_viewport = True
            c["gs_hidden_by"], c["gs_sent"] = HIDE_TAG, "2026-12-22"
            continue
        if not c.name.endswith(r3.NOT_SENT):
            c.name += r3.NOT_SENT
        for o in c.objects:                                       # planned: thinner, smaller than the bought part 1
            field, k = {"CURVE": ("bevel_depth", 0.45), "FONT": ("size", 0.7)}.get(o.type, (None, None))
            if field:
                o["gs_size0"] = o.get("gs_size0", float(getattr(o.data, field)))
                setattr(o.data, field, k * o["gs_size0"])


def build():
    info = json.loads(r3.VIEWS_JSON.read_text(encoding="utf-8"))
    theta = json.loads(sc["gs_view"])["euler"][2] if "gs_view" in sc else 0.0
    purge()
    try:
        parent = bl.collection(r3.PARENT)
        for name, step in (("views", lambda: build_views(info, parent, theta)), ("points", lambda: build_points(parent)),
                           ("lines", lambda: build_lines(info, parent, theta)),
                           ("legend", lambda: build_legend(info, parent, theta))):
            step()
            if FAIL_AFTER == name:
                raise RuntimeError(f"asked to fail after {name}")
        mark_plan_k()
    except Exception:
        purge()                                                   # never leave half a request in the window
        raise


def camera(o):
    return dict(c2w=np.asarray(o.matrix_world, float).round(7).tolist(), fov_h=round(math.degrees(o.data.angle_x), 4))


def nearest(rgb, table):
    """The key whose colour the viewer sees on an object (not its tag)."""
    return min(table, key=lambda k: float(np.abs(np.asarray(rgb[:3]) - bl.srgb_to_linear(np.asarray(table[k], float))).sum()))


def dump():
    vl.update()
    lcs = {lc.collection.name: lc for lc in tw.layer_colls()}
    coll = lambda n: bpy.data.collections.get(n)                              # noqa: E731
    views, cams, hold, right, on = {}, {}, [], 0, 0
    for o in (coll(r3.VIEWS).all_objects if coll(r3.VIEWS) else []):
        if o.type != "CAMERA":
            continue
        n = str(o["gs_view_name"])
        frame = bpy.data.objects[o.name.replace(" камера", " рамка")]
        views.setdefault(nearest(frame.data.materials[0].diffuse_color, r3.td.VERDICT_RGB), []).append(n)
        cams[n] = camera(o)
        if o.name.replace(" камера", " обводка 0") in bpy.data.objects:
            hold.append(n)
        bgs = [b.image.filepath for b in o.data.background_images if b.image]
        right += len(bgs) == 1 and Path(bgs[0]).stem == n
        on += bool(o.data.show_background_images)
    per, n_pts, sample = {}, 0, []
    ob = bpy.data.objects.get(f"{r3.PARENT} точки")
    if ob is not None:
        me = ob.data
        n_pts = len(me.polygons)
        V = np.empty(n_pts, np.int32)
        me.attributes["gs_view"].data.foreach_get("value", V)
        names = json.loads(ob["gs_views"])
        per = {names[k]: int(c) for k, c in zip(*np.unique(V, return_counts=True))}
        co = np.empty(9 * n_pts, np.float32)
        me.vertices.foreach_get("co", co)
        pick = np.random.default_rng(1).choice(n_pts, min(n_pts, 4000), replace=False)
        Q = co.reshape(-1, 3, 3)[pick].mean(1) @ np.asarray(ob.matrix_world)[:3, :3].T + np.asarray(ob.matrix_world)[:3, 3]
        sample = [[names[V[i]], *p] for i, p in zip(pick, Q.round(5).tolist())]
    lines = []
    for o in (coll(r3.LINES).objects if coll(r3.LINES) else []):
        if o.type == "CURVE" and "gs_partner" in o:
            s = o.data.splines
            lines.append(dict(view=str(o["gs_view_name"]), partner=str(o["gs_partner"]),
                              kind=nearest(o.data.materials[0].diffuse_color, r3.KIND_RGB),
                              start=list(s[0].points[0].co)[:3], end=list(s[len(s) - 1].points[1].co)[:3]))
    keep = {c.name for c in ([coll(r3.PARENT)] + list(coll(r3.PARENT).children_recursive) if coll(r3.PARENT) else [])}
    inside = {o.name for o in (coll(r3.PARENT).all_objects if coll(r3.PARENT) else [])}
    left = [c.name for c in bpy.data.collections if mine(c) and c.name not in keep]
    left += [o.name for o in bpy.data.objects if mine(o) and o.name not in inside]
    left += [d.name for k in (bpy.data.materials, bpy.data.images, bpy.data.meshes, bpy.data.curves, bpy.data.cameras,
                              bpy.data.collections, bpy.data.objects) for d in k if mine(d) and (d.users == 0 or d.name[-4:-3] == "."
                                                                              and d.name[-3:].isdigit())]
    clouds = {o.name: len(o.data.polygons) for o in bpy.data.objects if o.type == "MESH" and len(o.data.polygons) > 10_000}
    par_on = r3.PARENT in lcs and not lcs[r3.PARENT].hide_viewport
    his = {k: camera(bpy.data.objects[pj.HIS_CAM.format(k)]) for k in ("004", "005", "006", "007")}
    return dict(views=views, cameras=cams, holdout=sorted(hold), backgrounds=dict(right=right, shown=on), points=n_pts,
                points_per_view=per, sample=sample, lines=lines, clouds=clouds, window_points=sum(clouds.values()),
                legend_rows=sum(o.type == "FONT" and " строка " in o.name for o in (coll(r3.LEGEND).objects if coll(r3.LEGEND) else [])),
                shown={n: par_on and not lcs[n].hide_viewport for n in (r3.VIEWS, r3.POINTS, r3.LINES, r3.LEGEND) if n in lcs},
                plan_k={k: [not lc.hide_viewport, lc.name.endswith(r3.NOT_SENT)] for k, lc in plan_k_parts().items()},
                leftovers=left, his=his, file=bpy.data.filepath)


if BUILD:
    build()
res = dump()
if BUILD and SAVE:
    bpy.ops.wm.save_mainfile()
    res["saved"] = bpy.data.filepath
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
OUT_JSON.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
print(json.dumps(dict(views={k: len(v) for k, v in res["views"].items()}, points=res["points"],
                      from_views=len(res["points_per_view"]), window_points=res["window_points"], clouds=res["clouds"],
                      lines=[f"{x['view'][:2]} {x['kind']} {x['partner']}" for x in res["lines"]], plan_k=res["plan_k"],
                      saved=res.get("saved"), problems=r3.problems(res, json.loads(r3.VIEWS_JSON.read_text(encoding="utf-8")))),
                 ensure_ascii=False))
