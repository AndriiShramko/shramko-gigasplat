"""Inside Blender (run headless by growth_tree_show.py blend through gigasplat.blender.run.run_script, under the memory
guard): ``tree.blend`` from tree.json contract v1 plus points.npz, with the order slider «Шаг генерации».

- «Сцена»: the scene points as camera-facing triangles with a POINT colour ``col`` (as round_result_blend.py shows
  his walk) and the same colours in a packed atlas image on a UV map, so the Solid view with colour type TEXTURE
  shows points and pictures at once (Material Preview did not fit the 3 GB memory guard).
- «Дерево генерации» › one collection per generated view (``#007 N1-R``): camera (c2w, FOV), frustum in the view's
  colour, the picture on a plane at the frustum base, a big number on a disc lying flat (readable from above), a
  white thick frustum shown only while the view is the newest; child «Ветви и узлы»: branch lines parent → child in
  the colour of the child's first view and a sphere per node.
- «Пропущены (уже известны)»: skipped views as thin grey frustums labelled «уже известно 93 %» (or «пусто (небо)»),
  no picture; each appears on the slider with its node's next generated picture (contract v2, S15).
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
from gigasplat.studio.tree_nav import view_fov  # noqa: E402

STEP = "gs_step"
SCENE_C, TREE_C, BRANCH_C, SKIP_C = "Сцена", "Дерево генерации", "Ветви и узлы", "Пропущены (уже известны)"
PRUNED_C = "Отсохшие"  # S16d H10: views with skip_reason "pruned" and dead-end branches, «Показать отсохшие»
SHOW_PRUNED = "gs_show_pruned"


def drive_hide_pruned(obj, scene):
    """Hidden unless «Показать отсохшие» (``gs_show_pruned``) is on."""
    for prop in ("hide_viewport", "hide_render"):
        drv = obj.driver_add(prop).driver
        drv.type = "SCRIPTED"
        var = drv.variables.new()
        var.name, var.type = "p", "SINGLE_PROP"
        var.targets[0].id_type = "SCENE"
        var.targets[0].id = scene
        var.targets[0].data_path = f'["{SHOW_PRUNED}"]'
        drv.expression = "p == 0"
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


CAM_SIZE = "gs_cam_size"


def ensure_cam_size(scene):
    """«Размер камер»: scene property (saved in the file), 0.1..6 x the default size; kept across rebuilds."""
    if CAM_SIZE not in scene:
        scene[CAM_SIZE] = 1.0
    scene.id_properties_ui(CAM_SIZE).update(
        min=0.1, max=6.0, soft_min=0.1, soft_max=6.0, step=10, precision=2,
        description="Размер камер: глубина рамок, картинки и номера × от размера по умолчанию; вершины на месте")


def pivot_at_apex(name, M, objs, coll, scene):
    """An empty at the view's apex (its c2w) parents ``objs`` without moving them; its scale follows «Размер камер»
    through simple drivers, so the frustum, picture and number scale about the apex while the slider drags."""
    pv = bl.add_object(name, None, coll, M)
    pv.empty_display_size = 0.001
    inv = M.inverted()
    for ob in objs:
        ob.parent = pv
        ob.matrix_parent_inverse = inv
    for i in range(3):
        drv = pv.driver_add("scale", i).driver
        drv.type = "SCRIPTED"
        var = drv.variables.new()
        var.name, var.type = "z", "SINGLE_PROP"
        var.targets[0].id_type = "SCENE"
        var.targets[0].id = scene
        var.targets[0].data_path = f'["{CAM_SIZE}"]'
        drv.expression = "z"
    return pv


def disc_mesh(name, verts, rgb):
    """(n, k, 3) polygon corners (the splats as flat ellipses, growth_tree_show.scene_discs), (n, 3) uint8 sRGB ->
    mesh of n k-gons with the colour twice: the active POINT byte colour ``col`` (Solid / Attribute) and a packed
    atlas on the UV map (Solid / Texture, the Studio's mode, beside the pictures)."""
    n, k = int(verts.shape[0]), int(verts.shape[1])
    me = bpy.data.meshes.new(name)
    me.vertices.add(k * n)
    me.vertices.foreach_set("co", np.ascontiguousarray(verts, np.float32).ravel())
    me.loops.add(k * n)
    me.loops.foreach_set("vertex_index", np.arange(k * n, dtype=np.int32))
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, k * n, k, dtype=np.int32))
    me.update(calc_edges=True)
    ca = me.color_attributes.new("col", "BYTE_COLOR", "POINT")
    rgba = np.ones((n, 4), np.float32)
    rgba[:, :3] = np.asarray(rgb, np.float32) / 255.0
    ca.data.foreach_set("color_srgb", np.repeat(rgba, k, axis=0).ravel())
    del rgba
    me.color_attributes.active_color = ca
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    return me


def splat_points(name, ply, M, coll):
    """The world's splats with Blender's own 3DGS PLY import as a POINTCLOUD (S15 C1 study winner: skulls, bridges and
    ground readable at eye height and from above; 2M points ~1.5 GB headless). Blender 5.3 draws each point as an
    ellipsoid from the imported ``scale`` and ``rotation`` and colours it from the imported ``radiance:base`` (SH0)
    in every Solid colour type (TEXTURE, Attribute, MATERIAL alike); a ``col`` colour attribute and a ``radius`` are
    ignored. So everything imported stays as it is (S15 C2: removing ``radiance:base`` was the grey of C1), and the
    raw PLY -> display frame ``M`` (3x3 rotation) is the object's transform: baking it into ``position`` alone left
    the ellipsoids turned the old way (edge-on, faint)."""
    before = set(bpy.data.objects)
    bpy.ops.wm.ply_import(filepath=str(ply), forward_axis="Y", up_axis="Z")
    obj = next(o for o in bpy.data.objects if o not in before)
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)
    obj.name = obj.data.name = name
    if "radiance:base" not in obj.data.attributes:
        raise RuntimeError(f"{ply}: the PLY import has no radiance:base, the point cloud would draw grey")
    W = np.eye(4)
    W[:3, :3] = np.asarray(M, float)
    obj.matrix_world = Matrix(W.tolist())
    return obj


def colour_atlas(me, C, k=3):
    """The points' colours as one packed image, one pixel per point, and a UV map putting each face (``k`` corners:
    a triangle, or a disc's polygon) on its pixel: Solid view with colour type TEXTURE then shows the points and the
    pictures together (Material Preview would need EEVEE, which does not fit the 3 GB guard)."""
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
    layer.data.foreach_set("uv", np.repeat(uv, k, axis=0).ravel())
    return img


POINT_DEG = 0.25  # a scene point's angular size seen from the tree
POINT_SIZE, SHOW_SCENE = "gs_point_size", "gs_show_scene"
POINT_MOD = "Размер точек"


def point_radii(P, centre, deg=POINT_DEG):
    """Per point, a triangle as large as ``deg`` seen from the tree's centre (constant angular size), 3 mm .. 0.3 m.
    One size from the whole scene's spacing made far points metre-wide and buried the tree (lead, 21.12.2026)."""
    dist = np.linalg.norm(np.asarray(P, np.float32) - np.asarray(centre, np.float32), axis=1)
    return np.clip(dist * math.radians(deg) / 2.0, 0.003, 0.3).astype(np.float32)


def scene_point_controls(obj, scene):
    """«Размер точек сцены» (0.1..5 x, a Geometry Nodes Scale Elements on faces about each triangle's own centre, its
    factor driven by the scene property: no rebuild) and «Показать сцену» (drives the object's visibility)."""
    if POINT_SIZE not in scene:
        scene[POINT_SIZE] = 1.0
    scene.id_properties_ui(POINT_SIZE).update(min=0.1, max=5.0, soft_min=0.1, soft_max=5.0, step=5, precision=2,
                                              description="Размер точек сцены × (каждый треугольник вокруг себя)")
    if SHOW_SCENE not in scene:
        scene[SHOW_SCENE] = True
    ng = bpy.data.node_groups.new("Размер точек сцены", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi, go = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
    val = ng.nodes.new("ShaderNodeValue")  # driven below: Blender 5 has no ID-property inputs on the modifier
    val.name = val.label = "Масштаб"
    val.outputs[0].default_value = 1.0
    if obj.type == "POINTCLOUD":  # each splat's own scale (what Blender draws) x the factor
        se = ng.nodes.new("GeometryNodeStoreNamedAttribute")
        se.data_type, se.domain = "FLOAT_VECTOR", "POINT"
        se.inputs["Name"].default_value = "scale"
        na, mul = ng.nodes.new("GeometryNodeInputNamedAttribute"), ng.nodes.new("ShaderNodeVectorMath")
        na.data_type, mul.operation = "FLOAT_VECTOR", "SCALE"
        na.inputs["Name"].default_value = "scale"
        ng.links.new(gi.outputs["Geometry"], se.inputs["Geometry"])
        ng.links.new(na.outputs["Attribute"], mul.inputs[0])
        ng.links.new(val.outputs[0], mul.inputs["Scale"])
        ng.links.new(mul.outputs["Vector"], se.inputs["Value"])
        ng.links.new(se.outputs["Geometry"], go.inputs["Geometry"])
    else:
        se = ng.nodes.new("GeometryNodeScaleElements")
        se.domain = "FACE"
        ng.links.new(gi.outputs["Geometry"], se.inputs["Geometry"])
        ng.links.new(val.outputs[0], se.inputs["Scale"])
        ng.links.new(se.outputs["Geometry"], go.inputs["Geometry"])
    mod = obj.modifiers.new(POINT_MOD, "NODES")
    mod.node_group = ng

    def drive(path, var_path, expr, name, owner=obj):
        drv = owner.driver_add(path).driver
        drv.type = "SCRIPTED"
        var = drv.variables.new()
        var.name, var.type = name, "SINGLE_PROP"
        var.targets[0].id_type = "SCENE"
        var.targets[0].id = scene
        var.targets[0].data_path = var_path
        drv.expression = expr

    drive('nodes["Масштаб"].outputs[0].default_value', f'["{POINT_SIZE}"]', "p", "p", owner=ng)
    for prop in ("hide_viewport", "hide_render"):
        drive(prop, f'["{SHOW_SCENE}"]', "v < 0.5", "v")
    return obj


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


def tree_view(tree, frustum_m=None):
    """Frustum depth ``d`` (from the node spacing) and the overview: from behind the root, along its forward, from
    above at an angle, framed on the nodes and the frustum bases. Returns (d, yaw, right, up, view)."""
    nodes = {n["id"]: n for n in tree["nodes"]}
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    pos = {k: np.asarray(nd["position"], float) for k, nd in nodes.items()}
    edges = [float(np.linalg.norm(pos[k] - pos[nd["parent"]])) for k, nd in nodes.items() if nd["parent"]]
    # B2a (maintainer, 21.12.2026): full-sphere boxes of pictures hid the tree. Default frustum depth = 0.08 x the
    # shortest branch, at most 0.2 m (0.25 x read as overlapping balls, 0.3 of that read well); the slider «Размер камер» scales it 0.05..2 x without a rebuild.
    if frustum_m:
        d = float(frustum_m)
    else:
        d = float(np.clip(0.08 * min(edges), 0.02, 0.2)) if edges else 0.2
    corners = []
    for v in gen:
        M = np.asarray(v["c2w"], float)
        hw = d * math.tan(math.radians(view_fov(v, nodes.get(v["node"]))) / 2)
        hh = hw * v["h"] / v["w"]
        corners += [M[:3, :3] @ [sx * hw, sy * hh, -d] + M[:3, 3] for sx in (-1, 1) for sy in (-1, 1)]
    yaw = math.atan2(-nodes[gen[0]["node"]]["forward"][0], nodes[gen[0]["node"]]["forward"][1])
    rot = Euler((PITCH, 0.0, yaw), "XYZ").to_matrix()
    right, up = np.array(rot.col[0]), np.array(rot.col[1])
    fwd_h = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
    pts = np.array([p for p in pos.values()] + corners)
    lo, hi = pts.min(0) - d * 0.6, pts.max(0) + d * 0.6
    w_span = float(np.ptp(pts @ right) + 1.2 * d)
    d_span = float(np.ptp(pts @ fwd_h) + 1.2 * d)
    distance = 1.3 * max(0.93 * w_span, 0.81 * d_span * math.cos(PITCH) / 0.66, 3.0)
    centre = (lo + hi) / 2 + right * 0.1 * w_span  # the sidebar covers the right part of the view
    return d, yaw, right, up, dict(centre=centre.tolist(), distance=distance, euler=[PITCH, 0.0, yaw])


PLACEHOLDER_W, PLACEHOLDER_H = 32, 18


def load_image(path, name, w, h, rgb=None):
    """The picture, or (planned, not rendered yet) a small placeholder in the view's dimmed colour that remembers its
    file (``gs_file``): ``fill_images`` loads the picture once it exists."""
    path = Path(path).resolve()
    if path.is_file():
        img = bpy.data.images.load(str(path), check_existing=False)
    else:
        c = 0.25 + 0.5 * np.asarray(rgb if rgb is not None else (0.5, 0.5, 0.5), float)
        img = bpy.data.images.new(name, PLACEHOLDER_W, PLACEHOLDER_H)
        img.generated_color = (*c.tolist(), 1.0)
        img["gs_file"] = str(path)
    img.name = name
    return img


def run(args: dict) -> dict:
    tree_path = Path(args["tree"])
    root = tree_path.parent
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    from growth_tree_show import display_rotation, drop_cut_views, reframe_tree

    cut_views = drop_cut_views(tree)  # S16e: skipped views of nodes the budget cut, not part of the tree
    R = display_rotation(tree, args.get("flip_up"), args.get("up"))  # --up / v3 "up" / --flip-up: ground down
    tree = reframe_tree(tree, R)
    n = tree["n_generated"]
    mid = (n + 1) // 2
    d, yaw, right, up, view = tree_view(tree, args.get("frustum_m"))

    bl.clear_scene()
    scene = bpy.context.scene
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    # scene points
    sc = bl.collection(SCENE_C)
    with np.load(root / tree["points"]) as z:
        P, C = z["P"].astype(np.float32), z["C"]
    if R is not None:
        P = (P @ np.asarray(R, np.float32).T).astype(np.float32)
    n_all = len(P)
    if n_all > int(args["max_points"]):
        sel = np.sort(np.random.default_rng(0).choice(n_all, int(args["max_points"]), replace=False))
        P, C = P[sel], C[sel]
    centre = np.mean([nd["position"] for nd in tree["nodes"]], axis=0)
    style = args.get("scene_style") or "triangles"
    Rm = np.asarray(R, np.float32) if R is not None else np.eye(3, dtype=np.float32)
    # v3: the tree is in the planner's corrected frame, the PLY (S15 frame) needs frame_fix (``ply_frame``) first
    Rp = Rm @ np.asarray(args.get("ply_frame") or np.eye(3), np.float32)
    if style == "points":  # S15 C1 winner: the splats themselves, Blender's PLY point cloud
        from growth_tree_show import ply_to_tree_frame

        del P
        po = splat_points("Сцена точки", args["ply"], Rp @ ply_to_tree_frame().astype(np.float32), sc)
        C = range(len(po.data.attributes["position"].data))
        r = None
    elif style == "discs":
        del P
        with np.load(args["discs"]) as z:
            V, C = (z["verts"] @ Rp.T).astype(np.float32), z["rgb"]
        pm = disc_mesh("Сцена точки", V, C)
        pm.materials.append(image_mat("Сцена точки", colour_atlas(pm, C, k=V.shape[1])))
        del V
        po = bl.add_object("Сцена точки", pm, sc)
        r = None
    else:
        r = point_radii(P, centre)
        ang = np.radians([90.0, 210.0, 330.0])
        offs = np.cos(ang)[:, None] * right[None] + np.sin(ang)[:, None] * up[None]
        pm = tri_mesh("Сцена точки", (P[:, None, :] + r[:, None, None] * offs[None]).astype(np.float32), C)
        del P
        pm.materials.append(image_mat("Сцена точки", colour_atlas(pm, C)))
        po = bl.add_object("Сцена точки", pm, sc)
        r = np.percentile(r, [0, 50, 100]).round(4).tolist()
    scene_point_controls(po, scene)
    scene["gs_tree_centre"] = [float(c) for c in centre]
    scene["gs_flip_up"] = bool(args.get("flip_up"))
    if args.get("up") is not None:  # the panel's rebuild keeps it (a v3 tree's own "up" wins there)
        scene["gs_up"] = [float(x) for x in args["up"]]
    scene["gs_scene_style"] = style

    meta, cams, previews, n_skip = build_tree(scene, tree, root, d, yaw)
    set_slider(scene, tree, tree_path, meta, view, mid)
    scene.render.resolution_x, scene.render.resolution_y = tree["views"][0]["w"], tree["views"][0]["h"]
    scene.camera = cams[0]
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    set_view(space, view)
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    res = {"blend": args["blend"], "views": n, "skipped": n_skip, "cut_views": cut_views, "points": int(len(C)),
           "points_all": n_all,
           "point_radius": r, "frustum_m": round(d, 3), "preview": previews[0], "view": view}
    if args.get("check_steps"):
        res["check"] = check(args["blend"], args["check_steps"], args.get("probe"))
    return res


def set_slider(scene, tree, tree_path, meta, view, step):
    """The slider ``gs_step`` (1..N) and what the panel reads: views by order, the overview, views per level."""
    from growth_tree_show import views_per_level

    n = len(meta)
    scene[STEP] = int(min(max(int(step), 1), n))
    ui = scene.id_properties_ui(STEP)
    ui.update(min=1, max=n, soft_min=1, soft_max=n, step=1,
              description="Шаг генерации: показаны картинки #1..#шаг, новейшая выделена белым")
    scene["gs_n"] = n
    scene["gs_views"] = json.dumps(meta, ensure_ascii=False)
    scene["gs_view"] = json.dumps(view)
    scene["gs_tree"] = str(tree_path)
    scene["gs_levels"] = json.dumps(views_per_level(tree))


def clear_tree():
    """Remove the tree (views, branches, skipped views) and its data; the scene points stay. One ``batch_remove``
    per pass (S16 C3: removing ~5000 objects one by one took most of a 16 s live rebuild in the window)."""
    ids = []
    for name in (TREE_C, SKIP_C, PRUNED_C):
        c = bpy.data.collections.get(name)
        if c is None:
            continue
        colls = [c, *c.children_recursive]
        ids += list({o for cc in colls for o in cc.objects}) + colls
    if ids:
        bpy.data.batch_remove(ids)
    for _ in range(3):  # objects -> their data -> materials -> images: each pass frees the next level
        orphans = [x for coll in (bpy.data.cameras, bpy.data.curves, bpy.data.meshes, bpy.data.materials,
                                  bpy.data.images) for x in coll if x.users == 0]
        if not orphans:
            break
        bpy.data.batch_remove(orphans)


def rebuild(tree_path, step=None, frustum_m=None) -> dict:
    """In a running window (the panel's «Пересчитать план»): a new tree.json (pictures may not exist yet) replaces
    the tree; the scene points stay. The slider ends at N (the whole tree)."""
    from growth_tree_show import load_tree

    tree_path = Path(tree_path)
    tree = load_tree(tree_path, allow_missing_images=True)
    scene = bpy.context.scene
    from growth_tree_show import display_rotation, reframe_tree

    up = None if tree.get("up") is not None or scene.get("gs_up") is None else list(scene["gs_up"])
    tree = reframe_tree(tree, display_rotation(tree, bool(scene.get("gs_flip_up", False)), up))
    import time

    t = time.perf_counter()
    clear_tree()
    t_clear = time.perf_counter() - t
    d, yaw, _, _, view = tree_view(tree, frustum_m)
    meta, cams, _, n_skip = build_tree(scene, tree, tree_path.parent, d, yaw)
    set_slider(scene, tree, tree_path, meta, view, step or len(meta))
    scene.camera = cams[0]
    return dict(views=len(meta), skipped=n_skip, frustum_m=round(d, 3), view=view, clear_s=round(t_clear, 2),
                build_s=round(time.perf_counter() - t - t_clear, 2))


def fill_images() -> int:
    """After ``render``: load every view picture that now exists and give it its preview; returns how many."""
    from gigasplat.studio.growth_panel import views

    k = 0
    for v in views(bpy.context.scene).values():
        img = bpy.data.images.get(v["image"])
        if img is None:
            continue
        f = img.get("gs_file") or bpy.path.abspath(img.filepath)
        if not f or not Path(f).is_file():
            continue
        if img.source != "FILE":  # the placeholder becomes the picture
            img.filepath = str(f)
            img.source = "FILE"
            del img["gs_file"]
        img.reload()
        set_preview(img)
        k += 1
    return k


def build_tree(scene, tree, root, d, yaw):
    """One collection per generated view, branches and node spheres, and the skipped views (thin grey frusta with
    «уже известно 93 %», shown from the step of their node's next picture). Returns (meta, cameras, previews,
    number skipped)."""
    from growth_tree_show import skip_label, skip_steps

    nodes = {nd["id"]: nd for nd in tree["nodes"]}
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    skipped = [v for v in tree["views"] if v["skipped"] and v.get("skip_reason") != "pruned"]
    pruned = [v for v in tree["views"] if v["skipped"] and v.get("skip_reason") == "pruned"]  # no order number
    first = {}
    for v in gen:
        first.setdefault(v["node"], v)
    pos = {k: np.asarray(nd["position"], float) for k, nd in nodes.items()}
    tc = bl.collection(TREE_C)
    tc.color_tag = "COLOR_05"
    white, black = colour_mat("белый", (1.0, 1.0, 1.0)), colour_mat("чёрный", (0.0, 0.0, 0.0))
    t_line, t_hi, size = 0.015 * d, 0.05 * d, 0.34 * d
    ensure_cam_size(scene)
    edges = [float(np.linalg.norm(pos[k] - pos[nd["parent"]])) for k, nd in nodes.items() if nd["parent"]]
    e_min = min(edges) if edges else 4.0 * d  # structure sizes: from the branches, not the cameras
    meta, cams, previews = [], [], []
    from gigasplat.studio import tree_nav as nav

    mode = scene.get("gs_colour", nav.DEFAULT_MODE)
    mode = mode if mode in nav.MODES else nav.DEFAULT_MODE
    scene["gs_colour"] = mode
    n_gen = len(gen)
    gi = nav.gen_info({v["order"]: v for v in gen})  # C6: generations (S17c E4), or None for an older plan
    for v in gen:
        o = v["order"]
        nd = nodes.get(v["node"]) or {}
        tier = nav.view_tier(v, nd)
        g = gi["of"][o] if gi else None  # (gen, k, m, request)
        # colour by generation, the same ramp spread over the generations (older plan: by order)
        cols = nav.view_colours(g[0] if g else o, gi["n"] if gi else n_gen, nd.get("level", nd.get("depth", 0)), tier,
                                g[3] if g else v.get("request"))  # SH-T2: the «запрос» mode
        rgb = cols[mode]
        tag = f"#{o:03d} {v['id']}"
        vc = bl.collection(tag, tc)
        c2w = np.asarray(v["c2w"], float)
        M = Matrix(c2w.tolist())
        fov = math.radians(nav.view_fov(v, nd))  # H7: the view's own angle (trunk: narrow + fill views)
        hw = d * math.tan(fov / 2)
        hh = hw * v["h"] / v["w"]
        cd = bpy.data.cameras.new(tag)
        cd.sensor_fit, cd.sensor_width = "HORIZONTAL", 36.0
        cd.lens = 18.0 / math.tan(fov / 2)
        cd.clip_start, cd.clip_end = 0.05, 5000.0
        cd.display_size = 0.25 * d
        objs = [bl.add_object(f"{tag} камера", cd, vc, M)]
        cams.append(objs[0])
        cm = colour_mat(f"{tag} цвет", rgb)  # C4: frustum, label disc, node and branch in the chosen colour mode
        objs.append(lines(f"{tag} рамка", frustum_segs(hw, hh, d), t_line, cm, vc, M))
        img = load_image(root / v["image"], tag, v["w"], v["h"], v["color"])
        previews.append(set_preview(img))  # a placeholder gets its preview too: the panel shows it until render
        objs.append(image_plane(f"{tag} картинка", hw, hh, d, image_mat(f"{tag} картинка", img), vc, M))
        base = c2w[:3, :3] @ [0.0, 0.0, -d] + c2w[:3, 3]
        lp = base + np.array([0.0, 0.0, hh + 0.9 * size])
        side = {"U": -1.0, "D": 1.0}.get(v["dir"].rstrip("0123456789"), 0.0)  # U/D labels would sit on F's
        lp = lp + side * (hw + 0.9 * size) * c2w[:3, 0]
        objs.append(disc(f"{tag} номер фон", lp, 0.8 * size, yaw, cm, vc))
        ink = black if lum(rgb) > 0.55 else white
        body = nav.label_text(o, tier, *(g[:2] if g else ()))  # «57 ↑1», «2·3 ↑1»: wider labels set smaller
        t_size = size if not (tier or g) else size * min(1.0, 1.5 / nav.label_width(body))
        num = text(f"{tag} номер", body, lp + np.array([0.0, 0.0, 0.01 * size]), yaw, t_size, ink, vc)
        objs.append(num)
        for ob in objs:
            drive_hide(ob, scene, f"s < {o}")
        hl = lines(f"{tag} выделение", frustum_segs(hw * 1.02, hh * 1.02, d), t_hi, white, vc, M)
        drive_hide(hl, scene, f"s != {o}")
        pivot_at_apex(f"{tag} вершина", M, objs[1:] + [hl], vc, scene)  # the camera itself stays as it is
        meta.append(dict(order=o, id=v["id"], node=v["node"], dir=v["dir"], known=v["known"], empty=v["empty"],
                         image=img.name, color=v["color"], apex=c2w[:3, 3].round(4).tolist(),
                         label=np.asarray(lp).round(4).tolist(), r=round(0.8 * size, 4), colors=cols, tier=tier,
                         ring=v.get("ring", nd.get("ring")), level=nd.get("level", nd.get("depth", 0)), text=body,
                         d=round(d, 5), fwd=(-c2w[:3, 2]).round(5).tolist(), cam=objs[0].name, mat=cm.name,
                         ink=num.name, sky=v.get("sky_share"), near=v.get("near_share"),  # SH1: S20 shares
                         **(dict(gen=g[0], k=g[1], m=g[2], request=g[3]) if g else dict(request=v.get("request")))))
    scene["gs_nodes"] = json.dumps({k: dict(parent=nd.get("parent"), tier=int(nd.get("tier") or 0),
                                            ring=nd.get("ring"), level=nd.get("level", nd.get("depth", 0)),
                                            gen=nd.get("gen"))
                                    for k, nd in nodes.items()}, ensure_ascii=False)

    bc = bl.collection(BRANCH_C, tc)
    pc = bl.collection(PRUNED_C)
    if SHOW_PRUNED not in scene.keys():
        scene[SHOW_PRUNED] = False
    dark = colour_mat("отсохший", (0.22, 0.22, 0.22))
    relay_m = colour_mat("проход", (0.85, 0.85, 0.85))
    kids: dict = {}
    for k, nd in nodes.items():
        if nd.get("parent"):
            kids.setdefault(nd["parent"], []).append(k)

    def subtree_first(k):  # the first picture at or below node k (a relay without views shows with it)
        best, stack = None, [k]
        while stack:
            x = stack.pop()
            if x in first:
                best = first[x]["order"] if best is None else min(best, first[x]["order"])
            stack += kids.get(x, [])
        return best

    for k, nd in nodes.items():
        if k in first:
            o = first[k]["order"]
            cm = bpy.data.materials[f"#{o:03d} {first[k]['id']} цвет"]
        else:
            o = subtree_first(k) if nd.get("relay") else None
            cm = relay_m
        if o is None:  # H10: a dead end without pictures, retracted: dark branch, «Показать отсохшие»
            if nd.get("parent") in pos:
                drive_hide_pruned(lines(f"отсохшая ветвь {nd['parent']} → {k}", [(pos[nd["parent"]], pos[k])],
                                        0.008 * e_min, dark, pc), scene)
            continue
        drive_hide(sphere(f"узел {k}", pos[k], 0.05 * e_min, cm, bc), scene, f"s < {o}")
        if nd["parent"]:
            drive_hide(lines(f"ветвь {nd['parent']} → {k}", [(pos[nd["parent"]], pos[k])], 0.015 * e_min, cm, bc), scene,
                       f"s < {o}")
        if nd.get("relay"):  # H8: a node the growth only passes through
            drive_hide(text(f"узел {k} проход", "проход", pos[k] + np.array([0.0, 0.0, 0.11 * e_min]), yaw,
                            0.07 * e_min, relay_m, bc), scene, f"s < {o}")

    kc = bl.collection(SKIP_C)
    grey, pale = colour_mat("серый", (0.55, 0.55, 0.55)), colour_mat("светло-серый", (0.8, 0.8, 0.8))
    steps = skip_steps(tree)
    for v in skipped:
        c2w = np.asarray(v["c2w"], float)
        M = Matrix(c2w.tolist())
        hw = d * math.tan(math.radians(view_fov(v, nodes.get(v["node"]))) / 2)
        hh = hw * v["h"] / v["w"]
        base = c2w[:3, :3] @ [0.0, 0.0, -d] + c2w[:3, 3]
        objs = [lines(f"{v['id']} пропущен", frustum_segs(hw, hh, d), 0.4 * t_line, grey, kc, M),
                text(f"{v['id']} пропущен подпись", skip_label(v), base + np.array([0.0, 0.0, 0.5 * size]), yaw,
                     0.45 * size, pale, kc)]
        for ob in objs:
            drive_hide(ob, scene, f"s < {steps[v['id']]}")
        pivot_at_apex(f"{v['id']} пропущен вершина", M, objs, kc, scene)
    for v in pruned:  # H10: thin dark-grey «отсохшие» frusta, no number, hidden until «Показать отсохшие»
        c2w = np.asarray(v["c2w"], float)
        M = Matrix(c2w.tolist())
        hw = d * math.tan(math.radians(view_fov(v, nodes.get(v["node"]))) / 2)
        fr = lines(f"{v['id']} отсохший", frustum_segs(hw, hw * v["h"] / v["w"], d), 0.3 * t_line, dark, pc, M)
        drive_hide_pruned(fr, scene)
        pivot_at_apex(f"{v['id']} отсохший вершина", M, [fr], pc, scene)
    scene["gs_pruned"] = len(pruned)
    return meta, cams, previews, len(skipped)


def apply_colours(scene, mode) -> int:
    """C4 «Цвет: порядок / уровень ветки / ярус высоты» without a rebuild: each view's colour material (frustum,
    label disc, its node's sphere and branch) takes the mode's colour, the number's ink turns black or white to stay
    readable. Returns how many views were recoloured."""
    from gigasplat.studio import tree_nav as nav

    if mode not in nav.MODES:
        raise ValueError(f"colour mode {mode!r}; one of {nav.MODES}")
    white, black = bpy.data.materials.get("белый"), bpy.data.materials.get("чёрный")
    k = 0
    for v in json.loads(scene.get("gs_views", "[]")):
        rgb = (v.get("colors") or {}).get(mode)
        mat = bpy.data.materials.get(v.get("mat", ""))
        if rgb is None or mat is None:
            continue
        lin = (*bl.srgb_to_linear(np.asarray(rgb, float)).tolist(), 1.0)
        mat.diffuse_color = lin
        em = next((nd for nd in mat.node_tree.nodes if nd.type == "EMISSION"), None) if mat.node_tree else None
        if em is not None:
            em.inputs["Color"].default_value = lin
        ob = bpy.data.objects.get(v.get("ink", ""))
        if ob is not None and white is not None and black is not None:
            ob.data.materials[0] = black if lum(rgb) > 0.55 else white
        k += 1
    scene["gs_colour"] = mode
    return k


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


def probe_render(scene, vl, probe):
    """The scene collection alone through a camera ({c2w, fov, res}) in Workbench Solid / TEXTURE (the Studio's
    mode) -> rows of RGB bytes, top row first."""
    for lc in vl.layer_collection.children:
        lc.exclude = lc.name != SCENE_C
    cam = bpy.data.objects.new("probe", bpy.data.cameras.new("probe"))
    scene.collection.objects.link(cam)
    cam.matrix_world = Matrix(probe["c2w"])
    cam.data.sensor_fit, cam.data.angle = "HORIZONTAL", math.radians(probe["fov"])
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    sh = scene.display.shading
    sh.light, sh.color_type = "FLAT", "TEXTURE"
    scene.render.resolution_x, scene.render.resolution_y = probe["res"]
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"  # the tree file is saved with BW
    scene.render.filepath = str(Path(bpy.data.filepath).with_name("probe.png"))
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(scene.render.filepath)
    w, h = probe["res"]
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1, :, :3]  # top row first
    return (px * 255 + 0.5).astype(np.uint8).tolist()


def cloud_check(scene, vl, po, probe=None):
    """Point cloud scene: count, colour attributes, radius after «Размер точек сцены», the «Показать сцену» toggle,
    and with ``probe`` ({c2w, fov, res}) a Workbench Solid / TEXTURE (the Studio's mode) render of the scene alone."""
    d = po.data
    n = len(d.attributes["position"].data)
    P = np.empty(n * 3, np.float32)
    d.attributes["position"].data.foreach_get("vector", P)
    rad = np.empty(n * 3, np.float32)
    d.attributes["scale"].data.foreach_get("vector", rad)
    rad = rad.reshape(-1, 3).max(1)

    def ev_radius():
        scene.update_tag()
        vl.update()
        dg = bpy.context.evaluated_depsgraph_get()
        if po.name not in {o.name for o in dg.objects}:
            return None
        e = po.evaluated_get(dg).data
        r = np.empty(len(e.attributes["position"].data) * 3, np.float32)
        e.attributes["scale"].data.foreach_get("vector", r)
        return float(np.median(r.reshape(-1, 3).max(1)))

    base = ev_radius()
    pts = {"type": po.type, "n": n, "scale_median": round(float(np.median(rad)), 4), "scale": {},
           "colour_attributes": [a.name for a in d.attributes if a.data_type in ("FLOAT_COLOR", "BYTE_COLOR")],
           "attributes": sorted(a.name for a in d.attributes if not a.name.startswith("."))}
    for z in (0.3, 4.0):
        scene[POINT_SIZE] = z
        pts["scale"][str(z)] = round(ev_radius() / base, 4)
    scene[POINT_SIZE] = 1.0
    scene[SHOW_SCENE] = False
    pts["hidden_when_off"] = ev_radius() is None
    scene[SHOW_SCENE] = True
    pts["shown_when_on"] = ev_radius() is not None
    W = np.asarray(po.matrix_world, np.float32)  # the PLY -> display frame is the object's transform
    out = {"points": pts, "points_z_mean": round(float((P.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3])[:, 2].mean()), 4)}
    if probe:
        out["probe"] = probe_render(scene, vl, probe)
    return out


def check(blend, steps, probe=None):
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
    skc = bpy.data.collections[SKIP_C]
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
            branch=sum(o.name in vis for o in branch),
            skipped=sum(o.name in vis for o in skc.objects if o.name.endswith("пропущен")))

    def geom():  # the last view: picture width, apex (camera) position, apex -> picture centre
        scene.update_tag()
        vl.update()
        dg = bpy.context.evaluated_depsgraph_get()
        pl = next(o for o in vcs[-1].objects if o.name.endswith("картинка")).evaluated_get(dg)
        cam = next(o for o in vcs[-1].objects if o.name.endswith("камера")).evaluated_get(dg)
        w = [pl.matrix_world @ v.co for v in pl.data.vertices]
        apex = cam.matrix_world.translation.copy()
        return (w[0] - w[1]).length, apex, ((w[0] + w[2]) / 2 - apex).length

    out["nodes_pos"] = {o.name: [round(c, 4) for c in o.location] for o in branch if o.name.startswith("узел")}
    cam0 = next(o for o in vcs[0].objects if o.name.endswith("камера"))
    out["cam1_c2w"] = [[round(x, 5) for x in row] for row in cam0.matrix_world]
    out["placeholders"] = sum(1 for c in vcs for i in [bpy.data.images.get(c.name)] if i is not None and "gs_file" in i)
    po = bpy.data.objects["Сцена точки"]
    out["points_matrix"] = [[round(x, 5) for x in row] for row in po.matrix_world]
    if po.type == "POINTCLOUD":
        out.update(cloud_check(scene, vl, po, probe))
    elif scene.get("gs_scene_style") == "discs":
        me = po.data
        out["points"] = {"type": po.type, "n": len(me.polygons), "corners": len(me.loops) // max(len(me.polygons), 1),
                         "colour_attributes": [a.name for a in me.color_attributes],
                         "active_colour": me.color_attributes.active_color.name if me.color_attributes.active_color
                         else None, "uv": [u.name for u in me.uv_layers]}
        if probe:
            out["probe"] = probe_render(scene, vl, probe)
    else:
        co = np.empty(len(po.data.vertices) * 3, np.float32)
        po.data.vertices.foreach_get("co", co)
        tri = co.reshape(-1, 3, 3)
        cen = tri.mean(1)
        rad = np.linalg.norm(tri[:, 0] - cen, axis=1)
        dist = np.linalg.norm(cen - np.asarray(scene["gs_tree_centre"], np.float32), axis=1)
        free = (rad > 0.0031) & (rad < 0.299)

        def first_tri():
            scene.update_tag()
            vl.update()
            dg = bpy.context.evaluated_depsgraph_get()
            if po.name not in {o.name for o in dg.objects}:
                return None
            me = po.evaluated_get(dg).data
            t = np.array([list(me.vertices[i].co) for i in range(3)])
            return float(np.linalg.norm(t[0] - t.mean(0))), t.mean(0)

        t1 = first_tri()
        pts = {"angle_deg_median": round(float(np.degrees(np.median(2 * rad[free] / dist[free]))), 4),
               "angle_deg_spread": round(float(np.degrees(np.ptp(2 * rad[free] / dist[free]))), 5),
               "clipped_share": round(float(1 - free.mean()), 4), "rad_range": [round(float(rad.min()), 4),
                                                                              round(float(rad.max()), 4)]}
        for z in (0.3, 4.0):
            scene[POINT_SIZE] = z
            tz = first_tri()
            pts[str(z)] = dict(ratio=round(tz[0] / t1[0], 4), centre_moved=round(float(np.linalg.norm(tz[1] - t1[1])), 6))
        scene[POINT_SIZE] = 1.0
        scene[SHOW_SCENE] = False
        pts["hidden_when_off"] = first_tri() is None
        scene[SHOW_SCENE] = True
        pts["shown_when_on"] = first_tri() is not None
        out["points"] = pts
        out["points_z_mean"] = round(float(cen[:, 2].mean()), 4)
    base = geom()
    out["cam_size"] = {}
    for z in (0.3, 2.0):
        scene[CAM_SIZE] = z
        g = geom()
        out["cam_size"][str(z)] = dict(width_ratio=round(g[0] / base[0], 4), depth_ratio=round(g[2] / base[2], 4),
                                       apex_moved=round((g[1] - base[1]).length, 6))
    return out


if __name__ == "__main__":
    bl.main(run)
