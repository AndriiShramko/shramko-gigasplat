"""Inside headless Blender (tests/test_tree_nav.py, S16 C4): open a v3 growth tree.blend with tiers, register the
panel, then report: the add-on keymap items, any clash with Blender's default keymap, the steps / selection /
scene camera after each navigation operator, the number labels, the material colours in each colour mode, and the
«Высота (ярусы)» fields (grey while the planner lacks the keys, «Как у земли», the live recount request)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from gigasplat.blender import bl  # noqa: E402


def default_keymap_hits(items):
    """Items of Blender's own default keymap (keymap_data/blender_default.py) on our keys and modifiers."""
    sys.path.append(os.path.join(bpy.utils.system_resource("SCRIPTS"), "presets", "keyconfig", "keymap_data"))
    import blender_default as bd

    ours = {(k, alt, shift) for _, k, alt, shift, _ in items}
    types = {k for k, _, _ in ours}
    hits = []
    for name, spec, body in bd.generate_keymaps(bd.Params()):
        if spec.get("modal"):  # e.g. «View3D Walk Modal» (arrows, any modifier): only while walk navigation runs
            continue
        for item in body.get("items", []):
            ev = item[1]
            if not isinstance(ev, dict) or ev.get("type") not in types:
                continue
            if ev.get("any") or ((ev["type"], bool(ev.get("alt")), bool(ev.get("shift"))) in ours
                                 and not ev.get("ctrl") and not ev.get("oskey")):
                hits.append([name, spec.get("space_type"), item[0], ev["type"], bool(ev.get("alt")),
                             bool(ev.get("shift"))])
    return hits


def run(args: dict) -> dict:
    bpy.ops.wm.open_mainfile(filepath=args["blend"])
    from gigasplat.studio import growth_panel as gp
    from gigasplat.studio import tree_nav as nav
    from gigasplat.studio import tree_plan as tp

    gp.register()
    scene, vl = bpy.context.scene, bpy.context.view_layer
    gp.load_fields(scene)
    out = {"n": int(scene["gs_n"]), "colour_default": scene.gs_colour_mode}
    km = bpy.context.window_manager.keyconfigs.addon.keymaps.get("3D View")
    out["keymap"] = [[k.type, k.alt, k.shift, k.ctrl, k.properties.action, k.properties.look]
                     for k in km.keymap_items if k.idname == "gigasplat.tree_nav"]
    out["default_hits"] = default_keymap_hits(nav.keymap_items())

    gp.set_step(1)
    out["nav"] = []
    for action, look in args["seq"]:
        r = bpy.ops.gigasplat.tree_nav(action=action, look=look)
        act = vl.objects.active
        out["nav"].append(dict(result=sorted(r), step=int(scene[gp.STEP]), active=act.name if act else None,
                               selected=sorted(o.name for o in vl.objects.selected),
                               camera=scene.camera.name if scene.camera else None))
    meta = json.loads(scene["gs_views"])
    out["cams"] = {v["order"]: v["cam"] for v in meta}
    import math

    out["fov"] = {}  # H7: each view's frustum from its own fov_h_deg (camera lens, frame width in its local x)
    for v in meta:
        if v["order"] in args.get("fov_orders", []):
            lens = bpy.data.objects[v["cam"]].data.lens
            fr = bpy.data.objects[v["mat"].replace(" цвет", " рамка")]
            xs = [c[0] for c in fr.bound_box]
            out["fov"][v["order"]] = [math.degrees(2 * math.atan(18.0 / lens)), max(xs) - min(xs)]
    out["labels"] = {v["order"]: bpy.data.objects[v["ink"]].data.body for v in meta}

    def shown_names():
        scene.update_tag()
        vl.update()
        return {o.name for o in bpy.context.evaluated_depsgraph_get().objects}

    # H10 «отсохшие»: thin dark frusta and dead branches, hidden until the toggle; no number (not in the order)
    dead = [o.name for o in bpy.data.objects if o.name.endswith(" отсохший") or o.name.startswith("отсохшая ветвь")]
    off = shown_names()
    scene["gs_show_pruned"] = True
    on = shown_names()
    scene["gs_show_pruned"] = False
    out["pruned"] = dict(objects=len(dead), shown_off=sum(n in off for n in dead), shown_on=sum(n in on for n in dead),
                         count=int(scene.get("gs_pruned", -1)), in_meta=[v["id"] for v in meta if v["node"] == "NX"])
    out["relay_labels"] = sorted(o.name for o in bpy.data.objects if o.name.endswith(" проход"))
    out["tiers"] = {v["order"]: v["tier"] for v in meta}
    out["colours"] = {}
    white, black = bpy.data.materials["белый"], bpy.data.materials["чёрный"]
    for mode in ("tier", "level", "order"):
        scene.gs_colour_mode = mode
        err, ink_bad = 0.0, 0
        for v in meta:
            want = bl.srgb_to_linear(__import__("numpy").asarray(v["colors"][mode], float))
            mat = bpy.data.materials[v["mat"]]
            em = next(n for n in mat.node_tree.nodes if n.type == "EMISSION")
            got = list(mat.diffuse_color)[:3] + list(em.inputs["Color"].default_value)[:3]
            err = max(err, max(abs(g - w) for g, w in zip(got, list(want) * 2)))
            ink = bpy.data.objects[v["ink"]].data.materials[0]
            ink_bad += ink != (black if nav.lum(v["colors"][mode]) > 0.55 else white)
        out["colours"][mode] = dict(stored=scene["gs_colour"], max_err=err, ink_bad=ink_bad,
                                    first=list(bpy.data.materials[meta[0]["mat"]].diffuse_color)[:3],
                                    last=list(bpy.data.materials[meta[-1]["mat"]].diffuse_color)[:3])

    # «Высота (ярусы)»: the real planner (S16d/S16e merged) has every key -> every field live
    out["available_real"] = {k: tp.planner_has(k) for k in tp.WAIT_FIELDS}
    real = dict(tp.planner_defaults())
    out["numbers"] = gp.live_numbers(scene)
    gp._LIVE["due"] = None
    scene.gs_plan.ring_m = 6.0  # a field change asks for the debounced live recount
    out["due_after_field"] = gp._LIVE["due"] is not None
    gp._LIVE["due"] = None
    tp._PD["d"] = {}  # an old planner without the S16d keys: «Как у земли» refuses
    out["ground_without_planner"] = sorted(bpy.ops.gigasplat.tree_tier_ground())
    tp._PD["d"] = real  # the planner landed
    out["ground_with_planner"] = sorted(bpy.ops.gigasplat.tree_tier_ground())
    out["densities"] = [scene.gs_plan.tier_density_up, scene.gs_plan.tier_density_down]
    out["due_after_ground"] = gp._LIVE["due"] is not None
    gp._LIVE["due"] = None
    s = tp.from_fields(gp.fields(scene), tp.load(tp.settings_path(scene["gs_tree"]), scene["gs_tree"]))
    out["settings_tiers"] = {k: s.get(k) for k in tp.WAIT_FIELDS}
    gp.unregister()
    out["keymap_after_unregister"] = sum(k.idname == "gigasplat.tree_nav" for k in km.keymap_items)
    return out


if __name__ == "__main__":
    bl.main(run)
