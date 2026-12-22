"""Lane Show SH1, Blender side: one .blend with a scene's splats and several plans, each its own collection.

mode «build»: splats (Blender's 3DGS PLY point cloud, as the builder's «points» style), then every plan through
``growth_tree_blend.build_tree`` (generation colours, «gen·k» numbers, frusta, «Размер камер»). The first plan is the
panel's active tree (standard names, slider ``gs_step`` at N, the 12 keys); the others are built first, renamed with a
prefix, freed from the slider (all views shown) and hidden in the view layer (eye icon). Plain cameras (``cams``) and
the source photo (``photo``) are frusta with numbers in collections of their own.
mode «check»: open the saved file, count points / cameras per collection / generations, render a top (orthographic,
clipped 3 m over the highest station) and an oblique Workbench picture of the active plan."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix

HERE = Path(__file__).resolve().parent
for _p in (str(HERE.parents[1]), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_blend as gb  # noqa: E402
from gigasplat.blender import bl  # noqa: E402

KINDS = ("objects", "materials", "images", "cameras", "curves", "meshes", "collections")
PLAN_KEY = "gs_plan"


def snapshot():
    return {k: set(getattr(bpy.data, k)) for k in KINDS}


def rename_new(before, prefix):
    for k in KINDS:
        for x in set(getattr(bpy.data, k)) - before[k]:
            x.name = prefix + x.name


def free_from_slider(colls):
    """Views of a non-active plan: every «s < o» driver removed and shown, the white highlight («s != o») hidden."""
    for c in colls:
        for o in c.all_objects:
            ad = o.animation_data
            if not ad:
                continue
            todo = []
            for fc in ad.drivers:
                if fc.data_path in ("hide_viewport", "hide_render") and any(
                        t.data_path == f'["{gb.STEP}"]' for v in fc.driver.variables for t in v.targets):
                    todo.append((fc.data_path, fc.driver.expression.startswith("s !=")))
            for path, hide in todo:
                o.driver_remove(path)
                setattr(o, path, hide)


def regroup(label, names):
    """The plan's top collections (tree, skipped, pruned) under one collection named ``label``."""
    sc = bpy.context.scene.collection
    parent = bl.collection(label)
    moved = []
    for n in names:
        c = bpy.data.collections.get(n)
        if c is not None and c.name in sc.children:
            sc.children.unlink(c)
            parent.children.link(c)
            moved.append(c)
    return parent, moved


def plain_frusta(label, items, d, yaw, rgb, numbered=True):
    """``items``: [(name, c2w 4x4, fov_h_deg, w, h)] as camera + frustum + number, in collection ``label``."""
    coll = bl.collection(label)
    mat = gb.colour_mat(f"{label} цвет", rgb)
    for i, (name, c2w, fov_h, w, h) in enumerate(items, 1):
        M = Matrix(np.asarray(c2w, float).tolist())
        hw = d * math.tan(math.radians(fov_h) / 2)
        hh = hw * h / w
        cd = bpy.data.cameras.new(f"{label} {name}")
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov_h) / 2)
        cd.display_size = 0.25 * d
        bl.add_object(f"{label} {name} камера", cd, coll, M)
        gb.lines(f"{label} {name} рамка", gb.frustum_segs(hw, hh, d), 0.02 * d, mat, coll, M)
        if numbered:
            base = np.asarray(c2w, float)[:3, :3] @ [0.0, 0.0, -d] + np.asarray(c2w, float)[:3, 3]
            gb.text(f"{label} {name} номер", name, base + np.array([0.0, 0.0, hh + 0.3 * d]), yaw, 0.4 * d, mat, coll)
    return coll


def build(args):
    from growth_tree_show import display_rotation, drop_cut_views, ply_to_tree_frame, reframe_tree

    bl.clear_scene()
    scene = bpy.context.scene
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
    sc = bl.collection(gb.SCENE_C)
    Rp = np.asarray(args["ply_frame"], np.float32) @ ply_to_tree_frame().astype(np.float32)
    po = gb.splat_points("Сцена точки", args["ply"], Rp, sc)
    gb.scene_point_controls(po, scene)
    plans = args["plans"]
    out = dict(points=len(po.data.attributes["position"].data), plans={})
    active = None
    for i in list(range(1, len(plans))) + [0]:  # the active plan last: it keeps the standard names
        p = plans[i]
        tree_path = Path(p["tree"])
        tree = json.loads(tree_path.read_text(encoding="utf-8"))
        drop_cut_views(tree)
        tree = reframe_tree(tree, display_rotation(tree, False, None))
        d, yaw, _, _, view = gb.tree_view(tree, p["frustum_m"])
        before = snapshot()
        meta, cams, _, n_skip = gb.build_tree(scene, tree, tree_path.parent, d, yaw)
        gens = sorted({m["gen"] for m in meta if m.get("gen") is not None})
        reqs = sorted({m["request"] for m in meta if m.get("request") is not None})
        info = dict(views=len(meta), skipped=n_skip, generations=len(gens), requests=len(reqs), frustum_m=round(d, 3),
                    tree=str(tree_path), active=i == 0)
        if i == 0:
            parent, _ = regroup(p["label"], (gb.TREE_C, gb.SKIP_C, gb.PRUNED_C))
            pos = np.array([nd["position"] for nd in tree["nodes"]], float)
            lo, hi = pos.min(0), pos.max(0)
            top = dict(centre=((lo + hi) / 2).tolist(), distance=float(1.4 * max(np.ptp(pos[:, :2], 0).max(), 4 * d)),
                       euler=[0.0, 0.0, 0.0])
            gb.set_slider(scene, tree, tree_path, meta, top, len(meta))
            scene.camera = cams[0]
            scene.render.resolution_x, scene.render.resolution_y = tree["views"][0]["w"], tree["views"][0]["h"]
            active = dict(d=d, yaw=yaw, top=top, lo=lo.tolist(), hi=hi.tolist())
        else:
            pre = f"{p['short']} · "
            parent, moved = regroup(p["label"], (gb.TREE_C, gb.SKIP_C, gb.PRUNED_C))
            rename_new(before, pre)
            parent.name = p["label"]
            free_from_slider(moved)
        parent[PLAN_KEY] = json.dumps(info)
        out["plans"][p["label"]] = info
    d, yaw = active["d"], active["yaw"]
    if args.get("dome"):
        out["dome_cut_z"] = dome_cut(po, active["hi"][2] + 3.0)
    for c in args.get("cams") or []:  # plain cameras (no tree): rub c2w in the PLY's raw frame -> display frame
        items = []
        for j, f in enumerate(c["frames"], 1):
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = Rp @ np.asarray(f["R"], float), Rp @ np.asarray(f["p"], float)
            items.append((str(j), M, f["fov_h"], f["w"], f["h"]))
        coll = plain_frusta(c["label"], items, d, yaw, (0.95, 0.95, 0.95))
        coll[PLAN_KEY] = json.dumps(dict(views=len(items), generations=0, plain=True))
        out["plans"][c["label"]] = dict(views=len(items), plain=True)
    if args.get("photo"):
        ph = args["photo"]
        coll = plain_frusta(ph["label"], [("фото", ph["c2w"], ph["fov_h"], 16, 9)], 2.0 * d, yaw, (1.0, 1.0, 1.0))
        coll[PLAN_KEY] = json.dumps(dict(views=1, generations=0, plain=True))
        out["plans"][ph["label"]] = dict(views=1, plain=True)
    vl = bpy.context.view_layer
    for lc in vl.layer_collection.children:
        if lc.name in out["plans"] and not out["plans"][lc.name].get("active") and lc.name not in args.get("visible", []):
            lc.hide_viewport = True
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    gb.set_view(space, active["top"])
    for o in list(vl.objects.selected):
        o.select_set(False)
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    out.update(blend=args["blend"], active=active)
    return out


def dome_cut(po, z_cut):
    """World Labs sphere world: from the saved top view the dome hides the valley. A Geometry Nodes modifier hides the
    splats above z_cut (world, 3 m over the highest station, as the top render's clip); the eye icon of the
    modifier brings the dome back."""
    bpy.context.view_layer.update()
    M = np.array(po.matrix_world)
    ng = bpy.data.node_groups.new("Срез купола", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n = ng.nodes
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    pos, dot, add, cmp, dele = (n.new(t) for t in ("GeometryNodeInputPosition", "ShaderNodeVectorMath", "ShaderNodeMath",
                                                    "FunctionNodeCompare", "GeometryNodeDeleteGeometry"))
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = M[2, :3].tolist()  # world z of a local point = row 2 of matrix_world
    add.operation = "ADD"
    add.inputs[1].default_value = float(M[2, 3])
    cmp.data_type, cmp.operation = "FLOAT", "GREATER_THAN"
    cmp.inputs[1].default_value = float(z_cut)
    dele.domain = "POINT"
    L = ng.links
    L.new(pos.outputs[0], dot.inputs[0])
    L.new(dot.outputs["Value"], add.inputs[0])
    L.new(add.outputs[0], cmp.inputs[0])
    L.new(gi.outputs[0], dele.inputs["Geometry"])
    L.new(cmp.outputs[0], dele.inputs["Selection"])
    L.new(dele.outputs[0], go.inputs[0])
    mod = po.modifiers.new(f"Срез купола выше {z_cut:.1f} м", "NODES")
    mod.node_group = ng
    return round(float(z_cut), 2)


def render_cam(name, M, ortho=None, fov=60.0, clip=(0.1, 5000.0)):
    cd = bpy.data.cameras.new(name)
    if ortho:
        cd.type, cd.ortho_scale = "ORTHO", ortho
    else:
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov) / 2)
    cd.clip_start, cd.clip_end = clip
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.matrix_world = M
    return ob


def check(args):
    bpy.ops.wm.open_mainfile(filepath=args["blend"])
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current)
    pc = [o for o in scene.objects if o.type == "POINTCLOUD"]
    res = dict(points=sum(len(o.data.attributes["position"].data) for o in pc), plans={})
    vl = bpy.context.view_layer
    for lc in vl.layer_collection.children:
        c = lc.collection
        if PLAN_KEY not in c.keys():
            continue
        info = json.loads(c[PLAN_KEY])
        cams = [o for o in c.all_objects if o.type == "CAMERA"]
        res["plans"][c.name] = dict(cameras=len(cams), generations=info.get("generations"), visible=not lc.hide_viewport,
                                    views=info.get("views"))
    view = json.loads(scene["gs_view"])
    nodes = json.loads(scene["gs_nodes"])
    meta = json.loads(scene["gs_views"])
    res["step"], res["n"] = int(scene[gb.STEP]), int(scene["gs_n"])
    from gigasplat.studio import tree_nav

    res["captions"] = [tree_nav.caption(m) for m in meta[:3]]
    res["nodes_active"] = len(nodes)
    # cameras against the splats: share of splats within 3 m (XY) under the camera, height over the surface right
    # under it (90th percentile z of the splats under it within 1 m XY), per collection, display frame
    P = []
    for o in pc:
        a = np.empty(len(o.data.attributes["position"].data) * 3, np.float32)
        o.data.attributes["position"].data.foreach_get("vector", a)
        M4 = np.array(o.matrix_world)
        P.append(a.reshape(-1, 3) @ M4[:3, :3].T + M4[:3, 3])
    P = np.concatenate(P)
    for lc in vl.layer_collection.children:
        if PLAN_KEY not in lc.collection.keys():
            continue
        share, h = [], []
        for o in (o for o in lc.collection.all_objects if o.type == "CAMERA"):
            p = np.array(o.matrix_world.translation)
            r = np.linalg.norm(P[:, :2] - p[:2], axis=1)
            near = P[r < 3.0]
            if len(near) < 20:
                continue
            share.append(float(np.mean(near[:, 2] < p[2])))
            under = P[(r < 1.0) & (P[:, 2] < p[2])]
            if len(under) >= 5:
                h.append(float(p[2] - np.percentile(under[:, 2], 90)))
        res["plans"][lc.collection.name]["ground"] = dict(
            cams=len(share), below_share_median=round(float(np.median(share)), 3) if share else None,
            height_m_p10_p50_p90=[round(float(x), 2) for x in np.percentile(h, [10, 50, 90])] if h else None)
    sh = scene.display.shading
    scene.render.engine = "BLENDER_WORKBENCH"
    sh.light, sh.color_type = "FLAT", "TEXTURE"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1600, 1000, 100
    lo, hi = np.array(args["lo"]), np.array(args["hi"])
    c = (lo + hi) / 2
    ext = float(max(np.ptp([lo[0], hi[0]]), np.ptp([lo[1], hi[1]]) * 1.6))
    d = float(args["d"])
    top = Matrix.Translation((float(c[0]), float(c[1]), float(hi[2] + 3.0)))
    cams = dict(top=render_cam("SH1 сверху", top, ortho=1.15 * ext + 8 * d))
    pitch = math.radians(50.0)
    dist = 0.75 * max(ext, 10 * d) / math.tan(math.radians(30.0))
    fov = 60.0
    if args.get("dome"):  # closed sphere world (World Labs): from outside the camera sees only the dome; stay inside,
        dist, fov = (hi[2] + 3.0 - c[2]) / math.cos(pitch), 90.0  # at the top render's clip height, wider lens
    R = Euler((pitch, 0.0, 0.0), "XYZ").to_matrix()
    look = np.array(R) @ np.array([0.0, 0.0, -1.0])
    M = R.to_4x4()
    M.translation = (c - look * dist).tolist()
    cams["oblique"] = render_cam("SH1 наискось", M, fov=fov)
    # renders follow the eye icon (as the window shows it); a hidden plain set (His 65) gets its own oblique alone
    plans = [(lc, json.loads(lc.collection[PLAN_KEY])) for lc in vl.layer_collection.children
             if PLAN_KEY in lc.collection.keys()]
    hidden_plain = [lc for lc, info in plans if info.get("plain") and lc.hide_viewport]
    if hidden_plain:
        cams["plain"] = cams["oblique"]
    for k, cam in cams.items():
        for lc, info in plans:
            lc.collection.hide_render = (lc not in hidden_plain) if k == "plain" else lc.hide_viewport
        scene.camera = cam
        scene.render.filepath = str(Path(args["png_prefix"] + f"_{k}.png"))
        bpy.ops.render.render(write_still=True)
        res[f"png_{k}"] = scene.render.filepath
    return res


def run(args: dict) -> dict:
    return build(args) if args.get("mode", "build") == "build" else check(args)


if __name__ == "__main__":
    bl.main(run)
