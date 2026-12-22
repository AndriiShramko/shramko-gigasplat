"""S15 C1 try 2: the same two viewpoints for each way of showing splats-1.ply in Blender, display frame with --flip-up
(the world was upside down; N0 sits below the ground there):

* eye: a person standing on the ground near N0, eye 1.6 m above it, looking level along N0's forward (the content);
* above: outside and above the whole tree, looking down at it and the content beyond.

Candidates: (a) splat discs (growth_tree_show.scene_discs, Solid / TEXTURE like the Studio), 1M and all; (c) the
builder's triangles (tree.blend); (d) Blender's own PLY point cloud (colour type VERTEX); (e) the 1M discs as
alpha fans in EEVEE. Each is built in one background Blender, saved, reopened in a fresh one (budget numbers: peak
private memory, Blender start + file load). Usage (under the memory guard):

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/scene_display_study.py
        [--steps views,discs,discs_all,tri,points,fan,sheet]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
import scene_quality_study as sq  # noqa: E402
from growth_tree_show import display_rotation, ply_to_tree_frame, reframe_tree, scene_discs  # noqa: E402

OUT = sq.OUT
RES = (960, 540)
PHOTO = None  # from tree["photo"]


def look_at(eye, target, up=(0.0, 0.0, 1.0)):
    eye, target = np.asarray(eye, float), np.asarray(target, float)
    f = (target - eye) / np.linalg.norm(target - eye)
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, np.cross(r, f), -f, eye
    return M


def study_views(tree, tree_dir):
    """Both viewpoints in the display frame (flip_up=True); ground = median height of the scene points 1-4 m around
    the standing spot within -3..+4 m of N0's height."""
    F = display_rotation(tree, True)
    t = reframe_tree(tree, F)
    with np.load(tree_dir / tree["points"]) as z:
        P = z["P"].astype(np.float64) @ F.T
    n0 = t["nodes"][0]
    p0 = np.asarray(n0["position"], float)
    fw = np.asarray(n0["forward"], float)
    fw[2] = 0.0
    fw /= np.linalg.norm(fw)
    # N0 is below the ground and inside near-camera clutter: stand on the clearest spot of a 2 m grid around it
    # (ground = densest 0.5 m layer of scene points within 1 m, eye 1.6 m above; score = points within 1.5 m of the
    # eye + 5 x points within 5 m ahead), ties to the spot nearest N0.
    side = np.array([-fw[1], fw[0], 0.0])
    spots = []
    for a_ in np.arange(-10, 16, 2.0):
        for b_ in np.arange(-8, 9, 2.0):
            xy = p0[:2] + a_ * fw[:2] + b_ * side[:2]
            col = P[(np.linalg.norm(P[:, :2] - xy, axis=1) < 1.0) & (np.abs(P[:, 2] - p0[2]) < 8), 2]
            if len(col) < 30:
                continue
            h, e = np.histogram(col, bins=32, range=(p0[2] - 8, p0[2] + 8))
            g = float(e[np.argmax(h)] + 0.25)
            spots.append((a_, b_, xy, g))
    G = float(np.median([s_[3] for s_ in spots]))  # the floor: a densest layer far from it is a rock or a skull top
    best = None
    for a_, b_, xy, g in spots:
        if abs(g - G) > 1.0:
            continue
        e3 = np.array([xy[0], xy[1], g + 1.6])
        r = np.linalg.norm(P - e3, axis=1)
        score = int((r < 1.5).sum()) + 5 * int(((r < 5) & ((P - e3) @ fw > 0)).sum())
        key = (score, abs(a_) + abs(b_))
        if best is None or key < best[0]:
            best = (key, e3, g, a_, b_)
    (score, _), eye, ground, a_, b_ = best
    centre = np.mean([n["position"] for n in t["nodes"]], 0)
    centre[2] = ground
    spread = float(np.ptp([n["position"] for n in t["nodes"]], 0)[:2].max())
    above = centre - fw * (2.5 * spread + 8) + np.array([0, 0, 1.8 * spread + 8])
    views = [{"id": "eye", "c2w": look_at(eye, eye + 10 * fw).tolist(), "fov": 75.0},
             {"id": "above", "c2w": look_at(above, centre + fw * 6).tolist(), "fov": 70.0}]
    info = {"ground_z": round(ground, 2), "stand_fw_side_m": [float(a_), float(b_)], "clutter": score,
            "eye": eye.round(2).tolist(),
            "above": above.round(2).tolist(), "forward": fw.round(3).tolist(), "n0_z": round(float(p0[2]), 2)}
    return views, F, info


def pixel_stats(path):
    a = np.asarray(Image.open(path).convert("RGB")).reshape(-1, 3).astype(np.float32)
    return {"mean": a.mean(0).round(1).tolist(), "std": round(float(a.std(0).mean()), 1),
            "colours": int(len(np.unique((a // 8).astype(np.uint8), axis=0)))}


def sheet(rows, views, path, photo, cell=(640, 360)):
    f = ImageFont.truetype(sq.gt.FONT, 18)
    lab = 28
    rows = [r for r in rows if Path(f"{r[1]}_{views[0]['id']}.png").is_file()]  # not run or crashed: no row
    W = cell[0] * len(views)
    img = Image.new("RGB", (W, (cell[1] + lab) * (len(rows) + 1)), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    ph = Image.open(photo).convert("RGB")
    ph.thumbnail(cell)
    img.paste(ph, (0, lab))
    dr.text((8, 4), "фото (эталон глазами)", fill=(235, 235, 235), font=f)
    for r, (title, prefix, note) in enumerate(rows, 1):
        for c, v in enumerate(views):
            x, y = c * cell[0], r * (cell[1] + lab)
            p = Path(f"{prefix}_{v['id']}.png")
            if p.is_file():
                img.paste(Image.open(p).convert("RGB").resize(cell, Image.LANCZOS), (x, y + lab))
            else:
                dr.text((x + 10, y + lab + 10), "нет картинки", fill=(200, 80, 80), font=f)
            dr.text((x + 8, y + 4), f"{title} · {v['id']} · {note}", fill=(235, 235, 235), font=f)
    img.save(path)
    return str(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=str(ROOT / "work" / "tree_real_copy" / "tree.json"))
    ap.add_argument("--steps", default="views,discs,tri,points,fan,discs_all,sheet")
    a = ap.parse_args(argv)
    tree_path = Path(a.tree).resolve()
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    views, F, vinfo = study_views(tree, tree_path.parent)
    F4 = np.eye(4)
    F4[:3, :3] = F
    rep_path = OUT / "report2.json"
    rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {}
    rep["views"] = vinfo
    steps = a.steps.split(",")
    base = {"views": views, "res": list(RES), "frame": F4.tolist()}

    def save():
        rep_path.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")

    def run(tag, args, blend_in=None):
        b = sq.blender(dict(base, **args, prefix=str(OUT / tag), blend=str(OUT / f"{tag}.blend")), tag, blend=blend_in)
        rep[tag] = b
        if b.get("done"):
            rep[tag + "_open"] = sq.blender(dict(base, **{k: v for k, v in args.items() if k in ("engine", "color_type")},
                                                 mode="reopen", prefix=str(OUT / (tag + "_reopen"))), tag + "_open",
                                            blend=OUT / f"{tag}.blend")
            b["pixels"] = {v["id"]: pixel_stats(OUT / f"{tag}_{v['id']}.png") for v in views}
        print(tag, json.dumps(b), json.dumps(rep.get(tag + "_open")), flush=True)
        save()

    print("views", json.dumps(vinfo), flush=True)
    save()
    ply = tree.get("ply") or str(sq.gt.PLY)
    if "discs" in steps:
        rep["discs_prep"] = scene_discs(ply, OUT / "discs_1m.npz", max_discs=1_000_000)
        run("a_discs1m", dict(mode="discs", data=str(OUT / "discs_1m.npz"), color_type="TEXTURE"))
    if "tri" in steps:
        run("c_tri", dict(mode="tri", keep="Сцена точки", color_type="TEXTURE"), blend_in=tree_path.parent / "tree.blend")
    if "points" in steps:
        M = np.eye(4)
        M[:3, :3] = ply_to_tree_frame()
        run("d_points", dict(mode="points", ply=str(ply), ply_to_blender=M.tolist(), color_type="VERTEX"))
    if "fan" in steps:
        rep["fan_prep"] = scene_discs(ply, OUT / "discs_400k.npz", max_discs=400_000)  # 1M fans: 2.9 GB, crashed
        run("e_fan400k", dict(mode="fan", data=str(OUT / "discs_400k.npz"), engine="BLENDER_EEVEE"))
    if "discs_all" in steps:
        rep["discs_all_prep"] = scene_discs(ply, OUT / "discs_all.npz", max_discs=10_000_000)
        run("a_discs_all", dict(mode="discs", data=str(OUT / "discs_all.npz"), color_type="TEXTURE"))
    if "sheet" in steps:
        rows = [("(a) диски 1M", OUT / "a_discs1m", "Solid/Texture"), ("(a) диски все 2M", OUT / "a_discs_all", "Solid/Texture"),
                ("(c) треугольники сейчас", OUT / "c_tri", "Solid/Texture"), ("(d) облако точек PLY, 2M", OUT / "d_points", "Solid"),
                ("(e) диски 400k, альфа", OUT / "e_fan400k", "EEVEE")]
        if (OUT / "b_kiri_eye.png").is_file():
            rows.append(("(b) KIRI 3DGS Render", OUT / "b_kiri", "EEVEE"))
        rep["sheet"] = sheet(rows, views, OUT / "sheet2.png", tree.get("photo"))
        save()
    print("DONE", json.dumps({k: rep.get(k) for k in ("views", "sheet")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
