"""Numpy render oracle (spec §7) and the ``RenderedFrame`` contract (§5, E1).

Z-buffer of screen-aligned discs: each splat centre projects to (u, v) at z-depth z (along the optical axis) and
covers the pixel centres within ``3·max(scale_lin)·fx/z`` pixels, plus always the pixel holding its centre. The
nearest disc wins; colour ``clip(0.5 + 0.28209479·f_dc, 0, 1)``. No alpha blending: this is a geometry oracle.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from gigasplat.geometry.camera import Camera
from gigasplat.geometry.exr import write_depth
from gigasplat.geometry.splats import Splats, f_dc_to_rgb

SOURCES = ("numpy", "blender", "atlas")


@dataclass(frozen=True)
class RenderedFrame:
    camera_id: str
    rgb_path: Path | None
    depth_path: Path | None
    source: str

    def __post_init__(self):
        if self.source not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}")


def render(splats: Splats, cam: Camera, max_radius_px: int = 64, near: float = 1e-6):
    """-> (rgb float64 H×W×3 in [0, 1], depth float32 H×W, NaN where no splat)."""
    w, h = cam.width, cam.height
    pc = cam.world_to_cam(splats.pos)
    z = -pc[:, 2]
    front = z > near
    pc, z, idx = pc[front], z[front], np.nonzero(front)[0]
    u = cam.cx + cam.fx * pc[:, 0] / z
    v = cam.cy - cam.fy * pc[:, 1] / z
    r = np.minimum(3.0 * splats.scale_lin()[idx].max(axis=1) * cam.fx / z, max_radius_px)
    ok = (u + r >= 0) & (u - r < w) & (v + r >= 0) & (v - r < h)
    u, v, z, r, idx = u[ok], v[ok], z[ok], r[ok], idx[ok]
    order = np.argsort(r)
    u, v, z, r, idx = u[order], v[order], z[order], r[order], idx[order]
    pi, pj = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    rmax = int(np.ceil(r.max())) + 1 if len(r) else 0
    pix, depth_c, who = [], [], []
    for dj in range(-rmax, rmax + 1):
        for di in range(-rmax, rmax + 1):
            start = np.searchsorted(r, np.hypot(di, dj) - 1.5) if (di or dj) else 0
            if start >= len(r):
                continue
            ci, cj = pi[start:] + di, pj[start:] + dj
            d2 = (ci + 0.5 - u[start:]) ** 2 + (cj + 0.5 - v[start:]) ** 2
            m = ((d2 <= r[start:] ** 2) | (di == 0 and dj == 0)) & (ci >= 0) & (ci < w) & (cj >= 0) & (cj < h)
            pix.append(cj[m] * w + ci[m])
            depth_c.append(z[start:][m])
            who.append(idx[start:][m])
    depth = np.full(h * w, np.nan, np.float32)
    rgb = np.zeros((h * w, 3))
    if pix:
        pix, depth_c, who = np.concatenate(pix), np.concatenate(depth_c), np.concatenate(who)
        o = np.lexsort((depth_c, pix))
        pix, depth_c, who = pix[o], depth_c[o], who[o]
        first = np.ones(len(pix), bool)
        first[1:] = pix[1:] != pix[:-1]
        depth[pix[first]] = depth_c[first]
        rgb[pix[first]] = f_dc_to_rgb(splats.f_dc[who[first]])
    return rgb.reshape(h, w, 3), depth.reshape(h, w)


def render_scaled(splats: Splats, cam: Camera, k: int = 1, max_radius_px: int = 64):
    """``render`` at 1/k of the camera size (the radius cap scaled with it), each pixel repeated k × k up to the full
    size. The full-size render costs ~0.5 s per 1,000 near splats (one numpy pass per pixel offset up to the cap)."""
    k = max(1, int(k))
    if k == 1:
        return render(splats, cam, max_radius_px)
    small = Camera(cam.id, cam.level, cam.c2w, cam.fx / k, cam.fy / k, cam.cx / k, cam.cy / k,
                   math.ceil(cam.width / k), math.ceil(cam.height / k))
    rgb, depth = render(splats, small, max(1, max_radius_px // k))

    def up(a):  # each pixel → k × k (float32 RGB: the full-size float64 copy cost ~10 ms per 1280×720 frame)
        h, w = a.shape[:2]
        big = np.broadcast_to(a[:, None, :, None], (h, k, w, k) + a.shape[2:]).reshape((h * k, w * k) + a.shape[2:])
        return big[:cam.height, :cam.width]

    return up(rgb.astype(np.float32)), up(depth)


def write_frame(rgb, depth, out_dir, camera_id: str, source: str = "numpy") -> RenderedFrame:
    """Write ``rgb/<id>.png`` and ``depth/<id>.exr`` under ``out_dir``."""
    out_dir = Path(out_dir)
    rgb_path = depth_path = None
    if rgb is not None:
        rgb_path = out_dir / "rgb" / f"{camera_id}.png"
        rgb_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.round(np.clip(rgb, 0, 1) * 255).astype(np.uint8), "RGB").save(rgb_path)
    if depth is not None:
        depth_path = write_depth(out_dir / "depth" / f"{camera_id}.exr", depth)
    return RenderedFrame(camera_id, rgb_path, depth_path, source)


def render_frame(splats: Splats, cam: Camera, out_dir) -> RenderedFrame:
    rgb, depth = render(splats, cam)
    return write_frame(rgb, depth, out_dir, cam.id, "numpy")
