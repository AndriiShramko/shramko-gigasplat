"""Inside Blender (run by growth_round1.py blend through gigasplat.blender.run.run_script, under the memory guard):
a light .blend of the maze walk with round 1 planned. Walk points as small octahedra coloured by the frames (meshes
show the ``col`` attribute in Solid view; point clouds and loose vertices do not), the walk path as edges, his 17
frames as cameras 000..016, and the round-1 cameras R1-1..R1-4 with a marker in their sending-order colour."""
from __future__ import annotations

import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gigasplat.blender import bl  # noqa: E402


def cam(name, c2w, lens_mm, coll, size=1.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.lens = lens_mm
    cd.clip_start, cd.clip_end = 0.05, 2000.0
    cd.display_size = size
    return bl.add_object(name, cd, coll, c2w)


def activate_col(me):
    """The Solid view shows a POINT or CORNER colour attribute, not a FACE one: copy ``col`` to the corners."""
    face = np.empty(len(me.polygons) * 4, dtype=np.float32)
    me.attributes["col"].data.foreach_get("color", face)
    corner = np.repeat(face.reshape(-1, 4), 4, axis=0)  # every face owns its 4 loops in order (quads_mesh)
    ca = me.color_attributes.new("col_corner", "FLOAT_COLOR", "CORNER")
    ca.data.foreach_set("color", corner.ravel())
    me.color_attributes.active_color = ca
    me.color_attributes.render_color_index = me.color_attributes.active_color_index


def run(args: dict) -> dict:
    bl.clear_scene()
    d = np.load(args["points"])
    pos, rgb = d["pos"].astype(np.float64), d["rgb"].astype(np.float64) / 255.0
    walk = bl.collection("walk points")
    me = bl.octahedra("walk points", pos, 0.12, rgb)
    bl.add_object("walk points", me, walk)
    activate_col(me)
    path = np.asarray(args["path"], dtype=np.float64)
    pm = bpy.data.meshes.new("walk path")
    pm.from_pydata(path.tolist(), [(i, i + 1) for i in range(len(path) - 1)], [])
    pcol = bl.collection("walk path and frames")
    bl.add_object("walk path", pm, pcol)
    for t in args["trunk"]:
        cam(t["name"], t["c2w"], args["lens_mm"], pcol, 0.8)
    r1 = bl.collection("round 1 (planned)")
    r1.color_tag = "COLOR_05"
    for c in args["cams"]:
        cam(c["name"], c["c2w"], args["lens_mm"], r1, 2.0)
        mk = bl.octahedra(f"{c['name']} marker", np.asarray(c["c2w"])[:3, 3][None], 1.0, c["rgb"])
        bl.add_object(f"{c['name']} marker", mk, r1)
        activate_col(mk)
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.camera = bpy.data.objects[args["cams"][0]["name"]]
    centre = path.mean(0)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.shading.type = "SOLID"
                    space.shading.color_type = "VERTEX"  # the active colour attribute
                    space.clip_end = 5000.0
                    r3 = space.region_3d
                    if r3 is not None:
                        r3.view_location = centre.tolist()
                        r3.view_distance = float(np.ptp(path, 0).max() * 1.6 + 30)
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    return {"blend": args["blend"], "points": int(len(pos)), "cameras": len(args["cams"]) + len(args["trunk"])}


if __name__ == "__main__":
    bl.main(run)
