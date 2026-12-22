"""Inside headless Blender (tests/test_growth_tree_show.py): open a growth tree.blend, register the panel, set the plan
fields to ``120:*``, save them, run the planner job (the synthetic stub) and rebuild the tree in this session the way
the «Пересчитать план» button does, then count what the slider shows."""
from __future__ import annotations

import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from gigasplat.blender import bl  # noqa: E402


def run(args: dict) -> dict:
    bpy.ops.wm.open_mainfile(filepath=args["blend"])
    from gigasplat.studio import growth_panel as gp
    from gigasplat.studio import tree_plan as tp

    gp.register()
    scene = bpy.context.scene
    gp.load_fields(scene)
    out = {"n_before": int(scene["gs_n"]), "fields_before": gp.fields(scene)}
    scene.gs_plan.trunk_levels = 0
    scene.gs_plan.mid_levels = 0
    scene.gs_plan.wide_fov = 120.0
    sp = gp.save_fields(scene)
    steps, notes = [], []

    def on_step(name):
        steps.append(name)
        notes.append(gp.after_plan(bpy.context, sp.parent / "tree.json") if name == "plan"
                     else gp.after_render(bpy.context))

    job = tp.run_blocking(tp.Job(sp, steps=tp.commands(sp, python=args["python"], planner=args["planner"])),
                          on_step=on_step, timeout_s=120)
    out.update(steps=steps, notes=notes, state=job.state, error=job.error, progress=job.progress(),
               n_after=int(scene["gs_n"]), step=int(scene[gp.STEP]))
    vl = bpy.context.view_layer
    vl.update()
    vis = {o.name for o in bpy.context.evaluated_depsgraph_get().objects}
    tc = bpy.data.collections["Дерево генерации"]
    vcs = [c for c in tc.children if c.name.startswith("#")]
    out["visible_at_n"] = sum(any(o.name in vis for o in c.objects if o.name.endswith("картинка")) for c in vcs)
    out["filled"] = sum(1 for c in vcs if bpy.data.images[c.name].has_data)
    out["skipped_objs"] = sum(o.name.endswith("пропущен") for o in bpy.data.collections["Пропущены (уже известны)"].objects)
    out["levels"] = scene["gs_levels"]
    gp.load_fields(scene)
    out["fields_after"] = gp.fields(scene)
    return out


if __name__ == "__main__":
    bl.main(run)
