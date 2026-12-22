"""Render the t2 window's point world from his cameras (background Blender on a COPY of t2.blend, never saves).

    blender -b <copy.blend> --python scripts/proto/t2_world_render.py -- <out_dir> [--obj NAME] 000 005

Only «Сцена точки» is rendered (Workbench, flat light, colour attribute, black background) through the camera
«Путь Андрея: 11 кадров NNN камера» at 1280 x 720, into <out_dir>/render_NNN.png. The overlay with his image is
t2_world_check.py --overlay.
"""
import pathlib
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
out, frames = pathlib.Path(argv[0]), argv[1:]
obj_name = "Сцена точки"
if frames and frames[0] == "--obj":   # SH-T2e: another world object (-- <out_dir> --obj «Черновой сплав точки» 000)
    obj_name, frames = frames[1], frames[2:]
out.mkdir(parents=True, exist_ok=True)
sc = bpy.context.scene
pts = bpy.data.objects[obj_name]
cams = {n: bpy.data.objects[f"Путь Андрея: 11 кадров {n} камера"] for n in frames}
for ob in list(bpy.data.objects):   # labels / frusta still rendered with hide_render: drop them from this copy
    if ob is not pts and ob not in cams.values():
        bpy.data.objects.remove(ob, do_unlink=True)
pts.hide_render = pts.hide_viewport = False
pts.hide_set(False)
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "FLAT"
sc.display.shading.color_type = "VERTEX"
if sc.world is None:
    sc.world = bpy.data.worlds.new("black")
sc.world.color = (0, 0, 0)
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1280, 720, 100
sc.render.film_transparent = False
sc.render.image_settings.file_format = "PNG"
for n in frames:
    cam = cams[n]
    cam.data.sensor_fit = "HORIZONTAL"
    sc.camera = cam
    sc.render.filepath = str(out / f"render_{n}.png")
    bpy.ops.render.render(write_still=True)
    print("RENDER_OK", n, sc.render.filepath, round(cam.data.angle * 57.29578, 3))
