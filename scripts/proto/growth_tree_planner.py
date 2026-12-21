"""S14a: node-0 pose, the growth-tree planner, renders, pictures and the method check. PROTOTYPE.

Commands are dispatched from ``growth_tree.py``; every run that loads the PLY goes under memguard:

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree.py <cmd>

``pose``   node 0 = the photo of splats-1.ply found by growth_tree_ident.py (work/tree/ident.json): render #1, t0.
``plan``   the tree (docs/wip/growth-tree.md, "The method as we build it"): BFS over nodes, in-node order F R L U D,
           ring R2 L2 ... B; every step angle is searched so that the view is 40-70 % known (target 50 %), measured on
           the real scene with alpha_render depth at PLAN_W x PLAN_H and a z-buffer test. Writes tree.json (contract v1,
           Blender frame), points.npz, plan.npz (plan depths for ``check``) and plan_log.json.
``render`` 640x360 picture + depth of every generated view (views/NNN_<id>.png, NNN_<id>_depth.npy).
``show``   t1_top.png, t2_sheet.png, t3_growth.gif, t4_side.png.
``check``  PASS/FAIL per rule of the method; ``--perturb swap|back`` is the negative control (must FAIL).

Frames: planning runs in the Y-up world W of growth_tree.py (W = diag(1, -1, -1) . PLY, W up = raw -Y, the W identity
camera looks raw +Z = OpenCV forward). tree.json and points.npz are in the Blender frame (``axes.to_blender`` of W);
cameras are ``rub`` (look -Z, +Y up), the same as a Blender camera, so c2w_blender = ``matrix_to_blender(c2w_W)``.

Rule gap decided here: a view whose direction is fixed or already searched to its widest step and still more than
70 % known cannot be generated (the window is 40-70 %) and is not "adds nothing" (> 90 %): it is recorded as skipped
with the reason "70-90 % known". Views that are > 97 % sky are skipped as empty.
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
RING_MAX = 8                     # R2..R8 / L2..L8 at most
DIR_RANK = {"F": 0, "R": 1, "L": 2, "B": 3}
GREY = [0.5, 0.5, 0.5]
DEFAULT_FOV_SCHEDULE = "photo:1,90:1,120:*"   # maintainer 21.12.2026: trunk = photo FOV, branch 1 = 90, deeper = 120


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


def verdict(known, empty):
    """'gen' for a view inside the 40-70 % window, else the skip reason."""
    if empty >= EMPTY_SKIP:
        return "skip: empty (sky)"
    if known > gt.SKIP_ABOVE:
        return "skip: >90 % known"
    if known > gt.KNOWN_HI:
        return "skip: 70-90 % known"
    if known < gt.KNOWN_LO:
        return "skip: <40 % known"
    return "gen"


def ring_key(d):
    if len(d) == 1 and d in "FRLUD":
        return (0, "FRLUD".index(d))
    if d == "B":
        return (99, 0)
    return (int(d[1:]), 0 if d[0] == "R" else 1)


def node_dirs_ok(dirs):
    """In-node order F, R, L, U, D, then the ring R2 L2 R3 L3 ..., then B (a cap may cut the tail)."""
    if not dirs or dirs[0] != "F":
        return False
    keys = [ring_key(d) for d in dirs]
    if any(b <= a for a, b in zip(keys, keys[1:])):
        return False
    head = [d for d in dirs if len(d) == 1 and d != "B"]
    return len(head) == 5 or len(head) == len(dirs)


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
        key = (p, DIR_RANK.get(str(n["via_view"]).split("-")[-1], 9))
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
class Planner:
    def __init__(self, scene, pose, schedule):
        self.scene, self.pose, self.schedule = scene, pose, schedule
        self.nodes, self.views, self.gen, self.log, self.cache = [], [], [], [], {}
        self.full, self.n_renders, self.render_s = False, 0, 0.0

    def evaluate(self, node, rel_yaw, rel_pitch, c2w=None, fov=None):
        key = (node["id"], round(rel_yaw % 360.0, 2), round(rel_pitch, 2))
        if key not in self.cache:
            if c2w is None:
                R = gt.rot_y(node["base"] + rel_yaw) @ gt.rot_x(rel_pitch)
                c2w = gt.c2w_of(R, node["pos"] + gt.OFFSET * (R @ np.array([0.0, 0.0, -1.0])))
            cam = plan_cam(c2w, fov or node["fov"])
            t = time.perf_counter()
            _, dep = gt.alpha_render(self.scene, cam, near=NEAR)
            self.render_s += time.perf_counter() - t
            self.n_renders += 1
            self.cache[key] = (c2w, cam, dep)
        c2w, cam, dep = self.cache[key]
        known, empty = known_share(cam, dep, self.gen)
        return {"c2w": c2w, "cam": cam, "depth": dep, "known": known, "empty": empty, "fov": cam.hfov_deg}

    def search(self, node, make, lo, hi, a0):
        """Step angle in [lo, hi] whose view is closest to 50 % known inside 40-70 % (bisection, known falls with
        the angle); if none is inside, the try with the least known (or the most, if all are below 40 %)."""
        tried = []

        def ev(a):
            a = float(np.clip(a, lo, hi))
            for t in tried:
                if abs(t[0] - a) < 0.25:
                    return t
            tried.append((a, self.evaluate(node, *make(a))))
            return tried[-1]

        blo, bhi = lo, hi
        a, e = ev(a0)
        for _ in range(5):
            if abs(e["known"] - gt.KNOWN_TARGET) <= 0.07 and e["empty"] < EMPTY_SKIP:
                break
            if e["known"] > gt.KNOWN_TARGET or e["empty"] >= EMPTY_SKIP:
                blo = a
            else:
                bhi = a
            if bhi - blo < 1.0:
                break
            a, e = ev(0.5 * (blo + bhi))
        inr = [t for t in tried if verdict(t[1]["known"], t[1]["empty"]) == "gen"]
        if inr:
            return min(inr, key=lambda t: abs(t[1]["known"] - gt.KNOWN_TARGET))
        if all(t[1]["known"] < gt.KNOWN_LO for t in tried):
            return max(tried, key=lambda t: t[1]["known"])
        return min(tried, key=lambda t: t[1]["known"])

    def commit(self, node, d, e, force=False):
        v = "gen" if force else verdict(e["known"], e["empty"])
        if v == "gen" and len(self.gen) >= gt.MAX_VIEWS:
            self.full = True
            self.log.append(f"cap: {gt.MAX_VIEWS} generated views reached before {node['id']}-{d}")
            return None
        order = len(self.gen) + 1 if v == "gen" else None
        view = {"id": f"{node['id']}-{d}", "node": node["id"], "dir": d, "order": order, "known": e["known"],
                "empty": e["empty"], "fov": e["fov"], "c2w": e["c2w"], "depth": e["depth"], "after": len(self.gen),
                "reason": "photo" if force else v}
        if order:
            self.gen.append((e["cam"], e["depth"]))
        self.views.append(view)
        print(f"  {view['id']:7s} #{order or '-':<3} known {e['known']:.2f} empty {e['empty']:.2f} {view['reason']}"
              f"  [{self.n_renders} renders, {self.render_s:.0f} s]", flush=True)
        return view

    def grow(self, node):
        hf = node["fov"]
        vf = vfov(hf)
        if node["id"] == "N0":
            self.commit(node, "F", self.evaluate(node, 0.0, 0.0, c2w=np.array(self.pose["c2w_world"]),
                                                 fov=float(self.pose["hfov"])), force=True)
        else:
            self.commit(node, "F", self.evaluate(node, 0.0, 0.0))
        steps = {}
        for d, make, lo, hi, a0 in (("R", lambda a: (-a, 0.0), 3.0, 170.0, 0.5 * hf),
                                    ("L", lambda a: (a, 0.0), 3.0, 170.0, 0.5 * hf),
                                    ("U", lambda a: (0.0, a), 3.0, 85.0, 0.5 * vf),
                                    ("D", lambda a: (0.0, -a), 3.0, 85.0, 0.5 * vf)):
            if self.full:
                return
            a, e = self.search(node, make, lo, hi, a0)
            self.commit(node, d, e)
            steps[d] = a
        yaw_r, yaw_l = -steps["R"], steps["L"]
        k = 2
        while not self.full:
            for side in ("R", "L"):
                eb = self.evaluate(node, 180.0, 0.0)
                gap_r, gap_l = 180.0 + yaw_r, 180.0 - yaw_l
                if eb["known"] >= gt.KNOWN_LO or k > RING_MAX or (gap_r < 3 and gap_l < 3):
                    self.commit(node, "B", eb)
                    return
                if side == "R" and gap_r >= 3:
                    a, e = self.search(node, lambda a, y=yaw_r: (y - a, 0.0), 3.0, gap_r, min(0.5 * hf, gap_r))
                    self.commit(node, f"R{k}", e)
                    yaw_r -= a
                elif side == "L" and gap_l >= 3:
                    a, e = self.search(node, lambda a, y=yaw_l: (y + a, 0.0), 3.0, gap_l, min(0.5 * hf, gap_l))
                    self.commit(node, f"L{k}", e)
                    yaw_l += a
            k += 1

    def children(self, node, queue):
        if node["depth"] >= gt.MAX_DEPTH:
            return
        mine = {v["dir"]: v for v in self.views if v["node"] == node["id"] and v["order"]}
        for d in ("F", "R", "L", "B"):
            v = mine.get(d)
            if v is None:
                continue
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
            if len(self.nodes) >= gt.MAX_NODES:
                self.log.append(f"cap: {gt.MAX_NODES} nodes, no child via {v['id']}")
                continue
            child = {"id": f"N{len(self.nodes)}", "parent": node["id"], "depth": node["depth"] + 1, "via_view": v["id"],
                     "pos": pos, "fwd": fwd, "base": yaw_of(fwd), "free": free, "step": step,
                     "fov": fov_for_depth(self.schedule, node["depth"] + 1, self.pose["hfov"])}
            self.nodes.append(child)
            queue.append(child)
            self.log.append(f"{v['id']}: walk {step:.2f} m (free {free:.2f} m) -> {child['id']}")

    def run(self):
        c2w0 = np.array(self.pose["c2w_world"])
        f0 = horiz(-c2w0[:3, 2])
        root = {"id": "N0", "parent": None, "depth": 0, "via_view": None, "pos": c2w0[:3, 3].copy(), "fwd": f0,
                "base": yaw_of(f0), "fov": fov_for_depth(self.schedule, 0, self.pose["hfov"])}
        self.nodes.append(root)
        queue = deque([root])
        while queue:
            node = queue.popleft()
            if self.full:
                self.log.append(f"cap: {node['id']} not grown (view cap)")
                self.nodes = [n for n in self.nodes if n["id"] != node["id"]]
                continue
            print(f"{node['id']} depth {node['depth']} at {np.round(node['pos'], 2).tolist()}", flush=True)
            self.grow(node)
            if not self.full:
                self.children(node, queue)
        if not self.full and len(self.gen) < gt.MAX_VIEWS:
            self.log.append(f"tree ended by itself: {len(self.gen)} generated views, {len(self.nodes)} nodes")


def tree_json(P, photo):
    n = len(P.gen)
    views = [{"id": v["id"], "node": v["node"], "dir": v["dir"], "order": v["order"], "skipped": v["order"] is None,
              "known": round(v["known"], 4), "empty": round(v["empty"], 4), "fov_h_deg": round(float(v["fov"]), 4),
              "w": gt.W, "h": gt.H, "c2w": np.round(matrix_to_blender(v["c2w"]), 7).tolist(),
              "image": f"views/{v['order']:03d}_{v['id']}.png" if v["order"] else None,
              "color": colour_of(v["order"], n) if v["order"] else GREY} for v in P.views]
    nodes = [{"id": nd["id"], "parent": nd["parent"], "depth": nd["depth"], "via_view": nd["via_view"],
              "position": np.round(to_blender(nd["pos"]), 6).tolist(),
              "forward": np.round(to_blender(nd["fwd"]), 7).tolist()} for nd in P.nodes]
    return {"version": 1, "ply": str(gt.PLY), "photo": str(gt.PLY.parent / photo), "points": "points.npz",
            "n_generated": n, "fov_schedule": P.schedule, "nodes": nodes, "views": views}


def cmd_plan(args):
    pose = json.loads((OUT / "pose.json").read_text(encoding="utf-8"))
    scene, info = gt.load_scene()
    schedule = parse_fov_schedule(getattr(args, "fov_schedule", DEFAULT_FOV_SCHEDULE))
    print(f"FOV schedule {schedule}: levels 0..{gt.MAX_DEPTH} -> "
          f"{[fov_for_depth(schedule, d, pose['hfov']) for d in range(gt.MAX_DEPTH + 1)]}", flush=True)
    t0 = time.perf_counter()
    P = Planner(scene, pose, schedule)
    P.run()
    dt = time.perf_counter() - t0
    tree = tree_json(P, pose["photo"])
    (OUT / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False), encoding="utf-8")
    np.savez_compressed(OUT / "plan.npz", ids=np.array([v["id"] for v in P.views]),
                        depth=np.stack([v["depth"] for v in P.views]).astype(np.float32),
                        after=np.array([v["after"] for v in P.views]))
    rng = np.random.default_rng(0)
    sel = np.sort(rng.choice(len(scene.pos), size=min(900_000, len(scene.pos)), replace=False))
    np.savez_compressed(OUT / "points.npz", P=to_blender(scene.pos[sel]).astype(np.float32),
                        C=np.uint8(np.round(np.clip(0.5 + 0.28209479 * scene.f_dc[sel], 0, 1) * 255)))
    skips = {}
    for v in P.views:
        if v["order"] is None:
            skips[v["reason"]] = skips.get(v["reason"], 0) + 1
    gen_known = [v["known"] for v in P.views if v["order"] and v["order"] > 1]
    summary = {"plan_s": round(dt, 1), "plan_renders": P.n_renders, "plan_render_s": round(P.render_s, 1),
               "plan_res": [gt.PLAN_W, gt.PLAN_H], "nodes": len(P.nodes), "generated": len(P.gen),
               "skipped": skips, "known_range": [round(min(gen_known), 3), round(max(gen_known), 3)] if gen_known else None,
               "depth_max": max(n["depth"] for n in P.nodes), "log": P.log,
               "reasons": {v["id"]: v["reason"] for v in P.views}}
    (OUT / "plan_log.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k not in ("reasons",)}, ensure_ascii=False)[:3000])


# ----------------------------------------------------------------------------------------------------------- render
def cmd_render(args):
    tree = json.loads((OUT / "tree.json").read_text(encoding="utf-8"))
    scene, _ = gt.load_scene()
    (OUT / "views").mkdir(parents=True, exist_ok=True)
    times = []
    for v in sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"]):
        png = OUT / v["image"]
        if png.exists() and not args.force:
            continue
        cam = gt.make_cam(matrix_from_blender(v["c2w"]), v["fov_h_deg"], v["w"], v["h"])
        t = time.perf_counter()
        rgb, dep = gt.alpha_render(scene, cam, near=NEAR)
        times.append(time.perf_counter() - t)
        Image.fromarray(np.uint8(np.round(np.clip(rgb, 0, 1) * 255))).save(png)
        np.save(str(png)[:-4] + "_depth.npy", dep.astype(np.float16))
        print(f"#{v['order']:3d} {v['id']:7s} {times[-1]:.1f} s", flush=True)
    if times:
        log = {"views": len(times), "w": tree["views"][0]["w"], "h": tree["views"][0]["h"],
               "mean_s": round(float(np.mean(times)), 2), "max_s": round(float(np.max(times)), 2)}
        (OUT / "render_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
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
    tree = json.loads((OUT / "tree.json").read_text(encoding="utf-8"))
    z = np.load(OUT / "points.npz")
    P, C = z["P"].astype(np.float64), z["C"]
    gen = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    n = len(gen)
    npos = np.array([nd["position"] for nd in tree["nodes"]])
    p0 = npos[0]
    f0 = np.array(tree["nodes"][0]["forward"])
    f0 = np.array([f0[0], f0[1]]) / np.linalg.norm(f0[:2])
    span = max(float(np.ptp(npos[:, 0])), float(np.ptp(npos[:, 1])), 6.0)
    L = 0.12 * span + 1.0
    show = OUT / "show"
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
        sheet.paste(Image.open(OUT / v["image"]).convert("RGB").resize((tw, th), Image.LANCZOS), (x + 2, y + hd))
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
        v = next(v for v in gen if v["node"] != "N0")
        v["fov_h_deg"] = gen[0]["fov_h_deg"]
    elif how == "back":        # #5 moved to the last node and pointed backwards
        m = np.array(gen[4]["c2w"])
        m[:3, :3] = m[:3, :3] @ np.diag([-1.0, 1.0, -1.0])
        m[:3, 3] = tree["nodes"][-1]["position"]
        gen[4]["c2w"] = m.tolist()
    return tree


def cmd_check(args):
    tree = json.loads((OUT / "tree.json").read_text(encoding="utf-8"))
    pose = json.loads((OUT / "pose.json").read_text(encoding="utf-8"))
    z = np.load(OUT / "plan.npz")
    depth = dict(zip([str(i) for i in z["ids"]], z["depth"]))
    after = dict(zip([str(i) for i in z["ids"]], z["after"].tolist()))
    if args.perturb:
        tree = perturb(tree, args.perturb)
        print(f"NEGATIVE CONTROL: tree perturbed ({args.perturb})")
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
    sched = tree.get("fov_schedule") or parse_fov_schedule(DEFAULT_FOV_SCHEDULE)
    rule(f"views at depth d use the scheduled FOV {sched}",
         [f"{v['id']} {v['fov_h_deg']:.1f} deg" for v in views
          if abs(v["fov_h_deg"] - (pose["hfov"] if v["id"] == "N0-F" else
                                   fov_for_depth(sched, nid[v["node"]]["depth"], pose["hfov"]))) > 1e-3])
    earlier, pk = [], []
    cams = {v["id"]: plan_cam(W_[v["id"]], v["fov_h_deg"]) for v in views}
    for v in gen:
        if v["order"] > 1:
            k, e = known_share(cams[v["id"]], depth[v["id"]], earlier)
            if not (gt.KNOWN_LO - 1e-9 <= k <= gt.KNOWN_HI + 1e-9) or abs(k - v["known"]) > 0.01:
                pk.append(f"{v['id']} #{v['order']} known {k:.3f} (stored {v['known']:.3f})")
        earlier.append((cams[v["id"]], depth[v["id"]]))
    rule("every generated view except #1 is 40-70 % known at its number (recomputed)", pk)
    ps = []
    for v in views:
        if v["order"] is None:
            k, e = known_share(cams[v["id"]], depth[v["id"]], earlier[:after[v["id"]]])
            if not (k > gt.KNOWN_HI or e >= EMPTY_SKIP):
                ps.append(f"{v['id']} skipped at known {k:.3f}, empty {e:.3f}")
    rule(f"skips are views over 70 % known or empty ({sum(v['order'] is None for v in views)} skipped)", ps)
    rule("all views of a node lie within 0.5 m of it",
         [f"{v['id']} {np.linalg.norm(W_[v['id']][:3, 3] - from_blender(nid[v['node']]['position'])):.2f} m"
          for v in views if np.linalg.norm(W_[v["id"]][:3, 3] - from_blender(nid[v["node"]]["position"])) > 0.5])
    po = []
    for n in nodes:
        mine = [v for v in views if v["node"] == n["id"]]
        dirs = [v["dir"] for v in mine]
        ords = [v["order"] for v in mine if v["order"]]
        if not node_dirs_ok(dirs) or ords != sorted(ords):
            po.append(f"{n['id']}: {' '.join(d + ('' if v['order'] else '(skip)') for d, v in zip(dirs, mine))}")
    rule("in-node order F R L U D ring B (skips listed in tree.json)", po)
    pc = []
    for i, n in enumerate(nodes[1:], start=1):
        v = vid.get(n["via_view"])
        par = nid.get(n["parent"])
        if v is None or par is None or v["node"] != par["id"] or not v["order"] or v["dir"] not in DIR_RANK:
            pc.append(f"{n['id']}: via {n['via_view']} is not a generated F/R/L/B view of its parent")
            continue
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
    rule("every child is in its parent view's frustum, in free space, at the step rule", pc)
    pb = bfs_problems(nodes, views)
    if max(n["depth"] for n in nodes) > gt.MAX_DEPTH or len(nodes) > gt.MAX_NODES or len(gen) > gt.MAX_VIEWS:
        pb.append("cap exceeded")
    rule(f"BFS order and caps (depth <= {gt.MAX_DEPTH}, nodes <= {gt.MAX_NODES}, views <= {gt.MAX_VIEWS})", pb)
    rule("colour is turbo over 1..N, monotonic in the number", colour_problems(views))
    ok = all(res)
    print(f"CHECK {'PASS' if ok else 'FAIL'}: {sum(res)}/{len(res)} rules")
    return 0 if ok else 1


def add_commands(sub):
    p = sub.add_parser("pose")
    p.add_argument("--fallback", action="store_true", help="no photo matched: densest direction, 60 deg")
    p = sub.add_parser("plan")
    p.add_argument("--fov-schedule", default=DEFAULT_FOV_SCHEDULE,
                   help="FOV by branch level: 'FOV:levels,...', FOV in deg or 'photo', levels or '*' (default %(default)s)")
    p = sub.add_parser("render")
    p.add_argument("--force", action="store_true")
    sub.add_parser("show")
    p = sub.add_parser("check")
    p.add_argument("--perturb", choices=["swap", "back", "fov"])
    return {"pose": cmd_pose, "plan": cmd_plan, "render": cmd_render, "show": cmd_show, "check": cmd_check}
