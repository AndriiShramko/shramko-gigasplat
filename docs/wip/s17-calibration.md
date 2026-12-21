# Lane S17 calibration: the maintainer's own 65 views as the reference

Branch s17-calib (from growth-planner d9c0a7e). Lead brief, 2026-12-21.

## Why
The maintainer wrote (21.12): «Я использовал гораздо меньшее количество фотографий, чтобы получить более лучшее качество». His World Labs web world has 65 Atlas frames and a refined 2M-splat world. It sits read-only in C:\dev\gigasplat-wt\web-import\work\web: `cameras.json` (frames with camera, imageAsset and depth), `frames/`, `splats/refined_2000000_7cc0f05a.spz`, `alignment.json` and `index.json` (operations with times).

The planning scene is `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\splats-1.ply` (1,974,610 splats). It is very likely the export of that same world. If it is, his 65 views are the calibration reference for every R check: a plan of ours must do at least as well as his set, with fewer views. Our thresholds (R5 ≥ 0.8, R8 ≥ 0.8, R9 ≥ 0.8) were set without such a reference.

## Steps

### C1. Same scene, and the transform
Find the transform from the Atlas camera frame (cameras.json) to the raw PLY frame that the planner grid uses. The planner applies `frame_fix` on top; read how `gigasplat/plan/tree_plan.py` loads the grid and poses.

1. Try these candidates:
   - identity;
   - OpenCV↔OpenGL (flip Y and Z);
   - 180° about X;
   - y-down conventions.
2. For each candidate, check 8 cameras spread over the order. For each camera:
   - march a 32×18 ray subsample through the planner grid `C:\dev\gigasplat-wt\growth-planner\work\tree\grid_e3841e927e63.npz` (read-only), or through the PLY points if simpler;
   - compare the hit depth with his Atlas depth map at the same pixels.
3. Accept the candidate with median relative depth error ≤ 0.10 and ≥ 70 % of rays hitting.
4. If none fits:
   - try a similarity fit between the SPZ and PLY point sets (subsampled; scale, rotation, translation);
   - if that also fails, report that it is not the same scene, with the numbers, and stop.

S17a already parses cameras.json in `scripts/proto/s17_requirements.py web`.

### C2. His set as a plan
Turn his 65 views into a contract-v3 tree.json in work/s17_calib/web65/tree.json:
- one station and one view per frame;
- FOV from the intrinsics;
- order = his generation order, taken from the operation times in index.json, falling back to the frame index; record which one was used;
- `gen`: frames made in one operation share a generation.

Then run `check_requirements` and record the full R-table. Also record:
- coverage along his order;
- known share per view in his order (R4);
- his pitch mix;
- heights above the walkable ground;
- 3D and XY nearest neighbour;
- views per station.

### C3. Compare
Write a table to `## Status`: his 65 vs `C:\dev\gigasplat-wt\growth-planner\work\tree_s17_b120\tree.json` vs `...\work\tree_s17\tree.json` (both read-only), on every R value plus coverage and views.

Then one paragraph: which R checks his own set fails, and by how much. A threshold that his own good world fails is suspect. Propose the threshold his set implies, with the number.

### C4. Pictures for the lead
In work/s17_calib/show/:
- top view of his cameras, coloured by order, with numbers;
- side view of heights above ground.

Look at each and write one sentence in Status.

## Rules
- Read-only: web-import, growth-planner and the PLY.
- No World Labs calls; everything is local.
- Never `git add -f` under work/.
- His images, depth and splats are free-tier World Labs output: never commit or copy them into the repo.
- Heavy runs go under `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2`.
- Python: C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe (matplotlib only in the system Python).

## Status
- [ ] C1 transform
- [ ] C2 his set as a plan, R-table
- [ ] C3 comparison and implied thresholds
- [ ] C4 pictures

## Cost notes
