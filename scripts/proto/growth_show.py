"""Pictures for the growth planner prototype (PIL only, Russian captions). Called by growth_proto.py --stage show.

Writes work/growth/show/<w2|w1>_*.png and a GIF: top and side maps per reach preset (his trunk as a thick line with
frame numbers, every planned camera as a dot with an arrow coloured by sending order, its round number, a thin line
to its parent frame), a strip of small maps per round, the same as an animated GIF, three "about half known" checks
and a holes-per-round chart. Round 1 is exact; later rounds are marked as a forecast (web2) or a stand-in run (web).
"""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from growth_proto import CASES, PRESETS, S, Grid, fx_of, read_spz, yaw_pitch_R

FONT = "C:/Windows/Fonts/arial.ttf"
FONT_B = "C:/Windows/Fonts/arialbd.ttf"
ORDER_COL = [(25, 55, 185), (40, 120, 230), (60, 190, 200), (120, 205, 90), (240, 200, 40), (225, 70, 30),
             (150, 20, 20)]
TRUNK = (0, 0, 0)
CLASS_COL = {0: (90, 40, 60), 1: (150, 162, 150), 2: (150, 190, 232), 3: (255, 140, 0), 4: (255, 222, 120)}
NAMES = {"tight": "узкий", "normal": "обычный", "wide": "широкий"}
_F = {}


def font(size, bold=False):
    k = (size, bold)
    if k not in _F:
        _F[k] = ImageFont.truetype(FONT_B if bold else FONT, size)
    return _F[k]


def pl(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def cams_word(n):
    return pl(n, "камера", "камеры", "камер")


def order_colour(o, n):
    t = 0.0 if n <= 1 else o / (n - 1)
    x = t * (len(ORDER_COL) - 1)
    i = min(int(x), len(ORDER_COL) - 2)
    f = x - i
    return tuple(int(ORDER_COL[i][k] * (1 - f) + ORDER_COL[i + 1][k] * f) for k in range(3))


def text_halo(dr, xy, txt, fill, fnt):
    x, y = xy
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        dr.text((x + dx, y + dy), txt, fill=(255, 255, 255), font=fnt)
    dr.text((x, y), txt, fill=fill, font=fnt)


def arrow(dr, x, y, dx, dy, length, col, width=2):
    n = math.hypot(dx, dy)
    if n < 1e-6:
        return
    dx, dy = dx / n * length, dy / n * length
    x2, y2 = x + dx, y + dy
    dr.line([x, y, x2, y2], fill=col, width=width)
    a = math.atan2(dy, dx)
    for s in (2.6, -2.6):
        dr.line([x2, y2, x2 + 6 * math.cos(a + s), y2 + 6 * math.sin(a + s)], fill=col, width=width)


def marker(dr, x, y, r, col, exact, dropped=False):
    if dropped:
        dr.ellipse([x - r, y - r, x + r, y + r], outline=(200, 30, 30), width=2)
        dr.line([x - r, y - r, x + r, y + r], fill=(200, 30, 30), width=2)
    elif exact:
        dr.ellipse([x - r - 1, y - r - 1, x + r + 1, y + r + 1], fill=col, outline=(255, 255, 255), width=2)
    else:
        dr.rectangle([x - r + 1, y - r + 1, x + r - 1, y + r - 1], fill=col, outline=(255, 255, 255))


def cost_text(tot):
    lo, hi = tot["cost_range"]
    return f"≥ {lo:,}–{hi:,} кредитов".replace(",", " ")


def reach_text(name):
    p = PRESETS[name]
    return f"охват вбок {p['side']:.0f} м, вверх и вниз {p['up']:.0f} м, видов в небо {p['sky']}"


def later_word(case):
    return "прогноз" if CASES[case]["splats"] is None else "симуляция на заместителе"


def nice_bar(extent):
    for b in (1, 2, 5, 10, 20, 50, 100):
        if b >= extent / 10:
            return b
    return 100


def snap_rgb(snap):
    free, occ = snap[0].astype(float), snap[1].astype(float)
    img = np.full(free.shape + (3,), 255.0)
    f = free > 0
    g = np.clip(free / 6, 0, 1)
    img[f] = np.stack([235 - 45 * g, 245 - 20 * g, 230 - 55 * g], -1)[f]
    o = occ > 0
    shade = np.clip(170 - 25 * occ, 60, 170)
    img[o] = np.stack([shade, shade, shade + 5], -1)[o]
    return np.transpose(img, (1, 0, 2))[::-1].astype(np.uint8)  # rows = y (north up), cols = x


class Frame:
    """Map frame for one preset: top (x, y) or side (along the trunk's main axis, z)."""

    def __init__(self, G, crop, trunk_P, side, width):
        self.side = side
        c0, c1 = np.array(crop["c0"]), np.array(crop["c1"])
        self.lo, self.hi = G.lo + c0 * G.vox, G.lo + c1 * G.vox
        xy = trunk_P[:, :2] - trunk_P[:, :2].mean(0)
        self.mean = trunk_P[:, :2].mean(0)
        self.e1 = np.linalg.eigh(xy.T @ xy)[1][:, -1]
        if side:
            u = (trunk_P[:, :2] - self.mean) @ self.e1
            m = float(np.min((self.hi[:2] - self.lo[:2] - np.ptp(trunk_P[:, :2], 0)) / 2))
            self.a0, self.a1 = np.array([u.min() - m, self.lo[2]]), np.array([u.max() + m, self.hi[2]])
        else:
            self.a0, self.a1 = self.lo[:2].copy(), self.hi[:2].copy()
        self.s = width / (self.a1[0] - self.a0[0])
        self.W, self.H = width, int((self.a1[1] - self.a0[1]) * self.s)

    def to2(self, P):
        P = np.atleast_2d(np.asarray(P, float))
        if self.side:
            return np.stack([(P[:, :2] - self.mean) @ self.e1, P[:, 2]], 1)
        return P[:, :2]

    def px(self, P, ox=0, oy=0):
        q = self.to2(P)
        return [(ox + (x - self.a0[0]) * self.s, oy + (self.a1[1] - y) * self.s) for x, y in q]

    def dir2(self, yaw, pitch):
        y, p = math.radians(yaw), math.radians(pitch)
        f = np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])
        if self.side:
            return float(f[:2] @ self.e1), -float(f[2])
        return float(f[0]), -float(f[1])


def side_background(fr, G, L, seen, crop):
    c0, c1 = np.array(crop["c0"]), np.array(crop["c1"])
    occ = (seen & (L > 0)).reshape(tuple(G.shape))[c0[0]:c1[0], c0[1]:c1[1], c0[2]:c1[2]]
    q = np.argwhere(occ) + c0
    B = fr.to2(G.lo + (q + 0.5) * G.vox)
    px = ((B[:, 0] - fr.a0[0]) * fr.s).astype(int).clip(0, fr.W - 1)
    py = ((fr.a1[1] - B[:, 1]) * fr.s).astype(int).clip(0, fr.H - 1)
    cnt = np.zeros((fr.H, fr.W))
    np.add.at(cnt, (py, px), 1)
    bg = 255 - 140 * np.log1p(cnt) / max(np.log1p(cnt).max(), 1e-9)
    return Image.fromarray(bg.astype(np.uint8)).convert("RGB")


def draw_cams(dr, fr, rounds, n_views, case, ox, oy, upto=None, small=False, labels=True):
    exact_rounds = 1
    for r in rounds:
        if upto is not None and r["round"] > upto:
            break
        for v in r["views"]:
            (x, y), (x2, y2) = fr.px(v["P"], ox, oy)[0], fr.px(v["parent_P"], ox, oy)[0]
            dr.line([x, y, x2, y2], fill=(110, 110, 110), width=1)
    for r in rounds:
        if upto is not None and r["round"] > upto:
            break
        old = upto is not None and r["round"] < upto
        for v in r["views"]:
            x, y = fr.px(v["P"], ox, oy)[0]
            col = (165, 165, 165) if old else order_colour(v["order"], n_views)
            dx, dy = fr.dir2(v["yaw"], v["pitch"])
            arrow(dr, x, y, dx, dy, (10 if small else 18) * math.hypot(dx, dy), col, 2 if small else 3)
            marker(dr, x, y, 4 if small else 7, col, r["round"] <= exact_rounds, v["dropped"])
            if labels and not old:
                text_halo(dr, (x + 8, y - (14 if small else 20)), str(r["round"]), (0, 0, 0), font(12 if small else 15, True))


def draw_trunk(dr, fr, trunk_P, trunk_n, ox, oy, width=6, numbers=True, fsize=15):
    pts = fr.px(trunk_P, ox, oy)
    dr.line(pts, fill=TRUNK, width=width + 2, joint="curve")
    dr.line(pts, fill=(255, 255, 255), width=max(1, width // 3), joint="curve")
    every = 1 if len(pts) <= 20 else 8
    for i, (x, y) in enumerate(pts):
        r = width / 2 + 1
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255), outline=TRUNK, width=2)
        if numbers and (i % every == 0 or i == len(pts) - 1):
            text_halo(dr, (x - 30, y + 4), f"{int(trunk_n[i]):03d}", TRUNK, font(fsize, True))
    x0, y0 = pts[0]
    dr.regular_polygon((x0, y0, 11), 5, fill=(220, 30, 30))


def colour_bar(dr, x, y, w, n):
    for i in range(w):
        dr.line([x + i, y, x + i, y + 16], fill=order_colour(i / max(w - 1, 1) * (n - 1), n))
    dr.rectangle([x, y, x + w, y + 16], outline=(0, 0, 0))
    dr.text((x, y + 20), "1-я", fill=(0, 0, 0), font=font(15))
    dr.text((x + w - 40, y + 20), f"{n}-я", fill=(0, 0, 0), font=font(15))


def draw_map(show, pre, case, G, z, res, name, side):
    rounds, tot = res[name]["rounds"], res[name]["totals"]
    n_views = max(tot["views"], 1)
    fr = Frame(G, res[name]["crop"], z["trunk_P"], side, 1100)
    L, Tm = 30, 120
    img = Image.new("RGB", (L + fr.W + 480, max(Tm + fr.H + 60, 820)), (255, 255, 255))
    if side:
        bg = side_background(fr, G, z["L"], z["seen"], res[name]["crop"])
    else:
        bg = Image.fromarray(snap_rgb(np.load(show.parent / case / f"snaps_{name}.npz")["snaps"][0])).resize((fr.W, fr.H))
    img.paste(bg, (L, Tm))
    dr = ImageDraw.Draw(img)
    dr.rectangle([L, Tm, L + fr.W, Tm + fr.H], outline=(160, 160, 160))
    draw_cams(dr, fr, rounds, n_views, case, L, Tm)
    draw_trunk(dr, fr, z["trunk_P"], z["trunk_n"], L, Tm)
    bar = nice_bar(fr.a1[0] - fr.a0[0])
    sx, sy = L + 10, Tm + fr.H + 24
    dr.line([sx, sy, sx + bar * fr.s, sy], fill=(0, 0, 0), width=4)
    dr.text((sx + bar * fr.s + 8, sy - 10), f"{bar} м", fill=(0, 0, 0), font=font(16))
    view = "Вид сбоку (вдоль главной оси прогулки, высота вверх)" if side else "Вид сверху (север вверху)"
    dr.text((L, 12), f"{view}: как сцена разрастается от вашей прогулки, пресет «{NAMES[name]}»", fill=(0, 0, 0),
            font=font(23, True))
    dr.text((L, 44), f"{reach_text(name)}. {pl(tot['rounds'], 'раунд', 'раунда', 'раундов')}, {cams_word(tot['views'])}, "
            f"{pl(tot['requests'], 'запрос', 'запроса', 'запросов')}, "
            f"{cost_text(tot)}", fill=(30, 30, 30), font=font(17))
    dr.text((L, 68), f"Раунд 1 ({cams_word(tot['round1_views'])}) рассчитан точно по вашим кадрам; раунды 2+ — "
            f"{later_word(case)}.", fill=(150, 30, 30), font=font(17, True))
    dr.text((L, 92), ("Фон: плотность поверхностей в ваших кадрах." if side else
                      "Фон: зелёное — открытое пространство по вашим кадрам, серое — поверхности, белое — неизвестно."),
            fill=(90, 90, 90), font=font(15))
    x0, y = L + fr.W + 30, Tm
    dr.text((x0, y), "Очерёдность отправки в World Labs", fill=(0, 0, 0), font=font(18, True))
    colour_bar(dr, x0, y + 30, 380, n_views)
    y += 80
    items = [("trunk", "ствол: ваша прогулка, кадры 000–" + f"{int(z['trunk_n'][-1]):03d}"),
             ("star", "000 — ваше фото"),
             ("exact", "раунд 1: рассчитан точно"), ("fore", f"раунды 2+: {later_word(case)}"),
             ("thin", "линия к родительскому кадру"), ("num", "цифра у камеры = номер раунда"),
             ("arrow", "стрелка = куда смотрит камера")]
    if tot["dropped"]:
        items.append(("drop", "отброшена: не согласна с известным"))
    for kind, txt in items:
        c = order_colour(n_views // 2, n_views)
        if kind == "trunk":
            dr.line([x0, y + 10, x0 + 34, y + 10], fill=TRUNK, width=8)
            dr.line([x0, y + 10, x0 + 34, y + 10], fill=(255, 255, 255), width=2)
        elif kind == "star":
            dr.regular_polygon((x0 + 17, y + 10, 10), 5, fill=(220, 30, 30))
        elif kind == "exact":
            marker(dr, x0 + 17, y + 10, 7, c, True)
        elif kind == "fore":
            marker(dr, x0 + 17, y + 10, 7, c, False)
        elif kind == "thin":
            dr.line([x0, y + 10, x0 + 34, y + 10], fill=(110, 110, 110), width=1)
        elif kind == "num":
            dr.text((x0 + 10, y), "3", fill=(0, 0, 0), font=font(15, True))
        elif kind == "arrow":
            arrow(dr, x0 + 4, y + 10, 1, 0, 28, c, 3)
        elif kind == "drop":
            marker(dr, x0 + 17, y + 10, 7, c, True, True)
        dr.text((x0 + 46, y), txt, fill=(20, 20, 20), font=font(16))
        y += 28
    y += 10
    dr.text((x0, y), "Раунды:", fill=(0, 0, 0), font=font(16, True))
    y += 24
    for r in rounds[1:]:
        reqs = ", ".join(f"{q['targets']}+{q['context']}" for q in r["requests"])
        dr.text((x0, y), f"{r['round']}: {cams_word(len(r['views']))}, запросы цели+контекст {reqs}", fill=(40, 40, 40),
                font=font(14))
        y += 19
    fn = f"{'w2' if case == 'web2' else 'w1'}_{'02_side' if side else '01_top'}_{name}.png"
    img.save(show / fn)
    return fn


def panel(fr, snap, z, rounds, n_views, case, r, size_w):
    s = size_w / fr.W
    img = Image.fromarray(snap_rgb(snap)).resize((size_w, int(fr.H * s)))
    head = 34
    out = Image.new("RGB", (size_w, img.height + head), (255, 255, 255))
    out.paste(img, (0, head))
    dr = ImageDraw.Draw(out)
    fr2 = Frame.__new__(Frame)
    fr2.__dict__.update(fr.__dict__)
    fr2.s, fr2.W, fr2.H = fr.s * s, size_w, img.height
    draw_cams(dr, fr2, rounds, n_views, case, 0, head, upto=r, small=True)
    draw_trunk(dr, fr2, z["trunk_P"], z["trunk_n"], 0, head, width=3, numbers=False)
    if r == 0:
        title = "Раунд 0: ваша прогулка"
    else:
        nv = len(rounds[r]["views"])
        title = f"Раунд {r}: +{cams_word(nv)}" + ("" if r == 1 else f" · {later_word(case)}")
    dr.text((4, 6), title, fill=(150, 30, 30) if r >= 2 else (0, 0, 0), font=font(16, True))
    dr.rectangle([0, head, size_w - 1, out.height - 1], outline=(170, 170, 170))
    return out


def draw_strip(show, case, G, z, res, name):
    rounds, tot = res[name]["rounds"], res[name]["totals"]
    snaps = np.load(show.parent / case / f"snaps_{name}.npz")["snaps"]
    fr = Frame(G, res[name]["crop"], z["trunk_P"], False, 1100)
    n_views = max(tot["views"], 1)
    panels = [panel(fr, snaps[r], z, rounds, n_views, case, r, 300) for r in range(len(rounds))]
    cols = 5
    pw, ph = panels[0].size
    rows = math.ceil(len(panels) / cols)
    img = Image.new("RGB", (cols * (pw + 10) + 10, rows * (ph + 10) + 90), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    dr.text((10, 10), f"Как сцена разрастается, раунд за раундом (пресет «{NAMES[name]}», вид сверху)", fill=(0, 0, 0),
            font=font(22, True))
    dr.text((10, 42), "Зелёное — открытое пространство, серое — поверхности, белое — неизвестно. Цвет камеры = "
            "очерёдность отправки (синие первые, красные последние), серые — прошлые раунды.", fill=(40, 40, 40),
            font=font(15))
    dr.text((10, 64), f"Раунд 1 рассчитан точно по вашим кадрам; раунды 2+ — {later_word(case)}: World Labs ещё не "
            "сгенерировал то, что они увидят.", fill=(150, 30, 30), font=font(15, True))
    for i, p in enumerate(panels):
        img.paste(p, (10 + (i % cols) * (pw + 10), 90 + (i // cols) * (ph + 10)))
    pre = "w2" if case == "web2" else "w1"
    img.save(show / f"{pre}_05_strip_{name}.png")
    big = [panel(fr, snaps[r], z, rounds, n_views, case, r, 560) for r in range(len(rounds))]
    big[0].save(show / f"{pre}_06_growth_{name}.gif", save_all=True, append_images=big[1:],
                duration=[1400] + [900] * (len(big) - 2) + [2500] if len(big) > 1 else [1400], loop=0)
    return [f"{pre}_05_strip_{name}.png", f"{pre}_06_growth_{name}.gif"]


def render_points(P, R, fx, pos, col, w=640, h=360, size=0.18):
    loc = (pos - P) @ R
    zc = -loc[:, 2]
    m = zc > 0.2
    loc, zc, c = loc[m], zc[m], col[m]
    sc = w / 1280
    u = (w / 2 + fx * sc * loc[:, 0] / zc).astype(int)
    v = (h / 2 - fx * sc * loc[:, 1] / zc).astype(int)
    ins = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    u, v, zc, c = u[ins], v[ins], zc[ins], c[ins]
    rad = np.clip(fx * sc * size / zc, 0, 2).astype(int)
    U, V, Z, C = [u], [v], [zc], [c]
    for dx in range(-3, 4):
        for dy in range(-3, 4):
            k = (rad >= max(abs(dx), abs(dy))) & ((dx, dy) != (0, 0))
            if k.any():
                U.append(np.clip(u[k] + dx, 0, w - 1))
                V.append(np.clip(v[k] + dy, 0, h - 1))
                Z.append(zc[k] + 0.01)
                C.append(c[k])
    U, V, Z, C = map(np.concatenate, (U, V, Z, C))
    pix = V * w + U
    o = np.lexsort((Z, pix))
    _, first = np.unique(pix[o], return_index=True)
    sel = o[first]
    img = np.zeros((h * w, 3), np.uint8)
    img[:] = (25, 25, 35)
    img[pix[sel]] = C[sel]
    return Image.fromarray(img.reshape(h, w, 3))


def known_points(case, out):
    web = pathlib.Path(CASES[case]["web"])
    if CASES[case]["splats"]:
        s = read_spz(web / CASES[case]["splats"])
        m = 1 / (1 + np.exp(-s.logit_opacity)) >= 0.3
        pos = np.stack([s.pos[m, 0], -s.pos[m, 2], s.pos[m, 1]], 1).astype(np.float64)
        return pos, (np.clip(0.5 + 0.28209479 * s.f_dc[m], 0, 1) * 255).astype(np.uint8), 0.18
    P, C = [], []
    for fn in sorted((out / "frames_np").glob("*.npz")):
        zf = np.load(fn)
        ok = np.isfinite(zf["pts"]).all(1) & (zf["conf"].reshape(-1) >= 0.3)
        P.append(zf["pts"][ok].astype(np.float64))
        C.append(zf["rgb"].reshape(-1, 3)[ok])
    return np.concatenate(P), np.concatenate(C), 0.6


def draw_views(show, case, out, res):
    kept = [(r["round"], v) for r in res["normal"]["rounds"] for v in r["views"] if not v["dropped"]]
    if not kept:
        return []
    r1 = [t for t in kept if t[0] == 1]
    kept.sort(key=lambda t: t[1]["k"])
    pick = [min(r1, key=lambda t: abs(t[1]["k"] - 0.5)) if r1 else kept[len(kept) // 2], kept[0], kept[-1]]
    if CASES[case]["splats"] is None and len(r1) >= 3:  # forecast content has no picture: show the exact round 1
        r1.sort(key=lambda t: t[1]["k"])
        pick = [r1[len(r1) // 2], r1[0], r1[-1]]
    views = dict(np.load(out / "views.npz"))
    pos, col, size = known_points(case, out)
    fx = fx_of(S["hfov"])
    pre = "w2" if case == "web2" else "w1"
    names = []
    for i, (rnd, v) in enumerate(pick, 1):
        cls = views[v["img"]]
        rgb = np.zeros(cls.shape + (3,), np.uint8)
        for k, c in CLASS_COL.items():
            rgb[cls == k] = c
        left = Image.fromarray(rgb).resize((640, 360), Image.NEAREST)
        right = render_points(np.array(v["P"]), yaw_pitch_R(v["yaw"], v["pitch"]), fx, pos, col, w=320, h=180,
                              size=size * 0.5).resize((640, 360), Image.BILINEAR)
        img = Image.new("RGB", (1330, 560), (255, 255, 255))
        img.paste(left, (15, 90))
        img.paste(right, (675, 90))
        dr = ImageDraw.Draw(img)
        tag = "точно" if rnd == 1 else later_word(case)
        dr.text((15, 12), f"Проверка «известно около половины»: раунд {rnd} ({tag}), камера №{v['order'] + 1} по "
                f"очереди, пресет «обычный»", fill=(0, 0, 0), font=font(22, True))
        dr.text((15, 48), f"Известно {v['k'] * 100:.0f} % кадра (окно {S['k_lo'] * 100:.0f}–{S['k_hi'] * 100:.0f} %), "
                f"новое в пределах охвата {v['gain'] * 100:.0f} %; родительский кадр {v['parent']}; "
                f"HFOV {S['hfov']:.0f}°, наклон {v['pitch']:.0f}°", fill=(30, 30, 30), font=font(17))
        dr.text((15, 456), "Что камера видит из уже известного (128×72 лучей)", fill=(0, 0, 0), font=font(17, True))
        right_cap = ("Сплаты первой прогулки с той же позиции" if CASES[case]["splats"] else
                     "Точки ваших кадров с той же позиции (цвет кадров)")
        dr.text((675, 456), right_cap, fill=(0, 0, 0), font=font(17, True))
        for j, (k, txt) in enumerate(((1, "известная поверхность"), (2, "известное небо/даль"), (3, "новое в охвате"),
                                      (4, "новое небо"), (0, "неизвестно вне охвата"))):
            x, yy = 15 + (j % 3) * 210, 488 + (j // 3) * 26
            dr.rectangle([x, yy, x + 18, yy + 18], fill=CLASS_COL[k], outline=(0, 0, 0))
            dr.text((x + 24, yy - 1), txt, fill=(20, 20, 20), font=font(15))
        dr.text((675, 487), "Тёмное справа — то, чего ни один кадр не видел:", fill=(80, 80, 80), font=font(15))
        dr.text((675, 509), "это World Labs придумает, держась за известную часть.", fill=(80, 80, 80), font=font(15))
        fn = f"{pre}_03_view_{i}.png"
        img.save(show / fn)
        names.append(fn)
    return names


def draw_holes(show, case, res, presets):
    Wp, Hp = 560, 420
    img = Image.new("RGB", (Wp * len(presets) + 40, Hp + 200), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    n_trunk = len(res["k_steps"]) + 1
    dr.text((20, 12), f"Дыры по раундам: доля направлений из ваших {n_trunk} позиций, где сцена ещё не видна",
            fill=(0, 0, 0), font=font(23, True))
    series = [("all", (0, 0, 0), "все направления", False), ("sky", (40, 90, 220), "небо (выше 45°)", False),
              ("horizon", (30, 150, 60), "горизонт (±45°)", False), ("ground", (150, 90, 30), "низ (ниже 45°)", False),
              ("in_reach", (255, 120, 0), "дыры в пределах охвата", True)]
    ymax = max(r["holes"][k] for p in presets for r in res[p]["rounds"] for k, *_ in series)
    ymax = max(math.ceil(ymax * 10) / 10, 0.1)
    for j, p in enumerate(presets):
        rounds, tot = res[p]["rounds"], res[p]["totals"]
        x0, y0 = 20 + j * Wp + 60, 110
        w, h = Wp - 100, Hp - 110
        dr.text((x0 - 50, 50), f"«{NAMES[p]}»: {pl(tot['rounds'], 'раунд', 'раунда', 'раундов')}, {cams_word(tot['views'])}", fill=(0, 0, 0),
                font=font(19, True))
        dr.text((x0 - 50, 76), f"вбок {PRESETS[p]['side']:.0f} м, вверх/вниз {PRESETS[p]['up']:.0f} м; {cost_text(tot)}",
                fill=(40, 40, 40), font=font(15))
        dr.rectangle([x0, y0, x0 + w, y0 + h], outline=(0, 0, 0))
        n = max(len(rounds) - 1, 1)
        if n > 1:
            xf = x0 + w * 1 / n
            dr.rectangle([xf, y0 + 1, x0 + w - 1, y0 + h - 1], fill=(252, 238, 238))
            dr.text((xf + 6, y0 + 4), later_word(case), fill=(150, 30, 30), font=font(14, True))
        for t in range(0, int(round(ymax * 10)) + 1):
            yy = y0 + h - h * (t / 10 / ymax)
            dr.line([x0, yy, x0 + w, yy], fill=(225, 225, 225))
            dr.text((x0 - 44, yy - 9), f"{t * 10} %", fill=(60, 60, 60), font=font(14))
        for r in range(0, n + 1, max(1, n // 8)):
            dr.text((x0 + w * r / n - 4, y0 + h + 6), str(r), fill=(60, 60, 60), font=font(14))
        dr.text((x0 + w / 2 - 30, y0 + h + 26), "раунд", fill=(60, 60, 60), font=font(15))
        for key, col, _, dashed in series:
            pts = [(x0 + w * r["round"] / n, y0 + h - h * r["holes"][key] / ymax) for r in rounds]
            if dashed:
                for a, b in zip(pts, pts[1:]):
                    for t in np.arange(0, 1, 0.2):
                        dr.line([(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t),
                                 (a[0] + (b[0] - a[0]) * (t + 0.1), a[1] + (b[1] - a[1]) * (t + 0.1))], fill=col, width=3)
            elif len(pts) > 1:
                dr.line(pts, fill=col, width=4 if key == "all" else 2)
            for pt in pts:
                dr.ellipse([pt[0] - 3, pt[1] - 3, pt[0] + 3, pt[1] + 3], fill=col)
    x = 20
    for key, col, txt, dashed in series:
        dr.line([x, Hp + 150, x + 34, Hp + 150], fill=col, width=4)
        dr.text((x + 42, Hp + 140), txt, fill=(20, 20, 20), font=font(16))
        x += 42 + int(dr.textlength(txt, font=font(16))) + 26
    dr.text((20, Hp + 170), f"Раунд 0 — только ваша прогулка, раунд 1 — точный план, дальше — {later_word(case)}.",
            fill=(80, 80, 80), font=font(15))
    pre = "w2" if case == "web2" else "w1"
    img.save(show / f"{pre}_04_holes_per_round.png")
    return f"{pre}_04_holes_per_round.png"


def stage_show(case, out, show):
    show.mkdir(parents=True, exist_ok=True)
    res = json.loads((out / "growth.json").read_text(encoding="utf-8"))
    S.update(res["settings"])
    PRESETS.clear()
    PRESETS.update(res["presets_def"])
    z = dict(np.load(out / "world.npz"))
    G = Grid(z["lo"], z["shape"], float(z["vox"]))
    presets = [p for p in ("tight", "normal", "wide") if p in res]
    names = []
    for p in presets:
        for side in (False, True):
            names.append(draw_map(show, None, case, G, z, res, p, side))
    if "normal" in res:
        names += draw_strip(show, case, G, z, res, "normal")
        names += draw_views(show, case, out, res)
    names.append(draw_holes(show, case, res, presets))
    print("pictures:", names)
