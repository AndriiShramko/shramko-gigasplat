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
- [ ] Negative controls (`scripts/mutants/S11.json`).
- [ ] `docs/studio.md` with pictures from background Blender; quickstart section.
- [ ] Default suite time, STATUS line, push.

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
