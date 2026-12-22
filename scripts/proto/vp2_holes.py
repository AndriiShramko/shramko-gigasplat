"""Hole check: which directions a viewer can look in that no planned camera has seen (PROTOTYPE).

From test viewpoints (eye points on the viewer zone) rays go out over the FULL sphere (Fibonacci, including straight
up and down). Each ray ends on the first occupied voxel of the world (splats with opacity > 0.3, 0.3 m voxels,
dilated by one voxel) or, if it leaves the world box, in the sky. A ray is COVERED when some camera:
  surface: has the end point inside its image, sees it unblocked (its own ray reaches within 2 voxels of it) and looks
           at it within MAX_ANGLE of the viewer's line of sight (a splat seen only from far off that angle is a guess);
  sky:     has the ray's direction inside its image and its own ray in that direction also leaves the world (sky).
Everything else is a hole (drawn red). Writes an npz for the Blender overlay and equirect panoramas with the holes
painted red over the world's own colours.

    python -X utf8 scripts/proto/vp2_holes.py --ply work/splats1/splats-1_yup.ply --cams work/splats1/cams.npz \
        --set old --set v2 --path 0,0,0 0,0,-8 --n-view 3 --out work/splats1/holes.npz --pano work/show/splats1/data
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gigasplat.geometry.ply import read_ply  # noqa: E402

VOX, MAX_ANGLE_DEG, N_DIRS, STEP = 0.3, 45.0, 900, 0.5


class Grid:
    def __init__(self, pos, keep):
        p = pos[keep]
        self.lo = np.percentile(p, 0.2, 0) - 1.0
        self.hi = np.percentile(p, 99.8, 0) + 1.0
        self.shape = np.ceil((self.hi - self.lo) / VOX).astype(int)
        occ = np.zeros(self.shape, bool)
        ijk = ((p - self.lo) / VOX).astype(int)
        ok = np.all((ijk >= 0) & (ijk < self.shape), 1)
        occ[tuple(ijk[ok].T)] = True
        d = occ.copy()  # one-voxel dilation (6-neighbourhood) closes gaps between splats
        for ax in range(3):
            d |= np.roll(occ, 1, ax) | np.roll(occ, -1, ax)
        self.occ = d

    def march(self, o, d, t_max=400.0, t_min=0.0):
        """First hit distance along each ray (inf = leaves the box without a hit). o, d: (n, 3)."""
        n = len(o)
        out = np.full(n, np.inf)
        ts = np.arange(t_min + 0.5 * VOX, t_max, STEP * VOX)
        for a in range(0, n, 256):
            pts = o[a:a + 256, None] + d[a:a + 256, None] * ts[None, :, None]
            ijk = ((pts - self.lo) / VOX).astype(int)
            inside = np.all((ijk >= 0) & (ijk < self.shape), 2)
            hit = np.zeros(inside.shape, bool)
            hit[inside] = self.occ[tuple(ijk[inside].T)]
            first = np.where(hit.any(1), hit.argmax(1), -1)
            out[a:a + 256] = np.where(first >= 0, ts[np.maximum(first, 0)], np.inf)
        return out


def fib_sphere(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = math.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)  # Y-up


def project(c2w, x, hfov, aspect):
    """x (m, 3) world points or directions-with-origin handled by caller -> (cams, m) in-image mask, unit rays."""
    R, t = c2w[:, :3, :3], c2w[:, :3, 3]
    v = x[None] - t[:, None]  # (c, m, 3)
    loc = np.einsum("cji,cmj->cmi", R, v)  # camera coords: +x right, +y up, -z forward
    z = -loc[..., 2]
    th = math.tan(math.radians(hfov) / 2)
    ok = (z > 0.05) & (np.abs(loc[..., 0]) <= th * z) & (np.abs(loc[..., 1]) <= th * aspect * z)
    return ok, v


def coverage(grid, eyes_dirs_end, hit, cams, hfov, aspect, max_angle=MAX_ANGLE_DEG):
    """Covered flag per ray. eyes_dirs_end: (eye, dir, end point) arrays (n, 3) each."""
    eye, d, end = eyes_dirs_end
    n = len(eye)
    cov = np.zeros(n, bool)
    if not len(cams):
        return cov
    cos_max = math.cos(math.radians(max_angle))
    centres, fwd = cams[:, :3, 3], -cams[:, :3, 2]
    th = math.tan(math.radians(hfov) / 2)
    # sky rays: direction inside the image and the camera's own ray that way also escapes
    sky = ~hit
    if sky.any():
        loc = np.einsum("cji,mj->cmi", cams[:, :3, :3], d[sky])
        z = -loc[..., 2]
        inimg = (z > 0) & (np.abs(loc[..., 0]) <= th * z) & (np.abs(loc[..., 1]) <= th * aspect * z)
        idx_sky = np.flatnonzero(sky)
        for m in range(len(idx_sky)):
            cs = np.flatnonzero(inimg[:, m])[:6]
            if len(cs):
                esc = ~np.isfinite(grid.march(centres[cs], np.repeat(d[idx_sky[m]][None], len(cs), 0)))
                cov[idx_sky[m]] = esc.any()
    # surface rays: end point inside the image, seen within max_angle of the viewer's ray, not blocked
    idx = np.flatnonzero(hit)
    for a in range(0, len(idx), 128):
        sl = idx[a:a + 128]
        ok, v = project(cams, end[sl], hfov, aspect)
        dist = np.linalg.norm(v, axis=2)
        cosang = np.einsum("cmk,mk->cm", v, d[sl]) / np.maximum(dist, 1e-6)
        ok &= cosang >= cos_max
        for m, r in enumerate(sl):
            cs = np.flatnonzero(ok[:, m])
            if not len(cs):
                continue
            cs = cs[np.argsort(-cosang[cs, m])][:8]
            dirs = v[cs, m] / dist[cs, m, None]
            t = grid.march(centres[cs], dirs, t_max=float(dist[cs, m].max()) + 1.0)
            cov[r] = bool(np.any(t >= dist[cs, m] - 2.5 * VOX))
    return cov


def pano(pos, rgb, eye, dirs, holes, path, w=1440):
    from PIL import Image
    h = w // 2
    v = pos - eye
    r = np.linalg.norm(v, axis=1)
    keep = r > 0.3
    v, r, col = v[keep], r[keep], rgb[keep]
    az = np.arctan2(v[:, 0], -v[:, 2])
    el = np.arcsin(np.clip(v[:, 1] / r, -1, 1))
    px = ((az + np.pi) / (2 * np.pi) * w).astype(int) % w
    py = np.clip(((np.pi / 2 - el) / np.pi * h).astype(int), 0, h - 1)
    img = np.full((h, w, 3), 0.55, np.float32)  # empty = light grey (nothing there: sky)
    order = np.argsort(-r)
    for dy in (0, 1):
        for dx in (0, 1):
            img[np.clip(py[order] + dy, 0, h - 1), (px[order] + dx) % w] = col[order]
    # holes: paint every pixel whose nearest test direction is a hole
    yy, xx = np.mgrid[0:h, 0:w]
    paz = (xx + 0.5) / w * 2 * np.pi - np.pi
    pel = np.pi / 2 - (yy + 0.5) / h * np.pi
    pd = np.stack([np.sin(paz) * np.cos(pel), np.sin(pel), -np.cos(paz) * np.cos(pel)], -1).reshape(-1, 3)
    near = np.argmax(pd @ dirs.T, 1).reshape(h, w)
    red = holes[near]
    img[red] = 0.45 * img[red] + 0.55 * np.array([1.0, 0.0, 0.0])
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)


def sheet(paths, header, lines, out, font="C:/Windows/Fonts/segoeui.ttf"):
    """Panoramas stacked with a big Russian header and one caption line above each."""
    from PIL import Image, ImageDraw, ImageFont
    ims = [Image.open(p).convert("RGB") for p in paths]
    w = ims[0].width
    f1, f2 = ImageFont.truetype(font, 34), ImageFont.truetype(font, 24)
    hh, lh = 60 + 34 * header.count("\n"), 40
    out_im = Image.new("RGB", (w, hh + sum(i.height + lh for i in ims)), (12, 14, 18))
    d = ImageDraw.Draw(out_im)
    d.multiline_text((16, 10), header, font=f1, fill=(255, 255, 255), spacing=4)
    y = hh
    for im, ln in zip(ims, lines):
        d.text((16, y + 6), ln, font=f2, fill=(255, 215, 0))
        out_im.paste(im, (0, y + lh))
        y += im.height + lh
    out_im.save(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ply", required=True)
    ap.add_argument("--cams", required=True)
    ap.add_argument("--set", action="append", default=[], help="old | v2 (npz keys L{lv}_old, L{lv}_v2_c2w)")
    ap.add_argument("--path", nargs="+", required=True, help="eye-line polyline, x,y,z per point (Y-up metres)")
    ap.add_argument("--n-view", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pano")
    ap.add_argument("--sheet", help="PNG path with {} for the set name: panoramas stacked with Russian captions")
    ap.add_argument("--title", action="append", default=[], help="Russian title per --set, same order")
    a = ap.parse_args()
    s = read_ply(a.ply)
    op = 1 / (1 + np.exp(-np.asarray(s.logit_opacity)))
    grid = Grid(s.pos.astype(np.float64), op > 0.3)
    pts = np.array([[float(v) for v in p.split(",")] for p in a.path])
    seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    eyes = np.stack([np.array([np.interp(t, seg, pts[:, k]) for k in range(3)])
                     for t in np.linspace(0, seg[-1], a.n_view)])
    dirs = fib_sphere(N_DIRS)
    E = np.repeat(eyes, len(dirs), 0)
    D = np.tile(dirs, (len(eyes), 1))
    t = grid.march(E, D)
    hit = np.isfinite(t)
    end = E + D * np.where(hit, t, 0)[:, None]
    z = np.load(a.cams)
    hfov, aspect = float(z["hfov_deg"]), float(z["aspect"])
    out = {"eyes": eyes, "dirs": dirs, "hit": hit.reshape(len(eyes), -1), "t": t.reshape(len(eyes), -1)}
    rgb = np.clip(0.5 + 0.28209479 * s.f_dc, 0, 1)
    for name in a.set:
        key = "L{}_old" if name == "old" else "L{}_v2_c2w"
        cams = np.concatenate([z[key.format(lv)].reshape(-1, 4, 4) for lv in z["levels"]
                               if key.format(lv) in z.files] or [np.zeros((0, 4, 4))])
        cov = coverage(grid, (E, D, end), hit, cams, hfov, aspect).reshape(len(eyes), -1)
        out[f"{name}_covered"] = cov
        up = dirs[:, 1]
        lines, panos = [], []
        for k, e in enumerate(eyes):
            hole = ~cov[k]
            bands = [(up > 0.5), (np.abs(up) <= 0.5), (up < -0.5)]  # above 30 deg, horizon band, below -30 deg
            print(f"{name} ({len(cams)} cams) eye {k} at {np.round(e, 1).tolist()}: holes {hole.mean():.0%} of the "
                  f"sphere; above 30 deg {hole[bands[0]].mean():.0%}, horizon band {hole[bands[1]].mean():.0%}, "
                  f"below -30 deg {hole[bands[2]].mean():.0%}; sky rays {(~out['hit'][k]).mean():.0%} "
                  f"(sky holes {(hole & ~out['hit'][k]).sum()} of {(~out['hit'][k]).sum()})")
            lines.append(f"Точка {k + 1} ({np.linalg.norm(e - eyes[0]):.0f} м по дорожке): дыры {hole.mean():.0%} "
                         f"сферы; выше 30° — {hole[bands[0]].mean():.0%}, у горизонта — {hole[bands[1]].mean():.0%}, "
                         f"ниже −30° — {hole[bands[2]].mean():.0%}")
            if a.pano:
                panos.append(pano(s.pos, rgb, e, dirs, hole, Path(a.pano) / f"pano_{name}_eye{k}.png") or
                             Path(a.pano) / f"pano_{name}_eye{k}.png")
        if a.pano and a.sheet:
            title = a.title[a.set.index(name)] if a.title else name
            print(sheet(panos, f"{title}: {len(cams)} камер. Панорама 360° с дорожки зрителя.\n"
                        "Красное — туда зритель может посмотреть, но ни одна камера этого не видела.",
                        lines, Path(a.sheet.format(name))))
    np.savez_compressed(a.out, **out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
