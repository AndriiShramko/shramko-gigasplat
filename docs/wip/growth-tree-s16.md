# S16: cameras only in free space, tree over the whole scene, fast plan for a live panel

Lead brief, 2026-12-21. The maintainer's words are in the vault brief, section «камеры под землёй, вся сцена, качество сцены». He says:
- the cameras are underground; cameras must never be inside walls, under the ground or inside objects;
- he must be able to change the angles interactively, and the number and places of the cameras must follow, with the overlaps needed and as few cameras as possible;
- "why only 2 levels": cover the whole scene and show how the cameras would be placed.

Base: growth-planner d5056ca (S15 A). A separate worker (Blender lane, branch growth-tree-360-blend) does the scene display and, later, the live panel on top of your API.

## Evidence (lead)
`work/tree/show/lead_side_slice.png` holds vertical slices |y|<0.75 m and |x|<0.75 m of `points.npz`, in the Blender frame the planner uses now. It shows:
- a thin flat layer about 1.3 m from the origin, on the −z side;
- almost all content on the far side of that layer: blobs, a wall and mounds reaching −36 m; the 99th percentile of z is only +5.8 m;
- all 15 nodes at z = 0, between the layer and nothing.

Things standing on ground are physically plausible; things hanging 36 m under a thin ground are not. Also, the maintainer's SuperSplat project shows this PLY rotated 180° about Y only, which suggests raw +y is up in practice and not OpenCV +y down. So the world is very probably upside down in our frame, and the origin lies under the true ground. Verify this; do not assume it.

## Decisions
1. **Up axis (E1).**
   - Determine the true up from geometry:
     - find the dominant large planar layer (RANSAC on a voxel-downsampled cloud);
     - its normal points up toward the side where the content stands;
     - cross-check: sky or far sparse splats lie on the up side;
     - cross-check: a render from 1.6 m above the layer, looking level, shows the photo's world upright (`Gemini_Generated_Image_0d136f12918e8779.jpeg`: moon and sky at the top).
   - Write `"up"` (unit vector in the current frame) and `"frame_fix"` (the 4×4 transform to the corrected frame) into tree.json v3, and plan everything in the corrected frame (+Z up).
   - Make a side-by-side picture: slices before and after, and the level render.
2. **Free space (E2).**
   - Build once per scene an occupancy grid from all splats: opacity > 0.3, each splat rasterised by its 2σ extent, voxel 0.15 m, bounded by the 99.5th-percentile extent. Also build a ground height map (the first occupied voxel going down along up) and a distance-to-occupied field.
   - Cache all of it as npz next to the scene cache, with a key (PLY hash + parameters).
   - A node is valid only if:
     - clearance ≥ 0.5 m from occupied voxels;
     - height above the ground beneath it within [0.4, 3.0] m (setting `cam_height` 1.6 m: new nodes are placed at that height over the local ground);
     - it is not enclosed: at least 60 % of 64 rays from it travel ≥ 2 m;
     - the segment parent→child is free.
   - The trunk is the photo position. If that is invalid (for example under the ground), move the trunk to the nearest valid position: first straight up, to `cam_height` above the ground. Record `trunk_moved_m`.
3. **Whole scene (E3).**
   - Grow until the scene is covered, not until 15 nodes. Surface voxels are occupied voxels with a free 6-neighbour, inside the scene bounds and reachable by sight from free space.
   - Coverage = share of surface voxels seen by a generated view at ≤ `max_dist` (20 m) with an incidence angle < 75°. Stop at `target_coverage` (0.95), or when no valid frontier node adds ≥ 1 % of surface.
   - Safety caps: 120 nodes, 1,500 views. The summary says why growth stopped.
4. **Children (E4).**
   - Candidate child positions lie along each generated horizontal view of a node, at steps of 1, 2 and 3 m (setting), placed at `cam_height` over the local ground.
   - A candidate must be valid (E2), must not lie within `min_node_gap` (0.75 × step) of another node, and must have a free path from its parent.
   - Order: best-first by new surface the candidate's sphere would see, with ties broken by BFS depth. The tree structure (parent, level) stays.
5. **Minimal views (E5).**
   - At each node the candidates are `sphere_layout(fov(level))`, with the ring yaw rotated to the node's forward direction.
   - A view is generated only if it adds ≥ `min_new` (0.05) of its pixels as new surface, AND it overlaps ≥ `min_overlap` (0.4) with surface already known (needed to register it). The trunk ring is exempt from the overlap rule.
   - Views with < `min_new` are skipped as "nothing new". Views with no overlap are deferred and retried after the node's other views.
   - Sky: a view that is > 97 % empty is skipped as "sky". This applies at the trunk too: generating empty sky adds nothing to the planning test.
   - Order inside a node: as in S15 (F, R1, L1, … B, upper rows, lower rows), keeping only the generated views.
6. **Speed (E6).** Visibility comes from ray marching through the occupancy grid with numpy:
   - each view gets a 48×27 ray grid; the first occupied voxel is the seen surface voxel;
   - known = the share of the view's rays that hit surface voxels seen before;
   - empty = rays that leave the bounds.
   - No splat rendering in `plan`. Target: grid build ≤ 90 s once; `plan` ≤ 5 s for about 300 candidate views on this laptop. Measure it and report it.
   - Pictures (`render`) stay a separate, slow step using `alpha_render`, now in the corrected frame.
7. **API for the live panel (E7).** Put the code in a package module, `gigasplat/plan/tree_plan.py`, pure numpy, importable inside Blender's Python:
   - `load_grid(path) -> Grid`;
   - `plan(grid, settings: dict, photo_pose) -> dict` (tree dict, contract v3);
   - `settings_defaults() -> dict`.

   `scripts/proto/growth_tree.py plan` becomes a thin CLI on top of it. Settings: everything in S15, plus `cam_height`, `step_m` list, `min_node_gap`, `min_new`, `min_overlap`, `target_coverage`, `max_dist`.

## tree.json contract v3 (v2 plus)
- `"version": 3`, `"up"`, `"frame_fix"`, `"trunk_moved_m"`;
- `"coverage_total"` and `"stop_reason"`;
- each node gains `height_above_ground` and `clearance`;
- each view gains `new_frac` and `overlap_frac`.

Positions and c2w are in the corrected frame. points.npz is also written in the corrected frame. Keep v2 readers working, where it is cheap.

## Tests (each with a negative control)
- **Synthetic room:** a box with a floor, a pillar and a wall with a door. No node is inside the pillar or under the floor; the parent→child path through the wall is rejected; growth passes through the door; coverage ≥ 0.95.
- **Upside-down synthetic scene:** detected and fixed.
- **Speed:** `plan` under 5 s on a 1.5M-voxel grid.
- `fov_schedule` `120:*` gives fewer views than the default on the same grid.

## Real run, and pictures you check yourself
On `splats-1.ply`:
- grid build;
- plan with the default and with `120:*`;
- pictures:
  - a top view with nodes and branch lines;
  - a side slice with nodes, in the corrected frame, showing the nodes above the ground;
  - a coverage map (surface voxels coloured seen / unseen).
Then render pictures for the default plan only if the generated count is ≤ 300.
Report counts per level, coverage, stop reason, plan time and grid time.

## Rules
- Heavy runs go under `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2`, retrying while it prints "nothing was started".
- No World Labs API calls.
- Never touch Blender windows or the worktree `growth-tree-360-blend`.
- Commit and push after every step; Status in this file.

## Status
- [x] Lead evidence and decisions
- [x] P1 E1 up axis, with picture. Code: `gigasplat/plan/tree_plan.py` (`detect_up`, `frame_fix_from_up`, `check_up`, `UpAxisError`); CLI `scripts/proto/growth_tree_s16.py up` -> `work/tree/up.json`, `work/tree/show/s16_up.png`.
  - Where the old frame came from: `scripts/proto/growth_tree.py` line 14 says the PLY frame was "assumed, to be confirmed with the pose"; the pose was never confirmed (pose.json `matched: false`, fallback), so S14a/S15 planned in an upside-down world.
  - Verdict: the S15 frame is upside down; true up in the S15 Blender frame = (0.015, 0.099, -0.995) (raw PLY +Y up, 5.7 deg tilt). frame_fix = 180 deg about X, then the 5.7 deg tilt. Evidence (voxels 0.25 m, opacity > 0.3): content on the up side 0.75 corrected vs 0.21 S15; deeper than 2 m under the ground 0.16 vs 0.62; far (99th pct) voxels on the up side 0.87 vs 0.12 (points: 0.94); within 8 m of the origin a dense layer at z 1–2 m and content standing 2–9 m above it, sparse below; photo grey NCC of level renders from the origin +0.18..+0.24 corrected vs -0.10..-0.16 S15 (top-5 yaws each; no exact pose match in either frame, edge NCC <= 0.12).
  - The origin (old trunk) is ~1.5–1.7 m under the ground layer in the corrected frame.
  - Gate thresholds (decision): the lead's ">= 80 % up, under-ground near empty" rejects the real, correctly oriented scene (0.75 / 0.16: terrain falls away at the edges). The gate uses up >= 0.60, deep <= 0.30, far-up >= 0.70, plane >= 2 % and within 20 deg of up; all three shares fail in the S15 frame. A per-tile "local ground" variant was tried and gave ~0.48 in both frames (objects dominate tiles): dropped.
  - `plan()` raises `UpAxisError` before planning when the gate fails on the grid, and after planning if any node is under the plane, under its local ground or has clearance < 0.5 m.
- [~] P2 E2 grid: `build_grid`, `Grid` (march by sphere tracing on the capped distance field, clearance, ground_below, column_tops, segment_free, open_share, normals), `save_grid` / `load_grid`, `grid_key` (PLY sha1 + params). Coverage unit = cell of 4 voxels (0.6 m); "reachable" = surface cells hit by rays from probes on a 2 m lattice at 1.6 m over the top-down ground (1024 rays, 20 m). Tested on synthetic rooms (8 tests). Real build: `growth_tree_s16.py grid` was started detached (log `work/tree/s16_grid.log`, result `work/tree/grid.json`); see the line below for its numbers if filled.
- [~] P3 E3–E6 planner `plan(grid, settings, photo_pose)` -> tree dict v3 (up, frame_fix, trunk_moved_m, coverage_total, stop_reason, node height_above_ground / clearance, view new_frac / overlap_frac). Tests `tests/test_tree_plan_s16.py`: 7 pass, 1 strict xfail. Speed: 1.97–2.66 s on a 1.7 M-voxel grid with 164–194 candidate views (target 5 s).
  - Decision: children also walk along ring views skipped as "nothing new" / "no overlap" (not sky): a doorway node whose ring views were all seen through the door had no way forward. `via_view` may then name a skipped view.
  - OPEN (the xfail): on the 16 x 10 m room, coverage stalls at 0.918 and growth stops in the door (best candidate 1.00 % < min_gain). 74 of the 103 uncovered reachable cells are floor–wall corner slivers (z bin -0.1) along the whole perimeter, plus wall-top edges; the 48 x 27 rays of the few generated views rarely hit such thin targets, so no single candidate adds 1 %. Next step, pick one: (a) mark each ray's footprint (the cells within t x ray spacing of the hit) as seen; (b) drop reachable cells with fewer than ~8 surface voxels from the denominator; (c) build `reach` with the same ray density as the views. Then remove the xfail.
- Real grid (21.12.2026, commit 8add8cb code): 809 x 748 x 401 = 242.7 M voxels, 1,974,610 splats, occupied 9.84 M, surface cells 421,505, reachable 165,219, probes 1,939; build 26.1 s (raster 13.4, dist 7.2, ground/surface 1.5, probes 4.0), check_up on the grid PASS in 0.8 s, saved `work/tree/grid_0525884639b0.npz` 25 MB in 6.6 s, peak 2.22 GB; `load_grid` 0.8 s.
- Real plan, first try (scratch script, log `work/tree/s16_real_plan.log`, trees `work/tree/tree_s16_default.json`, `tree_s16_120.json`): BOTH STOP AT THE TRUNK. Default: 1 node, 52 views, 12 generated (16 "nothing new", 24 "no overlap"), coverage 0.0101, 0.43 s; `120:*`: 1 node, 11 views, 7 generated, coverage 0.0121, 0.13 s. Stop: "no frontier node adds >= 1 %" (best 0.73 % / 0.49 %). Two defects to fix next:
  1. min_gain 1 % of 165 k reachable cells = 1,652 cells, more than one node can add in a 120 m scene. Make it relative to what a node can see (e.g. 1 % of the reachable cells within max_dist of the frontier), or count the stop by the actual gain of the last N nodes; then re-run.
  2. The trunk moved 8.31 m "straight up" to the first valid column top (an object top), not to the ground layer (~1.76 m + 1.6). `place_trunk` should prefer the top nearest the ground plane level and fall back to the spiral search before climbing onto objects.
- Stage 2 (planner worker, 21.12.2026), fixes in the lead's order:
  - [x] 1 Ground. `build_walk` (grid format 2, `Grid.walk`, `walk_at`): the walkable ground is the lowest large connected surface through the `check_up` plane: 0.6 m coarse cells seeded where >= 4 of 16 columns have an occupied-run top within 0.75 m of the plane, grown to neighbours within 0.5 m of their mean (follows slopes, does not climb object sides: the column under an object is one run whose top is the object's top), filled from neighbours up to 8 m (under objects), per column the highest top within 0.5 m of its cell. Every height rule (validate, trunk, children, reach probes, the node gate) uses it. Trunk: photo position if valid, else photo xy at walk + `cam_height`, else rings outward in 0.25 m steps (`trunk_search_m` 20) to the nearest valid spot; `trunk_moved_m` (3D) and `trunk_moved_xy_m`. Decision: the node gate no longer fails a node below the global plane when the grid has a walk map (terrain falls away at the edges); it fails a node at or under its walkable ground or with clearance < 0.5 m. Tests: box over the photo xy -> trunk beside it at floor + 1.6 (old code: on the box at 4.2, NEG OK); a 0.8 m plate -> nodes over it stay at 1.6 (old: 2.55, NEG OK).
  - [x] 2 Growth. `min_gain_cells` (default auto = max(50, 0.1 % of the reachable cells)); stop when no valid frontier candidate adds it, or at the target. Reach = surface cells hit within `probe_range` 20 m at incidence < 75 deg by a ray of a probe: a free point (distance field >= 0.5 m) at 1.6 m over the walkable ground, 2 m lattice (1 m in tests). Cause of the room xfail was NOT reach (the room's reach is all 1,258 surface cells either way): it was the incidence normal. The 26-neighbour normal of a one-voxel floor next to a wall points down and away from the viewer, so floor-wall corner cells failed the 75 deg rule from every node. New `Grid.view_normals`: the distance-field gradient at the free point just before the hit (viewer side). The room now reaches 0.9595 with 4 nodes through the door (target reached) with `min_gain_cells` 20; with the default 50-cell floor it stops at 0.911 (the floor is sized for real scenes, so the room test pins 20). xfail removed (old code fails it, NEG OK).
  - [x] 3 Trunk overlap. Deferred views are generated one at a time, the one with the highest overlap with the generated set first; at the trunk the sphere closes (only sky and "nothing new" are skipped), elsewhere the rest is "no overlap". Test `test_trunk_sphere_closes` (old code skipped trunk views as "no overlap", NEG OK). Tests: 11 pass, 5.8 s.
- [ ] P4 E7: the API exists (`load_grid`, `plan`, `settings_defaults`, `check_up`, `normalize_settings`). Left: make `scripts/proto/growth_tree.py plan` a thin CLI on it (pose.json W -> corrected: `frame_fix @ matrix_to_blender(c2w_world)`, photo re-levelled; grid from the cache; tree.json v3 + points.npz in the corrected frame; exit non-zero on `UpAxisError`); `render` for v3 (`matrix_from_blender(frame_fix.T @ c2w)`).
- [ ] P5 real runs: plan default and `120:*` on the real grid; pictures (top view with nodes and branches, side slice with nodes, coverage map); counts per level, coverage, stop reason, plan time, grid time.

## Cost notes
- S16 planner worker: most turns went to the E1 gate, whose lead thresholds failed on the real scene: 4 measuring runs (global, per radius, per tile, photo scan). Computing all candidate statistics for both frames in one script at the start would have saved ~3 turns; the 4-minute photo scan should have run at 128 px from the start.
