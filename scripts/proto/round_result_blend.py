"""Inside Blender (run headless by growth_round1.py result-blend through gigasplat.blender.run.run_script, under the
memory guard): the result of growth rounds 1..N on the maze walk as one light .blend for the Studio window.

Collections: ``Проход`` (his walk points in their real colours, his path, his 17 cameras, small), then per round
``Раунд N принят`` and ``Раунд N выброшен`` (each returned view as a camera, a marker and its returned depth as points
in the real image colours; dropped views tinted red, object names ending «выброшен»).

Points are camera-facing triangles built in numpy outside Blender (one face, three vertices per point) with a POINT
colour attribute: the Solid view with colour type VERTEX and flat light shows the image colours; point clouds and loose
vertices show no colour there.

S13f: ``planned`` adds the next round's planned cameras (not sent yet) in ``Раунд N план, не отправлен``, each a camera
and a marker in the round's colour; the scene camera is then the first planned one."""
from __future__ import annotations

import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gigasplat.blender import bl  # noqa: E402


def cam(name, c2w, lens_mm, coll, size):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.lens = lens_mm
    cd.clip_start, cd.clip_end = 0.05, 2000.0
    cd.display_size = size
    return bl.add_object(name, cd, coll, c2w)


def tri_mesh(name, tri, rgb):
    """(n, 3, 3) triangle corners, (n, 3) display RGB bytes -> mesh with an active POINT colour ``col``."""
    tri = np.ascontiguousarray(tri, dtype=np.float32).reshape(-1, 3, 3)
    n = len(tri)
    me = bpy.data.meshes.new(name)
    me.vertices.add(3 * n)
    me.vertices.foreach_set("co", tri.ravel())
    me.loops.add(3 * n)
    me.loops.foreach_set("vertex_index", np.arange(3 * n, dtype=np.int32))
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * n, 3, dtype=np.int32))
    me.update()
    rgba = np.ones((n, 4), np.float32)
    rgba[:, :3] = bl.srgb_to_linear(np.asarray(rgb, dtype=np.float64) / 255.0)
    ca = me.color_attributes.new("col", "FLOAT_COLOR", "POINT")
    ca.data.foreach_set("color", np.repeat(rgba, 3, axis=0).ravel())
    me.color_attributes.active_color = ca
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    return me


def marker(name, pos, r, rgb, coll):
    me = bl.octahedra(name, np.asarray(pos, dtype=np.float64)[None], r, np.asarray(rgb, dtype=np.float64) / 255.0)
    face = np.empty(len(me.polygons) * 4, dtype=np.float32)
    me.attributes["col"].data.foreach_get("color", face)
    ca = me.color_attributes.new("col_corner", "FLOAT_COLOR", "CORNER")
    ca.data.foreach_set("color", np.repeat(face.reshape(-1, 4), 4, axis=0).ravel())
    me.color_attributes.active_color = ca
    return bl.add_object(name, me, coll)


def run(args: dict) -> dict:
    bl.clear_scene()
    n_pts = 0
    walk = bl.collection("Проход")
    d = np.load(args["walk"])
    bl.add_object("Проход точки", tri_mesh("Проход точки", d["tri"], d["rgb"]), walk)
    n_pts += len(d["rgb"])
    path = np.asarray(args["path"], dtype=np.float64)
    pm = bpy.data.meshes.new("Проход путь")
    pm.from_pydata(path.tolist(), [(i, i + 1) for i in range(len(path) - 1)], [])
    bl.add_object("Проход путь", pm, walk)
    for t in args["trunk"]:
        cam(t["name"], t["c2w"], args["lens_mm"], walk, 0.6)
    first = None
    for rnd in args["rounds"]:
        colls = {True: bl.collection(f"Раунд {rnd['n']} принят"), False: bl.collection(f"Раунд {rnd['n']} выброшен")}
        colls[True].color_tag, colls[False].color_tag = "COLOR_05", "COLOR_01"
        for v in rnd["views"]:
            tail = "" if v["kept"] else " выброшен"
            c = colls[v["kept"]]
            o = cam(f"{v['name']} камера{tail}", v["c2w"], args["lens_mm"], c, 1.5)
            first = first or o
            marker(f"{v['name']} метка{tail}", np.asarray(v["c2w"])[:3, 3], 0.6, v["marker_rgb"], c)
            p = np.load(v["points"])
            if len(p["rgb"]):  # a view without valid depth gets its camera and marker only
                bl.add_object(f"{v['name']} точки{tail}", tri_mesh(f"{v['name']} точки{tail}", p["tri"], p["rgb"]), c)
            n_pts += len(p["rgb"])
    pl = args.get("planned")
    n_planned = 0
    if pl:
        c = bl.collection(f"Раунд {pl['n']} план, не отправлен")
        c.color_tag = "COLOR_04"
        first = None
        for v in pl["views"]:
            o = cam(f"{v['name']} камера план", v["c2w"], args["lens_mm"], c, 1.5)
            first = first or o
            marker(f"{v['name']} метка план", np.asarray(v["c2w"])[:3, 3], 0.6, v["marker_rgb"], c)
            n_planned += 1
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    if first is not None:
        scene.camera = first
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    set_view(space, args["view"])
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    return {"blend": args["blend"], "points": int(n_pts), "planned": n_planned,
            "cameras": len(args["trunk"]) + sum(len(r["views"]) for r in args["rounds"]) + n_planned}


def set_view(space, view):
    """Solid, the POINT colours, flat light; from above at an angle onto the scene centre."""
    import mathutils

    space.shading.type = "SOLID"
    space.shading.color_type = "VERTEX"
    space.shading.light = "FLAT"
    space.clip_start, space.clip_end = 0.1, 5000.0
    space.overlay.show_floor = False
    space.overlay.show_axis_x = space.overlay.show_axis_y = False
    r3 = space.region_3d
    if r3 is not None:
        r3.view_perspective = "PERSP"
        r3.view_location = view["centre"]
        r3.view_distance = view["distance"]
        r3.view_rotation = mathutils.Euler(view["euler"], "XYZ").to_quaternion()


if __name__ == "__main__":
    bl.main(run)
