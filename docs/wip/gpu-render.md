# GPU renderer for 3DGS PLY (lane GPU-render)

Branch gpu-render (from test-bed at 2bd9f08), worktree C:\dev\gigasplat-wt\gpu-render.
Goal: a CUDA drop-in for the numpy renderer of scripts/proto/t_bed.py (45-310 s per 1280 x 720 view on the
7.6 M splat kitchen2_l1 scan, out of memory on near views). Same inputs, same outputs (png, depth npz).

## Status

- [x] 1. venv C:\dev\gigasplat-wt\.venv-gpu with torch CUDA and the gsplat prebuilt wheel (recipe below)
- [x] 2. backend scripts/proto/gpu_render.py; t_bed.py `--gpu` (numpy stays default), `--sh dc|ply`, `T_BED_WORK`
- [x] 3. validation on kitchen2_l1 v00 against the numpy v00 (scripts/proto/gpu_check.py; numbers below)
- [x] 4. GT set with `--gpu` into test-bed/work/t_bed/gt, sample sheet

### GT run (2026-12-21)

- Stopped the CPU run `t_bed.py gt --tag kitchen2_l1` (python 13860) and its memguard parent (3372) after it had
  finished v00..v18 (numpy render_s median 33.4 s, max 209.2 s over those 19); views.json parsed intact after the stop.
- GPU run (log work/t_bed/gt_gpu.log): v19..v51, 33 views in 20 s wall including the scene load, memguard peak commit
  4.67 GB; per view 0.2-0.7 s (render + seen mask; first view 3.1 s cold); GPU 79-80 C throughout, SM 1290 -> 210 MHz
  sampled after each view. **All 52 views present** (44 eye, 4 up, 4 down); views.json marks `backend` numpy / gpu and
  `gpu_temp_c`, `gpu_sm_mhz` on the GPU ones. Summary: seen_share median 0.001, 11 views with > 5 % seen, covered min
  0.001.
- Sheet: C:\dev\gigasplat-wt\test-bed\work\t_bed\show\gt_samples.png and gt_map.png (picks v00, v17 numpy; v44, v48
  GPU). Looked at it: the GPU views v44 and v48 are clean full-splat renders with only the usual near-camera streaks,
  while the numpy v00 is full of 48 px square blocks from the rcap cut, so v00..v18 (and the source photo) should be
  re-rendered with `--gpu` for a consistent ground truth; that is the lead's call, nothing was deleted.

### Left for the lead

- Decide on re-rendering gt v00..v18 and the source photo with `--gpu` (needs moving the old files aside; the rules of
  this lane said delete nothing). GPU v00 is ready in gpu_check/.
- Median depth on the GPU (numpy semantics) is not implemented; it would need a per-pixel pass over gsplat's sorted
  lists (`rasterize_to_indices_in_range`). Expected depth is what the lane asked for.
- t_compare.py can use the backend the same way (import gpu_render, swap `tb.render`); not wired, not tested.

### Validation (kitchen2_l1, v00, 7 454 192 splats after crop and opacity cut)

Outputs in C:\dev\gigasplat-wt\test-bed\work\t_bed\gpu_check\ (check_v00.json, check_v00_w320.json, side-by-side
v00_dc_vs_numpy.png = GPU | numpy | diff x4).
- **Full size 1280 x 720 against the numpy gt/v00.png: PSNR 19.27 dB, SSIM 0.850 (luma), mean |diff| 14.9 / 255.**
  Not close, and the cause is the numpy renderer: it cuts every splat footprint at rcap = 48 px (16 px at 480 width,
  scaled), so near, large splats become hard-edged squares (visible all over v00.png); gsplat draws them whole.
- **Proof: both at 320 x 180 with the numpy cut raised to 240 px: PSNR 39.01 dB, SSIM 0.991, mean |diff| 1.3 / 255,
  coverage (alpha >= 0.5) agreeing on 99.87 % of the pixels.** The two splat models agree; the residue is gsplat's
  0.999 alpha clamp vs 0.99 and its opacity-aware footprint vs numpy's 3 sigma box.
- Depth (GPU expected vs numpy median): full size median |diff| 0.35 m, p90 3.37 m, 38.6 % within the seen tolerance
  (0.05 + 0.03 z); at 320 px uncut 0.21 m, 1.41 m, 46.9 %. Expected depth averages the semi-transparent blurry
  foreground (this view looks through foliage); the median depth jumps to one splat centre. Seen mask: share 2.08 %
  GPU vs 2.64 % numpy, the masks agree on 97.98 % of the pixels.
- Full SH (`--sh ply`, degree 3, 16 x 3 coefficients): renders, 0.05 s warm, VRAM peak 2.0 GB, PSNR 18.87 vs numpy
  (SH0) at full size; load of the SH from the PLY 13 s.
- **Time per view: numpy 45.7 s (views.json render_s of v00) vs GPU 0.050-0.056 s warm (3.2-3.4 s cold: upload +
  CUDA init), ~850x. GPU 79-81 C before and after the renders (idle at 78 C, the laptop runs hot), SM 780-1770 MHz;
  VRAM peak 0.69 GB in SH0.** One render is far too short to heat the GPU.
- Consequence for lane T: the source photo (numpy, rcap 42 px) and gt/v00 carry the same square artefacts. GPU v00 is
  in gpu_check/v00_dc.png / .npz; the lead decides whether to replace v00 and re-render the photo with `--gpu`.

### Venv recipe

gsplat publishes Windows wheels (docs.gsplat.studio/whl/gsplat/) for cp310 only (1.4.0 .. 1.5.3, torch 2.0 .. 2.4,
cu118 / cu121 / cu124); none for 3.11 or 3.13. So Python 3.10.11 (python.org installer, Authenticode signed by the
Python Software Foundation) was installed per user into C:\dev\gigasplat-wt\.py310 with no launcher, no PATH change,
no file associations:

    python-3.10.11-amd64.exe /quiet InstallAllUsers=0 TargetDir=C:\dev\gigasplat-wt\.py310 PrependPath=0
        Include_launcher=0 InstallLauncherAllUsers=0 Shortcuts=0 AssociateFiles=0 Include_test=0 Include_doc=0
        Include_tcltk=0 Include_pip=1
    C:\dev\gigasplat-wt\.py310\python.exe -m venv C:\dev\gigasplat-wt\.venv-gpu
    .venv-gpu\Scripts\python.exe -m pip install --upgrade pip
    .venv-gpu\Scripts\python.exe -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cu124
    .venv-gpu\Scripts\python.exe -m pip install "gsplat==1.5.3+pt24cu124" numpy pillow packaging
        --extra-index-url https://docs.gsplat.studio/whl/pt24cu124

Result: torch 2.4.1+cu124 (CUDA 12.4, sees the RTX 3070 Laptop, sm 8.6), gsplat 1.5.3+pt24cu124 (precompiled
kernels load, no JIT build), numpy 2.2.6, pillow 12.3.0, packaging 26.4 (gsplat imports it but does not declare it).
Driver 617.42. gsplat 1.5.3 wants `covars` as N x 3 x 3 (not the 6-vector).
Memory: SH0 needs ~3 GB commit; full SH ~5.7 GB commit (CUDA allocations count toward the process commit under
WDDM, so memguard needs `--limit-gb 7.5` for `--sh ply`).

Run: `set T_BED_WORK=C:\dev\gigasplat-wt\test-bed\work\t_bed` then
`C:\dev\gigasplat-wt\.venv-gpu\Scripts\python.exe -X utf8 scripts/proto/t_bed.py gt --tag kitchen2_l1 --gpu`.

### Design decisions

- gsplat `rasterization` with `covars` = the cached scene's cov6 (the very covariances the numpy renderer uses),
  `eps2d=0.3` (= numpy's +0.3 px^2 blur), classic mode, near 0.3 m, black background, render_mode RGB+ED.
- Colour: SH0 by default (clip(0.5 + C0 f_dc), as numpy). `--sh ply` evaluates the PLY's SH (degree 3 in
  kitchen2_l1). The GT set stays SH0 so it matches the existing numpy v00 and the numpy source photo.
- Depth: gsplat expected depth, NaN where accumulated alpha < 0.5 (numpy gives the median depth with the same NaN
  rule); the difference shows at silhouettes only.
- t_bed.py writes under `T_BED_WORK` when set (the test-bed worktree's work/t_bed), else this worktree's work/t_bed.

## Cost notes

- 2026-12-21 worker, ~40 tool calls: most turns went to the gsplat API surprises (covars must be N x 3 x 3,
  undeclared `packaging`, WDDM commit tripping memguard on full SH) and to proving the 19 dB gap was the numpy rcap;
  a one-line note in the brief that gsplat Windows wheels are cp310-only and that numpy cuts footprints at 48 px would
  have saved about eight turns.
