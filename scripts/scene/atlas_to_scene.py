#!/usr/bin/env python3
"""From World Labs Atlas requests and their downloaded views to one scene folder that trainers read.

  python scripts/scene/atlas_to_scene.py --request r1.json --views views/request-1 [--request r2.json --views views/request-2 ...] --out scene

--request  the body that was sent to `atlasGenerate`; --views the folder with its results, one for each request, in the same order. Files are
           found by the names `worldlabs operations download` gives (frames_03_image.jpg, frames_03_depth.exr, operation.json), or as
           NAME.jpg|png with NAME-depth.exr and NAME-confidence.png; then the sorted names must follow the order of `targetCameras`.
--walk     the folder with the person's own frames, when the request names them by asset number only: the download of `images2PosedRGBD`,
           or NAME.jpg, NAME-depth.exr, NAME-confidence.png in the order in which the requests first use them.
--first-is-walk   the first request made the walk itself, so its views count as the person's own frames.

A context frame that is a view of another request named here is not taken twice. Every other context frame is the person's own ("the walk").
Writes: transforms.json, images/, depths/ (16-bit, 0.0025 scene units a step, 0 = the service does not know; never "sky"), points3d.ply,
transforms_kept_out.json and kept_out.json (every k-th view of each request, for judging the scene later), views.json (what each picture is).
At the end it reads the folder back, lays the depth of frames into their neighbours, prints how many points fit and draws check.jpg.
Exit code 0: fine; 1: written, but the pictures do not lie on each other, do not train; 2: nothing usable was given.
Needs numpy, Pillow and OpenEXR (pip install numpy pillow openexr).
"""
from __future__ import annotations

import argparse
import base64
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
import scene_io as io  # noqa: E402
from gigasplat.geometry.normals import quat_wxyz_to_matrix  # noqa: E402

PICTURES = (".jpg", ".jpeg", ".png", ".webp")
FITS, THROUGH, GOOD = 0.10, 0.15, 0.6                          # the check: same surface, seen through, share that must fit


def camera(c, what):
    """Atlas camera -> (camera-to-world with the axes right, up, back; intrinsics)."""
    try:
        e, k = c["extrinsics"], c["intrinsics"]
        M = np.eye(4)
        M[:3, :3] = quat_wxyz_to_matrix(np.asarray(e["quaternion"], float)[[3, 0, 1, 2]])[0]      # Atlas writes x, y, z, w
        M[:3, 3] = e["position"]
        axes = e.get("coordinateSystem") or "rub"
        if axes not in ("rub", "rdf"):
            io.die(f"{what}: coordinateSystem {axes!r} is not known here, only rub and rdf")
        if axes == "rdf":
            M[:3, 1:3] *= -1
        return M, {a: float(k[b]) for a, b in zip(io.INTRINSICS, ("fx", "fy", "cx", "cy", "width", "height"))}
    except (KeyError, TypeError, IndexError):
        io.die(f"{what}: no full camera (extrinsics with position and quaternion, intrinsics with fx, fy, cx, cy, width, height)")


def natural(p):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p.stem)]


def beside(picture, base, kind):
    """The depth or confidence file that belongs to a picture."""
    ends = {"depth": ("-depth.exr", "_depth.exr"), "confidence": ("-confidence.png", "_confidence.png", "_depth_confidence.png")}[kind]
    return next((f for e in ends if (f := picture.with_name(base + e)).is_file()), None)


def results(folder):
    """The pictures of a results folder in the order of the response: dicts with number, name, image, depth, confidence, camera (or None)."""
    folder = Path(folder)
    if not folder.is_dir():
        io.die(f"{folder} is not a folder")
    op = io.read_json(folder / "operation.json") if (folder / "operation.json").is_file() else {}
    frames = ((op.get("response") or {}) if isinstance(op, dict) else {}).get("frames") or []
    if frames and all((f.get("imageAsset") or {}).get("path") for f in frames):
        out = []
        for i, f in enumerate(frames):
            d = f.get("depth") or {}
            path = {k: folder / a["path"] if (a := d.get(k + "Asset")) and a.get("path") else None for k in ("depth", "confidence")}
            out.append(dict(number=i, name=Path(f["imageAsset"]["path"]).stem, image=folder / f["imageAsset"]["path"], **path,
                            camera=f.get("camera"), asset=f["imageAsset"].get("assetId")))
        return out
    out = []
    for p in sorted((p for p in folder.iterdir() if p.suffix.lower() in PICTURES and not re.search(r"[-_](confidence|depth|mask)$", p.stem)), key=natural):
        m = re.fullmatch(r"(frames_(\d+))_image", p.stem)
        base = m[1] if m else p.stem
        out.append(dict(number=int(m[2]) if m else len(out), name=p.stem, image=p, camera=None, asset=None,
                        **{k: beside(p, base, k) for k in ("depth", "confidence")}))
    return out


def views_of(n, request, folder):
    """The generated views of one request, each with the camera that was asked for (or the one that came back)."""
    targets = request.get("targetCameras") or io.die(f"request {n} has no targetCameras; is it the body of atlasGenerate?")
    got = results(folder)
    if not got:
        io.die(f"{folder} holds no pictures")
    numbered = got[0]["camera"] is not None or got[0]["name"].startswith("frames_")
    if got[-1]["number"] >= len(targets) or (len(got) != len(targets) and not numbered):
        io.die(f"{folder} holds {len(got)} pictures, request {n} asks for {len(targets)} views; which picture is which cannot be told")
    if len(got) < len(targets):
        print(f"request {n}: only {len(got)} of {len(targets)} views are in {folder}")
    for v in got:
        what = f"request {n}, view {v['number']}"
        v["M"], v["k"] = camera(v["camera"] or targets[v["number"]], what)
        v["request"], v["walk"] = n, False
        if np.abs(v["M"] - camera(targets[v["number"]], what)[0]).max() > 0.01:
            print(f"{what}: the camera that came back differs from the one asked for; the one that came back is used")
    return got


def same_camera(a, others):
    return next((o for o in others if np.abs(a[0] - o["M"]).max() < 1e-3 and abs(a[1]["fl_x"] / a[1]["w"] - o["k"]["fl_x"] / o["k"]["w"]) < 1e-3), None)


def local_file(asset, near, temp):
    """A file of an asset that lies on this computer or inside the request itself, else None."""
    if not asset:
        return None
    if asset.get("base64"):
        raw = base64.b64decode(asset["base64"].split(",")[-1])
        f = temp / f"{len(list(temp.iterdir()))}{'.exr' if raw[:4] == b'v/1' + bytes([1]) else '.png' if raw[:4] == bytes([137]) + b'PNG' else '.jpg'}"
        f.write_bytes(raw)
        return f
    for s in (asset.get("assetId"), asset.get("url")):
        if s and not s.startswith(("http:", "https:")):
            for p in (Path(re.sub(r"^(local:|file:/*(?=[A-Za-z]:)|file://)", "", s)), near / s):
                if p.is_file():
                    return p
    return None


def walk_of(requests, near, views, folder, temp):
    """The context frames that are no view of these requests, each once, in the order in which the requests use them."""
    own = []
    for n, r in enumerate(requests, 1):
        for i, c in enumerate(r.get("contextFrames") or []):
            M, k = camera(c.get("camera"), f"request {n}, context frame {i}")
            if same_camera((M, k), [*views, *own]) is None:
                d = c.get("depth") or {}
                own.append(dict(M=M, k=k, request=0, walk=True, asset=(c.get("imageAsset") or {}).get("assetId"), image=local_file(c.get("imageAsset"), near[n - 1], temp),
                                depth=local_file(d.get("depthAsset"), near[n - 1], temp), confidence=local_file(d.get("confidenceAsset"), near[n - 1], temp)))
    lost = [o for o in own if not (o["image"] and o["depth"])]
    if lost and not folder:
        io.die(f"{len(lost)} context frames are no view of the requests named here, and their files are not on this computer. "
               "Name the request they come from too, or give the folder with the person's own frames: --walk DIR")
    if lost:
        have = results(folder)
        by_order = len(have) == len(own)
        for i, o in enumerate(own):
            m = next((h for h in have if h["asset"] and h["asset"] == o["asset"]), None)
            m = m or next((h for h in have if h["camera"] and same_camera(camera(h["camera"], h["name"]), [o])), None) or (have[i] if by_order else None)
            if m is None:
                io.die(f"{folder} holds {len(have)} pictures, the requests use {len(own)} frames of the person's own; which is which cannot be told")
            o.update({key: m[key] for key in ("image", "depth", "confidence")})
    for o in own:
        o["name"] = Path(o["image"]).stem
    return own


def depth_of(v, least):
    """Depth in scene units, 0 where the service does not know or is not sure."""
    from gigasplat.geometry.exr import read_depth
    z = read_depth(v["depth"])
    z = np.where(np.isfinite(z) & (z > 0), z, 0).astype(np.float32)
    if v["confidence"]:
        c = np.asarray(Image.open(v["confidence"]))
        c = (c[..., 0] if c.ndim == 3 else c) / (255.0 if c.dtype == np.uint8 else 65535.0)
        if c.shape != z.shape:
            io.die(f"{v['name']}: depth {z.shape[::-1]} and confidence {c.shape[::-1]} differ in size")
        z[(c < least) | (c <= 0)] = 0
    return z


def write_view(v, stem, out, a):
    """One picture and its depth on one grid, the grid of the depth. Returns the entry for transforms.json, some points, and two shares."""
    z = depth_of(v, a.min_confidence)
    h, w = z.shape
    with Image.open(v["image"]) as im:
        kind, size, kept = im.format, im.size, None
        if abs(size[0] / size[1] - w / h) > 0.01 * w / h:
            io.die(f"{v['name']}: picture {size[0]} x {size[1]} and depth {w} x {h} have different shapes")
        if size != (w, h) or kind not in ("JPEG", "PNG"):
            kept = im.convert("RGB").resize((w, h), Image.LANCZOS)
    name = f"images/{stem}.{'jpg' if kind == 'JPEG' and kept is None else 'png'}"
    if kept is None:
        shutil.copyfile(v["image"], out / name)
    else:
        kept.save(out / name, compress_level=1)
    step = np.round(z / a.depth_step)
    far = step > 65535
    Image.fromarray(np.where(far, 0, step).astype(np.uint16)).save(out / f"depths/{stem}.png", compress_level=1)
    k = {**v["k"], "fl_x": v["k"]["fl_x"] * w / v["k"]["w"], "cx": v["k"]["cx"] * w / v["k"]["w"], "fl_y": v["k"]["fl_y"] * h / v["k"]["h"],
         "cy": v["k"]["cy"] * h / v["k"]["h"], "w": w, "h": h}
    y, x = np.mgrid[a.stride // 2:h:a.stride, a.stride // 2:w:a.stride]
    ok = z[y, x] > 0
    y, x = y[ok], x[ok]
    rgb = np.asarray((kept or Image.open(out / name)).convert("RGB"))[y, x]
    points = io.lift(x, y, z[y, x], (k["fl_x"], k["fl_y"], k["cx"], k["cy"]), v["M"]).astype(np.float32)
    return {"file_path": name, "depth_file_path": f"depths/{stem}.png", **k, "transform_matrix": v["M"].tolist()}, points, rgb, (z == 0).mean(), far.mean()


def lay_over(A, B):
    """Points of small frame A drawn into small frame B: (share that fits, difference of colour, picture)."""
    (za, ca, ka, Ma), (zb, cb, kb, Mb) = A, B
    v, u = np.nonzero(za)
    X = io.lift(u, v, za[v, u], ka, Ma)
    x, y, d = io.project(X, kb, Mb)
    h, w = zb.shape
    j = np.flatnonzero((d > 0) & (x >= 0) & (x < w) & (y >= 0) & (y < h))
    x, y, d, col = x[j].astype(int), y[j].astype(int), d[j], ca[v[j], u[j]]
    there = zb[y, x]
    fits = (there > 0) & (np.abs(d / np.maximum(there, 1e-6) - 1) <= FITS)
    through = (there > 0) & (d * (1 + THROUGH) < there)
    drawn = np.full((h, w, 3), 128, np.uint8)
    o = np.argsort(-d)
    drawn[y[o], x[o]] = col[o]                                 # the nearest point is drawn last
    n = int((fits | through).sum())
    colour = np.abs(cb[y[fits], x[fits]].astype(int) - col[fits]).mean() / 255 if fits.any() else 1.0
    return (float(fits.sum() / n) if n else 0.0), n, float(colour), drawn


def check(out, step, most=16, width=320):
    """Read the folder back and lay frames over their neighbours. Returns the middle share of points that fit and what the picture shows."""
    F = [f for f in io.frames_of(out)]
    F = [F[g[0]] for g in io.groups(F, out)]
    S = {}

    def frame(i):
        if i not in S:
            w, h, k = io.small(F[i], width)
            S[i] = io.pick(io.read_depth(out / F[i]["depth_file_path"], step), w, h), io.picture(out / F[i]["file_path"], w, h), k, F[i]["M"]
        return S[i]

    P, D = np.array([f["M"][:3, 3] for f in F]), np.array([-f["M"][:3, 2] for f in F])
    rows = []
    for i in np.unique(np.linspace(0, len(F) - 1, min(most, len(F))).astype(int)):
        far = np.linalg.norm(P - P[i], axis=1)
        order = np.argsort(far + 1e6 * (D @ D[i] < 0.5))       # the nearest cameras that look about the same way
        best = max(((lay_over(frame(i), frame(j)), j) for j in order[:5] if j != i and far[j] > 0), key=lambda r: r[0][1], default=None)
        if best and best[0][1] >= 0.02 * frame(i)[0].size:
            rows.append((best[0][0], best[0][2], i, best[1], best[0][3]))
    if not rows:
        return None
    rows.sort(key=lambda r: r[0])
    show = [rows[k] for k in sorted({0, len(rows) // 2, len(rows) - 1})]
    pics = []
    for _, _, i, j, drawn in show:
        there = frame(j)[1]
        pics.append(np.concatenate([there, drawn, (there // 2 + drawn // 2)], 1))
    w = min(p.shape[1] for p in pics)
    Image.fromarray(np.concatenate([p[:, :w] for p in pics], 0)).save(out / "check.jpg", quality=90)
    mid = rows[len(rows) // 2]
    names = [f"{Path(F[i]['file_path']).stem} into {Path(F[j]['file_path']).stem} {s:.0%}" for s, _, i, j, _ in show]
    return dict(fits=mid[0], colour=float(np.median([r[1] for r in rows])), pairs=len(rows), shown=names)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--request", action="append", required=True, type=Path, metavar="JSON", help="body of a request; repeat for each request")
    ap.add_argument("--views", action="append", required=True, type=Path, metavar="DIR", help="its downloaded results; repeat, in the same order")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--walk", type=Path, metavar="DIR", help="the person's own frames, when the requests name them by asset number only")
    ap.add_argument("--first-is-walk", action="store_true", help="the views of the first request are the walk")
    ap.add_argument("--keep-out", type=int, default=20, metavar="K", help="keep every K-th view of each request out of the training (default 20; 0: none)")
    ap.add_argument("--walk-times", type=int, default=0, metavar="N", help="put each frame of the walk in N times, so that it weighs more in the training "
                    "(default 0: as often as it takes to make the walk a fifth of all looks, but at most 6 times)")
    ap.add_argument("--min-confidence", type=float, default=0.3, help="depth less sure than this is written as not known (0 to 1, default 0.3)")
    ap.add_argument("--depth-step", type=float, default=io.DEPTH_STEP, help="scene units per step of the 16-bit depth (default 0.0025, reaches 163 units)")
    ap.add_argument("--points", type=int, default=600_000, help="at most so many start points")
    ap.add_argument("--stride", type=int, default=8, help="one start point for a square of so many pixels")
    a = ap.parse_args(argv)
    if len(a.request) != len(a.views):
        io.die(f"{len(a.request)} requests but {len(a.views)} folders of views; give one --views for each --request")
    if a.out.exists() and any(a.out.iterdir()):
        io.die(f"{a.out} is not empty; choose a new folder")
    if a.walk_times < 0 or a.keep_out < 0 or a.depth_step <= 0 or a.stride < 1:
        io.die("--stride starts at 1, --walk-times and --keep-out at 0, --depth-step must be more than 0")
    requests = [io.read_json(r) for r in a.request]
    with tempfile.TemporaryDirectory() as temp:
        views = [v for n, (r, d) in enumerate(zip(requests, a.views), 1) for v in views_of(n, r, d)]
        own = walk_of(requests, [r.resolve().parent for r in a.request], views, a.walk, Path(temp))
        for v in views:
            v["walk"] = a.first_is_walk and v["request"] == 1
        rows = own + views
        lost = [v["name"] for v in rows if not v["depth"]]
        if lost:
            io.die(f"{len(lost)} views have no depth file ({lost[0]} for example); ask for them with returnDepth: true")
        for d in ("images", "depths"):
            (a.out / d).mkdir(parents=True, exist_ok=True)
        digits = max(3, len(str(len(rows) - 1)))
        with ThreadPoolExecutor(4) as pool:
            done = list(pool.map(lambda x: write_view(x[1], f"{x[0]:0{digits}d}", a.out, a), enumerate(rows)))
    held = set()
    if a.keep_out:
        for n in range(1, len(requests) + 1):
            mine = [i for i, v in enumerate(rows) if v["request"] == n and not v["walk"]]
            held |= set(mine[a.keep_out // 2::a.keep_out])
    notes = [dict(file=d[0]["file_path"], name=v["name"], request=v["request"], walk=v["walk"], kept_out=i in held) for i, (v, d) in enumerate(zip(rows, done))]
    train = [d[0] for i, d in enumerate(done) if i not in held]
    walk = sum(v["walk"] for v in rows)
    times = a.walk_times or (min(6, max(1, -((walk - len(train)) // (4 * walk)))) if walk else 1)      # more often than that a photo is learned by heart, and its frame shows in the scene
    for i, v in enumerate(rows):
        for t in range(2, times + 1) if v["walk"] else ():
            e = dict(done[i][0])
            for key in ("file_path", "depth_file_path"):       # trainers want a name of its own for each entry
                p = Path(e[key])
                e[key] = f"{p.parent.as_posix()}/{p.stem}_{t}{p.suffix}"
                shutil.copyfile(a.out / p, a.out / e[key])
            train.append(e)
            notes.append({**notes[i], "file": e["file_path"], "repeat_of": notes[i]["file"]})
    xyz, rgb = (np.concatenate([d[k] for i, d in enumerate(done) if i not in held]) for k in (1, 2))
    xyz, rgb = io.thin_out(xyz, rgb, a.points)
    io.write_points(a.out / "points3d.ply", xyz, rgb)
    head = {"camera_model": "OPENCV", "ply_file_path": "points3d.ply"}
    io.write_json(a.out / "transforms.json", {**head, "frames": train})
    io.write_json(a.out / "transforms_kept_out.json", {**head, "frames": [done[i][0] for i in sorted(held)]})
    io.write_json(a.out / "kept_out.json", {"every": a.keep_out, "views": [notes[i] for i in sorted(held)]})
    io.write_json(a.out / "views.json", {"made_by": "atlas_to_scene.py", "depth_step": a.depth_step, "points": a.points, "frames": notes})

    print(f"{len(own)} frames of the walk and {len(views)} views of {len(requests)} requests; {len(held)} kept out, {len(train)} entries to train on"
          f"{f' (each frame of the walk {times} times)' if times > 1 else ''}, {len(xyz)} start points")
    if own:
        print(f"the walk (context frames that are no view of these requests): {', '.join(o['name'] for o in own[:12])}{' ...' if len(own) > 12 else ''}")
    print(f"depth not known: {np.mean([d[3] for d in done]):.0%} of the pixels")
    far = np.mean([d[4] for d in done])
    if far > 0.001:
        print(f"NOTE {far:.1%} of the pixels lie farther than {65535 * a.depth_step:.0f} units and were written as not known; a larger --depth-step reaches farther")
    c = check(a.out, a.depth_step)
    if c is None:
        print("check: no two neighbours see the same place, so cameras and depth could not be compared; look at the pictures yourself")
        return 0
    print(f"check: {c['fits']:.0%} of the points lie on the surface their neighbour sees (middle of {c['pairs']} pairs), difference of colour {c['colour']:.2f}; "
          f"look at {a.out / 'check.jpg'}: neighbour, frame laid into it, both ({'; '.join(c['shown'])})")
    if c["fits"] < GOOD:
        print(f"STOP: less than {GOOD:.0%} fits. Cameras, depth and pictures do not belong together; do not train on this")
        return 1
    print(f"next: python scripts/scene/vote.py {a.out}   (depth step for the trainer: {a.depth_step})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
