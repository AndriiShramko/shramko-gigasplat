"""Inside headless Blender (tests/test_growth_tree_show.py): open a v3 growth tree.blend, register the panel, change
plan fields the way a person does (update callbacks -> debounced live plan in a thread of this process), drive the
panel's timer function by hand (background Blender runs no timers), and report what the panel would show."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from gigasplat.blender import bl  # noqa: E402


def drive(gp, timeout_s=120.0):
    """Call the panel's timer function as Blender's timer would until it stops; -> seconds."""
    t = time.monotonic()
    while time.monotonic() - t < timeout_s:
        if gp._live_tick() is None:
            break
        time.sleep(0.05)
    return round(time.monotonic() - t, 2)


def shown(scene):
    vl = bpy.context.view_layer
    vl.update()
    vis = {o.name for o in bpy.context.evaluated_depsgraph_get().objects}
    tc = bpy.data.collections["Дерево генерации"]
    vcs = [c for c in tc.children if c.name.startswith("#")]
    return sum(any(o.name in vis for o in c.objects if o.name.endswith("картинка")) for c in vcs)


def run(args: dict) -> dict:
    bpy.ops.wm.open_mainfile(filepath=args["blend"])
    from gigasplat.studio import growth_panel as gp
    from gigasplat.studio import tree_plan as tp

    gp.register()
    scene = bpy.context.scene
    gp.load_fields(scene)
    pts = bpy.data.objects["Сцена точки"]
    out = {"n_before": int(scene["gs_n"]), "due_after_load": gp._LIVE["due"], "fields_before": gp.fields(scene),
           "numbers_before": gp.live_numbers(scene)}
    # a person switches the schedule to 120:* (three field edits, one recount after 1 s of quiet)
    t0 = time.monotonic()
    scene.gs_plan.trunk_levels = 0
    scene.gs_plan.mid_levels = 0
    scene.gs_plan.wide_fov = 120.0
    out["debounce_s"] = round(gp._LIVE["due"] - t0, 2) if gp._LIVE["due"] else None
    out["drive_s"] = drive(gp)
    out.update(error=gp._LIVE["error"], timing=gp._LIVE["timing"], n_after=int(scene["gs_n"]),
               step=int(scene[gp.STEP]), shown_at_n=shown(scene), numbers_after=gp.live_numbers(scene),
               scene_kept=bpy.data.objects.get("Сцена точки") is pts, subprocess_job=gp._JOB["job"] is not None)
    # the budget goes into the settings the planner gets
    scene.gs_plan.max_views = 3
    gp._LIVE["due"] = 0.0
    gp._live_tick()
    lp = gp._LIVE["job"]
    out["budget_passed"] = lp.settings.get("max_views") if lp else None
    drive(gp)
    out.update(budget_error=gp._LIVE["error"], budget_n=int(scene["gs_n"]))
    # the button on a v3 tree: the same live plan, never the subprocess job
    scene.gs_plan.max_views = 0
    gp._LIVE["due"] = None
    bpy.ops.gigasplat.tree_replan()
    out["button_due"] = gp._LIVE["due"] is not None
    drive(gp)
    out.update(button_subprocess=gp._JOB["job"] is not None, n_button=int(scene["gs_n"]),
               button_error=gp._LIVE["error"])
    # UpAxisError: the reason shows in the panel, the tree stays as it was
    import gigasplat.plan.tree_plan as P

    real = P.plan

    def refuse(*a, **k):
        raise P.UpAxisError("up-axis check failed, nothing planned: test reason")

    P.plan = refuse
    try:
        n = int(scene["gs_n"])
        gp.live_request(0.0)
        drive(gp)
        out.update(up_error=gp._LIVE["error"], n_kept=int(scene["gs_n"]) == n)
    finally:
        P.plan = real
    out["settings_max_views"] = tp.load(tp.settings_path(scene["gs_tree"]))["max_views"]
    return out


if __name__ == "__main__":
    bl.main(run)
