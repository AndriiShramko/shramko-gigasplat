# S16: cameras only in free space, tree over the whole scene, fast plan for a live panel

Lead brief, 2026-12-21. The maintainer's words are in the vault brief, section on underground cameras, the whole scene and scene quality. He says:
- the cameras are underground; cameras must never be inside walls, under the ground or inside objects;
- he must be able to change the angles interactively, and the number and places of the cameras must follow, with the overlaps needed and as few cameras as possible;
- he asks why there are only two levels: cover the whole scene and show how the cameras would be placed.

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

## Decisions S16b (lead, stage 3): as few cameras as possible
Stage 2: default 93 nodes, 376 generated views (about 15,000 credits at about 40 per view), coverage 0.26; `120:*` 441 views, coverage 0.34; long single chains with 3 m steps, about 4 views per node; plan 21 s (the live panel needs <= 5 s).
- **F1 Long steps.** A child goes as far as possible along a generated horizontal view of its parent. Candidate steps 2, 4, 6, 8, 10 m (`step_m`). Take the longest valid step whose new sphere still overlaps >= `min_overlap` with the views already generated: registration limits the step, not a fixed 3 m. Free path and ground rules as in E2.
- **F2 Budget and the cost curve.** Greedy, best-first by new reachable surface per generated view, across all frontier candidates of the whole tree (never per node in BFS order). Record the coverage after every generated view. Settings `max_views` (a budget; 0 = until no gain) and `target_coverage`. tree.json v3 gains `"curve": [[views, coverage], ...]`. Picture `s16_curve.png`: coverage against generated views, default and `120:*` on one chart, credits (40 per view) on a second axis.
- **F3 Sky and tiny views.** A view must add >= `min_new_cells` (absolute, e.g. 40) besides `min_new` (fraction). Views that only add far ground (> `max_dist`) count as nothing.
- **F4 Speed.** Profile `plan`, bring it to <= 5 s on the real grid for the default settings (vectorised ray marching per node, cached per-view hit sets, lazy-greedy priority queue: gains only shrink). Report the time before and after.
- **F5 Keep** the gate, ground rules, contract v3 and the existing tests. New tests, each with a negative control: F1 (synthetic room: the longest valid step is taken; a step that would lose overlap is rejected); F2 (the curve never decreases; `max_views` is respected).
- Real runs: default and `120:*` with `max_views=0` (work/tree_s16/, work/tree_s16_120/) and with `max_views=120` (work/tree_s16_b120/, work/tree_s16_120_b120/); pictures top, side, coverage for both b120 plans and the curve chart, each checked by eye; render the default b120 plan detached with a log.

## Decisions S16c (lead, stage 5): growth through seen free space, greedy per view

Stage 4 diagnosis:
- 82 % of the uncovered cells are a growth-topology limit, while the valid lattice sees 98.3 % of the reachable cells. So the metric is right and the stepping is wrong.
- Cameras are virtual: they need free space and known content, not a walkable path. The maintainer's rules are "not inside walls, under the ground or inside objects", plus mould-like growth into what is already generated.

Decisions:
- **G1 Where a new node may stand.** Any valid lattice point (E2: clearance, `cam_height` over its walkable ground) that lies in seen free space. Seen free space means a generated view sees the point: the ray from that view's node to the point is free, it lies within that view's frustum, and the distance is ≤ `max_dist`.
  - This is "stepping into a generated view", and it can cross between lattice components when they are in sight of each other.
  - Its parent is the existing node whose generated view saw it. When several did, take the nearest; the tree is drawn from these links.
  - The 10 m straight steps and the jumps are replaced by this rule. Keep `jump_m` only if a test still needs it; otherwise remove it.
- **G2 Greedy per view, lazy.**
  - Candidates are the admissible (lattice point, view) pairs. The views are `sphere_layout(fov(level))`, where level = parent level + 1. Candidates for existing nodes stay in the pool.
  - Each step takes the single view with the most new reachable cells, subject to `min_overlap` with the known surface (registration), `min_new_cells` and the sky rule. Admissibility grows as views are added.
  - Use a lazy-greedy priority queue: gains only shrink.
  - A node exists once one of its views is taken. Credits are per view, so the plan minimises views, not nodes.
- **G3 Visibility source.** Use the grid format 3 probe lattice, which stores what each probe sees out to 40 m. Report coverage at a `max_dist` of 20 m and of 40 m.
- **G4 Targets.**
  - Uncapped coverage ≥ 0.9 of the cells the valid lattice can see.
  - Plan time ≤ 5 s on the real grid.
  - Memory added by the plan ≤ 0.8 GB.
  - Report the views and credits (40 per view) needed for 0.5, 0.8 and 0.9, for default and for `120:*`.

## Decisions S16d (lead, stage 5 restart): a wave from the trunk, height tiers. These replace G2.

The maintainer rejected the S16b and S16c order. His words are in the vault brief, section on wave growth from the centre, height tiers and keys. His examples:
- views 17–18 sit next to 94, 101 and 103;
- 20 sits next to 40, 18 next to 39, and 113 next to 26–27.

"Like mould: it takes all the space at once, through every gap from the starting point, and never returns to a place. The last (red) generations are as far as possible from the start. By temperature, everything spreads from the centre in all directions."

And: "Numbers may be close to each other only if they do not see each other: one in front of a wall, the other behind it, because it came there around the wall."

Greedy "most new first" across the tree (S16b F2, S16c G2) is what made the order jump around. It is dropped as the order. View-count savings may only act inside the wave order.

- **H1 Geodesic distance ("temperature").**
  - Compute a distance field from the trunk through free space: Dijkstra or BFS on the free cells or lattice, 26-neighbour, 3D, with a clearance of ≥ `clearance`, so the wave passes every gap wider than 2 × clearance.
  - Store `geo_dist` per node and per view.
- **H2 Rings.**
  - Nodes sit on rings of geodesic distance spaced `ring_m` apart (setting, default 4 m). Shrink it locally if the next ring's views would not overlap the previous ring's views by ≥ `min_overlap`.
  - Inside a ring, nodes are spread `node_gap` apart (setting, default about the ring width) along the ring, and only where the ring has free valid cells.
  - A node stands only in free space that a generated view of an earlier ring saw (G1 still holds).
  - Its parent is the nearest node of the previous ring that sees it (free line of sight), and the child is strictly farther: `geo_dist(child) ≥ geo_dist(parent) + 0.5 × ring_m`.
  - The wave goes through every opening at once, ring by ring, in all directions, until a ring adds nothing (below `min_new_cells` in total) or the budget ends. With a budget, stop at a ring boundary, or cut the last ring by angle, and record it.
- **H3 Order.**
  - Ring k is generated entirely before ring k+1.
  - Inside a ring, nodes go in one continuous sweep by azimuth around the trunk, so neighbours get neighbouring numbers.
  - All generated views of a node are consecutive, outward-facing first, and a node is never revisited.
  - Views facing back into known space are skipped by the existing nothing-new and sky rules, as before.
- **H4 Height tiers (3D).**
  - Tier 0 is the ground tier: `cam_height` over the walkable ground.
  - Up tiers 1…`tiers_up` (0–3) sit at `cam_height` + k × `tier_dz_up` over the local ground, in free space with clearance, to see the tops of the skulls and objects.
  - Down tiers 1…`tiers_down` (0–3) sit k × `tier_dz_down` below the tier-0 height, where free space continues down: over cliffs, and the drop past the bridge.
  - The wave (H1–H3) runs in 3D, so a node's parent may be in the same tier or the adjacent one.
  - Each direction has its own density, `tier_density_up` and `tier_density_down`, in (0, 1]. 1.0 means exactly the tier-0 settings («как у земли»). Lower values mean `node_gap` / density and `min_new_cells` / density; the default is 0.5.
  - Defaults: `tiers_up` 1, `tier_dz_up` 2.5 m; `tiers_down` 1, `tier_dz_down` 3.0 m.
  - The FOV schedule by branch level is unchanged. Branch level (trunk, branch 1, 2 …) and height tier are separate fields.
- **H5 Contract v3 additions.**
  - Node: `tier` (int, −3…3), `ring`, `geo_dist`.
  - View: `ring`, `tier`.
  - Settings: `ring_m`, `node_gap`, `tiers_up`, `tiers_down`, `tier_dz_up`, `tier_dz_down`, `tier_density_up`, `tier_density_down`.
  - `settings_defaults()` returns all of them; the Blender panel reads it.
- **H6 Checks in code** (`check_order(tree, grid) -> report`, run by `plan` and exported), each also as a test with a negative control:
  - (a) every node's views are consecutive;
  - (b) the max order in ring k is below the min order in ring k+1;
  - (c) for any two nodes with a free line of sight within `max_dist`, |ring difference| ≤ 1. This is the "close numbers only behind a wall" rule;
  - (d) `geo_dist(child) > geo_dist(parent)`;
  - (e) Spearman correlation between view order and `geo_dist` ≥ 0.9.

  `plan` fails loudly if (a)–(d) fail.
- **Keep:** the up gate, ground and clearance rules, `ply` and the grid path in tree.json, plan time ≤ 5 s, memory added ≤ 0.8 GB, and the curve. Coverage and views for 0.5 / 0.8 / 0.9 are reported, but they come second to H1–H6.
- **H7 Trunk views with mixed FOV** (maintainer, paraphrased: the first level has far too many photos; one, maybe two or three narrow ones are enough there, and the rest of that level should be wide). The trunk generates the photo view at the photo FOV, plus `trunk_narrow` − 1 further narrow views beside it (`trunk_narrow` 1–4, default 1 = the photo only); the rest of its sphere is `sphere_layout(trunk_fill_fov)` (default 120°) with its ring yawed to the photo direction, the usual skip rules measured against what the narrow views already know. Expected about 10 trunk views instead of 36, well under 16 generated. `fov_h_deg` is per view. Both settings in `settings_defaults()`. Tests (negative controls): default trunk generates ≤ 1 narrow view; `trunk_narrow=3` ≤ 3; every other trunk view has FOV `trunk_fill_fov`.
- **H8 Food-driven placement inside a ring** (slime mould: Nakagaki, Yamada and Tóth, Nature 407:470 (2000); Tero et al., Science 327:439 (2010); food = unseen surface). The candidate lattice points of ring k are scored by the unseen reachable surface they would see; nodes are placed greedily by food with the `node_gap` spacing. No node where the food is below `min_new_cells`, unless it is a relay: needed only so the wave can continue through a corridor to food beyond it; a relay gets one forward view. The order inside a ring stays the azimuth sweep of H3.
- **H9 Views per node.** Settings `node_views_min` (default 1) and `node_views_max` (default 4); the trunk is governed by H7. Inside a node take views by the most new cells, up to the max. A non-relay node with fewer useful views than the min is not placed.
- **H10 Retraction (pruning).** After the wave ends, walk the views in reverse order; drop a view if (i) its unique contribution (cells no other kept view sees) is below `prune_min_cells` (default 2 × `min_new_cells`) and (ii) dropping it keeps every later kept view's overlap with the earlier kept views ≥ `min_overlap`. Drop nodes left with no views; re-check that every kept node still stands in space seen by kept views. Re-number the kept views in the same wave order (H6 still passes). Dropped views stay in tree.json with `skip_reason: "pruned"`. Setting `prune` (default on). Report counts and coverage before and after pruning.
- H8–H10 each need a test with a negative control, on a synthetic maze: a dead-end corridor with no food gets pruned; a corridor leading to a room keeps its relay.

## Decisions S16e (lead, stage 7): the budget counts kept views only, and ring spacing is set by measurement

The stage-6 diagnosis: the per-view gain now matches greedy. The budget ran out by ring 4 (about 16 m) because the 120 views were counted before pruning: 73 of them added under 80 unique cells.

The plan is virtual: nothing is spent until the generation. So:
- **K1 Budget after pruning.**
  - `plan` grows the whole wave with no budget, then prunes (H10).
  - Only then, if the kept views exceed `max_views`, it cuts from the end of the wave order: whole outer rings first, then the last ring by azimuth from its end.
  - This keeps H3/H6 by construction. It needs no refill loop.
  - Record `views_grown`, `views_kept_before_budget`, `views_cut_by_budget`.
- **K2 Ring spacing by measurement.**
  - Sweep `ring_m` = `node_gap` ∈ {4, 6, 8, 10} m with the uncapped default. For each value: views after pruning, coverage, views for 0.5, 0.8 and 0.9, plan time.
  - The default becomes the value with the fewest kept views for 0.8 coverage (ties: the smaller value), provided `check_order` (a)–(d) passes.
  - Write the table into Status.
- **K3 Spearman (e).** It stays a reported number. If it is below 0.85 on the chosen default, find out which views break it and note them.
- **Plan time** ≤ 5 s uncapped on the real grid is still the target; if the full wave plus pruning exceeds it, say by how much and where the time goes.

## Decisions S16f (lead, stage 9)

- **L1 Plateau.** Nodes on the upper tier may be parents of ground-tier nodes and of other upper-tier nodes. The 3D wave is one field and the tiers are part of it. A ground node on the plateau may grow from an upper-tier node that saw it. Keep G1: the spot must be seen by a generated view.
- **L2 `max_nodes`** defaults to 1500. The budget is `max_views`, not a node cap.
- **L3 Choice rule.**
  - Sweep `ring_m` ∈ {4, 6} × `prune_min_cells` ∈ {20, 40, 80}, uncapped.
  - Default: the pair with the fewest kept views reaching coverage 0.5 of the lattice-visible cells.
  - Ties: the higher final coverage.
  - Report the views for 0.5, 0.7 and 0.8 (reached or not), and the b120 coverage of each pair.
- **L4 Plan time.** Profile the 4 m run and bring it to ≤ 5 s by caching or vectorising, not by changing results. If that is impossible, report the floor and where the time goes.

## Decisions S17 (lead, 2026-12-21): spreading AND photogrammetry. This supersedes the node model of S14–S16.

The maintainer rejected work/maintainer/tree_s16w_b120. His words are in the vault brief, section on even coverage and photogrammetry principles. The lead measured the faults (scratchpad cluster_diag.py):
- views 7 and 8 sit on N2 (ring 1, up tier) and 37 and 39 on N10 (ring 2), only 7.5 m apart;
- 28 and 31 are N7 and N8 at the same XY, 2.5 m apart vertically: the up tier was a copy of the ground node;
- 37 nodes carry 4 views each ("heaps");
- the nearest node in XY is at minimum 0 m and median 8.8 m over an 85 × 80 m extent;
- the highest node is 6 m above ground, and 93 of 120 views are horizontal;
- coverage is 0.23.

His requirement (paraphrased): besides spreading over the whole scene, the plan must follow the principles of photogrammetry.

The photogrammetry method already exists, with sources, in the vault note `01 - Projects/Shramko Gigasplat/research/05 — методики съёмки и планирование ракурсов.md` (sections «Метод v2», «Что откуда», «v2b»), and in code on branch view-planning-v2b (worktree C:\dev\gigasplat-wt\view-planning-v2b, `docs/design/view-planning-v2.md` §2.12–2.14 and §3.1, commit b59bd65). It covers:
- pair-of-views scoring (Smith 2018: parallax 11.25°/45°);
- incidence 15–75° (Koch 2019);
- 75/60 overlap and the spacing formula (Pix4D, QGroundControl `CameraCalc.cc`);
- nadir plus 4 × −45° (DJI Terra);
- height layers no more than double (Pix4D);
- the Atlas rule that a frame is ≥ 50 % known (vault note 04).

The S16 work brings the spreading:
- the geodesic field;
- the wave order and `check_order`;
- tiers;
- ground and clearance rules;
- the Blender contract v3.

S17 joins the two. Nothing new is invented where a published rule exists.

### R: the maintainer's requirements
They accumulate; every plan is checked against all of them by code and reported as a table.

| R | Requirement (his message) | Check in code |
|---|---|---|
| R1 | never in walls, under ground or inside objects (msg 7) | `inside_occupied` 0, clearance ≥ `clearance`, above walkable |
| R2 | grows from the photo like mould, through every gap, never back (msg 3, 8+) | `check_order` (a)–(d), Spearman ≥ 0.95 |
| R3 | close numbers only behind a wall (21.12) | mutually visible stations closer than r differ by ≤ 1 generation (S17c E4) |
| R4 | every new view tied to what is already generated (msg 3) | each view ≥ 0.25 known at its turn, median ≥ 0.5 (Atlas docs: ~50 % shared, ~10 % floor; S17b D2) |
| R5 | the whole scene covered (msg 7) | coverage of lattice-visible cells, uncapped ≥ 0.8 |
| R6 | as few views as possible (msg 7, 20.12) | views for 0.5 / 0.8; compare with his web world, 65 frames (web-import work/web) |
| R7 | evenly over the whole scene, no heaps (21.12) | stations: nearest-neighbour ≥ 0.5 b(D), CV of NN/b ≤ 0.35; views per station ≤ 3 (trunk excepted) |
| R8 | tops of objects seen from above (21.12) | share of up-facing covered cells ≥ 0.8; aerial layers present |
| R9 | photogrammetry: overlap and parallax (20.12, 21.12) | share of covered cells with a good pair (Smith R ≥ 2) ≥ 0.8; neighbours in order overlap ≥ 30 % |
| R10 | trunk: narrow only the photo (+1–3), rest wide (21.12) | trunk narrow count ≤ `trunk_narrow` |
| R11 | up and down layers with own density, settable (21.12) | settings exist, the panel reads them |
| R12 | per-station min/max views settable (21.12) | settings exist |

### Method S17
- **S1 The unit is a view, placed at a station.** A station is a 3D position. A station carries 1–3 views in different directions; only the trunk carries a wider set (R10). No full sphere per station.
- **S2 Stations by photogrammetric spacing.**
  - The local baseline is b(D) = (1 − o_side) · 2 · D · tan(φ/2), with o_side = 0.6 (Pix4D 75/60), φ the schedule FOV and D the median depth seen from the spot (from the probe lattice).
  - Candidate stations are a Poisson-disk sample of the valid free lattice, with radius b(D) in 3D, on every height layer.
  - Never place two stations closer than 0.5 · b(D) when they see each other (R3, R7).
- **S3 Height layers as in aerial photogrammetry.**
  - Layer 0: eye height, 1.6 m above walkable ground.
  - Upper layers: up to "above the tallest structure within D + margin". Each layer is no more than double the previous height above ground (Pix4D). Upper-layer views are oblique −45° and nadir (DJI Terra).
  - Lower layers: over drops, by the same spacing.
  - The upper and lower layer counts and density are the tier settings (R11).
  - Upper stations are NOT copies of ground stations; the S2 spacing applies in 3D.
- **S4 View directions per station** come from a candidate set: 8 yaw × pitch {+30, 0, −45, −90}, FOV by schedule. They are scored as in v2:
  - new cells weighted by incidence 15–75°, plus pair gain: cells that get their first good parallax partner (11.25–45°, Smith 2018).
  - A view looking from the same spot at the same surface gains nothing, which kills heaps by construction.
- **S5 Atlas gate.** A view enters only if ≥ 50 % of its pixels are already known at its turn (R4).
- **S6 Mould order.**
  - The front is a band of geodesic distance [g, g + b̄] from the trunk, where b̄ is the median local baseline.
  - Inside the band, choose views by lazy greedy (Minoux) on the S4 score, subject to S5, until the band's best gain drops under `min_new_cells`.
  - Number the chosen views by a continuous azimuth sweep around the trunk, then advance the band.
  - The band spans all azimuths at once, so the front spreads evenly in all directions and never returns (R2). `check_order` stays.
- **S7 Budget** counts kept views after pruning (K1) and cuts at band boundaries. Pruning (H10) stays.
- **S8 Reuse.**
  - Take the v2 scoring and candidate code from view-planning-v2b by import or by copying functions with attribution in the module docstring; do not merge that branch.
  - Take the S16 geodesic field, `check_order`, tiers, grid and contract from growth-planner.
  - The new planner is `gigasplat/plan/mould_plan.py`. `tree_plan.plan()` gets `method="mould"` as the default and keeps `"wave"` and `"greedy"` callable.
- **S9 Output** stays contract v3. Each node is a station and has `tier`, `ring` = band, `geo_dist`; views have per-view FOV.

### Decisions S17b (lead, 2026-12-21, after the S17a starvation diagnosis)

S17a found that the S5 gate starves growth: the real plan has 21 views and coverage 0.03. A 120° view next to the 60° photo is about one third known, and with one round per band the known area widens by only half a frame per band. The source, vault note 04 lines 30–34, says:
- Atlas docs: neighbouring views share about 50 % of their content, with about 10 % as the lower bound;
- from one image, the camera can turn about half the FOV or move about a third of the typical depth;
- the official skill builds the scene in rounds outward and checks after every round.

Our hard 50 % was stricter than the source. Decisions:
- **D1 Rounds inside a band** (the agent's proposal). Round r of band k may count everything known from earlier bands and earlier rounds. Inside the round, views are numbered by the azimuth sweep. The band ends when a round adds fewer than `min_new_cells`. `check_order` stays, and a round counts as a sub-band for check (b).
- **D2 Gate.**
  - The hard gate is known ≥ 0.25 (our number, the L0 threshold, between the 10 % lower bound and the 50 % target).
  - The score multiplies by min(1, known / 0.5), so half-known views win.
  - R4 becomes: min known ≥ 0.25 and median known ≥ 0.5.
- **D3 Trunk by the Atlas step rule.**
  - Trunk candidates include stations stepped ≤ ⅓ of the photo's median depth forward or sideways inside the photo frustum, and turns ≤ ½ FOV.
  - Wide (schedule) FOV comes first. A narrow view enters only if no wide view passes the gate, and there are at most `trunk_narrow` (default 1, max 3) narrow views (R10).
- **D4 Station spacing** r(D) = clamp(b_overlap(D), 0.2·D, 0.6·D).
  - b_overlap = 0.4 · 2D·tan(φ/2) is the Pix4D side spacing.
  - The clamp keeps a neighbour pair's triangulation angle inside Smith 2018's useful 11–45° band. The 0.6 is ours.
  - With φ = 120° the unclamped b is about 1.4 D, which puts neighbours too far apart to share content.
- **D5** Port H10 pruning to the mould planner.

### Decisions S17c (lead, 2026-12-21, after S17b)

S17b no longer starves: 1,457 views grow over 23 bands to coverage 0.72. The pruned plan has 326 views and still fails R5, R7, R8 and R9. The agent's three proposals are accepted, and the lead adds three more.

- **E1 = (a) Pair gain until R ≥ 2.** A cell keeps paying for good parallax partners (11.25–45°, Smith 2018) until its R reaches 2; until now only the first partner paid.
- **E2 = (b) Pruning keeps pairs.** A view is pruned only if dropping it leaves no cell below coverage and no cell below R 2 that had them. Its exclusive contribution counts covered cells plus R ≥ 2 cells.
- **E3 = (c) One 3D Poisson sample across all layers.** It uses 3D distance with radius r(D), so an upper station never stands straight above a ground station closer than r. Vertical stacks at one XY spot (107/108, 105/106, 323/324 in s17b_top.png) must disappear.
- **E4 Generations.**
  - The maintainer reads the order numbers as "generations", and his rule is: close in space ⇒ close in generation, unless they cannot see each other.
  - A 1D order of a 2D front always puts the next ring next to the previous one at the same azimuth. The number gap there equals the ring's size, so per-view numbers cannot satisfy his rule. This is geometry, not a bug.
  - Therefore the unit shown is the **generation** = (band, round), numbered 1, 2, 3… outward. Each generation is a set of views generated together, and its views depend only on earlier generations.
  - Inside a generation, views that see each other (shared cells ≥ 10 %, the Atlas lower bound) go into one Atlas request of at most 12 targets (Atlas: 6–12 targets per request), split by azimuth.
  - Each view carries `gen`, `request` and `order`. The label is "gen·k", for example 5·3.
  - R3 is redefined: mutually visible stations closer than r differ by at most 1 generation. R2's Spearman correlation is computed on generation against geodesic distance.
  - Contract fields: view `gen` and `request`, node `gen` (the first generation of its views), tree `generations` [{gen, band, round, requests: [[view ids]]}].
- **E5 Budget cut.** The cut takes whole generations. The last, partial generation is filled with its best-scoring views that pass the gate, until `max_views` is reached exactly.
- **E6 Higher layers for open ground.**
  - `tiers_up` may go to 5 (heights keep doubling: 1.6, 3.2, 6.4, 12.8, 25.6, 51.2 m above walkable ground). Clearance and the ceiling rule (no station above the scene's top content + r) still apply.
  - The default comes from the L3 rule: sweep `tiers_up` {2, 3, 4, 5} × pruning {80, 40} and take the fewest views that reach coverage 0.5 with R8 and R9 passing. Fall back to the fewest views for 0.5 and record why.
  - The maintainer's web world (65 single-view stations, heights 6–44 m) is the reference that few high views beat many low ones.

### Decisions S17d (lead, 2026-12-21, after S17c)

- **F1 R3 in the spacing rule.** A new station may not stand within r of a mutually visible station from generation ≤ g − 2, where g is the generation it would join. "Later rounds share one generation" is rejected, because a round depends on earlier rounds, and a generation may only depend on earlier generations.
- **F2 Trunk generations.** Each sequential trunk step (the photo, then every gated trunk view) is its own generation 1, 2, … The trunk's views depend on each other, so they cannot share one generation.
- **F3 Sequential pruning.**
  - Repeat until no view qualifies:
    - remove the single view with the smallest exclusive contribution (covered cells plus R ≥ 2 cells it alone holds);
    - recompute the counts of the views it touched.
  - A view whose removal would drop any cell's coverage or R ≥ 2 below what it had is never removed, unless `prune` is set more aggressive.
  - Report the R ≥ 2 cells before and after; the drop must be explained.
- **F4** `normalize_settings` allows `tiers_up` up to 5. Then run the E6 sweep and set the default (S17c E6).
- **F5** Pictures as in S17c step 5.

A calibration lane (branch s17-calib, docs/wip/s17-calibration.md) is measuring the maintainer's own 65 web views in our R checks. Its thresholds may replace R5, R8 and R9 later. Do not change thresholds in this stage.

### Lead notes after S17d (2026-12-21)
- R2 leaves out the trunk phase, the generations of the trunk steps. The trunk grows first by definition (maintainer, msg 3: the photo, then right, left, up, down from about the same place). A stepped trunk station 5.5 m out at band ~3 is the Atlas ⅓-depth rule, not a return.
- Pruning stays lossless for now. R6 (few views) will be judged on the viewer-centric metric from lane s17-calib (M1–M6). Under the old 20 m reach measure, every view owns some cell, so nothing can be pruned. The next planner stage (S18) moves the gain and pruning onto the viewer measure.
- The old R5, R8 and R9 numbers are kept for reference only.

### Decisions S18 (lead, 2026-12-21): plan on the viewer measure, beat the maintainer's 65 on his own scene

Calibration (merged from s17-calib, docs/wip/s17-calibration.md, M1–M6) used his 65 views of the mexica world:
- 62 of them are 144° wide at 1280 px, level, one per station, along the bridge;
- under the v2b viewer measure with the need ×2, they cover 0.703 and reach 0.5 at view 46;
- our b120 covers 0.153, and our 2,620-view uncapped plan covers 0.701.

His views are about 40× more efficient. Causes:
- our objective (cells within 20 m) paid for short low views;
- our FOV schedule tops out at 120°;
- our measure used 480 px.

- **V1 Objective.** The planner's gain and pruning use `viewer_cover.py` targets, not reach cells:
  - viewpoints in the trunk zone (M1), plus the tier layers when `tiers_up` > 0;
  - need ×2, measured at the Atlas output width of 1280 px.
  
  The gain is the covered target weight, plus pair gain until a target has a good pair (11.25–45°). The 20 m reach cells are no longer used for planning. They stay in `check_requirements` as an "old R5" row for reference.
- **V2 FOV.**
  - Candidate FOVs per view are {90, 120, 144}. The trunk keeps the photo FOV and at most `trunk_narrow` narrow views.
  - Default schedule: photo first, then 144 (the maintainer's reference), unless the V5 sweep shows 120 is better.
- **V3 Requirements, new thresholds.**
  - R5: viewer coverage ≥ 0.60 at need ×2.
  - R9: share of viewer targets with a good pair ≥ 0.35.
  - R8 is report-only, measured as the share of up-facing viewer targets covered by a camera above them (the camera-to-target ray descends ≥ 20°), not by camera pitch.
  - R6: on mexica, ours from his frame 0 must reach 0.5 in ≤ 46 views and R5 within ≤ 65 views. On splats-1, report views to 0.5 and 0.6.
- **V4 Pruning** keeps a view only if removing it costs ≥ `prune_min_weight` (default: 0.2 % of the total target weight, ours) of covered or paired target weight. It is sequential, with recompute (F3).
- **V5 Runs and sweep.**
  - mexica, both from his frame 0: `max_views` 65 and uncapped.
  - splats-1: `max_views` 120 and uncapped.
  - FOV schedule sweep {144, 120} × `tiers_up` {0, 2}, on mexica b65 and splats-1 b120.
  - R-tables, plus the table of his 65 vs ours.

### Decisions S18c (lead, 2026-12-21, after S18b)

On mexica, ours at 65 beats his 65 on the exact measure:
- coverage 0.907 against 0.702;
- pairs 0.811 against 0.448;
- 0.5 reached in 12 views against 46.

But four of the maintainer's own rules fail (work/s18/mexica_b65/compare.json):
- R4: 3 views fall under the gate and min known is 0.0;
- R3: 32 pairs, all of them shown in the examples are trunk N0 (gen 1) against ring 1 (gen 4);
- R2: Spearman 0.946;
- R7: 25 visible pairs closer than 0.5 b, min NN/b 0.18.

The viewer planner lost rules that the mould planner had. Decisions:
- **W1 Gate in the viewer planner.** A view enters only if known ≥ 0.25, computed exactly as R4 computes it. A view that sees mostly sky gets known 0 and never enters.
- **W2 Spacing in the viewer planner.**
  - E3 applies: no two mutually visible stations closer than 0.5 · b(D), with the same b as R7.
  - F1 applies: no station within r of a visible station 2+ generations older.
  - Rule out these stations before scoring, not after.
- **W3 Trunk phase is one step for R2 and R3.**
  - The trunk's generations 1..T (the photo, then the trunk steps) count as one phase. The first post-trunk generation is adjacent to it.
  - R2 and R3 compute on the collapsed numbering. The display keeps the real generation numbers.
  - Reason: the maintainer's msg 3 describes the trunk as one burst around the photo.
- **W4 Acceptance on mexica b65 (re-plan).**
  - Every R passes except R8 (report-only).
  - It still beats his 65: 0.5 in ≤ 46 views and R5 ≥ 0.60 within 65.
  - If W2 costs coverage, report how much. Coverage may drop as far as 0.75 and still be acceptable.

### Decision S18d (lead, 2026-12-21, after S18c): R7 evenness calibrated, then splats-1

S18c passes everything on mexica except the R7 CV:
- ours 0.988, his 65 0.608, limit 0.35;
- the cause is isolated stations, for example an upper station at 7.85 b.

A gap is coverage's job (R5); evenness is about heaps. The maintainer rejected heaps: 7/8 next to 37/39, 28 over 31, every node carrying 4 views.

- **X1 Evenness measure.** CV of min(NN/b, 2), computed per layer (ground and each tier, NN within the layer) and weighted by station count. The min-distance clause and ≤ 3 views per station stay as they are.
- **X2 Calibration on references.**
  - Compute X1 on his 65 (mexica, `ref` frames as stations) and on the rejected S16w tree (work/maintainer/tree_s16w_b120/tree.json on the splats-1 grid, read-only).
  - Set `CV_MAX` = round(his value × 1.15, 2) if that limit fails the rejected tree.
  - If no limit passes his 65 and fails the rejected tree, keep only the min-distance and views-per-station clauses, report X1 for reference, and write the numbers in Status.
- **X2 amendment (lead, 2026-12-21, during S18d step 1; replaces X2 above).** The maintainer said his 65 views are
  not a good reference: he does not like the quality of that world. No threshold is calibrated so that his 65 passes.
  - `CV_MAX` stays 0.35 on the X1 measure (per layer, min(NN / b, 2)). Reason, first principles: a Poisson-disk
    sample gives about 0.1-0.2 and uniform random points about 0.52, so 0.35 means "more even than random".
  - X1 of his 65 and of the rejected S16w tree are reported for reference only.
  - If ours fails 0.35 on X1, write the numbers in Status and continue to step 2 anyway.
- **X3 Then splats-1** with the S18c planner:
  - `max_views` 120, plus pictures;
  - uncapped, only if calls remain.

### Decisions S19 (lead, 2026-12-21): the published method for generated worlds, not his 65

**Context.** On 2026-12-21 the maintainer said his own 65-view method is not correct and he dislikes the quality it produces (vault brief). So his 65 views are a baseline to beat, not a reference.

**Sources.** Vault research note 07, `01 - Projects/Shramko Gigasplat/research/07 — генеративные миры, методика ракурсов.md`. It draws on the World Labs skill and docs, CAT3D, SEVA, ViewCrafter, WorldExplorer and the Atlas paper. Read rules П1–П12 there by slices.

**What S18 breaks.** S18 beats his 65 on our own measure, but against the sources it does three things wrong:
- it mixes FOVs (144, 120, 90, 60);
- it puts up to 3 views at one station, which is turning in place and gives no parallax;
- splats-1 b120 has a heap where layers −1, 1, 2 and 3 stack on the same spots, and empty areas near the trunk, in the north-west and in the north.

#### Y1 One FOV for every generated view (П1)
- Default: the photo's horizontal FOV if it lies in 60–110°, otherwise 80°. Setting `fov_deg`.
- Per-view FOV candidates are removed.
- Per-tier override settings (`fov_up`, `fov_down`) stay, defaulting to `fov_deg`.
- `trunk_narrow` stays as a setting, default 0. The maintainer's "1–3 narrow, the rest wide" is superseded by П1, which uses one angle per scene.

#### Y2 One view per station by default (П5)
- Parallax comes from moving sideways between stations, not from turning at one station.
- Settings: `views_per_station_min` 1 and `views_per_station_max` 1, with the max settable up to 3.
- When max > 1, the extra views at a station must differ in yaw by ≥ FOV/2.
- No two stations may share a position across layers. Keep a minimum 3D distance of 0.5·b between any two stations, whichever layer they are on. This removes the stacked heap.

#### Y3 Known-share window (П3)
- A view enters only with known share in [0.30, 0.85].
- Scoring prefers 0.5.
- Above 0.85 is allowed only when the view completes a good pair (11.25–45°) on a surface nearer than the median depth.
- R4 is redefined to match: every view in [0.30, 0.85] (the trunk photo excepted), and median in [0.40, 0.70].

#### Y4 Rounds are requests, anchors first (П6, П7, П10)
- Each round outward is one request of 6–12 views.
- Within a round, take anchors first: farthest-first (maximise the minimum distance to the stations chosen so far, in the round and before) among candidates that pass Y3. Then fill the round by gain.
- No chain: a view's known share is computed against the world as of the previous round only, never against views in its own round.

#### Y5 Look back (П7)
- After the outward rounds, run one closing round.
- For each outermost station cluster, add a view from the far end facing back toward the trunk, when it passes Y3 and adds covered or paired weight.

#### Y6 Measure
- R5, R6 and R9 move to need ×1, the display-limited need of v2b §2.12; the ×2 came from fitting his set.
- Report ×2 alongside for reference.
- Also report the share of covered targets whose best view gives ≥ 8 px/deg at the target. This threshold is provisional; lane Q (branch quality-study) will set it from splat sharpness.

#### Y7 Acceptance, on both scenes
**Scenes:**
- mexica from his frame 0: uncapped, plus a 65-view cap for the comparison;
- splats-1: uncapped, plus b120.

**Rows that must pass:** R1–R4, R7 (X1 ≤ 0.35 plus the 3D minimum distance) and R9.
**Rows reported:** R5, R6 and R8, for us and for his 65 on the same measure.

**Pictures (s18_show), looked at and described one sentence each:**
- no heap;
- no open area within the zone larger than 2·b without a station;
- generations > 1 apart closer than r only behind walls.

**Time:** plan time ≤ 180 s.

#### Y6 amendment (lead, 2026-12-21, from lane Q's findings on mexica; branch quality-study, docs/wip/quality-study.md "## Findings")
- **The quality factor is vppd:** the best view's frame pixels per degree of the viewer's eye at the target. Display
  blur ≈ 25.4 × vppd^−0.8.
- **Off-axis pixel density** is f / cos^0.6 θ, measured, not the pinhole f / cos² θ.
- **Thresholds:** a target counts as covered at detail when vppd ≥ 15 (blur ≤ 3 px); report ≥ 24 (blur ≤ 2 px) as
  well; this replaces the provisional "≥ 8 px/deg".
- **GSD floor:** do not reward GSD finer than 30 mm/px; gaussians stop shrinking at about 85 mm.
- **Pairs:** one second view with ≥ 14° parallax at ≤ 2× the GSD of the best view gives 15–30 %. More views gain
  nothing, so the pair gain stops at R = 2.
- Use the vppd ≥ 15 share in the step 2–4 tables and in the Y8 FOV sweep, next to coverage at need ×1.

#### Y8 Mode `trunk_widen` and the FOV sweep (lead, 2026-12-21, from the maintainer's question)
- **Mode `trunk_widen`.** The first generated view stands at the photo's own position with FOV `fov_deg`. After it,
  the photo is dropped from the known context and from the plan, so every later view uses `fov_deg`. This is his
  workflow: from a 25 mm photo, generate a 120° frame in place, delete the photo, and continue at 120°.
- **Sweep.** After step 4, on both scenes (mexica from his frame 0, and splats-1), run the uncapped plan for `fov_deg`
  in {photo's FOV, 80, 100, 120}. Run 120 also with `trunk_widen` on. One table per scene:
  - views to 0.5 and to 0.6 at need ×1 (and at ×2 for reference);
  - coverage at 65 views (mexica) or 120 views (splats-1);
  - the share of covered targets at ≥ 8 px/deg (by the Y6 amendment: vppd ≥ 15);
  - plan time.
- The question to answer with numbers: does a wider FOV reach the same coverage at the same detail with fewer views,
  or only at coarser detail?
- If calls run short, do the sweep in a follow-up stage, after the step 2–4 results are committed.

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
- [x] P4 E7: API `load_grid`, `plan(grid, settings, photo_pose, state=None)`, `settings_defaults`, `normalize_settings`, `check_up`, `finish_grid`. `scripts/proto/growth_tree.py plan` = `growth_tree_s16.cmd_plan`, a thin CLI: grid from `work/tree/grid.json` (or `--grid`), pose.json W -> corrected `frame_fix @ matrix_to_blender(c2w_world)` with the pose's pitch kept (re-levelled), settings from `<out>/settings.json` + flags; writes tree.json v3 (+ `photo`, `grid`), points.npz (900 k splats, corrected frame) and coverage.npz (covered / known / reach cell indices) to `work/tree_s16/` (default) or `work/tree_s16_<schedule>` (`--fov-schedule 120:*` -> `work/tree_s16_120/`); exit 2 on `UpAxisError`. The S15 planner stays as `plan15` (tests call `gp.cmd_plan` directly). `render` reads v3 (`matrix_from_blender(frame_fix.T @ c2w)`); `growth_tree_s16.py show` draws the three pictures to `<out>/show/`. Real grid format 2 (21.12.2026): `work/tree/grid_bee5cfd01fc6.npz`, build 27.3 s (raster 13.1, dist 7.4, surface 1.5, check_up 0.8, walk 0.4, probes 4.1), peak 2.22 GB; walk: 12,531 seed + 3,873 grown of 37,961 coarse cells, 31,304 after the 8 m fill; probes 1,890; reachable cells 129,912 (old rule 165,219).
- [x] P5 real runs (21.12.2026, grid `grid_bee5cfd01fc6.npz`, log `work/tree/s16b_plans.log`). Trunk (both): photo position (0, 0, 0) is under the ground ("height"); at the photo xy, walk + 1.6 failed clearance; moved 2.00 m sideways to (-1.98, 0.25, 3.81), 3D move 4.31 m, height above the walkable ground 1.60, clearance 0.65. Every node of both plans stands 1.60 m over its walkable ground; minimum clearance 0.63 / 0.57 m.
  - Default (`work/tree_s16/`): 93 nodes, levels 0..32 (1, 2, 2, 2, 3, 3, ... at most 5 per level), 996 views, 376 generated, 620 skipped (619 "nothing new", 1 sky, 0 "no overlap"); trunk 52 views, 39 generated, 13 "nothing new"; coverage 0.261 of 129,912 reachable cells; stop "no valid frontier node adds >= 130 new reachable cells (best 129)"; plan 21.3 s.
  - `120:*` (`work/tree_s16_120/`): 120 nodes, levels 0..48, 1,201 views, 441 generated, 760 skipped ("nothing new" and 4 sky); trunk 11 views, 10 generated; coverage 0.335; stop "node cap 120"; plan 22.1 s.
  - Pictures, checked by eye: `work/tree_s16/show/s16_top.png`, `s16_side.png`, `s16_coverage.png` (and the same under `work/tree_s16_120/show/`). Top: long branching chains, 2–3 m steps, over the centre and a corridor north. Side: the walkable ground follows the terrain and passes under the large object (no climbing); every node's stem is 1.6 m. Coverage: green around the chains, red over the wide terrain around them.
  - Not rendered: the default plan generated 376 views (> 300).
- OPEN, next worker:
  1. Coverage is low (0.26 / 0.34) and the default plan stops at 93 nodes. On flat terrain a camera 1.6 m up covers ground only within about 6 m (75 deg incidence), so a 3 m step adds about 2 x 6 x 3 m = 36 m2 = 100 cells. That is below the 130-cell floor (0.1 % of 129,912). The reachable surface spans the whole 120 x 110 m terrain, which needs several hundred nodes at this rule. Options: (a) add longer steps (5, 8 m) along ring views whose path is free; (b) lower the floor to 0.05 %; (c) raise `max_nodes` / `max_views` for the real scene. Choose one and measure it.
  2. Plan time is 21–22 s at 1,000–1,200 views plus candidate scoring, against the 5 s target for about 300 views (speed test: 1.35 s on 1.7 M voxels). Profile `score` and `validate` (`clearance` uses a 23^3 window per point).
  3. Cosmetics: the level legend in `s16_top.png` overflows past about 43 levels, and the 8 level colours repeat.
- Stage 3 (S16b, planner worker):
  - [x] S16b decisions written into this brief
  - [x] F1-F3 planner: long steps (longest valid step whose sphere overlaps >= min_overlap), one lazy-greedy queue by view over the whole tree, `curve`, `max_views` budget (0 = until no gain, safety cap 1,500), `min_new_cells` 40, far ground (> max_dist) = empty. Trunk: the sphere still closes, but its ring views now also wait for overlap (with min_new_cells a skipped ring view left the next one at overlap 0).
  - [x] F4 speed. Real grid, default settings (uncapped, `max_views` 0), fresh Python without a profiler: 4.2 s, 337 views (log `work/tree/s16c_time_0.log`); `max_views` 120: 1.6 s. Before: 21.6 s (stage 2). What it took, in order of effect: views capped at `max_dist` (rays no longer run 100 m); the queue (sphere estimate -> coarse 16 x 9 rank with a running scale to 48 x 27 -> full 48 x 27 only near the top, cached hit sets, gains recounted against `covered` without marching); batched march calls (per node, plus the next 4 queue entries); one gather per step (occupied <=> dist 0) and a step table (1 voxel where dist >= 2: no occupied 26-neighbour, so nothing is skipped); the longest step's sphere alone first; clearance window capped at clearance_m + 0.25 m; 64 march steps per planner ray (rays still grazing a surface count as no hit). Profiling showed the cost is per march call and per step, not per ray (numpy overhead on ~1-15 k rays).
  - Plate test now pins `min_new_cells` 5 (with 10 the greedy order covered the plate from elsewhere and no node stood over it; the ground rule itself is unchanged).
  - [x] F5 tests, each NEG OK against ba1e066: `test_f1_longest_valid_step_and_overlap_limit` (hall 40 x 12 m: all known -> 10 m; known x < 11 m -> 10 m overlap 0.17 and 8 m 0.34 rejected, 6 m taken at 0.69; a hall plan takes a >= 8 m step), `test_f2_curve_never_decreases_and_budget_respected` (budget = trunk views + 2: stops there, its curve is the start of the uncapped curve), `test_binding_budget_every_view_has_v3_fields` (Blender-lane bug: `max_views` that binds crashed with KeyError 'overlap_frac' at the old tree_plan.py:1371; now every view carries every v3 field). The room tests pin `min_new_cells` 10 (the 40 floor is sized for 130 k cells; the room has 1,260). 14 pass, 4.7 s.
  - [x] Memory (Blender lane, target <= 0.8 GB added by `load_grid` + one `plan()`): `Grid` no longer keeps the bool occupancy (occupied <=> dist 0; `Grid.occ` is an on-demand property for build-time code), `load_grid` does not unpack it. Fresh Python on the real grid (Windows peak working set / peak private bytes over the after-import baseline): before 0.542 / 0.577 GB, after 0.299 / 0.333 GB (uncapped) and 0.278 / 0.314 GB (`max_views` 100); same plan (325 views, coverage 0.3656). Logs `work/tree/s16c_mem_before.log`, `s16c_mem_after_0.log`, `s16c_mem_after_100.log`.
  - [x] Real runs (4), pictures, curve chart (log `work/tree/s16c_runs.log`; old `settings.json` of stage 2 deleted first, it pinned step 1-3 m)

    | run | out | nodes | generated | coverage | stop | plan |
    |---|---|---|---|---|---|---|
    | default, max_views 0 | `work/tree_s16` | 130 | 337 | 0.3812 | no view adds >= 40 new cells (0 wait) | 4.0 s |
    | `120:*`, max_views 0 | `work/tree_s16_120` | 121 | 308 | 0.3588 | same | 3.5 s |
    | default, max_views 120 | `work/tree_s16_b120` | 53 | 120 | 0.2024 | view budget 120 | 1.5 s |
    | `120:*`, max_views 120 | `work/tree_s16_120_b120` | 58 | 120 | 0.2088 | view budget 120 | 1.5 s |

    Coverage at 40 / 80 / 120 views: default 0.068 / 0.148 / 0.202, `120:*` 0.080 / 0.156 / 0.209 (b120 curves equal the
    uncapped ones up to 120). Mean branch step 5.8-6.4 m (stage 2: 2 m); b120 default steps 2 m x5, 4 x10, 6 x18,
    8 x8, 10 x11. Stage 2 for comparison (same 129,912 reachable cells): default needed 376 views for 0.261, now 174; `120:*`
    needed 441 views for 0.335, now 256. Pictures: `work/tree_s16_b120/show/`,
    `work/tree_s16_120_b120/show/` (s16_top, s16_side, s16_coverage), chart `work/tree_s16/show/s16_curve.png`
    (credits axis at 40 per view, budget line at 120). Looked at all seven: nodes stand 1.6 m over their ground,
    branches run along the walkable valley, green coverage follows the tree, the far terrain stays red (beyond 20 m
    of any walkable node). The curve is near linear to ~150 views (~0.0017 per view), then flattens; `120:*` leads by
    0.01 up to 120 views and ends lower (fewer nodes: wider views make the overlap rule pass less often for children).
    The legend now caps at 30 levels and lists branch-step counts.
  - [x] Render of the default b120 plan (detached, log `work/tree_s16_b120/render.log`): 120 views of 480 x 270 in
    `work/tree_s16_b120/views/`, mean 5.3 s, max 16.6 s per view, 638 s in all; `render_log.json` written; memguard
    exit 0, peak committed 2.80 GB of the 3 GB limit (the PLY render, not the planner). The rendered pictures were
    not looked at one by one.
  - Plan time before (stage-2 code, real grid, default, cProfile): 21.63 s, 4.38 M rays, `march` 14.1 s, `clearance` 2.0 s (log `work/tree/s16c_prof_before.log`).
- Stage 4 (planner worker): uncapped coverage stops at 0.38. Steps: diagnose, fix by the evidence, keep limits, real runs.
  - [x] 1 Diagnosis. `scripts/proto/s16_reach_diag.py` (log `work/tree_s16/diag/diag20.log`, `diag/reasons.json`, picture
    `work/tree_s16/show/s16_reasons.png`, looked at). Same plan as stage 3 (130 nodes, 337 views, 0.3812; 80,389 of
    129,912 reachable cells uncovered). Positions = probe lattice of `build_reach` (2,821 at 1.6 m over the walk map;
    1,861 valid by E2, 929 fail clearance, 31 enclosed) + the 130 nodes + 189 candidate children. Shares of the
    uncovered cells (of all reachable in brackets), first failing reason:

    | reason | share |
    |---|---|
    | a no valid position sees it within 20 m | 0.015 (0.009) |
    | b seen only at incidence >= 75 deg | 0.001 (0.001) |
    | c only a rejected view sees it | 0.140 (0.087): min_new 8,401 cells, min_new_cells 1,804, sky 51, min_overlap 0, "passes now" 1,025 |
    | d1 a valid probe <= 10 m from a node with a free path sees it | 0.079 (0.049) |
    | d2 <= 10 m from a node, every path blocked, not joined by the lattice | 0.161 (0.100) |
    | d3 > 10 m from every node, joined to the tree by free 2 m lattice moves | 0.473 (0.292) |
    | d4 island: no free lattice path to the tree | 0.111 (0.069) |
    | e1 seen only past the 64-step march cap | 0.005 (0.003) |
    | e2 a node sees it, no view ray does | 0.015 (0.009) |

    Verdict: (d) growth topology dominates (0.82 of the uncovered); the metric's (a)/(b) are 0.016. The picture: the
    tree covers the central valley; the whole west / north-west terrain is d3 (pink), the north-east (raised, cells
    z 5-10 m) is d2 / d4. Growth stalls because children go only straight along generated ring views (frontier
    nodes' ring views toward new ground are "nothing new" within 20 m: no child that way) and long steps fail
    clearance (step 6 / 8 / 10 m: clearance 80 / 105 / 107 of the trials, gap 49-51, path blocked 9-30, overlap
    4-40); 44 spawns failed "sphere below need" (130 cells), 27 "no usable step".
  - [~] 2 Fix (in progress; default behaviour unchanged: `jump_m` 0). Done and committed:
    - Grid format 3 (`GRID_FORMAT` 3, param `pair_range` 40): `build_reach` keeps the probe lattice (`Grid.lat`: pos, ij,
      and every (probe, surface cell, nearest distance as float16) seen at incidence < 75 deg up to 40 m; real grid
      844,626 pairs, `lattice_pairs` in `work/tree/grid.json`). `save_grid` / `load_grid` carry it. `grid`
      upgrades a cached grid of the same PLY without re-rasterising: `work/tree/grid_e3841e927e63.npz`, 6.0 s, peak
      1.04 GB; grid reach now 129,951 cells (was 129,912: the 40 m march).
    - `_Planner.setup_lattice` (only when `jump_m` > 0): lattice at cam_height over the walk map, E2-valid points,
      free 8-neighbour moves, components; counted cells = those a valid lattice point sees within max_dist
      (`reach_valid`; also reports `reach_joined` for the trunk's component). `spawn_jumps`: per 45 deg sector the
      farthest lattice point within `jump_m` of path (Dijkstra) that keeps min_node_gap x its distance from nodes
      and candidates and whose sphere overlaps >= min_overlap; node gets `jump` and `path` (polyline of free moves).
      tree.json adds `coverage_grid_reach`, `reachable_cells`, `lattice`, node `jump` / `path`, summary
      `jumps_spawned`, `jump_nodes`, `reachable_cells_grid`. Test `test_room_nodes_free_and_through_door` checks a
      jump's path segments instead of the straight segment. 14 tests pass (4.5 s).
    - Real runs (log `work/tree/s16d_g2.log`): default (`--jump-m 0`, `work/tree_s16`): 127 nodes, 336 generated,
      coverage 0.3789, plan 4.66 s. Jumps (`--jump-m 12`, `work/tree_s16_j12`): 207 nodes (155 jumps), 328
      generated, coverage 0.3918 of 127,684 valid-lattice cells (0.385 of the grid's), plan 10.0 s. Lattice: 1,890
      points, 1,831 valid, 5,865 free moves, 13 components; the trunk's holds only 1,112 points (`reach_joined`
      64,958). A first version counted only the trunk's component: 0.7567 of 64,958 = the same 0.378 of the grid.
    - So: (a)/(b) are small (valid-lattice cells 127,684 = 0.983 of the grid reach); jumps are spawned and realised
      but do NOT raise coverage. Left for the next worker, in this order:
      1. Run `s16_reach_diag.py --out work/tree_s16_j12` (reads its settings.json, jump_m 12) and see which class
         the west / north-west cells move to. Suspects: (i) `cand_pos` keeps dropped candidates, so the gap rule
         blocks frontier lattice points for good; (ii) at the frontier the sphere overlap >= 0.4 lets only short
         jumps pass; (iii) frontier views fail `min_new` (c was min_new-dominated: 8,401 cells; 5 % of 1,296 rays
         = 65 new rays); (iv) `need` (sphere >= 130 cells).
      2. Fix by that evidence; then plan time (10 s with jumps: 2,148 views over 207 nodes; limit 5 s): march only
         frontier jump candidates, cap jumps per node, drop the 3-try loop.
      3. Tests with negative controls for the jump rule and the valid-lattice coverage; then coverage at max_dist
         20 and 40 m (the pairs already go to 40 m), views / credits for 0.5 / 0.8 / 0.9 (default and `120:*`), and
         step 4 (four real runs, pictures, curve; render b120 only if its node set changed).
  - [ ] 3 Limits (time <= 5 s, memory <= 0.8 GB added, contract v3, tests) for the final defaults
  - [ ] 4 Real runs and pictures
- Stage 5 restart (S16d, planner worker): the wave replaces the greedy order; stage-4 items 2-4 above are superseded.
  - [x] 1 H1 + H6. `gigasplat/plan/tree_order.py`: `geo_field(grid, src, S)` (coverage cells 0.6 m, camera band
    walk .. walk + cam_height + tiers_up x tier_dz_up + 1 m; a cell is free when none of its voxels is occupied; 26
    moves, Euclidean weights, no corner cutting, so gaps >= 7 voxels = 1.05 m pass; label-correcting Dijkstra),
    `GeoField.at(P)`, `check_order(tree, grid)` (a)-(e), `spearman`, `los_free`, `OrderError`. CLI
    `growth_tree_s16.py order --out DIR` -> `DIR/order_check.json`. Real grid: field 0.37 s cells + 0.23 s Dijkstra,
    202 x 187 x 27 band, 197,513 free cells, 196,612 reached, max 200.8 m; peak committed 0.78 GB (with the grid).
    - Decision (c): "within max_dist" cannot hold for any wave on open ground (two nodes 16 m apart on one line of
      sight are 4 rings apart). Geometry guarantees |ring diff| <= 1 only for nodes closer than one ring width, so (c)
      checks visible pairs closer than `ring_m`; the planner enforces it at placement.
    - NEGATIVE CONTROL on real data, old `work/tree_s16_b120` (S16c greedy, 53 nodes, 120 views; rings from the field,
      `ring_m` 4; log `work/tree/s16e_order_old.log`): FAILS. (a) 22 nodes with split views; (b) 73 views come after a
      higher ring started, 12 of 14 adjacent ring pairs overlap; (c) 0 of 9 visible close pairs > 1 ring apart, but the
      worst order gap is 70: N17 (view 46) and N51 (view 116) stand 2.0 m apart and see each other (the maintainer's
      "113 next to 27"); (d) 9 children nearer the trunk than their parents; (e) Spearman 0.643 < 0.9.
  - [x] 2 H2-H4 + H7 wave planner, default (`growth` "wave"; "greedy" keeps S16b/c for comparison and its tests).
    `gigasplat/plan/tree_wave.py` `WavePlanner(_Planner)`; `plan` dispatches, runs `check_order` and raises
    `OrderError` when (a)-(d) fail (wave only); the CLI `plan` exits 3 on it and prints rings / tiers / check.
    - Candidates: xy lattice `cand_step` (0 = min(ring_m, node_gap) / 2) x tiers; tier 0 at walk + cam_height, up
      at + k x tier_dz_up, down at - k x tier_dz_down only if the segment down from tier 0 is free (never in the
      ground); free if distance field >= ceil(clearance / vox); ground below >= height_range[0]; walk NaN columns
      within 4 m of walkable ground take the field's filled walk (over drops). geo: field (down tiers: tier-0 value
      + the drop). ring = max(1, floor(geo / ring_m)).
    - Ring k: same-tier gap `node_gap` / density vs all nodes; (c) guard (no visible node of ring <= k-2 closer than
      ring_m); parent = node of ring <= k-1 within max_dist, geo(child) >= geo(parent) + ring_m / 2, a generated
      view's frustum contains the point and the line of sight is free (highest ring first, then nearest; 6 tries);
      then greedy spacing (closest to the ring's middle first), exact clearance + open_share; sweep by azimuth from
      the photo heading; views coarse 16x9, then full 48x27 in batches of 8 nodes; a node is placed when a view
      passes (sky / nothing new, `min_new_cells` / density for tiers != 0) and one passing view overlaps >=
      min_overlap (the anchor); its views go outward-first. New cells count over every surface cell (up tiers get
      credit for tops), `coverage_total` stays against `Grid.reach`. Stop: budget (records the cut ring and
      azimuth), node cap, target, or empty rings spanning max_dist (decision: a ring over already-seen plain adds
      nothing while the rings behind it may; the brief's "stop at the first empty ring" stopped a test scene at 6 m).
      NOT done: H2's local shrinking of ring_m for overlap.
    - H7: `trunk_layout`: photo view + `trunk_narrow` - 1 narrow (NR1, NL1, NR2), then `W*` views of
      `sphere_views(trunk_fill_fov)`; `fov_h_deg` already per view; the Blender lane reads it per view
      (`growth-tree-blend/scripts/proto/growth_tree_blend.py` lines 256 and 300). Room: trunk generates 1 narrow +
      wide views (count in the real re-run, not yet measured on the real grid).
    - Contract: node `tier`, `ring`, `geo_dist`; view `ring`, `tier`, `geo_dist`; tree `wave` (rings, ring_stats,
      nodes / placed per tier, gap_m, cut, field, coverage_surface) and `order_check`; settings growth, ring_m,
      node_gap, cand_step, tiers_up/down, tier_dz_up/down, tier_density_up/down, trunk_narrow, trunk_fill_fov.
      `check_up(..., tiers=)`: down tiers and nodes over NaN walk stand over the ground below.
    - Tests `tests/test_tree_wave_s16d.py`: door (rings through the door, geo behind the wall > straight line, far
      rings only without sight), check_order corruptions (a)-(d), pillar top seen by an up-tier view, density 1.0
      gap = tier 0 and placed up >= 0.6 x ground, H7 default, H7 trunk_narrow 3. NEG OK: all 6 fail with
      tree_plan.py of fd84766 (log `work/tree/s16e_neg.log`). OPEN, strict xfail: the cliff test (no down-tier node
      over the trench; diagnose with a scratch script printing tier -1 candidates, their rings and view rules).
      Old tests updated: `ROOM_S`, the plate test and the F1 hall plan pin `growth: "greedy"` (they encode F1 steps,
      F2 budget prefix and greedy door paths). 20 pass, 1 xfail, 8.4 s.
  - [~] 3 Real runs. One try BEFORE H7 (log `work/tree/s16e_b120_try1.log`, the tree in `work/tree_s16_b120/`
    is from that code; the old greedy tree is kept as `tree_s16c_greedy.json`): plan 1.74 s, peak committed 1.02 GB
    (grid included), 33 nodes (tier 0: 24, up: 8, down: 1), 3 rings, 120 views (trunk 16), coverage 0.0935, cut
    ring 3 at 295 deg; check_order ok, Spearman 0.931, max first-order gap of close visible nodes 40 (old 70).
    LEFT, in order: (1) re-run the three plans with H7 (`plan --out work/tree_s16`, `--out work/tree_s16_b120`,
    `--fov-schedule 120:* --out work/tree_s16_120_b120 --max-views 120`), uncapped plan time and memory
    (`s16c_mem_*` method); (2) pictures: top view numbers coloured by order, side view with tiers (bridge drop,
    skull tops), curve chart (`growth_tree_s16.py curve`), look at each; (3) render b120 detached with a log.
  - [~] 4 H8-H10 (food placement, views per node min/max, retraction), each with a maze test and negative control.
- Stage 6 (S16d planner worker, H8-H10, H2 shrink, cliff):
  - [x] 1 Code (`tree_wave.py`; settings `node_views_min` 1, `node_views_max` 4, `prune` on, `prune_min_cells` 0 = 2 x
    `min_new_cells`, `ring_shrink` on). H8: admissible candidates of a ring (parent, gap, (c) guard, then exact
    clearance + open share) are scored by food = the new surface their sphere would see (256 rays to max_dist, area
    estimate, cast once per candidate and recounted against `covered`); lazy greedy by food minus the cells claimed by
    the nodes picked before in the ring, under the same-tier gap; below `min_new_cells` / density = low. Relay: a low
    candidate from which the candidate lattice (8 xy neighbours x adjacent tiers, geo increasing, free segment, rings
    >= k, up to 2 x max_dist beyond) runs through orphans (no node or picked node sees them within max_dist) to a
    later-ring candidate with food >= its need; one forward view toward the next candidate of that chain, generated
    unless sky. H9: views by the most new cells (marginal) up to the max; if no pick reaches min_overlap the weakest
    is swapped for the anchor; the rest get reason "node max views"; fewer passing views than the min = "few views".
    H2: a node failing "no overlap" retries at 0.75 / 0.5 of its step from the parent (tier >= 0, on its tier
    surface, geo >= parent + ring_m / 2, all placement rules); ring label stays k; node field `shrink`. H10
    (`prune_order`, decision on (ii)): a drop is refused when a later kept view whose overlap was >= min_overlap would
    fall below it (views already below are not protected, else nothing could ever be dropped), or when it is the
    last kept view of an earlier ring that sees a kept node (frustum + line of sight; the node's stand in seen space);
    nodes with no kept views move to `wave.pruned_nodes` (their views stay in `views`, skip_reason "pruned",
    `pruned_from` = old order); kept nodes whose parent or via view was dropped take the kept seer of the highest
    ring as parent; orders, coverage and curve are recomputed; `wave.prune` holds views / nodes / coverage before
    and after. Contract note: `views` may name a node that is only in `wave.pruned_nodes` (generated views never do).
    Wave tests pin `target_coverage` 1.0 (food placement reaches 0.95 in the west room through the door).
  - [~] 2 Tests. Done, `tests/test_tree_wave_s16f.py` (4 tests, NEG OK: all 4 fail with tree_wave.py + tree_plan.py of
    7792d3e): H10 a fully redundant view is pruned; H10 a view carrying a later view's overlap is kept (and goes when
    that overlap is already below min_overlap); H10 plan: orders 1..n, pruned views "pruned" with no order, curve
    ends at coverage_total, check_order ok, no node loses its seer; H9 max 2 binds and min 3 holds (prune off).
    H9 fix: picks are re-checked in the H3 outward order (a pick that no longer passes is dropped; fewer than the
    min = "few views"). `test_tier_density_one_gives_ground_spacing` now compares the up tier at density 0.5 with the
    up tier at 1.0 (food placement changes the ground count between the runs). 24 pass + 1 xfail (s16d, s16f,
    tree_plan_s16), ~8 s.
    LEFT: H8 maze test (dead-end corridor without food gets no nodes; a corridor to a room keeps its relay) and the
    H2 shrink test. Scene notes for the next worker: corridor walls ARE food (unseen surface), so a straight corridor
    never needs a relay (the parent may be up to max_dist back, and the far walls feed the next node). A relay is only
    needed where the corner candidate's own food is below the need and the food lies past a second bend: e.g. room A
    -> leg 1 east (seen from room A) -> a short leg 2 north (<= 3 m, wall food < need) -> leg 3 east -> room B;
    the dead-end corridor straight and short enough that room A sees all of it (`max_incidence` 89 in the test so
    grazing walls count, `min_new_cells` ~60-80, corridors 3 m wide or the 0.6 open share rejects them). Print a
    scene checklist first (validity of corridor candidates, food per candidate, orphans) before writing asserts.
    Shrink test idea: room with `min_overlap` 0.7, `ring_shrink` True vs False; assert shrunk nodes exist
    (`wave.shrunk`), their anchor overlap >= 0.7, check_order ok, and more nodes or coverage than with False.
  - [ ] 3 Cliff (diagnosis: tier -1 candidates exist, 33, all over the trench at -1.3 m, rings 8-10; the wave stopped
    at "target coverage 0.95" in ring 7 before reaching them; tier-0 nodes over the trench see the trench walls at
    ~62 deg, so even with target 1.0 the down tier may have little food. Try: test pins target 1.0; if no tier -1
    node, add 1 m lips at the rim (z 0, x 15-16 and 18-19) so the walls under them are hidden from above; then
    remove the xfail)
  - [x] 4 b120 real try (stage-6 code before the H9 re-check fix; `work/tree_s16f_try/tree.json`, log
    `work/tree/s16f_b120.log`, memguard peak 1.02 GB, exit 0): plan 1.42 s; stop "view budget 120: ring 4 cut at
    azimuth 19 deg (node N37)". Before pruning 120 views, 38 nodes, coverage 0.109 (stage-5 wave 0.0935, greedy
    0.202); after pruning 47 views, 23 nodes (11 re-parented, none lost its seer), coverage 0.0858. Kept per tier:
    views {0: 31, 1: 15, -1: 1}, nodes {0: 16, 1: 6, -1: 1}; per ring: views {0: 4, 1: 15, 2: 3, 3: 24, 4: 1},
    nodes {0: 1, 1: 7, 2: 2, 3: 12, 4: 1}; pruned per ring {0: 4, 1: 13, 2: 31, 3: 23, 4: 2}. Trunk generated 8, kept
    4 (1 narrow, 3 wide). Relays 0, shrunk 0, food spheres cast 136. check_order ok (a)-(d); Spearman 0.880 < 0.9
    ((e) reported only). Gain per kept view by ring: 0.0018 / 0.0020 / 0.0013 / 0.0018 / 0.0014.
    Diagnosis: per kept view the wave is now at greedy's rate (0.0858 / 47 = 0.0018 vs 0.202 / 120 = 0.0017), so the
    view rule is no longer the loss; the budget is. Before pruning, 73 of the 120 views each added < 80 unique cells
    (61 %; ring 2 alone 31 of 34). The wave must generate every ring fully, in all directions at once, so 120 views
    end in ring 4 (a disc of ~16 m geodesic radius, plus 20 m sight) of a 120 x 110 m scene, and neighbouring nodes of
    one ring see the same ground; the greedy order spent the same budget along the valley with 6 m steps. The tiers
    are not the cause (up tier 15 of 47 kept views, down 1). Not changed: the order rules (H3, H6) are the
    maintainer's. To use the budget, the wave would need to refill after pruning (plan again with the pruned budget
    freed) or a sparser ring (ring_m / node_gap 8 m); both are his call.
- Stage 7 (S16e planner worker, K1-K3, stage-6 tests, final plans):
  - [x] 1 K1 budget after pruning (`tree_wave.py`): the wave grows with only the safety cap (1,500); `prune()` (run
    when `prune` is on or `max_views` > 0) prunes, then cuts the kept views beyond `max_views` from the end of the
    wave order (reason "budget", `budget_from` = old order; nodes left without views go to `wave.pruned_nodes`).
    `wave.budget`: `max_views`, `views_grown`, `views_kept_before_budget`, `views_cut_by_budget`, `rings_cut_whole`,
    `cut` (ring, azimuth, node, partial). Views carry `grown_order` (order while growing). Stop reason names the
    budget, the whole rings cut, the cut azimuth and the wave's own stop. Tests `tests/test_tree_wave_s16g.py` (2):
    the capped plan's views are exactly the uncapped plan's first B, every ring before the last kept one complete,
    check_order ok; n_generated == B with pruned views inside the kept span. NEG OK against 224f467. s16d + s16f +
    s16g + tree_plan_s16: 26 pass, 1 xfail, 9.1 s.
  - [~] 2 Stage-6 tests.
    - [x] Cliff: target 1.0 (WROOM) alone still gave no tier -1 node; with 1 m rim lips (`cliff_points(lips=True)`,
      z 0, x 15-16 and 18-19) one tier -1 node N11 at (16.5, 4.5, -1.3), ground -3.95, clearance 1.31, ring 8. xfail
      removed. NEG OK against fd84766 (pre-wave tree_plan.py; the stage-7 planner change does not touch the uncapped
      plan, so 224f467 is no control for it).
    - [ ] H2 shrink. Finding (scratch scan, room, ring_m 2 / 3 / 4 x min_overlap 0.5-0.8, shrink on vs off):
      identical plans, 0 nodes shrunk; "no overlap" dropped a node once (ring 4, 0.8) and the shrink did not rescue it.
      In the room every node has a view looking back, so the anchor rule never binds. Needs a scene where a child
      sees mostly new space (a door into a large second room, ring_m >= 4, min_overlap 0.8) - print drops first.
    - [ ] H8 relay maze. Scratch maze (room A -> leg 1 east -> leg 2 north 3 m -> leg 3 east -> room B, dead end
      north of room A; walls 3 m, corridors 3 m) is in the stage-7 worker's scratch only, not run (time). The scene
      notes under stage 6 still hold.
  - [x] 3 K2 sweep (`scripts/proto/s16g_sweep.py`, log `work/tree/s16g_sweep.log`, rows + curves
    `work/tree/s16g_sweep.json`; memguard peak 0.90 GB, 12 s for all four; uncapped, stage-7 code):

    | ring_m = node_gap | grown | kept | nodes | coverage | views 0.5 / 0.8 / 0.9 | views 0.1 / 0.2 / 0.25 | cov at 120 | plan s | check (a)-(d) | Spearman |
    |---|---|---|---|---|---|---|---|---|---|---|
    | 4 | 641 | 264 | 149 | 0.3402 | - / - / - | 56 / 130 / 179 | 0.192 | 5.22 | ok | 0.9943 |
    | 6 | 434 | 230 | 102 | 0.3173 | - / - / - | 62 / 129 / 171 | 0.186 | 2.70 | ok | 0.9874 |
    | 8 | 280 | 182 | 65 | 0.2945 | - / - / - | 52 / 118 / 152 | 0.205 | 1.78 | ok | 0.9771 |
    | 10 | 192 | 153 | 49 | 0.2778 | - / - / - | 44 / 98 / 134 | 0.231 | 1.38 | ok | 0.9581 |

    No value reaches 0.5 (the wave stops when empty rings span max_dist 20 m: "rings 7..8 added no view" at 10 m,
    "18..22" at 4 m). Decision: the K2 rule applied at the highest level all four reach (0.25): 10 m (134 views; it
    also needs the fewest for 0.1 and 0.2 and has the most coverage at 120 views). `settings_defaults()` ring_m =
    node_gap = 10. Trade-off: uncapped it ends lowest (0.278 vs 0.340). 10 m is the edge of the swept set and the
    trend is monotone; 12 / 14 m were not measured. Plan time: 5.22 s at 4 m (0.22 s over the target; the wave grows
    641 views), 1.38 s at 10 m. K3: Spearman 0.958 at 10 m (>= 0.85, nothing to trace).
  - [~] 4 Final plans with the 10 m default (stale `settings.json` of the three folders deleted first; log
    `work/tree/s16g_final.log`, memguard peak 1.02 GB each, all exit 0):

    | out | nodes per tier 0 / 1 / -1 | views per tier 0 / 1 / -1 | trunk views (narrow + wide) | grown / kept before budget / cut / kept | coverage | 0.5 / 0.8 / 0.9 | check_order | Spearman | plan s |
    |---|---|---|---|---|---|---|---|---|---|
    | `work/tree_s16` | 34 / 13 / 2 | 104 / 44 / 5 | 3 (1 + 2) | 192 / 153 / 0 / 153 | 0.2778 | - | ok | 0.9581 | 1.91 |
    | `work/tree_s16_b120` | 26 / 10 / 1 | 81 / 38 / 1 | 3 (1 + 2) | 192 / 153 / 33 / 120 | 0.2312 | - | ok | 0.9300 | 1.83 |
    | `work/tree_s16_120_b120` | 25 / 9 / 1 | 83 / 35 / 2 | 6 (1 + 5) | 199 / 160 / 40 / 120 | 0.2191 | - | ok | 0.9462 | 1.68 |

    b120 cuts: default ring 4 at azimuth 330 deg (node N37), `120:*` ring 4 at 213 deg (N35); 8 rings grown.
    Stage-6 b120 (budget before pruning) for comparison: 47 kept views, coverage 0.0858.
    LEFT, in order: (1) pictures into each `show/`: `growth_tree_s16.py show` draws level colours, NOT order numbers,
    and its side view has no tiers - a drawing change is needed (top: numbers coloured by order, blue first, red
    last; side: tiers, the drop past the bridge, skull tops), then `growth_tree_s16.py curve` for the curve; look at
    each; (2) render the b120 views detached, log `work/tree_s16_b120/render.log` (the old `views/` and
    `render_log.json` there are from the S16c greedy plan: move them aside first); (3) the H2 shrink and H8 maze
    tests of step 2.
- Stage 8 (S16h planner worker: why the uncapped wave stops at 0.28, fix inside H1-H6):
  - [x] 1 Classification. `scripts/proto/s16h_wave_diag.py` (`DiagWave` records every ring candidate's fate; lattice =
    `grid.lat`, E2-validated; `--set key=value` overrides settings). Default uncapped plan (stage-7 code, ring_m 10;
    log `work/tree_s16h/diag0.log`, `diag/reasons.json`): 49 nodes, 153 kept views, coverage 0.2778 of 129,951
    reachable cells, 0.2813 of 127,824 lattice-visible (valid lattice point within 20 m); stop "rings 7..8 added no
    view". First failing reason, share of the uncovered (of reachable):

    | class | share |
    |---|---|
    | w1 no valid lattice point sees it | 0.021 (0.015) |
    | w2 seeing points outside the geodesic field | 0.000 |
    | w3 wave stopped before that ring | 0.429 (0.310) |
    | w4 no parent (G1: no earlier view saw the spot) | 0.031 (0.022) |
    | w5 node placed, views miss / node views failed / low food | 0.026 + 0.004 + 0 = 0.030 (0.022) |
    | w6 pruned (H10) | 0.019 (0.014) |
    | w7 other: no candidate of rings <= 8 sees it 0.377, gap to an older node 0.059, gap in ring 0.033 | 0.469 (0.338) |

    Root cause of w3 + "no candidate" (0.81 of the uncovered): `build_candidates` required an occupied voxel in the
    exact 0.15 m column under each candidate (`ground_below`); on the sparse far terrain that column is mostly empty
    although the walkable ground (0.6 m cells) is there: 640 of the 672 valid lattice spots beyond ring 6 failed it,
    so rings 7-8 had 1 and 0 candidates and the wave ended (scratch check, log `work/tree_s16h/candcheck.log`).
    Pictures (looked at): `work/tree_s16h/show/s16h_reasons.png` (pink w3 west / north-west, dark red "no candidate"
    north-east and south-west), `work/tree_s16h/show/s16h_order_top.png` (numbers by first view order, blue first ...
    red last: the wave runs outward from the trunk, rings in order).
  - [~] 2 Fix. Done: candidates over the walk map take the walkable ground when the exact column under them is empty
    (`build_candidates`, tier >= 0, not over filled walk; the same in `shrink`); check_up already uses the walk map.
    Measured with the fix (uncapped, `--set max_nodes=1500`; logs `work/tree_s16h/diag_yr*.log`, `diag_z*.log`):

    | ring_m = node_gap | prune_min_cells | kept views | coverage reach / lattice-visible | plan s | main uncovered |
    |---|---|---|---|---|---|
    | 10 | 80 (default) | 152 | 0.275 / 0.279 | 1.9 | w3 0.31, "no candidate" 0.17, w4 0.11 (of reachable) |
    | 8 | 80 | 210 | 0.326 / 0.329 | 2.8 | w3 0.28, no candidate 0.14, w4 0.12 |
    | 6 | 80 | 252 | 0.347 / 0.348 | 4.2 | w3 0.28, w4 0.14, no candidate 0.09 |
    | 4 | 80 | 417 | 0.567 / 0.569 | 9.5 | w6 0.160, w4 0.150 (NE plateau), w5 0.05 |
    | 4 | 40 | 591 | 0.660 / 0.662 | 9.5 | w4 0.150, w6 0.067 |
    | 4 | 20 | 768 | 0.704 / 0.707 | 9.9 | w4 0.150, w6 0.022 |

    At 4 m the wave now covers the whole scene except the raised north-east plateau next to the trunk (w4: 14,895 of
    16,903 parentless candidates there see no node within 20 m; the tier-0 lattice cannot step onto it, stage 4 d2/d4)
    and what pruning drops. `max_nodes` 400 (safety cap, counts grown nodes) binds at 4 m (stop "node cap 400" at ring
    46); the runs above lift it to 1500. Tried and reverted: a parentless candidate waiting for the next ring
    (`ring_wait`): +0.003 at 10 m, 0.000 at 4 m. Up tier at 10 m: `tier_density_up` 1.0 -> 0.339, + `tiers_up` 2 ->
    0.362 (vs 0.275).
    - [x] Test `tests/test_tree_wave_s16h.py::test_candidates_stand_on_the_walk_map_over_empty_voxel_columns` (hall,
      floor voxels emptied in every tier-0 candidate column, walk map kept: the same candidates and nodes > 1). NEG OK
      against f8b286c (tree_wave.py). s16d + s16f + s16g + tree_plan_s16: 27 pass, 9.8 s.
    LEFT, in order (the diag runs in ~5-10 s: `PYTHONPATH=<worktree> python -m gigasplat.memguard --limit-gb 3
    --min-free-gb 2 -- python -X utf8 scripts/proto/s16h_wave_diag.py --out work/tree_s16h --tag T --set k=v ...`):
    (b) the NE plateau: try up-tier parents (tier_density_up 1.0
    and tiers_up 2 at 4 m with max_nodes 1500) and a parent rule that accepts a view ray passing within cand_step of
    the spot; (c) choose prune_min_cells (views for 0.5 / 0.8 decide); (d) `max_nodes` default 1500; (e) plan time 9.5 s
    at 4 m (target 5 s: profile, food spheres of 4,036 candidates and 53 rings); (f) steps 3-4 of the stage-8 brief
    (sweep 4-14 m, K2 default, plans into work/tree_s16h, _b120, _120_b120, curve, check_order).
- Stage 9 (S16f planner worker, L1-L4):
  - [x] 1 L2: `settings_defaults()` `max_nodes` 1500 (was 400).
  - [x] 2 L1. No code change was needed. `WavePlanner.parents` has had no tier filter since stage 5: any node of
    ring <= k-1 within max_dist whose generated view sees the spot with free sight can be the parent. So up-tier nodes
    already parent both ground-tier and up-tier nodes.
    - Test `tests/test_tree_wave_s16i.py::test_ground_node_on_the_plateau_grows_from_an_upper_tier_node`, 1.4 s.
      Scene: a 2 m plateau, walkable by a side ramp, with a 1.6 m lip on its edge; 5 m poles keep the grid too low
      for the up tier over the plateau. A tier-0 node stands on the plateau where no low-floor ground node sees it,
      its parent is tier 1, and check_order is ok.
    - Negative control: no git ref lacks L1 (fd84766 has no tiers at all). So I made a local, unpushed mutation commit
      85e4687 that adds one line to `parents()` allowing ground-tier parents only: NEG OK.
    - Real 4 m run (`ring_m` = `node_gap` 4, `max_nodes` 1500): the plateau share (w4) is 0.150 of the reachable cells
      before and after (19,495 cells). The plan is the same: 249 nodes, 417 kept views, coverage 0.5665. Logs:
      `work/tree_s16h/diag_yr4.log`, `plateau_probe.log`, `plateau_probe2.log`, `plateau_probe3.log`.
    - Why L1 does not move it: the NE region is not a raised plateau. Its walk height is about 2 m, the same as the
      trunk's ground (2.2 m). Along azimuths 45-70 deg, 10-18 m from the trunk, the geodesic field jumps from 12-18 m
      to 86-89 m across a thin barrier. Something stands overhead at 37-40 m. The region holds 232 parentless tier-0
      spots (geo 60-119 m).
    - No outside candidate-lattice point (geo < 40 m) sees any of 78 sampled spots within 20 m, whether 0, 2.5, 5, 7.5
      or 10 m over tier 0. No tier can parent them from outside.
    - The wave enters the region at ring 15, near (32, 20). The tier-0 nodes that see the entry spots with free sight
      are of rings 16-17: they come later and are geodesically farther (the geo rule fails). So the entry spots have
      no parent when their ring comes.
    - Next for this region, the lead's call because it touches H1 (d) and H3: let a parentless candidate wait more
      than one ring for a later seer, with the geo rule relaxed for it. The one-ring `ring_wait` of stage 8 gave 0.000.
  - [ ] 3 L4 plan time at 4 m <= 5 s, tree.json hashes equal before / after (timing fields aside)
  - [ ] 4 L3 sweep `ring_m` {4, 6} x `prune_min_cells` {20, 40, 80} (`work/tree/s16i_sweep.log`), default by the rule
  - [ ] 5 Three plans with the default (work/tree_s16h, _b120, _120_b120), check_order, Spearman, pictures
- Stage S17a (planner worker, 21.12.2026), the mould planner:
  - [x] 1 `check_requirements(tree, grid)` in `gigasplat/plan/tree_requirements.py` (shared rules in
    `gigasplat/plan/photogrammetry.py`: Smith pair term, Koch incidence, Pix4D baseline, `local_depth`, view casting);
    CLI `scripts/proto/s17_requirements.py tree|web`. Definitions the table leaves open are in the module docstring
    (covered = a generated view's ray within max_dist at incidence <= 75; D = median depth over elevations -60..+20;
    tops = column top cells 1-30 m over the walkable ground; R9 order overlap = with the view just before).
    Rejected tree `growth-tree-360-blend/work/maintainer/tree_s16w_b120` (grid `work/tree/grid_e3841e927e63.npz`,
    check 1.3 s, peak 0.81 GB; `work/s17/req_rejected.json`): FAILS R1 R2 R4 R5 R6 R7 R8 R9 (R5, R7, R8, R9 as required).

    | R | | measured |
    |---|---|---|
    | R1 | FAIL | inside 0, clearance >= 0.5 all (min 0.62), 2 not above the walkable ground (the tier -1 station, 1.4 m under it) |
    | R2 | FAIL | check_order (a)-(d) 0 / 0 / 0 / 0, Spearman 0.93 < 0.95 |
    | R3 | PASS | 13 visible pairs closer than b, none > 1 band apart |
    | R4 | FAIL | 57 of 120 views < 50 % known at their turn, p10 0.14 |
    | R5 | FAIL | 0.234 of 127,824 lattice-visible cells (capped at 120) |
    | R6 | FAIL | 0.5 and 0.8 never reached in 120 views (web world 65) |
    | R7 | FAIL | 4 visible pairs < 0.5 b, min NN/b 0.17, CV 0.98, 4 views per station on 18 stations (b median 7.5 m) |
    | R8 | FAIL | 0.018 of 46,807 top cells seen from above; 9 aerial views |
    | R9 | FAIL | 0.006 of covered cells with R >= 2; consecutive overlap >= 30 % for 0.04 |
    | R10 | PASS | 1 narrow trunk view (setting 1) |
    | R11 | PASS | tiers_up / down, tier_density_up / down in settings; the panel CLI (`growth_tree_s16.py` in the blend lane) reads all four |
    | R12 | PASS | node_views_min / max in settings |

    Measures: 37 stations (tiers -1 / 0 / 1: 1 / 26 / 10, median height 1.6 m and 4.1 m), views per station 1:3 2:3
    3:12 4:18, NN 3D min / median / max 2.5 / 9.3 / 14.1 m (XY 0 / 8.8 / 14.1), pitch up 10, level 93, oblique 8,
    nadir 9.
    Web world (`web-import/work/web/cameras.json`, read-only, y up, quaternion x y z w): 65 frames at 65 stations (one
    view each), hfov 81, NN 3D min / median / max 2.9 / 8.1 / 24.6 m (XY 0.06 / 4.4 / 20.8), heights 6-44 m (median
    21), path step 12.2 m, pitch 64 level and 1 at -14. So the web world spaces single views about as densely as the
    rejected tree's stations (8 m) but puts one view per station, climbs through 37 m of height, and keeps all views
    level; with 65 views it is the bar R6 compares against.
  - [x] 2 `gigasplat/plan/mould_plan.py` (S1-S7; H10 pruning NOT ported). `plan(..., method=None)`: method or
    settings "growth" or "mould" (default); "wave" and "greedy" stay callable. `settings_defaults()["growth"]` is
    "mould"; `tp.MOULD_DEFAULTS` (tiers_up 3, densities 1.0, node_views_max 3) apply when growth is mould and the key
    is not given. `tree_order.band_of` reaches cam x 2^tiers_up + 1 m for the mould. Decision: a station is also
    refused when a station that sees it within max(b, band width) is > 1 band lower (the 26-neighbour field reads up
    to ~8 % long; without it check_order (c) failed once on the hall). Tests `tests/test_mould_s17.py`, 6 pass in 3 s,
    each with an in-test contrast (tiers_up 0 sees less of the block top; `spacing_ok` off gives close visible pairs;
    GATE 0 gives views < 50 % known); NEG OK against ce97739 (tree_plan.py, tree_order.py: 6 failed). Old S16 tests
    (plan_s16, wave s16d/f/g/h/i): 29 pass with mould as the default.
  - [x] 3 Real runs (CLI `growth_tree_s16.py plan --grid work/tree/grid_e3841e927e63.npz`, under memguard, no
    refusal; logs `work/s17/plan_s17*.log`, R-tables `work/s17/req_tree_s17*.json`). Uncapped and b120 are the same
    plan (21 views < 120): plan 6.53 s / 6.72 s, peak 1.01 GB (with points.npz), check 1.6-1.8 s, 1.44 M rays.

    | R | tree_s17 = tree_s17_b120 |
    |---|---|
    | R1 | PASS inside 0, min clearance 0.60, none under the walkable ground |
    | R2 | PASS (a)-(d) 0, Spearman 0.952 |
    | R3 | PASS 4 visible pairs closer than b, none > 1 band apart |
    | R4 | PASS 0 views < 50 % known, min 0.525 |
    | R5 | FAIL coverage 0.0295 of 127,824 lattice-visible cells |
    | R6 | FAIL 21 views, 0.5 and 0.8 never reached (web 65) |
    | R7 | FAIL no visible pair < 0.5 b, min NN/b 0.47, CV 0.81 > 0.35, max 3 views per station |
    | R8 | FAIL 0.002 of 46,807 tops seen from above; 10 aerial views |
    | R9 | FAIL 0.010 with R >= 2; consecutive overlap >= 30 % for 0.25 |
    | R10-R12 | PASS |

    Measures: 12 stations (tier -1 / 0 / 1: 1 / 5 / 6; heights 2.3 / 1.6 / 3.2 m), views per station 1:5 2:3 3:3 plus
    the trunk's 1, NN 3D min / median / max 3.3 / 9.3 / 35.6 m, pitch up 1, level 6, oblique 12, nadir 2; band width
    11.6 m, 10 bands; candidates 722 stations (tiers -1 / 0 / 1 / 2 / 3: 14 / 197 / 359 / 118 / 34), D median 6.4 m.
    Per band (stations, candidate views, half known, chosen): 1: 59 / 771 / 2 / 1; 2: 74 / 1034 / 24 / 8; 3: 92 /
    1324 / 9 / 6; 4: 127 / 1812 / 6 / 2; 5: 144 / 1966 / 32 / 0; 6-10: 1 or 0 each. Stop: bands 9-10 added no view.
  - [x] 4 Diagnosis (uncapped). Candidates are plentiful (722 stations, 59-144 per band); what starves the plan is the
    S5 gate as S6 applies it. The trunk keeps only the photo: no fill view of S1's wide trunk set is >= 50 % known,
    because a 120 deg view centred on the 60 deg photo holds the photo in about a third of its width. Band 1 then
    measures its 771 views against that one photo and 2 pass. S6 numbers a band by an azimuth sweep, so the gate may
    count only what earlier bands knew; knowledge can widen by at most half a frame per band, and after band 4 almost
    nothing passes. R5, R6, R8 and R9 follow from the 21 views; R7's CV 0.81 comes from 12 stations scattered along
    the one cone the photo opened. It is not a parameter: trunk_narrow 3 (R10's limit) widens the trunk to about 120
    deg horizontally but leaves the bands' half-frame step. RULE CHANGE NEEDED (lead's call, not made):
    (1) S6 rounds inside a band, as in Atlas and v2b §2.14: round r gates against what rounds < r knew, each round is
    numbered by the azimuth sweep, and the band ends when a round adds nothing. That keeps R4 and the sweep and lets
    knowledge spread around the trunk within one band.
    (2) The trunk climbs a FOV and yaw ladder before its fill: narrow views stepped by half a frame (trunk_narrow up to
    3), then fill views whose known share passes. Together these are v2b's missing "pitch ladder" (§3.1).
    Stopped here, as the brief says.
  - LEFT: the rule change above, then re-run step 3; H10 pruning for the mould (S7 says pruning stays; not ported);
    pictures. The CLI printed a KeyError after writing tree.json (wave-only print); fixed in
    `growth_tree_s16.py` in this commit and not re-run.
- Stage S17b (planner worker, 21.12.2026), D1-D5:
  - [x] 1 D1-D5 in `mould_plan.py`, R4 in `tree_requirements.py`. Choices the decisions leave open (worker's):
    - D1: a station takes views in one round only, so check (a) stays; `check_order` (b) also counts views of an
      earlier round after a later round of the same ring (`round_views_out_of_order`); tree.json views carry
      `round` (trunk phase 0).
    - D3: the trunk station's candidates are `trunk_fill_fov` views at yaw steps of half the photo FOV x pitch
      {photo, +30, 0, -45} and narrow views (photo FOV) turned +-1/2 and +-1 photo FOV. Stepped stations sit at 1/3
      of the photo's median ray depth, at 0, +-0.25, +-0.45 photo FOV off its axis (valid, seen from the trunk), as
      ring-0 nodes; each takes wide views turned 0, +-1/2, +-1 photo FOV x pitch {photo, -45}, station by station,
      each view gated in turn (order = turn).
    - D4: `pg.spacing` is used for the Poisson radius, for the band width (median r of the ground layer at the deep
      FOV) and in `tree_requirements` for R3 / R7's b(D), so the check measures the spacing the planner uses.
    - D5: `tree_wave.prune_order` with min_overlap = GATE (no later view falls under 0.25 known), then the budget
      cuts at band / round boundaries (a round is a sub-band); budget-cut views stay with reason "budget".
    - Tests: 6 new in `tests/test_mould_s17.py` (d1, d2, d3 x 2, d4, d5); NEG OK against bd94a99 (5 source files
      swapped, 6 failed). The D1 test runs at GATE 0.5: at 0.25 neither synthetic scene needs a second round. S17a
      test adapted: `_close_visible_pairs` uses `pg.spacing` (D4); its contrast samples candidates at 0.3 r
      (`POISSON_R`), since the clamped r spaces candidates so that the 0.5 r rule off alone gave no close pair.
      12 pass (12.3 s); old S16 tests 29 pass (14.3 s).
    - Synthetic finding, hall 24 x 16 m with a block: H10 pruning (prune_min_cells 0 = 2 x min_new_cells) costs R7
      and R9. Prune off: 66 views, coverage 0.986, CV NN/r 0.186, R9 0.57. Prune on: 13 views, coverage 0.868, CV
      0.707, R9 0.12. Pruning by unique cells removes the parallax partners S4 chose.
  - [x] 2 Real runs, commit eb48886 code plus `node_ok`. The first uncapped run was refused by plan()'s node gate (a
    station with no finite ground under it, 37 s), so candidates and stepped stations now pass `check_up`'s per-node
    test (`MouldPlanner.node_ok`). CLI `growth_tree_s16.py plan --grid work/tree/grid_e3841e927e63.npz --out
    work/tree_s17[_b120]` under memguard (no refusal); logs `work/s17/plan_s17b_*.log`, R-tables
    `work/s17/req_s17b_*.json`.

    | R | tree_s17 (uncapped) | tree_s17_b120 |
    |---|---|---|
    | R1 | PASS inside 0, min clearance 0.51 | PASS min clearance 0.54 |
    | R2 | PASS (a)-(d) 0, Spearman 0.995 | PASS Spearman 0.973 |
    | R3 | PASS 43 visible pairs < b, none > 1 band apart | PASS 4 pairs |
    | R4 | PASS min known 0.25, median 0.538 (134 views < 0.5) | PASS min 0.25, median 0.582 |
    | R5 | FAIL 0.504 of 127,824 lattice-visible cells | FAIL 0.179 (capped) |
    | R6 | FAIL 326 views; 0.5 at 323, 0.8 never (web 65) | FAIL 100 views, 0.5 never |
    | R7 | FAIL no pair < 0.5 r, min NN/r 0.31, CV 0.61, max 3 per station | FAIL min NN/r 0.54, CV 0.53, max 3 |
    | R8 | FAIL 0.188 of 46,807 tops from above; 211 aerial views | FAIL 0.071; 55 aerial |
    | R9 | FAIL 0.043 with R >= 2; consecutive overlap >= 30 % 0.13 | FAIL 0.061; 0.11 |
    | R10-R12 | PASS (trunk: the photo only, 1 narrow) | PASS |

    Measures (uncapped / b120): stations 255 / 78; per layer -1 / 0 / 1 / 2 / 3 = 1 / 74 / 70 / 61 / 49 and
    0 / 30 / 12 / 21 / 15 (heights 2.7 / 1.6 / 3.2 / 6.4 / 12.8 m); views per station 1:196 2:45 3:13 and 1:59 2:14
    3:4, plus the trunk's 1; NN 3D min / median / max 1.6 / 4.4 / 15.9 m and 1.95 / 4.6 / 13.6 m (XY median 2.8);
    pitch up / level / oblique / nadir 73 / 36 / 212 / 5 and 28 / 14 / 57 / 1. Coverage of reachable cells on the
    uncapped order: 0.178 at 100, 0.201 at 120, 0.313 at 200, 0.503 at 326 views. Plan 54.9 s / 48.9 s (wall 58 /
    51 s), peak 1.04 GB; check 2.5 / 1.8 s, peak 0.84 GB.
    Growth no longer starves: 23 bands, 1,457 views grown, coverage 0.721 before pruning; rounds >= 2 added views in
    13 bands (63 kept views). Pruning (prune_min_cells 80) dropped 1,131 views and coverage 0.721 -> 0.503. The
    trunk kept only the photo (no 120 deg view centred near it is 25 % known: the photo covers about 1/3 x 0.4 of its
    frame); 3 stepped stations at 5.5 m (1/3 of the photo's 16.5 m median depth) opened band 1. b120 is cut after
    band 7 round 1 (100 views): band 8 round 1 is 127 views, so 20 views of budget stay unused.
  - [x] 3 Diagnosis (`scripts/proto/s17b_diag.py`, one memguard run of 180 s, peak 1.08 GB, log
    `work/s17/s17b_diag.log`; the same 1,457 grown views, pruned at three settings; uncapped):

    | prune | views | R5 | R7 CV NN/r | R8 tops | R9 R >= 2 (median R) | R4 median | views for 0.5 |
    |---|---|---|---|---|---|---|---|
    | prune_min_cells 80 (default, kept) | 326 | 0.504 | 0.608 | 0.188 | 0.043 (0.0) | 0.538 | 323 |
    | 40 | 455 | 0.601 | 0.447 | 0.248 | 0.067 (0.006) | 0.619 | 365 |
    | 20 | 713 | 0.677 | 0.457 | 0.285 | 0.161 (0.19) | 0.754 | 506 |
    | off | 1,457 | 0.723 | 0.374 | 0.309 | 0.419 (1.23) | 0.903 | 1,093 |

    No band ends at the gate: all 23 end at the gain floor (`min_new_cells` 40), and from band 3 on almost every
    candidate passes the 0.25 gate in round 1. What limits the plan is no longer S5 but three other rules. (1) R9:
    S4's pair term pays only for a cell's first good partner (`paired`), so the growth aims at R of about 1. Even
    unpruned the median R is 1.23, while R9 needs R >= 2. H10 pruning then counts only uniquely covered cells and
    drops the partners, so R9 falls from 0.42 to 0.04. (2) R5: unpruned coverage stops at 0.72; 35,397 of 127,824
    lattice-visible cells remain, each band's last round has thousands of gated views under 40 cells, and pruning
    costs 0.05 to 0.22 more. (3) R7: the CV is 0.37 unpruned and 0.45 to 0.61 pruned. Besides, each layer is
    Poisson-sampled on its own on the shared 2 m lattice, so up stations stand straight above ground stations (XY NN
    min 0.0 m), against S3's "spacing applies in 3D". R8 rises only from 0.19 to 0.31 with 1,040 aerial views; its
    limit was not isolated. The parameter cannot fix any of them; it trades views for coverage. All three values are
    recorded above, and the default stays 80 because D5 keeps pruning and R6 wants few views. RULE CHANGES NEEDED
    (lead's call, not made): (a) S4 pair gain until R(s) reaches R* = 2 (v2 §2.5), not only for the first partner;
    (b) H10 for the mould counts a view's pair contribution (cells whose R would fall under 2), not only its unique
    cells; (c) Poisson sampling across layers in 3D (S2/S3), seeding each layer with the stations below it.
  - [x] 4 Pictures, `scripts/proto/s17b_show.py <plan dir> <grid>` (matplotlib from the system Python; the shared
    venv has none), of tree_s17 (uncapped, prune 80):
    - `work/tree_s17/show/s17b_top.png`: the bands spread evenly in every direction from the trunk, dark blue in the
      centre and red at the rim 60-70 m out, and the numbers grow outward. Close numbers sit next to each other in
      the open at (-8, -37), where 127-131 and 156-159 stand within about 3 m, joined by red R3 lines, in bands 8
      and 9; at (-3, 12) with 25-28 and 43; and at (23, 17) with 212-215 and 234. There are also vertical stacks at
      one XY: 107/108 at (24, -23), 105/106 at (6, -31) and 323/324 at (-69, 6).
    - `work/tree_s17/show/s17b_side.png`: four layers at 1.6, 3.2, 6.4 and 12.8 m over the walkable ground, each
      spread from about 5 to 75 m out; layer 1 starts 8 m out, the 12.8 m layer is densest 25-60 m out, and there
      is one down station at 2.7 m.
    - `work/tree_s17/show/s17b_vps.png`: 196 stations carry 1 view, 45 carry 2 and 13 carry 3 (mostly the ground
      layer); none carries more, and the trunk carries 1.
  - LEFT: rule changes (a)-(c) above, then re-run step 2. Also open: the b120 cut at a round boundary leaves 20 of
    120 views unused (cut inside the round by azimuth, as the wave's K1); the trunk itself keeps only the photo
    (a 120 deg view near a 60 deg photo is about 13 % known on the real scene: 1/3 of the width x 0.4 of the height).
- Stage S17c (planner worker, 21.12.2026), E1-E6:
  - [x] 1 E1, E2, E3, E5 in `mould_plan.py` (+ `tree_wave.prune_order(pairs=)`). Choices the decisions leave open:
    - E1: the planner keeps Smith R per cell (`Rc`, pairs among a cell's first 8 observations, w1 w3 min(q), as
      `pg.pair_R`); a covered cell pays when the view is a good partner (w >= 0.5) of an earlier observation, its R
      is under 2 and it still has one of the 8 slots.
    - E2: `PairBook` holds R per cell over the kept views (first 8 by order); a view's exclusive contribution = its
      unique covered cells + the cells whose R would fall from >= 2 to under 2 without it; it goes when that sum is
      under `prune_min_cells` (the H10 threshold stays, so E6's sweep {80, 40} still means something).
    - E3: one Poisson pass over all layers' candidates sorted by geodesic distance, 3D distance, reject when closer
      than min(r_i, r_j) to an accepted station or to a trunk-phase station (all tiers seed now).
    - E5: whole generations (band, round) up to `max_views`, then the next generation's views by score (gain x
      min(1, known / 0.5)) that pass the 0.25 gate against the kept earlier generations, until `max_views`.
    - Tests (4 new in `tests/test_mould_s17.py`): e1 (a cell with one good pair, R under 2, still pays >= 0.8 of its
      weight), e2 (three views at 30 deg pairwise, R 2.67, none pruned; contrast 3.5 deg prunes two), e3 (generated
      stations and all candidate stations: no pair closer than min(r) in 3D; layers do meet within 2 r), e5 (budget
      inside a 4+ view generation is hit exactly). NEG OK against ae86639 (mould_plan.py, tree_wave.py swapped): e1,
      e2, e5 fail; e3 failed only once it checks the candidates (39 pairs 1.6 m apart, tiers 0 / 1: the hall's
      generated stations had no stack). 16 pass (26.3 s); `test_tree_wave_s16f.py` passes.
  - [x] 2 E4 generations (`MouldPlanner.make_generations`, `group_requests`), after pruning and the budget cut, on the
    kept views. Choices the decision leaves open:
    - generation = (band, round) numbered over the kept views; the trunk phase (band 0, round 0, the photo and the
      D3 views) is generation 1. Note: D3 gates trunk-phase views one by one, so generation 1 alone has views that
      depend on each other (no new rule made; the lead decides whether the trunk phase splits).
    - "see each other" = share >= 10 % of the smaller view's hit cells; components of that graph, split in the
      azimuth order into near-equal runs of <= 12 (`np.array_split`); `request` is 1.. within its generation, `gen_k`
      1.. within its generation (label gen.k); node `gen` = its first; tree `generations` = [{gen, band, round,
      views, requests: [[view ids]]}]; `wave.generation_stats` has counts and request sizes.
    - R2 = check_order (a)-(d) ok and Spearman(view gen, view geo_dist) >= 0.95 (the order Spearman is still shown);
      R3 = mutually visible stations closer than r = b(D) differ by <= 1 generation (node `gen`; ring for old trees),
      with examples.
    - Tests: `test_e4_requests_hold_at_most_12_views_that_see_each_other` (synthetic 25-view chain -> 9 / 8 / 8, five
      lone views alone; on the hall plan every request <= 12, one generation and band / round each, all kept views
      once, gen grows with order) and `test_e4_r3_on_generations_fails_on_a_hand_built_bad_plan` (two stations 0.3 m
      apart in one band, gens 3 apart -> R3 FAIL with that pair; 1 apart -> not listed). NEG OK against ae86639: all
      4 source files swapped -> both fail (KeyError 'gen'); only `tree_requirements.py` swapped -> the R3 test fails
      because the old ring-based R3 passes the bad plan (3 close pairs, band gap 0). 18 pass with
      `test_tree_wave_s16f.py` 22 (24.3 s).
  - [x] 3 Real runs (`growth_tree_s16.py plan --grid work/tree/grid_e3841e927e63.npz --out work/tree_s17[_b120]`,
    settings as S17b: tiers_up 3, prune 80; memguard, no refusal; runner and summary in the worker's scratchpad;
    logs `work/s17/plan_s17c2_*.log`, R-tables `work/s17/req_s17c2_*.json`).
    - First try (`*_s17c_*`): the uncapped plan hit the S16 safety cap of 1,500 grown views after band 10 of 23 (E1
      grows about 150 views per band), so it was not uncapped: 224 views, R5 0.323. Fix: a mould-only cap
      `MAX_GROWN` = 8,000 (`tp.MAX_VIEWS_SAFETY` stays for the wave). The numbers below are the second run.

    | R | tree_s17 (uncapped) | tree_s17_b120 |
    |---|---|---|
    | R1 | PASS inside 0, min clearance 0.50 | PASS min clearance 0.50 |
    | R2 | PASS (a)-(d) 0, Spearman(gen, geo) 0.997 (order 0.996) | PASS 0.974 (order 0.947) |
    | R3 | FAIL 51 visible pairs < r, 11 more than 1 generation apart (N861 / N917 gens 15 / 18 at 2.2 m) | PASS 2 pairs |
    | R4 | PASS min known 0.25, median 0.673 (112 views < 0.5) | PASS min 0.25, median 0.721 |
    | R5 | FAIL 0.573 of 127,824 lattice-visible cells | FAIL 0.184 (capped) |
    | R6 | FAIL 460 views; 0.5 at 401, 0.8 never (web 65) | FAIL 120 views, 0.5 never |
    | R7 | FAIL no pair < 0.5 r, min NN/r 0.30, CV 0.52, max 3 per station | FAIL min NN/r 0.60, CV 0.51, max 3 |
    | R8 | FAIL 0.237 of 46,807 tops from above; 350 aerial views | FAIL 0.077; 86 aerial |
    | R9 | FAIL 0.106 with R >= 2 (median R 0.02); consecutive overlap >= 30 % 0.20 | FAIL 0.127; 0.25 |
    | R10-R12 | PASS (trunk: the photo only, 1 narrow) | PASS |

    Measures (uncapped / b120):
    - views 460 / 120; generations 39 / 9; requests 135 / 26, size min / median / max 1 / 2 / 12 and 1 / 3 / 12,
      singletons 46 / 7; views per generation median 8 / 9, max 36.
    - stations 332 / 83, per layer 0 / 1 / 2 / 3 = 69 / 102 / 88 / 73 and 22 / 24 / 24 / 13 (1.6 / 3.2 / 6.4 /
      12.8 m); candidates per layer -1 / 0 / 1 / 2 / 3 = 6 / 315 / 1,823 / 569 / 158 (the 3D sample: layer 1's
      small r, 0.6 x 3.2 m, fills it first and thins layer 0).
    - views per station 1:226 2:82 3:23 and 1:52 2:23 3:7, plus the trunk's 1.
    - NN 3D min / median 1.95 / 4.30 m and 1.95 / 3.91 m; XY min / median 0.0 / 2.76 m and 0.0 / 2.57 m. The S17b
      stacks 1.6 m apart (layers 0 / 1) are gone; 17 / 3 pairs still share an XY (< 0.5 m), all 3.2-11.2 m apart in
      height (layers 0-3), which E3 allows (3D >= min r).
    - pitch up / level / oblique / nadir 68 / 34 / 347 / 11 and 23 / 10 / 83 / 4.
    - known min / median 0.25 / 0.673 and 0.25 / 0.721; coverage 0.573 / 0.184; views for 0.5 401 / never, for 0.8
      never / never.
    - growth: 23 bands, 2,686 views grown, coverage 0.776 before pruning; E2 pruning dropped 2,226 views, coverage
      0.776 -> 0.572, cells with R >= 2 60,594 -> 9,060. b120: 114 views in whole generations + 6 of 26 of band 7
      round 1 = 120 exactly.
    - plan 54.9 s uncapped (wall 57 s), 79.9 s b120 (wall 83 s; the same growth, so the gap is machine load), peak
      1.24 GB; check 2.9 / 3.4 s, peak 0.86 GB.
    - cProfile of the uncapped plan at the 1,500 cap (49 s, `work/s17/prof_s17c_top.txt`), cumulative: grow_bands
      18.0 s (cast_rays 12.1 s, march 10.7 s); candidates 15.0 s (node_ok -> Grid.clearance 11.6 s of its 14.7 s);
      prune_mould 11.9 s (PairBook r_of -> pg.pair_R 10.6 s). Not optimised (under 120 s).
    - What fails and why: R3 fails only on generations, where a band has several rounds (bands 13-18 have 2-5): a
      round-1 station of band k and a round-1 station of band k+1 are one band but 3-5 generations apart; the
      planner's spacing rule (`spacing_at`) still compares bands. R9 stays low after pruning (0.106): E1 lifts the
      R >= 2 cells to 60,594 during growth, but E2 at 80 cells keeps a view only when its unique +
      lost-R2 cells reach 80, and most views carry fewer. R5 / R6 / R8: 0.5 needs 401 views at prune 80.
      Lead's call (not made): make `spacing_at` compare generations (reject a candidate visible within r of a station
      more than 1 generation older), or number rounds so that a band's later rounds share a generation.
  - [ ] 4 E6 sweep (`tiers_up` 2-5 x prune 80 / 40), default, re-runs. Note: `normalize_settings` still caps
    `tiers_up` at 3 (tree_plan.py "tiers_up and tiers_down must be 0..3"); lift it to 5 for the sweep.
  - [ ] 5 pictures s17c_top / side / vps (`scripts/proto/s17b_show.py` is the base; colour by node `gen`, label
    gen.k from the views' `gen` / `gen_k`)
  - S17c steps 4 and 5 moved to S17d steps 3 and 4.
- Stage S17d (planner worker, 21.12.2026), F1-F5:
  - [x] 1 F1, F2, F3 in `mould_plan.py`, F4's cap in `tree_plan.normalize_settings` (`tiers_up` 0..5; `prune` also
    takes "aggressive"). Choices the decisions leave open:
    - F1: growth numbers generations as they form (`gen_cnt`, node / view `g0`): a band's round forms the next one
      when it chooses a view. `spacing_at(p, b, band, gen)` also refuses a station when a station it sees stands
      within r = the mean of the two b(D) (R3's r) and has `g0` <= gen - 2 (`F1_GAP`). The band rule (check (c))
      stays. Pruning only removes generations, so the final numbers (`make_generations`, compressed) keep the gaps.
    - F2: each trunk-phase view (the photo, the gated trunk views, each view of a stepped station) is its own unit
      for `make_generations` and the E5 budget cut; stepped stations are refused by F1 like any other.
    - F3: `prune_sequential` (PairBook `crit` / `seg_views` batch the recount over the removed view's cells). Default
      `prune` true = lossless: only views with contribution 0 qualify (the threshold is 1). `prune = "aggressive"`:
      views under `prune_min_cells` qualify (lossy). Ties go to the latest view. The H10 gate rule (ii) stays; a view
      it blocks stays for good. `wave.prune` reports mode, steps, blocked, R >= 2 and covered cells before / after.
    - Tests (3 new in `tests/test_mould_s17.py`): f1 (a station 0.75 r from a visible one of generation 3 is refused
      for generation 5, allowed for 4 and beyond r; the hall plan passes R3), f2 (trunk views are generations 1..m,
      band 1 round 1 is m + 1), f3 (lossless pruning removes views and loses no covered and no R >= 2 cell, the order
      before pruning rebuilt from `pruned_from`; contrast: aggressive at 200 cells loses R >= 2 cells). The S17b
      0.5 r test's contrast also switches F1 off (`F1_GAP`), because F1 refuses the same pairs. NEG OK against 1812dc9
      (mould_plan.py and tree_plan.py swapped): f1 fails (the old `spacing_at` has no generation; at 0.75 r in one
      band it would accept); f2 fails with trunk generations [1, 1, 1, ...]; f3 fails with 105 pruned, 734 R >= 2
      cells and 143 covered cells lost. 21 pass (69.2 s).
  - [x] 2 Real runs at the S17c settings (tiers_up 3, `prune` true = lossless now), `growth_tree_s16.py plan` under
    memguard into `work/tmp_s17d_*`, then `os.replace` over work/tree_s17[_b120] (runner `run_s17d.py` in the
    worker's scratchpad; logs `work/s17/plan_s17d_*.log`, R-tables `work/s17/req_s17d_*.json`; no memguard refusal).

    | R | tree_s17 (uncapped) | tree_s17_b120 |
    |---|---|---|
    | R1 | PASS inside 0, min clearance 0.50 | PASS min clearance 0.65 |
    | R2 | PASS (a)-(d) 0, Spearman(gen, geo) 0.998 (order 0.996) | FAIL (a)-(d) 0, Spearman(gen, geo) 0.734 (order 0.674) |
    | R3 | PASS 243 visible pairs < r, 0 more than 1 generation apart | PASS 6 pairs, 0 |
    | R4 | PASS min known 0.257, median 0.95 (49 views < 0.5) | PASS min 0.268, median 0.906 |
    | R5 | FAIL 0.745 of 127,824 lattice-visible cells | FAIL 0.086 (capped) |
    | R6 | FAIL 2,620 views; 0.5 at 1,893, 0.8 never (web 65) | FAIL 120, 0.5 never |
    | R7 | PASS no pair < 0.5 r, min NN/r 0.21, CV 0.30, max 3 per station | PASS min NN/r 0.68, CV 0.25, max 3 |
    | R8 | FAIL 0.325 of 46,807 tops from above; 2,106 aerial views | FAIL 0.023; 80 aerial |
    | R9 | FAIL 0.538 with R >= 2 (median R 2.37); consecutive overlap >= 30 % 0.33 | FAIL 0.326; 0.30 |
    | R10-R12 | PASS (trunk: the photo, 1 narrow; 1 stepped station) | PASS |

    Measures (uncapped / b120):
    - generations 44 / 9; requests 277 / 17, size min / median / max 1 / 11 / 12 and 1 / 9 / 12, singletons 25 / 5;
      views per generation median 28.5 / 1, max 214 / 48.
    - pruning (F3, lossless): 2,620 grown, **0 pruned** (every view holds at least one covered cell or one R >= 2 cell
      no other view holds), R >= 2 cells 59,133 -> 59,133, covered cells 131,688 -> 131,688, 17.4 s. So there is no
      drop to explain; the cost is that nothing goes: 2,620 views (S17c's lossy E2 at 80 kept 460, R >= 2 60,594 ->
      9,060). b120 then cuts by generations: 100 whole + 20 of 143 of band 3 round 1 = 120.
    - stations 1,253 / 57, per layer -1 / 0 / 1 / 2 / 3 = 2 / 205 / 554 / 363 / 129 and 0 / 18 / 24 / 13 / 2.
    - views per station 1:437 2:263 3:552 and 1:20 2:9 3:27, plus the trunk's 1.
    - NN 3D min / median 1.60 / 2.62 m and 1.60 / 2.52 m; XY min / median 0.0 / 1.95 m and 0.0 / 1.95 m.
    - coverage 0.745 / 0.086; views for 0.5 1,893 / never, for 0.8 never / never.
    - time: plan 126 s / 118 s wall (pruning 17 / 19 s), check 15 / 6 s.
    - What fails and why: R3 passes now (F1). b120 R2 fails on F2 + D3: the stepped station (5.5 m out, a third of
      the photo's 16.5 m depth, geodesic band ~3) takes generations 2-4 before band 1, and with 9 generations in 120
      views that rank error weighs (uncapped, 44 generations: 0.998). R5 / R6 / R8 / R9: lossless pruning keeps all
      2,620 views, and 0.5 coverage needs 1,893 of them in order.
  - [-] 3 F4 E6 sweep: **dropped by the lead** (21.12.2026, during the sweep). Calibration showed that coverage, R8
    and R9 are miscalibrated (the maintainer's good web world scores near 0 on them, because of the fixed 20 m reach
    and the valley-floor walk map); another lane is building a viewer-centric metric. The sweep was stopped after 5
    of 12 configs. Its rows are kept for reference only, on the old metric, in `work/s17/sweep_s17d.jsonl` (L =
    lossless F3, A80 / A40 = `prune` "aggressive" at 80 / 40 cells):

    | tiers_up, prune | views | for 0.5 | coverage | R8 | R9 | plan s |
    |---|---|---|---|---|---|---|
    | 2 L | 2,046 | 1,751 | 0.581 | 0.175 | 0.582 | 103 |
    | 2 A80 | 569 | 548 | 0.518 | 0.155 | 0.346 | 239 |
    | 2 A40 | 998 | 885 | 0.560 | 0.169 | 0.491 | 217 |
    | 3 L | 2,620 | 1,893 | 0.745 | 0.325 | 0.538 | 125 |
    | 3 A80 | 733 | 565 | 0.661 | 0.297 | 0.313 | 310 |

    No default was set: `tiers_up` stays 3 and `prune` stays true (lossless). `normalize_settings` accepts
    `tiers_up` 0..5 (F4's cap, step 1). The 3 L row repeats step 2 exactly (deterministic). Aggressive F3 pruning
    costs 110-185 s on top of the plan (about 1,900-2,050 sequential removals).
  - [-] 4 F5 pictures: **dropped by the lead**. `scripts/proto/s17d_show.py` exists (commit c93d982) and was run once
    on the step-2 tree_s17 (work/tree_s17/show/s17d_top / side / vps.png, not reviewed as a stage deliverable): 0
    visible pairs closer than r more than 1 generation apart, generations rise outward from the trunk on every layer.

- Stage S18a (planner worker, 21.12.2026), V1-V5:
  - [x] 1 V1-V4 in code. `gigasplat/plan/viewer_plan.py` (new: `ViewerMould(MouldPlanner)`, `prune_viewer`),
    hooks in `mould_plan.py` (`band_views`, `ray_tmax`), settings in `tree_plan.py` (`objective` "viewer" default /
    "reach" = S17; `min_gain_weight` 0.001, `prune_min_weight` 0.002; `VIEWER_DEFAULTS` schedule "photo:1,144:*",
    `trunk_fill_fov` 144), `viewer_cover.py` (V3 tops by the camera-to-target ray >= 20 deg down, `views_for_0.6`,
    `tree_measure`, `cube_index`), `tree_requirements.py` (R5 viewer coverage >= 0.60, R9 pair share >= 0.35, R8
    report only, R6 by `ref`, old cell numbers in the report-only row "R5old" and measures `old_R8` / `old_R9`).
    Runner `scripts/proto/s18_run.py` (mexica / splats1 / his). Choices the decisions leave open (ours):
    - planning visibility: one 6 x 24 x 24 ray cube per station (cached), a target counts visible when it lies no
      further than the cube depth + 2 voxels + 8 % of the distance; 30,000-target uniform sample (seed 0); the
      R rows use the exact `viewer_cover.evaluate` (tiers 3, need x 2, 1,280 x 720, 100k sample) as the calibration.
    - growth floor: gain < 0.1 % of the target weight ends a band (V4's prune floor is 0.2 %).
    - V2 read as: each view direction is a candidate at every FOV of {90, 120, 144} up to the station's schedule FOV
      (schedule 120 offers 90 / 120 only); otherwise the {144, 120} sweep would change nothing, since r(D) is clamped
      to 0.6 D for both.
    - ground: the M1 zone overrides the walk map where defined (his frame 0 stands on the bridge; the walk map is the
      valley floor, and `geo_field` refuses a trunk outside the camera band). The zone grows from the photo position
      when it stands free over a surface not under the walk map, else from the S16 trunk.
    - Atlas gate rays and station cubes reach 300 m (the gate keeps grid cells; 20 m made far views "sky").
    - pairs in pruning: among the first 8 covering views of a target (by order).
    - mexica only: `check_up` fails on his scene (no dominant plane: bridge over a valley, lane s17-calib G1); the
      runner records its problems in `up_check.overridden` and passes the gate, because calibration C1 confirmed the
      frame (his cameras are level in it).
    - Tests `tests/test_viewer_plan_s18.py` (4): V1 far 144 view from 2 m beats a near 90 view (gain > 1.5x), V2 the
      144 candidate has the best gain at a hall station and beats 90 / 120 in the same direction (contrast: schedule
      120 offers no 144), V3 a level view 4.5 m up covers floor tops (tops share > 0.05, contrast at 0.4 m < 0.2 of
      it), V4 a view holding 0.001 < 0.002 alone is pruned, one holding 0.06 and one holding target 0's only good pair
      are kept (contrast: floor 0.0005 keeps all). NEG OK against 07fdd7d (viewer_plan.py absent, the other four
      files swapped: collection fails).
    - Old tests updated because they pin the S17 reach objective: `tests/test_mould_s17.py` (`MS` gets
      `objective: "reach"`), `tests/test_tree_plan_s16.py::test_speed_on_1_5m_voxels` (`objective: "reach"`).
      Run: test_mould_s17, test_tree_plan_s16, test_tree_wave_s16d/f/g/i, test_viewer_cover, test_viewer_plan_s18:
      78 passed; failed: `test_speed_on_1_5m_voxels` (44 s on the viewer objective; 13.3 s on "reach" against
      < 5 s, measured while the mexica run loaded the CPU; not checked at 07fdd7d) and the 5 Blender tests of
      `test_growth_tree_show.py` (FileNotFoundError: scene style 'points' needs the splat PLY of a synthetic tree;
      not re-run, Blender is out of scope for this lane).
    - Speed: the hall smoke plan (24 x 16 m) takes 38 s (bands 20 s, of which view targets 8.5 s and gains 8.9 s;
      pruning 9.4 s before the edge vectorisation).
  - [ ] 2 mexica runs (b65 and uncapped). OPEN, the worker stopped at its call budget. The b65 run started 18:58
    under memguard (command: `bash run_guarded.sh work/s18/run_mexica_b65.log -- mexica --out work/s18/mexica_b65
    --set max_views=65`, i.e. memguard 3 / 2 GB around the venv `python -X utf8 scripts/proto/s18_run.py ...` with
    PYTHONPATH = this worktree) and had printed nothing at 19:08, so the plan takes over 10 minutes against the
    180 s bar. (The first try at 18:52 stopped on the up gate in 4 s, peak 0.73 GB; the override above fixed that.)
    Next worker: if `work/s18/mexica_b65/summary.json` exists, read it; else kill the run and profile one mexica plan
    with cProfile (`tp.plan` under `s18_run.py`, as the hall smoke did). Suspects, in order: (1) band candidates are
    3x per direction (V2) and every one gets a 16 x 9 gate cast at 300 m plus a frustum test over its station's
    visible targets (`view_targets` loops in Python per view); (2) stations on the valley floor far from the bridge
    targets still get cubes and candidates; (3) `gains` per lazy-greedy pop. Cheap cuts: rank the band on the 144
    candidate per direction and test 90 / 120 only for the chosen direction; drop stations whose cube sees no target
    within the GSD bound; vectorise `view_targets` per station (all views of a station in one matrix product).
  - [ ] 3 splats-1 runs. [ ] 4 V5 sweep.
- Stage S18b (planner worker, 21.12.2026): fix the order check, exact measure on the existing mexica b65 tree,
  speed, splats-1 runs, pictures.
  - [x] 1 crash fix and the exact measure.
    - [x] 1a `tree_order.order_ground(grid, tree)`: a tree with `viewer.zone` (planned on the M1 zone) gets its
      geodesic field on a grid copy whose walk map is that zone (from `viewer.zone.trunk`, as `ViewerMould`
      planned); `check_order` uses it when no field is passed. `check_requirements(..., viewer_report=)` takes a
      precomputed `tree_measure` report. Test `tests/test_order_zone_s18.py` (deck 8 m over a valley floor with side
      walls to 14 m; contrast: without the zone `check_order` raises "no free band cell"): 1 passed; NEG OK against
      60d2549 (old `tree_order.py`: the ValueError). Runner `scripts/proto/s18_compare.py --tree` (no re-plan; R-table,
      his vs ours, plan vs exact curve, covered weight per view by pitch); `s18_run.mexica()` shared.
    - [x] 1b R1 also uses that ground (the zone where defined; it was 31 "not above walkable" on the valley-floor
      walk map, 1 on the zone ground), and `check_requirements` builds the field on it. Requirement tests
      (test_order_zone_s18, test_mould_s17, test_tree_wave_s16d/f/g/i): 36 passed.
      Exact measure on the existing `work/s18/mexica_b65/tree.json` (no re-plan; `viewer_cover.tree_measure`: tiers 3,
      need x 2, 1,280 x 720, 100k-target sample; 44 s ours, 49 s his; files `req.json`, `summary.json`,
      `compare.json` there):

      | mexica, exact measure | his 65 | ours 65 (b65) |
      |---|---|---|
      | coverage | 0.702 | **0.907** |
      | pair share | 0.448 | 0.811 |
      | tops share (R8) | 0.659 | 0.841 |
      | views to 0.5 | 46 | **12** |
      | views to 0.6 (R5) | 47 | **22** |
      | stations | 65 | 52 |
      | views per station | 1 x 65 | 1 x 40, 2 x 11, 3 x 1 |
      | FOV | 144 x 62, 113 x 2, 81 x 1 | 120 x 35, 144 x 21, 90 x 8, 81 x 1 (photo) |
      | pitch | level: +6 x 36, +2 x 15, +4 x 5, 9 others in -15..+3 | -45 x 32, +30 x 17, 0 x 12, -90 x 2, +6 x 2 |

      **Ours beats his** on his scene from his frame 0: 0.5 in 12 views (bar <= 46), R5 0.60 in 22 (bar <= 65),
      0.907 at 65 against his 0.702.
      R-table (ours b65): R1 FAIL (1 camera not above the zone ground; clearance min 0.60 m, none occupied),
      R2 FAIL ((a)-(d) all 0, Spearman gen 0.946 / order 0.930 < 0.95), R3 FAIL (32 of 113 visible pairs closer
      than r are > 1 generation apart, e.g. N0 gen 1 vs N3 gen 4 at 5.7 m), R4 FAIL (3 views below the gate, 19
      below half known, 2 sky views), R5 pass 0.907, R6 pass (12 / 22 against 46 / 65), R7 FAIL (25 visible pairs
      closer than b / 2, min nn / b 0.18), R8 report 0.841, R9 pass 0.811, R10-R12 pass; R5old report 0.010.
      Sampled planning estimate against the exact measure (coverage after k views):

      | k | 9 | 14 | 25 | 46 | 65 |
      |---|---|---|---|---|---|
      | plan (30k sample, cube visibility) | 0.516 | 0.608 | 0.705 | 0.830 | 0.933 |
      | exact | 0.460 | 0.551 | 0.642 | 0.780 | 0.907 |

      The estimate runs 0.05-0.06 high in the middle and 0.026 high at 65; views to 0.5: 9 planned, 12 exact; to
      0.6: 14 planned, 22 exact.
      Up views (+30, 17 of 65), exact measure, covered weight as a share of the total: unique (no other view covers
      it) 0.0038 per view against -45: 0.0017 and 0: 0.0025; their first-cover step 0.0073 per view (-45: 0.0071,
      0: 0.0072); together 0.064 unique and 0.125 of the curve. What they cover: normals 59 % side, 31 % up, 10 %
      down; 63 % of the weight lies above the camera (median +5.5 m), median distance 20.7 m. Sky is not a target in
      this measure (it has separate texels), so the gain is surface. It is a real gain per view, not a filler. Not
      verified: whether those side surfaces above are real geometry or splat floaters (needs a picture of the
      targets).
  - [ ] 2 speed. PARTIAL: 625 s -> 273 s (profiled, mexica b65), bar <= 180 s not reached yet.
    - Profile before (`scripts/proto/s18_profile.py`, cProfile under memguard; `work/s18/prof_b65/profile.txt`):
      plan 625 s profiled (580 s unprofiled, S18a run). Cumulative: grow_bands 559, viewer cast_rays 479, march
      312 (station cubes about 100, coarse gate casts about 180 of 38.9 M rays), view_targets 266 (of it
      station_vis 211, cube_index 46), cam_rot 46 (151 k calls), candidates 33, gains 27, clearance 25,
      place_trunk 24. 151 k coarse candidate views for 198 grown.
    - Exact cuts (commit acfe45a, same 65 views and coverage_plan 0.9334 as the S18a tree; profile
      `work/s18/prof2_b65`): a station whose cube-visible unpaired target weight is under the gain floor gets no
      candidates (2,383 stations; exact, a view's gain is at most that weight); cached rotations; cheap target tests
      before the cube lookup; vis tmax cap (no effect on mexica: max need / GSD floor > 300 m). 625 -> 585 s: the
      per-station view-target einsum took 147 s.
    - Second round (commit 9a53231; profile `work/s18/prof3_b65`): view targets as one BLAS product per station; the
      station cube casts only the texels that hold a candidate target (exact); the FOV variants of one direction
      share the coarse gate cast of the widest (approximation: the gate of a 90 / 120 candidate uses its 144's
      known fraction; the chosen view's own full cast still decides admit(); 52,518 casts shared). Rays 38.9 M ->
      9.7 M. Plan **272.7 s profiled** (unprofiled not measured). Top cumulative now: station_vis 107 (march about
      40, own loop 36, cube_index 20), view_targets 45, coarse cast 31, candidates 31, gains 24, clearance 23,
      place_trunk 20, node_ok 17.
    - Result on the exact measure (`work/s18/prof3_b65/compare.json`): coverage 0.908 (S18a tree 0.907, moved
      +0.001 <= 0.02), pair share 0.801 (0.811), tops 0.828 (0.841), views to 0.5: 12 (12), to 0.6: 24 (22);
      54 stations, FOV 120 x 37, 144 x 16, 90 x 11, photo 1; pitch -45 x 31, +30 x 18, 0 x 14, +6 x 2; R2 now
      passes, R3 / R4 / R7 fail as before. Only 16 of 62 non-photo views are the same (FOV choices moved).
      Tests: test_viewer_plan_s18 4 passed.
    - Left for the next worker (in order): (1) station_vis' per-station loop (36 s own + cube_index 20 s): do 64
      stations as one (64 x 30k) matrix, or pre-cut targets by the station's GSD reach; (2) view_targets' own 42 s:
      test the widest frustum first and the narrower FOVs on its survivors; (3) fixed costs about 90 s
      (candidates 31 incl. clearance 23, place_trunk 20 of which targets 17, node_ok 17): cache clearance per
      lattice point; (4) then time one unprofiled run and the exact measure (`s18_compare.py --tree ... --no-his`).
  - [ ] 3 splats-1 runs (b120 into work/tree_s18_b120/, uncapped into work/tree_s18/). Not started.
  - [ ] 4 pictures. Not started; `scripts/proto/s18_show.py` is written (s17d_show plus the viewer-zone outline,
    height over the zone ground, R3 printout) but not run. Grid for splats-1: the path in work/tree/grid.json.
- Stage S18c (planner worker, 21.12.2026): W1-W3 in code, W4 re-plan of mexica b65, then splats-1 b120.
  - [x] 1 W1-W3 in code (hooks in `mould_plan.py`: `commit_known`, `spacing_b`, `phase`, `fill_hits`,
    `prefilter_spacing`; base behaviour unchanged).
    - W1 (`viewer_plan.py`): every full-resolution cast also gets R4's cast (`pg.cast_views` to max_dist, 48 x 27);
      the admission gate is R4's known share against the cells of the views of earlier rounds (a subset of its
      predecessors in the final order, so R4's value at its turn is never lower), and a view with < 5 % hitting rays
      gets known 0, so a sky view never enters. Pruning's gate rule uses the same cells; a last exact pass in the final
      order (`exact_gate`) drops any view still under 0.25; the E5 budget fill uses the same cells.
    - W2: the spacing b is R7's: `pg.spacing(pg.station_depth(...))` with the height over the original walk map, not
      the M1 zone (for every FOV >= 73.7 deg b = 0.6 D, so the station's FOV does not change it). The trunk, its steps
      and the band stations use it. E3 (0.5 b) and F1 are tested on each not-yet-real station of a band at the start of
      every round, before scoring; the pop-time test stays for stations made real within the round.
    - W3: F1 compares phases (trunk generations 1..T = phase 1); `tree_requirements.trunk_phase_gens` / `phase_of`
      give R2's Spearman and R3's gap on the collapsed numbering; R3's examples keep the real numbers.
    - Tests `tests/test_planner_gate_s18c.py` (bridge deck over a valley): W1 a straight-up view gets known 0 and is
      refused, and the gate equals R4's known exactly; W2 the candidates' b equals R7's b and a visible point 2 m from
      a real station (< 0.5 b = 2.88 m) is ruled out; W3 a tree with N0 gen 1, trunk step gen 2, ring-1 station gen 3
      5 m from N0 passes R3. 3 passed; NEG OK against 8984b0e (3 failed with the old `mould_plan.py`,
      `viewer_plan.py`, `tree_requirements.py`). With test_viewer_plan_s18, test_order_zone_s18, test_mould_s17:
      29 passed (130 s).
  - [x] 2 W4 re-plan of mexica b65 (`work/s18/mexica_b65`; the S18a tree moved to `work/s18/mexica_b65_s18a`).
    - Run 1 stopped after 92 s in `tp.plan`'s node gate (`check_up` on the original walk map: node 48 at z 17.2 over
      walk 47.3; the zone ground let it pass). Fix (commit 711669c): `ViewerMould.node_ok` also applies that test.
    - Run 2: **plan 84.7 s** (was 580 s unprofiled / 273 s profiled; the W2 pre-filter leaves fewer stations to
      score), requirement check 25.6 s, exact compare 51 s; peak 1.27 GB. Growth made 138 views, pruning kept 59 (the
      plan stops by itself: "bands 9..10 added no view"); gate blocked 10 removals; the exact pass dropped 0.
    - R-table (exact measure): R1 pass (0 not above walkable), R2 pass (Spearman gen 0.968 on phases, order 0.962),
      R3 pass (47 visible pairs closer than r, 0 gaps > 1 phase; T = 4 trunk generations), R4 pass (0 under the
      gate, min known 0.267, median 0.734, 0 sky views), R5 pass 0.911, R6 pass (0.5 in 9, R5 in 15 against 46 / 65),
      **R7 FAIL** (0 visible pairs closer than b / 2, min NN / b 0.391, max 3 views per station, but CV of NN / b
      0.988 > 0.35), R8 report 0.855, R9 pass 0.804, R10-R12 pass.

      | mexica, exact measure | his 65 | ours b65 (S18c) |
      |---|---|---|
      | coverage | 0.702 | **0.911** |
      | pair share | 0.448 | 0.804 |
      | tops share (R8) | 0.659 | 0.855 |
      | views to 0.5 | 46 | **9** |
      | views to 0.6 (R5) | 47 | **15** |
      | views / stations | 65 / 65 | 59 / 48 |
      | views per station | 1 x 65 | 1 x 38, 2 x 9, 3 x 1 |
      | FOV | 144 x 62, 113 x 2, 81 x 1 | 120 x 31, 144 x 17, 90 x 10, 81 x 1 (photo) |
      | pitch | level: +6 x 36, +2 x 15, +4 x 5, 9 others in -15..+3 | -45 x 27, +30 x 19, 0 x 10, +6 x 3 |

      Plan estimate against exact at k = 9 / 14 / 25 / 46: 0.568 / 0.651 / 0.743 / 0.864 against 0.515 / 0.593 /
      0.688 / 0.822.
    - **W4 verdict: FAIL, on R7's CV clause only.** It still beats his 65 (0.5 in 9 <= 46, R5 in 15 <= 65) and W2
      cost no coverage (0.911 against 0.907 for the S18a tree). Diagnosis (scratch script, same b as R7): W1 costs
      nothing measurable (0 views dropped by the exact pass, R4 min 0.267); W2's E3 / F1 removed the 25 close pairs
      and the R3 gaps; what is left is the spread of NN / b, which neither rule bounds from above. Ours: NN / b
      quantiles 0 / 10 / 25 / 50 / 75 / 90 / 100 % = 0.39 / 0.46 / 0.62 / 0.91 / 1.57 / 2.85 / 7.85; the tail is a
      few isolated stations (the one tier-1 station 7.85, tier 0 max 5.4), and the layers mix (tier 3 median 0.72,
      tier 0 1.06). Ground layer alone: CV 0.711; NN among mutually visible stations only: CV 1.019. His 65 under the
      same b: CV 0.608 (min NN / b 0.24, 85 % of his stations at D = max_dist), so his own set fails CV <= 0.35 too.
      CV <= 0.35 cannot be met by spacing rules that only set a minimum; it needs a lead decision (a CV over a capped
      ratio or per layer, a target spacing in growth, or dropping isolated stations at a coverage cost). Stopped here
      as the brief says; step 3 (splats-1 b120) not started.
  - [ ] 3 splats-1 b120 (not started: W4 failed). `scripts/proto/s18_show.py` now draws r = R7's b and R3's phases.
- Stage S18d (planner worker, 21.12.2026): X1-X2 in R7, W4 re-check, then X3 splats-1.
  - [x] 1 X1 and X2 (`tree_requirements.py`: `station_b` (R3 / R7's stations, b and layer = node tier, shared with
    `check_requirements`), `evenness_cv`, `r7_cv_ok`, `tree_evenness`; `scripts/proto/s18_evenness.py` ->
    `work/s18/evenness.json`).
    - X1 = CV of min(NN / b, 2) per layer, NN within the layer, weighted by station count; a layer with one station
      has no NN within it and is left out.

      | tree | X1 | per layer: n / CV | old CV (all stations, uncapped) | min / max NN / b |
      |---|---|---|---|---|
      | his 65, mexica | **0.355** | t0 2 / 0.0, t1 1 / -, t2 2 / 0.198, t3 7 / 0.333, t4 17 / 0.29, t5 36 / 0.419 | 0.608 | 0.243 / 2.83 |
      | ours S18c b65, mexica | **0.368** | t-1 1 / -, t0 24 / 0.402, t1 1 / -, t2 7 / 0.371, t3 15 / 0.311 | 0.988 | 0.391 / 7.85 |
      | rejected S16w b120, splats-1 | **0.006** | t-1 1 / -, t0 26 / 0.009, t1 10 / 0.0 | 0.543 | 0.427 / 8.47 |

    - X2 as first briefed could not work: his x 1.15 = 0.41 does not fail the rejected tree (0.006; on splats-1
      S16w's b is small, median 2.63 m against 11-12 m on mexica, so every station is >= 2 b from its layer's nearest
      and the capped CV is flat). Commit 39bc31e applied the fallback (CV clause report-only); the lead's **X2
      amendment** (his 65 is no reference) replaced it: **`CV_MAX` = 0.35** on X1 (more even than random). His 65
      (0.355) and S16w (0.006) are for reference only. The rejected tree's heaps are cross-layer (28 over 31) and per
      station, which a within-layer NN cannot see: it has 0 station pairs closer than 0.5 b, and its views per station
      are 4 x 18, 3 x 12, 2 x 3, 1 x 3, so R7's <= 3 views clause fails it.
    - Test `tests/test_r7_evenness_s18d.py`: a heap (3 pairs at 0.55 b plus 6 stations >= 2 b apart) has X1 0.57 and
      fails 0.35; an even 5 x 5 lattice at 1 b plus one station 18 b away has X1 0.19 and passes (old CV 2.3); two even
      layers at 1.2 b and 0.7 b give X1 0. 1 passed; NEG OK against 65dbca5 (failed with the old
      `tree_requirements.py`).
    - Re-check of the existing `work/s18/mexica_b65` tree (no re-plan; `s18_compare.py`, memguard peak 0.99 GB,
      119 s): every row as in S18c (coverage 0.911, 0.5 in 9, R5 in 15) except R7, which reads 0 visible pairs closer
      than 0.5 b, min NN / b 0.391, max 3 views per station, **X1 0.368 > 0.35** (ground 24 stations CV 0.402, tier 2
      7 / 0.371, tier 3 15 / 0.311; tiers -1 and 1 have one station each). **W4 verdict: FAIL, on R7's X1 clause
      only** (0.018 over; the ground layer carries it). By the X2 amendment: continue to step 2.
  - [x] 2 splats-1 b120 (`work/tree_s18_b120`; `s18_run.py splats1 --set max_views=120`, memguard). The session
    closed after the plan wrote tree.json (complete: 120 views, plan 471 s) and before its R check; the check ran on
    that tree with the new `s18_run.py --check-only` (70 s, peak 1.53 GB). No re-plan.
    - R-table: R1 pass (0 occupied, min clearance 0.53 m); **R2 FAIL** (check_order (a)-(d) 0 / 0 / 0 / 0, but
      Spearman gen 0.930 < 0.95, order 0.925; T = 1 trunk generation); R3 pass (18 visible pairs closer than r, 0
      gaps > 1); **R4 FAIL** (0 under the gate, min known 0.251, but median 0.495 < 0.5; 60 views under half known);
      R5 pass 0.790 (zone 7,727 m2); R6 pass (no reference: 0.5 in 42, 0.6 in 61); R7 pass (0 visible pairs < 0.5 b,
      min NN / b 0.521, max 3 views per station, X1 0.204: t-1 16 / 0.204, t0 21 / 0.091, t1 12 / 0.035, t2 28 /
      0.329, t3 26 / 0.238; old all-station CV 0.814); R8 report 0.716; R9 pass 0.690; R10-R12 pass.
    - Stats: 120 views at 103 stations; views per station 1 x 88 (trunk included), 2 x 13, 3 x 2; FOV 144 x 49,
      120 x 54, 90 x 16, 60 x 1 (photo); pitch -45 x 78, 0 x 23, +30 x 18, -90 x 1; stations per layer t-1 16, t0
      21, t1 12, t2 28, t3 26; 19 generations; views to 0.5 / 0.6: 42 / 61; pair share 0.690; plan 471 s, check 69 s.
    - Pictures (`work/tree_s18_b120/show/`):
      - `s18_top.png`: 0 visible pairs closer than r more than 1 generation apart (18 within 1); one heap where layers
        -1 / 1 / 2 / 3 stack on the same spot at (-15..-7, 10..19) (gens 2-5, e.g. 2.2 / 3.3 near (-13, 12) and
        3.1 / 10.1 near (-7, 18)); large areas with no station: the open centre around the trunk (nothing within
        about 12 m of it), the north-west (x < -30, y > 10) and the north (y > 25, two stations), all inside the zone.
      - `s18_side.png`: the layers sit at fixed heights (layer 3 at 12.8 m spans 17-44 m from the trunk in gens 3-18,
        layer 2 at 6.4 m is densest at 18-22 m with about 12 stations of gens 3-8), the down layer -1 scatters from
        3.2 to 11.8 m, and no station stands between 0 and 12 m from the trunk.
      - `s18_vps.png`: 87 x 1, 13 x 2, 2 x 3 (trunk excluded); no station carries more than 3 views, and the doubles
        are mostly in layers 2, 3 and -1.
  - [x] 3 splats-1 uncapped (`work/tree_s18`; `s18_run.py splats1`, no settings; memguard peak 1.72 GB, 181 s in
    all; no pictures, as briefed). The plan stopped by itself ("no stations beyond band 33").
    - R-table: R1 pass; R2 pass (Spearman gen 0.975, order 0.973); R3 pass (34 visible pairs closer than r, 0 gaps
      > 1); **R4 FAIL** (0 under the gate, min known 0.250, median 0.431 < 0.5; 103 views under half known); R5 pass
      0.899; R6 pass (0.5 in 42, 0.6 in 61, as b120: same order); R7 pass (0 pairs < 0.5 b, min NN / b 0.502, max 3
      views, X1 0.262); R8 report 0.843; R9 pass 0.798; R10-R12 pass.
    - Stats: 170 views at 151 stations; views per station 1 x 134, 2 x 15, 3 x 2; FOV 144 x 72, 120 x 74, 90 x 23,
      60 x 1; pitch -45 x 99, 0 x 32, +30 x 36, -90 x 3; stations per layer t-1 19, t0 44, t1 16, t2 34, t3 38;
      31 generations; plan 121 s, check 59 s. (The b120 plan's 471 s ran beside the mexica re-check and is not a
      clean timing.)
    - Left for the lead: R4's median known fails on splats-1 at both budgets (0.495 at b120, 0.431 uncapped) while
      every view clears the 0.25 gate; R2's Spearman fails only at b120 (0.930), where the budget cut keeps 2 of 8
      views of band 16 and drops later bands; W4 on mexica fails R7's X1 by 0.018 (ground layer CV 0.402).
- Stage S19 (planner worker, 21.12.2026): Y1-Y6 (+ Y6 amendment, Y8 mode) in code, then mexica, splats-1, verdict.
  - [~] 1 Y1-Y6 in code. Done (module notes in `viewer_plan.py`, "S19"):
    - Y1: settings `fov_deg` (0 = the photo's FOV if in 60-110, else 80), `fov_up`, `fov_down` (0 = fov_deg);
      `ViewerMould.resolve_fov` sets the trunk fill and the band schedule to it; `band_views` offers one FOV per
      station (VIEW_FOVS no longer used); the trunk's yaw-0 wide view that repeats the photo is dropped;
      `trunk_narrow` default 0 (validation now 0..4). Y8 `trunk_widen`: the photo pose takes `fov_deg`, so the first
      view (order 1) is the in-place widened frame and the real photo is not in the plan.
    - Y2: viewer defaults `node_views_min` / `node_views_max` 1 (aliases `views_per_station_min` / `_max`, max <= 3);
      extra views of a station differ in yaw by >= FOV / 2 (`yaw_ok`); `ViewerMould.spacing_at` refuses any station
      closer than 0.5 b (mean of the two) in 3D, any layer, seen or not, before E3 / F1. R7 now counts pairs closer
      than 0.5 b in 3D without the visibility test and limits views per station to min(3, node_views_max).
    - Y3: `admit` = known in [0.30, 0.85] and gain >= floor (trunk, steps, bands); `score` = gain x `prefer(known)`
      (1 at 0.5, 0.6 at 0.3, 0.3 at 0.85); above 0.85 only as a flagged `second_look` whose good pairs on targets
      nearer than the view's median depth reach the floor (`near_pair_gain`). Pruning's gate and the exact pass use
      0.30. R4 redefined: every view in [0.30, 0.85] against the earlier generations (flagged second looks allowed
      above), sky views fail, median in [0.40, 0.70].
    - Y4: `grow_round`: a round of a band takes at most `round_views_max` (12) views, first `round_anchors` (6;
      ours: the 6 of "6-12") anchors farthest-first (largest minimum 3D distance to every station so far), then by
      gain; known against the earlier rounds only (commit after the round); the trunk views and the trunk steps are
      gated in rounds too (`trunk_rounds`); one request per generation (`make_generations`). Rounds under 6 views
      happen when a band has fewer passing views (reported in `viewer.round_sizes`).
    - Y5: `look_back` after the bands: per 45 deg azimuth sector around the trunk, the band station farthest by
      geodesic distance is the far end; a free station within 2 b of it (geo >= far geo - b, passing spacing) or,
      with views_per_station_max > 1, the far end itself, looks at the trunk (pitch clamped -45..+30) if the view
      passes Y3 and the floor. `check_order` (b) leaves `look_back` views out (the closing round is not outward).
    - Y6: `viewer_cover.NEED_FACTOR` 1 (planner targets and R5 / R6 / R9), `NEED_FACTOR_REF` 2 reported by
      `s18_run.py` as `need_x2`; Y6 amendment: `evaluate` reports `coverage_at_detail` (vppd >= 15),
      `vppd15_share_of_covered`, `vppd24_share_of_covered`, vppd = f / cos^0.6 theta x (pi / 180) x viewer distance /
      camera distance of the best covering view. Not done: the GSD floor (30 mm/px) and the pair gain stop at R = 2
      in the planner's gain (the planner's pair gain already stops at the first good pair per target).
    - `s18_run.py`: R6's reference is his 65 on the same measure (need x 1), computed live; summary adds round
      sizes, look-back info, FOV, vppd shares and the x 2 reference.
    - Tests `tests/test_viewer_plan_s19.py` (one bridge-deck plan, tiers_up 1, no pruning): Y1 every generated view
      81 deg (the photo's), view_fov fallbacks; Y2 no station pair within 0.5 b (R7's b) in 3D over 2 layers, 1 view
      per station; Y3 admit refuses 0.2 and 0.9, every view's known in the window; Y4 every view's known equals the
      share against the earlier generations, anchors first in every round and each anchor's minimum distance >= that
      of every later pick of its round. 4 passed; **NEG OK** against 65a16e9 (4 failed with the old six files
      `mould_plan.py`, `viewer_plan.py`, `tree_plan.py`, `tree_requirements.py`, `viewer_cover.py`, `tree_order.py`).
    - **OPEN Y5 test** (strict xfail): on the short deck every free station near the 2 far ends is used or ruled out
      by spacing (`look_info` candidates 0), also with views_per_station_max 2. Next: a longer test scene, or check
      on the real scenes first whether `look_back` places views (summary `look_back`).
    - Old tests updated: `test_viewer_plan_s18.py::test_v2_the_144_candidate_is_chosen_when_it_covers_more` skipped
      (S18 V2 superseded by Y1); `test_mould_s17.py::test_every_view_half_known_at_its_turn` now asserts the reach
      mould's S17 gate on R4's min known (R4's pass is the S19 window); its GATE-0 contrast was dropped because on
      R4's per-generation known the GATE-0 plan's min is 0.255 and did not separate (open: find a contrast). Suite
      s19 + s18 + s18c + s18d + order_zone_s18 + viewer_cover + mould_s17 before these two edits: 34 passed,
      2 failed (these two), 1 xfailed (81.6 s); after them the two files were rerun only by the two tests.
  - [x] 1b (S19b worker) the gain finished:
    - GSD floor `viewer_cover.GSD_FLOOR_M` 0.030: the measure's vppd = (pi / 180) x viewer distance / max(GSD at the
      target, 30 mm), GSD = camera distance x cos^0.6 theta / f; so a viewer nearer than 25.8 m never reaches vppd 15.
      In the planner the need is floored at 30 mm too (`tneed`, `tree_measure`), a guard only: the need at x 1 is
      >= 80 mm/px (G_MIN 20 mm x 2^2 octaves), so the planner's coverage gain never rewarded finer GSD.
    - Pair stop at R = 2 (`viewer_plan.PAIR_R`): the pair gain, the second look's `near_pair_gain` and the plan's
      `tpair` count only a target's second covering view; a third view gains nothing. Not changed: R8's measured pair
      share (`viewer_cover.pair_mask`, any pair among the first 48 views) and `prune_viewer`'s pair check (first 8).
      The lane Q "<= 2 x the best view's GSD" clause of the pair is not in the gain.
    - Test `tests/test_gain_s19.py::test_gsd_floor_and_pair_stop_at_r2` (hall: 2 cameras at ~2 mm/px cover 0.02+,
      at detail 0; a 20 deg third view of a 2-view target gains 0 and sets no pair). 1 passed. **NEG OK** against
      ffe0986 three ways: both files (at detail 0.0175 != 0), `viewer_cover.py` alone (same), `viewer_plan.py`
      alone (gain 1.0 instead of 0.25 of the weight).
    - `s18_compare.py`: R6's reference is his 65 measured live at need x 1 (as `s18_run.py`), and the rows carry
      coverage at detail and the vppd 15 / 24 shares.
    - Suite (gain_s19, mould_s17, order_zone_s18, planner_gate_s18c, r7_evenness_s18d, viewer_cover,
      viewer_plan_s18, viewer_plan_s19; no Blender): **36 passed, 1 skipped, 1 xfailed in 66.8 s**.
    Runs: `bash work/s19logs/runs.sh "name:scene:out[:key=value]" ...` (memguard 3 GB / 2 GB free, retries 15 min),
    sequential for clean timings; logs `work/s19logs/<name>.log`; tables `scripts/proto/s19_table.py <dirs>`.
  - [x] 1c (S19b) **prune / exact-gate cascade found and fixed** (commit 0fab083). First runs (pre-fix summaries in
    `work/s19/pre_fix/`): mexica grew 106 views (plan coverage 0.866), pruning left 55 by its in-order cell model of
    known, then the exact per-generation gate (Y4, R4) dropped 26 more in a cascade: 29 views, coverage x 1 0.606, R9
    FAIL 0.30. splats-1 grew 449 (plan 0.919), pruned 248, the exact gate dropped 191: **10 views**, coverage 0.167.
    Cause: `prune_viewer`'s gate counted views of the same generation as known. Fix: `prune_viewer(gate_fn=...)`, the
    drop is allowed only if no kept view newly falls under 0.30 on `exact_gate_known`. mexica after the fix: exact
    gate drops 0. Not verified by a test (no call budget left): a bridge-deck test with pruning on asserting
    `exact_gate_dropped == 0`, with a negative control against 42db54d, is left.
    Also `look_back` now counts why candidates fail (`below_floor`, `known_below`, `known_above`, `refused_exact`).
  - [x] 2 mexica from his frame 0 (`work/s19/mexica`, `work/s19/mexica_b65`, his 65 `work/s19/his65`). The 65 cap does
    not bind: both plans are the same 60 views.
    - His 65 against ours (need x 1 unless said): coverage 0.3735 vs **0.8083**; x 2 0.7016 vs 0.8265; coverage at
      vppd >= 15 0.0167 vs 0.0513; >= 15 share 0.0447 vs 0.0635; >= 24 share 0.0047 vs 0.0056; pair share 0.1253 vs
      0.5465; views to 0.5 / 0.6 at x 1: his never (0.37 at 65) vs 23 / 32; at x 2: 46 / 47 vs 22 / 29. R6's
      reference falls back to 65 because his set never reaches 0.5 or R5 at x 1.
    - R-table (both runs): **R1 FAIL** (2 stations not above walkable ground; 0 occupied, min clearance 0.515 m),
      R2 pass (Spearman ok, (a)-(d) 0), R3 pass (22 visible pairs closer than r, gen gaps 0), R4 pass (min 0.300,
      max 0.841, median 0.482), R5 pass 0.808, R6 pass, R7 pass (0 pairs < 0.5 b in 3D, X1 CV 0.283, 1 view per
      station), R8 reported FAIL (tops 0.726), R9 pass (pair 0.5465 >= 0.35).
    - Stats: 60 views, 57 stations (56 x 1, the trunk x 4), 19 generations, 15 band rounds of 7, 4, 12, 12, 9, 1, 11,
      8, 2, 12, 5, 2, 10, 3, 1 (before pruning; 99 band views + trunk); **look-back 0 views**: 8 far ends, 140
      candidates, 88 under the gain floor, 12 known < 0.30, 40 refused by the exact cast, 1 above 0.85. FOV 81 x 60;
      pitch -90 x 1, -45 x 28, 0 x 18, +6 x 4 (trunk), +30 x 9; plan 48.2 s (b65 53.9 s), check 11 s. Stop: bands
      9..10 added no view (gain floor 0.001 and the window).
  - [~] 3 splats-1 runs done after the fix (`work/tree_s19` 301 s, `work/tree_s19_b120` 342 s, memguard peak 1.69 GB;
    both grew 449 views at plan coverage 0.919, pruning dropped 245, exact gate 0). FOV 60 (the photo's) on every view.
    - Uncapped (204 views): R1 pass (0 not above walkable, min clearance 0.504 m), R2 pass (Spearman gen 0.997),
      R3 pass (20 visible pairs closer than r, gen gaps 0), R4 pass (median 0.421, 2 flagged second looks above
      0.85), R5 pass 0.7799, R6 pass (0.5 in 88, 0.6 in 121; no his reference), R7 pass (0 pairs < 0.5 b, X1 CV
      0.261), R8 reported FAIL (tops 0.628), R9 pass (pair 0.5659). x 2: 0.7815. Coverage at vppd >= 15 0.0508; >= 15
      share 0.0651, >= 24 share 0.0104.
    - b120: R1-R4 pass (R3 9 pairs closer than r), **R5 FAIL 0.5983** (< 0.60 by 0.002), **R6 FAIL** (0.6 never
      reached in 120), R7 pass (X1 CV 0.240), R8 reported FAIL (tops 0.453), R9 pass (0.3954). Coverage at vppd >= 15
      0.0387; >= 15 share 0.0647, >= 24 share 0.0107. Budget cut after 114 views (whole generations) + 6 of 7 of band
      14 round 1.
    - Stats: uncapped 204 views at 204 stations (1 each), 53 generations; b120 120 at 120, 30 generations; 59 band
      rounds before pruning (sizes 1-12, 449 grown); look-back **2 views** (8 far ends, 275 candidates: 186 under the
      gain floor, 34 refused by the exact cast, 25 above 0.85 at the coarse cast); pitch uncapped -90 x 2, -45 x 74,
      0 x 75, +30 x 53, b120 -90 x 1, -45 x 42, 0 x 46, +30 x 31; plan 177.6 s uncapped (<= 180, by 2.4 s), **217.3 s
      b120 (> 180)**; check 71-74 s.
    - Left: pictures (s18_show, system python, into `work/tree_s19/show/` and `work/tree_s19_b120/show/`) and the
      one-sentence checks; then R1's 2 stations not above walkable on mexica (pruning used to drop them).
  - [ ] 4 verdict (so far: mexica fails R1 only; Y5 places 0 look-back views on mexica, mostly under the gain floor),
    [ ] 5 Y8 sweep.
- Stage S19c (planner worker, 21.12.2026): pictures, pruning-fix test, R1 on mexica, b120 time, Y7 verdict, Y8 sweep.
  - [x] 1 Pictures (no re-plan): `s18_show.py` into `work/tree_s19_b120/show/`, `work/tree_s19/show/`,
    `work/s19/mexica/show/`; numbers by the new `scripts/proto/s19_y7pics.py <plan> <grid>` (system python: heaps =
    XY clusters of >= 3 stations within 0.5 b, b = median R7 b; empty = zone share whose nearest station is > b away,
    i.e. inside an empty disk wider than 2 b; R3 open pairs as s18_show).
    - splats-1 b120 (b 2.54 m): no heap of the S18 kind (1 XY cluster of 3 stacked stations at (8.3, -9.3), the rest
      single or vertical pairs), but the plan fills only the middle of the 7728 m2 zone: 83 % of the zone (6427 m2) is
      farther than b from any station, worst 22.6 b at the south-west edge; 0 open pairs more than 1 generation apart
      closer than r (9 within one).
    - splats-1 uncapped (b 3.18 m): the same single 3-stack, the west and south now filled, yet 56 % of the zone
      (4304 m2) is still farther than b, worst 9.6 b in the north arm (-11.4, 60.9); 0 open generation-gap pairs (20
      within one).
    - mexica uncapped (b 6.03 m): 8 XY stacks of 3-4 stations (layers on one spot, e.g. (12.2, 5.0), (2.6, -14.4)),
      17 of 57 stations outside the zone (x -27 at y 9-15 and y 50-60), the south arm (y -15 to -38) empty: 18 % of
      the zone (270 m2) farther than b, worst 4.5 b at (-19.4, -37.6); 0 open generation-gap pairs (22 within one).
    - **Y7 "no empty area > 2 b" cannot hold on splats-1 by count:** covering 7728 m2 so that no point is farther than
      b from a station needs >= area / (2.6 b^2) stations (hexagonal covering): 461 at b120's b, 294 at the uncapped
      b, against 120 and 204. On mexica it needs 16 against 57, so its empty south arm is a planner gap.
    - Clearest splats-1 b120 top view: `work/tree_s19_b120/show/s18_top_zoom.png` (the middle x -33..38, y -31..32 m of
      `s18_top.png`, 2x, labels readable; legend and colour bar are in the full picture).
  - [x] 2 Pruning-fix test `tests/test_prune_gate_s19c.py` (slow, `-m slow`; skipped without the s17-calib mexica
    grid): mexica from his frame 0 at default settings, pruning drops > 0 views and `exact_gate_dropped == 0`.
    1 passed in 55.7 s; **NEG OK** against 42db54d (`viewer_plan.py`: 106 grown, exact gate dropped 26). The bridge
    deck could not serve: 8-10 views, old and new code both prune 0-4 and the exact gate drops 0 at
    prune_min_weight 0.002-0.1.
  - [~] 3 R1 on mexica. Cause: not stations but **camera origins** (R1 tests both): a view's origin is `tp.OFFSET`
    0.3 m ahead of its station; N59 (tier -1, gen 13, yaw 90) stood just off the deck edge, its origin 1.3 m under the
    deck (zone ground 9.14 m, origin 7.83 m); N97 (tier 2, gen 19, yaw 45 pitch -45) origin 4.8 m under a ledge
    (34.89 vs 30.09 m). Fix: `ViewerMould.node_ok` also applies R1's test (above the zone ground, a missing walk fails)
    at `viewer_plan.R1_PROBES` (the station, 0.3 m down, 8 points 0.3 m out and 0.3 m down). Test
    `tests/test_r1_origin_s19c.py` (bridge deck: a tier -1 station 0.1 m off the deck edge is refused, 2.5 m off it
    passes): 1 passed; **NEG OK** against 08f5e7d. s19 + gain_s19 + order_zone_s18: 6 passed, 1 xfailed.
    - [x] Re-plan mexica uncapped into `work/s19/mexica` (old summary in `work/s19/pre_r1/`): **R1 pass** (0 not
      above walkable), R1-R7, R9-R12 pass, R8 reported FAIL (tops 0.676). 59 views at 56 stations (55 x 1, the trunk
      x 4), 19 generations, 17 band rounds; coverage x 1 **0.8047** (was 0.8083), x 2 0.8172; at vppd >= 15 0.0501,
      >= 15 share 0.0623, >= 24 share 0.0054; pair 0.5631; views to 0.5 / 0.6: 21 / 30 (x 2: 20 / 29); R3 21 visible
      pairs closer than r, gen gaps 0; R4 3 flagged second looks above 0.85; look-back **1 view** (117 candidates: 63
      refused by the exact cast, 14 under the floor, 12 above 0.85); plan **51.2 s**, check 11.2 s, memguard peak
      1.13 GB. The 65 cap still does not bind (59 < 65), so mexica_b65 was not re-run.
    - The R1 fix also moves splats-1 (R1 already passed there): b120 re-planned with it (`work/tree_s19_b120`, old
      summary `work/s19/pre_r1/b120_r1_summary.json` is the new one, the S19b numbers are in Status above) grew 454
      (was 449), 28 generations (was 30), coverage x 1 **0.5768** (was 0.5983, -0.0215), plan 167.3 s. The probes are
      conservative (0.3 m out AND 0.3 m down at once; a real origin is 0.3 m out at pitch 0, 0.21 / 0.21 at -45, 0.3 m
      down at -90). Open: probes on the real pitch set may win part of the 0.02 back.
  - [x] 4 Splats-1 b120 time. Profile (`s18_profile.py --scene splats1 --set max_views=120`, `work/s19/prof_b120/
    profile.txt`, top 25 by cumulative and own time): plan 173.5 s under the profiler; own time `tree_plan.march`
    64.7 s (7257 calls), `station_vis` 13.0 s, `clearance` 13.5 s, `builtins.sum` 10.6 s; cumulative `grow_bands`
    114.6, `cast_rays` 60.2, `station_vis` 41.8, `band_views` 40.5, `try_emit` 33.1 (3116 calls), `place_trunk`
    33.5, `viewer_zone` 18.9 s. The 217 s of S19b was not reproduced (167.3 s clean before the cut, same code as the
    profile); it was probably other lanes' load.
    - Cut: `try_emit` keeps each candidate's full cast (`ViewerMould.full_cache`, exact byte keys, FIFO 1500): a
      candidate refused in one round is retried in later rounds with the same pose and its cast is geometry only.
      mexica: 724 of 2003 full casts reused, **plan identical** (59 views, same positions, coverage 0.8047, 21 / 30),
      plan 51.2 -> **39.2 s**. splats-1 b120 (`work/s19/b120_cache`): **identical** (120 views, 28 generations, plan
      curve 67 / 94, coverage x 1 0.5768), plan 167.3 -> **133.2 s**, memguard peak 1.75 GB (was 1.69).
    - **R5 at b120: 0.5768, does not reach 0.60** (R6 FAIL too: 0.6 never reached in 120; to 0.5 in 92).
    - `tree_requirements` now also writes `measures.viewer_curve` (coverage after k views) for the Y8 sweep.
  - [x] 5 **Y7 verdict: not met on either scene; the rows and the time pass, the pictures do not** (picture numbers by
    `s19_y7pics.py` on the final trees `work/s19/mexica_cache`, `work/s19/b120_cache`).
    - mexica uncapped (59 views at 56 stations; the 65 cap does not bind, so cap = uncapped): R1-R4 pass (R3 21
      visible pairs < r, gen gaps 0; R4 min 0.301, median 0.432), R7 pass (0 pairs < 0.5 b in 3D, X1 CV 0.306 <=
      0.35), R9 pass (0.563). Reported, ours vs his 65 at need x 1: R5 0.8047 vs 0.3735; R6 0.5 / 0.6 in 21 / 30 vs
      never in 65; R8 FAIL tops 0.676 (his tops not measured here). Time 39.2 s. Pictures: generation gaps in the open
      0 (pass); **heaps FAIL**: 7 XY stacks of 3-4 stations within 0.5 b (layers on one spot; Y2's 3D 0.5 b rule
      lets vertical stacks through); **empty FAIL**: 29 % of the zone (448 m2) farther than b (5.6 m) from any
      station, worst 5.5 b at the north-east arm tip (30.7, 50.6), the south arm unvisited.
    - splats-1 b120: R1-R4 pass (R3 6, gen gaps 0; R4 min 0.300, median 0.423), R7 pass (0, X1 CV 0.238), R9 pass
      (0.375). Reported: **R5 FAIL 0.5768**, R6 FAIL (0.5 in 92, 0.6 never), R8 tops 0.441; his 65 has no splats-1
      reference. Time 133.2 s (pass). Pictures: generation gaps 0 (pass); heaps: 1 stack of 3; **empty FAIL**: 84 % of
      the zone (6458 m2) farther than b (2.47 m), worst 24.8 b at the south-west edge.
    - splats-1 uncapped: the sweep's `s60` run (step 6) is its fresh run; before the R1 fix: rows pass, 177.6 s, 56 %
      of the zone farther than b.
    - **Why the empty check cannot pass on splats-1 as written:** with N stations the smallest possible worst gap in
      a 7728 m2 zone is about sqrt(7728 / (2.6 N)): 4.98 m at N = 120 (2.0 b) and 3.82 m at N = 204 (1.2 b), so
      empty disks wider than 2 b are forced by the budget; the rule needs a budget-scaled radius (lead decision). On
      mexica (16 stations would cover the zone) it is a real planner gap: the bands stop when the gain floor and the
      Y3 window refuse the far arms (stop "bands 9..10 added no view").
  - [x] 6 **Y8 FOV sweep** (`work/s19/sweep/<run>`, uncapped, code of 2da4079; table by
    `scripts/proto/s19_sweep_table.py N label=dir ...`; "photo" = the default `fov_deg` 0; w = `trunk_widen`).
    mexica (photo 81 deg; "photo81" is `work/s19/mexica_cache`):

    | run | FOV | views | cov x1 | to 0.5 / 0.6 x1 | (x2) | cov vppd>=15 | >=15 share | cov at 65 | plan s |
    |---|---|---|---|---|---|---|---|---|---|
    | photo81 | 81 x 59 | 59 | 0.8047 | 21 / 30 | 20 / 29 | 0.0501 | 0.0623 | 0.8047 | 39.2 |
    | f80 | 80 x 65 + photo | 66 | 0.8145 | 21 / 31 | 19 / 24 | 0.0552 | 0.0678 | 0.8132 | 45.6 |
    | f100 | 100 x 56 + photo | 57 | 0.8221 | 16 / 30 | 12 / 19 | 0.0278 | 0.0338 | 0.8221 | 36.6 |
    | f120 | 120 x 63 + photo | 64 | 0.7906 | 25 / 34 | 10 / 15 | 0.0257 | 0.0325 | 0.7906 | 44.5 |
    | f120w | 120 x 69 | 69 | 0.7973 | 35 / 41 | 11 / 19 | 0.0311 | 0.0390 | 0.7806 | 39.7 |

    splats-1 (photo 60 deg; "photo60" is the fresh uncapped run, R1 fix and cache):

    | run | FOV | views | cov x1 | to 0.5 / 0.6 x1 | (x2) | cov vppd>=15 | >=15 share | cov at 120 | plan s |
    |---|---|---|---|---|---|---|---|---|---|
    | photo60 | 60 x 218 | 218 | 0.7947 | 92 / 131 | 92 / 130 | 0.0519 | 0.0653 | 0.5758 | 131.1 |
    | f80 | 80 x 129 + photo | 130 | 0.6153 | 78 / 124 | 67 / 104 | 0.0247 | 0.0402 | 0.5923 | 99.2 |
    | f100 | photo only | 1 | 0.0246 | - / - | - / - | 0.0012 | 0.0509 | 0.0246 | 50.5 |
    | f120 | photo only | 1 | 0.0246 | - / - | - / - | 0.0012 | 0.0509 | 0.0246 | 50.4 |
    | f120w | 120 x 194 | 194 | 0.8105 | 90 / 115 | 45 / 70 | 0.0188 | 0.0232 | 0.6223 | 99.3 |

    - Rows: R1-R4, R7, R9 pass on every run except mexica f120 (R4 FAIL) and splats-1 f100 / f120 (R9 FAIL; the
      plan is the photo alone: against a 60 deg photo no 100 / 120 deg view has known share >= 0.30, so Y3 refuses
      every first view; only `trunk_widen` starts a wide plan). vppd >= 24 share: mexica 0.0054 (81) / 0.0059 (80)
      / 0.0026 (100) / 0.0029 (120) / 0.0064 (120w); splats-1 0.0101 (60) / 0.0052 (80) / 0.0034 (120w).
    - **Answer: a wider FOV does not reach the same detailed coverage with fewer views; it reaches coverage only at
      coarser detail.** Coverage at vppd >= 15 falls from 0.050-0.055 (80-81 deg) to 0.026-0.031 (100-120 deg) on
      mexica and from 0.052 (60 deg) to 0.019 (120w) on splats-1, while the wide runs need about as many or more
      views to 0.5 / 0.6 at need x 1 (mexica 16-35 / 30-41 against 21 / 30; splats-1 120w 90 / 115 against 92 /
      131) and win clearly only at need x 2 (mexica 10-12 views to 0.5 against 20).
    - The splats-1 photo60 run (218 views) is the step 5 uncapped check: rows pass, plan 131.1 s.

## Cost notes
- S19c planner worker (about 30 calls after the outage, 45 before): most turns went to the R1 cause (3 probes of
  the tree) and to finding where the coverage curve was dropped for the sweep (4 greps and reads); waiting on runs cost
  4 calls. A docs/agent-map.md entry for "where R rows read the plan" and keeping `viewer_curve` in req.json from the
  start would have saved 5-6 turns; the outage message asked to re-run a profile that had in fact finished (checking
  the files first saved the 4-minute rerun).
- S19b planner worker (about 45 calls): most turns went to reading the gain and measure code by slices (5 reads) and
  to the prune / exact-gate cascade, found only after the first full batch (killed and rerun). Checking
  `prune.exact_gate_dropped` on the first finished plan before queuing the rest, and a docs/agent-map.md entry for the
  viewer planner's gain / prune / gate hooks, would have saved 4-5 turns; splats-1, pictures, verdict and sweep left.
- S19 planner worker (about 48 calls): most turns went to reading the mould planner and viewer planner by slices
  (about 8 reads) before writing Y1-Y6, and to the Y5 test on the bridge deck, which has no free station near its far
  ends. A docs/agent-map.md entry for the mould hooks and a larger synthetic test scene ready for plan-level tests
  would have saved 5-6 turns; the runs (steps 2-4) and the Y8 sweep are left for the next worker.
- S18d planner worker (about 45 calls): most turns went to waiting on background runs in 170 s foreground loops (the
  mexica re-check twice, because the lead's X2 amendment arrived after the first re-check had started, and the
  splats-1 plan, whose R check was lost when the session closed) and to redoing X2 after the amendment. Making
  `s18_run.py` write tree.json and req.json in separate steps from the start (now `--check-only`), and waiting for a
  pending lead decision before starting a 2-minute check that depends on it, would have saved 4-5 turns.
- S18c planner worker (about 40 calls): most turns went to reading the mould planner and requirement code to find where
  the gate, b and generations live (6 slices), and to one wasted mexica run that died on `tp.plan`'s node gate after
  92 s. Running the new planner once on the hall or bridge test scene through `tp.plan` (which applies the node gate)
  before the mexica run, and a map of the mould planner's hooks in docs/agent-map.md, would have saved 3-4 turns.
- S18b planner worker: most turns went to waiting on 10-minute profiled mexica plans (3 runs, each 3-4 polls of the
  180 s foreground limit) and the first exact-cut round, which kept the result identical but saved only 40 s because
  the profile had hidden einsum inside view_targets. Profiling a 2-band slice of the plan (a `max_bands` setting)
  instead of the whole plan, and reading the tottime list before choosing cuts, would have halved the waits.
- S18a planner worker: most turns went to step 1's design inside the 1,000-line mould planner (subclass hooks for
  gains, rays, FOV candidates and pruning) and to one contaminated test run (the negative control swapped files
  while the old suite was importing them). Running the negative control before starting any background suite, and
  timing one real mexica plan right after the hall smoke (the hall took 38 s), would have saved 2-3 turns.
- S17d planner worker: most turns went to waiting for background runs (the 180 s foreground limit makes each wait a
  turn; the E6 sweep, about 4 min per aggressive config, took 6 waits before the lead dropped it) and to one wasted
  start (memguard ran the system `python` without OpenEXR; pass the venv interpreter inside memguard). Timing one
  aggressive prune on the real grid before launching 12 configs, or growing once per `tiers_up` and pruning three
  ways in one process, would have cut the sweep from ~45 to ~15 minutes.
- S17c planner worker (steps 1-3): most turns went to reading the planner, prune and requirement code (6 slices) and
  to the second real run: the first "uncapped" run stopped at the S16 safety cap after band 10. Printing the stop
  reason of a hall plan with E1 against S17b's grown count (1,457, just under 1,500) before the real run would have
  caught the cap in one turn; the runner script with a retry loop and a summary script kept each run to one call.
- S17b planner worker: most turns went to step 1 (reading the 520-line planner, the H10 port and two contrast fixes
  in the S17a test that D4 broke) and to two failed real-run starts (the node gate, a wrong path to tree.json). A
  diag script that prints the R rows for several prune settings in one run saved 3 runs; checking `check_up`'s
  per-node rule against the candidates before the first real run would have saved one.
- S17a planner worker: most turns went to reading the S16 planner, order check and grid API (about 10 slices) before writing; the code, tests and real runs took one command each. The first real run showed the S5 starvation in 7 s; a scratch run of the S5 gate on the photo alone (share of trunk and band-1 views >= 50 % known) before building the bands would have found the rule conflict in one turn.
- S16f stage-9 planner worker: most turns went to L1. It took three real-grid probes to learn that the NE "plateau" is level ground behind a barrier that no outside height sees, and four tries to build a synthetic scene where only an up-tier node sees the plateau (the lip height, then the up tier over the plateau eating the food). Probe 3's one question (can any point at +0..+10 m outside see the parentless spots?) asked first would have settled L1 in one run. Checking first whether the old code already allows the rule (it did) would have planned the mutation control from the start. Steps 3-5 did not fit.
- S16h stage-8 planner worker: most turns went to finding why the wave ran out of candidates (3 diag runs and a scratch check before the exact-column `ground_below` rule showed up; printing per-filter pass counts of `build_candidates` against the valid lattice in the first diag would have found it in one run) and to memguard refusals ("only 2.0 GB free", one retry loop each). The `--set` override in the diag made each setting experiment one command; the stage did not fit 30 replies (steps 2b-4 left).
- S16e stage-7 planner worker: most turns went to the step-2 scenes (cliff, shrink scan, maze) and to a scratch script that failed to import because the shared venv's editable install points at the blender-panel worktree (scripts need `PYTHONPATH=<worktree>`); the K1 change, the sweep (12 s) and the three plans (3-4 s each) took one command each. Running the cheap real runs first and the scene tests last, and checking what `show` draws before planning the pictures, would have left room for step 4's pictures.
- S16d stage-6 planner worker: most turns went to designing the relay rule (what "food beyond, through a corridor" means when corridor walls are themselves food) before any scene existed; a scratch maze printing food per candidate in turn 2 would have shown that a straight corridor never needs a relay and saved ~3 turns. The real b120 try was one command (memguard, 3 s); the H8 maze, shrink and cliff tests did not fit the 30-reply budget.
- S16d planner worker: most turns went to reading the 1,900-line planner and to synthetic test scenes failing for scene reasons (grid bounds cut the up tier at 4.1 m in a 3 m hall; a plain before a trench stopped the wave). A scene checklist (bounds cover every tier, the gate passes, the wave reaches the feature) printed by one scratch script before writing the asserts would have saved ~3 turns; two mid-stage requirement additions (H7, H8-H10) took ~4.
- S16 stage 2 worker: most turns went to the synthetic-room stall. The reach fix the lead suggested did not change it (reach was already all 1,258 surface cells). The cause was the 26-neighbour normal on one-voxel floors. One diagnostic script printing uncovered cells by z bin and the normal per hit at the start would have found it in one turn. One turn was lost to a stray `cat > /dev/null` that blocked a background run on stdin.
- S16 planner worker: most turns went to the E1 gate, whose lead thresholds failed on the real scene: 4 measuring runs (global, per radius, per tile, photo scan). Computing all candidate statistics for both frames in one script at the start would have saved ~3 turns; the 4-minute photo scan should have run at 128 px from the start.
- S16 stage 4 planner worker: most turns went to building the jump machinery (grid format 3, lattice, Dijkstra jumps) before checking its premise; the diagnosis's d3 ("joined by the lattice") was joined to any node, not to the trunk, and jumps did not raise coverage. Running the diag on a cheap prototype (jumps from a scratch subclass, no format change) first would have shown that in 2 turns.
- S16b planner worker: most turns went to F4 speed (about 10 profiling rounds of march and queue variants, one context reset). Per-ray tricks gave little; the time was per march call and per step (numpy overhead on 1-15 k rays). A first profile counting calls x iterations, not rays, plus a knob script (`prof_plan.py` with module constants from JSON) from the start would have saved ~5 turns. The Blender-lane bug and memory request cost ~4 more; a binding-budget test in F5 would have caught the `overlap_frac` crash.
