# Lane S11: Blender panel (Gigasplat Studio)

Branch `blender-panel`, worktree `C:\dev\gigasplat-wt\blender-panel`, own `.venv` (Python 3.13.3) and `npm ci`;
`import gigasplat` resolves into this worktree. Blender 5.3.1 background only (a GUI Blender on the screen may belong to
another agent). No network to World Labs, no keys, no paid call.

## Status

- [x] Add-on `gigasplat/studio/addon.py` (tab "Gigasplat": Scene, World, Detail, Plan, Run, Export), host operations
      `gigasplat/studio/host.py`, estimate summary `gigasplat/studio/summary.py`, `gigasplat studio [scene]`
      (`launch.py`, `startup.py`) and `gigasplat studio --install-addon` (`install_addon.py`); `export --to ply`.
- [x] Tests `tests/test_studio.py` + `tests/studio_session.py` (one background Blender session per module):
      default 7 passed in 2.9 s; `-m "slow and blender"` 2 passed (estimate = CLI on hero-boat, install into a temp
      Blender user folder) in 21.5 s; `tests/test_blender.py` 7 passed after the `build_preview` split.
- [x] Negative controls, 5 NEG OK (`scripts/mutants/S11{,-focus,-atlas,-world}.json`, one branch per file each):
      panels in tab "Tool" → `test_addon_registers`; panel auto credits = refined → `test_estimate_equals_cli_hero_boat`
      (slow); focus point written with `to_blender` → `test_add_focus_point_writes_yaml`; budget check off →
      `test_run_on_world_labs_refuses_and_never_sends`; material reads attribute `col` → `test_world_display_coloured_points`.
- [x] `docs/studio.md` with `docs/assets/studio/{panel,world,plan}.png` from `tools/studio_pictures.py` (background
      Blender, synthetic hero-boat + one focus point: estimate 25.3 s, plan 25.5 s, 471 cameras, ≥ 121,500 credits;
      whole tool 53 s); quickstart A.6.
- [x] Default suite `pytest -q`: 353 passed, 2 skipped, 36 deselected in 39.24 s (≤ 45 s).
- Not verified: the Blender window itself (`gigasplat studio` without `--print-command` never opened here: another
  agent may use the screen), the GUI timer and the confirm dialog's drawing (background Blender has neither; the
  dialog's `execute` guard is tested), Linux and macOS.

## S11b: agents drive the GUI Blender through Python (no mouse)

- [x] `gigasplat/studio/bridge.py` (timer bridge in the window, per-session folder `work/bridge/<pid>/`, pointer
      `work/bridge/current.json` with a token, time limit, output cap, named views, state, splash and sidebar
      helpers), `gigasplat/studio/client.py` (stdlib), `gigasplat blender exec|shot|state`, MCP `blender_state`,
      `blender_screenshot`, `blender_exec` (`gigasplat mcp --allow-exec`), startup JSON with python/repo/bridge,
      panel button "Start agent bridge"; tests `tests/test_bridge.py` + bridge step in `tests/test_studio.py`.
- [x] Negative controls, 7 NEG OK (`scripts/mutants/S11b{,-timeout,-view,-cap}.json`): stale token runs →
      `test_bridge_runs_requests_safely`; startup ignores the JSON's python → `test_bridge_end_to_end_cli_and_mcp`;
      exec without `--allow-exec` → `test_no_live_bridge_is_a_clear_error_and_exec_needs_allow_exec`; JSON without
      python → `test_studio_print_command`; time-limit exception an `Exception` (first try NEG BAD: the limit fired
      outside the script's `try`; the script now raises inside a called function) → `test_bridge_runs_requests_safely`;
      focus view frames everything → `test_bridge_state_views_splash`; output kept beyond the cap → same test as the
      token. 30.5 s for the first six, the timeout re-run separately.
- [x] Docs: `docs/studio.md` "Driving Blender from an agent" (why not computer use, the three commands, views, MCP
      tools, safety, agent prompt), decision D27 in `docs/decisions.md`, MCP server instructions.
- [x] Default suite `pytest -q`: 357 passed, 2 skipped, 36 deselected in 40.94 s (≤ 45 s); bridge tick step 0.87 s
      inside the studio session, end-to-end test 1.41 s; `-m "slow and blender" tests/test_studio.py` 2 passed in
      22.18 s.
- Not verified (no GUI Blender opened by this worker; the lead's window was left alone): the bridge timer inside a
  window, `shot` (screenshot after `wm.redraw_timer`, `--area`), the sidebar switching to the Gigasplat tab at start
  (in background `active_panel_category` reads `UNSUPPORTED`, so `open_sidebar_tab()` returns False there), the
  splash staying off in a window (the restore and the unchanged `is_dirty` are tested), the panel's Start/Stop agent
  bridge button; Linux and macOS. First GUI check for the lead: `gigasplat studio`, then `gigasplat blender state`
  (expect `"tab": "Gigasplat"`) and `gigasplat blender shot s.png --view overview`.

Choices (S11b):

- Files, not a socket: no port, no dependency, and the same tick runs in background Blender (`bridge.serve`).
  Answers are JSON (`status` ok | error | timeout | refused, `output`, `seconds`, `truncated`), written atomically.
- Time limit by `sys.settrace` deadline check raising `BridgeTimeout(BaseException)`: zero setup, stops Python loops
  even under `except Exception`; it cannot stop one long C operator (documented). A watchdog thread with
  `PyThreadState_SetAsyncExc` was rejected: its exception can land in Blender's code after the script ended.
- Views set `rv3d.view_location`/`view_distance` from object bounds (no selection change, testable in background:
  background Blender 5.3.1 has one window with a 3D view and `region_3d`); the camera view uses the 3D view's local
  camera (`use_local_camera`), so the scene camera stays.
- Splash: `show_splash = False` with `is_dirty` kept, restored by a 1 s timer (Blender decides about the splash
  before its event loop, so timers run after it); saved preferences never change.
- `config()` also falls back to `<repo>/.venv` Python when neither env nor sidecar names one.
- `blender_exec` is listed by MCP always and refuses without `--allow-exec` (discoverable, one tool list).

## Choices

- Blender's Python (3.13.13) has numpy and zstandard but no pydantic or PyYAML, so everything that reads or writes a
  scene runs in the venv Python: `python -m gigasplat.studio.host <op> <args.json>` (scene edits, validated by the
  CLI's `scene_from_dict` before any write) and the CLI commands themselves (`estimate --json`, `plan`, `run`,
  `journal`, `export`) as background processes. Inside Blender only numpy code is imported: our PLY/SPZ readers,
  `blender/axes.py`, `blender/bl.py`, `build_preview.preview_args` + `add_plan_objects` (split out of
  `build_preview` so `gigasplat preview` and the panel's Plan draw the same objects).
- Background jobs: `subprocess.Popen` + reader threads + a `bpy.app.timers` tick every 0.5 s; background Blender has
  no timers, so tests call `addon.wait_all()`. "Stop" terminates the process (the journal makes a resume safe).
- World points: a mesh of splat centres with a `gs_rgb` FLOAT_COLOR point attribute, geometry nodes Mesh to Points
  (radius from a Value node "Point size") and Set Material (Emission from the Attribute node). Measured on 5.3.1:
  this draws the splat colour in EEVEE and Cycles (probe: red points max (1.0, 0.29, 0.31) in Cycles); a raw point
  cloud with the attribute stayed at background grey. A modifier input is not an ID property in 5.3.1
  (`mod[socket] = v` raises), hence the Value node: one point size for all world objects.
- "Falloff to (mm)" of a focus point = the primitive's `gsd_max_mm`. D23 has no per-point falloff rate: detail grows
  from Finest by the display's α per metre; the panel shows the distance where it reaches Falloff-to. Focus points get
  `viewer_zone: false` (they mark the object to see, as the hero-object preset says).
- "Path from selected curve": control points of the first spline (Atlas frame); "Left side" / "Right side" mm add
  one tier per side over the whole path length (0 = no tier). Volumes in a YAML show as cube empties and round-trip.
- "Uniform (drone)" writes `display: uniform` (α = 0: the same detail everywhere); off removes the key (preset display).
- "Run on World Labs" refuses (no process started) without a scene, a profile, a budget > 0, the "Accept unknown
  prices" box, a finished estimate, and the dialog's confirmation; then it starts `gigasplat run --backend atlas
  --profile p --budget b --accept-unknown-prices`, so every CLI guard (D19, D25) still applies.
- The panel rewrites the YAML only when objects, preset or the uniform toggle changed (comment lines at the top kept);
  an unchanged scene file is never rewritten (tested on hero-boat).
- `--install-addon` copies `addon.py` as `gigasplat_studio.py` plus `gigasplat_studio.json` (venv Python, repo) into
  Blender's user add-ons folder, enables it and saves preferences (tested with `BLENDER_USER_RESOURCES` = temp dir).

## Cost notes

- 2026-12-20 S11 (about 40 replies): most turns went to Blender 5.3.1 API surprises found one run at a time (modifier
  inputs are not ID properties, operator error reports raise in background, `matrix_world` stale until a view-layer
  update, a new add-ons folder not on `sys.path`) and to the docs pictures (two render rounds). A probe script that
  checks those four facts before writing the add-on, and the picture camera chosen from the scene bounds, would have
  saved about 6 turns.
- 2026-12-20 S11b (about 25 replies): the most turns went to line endings and edits through shell heredocs (Python
  `write_text` wrote CRLF, one heredoc edit silently failed its assert) and to one NEG BAD (the time limit fired
  outside the script's `try`). One probe run of six Blender facts before writing (windows in background, `is_dirty`
  writable, `screenshot_area`, local camera) saved several runs; Edit/Write instead of heredoc edits would have saved
  about 3 turns.
