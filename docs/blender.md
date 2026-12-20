# Blender and Gigasplat

Two ways Blender meets this project:

1. **Headless bridge (built in, what the agent uses).** `gigasplat preview` and `gigasplat depth --engine blender` start
   Blender without a window, run one of our scripts and read its result. No add-on, no MCP, nothing to click.
2. **Live Blender with an MCP (optional, for looking around and hand edits).** You open Blender yourself and let your
   agent talk to it through a Blender MCP server. Gigasplat does not need it.

## 1. Headless bridge

### Which Blender

Blender 5.3 or newer (native Gaussian-splat import). Built and tested on Blender 5.3.1, Windows x64 portable zip.
Gigasplat looks for it in this order (`gigasplat/blender/run.py`, `find_blender`):

1. environment variable `GIGASPLAT_BLENDER` = full path to `blender.exe` (Windows) or `blender` (Linux, macOS);
2. `blender` on `PATH`;
3. the maintainer's laptop path `U:/tools/blender-5.3.1-windows-x64/blender.exe`.

No Blender found: `preview` and `depth --engine blender` exit 1 with "Blender not found"; the Blender tests skip with that
reason; everything else (estimate, plan, run, export, `depth --engine numpy`) works without Blender.

### How one run works

```
blender -b --factory-startup --python-exit-code 1 --python gigasplat/blender/<script>.py -- <args.json>
```

- `-b` no window; `--factory-startup` ignores your Blender preferences, add-ons and startup file, so a run is the same on
  every machine and runs only our code.
- The host writes `args.json`, the script inside Blender writes a result JSON; a Python error inside Blender makes the
  exit code 1 and Gigasplat stops with the log path.
- Every run has a 110 s timeout. The full Blender log stays next to the args: `<workdir>/preview_logs/` for `preview`,
  `<workdir>/blender_logs/` for `depth`.
- Inside Blender the repo root goes on `sys.path` and `gigasplat/blender/bl.py` holds the `bpy` helpers; the other files
  (`axes.py`, `run.py`) are plain numpy and are tested without Blender.

### Axes

Atlas worlds are Y-up (`atlas-yup`), Blender is Z-up. The bridge converts every point and camera:

| | x | y | z |
|---|---|---|---|
| Atlas → Blender | x | −z | y |
| Blender → Atlas (scene YAML) | x | z | −y |

So a point you read in Blender at (24, 1.0, 0.6) goes into a scene YAML as `at_m: [24, 0.6, -1.0]` (the hero-boat
inscription). The camera's own axes need no change (both look along −Z with +Y up).

### `gigasplat preview <workdir>`

Needs `gigasplat plan` or `gigasplat run` first. Writes:

- `<workdir>/preview.blend` with collections `L0` (the imported splats), `master` (merged tiles, after `run`),
  `samples (log10 GSD mm)` (small octahedra coloured viridis from fine to coarse target detail), `uncovered samples`
  (magenta, no camera plan reaches them), `cameras L1` … `cameras L<n>` (one Blender camera per planned camera, named by
  its id), `camera markers`, `thumb cameras`;
- `<workdir>/thumbs/top.png` (orthographic) and `thumbs/oblique.png` (1280×720) with a legend;
- `<workdir>/preview.json` (counts and timings).

Open it in a normal Blender window to look around: `blender work/egypt-canal/hero-boat/preview.blend`.
The `.blend` is a picture of the plan: nothing reads edits back from it. The scene YAML stays the source of truth.

Measured on the maintainer's laptop (i7-11800H, Blender 5.3.1), hero-boat on the mock canal: preview after `plan`
3.7 s (280,324 L0 splats, 55,019 samples); after a mock `run`, with the 909,428-splat master in 15 tiles, 5.1 s
(mock numbers: the synthetic canal, not an Atlas world).

### `gigasplat depth <workdir> --level <l> --engine blender [--rgb]`

Depth maps for the cameras of a level, used as chisel targets: `<workdir>/depth/<camera id>.exr` (channel `Z`, float32,
z-depth in world units, NaN where nothing is hit), with `--rgb` also `<workdir>/rgb/<camera id>.png`. Level ≤ 1 renders
the L0 splats, level ≥ 2 the master tiles.

How (measured, U15): Blender draws an imported splat cloud as small spheres, which covered only 36 % of a test plane, so
the bridge builds one quad per splat (opacity ≥ 0.1, in the plane of its two largest axes, half-size 3σ) and renders the
Cycles Z pass; a cloud without scale and rotation, or a camera that sees nothing, falls back to cubes on occupied voxels.
The method per camera is in `<workdir>/depth/blender.json`. 40 cameras per Blender run.

Measured: tilted test plane at 2 m, centre z 1.9948055 vs analytic 1.9948052; hero-boat level 1, 147 frames 1280×720 in
127 s (0.80 s per frame); the 2,000,000-splat World Labs PLY: import + quads + one frame 11.4 s, 98.1 % of pixels with
depth. `--engine numpy` (default) is the pure-Python oracle: no Blender, 6.7 s per frame at mock density.

## 2. Live Blender with an MCP (optional)

**Warning.** A Blender MCP server runs Python that the model writes, inside your Blender, with your user's rights: it
can read and delete files. Use it only on `localhost`, in a project folder without API keys, with your work saved, and
never point it at a Blender that has other people's files open. For anything that must be repeatable, keep using the
headless bridge above: it runs only the scripts in this repo.

Facts below are from the project research of 2026-12-20 (`docs/research/02-open-source-blender-formats.ru.md`). This
build had no web access and did not re-check them.

| Option | Where | Licence | Blender | State |
|---|---|---|---|---|
| Official Blender Lab MCP (first choice) | `lab.blender.org/mcp-server` | not recorded | 5.1+ | **UNVERIFIED (U16)**: the page answered 403 during research; add-on v1.0.3 of 2026-09-11 is from secondary sources |
| `ahujasid/mcp-for-blender` (formerly `blender-mcp`; second choice) | GitHub `ahujasid/mcp-for-blender` | GPL-3.0 | not recorded | seen 2026-12-20: last push 2026-12-16 |

**U16, to check in a browser before recommending the official server:** the page `lab.blender.org/mcp-server` opens; the
add-on name, version and date; supported Blender versions (5.3.1 included?); install steps on Windows; licence; whether
its server listens on localhost only and can be switched off; the name of its "run Python" tool. Record the answers in
this file with the date, then drop the UNVERIFIED mark.

### `ahujasid/mcp-for-blender` (from the research notes)

On Windows: install `uv` with `winget install --id=astral-sh.uv -e` (not `pip install uv`), then
`claude mcp add blender uvx mcp-for-blender` (Claude Code) and `uvx mcp-for-blender install-addon`. In Blender: sidebar
(N) → tab MCP → Start MCP Server. Restart the agent client fully after adding it. It has telemetry, which its README
explains how to switch off. Its `execute_blender_code` tool runs any Python. It is GPL-3.0: run it as a separate
program; never copy its code into this MIT repository.

### A prompt for your agent (live view)

```
Run `gigasplat preview work/egypt-canal/hero-boat`. Then, through the Blender MCP, open
work/egypt-canal/hero-boat/preview.blend in the running Blender, hide the collection "samples (log10 GSD mm)",
look through camera L1-00000 and tell me what is in front of it. Do not save the .blend and do not run any code
that writes outside the work folder.
```

To move a detail primitive (say the inscription point) after looking: read its new position in Blender, convert with
the axes table above (Blender (x, y, z) → YAML (x, z, −y)), edit the scene YAML, run `gigasplat estimate` again.

### World Labs Atlas Blender extension

World Labs documents a Blender extension (`docs.atlas.worldlabs.ai/blender.md`, Blender 5.3+): posed images as
cameras and point clouds, place targets, generate, import splats; an agent reaches it through a Blender MCP.
Gigasplat does not use it: our own client keeps the write-ahead journal and the budget guard for every paid call.
