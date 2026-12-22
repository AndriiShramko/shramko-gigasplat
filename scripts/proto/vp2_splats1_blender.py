"""splats-1 (a World Labs world) in the open Studio window: world points, current-planner and v2 cameras, hole overlay.

PROTOTYPE, runs inside Blender through the agent bridge (``gigasplat blender exec -``) with globals set first:
    VP2_ROOT = "C:/dev/gigasplat-wt/view-planning-v2"; VP2_MODE = "look" | "draw" | "shots" | "final"
The world PLY is read-only; nothing here writes next to it. PNGs go to work/show/splats1/.
"""
import json
import math
from pathlib import Path

import numpy as np
from mathutils import Euler, Vector

ROOT = Path(VP2_ROOT)  # noqa: F821 (set by the caller)
exec(open(ROOT / "scripts/proto/vp2_cam_draw.py", encoding="utf-8").read())
OUT = ROOT / "work/show/splats1"
DATA = OUT / "data"
SCENE = "splats-1"
WORLD_OBJ = "splats-1 world points"


def scene():
    return bpy.data.scenes[SCENE]


def persp(eye, look, lens=24.0):
    _, _, _, sp = view3d()
    rv = sp.region_3d
    eye, look = Vector(eye), Vector(look)
    rv.view_perspective = "PERSP"
    rv.view_rotation = (look - eye).to_track_quat("-Z", "Y")
    rv.view_distance = (look - eye).length
    rv.view_location = look
    sp.lens = lens


YUP_PLY = ROOT / "work/splats1/splats-1_yup.ply"  # vp2_rdf_to_rub.py output (the source export is y-down)


def world_mode():
    """(Re)load the world points into the splats-1 scene with the Studio's own reader and point display."""
    from gigasplat.studio.addon import read_splat_file, splat_display
    sc = bpy.data.scenes.get(SCENE) or bpy.data.scenes.new(SCENE)
    c = bpy.data.collections.get("splats-1 world") or bpy.data.collections.new("splats-1 world")
    if c.name not in sc.collection.children:
        sc.collection.children.link(c)
    clear(c)
    sp = read_splat_file(str(YUP_PLY))
    o = splat_display(WORLD_OBJ, sp.pos, sp.f_dc, c, 0.05)
    print("world", len(sp.pos), o.name)


def look_mode():
    """First look at the world: top, side, the input camera's view (origin, Blender +Y) and around."""
    res = []
    set_ortho("top", (-62, -49, -6), (39, 38, 37))
    fit("top")
    res.append(save_png([grab()], DATA / "look_top.png"))
    persp((40, -60, 45), (-10, 15, 2), 24)
    fit("persp")
    res.append(save_png([grab()], DATA / "look_over.png"))
    for k, (dx, dy) in enumerate(((0, 1), (1, 0), (0, -1), (-1, 0))):
        persp((0, 0, 0), (10 * dx, 10 * dy, -1.5), 14)
        fit("persp")
        res.append(save_png([grab()], DATA / f"look_eye{k}.png"))
    print("\n".join(res))


CAMS = ROOT / "work/splats1/cams.npz"  # vp2_show_data.py scene output (current plan + v2 prototype per level)
HOLES = ROOT / "work/splats1/holes.npz"  # vp2_holes.py output
WALK = np.array([[0, 0, 0], [0, 0, -8]], float)  # the scene's eye line (atlas)
LEVEL_RGB = {1: (1.0, 0.85, 0.0), 2: (1.0, 0.42, 0.0), 3: (1.0, 0.2, 0.85), 4: (0.2, 1.0, 0.3), 5: (0.0, 0.85, 1.0),
             6: (0.65, 0.45, 1.0), 7: (1.0, 1.0, 1.0)}
FAM_RGB = {"F1 n": (0.25, 0.55, 1.0), "F1 o25": (0.0, 0.9, 1.0), "F1 o45": (0.2, 1.0, 0.3), "F2": (1.0, 1.0, 1.0),
           "F3": (1.0, 0.3, 1.0), "F4": (1.0, 0.5, 0.0)}
FAM_RU = {"F1 n": "по нормали к поверхности", "F1 o25": "наклонные 25°", "F1 o45": "наклонные 45°",
          "F2": "облёт вокруг цели", "F3": "станции зрителя (рост глаз)", "F4": "сетка дрона"}
WHITE, GREY, YEL = (1, 1, 1), (0.75, 0.75, 0.75), (1.0, 0.85, 0.0)


def ru_n(n):
    return f"{n} камер" + ("а" if n % 10 == 1 and n % 100 != 11 else "ы" if n % 10 in (2, 3, 4) and
                           n % 100 not in (12, 13, 14) else "")


def cloud_sample(n=150000):
    from gigasplat.studio.addon import read_splat_file
    p = read_splat_file(str(YUP_PLY)).pos
    p = p[np.random.default_rng(1).choice(len(p), n, replace=False)]
    return pts_to_blender(p)


def groups():
    """[(key, title, rgb, c2w Blender)] for the current plan (by level) and v2 (by family)."""
    z = np.load(CAMS)
    old, v2 = [], []
    for lv in z["levels"]:
        lv = int(lv)
        c = z[f"L{lv}_old"].reshape(-1, 4, 4)
        if len(c):
            old.append((f"L{lv}", f"уровень L{lv}", LEVEL_RGB.get(lv, WHITE), c2w_to_blender(c)))
    fam = {}
    for lv in z["levels"]:
        lv = int(lv)
        if f"L{lv}_v2_c2w" not in z.files:
            continue
        c, f, t = z[f"L{lv}_v2_c2w"].reshape(-1, 4, 4), z[f"L{lv}_v2_fam"], z[f"L{lv}_v2_tilt"]
        for k in range(len(c)):
            key = str(f[k]) if str(f[k]) != "F1" else f"F1 {'n' if t[k] < 10 else 'o25' if t[k] < 35 else 'o45'}"
            fam.setdefault(key, []).append(c[k])
    for key in FAM_RGB:
        if key in fam:
            v2.append((key, FAM_RU[key], FAM_RGB[key], c2w_to_blender(np.stack(fam[key]))))
    return old, v2, float(z["hfov_deg"]), float(z["aspect"])


def describe(c2w_b):
    """Russian line: heights over the eye line and the tilt, from the numbers."""
    o, f = c2w_b[:, :3, 3], -c2w_b[:, :3, 2]
    h = o[:, 2]
    pitch = np.degrees(np.arcsin(np.clip(f[:, 2], -1, 1)))
    az = np.degrees(np.arctan2(f[:, 0], f[:, 1])) % 360
    busiest = max(((az - a) % 360 < 90).mean() for a in range(0, 360, 15))
    spread = "смотрят во все стороны" if busiest < 0.45 else f"{busiest:.0%} смотрят в одну четверть горизонта"
    return (f"высота {np.percentile(h, 5):.0f}…{np.percentile(h, 95):.0f} м от глаз зрителя, "
            f"наклон {np.median(pitch):+.0f}° (5–95 %: {np.percentile(pitch, 5):+.0f}…{np.percentile(pitch, 95):+.0f}°); "
            f"{spread}")


def box(*arrs, pad=0.06):
    p = np.concatenate([np.asarray(a, float).reshape(-1, 3) for a in arrs])
    lo, hi = np.percentile(p, 1, 0), np.percentile(p, 99, 0)
    d = (hi - lo).max()
    return lo - pad * d, hi + pad * d, float(np.linalg.norm(hi - lo))


def walk_line(c, extent):
    w = pts_to_blender(WALK)
    curve(c, "walk", [w], YEL, 5)
    dots(c, "walk ends", w, 0.006 * extent, YEL)


def side_kind(lo, hi):
    return "side_x" if (hi[0] - lo[0]) >= (hi[1] - lo[1]) else "side_y"


def two_views(c, rows, lo, hi, path):
    """Top view above side view in one PNG, the caption in both, a small view label under it."""
    cap = caption(c, "caption", rows, 22, 12)
    h1 = caption_height([(len(rows), 22)])
    side = side_kind(lo, hi)
    caption(c, "label top", [("Вид сверху: где стоят камеры и куда смотрят (линия кончается точкой)", GREY)],
            17, h1 + 4, view="top")
    caption(c, "label side", [("Вид сбоку: высота и наклон камер", GREY)], 17, h1 + 4, view=side)
    band = h1 + 34
    arrays = []
    for kind in ("top", side):
        set_ortho(kind, lo, hi, cap_px=band)
        fit(kind)
        arrays.append(grab())
    del cap
    return save_png(arrays, path)


def draw_mode():
    """All shots of the current planner (and v2 prototype) on splats-1. VP2_SETS = ("old", "v2") limits it."""
    sets = globals().get("VP2_SETS", ("old", "v2"))
    old, v2, hfov, aspect = groups()
    cloud = cloud_sample()
    c = group_collection(scene(), "camdraw splats-1")
    walk_b = pts_to_blender(WALK)
    res, n_file = [], 2
    for set_name, title, grp, by in (("old", "Текущий планировщик", old, "уровень"),
                                     ("v2", "Прототип v2 (НЕ финал, метод ещё чинят)", v2, "семейство")):
        if set_name not in sets or not grp:
            continue
        total = sum(len(g[3]) for g in grp)
        allc = np.concatenate([g[3][:, :3, 3] for g in grp])
        # summary: every camera as a dot with a short look arrow, colour per group
        clear(c)
        lo, hi, ext = box(allc, walk_b)
        rows = [(f"{title}: все {ru_n(total)} (точка = камера, линия = куда смотрит)", WHITE)]
        for key, name, rgb, m in grp:
            draw_group(c, key, m, rgb, ext, hfov, aspect, cloud=cloud, frustums=False, line_frac=0.05)
            rows.append((f"■ {name}: {ru_n(len(m))}", rgb))
        walk_line(c, ext)
        rows.append(("━ жёлтая линия: где ходит зритель (8 м, на высоте глаз)", YEL))
        res.append(two_views(c, rows, lo, hi, OUT / f"{n_file:02d}_{set_name}_all_cameras.png"))
        n_file += 1
        # one group per image: small frustums, look lines to the first surface, others as grey dots
        for key, name, rgb, m in grp:
            clear(c)
            o = m[:, :3, 3]
            lo, hi, ext = box(o, walk_b)
            draw_context(c, np.concatenate([g[3][:, :3, 3] for g in grp if g[0] != key] or [np.zeros((0, 3))]), ext)
            info = draw_group(c, key, m, rgb, ext, hfov, aspect, cloud=cloud)
            walk_line(c, ext)
            rows = [(f"{title}, {by} {name}: {ru_n(len(m))}", rgb),
                    (describe(m), WHITE),
                    (f"линия от камеры до поверхности, куда она смотрит ({info['hit']} из {len(m)} упираются в мир"
                     f" в пределах {LINE_FRAC:.0%} кадра); серые точки — остальные камеры", GREY)]
            res.append(two_views(c, rows, lo, hi, OUT / f"{n_file:02d}_{set_name}_{key.replace(' ', '_')}.png"))
            n_file += 1
    clear(c)
    print("\n".join(res))


MODES = {"world": world_mode, "look": look_mode, "draw": draw_mode}
MODES[VP2_MODE]()  # noqa: F821
