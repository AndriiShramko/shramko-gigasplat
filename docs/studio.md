# Gigasplat Studio: the Blender panel

Set up and run a scene by clicking, without YAML or a terminal: a sidebar tab **Gigasplat** in Blender's 3D view.
Every button runs the same code as the command line (`gigasplat estimate`, `plan`, `run`, `export`); long ones run in
the background, so Blender never freezes.

## Start

From the activated `.venv` of the clone (or ask your agent to run it for you):

```
gigasplat studio examples/egypt-canal/hero-boat.yaml     # opens Blender with the tab, scene loaded
gigasplat studio                                          # opens Blender with the tab, no scene yet
```

In Blender press **N** (the sidebar opens on the right) and click the tab **Gigasplat**. Nothing is installed into
your Blender: the tab exists only in this window. To have it in every Blender session:

```
gigasplat studio --install-addon
```

(copies the add-on into Blender's user add-ons folder, enables it and saves your Blender preferences; it remembers this
clone's Python, so keep the clone where it is). Blender is found as for `preview` (`GIGASPLAT_BLENDER`, `PATH`, see
`docs/blender.md`); Blender 5.3 or newer.

Prompt for an AI agent:

```
In the shramko-gigasplat folder, with its .venv, run: gigasplat studio
Do not install anything. If Blender is not found, tell me and stop. Never run anything with --backend atlas.
```

## The panel

![The Gigasplat tab: Scene, World, Detail, Plan, Run, Export](assets/studio/panel.png)

The picture is the panel as its drawing code lays it out after Open, Show world, Add focus point, Estimate and Plan
on the synthetic Egypt hero-boat, recorded in background Blender (which has no window) and drawn by
`tools/studio_pictures.py`; it is not a screen capture. Every field and button shows a one-line tooltip on hover.

| Panel | What you do |
|---|---|
| **1 Scene** | **Open scene** (a `.yaml`), or make a new one: pick your **Image** (PNG/JPEG), optionally a **World** you already have (PLY or SPZ, used as the first world L0), a **Preset**, **Save as**, then **Create scene**. **Save to YAML** writes your changes. |
| **2 World** | **L0** (the first world) or **Result** (the merged tiles after a run); **Show world** draws every splat as a point in its own colour; **Point size**, **Show world** on/off. |
| **3 Detail** | **Preset** (from `gigasplat/presets`), **Uniform (drone)**. Put the 3D cursor on what must be sharp (Shift + right click on the points), set **Finest (mm)** and **Falloff to (mm)**, click **Add focus point at 3D cursor**. For a ride or a walk: draw a curve (Add › Curve › Path), select it, **Path from selected curve** (optional finer or coarser **Left side** / **Right side**). Move points and curves like any Blender object, then **Save to YAML**. |
| **4 Plan** | **Estimate** (free): cameras, requests, chunks, splats, credits refined and auto, `≥` where World Labs has not published a price. **Plan** (free): one camera collection per level (coloured in the outliner) and the detail heat map. |
| **5 Run** | **Run (mock, free)**: the whole pipeline on the built-in fake World Labs server. **Run on World Labs (paid)**: see below. Progress and the journal total show under the buttons; **Stop** ends the running command (the journal makes a later run resume without paying twice). |
| **6 Export** | **PLY**, **SPZ**, **SOG** (needs `npm ci`), **RAD** (needs Spark `build-lod`) of the result, into `work/<project>/<scene>/export/`. |

What the detail values mean: a focus point asks for **Finest** millimetres per pixel at the point; further away the
detail gets coarser by the display's angle per metre until it reaches **Falloff to** (the panel shows that distance);
the rule is the one of every primitive (decision D23). **Uniform (drone)** asks for the same detail everywhere
(`display: uniform`).

## What you see

World tab, L0 of the synthetic Egypt canal (280,324 splats as points, 1.8 s), the boat inscription and a second focus
point added at the 3D cursor (red):

![World: the canal as coloured points with two focus points](assets/studio/world.png)

Plan tab after **Plan** (25.5 s): the heat map from fine (purple, 2.1 mm) to coarse (yellow, 50 mm), magenta where no
camera reaches, and the camera markers per level (white L0, blue L1, orange L2, green L3, yellow L4), clustered at
the two focus points:

![Plan: heat map and planned cameras](assets/studio/plan.png)

The estimate the panel showed for that scene (inscription + one added focus point; mock-free numbers of the
synthetic canal, Atlas prices): cameras 471 in 4 levels, requests 39, chunks 20, splats 16.4 M, credits refined
≥ 121,500 (≥ 121.50 USD), auto ≥ 117,000 (≥ 117.00 USD); Estimate took 25.3 s. Pictures: `python -X utf8
tools/studio_pictures.py` (53 s on the maintainer's laptop, Blender 5.3.1).

## Paid runs

**Run on World Labs (paid)** stays greyed out and refuses, without starting anything, until all of these hold: a scene
is open, **Profile** names your profile in `~/.gigasplat/profiles.toml`, **Budget (credits)** is above 0, **Accept
unknown prices** is ticked, and **Estimate** has run. Then a dialog shows the estimate, the profile and the budget and
asks you to tick "Yes, spend up to the budget". Only then it starts `gigasplat run <scene> --backend atlas --profile
<p> --budget <b> --accept-unknown-prices`, so every command-line guard still applies: the budget is one cap per project
and profile over every run, the journal is written before each request (decisions D19, D24, D25). A scene file can
never select World Labs by itself.

## How it works (for contributors)

- `gigasplat/studio/addon.py` is the add-on. Blender's own Python has numpy but not pydantic or PyYAML, so scene
  files are read and written by the clone's Python: `python -m gigasplat.studio.host <op> <args.json>`, validated by
  the same loader as the CLI before anything is written. Estimate, Plan, Run, Export start the CLI commands as
  background processes; a timer reads their output into the panel twice a second.
- Inside Blender only numpy code of the package is used: the PLY/SPZ readers for the world points, the axes
  conversion (Blender `(x, y, z)` = YAML `(x, z, −y)`), and `build_preview.add_plan_objects`, which also builds
  `preview.blend`.
- World points: a mesh of splat centres with a colour attribute `gs_rgb`, geometry nodes Mesh to Points + Set Material
  (Emission from the attribute). In Blender 5.3.1 this shows the colours in EEVEE and Cycles; a plain point cloud with
  the same attribute rendered without them.
- Tests: `tests/test_studio.py` (marker `blender`, one background Blender session, about 3 s; the estimate-equals-CLI
  and install tests are `slow`). The paid button is tested with the process starter replaced by a recorder.

Not verified: the Blender window itself (tests and pictures use background Blender only; `gigasplat studio
--print-command` was checked, a window was not opened), Linux and macOS.
