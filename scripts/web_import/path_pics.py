"""Top and side picture of a web walk: depth points + his cameras (one size, one-length arrows, Russian labels). PIL.

    python -X utf8 scripts/web_import/path_pics.py --out work/web_t2 [--name "тест 2"]

Reads <out>/points.npz, tree_his.json, path_report.json (path_report.py); writes <out>/show/01_top.png and
<out>/show/02_side.png. Both views are turned so his travel direction runs to the right.
"""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="work/web")
ap.add_argument("--name", default="тест 2")
a = ap.parse_args()
W = pathlib.Path(a.out)
z = np.load(W / "points.npz")
P, C = z["P"].astype(np.float64), z["C"]
his = json.loads((W / "tree_his.json").read_text(encoding="utf-8"))
rep = json.loads((W / "path_report.json").read_text(encoding="utf-8"))
M = np.array([np.asarray(v["c2w"], np.float64) for v in his["views"]])
cam, fwd = M[:, :3, 3], -M[:, :3, 2]
tr = cam[-1, :2] - cam[1, :2]
tr /= np.linalg.norm(tr)
ex, ey = np.array([tr[0], tr[1], 0.0]), np.array([-tr[1], tr[0], 0.0])   # along the path, to its left
o = cam[0]


def uvz(x):
    x = np.asarray(x, np.float64) - o
    return x @ ex, x @ ey, x[..., 2]


def font(px, bold=False):
    try:
        return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", px)
    except OSError:
        return ImageFont.load_default()


def ru(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


Wpx, Hpx, TOP = 1600, 1000, 110
cu, cv, cz = uvz(cam)
pu, pv, pz = uvz(P)
steps = rep["steps"]
heights = rep["height_over_ground_plane"]
g0 = his["ground_level"] - o[2]


def canvas(title, sub):
    im = Image.new("RGB", (Wpx, Hpx), (245, 245, 242))
    dr = ImageDraw.Draw(im)
    dr.text((24, 18), title, fill=(20, 20, 20), font=font(34, True))
    dr.text((24, 62), sub, fill=(60, 60, 60), font=font(22))
    return im, dr


def mapper(x0, x1, y0, y1):
    s = min((Wpx - 80) / (x1 - x0), (Hpx - TOP - 60) / (y1 - y0))
    ox = 40 + ((Wpx - 80) - s * (x1 - x0)) / 2
    oy = TOP + ((Hpx - TOP - 60) - s * (y1 - y0)) / 2
    return s, (lambda x, y: (ox + (np.asarray(x) - x0) * s, oy + (y1 - np.asarray(y)) * s))


def points(dr, f, x, y, order, keep):
    X, Y = f(x, y)
    for i in np.argsort(order)[np.isin(np.argsort(order), np.flatnonzero(keep))]:
        dr.rectangle([X[i] - 1, Y[i] - 1, X[i] + 1, Y[i] + 1], fill=tuple(int(c) for c in C[i]))


def cameras(dr, f, x, y, dx, dy, s):
    X, Y = f(x, y)
    L = 46
    for i in range(len(X)):
        d = np.array([dx[i], -dy[i]])
        d = d / (np.linalg.norm(d) or 1)
        e = np.array([X[i], Y[i]]) + d * L
        dr.line([X[i], Y[i], e[0], e[1]], fill=(200, 30, 30), width=4)
        nrm = np.array([-d[1], d[0]])
        tip = [tuple(e + d * 12), tuple(e + nrm * 7), tuple(e - nrm * 7)]
        dr.polygon(tip, fill=(200, 30, 30))
    dr.line([tuple(p) for p in zip(X, Y)], fill=(255, 140, 0), width=3)
    for i in reversed(range(len(X))):        # the photo 0 on top
        dr.ellipse([X[i] - 8, Y[i] - 8, X[i] + 8, Y[i] + 8], fill=(255, 140, 0), outline=(0, 0, 0), width=2)
    below = []
    for i in range(len(X)):                   # crowded neighbours: labels alternate below / above
        b = not (i and np.hypot(X[i] - X[i - 1], Y[i] - Y[i - 1]) < 40 and below[-1])
        below.append(b)
        dr.text((X[i] - 6, Y[i] + 12 if b else Y[i] - 38), str(i), fill=(0, 0, 0), font=font(22, True),
                stroke_width=3, stroke_fill=(255, 255, 255))


def scalebar(dr, s, units=10):
    x0, y0 = 40, Hpx - 40
    dr.line([x0, y0, x0 + units * s, y0], fill=(0, 0, 0), width=4)
    dr.text((x0 + units * s + 10, y0 - 14), f"{units} ед. (единицы генератора, около метра)", fill=(0, 0, 0),
            font=font(20))


show = W / "show"
show.mkdir(exist_ok=True)
fu, fv, fz = fwd @ ex, fwd @ ey, fwd[:, 2]
info = (f"путь {ru(rep['path_length'])} ед., шаги {ru(min(steps))}–{ru(max(steps))}, "
        f"угол обзора {ru(rep['hfov_deg'][0], 0)}° × {ru(rep['vfov_deg'][0], 0)}°")

# top: the path and what lies around it
u0, u1 = cu.min() - 12, cu.max() + 30
span = (u1 - u0) * (Hpx - TOP - 60) / (Wpx - 80)
v0, v1 = cv.mean() - span / 2, cv.mean() + span / 2
im, dr = canvas(f"«{a.name}»: 11 камер Андрея, вид сверху",
                "стрелка — куда смотрит камера, 0 — его фото, оранжевая линия — путь; " + info)
s, f = mapper(u0, u1, v0, v1)
keep = (pu > u0) & (pu < u1) & (pv > v0) & (pv < v1) & (pz < cz.max() + 3)
points(dr, f, pu, pv, pz, keep)
cameras(dr, f, cu, cv, fu, fv, s)
scalebar(dr, s)
im.save(show / "01_top.png")

# side: along the path, a slab around it; the ground plane line and the heights
slab = 6.0
z0, z1 = g0 - 4, cz.max() + 8
im, dr = canvas(f"«{a.name}»: вид сбоку вдоль пути (полоса ±{ru(slab, 0)} ед. от пути)",
                f"камера поднимается: {ru(heights[0])} → {ru(heights[-1])} ед. над землёй, "
                f"смотрит вверх на {ru(rep['pitch_deg'][1])}°; " + info)
s, f = mapper(u0, u1, z0, z1 + (u1 - u0) * (Hpx - TOP - 60) / (Wpx - 80) - (z1 - z0))
keep = (pu > u0) & (pu < u1) & (np.abs(pv - np.interp(pu, cu, cv)) < slab) & (pz > z0)
points(dr, f, pu, pz, -np.abs(pv), keep)
gx, gy = f(np.array([u0, u1]), np.array([g0, g0]))
dr.line([gx[0], gy[0], gx[1], gy[1]], fill=(40, 120, 40), width=2)
dr.text((gx[1] - 300, gy[0] + 4), "плоскость земли (по точкам)", fill=(40, 120, 40), font=font(20))
cameras(dr, f, cu, cz, fu, fz, s)
scalebar(dr, s)
im.save(show / "02_side.png")
print("written", show / "01_top.png", show / "02_side.png")
