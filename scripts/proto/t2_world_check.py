"""T3-world: is the world around his frame 000 in its place? Numpy only (no scipy), read-only on every input.

    python -X utf8 scripts/proto/t2_world_check.py --probe before=<probe dir> [--probe after=<dir>] --out <json>
    python -X utf8 scripts/proto/t2_world_check.py --overlay <render.png> <photo.jpg> <out.png> --hfov 68.014

Per world object: the yaw (about the vertical through camera 000) that takes the object's frame-000 points onto its
frame-001/002 points (share of 000's points whose 0.25 m voxel the 001-002 points occupy), then the best xy offset at
that yaw. Points are labelled by frame without guessing: points.npz is splat_like's P_all[keep] (path_report draws keep
after a fixed 600-draw RANSAC on rng(0)), splat_like's footprint pix = dist(camera) * S / fx names each point's camera.
Cameras: heading 000 -> 001. --overlay: the window's render from a camera against the frame's own image (gradient
phase correlation -> shift in px and deg, gradient NCC at shift 0) and a 50 % blend picture.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib

import numpy as np

WI = pathlib.Path("C:/dev/gigasplat-wt/web-import/work")
WT2 = WI / "web_t2"
SHOW = pathlib.Path(__file__).resolve().parents[2] / "work" / "show" / "t2"
PLAN_G = pathlib.Path("C:/dev/gigasplat-wt/walk-plan/work/t2/plan_g/tree.json")
VOX = 0.25


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def keys(P, vox=VOX):
    q = np.floor(P / vox).astype(np.int64) + (1 << 20)
    return (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]


def rz(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def yaw_scan(A, B, centre, n=40000, vox=VOX):
    """Yaw (deg, +ccw seen from +Z) and xy offset that take A (frame 000's points) onto B (001-002's)."""
    A = A[np.random.default_rng(1).choice(len(A), min(n, len(A)), replace=False)].astype(float)
    occ = np.unique(keys(B.astype(float), vox))
    c = np.asarray(centre, float)

    def score(y, d=(0.0, 0.0)):
        Q = (A - c) @ rz(y).T + c + np.array([d[0], d[1], 0.0])
        return float(np.isin(keys(Q, vox), occ, assume_unique=False).mean())

    ys = np.arange(-60, 60.01, 0.5)
    s = np.array([score(y) for y in ys])
    y0 = float(ys[s.argmax()])
    yf = np.arange(y0 - 0.5, y0 + 0.501, 0.05)
    sf = np.array([score(y) for y in yf])
    y1 = float(yf[sf.argmax()])
    g = np.arange(-1.0, 1.001, 0.1)
    best = max(((score(y1, (dx, dy)), dx, dy) for dx in g for dy in g))
    return dict(yaw_deg=round(y1, 2), overlap_at_0=round(score(0.0), 3), overlap_at_yaw=round(float(sf.max()), 3),
                offset_xy_m=[round(best[1], 2), round(best[2], 2)], overlap_at_yaw_offset=round(best[0], 3),
                points_000=int(len(A)), points_001_002=int(len(B)))


def views(tree_his):
    t = json.loads(pathlib.Path(tree_his).read_text(encoding="utf-8"))
    v = sorted(t["views"], key=lambda v: v["order"])
    return [np.array(x["c2w"], float) for x in v], [float(x["fov_h_deg"]) for x in v], [int(x["w"]) for x in v], t


def labels(splat_like, tree_his):
    z = np.load(splat_like)
    pos, pix = z["pos"].astype(np.float64), 2 * np.sqrt(z["cov6"][:, 0].astype(np.float64))
    c2w, fov, w, _ = views(tree_his)
    Pc = np.array([m[:3, 3] for m in c2w])
    fx = np.array([wi / 2 / math.tan(math.radians(f) / 2) for wi, f in zip(w, fov)])
    r = pix[:, None] / np.linalg.norm(pos[:, None, :] - Pc[None], axis=2) * fx[None]   # = S on the own camera
    vals, cnt = np.unique(np.round(r, 4), return_counts=True)
    S = float(vals[cnt.argmax()])
    lab = np.abs(r - S).argmin(1)
    good = float((np.abs(r[np.arange(len(r)), lab] - S) < 1e-3 * S).mean())
    return pos, lab, dict(S=round(S, 4), exact_share=round(good, 6), monotonic=bool((np.diff(lab) >= 0).all()),
                          per_frame=np.bincount(lab, minlength=len(Pc)).tolist())


def keep_index(n_low, n_all, max_points=300000):
    rng = np.random.default_rng(0)
    for _ in range(600):
        rng.choice(n_low, 3, replace=False)
    return np.sort(rng.choice(n_all, min(max_points, n_all), replace=False))


def heading(m):
    f = -np.asarray(m, float)[:3, 2]
    return math.degrees(math.atan2(f[1], f[0]))


def wrap(a):
    return (a + 180) % 360 - 180


def check(probes):
    rep = dict(files={}, objects={}, cameras={})
    for p in [SHOW / "points.npz", WT2 / "points.npz", WT2 / "old_pose" / "points.npz", WT2 / "splat_like.npz",
              WT2 / "old_pose" / "splat_like.npz", WT2 / "tree_his.json", WT2 / "old_pose" / "tree_his.json",
              WT2 / "grid_t2.npz", WT2 / "old_pose" / "grid_t2.npz", WT2 / "t2_light.blend",
              WT2 / "old_pose" / "t2_light.blend", PLAN_G]:
        rep["files"][str(p)] = sha(p)[:16] if p.is_file() else None
    man = {m["file"]: m["sha256"][:16] for m in json.loads((WT2 / "manifest_sha256.json").read_text(encoding="utf-8"))}
    rep["manifest_match"] = {k: man.get(str(pathlib.Path(k).relative_to(WT2)).replace("\\", "/")) == v
                             for k, v in rep["files"].items() if v and k.startswith(str(WT2))}
    n_low = json.loads((WT2 / "path_report.json").read_text(encoding="utf-8"))["up"]["lower_third_points"]
    ver = {}
    for tag, d in (("new", WT2), ("old_pose", WT2 / "old_pose")):
        pos, lab, info = labels(d / "splat_like.npz", d / "tree_his.json")
        keep = keep_index(n_low, len(pos))
        P = np.load(d / "points.npz")["P"]
        info["points_npz_is_pall_keep"] = bool(np.array_equal(P, pos[keep].astype(np.float32)))
        c2w = views(d / "tree_his.json")[0]
        ver[tag] = dict(pos=pos, lab=lab, keep=keep, P=P, c0=c2w[0][:3, 3])
        rep["objects"][f"splat_like.npz ({tag})"] = dict(labels=info, **yaw_scan(
            pos[lab == 0], pos[(lab == 1) | (lab == 2)], c2w[0][:3, 3]))
        lk = lab[keep]
        rep["objects"][f"points.npz ({tag})"] = yaw_scan(P[lk == 0], P[(lk == 1) | (lk == 2)], c2w[0][:3, 3])
        rep["cameras"][f"tree_his.json ({tag}) 000->001 heading"] = round(wrap(heading(c2w[1]) - heading(c2w[0])), 2)
        A = {i: np.load(d / "analysis_np" / f"{i:03d}.npz") for i in (0, 1, 2)}
        rep["objects"][f"analysis_np = t2_light clouds ({tag}, Blender axes)"] = yaw_scan(
            A[0]["pts"], np.concatenate([A[1]["pts"], A[2]["pts"]]), A[0]["c2w"][:3, 3])
    cache = np.load(SHOW / "points.npz")["P"]
    same = [t for t, v in ver.items() if np.array_equal(cache, v["P"])]
    rep["window_cache_points_npz_equals"] = same
    for tag, d in probes.items():
        o = json.loads((pathlib.Path(d) / "objects.json").read_text(encoding="utf-8"))["objects"]
        big = [x for x in o if x.get("dump")]
        rep[f"probe {tag} big meshes"] = [(x["name"], x["verts"]) for x in big]
        for x in big:
            V = np.load(pathlib.Path(d) / x["dump"])["V"]
            C = V.reshape(-1, 3, 3).mean(1) if len(V) % 3 == 0 else V
            hit = {t: float(np.abs(C - v["P"]).max()) for t, v in ver.items() if len(C) == len(v["P"])}
            src = min(hit, key=hit.get) if hit else None
            r = dict(centroid_vs_points_npz_max_abs=hit, source=src)
            if src and hit[src] < 0.05:
                lk = ver[src]["lab"][ver[src]["keep"]]
                r.update(yaw_scan(C[lk == 0], C[(lk == 1) | (lk == 2)], ver[src]["c0"]))
            rep["objects"][f"window {tag}: {x['name']}"] = r
        cams = {x["name"]: x for x in o if x["type"] == "CAMERA" and not x["name"].startswith("#")}
        h = {n: heading(np.array(x["matrix_world"])) for n, x in cams.items()}
        n0 = [n for n in h if "Путь" in n and " 000 " in n][0]
        n1 = [n for n in h if "Путь" in n and " 001 " in n][0]
        ph = [n for n in h if "Фото" in n]
        rep["cameras"][f"window {tag}: Путь 000->001 heading"] = round(wrap(h[n1] - h[n0]), 2)
        if ph:
            rep["cameras"][f"window {tag}: Фото vs Путь 000 heading"] = round(wrap(h[ph[0]] - h[n0]), 2)
    t = json.loads(PLAN_G.read_text(encoding="utf-8"))
    c2w_new, _, _, th = views(WT2 / "tree_his.json")
    rep["cameras"]["plan_g photo_pose vs tree_his(new) 000 heading"] = round(
        wrap(heading(t["photo_pose"]["c2w"]) - heading(c2w_new[0])), 3)
    rep["plan_g_frame_fix_vs_new_max_abs"] = float(np.abs(np.array(t["frame_fix"]) - np.array(th["frame_fix"])).max())
    th_old = json.loads((WT2 / "old_pose" / "tree_his.json").read_text(encoding="utf-8"))
    rep["plan_g_frame_fix_vs_old_max_abs"] = float(np.abs(np.array(t["frame_fix"]) -
                                                          np.array(th_old["frame_fix"])).max())
    for tag, d in (("new", WT2), ("old_pose", WT2 / "old_pose")):   # grid: 000's points in seen-occupied cells
        g = np.load(d / "grid_known.npz")
        occ = np.unpackbits(g["seen_occupied"])[:int(np.prod(g["shape"]))].reshape(tuple(g["shape"])).astype(bool)
        for src in ("new", "old_pose"):
            v = ver[src]
            ij = np.floor((v["pos"][v["lab"] == 0] - g["origin"]) / float(g["vox"])).astype(int)
            ok = ((ij >= 0) & (ij < g["shape"])).all(1)
            rep["objects"][f"grid_known.npz ({tag}): frame-000 points ({src} pose) in seen-occupied cells"] = round(
                float(occ[tuple(ij[ok].T)].mean()), 3)
    mx = WI / "web" / "analysis_np"
    if mx.is_dir():
        A = {i: np.load(mx / f"{i:03d}.npz") for i in (0, 1, 2)}
        for vox in (0.5, 1.0, 2.0):   # mexica's units are larger (splat-vs-cloud median distance 1.06)
            rep["objects"][f"mexica analysis_np = web_light clouds (Blender axes), vox {vox}"] = yaw_scan(
                A[0]["pts"], np.concatenate([A[1]["pts"], A[2]["pts"]]), A[0]["c2w"][:3, 3], vox=vox)
            rep["objects"][f"mexica control 001 onto 002, vox {vox}"] = yaw_scan(
                A[1]["pts"], A[2]["pts"], A[1]["c2w"][:3, 3], vox=vox)
        rep["cameras"]["mexica analysis_np 000->001 heading (Blender axes, xy)"] = round(wrap(
            heading(A[1]["c2w"]) - heading(A[0]["c2w"])), 2)
    return rep


def overlay(render, photo, out, hfov):
    from PIL import Image

    R = Image.open(render).convert("RGB")
    F = Image.open(photo).convert("RGB").resize(R.size)
    Image.blend(R, F, 0.5).save(out)
    r = np.asarray(R.convert("L"), float)
    f = np.asarray(F.convert("L"), float)
    mask = np.asarray(R, int).sum(2) > 15

    def grad(a):
        gx, gy = np.zeros_like(a), np.zeros_like(a)
        gx[:, 1:-1], gy[1:-1] = a[:, 2:] - a[:, :-2], a[2:] - a[:-2]
        return np.hypot(gx, gy)

    gr, gf = grad(r) * mask, grad(f) * mask
    a, b = gr - gr[mask].mean() * mask, gf - gf[mask].mean() * mask
    ncc0 = float((a * b).sum() / math.sqrt((a * a).sum() * (b * b).sum() + 1e-9))
    X = np.fft.fft2(a) * np.conj(np.fft.fft2(b))
    pc = np.real(np.fft.ifft2(X / (np.abs(X) + 1e-9)))
    dy, dx = np.unravel_index(pc.argmax(), pc.shape)
    h, w = pc.shape
    dx, dy = (dx + w // 2) % w - w // 2, (dy + h // 2) % h - h // 2
    fx = w / 2 / math.tan(math.radians(hfov) / 2)
    return dict(render=str(render), photo=str(photo), overlay=str(out), covered=round(float(mask.mean()), 3),
                grad_ncc_at_0=round(ncc0, 3), shift_px=[int(dx), int(dy)],
                shift_deg=[round(math.degrees(math.atan(dx / fx)), 2), round(math.degrees(math.atan(dy / fx)), 2)])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--overlay", nargs=3)
    ap.add_argument("--hfov", type=float, default=68.014)
    a = ap.parse_args()
    res = overlay(*a.overlay, a.hfov) if a.overlay else check(dict(p.split("=", 1) for p in a.probe))
    txt = json.dumps(res, indent=1, ensure_ascii=False, default=str)
    if a.out:
        pathlib.Path(a.out).write_text(txt, encoding="utf-8")
    print(txt)
