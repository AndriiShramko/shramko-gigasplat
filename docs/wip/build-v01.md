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
- [x] S4a planner core — c0495a6 + this commit; 5 test files 20 passed / 20; NEG OK gsd (tan without /2), l0 (no dolly
  in batch 2), levels (2^l for 2^(l−1)), visibility (ignore occupancy), cover (stop at 1 view), candidates (occupied
  centres kept) (`scripts/mutants/S4a.json`). hero-boat canal (density 20, v 0.1 m, s 0.5 m, 55,019 samples): `plan_l0`
  keeps 13/39 (10 rotations + 3 dolly, 1 batch), D 19.41 m, 0.3 s; L0 visibility (40 cameras, 4 centres) 3.1 s,
  8,278 samples seen, n_levels 4. S4b entry per level: `plan.cover.plan_cover`.
- [ ] S4b slots, chunks, estimate — in progress: b7f1eb1 (lead: dilated visibility, NEG OK); slots, batching, chunks,
  relax, pipeline, estimate + CLI `estimate`/`plan` and 4 test files committed; left: test_estimate + snapshots, NEG x5.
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
- S4a units: GSD inside `plan/` is metres per pixel; positions and d are world; `PlanParams.from_scene` carries hfov,
  size, overlap, min_views, side angle, max_levels, factor, water y, keep_out, camera y range.
- S4a levels: `n_levels` = ceil(log2(max ratio / 1.001)), i.e. the spec formula with the membership tolerance, so a
  ratio within 0.1 % above a power of two adds no empty level.
- S4a thinning: the cell edge (1 − overlap)·G_l·W varies per sample, so it is rounded down to a power of two in metres,
  one grid per power from the world origin, lowest sample id wins.
- S4a candidates: id = row (kept samples by sample id, then n, ±side about t0, ±side about t1); "in or within v of an
  occupied voxel" = occupancy dilated by one voxel (26-neighbourhood, Chebyshev); water clearance 0.1 m converted to
  world; t0 for |n·Y| > 0.99 = normalise(X − (X·n)n).
- S4a visibility: border inclusive (u in [0.02 W, 0.98 W]); march points k·v/2, k = 0…floor(L/(v/2)), from x + 1.5·v·n;
  d_max = the largest candidate d of the level; cameras with one centre share one march. Occupancy = dense bool grid
  up to 2^27 cells, else sorted keys (tested equal).
- S4a cover: bin = elevation·8 + azimuth (edges 30°, 60°; 85° enforced by visibility); tie distance = camera centre to
  the nearest primitive (world), 0 without primitives; lazy heap (exact greedy: scores never grow); chosen cameras
  numbered L{l}-00000… in candidate-id order; `achieved_m` = median g_c of chosen cameras that see the sample.
- S4a L0: rotations yaw-major (L0-00001 = yaw 0, pitch −15), R = R_y(yaw)·R0·R_x(pitch), pitch + = up; dolly
  L0-00037…39 keep c0's orientation. Probe rays at the centres of a 32 × 18 grid of image cells; "hits within 1 voxel" =
  march (v/2, clipped to the occupancy box) on the dilated occupancy. Without a depth map (synthetic, ply) the input
  depth = first-hit z of the probe grid on the plain occupancy, centre = optical-axis ray, NaN = no hit (no dolly
  limit). No dolly kept → one fallback at half the free centre distance; still none → error. Rotations split into
  consecutive near-equal groups; a batch without a dolly gets a repeat of dolly[b mod k] under the next free id (same
  pose); a dolly that would push a batch over 32 (30 rotations + 3) is dropped and listed. Batch ≥ 2 context: batch-1
  frames by max forward·forward with its targets, ties lower id, ≤ min(10, max_context − 1). `L0Plan.canonical()` for
  `l0_hash`.
- S4a tests: box room `gigasplat/examples/box_room.py` (20 × 8 × 20 m at 20/m² for L0; 12 × 6 × 12 m at 100/m² for cover
  so its walls are solid at v = 0.25); canal cover at density 2 limited to x < 40 m (2.3 s); G_l = 5 mm (d = 5.54 m).
- S4a finding (lead decides, no spec change made): at mock density 20 and v = 0.1 m only 254,124 voxels are occupied
  for ~1.4 M surface voxels (splat spacing 0.22 m > v), so the §4.4 march leaks through mock surfaces; the L0 probe uses
  the dilated occupancy and is not affected. A real Atlas L0 (~2 M splats) is denser. Options: march on the dilated
  occupancy, or v ≥ splat spacing.
- lead: dilated occupancy for visibility. `visibility.visibility_occupancy(proxy)` = occupancy dilated by one voxel over
  the 6 face neighbours, built once per proxy and cached on it; `plan_cover` takes no plain `occ` any more. The march
  start moves out by the dilation, `x + (1.5 + dilate)·v·n`, else every sample on an axis-aligned face at a voxel
  boundary (canal water y = 0) hits its own dilated layer. Residual leak measured (canal density 20, seed 0, v 0.1 m,
  wall z = 10, 105,430 rays): perpendicular plain 81.6 %, 6-dilated 36.5 %, 26-dilated 16.7 %; oblique (0.5, 0.2, 1)
  71.3 %, 26.8 %, 6.1 %. The 6-dilated grid halves the leak but does not close mock walls.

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
- S4a (about 16 replies): most turns went to reading the spec slices and the signatures of S2/S3 modules (camera, proxy,
  field, scene) before designing; code, 20 tests and 6 negative controls passed on the first run. A short "API of
  earlier stages" block in this lane file (one line per module) would have saved about 3 reads.
