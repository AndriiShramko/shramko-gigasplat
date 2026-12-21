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
Script: `scripts/proto/t_bed.py` (inv, look, grid, zone, photo, gt, sheet; system Python, heavy runs under memguard 3 GB). Outputs in `work/t_bed/` (gitignored), pictures in `work/t_bed/show/`.

- [x] 1 inventory and pick — **picked kitchen2 LOD1** (`C:\Users\andri\Downloads\TUTOR\LCC_PLY_USDZ\PLY\point_cloud\iteration_100\point_cloud_1.ply`, tag `kitchen2_l1`, read in place, cropped to raw box x -15..16, y -30..20, z -4..13).
  The `!scans` folders named in the brief hold only raw PortalCam captures (`.xbin`, 0.5–33 GB) and a 95k-point potree preview, with no trained splats. Training them needs LCC Studio (installed under AppData\Local\LccStudio, GUI, hours of GPU time), so that is not in T1. The trained PortalCam (XGRIDS LCC) PLY exports on this machine are in Downloads:

  | candidate | splats | extent at the floor band | quality look (`work/t_bed/show/inv_*.png`, `look_*.png`) |
  |---|---|---|---|
  | n46a (New folder (46)/PLY) | 1.37 M, SH0 | 3.9 × 4.4 m, one room | A bathroom: sharp tiles, window and lamps, but too small, with no open space. |
  | n46b (New folder (46)/PLY (1)) | 2.58 M, SH0 | 6.4 × 4.2 m, flat | A small apartment. At eye level in the middle of the room, beige haze and floaters fill the view. Too small. |
  | kitchen2 LOD2 | 3.81 M, SH3 | 11.4 × 30.3 m | Same scene as LOD1; renders as coarse square blocks. The gate picked the upper level (z 2.14, 54 % above): fail. |
  | **kitchen2 LOD1** | 7.63 M, SH3 | about 15 × 32 m, two levels (floor -0.4 and 2.1) | A conservatory full of plants and bookshelves, a corridor with steps into the house, a garden and terrace outside: sharp at 640 px. |
  | kitchen2 LOD0 | 15.3 M, SH3 | same | Does not render under memguard 3 GB (alloc fail at 2.92 GB peak). |

  Why LOD1: it is the only scan with a 15–40 m walkable area. It has walls, depth steps (two levels, steps into the corridor), overhangs (the glass roof, shelves, the balcony) and open space (the garden), and no large moving objects. Plants are hard content, but every variant sees the same content.
  Picture `look_kitchen2_l1_main.png` (at grid 0, -2.6, eye 1.6 m over -0.4): the bookshelf with monstera, the conservatory looking towards the dining table and the corridor, the glass wall onto the garden, and the shelves with plants. All are crisp, with no visible floaters.
- [x] 2 frame, grid, zone. Command: `t_bed.py grid --tag kitchen2_l1 --up rawz` and then `zone --tag kitchen2_l1 --trunk=-2.4,-12.1`.
  - **Up.** detect_up finds a plane tilted 1.79° from raw +Z; its check_up passes with ground -0.01. Raw +Z is the PortalCam gravity axis (LiDAR plus IMU). With frame_fix from raw +Z, check_up fails before the fix (cos 0.03, as expected in the S15 current frame) and **passes after** it, with ground **-0.16**. The 1.8° plane is most likely the sloping garden, so the grid frame is raw +Z up, and A_raw→grid = frame_fix @ M_CUR, which is the identity up to axis order (`work/t_bed/up_kitchen2_l1.json`).
  - **Grid.** `work/t_bed/grid_kitchen2_l1.npz`, key b536c9b99c56: 140 × 243 × 77 voxels at 0.15 m (21 × 36 × 11.5 m), 294,422 occupied, from 5.74 M splats with op ≥ 0.3. Built in 16 s, peak 2.52 GB.
  - **Zone.** M1 viewer_zone from the photo spot as trunk (-2.4, -12.1; ground there -0.344): **218.8 m², 20.7 × 36.3 m**, ground -1.38 to +1.77 m against -0.16 (the yard, the garden strip west of the conservatory, the terrace; the conservatory's own floor (33 m²) is not connected). The trunk at the requested 0, -2.6 stood on a table (ground 0.56). The script now searches a 0.5 m lattice within 3 m for a floor column. `zone_kitchen2_l1.png` shows the blue zone over the plan: the long west strip, the south yard and the area east of the greenhouse.
  - **Looks.** In `look_kitchen2_l1_south.png` (the photo spot) the greenhouse, the paved path to the conservatory door under the balcony, the fence with pots and the neighbour's house are all sharp. In `look_kitchen2_l1_west.png` (inside the west hedge) branches at 0.5 m cover the view in blocky leaves: GT views must look along free directions (≥ 2.5 m).
- [ ] 3 source photo
- [ ] 4 ground-truth set
- [ ] 5 compare script, self-test
- [ ] 6 variants A/B/C (after S19)

## Cost notes
