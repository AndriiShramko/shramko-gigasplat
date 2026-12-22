# SH-T2d (plan_i): shots of the open «t2» window: whole path (top), the outside-in sphere at the photo, the end sphere,
# the side view. Run by `python -m gigasplat blender exec scripts/proto/show_t2d_shots.py --work work/studio_show_t2`;
# ``bpy``, ``area``, ``rv3d`` and ``shot`` come from the bridge. The window is left in the top view.
import json
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

out = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\t2")
PLAN = Path(r"C:\dev\gigasplat-wt\walk-plan\work\t2\plan_i")
tree = json.loads((PLAN / "tree.json").read_text(encoding="utf-8"))
reqs = json.loads((PLAN / "requests.json").read_text(encoding="utf-8"))
reqs = reqs["requests"] if isinstance(reqs, dict) else reqs
vs = {v["id"]: v for v in tree["views"]}


def pos(q):
    return np.array([np.asarray(vs[i if isinstance(i, str) else i["id"]]["c2w"], float)[:3, 3] for i in q["views"]])


R1, R4 = pos(reqs[0]), pos(reqs[3])
photo = np.asarray(tree["photo_pose"]["c2w"], float)[:3, 3]
his = sorted((o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Путь Андрея") and o.visible_get()),
             key=lambda o: o.name)
H = np.array([list(o.matrix_world.translation) for o in his], float)
start, end = H[0], H[-1]
along = (end - start) / np.linalg.norm(end - start)
sc = bpy.context.scene
space = area.spaces.active


def look(eye, target):
    eye, target = Vector(eye), Vector(target)
    rv3d.view_perspective = "PERSP"
    rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = (target - eye).length


def sphere_shot(P, ctr, name, k=3.6, lens=28.0, shift=0.12):
    space.lens = lens
    rad = float(np.linalg.norm(P - ctr, axis=1).max())
    side = np.cross(along, [0.0, 0.0, 1.0])
    eye = ctr + k * rad * (0.25 * along + 0.9 * side) + np.array([0.0, 0.0, 1.0 * rad])
    look(eye, ctr)
    v = (Vector(ctr) - Vector(eye)).normalized()
    rt = v.cross(Vector((0, 0, 1))).normalized()
    rv3d.view_location = Vector(ctr) + shift * rv3d.view_distance * rt
    print(name, "n", len(P), "radius", round(rad, 2), "centre", ctr.round(2).tolist())
    return shot(str(out / name), None, False)


res = {}
top = json.loads(sc["gs_view"])
rv3d.view_perspective = "PERSP"
rv3d.view_rotation = Euler(top["euler"], "XYZ").to_quaternion()
rv3d.view_location = Vector(top["centre"])
rv3d.view_distance = top["distance"]
res["top"] = shot(str(out / "t2i_top.png"), None, False)

d1 = np.linalg.norm(R1 - photo, axis=1)
print("req1 dist to photo", np.sort(d1).round(2).tolist())
S = R1[d1 < 3.4]
res["start"] = sphere_shot(S, photo, "t2i_start.png", k=3.3, lens=30.0, shift=0.0)

d4 = np.linalg.norm(R4 - R4[-1], axis=1)
print("req4 dist to last", np.sort(d4).round(2).tolist())
E = R4[np.argsort(d4)[:20]]
ce = E.mean(0)
res["end"] = sphere_shot(E, ce, "t2i_end.png", k=3.0, lens=30.0, shift=0.1)

space.lens = 24.0
eye = start - 9.0 * along + np.array([0.0, 0.0, 3.0])
look(eye, start + 12.0 * along)
res["side"] = shot(str(out / "t2i_side.png"), None, False)

space.lens = 50.0
rv3d.view_perspective = "PERSP"
rv3d.view_rotation = Euler(top["euler"], "XYZ").to_quaternion()
rv3d.view_location = Vector(top["centre"])
rv3d.view_distance = top["distance"]
print(json.dumps(res, default=str)[:300])
