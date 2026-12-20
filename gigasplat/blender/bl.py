"""Blender-side helpers of the bridge scripts; imported only inside Blender (needs ``bpy``).

Measured on Blender 5.3.1 (U15): ``wm.ply_import`` of an INRIA 3DGS PLY makes a POINTCLOUD with ``position``,
``scale`` (linear), ``rotation`` (quaternion w x y z, normalised) and ``radiance:base`` (f_dc 0..2, opacity linear);
file order is kept and no axis change is applied with ``forward_axis='Y', up_axis='Z'``. Cycles draws that point cloud
as spheres of a default radius: on the 30° test plane its Z pass hit 36 % of the pixels, so depth is rendered from one
quad per splat (the plane of its two largest axes, half-sizes 3σ) and only falls back to a voxel mesh when the import
carries no scale/rotation or the quads give no depth.
"""
from __future__ import annotations

import json
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix

SH_C0 = 0.28209479177387814
_PROP = {"FLOAT": ("value", 1), "FLOAT_VECTOR": ("vector", 3), "FLOAT4": ("vector", 4), "QUATERNION": ("value", 4),
         "FLOAT_COLOR": ("color", 4)}
_CUBE = np.array([  # 6 faces × 4 corners of a unit cube centred at 0, counter-clockwise seen from outside
    [[-1, -1, -1], [-1, 1, -1], [1, 1, -1], [1, -1, -1]], [[-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]],
    [[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1]], [[-1, 1, -1], [-1, 1, 1], [1, 1, 1], [1, 1, -1]],
    [[-1, -1, -1], [-1, -1, 1], [-1, 1, 1], [-1, 1, -1]], [[1, -1, -1], [1, 1, -1], [1, 1, 1], [1, -1, 1]],
], dtype=np.float64) * 0.5


def read_args() -> dict:
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)


def main(fn) -> None:
    args = read_args()
    t0 = time.perf_counter()
    result = fn(args)
    result.update(seconds=round(time.perf_counter() - t0, 2), blender=bpy.app.version_string)
    with open(args["result_path"], "w", encoding="utf-8") as f:
        json.dump(result, f)


def clear_scene() -> None:
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)


def collection(name: str, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def add_object(name: str, data, coll, matrix=None):
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    if matrix is not None:
        obj.matrix_world = Matrix(matrix)
    return obj


def import_ply(path, coll, name: str, axes4):
    """``wm.ply_import`` without axis change; the object matrix carries Atlas → Blender."""
    before = set(bpy.data.objects)
    bpy.ops.wm.ply_import(filepath=str(path), forward_axis="Y", up_axis="Z")
    new = [o for o in bpy.data.objects if o not in before]
    if len(new) != 1:
        raise RuntimeError(f"wm.ply_import of {path} made {len(new)} objects")
    obj = new[0]
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)
    obj.name = name
    obj.matrix_world = Matrix(axes4)
    return obj


def get_attr(data, name: str):
    a = data.attributes.get(name)
    if a is None or a.data_type not in _PROP:
        return None
    prop, k = _PROP[a.data_type]
    out = np.empty(len(a.data) * k, np.float32)
    a.data.foreach_get(prop, out)
    return out.reshape(-1, k) if k > 1 else out


def set_attr(data, name: str, kind: str, domain: str, values):
    if data.attributes.get(name) is not None:
        data.attributes.remove(data.attributes[name])
    a = data.attributes.new(name, kind, domain)
    a.data.foreach_set(_PROP[kind][0], np.ascontiguousarray(values, dtype=np.float32).ravel())
    return a


def splat_arrays(obj):
    """pos, scale (linear), rot (w x y z), rgb (display, clip(0.5 + C0·f_dc)), opacity; None when the import is not a
    3DGS point cloud."""
    if obj.type != "POINTCLOUD":
        return None
    d = obj.data
    pos, sc, rot, rad = (get_attr(d, n) for n in ("position", "scale", "rotation", "radiance:base"))
    if pos is None or sc is None or rot is None or rad is None:
        return None
    return {"pos": pos.astype(np.float64), "scale": sc.astype(np.float64), "rot": rot.astype(np.float64),
            "rgb": np.clip(0.5 + SH_C0 * rad[:, :3].astype(np.float64), 0.0, 1.0), "opacity": rad[:, 3].astype(np.float64)}


def positions(obj) -> np.ndarray:
    if obj.type == "POINTCLOUD":
        return get_attr(obj.data, "position").astype(np.float64)
    if obj.type == "MESH":
        co = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.vertices.foreach_get("co", co)
        return co.reshape(-1, 3).astype(np.float64)
    raise RuntimeError(f"cannot read positions of a {obj.type}")


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def quat_matrices(q) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    w, x, y, z = q.T
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], 1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], 1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1)], 1)


def quads_mesh(name: str, corners, face_rgb):
    """Mesh of quads from (n, 4, 3) corners; face colour attribute ``col`` (linear RGBA) from display RGB."""
    corners = np.asarray(corners, dtype=np.float64).reshape(-1, 4, 3)
    n = len(corners)
    me = bpy.data.meshes.new(name)
    me.vertices.add(4 * n)
    me.vertices.foreach_set("co", corners.astype(np.float32).ravel())
    me.loops.add(4 * n)
    me.loops.foreach_set("vertex_index", np.arange(4 * n, dtype=np.int32))
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, 4 * n, 4, dtype=np.int32))
    me.update()
    rgba = np.ones((n, 4))
    rgba[:, :3] = srgb_to_linear(np.broadcast_to(face_rgb, (n, 3)))
    set_attr(me, "col", "FLOAT_COLOR", "FACE", rgba)
    return me


def splat_quads(name: str, pos, scale, rot, rgb):
    """One quad per splat spanning its two largest axes with half-sizes 3σ (the numpy oracle's disc radius)."""
    R = quat_matrices(rot)
    order = np.argsort(-scale, axis=1, kind="stable")
    idx = np.arange(len(pos))
    i0, i1 = order[:, 0], order[:, 1]
    a = R[idx, :, i0] * (3.0 * scale[idx, i0])[:, None]
    b = R[idx, :, i1] * (3.0 * scale[idx, i1])[:, None]
    corners = np.stack([pos - a - b, pos + a - b, pos + a + b, pos - a + b], axis=1)
    return quads_mesh(name, corners, rgb)


def voxel_cubes(name: str, pos, v: float, rgb=(0.5, 0.5, 0.5)):
    """Cubes of edge ``v`` on the occupied cells of a grid from the origin (spec §7 fallback, U15)."""
    keys = np.unique(np.floor(np.asarray(pos) / v).astype(np.int64), axis=0)
    centres = (keys + 0.5) * v
    corners = centres[:, None, None, :] + v * _CUBE[None]
    return quads_mesh(name, corners.reshape(-1, 4, 3), rgb), len(keys)


def octahedra(name: str, pos, r: float, rgb):
    """A small octahedron (8 faces, triangles as degenerate quads) per point: marker points with a face colour. Point
    clouds draw no ``col`` attribute in Cycles 5.3.1 (the Attribute node gave black), meshes do."""
    e = np.eye(3) * r
    tris = [[sx * e[0], sy * e[1], sz * e[2], sz * e[2]] for sx in (1, -1) for sy in (1, -1) for sz in (1, -1)]
    corners = np.asarray(pos, dtype=np.float64)[:, None, None, :] + np.array(tris)[None]
    face_rgb = np.repeat(np.broadcast_to(np.asarray(rgb, dtype=np.float64), (len(pos), 3)), 8, axis=0)
    return quads_mesh(name, corners.reshape(-1, 4, 3), face_rgb)


def emission_material(name: str, attr: str | None = "col", rgb=None, strength: float = 1.0):
    """Emission from the geometry attribute ``attr`` (linear) or a constant display ``rgb``."""
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em.inputs["Strength"].default_value = strength
    if rgb is not None:
        em.inputs["Color"].default_value = (*srgb_to_linear(rgb).tolist(), 1.0)
    else:
        at = nt.nodes.new("ShaderNodeAttribute")
        at.attribute_name = attr
        nt.links.new(at.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def camera(d: dict, coll):
    cd = bpy.data.cameras.new(d["id"])
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = d["sensor_mm"]
    cd.lens = d["lens_mm"]
    cd.shift_x, cd.shift_y = d["shift_x"], d["shift_y"]
    cd.clip_start, cd.clip_end = 0.01, 10000.0
    obj = add_object(d["id"], cd, coll, d["matrix"])
    obj["gigasplat_level"] = d["level"]
    obj["gigasplat_size"] = [d["width"], d["height"]]
    return obj


def black_world(scene) -> None:
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.color = (0.0, 0.0, 0.0)
    if scene.world.node_tree is not None:
        for n in scene.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                n.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
                n.inputs["Strength"].default_value = 0.0


def cycles_depth(scene) -> None:
    """Cycles CPU, one sample at the pixel centre (filter 0.01 px), Z pass, multilayer EXR float32."""
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "CPU"
    c.samples = 1
    c.use_adaptive_sampling = False
    c.use_denoising = False
    c.filter_width = 0.01
    c.max_bounces = 0
    scene.render.film_transparent = True
    scene.render.use_persistent_data = True
    scene.view_layers[0].use_pass_z = True
    s = scene.render.image_settings
    s.media_type = "MULTI_LAYER_IMAGE"
    s.file_format = "OPEN_EXR_MULTILAYER"
    s.color_depth = "32"
    s.exr_codec = "ZIP"


def png_output(scene, engine: str, samples: int = 1) -> None:
    """``BLENDER_EEVEE`` or ``CYCLES`` to an 8-bit RGB PNG, Standard view transform, black background."""
    scene.render.engine = engine
    if engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = samples
        scene.cycles.use_adaptive_sampling = False
        scene.cycles.use_denoising = False
        scene.cycles.max_bounces = 0
    else:
        scene.eevee.taa_render_samples = samples
    scene.render.film_transparent = False
    black_world(scene)
    scene.view_settings.view_transform = "Standard"
    s = scene.render.image_settings
    s.media_type = "IMAGE"
    s.file_format = "PNG"
    s.color_mode = "RGB"
    s.color_depth = "8"


def render(scene, cam_obj, width: int, height: int, path) -> None:
    scene.camera = cam_obj
    scene.render.resolution_x, scene.render.resolution_y = int(width), int(height)
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1.0
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
