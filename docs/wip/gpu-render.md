# GPU renderer for 3DGS PLY (lane GPU-render)

Branch gpu-render (from test-bed at 2bd9f08), worktree C:\dev\gigasplat-wt\gpu-render.
Goal: a CUDA drop-in for the numpy renderer of scripts/proto/t_bed.py (45-310 s per 1280 x 720 view on the
7.6 M splat kitchen2_l1 scan, out of memory on near views). Same inputs, same outputs (png, depth npz).

## Status

- [ ] 1. venv C:\dev\gigasplat-wt\.venv-gpu with torch CUDA and the gsplat prebuilt wheel
- [x] 2. backend scripts/proto/gpu_render.py; t_bed.py `--gpu` (numpy stays default), `--sh dc|ply`, `T_BED_WORK`
- [ ] 3. validation on kitchen2_l1 v00 against the numpy v00 (scripts/proto/gpu_check.py)
- [ ] 4. GT set with `--gpu` into test-bed/work/t_bed/gt, sample sheet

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

### Design decisions

- gsplat `rasterization` with `covars` = the cached scene's cov6 (the very covariances the numpy renderer uses),
  `eps2d=0.3` (= numpy's +0.3 px^2 blur), classic mode, near 0.3 m, black background, render_mode RGB+ED.
- Colour: SH0 by default (clip(0.5 + C0 f_dc), as numpy). `--sh ply` evaluates the PLY's SH (degree 3 in
  kitchen2_l1). The GT set stays SH0 so it matches the existing numpy v00 and the numpy source photo.
- Depth: gsplat expected depth, NaN where accumulated alpha < 0.5 (numpy gives the median depth with the same NaN
  rule); the difference shows at silhouettes only.
- t_bed.py writes under `T_BED_WORK` when set (the test-bed worktree's work/t_bed), else this worktree's work/t_bed.

## Cost notes
