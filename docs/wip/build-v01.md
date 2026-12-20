# Lane build-v01 — Phase 1 build (spec `docs/build-spec.md` v0.2)

Worktree `C:\dev\gigasplat-wt\build-v01`, branch `build-v01`, BASE = main. One stage per run.

## Status

- [x] S1 skeleton — 9a7fca3 + this commit; 6 test files 70 passed, 1 skipped (live marker) / 71; `-m gigasplat --help`
  lists the 10 commands, each stub exits 2 "built in Sx"; NEG OK units, build_api_data, profiles, journal, budget,
  guards (`scripts/mutants/S1.json`).
- [x] S2 geometry — 75cefe3 + this commit; 6 test files 26 passed, 1 skipped (splat-transform writes SPZ v4) / 27;
  NEG OK ply, spz, canal, normals, proxy, render (`scripts/mutants/S2.json`). Canal proxy area −0.83 % at 100/m²,
  s = 0.25; tilted-plane z error −0.18 % at pixel (100, 100).
- [x] S3 detail + scene — e65c798 (lead: SPZ v4 reader), fd2a197 + this commit; 3 test files 52 passed / 52 (whole
  suite 152 passed, 1 skipped live / 153); NEG OK field (combine by max), field (tier side flipped), scene (no backend
  validator), presets (default display) (`scripts/mutants/S3.json`, `S3-side.json`). `estimate --field-only` on the
  three Egypt scenes (density 20, s 0.5 m, 55,019 samples, 13,754.8 m² = −1.9 %): drone 16,916,888 splats (tier 0,
  12.10–16.30 mm), hero-boat 7,137,609 (tiers 0–4), canal-ride 52,526,420 (tiers 0–3). Bank-top oracle on an exact
  0.5 m grid: 7,880 m² at 13.5 mm → 10,809,328 (±1 %).
- [ ] S4a planner core
- [ ] S4b slots, chunks, estimate
- [ ] S5a client + mock
- [ ] S5b strategies
- [ ] S6 Blender
- [ ] S7 merge, master, driver
- [ ] S8 MCP + docs
- [ ] S9 live check

## Setup (for every stage)

`py -3.13 -m venv .venv` then `.venv/Scripts/python.exe -m pip install numpy "pydantic>=2" pyyaml httpx typer mcp Pillow OpenEXR zstandard pytest jsonschema`.
Tests run from the worktree root with `.venv/Scripts/python.exe -X utf8 -m pytest -q <files>` (`pythonpath = ["."]` in
`pyproject.toml`, no editable install needed). Rebuild the API data with `python -X utf8 tools/build_api_data.py`
(`--check` tells whether the committed file is stale).
Negative controls: write `scripts/mutants/<stage>.json` (one mutant per file, with its test), run
`python -X utf8 scripts/make_mutants.py . neg/<stage> scripts/mutants/<stage>.json`, then `scripts/neg_control.py` per
mutant as its docstring shows (`--expect "[0-9]+ failed"`), then `git branch -D neg/<stage>`. Give the test command the
absolute interpreter `C:/dev/gigasplat-wt/build-v01/.venv/Scripts/python.exe`: the relative `.venv/...` path is not
found by `CreateProcess` and the control then prints a traceback instead of NEG OK/BAD.
Node tools: `npm ci` in the worktree root installs `@playcanvas/splat-transform` (locked) into `node_modules/` (ignored).

## Choices

Where the spec was silent; the simplest deterministic option.

- S1 Python pin: CPython 3.13.3; every wheel exists on Windows (numpy 2.5.5, pydantic 2.14.4, PyYAML 6.0.5, httpx 0.29.0,
  typer 0.29.5, mcp 2.4.0, Pillow 13.0.0, OpenEXR 3.5.5; dev pytest 9.2.0, jsonschema 4.26.0). `requires-python >=3.12`.
- S1 data file: `checked` = facts `_meta.checked` (reproducible build, not today's date). `wait_timeout_s` 30 is a product
  default (OpenAPI has no maximum). `compose_frames` [1, 32] from the OpenAPI `maxItems`. A facts entry with no
  `source_url` in any parent gets `products[0].docs` (the primary source named in `_meta`), `inherited: true`.
  Unknown prices: `source` = billing doc, `note` "unpublished … (U2)". atlasGenerate: `credits` null plus
  `credits_first`/`credits_each_next`. `confidence` = first word of the facts confidence text.
- S1 endpoint names: `health`, `assets.{create,get,createUploadUrl,completeUpload,createReadUrl}`,
  `operations.{list,get,wait,cancel}` and the task names; `path` is relative to `base_url`.
- S1 journal: a retry after failure follows the chain `retry_key(base, 1)`, `retry_key(base, 2)` … found in the journal
  (no extra journal field). `refused` resumes as a fresh POST with a new budget check. `spent_run` = keys reserved by
  this process's `BudgetGuard` (the journal has no run id); `spent_scene` = all lines of the scene, last state per key;
  a re-POST of the same key is not counted twice. One write-ahead path: `jobs.journal.execute(journal, TaskRequest,
  post, wait, guard)`, `post(key) -> op_id`, `wait(op_id) -> error_code|None`, `PostRejected(code)` -> `failed`.
  The HTTP error policy (402 stop, 429, 5xx backoff) is left to S5a/S7.
- S1 prices: an unknown price with 0 slots raises (never priced 0); `default_budget("atlas", None)` raises (D19).
- S1 profiles: keys live in `SecretKey` (masked repr/str/format, refuses pickle); keys other than `key_env`, `key`,
  `access_tier`, `default` are an error.
- S1 conftest: `socket.socketpair` stays allowed (asyncio's self-pipe; on Windows it is built from `socket.socket`; S8's
  MCP test needs an event loop). Live tests get real sockets and the real profiles file only with `GIGASPLAT_LIVE=1`
  and `--budget`. Guard tests target 127.0.0.1:9 so even the negative control sends nothing off the machine.
- S1 negative controls: one local branch `neg/S1` built by `scripts/make_mutants.py` (git plumbing, no branch switch),
  one mutant per file (six files), each control swaps only its file. The mutants are kept in `scripts/mutants/S1.json`
  so the lead can re-run every control at the end.
- S2 proxy: lengths in position units (world); `voxel_size`/`sample_spacing` take metres, callers convert via `units`.
  Both grids start at `origin` = world origin (canal faces lie on cell boundaries). Samples use the same opacity
  filter as occupancy (≥ 0.1). Splat normals are flipped towards the cell's nearest camera before averaging; with no
  camera, towards +Y. A cell with isotropic splats but < 3 centres takes the direction to its camera as normal.
  Keys pack 21 bits per axis (±2^20 cells).
- S2 proxy area test: one sample per occupied s-cell undercounts where two faces share a cell (concave edges, ~0.55 %
  at s = 0.25) and where random positions leave a cell empty (e^(−density·s²)). So `test_proxy` uses density 100 and
  s = 0.25 (measured −0.83 %); at density 2 or s = 0.5 the ±1 % cannot hold.
- S2 canal: i.i.d. uniform positions per face from one `default_rng(seed)` in a fixed face order; holes (boat and tomb
  footprints) are rejected after drawing round(full_area·density) points. Water, banks and box tops face +Y, walls face
  the canal, boxes face outwards; local frame columns (u, n×u, n).
- S2 render oracle: pixel centres at i + 0.5; a disc also always covers the pixel holding its centre; all splats are
  drawn regardless of opacity; background RGB 0, depth NaN; radius capped at 64 px.
- S2 SPZ: decoded alpha bytes 0/255 are clamped to 0.5/255 and 254.5/255 (no infinite logits). v3 is read only; a
  private smallest-three encoder exists for the v3 test. `header_version()` also reads ungzipped v4 headers so a v4
  file is refused with "version 4 not supported", not a gzip error.
- S2 extra file: `gigasplat/examples/tilted_plane.py` (fixture + analytic depth) so S6 reuses the same plane.
- D22 extended to v4 by lead: `geometry/spz.py` reads SPZ v4 (32-byte plain header, TOC, one zstd frame per attribute,
  extensions skipped via the TOC offset) with the `zstandard` wheel (0.26.0, new runtime dependency); v2/v3 must be
  gzip, v4 must not; the writer stays on v2 (`encode(version=4)` exists for tests only). splat-transform 3.13.1 v4
  output now reads within quantisation (cross-check no longer skips); NEG OK spz-v4 against 6bc98d4 (4 failed).
- S2 PLY writer order = the World Labs file order (x y z, scale, rot, opacity, f_dc, f_rest); reader matches by name.
- S3 preset file: every key required, none defaulted: `name`, `description`, `display`, `mode`, `gsd_min_mm`,
  `gsd_max_mm`, `primitive {kind, reference object|ground|water|room, height_m [lo, hi]|null, note}` (guidance only),
  `overlap`, `min_views`, `side_angle_deg`. Scene defaults from it: `mode`, `display`, `detail.base_gsd_mm` =
  `gsd_max_mm`, `plan.{overlap, min_views, side_angle_deg}`; primitives without `gsd_min_mm`/`gsd_max_mm` get the
  preset's (filled after the merge, before validation).
- S3 scene: `scale_hint.factor` defaults to null (effective 1.0) so its exclusivity with `points` is checkable; relative
  paths resolve against the scene file's folder; restyle sets `strategy = chisel-depth` even when another was given;
  camera size defaults to data `default_resolution`; `base_gsd_mm ≥ gsd_min_mm` per primitive, a tier's `gsd_min_mm`
  must be ≤ its path's `gsd_max_mm`; `preset` must be a file in the presets folder.
- S3 field: nearest polyline segment, ties to the first; a zero-length segment gives side 0 (both sides match). Tier
  `floor(log2(G/G_min) + 1e-9)`.
- S3 field-only: L0 = synthetic canal at `mock.density_per_m2` (20) with seed 0, else `l0.ply` or `inputs.scan`
  (.ply/.spz); a `generate` scene without L0 exits 1 with a message. Proxy built without cameras (normals unused).
  `load_l0_splats` lives in `scene.py` until S4a's `plan/l0.py`. `estimate` without `--field-only` still exits 2.
- S3 negative controls: two mutants on `field.py` need two branches, so a second file `scripts/mutants/S3-side.json`.

## Cost notes

- S1 (about 20 replies): most turns went to writing six modules and six tests; one collection error (a module loaded by
  `spec_from_file_location` must be in `sys.modules` before a dataclass is defined) cost one turn. Six negative
  controls took one command thanks to `scripts/make_mutants.py`; later stages should reuse it with a mutants file.
- S2 (about 25 replies): most turns went to test tolerances (SPZ v2 rotation and SH two-step rounding, proxy area at
  canal edges) and to one negative-control run lost to the relative interpreter path; computing the quantisation
  bounds before writing the asserts and using the absolute venv path from the start would have saved about 4 turns.
- S3 (about 22 replies, lead's SPZ v4 addition included): most turns went to finding the v4 container layout in
  splat-transform's bundled reader (4 reads); a three-line layout note in spec §3 would have saved them. S3 code and
  tests passed on the first run because the §4.2 hand values were checked by hand before writing the field.
