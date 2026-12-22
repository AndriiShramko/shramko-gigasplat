"""Lane GPU-render check: the gsplat backend (gpu_render.render) against the numpy ground truth of t_bed gt.

  T_BED_WORK=<test-bed>/work/t_bed  .venv-gpu/Scripts/python.exe scripts/proto/gpu_check.py --tag kitchen2_l1 --view v00

Renders the view with the GPU (SH0 and, with --sh-ply, full SH), times a cold and a warm render with the GPU
temperature, and compares with gt/<view>.png / .npz: PSNR (RGB) and mean SSIM (luma, t_compare.ssim_map), depth on
the pixels finite in both (|diff| median, p90, share within the seen tolerance), coverage agreement and the seen
mask (t_bed.seen_mask against the photo). Writes <T_BED_WORK>/gpu_check/<view>_{dc,ply}.png/.npz and check.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpu_render as gr  # noqa: E402
import t_bed as tb  # noqa: E402
import t_compare as tc  # noqa: E402


def compare(img, dep, seen, g_img, g_dep, g_seen):
    a, b = img.astype(np.float64) / 255, g_img.astype(np.float64) / 255
    mse = float(((a - b) ** 2).mean())
    both = np.isfinite(dep) & np.isfinite(g_dep)
    dz = np.abs(dep[both] - g_dep[both])
    tol = tb.SEEN_TOL[0] + tb.SEEN_TOL[1] * g_dep[both]
    cov_a, cov_b = np.isfinite(dep), np.isfinite(g_dep)
    return dict(psnr=round(10 * np.log10(1 / max(mse, 1e-12)), 2),
                ssim=round(float(tc.ssim_map(tc.luma(a), tc.luma(b)).mean()), 4),
                mean_abs_u8=round(float(np.abs(img.astype(int) - g_img.astype(int)).mean()), 2),
                depth_med_abs_m=round(float(np.median(dz)), 4), depth_p90_abs_m=round(float(np.percentile(dz, 90)), 4),
                depth_within_tol=round(float((dz <= tol).mean()), 4),
                covered=[round(float(cov_a.mean()), 4), round(float(cov_b.mean()), 4)],
                coverage_agree=round(float((cov_a == cov_b).mean()), 4),
                seen_share=[round(float(seen.mean()), 4), round(float(g_seen.mean()), 4)],
                seen_agree=round(float((seen == g_seen).mean()), 4))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--view", default="v00")
    ap.add_argument("--sh-ply", action="store_true")
    ap.add_argument("--uncapped", type=int, help="width: numpy with no rcap against GPU at this width")
    a = ap.parse_args()
    from PIL import Image
    gt = tb.OUT / "gt"
    out = tb.OUT / "gpu_check"
    out.mkdir(parents=True, exist_ok=True)
    views = {v["id"]: v for v in json.load(open(gt / "views.json", encoding="utf-8"))}
    v = views[a.view]
    cam = tb.cam_from_atlas(v["atlas"])
    photo, pdep = tb.load_photo()
    g_img = np.asarray(Image.open(gt / f"{a.view}.png").convert("RGB"))
    z = np.load(gt / f"{a.view}.npz")
    g_dep, g_seen = z["depth"], z["seen"]
    tb.GPU = gr
    if a.uncapped:          # numpy without the rcap footprint cut vs GPU, both at a small width (numpy stays feasible)
        k = a.uncapped / cam.width
        cs = tb.SimpleNamespace(**dict(vars(cam), width=a.uncapped, height=int(round(cam.height * k)), fx=cam.fx * k,
                                       fy=cam.fy * k, cx=cam.cx * k, cy=cam.cy * k))
        sc = tb.load_scene(a.tag)
        t0 = time.perf_counter()
        n_img, n_dep = tb.render(sc, cs, rcap=a.uncapped * 3 // 4)   # cut at 3/4 of the width, not 48 px
        t_np = time.perf_counter() - t0
        g_img, g_dep = gr.render(sc, cs)
        u8, n8 = tb.to_u8(g_img), tb.to_u8(n_img)
        Image.fromarray(np.concatenate([u8, n8], 1)).save(out / f"{a.view}_w{a.uncapped}_gpu_vs_numpy_uncapped.png")
        z0 = np.zeros(n_dep.shape, bool)
        res = dict(view=a.view, width=a.uncapped, numpy_uncapped_s=round(t_np, 1),
                   **compare(u8, g_dep, z0, n8, n_dep, z0))
        json.dump(res, open(out / f"check_{a.view}_w{a.uncapped}.json", "w"), indent=1)
        print(json.dumps(res))
        return
    res = dict(view=a.view, numpy_render_s=v.get("render_s"), gpu=None)
    for mode in (["dc", "ply"] if a.sh_ply else ["dc"]):
        tb.SH_PLY = mode == "ply"
        t0 = time.perf_counter()
        sc = tb.load_scene(a.tag)
        t_load = time.perf_counter() - t0
        times = []
        for _ in range(3):            # cold (upload + kernels) then warm
            t0 = time.perf_counter()
            img, dep = gr.render(sc, cam)
            times.append(round(time.perf_counter() - t0, 3))
            times.append(gr.gpu_temp())
        import torch
        res["gpu"] = torch.cuda.get_device_name(0)
        res[f"vram_peak_gb_{mode}"] = round(torch.cuda.max_memory_allocated() / 2 ** 30, 2)
        seen = tb.seen_mask(cam, dep, photo, pdep)
        u8 = tb.to_u8(img)
        tb.save_png(u8, out / f"{a.view}_{mode}.png")
        np.savez_compressed(out / f"{a.view}_{mode}.npz", depth=dep.astype(np.float32), seen=seen)
        diff = np.clip(np.abs(u8.astype(int) - g_img.astype(int)).sum(2) * 4, 0, 255).astype(np.uint8)
        Image.fromarray(np.concatenate([u8, g_img, np.repeat(diff[..., None], 3, 2)], 1)).resize(
            (1920, 360)).save(out / f"{a.view}_{mode}_vs_numpy.png")
        res[mode] = dict(n=len(sc.op), load_s=round(t_load, 1), render_s_and_temp=times,
                         **compare(u8, dep, seen, g_img, g_dep, g_seen))
        del sc
        gr._DEV.clear()
    json.dump(res, open(out / f"check_{a.view}.json", "w"), indent=1)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
