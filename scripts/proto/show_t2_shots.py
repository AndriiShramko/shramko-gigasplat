# SH-T2: shots of the open «t2» window (run by `python -m gigasplat blender exec scripts/proto/show_t2_shots.py
# --work work/studio_show_t2`; ``bpy``, ``area``, ``rv3d`` and ``shot`` come from the bridge). Top, side (from his
# photo looking along his path) and close (the path start); the window is left in the top view.
import math
from pathlib import Path

import numpy as np
from mathutils import Quaternion, Vector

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
rv3d.view_perspective = "ORTHO"  # top: straight down over the plan and his path
rv3d.view_rotation = Quaternion((1.0, 0.0, 0.0, 0.0))
rv3d.view_location = Vector(c.tolist())
rv3d.view_distance = 1.1 * ext
res["top"] = shot(str(out / "t2_top.png"), None, False)
start, end = H[0], H[-1]
along = (end - start) / np.linalg.norm(end - start)
space.lens = 24.0
look(start - 1.5 * along + np.array([0.0, 0.0, 1.0]), start + 15.0 * along)  # side: from his photo along the path
res["side"] = shot(str(out / "t2_side.png"), None, False)
side = np.cross(along, [0.0, 0.0, 1.0])
look(start + 4.0 * side - 2.0 * along + np.array([0.0, 0.0, 4.0]), start + 3.0 * along)  # close: the path start
res["start"] = shot(str(out / "t2_start.png"), None, False)
print({k: {a: b for a, b in v.items() if a != "log"} for k, v in res.items()})
space.lens = lens0  # back to the top view the window opened in
rv3d.view_perspective = "ORTHO"
rv3d.view_rotation = Quaternion((1.0, 0.0, 0.0, 0.0))
rv3d.view_location = Vector(c.tolist())
rv3d.view_distance = 1.1 * ext
