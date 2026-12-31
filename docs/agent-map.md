# Agent map: the growth planner (viewer objective)

Entry: `gigasplat/plan/tree_plan.py::plan(grid, settings, photo_pose)` (line ~1877). With `objective: viewer` and
`growth: mould` (the defaults on the S18-S20 scenes) it runs `viewer_plan.ViewerMould`, a subclass of
`mould_plan.MouldPlanner`. Settings arrive as the dict `S` (`self.S`); new switches go there, read with `S.get(...)`.

| hook | file :: function | what it does |
|---|---|---|
| trunk | `mould_plan.py :: MouldPlanner.grow_trunk_mould` (~591), `grow_steps` (~668) | photo station, `trunk_widen`, Z2 `trunk_extra`; trunk steps outward |
| spacing | `viewer_plan.py :: ViewerMould.spacing_at` (~393), `spacing_ok` (~355); base `mould_plan.spacing_at` (~902) | Y2 3D 0.5 b, then E3 / F1 |
| z_ok | `viewer_plan.py :: ViewerMould.z_ok` (~331), `xy_state` (~315) | S20 Z1 heaps, Z2 first request away from the photo; counts in `z_refused` |
| view_ok | `viewer_plan.py :: ViewerMould.view_ok` (~301); `tree_requirements.shares_ok` | S20 Z4 sky / Z5 near + depth; counts in `share_refused` |
| try_emit | `viewer_plan.py :: ViewerMould.try_emit` (~757) | full cast of one candidate, view_ok, admit window, emit |
| cast | `viewer_plan.py :: cast_rays` (~620, adds sky / near / dmed); `tree_plan.py :: cast` (~1202); `tree_requirements.ray_shares`, `view_shares` | rays 48 x 27 to 300 m |
| bands | `viewer_plan.py :: grow_bands` (~716), `grow_round` (~792), `band_views` (~955) | wave by bands / rounds (requests) |
| gate | `viewer_plan.py :: admit` (KNOWN_LO..KNOWN_HI), `r4_known`, `prune_viewer(gate_fn=...)` | known-share window, R4 gate in pruning |
| prune | `viewer_plan.py :: prune_viewer` (~137), `prune_mould` (~972); `tree_wave.prune_order` | budget cut to `max_views` |
| anchor mode | `viewer_plan.py :: ViewerMould.__init__` (`req_mode`), `req_open` / `req_close` | S20 Z12: "generation" (default, S19c known per generation) or "request" (S20c Z3 / Z11) |
| export requests | `viewer_plan.py :: form_requests`, `export_requests` (from `make_generations`) | S20 Z12 merge of generations into <= 12, `station_shown_empty`, tree `requests`, `viewer.export` |
| photo station | `mould_plan.py :: trunk_pick_ok` hook; `viewer_plan.py :: ViewerMould.trunk_pick_ok` | S20 Z2b: <= 3 level views >= FOV/2 apart at the photo station |
| order law | `tree_order.py :: check_order` (~239), raised as `OrderError` at the end of `plan` | (b) no view of a lower ring after a higher ring started: no revisiting inner bands; (c) is also a station rule (`mould_plan.spacing_at` ring clause, ring_m = band width); `look_back` views out of (b), `behind_wall` views out of (b) and their nodes out of (c) (S20 Z8b) |
| frontier | `viewer_plan.py :: frontier`, `frontier_stations`, `cells_seen`, `order_station_ok` | S20 Z8a / Z8b fallback: straight 1/2, 1/4 steps toward far cells; ring = source + 1; `viewer.frontier` refusal counts |
| cap spacing | `viewer_plan.py :: spacing_b`, `place_trunk` (`b_cap`) | S20 Z7a: b_eff_i = max(b_i, sqrt(A / (2.6 (max_views - 1)))) under a cap; `viewer.z7a` |
| measures | `viewer_cover.py :: tree_measure` (~485), `evaluate` (~423); `tree_requirements.check_requirements` (R1-R14, R13/R14 ~459) | coverage x1, pair share, vppd |
| bought views (walk plans) | `walk_bought.py` (verdicts, depth into the grid); `walk_plan.py :: refused_pose`, `sphere_bought`, `observe_bought`; `scripts/proto/t2_run.py :: load_bought_n` | settings `walk_bought`, `walk_refused` (failed, holdout), `walk_node_prefix`; `walk.bought.replanned` must be empty |
| context per target | `walk_context.py :: splat_frame`, `deep_needs`, `split_operations`; export `scripts/proto/t2_plan_k.py` | N1p: the two best predicted frames of every target in its operation, <= 11 frames; fixed targets: `fixed_context`, `need_misses`; rebuild after a checked operation: `scripts/proto/t2_ops_context.py` (P3-R) |
| the next batch from any state | `scripts/proto/t2_plan_next.py` (`directions`, `evaluate`, `choose`), `scripts/proto/t2_state.py` (bought list, cached grid) | N3: exit 0 batch, exit 3 nothing worth buying |
| who judges a view | `walk_judges.py :: judges`, `best_judge`, `need`, `pack`, `context`; `scripts/proto/t2_judges.py` (calibration, backtest, prediction); `scripts/proto/t2_plan_l.py` | N2: every frame that will judge a target stands in its context; a target needs a judge >= 0.25 both ways; `walk_bought.read_verdict(compared=True)` = verdict_v2.json with the state unchecked |

## Scene tools for everybody (`scripts/scene/`)
- `growth/` (README there): where the next cameras stand, by blind sides; `step_aside.py` compares trained scenes on and beside the walk (`tests/test_step_aside.py`, NVIDIA card). `things/` (README there): thing by thing, `find_things.py` -> `thing_trust.py` -> `plan_rings.py` ->
  `../growth/pick_context.py --model things/things.npz` -> `thing_trust.py --ring` -> `one_drawing.py` -> training -> `thing_score.py`. The scale comes from `growth/scene_scale.py`,
  Very first `first_folder.py` (`ask` = body of the measuring request, `came_back` / `web_walk` = what is read, `write_known` = frames.json, `walk_on` = the short walk; `tests/test_first_folder.py`, no card). `vote.py --verdicts` = your own word on a view.
  Before all of them `growth/look_round.py` (first request to all sides, `tests/test_look_round.py`); before the training `even/one_light.py` -> `even/mark_surfaces.py` (network: `get_recogniser.py`, vote: `vote_marks.py`) -> a trial training -> `even/carry_drawing.py` -> `even/same_drawing.py` (which folder to train on)
  (`even/even_io.py` shared; `tests/test_one_light.py`, `tests/test_one_drawing_outward.py`, `tests/test_same_drawing.py`, no card, no net).
  After every round of requests: `growth/what_came.py` (`properties` = what was known of a view, `tells` / `inside` = does it part good from bad; `tests/test_what_came.py`), no card.
  Even over the whole scene: `growth/even_cover.py` (`RULE` = known, `grow` = no jumps, `kept` = honest forecast; `tests/test_even_cover.py`), no card; `--levels --gate` is the check before a full training and before a scene is shown. After the training `cut_floaters.py` with `--sky` and `--outline` (`tests/test_scene_cut.py`), no card.
  After every training: `score.py` (`look` = the numbers of one picture, `compare` = pairs to a word, `places_of` = single broken places, `by_card` / `by_processor` = the drawing; `tests/test_scene_score.py`, no card).
  Then the last veil: `cut_by_depth.py` (`Look` = one picture, `Blocks` = splats that are passed over together, `votes`, `hangs` = the rule; `tests/test_cut_by_depth.py`), no card.
  A passage seen only from outside: `growth/walk_behind.py` (`tests/test_walk_behind.py`), then `start_points.py` so that the training begins with the new pictures (`tests/test_start_points.py`); no card.
  `sky/` (README there): under water first `far_water.py` (test `tests/test_far_water.py`), then `sky_marks.py` -> `sky_picture.py` (both on a processor) -> `sky_splats.py` -> `put_sky.py` (card), shared `sky_io.py`, test `tests/test_one_sky.py`.
  Last of all `levels/` (README there): `make_levels.py` (the command, `State` = what is done, `pack`), `level_card.py` (`thin`, `train`, `Teachers`; card), `level_files.py` (`check_archive`, `turning`, no torch);
  `colmap_out.py` (`gather` = names, `places` / `watch` / `choose` = points and tracks, `model` = the bytes) and `colmap_check.py` (a reader of its own; `check`, `look` = draws the turned scene from the archive's cameras);
  `tests/test_level_files.py`, `tests/test_levels_card.py`, `tests/test_colmap_out.py` with `tests/toy_packer.py`, no card, no Node.js.
  A flight through the finished scene: `flight/fly.py` (README there; `Route` = the smooth way, `nearest` / `way_out` = the air and the free side, `settings_of` = the file for the viewer; no card; `Card`, `Film` with one); `tests/test_scene_flight.py`, no card, no ffmpeg.
  After the training `repair/` (README there): `repair_looks.py` with `get_model.py`; test `tests/test_repair_step.py`, no card, no net.
  numpy parts in `things/shapes.py`, card parts in `things/cubes.py`. Tests: `tests/test_growth_kinds.py`, `tests/test_things_kinds.py`.

## The paid path (lane pilot-run, `scripts/pilot/`)
- `t2_pn.py` (request n >= 2, `--operation k` for one of several): `stage_build` -> `operation_context` (order, verdicts,
  context file) -> `build_body` -> `map_context` / `map_view` (refusals); `paid_stage` -> `send_gate` -> `run_paid` (journal,
  budget guard, one POST); `stage_after` (request_report, verdict.json); `stage_rehearse` (mock transport, `--chain`).
- `t2_test.py` (paired test of the context, two arms A / B): `measure` (failed views x accepted frames) -> `arm_a` / `arm_b` -> `stage_build`;
  `gate` -> `stage_send` (t2_pn's `paid_stage` per arm); `judge_arm` -> `compare` -> `decide`. `t2_rule_cost.py`: operations under its rule.
- `t2_p1.py` lends the helpers: `sent_line`, `spent`, `download`, `write_cameras`, `mock_factory`, `t2_splats`.
- Verdicts: `t2_p1.verdict_file` (verdict_v2.json before verdict.json), `after_files`, `view_lists` (failed / unchecked); batches
  of several plans: `t2_pn.batch_of`, `batches`, `bought_requests`; rates per pair and the prediction: `t2_pairs.py`.
- `t2_loop.py` (batches back to back, contract of 22.12.2026): `Loop.cycles` -> `adopt` / `plan` (`choose`: the rules on directions) ->
  `show` -> `operate` (`context`, `rehearse` for the first one, `build`, `send`, `check`; `sent` reads the journal) -> `finish` ->
  `streak`; one command = `step`; money = `approval`, `spent`; stops = `Stop` / `EXIT`. `t2_loop_context.py` = walk-plan's context command
  with the loop's batches, `t2_loop_standins.py` = made-up plan and show; mock root: `t2_pn.use_mock_root`. Tests: `tests/test_pilot_t2_loop.py`.
- The contexts of the operations left: walk-plan `scripts/proto/t2_ops_context.py`. Tests: `tests/test_pilot_t2_pn.py`, `test_pilot_t2_batch.py`.

## The project page (`web/site/`)
- Texts: `content/<lang>.json`, outside addresses `content/links.json`, structure `templates/pages.mjs`, `node build.mjs`. `tools/parity.mjs` stops a language that differs from English.
- The sunken city on the home page: `city` in `content/links.json` (empty: no block), `citySection` and `CITY` in `templates/pages.mjs`, `src/css/city.css`, `tests/city.test.mjs`; its pictures are not in git: [web/deploy](../web/deploy/README.md#the-block-about-the-sunken-city).
- Articles: one folder per article in `content/articles/`, one file per language, no template change: [how to add one](../web/site/content/articles/README.md). Rules `tools/articles.mjs` (`articleFaults`, `loadArticles`, `brokenLinks`), page `templates/articles.mjs`, tests `tests/articles.test.mjs`, browser `tools/check.mjs --part=articles`, cover from one of our drawings `tools/drawing.mjs`.

## Runs and pictures
- Plan + rows: `scripts/proto/s18_run.py mexica|kitchen2|splats1 --out work/... --set key=value` (venv python, under
  `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2`). Writes tree.json, req.json, summary.json.
- Heaps / empty share: `scripts/proto/s19_y7pics.py <out> <grid.npz>` (system python, PYTHONPATH = worktree).
- Top view: `scripts/proto/s18_show.py` (system python, matplotlib).
- kitchen2 inputs (read-only): `C:/dev/gigasplat-wt/test-bed/work/t_bed/grid_kitchen2_l1.npz`, `photo/cameras.json`.

## Test patterns
- Real scene, plan-level assertion (start here, gives real negative controls): `tests/test_kitchen2_s20.py`
  (fixture `plan_a`: kitchen2 plan A at `max_views 25`, about 8 s).
- Synthetic bridge deck plan: `tests/test_viewer_plan_s20.py` (fixtures `bridge`, `tree`; `BASE` settings).
- Unit test of a hook on fake stations: `test_viewer_plan_s20.py::test_z1...` (`_z1` helper calls `z_ok`).
- Row checks: `test_viewer_plan_s20.py::test_r13_r14_rows`; measures: `tests/test_viewer_cover.py`.
- Lane decisions and status: `docs/wip/s20-decisions.md`.
