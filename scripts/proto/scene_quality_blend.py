"""Inside Blender (background) for scene_quality_study.py: build one way of showing the scene, render the study views
with Workbench (flat light, attribute colour), save the .blend. Args: one JSON file path after ``--``.

modes: ``discs`` (mesh of 1-sigma ellipse polygons from discs.npz), ``tri`` (the builder's tree.blend given on the
command line: everything but the scene points removed), ``points`` (Blender's own PLY import as a point cloud, radius
from the splat scales), ``reopen`` (the saved study blend given on the command line: render only).
"""
import json
import math
import sys
import time

T_START = time.time()

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix  # noqa: E402

A = json.loads(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8").read())
OUT = {"t_script_start": T_START}


def say(**kw):
    OUT.update(kw)
    print("STUDY " + json.dumps(OUT), flush=True)


def ngon_mesh(name, verts, k, rgb):
    """(n, k, 3) polygon corners, (n, 3) uint8 sRGB -> mesh of n k-gons with an active POINT byte colour ``col``."""
    n = len(verts)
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
    me.color_attributes.active_color = ca
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    return me


def render(views, prefix, res):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type = "FLAT", "VERTEX"  # Blender 5: attribute colour is VERTEX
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
if mode == "discs":
    with np.load(A["data"]) as z:
        verts, rgb = z["verts"], z["rgb"]
    me = ngon_mesh("discs", verts, verts.shape[1], rgb)
    obj = bpy.data.objects.new("discs", me)
    bpy.context.scene.collection.objects.link(obj)
    say(n=int(len(rgb)), verts=int(verts.shape[0] * verts.shape[1]))
    del verts, rgb
elif mode == "tri":
    keep = A["keep"]
    for o in list(bpy.data.objects):
        if o.name != keep:
            bpy.data.objects.remove(o)
    say(n=len(bpy.data.objects[keep].data.polygons))
elif mode == "points":
    before = set(bpy.data.objects)
    bpy.ops.wm.ply_import(filepath=A["ply"], forward_axis="Y", up_axis="Z")
    obj = next(o for o in bpy.data.objects if o not in before)
    obj.matrix_world = Matrix(A["ply_to_blender"])
    d = obj.data
    say(type=obj.type, attrs=sorted(a.name for a in d.attributes))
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
    try:
        d.color_attributes.active_color = ca
    except AttributeError:
        pass
    say(n=n, radius_median=round(float(np.median(rad)), 4))
OUT["build_s"] = round(time.time() - t0, 2)
OUT["render_s"] = render(A["views"], A["prefix"], A["res"])
if mode != "reopen":
    t = time.time()
    bpy.ops.wm.save_as_mainfile(filepath=A["blend"], compress=False)
    OUT["save_s"] = round(time.time() - t, 2)
say(done=True)
