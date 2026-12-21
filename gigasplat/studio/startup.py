"""Blender startup script of ``gigasplat studio`` (``blender --python startup.py -- <args.json>``): registers the
add-on from this repository (no install), opens the scene, starts the agent bridge (``bridge.py``) and in a window
shows the sidebar on the Gigasplat tab with colours on and no splash (the saved preferences stay as they were).

args.json: {"scene", "work", "bridge", "python", "repo"}. ``python`` and ``repo`` fill ``GIGASPLAT_PYTHON`` and
``GIGASPLAT_REPO`` when the environment has none, so Blender started by hand with this script works like
``gigasplat studio``.
"""
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import bpy  # noqa: E402

from gigasplat.studio import addon, bridge  # noqa: E402


def _args() -> dict:
    if "--" not in sys.argv or sys.argv.index("--") + 1 >= len(sys.argv):
        return {}
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    args = _args()
    for key, env in (("python", "GIGASPLAT_PYTHON"), ("repo", "GIGASPLAT_REPO")):
        if args.get(key) and not os.environ.get(env):
            os.environ[env] = args[key]
    if not bpy.app.background:
        bridge.splash_off_for_this_session()
    if not bpy.data.filepath:  # the untouched start file: drop the default cube, light and camera
        for name in ("Cube", "Light", "Camera"):
            obj = bpy.data.objects.get(name)
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
    addon.register()
    s = bpy.context.scene.gigasplat
    if args.get("work"):
        s.work_dir = args["work"]
    if args.get("scene"):
        try:
            addon.load_scene_file(bpy.context, args["scene"], work=args.get("work"))
        except addon.HostError as e:
            s.message = f"Open: {e}"
    if args.get("bridge"):
        bridge.start(args.get("work") or Path(addon.config()["repo"]) / "work")
    if bpy.app.background:
        return
    # A growth tree.blend keeps its own light Solid view: Material Preview (EEVEE) pushed its window past the 3 GB
    # memory guard (21.12.2026).
    keep_shading = bool(bpy.data.filepath) and "gs_step" in bpy.context.scene.keys()
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces[0]
                space.show_region_ui = True
                if not keep_shading:
                    space.shading.type = "MATERIAL"
                space.clip_end = 100000.0
    bridge.open_sidebar_tab_soon()


main()
