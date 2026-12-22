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
import sys
from pathlib import Path

import bpy
from bpy.app.handlers import persistent

STEP = "gs_step"
CAM_SIZE = "gs_cam_size"  # «Размер камер» (growth_tree_blend.pivot_at_apex): frusta, pictures, numbers × this
LABEL_MIN_PX = 13  # a number smaller than this on screen is drawn again by the overlay at this size
TAB = "Gigasplat"
_CACHE: dict = {}


def is_tree(scene) -> bool:
    return scene is not None and STEP in scene.keys() and "gs_views" in scene.keys()


def views(scene) -> dict:
    raw = scene["gs_views"]
    if _CACHE.get("raw") != raw:
        _CACHE.update(raw=raw, views={int(v["order"]): v for v in json.loads(raw)})
    return _CACHE["views"]


def dir_ru(d: str) -> str:
    """Where the view looks, in words («смотрит вниз, назад»); arrows stay for the tier (C5, lead's note)."""
    return _nav().look_ru(d)


def caption(v: dict) -> str:
    """SH1: one formatter without bpy (``tree_nav.caption``): adds S20 request, sky and near shares."""
    return _nav().caption(v)


def gen_line(scene) -> str | None:
    """«генерация G из N · кадр k из m · запрос R» for the slider's view; None for a plan without generations."""
    return _nav().gen_line(views(scene), int(scene[STEP]))


def _nav():
    from gigasplat.studio import tree_nav

    return tree_nav


def colour_mode(scene) -> str:
    m = scene.get("gs_colour", "order")
    return m if m in _nav().MODES else "order"


def view_rgb(scene, v: dict):
    """The view's colour in the scene's colour mode (C4), or its tree colour in a file built before C4."""
    return (v.get("colors") or {}).get(colour_mode(scene), v["color"])


def tree_nodes(scene) -> dict:
    raw = scene.get("gs_nodes", "{}")
    if _CACHE.get("nodes_raw") != raw:
        _CACHE.update(nodes_raw=raw, nodes=json.loads(raw))
    return _CACHE["nodes"]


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
        gl = gen_line(scene)
        if gl:
            layout.label(text=gl)
        if CAM_SIZE in scene.keys():
            row = layout.row()
            row.scale_y = 1.5
            row.prop(scene, f'["{CAM_SIZE}"]', text="Размер камер", slider=True)
        if "gs_point_size" in scene.keys():
            row = layout.row(align=True)
            row.scale_y = 1.3
            row.prop(scene, '["gs_point_size"]', text="Размер точек сцены", slider=True)
            row.prop(scene, '["gs_show_scene"]', text="Показать сцену", toggle=True)
        if int(scene.get("gs_pruned", 0)) and "gs_show_pruned" in scene.keys():  # H10, off by default
            row = layout.row()
            row.prop(scene, '["gs_show_pruned"]', text=f"Показать отсохшие ({int(scene['gs_pruned'])})",
                     toggle=True)
        if hasattr(scene, "gs_colour_mode"):
            sp = layout.split(factor=0.22)  # names in full: three in a row were cut («уровень ве…»)
            sp.label(text="Цвет:")
            sp.column(align=True).prop(scene, "gs_colour_mode", expand=True)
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
        # the viewport overlay shows the newest picture large; here a smaller square leaves room for «План»
        scale = max(5.0, 0.6 * (context.region.width - 1.6 * unit) / unit)
        box.template_icon(icon_value=pv.icon_id, scale=scale)  # a square button: squeezing it shrinks the picture
        if "gs_file" in img:  # a planned view before render: its colour placeholder
            box.label(text="Картинки ещё нет (заглушка)", icon="TIME")
        box.label(text="Белая рамка — новейшая картинка")


def _draw_small_numbers(ctx, scene, region, ui, blf):
    """Minimum on-screen size of the view numbers: a 3D number (disc + text, scaled by «Размер камер») that comes out
    under LABEL_MIN_PX on screen is drawn again here, in screen pixels, at its place. 3D text itself cannot keep a
    screen size: Blender has no screen-space text object, and drivers cannot see the view's zoom."""
    rv3d = ctx.region_data
    if rv3d is None:
        return
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    from mathutils import Vector

    s = float(scene.get(CAM_SIZE, 1.0))
    step = int(scene[STEP])
    right = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
    px = LABEL_MIN_PX * ui
    blf.size(0, px)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 3, 0.0, 0.0, 0.0, 1.0)
    for order, v in views(scene).items():
        if order > step or "label" not in v:
            continue
        apex = Vector(v["apex"])
        p = apex + s * (Vector(v["label"]) - apex)
        c = location_3d_to_region_2d(region, rv3d, p)
        e = location_3d_to_region_2d(region, rv3d, p + right * (s * v["r"]))
        if c is None or e is None or (e - c).length * 2.0 >= px:
            continue
        txt = v.get("text", str(order))
        tw, th = blf.dimensions(0, txt)
        blf.color(0, *view_rgb(scene, v), 1.0)
        blf.position(0, c.x - tw / 2, c.y - th / 2, 0)
        blf.draw(0, txt)
    blf.disable(0, blf.SHADOW)


def _draw_marks(ctx, scene, region, ui, blf):
    """SH-T2b: numbers that must read from any side (his path frames 000-010 in «тест 2»): ``gs_marks`` lists
    [{o: 3D number object (hidden in the view, gives the place), v: its frame (eye icon), t: text, rgb, size}]: drawn
    here, facing the eye from any side, font from its 3D size on screen within MARK_MIN_PX..MARK_MAX_PX; numbers close
    on screen stack upwards."""
    raw = scene.get("gs_marks")
    rv3d = ctx.region_data
    if not raw or rv3d is None:
        return
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    from mathutils import Vector

    from gigasplat.studio import label_layout as ll

    right = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0.0, 0.0, 0.0, 1.0)
    drawn = []
    for mk in json.loads(raw):
        ob, vis = bpy.data.objects.get(mk["o"]), bpy.data.objects.get(mk.get("v", mk["o"]))
        if ob is None or vis is None or not vis.visible_get():  # «v»: the frame (eye icon); «o»: the hidden number
            continue
        p = Vector(mk["p"]) if "p" in mk else ob.matrix_world.translation  # hidden: matrix_world is not evaluated
        c = location_3d_to_region_2d(region, rv3d, p)
        if c is None:
            continue
        e = location_3d_to_region_2d(region, rv3d, p + right * mk.get("size", 1.0))
        px_3d = (e - c).length if e is not None else 0.0
        blf.size(0, ll.mark_px(px_3d / ui) * ui)
        tw, th = blf.dimensions(0, mk["t"])
        x, y = c.x - tw / 2, c.y - th / 2
        while any(abs(x - a) < tw + 4 * ui and abs(y - b) < th + 4 * ui for a, b in drawn):  # frames close on
            y += th + 4 * ui  # screen (his 000-002 from the side) stack upwards instead of overprinting
        drawn.append((x, y))
        blf.color(0, *mk.get("rgb", (1.0, 1.0, 1.0)), 1.0)
        blf.position(0, x, y, 0)
        blf.draw(0, mk["t"])
    blf.disable(0, blf.SHADOW)


def _draw_overlay():
    """The newest picture large in the 3D view's lower left corner (30 % of the view's width), framed in its colour,
    with its caption: the sidebar is too narrow to judge a picture."""
    ctx = bpy.context
    scene, region = ctx.scene, ctx.region
    if not is_tree(scene) or region is None:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    ui = ctx.preferences.system.ui_scale
    if _LIVE["await_draw"] is not None:
        _note_drawn()
    _draw_small_numbers(ctx, scene, region, ui, blf)
    _draw_marks(ctx, scene, region, ui, blf)
    v = views(scene).get(int(scene[STEP]))
    img = bpy.data.images.get(v["image"]) if v else None
    if img is None or not img.size[0] or "gs_file" in img:  # no picture yet: no large placeholder over the scene
        return
    try:
        tex = gpu.texture.from_image(img)
    except Exception:  # noqa: BLE001 - a missing file: no overlay
        return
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
    line.uniform_float("color", (*view_rgb(scene, v), 1.0))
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
    for o in list(bpy.context.view_layer.objects.selected):  # the selected point cloud draws an orange outline
        o.select_set(False)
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
    try:
        res["settings"] = str(load_fields(scene))
    except Exception as e:  # noqa: BLE001 - a broken settings.json shows in the panel, never as a crash
        _JOB["note"] = f"настройки не прочитаны: {e}"
    return res


# ------------------------------------------------------------------------------- C4 keys: cameras and nodes
FRAME_K = 8.0  # framing a camera: view distance = this × its frustum depth × «Размер камер» (its node's ball fits)
LOOK_CLIP_K = 1.6  # looking through a camera: near clip = this × frustum depth × «Размер камер»
_KEYMAPS: list = []


def frame_camera(scene, v: dict, cam, look: bool) -> int:
    """Every 3D view: look through ``cam`` (``look``), or leave the camera view and centre on the camera's frustum
    at FRAME_K × its depth, keeping the view's direction. Returns how many 3D views changed."""
    from mathutils import Vector

    s = float(scene.get(CAM_SIZE, 1.0))
    d = float(v.get("d", 0.2)) * s
    apex = Vector(v["apex"])
    centre = apex + Vector(v.get("fwd", (0.0, 0.0, -1.0))) * (0.5 * d)
    k = 0
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            if area.type != "VIEW_3D":
                continue
            r3 = area.spaces.active.region_3d
            if r3 is None:
                continue
            if look:
                # its own number disc and the node's other frusta sit within ~1.2 × depth of the apex and filled
                # the camera view (window proof C4): clip them, the scene beyond stays
                cam.data.clip_start = max(0.05, LOOK_CLIP_K * d)
                scene.camera = cam
                r3.view_perspective = "CAMERA"
            else:
                if r3.view_perspective == "CAMERA":
                    r3.view_perspective = "PERSP"
                r3.view_location = centre
                r3.view_distance = max(FRAME_K * d, 0.3)
            area.tag_redraw()
            k += 1
    return k


def navigate(action: str, look: bool = False) -> dict:
    """One key (``tree_nav.KEYS``): move «Шаг генерации» to the target camera, select it and frame it (``look``:
    also look through it). With generations (C6) Alt+→ / Alt+← select the first camera of the next / previous
    generation and set the step to its last view, so the whole generation shows. Returns what happened, for the
    operator's report and for the bridge."""
    scene = bpy.context.scene
    if not is_tree(scene):
        return {"error": "not a growth tree file"}
    vs = views(scene)
    step0 = int(scene[STEP])
    step, at, note = _nav().move(vs, tree_nodes(scene), step0, action)
    set_step(step)
    v = vs[at]
    cam = bpy.data.objects.get(v.get("cam") or f"#{at:03d} {v['id']} камера")
    vl = bpy.context.view_layer
    for o in list(vl.objects.selected):
        o.select_set(False)
    if cam is not None:
        cam.select_set(True)
        vl.objects.active = cam
    framed = frame_camera(scene, v, cam, look) if cam is not None else 0
    return dict(action=action, look=look, from_step=step0, step=step, at=at, gen=v.get("gen"), note=note,
                node=v["node"], camera=cam.name if cam else None, framed=framed)


def _nav_operator_class():
    nav = _nav()
    P = bpy.props
    ann = {"action": P.EnumProperty(name="Куда", items=[(a, nav.ACTION_RU[a], "") for a in nav.ACTIONS]),
           "look": P.BoolProperty(name="Смотреть через камеру", default=False)}

    def poll(cls, context):
        return is_tree(context.scene) and context.mode == "OBJECT"  # text edit mode keeps its own Alt+←/→

    def execute(self, context):
        r = navigate(self.action, self.look)
        if r.get("error"):
            self.report({"WARNING"}, r["error"])
            return {"CANCELLED"}
        msg = ((f"генерация {r['gen']} · " if r.get("gen") is not None else "") + f"#{r['at']} · узел {r['node']}"
               + (f" · {r['note']}" if r["note"] else ""))
        self.report({"INFO"}, msg)
        return {"FINISHED"}

    return type("GIGASPLAT_OT_tree_nav", (bpy.types.Operator,), {
        "__annotations__": ann, "bl_idname": "gigasplat.tree_nav", "bl_label": "Дерево: перейти к камере",
        "bl_description": "Шаг генерации на камеру (следующая, предыдущая, родитель, ветка, ствол, последняя)",
        "bl_options": {"REGISTER"}, "poll": classmethod(poll), "execute": execute})


GIGASPLAT_OT_tree_nav = _nav_operator_class()


def register_keys() -> int:
    """The add-on keymap «3D View»: Alt + →/←/↑/↓/Home/End, the same with Shift also looks through the camera."""
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None or _KEYMAPS:
        return len(_KEYMAPS)
    km = kc.keymaps.new(name="3D View", space_type="VIEW_3D")
    for action, key, alt, shift, look in _nav().keymap_items():
        kmi = km.keymap_items.new(GIGASPLAT_OT_tree_nav.bl_idname, key, "PRESS", alt=alt, shift=shift)
        kmi.properties.action = action
        kmi.properties.look = look
        _KEYMAPS.append((km, kmi))
    return len(_KEYMAPS)


def unregister_keys() -> None:
    while _KEYMAPS:
        km, kmi = _KEYMAPS.pop()
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):  # the keyconfig went away with the window
            pass


class GIGASPLAT_PT_growth_keys(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", TAB
    bl_label = "Клавиши (мышь над 3D-видом)"
    bl_parent_id = "GIGASPLAT_PT_growth"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return is_tree(context.scene)

    def draw(self, context):
        box = self.layout.box()
        col = box.column(align=True)
        for keys, what in _nav().HELP:
            sp = col.split(factor=0.42)
            sp.label(text=keys)
            sp.label(text=what)


def _colour_get(self):
    return _nav().MODES.index(colour_mode(self))


def _colour_set(self, i):
    mode = _nav().MODES[i]
    if is_tree(self):
        _proto().apply_colours(self, mode)
    self["gs_colour"] = mode
    _redraw()


def _colour_prop():
    return bpy.props.EnumProperty(name="Цвет", items=[(m, t, d) for m, t, d in _nav().COLOUR_MODES],
                                  get=_colour_get, set=_colour_set,
                                  description="Цвет номеров и рамок камер: порядок генерации, уровень ветки или ярус")


# --------------------------------------------------------------------------------------- «План (настройки)» (S15)
FIELDS = ("trunk_photo", "trunk_fov", "trunk_levels", "mid_fov", "mid_levels", "wide_fov", "overlap_pct", "skip_pct",
          "max_depth", "max_nodes", "max_views")
_JOB: dict = {"job": None, "note": ""}
DEBOUNCE_S = 1.0  # S16 live plan: a field change recounts after this quiet time
# live plan state: due (monotonic time to start), job (LivePlan), error, last (numbers of the shown plan), the
# timing of the last recount (field change -> plan -> cameras rebuilt -> first viewport draw)
_LIVE: dict = {"due": None, "job": None, "error": "", "loading": False, "t_change": None, "timing": None,
               "await_draw": None, "summary": None, "summary_key": None, "timer": False}


def _field_changed(self, context):
    """A plan field changed: on a v3 tree recount in the background after ``DEBOUNCE_S`` of quiet (S16 live)."""
    if _LIVE["loading"]:
        return
    scene = context.scene if context else bpy.context.scene
    if not is_tree(scene) or not _tp().is_v3(scene.get("gs_tree", "")):
        return
    live_request(DEBOUNCE_S)


def _plan_settings_class():
    """The fields as a PropertyGroup (built with type(): this module's postponed annotations would hide them)."""
    P = bpy.props
    up = dict(update=_field_changed)
    fov = dict(min=20.0, max=170.0, precision=0, step=500, **up)
    ann = {
        "trunk_photo": P.BoolProperty(name="фото", default=True, description="Ствол с углом самой фотографии", **up),
        "trunk_fov": P.FloatProperty(name="Угол ствола", default=60.0, **fov),
        "trunk_levels": P.IntProperty(name="Уровней с ним", default=1, min=0, max=10, **up),
        "mid_fov": P.FloatProperty(name="Средний угол", default=90.0, **fov),
        "mid_levels": P.IntProperty(name="Уровней с ним", default=1, min=0, max=10, **up),
        "wide_fov": P.FloatProperty(name="Широкий угол (все глубже)", default=120.0, **fov),
        "overlap_pct": P.IntProperty(name="Перекрытие соседних %", default=50, min=0, max=90, **up),
        "skip_pct": P.IntProperty(name="Пропускать, если известно больше %", default=90, min=50, max=100),
        "max_depth": P.IntProperty(name="Глубина", default=3, min=0, max=99, **up),
        "max_nodes": P.IntProperty(name="Узлов максимум", default=15, min=1, max=500, **up),
        "max_views": P.IntProperty(name="Бюджет видов (0 = без предела)", default=0, min=0, max=100000,
                                   description="Не больше стольких сгенерированных видов (max_views); 0 = без предела",
                                   **up),
        "extra": P.IntProperty(default=0),
        # S16d H7 trunk: narrow views (1 = the photo only), the rest of its sphere at one angle
        "trunk_narrow": P.IntProperty(name="Узких кадров у ствола", default=1, min=1, max=4,
                                      description="Сколько узких кадров у ствола (1 = только фото), trunk_narrow", **up),
        "trunk_fill_fov": P.FloatProperty(name="Угол остальных у ствола", default=120.0, min=60.0, max=120.0,
                                          precision=0, step=500, description="Угол остальных видов ствола, "
                                          "trunk_fill_fov", **up),
        # S16d H8–H10: views per node, pruning of dead ends
        "node_views_min": P.IntProperty(name="Камер в узле: мин", default=1, min=1, max=6,
                                        description="Не меньше стольких видов у узла (node_views_min)", **up),
        "node_views_max": P.IntProperty(name="Камер в узле: макс", default=12, min=1, max=12,
                                        description="Не больше стольких видов у узла (node_views_max)", **up),
        "prune": P.BoolProperty(name="Усушка (убрать лишние)", default=False,
                                description="Убрать тупиковые ветки и лишние виды после роста (prune)", **up),
        # C4 «Высота (ярусы)», S16d H5 settings under their own names; grey while the planner lacks them
        "tiers_up": P.IntProperty(name="Ярусов вверх", default=0, min=0, max=3, **up),
        "tier_dz_up": P.FloatProperty(name="Шаг вверх, м", default=2.5, min=0.1, max=20.0, precision=2, step=10,
                                      **up),
        "tier_density_up": P.FloatProperty(name="Плотность вверх", default=0.5, min=0.1, max=1.0, precision=2,
                                           step=5, description="Доля узлов яруса от узлов у земли (1.0 = как у земли)",
                                           **up),
        "tiers_down": P.IntProperty(name="Ярусов вниз", default=0, min=0, max=3, **up),
        "tier_dz_down": P.FloatProperty(name="Шаг вниз, м", default=2.5, min=0.1, max=20.0, precision=2, step=10,
                                        **up),
        "tier_density_down": P.FloatProperty(name="Плотность вниз", default=0.5, min=0.1, max=1.0, precision=2,
                                             step=5, description="Доля узлов яруса от узлов у земли (1.0 = как у "
                                             "земли)", **up),
        "ring_m": P.FloatProperty(name="Шаг колец, м", default=4.0, min=0.5, max=50.0, precision=1, step=50,
                                  description="Ширина кольца волны от ствола по пути (ring_m)", **up),
    }
    return type("GIGASPLAT_PG_tree_plan", (bpy.types.PropertyGroup,), {"__annotations__": ann})


GIGASPLAT_PG_tree_plan = _plan_settings_class()


def _tp():
    from gigasplat.studio import tree_plan

    return tree_plan


def _proto():
    p = str(Path(__file__).resolve().parents[2] / "scripts" / "proto")
    if p not in sys.path:
        sys.path.insert(0, p)
    import growth_tree_blend

    return growth_tree_blend


def load_fields(scene):
    """Fields from settings.json beside the tree (else the tree's own settings, else the defaults)."""
    tp, tj = _tp(), scene.get("gs_tree")
    if not tj or not hasattr(scene, "gs_plan"):
        return None
    sp = tp.settings_path(tj)
    f = tp.to_fields(tp.load(sp, tj))
    _LIVE["loading"] = True  # setting the fields here is not a user's change: no recount
    try:
        for k in FIELDS + ("extra",) + tp.WAIT_FIELDS:
            setattr(scene.gs_plan, k, f[k])
    finally:
        _LIVE["loading"] = False
    return sp


def fields(scene) -> dict:
    return {k: getattr(scene.gs_plan, k) for k in FIELDS + _tp().WAIT_FIELDS}


def save_fields(scene):
    tp, tj = _tp(), scene["gs_tree"]
    sp = tp.settings_path(tj)
    return tp.save(sp, tp.from_fields(fields(scene), tp.load(sp, tj)))


def _redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            area.tag_redraw()


def _wrap(text: str, width: int = 44) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


# ------------------------------------------------------------------- S16 live plan (tree.json v3), no subprocess
def live_request(delay_s: float = DEBOUNCE_S) -> None:
    """Recount the plan ``delay_s`` after now (a later change moves it again: debounce) and keep the timer running."""
    import time

    now = time.monotonic()
    _LIVE.update(due=now + delay_s, t_change=now, error="")
    if not bpy.app.timers.is_registered(_live_tick):
        _LIVE["timer"] = True
        bpy.app.timers.register(_live_tick, first_interval=0.1)
    _redraw()


def live_apply(lp) -> dict:
    """Main thread: write the new tree.json, rebuild only the camera collections (the scene stays), slider at N."""
    import time

    t = time.monotonic()
    tj = lp.write()
    r = _proto().rebuild(str(tj))
    res = set_step(int(bpy.context.scene["gs_n"]))
    rebuild_s = round(time.monotonic() - t, 2)
    _LIVE.update(summary=None, summary_key=None)
    timing = dict(plan_s=lp.seconds, grid_s=lp.grid_s, rebuild_s=rebuild_s, clear_s=r.get("clear_s"),
                  build_s=r.get("build_s"), views=r["views"], skipped=r["skipped"],
                  shown=res.get("views_shown"), change_to_rebuilt_s=round(time.monotonic() - _LIVE["t_change"], 2)
                  if _LIVE["t_change"] else None, change_to_drawn_s=None)
    _LIVE.update(timing=timing, await_draw=timing)
    return timing


def _live_tick():
    import time

    lp = _LIVE["job"]
    try:
        if lp is not None:
            if not lp.done:
                _redraw()
                return 0.25
            _LIVE["job"] = None
            if lp.error:
                _LIVE["error"] = lp.error
            else:
                live_apply(lp)
            _redraw()
        scene = bpy.context.scene
        if _LIVE["due"] is not None and time.monotonic() >= _LIVE["due"] and is_tree(scene):
            _LIVE["due"] = None
            tp, tj = _tp(), scene["gs_tree"]
            settings = tp.from_fields(fields(scene), tp.load(tp.settings_path(tj), tj))
            _LIVE["job"] = tp.LivePlan(tj, settings).start()
            _redraw()
            return 0.25
    except BaseException as e:  # noqa: BLE001 - shown in the panel, never a crash of the window
        _LIVE.update(job=None, due=None, error=f"{type(e).__name__}: {e}")
        _redraw()
    if _LIVE["due"] is None and _LIVE["job"] is None:
        _LIVE["timer"] = False
        return None
    return 0.25


def live_numbers(scene) -> dict | None:
    """The live numbers of the tree on screen (from its tree.json, cached by path and mtime)."""
    tj = scene.get("gs_tree")
    if not tj or not Path(tj).is_file():
        return None
    key = (tj, Path(tj).stat().st_mtime)
    if _LIVE["summary_key"] != key:
        _LIVE.update(summary=_tp().summary(json.loads(Path(tj).read_text(encoding="utf-8"))), summary_key=key)
    return _LIVE["summary"]


def _note_drawn():
    """The first viewport draw after a live rebuild: the new cameras are on screen."""
    import time

    t = _LIVE["await_draw"]
    if t is not None and _LIVE["t_change"] is not None:
        t["change_to_drawn_s"] = round(time.monotonic() - _LIVE["t_change"], 2)
        _LIVE["await_draw"] = None


class GIGASPLAT_PT_growth_plan(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", TAB
    bl_label = "План (настройки)"
    bl_parent_id = "GIGASPLAT_PT_growth"

    @classmethod
    def poll(cls, context):
        return is_tree(context.scene) and hasattr(context.scene, "gs_plan")

    def draw(self, context):
        scene, layout, tp = context.scene, self.layout, _tp()
        pg, job = scene.gs_plan, _JOB["job"]
        # counts, button and job state first: the sidebar cuts off the bottom of a long panel
        sch = tp.from_fields(fields(scene))["fov_schedule"]
        live = tp.is_v3(scene.get("gs_tree", ""))
        num = live_numbers(scene) if live else None
        if num:  # short lines: the sidebar cuts a long label in the middle («видо...о 760»)
            for i, ln in enumerate(_wrap(tp.summary_line(num), 30)):
                layout.label(text=ln, icon="OUTLINER_OB_CAMERA" if i == 0 else "BLANK1")
            layout.label(text="Уровень: сгенер. / пропущ.")
            lines = tp.levels_detail(num["levels"], 3)
            for ln in lines[:3]:  # a deep tree (49 levels) would push the state and the fields off the sidebar
                layout.label(text=ln)
            if len(lines) > 3:
                layout.label(text=f"… ещё {len(num['levels']) - 9} уровн. (всего {len(num['levels'])})")
            if tp.prune_line(num):  # H10: views before and after pruning
                layout.label(text=tp.prune_line(num))
            if num.get("tiers"):  # C4: nodes per height tier
                for ln in _wrap(_nav().tier_line(num["tiers"]), 30):
                    layout.label(text=ln)
        else:
            layout.label(text=tp.levels_line(json.loads(scene.get("gs_levels", "[]"))))
        layout.label(text=f"Схема углов: {tp.schedule_text(sch)}")
        row = layout.row(align=True)
        row.scale_y = 1.6
        row.operator("gigasplat.tree_plan_save", text="Сохранить", icon="FILE_TICK")
        if job and job.running:
            row.operator("gigasplat.tree_replan_cancel", text="Отменить", icon="CANCEL")
        else:
            row.operator("gigasplat.tree_replan", text="Пересчитать план", icon="FILE_REFRESH")
        if live:
            lp, tm = _LIVE["job"], _LIVE["timing"]
            box = layout.box()
            if lp is not None:
                box.label(text=f"считаю план в фоне: {lp.seconds:.0f} с", icon="TIME")
            elif _LIVE["due"] is not None:
                box.label(text="пересчёт через секунду после правки", icon="TIME")
            elif _LIVE["error"]:
                for i, ln in enumerate(_wrap(_LIVE["error"], 30)):
                    box.label(text=ln, icon="ERROR" if i == 0 else "BLANK1")
            elif tm:
                drawn = tm.get("change_to_drawn_s")
                box.label(text=f"план {tm['plan_s']:.1f} с · камеры {tm['rebuild_s']:.1f} с", icon="CHECKMARK")
                box.label(text=f"от правки до экрана {drawn if drawn is not None else tm['change_to_rebuilt_s']} с",
                          icon="BLANK1")
            else:
                box.label(text="правка поля пересчитывает план сама (через 1 с)", icon="INFO")
        msgs = []
        if job is not None:
            icon = {"error": "ERROR", "done": "CHECKMARK"}.get(job.state, "TIME")
            msgs.append((job.progress(), icon))
        if _JOB["note"]:
            msgs.append((_JOB["note"], "INFO"))
        for text, icon in msgs:
            box = layout.box()
            for i, ln in enumerate(_wrap(text)):
                box.label(text=ln, icon=icon if i == 0 else "BLANK1")
        col = layout.column(align=True)
        col.enabled = not (job and job.running)
        row = col.row(align=True)
        row.prop(pg, "trunk_photo", toggle=True)
        sub = row.row(align=True)
        sub.enabled = not pg.trunk_photo
        sub.prop(pg, "trunk_fov")
        missing = [k for k in tp.TRUNK_FIELDS if not tp.planner_has(k)]
        for k in tp.TRUNK_FIELDS:  # H7, grey until the planner has them
            row = col.row(align=True)
            row.enabled = k not in missing
            row.prop(pg, k)
        if missing:
            col.label(text="серые поля: ждёт планировщик", icon="TIME")
        col.prop(pg, "trunk_levels")
        col.separator()
        col.prop(pg, "mid_fov")
        col.prop(pg, "mid_levels")
        col.separator()
        col.prop(pg, "wide_fov")
        col.separator()
        col.prop(pg, "overlap_pct")
        col.prop(pg, "skip_pct", text="Пропускать, если известно > %")
        col.prop(pg, "max_depth")
        col.prop(pg, "max_nodes")
        col.prop(pg, "max_views")
        missing = [k for k in tp.NODE_FIELDS if not tp.planner_has(k)]
        for k in tp.NODE_FIELDS:  # H8–H10, grey until the planner has them; one per row («Камер в у…» was cut)
            row = col.row(align=True)
            row.enabled = k not in missing
            row.prop(pg, k)
        if missing:
            col.label(text="серые поля: ждёт планировщик", icon="TIME")
        if pg.extra:
            col.label(text=f"в файле ещё {pg.extra} промежуточн. угла: не показаны", icon="INFO")
        draw_tiers(layout.box(), pg, not (job and job.running))


def draw_tiers(box, pg, enabled=True):
    """C4 «Высота (ярусы)»: each field grey while the planner's ``settings_defaults()`` lacks its key."""
    tp = _tp()
    box.label(text="Высота (ярусы)", icon="SORT_DESC")
    missing = [k for k in tp.TIER_FIELDS if not tp.tier_available(k)]
    if missing:
        box.label(text="серые поля: ждёт планировщик", icon="TIME")
    col = box.column(align=True)
    col.enabled = enabled
    for group in (("tiers_up", "tier_dz_up", "tier_density_up"), ("tiers_down", "tier_dz_down", "tier_density_down"),
                  ("ring_m",)):
        for k in group:
            row = col.row(align=True)
            row.enabled = k not in missing
            row.prop(pg, k)
        col.separator()
    row = col.row(align=True)
    row.enabled = any(tp.tier_available(k) for k in ("tier_density_up", "tier_density_down"))
    row.operator("gigasplat.tree_tier_ground", text="Как у земли", icon="ALIGN_JUSTIFY")


class GIGASPLAT_OT_tree_tier_ground(bpy.types.Operator):
    bl_idname = "gigasplat.tree_tier_ground"
    bl_label = "Как у земли"
    bl_description = "Плотность ярусов вверх и вниз = 1.0 (столько же узлов, как у земли); план пересчитается сам"

    @classmethod
    def poll(cls, context):
        return is_tree(context.scene) and hasattr(context.scene, "gs_plan")

    def execute(self, context):
        pg, tp = context.scene.gs_plan, _tp()
        k = 0
        for key in ("tier_density_up", "tier_density_down"):
            if tp.tier_available(key):
                setattr(pg, key, 1.0)  # the update callback starts the debounced recount
                k += 1
        if not k:
            self.report({"WARNING"}, "ждёт планировщик: плотности ярусов ещё нет в настройках")
            return {"CANCELLED"}
        return {"FINISHED"}


class GIGASPLAT_OT_tree_plan_save(bpy.types.Operator):
    bl_idname = "gigasplat.tree_plan_save"
    bl_label = "Сохранить настройки плана"
    bl_description = "Записать поля в settings.json рядом с деревом"

    @classmethod
    def poll(cls, context):
        return is_tree(context.scene) and hasattr(context.scene, "gs_plan")

    def execute(self, context):
        try:
            _JOB["note"] = f"сохранено: {save_fields(context.scene)}"
        except Exception as e:  # noqa: BLE001
            _JOB["note"] = f"не сохранено: {e}"
        _redraw()
        return {"FINISHED"}


def after_plan(context, tree_json) -> str:
    """The plan is written: the frusta are rebuilt from it (pictures follow after render), the slider at N."""
    r = _proto().rebuild(tree_json)
    setup_window(step=int(context.scene["gs_n"]))
    return f"дерево перестроено: {r['views']} картинок, {r['skipped']} пропущено; ждём картинки"


def after_render(context) -> str:
    k = _proto().fill_images()
    set_step(int(context.scene[STEP]))
    try:
        bpy.ops.wm.save_mainfile()
        saved = "файл сохранён"
    except Exception as e:  # noqa: BLE001 - an unsaved file is a note, not a failure
        saved = f"файл не сохранён: {e}"
    return f"картинки на месте: {k}; {saved}"


class GIGASPLAT_OT_tree_replan(bpy.types.Operator):
    """Save the fields, run plan then render as subprocesses (memory guard 3 GB), polled by a modal timer so Blender
    stays responsive; rebuild the frusta after plan, fill the pictures in after render; errors show in the panel."""
    bl_idname = "gigasplat.tree_replan"
    bl_label = "Пересчитать план"
    bl_description = "Сохранить настройки, запустить планировщик (план, затем картинки) и перестроить дерево"
    _timer = None

    @classmethod
    def poll(cls, context):
        job = _JOB["job"]
        return is_tree(context.scene) and hasattr(context.scene, "gs_plan") and not (job and job.running)

    def execute(self, context):
        return self.invoke(context, None)

    def invoke(self, context, event):
        if _tp().is_v3(context.scene.get("gs_tree", "")):  # S16: the plan in a thread of this window, no subprocess
            live_request(0.0)
            return {"FINISHED"}
        try:
            job = _tp().Job(save_fields(context.scene)).start()
        except Exception as e:  # noqa: BLE001
            _JOB.update(job=None, note=f"планировщик не запустился: {e}")
            _redraw()
            return {"CANCELLED"}
        _JOB.update(job=job, note="")
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.5, window=context.window)
        wm.modal_handler_add(self)
        _redraw()
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        job = _JOB["job"]
        if job is None:
            return self._end(context)
        try:
            done = job.poll()
            if done == "plan":
                _JOB["note"] = after_plan(context, job.tree)
                job.advance()
            elif done == "render":
                _JOB["note"] = after_render(context)
                job.advance()
        except BaseException as e:  # noqa: BLE001 - SystemExit of the contract check too: shown, never a crash
            job.fail(f"{type(e).__name__}: {e}")
        _redraw()
        return {"PASS_THROUGH"} if job.running else self._end(context)

    def _end(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        _redraw()
        return {"FINISHED"}


class GIGASPLAT_OT_tree_replan_cancel(bpy.types.Operator):
    bl_idname = "gigasplat.tree_replan_cancel"
    bl_label = "Отменить пересчёт"

    def execute(self, context):
        job = _JOB["job"]
        if job is not None and job.running:
            job.fail("отменено")
        _redraw()
        return {"FINISHED"}


CLASSES = (GIGASPLAT_PG_tree_plan, GIGASPLAT_PT_growth_keys, GIGASPLAT_PT_growth_plan, GIGASPLAT_OT_tree_plan_save,
           GIGASPLAT_OT_tree_replan, GIGASPLAT_OT_tree_replan_cancel, GIGASPLAT_OT_tree_nav,
           GIGASPLAT_OT_tree_tier_ground)


def _setup_soon():
    if not bpy.app.background and is_tree(bpy.context.scene):
        bpy.app.timers.register(lambda: (setup_window(), None)[1], first_interval=0.6)


@persistent
def _on_load(_dummy=None):
    _setup_soon()


def register():
    if not hasattr(bpy.types, GIGASPLAT_PT_growth.__name__):
        bpy.utils.register_class(GIGASPLAT_PT_growth)
    for cls in CLASSES:
        if not getattr(cls, "is_registered", False):
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "gs_plan"):
        bpy.types.Scene.gs_plan = bpy.props.PointerProperty(type=GIGASPLAT_PG_tree_plan)
    if not hasattr(bpy.types.Scene, "gs_colour_mode"):
        bpy.types.Scene.gs_colour_mode = _colour_prop()
    register_keys()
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
    if _JOB["job"] is not None:
        _JOB["job"].cancel()
    if bpy.app.timers.is_registered(_live_tick):
        bpy.app.timers.unregister(_live_tick)
    _LIVE.update(timer=False, due=None)
    unregister_keys()
    if hasattr(bpy.types.Scene, "gs_colour_mode"):
        del bpy.types.Scene.gs_colour_mode
    if hasattr(bpy.types.Scene, "gs_plan"):
        del bpy.types.Scene.gs_plan
    for cls in reversed(CLASSES):
        if getattr(cls, "is_registered", False):
            bpy.utils.unregister_class(cls)
    if hasattr(bpy.types, GIGASPLAT_PT_growth.__name__):
        bpy.utils.unregister_class(GIGASPLAT_PT_growth)
