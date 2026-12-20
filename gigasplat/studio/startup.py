"""Blender startup script of ``gigasplat studio`` (``blender --python startup.py -- <args.json>``): registers the
add-on from this repository (no install), opens the scene, and in a window shows the sidebar with colours on."""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import bpy  # noqa: E402

from gigasplat.studio import addon  # noqa: E402


def _args() -> dict:
    if "--" not in sys.argv or sys.argv.index("--") + 1 >= len(sys.argv):
        return {}
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    args = _args()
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
    if bpy.app.background:
        return
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces[0]
                space.show_region_ui = True
                space.shading.type = "MATERIAL"
                space.clip_end = 100000.0


main()
