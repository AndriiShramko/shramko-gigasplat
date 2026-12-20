"""Pictures for the growth planner prototype (PIL only, Russian captions). Called by growth_proto.py --stage show.

Writes work/growth/show/: 01_top_<preset>.png, 02_side_<preset>.png, 03_view_<1..3>.png, 04_holes_per_round.png.
Cameras are a dot plus a short arrow, no frustums.
"""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from growth_proto import PRESETS, S, Grid, fx_of, yaw_pitch_R, read_spz

FONT = "C:/Windows/Fonts/arial.ttf"
FONT_B = "C:/Windows/Fonts/arialbd.ttf"
VIRIDIS = [(68, 1, 84), (65, 68, 135), (42, 120, 142), (34, 168, 132), (122, 209, 81), (253, 231, 37)]
TRUNK = (20, 30, 90)
CLASS_COL = {0: (90, 40, 60), 1: (150, 162, 150), 2: (150, 190, 232), 3: (255, 140, 0), 4: (255, 222, 120)}
NAMES = {"tight": "узкий", "normal": "обычный", "wide": "широкий"}


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def round_colour(r, n):
    t = 0.0 if n <= 1 else (r - 1) / (n - 1)
    x = t * (len(VIRIDIS) - 1)
    i = min(int(x), len(VIRIDIS) - 2)
    f = x - i
    return tuple(int(VIRIDIS[i][k] * (1 - f) + VIRIDIS[i + 1][k] * f) for k in range(3))


def arrow(dr, x, y, dx, dy, length, col, width=2):
    n = math.hypot(dx, dy)
    if n < 1e-6:
        dr.ellipse([x - 3, y - 3, x + 3, y + 3], outline=col, width=2)
        return
    dx, dy = dx / n * length, dy / n * length
    x2, y2 = x + dx, y + dy
    dr.line([x, y, x2, y2], fill=col, width=width)
    a = math.atan2(dy, dx)
    for s in (2.6, -2.6):
        dr.line([x2, y2, x2 + 6 * math.cos(a + s), y2 + 6 * math.sin(a + s)], fill=col, width=width)


def cost_text(tot):
    lo, hi = tot["cost_range"]
    return f"≥ {lo:,}–{hi:,} кредитов".replace(",", " ")


def reach_text(name):
    p = PRESETS[name]
    return f"охват вбок {p['side']:.0f} м, вверх {p['up']:.0f} м, вниз {p['down']:.0f} м, видов в небо {p['sky']}"


def legend(dr, x, y, items):
    f = font(17)
    for kind, col, text in items:
        if kind == "line":
            dr.line([x, y + 10, x + 34, y + 10], fill=col, width=6)
        elif kind == "thin":
            dr.line([x, y + 10, x + 34, y + 10], fill=col, width=1)
        elif kind == "drop":
            dr.ellipse([x + 10, y + 3, x + 24, y + 17], outline=(200, 30, 30), width=2)
            dr.line([x + 10, y + 3, x + 24, y + 17], fill=(200, 30, 30), width=2)
        else:
            dr.ellipse([x + 11, y + 4, x + 23, y + 16], fill=col)
        dr.text((x + 44, y), text, fill=(20, 20, 20), font=f)
        y += 26
    return y


def draw_map(out, G, T3, iz_floor, trunk_P, trunk_n, res, name, n_col, side):
    rounds = res[name]["rounds"]
    tot = res[name]["totals"]
    allP = [trunk_P] + [np.array([v["P"] for v in r["views"]]) for r in rounds if r["views"]]
    allP = np.vstack(allP)
    xy = trunk_P[:, :2] - trunk_P[:, :2].mean(0)
    e1 = np.linalg.eigh(xy.T @ xy)[1][:, -1]
    if side:
        def to2(P):
            return np.stack([(P[:, :2] - trunk_P[:, :2].mean(0)) @ e1, P[:, 2]], 1)
    else:
        def to2(P):
            return P[:, :2]
    A = to2(allP)
    a0, a1 = A.min(0) - 12, A.max(0) + 12
    Wm, Hm, L, Tm = 1150, 900, 40, 110
    s = min(Wm / (a1[0] - a0[0]), Hm / (a1[1] - a0[1]))
    Wi, Hi = int((a1[0] - a0[0]) * s), int((a1[1] - a0[1]) * s)
    img = Image.new("RGB", (L + Wi + 470, Tm + Hi + 60), (255, 255, 255))
    # background: the stand-in world (splat voxels), top = highest surface, side = density along the other axis
    occ = np.argwhere(T3)
    occ = occ[occ[:, 2] != iz_floor]
    C = G.lo + (occ + 0.5) * G.vox
    B = to2(C)
    m = np.all((B >= a0) & (B <= a1), 1)
    B, C = B[m], C[m]
    px = ((B[:, 0] - a0[0]) * s).astype(int).clip(0, Wi - 1)
    py = ((a1[1] - B[:, 1]) * s).astype(int).clip(0, Hi - 1)
    bg = np.full((Hi, Wi), 255.0)
    if side:
        cnt = np.zeros((Hi, Wi))
        np.add.at(cnt, (py, px), 1)
        bg = 255 - 120 * np.log1p(cnt) / max(np.log1p(cnt).max(), 1e-9)
    else:
        top = np.full((Hi, Wi), -np.inf)
        np.maximum.at(top, (py, px), C[:, 2])
        zz = (top - np.nanmin(C[:, 2])) / max(np.ptp(C[:, 2]), 1e-9)
        bg = np.where(np.isfinite(top), 225 - 110 * zz, 255)
    img.paste(Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert("RGB"), (L, Tm))
    dr = ImageDraw.Draw(img)

    def P2(P):
        q = to2(np.atleast_2d(np.asarray(P, float)))
        return [(L + (x - a0[0]) * s, Tm + (a1[1] - y) * s) for x, y in q]

    for r in rounds:
        for v in r["views"]:
            (x, y), (x2, y2) = P2(v["P"])[0], P2(v["parent_P"])[0]
            dr.line([x, y, x2, y2], fill=(120, 120, 120), width=1)
    dr.line(P2(trunk_P), fill=TRUNK, width=6, joint="curve")
    x0, y0 = P2(trunk_P[0])[0]
    dr.regular_polygon((x0, y0, 11), 5, fill=(220, 30, 30))
    dr.text((x0 + 12, y0 - 26), f"{int(trunk_n[0]):03d} — ваше фото", fill=(160, 0, 0), font=font(17, True))
    for r in rounds:
        col = round_colour(r["round"], n_col)
        for v in r["views"]:
            x, y = P2(v["P"])[0]
            yaw, pitch = math.radians(v["yaw"]), math.radians(v["pitch"])
            f = np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
            if side:
                dx, dy = float(f[:2] @ e1), -float(f[2])
            else:
                dx, dy = float(f[0]), -float(f[1])
            arrow(dr, x, y, dx, dy, 18 * math.hypot(dx, dy), col, 3)
            if v["dropped"]:
                dr.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(200, 30, 30), width=2)
                dr.line([x - 7, y - 7, x + 7, y + 7], fill=(200, 30, 30), width=2)
            else:
                dr.ellipse([x - 6, y - 6, x + 6, y + 6], fill=col, outline=(255, 255, 255))
    # scale bar 10 m
    sx, sy = L + 10, Tm + Hi + 22
    dr.line([sx, sy, sx + 10 * s, sy], fill=(0, 0, 0), width=4)
    dr.text((sx + 10 * s + 8, sy - 11), "10 м", fill=(0, 0, 0), font=font(17))
    view = "Вид сбоку (вдоль главной оси прогулки, высота вверх)" if side else "Вид сверху (север вверху)"
    dr.text((L, 14), f"{view}: рост сцены от вашей прогулки, пресет «{NAMES[name]}»", fill=(0, 0, 0), font=font(24, True))
    dr.text((L, 48), f"{reach_text(name)}. Итог: {tot['rounds']} раундов, {tot['views']} видов "
            f"({tot['dropped']} отброшено), {tot['requests']} запросов, {cost_text(tot)}", fill=(30, 30, 30), font=font(18))
    dr.text((L, 74), "Фон: мир-заместитель (сплаты вашей прогулки); " +
            ("темнее = больше поверхностей по глубине" if side else "темнее = выше поверхность"),
            fill=(90, 90, 90), font=font(16))
    items = [("line", TRUNK, "ствол: ваша прогулка, 65 кадров"), ("thin", (120, 120, 120), "связь с родительским кадром")]
    for r in rounds[1:]:
        items.append(("dot", round_colour(r["round"], n_col), f"раунд {r['round']}: {len(r['views'])} видов"))
    if tot["dropped"]:
        items.append(("drop", None, "вид отброшен (не согласен)"))
    legend(dr, L + Wi + 30, Tm, items)
    img.save(out / f"{'02_side' if side else '01_top'}_{name}.png")


def render_splats(P, R, fx, pos, col, w=640, h=360):
    loc = (pos - P) @ R
    z = -loc[:, 2]
    m = z > 0.2
    loc, z, c = loc[m], z[m], col[m]
    sc = w / W_REF
    u = (w / 2 + fx * sc * loc[:, 0] / z).astype(int)
    v = (h / 2 - fx * sc * loc[:, 1] / z).astype(int)
    ins = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    u, v, z, c = u[ins], v[ins], z[ins], c[ins]
    rad = np.clip(fx * sc * 0.18 / z, 0, 3).astype(int)
    U, V, Z, Cc = [u], [v], [z], [c]
    for dx in range(-3, 4):
        for dy in range(-3, 4):
            if (dx, dy) == (0, 0):
                continue
            k = rad >= max(abs(dx), abs(dy))
            if k.any():
                U.append(np.clip(u[k] + dx, 0, w - 1))
                V.append(np.clip(v[k] + dy, 0, h - 1))
                Z.append(z[k] + 0.01)
                Cc.append(c[k])
    U, V, Z, Cc = map(np.concatenate, (U, V, Z, Cc))
    pix = V * w + U
    o = np.lexsort((Z, pix))
    _, first = np.unique(pix[o], return_index=True)
    sel = o[first]
    img = np.zeros((h * w, 3), np.uint8)
    img[:] = (25, 25, 35)
    img[pix[sel]] = Cc[sel]
    return Image.fromarray(img.reshape(h, w, 3))


W_REF = 1280


def draw_views(out, res, views, splat_pos, splat_col):
    kept = [(r["round"], v) for r in res["normal"]["rounds"] for v in r["views"] if not v["dropped"]]
    if not kept:
        return []
    kept.sort(key=lambda t: t[1]["k"])
    pick = [kept[0], kept[len(kept) // 2], kept[-1]]
    fx = fx_of(S["hfov"])
    names = []
    for i, (rnd, v) in enumerate(pick, 1):
        cls = views[v["img"]]
        rgb = np.zeros(cls.shape + (3,), np.uint8)
        for k, c in CLASS_COL.items():
            rgb[cls == k] = c
        left = Image.fromarray(rgb).resize((640, 360), Image.NEAREST)
        R = yaw_pitch_R(v["yaw"], v["pitch"])
        right = render_splats(np.array(v["P"]), R, fx, splat_pos, splat_col)
        img = Image.new("RGB", (1330, 560), (255, 255, 255))
        img.paste(left, (15, 90))
        img.paste(right, (675, 90))
        dr = ImageDraw.Draw(img)
        dr.text((15, 12), f"Проверка «известно около половины»: раунд {rnd}, вид {v['i'] + 1}, пресет «обычный»",
                fill=(0, 0, 0), font=font(24, True))
        dr.text((15, 48), f"Известно {v['k'] * 100:.0f} % кадра (окно {S['k_lo'] * 100:.0f}–{S['k_hi'] * 100:.0f} %), "
                f"новое в пределах охвата {v['gain'] * 100:.0f} %; родитель {v['parent']}; "
                f"высота {v['P'][2]:.0f} м, наклон {v['pitch']:.0f}°, HFOV {S['hfov']:.0f}°",
                fill=(30, 30, 30), font=font(18))
        dr.text((15, 456), "Что камера видит из уже известного (128×72 лучей)", fill=(0, 0, 0), font=font(17, True))
        dr.text((675, 456), "Сплаты прогулки с той же позиции (заместитель мира)", fill=(0, 0, 0), font=font(17, True))
        x = 15
        for k, txt in ((1, "известная поверхность"), (2, "известное небо/даль"), (3, "новое в охвате"),
                       (4, "новое небо"), (0, "неизвестно вне охвата")):
            dr.rectangle([x, 488, x + 18, 506], fill=CLASS_COL[k], outline=(0, 0, 0))
            dr.text((x + 24, 487), txt, fill=(20, 20, 20), font=font(16))
            x += 24 + int(dr.textlength(txt, font=font(16))) + 18
        dr.text((675, 487), "Справа видно, чего заместитель не знает: где кадры не смотрели,", fill=(80, 80, 80),
                font=font(16))
        dr.text((675, 509), "там пусто, а настоящая генерация там придумает новое.", fill=(80, 80, 80), font=font(16))
        fn = f"03_view_{i}.png"
        img.save(out / fn)
        names.append(fn)
    return names


def draw_holes(out, res, presets):
    Wp, Hp = 560, 420
    img = Image.new("RGB", (Wp * len(presets) + 40, Hp + 190), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    dr.text((20, 12), "Дыры по раундам: доля направлений из ваших 65 позиций, где сцена ещё не видна",
            fill=(0, 0, 0), font=font(24, True))
    series = [("all", (0, 0, 0), "все направления", False), ("sky", (40, 90, 220), "небо (выше 45°)", False),
              ("horizon", (30, 150, 60), "горизонт (±45°)", False), ("ground", (150, 90, 30), "низ (ниже 45°)", False),
              ("in_reach", (255, 120, 0), "дыры в пределах охвата", True)]
    ymax = max(r["holes"][k] for p in presets for r in res[p]["rounds"] for k, *_ in series)
    ymax = math.ceil(ymax * 10) / 10
    for j, p in enumerate(presets):
        rounds = res[p]["rounds"]
        tot = res[p]["totals"]
        x0, y0 = 20 + j * Wp + 60, 110
        w, h = Wp - 100, Hp - 110
        dr.text((x0 - 50, 50), f"«{NAMES[p]}»: {tot['rounds']} раундов, {tot['views']} видов", fill=(0, 0, 0), font=font(19, True))
        dr.text((x0 - 50, 76), f"вбок {PRESETS[p]['side']:.0f} м, вверх/вниз {PRESETS[p]['up']:.0f} м; {cost_text(tot)}",
                fill=(40, 40, 40), font=font(15))
        dr.rectangle([x0, y0, x0 + w, y0 + h], outline=(0, 0, 0))
        n = max(len(rounds) - 1, 1)
        for t in range(0, 11, 2):
            yy = y0 + h - h * (t / 10)
            dr.line([x0, yy, x0 + w, yy], fill=(225, 225, 225))
            dr.text((x0 - 44, yy - 9), f"{ymax * t * 10:.0f} %", fill=(60, 60, 60), font=font(14))
        for r in range(0, n + 1, max(1, n // 8)):
            xx = x0 + w * r / n
            dr.text((xx - 4, y0 + h + 6), str(r), fill=(60, 60, 60), font=font(14))
        dr.text((x0 + w / 2 - 30, y0 + h + 26), "раунд", fill=(60, 60, 60), font=font(15))
        for key, col, _, dashed in series:
            pts = [(x0 + w * r["round"] / n, y0 + h - h * r["holes"][key] / ymax) for r in rounds]
            if dashed:
                for a, b in zip(pts, pts[1:]):
                    for t in np.arange(0, 1, 0.2):
                        p1 = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                        p2 = (a[0] + (b[0] - a[0]) * (t + 0.1), a[1] + (b[1] - a[1]) * (t + 0.1))
                        dr.line([p1, p2], fill=col, width=3)
            elif len(pts) > 1:
                dr.line(pts, fill=col, width=4 if key == "all" else 2)
            for pt in pts:
                dr.ellipse([pt[0] - 3, pt[1] - 3, pt[0] + 3, pt[1] + 3], fill=col)
    x = 20
    for key, col, txt, dashed in series:
        dr.line([x, Hp + 150, x + 34, Hp + 150], fill=col, width=4)
        dr.text((x + 42, Hp + 140), txt, fill=(20, 20, 20), font=font(16))
        x += 42 + int(dr.textlength(txt, font=font(16))) + 26
    dr.text((20, Hp + 165), "Раунд 0 — только ваша прогулка. Небо выше 60° видно лишь с наклонённых вверх видов.",
            fill=(80, 80, 80), font=font(15))
    img.save(out / "04_holes_per_round.png")


def stage_show(web, out):
    show = out / "show"
    show.mkdir(parents=True, exist_ok=True)
    z = np.load(out / "world.npz")
    G = Grid(z["lo"], z["shape"], float(z["vox"]))
    T3 = np.unpackbits(z["T"])[:G.n].astype(bool).reshape(tuple(G.shape))
    res = json.loads((out / "growth.json").read_text(encoding="utf-8"))
    presets = [p for p in ("tight", "normal", "wide") if p in res]
    n_col = max(res[p]["totals"]["rounds"] for p in presets)
    for p in presets:
        for side in (False, True):
            draw_map(show, G, T3, int(z["iz_floor"]), z["trunk_P"], z["trunk_n"], res, p, n_col, side)
    del T3
    s = read_spz(web / "splats" / "display_500k.spz")
    a = 1 / (1 + np.exp(-s.logit_opacity))
    m = a >= 0.3
    pos = np.stack([s.pos[m, 0], -s.pos[m, 2], s.pos[m, 1]], 1).astype(np.float64)
    col = (np.clip(0.5 + 0.28209479 * s.f_dc[m], 0, 1) * 255).astype(np.uint8)
    del s
    names = draw_views(show, res, dict(np.load(out / "views.npz")), pos, col) if "normal" in res else []
    draw_holes(show, res, presets)
    print("pictures:", sorted(q.name for q in show.glob("*.png")), names)
