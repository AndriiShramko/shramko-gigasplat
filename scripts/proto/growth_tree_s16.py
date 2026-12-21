"""S16 commands (docs/wip/growth-tree-s16.md) on top of ``gigasplat.plan.tree_plan``. PROTOTYPE.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree_s16.py <cmd>

``up``    E1: ground plane, true up, frame_fix, the check_up gate before / after; work/tree/up.json and the picture
          work/tree/show/s16_up.png (side slices before / after, level renders before / after, the photo).
``grid``  E2: the occupancy grid of the PLY in the corrected frame, cached as work/tree/grid_<key>.npz.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree as gt  # noqa: E402
from gigasplat.blender.axes import matrix_from_blender, to_blender  # noqa: E402
from gigasplat.plan import tree_plan as tp  # noqa: E402

OUT = gt.OUT
A3 = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])     # Atlas (W) -> Blender ("current"), axes.to_blender


def current_points(scene):
    return to_blender(scene.pos).astype(np.float32)


def read_up():
    return json.loads((OUT / "up.json").read_text(encoding="utf-8"))


def level_c2w(pos, fwd):
    """rub c2w in the corrected frame (+Z up), level, looking along the horizontal part of fwd."""
    f = np.array([fwd[0], fwd[1], 0.0])
    f /= np.linalg.norm(f)
    right = np.cross(f, [0.0, 0.0, 1.0])
    up = np.cross(right, f)
    m = np.eye(4)
    m[:3, :3] = np.stack([right, up, -f], 1)
    m[:3, 3] = pos
    return m


def slice_img(P, C, xr, zr, size=(640, 400), slab=0.75):
    """Side slice |y| < slab of points P (x right, z up) coloured by C, on white."""
    m = np.abs(P[:, 1]) < slab
    p, c = P[m], C[m]
    w, h = size
    u = ((p[:, 0] - xr[0]) / (xr[1] - xr[0]) * w).astype(int)
    v = ((zr[1] - p[:, 2]) / (zr[1] - zr[0]) * h).astype(int)
    ok = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    pix = v[ok] * w + u[ok]
    cnt = np.bincount(pix, minlength=w * h)
    img = np.full((w * h, 3), 255.0)
    has = cnt > 0
    for ch in range(3):
        img[has, ch] = np.bincount(pix, weights=c[ok, ch], minlength=w * h)[has] / cnt[has] * 0.85
    return Image.fromarray(np.uint8(img.reshape(h, w, 3)))


def to_px(x, z, xr, zr, size):
    w, h = size
    return (x - xr[0]) / (xr[1] - xr[0]) * w, (zr[1] - z) / (zr[1] - zr[0]) * h


def cmd_up(args):
    t0 = time.perf_counter()
    scene, info = gt.load_scene()
    cur = current_points(scene)
    keep = scene.op > tp.GRID_DEFAULTS["min_opacity"]
    det = tp.detect_up(cur[keep])
    fix = tp.frame_fix_from_up(det["up"])
    R = fix[:3, :3]
    cor = cur @ R.T.astype(np.float32)
    before = tp.check_up(cur[keep], up=[0.0, 0.0, 1.0])
    after = tp.check_up(cor[keep], up=[0.0, 0.0, 1.0])
    print("detect", json.dumps(det))
    print("gate before (current frame, up +Z):", before["ok"], before["problems"])
    print("gate after  (corrected frame, up +Z):", after["ok"], after["problems"])
    pose = json.loads((OUT / "pose.json").read_text(encoding="utf-8"))
    f_w = -np.array(pose["c2w_world"])[:3, 2]
    f_cur = to_blender(f_w)
    f_cor = R @ f_cur
    g0 = after["ground_level"]
    # level renders: before = the S15 trunk view (origin, current frame, level); after = 1.6 m over the ground
    renders = []
    for name, c2w_frame, fix_inv in (("before", level_c2w([0, 0, 0], f_cur), np.eye(4)),
                                     ("after", level_c2w([0, 0, g0 + 1.6], f_cor), fix.T)):
        c2w_w = matrix_from_blender(fix_inv @ c2w_frame)
        t = time.perf_counter()
        rgb, _ = gt.alpha_render(scene, gt.make_cam(c2w_w, args.hfov, gt.W, gt.H), near=0.3)
        print(f"render {name}: {time.perf_counter() - t:.1f} s", flush=True)
        renders.append(rgb)
    col = np.clip(0.5 + 0.28209479 * scene.f_dc, 0, 1) * 255
    zabs = float(np.percentile(np.abs(cur[:, 2]), 99.5))
    xabs = float(np.percentile(np.abs(cur[:, 0]), 99.5))
    xr, zr, size = (-xabs, xabs), (-zabs, zabs), (640, 400)
    sl = [slice_img(cur, col, xr, zr, size), slice_img(cor, col, xr, zr, size)]
    pad, head = 14, 40
    W = 2 * size[0] + 3 * pad
    H = head + size[1] + head + gt.H + 150
    W = max(W, 3 * gt.W + 4 * pad)
    canvas = Image.new("RGB", (W, H), (250, 250, 250))
    dr = ImageDraw.Draw(canvas)
    f22, f18 = gt.font(22, True), gt.font(18)
    heads = ["ДО: кадр S15 (срез |y|<0,75 м, сбоку)", "ПОСЛЕ: исправленный кадр, +Z вверх"]
    levels = [-g0, g0]                       # the ground plane in each frame (180 deg about X flips its sign)
    for i in range(2):
        x0 = pad + i * (size[0] + pad)
        canvas.paste(sl[i], (x0, head))
        dr.text((x0, 8), heads[i], fill=(20, 20, 20), font=f22)
        _, yl = to_px(0, levels[i], xr, zr, size)
        dr.line([(x0, head + yl), (x0 + size[0], head + yl)], fill=(40, 160, 40), width=2)
        dr.text((x0 + 6, head + yl + 4), f"земля z = {levels[i]:+.2f} м", fill=(40, 140, 40), font=f18)
        ox, oy = to_px(0, 0, xr, zr, size)
        dr.ellipse([x0 + ox - 6, head + oy - 6, x0 + ox + 6, head + oy + 6], outline=(220, 30, 30), width=3)
        dr.text((x0 + ox + 9, head + oy - 10), "узел 0 S15 (z = 0)", fill=(200, 30, 30), font=f18)
        if i == 1:
            _, yt = to_px(0, g0 + 1.6, xr, zr, size)
            dr.ellipse([x0 + ox - 6, head + yt - 6, x0 + ox + 6, head + yt + 6], fill=(30, 90, 220))
            dr.text((x0 + ox + 9, head + yt - 24), "1,6 м над землёй", fill=(30, 90, 220), font=f18)
    y1 = head + size[1] + head
    photo = Image.open(gt.PHOTO).convert("RGB").resize((gt.W, gt.H), Image.LANCZOS)
    rh = [f"Рендер ДО: узел 0 S15, гор. {args.hfov:.0f}°", f"Рендер ПОСЛЕ: 1,6 м над землёй, {args.hfov:.0f}°",
          "Фото 0d136f"]
    for i, im in enumerate([Image.fromarray(np.uint8(np.clip(renders[0], 0, 1) * 255)),
                            Image.fromarray(np.uint8(np.clip(renders[1], 0, 1) * 255)), photo]):
        x0 = pad + i * (gt.W + pad)
        canvas.paste(im, (x0, y1))
        dr.text((x0, y1 - 28), rh[i], fill=(20, 20, 20), font=f22 if i < 2 else f18)
    up = np.round(det["up"], 3).tolist()
    lines = [f"Верх по геометрии (кадр S15): {up}; доминирующая плоскость {det['plane_share']:.0%} вокселей; "
             f"над ней {det['up_share']:.0%} содержимого; дальние точки сверху {det['far_up_share']:.0%}.",
             f"Проверка check_up ДО: {'PASS' if before['ok'] else 'FAIL'} (сверху {before['up_share']:.0%}); "
             f"ПОСЛЕ: {'PASS' if after['ok'] else 'FAIL'} (сверху {after['up_share']:.0%}, "
             f"глубже 2 м под землёй {after['deep_share']:.1%})."]
    for k, s in enumerate(lines):
        dr.text((pad, y1 + gt.H + 14 + 28 * k), s, fill=(20, 20, 20), font=f18)
    (OUT / "show").mkdir(parents=True, exist_ok=True)
    canvas.save(OUT / "show" / "s16_up.png")
    rep = {"detect": det, "frame_fix": fix.tolist(), "gate_before": before, "gate_after": after,
           "ground_level": g0, "photo_forward_corrected": f_cor.tolist(), "hfov_render": args.hfov,
           "seconds": round(time.perf_counter() - t0, 1)}
    (OUT / "up.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"wrote {OUT / 'up.json'} and {OUT / 'show' / 's16_up.png'} in {rep['seconds']} s")
    return 0 if (after["ok"] and not before["ok"]) else 1


def corrected_cov6(cov6, R):
    M = R @ A3
    out = np.empty_like(cov6)
    for s in range(0, len(cov6), 400000):
        c = cov6[s:s + 400000].astype(np.float64)
        C = np.stack([c[:, [0, 1, 2]], c[:, [1, 3, 4]], c[:, [2, 4, 5]]], 1)
        C = M @ C @ M.T
        out[s:s + 400000] = np.stack([C[:, 0, 0], C[:, 0, 1], C[:, 0, 2], C[:, 1, 1], C[:, 1, 2], C[:, 2, 2]], 1)
    return out


def grid_path(key):
    return OUT / f"grid_{key}.npz"


def cmd_grid(args):
    up = read_up()
    fix = np.array(up["frame_fix"])
    t = time.perf_counter()
    h = tp.file_hash(gt.PLY)
    key = tp.grid_key(h)
    path = grid_path(key)
    print(f"ply sha1 {h[:12]}, key {key}, hash {time.perf_counter() - t:.1f} s", flush=True)
    if path.exists() and not args.force:
        print(f"cached: {path}")
        return 0
    scene, _ = gt.load_scene()
    R = fix[:3, :3]
    pos = current_points(scene) @ R.T.astype(np.float32)
    cov = corrected_cov6(scene.cov6, R)
    t = time.perf_counter()
    g = tp.build_grid(pos, cov, scene.op, ground_level=up["ground_level"],
                      meta={"up": up["detect"]["up"], "frame_fix": up["frame_fix"], "ply": str(gt.PLY),
                            "ply_sha1": h, "key": key}, log=lambda s: print(s, flush=True))
    tb = time.perf_counter() - t
    t = time.perf_counter()
    g.meta["up_check"] = tp.check_up(g)
    print(f"check_up on the grid: ok {g.meta['up_check']['ok']}, {g.meta['up_check']['problems']}, "
          f"{time.perf_counter() - t:.1f} s", flush=True)
    t = time.perf_counter() - tb
    tp.save_grid(g, path)
    g.meta["build_s"] = round(tb, 1)
    g.meta["save_s"] = round(time.perf_counter() - t - tb, 1)
    (OUT / "grid.json").write_text(json.dumps(dict(g.meta, path=str(path), shape=g.shape), indent=1), encoding="utf-8")
    print(f"grid build {tb:.1f} s, saved {path} ({path.stat().st_size / 1e6:.0f} MB) in {g.meta['save_s']} s")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("up")
    p.add_argument("--hfov", type=float, default=90.0)
    p = sub.add_parser("grid")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    return {"up": cmd_up, "grid": cmd_grid}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
