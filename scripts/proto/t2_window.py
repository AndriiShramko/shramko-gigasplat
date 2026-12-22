# Shared helpers of the t2 window scripts (needs bpy; SH-T2h on). The builders of T2e-T2g keep their own copies: each of
# them runs on import, so nothing can be imported from them.
import math

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

import growth_tree_blend as gb
from gigasplat.blender import bl


def drop(name):
    """Remove the collection ``name`` with its children, objects and their unused data."""
    c = bpy.data.collections.get(name)
    if c is None:
        return
    for ch in list(c.children):
        drop(ch.name)
    for ob in list(c.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if data is not None and data.users == 0:
            for coll in (bpy.data.meshes, bpy.data.cameras, bpy.data.curves):
                if data.name in coll and coll[data.name] == data:
                    coll.remove(data)
                    break                 # ``data`` is gone: its name can no longer be read
    bpy.data.collections.remove(c)


def layer_colls(lc=None):
    lc = lc or bpy.context.view_layer.layer_collection
    yield lc
    for ch in lc.children:
        yield from layer_colls(ch)


def rect(hw, hh, d):
    c = [(-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d)]
    return [(c[i], c[(i + 1) % 4]) for i in range(4)]


def frustum(label, name, M, fov_h, aspect, d, thick, mat, coll, yaw, outline=(), camera=True, text=0.4):
    """Camera (optional) + frustum + number; ``outline``: [(scale, material)] rectangles around the frustum base."""
    hw = d * math.tan(math.radians(fov_h) / 2)
    hh = hw * aspect
    cam = None
    if camera:
        cd = bpy.data.cameras.new(f"{label} {name}")
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov_h) / 2)
        cd.display_size = 0.25 * d
        cam = bl.add_object(f"{label} {name} камера", cd, coll, M)
    gb.lines(f"{label} {name} рамка", gb.frustum_segs(hw, hh, d), thick * d, mat, coll, M)
    for k, (s, m) in enumerate(outline):
        gb.lines(f"{label} {name} обводка {k}", rect(s * hw, s * hh, d), 0.035 * d, m, coll, M)
    A = np.asarray(M)
    base = A[:3, :3] @ [0.0, 0.0, -d] + A[:3, 3]
    gb.text(f"{label} {name} номер", name, base + np.array([0.0, 0.0, hh + 0.3 * d]), yaw, text * d, mat, coll)
    return cam


class View:
    """The 3D view of the bridge (``area``, ``region``, ``rv3d``): look, project, fit points into the free part."""

    def __init__(self, area, region, rv3d):
        self.area, self.region, self.rv3d, self.space = area, region, rv3d, area.spaces.active

    def look(self, eye, target):
        eye, target = Vector(eye), Vector(target)
        self.rv3d.view_perspective = "PERSP"
        self.rv3d.view_rotation = (target - eye).to_track_quat("-Z", "Y")
        self.rv3d.view_location = target
        self.rv3d.view_distance = (target - eye).length

    def proj(self, P):
        q = [location_3d_to_region_2d(self.region, self.rv3d, Vector(np.asarray(x, float).tolist())) for x in P]
        return np.asarray([(v.x, v.y) for v in q if v is not None])

    def free(self):
        """Left and right end, px, of the view between the tool bar and the «Рост деревом» sidebar (it is drawn over)."""
        ui = next((r for r in self.area.regions if r.type == "UI"), None)
        tl = next((r for r in self.area.regions if r.type == "TOOLS"), None)
        w = max(ui.width if ui is not None else 0, bpy.app.driver_namespace.get("t2g_sidebar", 0))
        return (tl.width if tl is not None and tl.width > 1 else 0,
                self.region.width - (w if self.space.show_region_ui else 0))

    def fit(self, P, frac):
        """Distance and centre (rotation kept) so the points ``P`` fill ``frac`` of the free view."""
        rv, H = self.rv3d, self.region.height
        x0, x1 = self.free()
        for _ in range(8):
            rv.update()
            q = self.proj(P)
            s = max(np.ptp(q[:, 0]) / (x1 - x0), np.ptp(q[:, 1]) / H) / frac
            rv.view_distance = rv.view_distance * float(s)
            rv.update()
            q = self.proj(P)
            L = rv.view_location.copy()
            R, U = rv.view_rotation @ Vector((1.0, 0.0, 0.0)), rv.view_rotation @ Vector((0.0, 1.0, 0.0))
            ab = self.proj([L, L + R])
            ppm = float(np.linalg.norm(ab[1] - ab[0]))
            dx = (q[:, 0].min() + q[:, 0].max()) / 2 - (x0 + x1) / 2
            dy = (q[:, 1].min() + q[:, 1].max()) / 2 - H / 2
            rv.view_location = L + R * (dx / ppm) + U * (dy / ppm)
        return [round(float(s), 3), round(float(dx), 1), round(float(dy), 1)]

    def inside(self, P):
        """How many of ``P`` project inside the free view."""
        x0, x1 = self.free()
        self.rv3d.update()
        q = self.proj(P)
        return int(((q[:, 0] > x0) & (q[:, 0] < x1) & (q[:, 1] > 0) & (q[:, 1] < self.region.height)).sum())
