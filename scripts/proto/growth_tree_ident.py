"""S14a step 1: which folder photo was each World Labs PLY made from? PROTOTYPE.

For each PLY: an EWA cube map from the origin (``alpha_render``, six 90 deg faces, splats nearer than 0.3 m culled),
in the Y-up world W of growth_tree.py (W = diag(1, -1, -1) . PLY, so W up = raw -Y and the W identity camera looks
raw +Z, the OpenCV forward of World Labs). Every yaw is searched, so both forward signs (raw +Z and raw -Z) are covered.
Perspective views are resampled from the cube map and compared with all six photos by NCC of downscaled edge maps
(yaw x pitch x hfov), then the best pair is refined (yaw, pitch, roll, hfov). Run under memguard:

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree_ident.py

Writes work/tree/probe/ident_panos.png (equirect per PLY), ident_sheet.png (photos vs best views),
work/tree/ident.json (scores and the refined pose of each PLY).
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree as gt  # noqa: E402

PLYS = [gt.PLY, gt.PLY.parent / "splats-1 (1).ply", gt.PLY.parent / "mexica-splats-1 (2).ply"]
FACE = 384
FACES = [gt.rot_y(0), gt.rot_y(90), gt.rot_y(180), gt.rot_y(270), gt.rot_x(90), gt.rot_x(-90)]


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def cam_R(yaw, pitch=0.0, roll=0.0):
    """rub rotation: yaw about W +Y (0 = raw +Z forward, positive turns left), then pitch (up +), then roll."""
    return gt.rot_y(yaw) @ gt.rot_x(pitch) @ rot_z(roll)


def cube_render(scene):
    faces = []
    for R in FACES:
        rgb, _ = gt.alpha_render(scene, gt.make_cam(gt.c2w_of(R, np.zeros(3)), 90.0, FACE, FACE), rcap=12)
        faces.append(rgb)
    return np.stack(faces)


def cube_sample(cube, dirs):
    """Nearest-pixel lookup of world directions (N, 3) in the cube map -> (N, 3) rgb."""
    out = np.zeros((len(dirs), 3))
    done = np.zeros(len(dirs), bool)
    f = FACE / 2.0
    for k, R in enumerate(FACES):
        pc = dirs @ R
        z = -pc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            x, y = pc[:, 0] / z, pc[:, 1] / z
        m = (~done) & (z > 0) & (np.abs(x) <= 1) & (np.abs(y) <= 1)
        i = np.clip((f + f * x[m]).astype(int), 0, FACE - 1)
        j = np.clip((f - f * y[m]).astype(int), 0, FACE - 1)
        out[m] = cube[k, j, i]
        done |= m
    return out


def rays(hfov, w, h):
    f = w / (2 * math.tan(math.radians(hfov) / 2))
    u, v = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    d = np.stack([(u - w / 2) / f, -(v - h / 2) / f, -np.ones_like(u)], -1).reshape(-1, 3)
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def view(cube, R, hfov, w, h):
    return cube_sample(cube, rays(hfov, w, h) @ R.T).reshape(h, w, 3)


def edges(g):
    p = np.pad(g, 1, mode="edge")
    b = sum(p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    gy, gx = np.gradient(b)
    return np.hypot(gx, gy)


def score(img, ref_e):
    e = edges(gt.grey(img))
    return gt.ncc(e, ref_e, np.ones_like(e, bool))


def equirect(cube, w=1440, h=720):
    lon = (np.arange(w) + 0.5) / w * 2 * math.pi - math.pi       # yaw, + = left of raw +Z
    lat = math.pi / 2 - (np.arange(h) + 0.5) / h * math.pi
    lo, la = np.meshgrid(lon, lat)
    # yaw 0 looks W -Z; positive yaw turns toward W -X (rot_y): direction (-sin, 0, -cos)
    d = np.stack([np.sin(lo) * np.cos(la), np.sin(la), -np.cos(lo) * np.cos(la)], -1).reshape(-1, 3)
    return cube_sample(cube, d).reshape(h, w, 3)


def to_img(a):
    return Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255))


def main():
    t_start = time.perf_counter()
    sw, sh = 96, 54
    photos = {}
    for f in sorted(gt.PLY.parent.glob("*.jpeg")):
        im = Image.open(f).convert("RGB")
        photos[f.name] = (im.resize((240, 135), Image.LANCZOS),
                          edges(gt.grey(np.asarray(im.resize((sw, sh), Image.LANCZOS), float) / 255.0)),
                          edges(gt.grey(np.asarray(im.resize((160, 90), Image.LANCZOS), float) / 255.0)))
    res = {}
    panos = []
    for ply in PLYS:
        t0 = time.perf_counter()
        scene, info = gt.load_scene(ply)
        cube = cube_render(scene)
        del scene
        tc = time.perf_counter() - t0
        panos.append((ply.name, equirect(cube)))
        np.save(gt.OUT / "probe" / f"cube_{ply.stem.replace(' ', '_')}.npy", cube.astype(np.float16))
        coarse = []
        for hf in range(40, 111, 10):
            base = rays(hf, sw, sh)
            for pitch in range(-25, 26, 5):
                for yaw in range(0, 360, 5):
                    R = cam_R(yaw, pitch)
                    img = cube_sample(cube, base @ R.T).reshape(sh, sw, 3)
                    e = edges(gt.grey(img))
                    for name, (_, pe, _) in photos.items():
                        coarse.append((gt.ncc(e, pe, np.ones_like(e, bool)), name, yaw, pitch, hf))
        per_photo = {}
        for s, name, yaw, pitch, hf in coarse:
            if name not in per_photo or s > per_photo[name][0]:
                per_photo[name] = (s, yaw, pitch, hf)
        ranked = sorted(per_photo.items(), key=lambda kv: -kv[1][0])
        name, (s0, yaw0, pitch0, hf0) = ranked[0]
        pe = photos[name][2]
        best = (score(view(cube, cam_R(yaw0, pitch0), hf0, 160, 90), pe), yaw0, pitch0, 0.0, hf0)
        for _ in range(2):
            _, y0, p0, r0, h0 = best
            for yaw in np.arange(y0 - 4, y0 + 4.1, 1):
                for pitch in np.arange(p0 - 4, p0 + 4.1, 1):
                    for roll in np.arange(r0 - 4, r0 + 4.1, 2):
                        for hf in np.arange(h0 - 8, h0 + 8.1, 2):
                            s = score(view(cube, cam_R(yaw, pitch, roll), hf, 160, 90), pe)
                            if s > best[0]:
                                best = (s, float(yaw), float(pitch), float(roll), float(hf))
        res[ply.name] = {"cube_s": round(tc, 1), "scene": info,
                         "per_photo": {k: [round(v[0], 3)] + list(v[1:]) for k, v in ranked},
                         "best_photo": name, "refined": {"edge_ncc": round(best[0], 3), "yaw": best[1],
                                                         "pitch": best[2], "roll": best[3], "hfov": best[4]},
                         "views": {k: view(cube, cam_R(v[1], v[2]), v[3], 240, 135) for k, v in ranked}}
        print(ply.name, f"cube {tc:.0f} s;", "edge NCC per photo:",
              ", ".join(f"{k[-15:-5]} {v[0]:.3f}@y{v[1]} p{v[2]} f{v[3]}" for k, v in ranked), "| refined", res[ply.name]["refined"],
              flush=True)
    out = gt.OUT / "probe"
    # panoramas
    pw, ph = 1200, 600
    sheet = Image.new("RGB", (pw, 3 * (ph + 30)), (30, 30, 30))
    dr = ImageDraw.Draw(sheet)
    for k, (name, eq) in enumerate(panos):
        y = k * (ph + 30)
        sheet.paste(to_img(eq).resize((pw, ph)), (0, y + 30))
        dr.text((5, y + 5), f"{name}: origin panorama, centre = yaw 0 = raw +Z (OpenCV forward), up = raw -Y; "
                f"left edge/right edge = raw -Z; yaw grid 45 deg", fill=(255, 255, 0), font=gt.font(16))
        for g in range(0, 361, 45):
            x = int(g / 360 * pw)
            dr.line([(x, y + 30), (x, y + 30 + ph)], fill=(255, 0, 0) if g == 180 else (90, 90, 90))
            dr.text((x + 2, y + 32), str(180 - g), fill=(255, 255, 0), font=gt.font(14))
    sheet.save(out / "ident_panos.png")
    # photos vs best view of each PLY
    names = list(photos)
    tw, th = 240, 135
    sheet = Image.new("RGB", (len(names) * (tw + 4), 4 * (th + 24)), (30, 30, 30))
    dr = ImageDraw.Draw(sheet)
    for c, n in enumerate(names):
        sheet.paste(photos[n][0], (c * (tw + 4), 24))
        dr.text((c * (tw + 4) + 3, 4), n[-21:-5], fill=(255, 255, 255), font=gt.font(13))
        for r, ply in enumerate(PLYS, start=1):
            v = res[ply.name]["per_photo"][n]
            sheet.paste(to_img(res[ply.name]["views"][n]), (c * (tw + 4), r * (th + 24) + 24))
            dr.text((c * (tw + 4) + 3, r * (th + 24) + 4), f"{ply.name[:18]} {v[0]:.3f} y{v[1]} p{v[2]} f{v[3]}",
                    fill=(255, 255, 0), font=gt.font(12))
    sheet.save(out / "ident_sheet.png")
    for r in res.values():
        r.pop("views")
    (gt.OUT / "ident.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"total {time.perf_counter() - t_start:.0f} s")


if __name__ == "__main__":
    main()
