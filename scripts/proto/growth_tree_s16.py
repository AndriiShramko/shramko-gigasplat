"""S16 commands (docs/wip/growth-tree-s16.md) on top of ``gigasplat.plan.tree_plan``. PROTOTYPE.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree_s16.py <cmd>

``up``    E1: ground plane, true up, frame_fix, the check_up gate before / after; work/tree/up.json and the picture
          work/tree/show/s16_up.png (side slices before / after, level renders before / after, the photo).
``grid``  E2: the occupancy grid of the PLY in the corrected frame, cached as work/tree/grid_<key>.npz (with the
          walkable ground and the reachable cells, grid format 2).
``plan``  P4: thin CLI on ``tree_plan.plan``: tree.json v3, points.npz and coverage.npz in the corrected frame under
          work/tree_s16 (default) or work/tree_s16_<schedule> (``--fov-schedule 120:*`` -> work/tree_s16_120); exit 2
          when the up-axis gate fails. ``growth_tree.py plan`` dispatches here.
``show``  P5: s16_top.png (nodes, branches, levels), s16_side.png (side slice, nodes over their walkable ground),
          s16_coverage.png (reachable surface seen / unseen) under <out>/show.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree as gt  # noqa: E402
from gigasplat.blender.axes import matrix_from_blender, matrix_to_blender, to_blender  # noqa: E402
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
    old = json.loads((OUT / "grid.json").read_text(encoding="utf-8")) if (OUT / "grid.json").exists() else {}
    if not args.force and old.get("ply_sha1") == h and Path(old.get("path", "")).exists():
        # stage 4: same PLY, older format or params: keep the raster and distance field, redo walk / reach / lattice
        t = time.perf_counter()
        g = tp.load_grid(old["path"])
        g.meta.pop("up_check", None)
        g.meta["key"] = key
        tp.finish_grid(g, log=lambda s: print(s, flush=True))
        tb = time.perf_counter() - t
        g.meta["upgrade_s"] = round(tb, 1)
        tp.save_grid(g, path)
        (OUT / "grid.json").write_text(json.dumps(dict(g.meta, path=str(path), shape=g.shape), indent=1),
                                       encoding="utf-8")
        print(f"upgraded {old['path']} -> {path} (format {tp.GRID_FORMAT}) in {tb:.1f} s")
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
    print(f"check_up on the grid (in build_grid): ok {g.meta['up_check']['ok']}, {g.meta['up_check']['problems']}",
          flush=True)
    g.meta["build_s"] = round(tb, 1)
    t = time.perf_counter()
    tp.save_grid(g, path)
    g.meta["save_s"] = round(time.perf_counter() - t, 1)
    (OUT / "grid.json").write_text(json.dumps(dict(g.meta, path=str(path), shape=g.shape), indent=1), encoding="utf-8")
    print(f"grid build {tb:.1f} s, saved {path} ({path.stat().st_size / 1e6:.0f} MB) in {g.meta['save_s']} s")
    return 0


# ------------------------------------------------------------------------------------------- P4: plan (thin CLI)
ROOT = gt.ROOT
PLAN_FLAGS = {"fov_schedule": str, "max_nodes": int, "max_views": int, "cam_height": float, "min_gain_cells": int,
              "target_coverage": float, "min_new": float, "min_new_cells": int, "min_overlap": float,
              "max_dist": float, "step_m": str, "jump_m": float, "growth": str, "ring_m": float, "node_gap": float,
              "cand_step": float, "tiers_up": int, "tiers_down": int, "tier_dz_up": float, "tier_dz_down": float,
              "tier_density_up": float, "tier_density_down": float,
              "render_w": int, "render_h": int}


def default_out(schedule=None):
    """work/tree_s16 for the default schedule, work/tree_s16_<schedule> (e.g. tree_s16_120 for '120:*') else."""
    if not schedule:
        return ROOT / "work" / "tree_s16"
    tag = "".join(ch if ch.isalnum() else "_" for ch in str(schedule)).strip("_")
    while "__" in tag:
        tag = tag.replace("__", "_")
    return ROOT / "work" / f"tree_s16_{tag}"


def load_plan_grid(path=None):
    """The cached grid: ``path``, else the one work/tree/grid.json names (``grid`` writes it)."""
    if not path:
        info = json.loads((OUT / "grid.json").read_text(encoding="utf-8"))
        if info.get("format") != tp.GRID_FORMAT:
            print(f"note: {info['path']} is grid format {info.get('format')}, current {tp.GRID_FORMAT}: plan() adds "
                  f"the walkable ground and reach in memory (run `growth_tree_s16.py grid` to cache them)")
        path = info["path"]
    g = tp.load_grid(path)
    g.meta["path"] = str(Path(path).resolve())
    return g


def photo_pose_corrected(pose, frame_fix):
    """pose.json (Y-up world W) -> the photo camera in the corrected frame: c2w = frame_fix @ to_blender(c2w_W).
    The pose's pitch is kept (re-levelled): the old frame was tilted 5.7 deg, the photo was level in it."""
    c2w = np.asarray(frame_fix, np.float64) @ matrix_to_blender(np.asarray(pose["c2w_world"], np.float64))
    f = -c2w[:3, 2]
    return {"position": c2w[:3, 3].tolist(), "heading": tp.heading_of(f), "pitch": float(pose.get("pitch", 0.0)),
            "hfov": float(pose["hfov"])}, c2w


def cmd_plan(args):
    """P4: tree.json v3 + points.npz + coverage.npz in the corrected frame; exit 2 when the up-axis gate fails."""
    out = Path(args.out) if getattr(args, "out", None) else default_out(getattr(args, "fov_schedule", None))
    out.mkdir(parents=True, exist_ok=True)
    spath = Path(args.settings) if getattr(args, "settings", None) else out / "settings.json"
    S = json.loads(spath.read_text(encoding="utf-8")) if spath.exists() else {}
    for k in PLAN_FLAGS:
        v = getattr(args, k, None)
        if v is not None:
            S[k] = v
    S = tp.normalize_settings(S)
    t = time.perf_counter()
    grid = load_plan_grid(getattr(args, "grid", None))
    t_load = time.perf_counter() - t
    pose = json.loads(((out / "pose.json") if (out / "pose.json").exists() else OUT / "pose.json")
                      .read_text(encoding="utf-8"))
    fix = grid.meta.get("frame_fix", np.eye(4).tolist())
    ph, c2w = photo_pose_corrected(pose, fix)
    st = {}
    t = time.perf_counter()
    try:
        tree = tp.plan(grid, S, ph, state=st)
    except tp.UpAxisError as e:
        print(f"UP-AXIS GATE FAILED, nothing planned: {e}", flush=True)
        return 2
    except RuntimeError as e:
        if type(e).__name__ != "OrderError":
            raise
        print(f"ORDER CHECK FAILED: {e}", flush=True)
        return 3
    t_plan = time.perf_counter() - t
    tree["photo"] = {"file": pose.get("photo"), "matched": pose.get("matched"), "c2w": np.round(c2w, 7).tolist(),
                     "hfov": ph["hfov"], "pitch_relevelled": ph["pitch"]}
    tree["grid"] = {"path": str(grid.meta.get("path", "")), "key": grid.meta.get("key"), "shape": list(grid.shape),
                    "vox": grid.vox, "reachable_cells": grid.n_reach, "format": grid.meta.get("format")}
    tree["ply"] = str(Path(gt.PLY).resolve())  # the builder shows these splats; without it it has no scene
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "settings.json").write_text(json.dumps(S, indent=1), encoding="utf-8")
    np.savez_compressed(out / "coverage.npz", covered=np.flatnonzero(st["covered"]).astype(np.int32),
                        known=np.flatnonzero(st["known"]).astype(np.int32),
                        reach=np.flatnonzero(st["reach"]).astype(np.int32), cshape=np.array(grid.cshape),
                        cell=grid.cell, origin=grid.origin, vox=grid.vox)
    scene, _ = gt.load_scene()
    R = np.asarray(fix, np.float64)[:3, :3]
    sel = np.sort(np.random.default_rng(0).choice(len(scene.pos), size=min(900_000, len(scene.pos)), replace=False))
    np.savez_compressed(out / "points.npz", P=(current_points(scene)[sel] @ R.T.astype(np.float32)).astype(np.float32),
                        C=np.uint8(np.round(np.clip(0.5 + 0.28209479 * scene.f_dc[sel], 0, 1) * 255)),
                        frame=np.array("corrected (+Z up) = frame_fix @ S15 Blender frame"))
    n0 = tree["nodes"][0]
    print(f"grid load {t_load:.1f} s; plan {t_plan:.2f} s (summary plan_s {tree['summary']['plan_s']}); trunk "
          f"{np.round(n0['position'], 2).tolist()} moved {tree['trunk_moved_m']} m (xy {tree['trunk_moved_xy_m']} m): "
          f"{tree['trunk_note']}", flush=True)
    print(f"nodes {len(tree['nodes'])} (jumps {tree['summary']['jump_nodes']}), views {len(tree['views'])}, generated "
          f"{tree['n_generated']}, coverage {tree['coverage_total']} of {tree['reachable_cells']} trunk-joined "
          f"reachable cells ({tree['coverage_grid_reach']} of the grid's {grid.n_reach}), stop: {tree['stop_reason']}; "
          f"lattice {tree['lattice']}")
    for d, s in tree["summary"]["levels"].items():
        print(f"  L{d} fov {s['fov']}: nodes {s['nodes']}, views {s['views']}, generated {s['generated']}, skipped "
              f"{s['skipped']} {s['skip_reasons']}")
    if tree.get("wave") and tree["wave"].get("method") == "mould":   # S17
        w = tree["wave"]
        print(f"mould: bands {w['bands']} of {w['band_m']} m, stations per tier {w['nodes_per_tier']}, candidates "
              f"{w['candidates']}, budget cut {w['budget_cut']}")
        for b in w["band_stats"]:
            print(f"  band {b['band']}: stations {b['stations']}, views {b['views_cand']}, half known "
                  f"{b['gate_ok']}, chosen {b['chosen']}, spacing killed {b['spacing_killed']}")
    elif tree.get("wave"):
        w, oc = tree["wave"], tree["order_check"]
        print(f"wave: rings {w['rings']}, nodes per tier {w['nodes_per_tier']}, placed {w['placed_per_tier']}, "
              f"candidates {w['candidates']}, cut {w['cut']}, surface coverage {w['coverage_surface']}, field "
              f"{w['field']}")
        for r in w["ring_stats"]:
            print(f"  ring {r['ring']}: pool {r['pool']}, admissible {r['admissible']}, placed {r['placed']}, nodes "
                  f"{r['nodes']} {r['tiers']}, views {r['views']}, dropped {r['dropped']}")
        print(f"order check: ok {oc['ok']}, (a) {oc['a']['nodes_split']}, (b) {oc['b']['views_after_a_higher_ring_started']}"
              f", (c) {oc['c']['ring_gap_gt_1']} of {oc['c']['visible_close_pairs']} (max first-order gap "
              f"{oc['c']['max_first_order_gap']}), (d) {oc['d']['children_not_farther']}, (e) Spearman "
              f"{oc['e']['spearman']}; {oc['check_s']} s")
        cv = tree["curve"]
        for frac in (0.5, 0.8, 0.9):
            hit = next((v for v, c in cv if c >= frac), None)
            print(f"  views for coverage {frac}: {hit}")
    print(f"wrote {out / 'tree.json'}, points.npz, coverage.npz")
    return 0


def cmd_order(args):
    """S16d H6: check_order on <out>/tree.json; writes <out>/order_check.json; exit 1 when (a)-(d) fail."""
    from gigasplat.plan.tree_order import check_order
    out = Path(args.out) if args.out else default_out()
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    gpath = args.grid or (tree.get("grid") or {}).get("path") or None
    grid = load_plan_grid(gpath)
    rep = check_order(tree, grid)
    (out / "order_check.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"{out}: ok {rep['ok']}, spearman {rep['e']['spearman']} (ok {rep['spearman_ok']}); field {rep['field']}")
    for k in "abcde":
        print(f"  ({k}) {rep[k]}")
    for p in rep["problems"]:
        print("  PROBLEM", p)
    return 0 if rep["ok"] else 1


# ------------------------------------------------------------------------------------------------ P5: pictures
LEVEL_COLOURS = [(220, 30, 30), (240, 140, 0), (30, 150, 40), (30, 110, 230), (150, 60, 200), (0, 170, 170),
                 (200, 60, 140), (120, 120, 0)]


def level_colour(d):
    return LEVEL_COLOURS[d % len(LEVEL_COLOURS)]


class Map2:
    def __init__(self, lo, hi, width):
        self.lo, self.hi = np.asarray(lo, float), np.asarray(hi, float)
        self.s = width / (self.hi[0] - self.lo[0])
        self.size = (int(width), int(round((self.hi[1] - self.lo[1]) * self.s)))

    def __call__(self, a, b):
        return (a - self.lo[0]) * self.s, (self.hi[1] - b) * self.s


def splat_bg(mp, a, b, col, fade=0.45):
    w, h = mp.size
    u, v = mp(a, b)
    u, v = u.astype(int), v.astype(int)
    ok = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    pix = v[ok] * w + u[ok]
    cnt = np.bincount(pix, minlength=w * h)
    img = np.full((w * h, 3), 255.0)
    has = cnt > 0
    for ch in range(3):
        img[has, ch] = np.bincount(pix, weights=col[ok, ch].astype(float), minlength=w * h)[has] / cnt[has]
    img = img * (1 - fade) + 255 * fade
    return Image.fromarray(np.uint8(img.reshape(h, w, 3)))


def legend(dr, x, y, tree, f, max_rows=30):
    lv = list(tree["summary"]["levels"].items())
    for k, (d, s) in enumerate(lv[:max_rows]):
        c = level_colour(int(d))
        dr.ellipse([x, y + 24 * k + 4, x + 14, y + 24 * k + 18], fill=c)
        dr.text((x + 20, y + 24 * k), f"уровень {d}: {s['nodes']} узл., FOV {s['fov']:g}°, кадров {s['generated']}",
                fill=(20, 20, 20), font=f)
    if len(lv) > max_rows:                         # S16b: long trees overflowed the picture
        rest = lv[max_rows:]
        dr.text((x, y + 24 * max_rows), f"... ещё {len(rest)} уровн.: {sum(s['nodes'] for _, s in rest)} узл., "
                f"кадров {sum(s['generated'] for _, s in rest)}", fill=(20, 20, 20), font=f)
    steps = [n["step_m"] for n in tree["nodes"] if n.get("step_m")]
    if steps:
        yy = y + 24 * (min(len(lv), max_rows) + 2)
        hist = ", ".join(f"{s:g} м: {steps.count(s)}" for s in sorted(set(steps)))
        dr.text((x, yy), "шаги веток:", fill=(20, 20, 20), font=f)
        dr.text((x, yy + 22), hist, fill=(20, 20, 20), font=f)


def cmd_show(args):
    out = Path(args.out) if args.out else default_out()
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    z = np.load(out / "points.npz")
    Pp, Cp = z["P"], z["C"]
    cov = np.load(out / "coverage.npz")
    grid = load_plan_grid(getattr(args, "grid", None))
    if grid.walk is None:
        tp.finish_grid(grid, log=lambda s: None)
    nodes = tree["nodes"]
    N = np.array([n["position"] for n in nodes])
    idx = {n["id"]: i for i, n in enumerate(nodes)}
    lo = np.percentile(Pp[:, :2], 0.5, axis=0) - 2
    hi = np.percentile(Pp[:, :2], 99.5, axis=0) + 2
    lo, hi = np.minimum(lo, N[:, :2].min(0) - 3), np.maximum(hi, N[:, :2].max(0) + 3)
    f22, f16 = gt.font(22, True), gt.font(16)
    (out / "show").mkdir(parents=True, exist_ok=True)
    head = (f"узлов {len(nodes)}, кадров {tree['n_generated']}, покрытие {tree['coverage_total']:.3f}; "
            f"ствол сдвинут на {tree['trunk_moved_m']:.2f} м (по горизонтали {tree['trunk_moved_xy_m']:.2f} м)")
    # 1. top view: nodes, branches, level colours
    mp = Map2(lo, hi, 1100)
    order = np.argsort(Pp[:, 2])
    img = splat_bg(mp, Pp[order, 0], Pp[order, 1], Cp[order])
    canvas = Image.new("RGB", (img.size[0] + 330, img.size[1] + 70), (250, 250, 250))
    canvas.paste(img, (0, 70))
    dr = ImageDraw.Draw(canvas)
    dr.text((10, 8), "Вид сверху (исправленный кадр, +Z вверх): узлы, ветви, уровни", fill=(20, 20, 20), font=f22)
    dr.text((10, 38), head, fill=(20, 20, 20), font=f16)
    for n in nodes:
        if n["parent"] is not None:
            a, b = N[idx[n["parent"]]], N[idx[n["id"]]]
            (ua, va), (ub, vb) = mp(a[0], a[1]), mp(b[0], b[1])
            dr.line([(ua, va + 70), (ub, vb + 70)], fill=(40, 40, 40), width=2)
    for n, p in zip(nodes, N):
        u, v = mp(p[0], p[1])
        r = 9 if n["depth"] == 0 else 5
        dr.ellipse([u - r, v + 70 - r, u + r, v + 70 + r], fill=level_colour(n["depth"]), outline=(0, 0, 0))
    ph = tree.get("photo_position")
    if ph:
        u, v = mp(ph[0], ph[1])
        dr.line([(u - 8, v + 62), (u + 8, v + 78)], fill=(0, 0, 0), width=2)
        dr.line([(u - 8, v + 78), (u + 8, v + 62)], fill=(0, 0, 0), width=2)
        dr.text((u + 10, v + 56), "фото xy", fill=(0, 0, 0), font=f16)
    sb = 10.0 * mp.s
    dr.line([(20, canvas.size[1] - 20), (20 + sb, canvas.size[1] - 20)], fill=(0, 0, 0), width=3)
    dr.text((20, canvas.size[1] - 44), "10 м", fill=(0, 0, 0), font=f16)
    legend(dr, img.size[0] + 10, 80, tree, f16)
    canvas.save(out / "show" / "s16_top.png")
    # 2. side slice through the trunk along x, nodes above their walkable ground
    y0, slab = N[0, 1], 1.5
    m = np.abs(Pp[:, 1] - y0) < slab
    wz = grid.walk_at(N)
    zlo = float(min(np.nanmin(wz) - 3, np.percentile(Pp[m, 2], 1)))
    zhi = float(max(N[:, 2].max() + 6, np.percentile(Pp[m, 2], 99)))
    xs = np.linspace(lo[0], hi[0], 900)
    gline = grid.walk_at(np.c_[xs, np.full(len(xs), y0), np.zeros(len(xs))])
    W = 1400
    sc = W / (hi[0] - lo[0])
    Hs = int((zhi - zlo) * sc)
    if Hs > 900:
        sc_z = 900 / (zhi - zlo)
        Hs = 900
    else:
        sc_z = sc
    pu = lambda x: (x - lo[0]) * sc                                  # noqa: E731
    pv = lambda zz: (zhi - zz) * sc_z                                 # noqa: E731
    u, v = pu(Pp[m, 0]).astype(int), pv(Pp[m, 2]).astype(int)
    ok = (u >= 0) & (u < W) & (v >= 0) & (v < Hs)
    bg = np.full((Hs * W, 3), 255.0)
    pix = v[ok] * W + u[ok]
    cnt = np.bincount(pix, minlength=W * Hs)
    has = cnt > 0
    for ch in range(3):
        bg[has, ch] = np.bincount(pix, weights=Cp[m][ok, ch].astype(float), minlength=W * Hs)[has] / cnt[has]
    bg = bg * 0.6 + 255 * 0.4
    top = 90
    canvas = Image.new("RGB", (W + 20, Hs + top + 40), (250, 250, 250))
    canvas.paste(Image.fromarray(np.uint8(bg.reshape(Hs, W, 3))), (10, top))
    dr = ImageDraw.Draw(canvas)
    dr.text((10, 8), f"Срез сбоку |y - y ствола| < {slab:g} м (исправленный кадр); зелёное = проходимая земля; у "
            f"каждого узла палочка до его земли", fill=(20, 20, 20), font=f22)
    dr.text((10, 40), head + f"; высота над землёй {min(n['height_above_ground'] for n in nodes):.2f}.."
            f"{max(n['height_above_ground'] for n in nodes):.2f} м", fill=(20, 20, 20), font=f16)
    dr.text((10, 62), "закрашенные узлы в срезе, полые — вне его (спроецированы)", fill=(90, 90, 90), font=f16)
    pts = [(10 + pu(x), top + pv(zz)) for x, zz in zip(xs, gline) if np.isfinite(zz)]
    for a, b in zip(pts[:-1], pts[1:]):
        if abs(a[1] - b[1]) < 40:
            dr.line([a, b], fill=(30, 160, 30), width=3)
    for n, p, g in zip(nodes, N, wz):
        x, y = 10 + pu(p[0]), top + pv(p[2])
        c = level_colour(n["depth"])
        if np.isfinite(g):
            dr.line([(x, y), (x, top + pv(g))], fill=c, width=1)
            dr.line([(x - 4, top + pv(g)), (x + 4, top + pv(g))], fill=(30, 160, 30), width=2)
        r = 7 if n["depth"] == 0 else 4
        inside = abs(p[1] - y0) < slab
        dr.ellipse([x - r, y - r, x + r, y + r], fill=c if inside else None, outline=c, width=2)
    for zz in range(int(math.ceil(zlo / 5) * 5), int(zhi) + 1, 5):
        dr.text((12, top + pv(zz) - 9), f"z {zz:+d} м", fill=(120, 120, 120), font=f16)
    canvas.save(out / "show" / "s16_side.png")
    # 3. coverage map: reachable surface cells seen vs unseen, top-down per cell column
    cs = tuple(int(s) for s in cov["cshape"])
    reach = np.zeros(int(np.prod(cs)), bool)
    reach[cov["reach"]] = True
    seen = np.zeros_like(reach)
    seen[cov["covered"]] = True
    nr = reach.reshape(cs).sum(2)
    ns = (seen & reach).reshape(cs).sum(2)
    share = np.where(nr > 0, ns / np.maximum(nr, 1), np.nan)
    cellm = float(cov["cell"]) * float(cov["vox"])
    o = np.asarray(cov["origin"], float)
    mp = Map2(lo, hi, 1100)
    w, h = mp.size
    uu, vv = np.meshgrid(np.arange(w), np.arange(h))
    X = lo[0] + (uu + 0.5) / mp.s
    Y = hi[1] - (vv + 0.5) / mp.s
    ci = np.floor((X - o[0]) / cellm).astype(int)
    cj = np.floor((Y - o[1]) / cellm).astype(int)
    okc = (ci >= 0) & (ci < cs[0]) & (cj >= 0) & (cj < cs[1])
    sh = np.full((h, w), np.nan)
    sh[okc] = share[ci[okc], cj[okc]]
    rgb = np.full((h, w, 3), 235.0)
    f = np.isfinite(sh)
    rgb[f] = (1 - sh[f, None]) * np.array([220.0, 40, 40]) + sh[f, None] * np.array([40.0, 170, 60])
    canvas = Image.new("RGB", (w + 330, h + 70), (250, 250, 250))
    canvas.paste(Image.fromarray(np.uint8(rgb)), (0, 70))
    dr = ImageDraw.Draw(canvas)
    dr.text((10, 8), "Покрытие: доля видимых ячеек поверхности в колонке (зелёный = увидено, красный = нет)",
            fill=(20, 20, 20), font=f22)
    dr.text((10, 38), f"достижимых ячеек {int(reach.sum())}, увидено {int((seen & reach).sum())} "
            f"({tree['coverage_total']:.3f}); остановка: {tree['stop_reason']}", fill=(20, 20, 20), font=f16)
    for n, p in zip(nodes, N):
        u, v = mp(p[0], p[1])
        r = 6 if n["depth"] == 0 else 3
        dr.ellipse([u - r, v + 70 - r, u + r, v + 70 + r], fill=(0, 0, 0))
    dr.text((w + 10, 80), "серый: нет достижимой поверхности", fill=(90, 90, 90), font=f16)
    dr.text((w + 10, 104), "чёрные точки: узлы", fill=(20, 20, 20), font=f16)
    canvas.save(out / "show" / "s16_coverage.png")
    print(f"wrote {out / 'show'}: s16_top.png, s16_side.png, s16_coverage.png")
    return 0


CREDITS_PER_VIEW = 40


def cmd_curve(args):
    """S16b F2: coverage against generated views for several plans on one chart; credits (40 per view) on the top
    axis; dots and values at 40, 80 and 120 views; a dashed line at the budget."""
    runs = []
    for spec in args.runs:
        label, _, d = spec.partition("=")
        tree = json.loads((Path(d) / "tree.json").read_text(encoding="utf-8"))
        runs.append((label, tree))
    W, H, L, R, T, B = 1300, 760, 110, 60, 130, 90
    xmax = max(t["curve"][-1][0] for _, t in runs if t.get("curve"))
    xmax = int(math.ceil(max(xmax, args.budget) / 50.0) * 50)
    ymax = max(c for _, t in runs for _, c in t.get("curve", [[0, 0]]))
    ymax = math.ceil(ymax * 1.1 / 0.05) * 0.05
    px = lambda v: L + (W - L - R) * v / xmax                          # noqa: E731
    py = lambda c: H - B - (H - T - B) * c / ymax                      # noqa: E731
    im = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    f22, f16 = gt.font(22, True), gt.font(16)
    dr.text((L, 12), "Покрытие сцены от числа сгенерированных кадров (жадный порядок, план S16b)", fill=(20, 20, 20),
            font=f22)
    dr.text((L, 42), f"покрытие = доля достижимых ячеек поверхности, увиденных на <= 20 м при угле < 75°; "
            f"кредиты ~{CREDITS_PER_VIEW} за кадр", fill=(60, 60, 60), font=f16)
    for k in range(0, xmax + 1, 50):                                   # x grid, bottom = views, top = credits
        x = px(k)
        dr.line([(x, T), (x, H - B)], fill=(230, 230, 230))
        dr.text((x - 12, H - B + 8), str(k), fill=(40, 40, 40), font=f16)
        dr.text((x - 22, T - 26), f"{k * CREDITS_PER_VIEW / 1000:g}k", fill=(120, 60, 0), font=f16)
    c = 0.0
    while c <= ymax + 1e-9:
        y = py(c)
        dr.line([(L, y), (W - R, y)], fill=(230, 230, 230))
        dr.text((L - 52, y - 9), f"{c:.2f}", fill=(40, 40, 40), font=f16)
        c += 0.05
    dr.rectangle([L, T, W - R, H - B], outline=(0, 0, 0))
    dr.text(((L + W - R) / 2 - 120, H - B + 34), "сгенерированные кадры (камеры)", fill=(20, 20, 20), font=f16)
    dr.text(((L + W - R) / 2 - 120, T - 52), f"кредиты, тыс. (~{CREDITS_PER_VIEW} за кадр)", fill=(120, 60, 0),
            font=f16)
    dr.text((8, T - 26), "покрытие", fill=(20, 20, 20), font=f16)
    if args.budget:
        xb = px(args.budget)
        for y0 in range(T, H - B, 12):
            dr.line([(xb, y0), (xb, min(y0 + 6, H - B))], fill=(120, 120, 120), width=2)
        dr.text((xb + 6, H - B - 24), f"бюджет {args.budget}", fill=(90, 90, 90), font=f16)
    cols = [(30, 90, 220), (230, 120, 0), (30, 150, 60), (180, 40, 160)]
    for k, (label, t) in enumerate(runs):
        col = cols[k % len(cols)]
        pts = [(px(0), py(0))] + [(px(v), py(cv)) for v, cv in t["curve"]]
        dr.line(pts, fill=col, width=3)
        at = {v: cv for v, cv in t["curve"]}
        for j, v in enumerate((40, 80, 120)):
            if v in at:
                x, y = px(v), py(at[v])
                dr.ellipse([x - 5, y - 5, x + 5, y + 5], fill=col)
                dr.text((x + 6, y + (8 if k else -26)), f"{at[v]:.3f}", fill=col, font=f16)
        last = t["curve"][-1]
        dr.text((L + 16, T + 12 + 26 * k), f"{label}: {last[0]} кадров -> {last[1]:.3f}, узлов {len(t['nodes'])}; "
                f"стоп: {t['stop_reason'][:70]}", fill=col, font=f16)
    Path(args.png).parent.mkdir(parents=True, exist_ok=True)
    im.save(args.png)
    print(f"wrote {args.png}")
    return 0


def add_plan_args(p):
    p.add_argument("--settings", help="settings.json (default <out>/settings.json if it exists)")
    p.add_argument("--grid", help="grid npz (default: the one work/tree/grid.json names)")
    p.add_argument("--out", help="default work/tree_s16, or work/tree_s16_<schedule> with --fov-schedule")
    for k, typ in PLAN_FLAGS.items():
        p.add_argument("--" + k.replace("_", "-"), dest=k, type=typ)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("up")
    p.add_argument("--hfov", type=float, default=90.0)
    p = sub.add_parser("grid")
    p.add_argument("--force", action="store_true")
    add_plan_args(sub.add_parser("plan"))
    p = sub.add_parser("show")
    p.add_argument("--out")
    p.add_argument("--grid")
    p = sub.add_parser("curve")
    p.add_argument("runs", nargs="+", help="label=plan_dir (tree.json with 'curve')")
    p.add_argument("--png", default=str(ROOT / "work" / "tree_s16" / "show" / "s16_curve.png"))
    p.add_argument("--budget", type=int, default=120)
    p = sub.add_parser("order")
    p.add_argument("--out")
    p.add_argument("--grid")
    a = ap.parse_args(argv)
    return {"up": cmd_up, "grid": cmd_grid, "plan": cmd_plan, "show": cmd_show, "curve": cmd_curve,
            "order": cmd_order}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
