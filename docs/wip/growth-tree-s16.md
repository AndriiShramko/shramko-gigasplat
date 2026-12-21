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
- [ ] P1 E1 up axis, with picture
- [ ] P2 E2 grid, ground, clearance, cache
- [ ] P3 E3–E6 planner on the grid, contract v3, tests
- [ ] P4 E7 package API, CLI
- [ ] P5 real runs, pictures, numbers

## Cost notes
