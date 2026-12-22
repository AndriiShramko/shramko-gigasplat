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

## Stage T2a (paid generation run)
The maintainer said «Да, все шесть» (2026-12-22): all six variants (A, E, C, D, D-wide, B) on World Labs, about 40 credits per generated view, 5,600 credits for the export's targets; hard ceiling 6,200 credits of total T2 spend. No other paid call (no splat fusion, no images-to-posed-images, no prompt enhancement, no retries of successful requests). Not "round 3" of growth.
- **Script:** `scripts/proto/t2_run.py` on the existing client (`AtlasClient` upload, journal `run_task`, download; `prices.quote`; `BudgetGuard`); `plan` (free), `rehearse` (mock transport, dummy key, run twice), `send --paid-send`.
- **Body:** one atlasGenerate per exported request, export order inside a variant, variants A, E, C, D, D-wide, B; `returnDepth: true`, 1280 × 720, `enhancePrompt: false`, no prompt, seed 59. Context = the photo (depth and camera from the scan render) + up to 10 generated views of earlier requests of the same variant, ranked by overlap with the request's targets (returned depth back-projected into the targets' frusta; zero-overlap views left out).
- **Account:** profile `maze2`, key `WLT_API_KEY_2`, the key rounds 1 and 2 used (the brief named `WLT_API_KEY`, a different key; the rule "the account rounds 1 and 2 used" decides). A free GET of round 2's operation must show owner `acct_9d14…` before any POST; every T2 operation's owner is checked too.
- **Run state:** `work/t_bed/t2/state.json` (per variant and request: status, op id, slots, bound, context, files), journal `work/t_bed/t2/journal.jsonl`, outputs in `work/t_bed/t2/<V>/req<k>/` (images, depth EXR, confidence, `frames.json` with returned and grid cameras, `operation.json` raw, `request.json` with asset ids, no key), contact sheets `work/t_bed/t2/<V>/contact.png`. Resume: `send --paid-send` again; a done step is never re-POSTed, a submitted one is waited on by its operation id.
- **Lead decision (22.12, after the ceiling held the run):** the 15 unsent requests (C 13–20, D 1–2, D-wide 1–2, B 1–3; 80 targets) stay unsent. They are sent only if T2b shows that the local predictor cannot answer their question, and only after the maintainer's new yes.

## Stage T2b (free; scoring the paid views and a local predictor)
The maintainer (22.12) wants paid runs to be the last step: placement is checked locally and only the single critical question is paid for. He let T2a finish but asked to be told plainly whether it helped or was wasted. T2b answers that. Its main output is a **local predictor**: from numbers the planner computes before any paid call, predict how wrong Atlas will be on a view, so later plans can be judged for free. No World Labs call of any kind.
1. Ground truth per generated view: the scan (kitchen2 LOD1, T1 crop) rendered at each returned frame's pose and intrinsics (gsplat GPU, full SH), RGB and z-depth; alignment checked on overlays.
2. Error per view: depth AbsRel and share within 10 %, invented share (> 25 % off the scan surface), mask share, scale; SSIM and PSNR at 320 px on the mask; cross-view consistency inside a variant.
3. Planner features per view with the planner's own code (R4 known against the context actually sent, S20 Z4/Z5 shares, step against D/3 and FOV/2, and so on).
4. Predictor: rank correlations; a linear model of at most 3 features trained on A and tested on E and C, and back.
5. The maintainer's questions: A against E, C as a chain (drift, the 3 near-copies), which planner rule separates good views from invented ones.
6. Pictures: 4 best and 4 worst views (Atlas | scan | error map) and one chart.
7. Verdict, written plainly.
- **Script:** `scripts/proto/t2b_eval.py` (`gt` in .venv-gpu, `feat` in the blender-panel venv, `err` / `pred` / `pics` in the system Python); outputs in `work/t_bed/t2b/` (gitignored).

## Stage T2c (free; checking T2b's two headline claims)
The lead's review of T2b: both claims that will drive the planner are confounded. (1) "Atlas depth is not metric, its scale changes per view" took the scale over the whole mask, invented content included. (2) "One request keeps far views consistent, 0.69 against 0.25" compared requests whose scales differ (A request 1 about 1.9, requests 2–3 higher). No World Labs call; reuses T2b's scan renders and Atlas depth.
1. Rule out our own reading: Atlas EXR channels and grid, z-depth or range, row order, units; the photo depth T2a sent as context (field, units, encoding) against the docs.
2. One scale per request fitted on the pixels the photo saw; consistency inside a request, across A's requests and in E, near and far; the spread of the per-view seen scale inside each request.
3. Verdict in three sentences.
- **Script:** `scripts/proto/t2c_eval.py` (`read` in the blender-panel venv, `scale` in the system Python); outputs `work/t_bed/t2c/read.json`, `scale.json` and logs (gitignored).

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
- [x] 3 source photo. Command: `t_bed.py photo --tag kitchen2_l1 --at=-2.4,-12.1 --yaw 75`. Files: `work/t_bed/photo/photo.png`, `cameras.json` (Atlas `{"frames":[…]}`, rub, world = raw PLY frame) and `photo.json`.
  - Pose: position raw [-2.4, -12.1, 1.256] (eye 1.6 m over the zone ground -0.344), quaternion xyzw [0.7011, -0.0923, -0.0923, 0.7011], yaw 75° (from +X towards +Y), pitch 0. fx = fy = 880.88, cx 640, cy 360, 1280 × 720, hfov 72°.
  - The spot is in the zone and not in an occupied voxel. Covered 0.998; depth p10/p50/p90 2.35 / 6.37 / 8.67 m; render 309 s.
  - Re-rendered on the GPU with full SH in T1b-1 (see that row). The text below describes the numpy picture: the paved yard with a garden hose, the conservatory's glass door full of plants under the balcony overhang, the greenhouse at the right, and the garden path with steps and the hedge at the left. Known defect: a large dark blurred cloud (scan haze, LOD1) fills the upper middle above the conservatory roof, and every variant will inherit it.
- [x] 4 ground-truth set: **52 views** in `work/t_bed/gt/` (`views.json`, `cameras.json`, `vNN.png`, `vNN.npz` = depth float32 + `seen` mask: the pixel's surface is in the photo's frustum and within 0.05 m + 3 % of its depth there). 44 at eye height 1.6 m, 4 "up" at 2.6 m with pitch -20°, 4 "down" at 0.9 m with pitch +8°; farthest-point sampling over the zone's 1 m viewpoints, none within 1 m of the photo, x -8.6 to 11.3, y -22.1 to 13.8, ≥ 2.7 m free in front.
- [x] T1b-1 **one renderer** (22.12.2026). The GPU (gsplat, full SH degree 3 from the PLY) is now the default in `t_bed.py` and `t_compare.py`; `--numpy` gives the old renderer, `--sh dc` SH0 on the GPU, `--gpu` is accepted as a no-op. `gpu_render.render` splits a view in two at a 16 px tile row when it runs out of memory (the tile grid stays aligned) and empties the CUDA cache after every pass.
  - Moved aside, nothing deleted: the numpy photo (`work/t_bed/numpy_old/photo/`), numpy v00–v18 (`numpy_old/gt/`), and the GPU SH0 v19–v51 (`work/t_bed/gpu_sh0_old/gt/`), each with a copy of the old `views.json`.
  - Re-rendered the photo and all 52 views on the GPU with full SH, in one process each (`photo_gpu.log`, `gt_gpu_sh.log`). Photo: 19 s wall, of which ~13 s is the SH load; pose unchanged; covered 0.998; depth p10/p50/p90 2.55 / 6.36 / 8.89 m. GT: **52 views in 40 s wall, render_s sum 26.0 s, max 3.4 s (cold)**, 7 strip splits, GPU 69 °C before and 72–76 °C during. Seen share median 0.00055, 8 views with > 5 % seen.
  - Memory: full SH peaks at the memguard limit of 7.5 GB commit (CUDA memory counts under WDDM), so these runs use `--limit-gb 7.5 --min-free-gb 2` rather than 3 (the GPU lane's recipe). An earlier try hit OOM on the photo, which led to the strip split. A run interrupted by the network outage left `views.json` out of step with the files, so every entry was reset and the whole set was rendered again by a single process.
- [x] T1b-2 **weak views re-picked** (`t_bed.py repick --tag kitchen2_l1`, 18 s, log `work/t_bed/repick.log`). The views under 0.3 covered after the full-SH render were v03 (0.0014), v13 (0.165) and v42 (0.206). For each, the nearest zone point that is free and more than 1 m from the photo and the other views turned out to be its own point, so only the yaw changed. **v03 yaw 60 → 135, covered 0.663; v13 345 → 285, 0.644; v42 15 → 90, 0.617.** The old pose is kept in `views.json` under `repicked_from`. The set's minimum covered is now 0.427 (v21; v34 is 0.523, both kept because they are above 0.3).
  - Sheet: `work/t_bed/show/gt_samples.png` (`--picks 2,9,36,47`), `gt_map.png`, and the new contact sheet of all 52 views, `gt_all.png`.
    - v02: the house gable with the greenhouse and potted plants, sharp, with a blurred near conifer over the right third.
    - v09: the path along the conservatory's glass wall, with ivy, a red maple and steps, sharp; 7.8 % is seen in the photo (the maple and the path, tinted).
    - v36: the terrace with a bicycle and chairs and the greenhouse in front of the gable, sharp.
    - v47 (up, pitch -20°): the wooden deck with the table, chairs and parasol, the greenhouse, and a person sitting by the wall (static in the scan); 13 % is seen in the photo.
  - Contact sheet: v03 and v42 now pass on coverage, but much of what they cover is blurred near foliage or a wall. About 8 views (v18, v22, v33, v50, v51 and others) are mostly near leaves. That is the scan's hedges, and it stays as it is.
  - Source photo (`work/t_bed/photo/photo.png`, GPU with full SH): the conservatory's glass door full of plants, the hose on the paving, the greenhouse at the right and the garden path at the left are sharp, with no square blocks. The scan's dark haze cloud above the conservatory roof is still there.
  - **To show the maintainer:** the photo `work/t_bed/photo/photo.png` and GT `work/t_bed/gt/v02.png`, `v09.png`, `v36.png`, `v47.png` (all four together in `show/gt_samples.png`).
- [x] T1b-3 **compare self-test passes** (22.12.2026, GPU full SH, all 52 views; `t_compare.py --selftest`, log `work/t_bed/selftest.log`, per-view rows in `work/t_bed/compare/selftest_*.json`). It printed `self_perfect: true, blur_worse: true, drop_worse: true` in 107 s wall for 3 × 52 renders and scores. Peak commit was 6.92 GB under the 7.5 GB limit. GPU 76 °C before, 78–79 °C after each run. The first try crashed with an access violation at the 7.5 GB limit; `gpu_render` now keeps the SH on the card only and drops the 1.4 GB host copy. Medians, seen part (27 views with seen pixels) / generated part (52 views):

  | copy | PSNR dB | SSIM | sharpness ratio | depth_rel | floater px | cover | floater mass in zone air (per m²) |
  |---|---|---|---|---|---|---|---|
  | scan vs itself | inf / inf | 1.0 / 1.0 | 1.0 / 1.0 | 0 / 0 | 0 / 0 | 1.0 / 1.0 | 305.1 (1.394), 3403 splats |
  | blur, every scale ×2 | 16.81 / 16.44 | 0.576 / 0.626 | 0.096 / 0.096 | 0.118 / 0.270 | 0.139 / 0.474 | 1.0 / 1.0 | 305.1 (1.394) |
  | 20 % dropped | 28.06 / 26.71 | 0.943 / 0.932 | 1.056 / 1.039 | 0.009 / 0.010 | 0 / 0 | 1.000 / 0.995 | 249.5 (1.140), 2758 splats |

  How to read them:
  - PSNR, SSIM and depth separate both degradations from the truth.
  - Sharpness falls 10× under blur, but it **rises** about 5 % when splats are dropped, because the holes add speckle. Sharpness alone is not a quality score; read it together with SSIM.
  - Floater mass counts splat centres and opacity, so it does not see blur, and thinning lowers it. It measures stray matter in the air, not quality.
  - The scan itself already has 1.39 opacity per m² of zone in free air: that is the floor for any variant.
- [x] 5 `scripts/proto/t_compare.py` is written (PSNR, SSIM, LPIPS when installed, Laplacian sharpness, coverage, depth_rel, floater pixels and floater mass in the zone's free air, split seen / generated, `--align` for a similarity). **Not run yet; it needs the GT set.** Self-test: `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/t_compare.py --selftest --n 4`. It must print `self_perfect: true, blur_worse: true`; this takes 8 renders, about 10–40 min. Record the numbers here.
- [x] T1c-1 **merged growth-planner at 433380e** (S19c Y7 verdict: rows and time pass, pictures fail) with `git merge --no-ff growth-planner`, merge commit 8feb127; no conflicts (test-bed had not touched the planner files). Tests touching the merged files (gain_s19, mould_s17, order_zone_s18, planner_gate_s18c, prune_gate_s19c, r1_origin_s19c, r7_evenness_s18d, viewer_plan_s18, viewer_plan_s19, viewer_cover; no Blender), under memguard 3 GB: **37 passed, 1 skipped, 1 deselected, 1 xfailed in 75 s** (log `work/t_bed/plans/merge_tests.log`).
- [x] 6 / T1c-2 **plans A/B/C** with `scripts/proto/t_plans.py` (blender-panel venv, 5–10 s per plan, peak 0.65 GB). Each plan is in `work/t_bed/plans/<V>/tree.json` (the s18_show / Blender panel format, plus `photo_pose` and `t_bed_variant`), with `req.json`, `summary.json` and the top view `show/s18_top.png`. The pose is the photo camera from `work/t_bed/photo/cameras.json`; the grid frame is the raw PLY frame.
  - **Variants.** A is the S19 default: `fov_deg` 0 resolves to the photo's 72°, tiers 3 up and 1 down, one view per station, known in 0.30–0.85, rounds of at most 12. B is A at `fov_deg` 120 with `trunk_widen`. C is `fov_deg` 144, tiers 0, `round_views_max` 1 (one target per request), and level. The planner has no level setting, so `t_plans` patches it in memory, for C only: pitch 0 in every layer, the trunk steps without their -45 layer, and the look-back view held level. The patch stops with an error if the planner source changes. The planner files are not edited.
  - **Budget: 18 target views each** (the photo is not a target). At 24, C ran out of stations at 18 ("no stations beyond band 15"), so 24 could not be equal. At 24, A covered 0.434 and B covered 0.601 with every row passing.
  - **Requests.** S19 Y4 makes one request per generation (`generations[*].requests`), so no variant fits in 1–2 requests. A needs 10, B 7 and C 18.

  | | A (72°) | B (120°, widen) | C (144°, level, chain) |
  |---|---|---|---|
  | target views (+ photo) | 18 + 1 | 18 (photo replaced) | 18 + 1 |
  | stations (views per station) | 10 (trunk 10, the rest 1) | 16 (trunk 3, the rest 1) | 19 (1 each) |
  | generations = requests (views per request) | 11 = photo + 10 (2,2,1,2,1,1,1,1,2,5) | 7 (1,2,1,2,6,4,2) | 19 = photo + 18 (1 each) |
  | uncut plan rounds | 2,3,12,12,7,8,3,2,1,1,1,2 | 2,6,12,5,4,6,4,1,2,4,1,3,2,1,4,2 | 21 × 1 |
  | pitch mix (with the photo) | -45: 4, 0: 10, +30: 5 | -45: 10, 0: 4, +30: 4 | 0: 19 |
  | coverage at need ×1 (×2) | 0.369 (0.369) | **0.553** (0.553) | 0.512 (0.521) |
  | views to 0.5 at ×1 | not reached | 13 | 18 |
  | pair share | 0.143 | 0.455 | 0.353 |
  | vppd ≥ 15 share of covered | 0.0001 | 0.0001 | 0.0001 |
  | failing rows | R2 (Spearman 0.947), R5, R6, R9 | R5, R6 | R2 (0.947), R5, R6, R10 (the 72° photo counts as a narrow trunk view) |
  | stations over the zone | 7 / 10 | 11 / 16 | 15 / 19 |

  The vppd ≥ 15 share is about 0 for all three. At 1280 px, 120° gives 10.7 px/deg and 144° gives 8.9 px/deg at the frame centre. A (17.8 px/deg) is also at 0.0001. Not verified why: possibly the viewer stands nearer to the target than the best camera.
  - **Pictures** (`work/t_bed/plans/<V>/show/s18_top.png`):
    - A: a heap at the trunk. 10 of the 19 views (the photo and 9 trunk views, generations 1–7) stand on the photo spot. The other 9 stations stay within 6 m south and east of it, so the north strip of the zone (y > -8, about 20 m) and the east yard are empty. One view (N12, pitch +30) is 69 % sky.
    - B: no heap: 3 views at the photo spot, and no two stations share a 0.1 m column. 7 of the 16 stations are on layer 2 (median height 3.2 m over the ground), and 10 of the 18 views look down at -45. The north strip is empty again, and two +30 views are 56–57 % sky.
    - C: no heap. 19 level stations sit on an even lattice of about 2 m across the south yard (x -4.3 to 9.4, y -20 to -8). No station is north of y -8, and 13 of the 19 views are 30–54 % sky, because a level 144° frame shows the whole upper half.
    - Views into walls are **not measured**: the tree has no per-view near-depth share. The sky shares are the planner's `empty` share of rays.
  - **Remake in one command** (about 30 s: it plans A, B and C, exports and draws the top views; run it from the worktree after S20 changes the planner):
    `cd C:/dev/gigasplat-wt/test-bed && PY=C:/dev/gigasplat-wt/blender-panel/.venv/Scripts/python.exe && PYTHONPATH=. $PY -X utf8 -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- $PY -X utf8 scripts/proto/t_plans.py remake --budget 18`
    Since T1d, `remake` plans all six variants by default; add `A B C` to plan only these. The remake was checked: it gave the same stats for all three. The `--show-python` default is the system `python`, which has matplotlib. If S20 changes `grow_steps` or `look_back`, C's level patch stops with an error, and `t_plans.level_only` needs the new source strings.
- [x] T1c-3 **T2 request export, with no World Labs call** (`t_plans.py export`, part of `remake`): `work/t_bed/plans/t2_requests.json`. Each request lists:
  - its sources: the photo (`work/t_bed/photo/photo.png`, dropped after request 1 in B because of `trunk_widen`) plus every frame of the earlier requests, because Y4 makes known count against earlier rounds;
  - its targets, as Atlas cameras (rub position and quaternion xyzw, fx = fy from the FOV, cx 640, cy 360), all at **1280 × 720**;
  - its credits, at 40 per view.

  The export stops if any request goes over the Atlas limit of 128 sources plus targets; the largest is C's last request, with 18 sources and 1 target. Every variant has more than one request, and each later request needs frames from the earlier ones, so **all three are sequential chains**.

  | variant | requests | views | credits | sequential | most sources in one request |
  |---|---|---|---|---|---|
  | A | 10 | 18 | 720 | yes | 14 |
  | B | 7 | 18 | 720 | yes | 16 |
  | C | 18 | 18 | 720 | yes | 18 |
  | all | 35 | 54 | **2160** | | |

  **Not verified:** whether Atlas accepts generated frames as sources without depth, and what it charges for sources: the 40 credits per view count targets only. T2 still waits for the maintainer's yes in Blender.
- [x] T1d-1 **variants D, D-wide and E in `t_plans.py`**, built from the planner's primitives without editing the planner: `vc.viewer_zone` / `zone_viewpoints` / `Targets` / `cover_pairs` (the viewer coverage measure), the S20 Z4/Z5 sky and near shares (a copy of growth-planner's `tree_requirements.view_shares` / `shares_ok`, used from `tr` once merged: sky ≤ 0.25, near ≤ 0.30 within 0.5 m, median depth ≥ 1 m), and R7's b (`pg.spacing` at `pg.station_depth`) with Y2's 0.5·mean b rule.
  - **D: skeleton first.** Candidate stations: eye height (1.6 m) over the zone ground on a 1 m lattice, clearance ≥ 0.5 m (187 stations). Request 1: 12 stations by farthest-point sampling (xy, seeded with the photo spot) over the stations that have a yaw within the limits; each takes 72°, pitch 0 and, of the 12 yaws (30° steps) within the limits, the one covering the most viewer-target weight. Request 2: 12 fill-in views at 72° (yaws ×12, pitches 0 / -45 / +30, the planner's ground-layer set), greedy by coverage gain at need ×1 on a 30k target sample (seed 1; the measure uses 100k, seed 0) with the photo and the skeleton counted as covered, each a new station ≥ 0.5·mean b from every station, within the limits.
  - **D-wide:** D's 12 skeleton stations at 120° (yaw re-picked at 120° under the same limits; all 12 found one), `context_only: true` on the view and in the export. **Decision:** its fill-in counts only the photo as covered, because the skeleton is not fused; counting it would steer the fill away from what only the unfused skeleton sees. Spacing still counts the skeleton stations.
  - **E:** A planned at 24 by the current planner (merged 433380e), with all 24 targets moved into one request after the photo.
  - **ORACLE caveat:** D and D-wide place stations, and pick yaws by the shares, using the scan's free space and surfaces. From one photo the far free space is unknown, so a real plan cannot do this. D and D-wide also optimise the coverage measure directly (on another sample), while A, B and C use the planner's own gain. Their coverage lead is an upper bound, not a fair win.
- [x] T1d-2 **six variants at 24 views** (`remake --budget 24`, 99 s, peak 0.85 GB, log `work/t_bed/plans/t1d_remake.log`). The A, B and C plans in `work/t_bed/plans/` are now at 24 too; the T1c table above stays as the 18-view record, and `remake --budget 18 A B C` brings it back. Stats per variant are in `summary.json` (the measure sees no context-only frame):

  | | A (72°) | B (120°, widen) | C (144°, level, chain) | D (skeleton 72°) | D-wide (skeleton 120°, context only) | E (A in one request) |
  |---|---|---|---|---|---|---|
  | views (targets) | 25 (24) | 24 (24, photo replaced) | 19 (18: no stations beyond band 15) | 25 (24) | 25 (24, 12 context only) | 25 (24) |
  | stations | 16 (10 views at the photo spot) | 22 | 19 | 25 | 25 | 16 (as A) |
  | requests (views each) | 11 (2,2,1,2,1,1,1,1,2,5,6) | 9 (1,2,1,2,6,4,2,3,3) | 18 × 1 | 2 (12, 12) | 2 (12, 12) | **1 (24)** |
  | FOV | 72 | 120 | 144 (+ the 72 photo) | 72 | 120 × 12, 72 × 13 | 72 |
  | pitch mix (with the photo) | -45: 9, 0: 11, +30: 5 | -90: 1, -45: 15, 0: 4, +30: 4 | 0: 19 | -45: 4, 0: 18, +30: 3 | -45: 3, 0: 21, +30: 1 | as A |
  | coverage ×1 | 0.434 | **0.601** | 0.512 | 0.539 | 0.429 fused (0.578 with the context frames) | 0.434 |
  | views to 0.5 / pair share | – / 0.207 | 13 / 0.496 | 18 / 0.353 | 20 / 0.256 | – / 0.125 | – / 0.207 |
  | vppd ≥ 15 share, floor 0 (floor 30 mm) | **0.222** (0.0001) | 0.048 (0.0001) | 0.031 (0.0001) | 0.194 (0.0001) | 0.168 (0.0001) | 0.222 (0.0001) |
  | max sky / max near (targets) | 0.686 / 0 | 0.522 / 0.088 | 0.338 / 0 | 0.245 / 0 | 0.226 / 0 | 0.686 / 0 |
  | targets over the sky / near limits | 2 | 6 | 12 | 0 | 0 | 2 |

  - The floor explains T1c's open question: with the 30 mm GSD floor, vppd ≥ 15 needs a viewer about 26 m from the target, so every variant reads 0.0001. At floor 0, the 72° variants lead (A/E 0.22, D 0.19) and the wide ones trail (B 0.05, C 0.03). Coverage ×1 is the same at both floors.
  - **Pictures** (`work/t_bed/plans/<V>/show/s18_top.png`, s18_show, system Python):
    - D: the skeleton (gen 2) spans the whole zone, from the north tip (y 13.7) down the west strip (y 8, 1) to the east edge and the south corner. Several skeleton stations sit on the zone border (farthest-point sampling pushes to the extremes). The fill (gen 3) goes mostly into the south yard, plus three in the strip (y 1.8, 2.8, 12). There are no heaps, but the strip has gaps at y -5..0 and 3..7.
    - D-wide: the same skeleton. With only the photo counted as known, 11 of the 12 fill stations go to the south and east yard (the 12th is at y 6.9, next to a skeleton station), so the fused set leaves the north strip almost empty: 4 of its 25 stations are north of y -5.
    - E: the same stations as A: a heap at the photo spot (10 of 25 views, the 2·1..2·9 label run), the other 15 stations within about 7 m of it (x -4.3 to 3.5, y -17.7 to -8), and the north strip and the east yard empty.
- [x] T1d-3 **T2 export for all six** (`work/t_bed/plans/t2_requests.json`, no World Labs call). Credits are 40 per generated target; context-only frames are generated too, so they cost the same. "Sequential" means a request needs frames from an earlier request.

  | variant | requests | views | credits | sequential | most sources in one request | context-only frames |
  |---|---|---|---|---|---|---|
  | A | 11 | 24 | 960 | yes | 19 | none |
  | B | 9 | 24 | 960 | yes | 21 | none |
  | C | 18 | 18 | 720 | yes | 18 | none |
  | D | 2 | 24 | 960 | yes (request 2 takes the photo + 12 skeleton frames) | 13 | none |
  | D-wide | 2 | 24 | 960 | yes (as D) | 13 | the 12 skeleton frames S1..S12 (sent in request 2, not fused) |
  | E | 1 | 24 | 960 | **no** | 1 (the photo) | none |
  | all | 43 | 138 | **5520** | | | |

  **Remake in one command** (about 100 s: plans all six, stats, export, top views):
  `cd C:/dev/gigasplat-wt/test-bed && PY=C:/dev/gigasplat-wt/blender-panel/.venv/Scripts/python.exe && PYTHONPATH=. $PY -X utf8 -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- $PY -X utf8 scripts/proto/t_plans.py remake --budget 24`
  - **Not verified:** whether Atlas takes 24 targets in one request in the order given or reorders them (the docs allow about 1,500 targets with 8 context frames); whether it accepts generated frames as sources; and what it charges for sources.
  - **Left for the lead:** pick which variants go to T2 (all six cost 5520 credits). The six plans can be shown in Blender from `work/t_bed/plans/<V>/tree.json`.
- [x] T1e-1 **merged growth-planner at efe3c4b** (S20d: Z12 known per generation, requests of ≤ 12 formed at export; Z2b up to 3 level views turned by FOV/2 at the photo station) with `git merge --no-ff efe3c4b`, merge commit 389194f. **No conflicts**: test-bed had touched no planner file and growth-planner no `t_*` file. Tests under memguard 3 GB (log `work/t_bed/plans/t1e_merge_tests.log`): `test_kitchen2_s20d.py`, `test_kitchen2_s20.py`, `test_kitchen2_s20c.py`, `test_viewer_plan_s20.py`: **15 passed, 1 xfailed in 36 s**, peak 0.69 GB. Test-bed has no tests of its own before T1e. `docs/agent-map.md` came with the merge.
- [x] T1e-2 **angles normalised in the plan export** (`t_plans.norm_angles`, `norm_tree_angles`): every view's `yaw_deg` / `pitch_deg` in tree.json (skipped views too) and the photo pose's heading are in [0, 360) and [-90, 90]; a pitch past a pole folds back and turns the yaw by 180. t2_requests.json targets now carry `yaw_deg` next to `pitch_deg`, both normalised. The c2w and the Atlas quaternions are unchanged (they were right; only the degrees were not). Test `tests/test_t_plans_angles.py` (8 unit cases that also check the direction is the same, plus plan A at 24 through `cmd_plan` / `cmd_export` into a temp folder): **10 passed in 10 s**. **NEG OK** against 1f32e6f (`t1e_angles_neg.log`): the old tree.json of A holds `N0-W324P0` at yaw 399, and that view is **kept**, not skipped (one of the new Z2b turned views at the photo station). Also in this commit, for the merged planner: `requests_of` reads the Z12 export requests (`tree["requests"]`) when present, `one_request` (E) rewrites them to one request, the stats count views at the photo spot (xy within 0.1 m), and `measure` passes the GSD floor to `tree_measure` (S20 Z6 made the floor a per-scene setting, so patching `vc.GSD_FLOOR_M` now only moved the floor-30 report).
- [x] T1e-3 **six variants remade at 24 with the S20d planner** (the T1d remake command below, 117 s, peak 2.05 GB, log `work/t_bed/plans/t1e_remake.log`; run twice, same numbers). The T1d summaries, top views and export are kept in `work/t_bed/plans/t1d_old/`. Fix needed on the way: with `trunk_widen` (B) the planner flags its 120° view at the photo pose as the photo and leaves it out of the Z12 export, so `requests_of` sends it as its own first request (from the photo), as T1d did. "At the photo station" = views on the photo's station node (the turned views stand 0.3 m from the exact photo position); the T1d heap counted the same way was 10. Old T1d → new:

  | | A (72°) | B (120°, widen) | C (144°, level) | D (skeleton 72°) | D-wide (context-only skeleton) | E (A in one request) |
  |---|---|---|---|---|---|---|
  | targets | 24 → 24 | 24 → 24 | 18 → **21** | 24 → 24 | 24 → 24 | 24 → 24 |
  | stations | 16 → **22** | 22 → 22 | 19 → 22 | 25 → 25 | 25 → 25 | 16 → **22** |
  | requests (views each) | 11 → **3 (8,8,8)** | 9 → **3 (1,12,11)** | 18 → **2 (12,9)** | 2 (12,12) | 2 (12,12) | 1 (24) → 1 (24) |
  | views at the photo station (within 1 m) | 10 → **4 (5)**: the photo + 3 level turned views | 3 → 3 (4) | 1 → 1 (1) | 1 (1) | 1 (1) | 10 → **4 (5)** |
  | max sky / max near | 0.686 / 0 → **0.234 / 0** | 0.522 / 0.088 → 0.224 / 0.008 | 0.338 / 0 → 0.244 / 0.008 | 0.245 / 0 | 0.226 / 0 | 0.686 / 0 → **0.234 / 0** |
  | targets over the sky / near limits | 2 → 0 | 6 → 0 | 12 → 0 | 0 | 0 | 2 → 0 |
  | coverage ×1 | 0.434 → **0.466** | 0.601 → 0.607 | 0.512 → 0.484 | 0.539 | 0.429 (0.578 with context) | 0.434 → 0.466 |
  | vppd ≥ 15 share, floor 0 | 0.222 → 0.216 | 0.048 → 0.064 | 0.031 → 0.057 | 0.194 | 0.168 | 0.222 → 0.216 |

  - D and D-wide do not use the planner, so they are unchanged (the same numbers to the last digit), which also checks that the stats code still measures the same.
  - C is no longer "one target per request": Z12 merges its one-view generations at export into requests of ≤ 12. The planner's request size is `request_size_max` (default the round size); C as the maintainer's chain would need `request_size_max: 1` in `VARIANTS["C"]`. Not done: the brief asked for the command as it stands. C also no longer runs out of stations at 18 (21 targets now).
  - B: 14 of its 22 stations are over the zone, and the median station height is 6.4 m over the ground (the 120° widen layer), as in T1d.
- [x] T1e-4 **top views of A and E** (`work/t_bed/plans/A/show/s18_top.png`, `work/t_bed/plans/E/show/s18_top.png`; old ones in `t1d_old/A`, `t1d_old/E`). E has A's stations, with all 24 targets in generation 2.
  - **Heaps at the photo spot:** the heap shrank from 10 views to 4 (the photo and three level views turned by 36°, labels 1·1, 2·1, 2·2, 3·1 in A), plus one view (5·1, N4) 0.24 m from the photo but 1.5 m higher, looking down at -45. The four level views stand 0.2–0.5 m apart on one node. Elsewhere only three columns hold two views each, at different heights: (-2.3, -13.7) two -45 views at 2.0 and 5.2 m, (1.7, -14.0) level at 1.4 m and -45 at 6.0 m, (3.4, -10.0) +30 at 1.9 m and -45 at 6.3 m.
  - **North strip:** still empty. The northernmost of the 22 stations is at y -8.0 (7·7, 7·5, 8·7), so the whole strip from y -6 to 13.7, about 20 m, has no station in A or E.
  - **East yard:** still empty past x 5.5. The stations span x -4.1 to 5.5 and y -17.7 to -8.0, so the zone east of x 6 (to x 12) and its south-east lobe (y -15 to -22) get no station.
- [x] T1e-5 **T2 export for all six** (`work/t_bed/plans/t2_requests.json`, written by the remake; no World Labs call). Credits are 40 per generated target; context-only frames are generated too, so they cost the same. Sources per request: the photo (dropped after request 1 in B) plus every frame of the earlier requests. Every target now carries `yaw_deg` and `pitch_deg`, normalised.

  | variant | requests (T1d) | views | credits | sequential | sources per request | context-only frames |
  |---|---|---|---|---|---|---|
  | A | **3** (11) | 24 | 960 | yes | 1, 9, 17 | none |
  | B | **3** (9) | 24 | 960 | yes | 1, 1, 13 | none |
  | C | **2** (18) | 21 | 840 | yes | 1, 13 | none |
  | D | 2 (2) | 24 | 960 | yes | 1, 13 | none |
  | D-wide | 2 (2) | 24 | 960 | yes | 1, 13 | the 12 skeleton frames S1..S12 (sent in request 2, not fused) |
  | E | **1** (1) | 24 | 960 | **no** | 1 (the photo) | none |
  | all | 13 (43) | 141 | **5640** (T1d 5520) | | | |

  The largest request is E's: 1 source and 24 targets; the Atlas limit is 128 sources plus targets.
  - **Not verified:** whether Atlas takes 24 targets in one request in the order given; whether it accepts generated frames as sources; and what it charges for sources. T2 still waits for the maintainer's yes in Blender.
  - **Left:** the lead picks which variants go to T2; whether C should be held at one target per request (`request_size_max: 1`); show the S20d plans in Blender from `work/t_bed/plans/<V>/tree.json` (the yaw of every view is now in [0, 360)).
- [x] T1f-1 **merged growth-planner at 5122f5a** (S20f: Z8b fallback ring, Z7a b_eff per station on by default under a cap) with `git merge --no-ff 5122f5a`, merge commit 548c70b. **No conflicts**: since 389194f test-bed touched only `t_plans.py`, `test_t_plans_angles.py` and this file; growth-planner touched only planner files, its tests and its docs. Tests under memguard 3 GB (log `work/t_bed/plans/t1f_merge_tests.log`): `test_kitchen2_s20d.py`, `test_kitchen2_s20f.py`, `test_kitchen2_s20f_z7a.py`, `test_t_plans_angles.py`: **15 passed in 55 s**, peak 0.70 GB.
- **Lead decision (T1f): generated frames as sources are allowed — verified in the docs.** `atlas-generate.md:104–107`: "Add generated RGBD views when they reveal needed areas". Still not verified: whether Atlas keeps the order of targets inside a request, and what it charges for sources.
- [x] T1f-2 **C held at one target per request** (lead decision: `"request_size_max": 1` in `VARIANTS["C"]`, commit 0a99f2e), and **all six remade at 24** with the T1d remake command (163 s, peak 2.04 GB, log `work/t_bed/plans/t1f_remake.log`). After step 4 the remake ran again (210 s, peak 2.05 GB, `t1f_remake2.log`): the same plan stats to the last digit, and only B's export changed. The T1e summaries, trees, top views and export are kept in `work/t_bed/plans/t1e_old/`.
- [x] T1f-3 **six variants, T1e → T1f** (S20f planner: Z8b, Z7a on under the cap). "Photo spot" = views on the photo's station node (the views within 1 m in brackets). "Empty share" = the share of the viewer zone whose nearest station (XY) is farther than the median b (`scripts/proto/s19_y7pics.py`, the S20f measure), computed on the first remake's trees and on `t1e_old`, with m² and the worst distance in b. D-wide's count includes its context-only skeleton stations.

  | | A (72°) | B (120°, widen) | C (144°, level, chain) | D (skeleton 72°) | D-wide (context-only skeleton) | E (A in one request) |
  |---|---|---|---|---|---|---|
  | targets | 24 → 24 | 24 → 24 | 21 → **20** | 24 | 24 | 24 → 24 |
  | stations | 22 → **24** | 22 → 22 | 22 → 21 | 25 | 25 | 22 → **24** |
  | requests (views each) | 3 (8,8,8) → 3 (8,6,10) | 3 (1,12,11) → **3 (8,9,7)** | 2 (12,9) → **20 (1 each)** | 2 (12,12) | 2 (12,12) | 1 (24) → 1 (24) |
  | views at the photo spot (within 1 m) | 4 (5) → **2 (2)** | 3 (4) → 3 (3) | 1 (1) → 1 (2) | 1 (1) | 1 (1) | 4 (5) → **2 (2)** |
  | max sky / max near | 0.234 / 0 → 0.234 / 0 | 0.224 / 0.008 → 0.224 / 0.008 | 0.244 / 0.008 → 0.246 / 0.008 | 0.245 / 0 | 0.226 / 0 | 0.234 / 0 → 0.234 / 0 |
  | coverage ×1 | 0.466 → **0.487** | 0.607 → 0.593 | 0.484 → 0.496 | 0.539 | 0.429 (0.578 with context) | 0.466 → 0.487 |
  | vppd ≥ 15 share, floor 0 | 0.216 → 0.230 | 0.064 → 0.071 | 0.057 → 0.047 | 0.194 | 0.168 | 0.216 → 0.230 |
  | empty share (m², worst in b) | 0.575 (125.7, 11.43) → **0.545** (119.3, 11.81) | 0.133 (29.2, 2.88) → 0.221 (48.3, 4.72) | 0.349 (76.3, 11.17) → 0.389 (85.0, 11.17) | 0.381 (83.3, 2.25) | 0.191 (41.8, 1.92) | as A |

  - A's 0.4872 and empty share 0.545 match S20f's own kitchen2 run at 24. The empty share uses each plan's own median b (A 2.05 m, B 3.84 → 3.12 m, C 2.09 m, D 1.83 m, D-wide 2.44 m), so it compares plans only roughly. A and E now hold one view at pitch -90 (`N22-Y0P-90`, inside the range).
  - Before the step-4 fix B exported 4 requests (1,7,9,7): its widened view stood alone in request 1.
  - **A's top view** (`work/t_bed/plans/A/show/s18_top.png`): the north strip (y -6 to 13.7, about 20 m) still has no station, since the northernmost station is 7·1 at y -8.0. The east yard past x 5.5 (to x 12) is still empty. The worst empty point is (-8.9, 13.8), 11.81 b from the nearest station.
- [x] T1f-4 **export checked and updated** (`work/t_bed/plans/t2_requests.json`, no World Labs call). `t_plans.check_export` runs in every export and stops it on a problem. It checks that every target yaw is in [0, 360) and every pitch in [-90, 90]. It also checks that no request has all of its cameras (sources: the photo and earlier frames; plus targets) within `ONE_POS_M` = 1.0 m of each other. On the remake it printed `export check: 140 targets, yaw in [0, 360), pitch in [-90, 90], every request's cameras >= 1.0 m apart`.
  - **Fix found by the check:** B's widened 120° view at the photo pose went alone in request 1 with the photo as its only source, so both cameras stood at one position. It now joins the first planner request, as a target from the photo.
  - Test `tests/test_t_plans_export.py` (3 synthetic export cases: valid, angles out of range, one position; plus plan B through `cmd_plan` / `cmd_export`) runs together with `test_t_plans_angles.py`: **17 passed in 48 s** (`t1f_export_tests.log`). **NEG OK** against 0a99f2e (`t1f_export_neg.log`): `test_b_first_request_has_a_base` fails there on an assertion.

  | variant | requests (T1e) | views | credits | sequential | sources per request | context-only frames |
  |---|---|---|---|---|---|---|
  | A | 3 (3) | 24 | 960 | yes | 1, 9, 15 | none |
  | B | 3 (3) | 24 | 960 | yes | 1, 8, 17 | none |
  | C | **20** (2) | 20 | 800 | yes | 1, 2, …, 20 | none |
  | D | 2 (2) | 24 | 960 | yes | 1, 13 | none |
  | D-wide | 2 (2) | 24 | 960 | yes | 1, 13 | the 12 skeleton frames S1..S12 |
  | E | 1 (1) | 24 | 960 | **no** | 1 (the photo) | none |
  | all | 32 (13) | 140 | **5600** (T1e 5640) | | | |

  - **Not verified:** whether Atlas keeps the order of targets inside a request, and what it charges for sources. The credits count 40 per generated target only. T2 still waits for the maintainer's yes in Blender.
  - **Left:** the lead picks which variants go to T2. The north strip and the east yard stay empty in A, E and C; that is for the planner lane (S20f names Z8b's behind-wall corridor). Show the plans in Blender from `work/t_bed/plans/<V>/tree.json`.
- [x] T2a-1 **paid-run script and rehearsal** (`scripts/proto/t2_run.py`, no World Labs call).
  - **No balance read is possible:** the OpenAPI has no balance or usage route, and `billing.md` (docs.atlas.worldlabs.ai, fetched 2026-12-22) puts balance and usage only on the signed-in platform pages (Settings → Developer Platform, Usage, "a finished task can take a few minutes to appear"). Rounds 1 and 2 never read one either (`credits_actual` null). **Decision:** the 6,200 ceiling is held against the unknown-price bound, 40 credits per slot (targets + context), the journal guard's own estimate, the same rule that held growth round 3 under its cap. The export's 5,600 counts targets only; whether context frames are charged is not known.
  - `plan` (bound per variant with context = photo + min(earlier views, 10)): A ≤ 1800, E ≤ 1000, C ≤ 7400, D ≤ 1440, D-wide ≤ 1440, B ≤ 1800 (targets only: 960, 960, 800, 960, 960, 960). **The bound stops the run before C request 12**, after A, E and C 1–11 (≤ 5880). The rest needs the real per-request charge from the Usage page.
  - Export count: 140 targets in 31 requests (T1f); the brief's 141 / 32 are T1d's numbers. D-wide's request 1 is its 12 skeleton views at 120°; its request 2 takes the photo + up to 10 of them by overlap (the 11-frame context limit), not all 12.
  - Context depth: the photo is a render of the scan, so its depth is the scan's z-depth (`photo_depth.npy` written as EXR, 1463 NaN pixels kept as NaN, as Atlas's own depth has NaN sky). **A real photo would need estimated depth.**
  - Cameras: the export is rub c2w in the scan's z-up frame; Atlas's world is y-up, so every camera is sent as `A4.T @ c2w` (as rounds 1–2), and the returned cameras are stored with `c2w_grid = A4 @ c2w`.
  - **Rehearsal** on the mock transport (dummy key, OpenAPI-validated bodies, `work/t_bed/t2_mock`, log `work/t_bed/t2_mock_rehearse.log`): A 3/3, E 1/1, C 1–11 done, C 12 held by the ceiling (bound 5760 + 480 > 6200), 15 POSTs; the second run added **0** POSTs.
- [x] T2a-2 **variant A paid, 3/3 requests done** (log `work/t_bed/t2_send_A.log`, 241 s, memguard peak 0.57 GB). The free account check passed first: the key sees round 2's operation, owner `acct_9d149e8d…`, and every A operation has the same owner.

  | req | op | targets | context (photo + generated) | slots | bound | frames (with depth) | order kept | s |
  |---|---|---|---|---|---|---|---|---|
  | 1 | 2f706991 | 8 | 1 | 9 | 360 | 8 (8) | yes | 45 |
  | 2 | ba86f7e5 | 6 | 9 (1 + 8) | 15 | 600 | 6 (6) | yes | 87 |
  | 3 | 50c340f0 | 10 | 11 (1 + 10 of 14 by overlap) | 21 | 840 | 10 (10) | yes | 107 |

  - **Atlas keeps the order of targets** inside a request: every returned camera equals the sent one (pose difference 0.0), so the T1f "not verified" on order is closed. It also accepts generated frames as context (requests 2 and 3).
  - A bound 1800 (targets only 960). The real charge is unknown (no charge field in the operation, no balance route).
  - Contact sheet `work/t_bed/t2/A/contact.png`: 24 sharp, plausible daylight views of the courtyard garden (plants, paving, the house facade with balconies, wooden doors); the same wooden French door recurs consistently across N4, N25 and N28.
- [x] T2a-3 **E paid (1/1), C paid 12 of 20, then the ceiling held the run** (log `work/t_bed/t2_send_rest.log`, 341 s, peak 0.57 GB; the account check passed again, every operation owned by `acct_9d149e8d…`).
  - **E:** op ce465324, 24 targets + the photo (25 slots, bound 1000), 24/24 frames with depth, order kept, 91 s.
  - **C:** requests 1–12 done (ops 310edaf8 … 9653660b; 1 target each, context 1, 2, …, 8, then 6, 10, 10, 11 after the zero-overlap cut; bound 3400), 12/12 frames with depth, order kept, 14–26 s each. Atlas **accepts a one-target request with depth** when the context camera stands elsewhere (no 4xx).
  - **Stop:** before C request 13 the bound was 6200 (A 1800 + E 1000 + C 3400) and request 13 would add 480, so it was **not sent** (`held_ceiling` in state.json). No request was rejected and none failed.
  - **Balance before and after: not read.** No free API call exists (see T2a-1). The real charge is unknown; if Atlas charges 40 per target only, the 16 requests cost 40 × 60 = 2400, and if it charges 40 per slot, 6200.
  - **Contact sheets** (`work/t_bed/t2/<V>/contact.png`): A and E agree near the photo (N0, N2, N3 nearly the same) but diverge farther out. E's far views form a different, consistent world (a two-storey white house with orange shutters, palms, a paved yard, greenhouses), while A's views show a multi-storey facade with balconies and a lush garden. C's 144° views are strongly distorted and soft.
  - **C copies context views.** In 3 of 12 one-target requests the returned view is a near-copy of a context view, measured as the mean absolute grey difference at 320 × 180 on 0–255. Req 3 vs N1: 3.3, 2.0 m away. Req 9 vs N3: 1.7, 7.2 m away. Req 10 vs N6: 3.9, 1.8 m away and turned 45°. No view of A or E comes within 8 of any of its context views or the photo. A's closest is 8.2 in request 3; that pair was not checked.
  - **Left (pending, not sent):** C 13–20 (8 requests), D 1–2, D-wide 1–2, B 1–3: 15 requests, 80 targets, bound ≤ 3840 + 1440 + 1440 + 1800 = 8520. To go on, the lead reads Settings → Usage (Developer, by API key, 2026-12-22) for the real charge of these 16 requests. With that rate the next worker adds a measured-rate option to `t2_run.py` (the spend from the Usage page, plus the rate per target or per slot) and resumes with `send --variants C,D,D-wide,B --paid-send`. A done step is never re-sent. The comparison stage T2b can start on A, E and C 1–12 now.
- [x] T2b-1 **scan ground truth at the 60 returned poses** (`t2b_eval.py gt`, log `work/t_bed/t2b/gt.log`): A 24, E 24, C 12, plus the photo pose again, at the returned 1280 × 720 and intrinsics, `c2w_grid` from frames.json. **41.5 s wall** (scene and SH load 16.3 s), memguard peak **6.60 GB under 7.5 GB** (T1b's full-SH recipe; full SH does not fit under 3 GB), GPU 77 °C, 1770 MHz after.
  - **Alignment passes.** The photo pose re-rendered against `photo.png` / `photo_depth.npy`: RGB max difference 1/255 (mean 0.0017), depth max 0.099 m at edges, 0 NaN mismatches. Overlays `work/t_bed/t2b/show/align.png` (Atlas | scan | blend | scan depth edges on Atlas): on A/N0-W36P0 (0.3 m from the photo, turned 36°) the balcony at the top right and the conservatory's glass door line up, and the left half is Atlas's own plants where the scan has trees; on A/N3-Y90P-45 the drain channel and the greenhouse edge line up within a few pixels. On A/N33-Y225P0 Atlas shows a lawn where the scan has a house wall about 2 m away: that is invention, not misalignment.
- [x] T2b-2 **error per view** (`err`, 28 s, peak 0.84 GB, `work/t_bed/t2b/errors.json`). Mask = scan surface and Atlas depth both present: median 0.80 (A), 0.79 (E), 0.80 (C). 57 of 60 views have mask ≥ 0.2; A/N4-Y90P30, A/N28-Y180P30 and E/N12-Y270P0 are mostly sky or empty scan.
  - **Atlas depth is not metric, even with the photo's metric depth in the context.** Median scan / Atlas depth: A 2.38, E 1.49, C 1.22 (all 1.63). The per-view scale differs inside one request: p10 / p50 / p90 is 1.29 / 2.35 / 6.74 in A, 1.02 / 1.46 / 2.35 in E and 0.82 / 1.09 / 1.80 in C. Some views are a clean scaled copy of the scan (A/N3: ×1.63, the log-ratio IQR is ×1.03). Over all 57 views the scale runs from 0.43 to 8.13. As returned, the share within 10 % is 0.015 (A), 0.08 (E) and 0.10 (C). **The shape error is therefore taken after a per-view median scale** (the scale-invariant measure; the scale comes from the scan). Raw numbers are kept as `*_raw`, and the scale as `scale`.
  - Medians at the per-view scale: **invented share A 0.47 (range 0.00–0.86), E 0.41 (0.04–0.83), C 0.65 (0.41–0.87)**; within 10 %: A 0.27, E 0.29, C 0.16; AbsRel A 0.32, E 0.30.
  - **Colour says little:** SSIM median 0.09 / 0.09 / 0.07 and PSNR 9.0 / 8.5 / 8.3 dB even 0.3 m from the photo. Atlas relights the scene into bright daylight and repaints texture, so colour against the scan does not separate views.
  - **Consistency** (each view's Atlas depth reprojected into every other view of its variant at 320 × 180; agree = within 10 % of the other view's depth; conflict = more than 10 % in front of it or on its sky; occluded points left out; 1138 overlapping pairs over the two modes). "As returned" uses Atlas depth unscaled: that is what fusion gets. "Per-view scale" uses the scan's scale for each view. Medians as returned: **A 0.42, E 0.69, C 0.56**; at per-view scale: A 0.20, E 0.23, C 0.33. Rescaling each view to the scan breaks the agreement between views, so Atlas's views share one wrong scale within a joint request rather than each being metric.
- [x] T2b-3 **planner features** (`feat`, 2 s, peak 0.56 GB, `work/t_bed/t2b/features.json`). Each feature comes from the planner's own code on the T1 grid (`max_dist` 20, incidence 75°). Known = `ViewerMould.r4_known` on `pg.cast_views` against the union of the context frames **actually sent** (state.json); known1 = the same against the best single context frame; tree_known = the planner's own value at plan time. Sky, near and median depth D come from `tr.ray_shares` on the full cast to 300 m, and wall_p05 is the 5th percentile of hit distance. The nearest context frame is the one with the smallest step = max(move / (D/3), turn / (FOV/2)); the feature list also has its move, turn, translation and rotation, plus FOV, |pitch|, request index and size, the number of context frames and the distance from the photo. The near share is 0 for all 60 views (Z5 held).
- [x] T2b-4 **predictor: it does not predict** (`pred`, `work/t_bed/t2b/predict.json`; "worst third" = the third of the test views with the highest invented share).

  | target | train → test | model (≤ 3 features, chosen by leave-one-out on the training set) | held-out Spearman | worst third caught | AUC | best single feature on train → held-out Spearman |
  |---|---|---|---|---|---|---|
  | invented | A → E + C | tree_known, wall_p05, req_size | **0.48** | 7 / 12 | 0.75 | tree_known 0.42 → 0.08 |
  | invented | E + C → A | step, move_ratio, fov | **−0.14** | 2 / 8 | 0.36 | n_ctx 0.52 → 0.27 |
  | consistency as returned | A → E + C | pitch_abs, dist_photo | 0.36 | 6 / 12 | 0.66 | dist_photo −0.55 → 0.25 |
  | consistency as returned | E + C → A | step, move_ratio, fov | 0.16 | 3 / 8 | 0.62 | sky −0.47 → 0.15 |

  Pooled rank correlations (57 views) with the invented share: |pitch| −0.44, request index 0.42, FOV 0.40, sky 0.36, n_ctx 0.29, wall_p05 −0.25, step 0.21, known 0.19, dist_photo 0.19, known1 0.06. Inside A alone: tree_known 0.42, |pitch| −0.31. With consistency as returned: n_ctx −0.50, request index −0.42, dist_photo −0.38. The top pooled feature, |pitch|, is a content effect (views looking 45° down see the paving plane, which any depth model gets right). The pooled ones (FOV, request index, n_ctx) mostly say "variant C". No model holds in both directions, so **no free predictor of per-view invention comes out of these 60 views.**
- [x] T2b-5 **the maintainer's questions** (near = within 3 m of the photo: 5 of the 24 views; far: 19).

  | 24 targets | invented, near | invented, far | within 10 %, near | within 10 %, far | consistency as returned, near | as returned, far | median scale near / far |
  |---|---|---|---|---|---|---|---|
  | A (3 requests) | 0.15 | 0.48 | 0.45 | 0.24 | 0.71 | **0.25** | 2.04 / 3.47 |
  | E (1 request) | 0.20 | 0.45 | 0.51 | 0.24 | 0.73 | **0.69** | 1.79 / 1.31 |

  - **A against E:** the same accuracy (E invents less on 15 of 24 paired views; the medians differ by ≤ 0.05). On the part the photo saw, E invents 0.32 and A 0.45. But **one joint request keeps the far views consistent with each other (0.69 against 0.25)**, and its depth scale is steadier (p10–p90 1.02–2.35 against A's 1.29–6.74). Both invent about half of every view beyond 3 m from the photo.
  - **C as a one-view chain:** it is the worst variant from the first request on (request 1, 2.1 m out: invented 0.41; requests 2–12: 0.55–0.87, median 0.65). Drift with chain length is weak: Spearman (request index, invented) 0.27, (distance, invented) 0.16, (request index, consistency) −0.01. The **near-copies** reproduce with the same measure (mean grey difference at 320 × 180): request 3 against N1 3.3, request 9 against N3 1.8, request 10 against N6 4.0; every other request is ≥ 15.8 from its closest context view (request 8 against N5). **A local check would have flagged them:** requests 3 and 9 had a context frame at the same heading (N1 at 3°, 2.0 m; N3 at 0°, 7.2 m), and requests 3 and 10 had the highest known1 (0.63, 0.55; the other nine ≤ 0.49). The rule "known1 ≥ 0.5 or a context frame within 5° of heading" flags all 3 copies plus 3 false alarms (requests 2, 8 and 12, each with a same-heading context frame). The copies are not worse in depth (0.55, 0.57, 0.65 invented).
  - **Which planner rule separates good views from invented ones** (60 views; bad = the worst 20 by invented share):

    | rule | pass / fail | invented, pass / fail | bad caught | good refused | AUC of the feature |
    |---|---|---|---|---|---|
    | step ≤ 1 (move ≤ D/3 and turn ≤ FOV/2) | 2 / 58 | 0.17 / 0.53 | 20 / 20 | 38 / 40 | 0.58 |
    | known in [0.30, 0.85] | 30 / 30 | 0.59 / 0.41 | 5 / 20 | 25 / 40 | 0.37 (the wrong way) |
    | within 3 m of the photo | 13 / 47 | 0.39 / 0.56 | 17 / 20 | 30 / 40 | 0.53 pooled |
    | sky ≤ 0.25 (Z4) | 60 / 0 | 0.49 / – | 0 | 0 | 0.76 (inside the cap) |
    | known1 ≥ 0.5 | 9 / 51 | 0.60 / 0.47 | 15 / 20 | 36 / 40 | 0.43 (the wrong way) |

    **Distance from the photo is the rule that matters inside a variant** (A and E: 0.15–0.20 near against 0.45–0.48 far). The step limit is right but refuses almost everything. The known-share window does not separate at all; higher known goes with more invention. Inside Z4's cap, sky share ranks bad views best (AUC 0.76).
- [x] T2b-6 **pictures** (`pics`, `work/t_bed/t2b/show/`):
  - `best4.png`: the four best views (E/N2-Y147P-45 0.04, A/N3-Y90P-45 0.09, E/N3-Y90P-45 0.11, A/N2-Y147P-45 0.15) all look 45° down at the paved yard 1.7–2.2 m from the photo. The paving is green, but the hose, shadows, pots and greenhouse contents are Atlas's own, and their edges are red.
  - `worst4.png`: the four worst views (E/N7-Y225P0 0.83, C/N8-Y45P0 0.85, A/N33-Y225P0 0.86, C/N7-Y90P0 0.87) are level views 3.6–8.7 m out. Atlas draws a different place (a street of multi-storey houses, a lawn, palms) where the scan has a wall, a hedge or the greenhouse at 2–5 m, so the error map is nearly all red.
  - `invented_vs_feature.png` (invented share against |pitch|, the top pooled feature, ρ −0.44): level views spread from 0.15 to 0.87, all of C at the top, and views looking down cluster lower. It is a content effect, not a planning lever.
  - `align.png`: see T2b-1.
- [x] T2b-7 **Verdict: the run taught three things no local test could, and it did not give the free predictor.**
  - **Settled:**
    - (1) Atlas depth is not metric and its scale changes from view to view (×0.43–8.1), even with the photo's metric depth in the context. Any fusion must rescale every view; every local test so far assumed metric depth.
    - (2) One joint request (E) gives the same accuracy as three chained requests (A) but keeps far views consistent with each other (0.69 against 0.25 as returned), so fewer, larger requests win.
    - (3) Beyond about 3 m from the photo Atlas invents about half of every view whatever the plan (A 0.48, E 0.45, C 0.65). The one-target chain is the worst, and it copies a context view in 3 of 12 requests; a local heading-or-overlap check flags those.
  - **Not settled:** a per-view predictor from planner features (held-out 0.48 one way, −0.14 the other); why the scale moves; whether a wider FOV alone changes invention. C's 144° is confounded with its chain.
  - **Unsent requests:** C 13–20 are not needed, since the chain is already the worst and does not drift further. B and D are not needed either: their plan rules are what the predictor shows does not move invention, and E already answers the joint-request question. **No unsent request needs paying for now.** If the maintainer wants the FOV question settled, it is only D-wide request 1: 12 targets at 120° in one joint request, bound 13 slots × 40 = 520. It needs his new yes.

- [x] T2c-1 **our reading is right; nothing on our side explains the 2–2.6× at the photo pose** (`t2c_eval.py read`, 1 s, peak 0.62 GB, `work/t_bed/t2c/read.json`).
  - Atlas depth EXR: one float32 channel `Y`, 720 × 1280, the returned intrinsics' grid (1280 × 720, fx 880.88, cx 640, cy 360).
  - Row order is right: on A/N3, the log-ratio MAD against the scan is 0.013 as read and 0.28 with rows flipped; the other three views checked agree.
  - It is z-depth, not range along the ray: read as range, the MAD rises to 0.051 on A/N3 and 0.049 on E/N2. Range / z is at most 1.30 on this grid, so it could never make 2.6×.
  - The context depth sent: a single-channel float32 EXR (`Z`) with planar z in metres (median 6.36 m, p5–p95 2.2–12.6). It is identical to `photo_depth.npy` (max difference 0, the same 1463 NaN pixels). Photo.png and the sent intrinsics are both 1280 × 720 at fx 880.88. Cameras are in metres, and `A4` is a pure rotation. This matches the docs: depth-guided-generation.md says "single-channel EXR, planar depth in world units… the service normalizes the scene scale". atlas-generate.md says "the depth scale comes from the camera centers".
  - **Not verified:** that Atlas read our channel named `Z`. It writes `Y` itself, and the docs ask only for one channel. Checking this would need a paid call.
- [x] T2c-2 **one scale per request on the photo-seen pixels** (`scale`, 29 s, peak 1.13 GB, `work/t_bed/t2c/scale.json`; near = within 3 m of the photo, as in T2b-5; the raw "A all" row reproduces T2b's 0.71 / 0.25 and E 0.73 / 0.68).

  | request | views (≥ 100 seen px) | one scale, seen px | one scale, whole mask | per-view seen scale min / median / max | max / min |
  |---|---|---|---|---|---|
  | A1 | 8 (7) | 2.54 | 1.92 | 1.62 / 2.49 / 3.34 | 2.1 |
  | A2 | 6 (3) | 1.73 | 3.75 | 1.52 / 1.68 / 3.41 | 2.3 |
  | A3 | 10 (4) | 11.9 | 3.55 | 2.05 / 7.80 / 13.1 | 6.4 |
  | E1 | 24 (15) | 1.95 | 1.49 | 1.32 / 1.87 / 13.0 (p10–p90 1.34–4.08) | 9.8 |
  | C1–C12 | 1 each (10 with seen px) | 1.28–4.13, median 2.00 | C1 1.53, C2 1.29 | – | – |

  | consistency, median per view (near / far) | as returned | one scale per request (seen) | per-view scale (seen) | per-view scale (whole mask, T2b) |
  |---|---|---|---|---|
  | A, pairs inside a request | **0.68 / 0.40** | 0.19 / 0.02 | 0.29 / 0.17 | 0.53 / 0.17 |
  | A, pairs across requests | **0.83 / 0.21** | 0.12 / 0.02 | 0.02 / 0.04 | 0.23 / 0.19 |
  | E (one request) | **0.73 / 0.68** | 0.17 / 0.11 | 0.46 / 0.23 | 0.57 / 0.21 |
  | C (one view per request) | 0.51 / 0.57 | 0.18 / 0.20 | 0.18 / 0.20 | 0.29 / 0.34 |

  - On seen pixels, no request is close to scale 1, C included (C1 1.88, C2 1.44). A2 is the closest to 1 of A's requests, so the scale does not grow along A's chain.
  - **Every rescaling lowers agreement**, in every class. The returned depths agree best as they are: they sit in one frame fixed by the metric cameras, which is the docs' "scale comes from the camera centers". So the gap to the scan is not a unit. Atlas's views show nearer surfaces than the scan, and their parallax at the true baselines agrees with that.
- [x] T2c-3 **Verdict.**
  - (1) Yes, one joint request still keeps views more consistent than three, and a per-request scale does not change that: rescaling only lowers A's agreement across requests (far 0.21 → 0.02). Even inside one A request, far views agree less (0.40) than in E (0.68), so the gap is not only the request boundary.
  - (2) No, Atlas depth is not metric up to one scale per request. It is in the cameras' metres and agrees between views as returned, but even on what the photo saw it is short of the scan: per view 1.6–3.3× in A1, and 1.3–4.1× in E (p10–p90). That factor still varies 2.1× inside A1 and 9.8× inside E, so this is geometry Atlas changed, not a unit.
  - (3) Fusion should not rescale, per request or per view. It should fuse Atlas depth as returned and, where the photo saw, keep the photo's depth and drop the Atlas surfaces that conflict with it.
  - This corrects T2b-7 (1): "any fusion must rescale every view" is wrong. T2b-7 (2) holds.

## Cost notes
- T2c worker (about 14 calls): most turns went to finding where things are (the memguard CLI, the layouts of features.json and frames.json, the docs' depth sections). The checks were one `read` run and one `scale` run. Cheaper next time: a brief that names the memguard command line and the JSON keys it relies on.
- T2b worker (about 44 calls): most turns went to the surprise that Atlas depth is not metric. The first error run used one global scale and had to be redone per view, with consistency in two modes. The first `err` run also hit the 3 GB limit by holding all 60 views in memory. Cheaper next time: check the depth scale on one view before writing the metrics, and stream the views (only the Atlas depth stays in memory).
- T2a worker (about 30 calls): most turns went to finding out that the brief's two measures cannot be met as written. No balance API exists (OpenAPI, billing.md), and the brief's key (`WLT_API_KEY`) is not the one rounds 1–2 used (`WLT_API_KEY_2`, profile maze2). The script itself was cheap: one Write on the existing client, one mock rehearsal. Cheaper next time: a brief that states the price measure to enforce when no balance read exists, and names the profile rather than the env var.
- T1f worker (about 25 calls): the merge was clean and cheap. Most turns went to the new export check: it found B's lone widened request, which meant a code fix, a test with a negative control and a second remake (210 s, it went to the background). A further turn went to finding where the "empty share" is computed (`s19_y7pics.py`, not in `summary.json`). Cheaper next time: put the empty share into `variant_stats`, and add the check to the export before the remake runs, so that it needs one remake.
- T1e worker (about 25 calls): most turns went to the merged planner's new contracts, not the merge itself (clean): Z12 requests live in `tree["requests"]`, the widened B photo is left out of them, and S20 Z6 moved the GSD floor into the tree's settings, so the old floor patch silently measured at floor 0. Cheaper next time: a brief that lists the planner's output fields that changed (tree keys, request unit, floor setting) next to the commits.
- T1d worker (about 20 calls): most turns went to finding the primitives' contracts (tree.json fields that s18_show, tree_measure and the export read; the S20 near share exists only on growth-planner, so `t_plans` carries a copy). Cheaper next time: docs/agent-map.md merged into test-bed (it is on growth-planner only), and a brief that says whether the fill-in of a context-only skeleton counts it as known.
- T1c worker (about 30 calls): most turns went to working out the planner's contract: how the photo is flagged, that a request is a generation (`generations[*].requests`, not the views' `request` field) and that level has no setting (pitch -45 is hard-coded in `grow_steps`). Cheaper next time: a brief that names the request unit and the settings per variant, or a planner `level` / `pitches` setting in S20 so the patch in `t_plans.level_only` can go.
- T1b worker (about 30 calls): most turns went to memory under memguard, not rendering. Full SH on the GPU puts CUDA memory into the process commit (WDDM): the photo hit OOM, the GT hit a host OOM, and the self-test crashed with an access violation at 7.5 GB. Also, a duplicate run during the network outage left `views.json` out of step with the files. Cheaper next time: a brief that says "GPU full SH needs about 7 GB commit, keep the SH on the card only, render in tile-row strips", and one render process per output folder (a lock file).
- T1 worker 1 (≈48 calls): most turns went to finding a renderable scan and to renderer memory. The `!scans` folders hold raw .xbin only; the trained LCC PLYs were found in Downloads. LOD0 (15 M splats) does not fit under 3 GB; LOD1 fits after a frustum pre-cull and strips. At 1280 × 720 the numpy EWA renderer takes 45–310 s per view, so GT and every compare run take hours. Cheaper next time: a brief that names the trained PLY paths, and an occlusion pre-cull (coarse opaque-depth pass) or a GPU rasteriser before T2.
