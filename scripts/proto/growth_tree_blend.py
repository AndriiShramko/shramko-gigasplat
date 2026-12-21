"""Inside Blender (run headless by growth_tree_show.py blend through gigasplat.blender.run.run_script, under the memory
guard): ``tree.blend`` from tree.json contract v1 plus points.npz, with the order slider «Шаг генерации».

- «Сцена»: the scene points as camera-facing triangles with a POINT colour ``col`` (as round_result_blend.py shows
  his walk) and the same colours in a packed atlas image on a UV map, so the Solid view with colour type TEXTURE
  shows points and pictures at once (Material Preview did not fit the 3 GB memory guard).
- «Дерево генерации» › one collection per generated view (``#007 N1-R``): camera (c2w, FOV), frustum in the view's
  colour, the picture on a plane at the frustum base, a big number on a disc lying flat (readable from above), a
  white thick frustum shown only while the view is the newest; child «Ветви и узлы»: branch lines parent → child in
  the colour of the child's first view and a sphere per node.
- «Пропущены (уже известны)»: skipped views as thin grey frustums, hidden (eye off).
- The slider is the scene custom property ``gs_step`` (1..N, ui min/max, so it is a slider without any add-on).
  Drivers on ``hide_viewport`` and ``hide_render`` are simple expressions (``s < 7``), so they run with Python
  auto-run off. The Studio add-on's panel (gigasplat/studio/growth_panel.py) shows the slider and the newest picture
  from ``gs_views``; every picture carries a custom preview saved in the file.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

HERE = Path(__file__).resolve().parent
for _p in (str(HERE.parents[1]), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from gigasplat.blender import bl  # noqa: E402
from round_result_blend import tri_mesh  # noqa: E402

STEP = "gs_step"
SCENE_C, TREE_C, BRANCH_C, SKIP_C = "Сцена", "Дерево генерации", "Ветви и узлы", "Пропущены (уже известны)"
PREVIEW_W = 480
PITCH = 0.85  # overview: 49 degrees from straight down


def lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def colour_mat(name, rgb):
    mat = bl.emission_material(name, attr=None, rgb=np.asarray(rgb, float))
    mat.diffuse_color = (*bl.srgb_to_linear(np.asarray(rgb, float)).tolist(), 1.0)
    return mat


def image_mat(name, img):
    mat = colour_mat(name, (1.0, 1.0, 1.0))
    nt = mat.node_tree
    em = next(n for n in nt.nodes if n.type == "EMISSION")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Closest"
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.nodes.active = tex
    return mat


def lines(name, segs, radius, mat, coll, matrix=None):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 1
    cu.use_fill_caps = True
    for a, b in segs:
        sp = cu.splines.new("POLY")
        sp.points.add(1)
        sp.points[0].co = (*a, 1.0)
        sp.points[1].co = (*b, 1.0)
    cu.materials.append(mat)
    return bl.add_object(name, cu, coll, matrix)


def frustum_segs(hw, hh, d):
    c = [(-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d)]
    return [((0.0, 0.0, 0.0), x) for x in c] + [(c[i], c[(i + 1) % 4]) for i in range(4)]


def image_plane(name, hw, hh, d, mat, coll, matrix):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for i, co in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = co
    me.materials.append(mat)
    return bl.add_object(name, me, coll, matrix)


def disc(name, pos, r, yaw, mat, coll, n=40):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    me = bpy.data.meshes.new(name)
    me.from_pydata([(r * math.cos(t), r * math.sin(t), 0.0) for t in a], [], [tuple(range(n))])
    me.materials.append(mat)
    o = bl.add_object(name, me, coll)
    o.location, o.rotation_euler = pos, (0.0, 0.0, yaw)
    return o


def text(name, body, pos, yaw, size, mat, coll):
    td = bpy.data.curves.new(name, "FONT")
    td.body = body
    td.size = size
    td.align_x, td.align_y = "CENTER", "CENTER"
    if hasattr(td, "offset"):
        td.offset = 0.035 * size  # bolder strokes
    td.materials.append(mat)
    o = bl.add_object(name, td, coll)
    o.location, o.rotation_euler = pos, (0.0, 0.0, yaw)
    return o


def sphere(name, pos, r, mat, coll):
    me = bpy.data.meshes.new(name)
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 16, endpoint=False), np.linspace(-np.pi / 2, np.pi / 2, 9)[1:-1])
    verts = [(r * math.cos(b) * math.cos(a), r * math.cos(b) * math.sin(a), r * math.sin(b))
             for a, b in zip(u.ravel(), v.ravel())] + [(0, 0, -r), (0, 0, r)]
    rows, cols = v.shape
    faces = [(i * cols + j, i * cols + (j + 1) % cols, (i + 1) * cols + (j + 1) % cols, (i + 1) * cols + j)
             for i in range(rows - 1) for j in range(cols)]
    bot, top = rows * cols, rows * cols + 1
    faces += [(bot, (j + 1) % cols, j) for j in range(cols)]
    faces += [(top, (rows - 1) * cols + j, (rows - 1) * cols + (j + 1) % cols) for j in range(cols)]
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    o = bl.add_object(name, me, coll)
    o.location = pos
    return o


def drive_hide(obj, scene, expr):
    """hide_viewport and hide_render follow ``expr`` of the step ``s`` (a simple expression: no Python needed)."""
    for prop in ("hide_viewport", "hide_render"):
        drv = obj.driver_add(prop).driver
        drv.type = "SCRIPTED"
        var = drv.variables.new()
        var.name, var.type = "s", "SINGLE_PROP"
        var.targets[0].id_type = "SCENE"
        var.targets[0].id = scene
        var.targets[0].data_path = f'["{STEP}"]'
        drv.expression = expr


def colour_atlas(me, C):
    """The points' colours as one packed image, one pixel per point, and a UV map putting each triangle on its pixel:
    Solid view with colour type TEXTURE then shows the points and the pictures together (Material Preview would need
    EEVEE, which does not fit the 3 GB guard)."""
    n = len(C)
    side = int(math.ceil(math.sqrt(n)))
    img = bpy.data.images.new("Сцена цвета", side, side, alpha=False)
    px = np.ones((side * side, 4), np.float32)
    px[:n, :3] = np.asarray(C, np.float32) / 255.0
    img.pixels.foreach_set(px.ravel())
    img.pack()
    i = np.arange(n)
    uv = np.stack([(i % side + 0.5) / side, (i // side + 0.5) / side], 1).astype(np.float32)
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.repeat(uv, 3, axis=0).ravel())
    return img


def point_radius(P):
    """Triangle size from the point spacing: occupied cells of a 256^3 grid ~ surface area, spacing = sqrt(area/n)."""
    lo, hi = np.percentile(P, 1, axis=0), np.percentile(P, 99, axis=0)
    c = float(np.max(hi - lo)) / 256 or 1.0
    ijk = np.clip(np.floor((P - lo) / c), 0, 255).astype(np.int64)
    k = len(np.unique(ijk[:, 0] + 256 * ijk[:, 1] + 65536 * ijk[:, 2]))
    return float(np.clip(1.0 * c * math.sqrt(k / len(P)), 0.003, 0.5))


def set_preview(img, w_max=PREVIEW_W):
    """A custom preview of the whole picture (saved in the file) for the panel's large icon."""
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    if w > w_max:
        k = w / w_max
        px = px[(np.arange(int(h / k)) * k).astype(int)][:, (np.arange(w_max) * k).astype(int)]
    img.preview_ensure()
    pv = img.preview
    pv.image_size = (px.shape[1], px.shape[0])
    pv.image_pixels_float.foreach_set(np.ascontiguousarray(px).ravel())
    pv.is_image_custom = True
    return list(pv.image_size)


def run(args: dict) -> dict:
    tree_path = Path(args["tree"])
    root = tree_path.parent
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in tree["nodes"]}
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    skipped = [v for v in tree["views"] if v["skipped"]]
    n = len(gen)
    mid = (n + 1) // 2
    first = {}
    for v in gen:
        first.setdefault(v["node"], v)
    pos = {k: np.asarray(nd["position"], float) for k, nd in nodes.items()}
    edges = [float(np.linalg.norm(pos[k] - pos[nd["parent"]])) for k, nd in nodes.items() if nd["parent"]]
    d = float(args.get("frustum_m") or np.clip(0.45 * np.median(edges), 0.4, 4.0) if edges else 1.5)
    if args.get("frustum_m"):
        d = float(args["frustum_m"])

    # overview: from behind the root, along its forward, from above at an angle; framed on nodes and frustum bases
    yaw = math.atan2(-nodes[gen[0]["node"]]["forward"][0], nodes[gen[0]["node"]]["forward"][1])
    rot = Euler((PITCH, 0.0, yaw), "XYZ").to_matrix()
    right, up = np.array(rot.col[0]), np.array(rot.col[1])
    fwd_h = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
    pts = np.array([p for p in pos.values()] + [np.asarray(v["c2w"])[:3, :3] @ [0, 0, -d] + np.asarray(v["c2w"])[:3, 3]
                                                  for v in gen])
    lo, hi = pts.min(0) - d * 0.6, pts.max(0) + d * 0.6
    w_span = float(np.ptp(pts @ right) + 1.2 * d)
    d_span = float(np.ptp(pts @ fwd_h) + 1.2 * d)
    distance = 1.3 * max(0.93 * w_span, 0.81 * d_span * math.cos(PITCH) / 0.66, 3.0)
    centre = (lo + hi) / 2 + right * 0.1 * w_span  # the sidebar covers the right part of the view
    view = dict(centre=centre.tolist(), distance=distance, euler=[PITCH, 0.0, yaw])

    bl.clear_scene()
    scene = bpy.context.scene
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    # scene points
    sc = bl.collection(SCENE_C)
    with np.load(root / tree["points"]) as z:
        P, C = z["P"].astype(np.float32), z["C"]
    n_all = len(P)
    if n_all > int(args["max_points"]):
        sel = np.sort(np.random.default_rng(0).choice(n_all, int(args["max_points"]), replace=False))
        P, C = P[sel], C[sel]
    r = point_radius(P)
    ang = np.radians([90.0, 210.0, 330.0])
    offs = np.cos(ang)[:, None] * right[None] + np.sin(ang)[:, None] * up[None]
    pm = tri_mesh("Сцена точки", (P[:, None, :] + r * offs[None]).astype(np.float32), C)
    del P
    pm.materials.append(image_mat("Сцена точки", colour_atlas(pm, C)))
    bl.add_object("Сцена точки", pm, sc)

    # the tree
    tc = bl.collection(TREE_C)
    tc.color_tag = "COLOR_05"
    white, black = colour_mat("белый", (1.0, 1.0, 1.0)), colour_mat("чёрный", (0.0, 0.0, 0.0))
    t_line, t_hi, size = 0.015 * d, 0.05 * d, 0.34 * d
    meta, cams, previews = [], [], []
    for v in gen:
        o = v["order"]
        tag = f"#{o:03d} {v['id']}"
        vc = bl.collection(tag, tc)
        c2w = np.asarray(v["c2w"], float)
        M = Matrix(c2w.tolist())
        fov = math.radians(v["fov_h_deg"])
        hw = d * math.tan(fov / 2)
        hh = hw * v["h"] / v["w"]
        cd = bpy.data.cameras.new(tag)
        cd.sensor_fit, cd.sensor_width = "HORIZONTAL", 36.0
        cd.lens = 18.0 / math.tan(fov / 2)
        cd.clip_start, cd.clip_end = 0.05, 5000.0
        cd.display_size = 0.25 * d
        objs = [bl.add_object(f"{tag} камера", cd, vc, M)]
        cams.append(objs[0])
        cm = colour_mat(f"{tag} цвет", v["color"])
        objs.append(lines(f"{tag} рамка", frustum_segs(hw, hh, d), t_line, cm, vc, M))
        img = bpy.data.images.load(str((root / v["image"]).resolve()), check_existing=True)
        img.name = tag
        previews.append(set_preview(img))
        objs.append(image_plane(f"{tag} картинка", hw, hh, d, image_mat(f"{tag} картинка", img), vc, M))
        base = c2w[:3, :3] @ [0.0, 0.0, -d] + c2w[:3, 3]
        lp = base + np.array([0.0, 0.0, hh + 0.9 * size])
        side = {"U": -1.0, "D": 1.0}.get(v["dir"].rstrip("0123456789"), 0.0)  # U/D labels would sit on F's
        lp = lp + side * (hw + 0.9 * size) * c2w[:3, 0]
        objs.append(disc(f"{tag} номер фон", lp, 0.8 * size, yaw, cm, vc))
        ink = black if lum(v["color"]) > 0.55 else white
        objs.append(text(f"{tag} номер", str(o), lp + np.array([0.0, 0.0, 0.01 * size]), yaw, size, ink, vc))
        for ob in objs:
            drive_hide(ob, scene, f"s < {o}")
        hl = lines(f"{tag} выделение", frustum_segs(hw * 1.02, hh * 1.02, d), t_hi, white, vc, M)
        drive_hide(hl, scene, f"s != {o}")
        meta.append(dict(order=o, id=v["id"], node=v["node"], dir=v["dir"], known=v["known"], empty=v["empty"],
                         image=img.name, color=v["color"]))

    bc = bl.collection(BRANCH_C, tc)
    for k, nd in nodes.items():
        if k not in first:
            continue
        o = first[k]["order"]
        cm = bpy.data.materials[f"#{o:03d} {first[k]['id']} цвет"]
        drive_hide(sphere(f"узел {k}", pos[k], 0.1 * d, cm, bc), scene, f"s < {o}")
        if nd["parent"]:
            drive_hide(lines(f"ветвь {nd['parent']} → {k}", [(pos[nd["parent"]], pos[k])], 0.05 * d, cm, bc), scene,
                       f"s < {o}")

    kc = bl.collection(SKIP_C)
    grey = colour_mat("серый", (0.55, 0.55, 0.55))
    for v in skipped:
        fov = math.radians(v["fov_h_deg"])
        hw = d * math.tan(fov / 2)
        lines(f"{v['id']} пропущен", frustum_segs(hw, hw * v["h"] / v["w"], d), 0.4 * t_line, grey, kc,
              Matrix(v["c2w"]))
    kc.hide_render = True
    bpy.context.view_layer.layer_collection.children[SKIP_C].hide_viewport = True

    # the slider and what the panel reads
    scene[STEP] = mid
    ui = scene.id_properties_ui(STEP)
    ui.update(min=1, max=n, soft_min=1, soft_max=n, step=1,
              description="Шаг генерации: показаны картинки #1..#шаг, новейшая выделена белым")
    scene["gs_n"] = n
    scene["gs_views"] = json.dumps(meta, ensure_ascii=False)
    scene["gs_view"] = json.dumps(view)
    scene["gs_tree"] = str(tree_path)
    scene.render.resolution_x, scene.render.resolution_y = gen[0]["w"], gen[0]["h"]
    scene.camera = cams[0]
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    set_view(space, view)
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    res = {"blend": args["blend"], "views": n, "skipped": len(skipped), "points": int(len(C)), "points_all": n_all,
           "point_radius": round(r, 4), "frustum_m": round(d, 3), "preview": previews[0], "view": view}
    if args.get("check_steps"):
        res["check"] = check(args["blend"], args["check_steps"])
    return res


def set_view(space, view):
    """Solid, colour type TEXTURE (pictures and the points' atlas; everything else its material colour), flat light."""
    space.shading.type = "SOLID"
    space.shading.color_type = "TEXTURE"
    space.shading.light = "FLAT"
    space.show_region_ui = True
    space.clip_start, space.clip_end = 0.05, 5000.0
    space.overlay.show_floor = False
    space.overlay.show_axis_x = space.overlay.show_axis_y = False
    space.overlay.show_relationship_lines = False
    r3 = space.region_3d
    if r3 is not None:
        r3.view_perspective = "PERSP"
        r3.view_location = view["centre"]
        r3.view_distance = view["distance"]
        r3.view_rotation = Euler(view["euler"], "XYZ").to_quaternion()


def check(blend, steps):
    """Reopen the saved file; for each step set ``gs_step`` and count what the depsgraph shows."""
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene, vl = bpy.context.scene, bpy.context.view_layer
    tc = bpy.data.collections[TREE_C]
    vcs = [c for c in tc.children if c.name.startswith("#")]
    branch = list(bpy.data.collections[BRANCH_C].objects)
    drivers = [fc.driver for o in bpy.data.objects if o.animation_data for fc in o.animation_data.drivers]
    out = {"drivers": len(drivers), "simple": all(d.is_simple_expression for d in drivers),
           "preview": list(bpy.data.images[vcs[0].name].preview.image_size) if bpy.data.images[vcs[0].name].preview
           else None, "skipped_hidden": vl.layer_collection.children[SKIP_C].hide_viewport}
    for k in steps:
        scene[STEP] = int(k)
        scene.update_tag()
        vl.update()
        dg = bpy.context.evaluated_depsgraph_get()
        vis = {o.name for o in dg.objects}
        out[str(k)] = dict(
            views_dg=sum(any(o.name in vis for o in c.objects if o.name.endswith("картинка")) for c in vcs),
            views_hide=sum(any(not o.hide_viewport for o in c.objects if o.name.endswith("картинка")) for c in vcs),
            views_visible_get=sum(any(o.visible_get() for o in c.objects if o.name.endswith("картинка")) for c in vcs),
            newest=[int(c.name[1:4]) for c in vcs if any(o.name.endswith("выделение") and o.name in vis
                                                          for o in c.objects)],
            branch=sum(o.name in vis for o in branch))
    return out


if __name__ == "__main__":
    bl.main(run)
