"""What the scripts of this folder share: a scene folder on disk and its cameras.

A scene folder is `transforms.json` (cameras of Nerfstudio: right, up, back; intrinsics per frame or once at the top), pictures, and depth
as 16-bit PNG (a fixed step of scene units, 0 = not known) or `.npy` in scene units. Depth is measured along the viewing direction.
"""
from __future__ import annotations

import hashlib
import json
import threading
import sys
from pathlib import Path

import numpy as np
from PIL import Image

DEPTH_STEP = 0.0025                                            # scene units per step of a 16-bit depth picture
INTRINSICS = ("fl_x", "fl_y", "cx", "cy", "w", "h")
FIRST, NEXT = 50, 10                                           # credits for a generated view with depth, the first and each further one of a request (rate card of 22 December 2026)


def die(message):
    """One clear line and exit code 2."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        die(f"{path} does not exist")
    except ValueError as e:
        die(f"{path} is not valid JSON ({e})")


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")


def frames_of(scene, name="transforms.json"):
    """The frames of a scene, each with its own intrinsics and ``M``, the 4 x 4 camera-to-world matrix."""
    top = read_json(Path(scene) / name)
    top = {"frames": top} if isinstance(top, list) else top    # a plain list of frames is as good
    out = []
    for f in top.get("frames", []):
        f = {**{k: top[k] for k in INTRINSICS if k in top}, **f}
        missing = [k for k in (*INTRINSICS, "file_path", "transform_matrix") if k not in f]
        if missing:
            die(f"{name}: frame {f.get('file_path', len(out))} has no {', '.join(missing)}")
        out.append({**f, "M": np.asarray(f["transform_matrix"], np.float64)})
    if not out:
        die(f"{Path(scene) / name} has no frames")
    return out


def notes_of(scene):
    """views.json of atlas_to_scene.py: picture -> what is known about it. Empty when the scene was made another way."""
    f = Path(scene) / "views.json"
    return read_json(f) if f.is_file() else {"frames": []}


def groups(frames, scene):
    """Numbers of the frames that are one picture put in several times: the same camera and the same file. Two requests may ask for one camera."""
    out = {}
    for i, f in enumerate(frames):
        out.setdefault((np.round(f["M"], 6).tobytes(), round(f["fl_x"], 4)), []).append(i)
    twins = {i for g in out.values() if len(g) > 1 for i in g}
    out = {}
    for i, f in enumerate(frames):
        out.setdefault(hashlib.sha1((Path(scene) / f["file_path"]).read_bytes()).digest() if i in twins else i, []).append(i)
    return list(out.values())


def read_depth(path, step=DEPTH_STEP):
    """Depth in scene units, 0 where nothing is known."""
    if str(path).endswith(".npy"):
        z = np.load(path).squeeze().astype(np.float32)
    else:
        z = np.asarray(Image.open(path)).astype(np.float32) * np.float32(step)
    return np.where(np.isfinite(z) & (z > 0), z, 0).astype(np.float32)


def small(frame, width):
    """(w, h, [fx, fy, cx, cy]) of a frame drawn ``width`` pixels wide; never larger than it is."""
    w = min(int(width), int(frame["w"]))
    h = max(1, round(frame["h"] * w / frame["w"]))
    a, b = w / frame["w"], h / frame["h"]
    return w, h, np.array([frame["fl_x"] * a, frame["fl_y"] * b, frame["cx"] * a, frame["cy"] * b])


def pick(z, w, h):
    """A map made smaller by taking the middle pixel of each block: depths are never averaged across an edge."""
    v = ((np.arange(h) + 0.5) * z.shape[0] / h).astype(int)
    u = ((np.arange(w) + 0.5) * z.shape[1] / w).astype(int)
    return z[np.ix_(v, u)]


def picture(path, w, h):
    """Colours 0 to 255 at the small size (block means)."""
    im = Image.open(path)
    im.draft("RGB", (2 * w, 2 * h))                            # a JPEG is decoded at half or quarter size: much faster
    return np.asarray(im.convert("RGB").resize((w, h), Image.BOX), np.uint8)


def lift(u, v, z, k, M):
    """World points of pixels (u, v: numbers of the pixel, its middle is meant) with depth ``z``."""
    loc = np.stack([(u + 0.5 - k[2]) / k[0] * z, -(v + 0.5 - k[3]) / k[1] * z, -z], -1)
    return loc @ M[:3, :3].T + M[:3, 3]


ONE_AT_A_TIME = threading.Lock()                               # a product uses all cores by itself, and several large ones side by side crash some builds of numpy


def project(X, k, M):
    """Continuous pixel coordinates and depth of world points; depth <= 0 is behind the camera."""
    with ONE_AT_A_TIME:
        q = (X - M[:3, 3].astype(X.dtype)) @ M[:3, :3].astype(X.dtype)
    z = -q[:, 2]
    e = np.maximum(z, 1e-6)
    return k[0] * q[:, 0] / e + k[2], -k[1] * q[:, 1] / e + k[3], z


def around(z):
    """The nearest and the farthest known depth in the 3 x 3 pixels around each pixel (0: nothing known there)."""
    p = np.pad(np.where(z > 0, z, np.inf), 1, constant_values=np.inf)
    q = np.pad(z, 1)
    for axis in (0, 1):
        p = np.minimum(np.minimum(p, np.roll(p, 1, axis)), np.roll(p, -1, axis))
        q = np.maximum(np.maximum(q, np.roll(q, 1, axis)), np.roll(q, -1, axis))
    p, q = p[1:-1, 1:-1], q[1:-1, 1:-1]
    return np.where(q > 0, p, 0).astype(np.float32), q.astype(np.float32)


def write_points(path, xyz, rgb):
    """Coloured start points as a PLY that Spirula, Nerfstudio and Brush read."""
    rec = np.empty(len(xyz), [("p", "<f4", 3), ("c", "u1", 3)])
    rec["p"], rec["c"] = xyz, rgb
    props = "".join(f"property float {a}\n" for a in "xyz") + "".join(f"property uchar {c}\n" for c in ("red", "green", "blue"))
    Path(path).write_bytes(f"ply\nformat binary_little_endian 1.0\nelement vertex {len(rec)}\n{props}end_header\n".encode() + rec.tobytes())


def thin_out(xyz, rgb, most, seed=0):
    """At most ``most`` points, chosen evenly by chance (the same ones every time)."""
    if len(xyz) <= most:
        return xyz, rgb
    i = np.sort(np.random.default_rng(seed).choice(len(xyz), most, replace=False))
    return xyz[i], rgb[i]
