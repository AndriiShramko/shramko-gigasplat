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
- [ ] 3 work/show/mexica.blend and work/show/kitchen2.blend.
- [ ] 4 Proof: counts in background Blender, top + oblique renders looked at.
- [ ] 5 Two GUI windows (own work dir, not work/maintainer), titles and pids.

## Cost notes
