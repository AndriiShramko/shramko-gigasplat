# Growth as a tree (S14): his method, tested free on a real 3DGS scene

Lane note for stages S14a and S14b. Branch `growth-planner`, worktree `C:\dev\gigasplat-wt\growth-planner`.

## Why

The maintainer rejected rounds 1–3 (21.12.2026). His words, verbatim: vault `01 - Projects/Shramko Gigasplat/Бриф Андрія — Shramko Gigasplat (дословно).md`, section «2026-12-21, после плана раунда 3: метод роста деревом». In short:

- **What was wrong.** Our planner picked views by their known share (window 0.35–0.85, then 0.6–0.8), scattered along his walk. R3-2 looked backwards from another place. The views shared almost nothing with earlier views, so the fusion did not line up with the real scene. All cameras of a round had one colour, so the order could not be read.
- **His method.** Start at the first frame, the photo, which looks forward. Right away generate right, left, up and down (and back) from about the same place, with a small offset for parallax, so every direction around that point is covered. Use a narrow angle here and a wide one further on. Then walk a little into one of the new side views, for example the right one. There generate forward, right, left, up, down and back again. Branch on like the limbs of a tree, the way mould spreads through a maze.

For this test we spend no World Labs credits. A view is "generated" by rendering the real scene from that camera:

- the scene: `C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\splats-1.ply`;
- 2,000,000 splats, SH0 only (x y z, scale_0..2, rot_0..3, opacity, f_dc_0..2);
- made by World Labs from the photo `Gemini_Generated_Image_0d136f12918e8779.jpeg` in the same folder (2720×1530).

He wants to check whether we placed the cameras as he described. He also wants a slider: at the far left it shows only the first generated picture, and each step to the right adds the next one, until the whole tree with trunk and branches is visible.

## The method as we build it (lead's decisions, do not re-decide)

1. **Node 0** is the photo camera. Find its pose and FOV in the PLY:
   - World Labs puts the input camera at the origin. Read the axis convention in `C:\dev\ext\worldlabs-skills` and `C:\dev\ext\atlas-addon\src`.
   - Prove the pose by rendering from it and comparing side by side with the photo.
   - View #1 is the photo itself, and it is not generated.
2. **Order inside a node:** F, R, L, U, D, then the ring on toward B.
   - Every new view must have **40–70 % of its pixels already known** at the moment it is generated, with a target of about 50 %.
   - Pick each rotation step to hit that share (yaw for R/L/B, pitch for U/D).
   - Where one step cannot reach B with that overlap (the narrow FOV at node 0), insert intermediate views in ring order: R, L, U, D, R2, L2, …, B.
   - **Skip rule.** A view that is already more than 90 % known adds nothing and is skipped. It is recorded as skipped and gets no order number.
   - **Not allowed:** a view below 40 % known. Insert an intermediate view instead.
3. **Known share** is measured on the real scene, never guessed.
   - A pixel of the candidate counts as known if its surface point (from the candidate's depth render) is visible, by a z-buffer test with a tolerance, in at least one earlier generated view (the photo included).
   - Sky or empty pixels (no depth) are reported separately and do not count.
4. **Small parallax offset.** Each view around a node sits 0.2–0.4 m from the node centre, shifted toward its viewing direction, like a head turning and leaning. It is still "the same place".
5. **FOV.** Node 0 uses the photo's FOV and aspect (narrow). Every later node uses 90° horizontal with the same 16:9 aspect (wide).
6. **Children.**
   - From each node, walk into each generated horizontal view in the order F, R, L, B, and never into U or D.
   - Step = 30 % of the free distance along that view's axis (median depth of the central 20 % of the view), clipped to 0.5–3 m.
   - Walk only if the free distance is at least 1.5 steps: the tree does not grow through walls.
   - Make no child within 0.6 steps of an existing node. This also stops walking back into the parent.
   - A child's forward is the direction of the view it walked into.
   - **The child's F view** comes first and overlaps that view strongly. Then R, L, U, D, B relative to its forward, under the same overlap rules. At a child, B usually looks at known space and gets skipped: that is expected.
7. **Order across nodes is breadth-first (BFS).** All views of node 0 come first. Then node 0's children in F, R, L, B order, then their children.
   - Cap for this demo: depth 3, at most 15 nodes, at most 90 generated views. Note in Status where the cap cut the tree.
8. **Numbers.**
   - Every generated view gets an order number 1..N, and the photo is #1.
   - Its colour comes from one sequential colormap over 1..N (turbo or viridis, early = cold, late = warm). The same colour is used everywhere: pictures, Blender, contact sheet.
   - Branch lines (parent node to child node) form the trunk and limbs.

## Outputs (all data under gitignored `work/tree/`; never commit the PLY, the renders or blends)

### S14a: planner and renders, no Blender
Script `scripts/proto/growth_tree.py` with the commands `plan`, `render`, `show`, `check`.

- `work/tree/tree.json`. Nodes are `{id, parent, depth, position, forward}`. Views are:
  - `{order|null, id e.g. "N2-R", node, dir, parent_view, fov_h, w, h, known, empty, skipped, image}`;
  - the camera as a 4×4 camera-to-world matrix in the PLY frame **and** in the Blender frame, converted with `gigasplat/blender/axes.py`, so S14b places them without any conversion of its own.
- Renders at 640×360 per generated view: `work/tree/views/NNN_<id>.png` plus depth. Use the numpy oracle `gigasplat/geometry/render.py`.
  - Cull to the frustum first, and subsample only if a render takes over 20 s. Picture quality is secondary: placement and overlap are the point.
  - Do not install torch or gsplat.
- Pictures in `work/tree/show/`:
  - `t0_photo_vs_render.png`: the photo next to render #1 (pose proof);
  - `t1_top.png`: top view of the scene points, each view as a coloured wedge with its number, branch lines, node ids;
  - `t2_sheet.png`: all renders in order, each tile with number, node-dir, known % and a colour bar;
  - `t3_growth.gif`: the top view, step by step 1..N, readable on a phone;
  - `t4_side.png`: a side view, so U and D can be read.
- `check` asserts the method and prints PASS/FAIL per rule:
  - #1 is the photo pose;
  - every generated view except #1 has a known share of 40–70 % at its order;
  - all views of a node lie within 0.5 m of it;
  - the in-node order follows F, R, L, U, D, ring, B, with skips listed;
  - every child lies inside its parent view's frustum, in free space, at the step rule;
  - the BFS order holds;
  - colour is monotonic in order.

  Negative control: swap two views' order, or point a view backwards from another node. `check` must FAIL.

### S14b: Blender (starts after S14a is committed)
1. **Clean the maze project.** Open `work/growth/round3/round3_plan.blend`. Remove the growth cameras and their objects: the collections for rounds 1, 2, the round-3 plan, markers and frustums. Keep his walk frames and points. Save it as `work/growth/maze_project.blend`. Leave the old result blends and all round data on disk untouched: they cost credits.
2. **Build the tree scene** `work/tree/tree.blend`:
   - **Scene points:** subsample to at most 900k, coloured by f_dc.
   - **Each generated view:**
     - a camera, plus a frustum drawn in its order colour;
     - a big number label;
     - its render as a textured image plane at the frustum base, sized to be readable from the overview.
   - **Branch lines** between nodes.
   - **Skipped views** go in a hidden collection «Пропущены (уже известны)».
3. **The slider.**
   - An integer scene property «Шаг генерации» from 1 to N, with `slider=True`, in a sidebar panel (tab «Gigasplat»).
   - Drivers on `hide_viewport`/`hide_render` show a view only while order ≤ step. The newest view (order == step) is highlighted.
   - The panel also shows the newest view's picture large enough to judge (`template_icon` of the image preview or an Image Editor area), with its number, node-dir and known %.
   - The sidebar is open on that tab when the file opens, and the viewport is framed on the tree.
   - Prove the slider by setting step = 1, 6 and N by script and taking shots.
4. **Show it.**
   - Open `tree.blend` in the Studio window, under memguard 3 GB, with scene points ≤ 900k. Use the reopen mechanism of `scripts/proto/growth_round_n.py` (`result-blend`) and `gigasplat/studio/`.
   - Take full-window shots (the area shot returns an empty PNG): `work/tree/show/t5_blender_step1.png`, `t5_blender_mid.png`, `t5_blender_all.png`.
   - Leave `tree.blend` open at a mid step.

## Rules

- No paid call of any kind; never print or log any World Labs key.
- Every Python run that loads the PLY and every Blender run goes under `gigasplat.memguard` (limits as in `docs/wip/growth-round3.md`: Studio 3 GB, stop below 2 GB free). Another lane's Blender (pid 4200) may be open: do not touch it.
- Reuse before writing: `gigasplat/geometry/{camera,splats,render}.py`, `gigasplat/blender/axes.py`, `scripts/proto/growth_round_n.py` (result blend, Studio reopen), `scripts/proto/growth_show.py` (top maps), `gigasplat/studio/`.
- Tests for the planner's pure parts (step rule, skip rule, BFS order, colour) go in `tests/test_growth_tree.py`. Run the suite parts you touch.
- Commit and push `growth-planner` after each step. Do not merge to main.

## Lead decisions after the S14a block (21.12.2026)

- **Hypothesis to test first.** The input camera of a World Labs world sits at the origin, as the scene suggests. The ring of geometry at 5–30 m has an empty middle, and the origin panorama `work/tree/probe/pano.png` shows a level horizon all round. So the failure is the wrong photo, not the wrong place.
- **The colours point to another photo.** The origin panorama is blue-white and icy, with ribs and skulls. That looks like the ice-skeleton photo (aurora, frozen ground, big skull under a rib arch), not 0d136f (bone skulls, moon).
- **Step 1 again: identify the photo of each world.**
  1. For each of the three PLYs in the folder (`splats-1.ply`, `splats-1 (1).ply`, `mexica-splats-1 (2).ply`), make an EWA panorama from the origin (`alpha_render`, 8 × 90° or equirect, both forward signs, up = −Y as World Labs documents OpenCV +y down, +z forward).
  2. Compare them with all six photos by eye (Read the PNGs) and by NCC on downscaled edge maps.
  3. Then refine yaw, pitch and FOV around the best direction. Accept the pose only when render #1 and its photo clearly show the same composition.
- **If `splats-1.ply` is not the world of 0d136f**, keep `splats-1.ply`: the maintainer named the scene, and the photo only marks node 0. Node 0 becomes the photo `splats-1.ply` was really made from. Put that in Status and in `t0` as one line.
- **If no photo matches any PLY at the origin**, node 0 is the origin camera looking at the densest horizontal direction, with photo-like FOV. Say so in Status. Do not run a 6-DOF search.
- **Renderer.** Pictures and depth come from `alpha_render`:
  - one pass, with a radius cap and culling of splats nearer than 0.3 m;
  - under 3 GB; if 640×360 does not fit, render 480×270;
  - known share uses its median depth.

## tree.json contract v1 (shared by the planner lane and the Blender lane)

All paths are relative to the folder of `tree.json` (`work/tree/`). Coordinates are in the Blender frame, in metres.

- `points.npz`: `P` float32 (n, 3), `C` uint8 (n, 3) sRGB, n ≤ 900,000 (subsample of the scene for display).
- `tree.json`: `{"version": 1, "ply": str, "photo": str, "points": "points.npz", "n_generated": N, "nodes": [...], "views": [...]}`.
- Node: `{"id": "N0", "parent": null | "N…", "depth": 0, "via_view": null | "N0-R", "position": [x, y, z], "forward": [x, y, z]}`.
- View fields:
  - `"id"`: for example `"N0-R"`;
  - `"node"`: for example `"N0"`;
  - `"dir"`: `"F" | "R" | "L" | "U" | "D" | "B" | "R2" | "L2" | …`;
  - `"order"`: 1..N, or null when skipped;
  - `"skipped"`: bool;
  - `"known"`: 0..1;
  - `"empty"`: 0..1;
  - `"fov_h_deg"`: float;
  - `"w"`, `"h"`: int;
  - `"c2w"`: 4×4, Blender camera convention (looks along local −Z, +Y up);
  - `"image"`: `"views/001_N0-F.png"`, or null when skipped;
  - `"color"`: [r, g, b] 0..1, turbo over 1..N.
- View #1 is the photo pose; its `image` is the render, and the photo path is in `photo`.
- The Blender lane builds from this file only, and the planner lane writes exactly this.

## Status

- [ ] S14a 1 pose of the photo camera proven (t0) — **BLOCKED 21.12.2026: the photo camera is not at the PLY origin.**
  Measured (worker S14a, evidence pictures and probe scripts in gitignored `work/tree/probe/`):
  - PLY: 2,000,000 splats, SH0; 1,999,880 with opacity ≥ 0.1 (opacity p1 0.625, p50 0.859). Distance from the origin
    p1 4.99 m, p50 26.5 m; 1 splat within 1 m, 99 within 2 m, 2,420 within 3 m. 1,560,077 splats have raw z < 0,
    439,923 raw z > 0: the skull canyon lies toward raw −Z (top/side maps `top.png`, `side.png`); toward raw +Z a
    low blue-white layer.
  - At the origin no camera reproduces `Gemini_Generated_Image_0d136f12918e8779.jpeg`. Nearest-point renders 96×54,
    36 yaws × pitch −20..20 × hfov 50/65/80/95, both up conventions (W up and raw up): best NCC 0.157 and 0.187
    (`search.png`; noise level, a true match was expected far higher, not calibrated). EWA picture renders at the
    origin (4 yaws × hfov 50..110) against all 6 folder photos: best NCC 0.317, no photo recognisable. Looking raw −Z
    from the origin the view is blocked by large splats at 2–8 m; beyond them (cut ≥ 6–8 m, or the eye moved 6–10 m
    toward raw −Z, `walk.png`) skull walls and a skeleton bridge appear, but not the photo's layout (huge horned skull
    left, moon upper right). Up direction also unsettled: with near splats cut, raw −Z forward with up = raw −Y shows a
    path at the bottom (`flip.png`), the earlier note says y-down.
  - Context: `1scene.ssproj` (SuperSplat, 20.12 01:13) holds `splats-1.ply` with rotation quaternion (0, 1, 0, 0)
    (180° about Y) and his last view at focal point (23.68, −1.47, 30.74), fov 85. `splats-1.ply` (19.12 16:06) and
    `splats-1 (1).ply` differ (83,546,257 bytes differ). So the file may be a SuperSplat re-export with a baked
    transform, or not the world of that photo.
  - Renderer facts: the oracle at 640×360 on the whole scene ran out of the 3 GB limit (44 M pixel entries; the 3·σ
    discs of near splats cover everything); 25 oracle renders at 320×180 took 115 s. `alpha_render` (numpy EWA with
    front-to-back alpha, median depth) is in `scripts/proto/growth_tree.py` for the pictures.
  - **Left for the next worker:** (a) find the photo camera: either the World Labs original export of this world (or
    its camera from the world's metadata), or a 6-DOF search (eye on a grid within ~15 m of the origin at eye height
    above the ground × yaw/pitch/roll × hfov) with `scripts/proto/growth_tree_pose_search.py`'s point renders, accept only a
    clear NCC jump and a visual match; (b) then `pose` → t0, and steps 2–4 as specified. Do not plan before (a).
- [x] S14a 1 (redo per lead decisions, 21.12.2026): **no photo matches any PLY at the origin → lead's fallback.**
  `scripts/proto/growth_tree_ident.py` (EWA cube maps 6 × 384² from the origin, near cut 0.3 m, up = raw −Y, every yaw,
  so both forward signs; edge-NCC search yaw × pitch ±25 × hfov 40–110 against all six photos, then refine), 206 s,
  peak 2.16 GB; evidence `work/tree/probe/ident_panos.png`, `ident_sheet.png`, `work/tree/ident.json`.
  - Best edge NCC per PLY: `splats-1.ply` 0.256 (cc0929), `splats-1 (1).ply` 0.252 (250f59), mexica 0.240 (38a68f);
    the second-best photo is within 0.02 for every PLY: noise, no composition recognisable by eye.
  - By content (eye): `splats-1 (1).ply` = the ice-skeleton world cc0929 (the dragon and green aurora appear upside down
    below the horizon, i.e. mirrored in the ice); `mexica-splats-1 (2).ply` = 38a68f (orange floor, purple sky,
    ornate balconies); `splats-1.ply` = 0d136f (skull walls and the spine bridge appear 6–10 m toward raw −Z,
    `probe/walk.png`), but from the origin a shell of large blue-white splats at 2–8 m hides them.
  - Node 0 therefore = origin camera looking at the densest horizontal direction (yaw 135° in W, i.e. toward raw −Z
    and −X), pitch 0, hfov 60° (photo-like), 16:9. t0 shows photo 0d136f next to render #1 with that line.
  - Render #1 at 640×360 took 24.7 s, peak 2.70 GB of 3 GB: views are rendered at **480×270** (18.0 s, 2.11 GB).
- [ ] S14a 2 planner + renders + tree.json — code done (`scripts/proto/growth_tree_planner.py`, commands
  `pose plan render show check` via `growth_tree.py`); synthetic box-room test of plan + check + both negative
  controls passes (`tests/test_growth_tree_plan.py`); the real run (plan ≈ 4.6 s per 160×90 depth render) is next.
  - **FOV by branch level (maintainer, 21.12.2026; replaces method point 5):** `plan --fov-schedule`, default
    `photo:1,90:1,120:*` (trunk = photo FOV, branch 1 = 90° h, deeper = 120° h, 16:9 so 120° h ≈ 88.5° v);
    stored in `tree.json` as `"fov_schedule": [["photo",1],[90,1],[120,null]]`; each node's ring steps follow its own
    FOV; `check` has the rule "views at depth d use the scheduled FOV" and a third negative control `--perturb fov`.
    Parser/lookup tests in `tests/test_growth_tree.py`, NEG OK against the code before the schedule.
  - **Later check (not done, no API call):** whether the Atlas API accepts a 120° pinhole target view.
  - **Rule gap decided in code (lead to confirm):** a view still 70–90 % known after its step search (or with a fixed
    direction: child F, B) cannot be generated (window 40–70 %) and is not "adds nothing" (> 90 %); it is recorded as
    skipped with reason "70–90 % known". First real run: N4-F (depth 2) was 0.77 known → skipped. Views > 97 % sky
    are skipped as "empty".
  - **IN PROGRESS at handover (21.12.2026 12:25):** the whole real chain runs DETACHED (survives the worker):
    `work/tree/tree_chain.sh` = plan (`--fov-schedule photo:1,90:1,120:*`) → render (480×270) → show → check →
    `check --perturb swap|back|fov`. Each memguard step waits for 2 GB free RAM (two Blender windows of another lane
    leave ~1.5 GB; the wait is logged). Progress: `work/tree/chain.log` (ends with "chain end"), `plan.log`,
    `render.log`, `check*.log`. Speed seen: ~2.6 s per 160×90 depth render, 79 renders by N4 in 206 s.
  - **Left for the next worker (≈5 replies):** (1) wait for "chain end" in `chain.log` (if a step exited ≠ 0, read the
    tail of its log; rerun one step with the same memguard line as in the script); (2) read `work/tree/plan_log.json`
    (nodes, generated, skipped by reason, known_range, cap/walk log), `render_log.json` (mean/max s per view),
    `check.log` (expect CHECK PASS) and the three `check_*.log` (each must end CHECK FAIL); (3) look at `show/t1_top.png`,
    `t2_sheet.png`, `t4_side.png` by eye; (4) tick steps 2–4 here with those numbers, commit, push. t0 is done
    (`work/tree/show/t0_photo_vs_render.png`, fallback caption).
- [ ] S14a 3 pictures t1–t4
- [ ] S14a 4 check PASS + negative control FAIL, tests, pushed
- [x] S14b 1 maze project cleaned and saved (lead): work/growth/maze_project.blend, walk only (19 objects), rounds 1-3 removed; open in Studio pid 18012
- [ ] S14b 2-4 moved to lane growth-tree-blend (docs/wip/growth-tree-blend.md), merged back for the real tree
- [ ] S14b 2 tree.blend built
- [ ] S14b 3 slider with drivers, proven at 1 / mid / N
- [ ] S14b 4 open in Studio, shots t5, pushed

## Cost notes

- S14a worker 21.12.2026: ~40 turns went to the photo pose (orientation probes, three renderers, axis flips, photo
  identity) and none to the planner; the brief's premise "input camera at the origin" was unverified. Cheaper: the
  lead checks the pose premise first with one point-render orientation search (90 s, `scripts/proto/growth_tree_pose_search.py`)
  and finds the original World Labs export/camera before launching a stage on top of it.
- S14a worker 2, 21.12.2026: ~40 replies; the most went to waiting on and restarting long runs (RAM refusal by memguard,
  a mid-run FOV requirement that killed a running plan, foreground waits capped at 3 min). Cheaper: launch every run
  over 5 min detached with a waiting chain script from the start, and send requirement changes before the long run.
