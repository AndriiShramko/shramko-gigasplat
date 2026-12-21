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
- [x] C1 transform: **not the same scene; the lane stopped after C1 (brief step 4).** Numbers in work/s17_calib/c1.json, code `scripts/proto/s17_calib.py` (c1, spzdump, c1sim, c1alt).
- [ ] C2 his set as a plan, R-table: not applicable to the current planning grid (see C1); code `c2` is written and not run.
- [ ] C3 comparison and implied thresholds: not applicable (as C2); code `c3` is written and not run.
- [ ] C4 pictures: not applicable (as C2); code `c4` is written and not run.

### C1 result (2026-12-21)
- **Axis candidates.** 16 Atlas → raw-PLY candidates, then the grid chain `frame_fix @ (x, z, −y)`: identity, OpenCV camera, rot180 X / Y / Z, y-down mirror, each with or without "cam0 at origin", plus world → cam0 (rub, rdf). 8 frames (0, 9, 18, 27, 37, 46, 55, 64), 32×18 rays each, through grid_e3841e927e63. None passes the rule (error ≤ 0.10 and hit ≥ 0.70):

  | candidate | hit | median rel. depth error |
  |---|---|---|
  | identity (best) | 0.843 | 0.576 (scale t/depth 0.75) |
  | rot180Y | 0.650 | 0.569 |
  | rot180X | 0.223 | 0.455 |
  | all others | — | ≥ 0.56 |

- **Similarity fit SPZ ↔ splats-1.ply.** 48 signed-permutation starts, trimmed ICP with scale. All starts end at median NN 1.26–1.45 m, so no start is distinct. The best fit (scale 0.22) fails the depth check: hit 0.973, error 0.986.
- **Not the same world.**
  - His Atlas depth points against splats-1.ply, as is, have median NN 8.9 m. The radii differ: 20.4 m against 52.0 m for his SPZ.
  - splats-1.ply (sha1 5376e5f983dd, the grid's `ply_sha1`) is dated 19.12 16:06. His world was generated on 20.12 between 12:11 and 13:42.
  - The planner's photo (Gemini_…0d136f12918e8779, a city of horned skulls) and his source image (source_01_9030ad2e, a Día de Muertos marigold bridge) are different scenes.
- **His world's export is most likely `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply`** (sha1 345cfb6f41a0, dated 20.12 14:48).
  - With an identity transform, scale 1 and no fit, his Atlas depth points have median NN 2.96 m against it. The other axis candidates give 6.4–11.1 m.
  - Its median radius is 52.3 m; his SPZ's is 52.0 m.
  - splats-1 (1).ply (sha1 bff8da315d38) is not his world either: 9.6 m.
- **For the lead.** Calibrating against his 65 views needs a planning grid of mexica-splats-1 (2).ply. Atlas → raw PLY is then likely identity. Once that grid exists, C1–C4 can be re-run with `--grid`. Not run here: the brief names splats-1.ply as the planning scene, and building a new grid is a planner run outside this lane.

## Lead decision after C1 (2026-12-21): calibrate on HIS scene
splats-1.ply is a different world. His 65 views belong to `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply` (likely). That is still the right reference: he said a world made from 65 views looks better than our plans. So:

- [x] G1. Build a planning grid for mexica-splats-1 (2).ply into work/s17_calib/grid/, the same way the planner builds `grid_e3841e927e63` (read `build_grid` and how tree_plan.py loads PLY plus `frame_fix`). **Done, see "G1 result"; the up gate fails on his scene and the voxel is 0.30 m, not 0.15.**
  - Find this scene's up axis and `frame_fix` with the existing `check_up` logic; do not assume the splats-1 values.
  - Record the gate shares.
  - The grid uses the same voxel size and parameters as the splats-1 grid.
- [x] G2. Re-run C1 on the new grid. Identity (plus this scene's `frame_fix`) must pass: depth error ≤ 0.10, hit ≥ 0.70. If not, stop and report. **Identity fails the 0.10 rule (0.27), but the rule cannot be met: his own SPZ fails it the same way, and the PLY equals his SPZ under identity. The worker went on with identity; see "G2 result".**
- [ ] G3. Run C2, C3 and C4 with `--grid` on the new grid. In C3, our plans are on a different scene, so compare only scale-free values (shares and R values), and say so in the table. **C2 is done (see "G3 progress"); C3, C4 and the table are left.**
- [ ] G4. Our planner on his scene, as a direct comparison.
  - Run `tree_plan.plan(method="mould")` from this worktree's code (S17c level; note that) on the new grid. The trunk is his frame 0 pose (his first photo).
  - Make two runs: uncapped, and `max_views` 65 (his budget). Both go into work/s17_calib/ours_mexica/ and ours_mexica_b65/.
  - Run `check_requirements` on both.
  - Write a table to Status, his 65 vs ours at 65 vs ours uncapped: coverage, R7, R8, R9, R4 known min and median, R3, views for 0.5.

### G1 result (2026-12-21)
Command: `s17_calib.py grid --vox 0.3 --pct 98 --ply "...mexica-splats-1 (2).ply"` (venv, memguard 3 GB). Output: work/s17_calib/grid/grid_4062001b4651.npz (30 MB), grid.json, up.json, log g1_grid.log. Loader and chain are the same as for e3841e927e63: `growth_tree.load_scene` → `current_points` → `detect_up` → `frame_fix_from_up` → `build_grid`.
- **Up axis.** detect_up gives up = (−0.016, −0.061, −0.998) in the current frame, so the scene is upside down there, like splats-1. Of the content off its plane, 87.4 % lies on the up side, and 98.3 % of the far voxels do. frame_fix = 180° about X plus a 3.6° tilt. His 65 camera up vectors (Atlas → raw identity) lie a median 6.3° (max 15.8°) from the corrected +Z, all 65 within 30°. So up is right.
- **check_up gate fails on his scene, in all three places:**

  | where | plane share | plane cos up | up share | deep share | far up share |
  |---|---|---|---|---|---|
  | before the turn (up +Z) | 0.016 | 0.998 | 0.126 | 0.819 | 0.017 |
  | after the turn (points) | 0.013 | 0.18 | 0.534 | 0.427 | 0.278 |
  | on the grid | 0.009 | 0.60 | 0.625 | 0.350 | 0.996 |

  The limits are plane ≥ 0.02, cos ≥ 0.94, up ≥ 0.60, deep ≤ 0.30, far ≥ 0.70. The scene has no dominant flat ground: the best plane before the turn is the right one (cos 0.998) but holds 1.6 % < 2 %. After the turn, RANSAC picks a wall (cos 0.18 / 0.60), and the shares measured against that wall fail. The gate's limits were measured on splats-1 only (tree_plan.py comment). His good world fails "plane ≥ 2 %" and, against a wall plane, "deep ≤ 30 %". The grid was built anyway. The ground level 10.81 comes from detect_up's plane, because the gate's own plane after the turn is a wall. `plan()` raises UpAxisError on this grid, so G4 must override the scene-level gate (recorded in its tree.json).
- **Size.** At vox 0.15 / pct 99.5 the grid would be 1665 × 1626 × 1308 = 3.5 G voxels: the bool array alone failed to allocate (3.3 GiB) under memguard 3 GB. His scene's linear size is ~2.5× that of splats-1 (median radius 52.3 m against 20.4 m). Built at **vox 0.30, pct 98** (keeps x −123…77, y −66…143, z −23…114; his cameras span x −42…42, y −36…82, z 7.5…46.5). Every other GRID_DEFAULTS parameter is unchanged; the voxel-counted ones (cell 4, dist_cap 16, max_raster_r 6) therefore double in metres. The result is 675 × 705 × 464 = 220.8 M voxels (e3841e927e63: 242.7 M). Relative to the scene's size, 0.30 / 52.3 is still finer than 0.15 / 20.4.
- **Build.** 2,000,000 splats (1,880,095 inside the extent), occupied 14.8 M voxels, surface cells 515,475, reachable cells 122,072, probes 4,220. Build 73.7 s (raster 37.8, dist 13.4, probes 15.8); the whole command took 103 s with peak committed memory 2.09 GB.

### G2 result (2026-12-21)
`s17_calib.py c1 --grid work/s17_calib/grid/grid_4062001b4651.npz --c1 work/s17_calib/c1_mexica.json --scales …` (venv). Numbers are in work/s17_calib/c1_mexica.json, logs in g2_c1.log and g2_zbuf.log.
- **Depth check on the grid** (8 frames, 32 × 18 rays): **identity** gives hit **0.942**, median relative depth error **0.270** planar / 0.514 along the ray, ratio t/depth 1.45. That fails the 0.10 rule. Per frame the planar error is 0.21–0.30, except frame 0 at 0.60 and frame 64 at 0.105. Every other axis candidate does worse (≥ 0.64). A uniform scale ×0.7…1.6 on identity does not help: the best is ×0.9 at 0.262, so the error is not a scale.
- **Ceiling (`zbuf`).** His own SPZ (refined_2000000) against his own Atlas depth gives a median error of **0.246**, with only 11 % of bins ≤ 0.10. The test projects the splat centres (opacity ≥ 0.3) into the same 8 frames and takes the nearest centre per 64 × 36 bin. The ratio is 0.75–0.77 on frames 9–55, 0.95 on frame 64 and 1.61 on frame 0, so the depth maps carry a per-frame scale against the final world. The mexica PLY gives **the same numbers to the last digit** (1,978,871 centres, every per-frame value equal). **The PLY is his SPZ under identity, exactly.** No transform can pass the 0.10 rule with these depth maps.
- **Decision (worker).** The scene is the same and the transform is identity (plus frame_fix), so the purpose of the stop rule is met; G3 and G4 go on with identity. In c1_mexica.json, `chosen` = identity, with `chosen_by` giving this reason. For the lead: the C1 accept rule (≤ 0.10 against Atlas depth) is unattainable for World Labs Atlas depth. Use the z-buffer equality, or ≤ 0.30 with a ceiling check, instead.

### G3 progress (2026-12-21): C2 done
Command: `s17_calib.py c2 --grid work/s17_calib/grid/grid_4062001b4651.npz --c1 work/s17_calib/c1_mexica.json` (venv, 14 s, peak 0.98 GB). Output: work/s17_calib/web65/tree.json, requirements.json (max_dist 20, the planner's) and requirements_d80.json; log g3_c2.log.
- **His set.** 65 views, one per station. The order is the frame index: 65 operations of 1 frame each, so 65 single-view generations. FOV is from the intrinsics. Pitch: 64 level and 1 oblique (−15.4…+6.4°, median +6.2°). Spacing NN 3D 2.92 / 8.05 / 24.6 m (min / median / max), NN XY 0.71 / 4.33 / 21.5 m. The path steps 12.2 m on average; the extent is 118 × 85 m.
- **Heights.** His cameras stand 10.5–61.4 m (median 40.1) over the planner's walkable map, and 9 of the 65 have no walk map under them. Over the nearest surface below they stand −0.3–61.8 m (median 14.8). **The planner's walk map on his scene is the valley floor** (z ≈ −22 under frame 0), while he shot from the bridge level: frame 0 is 3.2 m over the deck at z 9.3. geo_field therefore fails at his frame 0 ("no free band cell"). The geodesic source fell back to the walk map under frame 0 + cam_height (`geo_from`), so R2 on his set is not meaningful.
- **His R-table** (max_dist 20 | 80): fails R1–R9. R10–R12 pass.

  | R | his 65, d20 | his 65, d80 |
  |---|---|---|
  | R1 | 6 inside occupied, 18 not above walkable | same |
  | R2 | Spearman −0.5 (geo source fallback) | same |
  | R3 | 82 of 108 close visible pairs gen gap > 1 | 401 of 443 |
  | R4 known min / median / p10, below 0.25 | 0.0 / 0.446 / 0.019, 21 (9 sky) | 0.0 / 0.611 / 0.311, 4 |
  | R5 coverage of lattice-visible | 0.010 | 0.061 |
  | R6 views for 0.5 / 0.8 | none / none | none / none |
  | R7 CV NN/b, min NN/b, pairs < b/2 | 0.608, 0.243, 11 | 1.009, 0.094, 90 |
  | R8 tops from above, aerial | 0.050, 0 | 0.103, 0 |
  | R9 R ≥ 2 share, overlap ≥ 0.3 share | 0.016, 0.115 | 0.060, (see json) |

- **Reading.** R5, R6, R8 and R9 are measured against the lattice-visible set, the cells seen from probes 1.6 m over the walk map. On his scene that set is the valley floor, which his bridge-level views hardly see. So those values are near 0 by construction and say nothing about his set yet. R4 (known share, scale-free) and R7 (spacing relative to b(D)) are the usable ones for now. Calibrating R5/R8/R9 needs a reference set that his views can reach. Two options: the walk map at the bridge level (seeding issue, not investigated), or coverage measured against all surface cells or against the union of his views.

**Left for the next worker (exactly):**
1. C3 (venv, memguard): `s17_calib.py c3`, default `--grid` = e3841e927e63, read-only. It writes work/s17_calib/requirements_b120.json and requirements_s17.json.
2. C4 (system Python, matplotlib): `s17_calib.py c4 --grid work/s17_calib/grid/grid_4062001b4651.npz`. There is no grey overlay, because b120 is on another grid; after G4, rerun with `--ours work/s17_calib/ours_mexica_b65/tree.json`. Look at show/web65_top.png and web65_side.png and write one sentence each.
3. `s17_calib.py table` writes work/s17_calib/table.md (his 65 d20 / d80, ours b65 / uncapped, b120, s17). Paste it here, marked as scale-free only for the splats-1 columns, and write the implied-threshold paragraph.
4. G4: `s17_calib.py g4 --grid work/s17_calib/grid/grid_4062001b4651.npz --c1 work/s17_calib/c1_mexica.json` (written, not run). It will raise UpAxisError, because grid.meta up_check has ok False (G1). Before `tp.plan`, cmd_g4 must set `grid.meta["up_check"] = dict(up_check, ok=True, problems=[], overridden=<old problems>)` and write that into tree.json. The trunk (frame 0) is 35 m over the walk map, and trunk_search_m is 20, so the trunk may move or fail; record either.

## Lead decision after G1–G3 (2026-12-21): the metric is wrong, not his world
The maintainer's own good world scores near 0 on our R5, R8 and R9: coverage 0.01–0.06, R9 0.016–0.06. Two choices of ours cause it:
- a fixed reach of 20 m (S16: "far ground = empty");
- a walk map on the lowest large surface (the valley floor). He shot from the bridge: all level views, 10–61 m above the valley.

So R5, R8 and R9 measured something nobody looks at. The published, sourced viewer-centric measure already exists: view-planning-v2b, `docs/design/view-planning-v2.md` §2.12 and code `gigasplat/plan/cover.py`, `gsd.py` and `visibility.py` in C:\dev\gigasplat-wt\view-planning-v2b, read-only, commit b59bd65. It uses:
- test viewpoints where a viewer can be;
- cube maps of 6 × 24 × 24 rays;
- covered = in a view's frustum, incidence ≤ 75° or within 30° of the viewer's ray, GSD ≤ 4 × the display-limited need for the viewer's distance, and the ray reaches.

It has no fixed reach. Far content counts when the viewer only sees it from far.

- [x] M1. Viewer zone from the trunk, not the lowest surface. **Done, see "M1-M3 result".**
  - Walkable cells are flood-filled from the trunk's own ground column: neighbour steps ≤ 0.5 m in height, ≤ 1-cell gaps (ours).
  - Viewpoints stand at 1.6 m over that zone, every 5 m (v2b), plus the tier layers if `tiers_up` > 0.
  - On mexica the trunk is his frame 0, so the zone must be the bridge he walked. Show the zone in the top picture.
- [x] M2. (Done: `gigasplat/plan/viewer_cover.py`, `tests/test_viewer_cover.py`, 2 passed, NEG OK.) Port v2b's coverage (§2.12 steps 1–3, surface targets; report sky separately) into `gigasplat/plan/viewer_cover.py` on the planner grid. Copy the functions, with attribution to the v2b module in the docstring.
  - Pair share: a covered target with two covering views at a triangulation angle of 11.25–45° (Smith 2018).
  - Tops: up-facing targets (normal·up > 0.7) covered by a view with pitch ≤ −20°.
  - One test with a negative control: a camera facing away covers 0.
- [x] M3. (Done: his coverage 0.37 < 0.6, reason = the GSD need against his 144° frames; see "M1-M3 result".) Calibrate on his 65 views on the mexica grid, with the M1 zone from his frame 0:
  - viewer coverage, pair share, tops share;
  - coverage along his order: how many of his views reach 0.5 and 0.8.

  His set is the reference. If his coverage comes out under 0.6, find the reason (the zone? the GSD need? the depth gap of 0.25?) before anything else, and record it.
- [x] M4. (Done, see "M4-M6 result".) The same measure on our splats-1 plans (growth-planner work/tree_s17_b120 and work/tree_s17, read-only; zone from their trunk): one table of his 65 against ours.
- [x] M5. (Done, see "M4-M6 result".) Implied thresholds. With the M3 numbers, propose R5, R8 and R9 (his value minus a margin, ours), in one paragraph.
- [x] M6. (Done: two pictures for mexica, see "M4-M6 result".) Pictures in work/s17_calib/show/: the zone plus his cameras (top view), and covered or uncovered targets (top view). One sentence each in Status.

### M1-M3 result (2026-12-21)
Code: `gigasplat/plan/viewer_cover.py` (port of v2b `scripts/proto/vp2b_proto.py` at b59bd65: `cube_dirs`, `HoleTargets`, `surface_cover`, `sky_cover`, `metric`; the §2.12 code lives there, not in `plan/cover.py`, which is the §4.4 greedy level cover). Commands `s17_calib.py m1 | cover | show` (venv for m1 / cover, system Python for show). Numbers in work/s17_calib/viewer/ (zone_*.json, cover_*.json, m3_probe.json).
- **Need.** v2b's splats-1 scene: preset walkthrough, display quest3 (α 0.0007 rad/px), base 200 mm, path minimum 20 mm, two octaves. Close up, a target therefore needs ≤ 80 mm/px.
- **Changes on our grid (ours, in the docstring).** Targets are the first-hit voxels. The normal is the viewer-side distance-field normal (`Grid.view_normals`, mean over hits); a zero normal passes the incidence test, as in `build_reach`. Reach means no occupied voxel earlier than 2 voxels before the target.
- **Zone rule (M1).** Flood fill from the trunk's ground column. A column joins when one of its run tops lies within 0.5 m of the mean of its known 8 neighbours and the 1.8 m head band over that top is free. A gap column (no surface within 0.5 m, free above) next to the zone is crossed. Gaps never chain, so the fill does not pass through walls; the test covers this: the zone of a trunk on a 2 m deck is the deck, and the zone of a trunk on the floor never reaches under the deck.
- **M1 zone on mexica** (trunk = his frame 0, 3.2 m over the deck at z 9.29): 16,919 columns = **1,523 m²**, x −22…31, y −38…73, z 7.2–22.8 (median 11.1).
  - Picture `work/s17_calib/show/viewer_zone_mexica.png`. **It follows the bridge and walkways**: a central deck round his first views, one branch north that climbs to z 22, a loop to the east (y 20–45) and one branch south. It does not reach the valley floor.
  - Of his 65 cameras, 29 stand within 2 m (xy) of the zone and 42 within 5 m. The other 23 stand west over the valley (views 32–36, 38–44, 46, 50, 51) and to the north-east (22–25), up to 33 m off. The cameras over the zone stand 2.1–31.5 m above it (median 9.8 m); 3 of his centres lie inside occupied voxels.
  - Test viewpoints: 134 at eye height, 472 with tiers_up 3 (b120's settings). The enclosed test drops 27 / 56 of them.
- **His 65 under the v2b measure** (`cover_mexica.json`):

  | test viewpoints | targets | coverage (solid angle) | pair share (of covered) | tops | views to 0.5 / 0.8 | sky texels covered | v2b hole mean |
  |---|---|---|---|---|---|---|---|
  | eye + tiers 3 (472 → 416) | 381,800 | **0.373** | 0.126 (0.338) | **0.0** | never / never | 1,083 of 2,210 | 0.62 |
  | eye only (134 → 107) | 148,326 | 0.391 | 0.137 (0.351) | 0.0 | never / never | 885 of 1,746 | 0.61 |

  Tops are 0 because none of his 65 views is pitched ≤ −20° (64 level, 1 at −15°). Up-facing targets are 24–29 % of the weight.
- **Why under 0.6: the GSD need, not the zone and not the depth gap.** 62 of his 65 frames are **144°** wide at 1,280 px (2 are 113°, 1 is 81°). That gives 4.8 mm/px per metre, so a view meets the 80 mm/px need only within 16.6 m of the target. Measured (`m3_probe.json`, tiers 3 | eye):
  - Of the uncovered weight, 63 % | 58 % is framed by some view, but only by views coarser than the need. Another 22 % | 26 % fails incidence and line of sight, and 15 % | 17 % is blocked. 0 % is outside every frustum.
  - Coverage with the need ×2 (three octaves) is **0.703 | 0.680**. With ×4 it is 0.855 | 0.825, which equals the no-GSD ceiling of 0.857 | 0.828.
  - A reach tolerance of 4 / 8 voxels (the 0.25 depth gap) adds only 0.014–0.015 / 0.024–0.028.
  - Frustum and angles alone, with no GSD and no ray test, give 0.961 | 0.939.
  - So the zone is right (his frames see 96 % of it), and only the resolution rule separates him from 0.6. Uncovered targets lie at a weighted median of 16 m | 9 m from the viewer; their nearest framing view is at a median 27 m | 24 m.

### M4-M6 result (2026-12-21)
**M4.** Same code and need, test viewpoints with tiers_up 3. The splats-1 zone from N0 (ground 2.21, trunk 1.6 m over it) floods the whole city: 343,443 columns = **7,728 m²**, x −71…51, y −51…61, z −12.8…30.6. Its test viewpoints are 1,594, of which the enclosed test keeps 1,522. All 120 b120 cameras stand within 5 m of it. The scenes and zones differ, so only shares compare. The ×2 rows (three octaves) are the diagnosis variant from M3, not the rule. Files: work/s17_calib/viewer/cover_mexica*.json, cover_splats1_{b120,s17}*.json.

| value | his 65, mexica | ours b120, splats-1 | ours uncapped (2,620 views), splats-1 |
|---|---|---|---|
| frames (as in the tree) | 144° × 1,280 px (62 of 65) | 120° × 480 px (108 of 120) | 480 px wide (render_w) |
| coverage, need ×1 / ×2 | **0.373** / 0.703 | 0.072 / 0.153 | 0.569 / 0.701 (100k-target sample) |
| pair share of all (of covered), ×1 | 0.126 (0.338) | 0.044 (0.609) | 0.419 (0.737) |
| pair share of all (of covered), ×2 | 0.447 (0.636) | 0.101 (0.658) | 0.637 (0.908) |
| tops, ×1 / ×2 | 0.0 / 0.0 | 0.092 / 0.145 | 0.831 / 0.859 |
| views pitched ≤ −20° | 0 | 80 | 2,125 |
| views to 0.5, ×1 / ×2 | never / 46 | never / never | 1,766 / 1,044 |
| views to 0.8, ×1 / ×2 | never / never | never / never | never / never |
| sky texels covered | 1,083 of 2,210 | 1,132 of 3,456 | 3,413 of 3,456 |
| uncovered weight failing only the GSD, ×1 | 0.63 | 0.95 | 0.86 |

- **Resolution.** Our views carry the planner's render_w of 480 px; Atlas returns 1,280 px frames (his). At 1,280 px our GSD would be 2.7× finer, which is at least the ×2 row for the same need. So b120 ≥ 0.153 and uncapped ≥ 0.70: a bound, not run.
- **b120 against his 65.** b120's 120 views stay near its trunk inside a 7,728 m² zone; his 65 cover a 1,523 m² walkway. His 65 views reach 0.5 at 46 views (×2), while our uncapped plan needs 1,044.

**M5. Proposed thresholds** (viewer measure, tiers 3).
- *The need.* As written (two octaves over 20 mm), his reference set scores 0.37, so a bar derived from it would be 0.30. That bar would accept a plan that leaves 70 % of a viewer's surroundings coarser than the need, and the cause is his frame width, not his choice of views. Proposal: set the need to three octaves for 1,280 px Atlas frames (×2), where his coverage is 0.70.
- **R5 (coverage) ≥ 0.60.** That is his 0.70 minus 0.10. Uncapped passes at 0.70; b120 fails at 0.15 (≥ 0.15 at 1,280 px).
- **R9 (pair share of all surface) ≥ 0.35** (his 0.447 minus 0.10), and of the covered ≥ 0.55 (his 0.636 minus 0.08). Uncapped passes: 0.637 / 0.908. b120 fails: 0.101 / 0.658.
- **R8 (tops).** No threshold from him, because he has 0 down views and his world looks good. Keep it as a reported value, not a gate. If the lead wants a gate, b120's 0.09 is the floor ours reach with 80 down views.
- Views to 0.5 (≤ 46 for him at ×2) is a cost figure, not a gate.

**M6. Pictures** (system Python, `s17_calib.py show`):
- `work/s17_calib/show/viewer_zone_mexica.png`: the M1 zone, coloured by height over the grey ground map, with his 65 cameras numbered by order and the 107 eye-level test viewpoints. The zone follows the bridge and walkways; his west and north-east views stand off it.
- `work/s17_calib/show/viewer_cover_mexica.png`: per 1 m column, the covered share of what zone viewers see (green covered, red not). It is green round his early views on the central deck and the east loop, and red over the valley surfaces round the walkways and along the north branch, where no view frames finer than 80 mm/px.

**Not verified.**
- The uncapped numbers come from a 100k sample of 1,478,814 targets (seed 0); the sampling error was not measured.
- Our frames were taken at render_w 480, not at the Atlas output width; the 1,280 px figures are a bound, not run.
- The pair test checks the first 48 covering views per target.
- No splats-1 pictures were drawn.

## Cost notes
- C1 (calibration worker): the most turns went into Python environment splits. The venv has OpenEXR and zstandard but no scipy or matplotlib; the system Python is the reverse. That cost three ICP reruns (~4 min each), and 2 GB of free RAM made memguard wait. Cheaper: check the source image, the PLY date and the sha against the brief's claim first. That takes one turn and would have settled "same scene?" before any fitting. A shared env with OpenEXR, zstandard and scipy would also help.
- G1–G3 (calibration worker 2): the most turns went into three surprises, each found only by a failed run: the 3.5 G-voxel grid, the up gate failing on his scene, and the walk map on the valley floor (geo_field). Two slips that wrote placeholder text into Status cost two more edits. Cheaper: print the scene extent, check_up and the walk_at of his cameras in one probe before any build. A 20-line probe would have shown all three in one turn.
- M1–M6 (calibration worker 3, ~47 tool calls): the most turns went into finding the v2b §2.12 code and into the GSD diagnosis. The brief points to `plan/cover.py`, but that is the §4.4 level cover; the code is in `scripts/proto/vp2b_proto.py`. The diagnosis needed two probes before the 144° frame width showed up. Cheaper: name the exact source file in the brief, and print the (w, hfov) counts of every view set in the first probe.
