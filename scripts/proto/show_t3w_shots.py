# SH-T3w: shot of the open «t2» window from above the start of his path (his cloud and cameras only; the plan's layers
# are hidden for the shot and restored after). Run by `python -m gigasplat blender exec scripts/proto/show_t3w_shots.py
# --work work/studio_show_t2`; ``bpy``, ``area``, ``rv3d`` and ``shot`` come from the bridge.
import json
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

out = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\t2")
sc = bpy.context.scene
vl = bpy.context.view_layer
his = sorted((o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Путь Андрея")),
             key=lambda o: o.name)
H = np.array([list(o.matrix_world.translation) for o in his], float)
keep = ("Сцена", "Путь Андрея", "Фото Андрея")
was = {lc.name: lc.hide_viewport for lc in vl.layer_collection.children}
for lc in vl.layer_collection.children:
    lc.hide_viewport = not lc.name.startswith(keep)
print("shown", [lc.name for lc in vl.layer_collection.children if not lc.hide_viewport])
space = area.spaces.active
lens0, view0 = space.lens, (rv3d.view_location.copy(), rv3d.view_rotation.copy(), rv3d.view_distance,
                            rv3d.view_perspective)
top = json.loads(sc["gs_view"])
ctr = H[:4].mean(0)
rv3d.view_perspective = "PERSP"
space.lens = 35.0
rv3d.view_rotation = Euler((0.0, 0.0, top["euler"][2])).to_quaternion()
rv3d.view_distance = float(max(12.0, 2.6 * np.linalg.norm(H[3] - H[0])))
along = (H[3] - H[0]) / np.linalg.norm(H[3] - H[0])
rv3d.view_location = Vector(ctr + 0.22 * rv3d.view_distance * along)   # the start left of the sidebar
print("his 000-003", H[:4].round(2).tolist(), "distance", round(rv3d.view_distance, 2))
res = {"start": shot(str(out / "t2w_start.png"), None, False)}
for lc in vl.layer_collection.children:
    lc.hide_viewport = was[lc.name]
space.lens = lens0
rv3d.view_location, rv3d.view_rotation, rv3d.view_distance, rv3d.view_perspective = view0
print("restored", all(lc.hide_viewport == was[lc.name] for lc in vl.layer_collection.children), res)
