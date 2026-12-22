# SH-T2c (plan_g):  shots of the open «t2» window (run by `python -m gigasplat blender exec scripts/proto/show_t2_shots.py
# --work work/studio_show_t2`; ``bpy``, ``area``, ``rv3d`` and ``shot`` come from the bridge). Top, side (from his
# photo looking along his path) and close (the path start); the window is left in the top view.
import json
import math
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

out = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\t2")
out.mkdir(parents=True, exist_ok=True)
sc = bpy.context.scene
vl = bpy.context.view_layer
plan = [o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("#") and o.visible_get()]
his = sorted((o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Путь Андрея")
              and o.visible_get()), key=lambda o: o.name)
P = np.array([list(o.matrix_world.translation) for o in plan + his], float)
H = np.array([list(o.matrix_world.translation) for o in his], float)
lo, hi = P.min(0), P.max(0)
c = (lo + hi) / 2
ext = float(max(np.ptp(P[:, :2], 0).max(), 4.0))
print("plan cams", len(plan), "his cams", len(his), "lo", lo.round(1).tolist(), "hi", hi.round(1).tolist())
print("eye", {lc.name: (not lc.hide_viewport) for lc in vl.layer_collection.children})
print("slider", sc.get("gs_step"), "of", sc.get("gs_n"), "colour", sc.get("gs_colour"),
      "enum", getattr(sc, "gs_colour_mode", None))
space = area.spaces.active
lens0 = space.lens


def look(eye, target):
    eye, target = Vector(eye), Vector(target)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = (target - eye).length


res = {}
top = json.loads(sc["gs_view"])  # SH-T2b: the window's own top view (along his path, start left)


def to_top():
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = Euler(top["euler"], "XYZ").to_quaternion()
    rv3d.view_location = Vector(top["centre"])
    rv3d.view_distance = top["distance"]


to_top()
res["top"] = shot(str(out / "t2g_top.png"), None, False)
start, end = H[0], H[-1]
along = (end - start) / np.linalg.norm(end - start)
space.lens = 24.0
look(start - 1.5 * along + np.array([0.0, 0.0, 1.0]), start + 15.0 * along)  # side: from his photo along the path
res["side"] = shot(str(out / "t2g_side.png"), None, False)
sph = np.array([list(o.matrix_world.translation) for o in plan if np.linalg.norm(o.matrix_world.translation - Vector(start)) < 4.6])
dd = np.sort(np.linalg.norm(sph - start, axis=1))
print("dists", dd.round(2).tolist())
sph = sph[np.linalg.norm(sph - start, axis=1) < 2.5]
rad = float(np.linalg.norm(sph - start, axis=1).max())
print("sphere cams", len(sph), "radius", round(rad, 2))
side = np.cross(along, [0.0, 0.0, 1.0])
space.lens = 28.0
ctr = sph.mean(0)
print("sphere centre", ctr.round(2).tolist(), "photo", np.round(start, 2).tolist())
eye = ctr + 4.6 * rad * (0.25 * along + 0.9 * side) + np.array([0.0, 0.0, 1.1 * rad])
look(eye, ctr)
v = (Vector(ctr) - Vector(eye)).normalized()
rt = v.cross(Vector((0, 0, 1))).normalized()
rv3d.view_location = Vector(ctr) + 0.14 * rv3d.view_distance * rt
res["start"] = shot(str(out / "t2g_start.png"), None, False)
