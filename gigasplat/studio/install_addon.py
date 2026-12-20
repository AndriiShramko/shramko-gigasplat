"""Inside Blender (``blender -b --python install_addon.py -- <json>``): copy the add-on into the user's add-ons
folder with its config, enable it and save the preferences. Prints ``GIGASPLAT_INSTALL {json}``."""
import json
import shutil
import sys
from pathlib import Path

import addon_utils
import bpy

args = json.loads(sys.argv[sys.argv.index("--") + 1])
dest_dir = Path(bpy.utils.user_resource("SCRIPTS", path="addons", create=True))
dest = dest_dir / f"{args['name']}.py"
shutil.copyfile(args["src"], dest)
dest.with_suffix(".json").write_text(json.dumps(args["config"]), encoding="utf-8")
if str(dest_dir) not in sys.path:  # a folder created just now is not on the path of this session yet
    sys.path.append(str(dest_dir))
addon_utils.modules_refresh()
mod = addon_utils.enable(args["name"], default_set=True, persistent=True)
if mod is None:
    raise RuntimeError(f"Blender could not enable {dest}")
bpy.ops.wm.save_userpref()
print("GIGASPLAT_INSTALL " + json.dumps({"file": str(dest), "blender": bpy.app.version_string}))
