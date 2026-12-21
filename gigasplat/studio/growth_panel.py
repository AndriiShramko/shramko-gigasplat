"""Sidebar panel «Рост деревом» (View3D › Sidebar › tab «Gigasplat») for a growth tree.blend
(scripts/proto/growth_tree_show.py blend).

The file carries everything the panel needs: the slider is the scene custom property ``gs_step`` (1..N, drivers
on the views' visibility are simple expressions), ``gs_views`` lists the generated views by order, ``gs_view`` the
overview. The Studio add-on registers this panel on every start (``addon.register``), so it is there whenever
the file opens in a Studio window, and a load handler opens the sidebar on this tab, frames the tree and shows the
pictures in the Solid view (colour type TEXTURE, flat light). Without the add-on the slider still works from Scene › Custom Properties.
"""
from __future__ import annotations

import json

import bpy
from bpy.app.handlers import persistent

STEP = "gs_step"
TAB = "Gigasplat"
DIR_RU = {"F": "вперёд", "R": "вправо", "L": "влево", "U": "вверх", "D": "вниз", "B": "назад"}
_CACHE: dict = {}


def is_tree(scene) -> bool:
    return scene is not None and STEP in scene.keys() and "gs_views" in scene.keys()


def views(scene) -> dict:
    raw = scene["gs_views"]
    if _CACHE.get("raw") != raw:
        _CACHE.update(raw=raw, views={int(v["order"]): v for v in json.loads(raw)})
    return _CACHE["views"]


def dir_ru(d: str) -> str:
    base = d.rstrip("0123456789")
    return DIR_RU.get(base, base) + (f" {d[len(base):]}" if d[len(base):] else "")


def caption(v: dict) -> str:
    known = "фото" if v["order"] == 1 else f"известно {round(100 * v['known'])} %"
    return f"#{v['order']} · узел {v['node']} · {dir_ru(v['dir'])} · {known}"


class GIGASPLAT_PT_growth(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", TAB
    bl_label = "Рост деревом"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return is_tree(context.scene)

    def draw(self, context):
        scene, layout = context.scene, self.layout
        n = int(scene.get("gs_n", 1))
        step = int(scene[STEP])
        col = layout.column()
        col.scale_y = 2.2
        col.prop(scene, f'["{STEP}"]', text="Шаг генерации", slider=True)
        layout.label(text=f"Показаны картинки 1…{step} из {n}")
        v = views(scene).get(step)
        if v is None:
            layout.label(text=f"нет картинки с номером {step}", icon="ERROR")
            return
        box = layout.box()
        row = box.row()
        row.scale_y = 1.4
        row.label(text=caption(v))
        img = bpy.data.images.get(v["image"])
        pv = img.preview if img is not None else None
        if pv is None:
            box.label(text="нет превью картинки", icon="ERROR")
            return
        unit = 20.0 * context.preferences.system.ui_scale
        scale = max(5.0, (context.region.width - 1.6 * unit) / unit)
        box.template_icon(icon_value=pv.icon_id, scale=scale)  # a square button: squeezing it shrinks the picture
        box.label(text="Белая рамка — новейшая картинка")


def _draw_overlay():
    """The newest picture large in the 3D view's lower left corner (30 % of the view's width), framed in its colour,
    with its caption: the sidebar is too narrow to judge a picture."""
    ctx = bpy.context
    scene, region = ctx.scene, ctx.region
    if not is_tree(scene) or region is None:
        return
    v = views(scene).get(int(scene[STEP]))
    img = bpy.data.images.get(v["image"]) if v else None
    if img is None or not img.size[0]:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    try:
        tex = gpu.texture.from_image(img)
    except Exception:  # noqa: BLE001 - a missing file: no overlay
        return
    ui = ctx.preferences.system.ui_scale
    w = region.width * 0.30
    h = w * img.size[1] / img.size[0]
    x, y = 16 * ui, 16 * ui
    quad = ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
    try:  # the texture samples linear: back to sRGB, or the picture shows darker than it is
        sh = gpu.shader.from_builtin("IMAGE_SCENE_LINEAR_TO_REC709_SRGB")
    except (ValueError, TypeError):
        sh = gpu.shader.from_builtin("IMAGE")
    sh.bind()
    sh.uniform_sampler("image", tex)
    batch_for_shader(sh, "TRI_FAN", {"pos": quad, "texCoord": ((0, 0), (1, 0), (1, 1), (0, 1))}).draw(sh)
    line = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.line_width_set(4.0)
    line.bind()
    line.uniform_float("color", (*v["color"], 1.0))
    batch_for_shader(line, "LINE_LOOP", {"pos": quad}).draw(line)
    gpu.state.line_width_set(1.0)
    blf.size(0, 20 * ui)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0.0, 0.0, 0.0, 1.0)
    blf.position(0, x, y + h + 10 * ui, 0)
    blf.draw(0, caption(v))
    blf.disable(0, blf.SHADOW)


_HANDLES: list = []


def set_step(step: int) -> dict:
    """Set the slider as dragging it does (tag the scene so the drivers run) and redraw; report what shows."""
    scene = bpy.context.scene
    if not is_tree(scene):
        return {"error": "not a growth tree file"}
    scene[STEP] = int(step)
    scene.update_tag()
    bpy.context.view_layer.update()
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            area.tag_redraw()
    tc = bpy.data.collections.get("Дерево генерации")
    shown = sum(any(o.visible_get() for o in c.objects if o.name.endswith("картинка")) for c in tc.children
                if c.name.startswith("#")) if tc else -1
    return {"step": int(scene[STEP]), "views_shown": shown, "n": int(scene.get("gs_n", 0))}


def setup_window(step: int | None = None) -> dict:
    """Sidebar open on the tab, Solid view with textures and flat light, the saved overview."""
    from mathutils import Euler

    scene = bpy.context.scene
    if not is_tree(scene):
        return {"error": "not a growth tree file"}
    view = json.loads(scene.get("gs_view", "{}"))
    n_areas = 0
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.show_region_ui = True
            space.shading.type = "SOLID"
            space.shading.color_type = "TEXTURE"
            space.shading.light = "FLAT"
            space.clip_start, space.clip_end = 0.05, 5000.0
            space.overlay.show_floor = False
            space.overlay.show_axis_x = space.overlay.show_axis_y = False
            r3 = space.region_3d
            if r3 is not None and view:
                r3.view_perspective = "PERSP"
                r3.view_location = view["centre"]
                r3.view_distance = view["distance"]
                r3.view_rotation = Euler(view["euler"], "XYZ").to_quaternion()
            n_areas += 1
    try:
        from gigasplat.studio import bridge

        bridge.open_sidebar_tab_soon()
    except Exception:  # noqa: BLE001 - the tab is a convenience; the panel works on any tab
        pass
    res = set_step(step if step is not None else int(scene[STEP]))
    res["areas"] = n_areas
    return res


def _setup_soon():
    if not bpy.app.background and is_tree(bpy.context.scene):
        bpy.app.timers.register(lambda: (setup_window(), None)[1], first_interval=0.6)


@persistent
def _on_load(_dummy=None):
    _setup_soon()


def register():
    if not hasattr(bpy.types, GIGASPLAT_PT_growth.__name__):
        bpy.utils.register_class(GIGASPLAT_PT_growth)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    if not _HANDLES and not bpy.app.background:
        _HANDLES.append(bpy.types.SpaceView3D.draw_handler_add(_draw_overlay, (), "WINDOW", "POST_PIXEL"))
    _setup_soon()  # Studio opens the file before the add-on registers: set the window up for it now


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    while _HANDLES:
        bpy.types.SpaceView3D.draw_handler_remove(_HANDLES.pop(), "WINDOW")
    if hasattr(bpy.types, GIGASPLAT_PT_growth.__name__):
        bpy.utils.unregister_class(GIGASPLAT_PT_growth)
