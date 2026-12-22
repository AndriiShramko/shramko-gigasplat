# Lane Show, stage SH1: the current camera plans in Blender windows for the maintainer

Worktree `C:\dev\gigasplat-wt\growth-tree-360-blend`, branch `growth-tree-360-blend`, base 05efb54.

## Status

- [x] 1 Merge growth-planner 8a79dd2 (no-ff, no conflict). Panel tests (growth_tree_show, scene_points, tree_nav,
  tree_generations, headless Blender): 73 passed. Tests of the merged planner files (gain_s19, kitchen2_s20,
  mould_s17, order_zone_s18, planner_gate_s18c, prune_gate_s19c, r1_origin_s19c, r7_evenness_s18d, tree_plan_s16,
  tree_wave_s16d/f/g/h/i, viewer_cover, viewer_plan_s18/s19/s20, growth_tree_plan, growth_tree): 111 passed,
  1 skipped, 1 deselected, 1 xfailed. Logs `work/show/t_panel.log`, `t_planner.log` (not committed).
- [x] 2 Panel reads the S20 format. The S19/S20 tree.json is v3 with `gen`, `request` per view (S19 already);
  S20 adds `sky_share`, `near_share`, `depth_median_m`. `tree_nav.caption` (no bpy; `growth_panel.caption` calls it):
  the card / overlay caption ends «… · известно 39 % · запрос 1 · небо 1 % · близко 0 %»; parts only when the
  plan has them (older plans unchanged). Builder meta carries `sky`, `near`, and `request` also without `gen`.
  Test `tests/test_show_sh1.py` (4, one on the real S20 mexica plan, every view): 4 passed; NEG OK against 05efb54
  (4 failed; tree_nav, growth_panel, growth_tree_blend swapped).
- [~] 3 Builder written, not yet run to the end (worker 1 stopped at its call budget, clean commit).
  - `scripts/proto/show_sh1.py build|check mexica|kitchen2` (venv python from the worktree): copies each plan's
    tree.json to `work/show/<scene>/<S19|S20|A|B|C>/tree.json` (`points` = `../points.npz`, 300k splats in the tree
    frame), validates, runs the up gate, decimates the PLY with `scene_splats` (≤ 1.5 M), then background Blender
    `scripts/proto/show_sh1_blend.py`: splats as the builder's «points» style, every plan through
    `growth_tree_blend.build_tree` (generation colours, «gen·k» numbers, frusta, «Размер камер»); the FIRST plan is
    the panel's active tree (standard names, slider at N, 12 keys, top view saved in `gs_view`), the others are
    renamed with a prefix («S20 · », «B · »), freed from the slider (all views shown) and hidden by the eye icon;
    «His 65» = plain white frusta with numbers 1-65 (the panel cannot show plain cameras as tree views: no nodes,
    no generations), hidden; kitchen2 «Photo (source camera)» from plan A's `photo_pose`, shown. Frustum depth per
    plan = 0.25 × median nearest-station XY distance (0.1-3 m).
  - Newest S20 mexica plan (by mtime, same `up` as S19): `growth-planner/work/s20/s20c/mex/tree.json` (22 views).
  - kitchen2 LOD1 PLY: `C:\Users\andri\Downloads\TUTOR\LCC_PLY_USDZ\PLY\point_cloud\iteration_100\point_cloud_1.ply`
    (1.89 GB; t_bed.py `CANDS["kitchen2_l1"]`); not built yet.
  - Panel fix found on the way (`growth_tree_show.validate`): S17+ viewer plans (`generations` present) use node
    `depth` as the band, so a station may stay in its parent's band or skip outward (S19 mexica N1 0 under N0 0,
    N96 8 under N89 6); the validator now refuses only depth < parent depth there (older trees: parent + 1 as
    before). NOT yet tested: needs a test + NEG and a re-run of the panel tests (73 before the change).
  - Frame check: `ply_to_tree_frame()` equals t_bed's `M_CUR`; mexica points as `frame_fix @ M_CUR @ raw`: splats
    z 2-84 m (5-95 %), stations z 10.8-26.2 m, 84 % of splats within 3 m (XY) of the first 20 stations lie below
    them. The builder's up gate on raw splats REFUSES mexica (plane 1.6 %, up side 56 %, 39 % > 2 m under, far-up
    27 %; `work/show/mexica/S19/show/side_slice.png`, not looked at), while the planner's own `up_check` on its grid
    passed (up 0.625, deep 0.350, far up 0.996). `show_sh1.py` opens a plan only when the planner's check passed and
    writes both into `work/show/<scene>/build.json`. Look at side_slice.png before trusting this.
  - Last run failed on `scipy` missing (His 65 quaternions); replaced by a hand quaternion -> matrix (x y z w), not
    run yet.
  - LEFT (next worker, in order): (a) `build mexica`, then `build kitchen2` (check the log tail; kitchen2's up gate
    may refuse the same way, plan A/B/C trees carry `up_check` too); (b) His 65 frame not verified: the cameras are
    put through the same `frame_fix @ M_CUR` as the splats (t_bed: raw PLY = Atlas world); confirm in the oblique
    render that they stand inside the valley at eye height, else hide the collection and say so; (c) test + NEG for
    the validator change, panel tests re-run.
- [ ] 4 Proof: `show_sh1.py check mexica|kitchen2` prints points, cameras per collection, generations, three
  captions, and renders `work/show/<scene>_top.png` (orthographic, clipped 3 m above the highest station) and
  `_oblique.png` (50° pitch); look at both, one sentence each.
- [ ] 5 Two GUI windows: `python -m gigasplat studio --blend work/show/<scene>.blend --work work/studio_show_<scene>`
  (the C3 maintainer launch, own work dir, never work/maintainer); free RAM > 4 GB before the second; titles and
  pids here.

## Cost notes

- SH1 worker 1 (22.12.2026): 46 calls; most went to reading the 477-line lane status and four builder / panel files
  to find the multi-plan entry points, then three failed build runs (validator depth rule, raw-splat up gate on a
  sphere world, scipy missing). Cheaper: an agent-map for the Blender builder (build_tree, set_slider, naming,
  drivers), and a 1 % dry run of the build that runs validate + up gate + imports before the full Blender run.
