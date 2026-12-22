"""Inside a TEST Studio window started with ``--enable-event-simulate`` (S16 C6 step 2, ``growth_tree_c6_keys.py``):
press the 12 tree keys as real input through ``window.event_simulate`` over the 3D view and log, after each key,
the step, the active / selected object, the scene camera and the view (perspective or through the camera). Then the
negative controls: the same 12 keys with the add-on keymap removed, and in Edit Mode, must change nothing; one
more Alt+→ after them must move again. Three window screenshots. Writes ``$GIGASPLAT_C6_OUT/keys.json`` and quits.
Never run this on a maintainer's window: the launcher refuses ``event_simulate`` there."""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

import bpy

OUT = Path(os.environ["GIGASPLAT_C6_OUT"])
ROOT = Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# every key once, ordered so that each one moves (start: step 1)
SEQ = [("last", False), ("parent", False), ("parent", True), ("child", False), ("child", True), ("trunk", False),
       ("next", False), ("next", True), ("prev", False), ("prev", True), ("last", True), ("trunk", True)]
SHOTS = {6: "c6_1_alt_right_gen2_whole.png", 7: "c6_2_shift_alt_right_through_cam.png"}  # after SEQ[i]
TICK = 0.6
LOG: dict = {"t0": time.time(), "keys": [], "no_keymap": [], "edit_mode": [], "after": [], "shots": []}


def view3d():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                region = next(r for r in area.regions if r.type == "WINDOW")
                return win, area, region
    raise RuntimeError("no 3D view in the window")


def state() -> dict:
    sc, vl = bpy.context.scene, bpy.context.view_layer
    _, area, _ = view3d()
    r3 = area.spaces.active.region_3d
    act = vl.objects.active
    return dict(step=int(sc["gs_step"]), active=act.name if act else None, mode=act.mode if act else None,
                selected=sorted(o.name for o in vl.objects.selected), camera=sc.camera.name if sc.camera else None,
                persp=r3.view_perspective, loc=[round(x, 3) for x in r3.view_location],
                dist=round(r3.view_distance, 3))


def press(key: str, shift: bool) -> dict:
    win, _, region = view3d()
    x, y = region.x + region.width // 2, region.y + region.height // 2
    win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)
    win.event_simulate(key, "PRESS", x=x, y=y, alt=True, shift=shift)
    win.event_simulate(key, "RELEASE", x=x, y=y, alt=True, shift=shift)
    return dict(x=x, y=y)


def shot(name: str):
    win, _, _ = view3d()
    path = OUT / name
    with bpy.context.temp_override(window=win, screen=win.screen):
        bpy.ops.screen.screenshot(filepath=str(path), check_existing=False)
    LOG["shots"].append(str(path))


def keymap_count() -> int:
    km = bpy.context.window_manager.keyconfigs.addon.keymaps.get("3D View")
    return sum(k.idname == "gigasplat.tree_nav" for k in km.keymap_items) if km else 0


def run_keys(dest: list, gp, nav, want=True, shots=None):
    keyof = {a: k for a, k, _ in nav.KEYS}
    for i, (action, look) in enumerate(SEQ):
        before = state()
        row = dict(key=("Shift+" if look else "") + "Alt+" + keyof[action], action=action, look=look, before=before)
        if want:
            s, at, note = nav.move(gp.views(bpy.context.scene), gp.tree_nodes(bpy.context.scene), before["step"],
                                   action)
            row.update(want_step=s, want_cam=gp.views(bpy.context.scene)[at]["cam"], note=note)
        row["mouse"] = press(keyof[action], look)
        yield TICK
        row["after"] = state()
        dest.append(row)
        if shots and i in shots:
            yield 0.4
            shot(shots[i])


def steps():
    from gigasplat.studio import growth_panel as gp
    from gigasplat.studio import tree_nav as nav

    t = time.time()
    while keymap_count() < 12 or "gs_step" not in bpy.context.scene.keys():
        if time.time() - t > 60:
            raise RuntimeError(f"keymap not ready: {keymap_count()} items")
        yield 1.0
    yield 3.0  # the panel's load handler frames the tree first
    LOG["keymap_items"] = keymap_count()
    reg = view3d()[2]
    LOG["region"] = [reg.x, reg.y, reg.width, reg.height]
    gp.set_step(1)
    vl = bpy.context.view_layer
    for o in list(vl.objects.selected):
        o.select_set(False)
    yield TICK
    LOG["start"] = state()
    yield from run_keys(LOG["keys"], gp, nav, shots=SHOTS)
    # negative control 1: the add-on keymap removed, the same 12 keys
    gp.unregister_keys()
    LOG["keymap_items_removed"] = keymap_count()
    yield TICK
    yield from run_keys(LOG["no_keymap"], gp, nav, want=False)
    yield 0.4
    shot("c6_3_no_keymap_nothing_moved.png")
    # negative control 2: keymap back, Edit Mode on node N0's sphere
    gp.register_keys()
    LOG["keymap_items_back"] = keymap_count()
    sph = bpy.data.objects["узел N0"]
    sph.hide_set(False)
    for o in list(vl.objects.selected):
        o.select_set(False)
    sph.select_set(True)
    vl.objects.active = sph
    win, area, region = view3d()
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.object.mode_set(mode="EDIT")
    yield TICK
    LOG["edit_start"] = state()
    yield from run_keys(LOG["edit_mode"], gp, nav, want=False)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.object.mode_set(mode="OBJECT")
    yield TICK
    # the keys work again in Object Mode
    gp.set_step(1)
    yield TICK
    before = state()
    press("RIGHT_ARROW", False)
    yield TICK
    LOG["after"].append(dict(key="Alt+RIGHT_ARROW", before=before, after=state()))


_GEN = None


def tick():
    global _GEN
    try:
        if _GEN is None:
            _GEN = steps()
        return next(_GEN)
    except StopIteration:
        LOG["done"] = True
    except Exception:  # noqa: BLE001 - fail fast: the log says why, the window closes
        LOG["error"] = traceback.format_exc()
    LOG["t1"] = time.time()
    (OUT / "keys.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=1), encoding="utf-8")
    os._exit(0 if LOG.get("done") else 3)


bpy.app.timers.register(tick, first_interval=2.0, persistent=True)
