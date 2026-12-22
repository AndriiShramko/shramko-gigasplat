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
- [x] B2a (coordinator, maintainer's request 21.12.2026) «Размер камер» and a tree that reads at first open.
  - Scene property `gs_cam_size` (saved in the file, 0.05–2.0, soft min 0.05) as a slider under «Шаг генерации».
    Every view (and every skipped view) has an empty «вершина» at its apex parenting the frustum, the white highlight,
    the picture plane and the number disc/text; the empty's scale has simple drivers `z` = gs_cam_size, so everything
    scales about the apex with no rebuild. The camera object itself is not scaled.
  - Default frustum depth = 0.25 × the shortest branch, at most 0.6 m (synth: 2.5 m → 0.625 → 0.6 m).
  - Node spheres (r = 0.05 × shortest branch) and branch lines (r = 0.015 × shortest branch) no longer depend on the
    camera size; frustum lines are 0.015 × depth, so branches are about 4× thicker at the default size.
  - Readable numbers: a 3D number cannot keep a screen size (Blender has no screen-space text object, and a driver
    cannot see the view's zoom), so the viewport overlay draws the number again at 13 px wherever the 3D disc comes
    out smaller than that. The large «newest picture» overlay is unchanged.
  - Headless test: at 0.3× and 2× the picture width and the apex→picture distance scale by exactly 0.3 and 2, the
    apex moves 0; default depth = min(0.25 × shortest, 0.6). 22 passed; negative control against d03079f: NEG OK.
- [x] B2b (lead, 21.12.2026) scene points. Each point's triangle is 0.25° seen from the tree centre (mean of the node
  positions), clipped to 0.003–0.3 m (one scene-wide size had made far points metre-wide and buried the tree).
  «Размер точек сцены» (`gs_point_size`, 0.1–5×, saved in the file): Geometry Nodes Scale Elements on faces whose factor
  is a Value node driven by the scene property (Blender 5 has no ID-property inputs on the NODES modifier). «Показать
  сцену» (`gs_show_scene`) drives the points object's visibility. Headless check: median angular size 0.25°, at 0.3×
  and 4× the triangle scales by 0.3 / 4 with its centre fixed, toggle off removes it from the depsgraph. 22 passed;
  negative control against 0e4d9cf: NEG OK. The button now calls the real CLI: `plan --settings F --out DIR`, then
  `render --out DIR --force` (a new plan reuses picture names); the stub accepts the same.
- [~] B3 DROPPED by the lead (21.12.2026, new maintainer feedback, S16 planner coming). Last state: on a copy of the
  real tree (`work/tree_real_copy`, own window, 100k points) the button started the real planner with `120:*`
  (`plan --settings F --out DIR`) and the panel showed its progress lines (N0 … N2 in 79 s); stopped there with
  the proof script, my window closed through the bridge, the planner subprocesses of this worktree stopped. No new
  crash file (newest still `tree.crash.txt` 12:16). `t6_panel.png` / `t6_all_sphere.png` were never taken.
- [ ] B3 Studio proof, shots `t6_panel.png`, `t6_all_sphere.png` (superseded, see above)
- [x] C2 up axis in display (lead, 21.12.2026). `growth_tree_show.display_rotation(tree, flip_up)`: tree.json v3
  `"up"` goes to Blender +Z; `--flip-up` (blend CLI, `build_blend(flip_up=True)`, saved as `gs_flip_up` so the panel's
  rebuild keeps it) adds a half turn about X. Scene points, nodes and every c2w are rotated together; the builder
  never picks the axis. Real tree copy (121 views, 100k points): scene mean z −7.94 m plain, +7.94 m with
  `--flip-up`. 24 passed; negative control against 9415ce1: NEG OK. NOT done: the `check_up` gate (waits for
  `gigasplat.plan.tree_plan.check_up` to land in growth-planner; then: run on every build, refuse to open a failing
  tree, write `show/side_slice.png`).
- [x] C2b Blender display (lead, 21.12.2026: style (d) points as default, check_up gate, real Studio window numbers).
  - [x] 1. Grey point cloud fixed. Cause: Blender 5.3 colours an imported 3DGS point cloud from `radiance:base`
    only, in every Solid colour type (probe of four splats in the builder's tree.blend: TEXTURE, Attribute (VERTEX),
    MATERIAL all the same grey 65/73/87/73; a `col` attribute set to magenta was ignored); the C1 builder removed
    `radiance:base`. Second fault: the frame was baked into `position` only, so the ellipsoids kept the PLY
    orientation (edge-on, faint: red 107/58/58). The lead's colour-type hypothesis is not the cause, so the cameras
    keep their material colours. Fix (`splat_points`): keep every imported attribute, the PLY -> display rotation is
    the object's transform; refuse a PLY import without `radiance:base`. Test `test_scene_point_cloud_coloured_in_
    blender`: four splats render red/green/blue/yellow (5 × 5 median); negative control against 3f223e8 (old
    `growth_tree_blend.py`): NEG OK, red came out (64, 64, 64).
  - [x] 2. `SCENE_STYLE = "points"`; `--scene-style points|discs|triangles` kept; the disc test passes `discs`.
  - [x] 3. growth-planner merged (no-ff, `gigasplat/plan/tree_plan.py` with `check_up` / `UpAxisError`). Builder:
    `resolve_up` (`--up x,y,z|up.json` > tree.json v3 `"up"` > the planner's `up.json` beside tree.json > none),
    `display_rotation` now uses `tree_plan.frame_fix_from_up` (the display is the planner's corrected frame),
    `up_gate` runs `check_up` on points.npz with the up the display puts on +Z before Blender starts; a failure
    raises `UpAxisError` (CLI: «blend refused: …», no tree.blend) and writes `<tree dir>/show/side_slice.png`
    (side slice as it would be shown, check_up ground line, nodes, reasons). Nodes are checked but only reported
    (`node_warnings`): the S15 v2 trunk is 1.76 m under the corrected ground. `gs_up` is saved; the panel's rebuild
    keeps it unless the new tree is v3. `build_blend(gate=False)` only for the --flip-up mechanics test.
    Real v2 tree (copy `work/tree_real_c2`, no up.json beside): refused, up_share 21 %, deep 61 %, far up 9 %
    (`work/tree_real_c2/show/side_slice.png`, checked by eye: content hangs under the ground line); with
    `--up growth-planner/work/tree/up.json`: built, 121 views, 143 skipped, 2 000 000 splats, 1.21 s in Blender,
    15 node warnings. Test `test_up_gate_refuses_upside_down_tree_and_passes_with_up` (synth tree turned about X:
    refuses + side_slice; up.json beside and `up="0,0,-1"` pass; nodes shown where the unturned tree has them);
    negative control against c729181~ files: NEG OK. Tests: show + scene points + S16 planner 39 passed.
    Headless proof (`scripts/proto/tree_view_proof_blend.py`, Workbench Solid/TEXTURE/flat, 1280 × 720, peak
    committed 2.49 GB): `work/c2/render_eye.png`, `render_above.png` (skulls, bridges, snow in colour; colour
    share 44 % / 27 %), the tree itself is under the snow there; `render_trunk.png` from 0.8 m behind the trunk:
    22 of 44 picture centres in frame equal their own image's centre (± 40), the rest covered by lines/discs.
  - [x] 4. Real tree (`work/tree_real_c2/tree.blend`, 2M splats, 121 views, up from up.json) in this worktree's own
    Studio window (`scripts/proto/growth_tree_c2_window.py`, watchdog launch, memory sampled from the launch):
    available before 3.83 GB; window answered with the file loaded after 4.0 s; peak private 2.57 GB (2.48 GB
    after the first full draw); minimum available 2.18 GB (watchdog floor 2 GB: little room for a second
    window or the planner). Shots `work/c2/c2_window_eye.png` and `c2_window_above.png` checked by eye: point
    cloud in colour, fanged skull, membranes and snow at eye height; skull walls, bone bridges, icy floor from
    above; the camera ball is under the snow (old v2 tree), only the screen-space numbers show where.
    `c2_window_above_tree_only.png` (scene hidden) taken, not looked at. Own window pid 11868 closed; no other
    Blender ran (the maintainer's window was not open at the time).
  - C2b done. Next for the lead: the S16 planner's v3 tree (corrected frame, nodes above ground) through the
    same build; KIRI (b) still not tried.
- [x] C3 v3 trees and the live panel (worker, 21.12.2026). Open for the planner lane: `max_views` cap ->
  `KeyError: 'overlap_frac'` in `tree_plan.plan`; plan time ~22 s per recount is the planner's.
  - [x] 1. growth-planner merged (no-ff, S16 P4-P5). Tests: show + scene points 30 passed; planner (`test_tree_plan_s16`,
    `test_growth_tree_plan`, `test_growth_tree`) 46 passed. v3 reader (`growth_tree_show`): `validate` accepts v3
    (v2 fields + `up`, `frame_fix`; `ply` optional, `photo` a dict); `display_rotation` is identity for v3 (nodes and
    c2w as stored); `ply_frame` = frame_fix for the PLY / discs only; gate on points.npz with +Z; `--up` refused for
    v3; `tree_ply` = tree["ply"] or the grid's meta `ply`; `find_grid` = tree grid path or `grid_<key>.npz` in the
    tree folder, `../tree`, work/tree; `node_check` (grid: ground under, own voxel, clearance; points.npz splats
    within 0.3 m). A plan before render: each missing picture is a 32 × 18 placeholder in the view's dimmed colour
    (`gs_file`; `fill_images` turns it into the picture), with a preview, and the panel says «Картинка ещё не
    нарисована». Skipped label «ничего нового». Test `test_v3_tree_*` (2): negative control against efd170e: NEG OK.
    Real trees copied to `work/c3/tree_s16`, `work/c3/tree_s16_120` (grid copy `work/c3/tree/grid_bee5cfd01fc6.npz`),
    built headless under memguard (peak committed 1.09 GB, 2.0 / 2.3 s in Blender, 2M PLY points, frustum 0.08 m):
    default 93 nodes, 376 views, 620 skipped: above the walkable ground 93/93 (min 1.6 m); above the first occupied
    voxel under them 77, no occupied voxel under 16, under one 0; inside an occupied voxel 0; clearance min 0.627 m;
    nodes with a points.npz splat within 0.3 m 0. `120:*`: 120 nodes, 441 views, 760 skipped: walkable 120/120 (min
    1.6 m); above a voxel 93, none under 27, under 0; inside 0; clearance min 0.571 m; splats within 0.3 m 0.
    check_up on the points (plane only, no grid) warns for 13 / 18 nodes at or under the global plane (terrain falls
    away under it; the walkable ground is the planner's measure).
  - [x] 2. Live panel (`growth_panel` + `gigasplat/studio/tree_plan.py`). On a v3 tree every plan field (FOVs, levels,
    overlap, depth, nodes, «Бюджет видов (0 = без предела)» = `max_views`, 0 -> 1 000 000) has an update callback:
    `live_request(1 s)` (debounce), a `bpy.app.timers` tick starts `LivePlan` = `tree_plan.plan(cached_grid, settings,
    photo_pose)` in a daemon thread (grid loaded once per path, `_GRID`; photo pose as the CLI: position, heading,
    re-levelled pitch), then in the main thread writes tree.json (+ old photo / grid) and settings.json and calls
    `rebuild` (camera collections only, the scene object stays), slider at N. «Пересчитать план» on a v3 tree does
    the same with no delay (the subprocess job stays for v1/v2). Panel: «Узлов · видов (пропущено) · покрытие ·
    кредиты (40 / вид)», per level generated / skipped, the state (считаю план N с / error text incl. UpAxisError /
    «план X с · камеры Y с · от правки до экрана Z с», measured to the first viewport draw after the rebuild).
    Outside Blender (`LivePlan`, real grid, memguard peak committed 1.04 GB): grid load 0.65 s once; default 93 nodes,
    376 views (620 skipped), coverage 26.1 %, 15 040 credits, plan 21.6 s; `120:*` 120 nodes, 441 (760), 33.5 %,
    17 640 credits, 21.6 s; default again identical, 21.2 s (cached grid). Same counts as the planner CLI files.
    PLANNER BUG (growth-planner): budget `max_views` 100 -> `tree_plan.plan` raises `KeyError: 'overlap_frac'`
    (the view-cap path); the panel shows it as an error. Test `test_live_plan_in_blender_thread_debounced` (room
    v3 plan with its grid, headless Blender, timer driven by hand): debounce 1.0 s, no subprocess, scene kept,
    budget 3 reaches the settings, button = live, UpAxisError reason shown and tree kept; negative control against
    dbdc66d: NEG OK. Lane tests 31 passed.
  - [x] 3. Own Studio window (`scripts/proto/growth_tree_c3_window.py`, watchdog launch, 8 GB backstop, memory
    sampled from the launch) on `work/c3/tree_s16/tree.blend` (default v3 tree, built with `--max-splats 300000`:
    with all 2M splats the window (2.6 GB in C2) plus the cached grid and the plan (~0.9 GB) would cross the
    watchdog's 1 GB floor at 3.7 GB available). Schedule switched to `120:*` through the panel's fields (three
    edits, update callbacks, debounce). Run 1 (pid 11576): change -> new cameras drawn 40.5 s = plan 22.0 s +
    rebuild 16.2 s (objects removed one by one). Fix: `clear_tree` with `bpy.data.batch_remove`. Run 2 (pid 19768):
    change -> drawn 27.0 s = debounce 1 s + plan 22.2 s (grid load 0.69 s, cached afterwards) + rebuild 2.6 s
    (clear 0.09 s, build 1.34 s) + first draw 0.8 s. Counts in the panel: default 93 nodes, 376 views, 620 skipped,
    coverage 26.1 %, 15 040 credits -> `120:*` 120 nodes, 441, 760, 33.5 %, 17 640 credits, 441 pictures shown at
    N. Open 5.1 s; peak private 2.66 GB after the first draw, 3.59 GB after the recount; minimum available 1.03 GB
    (0.03 GB over the watchdog floor: a second recount or 2M splats would likely be closed). Shots
    `work/c3/show/c3_panel_default.png`, `c3_panel_120.png`, `c3_window_above.png`, `c3_window_eye.png`; looked
    at: panel lines readable after the fix (run 1 cut them mid-word), placeholder thumbnail «Картинки ещё нет
    (заглушка)»; from above the 120-node tree reads as coloured screen-space numbers over the scene (frusta 0.08 m
    are invisible at that distance, the scene from 80 m is blue-white noise), at eye height (2.5 m behind N0)
    snowy rock on the left and nearby node numbers. Own window closed both times; no other Blender ran. After the
    runs: the large overlay no longer shows a placeholder, the levels list stops at 9 levels («… ещё N»), the
    selected point cloud is deselected on setup (orange outline) — these three not seen in a window yet.
  - [x] 4. Ready command for the maintainer's window (not opened by this worker). Use a COPY of the planner's folder:
    the live panel writes tree.json and settings.json beside the tree. The grid is found as `grid_<key>.npz` in the
    tree folder, `../tree` or this worktree's `work/tree` (`work/c3/tree` holds a copy for `work/c3/*`). Needs
    about 3.7 GB available with 300k splats (measured above); without `--max-splats` expect about 1 GB more (not
    measured). From `C:\dev\gigasplat-wt\growth-tree-360-blend`, venv Python
    `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe`:
    `python -X utf8 scripts/proto/growth_tree_show.py blend --tree <copy>/tree.json --max-splats 300000`
    then `python -m gigasplat studio --blend <copy>/tree.blend --work work/studio_maintainer`
    (a work dir of its own, so this worktree's proof scripts never close it). Ready now: `<copy>` =
    `work/c3/tree_s16` (default v3 tree, tree.blend built, tree.json restored to the default plan) or
    `work/c3/tree_s16_120` (built with all 2M splats; rebuild it with `--max-splats 300000` first).
- [x] C4 Blender display: keys, colour by order, height tiers (worker, 21.12.2026). Contract: growth-planner
  `docs/wip/growth-tree-s16.md` «Decisions S16d» H5 (node `tier`/`ring`/`geo_dist`, view `ring`/`tier`, settings
  `ring_m`, `tiers_*`, `tier_dz_*`, `tier_density_*`). Logic without bpy: `gigasplat/studio/tree_nav.py`.
  - [x] 1-3 code + tests. Keys (add-on keymap «3D View», registered by `growth_panel.register`, operator
    `gigasplat.tree_nav(action, look)`, `growth_panel.navigate`): Alt+→/← next / previous generation, Alt+↑ parent
    node, Alt+↓ first child node, Alt+Home trunk, Alt+End last; with Shift as well (all six) also look through the
    camera. Each sets «Шаг генерации», selects + activates that camera, centres every 3D view on its frustum at
    8 × depth × «Размер камер» keeping the view direction (or camera view with Shift). Blender 5.3.1 default keymap
    (`keymap_data/blender_default.py`): no Alt / Shift+Alt item on these keys in any 3D View / Window / Screen /
    Frames / Object Mode keymap; only «Font» (text edit mode, Alt+←/→) and the modal «View3D Walk Modal» (arrows,
    any modifier, only while walking) — the operator polls Object Mode, so text edit keeps its keys. No change to
    the proposal except Shift also on ↑ ↓ Home End. Help box: child panel «Клавиши (мышь над 3D-видом)».
    Colour: `Scene.gs_colour_mode` «Цвет: порядок / уровень ветки / ярус высоты» (stored as `scene["gs_colour"]`,
    `growth_tree_blend.apply_colours` recolours each view material + flips ink, no rebuild); order = hue 240° → 0°
    (blue first, red last); labels «57 ↑1» / «88 ↓1» (Bfont has the arrows: probe 169 verts), set smaller to stay on
    the disc; overlay numbers and caption use the mode colour and the tier. «Высота (ярусы)» box in «План
    (настройки)»: Ярусов вверх/вниз, Шаг вверх/вниз м, Плотность вверх/вниз, Шаг колец м, «Как у земли»; defaults
    from `gigasplat.plan.tree_plan.settings_defaults()` (`tree_plan.planner_defaults`), a missing key = grey field,
    «серые поля: ждёт планировщик», never written to settings.json (today all seven are missing here); changes use
    the debounced live recount; counts show «Ярусы, узлов: ↓1 5 · 0 80 · ↑1 8». Synthetic tree:
    `growth_tree_show.synth_v3_tiers`. Tests `tests/test_tree_nav.py`: 19 passed (18 unit + 1 headless Blender,
    `tests/blender_nav_check.py`).
  - [x] 4a. Lead additions H7–H10. Frusta and camera lens use each view's own `fov_h_deg`, the node's only when the
    view lacks it (`tree_nav.view_fov`; validator the same). Plan box: «Узких кадров у ствола» (1–4, `trunk_narrow`)
    and «Угол остальных у ствола» (60–120, `trunk_fill_fov`) under the photo row; «Камер в узле: мин» (1–6) / «макс»
    (1–12) and «Усушка (убрать лишние)» (`node_views_min/max`, `prune`); all grey «ждёт планировщик» while
    `settings_defaults()` lacks them (today: all). Views `skip_reason: "pruned"`: thin dark-grey frusta and dead
    branches (node without pictures, not relay) in collection «Отсохшие», no number, hidden until «Показать
    отсохшие (N)» (`gs_show_pruned`, off). Relay nodes (`relay: true`): «проход» label; a relay without pictures
    shows with its subtree's first picture. Counts: «Видов до усушки N → после M» when pruned views exist; skipped
    excludes pruned. Synth tree has a relay N1 and a pruned dead end NX (4 views). Lane tests (show + scene points +
    tree_nav) 54 passed. The 5 lane tests broken by de46ca4 (synthetic trees, default style points, no PLY) now pass
    `scene_style="triangles"`. Negative control of the C4 test against de46ca4: NEG OK.
  - [x] 4. Window proof (`scripts/proto/growth_tree_c4_window.py`, own work dir `work/studio_c4`, watchdog launch;
    synthetic v3 tree 5 nodes, 103 views, 3 skipped, 4 pruned, 20k triangles). Last run: window pid 14304, open
    2.9 s, peak private 1.58 GB, min available 1.83 GB; the window's user keymap «3D View» carries the 12 add-on
    items (addon 12, user 12); operators through the bridge: Alt+Home → 1, Alt+→ → 2, 3, Alt+↓ → 53 (N1),
    Alt+↑ → 1, Alt+End → 103, Alt+↑ → 53, Shift+Alt+← → 52 in camera view. Own window closed each run (pids 2816,
    10560, 9632, 14304); the maintainer's Blender (pid 22424) untouched. Shots `work/c4/show/`: `c4_panel_order.png`
    (order colours blue trunk → red N3, «Цвет» switch, «Показать отсохшие (4)», key help), `c4_panel_page1.png`
    (counts, «Видов до усушки 107 → после 103», «Ярусы, узлов: ↓1 1 · 0 2 · ↑1 1 · ↑2 1», trunk fields grey),
    `c4_panel_page2.png` (H8–H10 fields and «Высота (ярусы)» grey with «ждёт планировщик»), `c4_colour_tier.png`
    (N2 ↓1 blue, N1 ↑1 / N3 ↑2 orange, trunk green), `c4_key_look.png`; all looked at. `c4_colour_level.png`,
    `c4_key_home/child/end/parent.png`, `c4_panel_page3.png` taken, not looked at. Fixes from the shots: the colour
    switch is a column (three in a row read «уровень ве…»), help texts ≤ 17 letters («следующая генерац…» was
    cut), «Камер в узле: мин / макс» one per row, and looking through a camera sets its near clip to 1.6 × depth ×
    «Размер камер» (its own flat number disc and the node's other frusta had filled the view; now the scene shows).
    NOT verified: real keyboard presses (Blender only simulates events with `--enable-event-simulate`; the keymap
    items are checked in the window's keyconfig and the operators run through the bridge); the toggle «Показать
    отсохшие» and the «проход» label only headless (no shot with them on); the planner's real H5/H7–H10 keys (none
    in this worktree's `settings_defaults()` yet: every new field is grey). For the lead: the S16d grids/trees with
    `relay`, `pruned`, per-view FOV come from growth-planner, not merged here.
- [~] C1 scene quality study (ellipse discs / 3DGS add-on / triangles vs a reference render, same view). Try 2 done,
  builder default = discs (see «Try 2» below); left: merge + check_up gate, grey point cloud in tree.blend, KIRI.
  Tools: `scripts/proto/scene_quality_study.py` (steps quat,discs,tri,points,sheet; report `work/scene_study/report.json`,
  sheet `work/scene_study/sheet.png`, first try kept as `sheet_try1.png`) and `scene_quality_blend.py` (background
  Blender, Workbench flat light, colour type VERTEX; the study Blender is killed above 3.3 GB or below 1.5 GB free).
  Views: N0-F, N0-D2F, N0-B of `work/tree_real_copy` (fov 60). Done so far:
  * Quaternion order: thin axis of 4000 flat splats vs the plane of their 24 nearest centres (2454 had neighbours):
    rot_0..3 as w x y z gives median |dot| 0.763 (28.8 % above 0.9), x y z w 0.629 (16.4 %); random is 0.5 (10 %).
    Neighbourhoods are not planar (planarity median 0.58), so the test favours w x y z but is not strong. Kept wxyz.
  * Headless numbers (build / reopen): (a) 2.0M hexagon discs, 12.0M verts: build 3.1 s, peak 2.86 GB; reopen
    0.7 s, peak 2.48 GB. (c) triangles 300k: peak 1.40 / 1.52 GB. (d) Blender's own PLY import (POINTCLOUD with
    `scale`, `rotation`, `radiance:base`), radius sqrt(s_mid*s_max): build 0.4 s, peak 1.50 / 1.24 GB. A Studio window
    adds UI and GPU memory: (a) at 2M likely breaks the 3 GB budget there (not measured).
  * PROBLEM: (a) and (d) render as flat light grey in all three views. Either Workbench VERTEX colour does not see
    the colour attribute (discs: BYTE_COLOR `col`, POINT, set active; points: FLOAT_COLOR `col`), or the camera at N0
    sits inside large near splats: the reference itself (the planner's picture `views/*.png`) is mostly near-camera
    blobs clamped to square `rcap`, and not recognisable either.
  Left, in order: (1) render a fourth, outside view (about 15 m back and 5 m up, looking at the tree centre), and
  one disc render with `color_type = "SINGLE"` to tell "no colour" from "covered"; (2) a reference that a person can
  read: the numpy `alpha_render` with near cull 0.5 m and a larger `rcap`, or a local proper splat renderer;
  (3) (b) KIRI 3DGS Render add-on: `gh` is not logged in here, so take the release through curl from
  api.github.com/repos/Kiri-Innovation/3dgs-render-blender-addon/releases/latest; check sha256 and licence; render
  the same views with EEVEE in background; note memory; (4) pick a winner by eye, put it in the builder behind a
  setting (`--scene-style`), cap the count so a window stays under 3 GB; (5) the `check_up` gate once it lands.
  The maintainer's window (pid 24720) was not touched by this work.
  - Try 2 (21.12.2026, worker 2): DONE except (b) KIRI and the Studio-window numbers.
    * Why try 1 was grey: the factory-startup default Cube (2 m, grey 0.8) sat at the origin, where N0 and all three
      study cameras were. Proof: factory startup, camera at the origin, Workbench flat → mean 231.0, std 0.4, exactly
      try 1's (a) and (d) frames. Tiny probe: a 4-colour mesh (BYTE POINT, FLOAT CORNER, even not set active) renders
      its colours in Workbench VERTEX. Build modes of the study now start from an empty scene.
    * Study `scripts/proto/scene_display_study.py` (report `work/scene_study/report2.json`, sheet
      `work/scene_study/sheet2.png`), display frame with --flip-up. Views: «eye» = a clear spot on the floor (2 m grid
      around N0, densest layer within ±1 m of the grid median floor, fewest points near the eye), here 10 m behind N0,
      floor z 2.25, eye z 3.85, level along N0's forward, fov 75; «above» = 2.5 × spread + 8 m back, 1.8 × spread + 8 m
      up, looking at the tree centre + 6 m forward, fov 70. N0 itself sits 2 m below the floor inside near clutter.
    * Headless numbers (build / reopen peak private, reopen = Blender start + file load before the script):
      (a) discs 1M hexagons (6M verts, Solid/Texture with the atlas): 1.73 / 1.64 GB, 0.4 s; (c) triangles 300k:
      1.33 / 1.24 GB, 1.0 s; (d) Blender PLY point cloud 2M: 1.44 / 1.30 GB, 0.4 s; (e) EEVEE alpha fans: 1M crashed
      at 2.9 GB, 400k crashed at 2.85 GB (0xC0000005 at the 3 GB job limit) after the first view; (a) all 2M discs
      not re-run (try 1: 2.86 GB build, over the window budget).
    * By eye on sheet2 (photo on top): (d) best — the fanged skull, horned skulls, bone bridges and the snowy floor read
      at eye height and from above; (a) the same from above, a hexagon mosaic close up at eye height; (e) blurry;
      (c) sparse and dim, skulls barely visible. The generated world has a snowy floor and pink membranes the photo
      does not have; the moon and sky were not in either view (not checked).
    * (d) found: Blender 5.3 draws an imported 3DGS point cloud as ellipsoids from `scale` (+ `rotation`); a
      `radius` attribute is ignored and without `scale` nothing is drawn. Workbench showed (d) in colour in the study
      file (colour type TEXTURE too), but inside the builder's tree.blend the same cloud with `col` renders grey
      (red 79, green 108; a fresh PLY import into tree.blend also grey). Cause not found (not colour mode, not the
      active attribute, not the modifier, not drivers). So the builder default is (a) discs.
    * Builder: `growth_tree_show.build_blend(scene_style=...)` and CLI `--scene-style {points,discs,triangles}`,
      default `discs` (`SCENE_STYLE`): `scene_discs()` caches `<tree dir>/scene_discs.npz` (at most 1M discs by opacity
      × area, opacity ≥ 0.3, quaternion w x y z) from `tree["ply"]`; no PLY file → triangles. `growth_tree_blend.
      disc_mesh` + `colour_atlas(k=6)`; «Размер точек сцены» and «Показать сцену» work on discs (Scale Elements per
      face) and on points (GN scales `scale`). `check(probe=...)` renders the scene collection alone in Solid/Texture.
    * Test `tests/test_scene_points.py`: four thin splats red/green/blue/yellow in front of a probe camera → pixels
      must be those colours (the same assertion failed with grey 79/79/79 while the point-cloud colour was broken);
      active colour `col`, UV map, 6 corners. Lane tests 26 passed (test_growth_tree_show + test_scene_points);
      negative control against 2d80b6a (no scene_style yet): NEG OK (2 failed).
    * LEFT: (1) lead's request 21.12: merge growth-planner (no-ff, commit 8add8cb has `check_up`/`UpAxisError` in
      `gigasplat/plan/tree_plan.py`), run tests, then call `check_up` on load in the builder: a failing tree must not
      open, write `show/side_slice.png` instead; true up in the old frame is (0.015, 0.099, −0.995) from
      `growth-planner/work/tree/up.json` (use v3 "up" when present). (2) the grey point cloud inside tree.blend:
      compare scene settings of `work/scene_study/d_points.blend` (colour) with a tree.blend (grey) property by
      property; if fixed, switch `SCENE_STYLE` to points. (3) Studio window peak / open time for discs 1M on the real
      tree (needs ≥ 4 GB free). (4) (b) KIRI 3DGS Render v5.1.0: zip 771 MB, sha256 3965ef73…96ae (GitHub digest),
      GPL-2.0; not downloaded: EEVEE-based, and EEVEE crashed at the 3 GB limit at 400k splats here.
  - Run 1 (12:45, pid 3208, old framing): replan to `120:*` done (plan 2 s, render 3 s, 37 pictures filled, file saved),
    slider 1 → 37 → 1 (73 steps, 0 mismatches), no new crash file, peak private 1.64 GB, minimum available 2.06 GB.
  - Run 2 (12:49) closed pid 3208 (the window the maintainer was looking at: `studio_open` closes this worktree's
    own window first); its window pid 20940 was then saved and closed by the watchdog at 12:52 (available 1.94 GB,
    private 1.68 GB, no crash file). The machine sits near the 2 GB floor: proofs now use 100k scene points.
  - Run 3 (12:58, pid 6672, 100k points): the watchdog saved and closed it before the first size shot (1.97 GB
    available, private 1.53 GB).
  - Run 4 (13:00, pid 18136, 50k points, opened at 3.77 GB available): B2a proven. Shots
    `work/tree_synth_v2/show/t6b_size_default.png`, `t6b_size_0.3.png`, `t6b_size_2.png` (default checked by eye:
    each node a compact ball of pictures, nodes apart, branch lines visible; 0.3× and 2× not looked at). Size drag
    1.0 → 0.05 → 2.0 → 1.0 in 80 timer steps finished. Then «Пересчитать план» ended in the panel's error box, as
    designed: the planner's memguard refused, «only 2.0 GB of RAM free, need 2.0 GB»; then the watchdog saved and
    closed the window (1.95 GB available, peak private 1.50 GB). No new crash file after runs 1–4 (the newest is still
    `tree.crash.txt` 12:16 from the earlier lane); 0 tracebacks in `work/studio_tree/studio.log`.
  - LEFT for B3 (a fresh worker): when available memory is at least 4 GB (the window takes ~1.5 GB, the planner's
    memguard wants 2 GB free, the watchdog quits below 2 GB), run
    `python -X utf8 scripts/proto/growth_tree_s15_proof.py C:/dev/gigasplat-wt/growth-tree-360-blend` (venv Python).
    It waits for 3.6 GB, rebuilds the synth v2 tree, opens the Studio window through the watchdog launch, takes the
    size shots, replans to `120:*` (shot `t6_panel.png` at step 12), drags the slider 1 → N → 1 (shot
    `t6_all_sphere.png` at N), replans back to the default and leaves the window open for the maintainer at mid. Then
    look at the shots, record the SUMMARY line (crash files, peak private, minimum available) here, and tick B3.
  - The maintainer's window: pid 3208 was this worktree's own window; run 2 closed it at 12:49, before the B2a
    request arrived. No window with «Размер камер» is open for him now. The proof script above leaves one open.

- [ ] C5 (lead, 21.12.2026, after the merge 60c05e9 with growth-planner S16d/S16e):
  - [x] 1. Two merge failures fixed. `tree_plan.load` now starts from the planner's own defaults of the S16d keys it
    knows (`WAIT_FIELDS`), so `from_fields(to_fields(s), s) == s` again; the panel already greys a field only while
    `planner_has(k)` is false, and all 12 are known now, so every field is live. `test_keys_colours_tiers_in_blender`
    had pinned «ждёт планировщик» (`not any(available_real)`): now `all(...)`; the «Как у земли» refusal is checked
    by simulating an old planner (`_PD = {}`), untouched node fields expect the planner's defaults (max 4, prune on).
    Lane tests (`test_growth_tree_show.py`, `test_tree_nav.py`, `test_scene_points.py`): 51 passed, 3 failed, all three
    because the planner job's inner memguard refused («only 1.8 GB of RAM free, need 2.0 GB»: the maintainer's window
    is open); `test_replan_job_runs_plan_then_render`, `test_panel_replan_rebuilds_tree_in_blender`,
    `test_flip_up_in_blender` NOT re-verified for that reason. Negative control for the round trip against 60c05e9:
    NEG OK.
  - [x] 2. View words. `tree_nav.look_ru` is the one source: «смотрит вперёд», «смотрит вправо 2», «смотрит вниз,
    назад» (D1B), «смотрит вверх (ряд 2), вперёд» (U2F), «… (широкий)» for the trunk's W views (WL2 used to read
    «WL 2»); the window label / panel card (`growth_panel.caption` via `dir_ru`) and the stub picture card
    (`growth_tree_show.dir_ru`) use it; arrows stay only in «ярус ↑2». New `test_view_words_say_where_it_looks`;
    negative control against e4a5077: NEG OK. `test_tree_nav.py` + `test_growth_tree_show.py`: 50 passed, 2 failed
    (`test_panel_replan_rebuilds_tree_in_blender`, `test_flip_up_in_blender`), both memguard refusals «only 1.8 GB
    free, need 2.0 GB», not re-verified.
  - [x] 5. (lead, mid-C5) Keys by simulated real input: done as C6 step 2 (all 12 pass, negative controls 0 changes). Plan:
    - `gigasplat/studio/launch.py` `studio_command(...)` (cmd built at line ~39) gets `event_simulate: bool = False`
      → `--enable-event-simulate` in the Blender command; an opt-in `--event-simulate` flag on `python -m gigasplat
      studio`, default off, documented «test windows only» (such a Blender ignores live input). Never on the
      maintainer's window (`work/studio_maintainer`): refuse the flag with that work dir.
    - Test with its own small window (or headless if `event_simulate` works with `-b`; probe first in one 64 px run):
      Blender with the flag on `gts.synth_v3_tiers(tmp, n_points=3000)` → tree.blend, register the panel/keymap, for
      each of the 12 keys of `tree_nav.keymap_items()` (Alt / Shift+Alt with → ← ↑ ↓ Home End): `window.event_simulate(
      "MOUSEMOVE", "NOTHING", x=, y=)` to the VIEW_3D WINDOW region centre, then the key PRESS and RELEASE with
      alt/shift; after each assert «Шаг генерации» (`gs_step`), the active camera, look-through (Shift), parent,
      child, trunk (Home), last (End) as `tree_nav.target` says (reuse `SEQ` / checks of `tests/blender_nav_check.py`).
    - Negative control: the same run with the keymap not registered must fail. Report which keys passed.
    - Memory: a window needs ~1.5 GB + 2 GB free for memguard; on 21.12 evening free RAM was ~2.0 GB with the
      maintainer's window (pid 22424) open, so wait for ≥ 3.6 GB available before starting a window.
  - [x] 3. Candidate `work/maintainer/tree_s16w_b120/` (wave plan, 120 views): render, 2M-point blend, node checks.
    - [x] Copied `tree.json`, `settings.json`, `points.npz`, `coverage.npz` from growth-planner `work/tree_s16_b120`
      (its `views/` are from the greedy plan of 14:38, older than the wave tree.json of 15:57, so not copied).
      `ply` (`…/v02/best/splats-1.ply`) and `grid.path` (growth-planner `work/tree/grid_e3841e927e63.npz`) exist.
    - [x] Render done: 120 views, mean 5.1 s, max 17.9 s, memguard exit 0, peak committed 2.91 GB, 615 s.
      Command: `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8
      scripts/proto/growth_tree.py render --out work/maintainer/tree_s16w_b120 --force`, retried every 30 s while
      refused (`render_tries.log`); log `work/maintainer/tree_s16w_b120/render.log`. The S16 b120 run took 638 s,
      peak 2.80 GB. If it died: rerun the same command without `--force` (it skips pictures already drawn).
    - [x] First build refused the wave plan: 130 views of nodes N37–N49 «not in nodes». The S16e budget cut removes
      whole nodes from `nodes` but leaves their views (all skipped, order null: node max views 46, budget 33, nothing
      new 23, pruned 10, no overlap 8, sky 5, view cap 5). Display fix: `growth_tree_show.drop_cut_views` drops such
      views in `load_tree`, in the Blender builder (`cut_views` in its result) and in the panel's numbers
      (`tree_plan.summary`); a generated view of a missing node still fails. New
      `test_v3_wave_plan_budget_cut_views_dropped`; negative control against c24c1da: NEG OK. (Planner side, for
      growth-planner: either keep the cut nodes or drop their views; not changed here.)
    - [x] Blend built: `python -X utf8 scripts/proto/growth_tree_show.py blend --tree
      work/maintainer/tree_s16w_b120/tree.json --scene-style points` → `work/maintainer/tree_s16w_b120/tree.blend`
      (120 views, 318 skipped shown, 130 cut views dropped, 2 000 000 points, frustum 0.2 m; up [0, 0, 1] from v3).
      Node checks on the planner's grid: 37 nodes, `inside_occupied` 0, `above_walkable` 36 of 37
      (`walk_height_min_m` −1.4: one node sits 1.4 m under the walkable surface above it), `clearance_min` 0.62 m,
      height over ground 1.6–17.9 m, `no_ground_or_inside` []. The up gate passes; its 5 node warnings (nodes 19, 27,
      29, 30, 33 at 0.6–1.6 m under the fitted ground plane) are against one plane on sloping ground, not the grid.
  - [x] 4. Headless shots of the candidate blend, no window: `blender -b work/maintainer/tree_s16w_b120/tree.blend
    --python-exit-code 1 --python scripts/proto/tree_candidate_shots_blend.py -- work/maintainer/tree_s16w_b120/show`
    under memguard (peak 2.72 GB, 7 s). In `work/maintainer/tree_s16w_b120/show/`: `above_order.png` (whole tree over
    the scene from above-behind, blue first → red last, readable), `above_order_tree.png` (same, tree alone),
    `side_tier.png` (tree alone from the side: tier 0 green, up orange, one down branch blue; from the side the world
    stands in front of the tree, so the scene is hidden), `trunk_cam.png` (through #001: the skull wall, nodes and
    branches ahead; the 48 objects of node N0 are hidden, they share the apex and filled the lens; their hide drivers
    are cleared in the unsaved session). Looked at each. `shots.json` holds each shot's c2w / fov.
    Open for the maintainer (the lead swaps the window; needs ~2.6 GB for 2M points):
    `python -m gigasplat studio --blend work/maintainer/tree_s16w_b120/tree.blend --work work/studio_maintainer`.
    Side effect: the first shot run (relative output path) wrote 4 PNGs to `C:\work\maintainer\tree_s16w_b120\show`;
    deleted, but the empty folders `C:\work\maintainer` and `C:\work` remain (the safety check refused rmdir of
    `C:\work`); remove by hand if they were not there before.

## C6 (lead, 2026-12-21): generations in the window, plus the key proof

The maintainer reads order numbers as "generations": close in space must mean close in generation, unless the two cannot see each other. A 1D view order of a 2D front cannot do that (ring k+1 at the same azimuth is a whole ring of numbers later). So the planner (growth-planner, Decisions S17c E4) now groups views into **generations** (band, round) and Atlas requests. The contract adds:
- view `gen` (int ≥ 1), `request` (int, global), `order` (kept);
- node `gen`, the first generation of its views;
- tree `generations`: [{gen, band, round, requests: [[view ids]]}].

Plans without `gen` (older ones) fall back to the current behaviour.

- [x] 1. Display by generation (865888a). `tree_nav.gen_info(views)` is the one source: generations only when
  every generated view has `gen` (else None = the order behaviour, also for a mixed plan); k / m by order inside the
  generation; N = the last generation. `tree_nav.move` → (step, camera, note): Alt+→ / Alt+← select the first camera
  of the next / previous generation (from anywhere inside the current one) and set the step to its last view;
  Shift looks through that camera; ↑ ↓ Home End as `target`. Builder: labels «2·4 ↓1» (`label_text(o, tier, gen,
  k)`), colour mode «генерация» (id `order`) = `order_colour(gen, N)`, so a node's sphere and branch (its first
  view's material) take its generation's colour; meta carries gen / k / m / request, `gs_nodes` node gen. Panel:
  `gen_line` under the slider «генерация 2 из 3 · кадр 4 из 6 · запрос 3», the card / overlay caption «2·4 · #9 ·
  узел N2 …», the operator report «генерация G · #at · узел». Fixture `growth_tree_show.synth_v3_generations` (14
  views: N0 gen 1 req 1; N1 + N2 gen 2, req 2 and 3; N3 gen 3 req 4; `with_gen=False` = fallback). New
  `tests/test_tree_generations.py` (+ `tests/blender_gen_check.py`, headless Blender on both blends): 16 passed.
  Negative control against e278207 (tree_nav, growth_panel, growth_tree_blend swapped): NEG OK, 15 failed (the
  Blender test by AssertionError), 1 passed = the fixture test (the fixture lives in growth_tree_show, not swapped).
  Lane tests (generations, tree_nav, growth_tree_show, scene_points): 72 passed, 0 failed.
  - Label of the panel's colour button «порядок» is now «генерация».
  - Label each view as «gen·k»: k is its 1-based place inside the generation, by `order`.
  - Colour views and stations by generation, on the same temperature ramp now used for order, spread over generations.
  - The slider still steps one view at a time.
  - The panel line under the slider reads «генерация G из N · кадр k из m · запрос R».
  - Alt+→ / Alt+← jump to the first view of the next or previous generation and show everything up to the end of that generation. Shift+Alt does the same and looks through the camera.
  - Alt+↑ / Alt+↓ (parent and child), Alt+Home and Alt+End keep their meaning.
  - Tests: use a hand-made fixture tree.json with 3 generations, 2 requests in generation 2, and views without `gen` (fallback). Each test has a negative control.
- [x] 2. Key proof by simulated real input (C5 step 5, the plan above). Done 21.12.2026, all 12 keys pass on the
  first run, negative controls change nothing.
  - `launch.studio_command(event_simulate=True, pre_python=[...])` → `--enable-event-simulate` and driver scripts
    before `startup.py`; refused (OSError) for any work dir with «maintainer» in its path; CLI `python -m gigasplat
    studio --event-simulate` (test windows only); `test_event_simulate_refused_for_maintainer` passes, negative
    control against 1b20b75 (launch.py): NEG OK (1 failed). Proof: `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2
    -- python -X utf8 scripts/proto/growth_tree_c6_keys.py work/c6`: the C6 fixture (14 views, 3 generations, 300
    points) → `work/c6/tree/tree.blend`; its own window (no bridge, inside the memguard job; peak committed 1.18 GB,
    37 s) runs `scripts/proto/growth_tree_c6_keys_blend.py`, which presses each key as `window.event_simulate`
    (MOUSEMOVE to the 3D view's WINDOW region centre, then PRESS / RELEASE with alt / shift) and logs step, active,
    selected, scene camera, view perspective / location; then writes `keys.json` and exits; the window closed itself
    (exit 0; only the maintainer's blender.exe 9016 left).
  - Keys (from step 1; want = `tree_nav.move`), all as wanted: Alt+End 1→14 #014; Alt+↑ 14→6 #006; Shift+Alt+↑
    6→1 #001 through the camera; Alt+↓ 1→6 #006; Shift+Alt+↓ 6→12 #012 through; Alt+Home 12→1 #001; Alt+→ 1→11
    #006 (generation 2 whole, its first camera); Shift+Alt+→ 11→14 #012 through; Alt+← 14→11 #006; Shift+Alt+←
    11→5 #001 through; Shift+Alt+End 5→14 #014 through; Shift+Alt+Home 14→1 #001 through.
  - Negative controls, the same 12 keys: add-on keymap removed (12 → 0 items) — 0 of 12 changed step, active,
    camera, perspective or view location; keymap back, Edit Mode on «узел N0» — 0 of 12 changed. Then, keymap back
    and Object Mode, Alt+→ moved again (1 → 11).
  - Log `work/c6/keys.json`, check `work/c6/summary.json`, Blender console `work/c6/blender.log`; shots (looked at
    each): `work/c6/c6_1_alt_right_gen2_whole.png` (panel «генерация 2 из 3 · кадр 6 из 6 · запрос 3», card «2·6 ·
    #11 · узел N2», #006 selected, colour button «генерация»), `c6_2_shift_alt_right_through_cam.png` (Camera
    Perspective #012, «генерация 3 из 3 · кадр 3 из 3 · запрос 4»), `c6_3_no_keymap_nothing_moved.png` (step 1,
    #001, unchanged after the 12 keys without keymap).
  - Fixture fix: `synth_v3_generations` redraws the stub cards of renumbered views (the first run's pictures still
    showed the pre-trim numbers, #64 on view #11).
  - Not verified: the number discs' «gen·k» text by eye in the window (the framing is edge-on to the discs; the text
    bodies are checked headless in `test_generations_in_blender`); the lead's live presses in the maintainer window
    (note (b) below) are the lead's.
  - Start a test window with `--enable-event-simulate` on a SMALL fixture scene (the fixture plan plus a few hundred points; not the 2M scene: memory).
  - Drive all 12 keys through `window.event_simulate`, and record the active object and view after each key.
  - Negative control: the same keys in Edit Mode, or with the add-on keymap removed, change nothing.
  - Save the log and 3 screenshots to work/c6/.
  - Never start event-simulate on the maintainer's window, and never touch it.

## Cost notes

- Worker B, 21.12.2026: most turns went to the Studio proof. The watchdog closed three windows because the machine sat
  at 2 GB available; one bridge call to a dead window waited 120 s. Two things would have made it cheaper: check
  available memory before opening a window (the proof script now waits for 3.6 GB), and have a proof script fail
  fast when the window pid is gone. The B2a size slider was added mid-stage; one test plus one proof run covered it.
- C1 (21.12.2026): most turns went to the quaternion check (3 runs: a kth bound, then no planar neighbourhoods at all) and to Blender 5 changes (Workbench colour enum `VERTEX`, `--python-exit-code`). Cheaper: a 5-line probe of the Blender enum and a run on 1 % of the splats before the full run.
- C1 try 2 (21.12.2026): most turns went to the point cloud inside tree.blend (invisible with `radius` only, then grey with `col`; 8 Blender probe runs). Cheaper: probe a new display inside the real tree.blend first, not in a factory scene, and render one 64 px frame before writing the builder branch.
- C2b (21.12.2026): most turns went to proving a camera pixel on the real tree (its cameras sit under the corrected ground, so eye/above views cannot see them; a third view from behind the trunk was needed). Cheaper: a 4-variant Blender probe first (it found the grey cause in one run), and checking node heights against the ground before choosing proof views.
- C3 (21.12.2026): most turns went to reading the builder, panel and planner code before step 1 (four files, ~2000 lines) and to the window memory budget (window + grid + plan only fit with 300k splats). Cheaper: a docs/agent-map.md with the builder/panel entry points and the frame rules, and a memory line in the brief ("window X GB + grid Y GB vs available") before planning a live window run.
- C4 (21.12.2026): most turns went to the two lead additions arriving mid-stage (H7, then H8-H10: each a new round of fields, builder, tests) and to four window runs (a format-brace bug, build before closing the old window, then two rounds of fixes seen only in shots: cut labels, the camera's own disc in the look-through view). Cheaper: send all contract additions in the brief, and give the proof script a dry run of its bridge snippets plus a 'look through one camera' check before the first full window run.
- C5 (21.12.2026): most turns went to waiting on the 10-minute render and to the trunk shot (3 reruns: a relative
  path Blender saved under C:\, then slider drivers re-showing hidden objects, then the node's branch tubes in the
  lens), plus memory refusals of the inner memguard in 3 tests. Cheaper: resolve paths before Blender, list objects
  within 1 m of a camera before a look-through shot, and run the lane tests when the maintainer's window is closed.
- C6 (21.12.2026): 22 replies; most went to reading the builder / panel / nav code before step 1 (four files) and two
  small test-syntax slips; the key proof passed on its first window run. Cheaper: a docs/agent-map.md naming the
  label / colour / nav entry points (tree_nav, build_tree, navigate), and a fixture whose stub pictures follow the
  renumbering from the start (one extra window run went to that).

## Lead notes after C4 (2026-12-21)

- [ ] On the window label and card, "вниз 1 · назад" (where the view looks) reads like the height tier ("ярус ↑2"). Make the view words say «смотрит вниз / вверх / назад» and keep the arrows only for the tier.
- [ ] Once growth-planner H8–H10 land: merge it, check that the fields are no longer greyed, and rebuild the maintainer copy on the real plan.

- [ ] (lead, 2026-12-21) Keys are proven by real input, not only by operator calls: (a) a test window started with `--enable-event-simulate` and `window.event_simulate` for all 12 keys, plus a negative control; (b) the lead presses them in the maintainer window through computer use and keeps screenshots. ((a) done in C6
  step 2; (b) open.) Maintainer: asked why the notes say that Blender does not accept commands from the agent.
