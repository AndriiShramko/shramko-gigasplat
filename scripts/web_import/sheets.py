"""Step 4, readable form (PIL + numpy, no Blender): contact sheets, a map from above and from the side, captions.

    python -m gigasplat.memguard --limit-gb 2 -- python -X utf8 scripts/web_import/sheets.py work/web

Writes work/web/show/:
  01_frames_classes.png   every frame's image in generation order, big number, border by class, one short reason
  02_new_views.png        the 20 new views: what the splats show from that pose, N01-N20, which hole it fills
  03_map_top_side.png     map from above and from the side: world as faint points, camera dots with number and a
                          look arrow of one length, the walk as a thin line, new views hollow
  04_/05_splats_vs_frame_NNN.png  the Blender views through two cameras with a Russian caption
Older frustum pictures go to work/web/show/old/.
"""
from __future__ import annotations

import json
import math
import pathlib
import shutil
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.spz import read_spz  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

W = wi_out.out_dir()
SHOW, A = W / "show", W / "analysis_np"
memguard.require_free("web contact sheets")
T = json.loads((A / "triage.json").read_text(encoding="utf-8"))
rows, new = T["cameras"], T["new_views"]
N_RAYS = T["params"]["rays"]
COL = {"keep": (40, 170, 60), "remove": (215, 45, 40), "regenerate": (235, 185, 0), "new": (30, 120, 230),
       "sky": (150, 70, 220)}
HB, HG, HA = (T["coverage"][k] for k in ("holes_before", "holes_after_ground", "holes_after_all"))
N_SKY = sum(v.get("kind") == "sky" for v in new)


def kcol(v):
    return COL["sky"] if v.get("kind") == "sky" else COL["new"]
RU = {"keep": "оставить", "remove": "удалить", "regenerate": "перегенерировать"}
F = "C:/Windows/Fonts/segoeui.ttf"
FB = "C:/Windows/Fonts/segoeuib.ttf"


def font(px, bold=False):
    return ImageFont.truetype(FB if bold else F, px)


def pct(x):
    return f"{x:.1%}".replace(".", ",")


# --- reasons ---------------------------------------------------------------------------------------------------
VOX = 1.5
vox = {}
for r in rows:
    z = np.load(A / f"{r['n']:03d}.npz")
    p = z["pts"]
    ok = np.isfinite(p).all(1) & (z["conf"].reshape(-1) >= 0.3)
    ok &= np.linalg.norm(p - z["c2w"][:3, 3], axis=1) < 80
    vox[r["n"]] = set(map(tuple, np.unique(np.floor(p[ok] / VOX).astype(np.int32), axis=0)))
kept = [r["n"] for r in rows if r["class"] in ("keep", "regenerate")]
for r in rows:
    n = r["n"]
    if n == 0:
        r["why"] = "ваше фото, опора прогулки"
    elif r["class"] == "keep":
        r["why"] = f"нужен: только он видит {pct(r['unique_rays'] / N_RAYS)}"
    elif r["class"] == "regenerate":
        r["why"] = f"нужен, но геометрия врёт ({r['confirmed']:.0%} сходится)"
    else:
        share = sorted(((len(vox[n] & vox[j]) / max(len(vox[n]), 1), j) for j in kept), reverse=True)[:2]
        r["why"] = "то же, что " + " и ".join(f"{j:03d}" for _, j in share)
        if r["near_duplicates"]:
            r["why"] = f"двойник {r['near_duplicates'][0]:03d}; " + r["why"]
        if not r["in_splats"]:
            r["why"] = "не вошёл в сплаты; " + r["why"]

# --- 01 contact sheet --------------------------------------------------------------------------------------------
TW, TH, BD, CAP, COLS, PAD = 240, 135, 7, 46, 8, 10
counts = {k: sum(r["class"] == k for r in rows) for k in RU}
head = 120
cell_w, cell_h = TW + 2 * BD + PAD, TH + 2 * BD + CAP + PAD
nrow = math.ceil(len(rows) / COLS)
sheet = Image.new("RGB", (COLS * cell_w + PAD, head + nrow * cell_h + PAD), (24, 26, 30))
d = ImageDraw.Draw(sheet)
d.text((PAD, 8), "Кадры вашей прогулки по порядку генерации: что оставить", font=font(40, True), fill=(240, 240, 240))
x = PAD
for k in ("keep", "remove", "regenerate"):
    t = f"■ {RU[k]}: {counts[k]}"
    d.text((x, 62), t, font=font(34, True), fill=COL[k])
    x += d.textlength(t, font=font(34, True)) + 40
for i, r in enumerate(rows):
    cx, cy = PAD + (i % COLS) * cell_w, head + (i // COLS) * cell_h
    d.rectangle([cx, cy, cx + TW + 2 * BD - 1, cy + TH + 2 * BD - 1], fill=COL[r["class"]])
    im = Image.open(W / "frames" / f"{r['n']:03d}.jpg").convert("RGB").resize((TW, TH), Image.LANCZOS)
    sheet.paste(im, (cx + BD, cy + BD))
    num = f"{r['n']:03d}"
    nb = d.textbbox((0, 0), num, font=font(34, True))
    d.rectangle([cx + BD, cy + BD, cx + BD + nb[2] + 12, cy + BD + nb[3] + 8], fill=(0, 0, 0))
    d.text((cx + BD + 6, cy + BD + 2), num, font=font(34, True), fill=COL[r["class"]])
    words, lines, cur = r["why"].split(" "), [], ""
    for w_ in words:
        if d.textlength(cur + " " + w_, font=font(17)) > TW + 2 * BD and cur:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    lines.append(cur)
    for j, ln in enumerate(lines[:2]):
        d.text((cx, cy + TH + 2 * BD + 2 + 20 * j), ln, font=font(17), fill=(225, 225, 225))
SHOW.mkdir(exist_ok=True)
(SHOW / "old").mkdir(exist_ok=True)
for name in ("01_import_splats_path", "02_keep", "03_remove", "04_regenerate_new"):  # the frustum pictures
    if (SHOW / f"{name}.png").exists():
        shutil.move(str(SHOW / f"{name}.png"), str(SHOW / "old" / f"{name}.png"))
sheet.save(SHOW / "01_frames_classes.png")

# --- splats for the new-view renders and the map ------------------------------------------------------------------
sp = read_spz(next((W / "splats").glob("refined_*.spz")))
opa = 1 / (1 + np.exp(-sp.logit_opacity.reshape(-1)))
keep_s = opa > 0.3
P = np.stack([sp.pos[keep_s, 0], -sp.pos[keep_s, 2], sp.pos[keep_s, 1]], 1).astype(np.float32)  # RUB -> Blender
C = np.clip(0.5 + 0.28209479 * sp.f_dc[keep_s], 0, 1).astype(np.float32)
del sp


def render(c2w, w=320, h=180, hfov=144.0):
    """Point render of the splat centres from a Blender camera-to-world pose (pinhole, z-buffer, gaps filled)."""
    f = w / 2 / math.tan(math.radians(hfov) / 2)
    loc = (P - c2w[:3, 3]) @ c2w[:3, :3]
    z = -loc[:, 2]
    ok = z > 0.3
    u = (w / 2 + f * loc[ok, 0] / z[ok]).astype(np.int32)
    v = (h / 2 - f * loc[ok, 1] / z[ok]).astype(np.int32)
    inside = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    pix, zz, col = v[inside] * w + u[inside], z[ok][inside], C[ok][inside]
    order = np.lexsort((zz, pix))
    first = order[np.unique(pix[order], return_index=True)[1]]
    img = np.zeros((h * w, 3), np.float32)
    has = np.zeros(h * w, bool)
    img[pix[first]], has[pix[first]] = col[first], True
    img, has = img.reshape(h, w, 3), has.reshape(h, w)
    for _ in range(2):  # fill single-pixel gaps from neighbours
        for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            sh_img, sh_has = np.roll(img, (dy, dx), (0, 1)), np.roll(has, (dy, dx), (0, 1))
            fill = ~has & sh_has
            img[fill], has[fill] = sh_img[fill], True
    out = (img * 255).astype(np.uint8)
    out[~has] = (40, 40, 48)
    return Image.fromarray(out)


def side_word(fwd, ref):
    a = math.degrees(math.atan2(fwd[1], fwd[0]) - math.atan2(ref[1], ref[0]))
    a = (a + 180) % 360 - 180
    return "вперёд" if abs(a) < 45 else "назад" if abs(a) > 135 else "влево" if a > 0 else "вправо"


# --- 02 new views ---------------------------------------------------------------------------------------------------
by_n = {r["n"]: r for r in rows}
cols2 = 5
nrow2 = math.ceil(len(new) / cols2)
sheet2 = Image.new("RGB", (cols2 * cell_w + PAD, head + nrow2 * cell_h + PAD), (24, 26, 30))
d = ImageDraw.Draw(sheet2)
d.text((PAD, 8), f"Новые виды: {len(new)}, из них в небо {N_SKY} (фиолетовые)", font=font(40, True),
       fill=(240, 240, 240))
d.text((PAD, 62), f"картинка = сплаты с этой позы; дыры на всей сфере с {HB['sphere']:.0%} до {pct(HA['sphere'])}",
       font=font(28), fill=(200, 200, 200))
for i, v in enumerate(new):
    c2w = np.array(v["c2w"])
    nc = v["near_camera"]
    ref_n = nc if isinstance(nc, int) else int(str(nc)[:3])
    ref = np.array(by_n[ref_n]["fwd"])
    fwd = -c2w[:3, 2]
    where = (f"у кадра {nc:03d}" if isinstance(nc, int) else f"между {str(nc)[:7]}")
    pitch = v["pitch"]
    look = "вниз" if pitch < -30 else "в небо" if pitch > 30 else side_word(fwd, ref)
    why = f"{where}, {look} {abs(pitch):.0f}°: закрывает {pct(v['hole_rays'] / N_RAYS)} лучей-дыр"
    cx, cy = PAD + (i % cols2) * cell_w, head + (i // cols2) * cell_h
    d.rectangle([cx, cy, cx + TW + 2 * BD - 1, cy + TH + 2 * BD - 1], outline=kcol(v), width=BD)
    sheet2.paste(render(c2w).resize((TW, TH), Image.LANCZOS), (cx + BD, cy + BD))
    num = f"N{i + 1:02d}"
    nb = d.textbbox((0, 0), num, font=font(34, True))
    d.rectangle([cx + BD, cy + BD, cx + BD + nb[2] + 12, cy + BD + nb[3] + 8], fill=(0, 0, 0))
    d.text((cx + BD + 6, cy + BD + 2), num, font=font(34, True), fill=kcol(v))
    words, lines, cur = why.split(" "), [], ""
    for w_ in words:
        if d.textlength(cur + " " + w_, font=font(17)) > TW + 2 * BD and cur:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    lines.append(cur)
    for j, ln in enumerate(lines[:2]):
        d.text((cx, cy + TH + 2 * BD + 2 + 20 * j), ln, font=font(17), fill=(225, 225, 225))
    v["label"], v["why"] = num, why
sheet2.save(SHOW / "02_new_views.png")

# --- 03 map from above and from the side -----------------------------------------------------------------------
pos = np.array([r["pos"] for r in rows])
fwd_all = np.array([r["fwd"] for r in rows])
npos = np.array([np.array(v["c2w"])[:3, 3] for v in new])
nfwd = np.array([-np.array(v["c2w"])[:3, 2] for v in new])
allp = np.concatenate([pos, npos])
lo, hi = allp.min(0) - 15, allp.max(0) + 15
MW = 1900
ARROW = 0.045  # of the map width, the same for every camera


def panel(ax_h, ax_v, title, height_cap=None):
    span_h, span_v = hi[ax_h] - lo[ax_h], hi[ax_v] - lo[ax_v]
    s = (MW - 80) / span_h
    mh = int(span_v * s) + 80
    img = np.full((mh, MW, 3), 250, np.float32)
    acc = np.zeros((mh, MW, 3), np.float32)
    cnt = np.zeros((mh, MW), np.float32)
    sel = np.all((P >= lo) & (P <= hi), 1)
    if ax_v == 2:  # side view: only the slab the cameras are in, else the world in front hides everything
        sel &= (P[:, 1] >= pos[:, 1].min() - 10) & (P[:, 1] <= pos[:, 1].max() + 10)
    q = P[sel]
    px = (40 + (q[:, ax_h] - lo[ax_h]) * s).astype(int)
    py = (mh - 40 - (q[:, ax_v] - lo[ax_v]) * s).astype(int)
    ok = (px >= 0) & (px < MW) & (py >= 0) & (py < mh)
    np.add.at(acc, (py[ok], px[ok]), C[sel][ok])
    np.add.at(cnt, (py[ok], px[ok]), 1)
    m = cnt > 0
    a = np.clip(cnt / 4, 0, 1)[..., None] * 0.45
    img[m] = (img * (1 - a) + (acc / np.maximum(cnt, 1)[..., None]) * 255 * a)[m]
    im = Image.fromarray(img.astype(np.uint8))
    dr = ImageDraw.Draw(im)

    def to_px(p):
        return 40 + (p[ax_h] - lo[ax_h]) * s, mh - 40 - (p[ax_v] - lo[ax_v]) * s

    path = [to_px(p) for p in pos]
    dr.line(path, fill=(120, 120, 120), width=2)
    L = ARROW * MW

    def arrow(p, f, col, hollow=False, label=""):
        x, y = to_px(p)
        dh, dv = f[ax_h], -f[ax_v]
        nrm = math.hypot(dh, dv)
        if nrm > 1e-6:
            ex, ey = x + L * dh / nrm, y + L * dv / nrm
            dr.line([(x, y), (ex, ey)], fill=col, width=3)
            ang = math.atan2(ey - y, ex - x)
            dr.polygon([(ex, ey), (ex - 12 * math.cos(ang - 0.45), ey - 12 * math.sin(ang - 0.45)),
                        (ex - 12 * math.cos(ang + 0.45), ey - 12 * math.sin(ang + 0.45))], fill=col)
        r = 9
        if hollow:
            dr.ellipse([x - r, y - r, x + r, y + r], outline=col, width=4, fill=(250, 250, 250))
        else:
            dr.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(20, 20, 20))
        dr.text((x + 11, y - 24), label, font=font(19, True), fill=col)

    for r, p, f in zip(rows, pos, fwd_all):
        arrow(p, f, COL[r["class"]], label=f"{r['n']:03d}")
    for v, p, f in zip(new, npos, nfwd):
        arrow(p, f, kcol(v), hollow=True, label=v["label"])
    dr.text((40, 8), title, font=font(30, True), fill=(40, 40, 40))
    return im


top = panel(0, 1, "вид сверху")
side = panel(0, 2, "вид сбоку (смотрим на север; мир только в полосе камер)")
legend_h = 210
mp = Image.new("RGB", (MW, legend_h + top.height + side.height), (250, 250, 250))
d = ImageDraw.Draw(mp)
d.text((40, 10), "Карта камер прогулки: что оставить, удалить, перегенерировать", font=font(44, True), fill=(20, 20, 20))
x = 40
for k, lbl in (("keep", f"● оставить {counts['keep']}"), ("remove", f"● удалить {counts['remove']}"),
               ("regenerate", f"● перегенерировать {counts['regenerate']}"),
               ("new", f"○ новые {len(new) - N_SKY}"), ("sky", f"○ новые в небо {N_SKY}")):
    d.text((x, 76), lbl, font=font(38, True), fill=COL[k])
    x += d.textlength(lbl, font=font(38, True)) + 50
d.text((40, 140), "серая линия = порядок генерации; стрелка = куда смотрит камера (длина одна для всех); "
                  "фон = сплаты сверху", font=font(26), fill=(70, 70, 70))
mp.paste(top, (0, legend_h))
mp.paste(side, (0, legend_h + top.height))
mp.save(SHOW / "03_map_top_side.png")

# --- 04, 05: captions on the Blender views through two cameras --------------------------------------------------------
for p in sorted(SHOW.glob("0[56]_camera_*_splats_vs_frame.png")):  # originals from blender_show.py
    shutil.move(str(p), str(SHOW / "old" / p.name))
for k, p in enumerate(sorted((SHOW / "old").glob("0[56]_camera_*_splats_vs_frame.png"))):
    n = p.name.split("_")[2]
    im = Image.open(p).convert("RGB")
    band = 120
    out = Image.new("RGB", (im.width, im.height + band), (20, 22, 26))
    out.paste(im, (0, band))
    d = ImageDraw.Draw(out)
    d.text((24, 10), f"Кадр {n}: сверху сплаты с той же позы (в рамке кадра), снизу сгенерированный кадр",
           font=font(36, True), fill=(240, 240, 240))
    d.text((24, 62), "совпадают: сплаты не перевёрнуты и стоят на месте кадров", font=font(30), fill=(200, 200, 200))
    out.save(SHOW / f"0{4 + k}_splats_vs_frame_{n}.png")

# --- 06 hole chart ------------------------------------------------------------------------------------------------
BANDS = [("небо (выше 45°)", "sky (>45 deg up)"), ("горизонт (±45°)", "horizon (+-45 deg)"),
         ("земля (ниже 45°)", "ground (>45 deg down)"), ("вся сфера", "sphere")]
STAGES = [("сейчас: 65 кадров", HB, (215, 45, 40)), (f"+ 20 новых у земли и горизонта", HG, (30, 120, 230)),
          (f"+ ещё {len(new) - 20} (в небо), всего {len(new)} новых", HA, (40, 170, 60))]
cw, chh = 1500, 760
ch = Image.new("RGB", (cw, chh), (250, 250, 250))
d = ImageDraw.Draw(ch)
d.text((30, 14), "Дыры в обзоре с вашего пути", font=font(44, True), fill=(20, 20, 20))
d.text((30, 74), "доля направлений, которые с пути не видит ни один кадр (меньше = лучше)", font=font(28),
       fill=(70, 70, 70))
x0, y0, hh, gw = 60, 190, 430, (cw - 120) // len(BANDS)
bw = (gw - 70) // len(STAGES)
for g, (ru, key) in enumerate(BANDS):
    gx = x0 + g * gw
    for j, (lbl, val, col) in enumerate(STAGES):
        v = val[key]
        bx = gx + 20 + j * bw
        top_y = y0 + hh - v * hh / 0.65
        d.rectangle([bx, top_y, bx + bw - 10, y0 + hh], fill=col)
        d.text((bx + 2, top_y - 34), f"{v:.0%}" if v >= 0.1 else pct(v), font=font(26, True), fill=col)
    d.text((gx + 20, y0 + hh + 12), ru, font=font(30, True), fill=(30, 30, 30))
d.line([(x0, y0 + hh), (cw - 40, y0 + hh)], fill=(60, 60, 60), width=2)
ly = y0 + hh + 70
for j, (lbl, _, col) in enumerate(STAGES):
    d.rectangle([60 + j * 480, ly + 6, 90 + j * 480, ly + 36], fill=col)
    d.text((100 + j * 480, ly), lbl, font=font(26), fill=(30, 30, 30))
ch.save(SHOW / "06_holes.png")
print("\n".join(sorted(str(p) for p in SHOW.glob("0*.png"))))
