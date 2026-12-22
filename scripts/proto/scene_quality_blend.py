"""Inside Blender (background) for the scene display study: build one way of showing the scene, render the study views,
save the .blend. Args: one JSON file path after ``--``.

Try 1 rendered (a) and (d) flat light grey (231 = Workbench's default 0.8) because the factory startup's default Cube
(2 m, grey material) sat at the origin, where every study camera was: the camera saw the inside of the cube. Build
modes now start from an empty scene.

modes: ``discs`` (growth_tree_blend.disc_mesh from a scene_discs npz: k-gons, colour attribute and atlas; Workbench
Solid, colour type TEXTURE as in the Studio), ``fan`` (same discs as triangle fans, alpha = opacity at the centre ->
0 at the rim, EEVEE), ``tri`` (the builder's tree.blend: everything but the scene points removed), ``points``
(Blender's own PLY import as a point cloud, radius from the splat scales, colour type VERTEX), ``reopen`` (the saved
study blend: render only). ``frame``: 4x4 put on the scene object (the display rotation).
"""
import json
import math
import sys
import time
from pathlib import Path

T_START = time.time()

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix  # noqa: E402

HERE = Path(__file__).resolve().parent
for _p in (str(HERE.parents[1]), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

A = json.loads(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8").read())
OUT = {"t_script_start": T_START}


def say(**kw):
    OUT.update(kw)
    print("STUDY " + json.dumps(OUT), flush=True)


def empty_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)


def set_engine(sc, name):
    """The engine enum is dynamic (empty through bl_rna in background): try the name, then its 4.2-4.x spelling."""
    for n in (name, name + "_NEXT"):
        try:
            sc.render.engine = n
            return
        except TypeError:
            pass
    raise ValueError(f"no render engine {name}")


def fan_mesh(name, verts, rgb, op):
    """(n, k, 3) rim at 2 sigma -> n fans of k triangles around the centre; corner colour ``col`` and corner alpha
    ``alpha`` (opacity at the centre, 0 at the rim): a rough Gaussian footprint for EEVEE."""
    n, k = verts.shape[:2]
    cen = verts.mean(1)
    V = np.concatenate([cen[:, None], 2.0 * verts - cen[:, None]], 1).reshape(-1, 3)  # 1 sigma -> 2 sigma rim
    j = np.arange(k)
    tri = np.stack([np.zeros(k, int), 1 + j, 1 + (j + 1) % k], 1)                      # (k, 3) local
    F = (tri[None] + (k + 1) * np.arange(n)[:, None, None]).reshape(-1)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(len(F))
    me.loops.foreach_set("vertex_index", F.astype(np.int32))
    me.polygons.add(n * k)
    me.polygons.foreach_set("loop_start", np.arange(0, len(F), 3, dtype=np.int32))
    me.update(calc_edges=True)
    ca = me.color_attributes.new("col", "BYTE_COLOR", "POINT")
    rgba = np.ones((n, 4), np.float32)
    rgba[:, :3] = np.asarray(rgb, np.float32) / 255.0
    ca.data.foreach_set("color_srgb", np.repeat(rgba, k + 1, 0).ravel())
    al = me.attributes.new("alpha", "FLOAT", "POINT")
    a = np.zeros((n, k + 1), np.float32)
    a[:, 0] = op
    al.data.foreach_set("value", a.ravel())
    me.color_attributes.active_color = ca
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out, em, tr, mix = (nt.nodes.new(t) for t in ("ShaderNodeOutputMaterial", "ShaderNodeEmission",
                                                  "ShaderNodeBsdfTransparent", "ShaderNodeMixShader"))
    ac, aa = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeAttribute")
    ac.attribute_name, aa.attribute_name = "col", "alpha"
    nt.links.new(ac.outputs["Color"], em.inputs["Color"])
    nt.links.new(aa.outputs["Fac"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    me.materials.append(mat)
    return me


def render(views, prefix, res, engine, color_type):
    sc = bpy.context.scene
    set_engine(sc, engine)
    if sc.render.engine == "BLENDER_WORKBENCH":
        sh = sc.display.shading
        sh.light, sh.color_type = "FLAT", color_type
    else:
        sc.eevee.taa_render_samples = 32
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("study")
    sc.world.color = (0.02, 0.02, 0.02)
    cam = bpy.data.objects.get("study_cam")
    if cam is None:
        cam = bpy.data.objects.new("study_cam", bpy.data.cameras.new("study_cam"))
        sc.collection.objects.link(cam)
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.clip_start, cam.data.clip_end = 0.05, 2000.0
    sc.camera = cam
    times = {}
    for v in views:
        cam.matrix_world = Matrix(v["c2w"])
        cam.data.angle = math.radians(v["fov"])
        sc.render.filepath = f"{prefix}_{v['id']}.png"
        t = time.time()
        bpy.ops.render.render(write_still=True)
        times[v["id"]] = round(time.time() - t, 2)
    return times


mode = A["mode"]
t0 = time.time()
frame = Matrix(A["frame"]) if A.get("frame") else Matrix.Identity(4)
if mode in ("discs", "fan"):
    empty_scene()
    with np.load(A["data"]) as z:
        verts, rgb = z["verts"], z["rgb"]
        op = z["op"] if "op" in z.files else np.ones(len(rgb), np.float32)
    if mode == "discs":
        from growth_tree_blend import colour_atlas, disc_mesh, image_mat

        me = disc_mesh("discs", verts, rgb)
        me.materials.append(image_mat("discs", colour_atlas(me, rgb, k=verts.shape[1])))
    else:
        me = fan_mesh("fan", verts, rgb, op)
    obj = bpy.data.objects.new(mode, me)
    obj.matrix_world = frame
    bpy.context.scene.collection.objects.link(obj)
    say(n=int(len(rgb)), verts=len(me.vertices), active_color=me.color_attributes.active_color.name)
    del verts, rgb
elif mode == "tri":
    keep = A["keep"]
    for o in list(bpy.data.objects):
        if o.name != keep:
            bpy.data.objects.remove(o)
    obj = bpy.data.objects[keep]
    flipped = bool(bpy.context.scene.get("gs_flip_up", False))
    if not flipped:
        obj.matrix_world = frame @ obj.matrix_world
    say(n=len(obj.data.polygons), built_flipped=flipped)
elif mode == "points":
    empty_scene()
    before = set(bpy.data.objects)
    bpy.ops.wm.ply_import(filepath=A["ply"], forward_axis="Y", up_axis="Z")
    obj = next(o for o in bpy.data.objects if o not in before)
    obj.matrix_world = frame @ Matrix(A["ply_to_blender"])
    d = obj.data
    n = len(d.attributes["position"].data)
    sc_ = np.empty(n * 3, np.float32)
    d.attributes["scale"].data.foreach_get("vector", sc_)
    s = np.sort(sc_.reshape(-1, 3), 1)
    rad = np.sqrt(s[:, 1] * s[:, 2]).astype(np.float32)  # 1 sigma, geometric mean of the two largest axes
    if "radius" not in d.attributes:
        d.attributes.new("radius", "FLOAT", "POINT")
    d.attributes["radius"].data.foreach_set("value", rad)
    rb = np.empty(n * 4, np.float32)
    d.attributes["radiance:base"].data.foreach_get("color" if d.attributes["radiance:base"].data_type.endswith("COLOR")
                                                   else "vector", rb)
    rb = rb.reshape(-1, 4)
    ca = d.attributes.new("col", "FLOAT_COLOR", "POINT")
    lin = np.clip(0.5 + 0.28209479 * rb[:, :3], 0, 1)
    lin = np.where(lin <= 0.04045, lin / 12.92, ((lin + 0.055) / 1.055) ** 2.4)
    rgba = np.ones((n, 4), np.float32)
    rgba[:, :3] = lin
    ca.data.foreach_set("color", rgba.ravel())
    act = None
    try:
        d.color_attributes.active_color = ca
        act = d.color_attributes.active_color.name
    except (AttributeError, TypeError) as e:
        act = f"failed: {e}"
    say(type=obj.type, n=n, active_color=act, radius_median=round(float(np.median(rad)), 4))
OUT["build_s"] = round(time.time() - t0, 2)
OUT["render_s"] = render(A["views"], A["prefix"], A["res"], A.get("engine", "BLENDER_WORKBENCH"),
                         A.get("color_type", "TEXTURE"))
if mode != "reopen":
    t = time.time()
    bpy.ops.wm.save_as_mainfile(filepath=A["blend"], compress=False)
    OUT["save_s"] = round(time.time() - t, 2)
say(done=True)
