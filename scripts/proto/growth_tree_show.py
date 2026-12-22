"""Growth tree in Blender (lane growth-tree-blend): a synthetic tree.json v1, the contract validator, and tree.blend with
the order slider «Шаг генерации», opened in the Studio window.

    python scripts/proto/growth_tree_show.py synth --out work/tree_synth [--points 200000]
    python scripts/proto/growth_tree_show.py validate --tree work/tree_synth/tree.json
    python scripts/proto/growth_tree_show.py blend --tree work/tree_synth/tree.json [--open]

The contract is "tree.json contract v1" in docs/wip/growth-tree.md: everything here is built from tree.json and
points.npz only. ``blend`` validates first, then runs ``growth_tree_blend.py`` inside Blender (headless, memory guard
3 GB, stop below 2 GB free) and writes ``<tree dir>/tree.blend``. ``--open`` opens it in this worktree's Studio window
(``work/studio_tree``, never another lane's window), takes full-window shots at step 1, mid and N into
``<tree dir>/show/t5_blender_{step1,mid,all}.png`` and leaves the window at mid.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import re
import sys
import time

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MAX_POINTS = 900_000  # contract v1: points.npz holds at most 900k points (the Studio window's budget)
DIR_RE = re.compile(r"^(F|R|L|U|D|B)(\d*)$")
DIR2_RE = re.compile(r"^[A-Z][A-Za-z0-9_+-]*$")  # v2: rows above and below the ring get longer names (U1R2)
STUDIO_WORK = ROOT / "work" / "studio_tree"  # the one Studio window of this tool (bridge pointer inside)
MEM_LIMIT_GB, MIN_FREE_GB = 3, 2
# Material Preview (EEVEE) needs far more memory than Solid: 900k points as triangles crashed the 3 GB window on
# 21.12.2026 (C++ exception while loading). The tree is the subject; the scene points are context.
STUDIO_POINTS = 300_000
SHOTS = (("step1", "t5_blender_step1.png"), ("mid", "t5_blender_mid.png"), ("all", "t5_blender_all.png"))


def turbo(t):
    """Google's turbo colormap (polynomial fit), t in 0..1 -> (r, g, b) 0..1."""
    x = min(max(float(t), 0.0), 1.0)
    r = 0.13572138 + x * (4.61539260 + x * (-42.66032258 + x * (132.13108234 + x * (-152.94239396 + x * 59.28637943))))
    g = 0.09140261 + x * (2.19418839 + x * (4.84296658 + x * (-14.18503333 + x * (4.27729857 + x * 2.82956604))))
    b = 0.10667330 + x * (12.64194608 + x * (-60.58204836 + x * (110.36276771 + x * (-89.90310912 + x * 27.34824973))))
    return tuple(min(max(c, 0.0), 1.0) for c in (r, g, b))


def order_rgb(order, n):
    return turbo(0.0 if n <= 1 else (order - 1) / (n - 1))


# --------------------------------------------------------------------------------------------- contract v1
def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _vec(x, n):
    return isinstance(x, list) and len(x) == n and all(_num(c) for c in x)


def validate(tree, root=None, allow_missing_images=False) -> list[str]:
    """Every way ``tree`` breaks contract v1 or v2, as messages (empty = valid). ``root`` (the folder of tree.json)
    also checks the files: points.npz (P float (n, 3), C uint8 (n, 3), 0 < n <= 900k) and every generated view's
    image (``allow_missing_images``: a planned tree before ``render``). v2 (docs/wip/growth-tree-360.md) adds
    ``settings``, a node's ``level``/``fov_h_deg``/``coverage`` and a view's ``level``/``yaw_deg``/``pitch_deg``/
    ``skip_reason``/``covers``."""
    errs: list[str] = []
    if not isinstance(tree, dict):
        return ["tree.json is not a JSON object"]
    version = tree.get("version")
    if version not in (1, 2, 3) or isinstance(version, bool):
        errs.append(f"version is {version!r}, contract v1/v2/v3 expects 1, 2 or 3")
    v3 = version == 3  # S16 planner (tree_plan.plan): v2 fields in the corrected frame + up, frame_fix, photo {...}
    req = (() if v3 else (("ply", str), ("photo", str))) + (("points", str), ("n_generated", int), ("nodes", list),
                                                            ("views", list))
    for key, typ in req + ((("settings", dict),) if version in (2, 3) else ()):
        if not isinstance(tree.get(key), typ) or isinstance(tree.get(key), bool):
            errs.append(f"key {key!r} is missing or not {typ.__name__}")
    if v3:
        if not _vec(tree.get("up"), 3):
            errs.append("v3: up is not 3 numbers")
        ff = tree.get("frame_fix")
        if not (isinstance(ff, list) and len(ff) == 4 and all(_vec(r, 4) for r in ff)):
            errs.append("v3: frame_fix is not 4x4 numbers")
        elif not np.allclose(np.asarray(ff, float)[:3, :3].T @ np.asarray(ff, float)[:3, :3], np.eye(3), atol=1e-3):
            errs.append("v3: frame_fix is not a rotation")
        if tree.get("ply") is not None and not isinstance(tree.get("ply"), str):
            errs.append("v3: ply is not a path")
    if errs:
        return errs
    v2 = version in (2, 3)
    nodes: dict = {}
    for i, n in enumerate(tree["nodes"]):
        nid = n.get("id") if isinstance(n, dict) else None
        if not isinstance(nid, str) or not nid:
            errs.append(f"nodes[{i}]: no string id")
            continue
        if nid in nodes:
            errs.append(f"node {nid}: duplicate id")
        nodes[nid] = n
        for key in ("position", "forward"):
            if not _vec(n.get(key), 3):
                errs.append(f"node {nid}: {key} is not 3 numbers")
        if _vec(n.get("forward"), 3) and np.linalg.norm(n["forward"]) < 1e-6:
            errs.append(f"node {nid}: forward is zero")
        if not isinstance(n.get("depth"), int) or isinstance(n.get("depth"), bool) or n["depth"] < 0:
            errs.append(f"node {nid}: depth is not an integer >= 0")
        if v2:
            if n.get("level") != n.get("depth") or isinstance(n.get("level"), bool):
                errs.append(f"node {nid}: level {n.get('level')!r} is not its depth")
            if not _num(n.get("fov_h_deg")) or not 0.0 < n["fov_h_deg"] < 180.0:
                errs.append(f"node {nid}: fov_h_deg is not in (0, 180)")
            if not _num(n.get("coverage")) or not 0.0 <= n["coverage"] <= 1.0:
                errs.append(f"node {nid}: coverage is not a number in 0..1")
    roots = [k for k, n in nodes.items() if n.get("parent") is None]
    if len(roots) != 1:
        errs.append(f"{len(roots)} root nodes (parent null), expected exactly 1")
    views: dict = {}
    orders = []
    for i, v in enumerate(tree["views"]):
        vid = v.get("id") if isinstance(v, dict) else None
        if not isinstance(vid, str) or not vid:
            errs.append(f"views[{i}]: no string id")
            continue
        if vid in views:
            errs.append(f"view {vid}: duplicate id")
        views[vid] = v
        if v.get("node") not in nodes:
            errs.append(f"view {vid}: node {v.get('node')!r} is not in nodes")
        if not isinstance(v.get("dir"), str) or not (DIR2_RE if v2 else DIR_RE).match(v["dir"]):
            errs.append(f"view {vid}: dir {v.get('dir')!r} is not F/R/L/U/D/B with an optional number")
        if v2:
            if not isinstance(v.get("level"), int) or isinstance(v.get("level"), bool) or v["level"] < 0:
                errs.append(f"view {vid}: level is not an integer >= 0")
            if not _num(v.get("yaw_deg")) or not -360.0 <= v["yaw_deg"] <= 360.0:
                errs.append(f"view {vid}: yaw_deg is not a number in -360..360")
            if not _num(v.get("pitch_deg")) or not -90.0 <= v["pitch_deg"] <= 90.0:
                errs.append(f"view {vid}: pitch_deg is not a number in -90..90")
            if not _num(v.get("covers")) or not 0.0 <= v["covers"] <= 1.0:
                errs.append(f"view {vid}: covers is not a number in 0..1")
            sr = v.get("skip_reason")
            if not (sr is None or (isinstance(sr, str) and sr)) or (sr is not None) != (v.get("skipped") is True):
                errs.append(f"view {vid}: skip_reason {sr!r} must be a text exactly when the view is skipped")
        sk, order, image = v.get("skipped"), v.get("order"), v.get("image")
        if not isinstance(sk, bool):
            errs.append(f"view {vid}: skipped is not a bool")
        elif sk:
            if order is not None or image is not None:
                errs.append(f"view {vid}: skipped, so order and image must be null")
        else:
            if not isinstance(order, int) or isinstance(order, bool) or order < 1:
                errs.append(f"view {vid}: generated, so order must be an integer >= 1, got {order!r}")
            else:
                orders.append(order)
            if not isinstance(image, str) or not image:
                errs.append(f"view {vid}: generated, so image must be a path")
            elif root is not None and not allow_missing_images and not (pathlib.Path(root) / image).is_file():
                errs.append(f"view {vid}: image {image} does not exist")
        for key in ("known", "empty"):
            if not _num(v.get(key)) or not 0.0 <= v[key] <= 1.0:
                errs.append(f"view {vid}: {key} is not a number in 0..1")
        fov = v.get("fov_h_deg")  # H7: per view; the node's when the view has none
        if fov is None:
            fov = next((n.get("fov_h_deg") for n in tree.get("nodes", []) if n.get("id") == v.get("node")), None)
        if not _num(fov) or not 0.0 < fov < 180.0:
            errs.append(f"view {vid}: fov_h_deg is not in (0, 180)")
        for key in ("w", "h"):
            if not isinstance(v.get(key), int) or isinstance(v.get(key), bool) or v[key] < 1:
                errs.append(f"view {vid}: {key} is not a positive integer")
        c2w = v.get("c2w")
        if not (isinstance(c2w, list) and len(c2w) == 4 and all(_vec(r, 4) for r in c2w)):
            errs.append(f"view {vid}: c2w is not 4x4 numbers")
        else:
            M = np.asarray(c2w, float)
            R = M[:3, :3]
            if not np.allclose(M[3], [0, 0, 0, 1], atol=1e-6):
                errs.append(f"view {vid}: c2w last row is not 0 0 0 1")
            if not np.allclose(R.T @ R, np.eye(3), atol=1e-3) or np.linalg.det(R) < 0:
                errs.append(f"view {vid}: c2w rotation is not orthonormal and right-handed")
        if not _vec(v.get("color"), 3) or not all(0.0 <= c <= 1.0 for c in v["color"]):
            errs.append(f"view {vid}: color is not 3 numbers in 0..1")
    n_gen = len(orders)
    if sorted(orders) != list(range(1, n_gen + 1)):
        errs.append(f"generated orders are not exactly 1..{n_gen} (duplicates or gaps)")
    if tree["n_generated"] != n_gen:
        errs.append(f"n_generated is {tree['n_generated']}, but {n_gen} views are generated")
    first = [v for v in views.values() if v.get("order") == 1]
    if len(roots) == 1 and first and first[0].get("node") != roots[0]:
        errs.append(f"view #1 ({first[0].get('id')}) is not at the root node {roots[0]}")
    for nid, n in nodes.items():
        par = n.get("parent")
        if par is None:
            if n.get("depth") != 0 or n.get("via_view") is not None:
                errs.append(f"node {nid}: the root needs depth 0 and via_view null")
            continue
        if par not in nodes:
            errs.append(f"node {nid}: parent {par!r} is not in nodes")
            continue
        # S17+ viewer plans (``generations``): depth is the band, a station may stay in its parent's band or skip
        # bands outward (S19 mexica: N1 0 under N0 0, N96 8 under N89 6); it never goes inward
        band = bool(tree.get("generations"))
        if isinstance(n.get("depth"), int) and isinstance(nodes[par].get("depth"), int) and (
                n["depth"] < nodes[par]["depth"] if band else n["depth"] != nodes[par]["depth"] + 1):
            errs.append(f"node {nid}: depth {n['depth']} " + ("< parent depth" if band else "!= parent depth + 1"))
        via = views.get(n.get("via_view"))
        if via is None or via.get("node") != par:
            errs.append(f"node {nid}: via_view {n.get('via_view')!r} is not a view of the parent {par}")
    if root is not None:
        pts = pathlib.Path(root) / tree["points"]
        if not pts.is_file():
            errs.append(f"points file {tree['points']} does not exist")
        else:
            try:
                with np.load(pts) as z:
                    P, C = z["P"], z["C"]
                if P.ndim != 2 or P.shape[1] != 3 or not np.issubdtype(P.dtype, np.floating):
                    errs.append(f"points: P is {P.dtype} {P.shape}, expected float (n, 3)")
                if C.shape != P.shape or C.dtype != np.uint8:
                    errs.append(f"points: C is {C.dtype} {C.shape}, expected uint8 {P.shape}")
                if not 0 < len(P) <= MAX_POINTS:
                    errs.append(f"points: {len(P)} points, expected 1..{MAX_POINTS}")
            except Exception as e:  # noqa: BLE001 - any unreadable file is a contract error
                errs.append(f"points: cannot read {tree['points']}: {e}")
    return errs


def drop_cut_views(tree) -> int:
    """v3 wave plan (S16e): the view budget cuts whole nodes from ``nodes`` but leaves their views, all skipped and
    without an order, in ``views``. Those belong to no node of the tree: drop them (in place) and return how many.
    A generated view of a missing node stays and fails the contract check."""
    if not isinstance(tree, dict) or tree.get("version") != 3 or not isinstance(tree.get("views"), list):
        return 0
    ids = {n.get("id") for n in tree.get("nodes") or [] if isinstance(n, dict)}
    keep = [v for v in tree["views"] if not (isinstance(v, dict) and v.get("node") not in ids and v.get("skipped")
                                             and v.get("order") is None)]
    cut = len(tree["views"]) - len(keep)
    tree["views"] = keep
    return cut


def load_tree(path, allow_missing_images=False) -> dict:
    """tree.json after the contract check (skipped views of nodes the budget cut are dropped first, see
    ``drop_cut_views``); SystemExit listing every error otherwise."""
    path = pathlib.Path(path)
    tree = json.loads(path.read_text(encoding="utf-8"))
    drop_cut_views(tree)
    errs = validate(tree, path.parent, allow_missing_images)
    if errs:
        raise SystemExit(f"{path}: not a valid tree.json v1/v2/v3 ({len(errs)} errors):\n  " + "\n  ".join(errs[:40]))
    return tree


def is_v3(tree) -> bool:
    return tree.get("version") == 3


def ply_frame(tree) -> np.ndarray:
    """Tree frame of the PLY (``ply_to_tree_frame``) -> the tree's own frame: v3 is the planner's corrected frame
    (``frame_fix`` @ the S15 Blender frame), so its splats need ``frame_fix``; v1/v2 trees are in the S15 frame."""
    return np.asarray(tree["frame_fix"], float)[:3, :3] if is_v3(tree) else np.eye(3)


def find_grid(tree, tree_path) -> pathlib.Path | None:
    """The planner's occupancy grid of a v3 tree: ``tree["grid"]["path"]`` when written, else ``grid_<key>.npz`` in
    the tree's folder, in ``../tree`` beside it (the planner's work/tree) or in this worktree's work/tree."""
    g = tree.get("grid") or {}
    if g.get("path") and pathlib.Path(g["path"]).is_file():
        return pathlib.Path(g["path"])
    if not g.get("key"):
        return None
    root = pathlib.Path(tree_path).resolve().parent
    for d in (root, root.parent / "tree", ROOT / "work" / "tree"):
        p = d / f"grid_{g['key']}.npz"
        if p.is_file():
            return p
    return None


def grid_meta(path) -> dict:
    with np.load(path, allow_pickle=False) as z:
        return json.loads(str(z["meta"]))


def tree_ply(tree, tree_path) -> str | None:
    """The splat PLY of the tree: ``tree["ply"]`` (v1/v2, optional in v3), else the PLY its grid was built from."""
    if tree.get("ply"):
        return tree["ply"]
    g = find_grid(tree, tree_path)
    return grid_meta(g).get("ply") if g is not None else None


NODE_RADIUS = 0.3  # splats this close to a node: the node sits inside the scene


def node_check(tree, tree_path, R=None, grid=None, radius=NODE_RADIUS) -> dict:
    """Every node against the scene as it is shown (``R``: tree -> display). With the planner's occupancy grid (v3,
    corrected frame): the ground under the node (top of the first occupied voxel below it, and the walkable ground),
    whether the node's own voxel is occupied, its clearance. Always: splats of points.npz within ``radius``.
    Returns counts and the worst nodes."""
    root = pathlib.Path(tree_path).parent
    Rm = np.eye(3) if R is None else np.asarray(R, float)
    with np.load(root / tree["points"]) as z:
        P = z["P"].astype(np.float32) @ Rm.T.astype(np.float32)
    ids = [n["id"] for n in tree["nodes"]]
    N = np.asarray([n["position"] for n in tree["nodes"]], float) @ Rm.T
    near = np.array([int((((P - p.astype(np.float32)) ** 2).sum(1) < radius * radius).sum()) for p in N])
    out = dict(nodes=len(N), radius_m=radius, points=len(P), splats_near_zero=int((near == 0).sum()),
               splats_near_max=int(near.max()), splats_near_max_node=ids[int(near.argmax())])
    if grid is not None:
        gb = grid.ground_below(N)
        hag = N[:, 2] - gb
        occ = grid.occupied(N)
        clr = grid.clearance(N)
        out.update(grid=True, above_ground=int(np.sum(np.isfinite(hag) & (hag > 0))), no_ground_under=int(
            np.sum(~np.isfinite(gb))), height_min_m=round(float(np.nanmin(hag)), 3), height_max_m=round(float(
                np.nanmax(hag)), 3), inside_occupied=int(occ.sum()), clearance_min_m=round(float(clr.min()), 3))
        if grid.walk is not None:
            wa = N[:, 2] - grid.walk_at(N)
            out.update(above_walkable=int(np.sum(np.isfinite(wa) & (wa > 0))),
                       walk_height_min_m=round(float(np.nanmin(wa)), 3))
        out["no_ground_or_inside"] = [ids[i] for i in np.flatnonzero(~(np.isfinite(hag) & (hag > 0)) | occ)][:10]
    return out


def skip_label(v) -> str:
    """Label of a skipped view: «уже известно 93 %», «пусто (небо)» or (S16) «ничего нового» (v2/v3
    ``skip_reason``; v1: its ``known``)."""
    sr = v.get("skip_reason") or ""
    if sr == "copy":  # S22 Z14 3: dropped by the export copy check (S22b: show_sh1.copy_notes says against what)
        return f"отброшен: {v.get('copy_note') or 'копия'}"
    m = re.search(r"(\d+)\s*%", sr)
    if "empty" in sr or "sky" in sr:
        return "пусто (небо)"
    if "nothing new" in sr:
        return "ничего нового"
    return f"уже известно {m.group(1) if m else round(100 * float(v.get('known', 0.0)))} %"


def skip_steps(tree) -> dict:
    """Slider step at which each skipped view appears: the order of its node's next generated view (tree.json lists
    a node's views in its planned order); after the node's last picture: that last picture; a node with no picture:
    the picture it grew from."""
    views, nodes = tree["views"], {n["id"]: n for n in tree["nodes"]}
    by_node: dict = {}
    for v in views:
        by_node.setdefault(v["node"], []).append(v)
    orders = {v["id"]: v["order"] for v in views if not v["skipped"]}
    out = {}
    for nid, vs in by_node.items():
        gen = [v["order"] for v in vs if not v["skipped"]]
        for i, v in enumerate(vs):
            if not v["skipped"]:
                continue
            nxt = next((w["order"] for w in vs[i + 1:] if not w["skipped"]), None)
            if nxt is None:
                nxt = max(gen) if gen else orders.get(nodes[nid].get("via_view"), 1)
            out[v["id"]] = int(nxt)
    return out


# --------------------------------------------------------------------------------------------- synthetic tree
def look_dir(yaw_deg, pitch_deg):
    """Blender frame, Z up: yaw 0 looks along +Y, positive yaw turns left (counter-clockwise seen from above)."""
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    return np.array([-math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p)])


def c2w_look(pos, d, up_hint=(0.0, 1.0, 0.0)):
    """Camera-to-world, Blender camera convention: looks along local -Z, +Y up, +X right. Straight up or down, the
    picture's top points along ``up_hint`` (the node's forward)."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    x = np.cross(d, [0.0, 0.0, 1.0])
    if np.linalg.norm(x) < 1e-6:
        x = np.cross(d, np.asarray(up_hint, float))
    x /= np.linalg.norm(x)
    y = np.cross(x, d)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x, y, -d, pos
    return M


def yaw_of(f):
    return math.degrees(math.atan2(-f[0], f[1]))


def dir_ru(d):
    """Where the view looks, in words («смотрит вниз, назад»), as on the Blender label (tree_nav.look_ru)."""
    from gigasplat.studio.tree_nav import look_ru

    return look_ru(d)


def _font(size):
    from PIL import ImageFont

    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def card(path, order, vid, d, known, rgb, w, h):
    """A coloured card standing in for a generated picture: number, node-dir, known share."""
    from PIL import Image, ImageDraw

    c = np.asarray(rgb, float) * 255
    yy, xx = np.mgrid[0:h, 0:w]
    shade = 0.75 + 0.25 * ((xx / w + yy / h) / 2)
    stripes = ((xx + yy) // 40) % 2 * 0.08
    im = np.clip(c[None, None, :] * (shade - stripes)[..., None], 0, 255).astype(np.uint8)
    img = Image.fromarray(im, "RGB")
    dr = ImageDraw.Draw(img)
    ink = (0, 0, 0) if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 140 else (255, 255, 255)
    dr.rectangle([4, 4, w - 5, h - 5], outline=ink, width=4)
    big, small = _font(int(h * 0.45)), _font(int(h * 0.11))
    dr.text((w / 2, h * 0.42), f"#{order}", fill=ink, font=big, anchor="mm")
    dr.text((w / 2, h * 0.75), f"{vid} · {dir_ru(d)}", fill=ink, font=small, anchor="mm")
    dr.text((w / 2, h * 0.88), "фото" if order == 1 else f"известно {round(100 * known)} %", fill=ink, font=small,
            anchor="mm")
    img.save(path)


def synth_points(n, rng):
    """A box-shaped room around the tree (floor and four walls, no ceiling) as a coloured cloud."""
    lo, hi = np.array([-7.0, -4.0, -1.6]), np.array([7.0, 10.0, 2.4])
    size = hi - lo
    areas = np.array([size[0] * size[1], size[0] * size[2], size[0] * size[2], size[1] * size[2], size[1] * size[2]])
    k = rng.choice(5, size=n, p=areas / areas.sum())
    P = lo + rng.random((n, 3)) * size
    P[k == 0, 2] = lo[2]
    P[k == 1, 1], P[k == 2, 1] = lo[1], hi[1]
    P[k == 3, 0], P[k == 4, 0] = lo[0], hi[0]
    base = np.array([[150, 140, 120], [180, 90, 80], [90, 150, 110], [90, 110, 180], [170, 150, 80]], float)
    tile = ((np.floor(P[:, 0]) + np.floor(P[:, 1]) + np.floor(P[:, 2])) % 2)[:, None]
    height = ((P[:, 2] - lo[2]) / size[2])[:, None]
    C = base[k] * (0.75 + 0.2 * tile) * (1.0 - 0.35 * height) + rng.normal(0, 8, (n, 3))
    return P.astype(np.float32), np.clip(C, 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------------------------- D1 layout, settings
DEFAULT_SETTINGS = {"fov_schedule": [["photo", 1], [90, 1], [120, None]], "overlap": 0.5, "row_overlap": 0.2,
                    "skip_known": 0.9, "max_depth": 3, "max_nodes": 15, "max_views": 160, "render_w": 480,
                    "render_h": 270}
PHOTO_FOV = 60.0  # the synthetic photo's FOV
def load_settings(path=None) -> dict:
    """``DEFAULT_SETTINGS`` updated from ``path`` (settings.json) when it exists."""
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    if path and pathlib.Path(path).is_file():
        s.update(json.loads(pathlib.Path(path).read_text(encoding="utf-8")))
    return s


def fov_for_level(schedule, level, photo_fov=PHOTO_FOV) -> float:
    """D4: the schedule [(fov|"photo", count|None)], the last entry holds for all deeper levels."""
    left = level
    for fov, count in schedule:
        if count is None or left < count:
            return photo_fov if fov == "photo" else float(fov)
        left -= count
    fov = schedule[-1][0]
    return photo_fov if fov == "photo" else float(fov)


def planner():
    """Worker A's planner module: D1 ``sphere_layout``, ``fib_sphere`` and ``in_view`` (the same layout as the real
    tree)."""
    import growth_tree_planner

    return growth_tree_planner


def view_names(layout) -> list[str]:
    """F, R1, L1 … B on the ring; U1F, U1R1 … on the rows above (D1F … below); U and D at the poles."""
    mags = sorted({round(abs(p), 3) for _, p in layout if 1e-6 < abs(p) < 89.99})
    rows: dict = {}
    for y, p in layout:
        rows.setdefault(round(p, 3), set()).add(round(abs(((y + 180.0) % 360.0) - 180.0), 3))
    names: list[str] = []
    for y, p in layout:
        if abs(p) >= 89.99:
            nm = "U" if p > 0 else "D"
        else:
            tag = "" if abs(p) <= 1e-6 else ("U" if p > 0 else "D") + str(mags.index(round(abs(p), 3)) + 1)
            yy = ((y + 180.0) % 360.0) - 180.0
            side = sorted(rows[round(p, 3)] - {0.0, 180.0})
            if abs(yy) < 1e-3:
                nm = tag + "F"
            elif abs(abs(yy) - 180.0) < 1e-3:
                nm = tag + "B"
            else:
                nm = tag + ("R" if yy < 0 else "L") + str(side.index(round(abs(yy), 3)) + 1)
        k, base = 2, nm
        while nm in names:
            nm, k = f"{base}_{k}", k + 1
        names.append(nm)
    return names


# --------------------------------------------------------------------------------------------- synthetic tree v2
# (id, parent, ring view of the parent it walks along, step m); BFS order
SYNTH_NODES = [("N0", None, None, 0.0), ("N1", "N0", "F", 3.0), ("N2", "N0", "R1", 3.0), ("N3", "N1", "L1", 2.5)]


def synth_plan(out, settings=None, n_points=200_000, seed=0, log=print, pause_s=0.0) -> pathlib.Path:
    """The stub of ``growth_tree.py plan --settings``: ``out/tree.json`` contract v2 (full-sphere layout per node from
    the settings, skipped views kept with ``skip_reason``) and ``out/points.npz``; no pictures yet."""
    out = pathlib.Path(out)
    (out / "views").mkdir(parents=True, exist_ok=True)
    s = {**load_settings(), **settings} if isinstance(settings, dict) else load_settings(settings)
    rng = np.random.default_rng(seed)
    gp = planner()
    dirs = gp.fib_sphere(gp.FIB_N)
    nodes, views, look = [], [], {}
    for nid, parent, via_dir, step in SYNTH_NODES:
        if len(nodes) >= int(s["max_nodes"]):
            break
        if parent is None:
            pos, fwd, level, via = np.zeros(3), np.array([0.0, 1.0, 0.0]), 0, None
        else:
            par = next((n for n in nodes if n["id"] == parent), None)
            via = f"{parent}-{via_dir}"
            via_v = next((v for v in views if v["id"] == via), None)
            if par is None or via_v is None or via_v["skipped"] or par["level"] + 1 > int(s["max_depth"]):
                continue
            fwd, level = look[via], par["level"] + 1
            pos = np.asarray(par["position"]) + step * fwd
        fov = fov_for_level(s["fov_schedule"], level)
        lay = gp.sphere_layout(fov, s["overlap"], s["row_overlap"])
        log(f"plan: node {nid}, level {level}: {len(lay)} views at {fov:g} deg")
        cov = np.zeros(len(dirs), bool)
        yaw0 = yaw_of(fwd)
        for (yaw, pitch), name in zip(lay, view_names(lay)):
            vfov = PHOTO_FOV if not views else fov  # view 1 is the photo: its own FOV in every schedule
            vd = look_dir(yaw0 + yaw, pitch)
            rel = gp.in_view(dirs, yaw, pitch, vfov)
            covers = float((rel & ~cov).mean())
            cov |= rel
            if not views:
                known = 0.0
            elif level == 0:
                known = float(rng.uniform(0.2, 0.6))
            else:  # what the parent already saw: looking back along the walk
                known = float(np.clip(0.3 + 0.65 * max(float(np.dot(vd, -fwd)), 0.0) ** 1.5 + rng.uniform(-0.03, 0.03),
                                      0.0, 0.99))
            empty = 0.985 if pitch >= 89.99 and level >= 2 else float(rng.uniform(0.0, 0.1))
            reason = None
            if level > 0 and float(s["skip_known"]) < 1.0:  # D3: the trunk never skips; 1.0 generates everything
                if empty > 0.97:
                    reason = "empty (sky)"
                elif known > float(s["skip_known"]):
                    reason = f"known {round(100 * known)} %"
            if reason is None and sum(not v["skipped"] for v in views) >= int(s["max_views"]):
                reason = f"cap {s['max_views']} views"
            views.append({"id": f"{nid}-{name}", "node": nid, "dir": name, "level": level,
                          "yaw_deg": round(float(yaw), 3), "pitch_deg": round(float(pitch), 3),
                          "skipped": reason is not None, "skip_reason": reason, "fov_h_deg": vfov,
                          "w": int(s["render_w"]), "h": int(s["render_h"]),
                          "c2w": c2w_look(pos + 0.3 * vd, vd, up_hint=fwd).round(6).tolist(),
                          "known": round(known, 4), "empty": round(empty, 4), "covers": round(covers, 4)})
            look[f"{nid}-{name}"] = vd
        nodes.append({"id": nid, "parent": parent, "depth": level, "level": level, "via_view": via,
                      "position": np.asarray(pos).round(4).tolist(), "forward": fwd.round(6).tolist(),
                      "fov_h_deg": fov, "coverage": round(float(cov.mean()), 4)})
        if pause_s:
            time.sleep(pause_s)
    gen = [v for v in views if not v["skipped"]]
    n = len(gen)
    for i, v in enumerate(gen, 1):
        v.update(order=i, color=[round(c, 4) for c in order_rgb(i, n)], image=f"views/{i:03d}_{v['id']}.png")
    for v in views:
        if v["skipped"]:
            v.update(order=None, image=None, color=[0.55, 0.55, 0.55])
    if not (out / "points.npz").is_file():
        P, C = synth_points(n_points, rng)
        np.savez(out / "points.npz", P=P, C=C)
    tree = {"version": 2, "ply": "synthetic (growth_tree_show.py synth)", "photo": "synthetic", "points": "points.npz",
            "n_generated": n, "settings": s, "nodes": nodes, "views": views}
    path = out / "tree.json"
    path.write_text(json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"plan: {len(nodes)} nodes, {n} generated, {len(views) - n} skipped -> {path}")
    return path


def synth_render(out, log=print, pause_s=0.0) -> int:
    """The stub of ``growth_tree.py render``: a numbered card for every generated view of ``out/tree.json``."""
    out = pathlib.Path(out)
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    for i, v in enumerate(gen, 1):
        card(out / v["image"], v["order"], v["id"], v["dir"], v["known"], v["color"], v["w"], v["h"])
        if i % 10 == 0 or i == len(gen):
            log(f"render: {i}/{len(gen)}")
            if pause_s:
                time.sleep(pause_s)
    return len(gen)


def synth(out, n_points=200_000, settings=None, seed=0) -> pathlib.Path:
    """``synth_plan`` then ``synth_render``: a complete synthetic tree v2; return the tree.json path."""
    path = synth_plan(out, settings, n_points, seed, log=lambda *_: None)
    synth_render(out, log=lambda *_: None)
    return path


SYNTH_TIERS = (0, 1, -1, 2, 0, -2, 3, 0, -3, 1, 0, -1, 0, 2, 0)  # node i gets SYNTH_TIERS[i % 15]


def synth_v3_tiers(out, n_points=20_000, settings=None) -> pathlib.Path:
    """S16d contract test tree (C4): ``synth`` as v3 (nodes and c2w as stored, up +Z, photo a dict, no PLY: build
    with scene style triangles) with node ``tier`` (−3…3), ``ring`` (= level), ``geo_dist`` (path length from the
    trunk) and view ``ring`` / ``tier`` (its node's); pictures kept."""
    from gigasplat.plan.tree_plan import frame_fix_from_up

    path = synth(out, n_points=n_points, settings=settings)
    tree = json.loads(path.read_text(encoding="utf-8"))
    tree.update(version=3, up=[0.0, 0.0, 1.0], frame_fix=frame_fix_from_up([0.0, 0.0, 1.0]).tolist(),
                photo={"file": tree["photo"], "hfov": 60.0})
    tree.pop("ply", None)
    nodes = {nd["id"]: nd for nd in tree["nodes"]}
    for i, nd in enumerate(tree["nodes"]):
        p = nodes.get(nd["parent"]) if nd["parent"] else None
        step = float(np.linalg.norm(np.subtract(nd["position"], p["position"]))) if p else 0.0
        nd.update(tier=SYNTH_TIERS[i % len(SYNTH_TIERS)], ring=int(nd.get("level", 0)),
                  geo_dist=round((p["geo_dist"] if p else 0.0) + step, 3))
    for v in tree["views"]:
        nd = nodes[v["node"]]
        v.update(ring=nd["ring"], tier=nd["tier"])
    # H8–H10: the second node is a relay («проход»); a dead end «NX» off the last node was pruned with 4 views
    tree["nodes"][1]["relay"] = True
    last = tree["nodes"][-1]
    off = np.array([1.5, 1.0, 0.0])
    src = [v for v in tree["views"] if v["node"] == last["id"] and not v["skipped"]][:4]
    tree["nodes"].append(dict(last, id="NX", parent=last["id"], relay=False, tier=0, ring=last["ring"] + 1,
                              depth=last["depth"] + 1, level=last["level"] + 1, via_view=src[0]["id"],
                              position=(np.asarray(last["position"]) + off).round(4).tolist(),
                              geo_dist=round(last["geo_dist"] + float(np.linalg.norm(off)), 3)))
    for v in src:
        c2w = np.asarray(v["c2w"], float)
        c2w[:3, 3] += off
        tree["views"].append(dict(v, id=f"NX-{v['dir']}", node="NX", c2w=c2w.round(6).tolist(), skipped=True,
                                  skip_reason="pruned", order=None, image=None, color=[0.3, 0.3, 0.3], tier=0))
    path.write_text(json.dumps(tree), encoding="utf-8")
    return path


GEN_FIXTURE = {"N0": (1, 1), "N1": (2, 2), "N2": (2, 3), "N3": (3, 4)}  # node -> (generation, Atlas request)


def synth_v3_generations(out, n_points=300, keep=(5, 3), with_gen=True) -> pathlib.Path:
    """C6 fixture: a small v3 tree with tiers (``synth_v3_tiers``: photo + 120°, trunk N0, branches N1 N2, N3 off N1,
    the pruned dead end NX) cut to the first ``keep`` generated views per node (trunk, others; a child's
    ``via_view`` stays), orders renumbered 1..n, then grouped by hand (``GEN_FIXTURE``) into 3 generations: N0 in
    generation 1 (request 1), N1 and N2 in generation 2 (requests 2 and 3), N3 in generation 3 (request 4). View
    ``gen`` / ``request``, node ``gen``, tree ``generations`` [{gen, band, round, requests}]. ``with_gen=False``:
    the same tree without any of them (a plan before S17c, the fallback)."""
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    s.update(fov_schedule=[["photo", 1], [120, None]], max_nodes=6, max_depth=2)
    path = synth_v3_tiers(out, n_points=n_points, settings=s)
    tree = json.loads(path.read_text(encoding="utf-8"))
    via = {nd.get("via_view") for nd in tree["nodes"]}
    seen: dict = {}
    views = []
    for v in sorted(tree["views"], key=lambda v: (v["skipped"], v["order"] or 0)):
        if not v["skipped"]:
            seen[v["node"]] = seen.get(v["node"], 0) + 1
            if seen[v["node"]] > keep[0 if v["node"] == "N0" else 1] and v["id"] not in via:
                continue
        views.append(v)
    gen = [v for v in views if not v["skipped"]]
    for i, v in enumerate(gen, 1):
        if v["order"] != i:  # the stub picture shows the new number too
            v["order"] = i
            card(path.parent / v["image"], i, v["id"], v["dir"], v["known"], v["color"], v["w"], v["h"])
    tree["views"], tree["n_generated"] = views, len(gen)
    if with_gen:
        for v in views:
            g, r = GEN_FIXTURE.get(v["node"], (3, None))
            v["gen"] = g
            if not v["skipped"]:
                v["request"] = r
        for nd in tree["nodes"]:
            nd["gen"] = GEN_FIXTURE.get(nd["id"], (3, None))[0]
        tree["generations"] = [
            dict(gen=g, band=g - 1, round=1, requests=[[v["id"] for v in gen if v["request"] == r]
                                                       for r in sorted({v["request"] for v in gen if v["gen"] == g})])
            for g in (1, 2, 3)]
    path.write_text(json.dumps(tree), encoding="utf-8")
    return path


def up_rotation(up) -> np.ndarray:
    """3x3 rotation taking ``up`` to +Z (Blender's up); up = -Z is a half turn about X."""
    u = np.asarray(up, float)
    u = u / np.linalg.norm(u)
    c = float(u[2])
    if c > 1.0 - 1e-9:
        return np.eye(3)
    if c < -1.0 + 1e-9:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(u, [0.0, 0.0, 1.0])
    K = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + K + K @ K * ((1.0 - c) / float(v @ v))


def display_rotation(tree, flip_up=False, up=None):
    """World -> display rotation, or None when nothing changes. ``up`` (given), else ``tree["up"]`` (contract v3),
    goes to +Z the way the planner corrects its frame (``tree_plan.frame_fix_from_up``: up on the -Z side is a half
    turn about X first, then the smallest tilt), so the display is the planner's corrected frame; ``flip_up`` adds
    a half turn about X on top. The builder never picks the axis itself. A v3 tree is in the corrected frame already
    (its "up" is the old frame's): its nodes and cameras are shown as stored, only the PLY gets ``ply_frame``."""
    from gigasplat.plan.tree_plan import frame_fix_from_up

    u = up if up is not None else tree.get("up")
    if is_v3(tree):
        R = np.eye(3)
    else:
        R = frame_fix_from_up(u)[:3, :3] if u is not None else np.eye(3)
    if flip_up:
        R = np.diag([1.0, -1.0, -1.0]) @ R
    return None if np.allclose(R, np.eye(3)) else R


def read_up(path) -> list[float]:
    """The planner's up.json (``detect.up``, tree frame) or a JSON file with ``up``."""
    j = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return [float(x) for x in (j["detect"]["up"] if "detect" in j else j["up"])]


def resolve_up(tree, tree_path, up=None):
    """The up axis the tree is shown with -> (up or None, source): ``up`` given (a vector, "x,y,z", or a path to an
    up.json) > tree.json v3 ``"up"`` > the planner's ``up.json`` beside tree.json > none (the tree's +Z as stored)."""
    if up is not None and is_v3(tree):
        raise ValueError("a tree.json v3 is in the planner's corrected frame already: --up is for v1/v2 trees only")
    if up is not None:
        if isinstance(up, str) and up.count(",") == 2:
            return [float(x) for x in up.split(",")], "argument"
        if isinstance(up, (str, pathlib.Path)):
            return read_up(up), str(pathlib.Path(up))
        return [float(x) for x in up], "argument"
    if tree.get("up") is not None:
        return [float(x) for x in tree["up"]], "tree.json v3"
    beside = pathlib.Path(tree_path).parent / "up.json"
    if beside.is_file():
        return read_up(beside), str(beside)
    return None, "none"


SIDE_SLICE = "side_slice.png"


def up_gate(tree, tree_path, R, source="none"):
    """S16 hard gate on load: ``tree_plan.check_up`` on the tree's points with the up the display will put on +Z
    (``R.T @ +Z``). The nodes are checked too, but only reported (``node_warnings``): the S15 v2 trunk stands at the
    origin, 1.8 m under the corrected ground. A failing scene raises ``UpAxisError`` after writing
    ``<tree dir>/show/side_slice.png`` (side slice of the scene as it would be shown, the ground plane and the reason)."""
    from gigasplat.plan.tree_plan import UpAxisError, check_up

    root = pathlib.Path(tree_path).parent
    with np.load(root / tree["points"]) as z:
        P, C = z["P"].astype(np.float64), z["C"]
    Rm = np.eye(3) if R is None else np.asarray(R, float)
    eff = (Rm.T @ [0.0, 0.0, 1.0]).tolist()
    rep = check_up(P, up=eff)
    nodes = [nd["position"] for nd in tree["nodes"]]
    nrep = check_up(P, up=eff, nodes=nodes, base=rep)
    out = dict(ok=rep["ok"], up=[round(x, 4) for x in eff], source=source, problems=rep["problems"],
               up_share=rep["up_share"], deep_share=rep["deep_share"], far_up_share=rep["far_up_share"],
               node_warnings=[p for p in nrep["problems"] if p.startswith("node ")])
    if not rep["ok"]:
        png = side_slice(P, C, Rm, rep, nodes, root / "show" / SIDE_SLICE, source)
        raise UpAxisError(f"{tree_path}: the up axis {out['up']} ({source}) failed check_up, the tree is not opened "
                          f"(picture {png}): " + "; ".join(rep["problems"]))
    return out


def side_slice(P, C, R, rep, nodes, png, source, size=(960, 480), slab=0.75):
    """Side slice |y - y_tree| < ``slab`` of the scene in the display frame (x right, z up as it would be shown), the
    check_up ground plane as a red line, the nodes as black dots, the reason above it."""
    from PIL import Image, ImageDraw

    D = P @ R.T
    N = np.asarray(nodes, float) @ R.T
    cy = float(N[:, 1].mean())
    m = np.abs(D[:, 1] - cy) < slab
    p, c = D[m], np.asarray(C, float)[m]
    xr = np.percentile(D[:, 0], [0.5, 99.5]) + np.array([-0.05, 0.05]) * np.ptp(np.percentile(D[:, 0], [0.5, 99.5]))
    zr = np.percentile(D[:, 2], [0.5, 99.5]) + np.array([-0.08, 0.08]) * np.ptp(np.percentile(D[:, 2], [0.5, 99.5]))
    w, h = size
    u0 = ((p[:, 0] - xr[0]) / (xr[1] - xr[0]) * (w - 1)).astype(int)
    v0 = ((zr[1] - p[:, 2]) / (zr[1] - zr[0]) * (h - 1)).astype(int)
    cnt = np.zeros(w * h)
    acc = np.zeros((w * h, 3))
    for du, dv in ((0, 0), (1, 0), (0, 1), (1, 1)):  # 2 x 2 pixels per point: a sparse slice still reads
        u, v = u0 + du, v0 + dv
        ok = (u >= 0) & (u < w) & (v >= 0) & (v < h)
        pix = v[ok] * w + u[ok]
        cnt += np.bincount(pix, minlength=w * h)
        for ch in range(3):
            acc[:, ch] += np.bincount(pix, weights=c[ok, ch], minlength=w * h)
    img = np.full((w * h, 3), 255.0)
    has = cnt > 0
    img[has] = acc[has] / cnt[has, None] * 0.85
    head = 30 + 24 * (3 + len(rep["problems"]))
    canvas = Image.new("RGB", (w, h + head), (250, 250, 250))
    canvas.paste(Image.fromarray(np.uint8(img.reshape(h, w, 3))), (0, head))
    dr = ImageDraw.Draw(canvas)
    n = R @ np.asarray(rep["plane_normal"], float)  # plane n.x + d = 0 in the display frame
    if abs(n[2]) > 1e-6:
        xs = np.array(xr)
        zs = -(n[0] * xs + n[1] * cy + rep["plane_d"]) / n[2]
        pts = [(float((x - xr[0]) / (xr[1] - xr[0]) * (w - 1)), head + float((zr[1] - z) / (zr[1] - zr[0]) * (h - 1)))
               for x, z in zip(xs, zs)]
        dr.line(pts, fill=(220, 0, 0), width=3)
    for x, _, z in N:
        a, b = (x - xr[0]) / (xr[1] - xr[0]) * (w - 1), head + (zr[1] - z) / (zr[1] - zr[0]) * (h - 1)
        dr.ellipse([a - 4, b - 4, a + 4, b + 4], fill=(0, 0, 0))
    f, fs = _font(20), _font(16)
    dr.text((10, 6), "Дерево не открыто: ось «вверх» не прошла проверку (check_up)", fill=(180, 0, 0), font=f)
    dr.text((10, 32), f"вверх на экране = {np.round(R.T @ [0, 0, 1], 3).tolist()} из «{source}»; задайте ось: "
                      f"--up up.json", fill=(0, 0, 0), font=fs)
    dr.text((10, 56), f"срез сбоку |y − y дерева| < {slab} м, как было бы показано; красная линия: земля по "
                      f"check_up; чёрные точки: узлы", fill=(0, 0, 0), font=fs)
    for i, line in enumerate(rep["problems"]):
        dr.text((10, 80 + 24 * i), "• " + line, fill=(0, 0, 0), font=fs)
    png = pathlib.Path(png)
    png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(png)
    return png


def reframe_tree(tree, R):
    """A copy of ``tree`` in the display frame: node positions and forwards and every view's c2w rotated by ``R``."""
    t = json.loads(json.dumps(tree))
    if R is None:
        return t
    R = np.asarray(R, float)
    for n in t["nodes"]:
        n["position"] = (R @ np.asarray(n["position"], float)).round(6).tolist()
        n["forward"] = (R @ np.asarray(n["forward"], float)).round(6).tolist()
    for v in t["views"]:
        M = np.asarray(v["c2w"], float)
        out = np.eye(4)
        out[:3, :3], out[:3, 3] = R @ M[:3, :3], R @ M[:3, 3]
        v["c2w"] = out.round(6).tolist()
    return t


# ------------------------------------------------------------------------------------------- scene as splat discs
SCENE_STYLES = ("points", "discs", "triangles")
SCENE_STYLE = "points"       # S15 C1 study winner; C2: in colour once radiance:base stays (lead's decision)
DISC_MAX = 1_000_000         # the Studio window budget (3 GB): 1M hexagons
DISC_SIDES = 6
DISC_MIN_OPACITY = 0.3


def quat_wxyz_to_R(q) -> np.ndarray:
    """(n, 4) quaternions stored w, x, y, z (S15 C1 check) -> (n, 3, 3) rotation matrices."""
    q = np.asarray(q, np.float64)
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q.T
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1).reshape(-1, 3, 3)


def ply_to_tree_frame() -> np.ndarray:
    """Raw PLY -> the tree frame (Blender axes, before the display rotation): PLY <-> Y-up flip, then Y-up -> Z-up."""
    from gigasplat.blender.axes import to_blender

    return to_blender(np.eye(3)).T @ np.diag([1.0, -1.0, -1.0])


def scene_discs(ply, out, max_discs=DISC_MAX, sides=DISC_SIDES, min_opacity=DISC_MIN_OPACITY):
    """Each splat of the world (opacity >= ``min_opacity``) as a flat 1-sigma ellipse polygon in the plane of its two
    largest axes, tree frame, SH0 colour 0.5 + 0.28209 f_dc in sRGB bytes. More than ``max_discs``: the ones with the
    largest opacity x area (they cover the most of any view). -> ``out`` npz: verts (n, sides, 3) float32, rgb (n, 3)
    uint8, info. Cached: reused while the PLY (size, mtime) and the settings are the same."""
    from gigasplat.geometry.ply import read_ply

    ply, out = pathlib.Path(ply), pathlib.Path(out)
    st = ply.stat()
    info = dict(ply=str(ply), size=st.st_size, mtime=int(st.st_mtime), max_discs=int(max_discs), sides=int(sides),
                min_opacity=float(min_opacity))
    if out.is_file():
        with np.load(out) as z:
            if "info" in z.files and json.loads(str(z["info"]))["key"] == info:
                return json.loads(str(z["info"]))
    s = read_ply(ply)
    op = 1.0 / (1.0 + np.exp(-np.asarray(s.logit_opacity, np.float64)))
    sc = np.exp(np.asarray(s.log_scale, np.float64))
    srt = np.sort(sc, 1)
    keep = np.nonzero(op >= min_opacity)[0]
    if len(keep) > max_discs:
        w = op[keep] * srt[keep, 2] * srt[keep, 1]
        keep = np.sort(keep[np.argpartition(-w, max_discs - 1)[:max_discs]])
    B = ply_to_tree_frame()
    pos = np.asarray(s.pos, np.float64)[keep] @ B.T
    R = B[None] @ quat_wxyz_to_R(np.asarray(s.quat)[keep])
    sc = sc[keep]
    ax = np.argsort(sc, 1)
    ar = np.arange(len(keep))
    e1 = R[ar, :, ax[:, 2]] * sc[ar, ax[:, 2]][:, None]
    e2 = R[ar, :, ax[:, 1]] * sc[ar, ax[:, 1]][:, None]
    del R
    t = 2 * np.pi * np.arange(sides) / sides
    verts = (pos[:, None, :] + np.cos(t)[None, :, None] * e1[:, None, :]
             + np.sin(t)[None, :, None] * e2[:, None, :]).astype(np.float32)
    rgb = (np.clip(0.5 + 0.28209479 * np.asarray(s.f_dc, np.float64)[keep], 0, 1) * 255 + 0.5).astype(np.uint8)
    res = dict(key=info, discs=int(len(keep)), of=int(len(op)),
               major_m_median=round(float(np.median(np.linalg.norm(e1, axis=1))), 4))
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, verts=verts, rgb=rgb, op=op[keep].astype(np.float32), info=json.dumps(res))
    return res


def views_per_level(tree) -> list[tuple[int, int, int]]:
    """[(level, generated, skipped)] for the panel line «Видов: ствол N, ветка 1 N, …»."""
    lv = {n["id"]: n.get("level", n.get("depth", 0)) for n in tree["nodes"]}
    acc: dict = {}
    for v in tree["views"]:
        g, k = acc.get(lv.get(v["node"], 0), (0, 0))
        acc[lv.get(v["node"], 0)] = (g + (not v["skipped"]), k + bool(v["skipped"]))
    return [(L, g, k) for L, (g, k) in sorted(acc.items())]


# --------------------------------------------------------------------------------------------- blend + Studio
def scene_splats(ply, out_dir, max_splats) -> pathlib.Path:
    """At most ``max_splats`` splats of ``ply`` (the largest opacity x area of the two largest axes: they cover the
    most of any view) as ``<out_dir>/scene_splats_<N>.ply``, for a window that must leave room for the live planner.
    Cached while the PLY (size, mtime) is the same; ``ply`` itself when it has no more than that."""
    from gigasplat.geometry.ply import read_ply, write_ply

    ply = pathlib.Path(ply)
    st = ply.stat()
    out = pathlib.Path(out_dir) / f"scene_splats_{int(max_splats)}.ply"
    key = dict(ply=str(ply), size=st.st_size, mtime=int(st.st_mtime), max_splats=int(max_splats))
    side = out.with_suffix(".json")
    if out.is_file() and side.is_file() and json.loads(side.read_text(encoding="utf-8")).get("key") == key:
        return out
    s = read_ply(ply)
    if len(s.pos) <= max_splats:
        return ply
    op = 1.0 / (1.0 + np.exp(-np.asarray(s.logit_opacity, np.float64)))
    srt = np.sort(np.exp(np.asarray(s.log_scale, np.float64)), 1)
    w = op * srt[:, 2] * srt[:, 1]
    keep = np.sort(np.argpartition(-w, int(max_splats) - 1)[:int(max_splats)])
    write_ply(out, s.take(keep))
    side.write_text(json.dumps(dict(key=key, of=int(len(s.pos)), kept=int(len(keep)))), encoding="utf-8")
    return out


def build_blend(tree_path, frustum_m=None, max_points=STUDIO_POINTS, check_steps=None, script=None, timeout_s=600.0,
                flip_up=False, scene_style=SCENE_STYLE, probe=None, up=None, gate=True, max_splats=None):
    """Validate, then build ``<tree dir>/tree.blend`` headless in Blender under the memory guard (3 GB, stop below
    2 GB free). ``check_steps``: after saving, reopen the file and count the visible views at each step.
    ``scene_style``: «points» (the splats of ``tree["ply"]`` as Blender's PLY point cloud, default), «discs» (flat
    1-sigma ellipses, at most DISC_MAX) or «triangles» (points.npz as camera-facing triangles); without the PLY
    file it falls back to «triangles». ``probe`` ({c2w, fov, res}): the check renders the scene alone (Solid).
    ``up`` (vector, "x,y,z" or an up.json; see ``resolve_up``) puts the scene's up on +Z; the S16 gate ``up_gate``
    then refuses a tree whose shown scene fails ``check_up`` (UpAxisError, ``show/side_slice.png``); ``gate=False``
    only for the --flip-up mechanics test."""
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(MIN_FREE_GB)
    tree_path = pathlib.Path(tree_path).resolve()
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    tree = load_tree(tree_path, allow_missing_images=is_v3(tree))  # v3: a plan before render shows placeholders
    up, up_source = resolve_up(tree, tree_path, up)
    R = display_rotation(tree, flip_up, up)
    up_rep = up_gate(tree, tree_path, R, up_source) if gate else None
    grid_file = find_grid(tree, tree_path) if is_v3(tree) else None
    grid = None
    if grid_file is not None:
        from gigasplat.plan.tree_plan import load_grid

        grid = load_grid(grid_file)
    nodes_rep = node_check(tree, tree_path, R, grid)
    nodes_rep["grid_file"] = str(grid_file) if grid_file else None
    del grid
    blend = tree_path.parent / "tree.blend"
    if scene_style not in SCENE_STYLES:
        raise ValueError(f"scene_style {scene_style!r} not in {SCENE_STYLES}")
    ply = tree_ply(tree, tree_path)
    if scene_style != "triangles" and not (ply and pathlib.Path(ply).is_file()):
        # no silent fallback: the maintainer saw an unreadable scene when this quietly became triangles
        raise FileNotFoundError(f"scene style {scene_style!r} needs the splat PLY, not found (tree 'ply' = "
                                f"{tree.get('ply')!r}, grid {find_grid(tree, tree_path)}); pass --scene-style "
                                f"triangles to show the point sample instead")
    if scene_style == "points" and max_splats:
        ply = str(scene_splats(ply, tree_path.parent, max_splats))
    args = dict(tree=str(tree_path), blend=str(blend), frustum_m=frustum_m, max_points=int(max_points),
                check_steps=list(check_steps or []), flip_up=bool(flip_up), scene_style=scene_style, ply=ply,
                probe=probe, up=up, ply_frame=ply_frame(tree).tolist())
    if scene_style == "discs":
        args["discs"] = str(tree_path.parent / "scene_discs.npz")
        scene_discs(ply, args["discs"])
    r = run_script(script or HERE / "growth_tree_blend.py", args, tree_path.parent / "blender_logs",
                   timeout_s=timeout_s, tag="tree_blend")
    r["n"] = tree["n_generated"]
    r["scene_style"] = scene_style
    r["up"] = up_rep if up_rep is not None else dict(up=up, source=up_source, gate="off")
    r["nodes_check"] = nodes_rep
    return r


OPEN_EXEC = """from gigasplat.studio import growth_panel
print(growth_panel.setup_window(step={step}))
"""


def studio_show(blend, n, show_dir):
    """Open ``blend`` in this worktree's Studio window (growth_round1.studio_open with our work dir, so only our own
    window is ever closed), then full-window shots at step 1, mid and N; the window stays open at mid."""
    import growth_round1 as gr1

    show_dir = pathlib.Path(show_dir)
    show_dir.mkdir(parents=True, exist_ok=True)
    mid = (n + 1) // 2
    saved = gr1.STUDIO_WORK, gr1.OUT, gr1.VIEW_EXEC
    gr1.STUDIO_WORK, gr1.OUT, gr1.VIEW_EXEC = STUDIO_WORK, STUDIO_WORK / "none", OPEN_EXEC
    try:
        pid = gr1.studio_open(pathlib.Path(blend), dict(step=mid), show_dir / "t5_blender_open.png")
    finally:
        gr1.STUDIO_WORK, gr1.OUT, gr1.VIEW_EXEC = saved
    time.sleep(4.0)  # the first draws of a fresh window
    for step, (_, name) in zip((1, mid, n), SHOTS):
        r = gr1._bridge(STUDIO_WORK, "exec", "-", stdin=f"from gigasplat.studio import growth_panel\n"
                                                       f"print(growth_panel.set_step({step}))\n")
        time.sleep(2.5)
        gr1._bridge(STUDIO_WORK, "shot", str((show_dir / name).resolve()))
        print(f"step {step}: {r.stdout.strip()[-120:]} -> {show_dir / name}")
    gr1._bridge(STUDIO_WORK, "exec", "-", stdin=f"from gigasplat.studio import growth_panel\n"
                                                f"print(growth_panel.set_step({mid}))\n")
    print(f"Studio window pid {pid} left open at step {mid} of {n}")
    return pid


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["synth", "validate", "blend", "plan", "render"],
                    help="plan/render: the planner's stub for the panel button (synthetic tree v2 in the folder of "
                         "--settings)")
    ap.add_argument("--out", help="synth: output folder (default work/tree_synth); plan/render: the tree folder")
    ap.add_argument("--force", action="store_true", help="render: accepted like the planner's (always redraws)")
    ap.add_argument("--settings", help="synth/plan/render: settings.json (plan/render: the tree is its folder)")
    ap.add_argument("--pause", type=float, default=0.4, help="plan/render: seconds of pause per step (shows progress)")
    ap.add_argument("--points", type=int, default=200_000, help="synth: number of scene points")
    ap.add_argument("--tree", help="validate/blend: path to tree.json")
    ap.add_argument("--open", action="store_true", help="blend: open in the Studio window and take the t5 shots")
    ap.add_argument("--frustum-m", type=float, default=None, help="blend: frustum depth in metres (default: auto)")
    ap.add_argument("--max-points", type=int, default=STUDIO_POINTS, help="blend: scene points shown (random subsample)")
    ap.add_argument("--flip-up", action="store_true", help="blend: show the scene and cameras upside down (a half turn about X), until tree.json v3 carries the planner's up axis")
    ap.add_argument("--scene-style", choices=SCENE_STYLES, default=SCENE_STYLE, help="blend: how the scene is shown: points (the splats as Blender point cloud, default), discs, triangles")
    ap.add_argument("--max-splats", type=int, default=None,
                    help="blend, points style: show at most this many splats (largest opacity x area), e.g. 300000 "
                         "to leave memory for the live planner in the window (default: all)")
    ap.add_argument("--up", help="blend: the scene's up axis, 'x,y,z' or the planner's up.json (default: tree.json v3 "
                                 "'up', else up.json beside tree.json); a tree failing check_up is not opened")
    a = ap.parse_args(argv)
    if a.cmd == "synth":
        a.out = a.out or "work/tree_synth"
        st = a.settings or (pathlib.Path(a.out) / "settings.json")
        p = synth(a.out, a.points, settings=str(st))
        tree = json.loads(p.read_text(encoding="utf-8"))
        errs = validate(tree, p.parent)
        print(f"synth: {p} ({'valid' if not errs else errs}); views per level (generated, skipped): "
              f"{views_per_level(tree)}")
    elif a.cmd in ("plan", "render"):
        if not (a.out or a.settings):
            raise SystemExit("plan/render need --out <tree dir> or --settings <tree dir>/settings.json")
        out = pathlib.Path(a.out).resolve() if a.out else pathlib.Path(a.settings).resolve().parent
        say = lambda m: print(m, flush=True)  # noqa: E731 - the panel reads progress from this log
        if a.cmd == "plan":
            synth_plan(out, a.settings or str(out / "settings.json"), log=say, pause_s=a.pause)
        else:
            synth_render(out, log=say, pause_s=a.pause)
    elif a.cmd == "validate":
        tree = load_tree(a.tree)
        print(f"{a.tree}: valid tree.json v{tree['version']}, {tree['n_generated']} generated views, "
              f"{len(tree['nodes'])} nodes")
    else:
        from gigasplat.plan.tree_plan import UpAxisError

        try:
            r = build_blend(a.tree, a.frustum_m, a.max_points, flip_up=a.flip_up, scene_style=a.scene_style, up=a.up,
                            max_splats=a.max_splats)
        except UpAxisError as e:
            raise SystemExit(f"blend refused: {e}") from None
        print(f"blend: {r['blend']} ({r['views']} views, {r['skipped']} skipped, {r['points']} points, frustum "
              f"{r['frustum_m']} m, {r['seconds']} s in Blender); up {r['up']['up']} from {r['up']['source']}, "
              f"node warnings {len(r['up'].get('node_warnings', []))}")
        print("nodes: " + json.dumps(r["nodes_check"], ensure_ascii=False))
        if a.open:
            studio_show(r["blend"], r["n"], pathlib.Path(a.tree).parent / "show")


if __name__ == "__main__":
    main()
