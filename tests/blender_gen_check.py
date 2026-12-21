"""Inside headless Blender (tests/test_tree_generations.py, S16 C6): open growth tree.blend files built from the
generations fixture (``growth_tree_show.synth_v3_generations``) and report, per file: the number labels, the view and
node material colours, the panel line under the slider and the views shown at every step, and the step / selection /
scene camera after each navigation operator."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from gigasplat.blender import bl  # noqa: E402


def one(blend: str, seq, gp) -> dict:
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene, vl = bpy.context.scene, bpy.context.view_layer
    meta = json.loads(scene["gs_views"])
    n = int(scene["gs_n"])
    out = {"n": n, "labels": {v["order"]: bpy.data.objects[v["ink"]].data.body for v in meta},
           "cams": {v["order"]: v["cam"] for v in meta}, "meta_colours": {v["order"]: v["colors"]["order"]
                                                                          for v in meta}}
    out["view_colours"] = {v["order"]: list(bpy.data.materials[v["mat"]].diffuse_color)[:3] for v in meta}
    out["node_colours"] = {}
    for o in bpy.data.objects:
        if o.name.startswith("узел ") and o.type == "MESH" and not o.name.endswith(" проход"):
            out["node_colours"][o.name[5:]] = list(o.active_material.diffuse_color)[:3]
    ui = scene.id_properties_ui(gp.STEP).as_dict()
    out["slider"] = [ui.get("min"), ui.get("max"), ui.get("step")]
    line = getattr(gp, "gen_line", None)
    out["lines"], out["shown"], out["captions"] = {}, {}, {}
    for s in range(1, n + 1):
        out["shown"][s] = gp.set_step(s)["views_shown"]
        out["lines"][s] = line(scene) if line else None
        out["captions"][s] = gp.caption(gp.views(scene)[s])
    gp.set_step(1)
    out["nav"] = []
    for action, look in seq:
        cam0 = scene.camera.name if scene.camera else None
        r = bpy.ops.gigasplat.tree_nav(action=action, look=look)
        act = vl.objects.active
        out["nav"].append(dict(result=sorted(r), step=int(scene[gp.STEP]), active=act.name if act else None,
                               selected=sorted(o.name for o in vl.objects.selected),
                               camera=scene.camera.name if scene.camera else None, camera_before=cam0))
    return out


def run(args: dict) -> dict:
    bpy.ops.wm.open_mainfile(filepath=args["blends"][0])
    from gigasplat.studio import growth_panel as gp

    gp.register()
    out = {name: one(blend, args["seq"], gp) for name, blend in zip(args["names"], args["blends"])}
    gp.unregister()
    return out


if __name__ == "__main__":
    bl.main(run)
