"""Step 2 (light): build work/web/web_light.blend in a BACKGROUND Blender under the memory guard. Offline, no key.

    python -m gigasplat.memguard --limit-gb 4 -- <blender.exe> -b --python scripts/web_import/blender_build_light.py -- work/web

Needs the Atlas extension 0.1.4 installed and enabled (user_default repository; online access stays off) and
work/web/display_plan.json from light_prep.py. The scene "web" holds:
- every frame as an Atlas camera with its image and a point cloud (the extension's `project.import`), names
  "web NNN" in generation order; the cloud keeps only the planned even pixel grid with confidence >= conf_min
  (about 18k points per frame; the stored depth and image stay full size);
- the splats cut to 500k, imported natively (Blender's SPZ importer converts RUB to Blender axes);
- his path as an orange line through the camera centres; Solid shading with the colour attribute.
Collections of its own: "web cameras (Atlas)", "web splats", "web path".
"""
import importlib
import json
import math
import pathlib
import sys
import time

import bpy
import numpy as np
from mathutils import kdtree

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

ROOT = wi_out.out_dir().resolve()
TAG = wi_out.tag(ROOT)  # "web" for work/web; scene, collection, camera and .blend names
plan = json.loads((ROOT / "display_plan.json").read_text(encoding="utf-8"))
EXT = "bl_ext.user_default.worldlabs_atlas"
t0 = time.time()


def atlas(command, **args):
    bpy.ops.atlas.command(request_json=json.dumps({"command": command, "args": args}))
    response = json.loads(bpy.context.window_manager.atlas_result)
    if not response["ok"]:
        raise RuntimeError(response["error"]["message"])
    return response["result"]


if EXT not in bpy.context.preferences.addons:
    bpy.ops.preferences.addon_enable(module=EXT)  # this session only; preferences are not saved
if not hasattr(bpy.ops, "atlas") or "command" not in dir(bpy.ops.atlas):
    raise SystemExit("the Atlas extension is not enabled in this Blender")
if bpy.app.online_access:
    print("note: Blender online access is on; this script makes no Atlas call either way")

sc = bpy.context.scene
sc.name = TAG
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
store = ROOT / "atlas_store_light"
store.mkdir(exist_ok=True)
sc.atlas.cache_dir = str(store)
sc.render.resolution_x, sc.render.resolution_y = 1280, 720

points = importlib.import_module(EXT + ".points")
original = points.create
queue = list(plan["per_frame"])
conf_min = float(plan["conf_min"])


def budgeted(scene, camera, rgb, depth, confidence, intr):
    step = queue.pop(0)
    d = np.array(depth, dtype=np.float32, copy=True)
    h, w = d.shape[:2]
    keep = np.zeros((h, w), bool)
    keep[::step["stride"], ::step["stride"]] = True
    if confidence is not None:
        keep &= np.asarray(confidence, np.float32).reshape(h, w) >= conf_min
    d.reshape(h, w)[~keep] = np.nan
    return original(scene, camera, rgb, d, confidence, intr)


points.create = budgeted
try:
    res = atlas("project.import", path=str(ROOT / "cameras.json"))
finally:
    points.create = original
print("imported", len(res.get("frameIds", [])), "frames in", round(time.time() - t0, 1), "s")

cams = sorted((o for o in sc.objects if o.type == "CAMERA" and o.atlas_frame.id), key=lambda o: o.atlas_frame.order)
owned = next(c for c in sc.collection.children if c.get("atlas_scene_id") == sc.atlas.scene_id)
owned.name = f"{TAG} cameras (Atlas)"
n_points = 0
for k, cam in enumerate(cams):
    cam.name, cam.data.name = f"{TAG} {k:03d}", f"{TAG} {k:03d} lens"
    cam.data.display_size = 0.6
    cam.show_name = len(cams) <= 20          # a short walk: the numbers along the path stay readable
    if cam.atlas_frame.cloud is not None:
        cam.atlas_frame.cloud.name = f"{TAG} {k:03d} points"
        n_points += len(cam.atlas_frame.cloud.data.points)
for k, e in enumerate(o for o in owned.objects if o.type == "EMPTY"):
    e.name = f"{TAG} capture {k + 1}"

path_coll = bpy.data.collections.new(f"{TAG} path")
sc.collection.children.link(path_coll)
curve = bpy.data.curves.new(f"{TAG} path", "CURVE")
curve.dimensions, curve.bevel_depth = "3D", 0.15
spl = curve.splines.new("POLY")
spl.points.add(len(cams) - 1)
for p, cam in zip(spl.points, cams):
    p.co = (*cam.matrix_world.translation, 1.0)
mat = bpy.data.materials.new(f"{TAG} path")
mat.diffuse_color = (1.0, 0.45, 0.0, 1.0)
curve.materials.append(mat)
path_coll.objects.link(bpy.data.objects.new(f"{TAG} path", curve))

if plan.get("splats_file"):
    splat_coll = bpy.data.collections.new(f"{TAG} splats")
    sc.collection.children.link(splat_coll)
    before = set(bpy.data.objects)
    bpy.ops.wm.spz_import(filepath=str(ROOT / "splats" / plan["splats_file"]))
    for o in set(bpy.data.objects) - before:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        splat_coll.objects.link(o)
        o.name = f"{TAG} splats (display 500k)"
    splat = next(iter(splat_coll.objects))
    n_splats = len(splat.data.attributes["position"].data)
else:
    splat, n_splats = None, 0               # no splats run: the frames' depth clouds above are the scene
    print("no splats in this walk: the scene is drawn by the depth points of the frames")
memguard_points = n_points + n_splats


def world_positions(obj, k=None):
    attr = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.attributes["position"]
    buf = np.empty(len(attr.data) * 3, np.float32)
    attr.data.foreach_get("vector", buf)
    xyz = buf.reshape(-1, 3).astype(np.float64)
    if k is not None and len(xyz) > k:
        xyz = xyz[np.random.default_rng(0).choice(len(xyz), k, replace=False)]
    m = np.array(obj.matrix_world, dtype=np.float64)
    return xyz @ m[:3, :3].T + m[:3, 3]


# alignment of the splats with the frames' point clouds: nearest neighbours, as imported and for the y-down trap
align = {}
if splat is not None:
    pts = np.concatenate([world_positions(c.atlas_frame.cloud, 3000) for c in cams if c.atlas_frame.cloud])
    tree = kdtree.KDTree(len(pts))
    for i, p in enumerate(pts):
        tree.insert(p, i)
    tree.balance()
    s = world_positions(splat, 20000)
    cams_c = np.array([c.matrix_world.translation for c in cams])
    near = np.linalg.norm(s[:, None] - cams_c[None], axis=2).min(1) < 40
    for name, rot in (("as imported", np.eye(3)), ("turned 180 about X", np.diag([1.0, -1, -1])),
                      ("turned 180 about Z", np.diag([-1.0, -1, 1]))):
        d = np.array([tree.find(v)[2] for v in s[near] @ rot.T])
        align[name] = {"median": float(np.median(d)), "p90": float(np.percentile(d, 90))}
    print("alignment (splats within 40 of a camera -> nearest frame point):",
          {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in align.items()})

for scr in bpy.data.screens:
    for area in scr.areas:
        if area.type == "VIEW_3D":
            sh = area.spaces.active.shading
            sh.type, sh.color_type = "SOLID", "VERTEX"
            area.spaces.active.clip_end = 5000
sc.camera = cams[0]
out = ROOT / f"{TAG}_light.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
(ROOT / "build_light.json").write_text(json.dumps({"cameras": len(cams), "points": n_points, "splats": n_splats,
                                                   "alignment": align, "seconds": round(time.time() - t0, 1)},
                                                  indent=1), encoding="utf-8")
print(f"saved {out.name}: {len(cams)} cameras, {n_points:,} cloud points, {n_splats:,} splats, "
      f"{out.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.0f} s")
