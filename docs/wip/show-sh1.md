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
- [x] 3 Builder written (worker 1), run to the end and fixed (worker 2, SH1b).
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
  - SH1b (worker 2): quaternion -> matrix checked on z+90, y-90, x+180 (max err 2e-16) and on the 65 real frames
    (orthonormal, det 1): QUAT OK. `build mexica` OK; `build kitchen2` first refused plan A (skipped views with
    yaw_deg 399 / 363 from test-bed): the show copy wraps |yaw| > 360 into -180..180 (planner files untouched), then
    OK, builder up gate passed on all three kitchen2 plans. Validator test `tests/test_show_sh1_validate.py` (3: S19
    same and skipped bands valid, inward refused, older tree keeps +1): 3 passed, NEG OK against 05efb54 (2 failed).
    Panel tests + both SH1 files: 80 passed (`work/show/t_panel.log`; run with
    `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe`: the system python has no OpenEXR / typer).
  - His 65 NOT at eye height: in `work/show/mexica_plain.png` the white frusta hang over the chasms and paths;
    height over the splats right under them p10/p50/p90 3.9 / 13.1 / 52.5 m (S19 stations 1.9 / 3.1 / 15.0 m).
    The collection stays hidden (eye icon); its frame is not verified.
  - mexica is a closed World Labs sphere: from the saved top view (111 m up) the window saw only the dome. The
    .blend now carries a Geometry Nodes modifier «Срез купола выше 39.7 м» on «Сцена точки» (splats above 3 m over
    the highest station hidden, as the top render's clip); its eye icon brings the dome back.
- [x] 4 Proof (`work/show/<scene>/check.json`; check now renders the mexica oblique from inside the sphere at the
  clip height with a 90° lens, and a His-65-alone oblique `_plain.png`; it reports camera heights per collection).
  - mexica: 1 500 000 splats; «S19 plan, 59 views» 59 cameras, 19 generations, shown (active, slider 59/59);
    «S20 newest (s20d/mex), 38 views» 38 cameras, 12 generations, hidden (growth-planner wrote s20d between the
    builds; the first build had s20c, 22 views); «His 65» 65, hidden. Captions «1·1 · #1 · узел N0 · смотрит
    вперёд · фото · запрос 1», «2·1 · #2 · узел N0 · W40P6 · известно 41 % · запрос 1», «3·1 · #3 · … 52 % ·
    запрос 1».
  - kitchen2: 1 500 000 splats; «Plan A, 25 views» 25 cameras, 12 generations, shown (active, 25/25); «Plan B» 24 / 9,
    hidden; «Plan C» 19 / 19, hidden; «Photo (source camera)» 1, shown. Captions «1·1 · #1 … фото · запрос 1»,
    «2·1 · #2 · W36P0 · известно 46 %», «2·2 · #3 · W0P30 · известно 37 %».
  - `mexica_top.png`: right side up (paths and towers seen from above), frusta small (0.74 m) but visible in
    generation colours, gen·k numbers too small to read at the whole-plan scale (readable in the window).
  - `mexica_oblique.png`: right side up (skull buildings upright, path on the ground), frusta small but visible,
    numbers not readable at this scale.
  - `kitchen2_top.png`: right side up (terrace, table and greenhouse from above), frusta (0.49 m) clear, numbers
    such as «10·1», «10·2», «12·4» readable.
  - `kitchen2_oblique.png`: right side up (house wall and balcony upright), frusta well sized, the nearer numbers
    readable.
  - `mexica/S19/show/side_slice.png`: the valley floor lies right under the station dots and the walls rise on both
    sides, so the ground is under the cameras (three dots at the left end sit slightly under the floor line); the
    builder gate's red ground line cuts across the U: its plane fit is fooled by the sphere, not by a flip.
- [x] 5 Two windows open (launched with the blender-panel venv python, own work dirs, watchdog on):
  - pid 15896 «mexica [C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\mexica.blend] - Blender 5.3.1»,
    `--work work/studio_show_mexica`; opened in the top view (rotation identity), S19 plan visible, panel «Рост
    деревом» open on the Gigasplat tab (bridge screenshot).
  - pid 21092 «kitchen2 [C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\kitchen2.blend] - Blender 5.3.1»,
    `--work work/studio_show_kitchen2`; free RAM before it 5.75 GB. Plan A visible, panel open; read tilted ~40°
    10 s after the start, the panel's `setup_window()` put it back to top (identity).
  - After that both views turned without any command of mine (mexica ~96°, kitchen2 ~7°, then stable for 5 s):
    someone at the screen; left as they are. Free RAM with both open 4.62 GB.
  - Open items, not SH1: His 65 frame; test-bed plans write unwrapped yaws of skipped views (wrapped only in the
    show copy).

## SH2: S20d main plan, His 65 frame, window swap (worker 3, 22.12.2026)

### Status

- [x] 1 His 65 frame. Source: `C:\dev\gigasplat-wt\web-import\work\web\cameras.json` (World Labs NOVA walk of 20.12:
  frame 000 = his posed photo, 001-064 generated; Atlas «rub» axes, y up). Splats: `mexica-splats-1 (2).ply` is the
  PLY export of the same world (growth-planner `docs/wip/s17-calibration.md` G2: its z-buffer equals his refined SPZ
  under identity). The show already uses identity Atlas -> raw PLY, then Rp = frame_fix @ ply_to_tree_frame().
  Proof (`scripts/proto/show_sh2_his65.py`, `work/show/sh2/his65.json`): his frame 000 under Rp lands on the S20d
  plan's own photo_pose (0.0000 m, 0.04°, hfov 81.315 both); our splats rendered through his cameras correlate with
  his frames 0.286 (mean of 8 frames) as built, against 0.113 at eye height over the surface below, 0.048 / 0.012 at
  export scale 0.5 / 2 and 0.056 / 0.031 at 5 / 10 m lower; `his65_reproj.png` shows the same tower and bridges in
  frames 027 and 055 as built and not at eye height. Heights over the surface right below: His 65 p10/p50/p90
  3.0 / 12.1 / 48.4 m (53 with a surface within 2 m; 7 of 65 within 1.5 m of eye height); S20d stations 2.0 / 2.8 /
  33.7 m. `his65_side.png` (look at `his65_side_view.png`): right side up, decks as orange bands, his cameras 1-11
  2-6 m over the deck, from 13 on climbing to ~20-45 m over the chasms. `his65_top.png`: red dots with heights over
  the splats, many over the void between the decks. **Pass condition not met; His 65 stays hidden.** Why: the only
  transform the evidence supports is the one already in use (photo pose equal to 0 mm, reprojection best by 2.5x over
  every alternative), and under it his cameras are where his web walk put them: he flew the World Labs camera through
  the air between the decks, 7.5-46.5 m high in the tree frame. Moving them down to eye height would be a guess that
  the pictures contradict (frame 027 and 055 lose the match), so no transform can bring them to eye height and stay
  true to his frames.
- [x] 2 S20d the main plan: `show_sh1.py` scene `mexica_v2` = S20d (`growth-planner/work/s20/s20d/mex/tree.json`,
  57 views of 99, 55 nodes; coverage x1 0.8117 per s20-decisions.md, the file's coverage_total says 0.8516) active with
  the slider and the 12 keys, S19 (59) hidden, His 65 hidden. Caption test parametrized over s20c and s20d: 5 passed,
  NEG OK against 05efb54 (both real-plan cases failed).
- [x] 3 `show_sh1.py build mexica_v2` (cached 1.5 M splats and points.npz copied from work/show/mexica; dome cut at
  35.44 m) and `check mexica_v2` (`work/show/mexica_v2/check.json`, logs `work/show/build_mexica_v2.log`,
  `check_mexica_v2.log`): 1 500 000 splats; «S20d plan, 57 views» 57 cameras, 20 generations, visible, active, slider
  57/57, 55 nodes, heights over the splats p10/p50/p90 1.99 / 3.17 / 19.68 m; «S19 plan, 59 views» 59 / 19 gens,
  hidden; «His 65» 65, hidden. Captions «1·1 · #1 · узел N0 · смотрит вперёд · фото · запрос 1 · небо 10 % · близко
  0 %», «2·1 · #2 · узел N0 · W41P0 · известно 46 % · …», «3·1 · … 59 % …».
  - `work/show/mexica_v2_top.png`: right side up (decks, towers and the orange path from above, chasms between),
    frusta in generation colours; gen·k numbers too small to read at the whole-plan scale (a 3x crop shows labels
    but not legible), as in SH1b; readable in the window when zoomed.
  - `work/show/mexica_v2_oblique.png`: right side up (skull building upright, bridges over the chasms), frusta on the
    decks, foreground numbers readable («5·2 ↑3», «7·2», «8·2» in a crop).
- [x] 4 Window swapped. New: pid 16692 «mexica_v2 [C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\mexica_v2.blend]
  - Blender 5.3.1», launched (Start-Process, hidden launcher python pid 12840) with the blender-panel venv:
  `python -X utf8 -m gigasplat studio --work work/studio_show_mexica_v2 --blend work/show/mexica_v2.blend`. Bridge
  (`work/show/sh2/probe_window.py`, `shot_window.py`): view rotation identity (top), sidebar on the Gigasplat tab,
  «Рост деревом» open with «Шаг генерации 57», eye icons Сцена / S20d on, S19 / His 65 off; screenshot
  `work/show/sh2/window_mexica_v2.png`: gen·k numbers («15·2 ↑2», «5·1 ↑1») readable on the decks. Old window pid
  15896 closed with a normal close (no force) after that; kitchen2 pid 21092 untouched.
- Open items: His 65 visible only on request (true poses, 12 m median over the decks); the top proof render cannot
  show legible numbers at the whole-plan scale (the window can).

## SH3: the six test-bed variants in kitchen2_v2 (worker 4, 22.12.2026)

Plans `C:\dev\gigasplat-wt\test-bed\work\t_bed\plans\{A,B,C,D,D-wide,E}\tree.json` and `t2_requests.json` (test-bed
e2ad9b4, read-only). Python: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe`.

### Status

- [x] 1 Builder. `show_sh1.py` scene `kitchen2_v2`: A main (slider, 12 keys), B, C, D, D-wide, E hidden with all views
  shown; source-photo camera kept. `prepare(name)` makes the show copies in memory: D and D-wide (kind «t_bed skeleton
  plan (T1d)», no frame fields) are lifted to contract v3 on A's frame (same grid, N0 at the same point; `skeleton_to_v3`:
  node forward from its first view, via_view the photo view, level = depth, known 0 with `known_na`, sky / near /
  depth_median under the S20 names); every view's `request` = its request in t2_requests.json by frame id
  (`apply_requests`, refuses a plan / export mismatch; the photo #1 gets none, B's widened N0-F gets 1). The SH1b yaw
  wrap is dropped: all plans of all four scenes validate without it. Blender side (`show_sh1_blend.cards`): every
  camera carries `gs_card` (the panel's caption text, Object Properties › Custom Properties); D-wide's 12 context-only
  skeleton views are renamed «опора #0NN S…» (collection, objects, material), drawn magenta (0.95, 0.1, 0.85) with
  white numbers, card ending «опора (только контекст)». `tree_nav.caption` leaves out «известно» when known is None
  (D, D-wide). Check renders a hidden plan in the scene's `also` (D-wide) alone with the photo, framed on its stations.
  Test `tests/test_show_sh3.py` (5): 5 passed; with test_show_sh1 + _validate 13 passed; NEG OK against b5b058d
  (5 errors; show_sh1.py, tree_nav.py, show_sh1_blend.py swapped). tree_nav + generations tests: 40 passed.
- [x] 2 Built and checked with the step-3 command (memguard 3 GB: exit 0, peak committed 1.93 GB of the outer
  process; Blender runs under the builder's own 3 GB guard; log `work/show/rebuild_kitchen2_v2.log`, result
  `work/show/kitchen2_v2/check.json`). Splats reused from `work/show/kitchen2` (scene_splats cache, points.npz copied).
  Builder up gate ok on all six. 1 500 000 splats; per collection (cameras / generations / requests / «опора» / eye):
  «Plan A, 25 views» 25 / 9 / 3 / 0 / shown, active, slider 25/25, 24 nodes; «Plan B, 24 views» 24 / 10 / 3 / 0 /
  hidden; «Plan C, 21 views» 21 / 20 / 20 / 0 / hidden; «Plan D, 25 views» 25 / 3 / 2 / 0 / hidden; «Plan D-wide, 25
  views, 12 опора» 25 / 3 / 2 / 12 / hidden; «Plan E, 25 views» 25 / 2 / 1 / 0 / hidden; «Photo (source camera)» 1,
  shown. Cards: A «2·1 · #2 · узел N0 · W36P0 · известно 46 % · запрос 1 · небо 2 % · близко 0 %», A #25 «9·3 · …
  запрос 3», C #21 «20·1 · … запрос 20», E #25 «2·24 · … запрос 1», D #25 «3·12 · #25 · узел F12 · Y120P0 · запрос 2 ·
  небо 12 % · близко 0 %», D-wide #2 «2·1 · #2 · узел S1 · Y300P0 · запрос 1 · небо 0 % · близко 0 % · опора (только
  контекст)»; the photo #1 has no request (B's widened N0-F: «запрос 1»).
  - `work/show/kitchen2_v2_top.png` (plan A): right side up (terrace with table and chairs, greenhouse from above),
    frusta in generation colours, numbers such as «7·1», «8·1», «5·2», «9·2» readable.
  - `work/show/kitchen2_v2_oblique.png` (plan A): right side up (house wall and balcony upright, table on the
    terrace), frusta visible, numbers small, the nearer ones readable.
  - `work/show/kitchen2_v2_dwide_top.png` (D-wide alone with the photo, framed on its stations): right side up (same
    terrace and greenhouse), the 12 «опора» stations magenta (branches, nodes, frusta) beside the red fill, one reaching
    up the north strip; numbers not readable at this scale (crop `work/show/sh3/dwide_top_crop.png`: discs, digits
    blurred), so read them in the window.
  - `work/show/kitchen2_v2_dwide_oblique.png`: right side up (house upright), magenta and red branches fan out from
    the photo station over the terrace; numbers not readable at this distance.
- [x] 3 One-command rebuild (from the worktree; reads the current test-bed plans and t2_requests.json, refuses a plan
  that does not match the export, builds and checks):
  `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/proto/show_sh1.py rebuild kitchen2_v2`
  (~1 min with the splat cache). It overwrites `work/show/kitchen2_v2.blend`; an open kitchen2_v2 window keeps the old
  scene until File › Revert or a reopen.
- [x] 4 Window swapped. Old kitchen2 pid 21092 closed with a normal close (CloseMainWindow, exited within 8 s, no
  dialog) after the build and check. New: pid 21948 «kitchen2_v2 [C:\dev\gigasplat-wt\growth-tree-360-blend\work\show\
  kitchen2_v2.blend] - Blender 5.3.1», launched (Start-Process, hidden launcher python pid 16272) with the blender-panel
  venv: `python -X utf8 -m gigasplat studio --work work/studio_show_kitchen2_v2 --blend work/show/kitchen2_v2.blend`.
  Bridge probe (`work/show/sh3/probe_window.py`, via `python -m gigasplat blender exec <file> --work
  work/studio_show_kitchen2_v2`): view rotation identity (top), sidebar on the Gigasplat tab, «Рост деревом» open with
  «Шаг генерации 25» and «генерация 9 из 9 · кадр 3 из 3 · запрос 3», eye icons Сцена / Plan A / Photo on, B, C, D,
  D-wide, E off. Screenshot `work/show/sh3/window_kitchen2_v2.png`: all of plan A in view (7·1 in the north to 9·2 in
  the south), numbers such as «7·1», «8·6», «7·5» readable. mexica_v2 pid 16692 untouched (alive).
- Open items: D-wide's numbers are readable only zoomed in the window (renders at whole-plan scale blur them); hidden
  variants have no panel card (the panel shows the active plan only); their card text is each camera's `gs_card`
  custom property. After the next planner stage: run the step-3 command, then reopen or revert the window.

## Cost notes

- SH1 worker 1 (22.12.2026): 46 calls; most went to reading the 477-line lane status and four builder / panel files
  to find the multi-plan entry points, then three failed build runs (validator depth rule, raw-splat up gate on a
  sphere world, scipy missing). Cheaper: an agent-map for the Blender builder (build_tree, set_slider, naming,
  drivers), and a 1 % dry run of the build that runs validate + up gate + imports before the full Blender run.
- SH1b worker 2 (22.12.2026): ~45 calls; most went to failures found only by running: kitchen2 yaw > 360, a
  mathutils @ numpy error in check, the oblique and then the window seeing only the World Labs dome (two rebuilds,
  one window reopened), and finding a python with OpenEXR / typer. Cheaper: the lane's python path in the status
  file, and a `dome` flag known up front for World Labs scenes (they are closed spheres; every outside view fails).
- SH2 worker 3 (22.12.2026): ~33 calls; most went to finding His 65's frame (web-import status, then growth-planner
  s17-calibration.md already had the answer: PLY = his SPZ under identity) and to bridge usage (`exec` takes a file
  path, `shot(path, None)` keeps the view). Cheaper: a «sources and frames» line per scene in agent-map (His 65 ->
  cameras.json, identity, S17 G2) and the bridge's exec / shot signatures in the lane status.
- SH3 worker 4 (22.12.2026): ~30 calls; most went to learning that test-bed's D / D-wide trees are a different format
  (no frame fields, no known, level 0 under depth 1) that the builder's validator refuses, found one error class per
  run. Cheaper: test-bed writing its skeleton plans in the planner's v3 contract (or a «validate with
  growth_tree_show» line in its export check), and the bridge CLI (`python -m gigasplat blender exec <file> --work`)
  noted here, which SH2 had to find too.
- S22b worker (22.12.2026, both lanes, ~60 calls): most went to the S20 suites (6 failures, each classified by a
  run on the old code and a pinned rerun, ~2 min each) and to learning by build that the planner cuts a copy-dropped
  view's node and that `shot(..., area=True)` writes blank PNGs. Cheaper: the suites run by the stage that changed
  the defaults (S22), and the bridge's `shot` area caveat and the panel's colour re-apply on open noted here.
- SH-T2 worker (22.12.2026, ~33 calls): most went to reading the builder pair (show_sh1 / show_sh1_blend, ~740 lines)
  and the panel's colour path to find where «запрос» had to go, then one rebuild + window reopen because his path
  cameras were drawn at the plan's tiny frustum size. Cheaper: an agent-map entry for the show builder (scenes(),
  build args, plain_frusta, colour modes) and a frustum-size rule per layer known up front.
- SH-T2b worker (22.12.2026, ~40 calls): most went to look-and-fix rounds on the live window (4 rebuild + relaunch
  + shots cycles: sidebar hid the path end, labels too small, overlay copies smeared over the 3D numbers, hidden
  objects' matrix_world at identity) and the lead's mid-task photo check. Cheaper: a headless screenshot of the
  built .blend at the window size (no relaunch per round) and the sidebar width / viewport lens noted for framing.

## S22b

The Z14 default plan (Z14b: cap 32, one request, `known_lo` 0) as the main plan of both windows. Plans:
`growth-planner/work/s22b/mexica_z14/tree.json` and `kitchen2_z14/tree.json` (growth-planner 7a1923a, `s18_run.py`
with no `--set`; see growth-planner `docs/wip/s22-requests.md` S22b).

### Status
- [x] 1 Merge growth-planner b378038 (no-ff, merge 6416594, no conflict).
- [x] 2 `show_sh1.py`: mexica_v2 = «Z14 32» (main, slider, 12 keys) + «Сравнение S20d» hidden + S19, His 65 hidden;
  kitchen2_v2 = «Z14 32» main + A, B, C, D, D-wide, E hidden (skeleton plans still lifted on A's frame: scene `base`;
  export request numbers only for the six). Main plan coloured by request (`show_sh1_blend.request_colours`: request 1
  orange, 2 light blue, ...; label «Z14 32 · N кадров с фото · запрос 1 оранжевые · отброшено копий 1 (серые)»); a
  view the copy check dropped stays a grey skipped frustum named «<id> отброшен (копия фото 57 %)», its label
  «отброшен: копия фото 57 %» (`growth_tree_show.skip_label` reads `copy_note`, set by `show_sh1.copy_notes` from
  `viewer.export.copy_flags`). The slider is unchanged (generation order). Show copy wraps a yaw past 360 (kitchen2 Z14
  pruned view `N0-W324P0` yaw 399, a planner open item since SH1). Test `tests/test_show_s22b.py` (3) + SH1 / SH3
  show tests (SH3's two «A first» tests now expect Z14 first and skip it for the export requests): 16 passed;
  NEG OK against b75f320 (3 failed; show_sh1.py, growth_tree_show.py swapped).
- [x] 3 Rebuilt both with the SH3 step-3 command (memguard 3 GB, exit 0, peak 1.64 / 1.90 GB; logs
  `work/show/s22b/rebuild_<scene>.log`), check passed (`work/show/<scene>/check.json`): mexica_v2 1 500 000 splats,
  «Z14 32 · кадров с фото: 33 · запрос 1 оранжевые» 33 cameras, 11 generations, 1 request, active, slider 33/33,
  frustum 1.49 m; S20d (57), S19 (59), His 65 hidden. kitchen2_v2 1 500 000 splats, «Z14 32 · кадров с фото: 32 ·
  запрос 1 оранжевые · отброшено проверкой копий: 1 (серые)» 32 cameras, 13 generations, 1 request, active, slider
  32/32, frustum 0.49 m, copy drop `N1-Y3P0` drawn in «Z14 · отброшены проверкой копий: 1» (grey, labelled
  «N1-Y3P0 отброшен: копия фото 57 %»; its node was cut by the planner, so it is drawn as a plain grey frustum);
  A..E hidden with their request numbers, photo camera shown.
- [x] 4 Windows. The old pids 16692 (mexica_v2) and 21948 (kitchen2_v2) were already gone (no blender.exe running
  at all before the launch), so nothing was closed. New (Start-Process, hidden launcher, blender-panel venv, studio
  soft watchdog): **pid 11000** mexica_v2 (launcher 20012, `--work work/studio_show_mexica_v2`), **pid 8640**
  kitchen2_v2 (launcher 23732, `--work work/studio_show_kitchen2_v2`); free RAM after both 4.33 GB. Eye icons: Сцена +
  Z14 on, every comparison off; slider 33/33 and 32/32. Shots by `gigasplat blender exec work/show/s22b/shots.py
  --work <work>` (bridge `shot(path, None, False)`; `area=True` wrote blank 612-byte PNGs), window left in top view:
  - `work/show/s22b/mexica_v2_top.png`: views follow the central deck from the south bulb (6·4, 6·5, 9·1 at the
    bottom) north to gen 10-11 at the top edge; the west chasm and the east fringe have no station.
  - `work/show/s22b/mexica_v2_side.png` (from the south, inside the dome): cameras at deck level in the middle,
    gen 8-10 up by the skull buildings at the back; the left plaza and the near foreground are empty.
  - `work/show/s22b/kitchen2_v2_top.png`: views around the house and terrace and down the south path (7·5, 12·2);
    the corridor north of the house (only 10·3) and the east lawn beyond x about 9 are empty.
  - `work/show/s22b/kitchen2_v2_side.png`: frusta on the terrace, the balcony and the roof (10·2, 10·3, 13·1
    high); the foreground roofs and the garden on the left have none.
  - **Not done:** request colours show only on branches and nodes; the panel re-applies its colour mode
    («генерация») to frusta and labels when the window opens, so frusta stay in generation colours. Both Z14 plans
    have one request, so a request colour would be one colour anyway; a «запрос» mode in `tree_nav.COLOUR_MODES`
    is the fix. The grey copy-drop frustum was not checked by eye in the shots (built and counted in build.json).

## N1b

The walk plan in mexica_v2 (brief N1b step 3). **Not started**: the worker stopped after walk-plan steps 1-2
(walk-plan 03b7020, pushed). The exact list of what is left is in walk-plan `docs/wip/walk-plan.md`, "## N1b",
status item 3 (merge walk-plan no-ff, mexica_v2 = walk drone main + foot / Z14 / S20d hidden + «Прогулка Андрея:
36 линий» visible with his lines, test + NEG, rebuild under memguard, then swap window pid 11000; leave pid 8640).
Nothing changed in this worktree; pid 11000 (mexica_v2) and pid 8640 (kitchen2_v2) untouched.

## SH-T2

His scene «тест 2» (web-import `work/web_t2`, no splat) with the walk planner's plan (`walk-plan/work/t2/plan`, 59
views in 2 requests + the photo) in a third window «t2». Python: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe`.

### Status
- [x] 1+2 (one commit; same files) Scene «t2» in `show_sh1.py`: `points` = web_t2 `points.npz` (planner frame = the
  plan's frame: plan `photo_pose` equals his frame 000), drawn by `show_sh1_blend.npz_points` as the builder's coloured
  triangles (growth_tree_blend.run's style; no PLY); his 11 cameras (`tree_his.json`, `his_frames`) as «Путь Андрея:
  11 кадров», orange (his light blend's path colour), numbers 000-010, path line, shown; the plan main (slider, keys),
  requests from the plan folder's `requests.json` (`plan_requests`; the tree's per-view `request` is 1 for all);
  «Фото Андрея (кадр 000)» shown. Plan folder = launch option: `show_sh1.py rebuild t2 --plan <dir>` (or env
  `GIGASPLAT_T2_PLAN`); the folder name is in the layer label «План прогулки (plan) · …». «запрос» colour mode:
  `tree_nav.COLOUR_MODES` + `REQUEST_COLOURS` (1 синие, 2 зелёные, 3 фиолетовые, 4 жёлтые; photo white),
  `request_legend` «запрос 1 из 2 синие · запрос 2 из 2 зелёные»; `view_colours` carries «request», so the panel's
  overlay and the enum keep it; the builder sets `gs_colour` = request before the main plan of a request-coloured
  scene. S22b's `request_colours` now uses the same palette (Z14 label «запрос 1 из 1 синие»; test updated; the open
  S22b windows were built before and still show orange). Tests `tests/test_show_t2.py` (4) + show s22b / sh1 /
  validate: 15 passed; sh3, tree_nav, tree_generations, growth_tree_show: 75 passed. NEG OK against 3a6e77f
  (tree_nav + show_sh1 swapped: collection error; tree_nav alone: 3 failed, 1 passed). Logs `work/show/t2/*.log`.
- [x] 3 Built: `show_sh1.py rebuild t2` under memguard 3 GB (exit 0, peak 1.37 GB, 5 s; `work/show/t2/rebuild_t2.log`,
  `build.json`, `check.json`): 300 000 depth points; «План прогулки (plan) · кадров с фото: 60 · запрос 1 из 2 синие ·
  запрос 2 из 2 зелёные · фото белое» 60 cameras, 18 generations, 2 requests, slider 60/60, colour mode «request»
  (request colours in meta: blue, green, white photo); «walk · отброшены проверкой копий: 5» grey (copy drops whose
  node was cut, as S22b); «Путь Андрея: 11 кадров» 11 orange frusta with their own size (0.25 × median step, his steps
  ~4.6 m; the plan's frustum was too small to see them) + path line; «Фото Андрея (кадр 000)» shown. Window: **pid
  24120** «t2 [...\work\show\t2.blend] - Blender 5.3.1» (launcher 12980, Start-Process hidden, blender-panel venv,
  `python -X utf8 -m gigasplat studio --work work/studio_show_t2 --blend work/show/t2.blend`); the first window (pid
  6784) was mine, closed normally before the rebuild with larger path cameras. pids 11000 and 8640 were not running
  when SH-T2 started (Get-Process listed no blender.exe); nothing else touched. Panel: «Цвет: запрос» selected on
  open, eye icons all on (scene, plan, grey drops, his path, photo; nothing else in the file). Shots
  (`python -X utf8 -m gigasplat blender exec scripts/proto/show_t2_shots.py --work work/studio_show_t2`, window left
  in the top view):
  - `work/show/t2/t2_top.png`: the plan's numbers run along his orange path from the bottom right (photo) to the top
    left, blue (request 1) over the first half, green (request 2) over the second.
  - `work/show/t2/t2_side.png` (from his photo along the path): his 000 / 001 frusta fill the foreground, the plan's
    blue and green numbers stand on the path ahead in front of the point wall.
  - `work/show/t2/t2_start.png`: orange 000-003 along the path start, the plan's first blue numbers (2·1, 3·1, 4·x)
    beside his 002-003, green further on; his numbers are flat for the top view and read edge-on here.
  - Reload from another plan folder: `python -X utf8 scripts/proto/show_sh1.py rebuild t2 --plan
    C:\dev\gigasplat-wt\walk-plan\work\t2\plan_f`, then close pid 24120 and relaunch with the studio command above.

## SH-T2b

The t2 window readable at whole-path scale (lead's check of t2_top.png: 0.11 m frusta invisible, «gen·k» numbers piled
along the path). Python: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8`.

### Status
- [x] 1 Code + test. New `gigasplat/studio/label_layout.py` (no bpy): `short_texts` «request·index» («фото» for the
  photo), `arrow` / `anchor` / `spread` (labels pushed apart in the ground plane, his numbers fixed obstacles,
  deterministic), `plan_labels`, `path_theta`, `mark_overlay`. `show_sh1.py`: t2 plan `style="walk"`,
  `plan_frustum` = max(frustum_for, 0.026 x XY extent) (plan_f: 0.11 -> 0.882 m; other scenes unchanged).
  `show_sh1_blend.py`: `walk_style` (frusta lines 0.035 d, flat direction arrow per view, label disc r = 0.65 d,
  text «1·5» turned to the path view, leader line arrow tip -> moved label, all on the apex pivot and the slider;
  meta label / r / text updated for the panel overlay), top view turned along his path (start left), his numbers
  turned the same, `gs_marks` = his 11 number objects. `growth_panel._draw_marks`: his numbers drawn facing the eye
  at 16 px when the flat 3D number is seen from the side (|ray z| < 0.85) or under 16 px. plan_f layout: anchors
  min gap 0.08 r -> 2.15 r after spread, moved median 0.35 m, max 1.09 m. Tests `tests/test_show_t2b.py` (4) +
  `test_show_t2.py` (4): 8 passed. NEG OK against f7c2f78: builder + panel + label_layout swapped (collection error);
  builder + panel only: 3 failed, 1 passed (the pure overlay rule test).
- [x] 2 Rebuilt and relaunched; after the first look three fixes (same files): labels r 0.65 -> 0.8 d (0.705 m,
  «2·17» readable in the top view); top view turned along his path (start left), distance (along + 4 m) / 1.08,
  centre moved 0.15 x distance right of the sidebar; his numbers now ONLY screen-space (`gs_marks` with `p` = place,
  `v` = frame for the eye icon; the flat 3D numbers hidden in the view: a copy over them read as a smear; a
  view-hidden object's matrix_world reads identity after load, so all 11 first stacked at 000), font = 3D size on
  screen clamped 16-30 px, marks close on screen stack upwards. Lead's urgent check (maintainer: «повернутая
  фотография первого кадра или ещё одно фото?»): cameras within 3 m of the photo in the window:
  «Фото Андрея (кадр 000) фото» and «Путь Андрея 000» at (-0.052, 0.062, 0.753), yaw 90.7 pitch 8.0, 0.0 deg apart
  (before and after: no frame defect); «Путь Андрея 001» 0.84 m, 34.9 deg (expected); «002» 2.56 m, 34.9 deg;
  plan view «#001 N0-F» at (0.073, 2.058, 1.624), 2.18 m ahead and 0.87 m up, 0.0 deg from the photo: the walk
  planner's root station view (no request; raw plan_f tree.json has it there, not the builder). It was labelled
  «фото» and drawn photo-white: now `label_layout.at_photo` (<= 0.05 m, <= 1 deg) decides; N0-F is «0·1», grey.
  Build (memguard 3 GB, exit 0, peak 1.60 GB, 7 s; `work/show/t2/rebuild_t2b.log`, `build.json`): frustum 0.882 m,
  label r 0.705 m, label min gap 0.068 r -> 2.15 r, moved median 0.62 m / max 1.9 m, 50 leaders, 86 arrows. Tests
  `test_show_t2b.py` (5) + `test_show_t2.py` (4): 9 passed. NEG OK against c057358 (label_layout alone: 3 failed,
  2 passed; label_layout + panel + blend: 4 failed, 1 passed). Windows: pid 24120 closed normally
  (CloseMainWindow); my interim windows 12096 and 2060 closed normally, 11152 too; 23192 (mine, a save prompt after
  my shot script) stopped. **New window pid 6856** «t2 [...\work\show\t2.blend]», launcher 6992 (studio command
  of SH-T2). Shots (`show_t2_shots.py`, top now = the window's own `gs_view`):
  - `work/show/t2/t2_top.png`: whole path left to right, his 000-010 orange, 86 labels blue / green / violet
    «1·8», «2·15», «3·24» apart, grey «0·1» at the start.
  - `work/show/t2/t2_side.png`: from his photo along the path; his numbers face the eye (000 beside the photo
    frustum, 001-010 stacked up the path), grey N0-F frustum ahead, not white.
  - `work/show/t2/t2_start.png`: 000 / 001 / 002 readable at the start, 003-010 along the path, grey «0·1».
  - Reload for a later plan (plan_g) unchanged: `python -X utf8 scripts/proto/show_sh1.py rebuild t2 --plan
    C:\dev\gigasplat-wt\walk-plan\work\t2\plan_g` (venv python, under memguard), close the window normally, relaunch
    with the studio command.
  - Not verified: the «Размер камер» slider dragged in the window (labels, arrows and leaders are on the apex
    pivot like the frusta; not moved by hand); plan_g (does not exist yet).

## SH-T2c

### Status
- [x] 1-4 plan_g (108 views, 4 requests; photo sphere = 20 views at 0.75/1.0 m around frame 000 + 7 path views to 4.2 m)
  built under memguard 3 GB (exit 0, peak 1.70 GB, `work/show/t2/rebuild_t2c.log`) with the new web_t2 inputs. Pid 6856
  would not close by CloseMainWindow (save prompt, `*`), stopped after the rebuild had written the file; **new window
  pid 6024** (launcher 5072), same studio command. «запрос» colours already four (blue, green, violet, yellow; no code
  change, no new test). Shots `scripts/proto/show_t2c_shots.py` -> `work/show/t2/t2g_top.png`, `t2g_side.png`,
  `t2g_start.png` (not in git).
  - top: whole path left to right, his 000-010 orange, labels blue/green/violet/yellow request·index; the start end is crowded.
  - start: close on the photo: white photo frustum with his 000 orange on it, 20 blue sphere views pointing back and sideways.
  - side: from the photo along the path the white/orange frusta fill the view, blue sphere views around, his numbers stacked above.

## Cost notes (SH-T2c)
- Most turns: framing the start shot (sphere radius is 1 m, the 4.6 m filter caught path views). Print distances first.

## SH-T3w

Maintainer, 22.12.2026, on the reloaded t2 window (pid 6024): «камеру ты теперь повернула… но мир, который был
сгенерирован по этой камере, он также повернутый, не на своем месте». Brief: inventory, measured alignment per object,
cause + fix + NEG, rebuild only the t2 window. Python `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8`.

### Status
- [x] 1 Inventory: `scripts/proto/t2_world_probe.py` (background Blender on a COPY of t2.blend, never saves; objects,
  sizes, places, world-space dump of meshes > 20k verts). The only world geometry is «Сцена точки» (900,000 verts =
  300,000 triangles, identity matrix); no ground, grid, splat or t2_light object in the file; the rest are cameras,
  frusta, labels, branches. His cameras «Путь Андрея» from web_t2 `tree_his.json` (new), «Фото Андрея» from plan_g
  `photo_pose` (= his new 000, 0.0 deg). `work/show/t2/points.npz` sha256 a1fbb177… = `web_t2/old_pose/points.npz`,
  not the current `web_t2/points.npz` (e00fb963…); the mesh's triangle centres equal old_pose points.npz within 1.5e-5.
- [x] 2 Measured (`scripts/proto/t2_world_check.py`, numpy; frames labelled exactly: points.npz = splat_like
  P_all[keep], keep re-drawn after path_report's 600 fixed RANSAC draws on rng(0), checked equal; splat_like's
  footprint names each point's camera, S = 4): yaw that takes frame 000's points onto 001-002's (0.25 m voxels):
  window «Сцена точки» 36.2 deg (overlap 0.01 at 0 -> 0.25), old_pose points.npz / splat_like 36.2, old t2_light
  clouds 36.75; current web_t2 points.npz -0.05, splat_like -0.25, t2_light -0.1 (overlap 0.30-0.36 at 0). Grid:
  000's new-pose points in seen-occupied cells of the current grid 1.00 (old pose 0.027). Cameras 000->001 heading:
  window -1.2 deg, tree_his -1.2 (old 35.0), plan_g photo = his 000 (0.0 deg), plan_g frame_fix = current (0.0).
- [x] 3a Cause `scripts/proto/show_sh1.py` build(): `if not (out / "points.npz").is_file(): shutil.copy2(...)` (was
  line 324) kept the first build's cloud. Fix `sync_points` (copy when the bytes differ), build.json `points_source`
  (path, sha256). Test `tests/test_show_t2_world.py` (2 passed); NEG OK against a2b3cda (second build keeps the old
  cloud, line 47). Not mine, failing on a2b3cda too: `test_show_t2.py::test_t2_his_layer_and_scene` and
  `test_show_t2b.py::test_photo_label_only_on_the_photo` pin the first plan `walk-plan/work/t2/plan`, whose photo
  pose predates the pose fix (35 deg off the current his 000).
- [x] 3b Rebuilt (`show_sh1.py rebuild t2 --plan ...\walk-plan\work\t2\plan_g`, memguard 3 GB, exit 0, peak 1.66 GB,
  6 s, `work/show/t2/rebuild_t3w.log`); old points.npz, build.json and t2.blend in `work/show/t2/old_world/`. The copy
  is now e00fb963… = web_t2/points.npz; build.json `points_source` says so. After: window «Сцена точки» yaw 000 vs
  001-002 -0.05 deg (overlap 0.30 at 0), his 000->001 heading -1.2, photo = his 000 (0.0). Render from his cameras
  (`scripts/proto/t2_world_render.py`, background Blender on a copy, only the cloud; overlay by
  `t2_world_check.py --overlay`): gradient NCC with his image at shift 0, camera 000 0.064 -> 0.206, control 005
  0.048 -> 0.097. All numbers `work/show/t2/t3w_check.json`. pid 6024 had a save prompt (`*`): CloseMainWindow did
  not close it, stopped after the rebuild wrote t2.blend (16:02:28). **New window pid 21612** (launcher 7428, the
  studio command of SH-T2). Shots:
  - `work/show/t2/t2w_start.png` (window, from above the start, plan layers hidden for the shot and restored by
    `scripts/proto/show_t3w_shots.py`): 000 (white photo + orange) to 004 along one straight line, the tree cloud
    ahead on both sides of the path, not turned off to one side.
  - `work/show/t2/t2w_from000.png` (render from his camera 000, his 000.jpg at 50 %): one sharp image, mushrooms,
    roots and trunks line up, no ghost; `t2w_from000_before.png` shows the doubled mushrooms of the old cloud.
  - `t2w_from005.png` / `_before` control from 005: lines up in both.
- [x] 4 Mexica (report only, nothing rebuilt): its `work/web/analysis_np` (= web_light.blend clouds) still carry frame
  000 with the posing camera; heading 000->001 31.3 deg. Yaw that takes 000's cloud onto 001-002's: 41.7 deg at
  1.0 voxels (overlap 0.074 -> 0.153; control 001 onto 002 0.4 deg), at 0.5 and 2.0 voxels the control fails too
  (-38.7 / 3.05), so only the 1.0 figure counts; consistent with the 36.87 deg walk-camera turn of T3 pose step 3.
- Planner inputs: unchanged by this stage (web_t2 points / splat_like / tree_his / grid sha256 = manifest); plan_g
  already used them (frame_fix equal, photo_pose = his new 000): no recompute for plan_g. The first plan
  `walk-plan/work/t2/plan` predates the pose fix (that is why the two old t2 tests above fail).

## Cost notes (SH-T3w)
- Most turns: the shots (the first background render kept frusta and labels with hide_render: remove the other objects
  from the copy instead; the window's top shot needed one reframe). The cause itself was one sha256 of the cached copy.
  Cheaper: build.json recording every source's sha256 from the start (now `points_source`).

## SH-T2d

### Status
- [x] 1 plan_i (106 views + photo, 4 requests 28/29/22/27) built under memguard 3 GB (exit 0, peak 1.67 GB,
  `work/show/t2/rebuild_t2d.log`); pid 21612 closed normally by CloseMainWindow (no save prompt); **new window pid
  23108** (launcher 7148, studio command of SH-T2). Overlay from camera 000 (`t2_world_render.py` + `t2_world_check.py
  --overlay`): gradient NCC at shift 0 = 0.21 (SH-T3w 0.206), shift 0 px, covered 0.712; `work/show/t2/t2i_from000.png`:
  one sharp image, mushrooms and roots line up, no ghost.
- [x] 2 `test_t2_his_layer_and_scene` / `test_t2_plan_by_request` now on plan_i (4 requests label); `test_photo_label_only_
  on_the_photo` rewritten on plan_i (N0-F stands at the photo; the same view 2.18 m away must not be «фото»). 11 passed
  (t2, t2b, t2_world). NEG OK against c057358 (label_layout swapped; t2b: 3 failed, 2 passed). The t2 test change is an
  input change only (it failed on the current code before, passes now); a NEG against source is not meaningful.
- [x] 3 Shots `scripts/proto/show_t2d_shots.py` -> `work/show/t2/t2i_{top,start,end,side}.png` (not in git).
  top: whole path left to right, four request colours, his 000-010 orange, start end crowded; start: blue outside-in
  discs around the white photo, 000 / 001 / 002 beside it (a ring of 20, label «фото» only at the photo, seen in top);
  end: yellow ring of 20 around the path end, 4·n labels readable, 008-010 behind; side: from 9 m behind the photo along
  the path, blue sphere below, his numbers stacked, far labels piled (whole-path scale).

## Cost notes (SH-T2d)
- Most turns: framing the sphere shots (two passes). Cheaper: the shots script now takes k / lens / shift per sphere.

## SH-T2e

Paid request 1 (28 views, verdicts) and the paid draft splat (`pilot-run/work/pilot/t2_p1/draft/real/draft.spz`,
524,288 splats, SH0, gzip spz) in the t2 window (pid 23108). Read only; World Labs never called.

### Status
- [x] 4a Code + test. `scripts/proto/t2_draft.py` (numpy, no bpy): `rub_to_window` = frame_fix @ ply_to_tree_frame
  (the pilot's `rub_to_plan`; det 1; his web_t2 cameras.json turned by it = tree_his within 2e-5), `load_draft`,
  `request_views` (frames.json + verdict.json), `his_cameras`, `ewa_render` (numpy EWA: 3D covariance -> 2D by the
  Jacobian + 0.3 px low-pass, depth-sorted front-to-back alpha blending per pixel, alpha <= 0.99, < 1/255 dropped,
  row bands by pair count), `ncc_000` (render from his 000 + `t2_world_check.overlay`). From his 000 at 320 x 180:
  gradient NCC 0.647 at shift 0 px (0 px), covered 1.0 (SH-T2d's point cloud: 0.21); the same draft turned 4 deg
  about the vertical through 000: 0.104. Colours right with blending (the pilot oracle's odd colours were the nearest
  disc, not the decode). `tests/test_show_t2e.py` 3 passed (overlay NCC >= 0.45 and the 4 deg slip < 0.6 x; cameras;
  EWA front-to-back). NEG OK against c3c4a96 (t2_draft.py absent: collection error); the in-test 4 deg contrast is
  the meaningful negative. Logs `work/show/t2/t2e_test.log`, `t2e_neg.log`.
- [x] 1 Window (pid 23108, file saved; before: `work/show/t2/old_world/t2_before_t2e.blend`). `t2_draft.py prep` ->
  `work/show/t2/draft/{draft_window.npz, views.json, prep.json}`; `python -X utf8 -m gigasplat blender exec
  scripts/proto/t2_draft_blend.py --work work/studio_show_t2` (re-runnable: drops its own collections first):
  «запрос 1 · виды» with «· пройдено (10)» green, «· предупреждение (17)» yellow, «· не прошёл (1)» red: 28 cameras
  at the real poses (plain_frusta, 0.6 m, numbers 01-28; custom props gs_view_name / gs_verdict), each with its
  generated jpg as Camera > Background Images (shown off); «черновой сплав»: «Черновой сплав точки», 265,678 splat
  centres with opacity >= 0.15 (of 524,288) through the window's own importer `show_sh1_blend.npz_points` (builder
  triangles, identity matrix like «Сцена точки»). Plan collections untouched. Window-side overlay from his 000
  (`t2_world_render.py` now takes `--obj «Черновой сплав точки»`, background Blender on a copy, absolute out dir;
  `t2_draft.py ncc`): gradient NCC 0.164 at shift 0 px, covered 0.388 (SH-T2d cloud 0.21 / 0.712: the 265k
  triangles leave gaps); `work/show/t2/draft/t2e_ncc_blender_overlay.png`: shell, mushrooms and root arch line up,
  no double; the red patch sits on the root arch.
- [x] 2 `t2_draft.py renders` (memguard 3 GB, exit 0, peak 1.08 GB, 67 s; numpy EWA at 640 x 360):
  `work/show/t2/draft_vs_views.jpg` 6 rows (his 000, his 003, views 01 pass, 20 warn, 25 warn, 27 pass): alpha > 0.5
  on 100 % of every render; geometry and colours match each frame, a bit softer; the red disc of view 27 shows as
  a red smear on the root arch from his 000 and 003 (a ghost of one unmasked view). `draft_discs.jpg`: red without
  mask 99 % of the disc red in the draft (sent 99.8 %), blue under mask 0 % (the stone shows through). Numbers
  `work/show/t2/draft/renders.json`; red patch centre (window frame) (-5.004, 10.349, 1.505).
- [x] 3 Window shots (`python -X utf8 -m gigasplat blender exec scripts/proto/show_t2e_shots.py --work
  work/studio_show_t2`; for the shots only the draft, the 28 views, his path and the photo, light grey viewport
  background for top / start; all restored, window left in its top view; GPU 84-87 deg C, not above):
  - `work/show/t2/t2d_top.png` (from above the start, 32 m): dense draft on both sides of his path from 000 to about
    003, 15-20 m to each side; the water ahead from 003 to 005 sparse; past 005 almost nothing; the 28 frusta
    cluster at 000-002 (yellow / green, one red).
  - `work/show/t2/t2d_start.png` (5 m behind and 2 m over the photo, views hidden): both banks of the first metres
    covered, the trees around 003-004 as dark silhouettes, the middle (water) thin, past 005 empty background.
  - `work/show/t2/t2d_red.png` (3 m from the red patch, from view 27's side): red triangles on the root arch, his
    frustum 004 at the left.
  - Plan collections left visible as SH-T2d left them (eye icons); not hidden by default.
- [x] 4b Pushed; `git ls-files work | wc -l` = 0.
- Not verified: the camera background images shown in the window (loaded, `show_background_images` off; not
  toggled on by hand); a window reopen from the saved t2.blend (the file was saved by the window itself).

## Cost notes (SH-T2e)
- Most turns: the window shots (dark forest points on the dark viewport read as nothing from above: two re-shoots
  until a light viewport background and a start-framed top) and finding the frame chain (`gigasplat.io` named in
  the brief does not exist; it is `geometry.spz` + `api.convert` + pilot `walk_plan.rub_to_plan`). Cheaper: a brief
  naming real module paths, and shot scripts that set a light background for dark scenes from the start.

## SH-T2f

plan_j P_full (`walk-plan/work/t2/plan_j/P_full`: requests 2-5 = 28 / 25 / 26 / 26 views, probes 3 / 0 / 3 / 0,
holdout 1 / 0 / 2 / 0) in the t2 window (pid 23108). World Labs never called.

### Status
- [x] 1 Window. `scripts/proto/t2_plan_j.py` (no bpy: `spec`, `context_target`, `problems`, `quote`, `caption`) +
  `scripts/proto/t2_plan_j_blend.py` (`python -X utf8 -m gigasplat blender exec scripts/proto/t2_plan_j_blend.py
  --work work/studio_show_t2`; re-runnable, drops its own collection first; before: `work/show/t2/old_world/
  t2_before_t2f.blend`): «план j · запросы 2–5» with «план j · запрос 2 · 28 видов (ярко-оранжевые)» (bold,
  red-orange 1.0/0.27/0: his path is orange 1.0/0.55/0.1), «· запрос 3 · 25 видов (сиреневые)», «· запрос 4 · 26
  видов (коричневые)», «· запрос 5 · 26 видов (серо-синие)»; frusta 0.952 m (plan_i's depth), numbers «r·kk»,
  probes a cyan rectangle round the frustum base (1.18 x), holdout a white one (1.4 x); cameras carry gs_view_name,
  gs_request, gs_probe, gs_holdout. «план j · контекст запроса 2 (11, розовые)»: pink frusta (1 m, bold) + «К2 …»
  labels on the photo, his 003 and 004 and the bought views 1·20, 21, 22, 24, 25, 26, 27, 28. plan_i's «#NNN id»
  collections of requests 2-4 (29 + 22 + 27 = 78) hidden by the eye icon, kept, tagged gs_hidden_by; request 1 (28)
  and the photo untouched. plan_j tree poses of the 27 bought views = the window's request-1 cameras (max 0.0 m).
  Saved by the window (`work/show/t2/t2f_blend.log`, dump `work/show/t2/plan_j/window.json`).
- [x] 3 `tests/test_show_t2f.py` 3 passed (spec counts and quote 320; background Blender build on the pre-T2f copy:
  `problems` empty, 27 bought matched, in-test mutation of one camera and one plan_i collection caught; dump of the
  saved window t2.blend: `problems` empty). NEG OK against 8211c3e (both new files absent: collection error); the
  in-test mutation is the meaningful negative. Logs `work/show/t2/t2f_test.log`, `t2f_neg.log`.
- [x] 2 Window shots (`python -X utf8 -m gigasplat blender exec scripts/proto/show_t2f_shots.py --work
  work/studio_show_t2` -> `work/show/t2/t2j_{top,req2,start}_raw.png`, then `python -X utf8 scripts/proto/t2_plan_j.py
  caption <raw> <top|req2|start>` -> `t2j_{top,req2,start}.png`, 1920 x 1205, strip 214 px: title, legend swatches,
  counts from the window dump, «запрос 2: 320 кредитов по прайсу (50 + 10 × 27; худший случай 400)», 3-5: 290 / 300 /
  300). For the shots only plan_j, request 1, the draft, his path and the photo; grey 0.55 background; top and req2
  fitted by projection to the 3D view left of the «Рост деревом» sidebar (it overlaps the region; hiding it with
  show_region_ui did not take before the capture). All restored, window left in the whole-path top view. Seen:
  - top: whole path 000-010 left of the sidebar; pink context and red-orange request 2 at 000-004, lilac 3 at
    005-007, brown 4 at 008-009 with cyan probes, slate 5 at 010; draft points around the start.
  - req2: request 2 from the side, 000 to past 004, pink frames on the photo / 001-003 cluster, two cyan probe
    outlines and the white holdout outline near 003-004, request 3 starting at 005 on the right; nothing clipped.
  - start: from 18 m behind and 13 m over the photo (lens 40): white photo frustum, request 1 yellow / green under
    it, pink and red-orange up to 005, 3-5 thin along 005-010 (foreshortened), his numbers 000-010 readable.
- [x] 4 Pushed; `git ls-files work | wc -l` = 0.
- Not verified: a window reopen from the saved t2.blend (saved by the window itself; the test dumps it in
  background Blender); the third probe of request 2 in the req2 shot (overlaps, the dump counts 3).

## Cost notes (SH-T2f)
- Most turns: framing the shots (3 passes: the sidebar overlaps the 3D region, so a whole-path view ran under it;
  the start view along the path is foreshortened). Cheaper: `fit()` in show_t2f_shots.py (projection fit to the
  free part of the view) reused from the start for any later window shot.

## SH-T2g

The bought request 2 (28 views; 8 pass, 14 warn, 6 fail; `pilot-run/work/pilot/t2_p2/p2`) in the t2 window. World Labs
never called. The window pid 23108 was gone when the worker started (no blender.exe; its last watchdog line 19:30:38;
t2.blend saved by it at 19:12): reopened with the studio command of SH-T2.

### Status
- [x] 1a Code + points. `scripts/proto/t2_req2.py` (no bpy: `prep`, `ncc`, `problems`, `caption`) ->
  `work/show/t2/req2/{points_window.npz, views.json, prep.json, ncc.json}`; `scripts/proto/t2_req2_blend.py` (window
  builder, re-runnable; before: `work/show/t2/old_world/t2_before_t2g.blend`). Points: z-depth of the 22 accepted
  views (confidence >= 0.3, gen_checks' `conf_min`), uniform sample 299,999 of 13,782,409 pixels; the holdout view 26
  passed and is included (picture only, not fusion). Bought cameras = plan_j's request 2 (max 0.0 m). Lowest camera
  0.95 m above the ground points under it (view 03).
- [x] 1b Alignment in his frame 004 (SH-T2e's measure, 320 x 180): the window's points gradient NCC 0.168 at 0 px, best
  shift (1, -1) px (0.24 deg), covered 0.965; turned +4 / -4 deg about the vertical through 004: 0.051 / 0.047, best
  shift -16 / +18 px (= 4 deg). Denser (1.5 M points) 0.244, shift (0, -1); passed views only 0.33; the draft splat
  from 004 0.761 (blended splats have no gaps). Sheet `work/show/t2/req2/diag/sheet.png`: shell, mushrooms, root arch
  lie on his picture.
- [x] 2 Window: **pid 16132** (studio command of SH-T2), built by `python -X utf8 -m gigasplat blender exec
  scripts/proto/t2_req2_blend.py --work work/studio_show_t2`, saved. «запрос 2 · виды»: «· пройдено (8)» green,
  «· предупреждение (14)» yellow, «· не прошёл (6)» red, 0.6 m like request 1, numbers «2·01»-«2·28» (request 1 keeps
  01-28), each camera with its own picture as background, off; «запрос 2 · точки» 299,999 points, shown, face
  attribute `gs_view` = source view. Hidden by the eye icon, kept, tagged `gs_hidden_by`: plan_j's planned request 2
  (28 cameras) and, beyond the brief, the whole plan_i layer and its grey copy drops: their label discs «1·N» covered
  the bought views (the panel's generation slider moves plan_i, so it shows nothing until that eye icon is back on).
  Left shown: the draft, his points, plan_j 3-5 and the pink context frames of request 2 (they cover part of the
  bought frusta at 000-004).
  Fixed on the way: `drop()` of the three window builders (T2e, T2f, T2g) read a removed datablock on a second run
  (ReferenceError, half-dropped collection); the T2g test now builds twice. T2e / T2f builders not re-run here.
- [x] 3 Shots: `scripts/proto/show_t2g_shots.py` (run twice: the first run hides the sidebar, the second shoots, brings
  it back and saves), then `t2_req2.py caption <raw> <top|start>`:
  - `work/show/t2/t2k_top.png`: request 1 clustered at 000-002, request 2 from 001 to 005 on both sides of his path;
    the trunk at 003-004 and the bank beside 000-002 stand where the draft has them (`t2k_top_draft_raw.png`, same
    view); numbers readable from 003 on, overlapping in the cluster at 000-002.
  - `work/show/t2/t2k_start.png`: 8 m behind and 8 m over the photo; both root arches, trunks and the far mushrooms
    in points; the cameras form a column along the path (foreshortened), colours readable, numbers not.
  - `work/show/t2/t2k_window_raw.png`: the window as it stands, all shown layers, dark background.
- [x] 4 `tests/test_show_t2g.py` 3 passed (with T2e, T2f: 9 passed): cameras per verdict (by frame colour) =
  verdict.json, points only from the 22 accepted views and lying on the depth map of the view they name (4,000
  sampled), for a background build and for the saved t2.blend; a point file from all 28 views is refused. NEG OK
  against 57c8710 (files absent: collection error) and against 3dbfa21 (the double build fails). Logs
  `work/show/t2/t2g_{test,neg,neg2}.log`. Pushed; `git ls-files work | wc -l` = 0.
- Not verified: a camera's background picture switched on by hand (attached and matched by name only); why pid 23108
  closed.

## Cost notes (SH-T2g)
- Most turns: the shots (sidebar over the view, then stale label discs covering the bought views, then a re-run bug in
  the copied `drop()`). Cheaper: one shared module with `drop`, `layer_colls` and `fit` for the t2 window scripts, and
  a look at the window as it stands before writing the shot script.

## SH-T2h

plan_k (`walk-plan/work/t2/plan_k`: requests 3-5 = 31 / 32 / 30 views, three operations each; 4 and 5 provisional) in
the t2 window (pid 16132, still open). World Labs never called.

### Status
- [x] 1 Window. `scripts/proto/t2_plan_k.py` (no bpy: `spec`, `problems`, `clearance`, `caption_rows`) +
  `scripts/proto/t2_plan_k_blend.py` (`python -X utf8 -m gigasplat blender exec scripts/proto/t2_plan_k_blend.py --work
  work/studio_show_t2`; re-runnable; before: `work/show/t2/old_world/t2_before_t2h.blend`) + `scripts/proto/t2_window.py`
  (shared `drop`, `layer_colls`, `frustum`, `View.fit` for the next t2 window scripts; the older builders keep their
  copies). «план k · запросы 3–5»: one child per request, one grandchild per operation. Request 3 bold: part A (21, the
  largest operation, goes first) red-orange, B (5, the file's first operation) blue, C (5, the file's third) violet;
  request 4 (13 / 10 / 9) brown and 5 (12 / 14 / 4) slate, thin. Numbers «3A·01». Probes cyan, holdout white outline
  (request 3: 3 and 1, K23-Y90P0 is both). «план k · контекст части A (11, розовые)»: photo, his 002-004, seven bought.
  «план j · запросы 2–5» hidden as a whole by its eye icon (its 105 cameras and 11 context frames kept). The 56 bought
  cameras: lines at 0.4 and numbers at 0.6 of their size (old size in `gs_size0`), verdict colours kept; a re-run of
  t2_req2_blend.py brings request 2 back to full thickness, run t2_plan_k_blend.py after it. t2.blend saved.
- [x] 2 Heights of request 3 above the ground points under it (T2g's measure: 10 % quantile of z within 1 m): lowest
  2.32 m (3A·20 and 3B·02), median 3.49 m, ground found under all 31.
- [x] 3 Shots: `scripts/proto/show_t2h_shots.py` (run twice, as T2g's), then `t2_plan_k.py caption <raw> <top|req3>`:
  - `work/show/t2/t2l_top.png`: his path 000-010 across the view; part A from after 004 to past 007, B at 003-004 and
    005, C at 007; 4 at 008-009 and also thin at 000-004, 5 at 009-010; pink frames 000 to after 004. View numbers too small to read.
  - `work/show/t2/t2l_req3.png`: request 3 from the side, all 31 frusta inside the view, three colours apart; one probe
    of A after 004 stands inside pink context frames; context and bought views run out of the left edge (the title says
    so); view numbers lie flat and overlap in the clusters at 005 and 007.
  - `work/show/t2/t2l_window_raw.png`: the window as it stands (all shown layers, dark background, whole path left of
    the sidebar).
- [x] 4 `tests/test_show_t2h.py` 3 passed (with T2f, T2g: 9 passed): ids per request and operation = requests.json read
  raw, poses, probe / holdout outlines, colours, plan_j kept and hidden, for a double background build and for the saved
  t2.blend; the window file before this stage and a plan with one view in the wrong part are refused. NEG OK against
  0a4edcb (files absent: collection error). Logs `work/show/t2/t2h_{test,neg}.log`.
- Not verified: a window reopen from the saved t2.blend (the test opens it in background Blender only).

## Cost notes (SH-T2h)
- Most turns: three shot passes; the top fit was too small because the bounding box of his diagonal path line is far
  wider than the line. Cheaper: `t2_window.View.fit` on the cameras' frames only (never on the path line).

## SH-T2i

Request 3 part 1 (bought, 21 views: 1 pass, 11 warn, 9 fail; `pilot-run/work/pilot/t2_p3/p3_o2`) by verdict in the t2
window (pid 16132). World Labs never called.

### Status
- [x] 1 Code + background test. `scripts/proto/t2_req3.py` (no bpy: `prep`, `disagreements`, `problems`, `align`,
  `caption`) -> `work/show/t2/req3/{points_window.npz, views.json, prep.json}`; `scripts/proto/t2_req3_blend.py` (window
  builder; purges every trace of an earlier copy first and after a failed build). `tests/test_show_t2i.py`: build, failed
  build, build again on `work/show/t2/old_world/t2_before_t2i.blend`.
- [x] 2 Window (pid 16132, saved; before: `old_world/t2_before_t2i.blend`): `python -X utf8 -m gigasplat blender exec
  scripts/proto/t2_req3_blend.py --work work/studio_show_t2`. One collection «запрос 3 · часть 1» with «· виды» (1 green,
  11 yellow, 9 red, white outline = holdout 3·21, pictures attached as camera backgrounds, off, as request 2),
  «· точки» (149,999 from the 11 `use_for_fusion` views; the four clouds of the window together 1,015,676), «· споры»,
  «· легенда» (Russian, on a dark plate beside the path). plan k: 3A hidden (`gs_sent`), 3B and 3C renamed
  «… · не отправлено», thinner. Re-run order after t2_plan_k_blend.py: this script again (that one brings 3A back).
  - Lines, first failing pair with an earlier frame: orange 5 (3·04 -> 2·05, 3·09 and 3·13 -> his 006, 3·14 and 3·15 ->
    2·19), grey 2 (3·02 and 3·19 -> 1·23). 3·07 and 3·18 have no failing pair with any earlier frame (gen_checks): teal,
    to their first failing partner inside the request (3·18, 3·06). Lines over 4 m are bowed sideways: straight ones lay
    on his path line. 3·09 and 3·13 each ALSO fail against a context frame (1·23; 2·15).
  - `t2_req3.py align` -> `req3/align.json` (window cameras, gradient NCC at 0 px, turned +4 / -4 deg = control):
    3·06 0.240 (0.030 / 0.109), 3·10 0.221 (0.103 / 0.110), 3·16 0.212 (0.120 / 0.134), 3·21 0.218 (0.046 / 0.082), best
    shift 0-1 px; his 005 0.139 (0.074 / 0.034), 1 px. His 006 0.082 and 007 -0.017: NO peak, while his own points give
    0.223 / 0.240 there: the frame convention is right, part 1's points do not match his video at 006-007.
  - Why: 3,410 of the 3,495 accepted points that stand > 30 % in front of what his 006 sees come from 3·12
    (K36-Y180P-45, a rock where his picture has the root ring; `req3/align/sheet_his.png`). 3·12 is «warn» and goes to
    fusion with 0 checked pairs: its pair with 006 is 72 deg apart (`max_axis_deg` 60), free-space share 0.76 (fail level
    0.1233). Accepted with 0 checked pairs: 3·08, 3·11, 3·12, 3·17.
- [x] 3 Shots (`scripts/proto/show_t2i_shots.py` twice, then `t2_req3.py caption`), each looked at:
  - `work/show/t2/t2m_top.png`: path 000-008, lines with their labels, legend; numbers in the clusters at 005, 006, 007
    partly overlap the plan's blue and violet frames.
  - `work/show/t2/t2m_start.png`: from 000, 7 m to the left and 11 m up, forward; 000-002 are below the frame.
  - `work/show/t2/t2m_red.png`: 3·09, 3·13 and his 006 only. Extra: `t2m_through_raw.png` (through 3·10 with its picture
    half transparent over the points), `t2m_window_raw.png` (the window as it stands).
- [x] 4 `tests/test_show_t2i.py` 3 passed; the run with T2f, T2g, T2h: 11 passed, 1 failed on a wrong assertion of the
  new test, fixed after it. NEG OK against 68bc075 (T2i files absent: collection error; old t2_plan_k files: T2h's window
  test fails on the hidden 3A). Logs `work/show/t2/t2i_{test,test2,neg,neg2}.log`.
- Not verified: a reopen of the saved t2.blend in a new window (background Blender only).

## Cost notes (SH-T2i)
- Most turns: three shot passes (line boxes instead of line points in the fit; labels lost on dark points). Cheaper: fit on
  curve points and put every label on a plate from the start (both now in t2_req3_blend.py / show_t2i_shots.py).

## L2 (one command that shows a batch in the t2 window)

Contract: scratchpad `loop_contract.md` (show plan, show result). BASE eabf84f. World Labs never called.

### Status
- [x] 1 PLAN_L SHOTS READY: `work/show/t2/plan_l_top.png` (his whole path from above) and `work/show/t2/plan_l_start.png`
  (from behind his first frame): 27 planned views as solid pyramids coloured by operation in sending order (11 / 7 / 4 /
  3 / 2 views, 150 / 110 / 80 / 70 / 60, together 470 credits), one label per operation, the 48 accepted views small and
  grey, 311,997 points from these 48 only (2 of them are holdouts). The window shows the same.
- [x] 2 The command (loop contract, "show plan, show result"), venv python, no memguard needed:
  `python -X utf8 scripts/proto/t2_show_batch.py --plan <dir> [--bought <operation folder> ...] --shots <dir> [--prefix x_]`
  -> `top.png`, `start.png`, `list.json`; exit 0 right, 1 the window differs from the files, 2 bad input / no window /
  drawing failed. `t2_show_batch_blend.py` is sent through the bridge: one collection «партия» replaces the last one;
  pictures are off-screen renders of the 3D view (2000 x 1000), no sidebar trick, one bridge call.
  - Bought batches: the first three + `"bought"` of `pilot-run/work/pilot/loop/state.json`. A folder belongs to a plan
    by its plan.json (path and sha1 of requests.json); `--bought` of another plan is refused. Provisional requests are
    only counted. Accepted = pass or warn of verdict_v2.json.
  - Rehearsed in the live window: plan_k with `--bought .../t2_p3/p3_o2` (8 / 10 / 3, 7.7 s, `work/show/t2/batch/
    rehearse_k_result/`), plan_k as a plan (10 views left, 7.4 s, `.../rehearse_k_plan/`), plan_l (4.6-12 s), window
    closed before the call (12-15 s), forced save-and-reopen (13 s).
  - Memory: the watchdog (quits below 1 GB available) closed the window twice in this work: pid 16132 at 22:51 during the
    rehearsals (0.77 GB) and 15472 at 22:54 during a test run (0.94 GB). Nothing was lost (file saved before). Now: the
    command saves and reopens a window over 2 GB when less than 1.5 GB is available, opens one that is gone, and
    `t2.blend` no longer holds the layers of T2e-T2i (requests 1-3, draft splat, plans j and k): 96 -> 44 MB, about
    0.3 GB less in the window. All of them are in `work/show/t2/old_world/t2_before_l2.blend` (open that file to see
    them; the tests of T2f-T2i now read it). Window now: pid 17516.
  - Still open: 7512 was gone at 22:59 too (during a test run; its log was overwritten by the reopening, cause not seen).
    While the planner of walk-plan (1 GB) and another lane's tests run, 1.1-1.3 GB is available with the window open: the
    watchdog may close it again. The next call of the command opens it in about 12 s. The threshold was not changed.
- [x] 3 `tests/test_show_batch.py`: caption counts against requests.json and verdict_v2.json read raw (plan_l; request 3
  part 1), controls inside (old verdict rule, a view less, a flipped verdict, another batch's dump), plan then result
  built in one background Blender. NEG OK against eabf84f (new files absent there: collection error). T2f-T2i window
  tests on the saved copy: 6 passed. Logs `work/show/t2/l2_{test,old_tests}.log`.
- Not verified: `--bought` in the live window after the memory changes (the background test builds it); a loop
  `state.json` made by the real loop (it does not exist yet).

## Cost notes (L2)
- Most turns: the window's memory (two closings by the watchdog, then measuring and slimming the file). Cheaper: check
  available memory before the first rehearsal and rehearse on a slim copy, not on the maintainer's window.
