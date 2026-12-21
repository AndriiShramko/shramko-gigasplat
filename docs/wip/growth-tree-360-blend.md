# S15 part B: Blender panel for the full-sphere tree (lane growth-tree-360-blend)

Worktree `C:\dev\gigasplat-wt\growth-tree-360-blend`, branch `growth-tree-360-blend`, base 740aece. Brief: `docs/wip/growth-tree-360.md` (Part B). Worker A (planner) is in `C:\dev\gigasplat-wt\growth-planner`.

## Status

- [x] B1 v2 reader, grey skipped views on the slider. Validator accepts v1 and v2 (v2 fields checked; `allow_missing_images`
  for a planned tree before render). `synth` writes v2 from `settings.json` with a full-sphere layout per node: TEMP
  `_sphere_layout_temp` in `growth_tree_show.py` (A's `sphere_layout` is used as soon as it imports). Default schedule
  gives views per level (generated, skipped) [(0, 54, 0), (1, 42, 2), (2, 6, 2)], coverage 1.0 per node; `120:*` gives 8
  per node. Blender: skipped views are thin grey frusta with «уже известно 95 %» / «пусто (небо)», collection shown,
  each appears at its node's next picture (`skip_steps`). `tests/test_growth_tree_show.py`: 19 passed (headless
  Blender slider at 1 / mid / N incl. skipped counts); negative control against 740aece: NEG OK (11 failed, 2 errors).
  The v1 sample `work/tree_synth` still validates and builds (20 views, 4 skipped).
  - TODO when A lands `sphere_layout`: merge `growth-planner`, re-run the tests (the trunk count 54 is the TEMP
    layout's; the tests pin only 8 per node at 120°).
- [ ] B2 panel settings «План (настройки)» and «Пересчитать план»
- [ ] B3 Studio proof, shots `t6_panel.png`, `t6_all_sphere.png`

## Cost notes
