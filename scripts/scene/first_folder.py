#!/usr/bin/env python3
"""The first folder of a scene made from one photo: what the service says about the photo becomes a scene folder that the planners read. Free, nothing is sent.

  python scripts/scene/first_folder.py --ask photo.jpg --out FIRST                    writes FIRST/ask.json, the body of the measuring request (images2PosedRGBD, 2 credits a photo)
  python scripts/scene/first_folder.py DOWNLOAD [DOWNLOAD ...] --out FIRST            what came back becomes the first scene folder
  python scripts/scene/first_folder.py DOWNLOAD --out FIRST --ahead 5                 and the cameras of a short walk straight ahead

DOWNLOAD   a folder of results, one or more, in the order of the walk. Three kinds are read:
             the download of images2PosedRGBD (pictures, depth, operation.json with the cameras);
             WORK/NAME of send_request.py, when the walk was asked for as a request;
             the folder of scripts/web_import/fetch_ops.py and download.py (frames.json), when the person walked in the web app; --walk N picks one of several walks
All frames in them count as the person's own, "the walk": later requests copy them, the votes never mask them.

Writes into FIRST (a new folder, or the one that holds ask.json only):
  frames.json, frames/   what is known of each frame: camera, asset numbers, files. send_request.py takes it as --walk FIRST/frames.json, atlas_to_scene.py as --walk FIRST/frames
  scene/                 transforms.json, images/, depths/, views.json: the SCENE of scene_scale.py, find_things.py and look_round.py
  walk-cameras.json      with --ahead N: at most N cameras with the lens of the last frame, level, straight ahead of it, each --step further. It stops where that frame does not show
                         free air any more. Give it to send_request.py as --cameras

--ahead has been tried on a drawn room only, not with a request that was paid for. Needs numpy, Pillow and OpenEXR, no graphics card.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import io as text_io
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "growth")]
import atlas_to_scene as a2s  # noqa: E402
import scene_io as io  # noqa: E402

SHAPES = ((1280, 720), (960, 720), (528, 704), (720, 1280))    # the sizes a request takes
MOST_BYTES, MOST_PIXELS = 10 * 2 ** 20 - 1, 4096              # a picture inside a request must be smaller than 10 MiB
STEP = 0.5                                                     # of the reach: the short end of the steps at which look_round.py places its rounds


def ask(photo, out, size=SHAPES[0]):
    """The body of images2PosedRGBD with the photo inside it."""
    try:
        with Image.open(photo) as im:
            turned, kind = im.getexif().get(0x0112, 1) != 1, im.format
            im = ImageOps.exif_transpose(im)
            raw = Path(photo).read_bytes()
            if turned or kind not in ("JPEG", "PNG", "WEBP") or len(raw) > MOST_BYTES:      # a phone writes "turn me" beside the picture; not everybody reads it
                im = im.convert("RGB")
                im.thumbnail((MOST_PIXELS, MOST_PIXELS), Image.LANCZOS)
                buf, kind = text_io.BytesIO(), "JPEG"
                im.save(buf, "JPEG", quality=95)
                raw = buf.getvalue()
            w, h = im.size
    except OSError:
        io.die(f"{photo} is no picture that can be read")
    out.mkdir(parents=True, exist_ok=True)
    data = f"data:image/{kind.lower()};base64,{base64.b64encode(raw).decode()}"
    io.write_json(out / "ask.json", {"frames": [{"imageAsset": {"base64": data}}], "targetResolution": list(size)})
    print(f"{out / 'ask.json'}: the photo, {w} x {h}, asked for at {size[0]} x {size[1]}; 2 credits by the rate card of 22 December 2026. Nothing was sent")
    if abs(np.log(w / h * size[1] / size[0])) > 0.05:
        print("NOTE the photo has another shape: look at what comes back, is something cut off or pressed? Every later picture of the scene gets this size")
    print(f"next, after the person's yes: worldlabs tasks run images2PosedRGBD --request {out / 'ask.json'} --json, then operations wait and operations download")


def came_back(folder):
    """The frames of a results folder: camera, asset numbers and files of each."""
    op = io.read_json(folder / "operation.json")
    said = (op.get("response") or op).get("frames") or io.die(f"{folder / 'operation.json'} names no frames")
    files = {v["number"]: v for v in a2s.results(folder)}
    out = []
    for i, f in enumerate(said):
        d, v = f.get("depth") or {}, files.get(i)
        if not v or not all(v[k] and v[k].is_file() for k in ("image", "depth")):
            io.die(f"{folder}: the picture or the depth of frame {i} is not there; download the operation again")
        out.append(dict(camera=f.get("camera"), image=(f.get("imageAsset") or {}).get("assetId"), depth=(d.get("depthAsset") or {}).get("assetId"),
                        files={k: v[k] for k in ("image", "depth", "confidence") if v[k]}))
    return out


def web_walk(folder, number):
    """The frames of a walk in the web app, as scripts/web_import/download.py wrote them down."""
    F = io.read_json(folder / "frames.json")["frames"]
    walks = sorted({f.get("walk", 1) for f in F})
    if number is None and len(walks) > 1:
        sizes = ", ".join(f"{w}: {sum(f.get('walk', 1) == w for f in F)} frames" for w in walks)
        io.die(f"{folder / 'frames.json'} holds {len(walks)} walks ({sizes}); say which one with --walk N")
    F = [f for f in F if number is None or f.get("walk", 1) == number] or io.die(f"no walk has the number {number}, there are {walks}")
    return [dict(camera=f["camera"], image=f["image"], depth=f["depth"], files={k: folder / f[k + "_file"] for k in ("image", "depth", "confidence") if f.get(k + "_file")}) for f in F]


def write_known(frames, out):
    """frames.json for send_request.py, the files beside it, and operation.json so that atlas_to_scene.py finds each frame by its asset number."""
    (out / "frames").mkdir(parents=True)
    rows, said = [], []
    for i, f in enumerate(frames):
        a2s.camera(f["camera"], f"frame {i}")
        end = {".jpeg": ".jpg"}.get(f["files"]["image"].suffix.lower(), f["files"]["image"].suffix.lower())
        name = {"image": f"{i:03d}{end}", "depth": f"{i:03d}-depth.exr", "confidence": f"{i:03d}-confidence.png"}
        for k, file in f["files"].items():
            if not file.is_file():
                io.die(f"{file} is not there")
            shutil.copyfile(file, out / "frames" / name[k])
        k = f["camera"]["intrinsics"]
        with Image.open(f["files"]["image"]) as im:
            if im.size != (k["width"], k["height"]):
                print(f"NOTE frame {i} is {im.width} x {im.height}, its camera {k['width']} x {k['height']}; the scene folder is made at the size of the depth")
        rows.append(dict(n=i, camera=f["camera"], image=f["image"], depth=f["depth"], **{k + "_file": f"frames/{name[k]}" for k in f["files"]}))
        said.append({"imageAsset": {"assetId": f["image"], "path": name["image"]}, "camera": f["camera"],
                     "depth": {k + "Asset": {"path": name[k], **({"assetId": f["depth"]} if k == "depth" else {})} for k in ("depth", "confidence") if k in f["files"]}})
    io.write_json(out / "frames.json", {"frames": rows})
    io.write_json(out / "frames" / "operation.json", {"response": {"frames": said}})
    if lost := [r["n"] for r in rows if not (r["image"] and r["depth"])]:
        print(f"NOTE frame {lost[0]} has no asset number: the scene folder is fine, but send_request.py cannot send this frame along. Take the operation.json of the download, with its assetId")
    return rows


def write_scene(rows, out):
    """The scene folder, by the program that makes all later ones: every frame is the person's own, none is kept out, each is in once."""
    with tempfile.TemporaryDirectory() as t:
        io.write_json(Path(t) / "body.json", {"targetCameras": [r["camera"] for r in rows]})
        said = text_io.StringIO()
        with contextlib.redirect_stdout(said):
            code = a2s.main(["--request", str(Path(t) / "body.json"), "--views", str(out / "frames"), "--out", str(out / "scene"), "--first-is-walk", "--keep-out", "0", "--walk-times", "1"])
    if code:
        print(said.getvalue())
    return code


def walk_on(scene, camera, most, step):
    """Cameras straight ahead of the last frame, level, as long as the frames show free air there. Returns them and the length of a step."""
    from look_round import looked_through
    from scene_scale import frames, measure, points, request_camera
    F, D = frames(scene)
    m = measure(F, D)
    M, up, X = F[-1]["M"], m["A"][:, 2], points(F, D)
    ahead = -M[:3, 2] - (-M[:3, 2] @ up) * up
    if np.linalg.norm(ahead) < 0.3:
        io.die("the last frame looks straight up or down: there is no way ahead in it")
    ahead /= np.linalg.norm(ahead)
    free, d, out = looked_through(F, D), step * m["reach"], []
    level = np.eye(4)
    level[:3, :3] = np.stack([np.cross(ahead, up), up, -ahead], 1)
    for i in range(1, most + 1):
        at = M[:3, 3] + i * d * ahead
        if not (free(at) or free(at - m["clear"] * up)) or (np.linalg.norm(X - at, axis=1) < m["clear"]).any():      # before a sky the look a little lower tells: it ends on the ground
            break
        level[:3, 3] = at
        out.append({"extrinsics": request_camera(level, 90, 1, 1)["extrinsics"], "intrinsics": dict(camera["intrinsics"])})
    return out, d


def size_of(text):
    try:
        size = tuple(int(x) for x in text.lower().split("x"))
    except ValueError:
        size = ()
    if size not in SHAPES:
        raise argparse.ArgumentTypeError(f"{text}: the service takes {', '.join(f'{w}x{h}' for w, h in SHAPES)}")
    return size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("downloads", type=Path, nargs="*", metavar="DOWNLOAD")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ask", type=Path, metavar="PHOTO", help="write the body of the measuring request for this photo")
    ap.add_argument("--size", type=size_of, default=SHAPES[0], help="with --ask: the size of all pictures of the scene (default 1280x720; walk_behind.py and even_cover.py plan at this size only)")
    ap.add_argument("--walk", type=int, metavar="N", help="number of the walk, when the web app holds several")
    ap.add_argument("--ahead", type=int, default=0, metavar="N", help="cameras for at most N views straight ahead of the last frame")
    ap.add_argument("--step", type=float, default=STEP, help="with --ahead: length of a step, a share of the reach (default 0.5)")
    a = ap.parse_args(argv)
    if a.ask:
        if a.downloads:
            io.die("--ask comes before the download: one call for each")
        ask(a.ask, a.out, a.size)
        return 0
    if not a.downloads:
        io.die("name the folder of the download, or --ask PHOTO")
    if a.out.exists() and any(p.name != "ask.json" for p in a.out.iterdir()):
        io.die(f"{a.out} is not empty; choose a new folder")
    if not 0 <= a.ahead <= 32 or a.step <= 0:
        io.die("--ahead takes 0 to 32 views, --step must be more than 0")
    frames = [f for d in a.downloads for f in (web_walk(d, a.walk) if (d / "frames.json").is_file() else came_back(d))]
    rows = write_known(frames, a.out)
    if write_scene(rows, a.out):
        print("STOP: the frames do not lie on each other. Look at scene/check.jpg before you plan anything")
        return 1
    print(f"{len(rows)} frame{'s' * (len(rows) > 1)} of the person's own: {a.out / 'frames.json'} for send_request.py --walk, {a.out / 'scene'} for the planners")
    if a.ahead:
        cameras, d = walk_on(a.out / "scene", rows[-1]["camera"], a.ahead, a.step)
        if not cameras:
            print("no walk: the last frame shows no free air ahead of it. Begin with the round of look_round.py")
            return 0
        io.write_json(a.out / "walk-cameras.json", cameras)
        print(f"{a.out / 'walk-cameras.json'}: {len(cameras)} views straight ahead, {d:.3g} units apart, {io.FIRST + io.NEXT * (len(cameras) - 1)} credits by the rate card"
              + ("" if len(cameras) == a.ahead else f"; the frame shows free air for so many of the {a.ahead} only"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
