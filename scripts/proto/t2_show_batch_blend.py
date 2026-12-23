# L2: the Blender half of t2_show_batch.py. The command sends this file through the bridge of the open t2 window with
# these globals in front; a test runs it with runpy in background Blender (no SHOTS, SAVE=False):
#   SPEC      spec.json of the command (operations, views, states, colours, the points file)
#   OUT_JSON  the dump: what the window holds now (read back from the objects, not from the spec)
#   SHOTS     {"top": png, "start": png}; without it no picture is taken
#   BLEND     refuse when the window has another file open;  SAVE (default True);  BUILD (default True; False = dump only)
# One collection «партия» replaces the one of the last call, also after a build that failed half-way. Everything else
# in the file stays, hidden by its eye icon, except his path. The live view ends in the top view.
import importlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_blend as gb  # noqa: E402
import show_sh1_blend as sb  # noqa: E402
import t2_window as tw  # noqa: E402

importlib.reload(tw)
from gigasplat.blender import bl  # noqa: E402

G = globals()
PARENT = "партия"
HIS = "Путь Андрея: 11 кадров"
DEPTH, OLD_DEPTH = 1.25, 0.45                # length of a planned / an earlier frustum, m
TOP_FILL = G.get("TOP_FILL", 0.93)
EYE_BACK, EYE_UP, EYE_LEFT, AHEAD, LENS = (G.get(k, v) for k, v in
                                           (("EYE_BACK", 11.0), ("EYE_UP", 12.0), ("EYE_LEFT", 0.0), ("AHEAD", 12.0), ("LENS", 40.0)))
SIZE = G.get("SIZE", (2000, 1000))
LABEL_PX = 24.0                              # letter height of a label, px of the 3D view
sc = bpy.context.scene
vl = bpy.context.view_layer
spec = json.loads(Path(SPEC).read_text(encoding="utf-8"))  # noqa: F821


def mine(x):
    return x.name.startswith(PARENT)


def purge():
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


def pyramid(name, hw, hh, d, mat, coll, M):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(0.0, 0.0, 0.0), (-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d)], [],
                   [(0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 1, 4), (1, 2, 3, 4)])
    me.materials.append(mat)
    o = bl.add_object(name, me, coll, M)
    o.show_in_front = True
    return o


def half(v, d):
    hw = d * math.tan(math.radians(v["fov_h"]) / 2)
    return hw, hw * v["h"] / v["w"]


def build_cameras(parent):
    edge = gb.colour_mat(f"{PARENT} кромка", (0.03, 0.03, 0.03))
    for op in spec["operations"]:
        views = [v for v in op["views"] if v["state"] == "planned" or v["shown_result"]]
        if not views:
            continue
        coll = bl.collection(f"{PARENT} · отправка {op['send']} ({len(views)})", parent)
        mats = {}
        for v in views:
            st = v["state"]
            if st not in mats:
                mats[st] = gb.colour_mat(f"{PARENT} {op['send']} {st}", op["rgb"] if st == "planned" else spec["state_rgb"][st])
            M, name = Matrix(v["c2w"]), f"{PARENT} {op['send']} {v['id']}"
            hw, hh = half(v, DEPTH)
            pyramid(f"{name} тело", hw, hh, DEPTH, mats[st], coll, M)
            gb.lines(f"{name} кромка", gb.frustum_segs(hw, hh, DEPTH), 0.018, edge, coll, M).show_in_front = True
            cd = bpy.data.cameras.new(name)
            cd.sensor_fit, cd.sensor_width = "HORIZONTAL", 36.0
            cd.lens = 18.0 / math.tan(math.radians(v["fov_h"]) / 2)
            cd.display_size = 0.2 * DEPTH
            cam = bl.add_object(f"{name} камера", cd, coll, M)
            cam["gs_batch_send"], cam["gs_batch_view"], cam["gs_batch_state"] = op["send"], v["id"], st
            if v["image"]:                                          # look through a bought camera: its picture, off
                bg = cd.background_images.new()
                bg.image, bg.alpha, bg.display_depth = bpy.data.images.load(v["image"], check_existing=True), 1.0, "FRONT"
                cd.show_background_images = False


def build_old(parent):
    coll = bl.collection(f"{PARENT} · принято раньше ({len(spec['old'])})", parent)
    mat = gb.colour_mat(f"{PARENT} раньше", spec["old_rgb"])
    for v in spec["old"]:
        hw, hh = half(v, OLD_DEPTH)
        o = gb.lines(f"{PARENT} раньше {v['name']}", gb.frustum_segs(hw, hh, OLD_DEPTH), 0.014, mat, coll, Matrix(v["c2w"]))
        o.show_in_front = True
        o["gs_batch_old"] = v["name"]


def build_points(parent):
    shown = next(p for p in json.loads((ROOT / "work" / "show" / "t2" / "build.json").read_text(encoding="utf-8"))["plans"].values()
                 if p.get("active"))
    obj, _ = sb.npz_points(spec["npz"], dict(tree=shown["tree"], frustum_m=shown["frustum_m"]),
                           bl.collection(f"{PARENT} · точки", parent))
    obj.name = obj.data.name = f"{PARENT} точки"
    for m in obj.data.materials:
        m.name = f"{PARENT} точки цвет"
        for nd in m.node_tree.nodes:
            if nd.type == "TEX_IMAGE":
                nd.image.name = f"{PARENT} точки атлас"
    with np.load(spec["npz"]) as z:
        obj.data.attributes.new("gs_view", "INT", "FACE").data.foreach_set("value", z["V"].astype(np.int32))
        obj["gs_views"] = json.dumps([str(n) for n in z["names"]])


def label_text(op):
    n = len(op["views"])
    if op["shown_result"]:
        return f"{op['send']}: принято {sum(v['state'] == 'accepted' for v in op['views'])} из {n}"
    return str(op["send"])


def build_labels(parent):
    """A plate per operation; ``place_labels`` puts it beside its cameras for the view that is drawn."""
    coll = bl.collection(f"{PARENT} · подписи", parent)
    white, black = (gb.colour_mat(f"{PARENT} подпись {k}", rgb) for k, rgb in (("белая", (1.0,) * 3), ("чёрная", (0.02,) * 3)))
    for op in spec["operations"]:
        if op["bought"] and not op["shown_result"]:
            continue
        rgb = (0.1, 0.1, 0.1) if op["shown_result"] else op["rgb"]
        name = f"{PARENT} подпись {op['send']}"
        dark_text = float(np.dot(rgb, (0.299, 0.587, 0.114))) > 0.55
        tx = gb.text(f"{name} текст", label_text(op), (0.0, 0.0, 0.0), 0.0, 1.0, black if dark_text else white, coll)
        tx["gs_batch_label"] = op["send"]
        vl.update()
        w, h = tx.dimensions.x / 2 + 0.35, 0.62
        me = bpy.data.meshes.new(f"{name} фон")
        me.from_pydata([(-w, -h, -0.02), (w, -h, -0.02), (w, h, -0.02), (-w, h, -0.02)], [], [(0, 1, 2, 3)])
        me.materials.append(gb.colour_mat(f"{name} цвет", rgb))
        plate = bl.add_object(me.name, me, coll)
        line = gb.lines(f"{name} выноска", [((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))], 0.03, me.materials[0], coll)
        tx.show_in_front = plate.show_in_front = line.show_in_front = True


def hide_the_rest():
    for lc in vl.layer_collection.children:
        lc.hide_viewport = lc.name not in (PARENT, HIS)


def build():
    purge()
    try:
        parent = bl.collection(PARENT)
        build_points(parent)
        build_old(parent)
        build_cameras(parent)
        build_labels(parent)
        hide_the_rest()
    except Exception:
        purge()
        raise
    vl.update()


# ------------------------------------------------------------------------------------------------ pictures
def his(k):
    return np.asarray(bpy.data.objects[f"{HIS} {k:03d} камера"].matrix_world)[:3, 3]


def axes():
    u = (his(10) - his(0)) * [1.0, 1.0, 0.0]
    u = u / np.linalg.norm(u)
    return u, np.array([-u[1], u[0], 0.0]), np.array([0.0, 0.0, 1.0])


class Full(tw.View):
    """The view without the tool bar and the sidebar: what an off-screen picture of it covers."""
    whole = True

    def free(self):
        return (0, self.region.width) if self.whole else super().free()

    def fit(self, P, frac):
        """The picture is SIZE, lower than the region: a wide field must fit into that part."""
        r = super().fit(P, frac)
        if self.whole:
            for _ in range(4):
                H = min(self.region.height, self.region.width * SIZE[1] / SIZE[0])
                over = float(np.ptp(self.proj(P)[:, 1])) / (H * frac)
                if over <= 1.0:
                    break
                self.rv3d.view_distance *= over * 1.01
                self.rv3d.update()
        return r


def cameras_at():
    """{operation: middle points of its frusta}."""
    at = {}
    for o in bpy.data.collections[PARENT].all_objects:
        if o.type == "CAMERA":
            M = np.asarray(o.matrix_world)
            at.setdefault(int(o["gs_batch_send"]), []).append(M[:3, 3] - 0.6 * DEPTH * M[:3, 2])
    return {k: np.asarray(v) for k, v in at.items()}


def place_labels(view, y_range):
    """Every label upright at a fixed size, near its operation, off the cameras, the frame numbers of his path and the
    other labels; its line goes to the nearest camera of the operation."""
    rv = view.rv3d
    rv.update()
    at = cameras_at()
    R, U = rv.view_rotation @ Vector((1.0, 0.0, 0.0)), rv.view_rotation @ Vector((0.0, 1.0, 0.0))
    dots = np.vstack([view.proj(p) for p in at.values()] + [view.proj([his(k) for k in range(11)])])
    x0, x1 = view.free()
    taken, coll = [], bpy.data.collections[f"{PARENT} · подписи"]
    for k in sorted(at):
        tx, plate, line = (coll.objects[f"{PARENT} подпись {k} {w}"] for w in ("текст", "фон", "выноска"))
        size = 1.35 * LABEL_PX
        w, h = float(plate.data.vertices[1].co.x) * size + 6.0, 0.62 * size + 6.0
        q = view.proj(at[k])
        c = np.median(q, axis=0)
        best = None
        for r in range(40, 420, 14):
            for a in np.linspace(0.0, 2 * np.pi, 36, endpoint=False):
                p = c + r * np.array([math.cos(a), math.sin(a)])
                if not (x0 + w < p[0] < x1 - w and y_range[0] + h < p[1] < y_range[1] - h):
                    continue
                on = int(((np.abs(dots[:, 0] - p[0]) < w + 22) & (np.abs(dots[:, 1] - p[1]) < h + 22)).sum())
                hit = sum(abs(p[0] - t[0]) < w + t[2] + 8 and abs(p[1] - t[1]) < h + t[3] + 8 for t in taken)
                cost = float(np.linalg.norm(q - p, axis=1).min()) + 0.25 * r + 90.0 * on + 5000.0 * hit
                if best is None or cost < best[0]:
                    best = (cost, p)
        p = best[1]
        taken.append((p[0], p[1], w, h))
        j = int(np.linalg.norm(q - p, axis=1).argmin())
        base = Vector(at[k][j].tolist())
        ppm = float(np.linalg.norm(np.diff(view.proj([base, base + R]), axis=0)))
        pos = base + R * float((p - q[j])[0] / ppm) + U * float((p - q[j])[1] / ppm)
        for o in (tx, plate):
            o.rotation_mode = "QUATERNION"
            o.rotation_quaternion, o.location, o.scale = rv.view_rotation, pos, (size / ppm,) * 3
        tx.location = pos + (rv.view_rotation @ Vector((0.0, 0.0, 1.0))) * 0.05
        pts = line.data.splines[0].points
        d = q[j] - p                                                 # from the rim of the plate, not over its letters
        rim = min(1.0, (w - 6.0) / max(abs(d[0]), 1e-6), (h - 6.0) / max(abs(d[1]), 1e-6))
        pts[0].co, pts[1].co = (*(pos + (base - pos) * rim), 1.0), (*base, 1.0)
        line.data.bevel_depth = 1.6 / ppm
    vl.update()


def look_top(view):
    u, _, _ = axes()
    P = np.vstack([*cameras_at().values(), [his(k) for k in range(11)], [his(10) + 1.6 * u]])     # his last frame too
    view.space.lens = 50.0
    rv = view.rv3d
    rv.view_perspective = "PERSP"
    rv.view_rotation = Euler((0.0, 0.0, math.atan2(u[1], u[0])), "XYZ").to_quaternion()
    rv.view_location = Vector(((P.min(0) + P.max(0)) / 2).tolist())
    rv.view_distance = 60.0
    view.fit(P, TOP_FILL)


def look_start(view):
    u, left, up = axes()
    p = his(0)
    view.space.lens = LENS
    view.look(p - EYE_BACK * u + EYE_UP * up + EYE_LEFT * left, p + AHEAD * u + 2.0 * up)


def picture(png):
    """The 3D view as it is set, off-screen at SIZE, without gizmos, text overlays and tool bars."""
    r = sc.render
    saved = (r.resolution_x, r.resolution_y, r.resolution_percentage, r.filepath, r.image_settings.file_format, r.film_transparent)
    r.resolution_x, r.resolution_y, r.resolution_percentage, r.filepath = *SIZE, 100, png
    r.image_settings.file_format, r.film_transparent = "PNG", False
    try:
        with bpy.context.temp_override(area=area, region=region):  # noqa: F821
            bpy.ops.render.opengl(write_still=True, view_context=True)
    finally:
        (r.resolution_x, r.resolution_y, r.resolution_percentage, r.filepath, r.image_settings.file_format,
         r.film_transparent) = saved


def pictures():
    view = Full(area, region, rv3d)                                         # noqa: F821
    space = view.space
    sh = space.shading
    H = region.height                                                       # noqa: F821
    cut = max(0.0, H - region.width * SIZE[1] / SIZE[0]) / 2                 # noqa: F821
    sh.background_type, sh.background_color = "VIEWPORT", (0.6, 0.6, 0.6)    # stays: dark points on the dark theme cannot be read
    for kind, look in (("start", look_start), ("top", look_top)):
        look(view)
        place_labels(view, (cut + 8, H - cut - 8))
        picture(SHOTS[kind])                                                # noqa: F821
    view.whole = False                                                      # the live window: beside its sidebar
    look_top(view)
    place_labels(view, (30, H - 60))


# ------------------------------------------------------------------------------------------------ what is there
def dump():
    vl.update()
    root = bpy.data.collections.get(PARENT)
    obs = list(root.all_objects) if root else []
    rgb = lambda m: bl_rgb(m.diffuse_color)                                 # noqa: E731
    cams, per, n = [], {}, 0
    for o in obs:
        if o.type == "CAMERA":
            body = bpy.data.objects[o.name.replace(" камера", " тело")]
            cams.append(dict(send=int(o["gs_batch_send"]), id=str(o["gs_batch_view"]), rgb=rgb(body.data.materials[0]),
                             c2w=np.asarray(body.matrix_world, float).round(6).tolist(),
                             fov_h=round(math.degrees(o.data.angle_x), 4)))
    ob = bpy.data.objects.get(f"{PARENT} точки")
    if ob is not None:
        n = len(ob.data.polygons)
        V = np.empty(n, np.int32)
        ob.data.attributes["gs_view"].data.foreach_get("value", V)
        names = json.loads(ob["gs_views"])
        per = {names[k]: int(c) for k, c in zip(*np.unique(V, return_counts=True))}
    return dict(cameras=cams, old=[str(o["gs_batch_old"]) for o in obs if "gs_batch_old" in o], points=n,
                points_per_view=per, labels=sorted(int(o["gs_batch_label"]) for o in obs if "gs_batch_label" in o),
                parent=PARENT, his=HIS, file=bpy.data.filepath,
                shown=[lc.name for lc in vl.layer_collection.children if not lc.hide_viewport and not lc.exclude])


def bl_rgb(lin):
    """Linear viewport colour -> sRGB, as the spec gives it."""
    x = np.asarray(lin[:3], float)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 1e-9), 1 / 2.4) - 0.055).round(4).tolist()


def free_pictures():
    """The pictures of every camera in the file come back from disk when looked at; loaded they hold about 0.2 GB."""
    for im in bpy.data.images:
        if im.source == "FILE" and im.filepath and not im.packed_file and not im.is_dirty:
            im.buffers_free()


if G.get("BLEND") and Path(bpy.data.filepath).resolve() != Path(G["BLEND"]).resolve():
    raise RuntimeError(f"the window has {bpy.data.filepath!r} open, not {G['BLEND']}")
if G.get("BUILD", True):
    build()
    if G.get("SHOTS"):
        pictures()
    if G.get("SAVE", True):
        bpy.ops.wm.save_mainfile()
    free_pictures()
Path(OUT_JSON).write_text(json.dumps(dump(), ensure_ascii=False), encoding="utf-8")  # noqa: F821
