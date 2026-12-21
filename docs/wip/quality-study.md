# Quality study: what makes a generated world sharp or blurry (lane Q)

The maintainer said on 2026-12-21, verbatim in the vault brief: his own 65-view method is not correct, and he does not like the quality it produces. We must find the right method ourselves.

So his 65 views are a baseline to beat, not a reference to imitate. Every planner threshold so far rewarded resemblance to his set, for example need ×2. Those thresholds now need a quality basis.

## Goal

Build an empirical model of output quality from the splats themselves:
- which properties of the views (angular resolution at the surface, FOV, distance, number of views, parallax, incidence, distance from the photo or from known content, position in the frame) predict sharp or blurry, consistent or floating results in the world;
- at which values quality drops.

The result is a short list of method rules with numbers. The planner objective will replace its calibrated thresholds with these rules.

## Data
- **His world (mexica):**
  - splat `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply`;
  - his 65 frames with poses and FOV in `C:\dev\gigasplat-wt\web-import\work\web\` (cameras.json, frames/, alignment.json; identity alignment confirmed in s17-calib G2);
  - the grid `C:\dev\gigasplat-wt\s17-calib\work\s17_calib\grid\grid_4062001b4651.npz`;
  - the viewer zone and targets from `gigasplat/plan/viewer_cover.py` (M1/M2 in docs/wip/s17-calibration.md on branch s17-calib, merged here).
- **Our own paid worlds.** Earlier rounds that our planner generated cost about 1,480 credits. Find their outputs: look in the `work/` folders of C:\dev\gigasplat-wt\live-e1, review-paid, build-v01 and web-import (`atlas_store`), and in the vault Gigasplat hub `C:\!AndriiShramko\invention\Claude\Vault\01 - Projects\Shramko Gigasplat\Shramko Gigasplat — хаб.md`. For each world list its views, poses, FOV and splat file. A second and third world with different view plans make the study far stronger.
- **Other worlds** in `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\` (splats-1 is the skull city of 19.12). Check them only if they come with camera poses.

All of this is read-only. Copy what a script needs into this worktree's `work/` (gitignored).

## Quality measures (no ground truth exists; use several and say how they agree)
- **Q1 Splat sharpness at the surface.** For each viewer target, take the gaussians near it: their scales and opacities. Convert the blur to an angle seen from the nearest viewer point, then to display pixels: blur in arcminutes and in pixels at 1280 px over 90°.
- **Q2 Floaters.** Gaussian mass in free space that the grid marks as empty, per region.
- **Q3 Render consistency, only if a splat renderer is already available** (search the repos for gsplat, a CPU rasterizer or a Blender path). Render at held-out viewer points and at his frame poses, then measure sharpness (variance of the Laplacian) and residual against the frame. If none is available, say so and skip Q3; do not install CUDA stacks.

## Factors per target (from the views of that world)
- angular resolution at the target in px/deg, including position in the frame: a rectilinear frame at 144° and 1280 px has about 3.6 px/deg at the centre, against about 11 at 90°;
- GSD in mm/px;
- number of views that see it;
- best pair parallax;
- incidence of the best view;
- distance to the nearest camera;
- index of the first view that sees it, as a proxy for drift from the photo;
- whether the source photo sees it;
- the FOV of the best view.

## Steps
1. **Inventory.** List every world with poses that can be found, then write a table in Status: world, views, FOV mix, splat size, gaussians.
2. **Q1 and Q2 per target for mexica**, plus the factors. Then:
   - write binned medians of each quality measure against each factor, as tables plus 3–4 plots in work/q/show/;
   - fit a small model (for example a gradient-boosted tree or a monotone fit) and report factor importance;
   - name the thresholds where quality falls by half.
3. **The same for each other world with poses.** Say which findings hold across worlds.
4. **Rules.** Write a short list of method rules with numbers in this file under "## Findings":
   - minimum px/deg at the target;
   - maximum useful FOV;
   - views and parallax needed;
   - maximum distance from known content;
   - anything else the data shows.

   Give each rule its evidence and its confidence, and say what is NOT supported by the data.

## Rules
- Heavy runs go under `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2`, retrying while it prints "nothing was started".
- Python: C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe (has OpenEXR and zstandard; no scipy or matplotlib). The system Python has scipy and matplotlib.
- No World Labs calls. Never `git add -f` under work/; world data and frames are never committed.
- Do not touch work/maintainer, any Blender, or the other worktrees except to read.

## Status
- [x] 1 inventory. Only one world has both poses and a splat:

  | world | views | FOV mix | splat | gaussians | usable |
  |---|---|---|---|---|---|
  | mexica (his, `web-import/work/web`) | 65, 1280 x 720 | 62 x 144 deg, 2 x 113, 1 x 81 (frame 000) | `mexica-splats-1 (2).ply` 112 MB (= `web/splats/refined_2000000_7cc0f05a.spz`) | 2,000,000 | yes |
  | maze walk (his, `web-import/work/web2`) | 17 | 17 x 68 deg | none | - | no splat: frames, depth, confidence only |
  | our paid rounds R1 / R2 (`growth-planner/work/growth/round{1,2}/real`, 560 + 920 credits) | 4 + 4 | 68 deg | none (atlasGenerate frames + depth) | - | no world was built |
  | skull city `splats-1.ply`, `splats-1 (1).ply` | ? | ? | 112 MB each | 2,000,000 | no poses (s17 C1 chose no transform) |
  | `1scene`, `2scene`, `mexiccascene.ssproj` | - | - | SuperSplat projects | - | no poses |

  So step 3 has no second world; the 1,480 paid credits bought frames, not splats. Q3 is possible: `scripts/proto/growth_tree.py` has a numpy EWA alpha renderer (`alpha_render`, SH0).
- [ ] 2 mexica quality vs factors. Script `scripts/proto/q_study.py` (stages targets, splat, analyze, render, q3map). Done: `targets` (zone 1,523 m2, 107 eye-level viewpoints, 148,326 targets, 125,782 seen by >= 1 of his views, frame 000 sees 15,935, median 10 views, median 9.4 frame px per viewer degree; 66 s, 1.6 GB). First `splat` run: 98.9 % of gaussians have opacity >= 0.3 and only 4,596 lie in grid-free voxels, so the brief's Q2 (free-space mass) is ~0 everywhere; Q2 redefined as isolated thin first hits (floaters) + plane-fit thickness, Q1 neighbour radius widened 2 -> 10 m.
- [x] 2 mexica quality vs factors (`splat` 13 s, `analyze` 39 s, `law` 10 s; outputs `work/q/report.json`, `law.json`, plots `work/q/show/q01..q06*.png`, `sheet.png`).
  - Measures: Q1 blur (median 5.5 display px at 1280/90 deg; seen 4.6, unseen 15.2), Q1b spacing (21.6 px), Q2a thickness (5.8 px), Q2b floaters (0.21 % of targets: rare, no factor predicts them, hold-out R2 0.01 / -1.2), Q1c colour detail (does not track anything). Spearman: blur~spacing 0.86, blur~thickness 0.82, spacing~thickness 0.94, blur~detail 0.28, floaters ~0 with all. Free-space haze is zero (98.9 % of gaussians are opaque).
  - Law: display blur = 25.4 x vppd^-0.80 (vppd = best view's frame px per viewer degree); blur <= 2 px needs vppd 24, <= 3 px needs 14.5, <= 5 px needs 7.7. Metric sigma = 2.7 x best-view GSD (IQR 1.5-4.7), but the log-log slope is only 0.65 (0.33-0.73 inside viewer-distance bands): sigma bottoms out at about 85 mm, so GSD finer than about 30 mm/px gives nothing (sigma/GSD 5.0 at 17 mm, 2.2 at 60-150 mm).
  - sigma in best-view frame px, binned (factor: value -> frame px): frame position edge 0.25 -> 1.46, 0.53 -> 2.14, 0.75 -> 2.96, 0.96 -> 3.91 (off-axis pixels of the 144 deg frame count only as cos^0.87 theta of their nominal density); second good view with parallax >= 14 deg 3.25 -> 2.3-2.75; distance from the photo's content 0 m 2.45, 12-20 m 3.1-3.4, 65 m 2.8; views 1-14 flat 2.8, 30 views 2.2; incidence 14-80 deg flat 2.4-2.9; first-view index and camera distance up to 42 m flat.
  - Model (gradient-boosted, spatial hold-out by x halves): log display blur R2 0.58 / 0.68, importance view distance 0.97, camera distance 0.10, vppd 0.06, views 0.05, edge 0.02; once distance is taken out (sigma / GSD), R2 0.30 / -0.04, importance GSD 0.52, edge 0.17, camera distance 0.15, views 0.07: what is left after resolution does not transfer between the two halves of the world.
  - Plots: q01 blur, spacing and thickness fall together as 1/vppd over 30x, colour detail stays flat; q02 display blur barely moves with frame edge, theta, incidence, and the FOV panel has almost no non-144 deg data; q03 blur falls with view count and is U-shaped in parallax (best 40-60 deg), both mostly through distance; q04 targets first seen in frames 0-1 are sharpest, unseen ones (first = 65) are 2.5x blurrier, and view distance gives the 1/r curve; q05 the blurriest targets are the near ones around his camera cluster, and view distance leads the importance bars; q06 the sigma-GSD hexbin bends flat below ~30 mm, blur = 25 / vppd^0.8 fits the cloud, and sigma/GSD is flat against views, first view, camera distance and parallax.
- Q3 renders (`render`, venv Python, numpy EWA SH0 at 640 x 360, 4-22 s per frame, peak 2.79 GB of 3; `q3_frames.json`, `q3_blocks.npz`). At analysis time 52 frames were done (the full run was still going): render/frame Laplacian sharpness median 0.83 (IQR 0.67-1.02), residual L1 0.096, coverage 0.99; 144 deg frames 0.82, the two others 1.07; frame index vs sharpness Spearman -0.49 (later frames are kept less sharp in the splat), index vs residual 0.03. Per target (`q3map`, best view, 16 px blocks, 100,854 targets): Q3 blur vs frame position 1.01 at the centre, 1.6-1.8 from edge 0.58 on (agrees with Q1's edge effect); vs Q1 blur Spearman only 0.19, models R2 about 0. The SH0 renderer caps splat radius (rcap 8), so the sky shows blocks: Q3 is a check, not a measure to plan on. Plot: `q3_f020.png` matches the frame at the centre, with smeared streaks at both 144 deg edges and blocky sky.
- [x] 3 other worlds: none with poses and a splat (see 1); within mexica the two x halves were used as a hold-out instead: the resolution law transfers (R2 0.58 / 0.68), the residual effects do not (0.30 / -0.04).
- [x] 4 findings: below. Left for a next agent: when the background render has written frames 51-64, rerun `q3map` and `analyze` (2 min) and update the Q3 numbers; test rules 2 and 4 on a second world with a different extent and FOV mix (needs a paid world, lead's call).

## Findings
One world (mexica, 2M gaussians over about 200 x 210 m, his 65 views, 62 of them at 144 deg), 125,782 viewer targets at eye height. Display px = 1280 px over 90 deg. vppd = the best view's frame px per viewer degree at the target = r_viewer x (pi/180) / GSD. Numbers in `work/q/report.json` and `law.json`.

1. **Minimum resolution: vppd >= 15 at every viewer target** (blur <= 3 display px; >= 24 for <= 2 px). Evidence: blur = 25.4 x vppd^-0.80 over vppd 0.9-31 (125,782 targets), and blur, spacing and thickness agree (Spearman 0.82-0.94). His world: median vppd 9.4, so median blur 5.5 px; that is why it looks soft. Confidence: medium-high for this world. The rule is about the frame px per viewer degree, not per camera degree: a far camera with a narrow FOV counts like a near camera with a wide one.
2. **No gain below about 30 mm/px GSD in a 2M world of this size.** Metric sigma has a floor of about 85 mm (sigma = 5.0 x GSD at 17 mm/px, 2.2 x at 60-150 mm/px; log-log slope 0.65, partial-dependence halving at 29.7 mm). So a viewer nearer than about 25 m cannot get below 3 px of blur however good the views are (85 mm at 5 m = 14 px). Near detail needs more gaussians per m2, that is a smaller world extent per 2M-gaussian generation, not more views. Confidence: medium for the floor; the cause (the gaussian budget rather than the generator) is a hypothesis, because one world cannot separate them.
3. **Count off-axis pixels as f / cos^0.6(theta), not f / cos^1.5(theta).** In best-view frame px, sigma grows from 1.46 at frame position 0.25 to 3.91 at the edge (0.96). Only about half of a rectilinear frame's extra edge density turns into detail, which matches the smeared edges in the render `q3_f020.png`. Confidence: medium (edge content is also farther and more oblique).
4. **Maximum useful FOV: about 80 deg for viewers who stand near the camera.** The rule follows from 1 and 3 and is not measured directly, because only 3 frames are not at 144 deg. Centre px/deg is 3.6 at 144 deg, 7.4 at 113, 11.2 at 90, 16.6 at 68. Put through the law, that is a blur of 9.1 / 5.1 / 3.7 / 2.7 px when r_viewer = camera distance. A 144 deg frame meets vppd 15 only for targets the viewer sees from 4 x farther than the camera does. Confidence: medium-low (extrapolated across FOV, but within the measured vppd range).
5. **Views and parallax: one good view sets sharpness; add one second view at <= 2 x its GSD with parallax >= 14 deg.** sigma / GSD is flat at 2.8 frame px for 1-14 views; with a second good view at >= 14 deg it is 2.3-2.75, against 3.25 without one (15-30 % sharper). 30 views give 2.2, confounded with distance. Data does not support need x 2 or a large view count as a quality rule. Confidence: medium-low.
6. **Cover every viewer-visible surface at least once.** Targets in no view are 3.3 x blurrier (15.2 against 4.6 px) and 3 x sparser (54 against 18 px spacing). Confidence: high on the direction; part of the gap is that unseen targets sit nearer the viewer.
7. **Incidence up to 80 deg costs nothing** (sigma / GSD 2.4-2.9 over 14-80 deg). Keep the 75 deg cutoff only for geometry, not for sharpness. Confidence: medium.
8. **Distance from known content is not a limit within 65 m in this world.** sigma / GSD is 2.45 on the photo's own content, 3.1-3.4 at 12-20 m and 2.8 at 65 m, at most 1.4 x and not monotone; the index of the first view that sees a target is flat. Confidence: low (one walk, one photo).
9. **Order: later generated views are kept less sharp.** The splat reproduces a frame's sharpness less the later the frame is in his order (render / frame Laplacian ratio vs frame index, Spearman -0.49 over 52 frames); per target, the index of the first view that sees it is flat, so the loss is in detail added late, not in coverage. Plan the views that matter most for sharpness early. Confidence: low-medium (Q3 is an SH0 approximation).
10. **Floaters and haze are not a planning factor for World Labs worlds.** 98.9 % of gaussians are opaque, 4,596 sit in free space, 0.21 % of targets are isolated thin hits, and no factor predicts them (hold-out R2 about 0).

Not supported by the data: any statement across worlds (no second world with poses and a splat exists; the 1,480 paid credits bought frames only); FOV other than 144 deg measured directly; whether the 85 mm floor scales with world extent / gaussian count (hypothesis 2); need x 2 and the pair-share thresholds of the S17 calibration as quality rules; the colour-detail measure (tracks nothing, Spearman 0.28 with blur). The sigma / GSD model does not transfer between the two halves of the world (R2 0.30 / -0.04), so effects 3, 5 and 8 are small next to resolution and distance.

## Cost notes
- Q lane, S1 (2026-12-21): most turns went into the inventory (four worktrees and the vault to learn that no second world has a splat) and into Q2, which had to be redefined after the first run showed 98.9 % opaque gaussians. A world list in docs/agent-map.md (splat, poses, views per world) and an opacity histogram before designing a floater measure would have saved about 8 turns. Runs: targets 66 s, splat 13 s, analyze 39 s, law 10 s, render about 10 s per frame; peak 2.79 GB (render).
