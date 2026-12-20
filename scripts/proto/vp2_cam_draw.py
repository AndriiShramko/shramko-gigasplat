"""Readable camera display in Blender (PROTOTYPE; meant to become the Studio panel's camera view). bpy and numpy only.

The maintainer could not read frustum clouds («ни хрена непонятно, в каком направлении и сколько камер»). Rules here:
1. Size: every camera small and the same size in one image, frustum depth DEPTH_FRAC of the framed extent.
2. Direction: a thin line from each camera to where it looks (first surface point of ``cloud`` inside a 1.5 deg cone,
   capped at LINE_FRAC of the extent; no cloud = the cap) ending in a dot; readable without the frustum.
3. One group per image; other cameras as faint grey dots (``draw_context``). Summary images: dots and short arrows
   (``frustums=False``: big dot = camera, line = where it looks).
4. A big caption in the view (``caption``): group, count, where they look.
5. Top and side orthographic views of the same group (``set_ortho``), stacked into one PNG (``grab``, ``save_png``).

Coordinates are Blender's (Atlas -> Blender: ``c2w_to_blender``, ``pts_to_blender``). Use it from a script that runs
inside the window (agent bridge): ``exec(open(".../vp2_cam_draw.py", encoding="utf-8").read())``.
"""
import math

import bpy
import numpy as np
from bpy_extras.view3d_utils import region_2d_to_location_3d
from mathutils import Euler, Vector

CAM_PFX = "camdraw "
DEPTH_FRAC, LINE_FRAC, DOT_FRAC, CTX_FRAC = 0.015, 0.12, 0.004, 0.0025
FONT_FILE = "C:/Windows/Fonts/segoeui.ttf"
A4_ATLAS = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
OCT_V = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
OCT_F = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]])
# view kind -> (Euler deg, screen axes (horizontal, vertical) in Blender, axis that is "up" on screen)
VIEWS = {"top": ((0, 0, 0), (0, 1), 1), "side_x": ((90, 0, 0), (0, 2), 2), "side_y": ((90, 0, 90), (1, 2), 2)}


def c2w_to_blender(c2w):
    return np.einsum("ij,njk->nik", A4_ATLAS, np.asarray(c2w, float).reshape(-1, 4, 4))


def pts_to_blender(p):
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


def view3d():
    win = bpy.context.window_manager.windows[0]
    for ar in win.screen.areas:
        if ar.type == "VIEW_3D":
            return win, ar, [r for r in ar.regions if r.type == "WINDOW"][0], ar.spaces.active
    raise RuntimeError("no 3D view")


def redraw(n=1):
    win, ar, reg, _ = view3d()
    with bpy.context.temp_override(window=win, area=ar, region=reg):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=n)


def ui(show):
    """Hide (False) or restore (True) sidebar, toolbar, header, gizmos, view text, cursor, floor. Region visibility
    applies when Blender's event loop runs: call it in a bridge request of its own, before the shots."""
    _, _, _, sp = view3d()
    sp.show_region_ui = sp.show_region_toolbar = sp.show_region_header = sp.show_region_tool_header = show
    sp.show_gizmo = show
    ov = sp.overlay
    ov.show_text = ov.show_cursor = ov.show_floor = ov.show_axis_x = ov.show_axis_y = show
    ov.show_stats = False
    sp.shading.type = "MATERIAL"
    sp.shading.studiolight_background_alpha = 0.0
    sp.clip_start, sp.clip_end = 0.05, 100000.0
    for o in bpy.context.selected_objects:
        o.select_set(False)


def material(rgb, strength=1.0):
    name = CAM_PFX + "{:.2f} {:.2f} {:.2f} x{:.2f}".format(*rgb, strength)
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        nt = m.node_tree
        nt.nodes.clear()
        em, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs[0], out.inputs["Surface"])
        em.inputs["Color"].default_value = (*rgb, 1.0)
        em.inputs["Strength"].default_value = strength
        m.diffuse_color = (*rgb, 1.0)
    return m


def group_collection(scene, name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
    if c.name not in scene.collection.children:
        scene.collection.children.link(c)
    clear(c)
    return c


def clear(c):
    for o in list(c.objects):
        d = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if d is not None and d.users == 0:
            (bpy.data.meshes if isinstance(d, bpy.types.Mesh) else bpy.data.curves).remove(d)


def _link(c, name, data):
    o = bpy.data.objects.new(CAM_PFX + name, data)
    c.objects.link(o)
    o.show_in_front = True  # cameras, lines and captions stay visible over the world's points
    return o


def curve(c, name, polys, rgb, px, strength=1.0):
    """Polylines whose tube width follows the view: ``px`` pixels (set by ``fit``)."""
    cu = bpy.data.curves.new(CAM_PFX + name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", 0.01, 0
    for pl in polys:
        pts = np.asarray(pl, float)
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        sp.points.foreach_set("co", np.c_[pts, np.ones(len(pts))].ravel().tolist())
    cu.materials.append(material(rgb, strength))
    o = _link(c, name, cu)
    o["cam_px"] = float(px)
    return o


def dots(c, name, pts, r, rgb, strength=1.0):
    pts = np.asarray(pts, float).reshape(-1, 3)
    v = (pts[:, None] + r * OCT_V[None]).reshape(-1, 3)
    f = (OCT_F[None] + 6 * np.arange(len(pts))[:, None, None]).reshape(-1, 3)
    me = bpy.data.meshes.new(CAM_PFX + name)
    me.from_pydata(v.tolist(), [], f.tolist())
    me.update()
    me.materials.append(material(rgb, strength))
    return _link(c, name, me)


def look_ends(centres, fwd, cloud, max_len, cone_deg=1.5, floor=0.0):
    """End of each look line: first point of ``cloud`` inside the view cone (radius tan(cone)·t + floor), capped
    at ``max_len``. -> (ends, hit mask)."""
    n = len(centres)
    dist = np.full(n, np.inf)
    if cloud is not None and len(cloud):
        cl = np.asarray(cloud, np.float32)
        tn = math.tan(math.radians(cone_deg))
        for a in range(0, n, 16):
            v = cl[None] - centres[a:a + 16, None].astype(np.float32)
            t = np.einsum("cmk,ck->cm", v, fwd[a:a + 16].astype(np.float32))
            d2 = np.einsum("cmk,cmk->cm", v, v) - t * t
            ok = (t > 0) & (d2 <= (tn * t + floor) ** 2)
            dist[a:a + 16] = np.where(ok, t, np.inf).min(1)
    hit = dist <= max_len
    return centres + fwd * np.where(hit, dist, max_len)[:, None], hit


def frustum_polys(c2w_b, depth, hfov_deg, aspect):
    t = math.tan(math.radians(hfov_deg) / 2)
    tv = t * aspect
    loc = np.array([[-t, -tv, -1], [t, -tv, -1], [t, tv, -1], [-t, tv, -1], [0, tv * 1.45, -1]]) * depth
    out = []
    for m in c2w_b:
        o = m[:3, 3]
        w = loc @ m[:3, :3].T + o
        out.append([w[0], w[1], w[2], w[3], w[0], o, w[1], w[2], o, w[3]])
        out.append([w[3], w[4], w[2]])
    return out


def draw_group(c, name, c2w_b, rgb, extent, hfov_deg, aspect, cloud=None, frustums=True, line_frac=LINE_FRAC,
               labels=None, label_px=26):
    """One camera group: small frustums (or a camera dot), look lines and end dots, optional number labels."""
    c2w_b = np.asarray(c2w_b, float).reshape(-1, 4, 4)
    o, fwd = c2w_b[:, :3, 3], -c2w_b[:, :3, 2]
    depth = DEPTH_FRAC * extent
    ends, hit = look_ends(o, fwd, cloud, line_frac * extent, floor=0.5 * depth)
    if frustums:
        curve(c, name + " frustums", frustum_polys(c2w_b, depth, hfov_deg, aspect), rgb, 1.7)
        dots(c, name + " look dots", ends, DOT_FRAC * extent, rgb)
    else:
        dots(c, name + " camera dots", o, 1.3 * DOT_FRAC * extent, rgb)
    curve(c, name + " look lines", [[a, b] for a, b in zip(o, ends)], rgb, 1.2 if frustums else 1.6, 0.85)
    for k, txt in enumerate(labels or []):
        lb = text(c, f"{name} label {k}", [(str(txt), rgb)], align="CENTER")
        lb.location = Vector((ends[k] + 0.06 * extent * fwd[k]).tolist())
        lb["cam_label_px"] = float(label_px)
    return {"n": len(o), "ends": ends, "hit": int(hit.sum())}


def draw_context(c, centres, extent, rgb=(0.42, 0.42, 0.42)):
    if len(centres):
        dots(c, "context cameras", centres, CTX_FRAC * extent, rgb, 0.6)


def _font():
    f = bpy.data.fonts.get("camdraw font")
    if f is None:
        f = bpy.data.fonts.load(FONT_FILE)
        f.name = "camdraw font"
    return f


def text(c, name, rows, align="LEFT"):
    """FONT object, one colour per row; size 1 (``fit`` scales it to pixels)."""
    cu = bpy.data.curves.new(CAM_PFX + name, "FONT")
    cu.font = _font()
    cu.body = "\n".join(t for t, _ in rows)
    cu.size, cu.align_x, cu.align_y = 1.0, align, "TOP" if align == "LEFT" else "CENTER"
    for _, rgb in rows:
        cu.materials.append(material(rgb))
    i = 0
    for k, (t, _) in enumerate(rows):
        for j in range(len(t)):
            cu.body_format[i + j].material_index = k
        i += len(t) + 1
    o = _link(c, name, cu)
    o.rotation_mode = "QUATERNION"
    return o


def caption(c, name, rows, px, top, view="any", x=24):
    """Caption pinned to the view: ``top`` pixels from the region's top edge, ``px`` pixels per line, dark plate."""
    o = text(c, name, rows)
    o["cam_caption_px"], o["cam_caption_top"], o["cam_caption_x"], o["cam_view"] = float(px), float(top), float(x), view
    w, h = 0.5 * max(len(t) for t, _ in rows) + 0.5, 1.22 * len(rows) + 0.25
    me = bpy.data.meshes.new(CAM_PFX + name + " plate")
    me.from_pydata([(-0.3, 0.3, -0.02), (w, 0.3, -0.02), (w, -h, -0.02), (-0.3, -h, -0.02)], [], [(0, 1, 2, 3)])
    me.materials.append(material((0.012, 0.014, 0.018)))
    p = _link(c, name + " plate", me)
    p.parent = o
    return o


def caption_height(rows_px):
    """Pixels a stack of captions takes: rows_px = [(rows, px), ...]."""
    return sum(1.22 * n * px + 0.6 * px for n, px in rows_px) + 16


def _wpp(reg, rv, ref):
    a = region_2d_to_location_3d(reg, rv, (reg.width / 2, reg.height / 2), ref)
    b = region_2d_to_location_3d(reg, rv, (reg.width / 2 + 100, reg.height / 2), ref)
    return (b - a).length / 100


def set_ortho(kind, lo, hi, cap_px=0.0, margin=1.08):
    """Orthographic ``top`` / ``side_x`` (looking +Y) / ``side_y`` (looking -X) view fitting the box lo..hi below a
    caption band of ``cap_px`` pixels."""
    _, _, reg, sp = view3d()
    rv = sp.region_3d
    eul, (ih, iv), up = VIEWS[kind]
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    centre = (lo + hi) / 2
    rv.view_perspective = "ORTHO"
    rv.view_rotation = Euler([math.radians(a) for a in eul]).to_quaternion()
    rv.view_location, rv.view_distance = Vector(centre.tolist()), 10.0
    redraw(1)
    w0 = _wpp(reg, rv, rv.view_location)
    need = max((hi[ih] - lo[ih]) / (reg.width - 48), (hi[iv] - lo[iv]) / max(reg.height - cap_px - 24, 50)) * margin
    need = max(need, 1e-4)
    rv.view_distance = 10.0 * need / w0
    centre[up] += 0.5 * (cap_px + 12) * need
    rv.view_location = Vector(centre.tolist())


def fit(view="any", front=1000.0):
    """After the view is set: line widths and labels in pixels, captions pinned to the region, view-only objects."""
    redraw(1)
    _, _, reg, sp = view3d()
    rv = sp.region_3d
    inv = rv.view_matrix.inverted()
    q = inv.to_quaternion()
    fwd = q @ Vector((0, 0, -1))
    if rv.view_perspective == "ORTHO":
        ref_c = Vector(rv.view_location)
        ref_cap = ref_c - fwd * front
    else:
        ref_c, ref_cap = inv.translation + fwd * 10.0, inv.translation + fwd * 1.0
    wpp = _wpp(reg, rv, ref_c)
    for o in bpy.data.objects:
        if not o.name.startswith(CAM_PFX):
            continue
        if "cam_view" in o:
            o.hide_viewport = o["cam_view"] not in ("any", view)
            for ch in o.children:
                ch.hide_viewport = o.hide_viewport
        if "cam_px" in o:
            o.data.bevel_depth = 0.5 * float(o["cam_px"]) * wpp
        if "cam_label_px" in o:
            o.rotation_quaternion = q
            s = float(o["cam_label_px"]) * wpp
            o.scale = (s, s, s)
        if "cam_caption_px" in o and not o.hide_viewport:
            o.rotation_quaternion = q
            o.location = region_2d_to_location_3d(reg, rv, (o["cam_caption_x"], reg.height - o["cam_caption_top"]),
                                                  ref_cap)
            s = float(o["cam_caption_px"]) * _wpp(reg, rv, ref_cap)
            o.scale = (s, s, s)
    bpy.context.view_layer.update()


def grab():
    """Window screenshot cropped to the 3D view region -> float RGBA array, rows bottom-up."""
    win, ar, reg, _ = view3d()
    redraw(10)
    tmp = bpy.app.tempdir + "camdraw_window.png"
    with bpy.context.temp_override(window=win, area=ar, region=reg):
        bpy.ops.screen.screenshot(filepath=tmp)
    img = bpy.data.images.load(tmp, check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    k = w / win.width
    x0, y0, cw, ch = (int(round(v * k)) for v in (reg.x, reg.y, reg.width, reg.height))
    return np.ascontiguousarray(px.reshape(h, w, 4)[y0:y0 + ch, x0:x0 + cw])


def save_png(arrays, path):
    """Arrays from ``grab`` stacked top to bottom in the given order, saved as one PNG."""
    w = min(a.shape[1] for a in arrays)
    stack = np.concatenate([a[:, :w] for a in reversed(arrays)], axis=0)  # rows are bottom-up
    out = bpy.data.images.new(CAM_PFX + "png", w, stack.shape[0])
    out.pixels.foreach_set(np.ascontiguousarray(stack).ravel())
    out.filepath_raw, out.file_format = str(path), "PNG"
    out.save()
    bpy.data.images.remove(out)
    return f"{path} {w}x{stack.shape[0]}"


def set_point_size(radius):
    """Radius of the Studio's world points (geometry-nodes value 'Point size')."""
    for ng in bpy.data.node_groups:
        n = ng.nodes.get("Point size")
        if n is not None:
            n.outputs[0].default_value = float(radius)
