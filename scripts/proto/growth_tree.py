"""Growth as a tree (S14a): the maintainer's method, tested free on a real 3DGS scene. PROTOTYPE.

A view is "generated" by rendering the real World Labs scene ``splats-1.ply`` from its camera with the numpy oracle
(``gigasplat/geometry/render.py``). No paid call of any kind. Every run that loads the PLY goes under memguard:

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree.py <cmd>

STATUS (S14a, 21.12.2026): no folder photo matches any of the three PLYs from the origin (growth_tree_ident.py), so
node 0 is the lead's fallback (origin, densest horizontal direction, 60 deg); see docs/wip/growth-tree.md Status.

Commands: ``pose``, ``plan``, ``render``, ``show``, ``check`` (in growth_tree_planner.py), plus the first-draft probes
``pose-origin-scan`` (identity camera + hfov scan with the oracle) and ``probe`` (EWA renders vs all folder photos).

Frames (assumed, to be confirmed with the pose). The PLY is said to be y-down (OpenCV axes; docs/wip/known-issues.md).
We plan in the Y-up world W = diag(1, -1, -1) · PLY (Atlas axes, 180 deg about X). tree.json is to store each camera
c2w (``rub`` camera axes: looks -Z, +Y up) in three frames:
``c2w_ply`` (raw PLY coordinates), ``c2w_world`` (Y-up W) and ``c2w_blender`` (``axes.matrix_to_blender`` of W).
A PLY point (x, y, z) goes to Blender as (x, z, -y); ``ply_to_blender`` does it.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gigasplat import memguard  # noqa: E402
from gigasplat.blender.axes import matrix_to_blender, to_blender  # noqa: E402
from gigasplat.geometry.camera import Camera  # noqa: E402
from gigasplat.geometry.ply import read_ply  # noqa: E402
from gigasplat.geometry.render import render as oracle_render  # noqa: E402

PLY = Path(r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\splats-1.ply")
PHOTO = PLY.parent / "Gemini_Generated_Image_0d136f12918e8779.jpeg"
OUT = ROOT / "work" / "tree"
W, H = 480, 270                      # render size of every generated view (16:9 like the photo 2720x1530); 640x360
#                                      peaked at 2.70 GB of the 3 GB limit (21.12.2026), so the lead's 480x270 is used
PLAN_W, PLAN_H = 160, 90             # depth size for the step search (final shares are measured at W x H)
WIDE_FOV = 90.0                      # horizontal FOV of every node after node 0
KNOWN_LO, KNOWN_HI, KNOWN_TARGET, SKIP_ABOVE = 0.40, 0.70, 0.50, 0.90
OFFSET = 0.3                         # parallax offset of a node's views toward their direction (0.2..0.4 m)
STEP_SHARE, STEP_MIN, STEP_MAX = 0.30, 0.5, 3.0
WALK_MIN_STEPS, NEAR_NODE_STEPS = 1.5, 0.6
MAX_DEPTH, MAX_NODES, MAX_VIEWS = 3, 15, 90
TOL_REL, TOL_ABS = 0.05, 0.05        # z-buffer tolerance of the known test
MIN_OPACITY = 0.1                    # splats below this opacity are not drawn (the oracle has no alpha)
FONT = "C:/Windows/Fonts/arial.ttf"
FONT_B = "C:/Windows/Fonts/arialbd.ttf"

D3 = np.diag([1.0, -1.0, -1.0])      # PLY <-> Y-up world (its own inverse)
D4 = np.diag([1.0, -1.0, -1.0, 1.0])


# ----------------------------------------------------------------------------------------------------------- frames
def world_to_ply_c2w(c2w):
    return D4 @ np.asarray(c2w, float)


def world_to_blender_c2w(c2w):
    return matrix_to_blender(c2w)


def ply_to_blender(p):
    """Raw PLY points -> Blender world: (x, y, z) -> (x, z, -y)."""
    return to_blender(np.asarray(p, float) @ D3.T)


# ------------------------------------------------------------------------------------------------------------ colour
def turbo(t):
    """Turbo colormap (polynomial fit, early = cold blue, late = warm red); t in [0, 1] -> RGB 0..255 ints."""
    t = float(np.clip(t, 0.0, 1.0))
    r = 0.13572138 + t * (4.61539260 + t * (-42.66032258 + t * (132.13108234 + t * (-152.94239396 + t * 59.28637943))))
    g = 0.09140261 + t * (2.19418839 + t * (4.84296658 + t * (-14.18503333 + t * (4.27729857 + t * 2.82956604))))
    b = 0.10667330 + t * (12.64194608 + t * (-60.58204836 + t * (110.36276771 + t * (-89.90310912 + t * 27.34824973))))
    return tuple(int(round(255 * float(np.clip(c, 0, 1)))) for c in (r, g, b))


def colour_param(order, n):
    return 0.0 if n <= 1 else (order - 1) / (n - 1)


# ------------------------------------------------------------------------------------------------------------- scene
class Lite:
    """Duck-typed splats for ``oracle_render``: positions, disc scale, f_dc (plus opacity and the 3D covariance in
    the Y-up world for the picture renderer)."""

    def __init__(self, pos, smax, f_dc, op=None, cov6=None):
        self.pos, self._s, self.f_dc, self.op, self.cov6 = pos, smax, f_dc, op, cov6

    def scale_lin(self):
        return self._s[:, None]


def quat_to_R(q):
    w, x, y, z = (q[:, i].astype(np.float64) for i in range(4))
    n = np.sqrt(w * w + x * x + y * y + z * z) + 1e-12
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], 1)


def load_scene(ply=PLY):
    """Y-up positions, max linear scale, f_dc, opacity and 3D covariance (xx xy xz yy yz zz, Y-up world) of the
    drawable splats, cached as npz under work/tree."""
    ply = Path(ply)
    cache = OUT / ("scene_cache.npz" if ply == PLY else "scene_cache_" + re.sub(r"[^A-Za-z0-9]+", "_", ply.stem) + ".npz")
    if cache.exists() and cache.stat().st_mtime > ply.stat().st_mtime:
        z = np.load(cache)
        if "cov6" in z:
            return Lite(z["pos"], z["smax"], z["f_dc"], z["op"], z["cov6"]), json.loads(str(z["info"]))
    memguard.require_free(f"load {ply.name}")
    s = read_ply(ply)
    op = 1.0 / (1.0 + np.exp(-s.logit_opacity.astype(np.float64)))
    keep = op >= MIN_OPACITY
    pos = (np.asarray(s.pos, np.float32) * np.array([1, -1, -1], np.float32))[keep]
    sc = np.exp(s.log_scale.astype(np.float64))[keep]
    R = D3 @ quat_to_R(np.asarray(s.quat)[keep])          # the splat's axes turned into the Y-up world
    M = R * sc[:, None, :]
    cov = M @ np.transpose(M, (0, 2, 1))
    cov6 = np.stack([cov[:, 0, 0], cov[:, 0, 1], cov[:, 0, 2], cov[:, 1, 1], cov[:, 1, 2], cov[:, 2, 2]], 1)
    info = {"splats": int(len(s)), "drawn": int(keep.sum()), "min_opacity": MIN_OPACITY, "sh_degree": int(s.sh_degree)}
    out = Lite(pos, sc.max(axis=1).astype(np.float32), np.asarray(s.f_dc, np.float32)[keep],
               op[keep].astype(np.float32), cov6.astype(np.float32))
    del s, R, M, cov
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(cache, pos=out.pos, smax=out._s, f_dc=out.f_dc, op=out.op, cov6=out.cov6, info=json.dumps(info))
    return out, info


def alpha_render(scene, cam, rcap=None, near=0.3):
    """Picture renderer (numpy, EWA splatting with front-to-back alpha, like a 3DGS rasteriser without SH): rgb
    H x W x 3 in [0, 1] and the median depth (where transmittance falls below 0.5; NaN where it never does)."""
    w, h, f = cam.width, cam.height, cam.fx
    rcap = rcap or max(3, int(16 * w / W))
    Rc, t = cam.c2w[:3, :3], cam.c2w[:3, 3]
    pc = (scene.pos - t) @ Rc
    z = -pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = cam.cx + f * pc[:, 0] / z
        v = cam.cy - f * pc[:, 1] / z
        rr = np.minimum(3.0 * scene._s * f / z, rcap) + 1
    ok = (z > near) & (u + rr >= 0) & (u - rr < w) & (v + rr >= 0) & (v - rr < h)
    idx = np.nonzero(ok)[0]
    x, y, z, u, v = pc[idx, 0], pc[idx, 1], z[idx], u[idx], v[idx]
    ja = np.stack([f / z, np.zeros_like(z), f * x / z ** 2], 1) @ Rc.T      # d(u)/d(world)
    jb = np.stack([np.zeros_like(z), -f / z, -f * y / z ** 2], 1) @ Rc.T    # d(v)/d(world)
    c = scene.cov6[idx].astype(np.float64)

    def quad(p, q):
        return (p[:, 0] * q[:, 0] * c[:, 0] + p[:, 1] * q[:, 1] * c[:, 3] + p[:, 2] * q[:, 2] * c[:, 5] +
                (p[:, 0] * q[:, 1] + p[:, 1] * q[:, 0]) * c[:, 1] + (p[:, 0] * q[:, 2] + p[:, 2] * q[:, 0]) * c[:, 2] +
                (p[:, 1] * q[:, 2] + p[:, 2] * q[:, 1]) * c[:, 4])

    a, b, cc = quad(ja, ja) + 0.3, quad(ja, jb), quad(jb, jb) + 0.3
    det = a * cc - b * b
    ia, ib, ic = cc / det, -b / det, a / det
    lmax = 0.5 * (a + cc) + np.sqrt(np.maximum(0.25 * (a - cc) ** 2 + b * b, 0))
    r = np.minimum(np.ceil(3.0 * np.sqrt(lmax)), rcap)
    o = np.argsort(r)
    r, u, v, z, ia, ib, ic = r[o], u[o], v[o], z[o], ia[o], ib[o], ic[o]
    op, col = scene.op[idx][o].astype(np.float64), np.clip(0.5 + 0.28209479 * scene.f_dc[idx][o], 0, 1)
    pi0, pj0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    R_ = int(r.max()) if len(r) else 0
    pix, zs, al, who = [], [], [], []
    for dj in range(-R_, R_ + 1):
        for di in range(-R_, R_ + 1):
            s0 = np.searchsorted(r, max(abs(di), abs(dj)))
            if s0 >= len(r):
                continue
            pi, pj = pi0[s0:] + di, pj0[s0:] + dj
            dx, dy = pi + 0.5 - u[s0:], pj + 0.5 - v[s0:]
            al_ = op[s0:] * np.exp(-0.5 * (ia[s0:] * dx * dx + 2 * ib[s0:] * dx * dy + ic[s0:] * dy * dy))
            m = (al_ >= 1 / 255) & (pi >= 0) & (pi < w) & (pj >= 0) & (pj < h)
            pix.append((pj[m] * w + pi[m]).astype(np.int32)); zs.append(z[s0:][m].astype(np.float32))
            al.append(np.minimum(al_[m], 0.99).astype(np.float32)); who.append((np.nonzero(m)[0] + s0).astype(np.int32))
    img = np.zeros((h * w, 3))
    dep = np.full(h * w, np.nan, np.float32)
    if pix:
        pix, zs, al, who = (np.concatenate(p) for p in (pix, zs, al, who))
        o = np.lexsort((zs, pix))
        pix, zs, al, who = pix[o], zs[o], al[o], who[o]
        del o
        lg = np.log1p(-al.astype(np.float64))
        before = np.cumsum(lg)
        before -= lg
        start = np.r_[True, pix[1:] != pix[:-1]]
        before -= before[start][np.cumsum(start) - 1]     # log transmittance in front of each entry
        wgt = np.exp(before) * al
        for ch in range(3):
            img[:, ch] = np.bincount(pix, weights=wgt * col[who, ch], minlength=h * w)
        cross = (before > math.log(0.5)) & (before + lg <= math.log(0.5))
        dep[pix[cross]] = zs[cross]
    return img.reshape(h, w, 3), dep.reshape(h, w)


def make_cam(c2w, hfov, w=W, h=H):
    return Camera.from_hfov("L0-00000", 0, c2w, hfov, w, h)


def render_view(scene, cam, max_radius_px=None):
    """(rgb float H x W x 3, depth float32 H x W with NaN = empty). Culls to the frustum before the oracle."""
    rmax = max_radius_px or max(4, int(64 * cam.width / W))
    pc = cam.world_to_cam(scene.pos)
    z = -pc[:, 2]
    ok = z > 0.05
    with np.errstate(divide="ignore", invalid="ignore"):
        u = cam.cx + cam.fx * pc[:, 0] / z
        v = cam.cy - cam.fy * pc[:, 1] / z
        r = np.minimum(3.0 * scene._s * cam.fx / z, rmax)
    ok &= (u + r >= 0) & (u - r < cam.width) & (v + r >= 0) & (v - r < cam.height)
    idx = np.nonzero(ok)[0]
    sub = Lite(scene.pos[idx], scene._s[idx], scene.f_dc[idx])
    return oracle_render(sub, cam, max_radius_px=rmax, near=0.05)


# --------------------------------------------------------------------------------------------------------- rotations
def rot_y(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_x(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def basis_from_forward(fwd):
    """Level rub rotation (columns right, up, back) looking along a horizontal ``fwd``."""
    f = np.asarray(fwd, float)
    f = np.array([f[0], 0.0, f[2]])
    f /= np.linalg.norm(f)
    right = np.cross(f, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, f)
    return np.stack([right, up, -f], axis=1)


def c2w_of(R, pos):
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = R, pos
    return m


# -------------------------------------------------------------------------------------------------------------- pose
def ncc(a, b, m):
    a, b = a[m] - a[m].mean(), b[m] - b[m].mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-12))


def grey(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def cmd_probe(args):
    """Which folder photo matches the identity camera (EWA renders, hfov scan), and side-by-side sheets."""
    scene, info = load_scene()
    if args.quat == "xyzw":   # test: rot_0..3 read as x y z w instead of w x y z
        s = read_ply(PLY)
        keep = 1.0 / (1.0 + np.exp(-s.logit_opacity.astype(np.float64))) >= MIN_OPACITY
        q = np.asarray(s.quat)[keep][:, [3, 0, 1, 2]]
        R = D3 @ quat_to_R(q)
        M = R * np.exp(s.log_scale.astype(np.float64))[keep][:, None, :]
        cov = M @ np.transpose(M, (0, 2, 1))
        scene.cov6 = np.stack([cov[:, 0, 0], cov[:, 0, 1], cov[:, 0, 2], cov[:, 1, 1], cov[:, 1, 2], cov[:, 2, 2]],
                              1).astype(np.float32)
        del s, R, M, cov
    if args.near > 0:
        keep = np.linalg.norm(scene.pos - np.array(args.eye, np.float32), axis=1) >= args.near
        scene = Lite(scene.pos[keep], scene._s[keep], scene.f_dc[keep], scene.op[keep], scene.cov6[keep])
        print(f"kept {keep.sum()} of {len(keep)} splats beyond {args.near} m")
    if args.raw:   # back to the raw PLY axes (D3 is its own inverse): pos and the xy, xz covariance terms flip
        scene = Lite(scene.pos * np.array([1, -1, -1], np.float32), scene._s, scene.f_dc, scene.op,
                     scene.cov6 * np.array([1, -1, -1, 1, 1, 1], np.float32))
        print("raw PLY axes")
    sw, sh = 192, 108
    photos = {f.name[-15:-5]: grey(np.asarray(Image.open(f).convert("RGB").resize((sw, sh), Image.LANCZOS), float)
                                   / 255.0) for f in sorted(PLY.parent.glob("*.jpeg"))}
    best = []
    for yaw in args.yaws:
        for hf in range(50, 111, 10):
            im, _ = alpha_render(scene, make_cam(c2w_of(rot_y(yaw), np.zeros(3)), hf, sw, sh), rcap=args.rcap // 3)
            for name, g in photos.items():
                best.append((round(ncc(grey(im), g, np.ones_like(g, bool)), 3), name, yaw, hf))
    best.sort(reverse=True)
    print("best NCC (score, photo, yaw, hfov):", best[:6])
    _, name, yaw, hf = best[0]
    rgb, dep = alpha_render(scene, make_cam(c2w_of(rot_y(yaw), np.zeros(3)), hf, 480, 270), rcap=args.rcap)
    f = [f for f in PLY.parent.glob("*.jpeg") if f.name[-15:-5] == name][0]
    pair = Image.new("RGB", (960, 270))
    pair.paste(Image.open(f).convert("RGB").resize((480, 270)), (0, 0))
    pair.paste(Image.fromarray(np.uint8(np.clip(rgb, 0, 1) * 255)), (480, 0))
    pair.save(OUT / "probe_pair.png")
    if not args.cube:
        return
    sheet = Image.new("RGB", (4 * 330, 2 * 350), (40, 40, 40))
    dr = ImageDraw.Draw(sheet)
    eye = np.array(args.eye, float)
    for k, (name, R) in enumerate({"F (-Z)": np.eye(3), "R": rot_y(-90), "B": rot_y(180), "L": rot_y(90),
                                   "U": rot_x(90), "D": rot_x(-90)}.items()):
        rgb, dep = alpha_render(scene, make_cam(c2w_of(R, eye), 90, 320, 320))
        x, y = (k % 4) * 330 + 5, (k // 4) * 350 + 25
        sheet.paste(Image.fromarray(np.uint8(np.clip(rgb, 0, 1) * 255)), (x, y))
        dr.text((x, y - 20), f"{name} 90deg, eye {eye.tolist()}, median depth {np.nanmedian(dep):.1f} m",
                fill=(255, 255, 0))
    sheet.save(OUT / "probe_cube.png")


def cmd_pose(args):
    scene, info = load_scene()
    print(f"scene: {info}")
    photo = Image.open(PHOTO).convert("RGB")
    pw, ph = photo.size
    print(f"photo {pw}x{ph}, aspect {pw / ph:.4f}")
    sw, sh = 320, 180
    ref = np.asarray(photo.resize((sw, sh), Image.LANCZOS), float) / 255.0
    gref = grey(ref)

    def score(hfov, yaw=0.0, pitch=0.0, roll=0.0):
        R = rot_y(-yaw) @ rot_x(pitch) @ np.array([[math.cos(math.radians(roll)), -math.sin(math.radians(roll)), 0],
                                                   [math.sin(math.radians(roll)), math.cos(math.radians(roll)), 0],
                                                   [0, 0, 1]])
        rgb, depth = render_view(scene, make_cam(c2w_of(R, np.zeros(3)), hfov, sw, sh))
        m = np.isfinite(depth)
        return ncc(grey(rgb), gref, m), float(m.mean())

    t0 = time.perf_counter()
    scan = []
    for hf in range(30, 112, 4):
        s, cov = score(hf)
        scan.append((hf, s, cov))
    best = max(scan, key=lambda x: x[1])[0]
    for hf in np.arange(best - 3.5, best + 3.6, 0.5):
        s, cov = score(float(hf))
        scan.append((float(hf), s, cov))
    scan.sort()
    hfov, s_best, cov_best = max(scan, key=lambda x: x[1])
    print(f"hfov scan ({time.perf_counter() - t0:.0f} s): " +
          ", ".join(f"{h:g}:{s:.3f}" for h, s, _ in scan[::2]))
    print(f"best hfov {hfov:.1f} deg, NCC {s_best:.4f}, coverage {cov_best:.3f}")
    turns = {}
    for name, kw in {"yaw+2": {"yaw": 2}, "yaw-2": {"yaw": -2}, "pitch+2": {"pitch": 2}, "pitch-2": {"pitch": -2},
                     "roll+2": {"roll": 2}, "roll-2": {"roll": -2}}.items():
        turns[name] = round(score(hfov, **kw)[0], 4)
    print(f"identity NCC {s_best:.4f} vs turned by 2 deg: {turns}")
    # full-size render #1 and t0
    cam = make_cam(np.eye(4), hfov)
    t1 = time.perf_counter()
    rgb, depth = render_view(scene, cam)
    rt = time.perf_counter() - t1
    big = np.asarray(photo.resize((W, H), Image.LANCZOS), float) / 255.0
    m = np.isfinite(depth)
    s_full = ncc(grey(rgb), grey(big), m)
    print(f"render #1 {W}x{H}: {rt:.1f} s, NCC with the photo {s_full:.4f}, depth on {m.mean() * 100:.1f} % px")
    show = OUT / "show"
    show.mkdir(parents=True, exist_ok=True)
    tile = lambda a: Image.fromarray(np.round(np.clip(a, 0, 1) * 255).astype(np.uint8))  # noqa: E731
    edges = np.abs(np.gradient(grey(rgb))[0]) + np.abs(np.gradient(grey(rgb))[1])
    over = big.copy()
    e = edges > np.percentile(edges[m], 90)
    over[e] = [1.0, 0.1, 0.6]
    pad, top = 12, 44
    canvas = Image.new("RGB", (3 * W + 4 * pad, H + top + 64), (250, 250, 250))
    dr = ImageDraw.Draw(canvas)
    heads = ["Фото (вход World Labs)", "Рендер #1 из сцены, та же камера", "Фото + контуры рендера #1"]
    for i, im in enumerate([big, rgb, over]):
        canvas.paste(tile(im), (pad + i * (W + pad), top))
        dr.text((pad + i * (W + pad), 10), heads[i], fill=(20, 20, 20), font=font(22, True))
    dr.text((pad, top + H + 10), f"Камера фото: начало координат сцены, взгляд вперёд, горизонтальный угол "
            f"{hfov:.1f}°. Совпадение (NCC яркости) {s_full:.3f}; поворот на 2° даёт меньше: "
            f"{min(turns.values()):.3f}..{max(turns.values()):.3f}.", fill=(20, 20, 20), font=font(18))
    canvas.save(show / "t0_photo_vs_render.png")
    pose = {"hfov": float(hfov), "w": W, "h": H, "c2w_world": np.eye(4).tolist(), "ncc_full": s_full,
            "ncc_scan_best": s_best, "ncc_turned_2deg": turns, "scan": [[h, round(s, 4), round(c, 3)] for h, s, c in scan],
            "render_s": rt, "scene": info}
    (OUT / "pose.json").write_text(json.dumps(pose, indent=1), encoding="utf-8")
    print(f"wrote {show / 't0_photo_vs_render.png'} and {OUT / 'pose.json'}")


def main(argv=None):
    import growth_tree_planner as gp  # lazy: the planner imports this module
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pose-origin-scan")
    p = sub.add_parser("probe")
    p.add_argument("--eye", type=float, nargs=3, default=[0.0, 0.0, 0.0])
    p.add_argument("--yaws", type=float, nargs="+", default=[0.0, 180.0])
    p.add_argument("--rcap", type=int, default=48)
    p.add_argument("--cube", action="store_true")
    p.add_argument("--near", type=float, default=0.0)
    p.add_argument("--raw", action="store_true")
    p.add_argument("--quat", default="wxyz")
    cmds = {"pose-origin-scan": cmd_pose, "probe": cmd_probe}
    cmds.update(gp.add_commands(sub))
    a = ap.parse_args(argv)
    sys.exit(cmds[a.cmd](a) or 0)


if __name__ == "__main__":
    main()
