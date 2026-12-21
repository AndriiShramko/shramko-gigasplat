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
  - A's `sphere_layout` (446bfce) is merged (merge of `growth-planner`); the TEMP copy is deleted and `synth` imports
    D1 from `growth_tree_planner` (`sphere_layout`, `fib_sphere`, `in_view`). A's layout at 120° is 10 views (6 ring +
    2 up + 2 down: 6 + U + D leaves a gap at 16:9), 22 at 90°, 52 at 60°. Synth default now: per level (generated,
    skipped) [(0, 52, 0), (1, 42, 2), (2, 9, 1)].
- [x] B2 panel settings «План (настройки)» and «Пересчитать план». Child panel of «Рост деревом»
  (`gigasplat/studio/growth_panel.py`): Угол ствола (фото or number), Уровней с ним, Средний угол, Уровней с ним,
  Широкий угол (все глубже), Перекрытие соседних %, Пропускать, если известно больше %, Глубина, Узлов максимум; the
  line «Схема углов: photo:1,90:1,120:*» and «Видов: ствол N, ветка 1 N, … · пропущено K». Fields load from
  `settings.json` beside the tree (else the tree's `settings`, else defaults) and save to it (`gigasplat/studio/
  tree_plan.py`, no bpy). The button saves, then a modal operator (0.5 s window timer) polls a job: `python -m
  gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python <planner> plan --settings F`, then the same with
  `render`; after plan the tree is rebuilt in the open file (scene points kept, slider at N), after render the
  pictures are reloaded with previews and the file saved; errors and progress (log tail) show in a box in the panel.
  Planner script: `scripts/proto/growth_tree.py`, or `GIGASPLAT_TREE_PLANNER` (stub: `growth_tree_show.py plan|render
  --settings F`, synthetic v2 in the settings' folder).
  Tests: 22 passed in `tests/test_growth_tree_show.py` (incl. headless Blender: fields 120:* → plan → rebuild →
  render → all N pictures filled); with the planner tests and the watchdog tests 48 passed. Negative control against
  740aece for the panel tests: NEG OK (3 failed).
  - TODO: re-test the button against A's real `growth_tree.py plan/render --settings` once A's v2 CLI lands; the
    panel passes `--settings` to `render` too and expects `tree.json` in the settings file's folder.
- [ ] B3 Studio proof, shots `t6_panel.png`, `t6_all_sphere.png`

## Cost notes
