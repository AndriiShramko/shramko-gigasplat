"""E1 (Egypt photo, docs/experiments/E1-plan.md): free, local prediction of the L0 rig before any paid request.

The real rig is planned from the depth that images2PosedRGBD returns (paid). Before that, this script stands in a
hand-fitted corridor relief of the photo for that depth and runs the same planner (``plan_l0``) and the same pricing
(``l0_requests``) on it. Nothing here calls the network.

Relief (Atlas frame: Y up, metres, input camera at the origin looking -Z, pitched up PITCH_DEG, HFOV_DEG):
water y = -2.0 for |x| <= 5.5 (camera 2.0 m above the water); bank face |x| = 5.5 from y -2.0 to -0.65; platform
y = -0.65 (1.35 m above the water, about 7 steps of 0.19 m) for 5.5 < |x| <= 13; cliff and statue wall |x| = 13 from
y -0.65 to 45; first gate and what stands behind it z = -80 for |x| <= 13 up to y = 10.4 (gate 12.4 m tall);
sky and the floating pyramids: no depth. Numbers come from the photo's perspective (horizon at row 1100 of 1530,
vanishing point at the gate), see E1-plan.md "Scale".

    .venv/Scripts/python.exe -X utf8 scripts/e1_corridor.py [--out work/e1]

Writes <out>/rig.json (input camera, every L0 candidate with kept/reason, batches, requests with credits) and
<out>/relief.npz (z-depth of the input camera at RELIEF_W × RELIEF_H, NaN = sky) for scripts/e1_rig_blender.py.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from gigasplat.geometry.camera import Camera
from gigasplat.plan.estimate import request_rows
from gigasplat.plan.l0 import _rot_x, plan_l0, proxy_from_depth
from gigasplat.plan.pipeline import L0_SAMPLE_M, l0_requests
from gigasplat.plan.visibility import Occupancy

ROOT = Path(__file__).resolve().parents[1]
PITCH_DEG = 8.9  # horizon 335 px below the centre at f = 2135 px (photo 2720 × 1530)
HFOV_DEG = 65.0  # assumed; f = 1360 / tan(32.5°) = 2135 px
W, H = 1280, 720  # images2PosedRGBD targetResolution (default_resolution)
RELIEF_W, RELIEF_H = 640, 360
WATER_Y, PLATFORM_Y = -2.0, -0.65
CANAL_HALF, WALL_X, WALL_TOP = 5.5, 13.0, 45.0
BACK_Z, BACK_TOP = -80.0, 10.4


def input_c2w() -> np.ndarray:
    c2w = np.eye(4)
    c2w[:3, :3] = _rot_x(PITCH_DEG)
    return c2w


def corridor_t(d: np.ndarray) -> np.ndarray:
    """Distance along unit world rays from the origin to the relief (NaN = sky)."""
    best = np.full(len(d), np.inf)
    dx, dy, dz = d[:, 0], d[:, 1], d[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        def take(t, ok):
            ok = ok & (t > 1e-6) & np.isfinite(t)
            np.minimum(best, np.where(ok, t, np.inf), out=best)

        for y0, lo, hi in ((WATER_Y, 0.0, CANAL_HALF), (PLATFORM_Y, CANAL_HALF, WALL_X)):  # horizontal planes
            t = y0 / dy
            ax = np.abs(t * dx)
            take(t, (dy < 0) & (ax >= lo) & (ax <= hi))
        for x0, ylo, yhi in ((CANAL_HALF, WATER_Y, PLATFORM_Y), (WALL_X, PLATFORM_Y, WALL_TOP)):  # side faces
            t = x0 / np.abs(dx)
            y = t * dy
            take(t, (np.abs(dx) > 0) & (y >= ylo) & (y <= yhi))
        t = BACK_Z / dz
        take(t, (dz < 0) & (np.abs(t * dx) <= WALL_X) & (t * dy <= BACK_TOP))
    return np.where(np.isfinite(best), best, np.nan)


def relief_depth(cam: Camera) -> np.ndarray:
    """z-depth map (H × W, NaN = sky) of ``cam`` on the corridor relief."""
    jj, ii = np.mgrid[0:cam.height, 0:cam.width]
    r = cam.pixel_rays(ii.ravel() + 0.5, jj.ravel() + 0.5)
    n = np.linalg.norm(r, axis=1)
    d = (r / n[:, None]) @ cam.c2w[:3, :3].T
    return (corridor_t(d) / n).reshape(cam.height, cam.width)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "work" / "e1"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    cam = Camera.from_hfov("L0-00000", 0, input_c2w(), HFOV_DEG, W, H)
    small = Camera.from_hfov("L0-00000", 0, input_c2w(), HFOV_DEG, RELIEF_W, RELIEF_H)
    depth = relief_depth(small)
    pts_ok = np.isfinite(depth)
    extent = float(abs(BACK_Z))  # largest AABB side of the relief (its depth); same rule as l0_voxel_m
    v0 = float(np.clip(extent / 128.0, 0.02, 0.25))
    proxy = proxy_from_depth(small, depth, v0, L0_SAMPLE_M)
    occ, near = Occupancy.from_proxy(proxy), Occupancy.from_proxy(proxy, dilate=1)
    plan = plan_l0(cam, occ, near, input_depth=depth)

    scene = SimpleNamespace(mode="enhance", l0=SimpleNamespace(source="generate", quality="draft"))
    rows = {}
    for q in ("draft", "refined"):
        scene.l0.quality = q
        rows[q] = request_rows(l0_requests(SimpleNamespace(scene=scene, l0=plan)))

    batch_of = {t: b for b, bt in enumerate(plan.batches) for t in bt.targets}
    cands = [{"id": c.id, "kind": c.kind, "yaw_deg": c.yaw_deg, "pitch_deg": c.pitch_deg, "step": c.step,
              "kept": c.kept, "reason": c.reason, "hit_fraction": c.hit_fraction,
              "batch": batch_of.get(c.id), "c2w": np.asarray(c.c2w).tolist()} for c in plan.candidates]
    for rid, src in plan.repeats.items():
        cands.append({"id": rid, "kind": "repeat", "source": src, "kept": True, "reason": f"repeat of {src}",
                      "batch": batch_of.get(rid), "c2w": plan.cameras[rid].c2w.tolist(), "yaw_deg": 0.0,
                      "pitch_deg": 0.0, "step": 0.0, "hit_fraction": None})
    res = {"input": {"id": cam.id, "c2w": cam.c2w.tolist(), "hfov_deg": HFOV_DEG, "width": W, "height": H,
                     "pitch_deg": PITCH_DEG},
           "relief": {"water_y": WATER_Y, "platform_y": PLATFORM_Y, "canal_half": CANAL_HALF, "wall_x": WALL_X,
                      "back_z": BACK_Z, "back_top": BACK_TOP, "sky_fraction": float(1 - pts_ok.mean())},
           "v0_m": v0, "depth_median_m": plan.depth_median, "depth_centre_m": plan.depth_centre,
           "candidates": cands, "dropped_dolly": plan.dropped,
           "batches": [{"targets": b.targets, "context": b.context} for b in plan.batches],
           "requests": rows}
    (out / "rig.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    np.savez_compressed(out / "relief.npz", depth=depth.astype(np.float32), c2w=small.c2w, hfov_deg=HFOV_DEG)

    kept = [c for c in cands if c["kept"]]
    print(f"relief: sky {res['relief']['sky_fraction']:.0%} of the input, depth median {plan.depth_median:.1f} m, "
          f"centre {plan.depth_centre:.1f} m, v0 {v0:.3f} m")
    print(f"rig: {sum(c['kind'] == 'rotation' for c in kept)}/36 rotations kept, "
          f"{sum(c['kind'] == 'dolly' for c in kept)} dolly, {len(plan.repeats)} repeat(s), "
          f"{len(plan.batches)} batch(es) {[len(b.targets) for b in plan.batches]}")
    for c in cands:
        if c["kind"] == "rotation":
            hf = c["hit_fraction"]
            print(f"  {c['id']} yaw {c['yaw_deg']:5.0f} pitch {c['pitch_deg']:+4.0f}  probe {hf:4.0%}  "
                  f"{'batch ' + str(c['batch'] + 1) if c['kept'] else 'dropped'}")
        else:
            print(f"  {c['id']} {c['kind']} step {c['step']:.2f}  {c['reason']}  "
                  f"{'batch ' + str(c['batch'] + 1) if c['batch'] is not None else ''}")
    for q, rr in rows.items():
        tot = sum(r["credits"] for r in rr)
        print(f"requests ({q} recon): total >= {tot:,.0f} credits")
        for r in rr:
            print(f"  {r['id']} {r['task']:<19} targets {r['targets']:>2} context {r['context']:>2} "
                  f"slots {r['slots']:>2} {'>= ' if not r['price_known'] else ''}{r['credits']:,.0f}"
                  f"{'  OVER: ' + r['limit'] if r['limit'] else ''}")


if __name__ == "__main__":
    main()
