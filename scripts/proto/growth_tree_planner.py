"""S14a: node-0 pose, the growth-tree planner, renders, pictures and the method check. PROTOTYPE.

Commands are dispatched from ``growth_tree.py``; every run that loads the PLY goes under memguard:

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree.py <cmd>

``pose``   node 0 = the photo of splats-1.ply found by growth_tree_ident.py (work/tree/ident.json): render #1, t0.
``plan``   S16 (docs/wip/growth-tree-s16.md): thin CLI on ``gigasplat.plan.tree_plan.plan`` in growth_tree_s16.py.
``plan15`` the tree (S15, docs/wip/growth-tree-360.md): BFS over nodes; every node takes the fixed full-sphere layout
           of its level's FOV (D1 ``sphere_views``, order D2: ring F R L R2 L2 ... B, upper rows and U, lower rows and
           D); each view is rendered once at PLAN_W x PLAN_H (D6) and skipped only when over ``skip_known`` of it is
           already known on the real scene, or it is > 97 % sky (D3; the trunk never skips). Settings come from
           settings.json (D5), CLI flags override single fields. Writes tree.json (contract v2, Blender frame),
           points.npz, plan.npz (plan depths for ``check``), plan_log.json and settings.json (if missing).
``render`` picture + depth of every generated view at render_w x render_h (views/NNN_<id>.png, NNN_<id>_depth.npy).
``show``   t1_top.png, t2_sheet.png, t3_growth.gif, t4_side.png.
``check``  PASS/FAIL per rule of the method; ``--perturb swap|back|fov|hole`` is the negative control (must FAIL).
Every command takes ``--out DIR`` (default work/tree); pose.json is read from DIR, else from work/tree.

Frames: planning runs in the Y-up world W of growth_tree.py (W = diag(1, -1, -1) . PLY, W up = raw -Y, the W identity
camera looks raw +Z = OpenCV forward). tree.json and points.npz are in the Blender frame (``axes.to_blender`` of W);
cameras are ``rub`` (look -Z, +Y up), the same as a Blender camera, so c2w_blender = ``matrix_to_blender(c2w_W)``.

Trunk: view 1 is the photo (its own FOV and pose, never scheduled). When the trunk's FOV equals the photo's, the photo
takes the place of the layout's F; otherwise the layout's forward view follows it as ``FW``.
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree as gt  # noqa: E402
from gigasplat.blender.axes import from_blender, matrix_from_blender, matrix_to_blender, to_blender  # noqa: E402

OUT = gt.OUT
NEAR = 0.3                       # splats nearer than this to a camera are culled (alpha_render) and not "seen"
EMPTY_SKIP = 0.97                # a view this empty (sky) is skipped
CENTRE = 0.2                     # central 20 % box (of width and of height) gives the free distance
GREY = [0.55, 0.55, 0.55]        # skipped views (contract v2)
COVERAGE_MIN = 0.99              # ``check`` fails a node below this share of the sphere
DEFAULT_FOV_SCHEDULE = "photo:1,90:1,120:*"   # maintainer 21.12.2026: trunk = photo FOV, branch 1 = 90, deeper = 120
SETTINGS_KEYS = ("fov_schedule", "overlap", "row_overlap", "skip_known", "max_depth", "max_nodes", "max_views",
                 "render_w", "render_h")


# ------------------------------------------------------------------------------------------------------ pure parts
def parse_fov_schedule(text):
    """'photo:1,90:1,120:*' -> [['photo', 1], [90, 1], [120, None]]: (horizontal FOV in degrees or 'photo', number
    of branch levels); '*' = every deeper level and is allowed only in the last entry."""
    parts = [p.strip() for p in str(text).split(",") if p.strip()]
    if not parts:
        raise ValueError("empty FOV schedule")
    out = []
    for i, p in enumerate(parts):
        fov, sep, n = (s.strip().lower() for s in p.partition(":"))
        if not sep:
            raise ValueError(f"{p!r}: expected FOV:levels")
        if fov != "photo":
            f = float(fov)
            if not 1.0 <= f <= 170.0:
                raise ValueError(f"{p!r}: FOV must be 1..170 deg")
            fov = int(f) if f.is_integer() else f
        if n == "*":
            if i != len(parts) - 1:
                raise ValueError("'*' is allowed only in the last entry")
            out.append([fov, None])
        else:
            if int(n) < 1:
                raise ValueError(f"{p!r}: levels must be >= 1")
            out.append([fov, int(n)])
    return out


def fov_for_depth(schedule, depth, photo_fov):
    """Horizontal FOV of the views at branch level ``depth`` (0 = trunk); past a finite schedule the last entry holds."""
    if depth < 0:
        raise ValueError("depth < 0")
    level, fov = 0, schedule[-1][0]
    for f, n in schedule:
        if n is None or depth < level + n:
            fov = f
            break
        level += n
    return float(photo_fov) if fov == "photo" else float(fov)


def schedule_text(schedule):
    return ",".join(f"{f}:{'*' if n is None else n}" for f, n in schedule)


def normalize_schedule(s):
    """A schedule as text ('photo:1,90:1,120:*') or as a list ([['photo', 1], [90, 1], [120, None]]) -> the list."""
    return parse_fov_schedule(s if isinstance(s, str) else schedule_text(s))


def default_settings():
    return {"fov_schedule": parse_fov_schedule(DEFAULT_FOV_SCHEDULE), "overlap": 0.5, "row_overlap": 0.2,
            "skip_known": 0.9, "max_depth": 3, "max_nodes": 15, "max_views": 160, "render_w": 480, "render_h": 270}


def load_settings(path=None, **over):
    """D5: defaults, then the settings file (if it exists), then the non-None overrides; validated."""
    s = default_settings()
    if path is not None and Path(path).exists():
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        extra = sorted(set(data) - set(SETTINGS_KEYS))
        if extra:
            print(f"settings {path}: ignored unknown keys {extra}", flush=True)
        s.update({k: data[k] for k in SETTINGS_KEYS if k in data})
    s.update({k: v for k, v in over.items() if v is not None and k in SETTINGS_KEYS})
    s["fov_schedule"] = normalize_schedule(s["fov_schedule"])
    for k in ("overlap", "row_overlap", "skip_known"):
        s[k] = float(s[k])
    for k in ("max_depth", "max_nodes", "max_views", "render_w", "render_h"):
        s[k] = int(s[k])
    if not (0.0 <= s["overlap"] <= 0.9 and 0.0 <= s["row_overlap"] <= 0.9):
        raise ValueError("overlap and row_overlap must be 0..0.9")
    if not 0.0 < s["skip_known"] <= 1.0:
        raise ValueError("skip_known must be in (0, 1]; 1.0 generates every view")
    if s["max_depth"] < 0 or min(s["max_nodes"], s["max_views"], s["render_w"], s["render_h"]) < 1:
        raise ValueError("caps and render size must be positive")
    return s


def skip_reason(known, empty, skip_known):
    """D3: None (generate) or the reason a view is skipped; skip_known >= 1 generates everything."""
    if skip_known >= 1.0:
        return None
    if empty >= EMPTY_SKIP:
        return "empty (sky)"
    if known > skip_known:
        return f"known {known * 100:.0f} %"
    return None


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def cam_R(yaw, pitch=0.0, roll=0.0):
    """rub rotation in W: yaw about +Y (0 = raw +Z forward, + turns left), then pitch (+ up), then roll."""
    return gt.rot_y(yaw) @ gt.rot_x(pitch) @ rot_z(roll)


def vfov(hfov, aspect=16 / 9):
    return math.degrees(2 * math.atan(math.tan(math.radians(hfov) / 2) / aspect))


# ------------------------------------------------------------------------------------- D1: fixed full-sphere layout
FIB_N = 2000                     # directions of the Fibonacci sphere the coverage is measured on


def fib_sphere(n=FIB_N):
    """n evenly spread unit directions in the node frame (forward -Z, up +Y, left -X)."""
    i = np.arange(n) + 0.5
    y = 1.0 - 2.0 * i / n
    r = np.sqrt(np.clip(1.0 - y * y, 0.0, None))
    phi = math.pi * (3.0 - math.sqrt(5.0)) * i
    return np.stack([r * np.cos(phi), y, r * np.sin(phi)], axis=1)


def in_view(dirs, yaw, pitch, fov_h, roll=0.0, aspect=16 / 9):
    """Which unit directions (node frame) fall inside the 16:9 frustum of the view (yaw, pitch, roll)."""
    c = np.asarray(dirs, float) @ cam_R(yaw, pitch, roll)          # rows = R.T @ d: camera coords, looks -Z
    z = -c[:, 2]
    th = math.tan(math.radians(fov_h) / 2)
    tv = th / aspect
    return (z > 1e-9) & (np.abs(c[:, 0]) <= th * z + 1e-9) & (np.abs(c[:, 1]) <= tv * z + 1e-9)


def ring_count(fov_h, overlap=0.5):
    """Views of a horizontal ring: yaw step fov_h * (1 - overlap), rounded up to an even count (straight back)."""
    n = max(2, math.ceil(360.0 / (fov_h * (1.0 - overlap)) - 1e-9))
    return n + n % 2


def _row_rule(pitch, fov_h, overlap):
    """Fewest views of a row at ``pitch`` whose neighbouring axes are at most fov_h * (1 - overlap) apart."""
    s = math.sin(math.radians(fov_h * (1.0 - overlap)) / 2) / max(math.cos(math.radians(pitch)), 1e-9)
    return max(1, math.ceil(360.0 / (2 * math.degrees(math.asin(min(1.0, s)))) - 1e-9))


def _row(prefix, pitch, n):
    """A row of n evenly spaced views from yaw 0 (forward), in the order F, R, L, R2, L2, ... B (+ yaw = left)."""
    step = 360.0 / n
    out = [(prefix + "F", 0.0, pitch)]
    for k in range(1, n // 2 + 1):
        for side, sgn in (("R", -1.0), ("L", 1.0)):
            if len(out) == n:
                break
            yaw = sgn * k * step
            if abs(abs(yaw) - 180.0) < 1e-6:
                out.append((prefix + "B", 180.0, pitch))
            else:
                out.append((prefix + side + ("" if k == 1 else str(k)), yaw, pitch))
    return out


def _hemisphere(fov_h, overlap, row_overlap, pts, covered, sign):
    """Rows above (sign +1) or below (-1) the ring, then the cap U / D: each row steps fov_v * (1 - row_overlap) in
    pitch and holds the fewest views (starting from the overlap rule) that leave no gap below it on the Fibonacci
    sphere; the cap is a single view at +-90 when it closes the rest and overlaps the last row by row_overlap."""
    fv = vfov(fov_h)
    step_p = fv * (1.0 - row_overlap)
    el = sign * np.degrees(np.arcsin(np.clip(pts[:, 1], -1, 1)))
    hemi = el > 1e-9
    cap = "U" if sign > 0 else "D"
    views, prev, k = [], 0.0, 1
    while not covered[hemi].all():
        if prev + step_p >= 90.0 - 1e-9:
            m = in_view(pts, 0.0, sign * 90.0, fov_h)
            if (covered | m)[hemi].all():
                views.append((cap, 0.0, sign * 90.0))
                covered = covered | m
                break
        p = min(prev + step_p, 90.0)
        band = hemi if p + fv / 2 >= 90.0 else hemi & (el <= p + 1e-9)
        for n in range(_row_rule(p, fov_h, overlap), 65):
            row = _row(f"{cap}{k}", sign * p, n)
            m = np.zeros(len(pts), bool)
            for _, y, q in row:
                m |= in_view(pts, y, q, fov_h)
            if (covered | m)[band].all():
                break
        else:
            raise RuntimeError(f"no row at pitch {p:.1f} closes the band for FOV {fov_h}")
        views += row
        covered = covered | m
        prev, k = p, k + 1
    return views, covered


def sphere_views(fov_h, overlap=0.5, row_overlap=0.2, n_pts=FIB_N):
    """D1 + D2: [(dir, yaw_deg, pitch_deg)] relative to the node's forward (+ yaw = left, + pitch = up), in the
    in-node order: ring F R L R2 L2 ... B, upper rows (U1F U1R ...) and U, lower rows (D1F ...) and D.
    Every direction of the Fibonacci sphere falls inside at least one view."""
    pts = fib_sphere(n_pts)
    ring = _row("", 0.0, ring_count(fov_h, overlap))
    covered = np.zeros(len(pts), bool)
    for _, y, p in ring:
        covered |= in_view(pts, y, p, fov_h)
    up, covered = _hemisphere(fov_h, overlap, row_overlap, pts, covered, +1)
    down, covered = _hemisphere(fov_h, overlap, row_overlap, pts, covered, -1)
    if not covered.all():
        raise RuntimeError(f"layout for FOV {fov_h} leaves {int((~covered).sum())} directions uncovered")
    return ring + up + down


def sphere_layout(fov_h, overlap=0.5, row_overlap=0.2):
    """D1: the fixed full-sphere layout of a node with horizontal FOV ``fov_h`` (16:9) as [(yaw_deg, pitch_deg)],
    relative to the node's forward direction (+ yaw = left, + pitch = up), in the in-node order of D2."""
    return [(y, p) for _, y, p in sphere_views(fov_h, overlap, row_overlap)]


def layout_coverage(views, fov_h, n_pts=FIB_N):
    """Share of the Fibonacci sphere inside at least one of views = [(yaw, pitch)] (or (yaw, pitch, fov))."""
    pts = fib_sphere(n_pts)
    m = np.zeros(len(pts), bool)
    for v in views:
        m |= in_view(pts, v[0], v[1], v[2] if len(v) > 2 else fov_h)
    return float(m.mean())


def horiz(v):
    v = np.array([v[0], 0.0, v[2]], float)
    return v / np.linalg.norm(v)


def yaw_of(fwd):
    return math.degrees(math.atan2(-fwd[0], -fwd[2]))


def step_rule(free):
    """(step, may walk): step = 30 % of the free distance clipped to 0.5..3 m; walk only if free >= 1.5 steps."""
    step = gt.STEP_MAX if not np.isfinite(free) else float(np.clip(gt.STEP_SHARE * free, gt.STEP_MIN, gt.STEP_MAX))
    return step, bool(free >= gt.WALK_MIN_STEPS * step)


def is_ring_dir(d):
    """A view of the horizontal ring: F, FW (trunk), R, L, R2, L2, ..., B."""
    return d in ("F", "FW", "B") or (d[:1] in ("R", "L") and (len(d) == 1 or d[1:].isdigit()))


def ring_key(d):
    """Sibling rank of a ring direction: F, FW, R, L, R2, L2, ..., B."""
    if d in ("F", "FW"):
        return (0, 0 if d == "F" else 1)
    if d == "B":
        return (999, 0)
    return (1 if len(d) == 1 else int(d[1:]), 0 if d[0] == "R" else 1)


def node_layout(fov, S, photo=None):
    """[(dir, yaw, pitch, roll, fov)] of a node in its order; ``photo`` = (yaw, pitch, roll, fov) relative to the
    trunk's forward: it is view 1, in place of F when the trunk FOV is the photo's, else followed by FW."""
    lay = [(d, y, p, 0.0, float(fov)) for d, y, p in sphere_views(float(fov), S["overlap"], S["row_overlap"])]
    if photo is None:
        return lay
    ph = ("F",) + tuple(float(x) for x in photo)
    if abs(float(fov) - float(photo[3])) < 0.5:
        return [ph] + lay[1:]
    return [ph, ("FW",) + lay[0][1:]] + lay[1:]


def in_frustum(dirs, R, fov_h, aspect=16 / 9):
    """Unit directions inside the 16:9 frustum of a rub camera with rotation R (same frame as dirs)."""
    c = np.asarray(dirs, float) @ np.asarray(R, float)
    z = -c[:, 2]
    th = math.tan(math.radians(fov_h) / 2)
    return (z > 1e-9) & (np.abs(c[:, 0]) <= th * z + 1e-9) & (np.abs(c[:, 1]) <= th / aspect * z + 1e-9)


def bfs_problems(nodes, views):
    """Breadth-first order of nodes (children of earlier nodes first, siblings F R L B) and of view numbers."""
    probs = []
    idx = {n["id"]: i for i, n in enumerate(nodes)}
    last = (-1, -1)
    for i, n in enumerate(nodes):
        if i == 0:
            if n["parent"] is not None:
                probs.append(f"{n['id']}: the root has a parent")
            continue
        p = idx.get(n["parent"])
        if p is None or p >= i:
            probs.append(f"{n['id']}: parent is not before it")
            continue
        if n["depth"] != nodes[p]["depth"] + 1:
            probs.append(f"{n['id']}: depth is not parent + 1")
        d = str(n["via_view"]).split("-")[-1]
        key = (p,) + (ring_key(d) if is_ring_dir(d) else (9999, 0))
        if key <= last:
            probs.append(f"{n['id']}: not breadth-first (parent {n['parent']}, via {n['via_view']})")
        last = key
    seq = []
    for n in nodes:
        seq += [v["order"] for v in views if v["node"] == n["id"] and v["order"] is not None]
    if seq != list(range(1, len(seq) + 1)):
        probs.append(f"view numbers are not 1..N node by node: {seq[:12]}...")
    return probs


def colour_of(order, n):
    return [round(c / 255.0, 4) for c in gt.turbo(gt.colour_param(order, n))]


def colour_problems(views):
    gen = sorted((v for v in views if v["order"] is not None), key=lambda v: v["order"])
    n = len(gen)
    probs = [f"{v['id']}: colour {v['color']} is not turbo({v['order']}/{n})" for v in gen
             if np.abs(np.array(v["color"]) - colour_of(v["order"], n)).max() > 2e-3]
    cold = [v["color"][2] - v["color"][0] for v in (gen[0], gen[-1])] if n else []
    if n > 1 and not cold[0] > cold[1]:
        probs.append("early is not cold or late is not warm")
    return probs


# ---------------------------------------------------------------------------------------------- known share (W)
def backproject(cam, depth):
    jj, ii = np.nonzero(np.isfinite(depth))
    d = cam.pixel_rays(ii + 0.5, jj + 0.5) * depth[jj, ii][:, None].astype(np.float64)
    return d @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]


def seen_mask(cam, depth, pts):
    """Points that are visible in (cam, depth): inside the image, in front, and not behind its surface (z-buffer)."""
    u, v, z = cam.project(pts)
    with np.errstate(invalid="ignore"):
        ok = (z > NEAR) & (u >= 0) & (u < cam.width) & (v >= 0) & (v < cam.height)
    out = np.zeros(len(pts), bool)
    k = np.nonzero(ok)[0]
    dz = depth[v[k].astype(int), u[k].astype(int)]
    with np.errstate(invalid="ignore"):
        out[k] = np.isfinite(dz) & (z[k] <= dz * (1 + gt.TOL_REL) + gt.TOL_ABS)
    return out


def known_share(cam, depth, earlier):
    """(known, empty): share of the non-empty pixels whose surface point is seen by an earlier view; empty share."""
    pts = backproject(cam, depth)
    empty = 1.0 - len(pts) / depth.size
    if not len(pts):
        return 0.0, 1.0
    k = np.zeros(len(pts), bool)
    for c, d in earlier:
        rest = np.nonzero(~k)[0]
        if not len(rest):
            break
        k[rest] = seen_mask(c, d, pts[rest])
    return float(k.mean()), float(empty)


def central_free(depth):
    h, w = depth.shape
    c = depth[int(h * (0.5 - CENTRE / 2)):int(math.ceil(h * (0.5 + CENTRE / 2))),
              int(w * (0.5 - CENTRE / 2)):int(math.ceil(w * (0.5 + CENTRE / 2)))]
    c = c[np.isfinite(c)]
    return float(np.median(c)) if len(c) else float("inf")


def plan_cam(c2w, fov):
    return gt.make_cam(c2w, fov, gt.PLAN_W, gt.PLAN_H)


# ------------------------------------------------------------------------------------------------------------- pose
def densest_yaw(scene):
    p = scene.pos.astype(np.float64)
    r = np.linalg.norm(p, axis=1)
    el = np.degrees(np.arcsin(np.clip(p[:, 1] / np.maximum(r, 1e-9), -1, 1)))
    m = (r > 2) & (r < 40) & (np.abs(el) < 20)
    yaw = np.degrees(np.arctan2(-p[m, 0], -p[m, 2]))
    hist, edges = np.histogram(yaw, bins=36, range=(-180, 180))
    k = int(np.argmax(hist))
    return float(0.5 * (edges[k] + edges[k + 1]))


def cmd_pose(args):
    ident = json.loads((OUT / "ident.json").read_text(encoding="utf-8"))[gt.PLY.name]
    scene, info = gt.load_scene()
    if args.fallback:
        name, matched = gt.PHOTO.name, False
        yaw, pitch, roll, hf = densest_yaw(scene), 0.0, 0.0, 60.0
    else:
        name, matched = ident["best_photo"], True
        r = ident["refined"]
        yaw, pitch, roll, hf = r["yaw"], r["pitch"], r["roll"], r["hfov"]
    c2w = gt.c2w_of(cam_R(yaw, pitch, roll), np.zeros(3))
    t1 = time.perf_counter()
    rgb, dep = gt.alpha_render(scene, gt.make_cam(c2w, hf, gt.W, gt.H), near=NEAR)
    rt = time.perf_counter() - t1
    photo = Image.open(gt.PLY.parent / name).convert("RGB")
    big = np.asarray(photo.resize((gt.W, gt.H), Image.LANCZOS), float) / 255.0
    g_r, g_p = gt.grey(rgb), gt.grey(big)
    s_grey = gt.ncc(g_r, g_p, np.ones_like(g_r, bool))
    e_r, e_p = (np.hypot(*np.gradient(g)) for g in (g_r, g_p))
    s_edge = gt.ncc(e_r, e_p, np.ones_like(e_r, bool))
    print(f"render #1 {gt.W}x{gt.H}: {rt:.1f} s; photo {name}; grey NCC {s_grey:.3f}, edge NCC {s_edge:.3f}")
    show = OUT / "show"
    show.mkdir(parents=True, exist_ok=True)
    over = big.copy()
    e = e_r > np.percentile(e_r, 90)
    over[e] = [1.0, 0.1, 0.6]
    pad, top = 12, 44
    W, H = gt.W, gt.H
    canvas = Image.new("RGB", (3 * W + 4 * pad, H + top + 120), (250, 250, 250))
    dr = ImageDraw.Draw(canvas)
    heads = [f"Фото {name[-21:-5]}", "Рендер #1 из splats-1.ply, та же камера", "Фото + контуры рендера #1"]
    for i, im in enumerate([big, rgb, over]):
        canvas.paste(Image.fromarray(np.uint8(np.clip(im, 0, 1) * 255)), (pad + i * (W + pad), top))
        dr.text((pad + i * (W + pad), 10), heads[i], fill=(20, 20, 20), font=gt.font(22, True))
    l1 = (f"Узел 0: камера в начале координат сцены, рыскание {yaw:.0f}°, тангаж {pitch:.0f}°, крен {roll:.0f}°, "
          f"гор. угол {hf:.0f}°. Совпадение контуров (NCC) {s_edge:.2f}, яркости {s_grey:.2f}.")
    if not matched:
        l2 = ("Из начала координат ни одно из 6 фото не совпало (NCC контуров ≤ 0,26). По содержимому это мир 0d136f\n"
              "(черепа и мост-позвоночник за 6–10 м); узел 0 = начало координат, взгляд в самую плотную сторону, 60°.")
    elif name != gt.PHOTO.name:
        l2 = (f"splats-1.ply сделан не из 0d136f, а из фото {name[-21:-5]}: сцена осталась splats-1.ply, "
              f"узел 0 = это фото.")
    else:
        l2 = "splats-1.ply сделан из фото 0d136f."
    dr.text((pad, top + H + 10), l1, fill=(20, 20, 20), font=gt.font(18))
    dr.text((pad, top + H + 40), l2, fill=(150, 20, 20), font=gt.font(18, True))
    canvas.save(show / "t0_photo_vs_render.png")
    pose = {"photo": name, "matched": matched, "yaw": yaw, "pitch": pitch, "roll": roll, "hfov": hf,
            "c2w_world": c2w.tolist(), "ncc_grey": round(s_grey, 4), "ncc_edge": round(s_edge, 4),
            "ident_edge_ncc": ident["refined"]["edge_ncc"], "render_s": round(rt, 1), "w": W, "h": H, "scene": info}
    (OUT / "pose.json").write_text(json.dumps(pose, indent=1), encoding="utf-8")
    print(f"wrote {show / 't0_photo_vs_render.png'} and {OUT / 'pose.json'}")


# ---------------------------------------------------------------------------------------------------------- planner
def out_dir(args):
    o = getattr(args, "out", None)
    return Path(o) if o else OUT


def read_pose(out):
    p = out / "pose.json"
    return json.loads((p if p.exists() else OUT / "pose.json").read_text(encoding="utf-8"))


def is_ring_view(d, pitch, trunk, photo_is_f):
    """A view children may walk along: a pitch-0 ring view; at the trunk the photo only when it took F's place."""
    if trunk and d == "F":
        return bool(photo_is_f)
    return is_ring_dir(d) and abs(pitch) < 1e-9


def view_c2w(node, yaw, pitch):
    R = gt.rot_y(node["base"] + yaw) @ gt.rot_x(pitch)
    return gt.c2w_of(R, node["pos"] + gt.OFFSET * (R @ np.array([0.0, 0.0, -1.0])))


def photo_rel(pose, base):
    """(yaw, pitch, roll, fov) of the photo relative to the trunk's forward."""
    yaw = (float(pose.get("yaw", base)) - base + 180.0) % 360.0 - 180.0
    return (yaw, float(pose.get("pitch", 0.0)), float(pose.get("roll", 0.0)), float(pose["hfov"]))


class Planner:
    def __init__(self, scene, pose, S):
        self.scene, self.pose, self.S = scene, pose, S
        self.nodes, self.views, self.gen, self.log = [], [], [], []
        self.full, self.n_renders, self.render_s = False, 0, 0.0
        self.pts = fib_sphere()

    def depth(self, c2w, fov):
        cam = plan_cam(c2w, fov)
        t = time.perf_counter()
        _, dep = gt.alpha_render(self.scene, cam, near=NEAR)
        self.render_s += time.perf_counter() - t
        self.n_renders += 1
        return cam, dep

    def grow(self, node):
        """All views of the node's layout, each rendered once; False (and nothing kept) if the view cap cuts it."""
        S, trunk = self.S, node["depth"] == 0
        g0, v0 = len(self.gen), len(self.views)
        photo = photo_rel(self.pose, node["base"]) if trunk else None
        Rb = gt.rot_y(node["base"])
        pts = self.pts @ Rb.T                                  # the node's Fibonacci sphere in W
        seen = np.zeros(len(pts), bool)
        for d, yaw, pitch, roll, fov in node_layout(node["fov"], S, photo):
            c2w = np.array(self.pose["c2w_world"]) if (trunk and d == "F") else view_c2w(node, yaw, pitch)
            cam, dep = self.depth(c2w, fov)
            known, empty = known_share(cam, dep, self.gen)
            reason = None if trunk else skip_reason(known, empty, S["skip_known"])
            if reason is None and len(self.gen) >= S["max_views"]:
                del self.gen[g0:], self.views[v0:]
                self.full = True
                self.log.append(f"cap: {S['max_views']} generated views reached in {node['id']} at {d}; "
                                f"{node['id']} dropped whole")
                return False
            m = in_frustum(pts, c2w[:3, :3], fov)
            covers = float((m & ~seen).mean())
            seen |= m
            order = len(self.gen) + 1 if reason is None else None
            view = {"id": f"{node['id']}-{d}", "node": node["id"], "dir": d, "order": order, "known": known,
                    "empty": empty, "fov": fov, "c2w": c2w, "depth": dep, "after": len(self.gen), "yaw": yaw,
                    "pitch": pitch, "skip_reason": reason, "covers": covers, "level": node["depth"],
                    "ring": is_ring_view(d, pitch, trunk, trunk and abs(node["fov"] - photo[3]) < 0.5)}
            if order:
                self.gen.append((cam, dep))
            self.views.append(view)
            print(f"  {view['id']:9s} #{order or '-':<4} known {known:.2f} empty {empty:.2f} "
                  f"{reason or ('photo' if trunk and d == 'F' else 'gen')}  [{self.n_renders} renders, "
                  f"{self.render_s:.0f} s]", flush=True)
        node["coverage"] = float(seen.mean())
        return True

    def children(self, node, queue):
        """Children walk along the node's generated ring views (F, R, L, R2, ..., B) by the step rule."""
        if node["depth"] >= self.S["max_depth"]:
            return
        for v in [v for v in self.views if v["node"] == node["id"] and v["order"] and v["ring"]]:
            free = central_free(v["depth"])
            step, ok = step_rule(free)
            if not ok:
                self.log.append(f"{v['id']}: no walk, free {free:.2f} m < 1.5 steps of {step:.2f} m (wall)")
                continue
            fwd = horiz(-v["c2w"][:3, 2])
            pos = node["pos"] + step * fwd
            near = [n["id"] for n in self.nodes if np.linalg.norm(n["pos"] - pos) < gt.NEAR_NODE_STEPS * step]
            if near:
                self.log.append(f"{v['id']}: no walk, within 0.6 steps of {near}")
                continue
            if len(self.nodes) >= self.S["max_nodes"]:
                self.log.append(f"cap: {self.S['max_nodes']} nodes, no child via {v['id']}")
                continue
            child = {"id": f"N{len(self.nodes)}", "parent": node["id"], "depth": node["depth"] + 1,
                     "via_view": v["id"], "pos": pos, "fwd": fwd, "base": yaw_of(fwd), "free": free, "step": step,
                     "fov": fov_for_depth(self.S["fov_schedule"], node["depth"] + 1, self.pose["hfov"])}
            self.nodes.append(child)
            queue.append(child)
            self.log.append(f"{v['id']}: walk {step:.2f} m (free {free:.2f} m) -> {child['id']}")

    def run(self):
        c2w0 = np.array(self.pose["c2w_world"])
        f0 = horiz(-c2w0[:3, 2])
        root = {"id": "N0", "parent": None, "depth": 0, "via_view": None, "pos": c2w0[:3, 3].copy(), "fwd": f0,
                "base": yaw_of(f0), "fov": fov_for_depth(self.S["fov_schedule"], 0, self.pose["hfov"])}
        self.nodes.append(root)
        queue = deque([root])
        while queue:
            node = queue.popleft()
            if self.full:
                self.log.append(f"cap: {node['id']} not grown (view cap)")
            else:
                print(f"{node['id']} depth {node['depth']} fov {node['fov']:.1f} at "
                      f"{np.round(node['pos'], 2).tolist()}", flush=True)
                if self.grow(node):
                    self.children(node, queue)
                    continue
            self.nodes = [n for n in self.nodes if n["id"] != node["id"]]
        if not self.full:
            self.log.append(f"tree ended by itself: {len(self.gen)} generated views, {len(self.nodes)} nodes")


def level_stats(P):
    """Per level: FOV, nodes, layout views per node, views, generated, skipped."""
    out = {}
    for n in P.nodes:
        s = out.setdefault(str(n["depth"]), {"fov": round(n["fov"], 2), "nodes": 0, "views": 0, "generated": 0,
                                              "skipped": 0})
        mine = [v for v in P.views if v["node"] == n["id"]]
        s["nodes"] += 1
        s["views"] += len(mine)
        s["generated"] += sum(1 for v in mine if v["order"])
        s["skipped"] += sum(1 for v in mine if not v["order"])
        s["per_node"] = len(mine)
    return out


def tree_json(P, photo):
    n, S = len(P.gen), P.S
    views = [{"id": v["id"], "node": v["node"], "dir": v["dir"], "order": v["order"], "skipped": v["order"] is None,
              "known": round(v["known"], 4), "empty": round(v["empty"], 4), "fov_h_deg": round(float(v["fov"]), 4),
              "w": S["render_w"], "h": S["render_h"], "c2w": np.round(matrix_to_blender(v["c2w"]), 7).tolist(),
              "image": f"views/{v['order']:03d}_{v['id']}.png" if v["order"] else None,
              "color": colour_of(v["order"], n) if v["order"] else GREY, "level": v["level"],
              "yaw_deg": round(float(v["yaw"]), 4), "pitch_deg": round(float(v["pitch"]), 4),
              "skip_reason": v["skip_reason"], "covers": round(v["covers"], 4)} for v in P.views]
    nodes = [{"id": nd["id"], "parent": nd["parent"], "depth": nd["depth"], "via_view": nd["via_view"],
              "position": np.round(to_blender(nd["pos"]), 6).tolist(),
              "forward": np.round(to_blender(nd["fwd"]), 7).tolist(), "level": nd["depth"],
              "fov_h_deg": round(float(nd["fov"]), 4), "coverage": round(nd.get("coverage", 0.0), 4)}
             for nd in P.nodes]
    return {"version": 2, "settings": S, "ply": str(gt.PLY), "photo": str(gt.PLY.parent / photo),
            "points": "points.npz", "n_generated": n, "fov_schedule": S["fov_schedule"], "nodes": nodes,
            "views": views}


SETTINGS_FLAGS = {"fov_schedule": str, "overlap": float, "row_overlap": float, "skip_known": float, "max_depth": int,
                  "max_nodes": int, "max_views": int, "render_w": int, "render_h": int}


def cmd_plan(args):
    out = out_dir(args)
    out.mkdir(parents=True, exist_ok=True)
    spath = getattr(args, "settings", None) or out / "settings.json"
    S = load_settings(spath, **{k: getattr(args, k, None) for k in SETTINGS_FLAGS})
    if not (out / "settings.json").exists():
        (out / "settings.json").write_text(json.dumps(S, indent=1), encoding="utf-8")
    pose = read_pose(out)
    if not (out / "pose.json").exists():
        (out / "pose.json").write_text(json.dumps(pose, indent=1), encoding="utf-8")
    scene, info = gt.load_scene()
    print(f"settings {json.dumps(S)}", flush=True)
    print("layout per level: " + ", ".join(
        f"L{d} {fov_for_depth(S['fov_schedule'], d, pose['hfov']):.1f} deg -> "
        f"{len(node_layout(fov_for_depth(S['fov_schedule'], d, pose['hfov']), S, None if d else photo_rel(pose, 0)))}"
        f" views" for d in range(S["max_depth"] + 1)), flush=True)
    t0 = time.perf_counter()
    P = Planner(scene, pose, S)
    P.run()
    dt = time.perf_counter() - t0
    tree = tree_json(P, pose["photo"])
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False), encoding="utf-8")
    np.savez_compressed(out / "plan.npz", ids=np.array([v["id"] for v in P.views]),
                        depth=np.stack([v["depth"] for v in P.views]).astype(np.float32),
                        after=np.array([v["after"] for v in P.views]))
    rng = np.random.default_rng(0)
    sel = np.sort(rng.choice(len(scene.pos), size=min(900_000, len(scene.pos)), replace=False))
    np.savez_compressed(out / "points.npz", P=to_blender(scene.pos[sel]).astype(np.float32),
                        C=np.uint8(np.round(np.clip(0.5 + 0.28209479 * scene.f_dc[sel], 0, 1) * 255)))
    skips = {}
    for v in P.views:
        if v["order"] is None:
            k = v["skip_reason"].split()[0]
            skips[k] = skips.get(k, 0) + 1
    summary = {"plan_s": round(dt, 1), "plan_renders": P.n_renders, "plan_render_s": round(P.render_s, 1),
               "plan_res": [gt.PLAN_W, gt.PLAN_H], "nodes": len(P.nodes), "generated": len(P.gen),
               "skipped": skips, "levels": level_stats(P),
               "coverage": {n["id"]: round(n.get("coverage", 0.0), 4) for n in P.nodes},
               "depth_max": max(n["depth"] for n in P.nodes), "cap_cut": any(s.startswith("cap") for s in P.log),
               "settings": S, "log": P.log, "reasons": {v["id"]: v["skip_reason"] for v in P.views}}
    (out / "plan_log.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print("views per level: " + "; ".join(f"L{d} fov {s['fov']}: {s['nodes']} nodes x {s['per_node']} = {s['views']}"
                                          f" (gen {s['generated']}, skip {s['skipped']})"
                                          for d, s in summary["levels"].items()))
    print(json.dumps({k: summary[k] for k in summary if k not in ("reasons", "log", "settings")},
                     ensure_ascii=False)[:2500])
    print("cap log: " + " | ".join(s for s in P.log if s.startswith("cap"))[:800] if summary["cap_cut"]
          else "no cap cut the tree")


# ----------------------------------------------------------------------------------------------------------- render
def cmd_render(args):
    out = out_dir(args)
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    scene, _ = gt.load_scene()
    (out / "views").mkdir(parents=True, exist_ok=True)
    times = []
    for v in sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"]):
        png = out / v["image"]
        if png.exists() and not args.force:
            continue
        c2w = np.asarray(v["c2w"], np.float64)
        if tree.get("version", 2) >= 3:                 # v3: corrected frame -> the S15 Blender frame first
            c2w = np.asarray(tree["frame_fix"], np.float64).T @ c2w
        cam = gt.make_cam(matrix_from_blender(c2w), v["fov_h_deg"], v["w"], v["h"])
        t = time.perf_counter()
        rgb, dep = gt.alpha_render(scene, cam, near=NEAR)
        times.append(time.perf_counter() - t)
        Image.fromarray(np.uint8(np.round(np.clip(rgb, 0, 1) * 255))).save(png)
        np.save(str(png)[:-4] + "_depth.npy", dep.astype(np.float16))
        print(f"#{v['order']:3d} {v['id']:7s} {times[-1]:.1f} s", flush=True)
    if times:
        log = {"views": len(times), "w": tree["views"][0]["w"], "h": tree["views"][0]["h"],
               "mean_s": round(float(np.mean(times)), 2), "max_s": round(float(np.max(times)), 2)}
        (out / "render_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
        print(log)


# ------------------------------------------------------------------------------------------------------------- show
def _geom(v):
    m = np.array(v["c2w"])
    return m[:3, 3], -m[:3, 2]


class Map2D:
    """World plane (a, b) -> image (x right = +a, y down = -b)."""

    def __init__(self, lo, hi, size, pad=30, head=0):
        self.lo, self.hi, self.pad, self.head = np.asarray(lo, float), np.asarray(hi, float), pad, head
        self.s = (size - 2 * pad) / float(max(self.hi - self.lo))
        self.w = int((self.hi[0] - self.lo[0]) * self.s) + 2 * pad
        self.h = int((self.hi[1] - self.lo[1]) * self.s) + 2 * pad + head

    def __call__(self, a, b):
        return (self.pad + (a - self.lo[0]) * self.s, self.head + self.pad + (self.hi[1] - b) * self.s)

    def raster(self, a, b, col, order):
        img = np.full((self.h, self.w, 3), 18, np.uint8)
        x, y = self(a, b)
        x, y = x.astype(int), y.astype(int)
        m = (x >= 0) & (x < self.w) & (y >= self.head) & (y < self.h)
        o = np.argsort(order[m])
        img[y[m][o], x[m][o]] = (col[m][o] * 0.6).astype(np.uint8)
        return Image.fromarray(img)


def _label(dr, xy, text, size, fill=(255, 255, 255)):
    dr.text(xy, text, fill=fill, font=gt.font(size, True), anchor="mm", stroke_width=max(2, size // 8),
            stroke_fill=(0, 0, 0))


def draw_tree(base, mp, tree, plane, upto, newest=None, L=2.0, fs=16):
    """Wedges of the generated views with order <= upto, branch lines and node ids on a copy of ``base``."""
    im = base.convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    nodes = {n["id"]: n for n in tree["nodes"]}
    shown = {v["node"] for v in tree["views"] if v["order"] and v["order"] <= upto}
    for n in tree["nodes"]:
        if n["parent"] and n["id"] in shown:
            p = nodes[n["parent"]]
            dr.line([mp(*plane(np.array(p["position"]))), mp(*plane(np.array(n["position"])))], fill=(255, 255, 255, 255),
                    width=5)
    labels = []
    for v in sorted((v for v in tree["views"] if v["order"] and v["order"] <= upto), key=lambda v: v["order"]):
        pos, fwd = _geom(v)
        col = tuple(int(c * 255) for c in v["color"])
        new = v["order"] == newest
        a0, b0 = plane(pos)
        da, db = plane(pos + fwd) - np.array(plane(pos))
        nrm = math.hypot(da, db)
        if plane.top and abs(fwd[2]) > 0.26:      # U/D in the top view: a ring and an arrow on the number
            r = 0.18 * L * mp.s
            x, y = mp(a0, b0)
            dr.ellipse([x - r, y - r, x + r, y + r], outline=col + (255,), width=5 if new else 3)
            labels.append(((x + (r + fs * 0.6) * (1 if fwd[2] > 0 else -1), y - (r + 4) * (1 if fwd[2] > 0 else -1)),
                           f"{v['order']}{'↑' if fwd[2] > 0 else '↓'}", new))
            continue
        if nrm < 0.3:
            continue
        ang = math.atan2(db, da)
        half = math.radians(v["fov_h_deg"] if plane.top else vfov(v["fov_h_deg"])) / 2
        length = L * (1.25 if new else 1.0)
        pts = [mp(a0, b0)] + [mp(a0 + length * math.cos(ang + s * half), b0 + length * math.sin(ang + s * half))
                              for s in np.linspace(-1, 1, 7)]
        dr.polygon(pts, fill=col + (150 if new else 70,), outline=col + (255,), width=4 if new else 2)
        lab = 0.8 if plane.top else 0.6
        labels.append((mp(a0 + lab * length * math.cos(ang), b0 + lab * length * math.sin(ang)), str(v["order"]), new))
    im = Image.alpha_composite(im, ov)
    dr = ImageDraw.Draw(im)
    for n in tree["nodes"]:
        if n["id"] in shown:
            x, y = mp(*plane(np.array(n["position"])))
            dr.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(255, 255, 255), outline=(0, 0, 0))
            _label(dr, (x - 16, y + 16), n["id"], fs - 2, (255, 230, 120))
    for xy, text, new in labels:
        _label(dr, xy, text, int(fs * (1.5 if new else 1.0)), (255, 255, 0) if new else (255, 255, 255))
    return im.convert("RGB")


class Plane:
    def __init__(self, top, f0=None, origin=None):
        self.top, self.f0, self.o = top, f0, origin

    def __call__(self, p):
        p = np.asarray(p, float)
        if self.top:
            return (p[..., 0], p[..., 1])
        q = p - self.o
        return (q[..., 0] * self.f0[0] + q[..., 1] * self.f0[1], p[..., 2])


def colour_bar(dr, x, y, w, n, fs=14):
    for i in range(w):
        dr.line([(x + i, y), (x + i, y + 14)], fill=gt.turbo(i / max(1, w - 1)))
    for k in sorted({1, max(1, n // 4), max(1, n // 2), max(1, 3 * n // 4), n}):
        xx = x + (k - 1) / max(1, n - 1) * (w - 1)
        dr.text((xx, y + 18), str(k), fill=(255, 255, 255), font=gt.font(fs), anchor="mt")


def cmd_show(args):
    out = out_dir(args)
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    z = np.load(out / "points.npz")
    P, C = z["P"].astype(np.float64), z["C"]
    gen = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    n = len(gen)
    npos = np.array([nd["position"] for nd in tree["nodes"]])
    p0 = npos[0]
    f0 = np.array(tree["nodes"][0]["forward"])
    f0 = np.array([f0[0], f0[1]]) / np.linalg.norm(f0[:2])
    span = max(float(np.ptp(npos[:, 0])), float(np.ptp(npos[:, 1])), 6.0)
    L = 0.12 * span + 1.0
    show = out / "show"
    show.mkdir(parents=True, exist_ok=True)
    # t1 top (Blender X right, Y up), points below eye + 2 m
    top = Plane(True)
    lo, hi = npos[:, :2].min(0) - L - 1.0, npos[:, :2].max(0) + L + 1.0
    sel = (P[:, 2] < p0[2] + 2.0) & (P[:, 2] > p0[2] - 15)
    mp = Map2D(lo, hi, 1400, head=60)
    base = mp.raster(P[sel, 0], P[sel, 1], C[sel], P[sel, 2])
    im = draw_tree(base, mp, tree, top, n, L=L, fs=18)
    dr = ImageDraw.Draw(im)
    dr.text((12, 10), f"Дерево роста сверху: {n} видов, {len(tree['nodes'])} узлов; номер = порядок генерации, "
            f"цвет от синего (ранние) к красному (поздние); кольцо со стрелкой = вверх/вниз", fill=(255, 255, 255),
            font=gt.font(18))
    colour_bar(dr, 12, 36, 300, n, 12)
    im.save(show / "t1_top.png")
    # t3 gif
    mp_g = Map2D(lo, hi, 720, pad=20, head=56)
    base_g = mp_g.raster(P[sel, 0], P[sel, 1], C[sel], P[sel, 2])
    frames = []
    for v in gen:
        fr = draw_tree(base_g, mp_g, tree, top, v["order"], newest=v["order"], L=L, fs=15)
        d = ImageDraw.Draw(fr)
        col = tuple(int(c * 255) for c in v["color"])
        d.rectangle([0, 0, fr.width, 50], fill=(0, 0, 0))
        d.rectangle([10, 10, 40, 40], fill=col)
        d.text((52, 8), f"Шаг {v['order']} из {n}: {v['id']}", fill=(255, 255, 255), font=gt.font(22, True))
        d.text((52, 33), "фото (не генерируется)" if v["order"] == 1 else f"известно {v['known'] * 100:.0f} %",
               fill=(220, 220, 220), font=gt.font(14))
        frames.append(fr.convert("P", palette=Image.ADAPTIVE, colors=128))
    frames[0].save(show / "t3_growth.gif", save_all=True, append_images=frames[1:],
                   duration=[900] + [450] * (len(frames) - 2) + [3000], loop=0, optimize=True)
    # t4 side: along node 0's forward (right = ahead), up = Blender Z
    side = Plane(False, f0, p0)
    a_all, _ = side(npos)
    r0 = np.array([f0[1], -f0[0]])
    lat = (npos[:, :2] - p0[:2]) @ r0
    lo_s = np.array([a_all.min() - L - 1, npos[:, 2].min() - 6])
    hi_s = np.array([a_all.max() + L + 1, npos[:, 2].max() + 6])
    ps_a, ps_b = side(P)
    plat = (P[:, :2] - p0[:2]) @ r0
    sel_s = (plat > lat.min() - 3) & (plat < lat.max() + 3)
    mp_s = Map2D(lo_s, hi_s, 1400, head=40)
    base_s = mp_s.raster(ps_a[sel_s], ps_b[sel_s], C[sel_s], -np.abs(plat[sel_s]))
    im = draw_tree(base_s, mp_s, tree, side, n, L=L, fs=18)
    dr = ImageDraw.Draw(im)
    dr.text((12, 10), "Вид сбоку (вправо = вперёд узла 0, вверх = вверх): клинья по вертикальному углу, видно U и D",
            fill=(255, 255, 255), font=gt.font(18))
    im.save(show / "t4_side.png")
    # t2 sheet
    tw, th, hd, cols = 320, 180, 26, 5
    rows = math.ceil(n / cols)
    sheet = Image.new("RGB", (cols * (tw + 14) + 10, rows * (th + hd + 8) + 50), (25, 25, 25))
    dr = ImageDraw.Draw(sheet)
    dr.text((10, 12), f"Все {n} видов по порядку (номер, узел-направление, доля известного в момент генерации)",
            fill=(255, 255, 255), font=gt.font(18))
    for i, v in enumerate(gen):
        x, y = 10 + (i % cols) * (tw + 14), 50 + (i // cols) * (th + hd + 8)
        col = tuple(int(c * 255) for c in v["color"])
        dr.rectangle([x, y, x + tw + 4, y + hd + th + 2], fill=col)
        sheet.paste(Image.open(out / v["image"]).convert("RGB").resize((tw, th), Image.LANCZOS), (x + 2, y + hd))
        txt = f"#{v['order']}  {v['id']}  " + ("фото" if v["order"] == 1 else f"известно {v['known'] * 100:.0f} %")
        dr.text((x + 6, y + 3), txt, fill=(0, 0, 0) if sum(col) > 380 else (255, 255, 255), font=gt.font(16, True))
    sheet.save(show / "t2_sheet.png")
    print("wrote t1_top.png t2_sheet.png t3_growth.gif t4_side.png in", show)


# ------------------------------------------------------------------------------------------------------------ check
def perturb(tree, how):
    gen = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    if how == "swap":          # swap the numbers of #3 and #4
        gen[2]["order"], gen[3]["order"] = gen[3]["order"], gen[2]["order"]
    elif how == "fov":         # the first view of a branch gets the trunk's FOV instead of its level's
        v = next(v for v in tree["views"] if v["node"] != "N0")
        v["fov_h_deg"] = gen[0]["fov_h_deg"]
    elif how == "back":        # #5 moved to the last node and pointed backwards
        m = np.array(gen[4]["c2w"])
        m[:3, :3] = m[:3, :3] @ np.diag([-1.0, 1.0, -1.0])
        m[:3, 3] = tree["nodes"][-1]["position"]
        gen[4]["c2w"] = m.tolist()
    elif how == "hole":        # the trunk loses its first upper row
        tree["views"] = [v for v in tree["views"] if not (v["node"] == "N0" and v["dir"].startswith("U1"))]
    return tree


def cmd_check(args):
    out = out_dir(args)
    tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    pose = read_pose(out)
    z = np.load(out / "plan.npz")
    depth = dict(zip([str(i) for i in z["ids"]], z["depth"]))
    after = dict(zip([str(i) for i in z["ids"]], z["after"].tolist()))
    how = getattr(args, "perturb", None)
    if how:
        tree = perturb(tree, how)
        print(f"NEGATIVE CONTROL: tree perturbed ({how})")
    S = load_settings(None, **(tree.get("settings") or {}))
    views, nodes = tree["views"], tree["nodes"]
    vid = {v["id"]: v for v in views}
    nid = {n["id"]: n for n in nodes}
    W_ = {v["id"]: matrix_from_blender(v["c2w"]) for v in views}
    gen = sorted((v for v in views if v["order"]), key=lambda v: v["order"])
    res = []

    def rule(name, probs):
        res.append(not probs)
        print(f"{'PASS' if not probs else 'FAIL'}  {name}" + ("" if not probs else ": " + "; ".join(probs[:4])))

    one = gen[0] if gen else None
    p1 = []
    if one is None or one["id"] != "N0-F":
        p1.append("#1 is not N0-F")
    elif np.abs(W_[one["id"]] - np.array(pose["c2w_world"])).max() > 1e-5 or abs(one["fov_h_deg"] - pose["hfov"]) > 1e-3:
        p1.append("#1 camera differs from pose.json")
    rule(f"#1 is the photo pose ({pose['photo']})", p1)
    sched = S["fov_schedule"]
    rule(f"views at level d use the scheduled FOV {schedule_text(sched)}; the photo keeps {pose['hfov']:.1f} deg",
         [f"{v['id']} {v['fov_h_deg']:.1f} deg" for v in views
          if abs(v["fov_h_deg"] - (pose["hfov"] if v["id"] == "N0-F" else
                                   fov_for_depth(sched, nid[v["node"]]["depth"], pose["hfov"]))) > 1e-3])
    cams = {v["id"]: plan_cam(W_[v["id"]], v["fov_h_deg"]) for v in views}
    earlier, pk = [], []
    for v in views:                                   # tree.json lists views in the order they were evaluated
        k, e = known_share(cams[v["id"]], depth[v["id"]], earlier[:after[v["id"]]])
        want = None if nid[v["node"]]["depth"] == 0 else skip_reason(k, e, S["skip_known"])
        if (want is None) != bool(v["order"]) or abs(k - v["known"]) > 0.01:
            pk.append(f"{v['id']} #{v['order']} known {k:.3f} (stored {v['known']:.3f}), empty {e:.2f}, "
                      f"rule says {want or 'generate'}")
        if v["order"]:
            earlier.append((cams[v["id"]], depth[v["id"]]))
    nskip = sum(v["order"] is None for v in views)
    rule(f"skips are only views over {S['skip_known']:.0%} known or empty, the trunk never skips "
         f"({nskip} skipped, recomputed)", pk)
    rule("all views of a node lie within 0.5 m of it",
         [f"{v['id']} {np.linalg.norm(W_[v['id']][:3, 3] - from_blender(nid[v['node']]['position'])):.2f} m"
          for v in views if np.linalg.norm(W_[v["id"]][:3, 3] - from_blender(nid[v["node"]]["position"])) > 0.5])
    po, pcov = [], []
    for n in nodes:
        mine = [v for v in views if v["node"] == n["id"]]
        base = yaw_of(from_blender(n["forward"]))
        trunk = n["depth"] == 0
        lay = node_layout(n["fov_h_deg"], S, photo_rel(pose, base) if trunk else None)
        same = [v["dir"] for v in mine] == [d for d, *_ in lay]
        if not same:
            po.append(f"{n['id']}: {' '.join(v['dir'] for v in mine)} is not the layout {' '.join(d for d, *_ in lay)}")
            lay = [(v["dir"], None, None, None, None) for v in mine]
        ords = [v["order"] for v in mine if v["order"]]
        if ords != sorted(ords):
            po.append(f"{n['id']}: numbers not ascending")
        pts = fib_sphere() @ gt.rot_y(base).T
        seen = np.zeros(len(pts), bool)
        for i, (v, (d, y, p, r, f)) in enumerate(zip(mine, lay)):
            R = W_[v["id"]][:3, :3]
            if same and not (trunk and d == "F"):
                if np.abs(R - gt.rot_y(base + y) @ gt.rot_x(p)).max() > 1e-4:
                    po.append(f"{v['id']}: camera is not yaw {y:.1f} pitch {p:.1f} of its node")
                if abs(v.get("yaw_deg", y) - y) > 1e-3 or abs(v.get("pitch_deg", p) - p) > 1e-3:
                    po.append(f"{v['id']}: yaw_deg/pitch_deg differ from the layout")
            m = in_frustum(pts, R, v["fov_h_deg"])
            if i and not (m & seen).any():
                po.append(f"{v['id']}: touches no earlier view of {n['id']}")
            seen |= m
        cov = float(seen.mean())
        if cov < COVERAGE_MIN or abs(cov - n.get("coverage", cov)) > 1e-3:
            pcov.append(f"{n['id']} {cov:.4f} (stored {n.get('coverage')})")
    rule("in-node layout and order: ring F R L ... B, upper rows and U, lower rows and D; each view touches an "
         "earlier one", po)
    rule(f"every node covers >= {COVERAGE_MIN:.0%} of its sphere (generated + skipped views)", pcov)
    pc = []
    for i, n in enumerate(nodes[1:], start=1):
        v = vid.get(n["via_view"])
        par = nid.get(n["parent"])
        if v is None or par is None or v["node"] != par["id"] or not v["order"]:
            pc.append(f"{n['id']}: via {n['via_view']} is not a generated view of its parent")
            continue
        has_fw = any(w["node"] == par["id"] and w["dir"] == "FW" for w in views)
        if not is_ring_view(v["dir"], v.get("pitch_deg", 0.0), par["depth"] == 0, not has_fw):
            pc.append(f"{n['id']}: via {v['id']} is not a ring view")
        cam = cams[v["id"]]
        pos, ppos = from_blender(n["position"]), from_blender(par["position"])
        u, vv, zz = cam.project(pos)
        free = central_free(depth[v["id"]])
        step, ok = step_rule(free)
        fwd = horiz(-W_[v["id"]][:3, 2])
        if not (zz[0] > 0 and 0 <= u[0] < cam.width and 0 <= vv[0] < cam.height):
            pc.append(f"{n['id']}: outside the frustum of {v['id']}")
        if not ok or abs(np.linalg.norm(pos - ppos) - step) > 0.01 or np.abs(pos - ppos - step * fwd).max() > 0.01:
            pc.append(f"{n['id']}: step {np.linalg.norm(pos - ppos):.2f} m vs rule {step:.2f} (free {free:.2f}, walk {ok})")
        if np.abs(from_blender(n["forward"]) - fwd).max() > 1e-3:
            pc.append(f"{n['id']}: forward is not the direction of {v['id']}")
        close = [m["id"] for m in nodes[:i] if np.linalg.norm(from_blender(m["position"]) - pos) < gt.NEAR_NODE_STEPS * step]
        if close:
            pc.append(f"{n['id']}: within 0.6 steps of {close}")
    rule("every child walks along a generated ring view of its parent, in free space, at the step rule", pc)
    pb = bfs_problems(nodes, views)
    if max(n["depth"] for n in nodes) > S["max_depth"] or len(nodes) > S["max_nodes"] or len(gen) > S["max_views"]:
        pb.append("cap exceeded")
    rule(f"BFS order and caps (depth <= {S['max_depth']}, nodes <= {S['max_nodes']}, views <= {S['max_views']})", pb)
    rule("colour is turbo over 1..N, monotonic in the number; skipped views grey",
         colour_problems(views) + [f"{v['id']} skipped but coloured" for v in views
                                   if v["order"] is None and v["color"] != GREY])
    ok = all(res)
    print(f"CHECK {'PASS' if ok else 'FAIL'}: {sum(res)}/{len(res)} rules")
    return 0 if ok else 1


def add_commands(sub):
    p = sub.add_parser("pose")
    p.add_argument("--fallback", action="store_true", help="no photo matched: densest direction, 60 deg")
    import growth_tree_s16 as g16  # lazy: growth_tree_s16 imports growth_tree
    g16.add_plan_args(sub.add_parser("plan", help="S16: thin CLI on gigasplat.plan.tree_plan.plan (tree.json v3)"))
    p = sub.add_parser("plan15", help="the S15 planner on the splats (tree.json v2)")
    p.add_argument("--settings", help="settings.json (default: <out>/settings.json if it exists, else the defaults)")
    p.add_argument("--fov-schedule", dest="fov_schedule",
                   help=f"FOV by branch level: 'FOV:levels,...', FOV in deg or 'photo', levels or '*' "
                        f"(default {DEFAULT_FOV_SCHEDULE})")
    for k, t in SETTINGS_FLAGS.items():
        if k != "fov_schedule":
            p.add_argument("--" + k.replace("_", "-"), dest=k, type=t)
    p.add_argument("--out")
    p = sub.add_parser("render")
    p.add_argument("--force", action="store_true")
    p.add_argument("--out")
    p = sub.add_parser("show")
    p.add_argument("--out")
    p = sub.add_parser("check")
    p.add_argument("--perturb", choices=["swap", "back", "fov", "hole"])
    p.add_argument("--out")
    return {"pose": cmd_pose, "plan": g16.cmd_plan, "plan15": cmd_plan, "render": cmd_render, "show": cmd_show,
            "check": cmd_check}
