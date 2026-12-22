"""S15 C1: how to show splats-1.ply in Blender so the maintainer can recognise the scene. Same views, side by side:

* reference: the planner's own picture of that view (numpy EWA alpha renderer of growth_tree.py, SH0 colour);
* (a) every splat (opacity >= 0.1) as a 1-sigma ellipse polygon in the plane of its two largest axes;
* (c) the builder's tree.blend scene points (today's triangles);
* (d) Blender's own PLY import as a point cloud (spheres, radius from the splat scales).

Each Blender way is built in one background Blender, saved, then reopened in a fresh one: the reopen time and the
peak private memory of both are the budget numbers (window peak <= 3 GB, open <= 60 s). First the quaternion order
of rot_0..3 is checked against local surface normals of flat splats. Usage:

    python -X utf8 scripts/proto/scene_quality_study.py --tree work/tree_real_copy/tree.json [--steps quat,discs,...]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
from gigasplat import memguard  # noqa: E402
from gigasplat.blender.axes import to_blender  # noqa: E402
from gigasplat.blender.run import find_blender  # noqa: E402
from gigasplat.geometry.ply import read_ply  # noqa: E402

import growth_tree as gt  # noqa: E402

OUT = ROOT / "work" / "scene_study"
RES = (960, 540)
A3 = to_blender(np.eye(3)).T           # Y-up world -> Blender
B3 = A3 @ gt.D3                        # raw PLY -> Blender
GB = 2**30
SIDES = 6
KILL_PRIVATE_GB, KILL_AVAIL_GB = 3.3, 1.5   # stop a study Blender above this private size or below this free memory


def quat_R(q, order):
    q = np.asarray(q, np.float64)
    return gt.quat_to_R(q if order == "wxyz" else q[:, [3, 0, 1, 2]])


def quat_check(s, n_samples=4000, k=24, h=0.25, seed=0):
    """Thin axis of flat splats vs the normal of a plane fitted to their k nearest splat centres (raw PLY frame).
    The right order lines them up (|dot| near 1); a wrong one is near random (median 0.5)."""
    pos = np.asarray(s.pos, np.float64)
    sc = np.exp(s.log_scale.astype(np.float64))
    srt = np.sort(sc, 1)
    flat = np.nonzero((srt[:, 0] < 0.1 * srt[:, 1]) & (srt[:, 1] > 0.003))[0]
    rng = np.random.default_rng(seed)
    smp = rng.choice(flat, min(n_samples, len(flat)), replace=False)
    k3 = np.floor(pos / h).astype(np.int64)
    k3 -= k3.min(0) - 1
    K = int(k3.max()) + 2
    key = (k3[:, 0] * K + k3[:, 1]) * K + k3[:, 2]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    d = np.array([(i, j, m) for i in (-1, 0, 1) for j in (-1, 0, 1) for m in (-1, 0, 1)])
    ns = k3[smp][:, None, :] + d[None]
    nk = (ns[..., 0] * K + ns[..., 1]) * K + ns[..., 2]
    lo, hi = np.searchsorted(ks, nk, "left"), np.searchsorted(ks, nk, "right")
    used, normals, rat = [], [], []
    for i, p in enumerate(smp):
        idx = np.concatenate([order[a:b] for a, b in zip(lo[i], hi[i]) if b > a])
        idx = idx[idx != p]
        if len(idx) <= k:
            continue
        if len(idx) > 20000:
            idx = rng.choice(idx, 20000, replace=False)
        dv = pos[idx] - pos[p]
        nn = idx[np.argpartition(np.einsum("ij,ij->i", dv, dv), k)[:k]]
        X = pos[nn] - pos[nn].mean(0)
        w, V = np.linalg.eigh(X.T @ X)
        used.append(p)
        normals.append(V[:, 0])
        rat.append(w[0] / max(w[1], 1e-30))
    used, N, rat = np.array(used, np.int64), np.array(normals), np.array(rat)
    res = {"flat_splats": int(len(flat)), "samples": int(len(smp)), "with_neighbours": int(len(used)),
           "planarity_pct_10_50_90": np.percentile(rat, [10, 50, 90]).round(3).tolist() if len(rat) else None}
    for o in ("wxyz", "xyzw"):
        R = quat_R(np.asarray(s.quat)[used], o)
        thin = R[np.arange(len(used)), :, np.argmin(sc[used], 1)]
        dot = np.abs(np.einsum("ij,ij->i", thin, N))
        res[o] = {}
        for lim in (0.02, 0.05, 0.1, 1.0):  # neighbourhood planarity (smallest / middle variance) at most lim
            m = rat <= lim
            res[o][f"planar<={lim}"] = ({"n": int(m.sum()), "median_abs_dot": round(float(np.median(dot[m])), 3),
                                         "share_over_0.9": round(float((dot[m] > 0.9).mean()), 3)} if m.any() else None)
        res[o]["median_abs_dot"] = round(float(np.median(dot[rat <= 0.1])), 3) if (rat <= 0.1).any() else 0.0
    return res


def make_discs(s, order, path, min_opacity=gt.MIN_OPACITY):
    """1-sigma ellipse of every drawn splat, in the plane of its two largest axes, Blender frame -> discs.npz."""
    op = 1.0 / (1.0 + np.exp(-s.logit_opacity.astype(np.float64)))
    keep = np.nonzero(op >= min_opacity)[0]
    pos = np.asarray(s.pos, np.float64)[keep] @ B3.T
    sc = np.exp(s.log_scale.astype(np.float64))[keep]
    R = B3[None] @ quat_R(np.asarray(s.quat)[keep], order)
    ax = np.argsort(sc, 1)
    ar = np.arange(len(keep))
    e1 = R[ar, :, ax[:, 2]] * sc[ar, ax[:, 2]][:, None]
    e2 = R[ar, :, ax[:, 1]] * sc[ar, ax[:, 1]][:, None]
    del R
    t = 2 * np.pi * np.arange(SIDES) / SIDES
    verts = (pos[:, None, :] + np.cos(t)[None, :, None] * e1[:, None, :] + np.sin(t)[None, :, None] * e2[:, None, :])
    rgb = (np.clip(0.5 + 0.28209479 * np.asarray(s.f_dc, np.float64)[keep], 0, 1) * 255 + 0.5).astype(np.uint8)
    np.savez(path, verts=verts.astype(np.float32), rgb=rgb)
    return {"discs": int(len(keep)), "min_opacity": min_opacity, "sides": SIDES,
            "major_m_median": round(float(np.median(np.linalg.norm(e1, axis=1))), 4)}


def blender(args: dict, tag: str, blend=None, factory=True):
    """Run scene_quality_blend.py in a background Blender; peak private bytes sampled every 0.25 s."""
    OUT.mkdir(parents=True, exist_ok=True)
    af = OUT / f"args_{tag}.json"
    af.write_text(json.dumps(args), encoding="utf-8")
    cmd = [str(find_blender()), "-b"] + (["--factory-startup"] if factory else []) + ([str(blend)] if blend else [])
    cmd += ["--python-exit-code", "1", "--python", str(HERE / "scene_quality_blend.py"), "--", str(af)]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
    t0 = time.time()
    log = open(OUT / f"blender_{tag}.log", "w", encoding="utf-8", errors="replace")
    p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
    peak, killed = [0], [None]

    def sample():
        # other Blender windows share this machine (their watchdog save-quits below 1 GB available): stop first
        while p.poll() is None:
            peak[0] = max(peak[0], memguard.process_private_bytes(p.pid) or 0)
            avail = memguard.memory_status()["available"]
            if peak[0] > KILL_PRIVATE_GB * GB or avail < KILL_AVAIL_GB * GB:
                killed[0] = f"private {peak[0] / GB:.2f} GB, available {avail / GB:.2f} GB"
                p.kill()
                break
            time.sleep(0.25)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    p.wait(timeout=900)
    th.join()
    log.close()
    lines = [ln for ln in (OUT / f"blender_{tag}.log").read_text(encoding="utf-8", errors="replace").splitlines()
             if ln.startswith("STUDY ")]
    res = json.loads(lines[-1][6:]) if lines else {"error": f"no result, exit {p.returncode}"}
    res.update(exit=p.returncode, wall_s=round(time.time() - t0, 1), peak_private_gb=round(peak[0] / GB, 2),
               killed=killed[0])
    if "t_script_start" in res:
        res["open_s"] = round(res.pop("t_script_start") - t0, 1)  # Blender start + file load, before the script
    return res


def pick_views(tree):
    vs = [v for v in tree["views"] if not v.get("skipped") and v.get("image")]
    pick = [v for v in vs if v["id"] == "N0-F"][:1]
    pick += [v for v in vs if v.get("pitch_deg", 0) < -30 and v not in pick][:1]
    pick += [v for v in vs if v["node"] == "N0" and v.get("dir") == "B"][:1] or [v for v in vs if v not in pick][:1]
    return [{"id": v["id"], "c2w": v["c2w"], "fov": float(v["fov_h_deg"]), "image": v["image"]} for v in pick]


def sheet(tree_dir, views, cols, path, cell=(640, 360)):
    try:
        f = ImageFont.truetype(gt.FONT, 18)
    except OSError:
        f = ImageFont.load_default()
    lab = 28
    img = Image.new("RGB", (cell[0] * len(cols), (cell[1] + lab) * len(views)), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    for r, v in enumerate(views):
        for c, (title, pat) in enumerate(cols):
            p = Path(str(pat).format(id=v["id"], image=tree_dir / v["image"]))
            x, y = c * cell[0], r * (cell[1] + lab)
            if p.is_file():
                img.paste(Image.open(p).convert("RGB").resize(cell, Image.LANCZOS), (x, y + lab))
            else:
                dr.text((x + 10, y + lab + 10), "нет картинки", fill=(200, 80, 80), font=f)
            dr.text((x + 8, y + 4), f"{title} · {v['id']} · {v['fov']:.0f}°", fill=(235, 235, 235), font=f)
    img.save(path)
    return str(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=str(ROOT / "work" / "tree_real_copy" / "tree.json"))
    ap.add_argument("--steps", default="quat,discs,tri,points,sheet")
    a = ap.parse_args(argv)
    tree_path = Path(a.tree).resolve()
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    views = pick_views(tree)
    OUT.mkdir(parents=True, exist_ok=True)
    rep_path = OUT / "report.json"
    rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {}
    rep["views"] = [v["id"] for v in views]
    steps = a.steps.split(",")
    base = {"views": views, "res": list(RES)}

    def save():
        rep_path.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")

    if "quat" in steps or "discs" in steps:
        s = read_ply(gt.PLY)
        if "quat" in steps:
            rep["quat"] = quat_check(s)
            print("quat", json.dumps(rep["quat"]), flush=True)
            save()
        order = "wxyz" if rep["quat"]["wxyz"]["median_abs_dot"] >= rep["quat"]["xyzw"]["median_abs_dot"] else "xyzw"
        if "discs" in steps:
            rep["discs_prep"] = make_discs(s, order, OUT / "discs.npz")
            rep["discs_prep"]["order"] = order
            del s
            rep["discs_build"] = blender(dict(base, mode="discs", data=str(OUT / "discs.npz"), prefix=str(OUT / "a_discs"),
                                              blend=str(OUT / "discs.blend")), "discs")
            rep["discs_open"] = blender(dict(base, mode="reopen", prefix=str(OUT / "a_discs_reopen")), "discs_open",
                                        blend=OUT / "discs.blend")
            print("discs", json.dumps(rep["discs_build"]), json.dumps(rep["discs_open"]), flush=True)
            save()
    if "tri" in steps:
        rep["tri_build"] = blender(dict(base, mode="tri", keep="Сцена точки", prefix=str(OUT / "c_tri"),
                                        blend=str(OUT / "tri.blend")), "tri", blend=tree_path.parent / "tree.blend")
        rep["tri_open"] = blender(dict(base, mode="reopen", prefix=str(OUT / "c_tri_reopen")), "tri_open",
                                  blend=tree_path.parent / "tree.blend")
        print("tri", json.dumps(rep["tri_build"]), json.dumps(rep["tri_open"]), flush=True)
        save()
    if "points" in steps:
        M = np.eye(4)
        M[:3, :3] = B3
        rep["points_build"] = blender(dict(base, mode="points", ply=str(gt.PLY), ply_to_blender=M.tolist(),
                                           prefix=str(OUT / "d_points"), blend=str(OUT / "points.blend")), "points")
        if rep["points_build"].get("done"):
            rep["points_open"] = blender(dict(base, mode="reopen", prefix=str(OUT / "d_points_reopen")), "points_open",
                                         blend=OUT / "points.blend")
        print("points", json.dumps(rep["points_build"]), json.dumps(rep.get("points_open")), flush=True)
        save()
    if "sheet" in steps:
        cols = [("эталон (numpy alpha)", "{image}"), ("(c) треугольники сейчас", OUT / "c_tri_{id}.png"),
                ("(a) эллипсы 1σ, все", OUT / "a_discs_{id}.png"), ("(d) облако точек Blender", OUT / "d_points_{id}.png")]
        if (OUT / f"b_kiri_{views[0]['id']}.png").is_file():
            cols.append(("(b) KIRI 3DGS Render", OUT / "b_kiri_{id}.png"))
        rep["sheet"] = sheet(tree_path.parent, views, cols, OUT / "sheet.png")
        save()
    print("REPORT", json.dumps({k: rep.get(k) for k in ("quat", "discs_prep", "sheet")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
