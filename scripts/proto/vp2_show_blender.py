# limit_s: 600
"""PROTOTYPE: the D26 camera review in the open Studio window (docs/design/view-planning-v2.md). Not the planner.

Run inside the window through the agent bridge (docs/studio.md "Driving Blender from an agent"), from the clone that
started `gigasplat studio`:

    printf '%s\n' '# limit_s: 600' 'VP2_ROOT = "C:/dev/gigasplat-wt/view-planning-v2"' 'VP2_MODE = "build"' \
        'exec(open(VP2_ROOT + "/scripts/proto/vp2_show_blender.py", encoding="utf-8").read())' \
        | python -m gigasplat blender exec -

VP2_MODE: "build" (scene A = the Studio scene "Scene" with hero-boat: world points, focus point, current plan and v2
cameras as frustums; scene B = the E1 photo on its corridor depth model with the old and the v2 L0 rig), "shots"
(PNGs into work/show, VP2_ONLY = list of shot names to take a subset), "final" (window on the v2 hero-boat overview).
Data: scripts/proto/vp2_show_data.py writes work/show/data/*.npz and l0_rigs.json; the old rig and the photo come
from the E1 .blend (live-e1 work/e1/e1_l0_rig.blend, photo packed).
"""
import json
import math
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.view3d_utils import region_2d_to_location_3d
from mathutils import Euler, Matrix, Vector

ROOT = Path(globals().get("VP2_ROOT", "C:/dev/gigasplat-wt/view-planning-v2"))
E1_BLEND = Path(globals().get("VP2_E1_BLEND", str(ROOT.parent / "live-e1" / "work" / "e1" / "e1_l0_rig.blend")))
SHOW = ROOT / "work" / "show"
DATA = SHOW / "data"
FONT = "C:/Windows/Fonts/segoeui.ttf"
SCENE_A, SCENE_B = "Scene", "B Egypt photo L0"
PFX = "vp2 "
OLD_RGB = {1: (1.0, 0.3, 0.2), 2: (1.0, 0.62, 0.1), 3: (1.0, 0.95, 0.25), 4: (1.0, 0.55, 0.85)}
FAM = {"n": ((0.25, 0.5, 1.0), "F1 решётка: по нормали"), "o25": ((0.1, 0.9, 0.9), "F1 решётка: наклон 25° от нормали"),
       "o45": ((0.35, 1.0, 0.35), "F1 решётка: наклон 45° от нормали"), "orbit": ((1.0, 1.0, 1.0), "F2 орбиты"),
       "station": ((1.0, 0.3, 1.0), "F3 станции зрителя"), "grid": ((1.0, 0.5, 0.0), "F4 сетка дрона")}
L0_RGB = {"strafe": (0.35, 1.0, 0.35), "orbit": (0.1, 0.9, 0.9), "dolly": (1.0, 0.92, 0.2), "rise": (1.0, 0.3, 1.0),
          "yaw": (1.0, 0.5, 0.15)}
WHITE, GREY = (1.0, 1.0, 1.0), (0.6, 0.6, 0.6)
RUS = {"strafe left D/6": "сдвиг влево D/6", "strafe right D/6": "сдвиг вправо D/6",
       "orbit -15 deg": "орбита −15° вокруг P", "orbit +15 deg": "орбита +15° вокруг P",
       "dolly D/6": "вперёд D/6", "dolly D/3": "вперёд D/3", "rise D/6": "вверх D/6",
       "strafe left, yaw half hfov out": "из точки 1, поворот наружу ½ угла обзора",
       "strafe right, yaw half hfov out": "из точки 2, поворот наружу ½ угла обзора"}


def to_b(p):
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


def view3d():
    win = bpy.context.window_manager.windows[0]
    for ar in win.screen.areas:
        if ar.type == "VIEW_3D":
            return win, ar, [r for r in ar.regions if r.type == "WINDOW"][0], ar.spaces.active
    raise RuntimeError("no 3D view")


def mat(name, rgb, strength=1.0):
    m = bpy.data.materials.get(PFX + name) or bpy.data.materials.new(PFX + name)
    nt = m.node_tree
    if not [n for n in nt.nodes if n.type == "EMISSION"]:
        nt.nodes.clear()
        em, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    em = [n for n in nt.nodes if n.type == "EMISSION"][0]
    em.inputs["Color"].default_value = (*rgb, 1.0)
    em.inputs["Strength"].default_value = strength
    m.diffuse_color = (*rgb, 1.0)
    return m


def coll(name, parent):
    c = bpy.data.collections.new(PFX + name)
    parent.children.link(c)
    return c


def lines(name, polys, rgb, c, px=1.6, strength=1.0):
    """One curve object of polylines (Atlas coordinates); its tube width follows the view (``px`` pixels)."""
    cu = bpy.data.curves.new(PFX + name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", 0.01, 0
    for pl in polys:
        pts = to_b(np.asarray(pl, float))
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        sp.points.foreach_set("co", np.c_[pts, np.ones(len(pts))].ravel().tolist())
    cu.materials.append(mat(name, rgb, strength))
    o = bpy.data.objects.new(PFX + name, cu)
    c.objects.link(o)
    o["vp2_px"] = px
    return o


def frustum(c2w, L, hfov, aspect):
    t = math.tan(math.radians(hfov) / 2)
    m = np.asarray(c2w, float)
    o, R = m[:3, 3], m[:3, :3]
    cs = [R @ (np.array([sx * t, sy * t * aspect, -1.0]) * L) + o for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    up = R @ (np.array([0, t * aspect * 1.45, -1.0]) * L) + o
    return [[cs[0], cs[1], cs[2], cs[3], cs[0], o, cs[1], cs[2], o, cs[3]], [cs[3], up, cs[2]]]


def frusta(c2ws, L, hfov, aspect):
    out = []
    for m in c2ws:
        out += frustum(m, L, hfov, aspect)
    return out


def pitch_deg(c2ws):
    f = -np.asarray(c2ws)[:, :3, 2]
    return np.degrees(np.arcsin(np.clip(f[:, 1], -1, 1)))


def text(name, rows, c, size=1.0, target=None):
    """FONT object, one material (colour) per row."""
    cu = bpy.data.curves.new(PFX + name, "FONT")
    f = bpy.data.fonts.get("vp2 segoeui")
    if f is None:
        f = bpy.data.fonts.load(FONT)
        f.name = "vp2 segoeui"
    cu.font = f
    cu.body = "\n".join(t for t, _ in rows)
    cu.size, cu.align_x, cu.align_y = size, "LEFT", "TOP"
    for k, (_, rgb) in enumerate(rows):
        cu.materials.append(mat(f"text {rgb}", rgb, 1.0))
    i = 0
    for k, (t, _) in enumerate(rows):
        for j in range(len(t)):
            cu.body_format[i + j].material_index = k
        i += len(t) + 1
    o = bpy.data.objects.new(PFX + name, cu)
    c.objects.link(o)
    if target is not None:
        o.constraints.new("COPY_ROTATION").target = target
    return o


def legend(name, rows, c):
    o = text(name, rows, c)
    o["vp2_legend"] = True
    longest = max(len(t) for t, _ in rows)
    w, h = 0.52 * longest + 0.6, 1.2 * len(rows) + 0.5
    me = bpy.data.meshes.new(PFX + name + " plate")
    me.from_pydata([(-0.3, 0.35, -0.02), (w, 0.35, -0.02), (w, -h, -0.02), (-0.3, -h, -0.02)], [], [(0, 1, 2, 3)])
    me.materials.append(mat("legend plate", (0.015, 0.017, 0.022), 1.0))
    p = bpy.data.objects.new(PFX + name + " plate", me)
    c.objects.link(p)
    p.parent = o
    return o


def label_target(scene_coll):
    t = bpy.data.objects.get(PFX + "label target")
    if t is None:
        t = bpy.data.objects.new(PFX + "label target", None)
        scene_coll.objects.link(t)
    return t


def purge():
    for sc in list(bpy.data.scenes):
        if sc.name == SCENE_B:
            bpy.data.scenes.remove(sc)
    for c in list(bpy.data.collections):
        if c.name.startswith(PFX) or c.name.startswith("B "):
            for o in list(c.all_objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(c)
    for o in list(bpy.data.objects):
        if o.name.startswith(PFX):
            bpy.data.objects.remove(o, do_unlink=True)


# ------------------------------------------------------------------------------------------------ scene A

def build_a():
    sc = bpy.data.scenes[SCENE_A]
    hb = np.load(DATA / "hero-boat.npz")
    cr = np.load(DATA / "canal-ride.npz")
    dr = np.load(DATA / "drone.npz")
    hfov, asp = float(hb["hfov_deg"]), float(hb["aspect"])
    levels = [int(x) for x in hb["levels"]]
    root = coll("A hero-boat", sc.collection)
    old_c, v2_c = coll("A old plan (v1)", root), coll("A v2 prototype (r3)", root)
    ring_c, st_c, gr_c = coll("A v2 orbit candidates", root), coll("A v2 F3 from canal-ride", root), coll(
        "A v2 F4 from drone", root)
    leg_c = coll("A legends", root)
    stats = {"old": {}, "v2": {"n": 0, "o25": 0, "o45": 0, "orbit": 0}}
    old_all, v2_all = [], []
    for lv in levels:
        L = 0.3 * float(hb[f"L{lv}_d_med"])
        old = hb[f"L{lv}_old"]
        old_all.append(old)
        lines(f"A old L{lv}", frusta(old, L, hfov, asp), OLD_RGB[lv], old_c)
        stats["old"][lv] = len(old)
        c2w, fam, tilt = hb[f"L{lv}_v2_c2w"], hb[f"L{lv}_v2_fam"], hb[f"L{lv}_v2_tilt"]
        v2_all.append(c2w)
        for key, m in (("n", (fam == 1) & (tilt == 0)), ("o25", (fam == 1) & (tilt == 25)),
                       ("o45", (fam == 1) & (tilt == 45)), ("orbit", fam == 2)):
            if m.any():
                lines(f"A v2 L{lv} {key}", frusta(c2w[m], L, hfov, asp), FAM[key][0], v2_c,
                      px=2.6 if key == "orbit" else 1.6)
                stats["v2"][key] += int(m.sum())
        cand = hb[f"L{lv}_orbit_cand"]
        if len(cand) and float(hb[f"L{lv}_d_med"]) <= 10.0:  # coarse-level rings (r ~ 55 m) would cross the close-up
            Pp = hb["prim_point_inscription"]
            s = 0.04 * float(hb[f"L{lv}_d_med"])
            ticks = [[p - [s, 0, 0], p + [s, 0, 0]] for p in cand] + [[p - [0, s, 0], p + [0, s, 0]] for p in cand]
            lines(f"A orbit candidates L{lv}", ticks, GREY, ring_c, px=1.4)
            rr = np.linalg.norm(cand - Pp, axis=1)
            rings = []
            for r in np.unique(np.round(rr, 3)):
                for el in (0.0, 22.5, 45.0):
                    a = np.radians(np.arange(0, 361, 5))
                    e = math.radians(el)
                    rings.append(Pp + r * np.stack([np.cos(e) * np.cos(a), np.full(len(a), math.sin(e)),
                                                    np.cos(e) * np.sin(a)], 1))
            lines(f"A orbit rings L{lv}", rings, GREY, ring_c, px=0.8, strength=0.6)
    n_st = n_gr = 0
    st_y = []
    for src, fam_id, key, cdst in ((cr, 3, "station", st_c), (dr, 4, "grid", gr_c)):
        for lv in [int(x) for x in src["levels"]]:
            m = src[f"L{lv}_v2_fam"] == fam_id
            if m.any():
                if key == "station":
                    st_y.append(src[f"L{lv}_v2_c2w"][m][:, 1, 3])
                L = 0.3 * float(src[f"L{lv}_d_med"]) if key == "grid" else 0.6
                lines(f"A v2 {key} L{lv}", frusta(src[f"L{lv}_v2_c2w"][m], L, hfov, asp), FAM[key][0], cdst,
                      px=2.0)
                if key == "station":
                    n_st += int(m.sum())
                else:
                    n_gr += int(m.sum())
    for k in cr.files:
        if k.startswith("prim_path_"):
            lines("A canal-ride path", [cr[k]], FAM["station"][0], st_c, px=1.0, strength=0.5)
    for k in dr.files:
        if k.startswith("prim_volume_"):
            lo, hi = dr[k]
            ring = lambda y: [[lo[0], y, lo[2]], [hi[0], y, lo[2]], [hi[0], y, hi[2]], [lo[0], y, hi[2]],  # noqa: E731
                              [lo[0], y, lo[2]]]
            box = [ring(lo[1]), ring(hi[1])] + [[[x, lo[1], z], [x, hi[1], z]] for x in (lo[0], hi[0])
                                                for z in (lo[2], hi[2])]
            lines("A drone volume", box, FAM["grid"][0], gr_c, px=1.0, strength=0.5)
    old_all, v2_all = np.concatenate(old_all), np.concatenate(v2_all)
    po, pv = pitch_deg(old_all), pitch_deg(v2_all)
    head = ("Сейчас (план v1, `gigasplat plan`): {} камер уровней {}–{}, цвет = уровень".format(
        len(old_all), levels[0], levels[-1]), WHITE)
    rows = [head] + [(f"уровень {lv}: {stats['old'][lv]} камер", OLD_RGB[lv]) for lv in levels] + [
        (f"смотрят вниз (наклон ≤ −60°): {np.mean(po <= -60):.0%}; косо (−60…−10°): "
         f"{np.mean((po > -60) & (po <= -10)):.0%}", WHITE),
        ("точка фокуса «inscription» (надпись на лодке) внутри левого скопления камер, крупно на кадре 03", WHITE)]
    legend("A legend old", rows, leg_c)
    base = [(f"v2 (прототип, настройки r3): {len(v2_all)} камер уровней {levels[0]}–{levels[-1]}, цвет = семейство",
             WHITE)] + [(f"{FAM[k][1]}: {stats['v2'][k]}", FAM[k][0]) for k in ("n", "o25", "o45", "orbit")]
    tail = [(f"смотрят вниз (≤ −60°): {np.mean(pv <= -60):.0%}; косо (−60…−10°): "
             f"{np.mean((pv > -60) & (pv <= -10)):.0%}", WHITE)]
    legend("A legend v2", base + [
        (f"{FAM['station'][1]}: 0 — у hero-boat нет зоны зрителя", FAM["station"][0]),
        (f"{FAM['grid'][1]}: 0 — у hero-boat нет объёма полёта", FAM["grid"][0])] + tail + [
        ("точка фокуса «inscription» внутри левого скопления камер, крупно на кадре 03", WHITE)], leg_c)
    legend("A legend v2 close", [
        ("v2 у надписи: серые кольца и крестики = кандидаты орбит F2 (0°, 22.5°, 45°; радиусы r и 2r)", WHITE),
        (f"белые камеры = выбранные орбиты: {stats['v2']['orbit']} из всех кандидатов", FAM["orbit"][0]),
        (f"розовые = станции зрителя F3 сцены canal-ride (тот же мир, путь лодки рядом): {n_st}", FAM["station"][0]),
        ("    выбрано по высоте (путь = глаз, 1 м над водой): бедро 0.4 м — {}, глаз 1.0 м — {}, над головой 1.5 м — {}"
         .format(*[int(np.sum(np.abs(np.concatenate(st_y) - y) < 0.05)) for y in (0.4, 1.0, 1.5)]), FAM["station"][0]),
        ("показаны уровни 3–4 (крупные уровни 1–2 скрыты, их камеры в 55 м)", WHITE),
        (FAM["n"][1], FAM["n"][0]), (FAM["o25"][1], FAM["o25"][0]), (FAM["o45"][1], FAM["o45"][0])], leg_c)
    legend("A legend v2 top", base + [
        (f"{FAM['station'][1]} из canal-ride (тот же мир): {n_st}", FAM["station"][0]),
        (f"{FAM['grid'][1]} из drone (тот же мир): {n_gr}", FAM["grid"][0]), ("вид сверху, ортографический", WHITE)],
           leg_c)
    if not [o for o in bpy.data.objects if o.name.startswith("world ")]:
        with bpy.context.temp_override(**ctx()):
            bpy.ops.gigasplat.world_show()
    return {"old": len(old_all), "v2": len(v2_all), "stations": n_st, "grid": n_gr, "v2_fam": stats["v2"]}


# ------------------------------------------------------------------------------------------------ scene B

def build_b():
    rig = json.loads((DATA / "l0_rigs.json").read_text(encoding="utf-8"))
    sc = bpy.data.scenes.new(SCENE_B)
    names = ["photo on the corridor relief", "L0 rig (numbered frustums)", "E1 primitives", "shot cameras"]
    with bpy.data.libraries.load(str(E1_BLEND), link=False) as (src, dst):
        dst.collections = [n for n in names if n in src.collections]
    new = {}
    for c in dst.collections:
        if c is None:
            continue
        new[c.name.split(".")[0]] = c
        c.name = "B " + {"photo on the corridor relief": "photo on the corridor depth model (E1)",
                         "L0 rig (numbered frustums)": "old L0 rig (E1, current planner)",
                         "E1 primitives": "E1 primitives", "shot cameras": "e1 shot cameras"}.get(
            c.name.split(".")[0], c.name)
        sc.collection.children.link(c)
    old_c = bpy.data.collections.get("B old L0 rig (E1, current planner)")
    for o in old_c.all_objects:
        if o.type == "CURVE" and o.data.bevel_depth > 0:
            o["vp2_px"] = 2.0
    lt = [o for o in bpy.data.objects if o.name.startswith("label target (labels copy")]
    v2c = bpy.data.collections.new("B v2 L0 rig (§2.8 round 1)")
    sc.collection.children.link(v2c)
    legc = bpy.data.collections.new("B legends")
    sc.collection.children.link(legc)
    tgt = label_target(sc.collection)
    for o in old_c.all_objects:
        for con in o.constraints:
            if con.type in ("COPY_ROTATION", "COPY_SCALE") and con.type == "COPY_ROTATION":
                con.target = tgt
            elif con.type == "COPY_SCALE":
                con.target = tgt
    hfov = float(rig["hfov_deg"])
    lens = 36.0 / (2 * math.tan(math.radians(hfov) / 2))
    c0 = np.asarray(rig["input_c2w"])[:3, 3]
    ctx_lines = []
    for t in rig["v2"]:
        kind = ("yaw" if "yaw" in t["kind"] else t["kind"].split()[0])
        rgb = L0_RGB[kind]
        m = np.asarray(t["c2w"], float)
        lines(f"B v2 L0 {t['n']} {t['kind']}", frustum(m, 4.0, hfov, 720 / 1280), rgb, v2c, px=2.6)
        at = m[:3, :3] @ np.array([0, 0.9, -4.6]) + m[:3, 3]
        lb = text(f"B v2 label {t['n']}", [(str(t["n"]), rgb)], v2c, size=0.9, target=tgt)
        lb.location = Vector(to_b(at).tolist())
        cd = bpy.data.cameras.new(PFX + f"v2 L0 {t['n']}")
        cd.sensor_fit, cd.sensor_width, cd.lens, cd.clip_start, cd.clip_end = "HORIZONTAL", 36.0, lens, 0.05, 2000
        co = bpy.data.objects.new(f"v2 L0 {t['n']} {t['kind']}", cd)
        v2c.objects.link(co)
        A4 = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
        co.matrix_world = Matrix((A4 @ m).tolist())
        ctx_lines.append([m[:3, 3], c0])
    lines("B v2 context lines (target -> posed input)", ctx_lines, WHITE, v2c, px=1.2, strength=0.7)
    Pp = np.asarray(rig["P"])
    s = 0.8
    lines("B v2 P marker", [[Pp - [s, 0, 0], Pp + [s, 0, 0]], [Pp - [0, s, 0], Pp + [0, s, 0]],
                            [Pp - [0, 0, s], Pp + [0, 0, s]]], WHITE, v2c, px=3.0)
    D = rig["D_m"]
    rows = [("v2 L0, первый запрос (§2.8): 9 целей по порядку генерации, контекст = само фото", WHITE)]
    for t in rig["v2"]:
        kind = ("yaw" if "yaw" in t["kind"] else t["kind"].split()[0])
        rus = RUS[t["kind"]]
        flag = []
        if t["shift_m"] > D / 3 + 1e-6:
            flag.append(f"сдвиг {t['shift_m']:.1f} м > D/3 = {D / 3:.1f} м")
        if t["k"] < 0.5:
            flag.append("известно < 50 %")
        rows.append((f"{t['n']}: {rus}; сдвиг {t['shift_m']:.1f} м, поворот {t['turn_deg']:.0f}°, известно "
                     f"{t['k']:.0%}" + (" — НАРУШЕНИЕ: " + ", ".join(flag) if flag else ""), L0_RGB[kind]))
    rows += [(f"8 и 9 стоят в тех же точках, что 1 и 2: своих центров 7, а не 9", WHITE),
             (f"белые линии: цель → кадр-якорь (фото); крест = P, центр глубины фото; D = {D:.1f} м", WHITE)]
    legend("B legend v2", rows, legc)["vp2_line_px"] = 16
    old = rig["old_kept"]
    legend("B legend old", [("Сейчас (L0 v1, E1-plan): 12 целей, номера = id кандидата", WHITE),
                            (f"оранжевые 1–6, 34–36: повороты на месте фото (сдвиг 0 м), известно "
                             f"{min(o['k'] for o in old if o['kind'] == 'rotation'):.0%}–"
                             f"{max(o['k'] for o in old if o['kind'] == 'rotation'):.0%}", (1.0, 0.55, 0.1)),
                            ("жёлтые 37–39: шаги вперёд 7.4 / 14.7 / 22.1 м", (1.0, 0.92, 0.2)),
                            (f"разных центров: {rig['old_distinct_centres']} из 12 (9 поворотов без параллакса)",
                             WHITE), ("белая рамка = камера фото; красный шар = надпись", WHITE)], legc)
    for t in rig["v2"]:
        legend(f"B legend through {t['n']}", [
            (f"Вид через v2 цель {t['n']} ({RUS[t['kind']]}): известно по фото {t['k']:.0%} кадра", WHITE),
            ("цветное = фото на модели глубины; тёмное = фото этого не видит, Atlas придумает", WHITE)], legc)
    return {"v2": len(rig["v2"]), "old": len(old)}


# ------------------------------------------------------------------------------------------------ shots

def ctx():
    win, ar, reg, _ = view3d()
    return {"window": win, "area": ar, "region": reg}


def set_scene(name):
    """Switch the window's scene (only when needed: a switch shows a short notice that lands in the next shots, so
    switch in a call of its own, VP2_MODE "scene", a few seconds before the shots)."""
    win = bpy.context.window_manager.windows[0]
    if win.scene.name != name:
        win.scene = bpy.data.scenes[name]
    bpy.context.view_layer.update()


def show(names_on, names_off):
    sc = bpy.context.window_manager.windows[0].scene
    lc = {c.name: c for c in _walk(bpy.context.window_manager.windows[0].view_layer.layer_collection)}
    for n in names_on:
        if n in lc:
            lc[n].exclude, lc[n].hide_viewport = False, False
    for n in names_off:
        if n in lc:
            lc[n].hide_viewport = True
    return sc


def _walk(lc):
    yield lc
    for ch in lc.children:
        yield from _walk(ch)


def set_view(rot_euler_deg=None, loc=None, dist=None, ortho=False, look=None):
    _, _, _, sp = view3d()
    rv = sp.region_3d
    if rv.view_perspective == "CAMERA":
        rv.view_perspective = "PERSP"
    sp.use_local_camera = False
    if look is not None:  # (eye, target) in Blender coordinates
        eye, tg = Vector(look[0]), Vector(look[1])
        rv.view_rotation = (tg - eye).to_track_quat("-Z", "Y")
        rv.view_location, rv.view_distance = tg, (tg - eye).length
    else:
        rv.view_rotation = Euler([math.radians(a) for a in rot_euler_deg]).to_quaternion()
        rv.view_location, rv.view_distance = Vector(loc), dist
    rv.view_perspective = "ORTHO" if ortho else "PERSP"


def place_overlays(legend_name, x=24, top=62):
    win, ar, reg, sp = view3d()
    rv = sp.region_3d
    inv = rv.view_matrix.inverted()
    q = inv.to_quaternion()
    eye = inv.translation
    fwd = q @ Vector((0, 0, -1))
    d = 0.12 * (rv.view_distance if rv.view_perspective != "CAMERA" else 20.0)
    ref = eye + fwd * d
    y = reg.height - top
    a = region_2d_to_location_3d(reg, rv, (x, y), ref)
    b = region_2d_to_location_3d(reg, rv, (x + 100, y), ref)
    wpp_legend = (b - a).length / 100
    for o in bpy.data.objects:
        if o.get("vp2_legend"):
            o.hide_viewport = o.name != PFX + legend_name
            for ch in o.children:
                ch.hide_viewport = o.hide_viewport
    lg = bpy.data.objects.get(PFX + legend_name)
    if lg is not None:
        lg.rotation_mode = "QUATERNION"
        lg.rotation_quaternion = q
        lg.location = a
        s = float(lg.get("vp2_line_px", 21)) * wpp_legend
        lg.scale = (s, s, s)
    # line width in pixels at the depth of the view centre
    piv = rv.view_location if rv.view_perspective != "CAMERA" else eye + fwd * 20.0
    cx, cy = reg.width / 2, reg.height / 2
    p0 = region_2d_to_location_3d(reg, rv, (cx, cy), piv)
    p1 = region_2d_to_location_3d(reg, rv, (cx + 100, cy), piv)
    wpp = (p1 - p0).length / 100
    for o in bpy.data.objects:
        if o.type == "CURVE" and "vp2_px" in o:
            o.data.bevel_depth = 0.5 * float(o["vp2_px"]) * wpp
    for o in bpy.data.objects:
        if o.name.startswith(PFX + "label target") or o.name.startswith("label target (labels copy"):
            o.rotation_mode = "QUATERNION"
            o.rotation_quaternion = q
            o.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def clean_view(on):
    _, _, _, sp = view3d()
    sp.show_region_ui = not on
    sp.show_region_toolbar = sp.show_region_header = sp.show_region_tool_header = not on
    sp.show_gizmo = not on
    sp.lens = 50.0
    sp.overlay.show_text = not on
    sp.overlay.show_stats = False
    sp.overlay.show_cursor = not on
    sp.overlay.show_floor = not on
    sp.overlay.show_axis_x = sp.overlay.show_axis_y = not on
    sp.overlay.show_extras = True
    sp.shading.type = "MATERIAL"
    sp.shading.studiolight_background_alpha = 0.0
    sp.clip_start = 0.05
    for o in bpy.context.selected_objects:
        o.select_set(False)


def snap(name, legend_name):
    """Window screenshot cropped to the 3D view (screenshot_area returned a 1 × 1 PNG in Blender 5.3.1)."""
    with bpy.context.temp_override(**ctx()):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)  # the view matrices follow the new view
    place_overlays(legend_name)
    with bpy.context.temp_override(**ctx()):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=12)
    tmp = DATA / "_window.png"
    shot(str(tmp))  # noqa: F821 - the bridge's own helper
    win, _, reg, _ = view3d()
    img = bpy.data.images.load(str(tmp), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    k = w / win.width
    x0, y0, cw, ch = (int(round(v * k)) for v in (reg.x, reg.y, reg.width, reg.height))
    crop = np.ascontiguousarray(px[y0:y0 + ch, x0:x0 + cw])
    out = bpy.data.images.new(PFX + "crop", crop.shape[1], crop.shape[0])
    out.pixels.foreach_set(crop.ravel())
    out.filepath_raw, out.file_format = str(SHOW / name), "PNG"
    out.save()
    bpy.data.images.remove(img)
    bpy.data.images.remove(out)
    return f"{SHOW / name} {crop.shape[1]}x{crop.shape[0]}"


A_ALL = ["vp2 A old plan (v1)", "vp2 A v2 prototype (r3)", "vp2 A v2 orbit candidates", "vp2 A v2 F3 from canal-ride",
         "vp2 A v2 F4 from drone"]
B_ALL = ["B old L0 rig (E1, current planner)", "B v2 L0 rig (§2.8 round 1)", "B e1 shot cameras"]


def a_overview_view():
    hb = np.load(DATA / "hero-boat.npz")
    cs = np.concatenate([hb[f"L{lv}_old"][:, :3, 3] for lv in hb["levels"]] +
                        [hb[f"L{lv}_v2_c2w"][:, :3, 3] for lv in hb["levels"]])
    cb = to_b(cs)
    lo, hi = np.percentile(cb, 1, axis=0), np.percentile(cb, 99, axis=0)
    centre = (lo + hi) / 2
    rad = float(np.linalg.norm(hi - lo)) / 2
    set_view((58, 0, -28), centre.tolist(), rad * 2.3)
    return centre, rad


def shots(only=None):
    out = {}
    hb = np.load(DATA / "hero-boat.npz")
    Pb = to_b(hb["prim_point_inscription"])
    plan = [
        ("01_hero-boat_old_overview.png", SCENE_A, ["vp2 A old plan (v1)"], A_ALL[1:], "overview", "A legend old"),
        ("02_hero-boat_v2_overview.png", SCENE_A, ["vp2 A v2 prototype (r3)"], [A_ALL[0]] + A_ALL[2:], "overview",
         "A legend v2"),
        ("03_hero-boat_v2_closeup_inscription.png", SCENE_A, ["vp2 A v2 prototype (r3)", "vp2 A v2 orbit candidates",
                                                              "vp2 A v2 F3 from canal-ride"],
         ["vp2 A old plan (v1)", "vp2 A v2 F4 from drone"], "close", "A legend v2 close"),
        ("04_hero-boat_v2_top.png", SCENE_A, ["vp2 A v2 prototype (r3)", "vp2 A v2 F3 from canal-ride",
                                              "vp2 A v2 F4 from drone"],
         ["vp2 A old plan (v1)", "vp2 A v2 orbit candidates"], "top", "A legend v2 top"),
        ("06_egypt_old_L0_overview.png", SCENE_B, [B_ALL[0]], [B_ALL[1], B_ALL[2]], "b_over", "B legend old"),
        ("07_egypt_v2_L0_overview.png", SCENE_B, [B_ALL[1]], [B_ALL[0], B_ALL[2]], "b_over", "B legend v2"),
    ]
    for n in (globals().get("VP2_THROUGH") or [3, 8]):
        plan.append((f"{len(plan) + 2:02d}_egypt_v2_through_target_{n}.png", SCENE_B, [], B_ALL, f"cam:{n}",
                     f"B legend through {n}"))
    for name, scn, on, off, v, leg in plan:
        if only and name[:2] not in only:
            continue
        set_scene(scn)
        show(on, off)
        if v == "overview":
            a_overview_view()
        elif v == "close":
            set_view((62, 0, -38), Pb.tolist(), float(globals().get("VP2_CLOSE_DIST", 26.0)))
            for o in bpy.data.objects:
                if o.name.startswith(("vp2 A v2 L1 ", "vp2 A v2 L2 ")):
                    o.hide_viewport = True
        elif v == "top":
            c, rad = a_overview_view()
            set_view((0, 0, 0), [c[0], c[1], 0.0], rad * 2.2, ortho=True)
        elif v == "b_over":  # eye inside the corridor (|x| < 13), behind and above the photo camera
            set_view(look=(tuple(to_b([5.0, 7.0, 8.0])), tuple(to_b([-1.0, 2.5, -9.0]))))
            view3d()[3].lens = 24.0
        elif v.startswith("cam:"):  # the viewport at the target's pose and horizontal field of view (no passepartout)
            k = int(v[4:])
            cam = [o for o in bpy.data.objects if o.name.startswith(f"v2 L0 {k} ")][0]
            mw = cam.matrix_world
            q = mw.to_quaternion()
            sp = view3d()[3]
            sp.region_3d.view_perspective = "PERSP"
            sp.region_3d.view_rotation = q
            sp.region_3d.view_distance = 10.0
            sp.region_3d.view_location = mw.translation + q @ Vector((0, 0, -10.0))
            hfov = 2 * math.atan(18.0 / cam.data.lens)
            sp.lens = 36.0 / math.tan(hfov / 2)  # the viewport fits 72 mm of sensor across the larger side
            sp.overlay.show_extras = False
        out[name] = snap(name, leg)
        view3d()[3].overlay.show_extras = True
        for o in bpy.data.objects:
            if o.name.startswith(("vp2 A v2 L1 ", "vp2 A v2 L2 ")):
                o.hide_viewport = False
    return out


def final():
    clean_view(False)
    _, _, _, sp = view3d()
    set_scene(SCENE_A)
    show(["vp2 A v2 prototype (r3)"], [A_ALL[0]] + A_ALL[2:])
    a_overview_view()
    with bpy.context.temp_override(**ctx()):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)  # the view matrices follow the new view
    place_overlays("A legend v2", x=70, top=130)  # clear of the toolbar, header and view name of the normal window
    sp.show_region_ui = True


MODE = globals().get("VP2_MODE", "build")
if MODE == "build":
    purge()
    parts = globals().get("VP2_PARTS", "AB")
    ra = build_a() if "A" in parts else None
    rb = build_b() if "B" in parts else None
    set_scene(SCENE_A)
    print(json.dumps({"A": ra, "B": rb}))
elif MODE == "clean":  # region visibility applies only after the event loop runs: a call of its own before "shots"
    clean_view(True)
    print("clean view set")
elif MODE == "scene":
    set_scene(globals().get("VP2_SCENE", SCENE_A))
    print("scene", bpy.context.window_manager.windows[0].scene.name)
elif MODE == "save":
    p = SHOW / "vp2_show.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(p), copy=True, compress=True)
    print("saved", p, p.stat().st_size)
elif MODE == "shots":
    print(json.dumps(shots(globals().get("VP2_ONLY")), indent=1))
elif MODE == "final":
    final()
    print("final view set")
