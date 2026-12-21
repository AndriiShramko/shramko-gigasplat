# Test bed: a controlled location with ground truth (lane T)

The maintainer asked on 2026-12-21 (verbatim in the vault brief) whether we should test on a controlled location of our own rather than on his world, which mixes good and bad places.

The lead's decision is yes, and the two sources do different jobs:
- **His world** (lane Q, branch quality-study) is a free diagnostic. It shows where his world is blurry, but it cannot separate a bad capture method from hard content (skulls, flowers, sky), and it has no truth to compare with.
- **A test location** decides the method. Use one scene and one source photo, and run plan variants that differ in exactly one thing. Measure each result against ground truth and against the other variants from the same viewer points.

## Ground truth

The ground truth is one of the maintainer's own real 3DGS scans, in `C:\!AndriiShramko\work\!scans\`:
- Museum-Morski-Gdynia…;
- Christnass-Corner…;
- room-1/2/3…;
- default_2025-10-03…

Read-only. Copy what a script needs into this worktree's work/ (gitignored). Scans and renders are never committed.

Pick ONE scene, the best for a method test:
- good scan quality;
- a walkable area of about 15–40 m;
- walls, depth steps, overhangs and some open space;
- no large moving objects.

Write why in Status, comparing the candidates in a short table (size, gaussians, extent, quality look). Look at a render of each candidate.

## Stage T1 (free; no World Labs calls)
1. **Inventory and pick.** As above.
2. **Frame and grid.**
   - Up axis and floor with `check_up` and `frame_fix`.
   - Occupancy grid with the existing grid builder, under memguard.
   - The viewer zone from a chosen trunk point (viewer_cover M1).
3. **Source photo.** Render one "photo" at 1280×720 with a 72° horizontal FOV (a 25 mm-equivalent lens) from a natural eye-level spot. Use the renderer lane Q uses (`scripts/proto/q_study.py` render path on branch quality-study; read it, do not modify that branch). Save it with its pose as `cameras.json` in the Atlas convention (`gigasplat/plan` contract; RUB, intrinsics in px).
4. **Ground-truth set.**
   - Pick 40–60 held-out viewer points spread over the zone, at eye level plus a few up and down.
   - Render the scan from each at 1280×720 and 80°.
   - These are the reference images that every variant's world is compared against later.
5. **Measures, ready before any paid run.** A script `scripts/proto/t_compare.py` that, given a candidate splat world (PLY) aligned to the scene, renders it at the held-out points and scores each point:
   - PSNR, SSIM and, if available without new heavy installs, LPIPS, against the ground-truth render;
   - sharpness (variance of the Laplacian);
   - floater mass in free space;
   - depth error against ground-truth depth, where depth is rendered.

   Split every score into the part visible in the source photo and the generated part: the generated part has no exact truth, so report its sharpness, floaters and depth plausibility. Test the script by scoring the ground-truth scan against itself (it must be perfect) and a blurred copy (it must be worse).
6. **Variants (plans only).** Once lane S19 lands its planner on growth-planner (check `git log growth-planner`; merge it carefully, never force), make the plans:
   - **A:** S19 default (photo FOV, one view per station, known 0.30–0.85, rounds outward).
   - **B:** the same at 120° with `trunk_widen` (the maintainer's idea).
   - **C:** the maintainer's manual style: 144°, level, one target per request, a chain.
   
   Same view budget for all three, chosen so each variant is 1–2 requests of 12 views. Write the plan stats and a top-view picture per variant.

   If S19 has not landed when you reach this step, stop at step 5 and say so.

## Stage T2 (paid, NOT in this stage)
Run A, B and C through Atlas only after the maintainer has seen the plans in Blender and said yes to the credit cost. The lead asks him.

## Rules
- Heavy runs go under `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2`, retrying while it prints "nothing was started". Lanes Q and S19 may be running heavy work at the same time.
- Python: C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe (no scipy or matplotlib); the system Python has scipy and matplotlib.
- No World Labs calls. Never `git add -f` under work/.
- Do not touch work/maintainer, any Blender, or other worktrees except to read.

## Status
- [ ] 1 inventory and pick
- [ ] 2 frame, grid, zone
- [ ] 3 source photo
- [ ] 4 ground-truth set
- [ ] 5 compare script, self-test
- [ ] 6 variants A/B/C (after S19)

## Cost notes
