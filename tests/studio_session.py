"""Runs inside background Blender for the Studio tests and the docs pictures (not collected by pytest).

    blender -b --factory-startup --python-exit-code 1 --python tests/studio_session.py -- <args.json>

args: {"steps": [...], "scene": <yaml>, "work": <dir>, "out_dir": <dir>, "result_path": <json>, ...}. Each step
records what the tests check into the result JSON. Nothing here reaches a network: "atlas" replaces the add-on's
process starter with a recorder before any operator runs.
"""
import json
import math
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import bpy  # noqa: E402
import numpy as np  # noqa: E402

from gigasplat.studio import addon  # noqa: E402


# ------------------------------------------------------------------ layout recorder (panel draw → JSON)
class _OpProps:
    def __init__(self, item):
        object.__setattr__(self, "_item", item)

    def __setattr__(self, k, v):
        self._item.setdefault("props", {})[k] = v


class Rec:
    def __init__(self, items):
        self.items = items
        self.enabled = self.active = True
        self.alert = False
        self.scale_x = self.scale_y = 1.0
        self.use_property_split = self.use_property_decorate = False

    def _sub(self, kind):
        item = {"kind": kind, "items": []}
        self.items.append(item)
        rec = Rec(item["items"])
        rec._item = item
        return rec

    def row(self, **k):
        return self._sub("row")

    def column(self, **k):
        return self._sub("column")

    def box(self):
        return self._sub("box")

    def split(self, **k):
        return self._sub("row")

    def separator(self, **k):
        self.items.append({"kind": "sep"})

    def label(self, text="", icon="NONE", **k):
        self.items.append({"kind": "label", "text": text, "icon": icon})

    def prop(self, data, prop, text=None, **k):
        rna = data.bl_rna.properties[prop]
        v = getattr(data, prop)
        item = {"kind": "prop", "text": rna.name if text is None else text, "desc": rna.description, "type": rna.type,
                "subtype": rna.subtype, "value": v if isinstance(v, (bool, int, float, str)) else str(v),
                "expand": bool(k.get("expand")), "slider": bool(k.get("slider"))}
        if rna.type == "ENUM":
            item["choices"] = [(e.identifier, e.name) for e in rna.enum_items]
        self.items.append(item)

    def operator(self, idname, text=None, icon="NONE", **k):
        mod, name = idname.split(".")
        rna = getattr(getattr(bpy.ops, mod), name).get_rna_type()
        item = {"kind": "operator", "idname": idname, "text": rna.name if text is None else text,
                "desc": rna.description, "enabled": getattr(self, "enabled", True)}
        if hasattr(self, "_item") and self._item is not None and not self.enabled:
            item["enabled"] = False
        self.items.append(item)
        return _OpProps(item)


def record_panels():
    out = []
    for cls in addon.PANELS:
        items = []
        fake = type("P", (), {})()
        fake.layout = Rec(items)
        cls.draw(fake, bpy.context)
        out.append({"label": cls.bl_label, "category": cls.bl_category, "items": items})
    return out


# ------------------------------------------------------------------ steps
def step_register(a, res):
    addon.register()
    ops = ["scene_open", "scene_new", "scene_save", "world_show", "add_focus", "path_from_curve", "estimate", "plan",
           "run_mock", "run_atlas", "export", "stop", "bridge_toggle"]
    res["register"] = {
        "scene_prop": hasattr(bpy.types.Scene, "gigasplat"),
        "ops": {o: hasattr(bpy.ops.gigasplat, o) and bool(getattr(bpy.ops.gigasplat, o).get_rna_type().description)
                for o in ops},
        "panels": {c.bl_idname: (hasattr(bpy.types, c.bl_idname), c.bl_category) for c in addon.PANELS},
        "props_without_tooltip": [p.identifier for p in addon.GigasplatSettings.bl_rna.properties
                                  if p.identifier not in ("rna_type", "name") and not p.description],
    }


def step_open(a, res):
    info = addon.load_scene_file(bpy.context, a["scene"], work=a["work"])
    res["open"] = {"name": info["name"], "objects": sorted(o.name for o in bpy.data.collections[addon.DETAIL_COLL].objects)}


def step_focus(a, res):
    s = bpy.context.scene.gigasplat
    bpy.context.scene.cursor.location = a["cursor"]
    s.focus_finest_mm, s.focus_falloff_mm = a["finest_mm"], a["falloff_mm"]
    r = bpy.ops.gigasplat.add_focus()
    res["focus"] = {"result": sorted(r), "message": s.message,
                    "objects": sorted(o.name for o in bpy.data.collections[addon.DETAIL_COLL].objects)}
    if a.get("move"):  # move the new point by hand, then Save to YAML
        obj = bpy.data.objects["focus-1"]
        obj.location = a["move"]
        r2 = bpy.ops.gigasplat.scene_save()
        res["focus"]["move_result"] = sorted(r2)


def _render_top(path, objs, size=(160, 120)):
    sc = bpy.context.scene
    pts = np.concatenate([np.array([obj.matrix_world @ v.co for v in obj.data.vertices]) for obj in objs])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    cd = bpy.data.cameras.new("studio test top")
    cd.type, cd.ortho_scale = "ORTHO", float(max(hi[0] - lo[0], (hi[1] - lo[1]) * size[0] / size[1]) * 1.1)
    cd.clip_end = 10000.0
    cam = bpy.data.objects.new("studio test top", cd)
    sc.collection.objects.link(cam)
    cam.location = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2] + 10)
    sc.camera = cam
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "Standard"
    if sc.world is None:
        sc.world = bpy.data.worlds.new("World")
    sc.world.color = (0.0, 0.0, 0.0)
    if sc.world.node_tree is not None:
        for n in sc.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                n.inputs["Strength"].default_value = 0.0
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(path))
    px = np.array(img.pixels[:], dtype=np.float64).reshape(size[1], size[0], 4)[..., :3]
    bpy.data.objects.remove(cam, do_unlink=True)
    return px


def step_world(a, res):
    s = bpy.context.scene.gigasplat
    r = bpy.ops.gigasplat.world_show()
    coll = bpy.data.collections[addon.WORLD_COLL]
    objs = list(coll.objects)
    out = {"result": sorted(r), "info": s.world_info, "objects": [o.name for o in objs]}
    if objs:
        obj = objs[0]
        mod = obj.modifiers.get("Gigasplat points")
        ng = mod.node_group if mod else None
        out["node_types"] = sorted(n.bl_idname for n in ng.nodes) if ng else []
        mats = [n.inputs["Material"].default_value for n in ng.nodes if n.bl_idname == "GeometryNodeSetMaterial"] if ng else []
        out["material_attr"] = [n.attribute_name for m in mats if m for n in m.node_tree.nodes
                                if n.bl_idname == "ShaderNodeAttribute"]
        col = obj.data.attributes.get(addon.COLOUR_ATTR)
        rgba = np.empty(len(obj.data.vertices) * 4, np.float32)
        col.data.foreach_get("color", rgba)
        out["n_points"] = len(obj.data.vertices)
        out["colour_mean_linear"] = rgba.reshape(-1, 4)[:, :3].mean(axis=0).tolist()
        s.point_size = 0.123
        out["size_after_slider"] = float(ng.nodes["Point size"].outputs[0].default_value)
        s.point_size = a.get("point_size", 0.05)
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        try:
            out["evaluated_points"] = len(ev.evaluated_geometry().pointcloud.points)
        except Exception as e:  # noqa: BLE001
            out["evaluated_points_error"] = repr(e)[:200]
        px = _render_top(Path(a["out_dir"]) / "world_top.png", objs)
        lit = px.max(axis=2) > 0.02
        out["render_lit_fraction"] = float(lit.mean())
        out["render_mean_lit"] = px[lit].mean(axis=0).tolist() if lit.any() else [0, 0, 0]
        s.show_world = False
        out["hidden_after_toggle"] = bool(coll.hide_viewport and coll.hide_render)
        s.show_world = True
    res["world"] = out


def step_atlas(a, res):
    s = bpy.context.scene.gigasplat
    spawned = []

    class FakeProc:
        stdout = stderr = None
        returncode = 0

        def poll(self):
            return 0

        def terminate(self):
            pass

    def recorder(cmd, **kw):
        spawned.append(list(cmd))
        return FakeProc()

    addon.SPAWN = recorder
    cases = []

    def attempt(label, confirm):
        n0 = len(spawned)
        try:  # an operator that reports an error raises in background Blender
            r = bpy.ops.gigasplat.run_atlas("EXEC_DEFAULT", confirm=confirm)
        except RuntimeError as e:
            r = {"CANCELLED"} if "refused" in str(e) else {f"ERROR {e}"}
        cases.append({"case": label, "result": sorted(r), "message": s.message, "spawned": len(spawned) - n0})
        addon.wait_all(10)

    s.est_json = json.dumps(a["est_summary"])
    s.atlas_profile, s.atlas_budget, s.accept_unknown_prices = "main", 0.0, True
    attempt("no budget", True)
    s.atlas_budget, s.accept_unknown_prices = 500.0, False
    attempt("no checkbox", True)
    s.atlas_profile, s.accept_unknown_prices = "", True
    attempt("no profile", True)
    s.atlas_profile = "main"
    attempt("not confirmed", False)
    est = s.est_json
    s.est_json = ""
    attempt("no estimate", True)
    s.est_json = est
    attempt("all guards met", True)
    res["atlas"] = {"cases": cases, "commands": spawned}
    addon.SPAWN = __import__("subprocess").Popen


def step_estimate(a, res):
    s = bpy.context.scene.gigasplat
    t0 = time.time()
    r = bpy.ops.gigasplat.estimate()
    addon.wait_all(600)
    res["estimate"] = {"result": sorted(r), "summary": json.loads(s.est_json) if s.est_json else None,
                       "message": s.message, "seconds": round(time.time() - t0, 1)}


def step_plan(a, res):
    s = bpy.context.scene.gigasplat
    t0 = time.time()
    bpy.ops.gigasplat.plan()
    addon.wait_all(600)
    plan = bpy.data.collections.get(addon.PLAN_COLL)
    res["plan"] = {"info": s.plan_info, "message": s.message, "seconds": round(time.time() - t0, 1),
                   "collections": [(c.name, c.color_tag, len(c.objects)) for c in plan.children] if plan else []}


def step_panels(a, res):
    res["panels"] = record_panels()


def _hide(name, hidden):
    coll = bpy.data.collections.get(name)
    if coll is not None:
        coll.hide_render = hidden


def step_picture(a, res):
    """EEVEE pictures of what the panel built (world points, detail objects, plan) for docs/studio.md; each entry of
    ``a["pictures"]``: name, eye, target (Blender frame), lens_mm, hide (collection names)."""
    import mathutils

    from gigasplat.blender import bl
    from gigasplat.geometry.camera import look_at

    sc = bpy.context.scene
    for o in list(bpy.data.collections[addon.DETAIL_COLL].objects):  # empties do not render: a marker per point
        if o.get("gigasplat_kind") == "point":
            me = bl.octahedra(f"{o.name} marker", np.array([[0.0, 0.0, 0.0]]), a.get("marker_r", 1.0), (1.0, 0.1, 0.1))
            mk = bl.add_object(me.name, me, bpy.data.collections[addon.DETAIL_COLL], o.matrix_world)
            mk.data.materials.append(bl.emission_material(f"{o.name} marker colour"))
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "Standard"
    bl.black_world(sc)
    res["pictures"] = []
    for p in a["pictures"]:
        cd = bpy.data.cameras.new(p["name"])
        cd.lens, cd.clip_end = p.get("lens_mm", 28.0), 10000.0
        cam = bpy.data.objects.new(p["name"], cd)
        sc.collection.objects.link(cam)
        cam.matrix_world = mathutils.Matrix(look_at(p["eye"], p["target"], up=(0.0, 0.0, 1.0)).tolist())
        sc.camera = cam
        sc.render.resolution_x, sc.render.resolution_y = p.get("size", (1280, 720))
        for name in p.get("hide", []):
            _hide(name, True)
        sc.render.filepath = str(Path(a["out_dir"]) / f"{p['name']}.png")
        bpy.ops.render.render(write_still=True)
        for name in p.get("hide", []):
            _hide(name, False)
        res["pictures"].append(sc.render.filepath)


def step_bridge(a, res):
    """The agent bridge driven tick by tick (background Blender has no timers): requests, refusals, time limit,
    output cap, state, named views, splash and sidebar helpers, stop from inside a request."""
    from gigasplat.studio import bridge, client

    work = Path(a["work"])
    bridge.start(work, limit_s=0.3, cap=20000, timer=False)
    out = {"pointer": json.loads((work / "bridge" / client.POINTER).read_text(encoding="utf-8"))}
    sess = client.find_session(work)

    def ask(code, limit=None, who=sess):
        name = client.submit(who, code, limit)
        bridge.tick()
        return client.result(who, name)

    def ask_json(code):
        return client.json_of(ask(f"import json\nprint({client.JSON_MARK!r} + json.dumps({code}, default=str))", 10))

    out["ok"] = ask("print(6 * 7)\nprint(bpy.app.version_string)")
    out["error"] = ask("1 / 0")
    spin = "import time\nt = time.monotonic() + 3\nwhile time.monotonic() < t:\n"  # 3 s backstop if never stopped
    out["timeout"] = ask(spin + "    pass\n")
    # the limit fires inside work() (the line after the sleep), so inside the try: `except Exception` must not eat it
    out["timeout_except"] = ask("def work():\n    time.sleep(0.01)\n    return 1\n" + spin +
                                "    try:\n        work()\n    except Exception:\n        pass\n")
    out["cap"] = ask("print('x' * 50000)")
    marker = work / "stale_ran.txt"
    stale = dict(sess, token="0123456789abcdef")
    out["stale"] = ask(f"open({str(marker)!r}, 'w').write('ran')", who=stale)
    out["stale_ran"] = marker.exists()
    junk = Path(sess["folder"]) / "in" / "notes.txt"
    junk.write_text("print(1)", encoding="utf-8")
    bridge.tick()
    out["junk_left"] = junk.exists()
    out["state"] = ask_json("state()")
    cd = bpy.data.cameras.new("L1 test cam")
    cam = bpy.data.objects.new("L1 test cam", cd)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = (50.0, 50.0, 50.0)
    out["views"] = {v: ask_json(f"view({v!r})") for v in ("focus", "overview", "camera:L1 test cam")}
    out["view_state"] = ask_json("state()")["view"]
    out["no_camera"] = ask("view('camera:nope')")
    bpy.data.objects.remove(cam, do_unlink=True)
    prefs = bpy.context.preferences
    was, dirty = prefs.view.show_splash, prefs.is_dirty
    restore = bridge.splash_off_for_this_session()
    out["splash"] = {"was": was, "during": prefs.view.show_splash, "dirty_during": prefs.is_dirty == dirty}
    restore()
    out["splash"].update(after=prefs.view.show_splash, dirty_after=prefs.is_dirty == dirty)
    out["sidebar_tab"] = bridge.open_sidebar_tab()
    out["shot_background"] = ask("shot('x.png')")
    out["stop"] = ask("bridge.stop()\nprint('bye')")
    out["after_stop"] = {"session": bridge.session(), "pointer": (work / "bridge" / client.POINTER).exists(),
                         "tick": bridge.tick()}
    res["bridge"] = out


STEPS = {"bridge": step_bridge, "register": step_register, "open": step_open, "focus": step_focus, "world": step_world, "atlas": step_atlas,
         "estimate": step_estimate, "plan": step_plan, "panels": step_panels, "picture": step_picture}


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
        a = json.load(f)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    res = {"blender": bpy.app.version_string}
    for name in a["steps"]:
        t0 = time.time()
        STEPS[name](a, res)
        res.setdefault("seconds", {})[name] = round(time.time() - t0, 2)
    with open(a["result_path"], "w", encoding="utf-8") as f:
        json.dump(res, f, default=str)


main()
