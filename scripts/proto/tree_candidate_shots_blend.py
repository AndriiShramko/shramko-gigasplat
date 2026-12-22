"""S16 C5: headless shots of a built growth tree.blend, for the lead before he swaps the maintainer's window
(no window is opened). Inside Blender, background:

    blender -b tree.blend --python tree_candidate_shots_blend.py -- <out dir>

At the last slider step, Workbench Solid / TEXTURE / flat light (the Studio's viewport mode):

- ``above_order.png``: the whole tree from above and behind (oblique), coloured by order (blue first, red last);
  ``above_order_tree.png`` the same without the scene points (in case the scene hides the tree);
- ``side_tier.png``: from the side, level, coloured by height tier, tree alone (the scene world would stand between);
- ``trunk_cam.png``: through the trunk camera #001, coloured by order; every object of the trunk node is hidden (its
  sphere, the frusta, pictures and numbers of all its views and its branch tubes start at the apex and fill the lens).

Writes ``shots.json`` (each shot's c2w and fov, the tree's extent, visible views). The file is not saved.
"""
import json
import math
import re
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_blend as gtb  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
out = Path(argv[0]).resolve()  # Blender reads a relative render path from the drive root, not the cwd
out.mkdir(parents=True, exist_ok=True)
sc, vl = bpy.context.scene, bpy.context.view_layer
n = int(sc["gs_n"])
sc["gs_step"] = n
cams = [o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("#") and o.name.endswith("камера")]
first = next(o for o in cams if o.name.startswith("#001 "))
P = np.array([list(o.matrix_world.translation) for o in cams])
centre = (P.min(0) + P.max(0)) / 2
radius = max(5.0, float(np.linalg.norm(P - centre, axis=1).max()))
F = -np.array(first.matrix_world.to_3x3().col[2])
F[2] = 0.0
F = F / (np.linalg.norm(F) or 1.0) if np.linalg.norm(F) > 1e-6 else np.array([0.0, 1.0, 0.0])
S = np.cross(F, [0.0, 0.0, 1.0])


def look(eye, target):
    d = np.asarray(target, float) - eye
    d /= np.linalg.norm(d)
    x = np.cross(d, [0.0, 0.0, 1.0])
    x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-6 else np.array([1.0, 0.0, 0.0])
    y = np.cross(x, d)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x, y, -d, eye
    return M.tolist()


cam = bpy.data.objects.new("shot", bpy.data.cameras.new("shot"))
sc.collection.objects.link(cam)
cam.data.sensor_fit, cam.data.clip_start, cam.data.clip_end = "HORIZONTAL", 0.05, 5000.0
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light, sh.color_type = "FLAT", "TEXTURE"
sc.render.resolution_percentage = 100
sc.render.film_transparent = False
sc.render.image_settings.color_mode = "RGB"  # the tree file is saved with BW


def render(name, view=None, colour="order", scene_shown=True, res=(1600, 900)):
    gtb.apply_colours(sc, colour)
    for lc in vl.layer_collection.children:
        lc.exclude = lc.name == gtb.SCENE_C and not scene_shown
    if view is None:
        sc.camera = first
    else:
        sc.camera = cam
        cam.matrix_world = Matrix(view["c2w"])
        cam.data.angle = math.radians(view["fov"])
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = str(out / f"{name}.png")
    bpy.ops.render.render(write_still=True)
    return sc.render.filepath


views = {
    "above_order": dict(c2w=look(centre - 1.3 * radius * F + np.array([0, 0, 2.0 * radius]), centre), fov=70.0),
    "side_tier": dict(c2w=look(centre + 2.4 * radius * S, centre), fov=60.0),
}
res = {"n": n, "views": len(cams), "centre": centre.round(3).tolist(), "radius_m": round(radius, 2), "shots": {}}
res["shots"]["above_order"] = dict(views["above_order"], file=render("above_order", views["above_order"]))
res["shots"]["above_order_tree"] = dict(views["above_order"], file=render("above_order_tree", views["above_order"],
                                                                         scene_shown=False))
# from the side the scene (a whole world around the tree) stands between the camera and the tree: tree alone
res["shots"]["side_tier"] = dict(views["side_tier"], file=render("side_tier", views["side_tier"], colour="tier",
                                                                 scene_shown=False))
# through the trunk camera: every object of the trunk node (its sphere, the frusta, pictures and numbers of all its
# views, which share the apex) sits around the lens and fills the frame; hide them, keep the branch lines
meta = json.loads(sc["gs_views"])
node = next(v["node"] for v in meta if int(v["order"]) == 1)
tok = re.compile(rf"(^|\s){re.escape(node)}(-|\s|$)")
own = [o for o in bpy.data.objects if o is not first and tok.search(o.name)]  # incl. its branch tubes (from the apex)
for o in own:
    if o.animation_data:  # the slider's drivers set hide_render on every evaluation
        o.animation_data_clear()
    o.hide_render = True
first.data.clip_start = 0.05
w, h = 1280, int(round(1280 * meta[0].get("h", 270) / meta[0].get("w", 480)))
res["shots"]["trunk_cam"] = dict(camera=first.name, node=node, hidden_own=len(own),
                                 file=render("trunk_cam", res=(w, h)))
(out / "shots.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("SHOTS", json.dumps({k: v["file"] for k, v in res["shots"].items()}, ensure_ascii=False))
