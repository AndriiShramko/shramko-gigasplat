"""A made-up room for the tests of scripts/scene: exact pictures and depth from any camera, and requests written the way Atlas takes them."""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from gigasplat.geometry.exr import write_depth

ROOT = Path(__file__).resolve().parents[1]
W, H = 160, 90
LO, HI = np.array([-6.0, 0.0, -6.0]), np.array([6.0, 4.0, 6.0])
POLE = (np.array([-0.06, 0.0, -2.06]), np.array([0.06, 4.0, -1.94]), (230, 40, 40))        # 12 cm thick, from floor to ceiling


def tool(name):
    """A script of scripts/scene as a module."""
    folder = ROOT / "scripts" / "scene"
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"scene_{name}", folder / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def atlas_camera(x, y, z, turn, up=0.0, fov=90.0, w=W, h=H):
    """The snippet of generated-views.md: turn degrees to the right, up degrees upwards."""
    a, b, f = -math.radians(turn) / 2, math.radians(up) / 2, w / 2 / math.tan(math.radians(fov) / 2)
    q = [math.cos(a) * math.sin(b), math.sin(a) * math.cos(b), -math.sin(a) * math.sin(b), math.cos(a) * math.cos(b)]
    return {"extrinsics": {"position": [x, y, z], "quaternion": q, "coordinateSystem": "rub"},
            "intrinsics": {"fx": f, "fy": f, "cx": w / 2, "cy": h / 2, "width": w, "height": h}}


def axes(turn, up=0.0):
    """Right, up, back of such a camera, worked out by hand and not by quaternions."""
    t, u = math.radians(turn), math.radians(up)
    ahead = np.array([math.sin(t) * math.cos(u), math.sin(u), -math.cos(t) * math.cos(u)])
    right = np.array([math.cos(t), 0.0, math.sin(t)])
    return np.stack([right, np.cross(right, ahead), -ahead], 1)


def colour(X):
    """A colour for every place: broad stripes, so that a shifted picture does not fit."""
    s = np.stack([np.sin(X[..., 0] * 1.3 + 1), np.sin(X[..., 1] * 1.7), np.sin(X[..., 2] * 1.1 + 2)], -1)
    return np.clip(120 + 80 * s, 0, 255)


def shoot(x, y, z, turn, up=0.0, fov=90.0, boxes=(POLE,), w=W, h=H):
    """(picture, depth along the view) of the room with boxes (low corner, high corner, colour) in it."""
    f = w / 2 / math.tan(math.radians(fov) / 2)
    v, u = np.mgrid[0:h, 0:w]
    d = np.stack([(u + 0.5 - w / 2) / f, -(v + 0.5 - h / 2) / f, -np.ones((h, w))], -1) @ axes(turn, up).T
    o = np.array([x, y, z], float)
    d = np.where(np.abs(d) < 1e-9, 1e-9, d)
    depth = np.maximum((LO - o) / d, (HI - o) / d).min(-1)
    rgb = colour(o + depth[..., None] * d)
    for lo, hi, c in boxes:
        a, b = (np.asarray(lo) - o) / d, (np.asarray(hi) - o) / d
        near, far = np.minimum(a, b).max(-1), np.maximum(a, b).min(-1)
        hit = (near < far) & (near > 0.05) & (near < depth)
        depth, rgb = np.where(hit, near, depth), np.where(hit[..., None], c, rgb)
    return rgb.astype(np.uint8), depth.astype(np.float32)


def save(folder, name, rgb, depth, confidence=None, cli=False):
    """One result under our names, or under the names of `worldlabs operations download`."""
    folder.mkdir(parents=True, exist_ok=True)
    image, z, c = ((f"{name}_image.png", f"{name}_depth.exr", f"{name}_depth_confidence.png") if cli else (f"{name}.png", f"{name}-depth.exr", f"{name}-confidence.png"))
    Image.fromarray(rgb).save(folder / image)
    write_depth(folder / z, depth)
    if confidence is not None:
        Image.fromarray(confidence.astype(np.uint8)).save(folder / c)
    return image, z, c


def context(folder, name, camera):
    asset = lambda f: {"assetId": f"local:{(folder / f).as_posix()}"}
    return {"imageAsset": asset(f"{name}.png"), "camera": camera, "depth": {"depthAsset": asset(f"{name}-depth.exr"), "confidenceAsset": asset(f"{name}-confidence.png")}}


def write_request(path, targets, contexts):
    path.write_text(json.dumps({"targetCameras": targets, "contextFrames": contexts, "returnDepth": True}), encoding="utf-8")
    return path


def posed_scene(folder, shots, step=0.0025):
    """A scene folder straight away: shots = [(place and angles, boxes)] -> transforms.json, images/, depths/."""
    frames = []
    for d in ("images", "depths"):
        (folder / d).mkdir(parents=True, exist_ok=True)
    for i, (at, boxes) in enumerate(shots):
        rgb, z = shoot(*at, boxes=boxes)
        Image.fromarray(rgb).save(folder / f"images/{i:03d}.png")
        Image.fromarray(np.round(z / step).astype(np.uint16)).save(folder / f"depths/{i:03d}.png")
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = axes(*at[3:5]), at[:3]
        f = W / 2 / math.tan(math.radians(at[5] if len(at) > 5 else 90.0) / 2)
        frames.append({"file_path": f"images/{i:03d}.png", "depth_file_path": f"depths/{i:03d}.png", "fl_x": f, "fl_y": f, "cx": W / 2, "cy": H / 2, "w": W, "h": H,
                       "transform_matrix": M.tolist()})
    (folder / "transforms.json").write_text(json.dumps({"camera_model": "OPENCV", "frames": frames}), encoding="utf-8")
    return frames
