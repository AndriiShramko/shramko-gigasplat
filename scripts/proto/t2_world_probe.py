"""Inventory of a show blend (background Blender, read-only on a copy): every object, its kind, size, place, custom
properties, and the world-space vertices of the big point meshes (npz) for the alignment check.

    blender -b <copy.blend> --python scripts/proto/t2_world_probe.py -- <out_dir>

Writes <out_dir>/objects.json and <out_dir>/mesh_<i>.npz (V world xyz float32, plus the colour attribute if any)
for meshes with more than 20,000 vertices. Never saves the blend.
"""
import json
import pathlib
import sys

import bpy
import numpy as np

out = pathlib.Path(sys.argv[sys.argv.index("--") + 1])
out.mkdir(parents=True, exist_ok=True)
rows = []
for i, ob in enumerate(bpy.data.objects):
    r = dict(i=i, name=ob.name, type=ob.type, parent=ob.parent.name if ob.parent else None,
             collections=[c.name for c in ob.users_collection], hide_viewport=bool(ob.hide_viewport),
             hide_get=bool(ob.hide_get()) if ob.name in bpy.context.view_layer.objects else None,
             matrix_world=[list(map(float, row)) for row in ob.matrix_world],
             props={k: str(ob[k])[:200] for k in ob.keys() if not k.startswith("_")})
    if ob.type == "CAMERA":
        r["lens_angle_deg"] = float(np.degrees(ob.data.angle))
        r["sensor_fit"] = ob.data.sensor_fit
    if ob.type == "MESH":
        me = ob.data
        r["verts"] = len(me.vertices)
        r["mesh_props"] = {k: str(me[k])[:200] for k in me.keys() if not k.startswith("_")}
        r["attributes"] = [a.name for a in me.attributes]
        if len(me.vertices) > 20000:
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            M = np.array(ob.matrix_world, float)
            V = (co @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
            np.savez_compressed(out / f"mesh_{i}.npz", V=V)
            r["dump"] = f"mesh_{i}.npz"
    rows.append(r)
scn = [dict(name=s.name, objects=len(s.objects), props={k: str(s[k])[:300] for k in s.keys() if not k.startswith("_")})
       for s in bpy.data.scenes]
(out / "objects.json").write_text(json.dumps(dict(scenes=scn, objects=rows), indent=1, ensure_ascii=False),
                                  encoding="utf-8")
print("PROBE_OK", len(rows), "objects")
