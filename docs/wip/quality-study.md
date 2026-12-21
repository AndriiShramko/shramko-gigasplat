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
- [ ] 2 mexica quality vs factors. Script `scripts/proto/q_study.py` (stages targets, splat, analyze, render, q3map). Done: `targets` (zone 1,523 m2, 107 eye-level viewpoints, 148,326 targets, 125,782 seen by >= 1 of his views, frame 000 sees 15,935, median 10 views, median 9.4 frame px per viewer degree; 66 s, 1.6 GB). First `splat` run: 98.9 % of gaussians have opacity >= 0.3 and only 4,596 lie in grid-free voxels, so the brief's Q2 (free-space mass) is ~0 everywhere; Q2 redefined as isolated thin first hits (floaters) + plane-fit thickness, Q1 neighbour radius widened 2 -> 10 m. Next: rerun `splat`, then `analyze`, `render`, `q3map`, `analyze`
- [ ] 3 other worlds
- [ ] 4 findings

## Cost notes
