"""Light rebuild, outside Blender: display plan (points per frame, decimated splats) and the analysis arrays.

Run under the memory guard from the worktree root:
    python -m gigasplat.memguard --limit-gb 2 -- python -X utf8 scripts/web_import/light_prep.py work/web

- Display budget (gigasplat.memguard.preflight, 2 M points per scene): every frame gets an even pixel grid, the
  smallest stride whose confident pixels (confidence >= CONF) are <= PER_FRAME; the splats are cut to SPLATS points,
  drawn with probability proportional to opacity, and written as SPZ v2 for Blender's native importer.
- Analysis arrays (work/web/analysis_np/NNN.npz): world points of every 4th pixel in Blender axes, confidence, colour,
  camera-to-world. Same formulas as the Atlas extension 0.1.4 (cameras.from_wire, buffers.unproject), full-resolution
  depth read from the EXR on disk, one frame at a time. Checked against the dumps the extension itself made.
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.exr import read_depth  # noqa: E402
from gigasplat.geometry.spz import read_spz, write_spz  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

W = wi_out.out_dir()
PER_FRAME, SPLATS, CONF, S = 22_000, 500_000, 0.3, 4
API_TO_BLENDER = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)

memguard.require_free("web light prep")
frames = json.loads((W / "frames.json").read_text(encoding="utf-8"))
manifest = json.loads((W / "cameras.json").read_text(encoding="utf-8"))["frames"]


def c2w_blender(camera):
    e = camera["extrinsics"]
    x, y, z, w = e["quaternion"]
    q = np.array([w, x, y, z], float)
    w, x, y, z = q / np.linalg.norm(q)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = r, e["position"]
    return API_TO_BLENDER @ m


def unproject(depth, intr):
    h, w = depth.shape
    y, x = np.indices((h, w), dtype=np.float32)
    return np.stack(((x + 0.5 - intr["cx"]) / intr["fx"] * depth, -(y + 0.5 - intr["cy"]) / intr["fy"] * depth,
                     -depth), -1)


def scalar_image(path):
    im = Image.open(path)
    a = np.asarray(im, dtype=np.float32)
    if a.ndim == 3:
        a = a[..., 0]
    return a / (65535.0 if im.mode.startswith("I;16") or a.max() > 255 else 255.0)


out = W / "analysis_np"
out.mkdir(exist_ok=True)
plan = []
for f, item in zip(frames["frames"], manifest):
    cam = item["camera"]
    intr = cam["intrinsics"]
    depth = read_depth(W / item["depth"]["depthAsset"]["localPath"]).astype(np.float32)
    conf = scalar_image(W / item["depth"]["confidenceAsset"]["localPath"])
    rgb = np.asarray(Image.open(W / item["imageAsset"]["localPath"]).convert("RGB"))
    m = c2w_blender(cam)
    loc = unproject(depth, intr)[::S, ::S].reshape(-1, 3)
    world = loc @ m[:3, :3].T + m[:3, 3]
    np.savez_compressed(out / f"{f['n']:03d}.npz", pts=world.astype(np.float32), depth=depth[::S, ::S],
                        conf=conf[::S, ::S], rgb=rgb[::S, ::S], c2w=m, fx=intr["fx"], fy=intr["fy"], cx=intr["cx"],
                        cy=intr["cy"], w=intr["width"], h=intr["height"], stride=S)
    good = np.isfinite(depth) & (depth > 0) & (conf >= CONF)
    stride = next(s for s in range(2, 64) if int(good[::s, ::s].sum()) <= PER_FRAME)
    plan.append({"n": f["n"], "stride": stride, "points": int(good[::stride, ::stride].sum())})

# check against the extension's own dumps (made inside Blender before the rebuild), where they exist
old = W / "analysis"
for n in (0, 1, len(plan) - 1):
    p = old / f"{n:03d}.npz"
    if p.exists():
        a, b = np.load(p), np.load(out / f"{n:03d}.npz")
        ok = np.isfinite(a["pts"]).all(1) & np.isfinite(b["pts"]).all(1)
        print(f"frame {n:03d}: max |pts - extension| {np.abs(a['pts'][ok] - b['pts'][ok]).max():.2e}, "
              f"max |conf - extension| {np.abs(a['conf'] - b['conf']).max():.3f}, "
              f"max |c2w - extension| {np.abs(a['c2w'] - b['c2w']).max():.2e}")

src = next((W / "splats").glob("refined_*.spz"), None)
pts_total = sum(p["points"] for p in plan)
if src is None:
    # no splats run in this walk: the frames' depth clouds are the whole scene (blender_build_light draws only them)
    pre = memguard.preflight(pts_total, 0)
    (W / "display_plan.json").write_text(json.dumps({"per_frame": plan, "splats_file": None, "splats": 0,
                                                     "splats_source": 0, "preflight": pre, "conf_min": CONF},
                                                    indent=1), encoding="utf-8")
    print(f"display plan: {len(plan)} frames, {pts_total:,} points (strides {min(p['stride'] for p in plan)}-"
          f"{max(p['stride'] for p in plan)}), no splats (depth points only); "
          f"estimate {pre['estimate_bytes'] / memguard.GB:.2f} GB")
    raise SystemExit(0)
sp = read_spz(src)
n = len(sp.pos)
opa = 1 / (1 + np.exp(-sp.logit_opacity.reshape(-1).astype(np.float64)))
idx = np.sort(np.random.default_rng(0).choice(n, size=min(SPLATS, n), replace=False, p=opa / opa.sum()))
disp = W / "splats" / f"display_{len(idx) // 1000}k.spz"
write_spz(disp, sp.take(idx))
np.save(W / "splats" / "display_index.npy", idx)
pre = memguard.preflight(pts_total, len(idx))
(W / "display_plan.json").write_text(json.dumps({"per_frame": plan, "splats_file": disp.name, "splats": len(idx),
                                                 "splats_source": n, "preflight": pre, "conf_min": CONF},
                                                indent=1), encoding="utf-8")
print(f"display plan: {len(plan)} frames, {pts_total:,} points (strides {min(p['stride'] for p in plan)}-"
      f"{max(p['stride'] for p in plan)}), splats {len(idx):,} of {n:,} -> {disp.name}; "
      f"estimate {pre['estimate_bytes'] / memguard.GB:.2f} GB")
