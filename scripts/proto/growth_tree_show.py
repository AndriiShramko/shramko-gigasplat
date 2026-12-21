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


def validate(tree, root=None) -> list[str]:
    """Every way ``tree`` breaks contract v1, as messages (empty = valid). ``root`` (the folder of tree.json) also
    checks the files: points.npz (P float (n, 3), C uint8 (n, 3), 0 < n <= 900k) and every generated view's image."""
    errs: list[str] = []
    if not isinstance(tree, dict):
        return ["tree.json is not a JSON object"]
    if tree.get("version") != 1:
        errs.append(f"version is {tree.get('version')!r}, contract v1 expects 1")
    for key, typ in (("ply", str), ("photo", str), ("points", str), ("n_generated", int), ("nodes", list),
                     ("views", list)):
        if not isinstance(tree.get(key), typ) or isinstance(tree.get(key), bool):
            errs.append(f"key {key!r} is missing or not {typ.__name__}")
    if errs:
        return errs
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
        if not isinstance(v.get("dir"), str) or not DIR_RE.match(v["dir"]):
            errs.append(f"view {vid}: dir {v.get('dir')!r} is not F/R/L/U/D/B with an optional number")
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
            elif root is not None and not (pathlib.Path(root) / image).is_file():
                errs.append(f"view {vid}: image {image} does not exist")
        for key in ("known", "empty"):
            if not _num(v.get(key)) or not 0.0 <= v[key] <= 1.0:
                errs.append(f"view {vid}: {key} is not a number in 0..1")
        if not _num(v.get("fov_h_deg")) or not 0.0 < v["fov_h_deg"] < 180.0:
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
        if isinstance(n.get("depth"), int) and isinstance(nodes[par].get("depth"), int) \
                and n["depth"] != nodes[par]["depth"] + 1:
            errs.append(f"node {nid}: depth {n['depth']} != parent depth + 1")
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


def load_tree(path) -> dict:
    """tree.json after the contract check; SystemExit listing every error otherwise."""
    path = pathlib.Path(path)
    tree = json.loads(path.read_text(encoding="utf-8"))
    errs = validate(tree, path.parent)
    if errs:
        raise SystemExit(f"{path}: not a tree.json v1 ({len(errs)} errors):\n  " + "\n  ".join(errs[:40]))
    return tree


# --------------------------------------------------------------------------------------------- synthetic tree
def look_dir(yaw_deg, pitch_deg):
    """Blender frame, Z up: yaw 0 looks along +Y, positive yaw turns left (counter-clockwise seen from above)."""
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    return np.array([-math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p)])


def c2w_look(pos, d):
    """Camera-to-world, Blender camera convention: looks along local -Z, +Y up, +X right."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    x = np.cross(d, [0.0, 0.0, 1.0])
    x /= np.linalg.norm(x)
    y = np.cross(x, d)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x, y, -d, pos
    return M


def yaw_of(f):
    return math.degrees(math.atan2(-f[0], f[1]))


DIR_RU = {"F": "вперёд", "R": "вправо", "L": "влево", "U": "вверх", "D": "вниз", "B": "назад"}


def dir_ru(d):
    m = DIR_RE.match(d)
    return (DIR_RU[m.group(1)] + (f" {m.group(2)}" if m.group(2) else "")) if m else d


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


# node: (id, parent, via_view, step_m, fov_h, [(dir, yaw, pitch, skipped)])
SYNTH = [
    ("N0", None, None, 0.0, 60.0, [("F", 0, 0, False), ("R", -40, 0, False), ("L", 40, 0, False), ("U", 0, 35, False),
                                   ("D", 0, -35, False), ("R2", -85, 0, False), ("L2", 85, 0, False),
                                   ("B", 180, 0, True)]),
    ("N1", "N0", "N0-F", 3.0, 90.0, [("F", 0, 0, False), ("R", -75, 0, False), ("L", 75, 0, False),
                                     ("U", 0, 55, False), ("D", 0, -55, False), ("B", 180, 0, True)]),
    ("N2", "N0", "N0-R", 3.0, 90.0, [("F", 0, 0, False), ("R", -75, 0, False), ("L", 75, 0, False),
                                     ("U", 0, 55, False), ("D", 0, -55, False), ("B", 180, 0, True)]),
    ("N3", "N1", "N1-L", 2.5, 90.0, [("F", 0, 0, False), ("R", -75, 0, False), ("L", 75, 0, False),
                                     ("B", 180, 0, True)]),
]


def synth(out, n_points=200_000, w=640, h=360, seed=0) -> pathlib.Path:
    """Write ``out/tree.json`` (contract v1), ``out/points.npz`` and ``out/views/NNN_<id>.png``; return the json."""
    out = pathlib.Path(out)
    (out / "views").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    nodes, views, dirs = [], [], {}
    pos = {"N0": np.zeros(3)}
    fwd = {"N0": np.array([0.0, 1.0, 0.0])}
    for nid, parent, via, step, fov, ring in SYNTH:
        if parent is not None:
            pos[nid] = pos[parent] + step * dirs[via]
            fwd[nid] = dirs[via]
        depth = 0 if parent is None else next(n["depth"] for n in nodes if n["id"] == parent) + 1
        nodes.append({"id": nid, "parent": parent, "depth": depth, "via_view": via,
                      "position": pos[nid].round(4).tolist(), "forward": fwd[nid].round(6).tolist()})
        for d, yaw, pitch, skipped in ring:
            vd = look_dir(yaw_of(fwd[nid]) + yaw, pitch)
            dirs[f"{nid}-{d}"] = vd
            c2w = c2w_look(pos[nid] + 0.3 * vd, vd)
            views.append({"id": f"{nid}-{d}", "node": nid, "dir": d, "skipped": skipped, "fov_h_deg": fov, "w": w,
                          "h": h, "c2w": c2w.round(6).tolist(),
                          "known": float(rng.uniform(0.92, 0.98) if skipped else rng.uniform(0.42, 0.68)),
                          "empty": float(rng.uniform(0.0, 0.1))})
    gen = [v for v in views if not v["skipped"]]
    n = len(gen)
    for i, v in enumerate(gen, 1):
        v["order"] = i
        v["color"] = [round(c, 4) for c in order_rgb(i, n)]
        v["image"] = f"views/{i:03d}_{v['id']}.png"
        if i == 1:
            v["known"] = 0.0
        card(out / v["image"], i, v["id"], v["dir"], v["known"], v["color"], w, h)
    for v in views:
        if v["skipped"]:
            v.update(order=None, image=None, color=[0.5, 0.5, 0.5])
    P, C = synth_points(n_points, rng)
    np.savez(out / "points.npz", P=P, C=C)
    tree = {"version": 1, "ply": "synthetic (growth_tree_show.py synth)", "photo": "synthetic", "points": "points.npz",
            "n_generated": n, "nodes": nodes, "views": views}
    path = out / "tree.json"
    path.write_text(json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


# --------------------------------------------------------------------------------------------- blend + Studio
def build_blend(tree_path, frustum_m=None, max_points=STUDIO_POINTS, check_steps=None, script=None, timeout_s=600.0):
    """Validate, then build ``<tree dir>/tree.blend`` headless in Blender under the memory guard (3 GB, stop below
    2 GB free). ``check_steps``: after saving, reopen the file and count the visible views at each step."""
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(MIN_FREE_GB)
    tree_path = pathlib.Path(tree_path).resolve()
    tree = load_tree(tree_path)
    blend = tree_path.parent / "tree.blend"
    args = dict(tree=str(tree_path), blend=str(blend), frustum_m=frustum_m, max_points=int(max_points),
                check_steps=list(check_steps or []))
    r = run_script(script or HERE / "growth_tree_blend.py", args, tree_path.parent / "blender_logs",
                   timeout_s=timeout_s, tag="tree_blend")
    r["n"] = tree["n_generated"]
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
    ap.add_argument("cmd", choices=["synth", "validate", "blend"])
    ap.add_argument("--out", default="work/tree_synth", help="synth: output folder")
    ap.add_argument("--points", type=int, default=200_000, help="synth: number of scene points")
    ap.add_argument("--tree", help="validate/blend: path to tree.json")
    ap.add_argument("--open", action="store_true", help="blend: open in the Studio window and take the t5 shots")
    ap.add_argument("--frustum-m", type=float, default=None, help="blend: frustum depth in metres (default: auto)")
    ap.add_argument("--max-points", type=int, default=STUDIO_POINTS, help="blend: scene points shown (random subsample)")
    a = ap.parse_args(argv)
    if a.cmd == "synth":
        p = synth(a.out, a.points)
        errs = validate(json.loads(p.read_text(encoding="utf-8")), p.parent)
        print(f"synth: {p} ({'valid' if not errs else errs})")
    elif a.cmd == "validate":
        tree = load_tree(a.tree)
        print(f"{a.tree}: valid tree.json v1, {tree['n_generated']} generated views, {len(tree['nodes'])} nodes")
    else:
        r = build_blend(a.tree, a.frustum_m, a.max_points)
        print(f"blend: {r['blend']} ({r['views']} views, {r['skipped']} skipped, {r['points']} points, frustum "
              f"{r['frustum_m']} m, {r['seconds']} s in Blender)")
        if a.open:
            studio_show(r["blend"], r["n"], pathlib.Path(a.tree).parent / "show")


if __name__ == "__main__":
    main()
