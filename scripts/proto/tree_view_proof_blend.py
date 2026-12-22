"""S15 C2 proof, inside Blender on a built tree.blend (background):

    blender -b tree.blend --python tree_view_proof_blend.py -- <out dir> [ground_z]

At the last slider step, two views like the C1 study: «eye» (1.6 m over the ground, 10 m behind the trunk, level
along the first picture's forward, fov 75) and «above» (the whole tree from behind and above, fov 70). Each is
rendered in Workbench Solid / TEXTURE / flat light (the Studio's viewport mode) with everything shown, and «eye»
once more with the scene alone. Pixels: the newest camera's picture centre and the first node's sphere (projected
into «above»), and the scene's colour share (max - min channel > 30) in the scene-alone render. Writes
``views.json`` (the two c2w for the Studio window) and ``proof.json``.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
out = Path(argv[0])
out.mkdir(parents=True, exist_ok=True)
sc, vl = bpy.context.scene, bpy.context.view_layer
n = int(sc["gs_n"])
sc["gs_step"] = n
meta = json.loads(sc["gs_views"])
first_cam = next(o for o in bpy.data.objects if o.name.startswith("#001 ") and o.name.endswith("камера"))
F = -np.array(first_cam.matrix_world.to_3x3().col[2])
f = np.array([F[0], F[1], 0.0])
f /= np.linalg.norm(f)
nodes = np.array([list(o.location) for o in bpy.data.collections["Ветви и узлы"].objects if o.name.startswith("узел")])
trunk = np.array(first_cam.matrix_world.translation)
ground = float(argv[1]) if len(argv) > 1 else float(trunk[2])
centre = nodes.mean(0)
spread = float(np.linalg.norm(nodes - centre, axis=1).max())


def look(eye, target):
    d = np.asarray(target, float) - np.asarray(eye, float)
    d /= np.linalg.norm(d)
    right = np.cross(d, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, d)
    m = np.eye(4)
    m[:3, :3] = np.stack([right, up, -d], 1)
    m[:3, 3] = eye
    return m.tolist()


eye = trunk - 10.0 * f
eye[2] = ground + 1.6
tgt = centre + 6.0 * f
views = {"eye": dict(c2w=look(eye, eye + f), fov=75.0),
         "above": dict(c2w=look(tgt - (2.5 * spread + 8.0) * f + np.array([0, 0, 1.8 * spread + 8.0]), tgt), fov=70.0)}
(out / "views.json").write_text(json.dumps(views, indent=1), encoding="utf-8")

cam = bpy.data.objects.new("proof", bpy.data.cameras.new("proof"))
sc.collection.objects.link(cam)
cam.data.sensor_fit, cam.data.clip_start, cam.data.clip_end = "HORIZONTAL", 0.05, 5000.0
sc.camera = cam
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light, sh.color_type = "FLAT", "TEXTURE"
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1280, 720, 100
sc.render.film_transparent = False
sc.render.image_settings.color_mode = "RGB"


def render(name, view, scene_only=False):
    for lc in vl.layer_collection.children:
        lc.exclude = scene_only and lc.name != "Сцена"
    cam.matrix_world = Matrix(view["c2w"])
    cam.data.angle = math.radians(view["fov"])
    sc.render.filepath = str(out / f"{name}.png")
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(sc.render.filepath)
    w, h = img.size
    return np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1, :, :3]  # top row first


def px_at(img, p):
    v = world_to_camera_view(sc, cam, Vector(p))
    h, w = img.shape[:2]
    r, c = int((1 - v.y) * h), int(v.x * w)
    if not (0 <= r < h and 0 <= c < w and v.z > 0):
        return None
    return dict(row=r, col=c, rgb=(img[r, c] * 255 + 0.5).astype(int).tolist())


res = {"n": n, "trunk": trunk.round(3).tolist(), "ground_z": ground, "spread": round(spread, 2)}
a = render("render_above", views["above"])
newest = meta[-1]
plane = next(o for o in bpy.data.objects if o.name == f"#{newest['order']:03d} {newest['id']} картинка")
dg = bpy.context.evaluated_depsgraph_get()
pe = plane.evaluated_get(dg)
pc = sum((pe.matrix_world @ v.co for v in pe.data.vertices), Vector()) / 4
im = bpy.data.images[newest["image"]]
iw, ih = im.size
ipx = np.array(im.pixels[:], np.float32).reshape(ih, iw, -1)
res["newest_camera"] = dict(view=newest["id"], picture_centre_in_render=px_at(a, pc),
                            picture_centre_in_image=(ipx[ih // 2, iw // 2, :3] * 255 + 0.5).astype(int).tolist(),
                            colour=newest["color"])
n0 = next(o for o in bpy.data.collections["Ветви и узлы"].objects if o.name.startswith("узел"))
res["first_node"] = dict(name=n0.name, px=px_at(a, n0.location),
                         material=[round(x, 3) for x in n0.data.materials[0].diffuse_color[:3]])
e = render("render_eye", views["eye"])
s = render("render_eye_scene_only", views["eye"], scene_only=True)
# «trunk»: 0.8 m behind the trunk at its height (the S15 v2 trunk stands under the corrected ground, so the eye and
# above views see only the scene): the ball of pictures in front, the scene around. The nearest picture's centre
# must show its own picture.
views["trunk"] = dict(c2w=look(trunk - 0.8 * f, trunk), fov=60.0)
t = render("render_trunk", views["trunk"])
cpos = Vector(views["trunk"]["c2w"][0][3:] + views["trunk"]["c2w"][1][3:] + views["trunk"]["c2w"][2][3:])
best, seen, match = None, 0, []
for m in meta:
    pl = bpy.data.objects[f"#{m['order']:03d} {m['id']} картинка"].evaluated_get(dg)
    c = sum((pl.matrix_world @ v.co for v in pl.data.vertices), Vector()) / 4
    p = px_at(t, c)
    if p and (best is None or (c - cpos).length < best[0]):
        best = ((c - cpos).length, m, p)
    if p:  # every picture centre in the frame vs its image's centre (occluded ones differ)
        seen += 1
        im = bpy.data.images[m["image"]]
        iw, ih = im.size
        ip = (np.array(im.pixels[:], np.float32).reshape(ih, iw, -1)[ih // 2, iw // 2, :3] * 255 + 0.5).astype(int)
        if np.abs(ip - np.array(p["rgb"])).max() <= 40:
            match.append(dict(view=m["id"], render=p["rgb"], image=ip.tolist()))
res["trunk_pictures"] = dict(centres_in_frame=seen, matching_their_image=len(match), first=match[:3])
if best:
    im = bpy.data.images[best[1]["image"]]
    iw, ih = im.size
    ip = np.array(im.pixels[:], np.float32).reshape(ih, iw, -1)[ih // 2, iw // 2, :3]
    res["trunk_nearest_picture"] = dict(view=best[1]["id"], dist_m=round(best[0], 3), in_render=best[2],
                                        in_image=(ip * 255 + 0.5).astype(int).tolist())
(out / "views.json").write_text(json.dumps(views, indent=1), encoding="utf-8")
for name, img in (("eye", e), ("eye_scene_only", s), ("above", a), ("trunk", t)):
    b = (img * 255).astype(int)
    chroma = b.max(2) - b.min(2)
    res[name] = dict(colour_share=round(float((chroma > 30).mean()), 4), mean=b.reshape(-1, 3).mean(0).round(1).tolist(),
                     centre=b[b.shape[0] // 2, b.shape[1] // 2].tolist())
(out / "proof.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
print("PROOF DONE", json.dumps(res, ensure_ascii=False))
