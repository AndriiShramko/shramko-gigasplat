# Lane build-v01 — Phase 1 build (spec `docs/build-spec.md` v0.2)

Worktree `C:\dev\gigasplat-wt\build-v01`, branch `build-v01`, BASE = main. One stage per run.

## Status

**S1–S9 done, ready for lead merge.** Whole suite at the closing step (2026-12-20): default `pytest -q` 333 passed,
1 skipped (live), 27 deselected in 41.7 s; `-m slow` 27 passed in 240.4 s; together 360 passed, 1 skipped / 361.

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
- [x] S4b slots, chunks, estimate — b7f1eb1 (lead: dilated visibility), e91a391, bc35f0b + this commit; 7 test files
  (slots, batching, chunks, relax, estimate + visibility, cover) 51 passed / 51; whole suite 214 passed, 1 skipped (live)
  / 216 in 106 s, 1 failed (S3 stub check of `estimate`, rewritten; test_field 14 passed). NEG OK visibility (undilated), slots (3 per chisel target), batching (limit 33), chunks (ignore
  roi_share), relax (relax finest), estimate (USD = credits/1250) (`scripts/mutants/S4b-dilate.json`, `S4b.json`).
  `estimate` totals, anchored-batches, Atlas prices (≥ = unknown, 40/slot): hero-boat 468 cameras, 75 requests,
  56 chunks, 11.7 M splats, ≥ 301,380 credits; canal-ride 2,220 / 388 / 313 / 89.7 M / ≥ 1,681,100; drone 496 / 95 /
  75 / 28.8 M / ≥ 397,940 (`tests/snapshots/estimate_*.txt`, all three strategies). Planning time 16 / 43 / 13 s.
- [x] S4c lead fixes of the S4b findings (inserted between S4b and S5a) — b7ca650, 27a92e6, 9afd831, 196bd8f, 1c17c84,
  6ba5ce7 + this commit (full-canal snapshots). Default run 228 passed, 1 skipped (live), 6 deselected in 51.8 s;
  `-m slow` 6 passed in 99.8 s (planning hero-boat 19.9 s, canal-ride 38.4 s, drone 40.3 s). `estimate`
  anchored-batches totals, Atlas prices (≥ = unknown, 40/slot), refined | auto: hero-boat 324 cameras, 30 requests,
  15 chunks, 11.7 M splats, ≥ 88,860 | ≥ 79,860 credits; canal-ride 1,938 / 168 / 103 / 74.9 M / ≥ 615,420 |
  ≥ 538,920; drone 821 / 69 / 38 / 28.8 M / ≥ 230,780 | ≥ 217,280. One commit each:
  - [x] 6 test time: `slow` marker (deselected by default via `addopts`), reduced-canal (x < 40 m) snapshots
    `tests/snapshots/estimate_*_x40.txt` in the default run (12.6 s for the three scenes), full-canal ones `-m slow`.
  - [x] 5 visibility voxel max(v, 2 × median NN splat spacing), 26-dilated; canal wall leak 0 / 935 rays; NEG OK
    (old `visibility.py`: 1 failed)
  - [x] 4 normal sign by the empty side, seeing-camera fallback, then up; `tests/test_orient.py` 2 passed; NEG OK (old
    `pipeline.py`, no `orient.py`: 1 failed)
  - [x] 3 viewer zones: hidden samples get the base GSD; `tests/test_viewer.py` 3 passed; NEG OK (old `pipeline.py`, no
    `viewer.py`: 1 failed)
  - [x] 1 kd chunks; `test_chunks` 5 passed, bound checked per level in `check_identities`; NEG OK (old `chunks.py`:
    4 failed)
  - [x] 2 recon.quality refined | draft | auto; `tests/test_quality.py` 3 passed; NEG OK (old `pipeline.py`: 2 failed)
- [x] S5a client + mock — b08f824 (lead: no double eye height), f2854b8 (code) + this commit:
  - [x] lead: no double eye height (first commit of S5a): presets carry `viewer.eye_height_m` (boat-ride, walkthrough 0;
    others 1.6); `test_viewer` 5 passed, `test_presets` 15 passed; NEG OK (old `presets.py` + `boat-ride.yaml`: 1 failed).
    canal-ride snapshots refreshed: x < 40 m hidden 6,745 → 6,906 of 11,063, anchored ≥ 141,740 → ≥ 135,060 credits;
    full canal 1,902 cameras, 164 requests, 100 chunks, 73.9 M splats, ≥ 598,540 credits (was 1,938 / 168 / 103 /
    74.9 M / ≥ 615,420), auto ≥ 526,540; hidden 34,008 of 55,019.
  - [x] `gigasplat/api/{models,convert,assets,client,mock}.py`; 4 test files (openapi_names, convert, client, mock)
    66 passed / 66 in 3.9 s; NEG OK openapi_names (rename extrinsics to pose: 10 failed), convert (wxyz order: 4
    failed), client (drop the Idempotency-Key header: 5 failed), mock (skip validation: 1 failed)
    (`scripts/mutants/S5a.json`). Default run 295 passed, 1 skipped (live), 6 deselected in 39.9 s.
- [x] S5b strategies — 00e7860 (code) + this commit; `gigasplat/gen/{base,anchored,rollout,chisel,restyle}.py`,
  `geometry/render.render_scaled` (mock uses it); `tests/test_strategies.py` 8 passed / 8 (~9 s); default run 303 passed,
  1 skipped (live), 6 deselected in 48.3 s. NEG OK chisel 31 targets (1 failed), enhancePrompt true (3 failed),
  anchored context = input only (2 failed), skip rollout preflight (1 failed), restyle always sends (1 failed)
  (`scripts/mutants/S5b.json`). API for S7: `gen.Session(client, journal, guard, project, scene, work, seed, prompt,
  previous, render_downscale)` with `pose_input(path)`, `compose(asset, prompt)`, `recon(id, level, frame_ids, roi,
  refine)`, `frames` (FrameStore), `renders`; `gen.for_scene(scene).run_level(session, requests, cameras)`.
- [x] S6 Blender — b0afcaa (code) + this commit; `gigasplat/blender/{run,axes,bl,render_depth,build_preview}.py`,
  `gigasplat/workdir.py`, commands `preview`, `depth`; `tests/test_{axes,blender}.py -rs` 12 passed / 12 in 7.0 s on
  Blender 5.3.1 (not skipped); default run 315 passed, 1 skipped (live), 6 deselected in 51.8 s. NEG OK axes (x, z, y):
  3 failed; depth with the splat rotation ignored: 1 failed; no voxel fallback: 1 failed; preview colours linear in GSD:
  1 failed (`scripts/mutants/S6.json`). Plane z (Blender quads) vs analytic: max 2e-3 asserted, centre 1.9948055 vs
  1.9948052. hero-boat: `plan` 19 s, `preview` 3.7 s (280,324 L0 splats, 55,019 samples 2.1–50 mm, cameras L0 14, L1 147,
  L2 123, L3 36, L4 5, 1,930 uncovered); `depth --level 1 --engine blender` 147 frames 1280×720 in 127 s (0.80 s per
  frame, 4 runs of 40, 22–34 s each); numpy oracle 6.7 s per frame. 2M-splat `splats-1.ply`: import + quads + one frame
  11.4 s, 98.1 % of pixels with depth. API for S7: `render_depth(plys, cameras, out_dir, rgb=False, method="auto")` →
  `RenderedFrame`s (source blender), `build_preview(workdir)`, `workdir.{l0_ply, level_cameras, world_plys}`.
- [x] S7 merge, master, driver — 7ab5ea0 (code), 367293c (negative controls) + this commit;
  `gigasplat/merge/{ownership,master,manifest}.py`, `gigasplat/export/{__init__,spz,sog,rad}.py`, `gigasplat/pipeline.py`
  (driver), `gigasplat/jobs/ledger.py`, commands `run`, `status`, `journal`, `export`; S6 gaps closed: `preview` imports
  `master/tiles`, `depth --level 2` renders them (tested). 5 test files 20 passed, 1 skipped (no Spark build-lod) / 21
  in 8.7 s; `-m slow` full hero-boat at density 2: 4 passed in 59.9 s; default run 335 passed, 2 skipped, 10 deselected
  in 78.4 s (over 60 s: the S6 set alone took 72.4 s today vs 51.8 s at S6, CPU at 2.3 GHz without turbo). NEG OK merge
  (coarse kept in the core: 4 failed), manifest (MIT for outputs: 1), pipeline (scene name in the L0 key: 1), export
  (blender frame unrotated: 2), depth level 2 from L0: 2, preview without master: 1 (`scripts/mutants/S7.json`).
  `run hero-boat.yaml --backend mock` (density 20, 200,000 splats per run): plan 27.8 s, 4 levels, 311 cameras,
  14 chunks + L0, 30 requests, ≥ 88,860 mock credits (= the S4c estimate); master 909,428 splats in 15 tiles, 50.9 MB;
  98.0 s; second run 0 requests (1 s wall); `export` spz 1.5 MB (1 s), sog 0.7 MB (3 s), rad exit 3 (skipped);
  `preview` with the master: 15 tiles, 909,428 points imported, Blender 5.1 s. API for S8: `pipeline.run_scene(...)`
  → `RunResult` (`workdir, state, stats, seconds, skipped, stopped, notes, master_splats, master_bytes`),
  `pipeline.status_text(workdir)`, `jobs.ledger.ledger(work, profile)` / `format_ledger`, `export.{spz,sog,rad}.export_*`
  (`ExportToolMissing`), `RunError` for refusals.
- [x] S7b lead fixes of the S7 report (inserted between S7 and S8) — e1a1c42, d4d3901, 9e83792, 7f9aab0 + this
  commit; whole suite: default 324 passed, 1 skipped (live), 27 deselected in 42.6 s; `-m slow` 27 passed in 245.3 s.
  One commit each:
  - [x] 1 one L0 per input image (D21): the L0 rig is planned on a voxel of the L0 extent, the key holds input, prompt,
    l0.quality, scale hint and extent; `test_one_l0_per_input_image` (hero-boat, canal-ride, drone: one key, one rig;
    canal-ride after hero-boat in a fresh mock: 0 POSTs) 7 passed in `test_pipeline_mock.py`; NEG OK (finest GSD in
    the key: 1 failed, `scripts/mutants/S7b.json`).
    Snapshots refreshed: hero-boat full 324 → 325 cameras, ≥ 88,860 → ≥ 88,900 credits; canal-ride full 1,902 →
    1,916 cameras, 164 → 160 requests, 100 → 95 chunks, ≥ 598,540 → ≥ 574,540; drone unchanged; x40 hero-boat and
    canal-ride refreshed.
  - [x] 2 resume of a half-done level in a new process: `test_resume_half_done_level_after_kill` (x40 hero-boat:
    the client dies waiting on level 1's chunk recon after its generate request finished; the fresh run skips the
    generate (frames on disk), waits on the submitted operation, POSTs no key twice, master splat count and tile
    bytes equal to the uninterrupted run); mock outputs now follow asset bytes, not asset ids (`MockAtlas.content`);
    `test_pipeline_mock.py` + `test_mock.py` 12 passed; NEG OK (no journal lookup on resume: 1 failed).
  - [x] 3 default test time: `pytest -q -m "not slow"` 78.0 s at 5272acf (335 passed, 2 skipped, 10 deselected),
    80.1 s with the two S7b tests, 41.1 s after (322 passed, 2 skipped, 27 deselected), CPU at 2.3 GHz. No negative
    control (test layout only).
  - [x] 4 RAD export: Spark v2.4.0 `build-lod` built from the official source with a worktree-local Rust 1.92.0
    (86 s), pin `tools/spark-build-lod.pin.json` (source sha256 1d9371ce…, rustup-init sha256 0dc87b51…);
    `export --to rad` runs `build-lod --rad <scene>.ply` and renames `<scene>-lod.rad` to `export/<scene>.rad`;
    `test_rad_with_build_lod` (RAD0 magic, metadata count ≥ the 1,500 master splats, 0.12 s) and the missing-tool
    path (monkeypatched) 5 passed in `test_export.py`, 0 skipped; NEG OK (merged PLY passed off as the RAD: 1 failed).
- [x] S8 MCP + docs — eb26afb (code), 6e82020 (`.mcp.json`, `docs/blender.md`) + this commit (`docs/quickstart.md`);
  `gigasplat/mcp_server.py` (8 tools = §8, each runs its CLI command in-process), `gigasplat mcp`; `tests/test_mcp.py`
  1 passed / 1 in 0.5 s; NEG OK mcp (run accepts atlas: 1 failed, `scripts/mutants/S8.json`); default run 325 passed,
  1 skipped (live), 27 deselected in 41.9 s. Quickstart commands run once on the laptop: `estimate` hero-boat 24.7 s
  (325 cameras, 30 requests, 15 chunks, 11.7 M splats, ≥ 88,900 credits), `plan` 25.0 s, `preview` 4.3 s,
  `run --budget 0` exit 1 at the first task, mock `run` 83 s (master 913,438 splats in 15 tiles, 51.2 MB; ledger 30
  requests, 88,900 = the estimate), second run 0.8 s, `export` spz 1.5 MB / sog 0.7 MB, `preview` with master 4.8 s,
  stdio MCP client lists 8 tools in 1.2 s; fresh clone of the pushed branch: venv 8 s, `pip install -e .[dev]` 61 s,
  `npm ci` 10 s, `--help` and two test files green. U16 still UNVERIFIED (no web access; `docs/blender.md` lists the checks).
- [x] S9 live check — c6006e7 (code) + this commit; `gigasplat/doctor.py` (GET-only transport, health, E0 read),
  command `doctor`; `tests/test_doctor.py` 8 passed / 8 in 0.4 s; NEG OK doctor (client allows POST: 1 failed,
  `scripts/mutants/S9.json`). Live run 2026-12-20 18:52 UTC, no key on the laptop: `GET /health` 200 in 0.6 s, auth
  skipped (no profile), outcome "no key, endpoints reachable", exit 3; next step printed (one paid key in
  `~/.gigasplat/profiles.toml`, then `doctor --profile main` = E0). Quickstart section "Connection and key check".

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
Spark build-lod: follow `tools/spark-build-lod.pin.json` (Rust toolchain and build under `work/tools/`, binary in
`work/tools/bin/`, all ignored); without it the RAD test skips and `export --to rad` exits 3.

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

- S4b requests: `body` and `idem_key` stay None in the plan (bodies need uploaded assets; S5b builds them). Ids:
  generation `L{l}-G{n:04d}`, recon `L{l}-R{n:04d}` (one per chunk, `chunk_id` set), L0 `L0-I0000` images2PosedRGBD,
  `L0-P0000` compose, `L0-G…` batches, `L0-R0000` recon. Plan-time context = frames accepted before the batch (L0 incl.
  the posed input, earlier levels, earlier batches of the level), nearest the batch centroid by centre distance, ties
  by id; missing ones are `render:<batch camera id>` nearest the centroid. Chisel targets carry `depth_ref`/`mask_ref`
  = `render:<id>`. Long-rollout targets ≤ 128 − 1 − 8 = 119; chisel (128 − 8) // 4 = 30. Morton box = AABB of the
  proxy samples and the level's camera centres. Long-rollout preflight compares the target aspect with 1280×720.
- S4b estimate prices: the Atlas table (`prices`), not `mock_prices`, so the table shows what Atlas would cost.
  Extra column `uncovered` after `samples`. L0 row: samples/area of the whole proxy, GSD = achieved L0 GSD,
  splats = Σ k·area/G_ach_L0², chunks 1; L0 calls are counted for `synthetic` and `generate` (the mock run makes them),
  none for `ply` and restyle. Total row: samples/area of L0 (levels overlap), other columns summed; `binding cap` =
  the cap of the last relax round, `none` without rounds; per level `-`. `generate` without L0: L0 block upper bound
  (36 rotations + 3 dolly, dolly dealt round-robin) and "levels need L0". UNVERIFIED used = U1 (no scale hint),
  U2 (any unknown price), U3/U4 (generate strategies), U5/U6/U9 (levels), U10 (render context), U11 (long-rollout).
- S4b levels without an L0 rig (`ply`, restyle): one level, every sample, G_l = G (spec Restyle rule applied to `ply`).
  The caps loop relaxes per strategy block and keeps the L0 rig; `plan` uses the scene strategy (restyle: chisel).
- S4b chunks: the octree root is the grown AABB, not a cube; a split halves every axis whose halves stay ≥ 4·m, so a
  thin layer (a plane at y = 0) is never cut through its thickness and leaf boxes tile the grown AABB where samples
  are; children without samples are dropped; leaves numbered depth-first in octant order (x bit lowest).
  `over_limit` names the limit a minimum-size leaf still breaks. Halving all three axes at once makes leaves far below
  the threshold (hero-boat L1: 4.1 M splats → 8 chunks of ~0.5 M), so recon runs (5,000 each) dominate the credits.
- S4b march speed: the dense occupancy gets a Chebyshev distance field (cap 8 voxels); the march evaluates the same
  points k·v/2 but skips the ones within (D − 1)·v (L∞) of an evaluated point, outside the grid box by the box distance.
  Tested equal to the plain sparse march (4,000 random rays, plain and 6-dilated). hero-boat L1 73.5 s → 6.4 s.
- S4b finding (lead decides): bank tops (y = 4 m, 54 % of the canal samples) get normals pointing −Y, because every
  L0 camera centre is at y = 3 m (input camera (−5, 3, 0)) and §4.2 signs normals towards the nearest L0 centre; their
  candidates then sit under water and are rejected (hero-boat L1: 458 of 948 rejected "water"; 29,804 bank-top samples,
  131 coverable). Most of the `uncovered` column is this. Options: input camera above the banks, or sign normals by the
  L0 camera that sees the sample.

- lead (S4c 6): full-canal estimate tests are `@pytest.mark.slow` (`addopts -m "not slow"`, run with `-m slow`); the
  default run plans the canal cut to x < 40 m (`synthetic_canal.reduced_canal`, 11,063 samples) and compares
  `tests/snapshots/estimate_<scene>_x40.txt`; the §4.2 hand values are a separate fast test.
- lead (S4c 5): visibility voxel `proxy.vis_v = max(v, 2 × median nearest-neighbour distance of the opaque splat
  centres)`, its own key grid `proxy.vis_occupied` built from the splats, 26-dilated (`visibility_occupancy`). The
  spacing is exact for ≤ 4,096 strided query points (hash grid, cell doubled until the neighbour lies within it;
  tested against brute force). Canal density 20: spacing 0.1067 m, vis_v 0.2134 m, perpendicular wall leak 0 of 935
  rays (was 36.5 % 6-dilated at 0.1 m). The march step and start offset follow vis_v (start 2.5·vis_v ≈ 0.53 m off the
  surface). The L0 probe and the candidate rejection keep the plain v grids.
- lead (S4c 4): `plan/orient.py` re-signs the proxy normals after the build (the build still averages splat normals
  signed towards the nearest L0 centre, so the cell mean does not cancel): plain v occupancy at x ± 2·v·n, one side
  occupied → point to the empty side; alike → nearest L0 camera that sees x (`visible_pairs` with +n and with −n on the
  visibility grid, params intrinsics as the L0 visibility); seen by none → |n_y| ≥ 0.5 points up, others keep their
  sign. Canal x < 40 m (hero-boat): empty side 2, camera 4,166, up 6,548, kept 347; bank tops all up. Uncovered
  samples at x < 40 m: hero-boat 4,940 → 350, canal-ride 7,503 → 579, drone 7,946 → 299.
- lead (S4c 3): `detail/viewer.py`. Primitive key `viewer_zone` (null = path/point yes, volume no; a volume set true is a
  scene error); scene key `viewer.eye_height_m` (1.6). Probes: point + eye·Y; path resampled every 5 m of arc, both
  ends, + eye·Y. Only samples the zones sharpen (G < G without the zones) are tested; visible = normal within 85° of
  the probe and a free march on the visibility grid (same start offset as §4.4); a sample seen by any probe of any
  zone keeps G. Hidden samples drop every zone primitive: G = min(base, non-zone primitives) — "base G_max" when all
  primitives are zones. Applied in `pipeline.prepare` (the caps loop relaxes from it); `estimate --field-only` stays
  the pure field. The estimate prints a "Viewer zones" line. hero-boat's inscription point sets `viewer_zone: false`
  (it marks the object; its own probe 1.6 m above the panel sees the panel at 90°, so the hero detail would drop);
  the hero-object preset note says so. Finding for the lead: boat-ride and walkthrough presets draw the path AT eye
  height (1.0 / 1.6 m), so the default 1.6 m above the zone double-counts there (canal-ride probes at 2.6 m).
  Canal x < 40 m, canal-ride: 41 probes, 6,745 of 11,063 samples hidden (bank tops, tomb roofs).
- lead (S4c 1): kd chunks (`chunks.kd_cut`). Deviation from "cut at the median": the cut sits at the weight fraction
  floor(n/2)/n with n = max(2, ceil(E/T)) (the median when n is even), because median cuts give 2^ceil(log2(E/T))
  leaves (4 for E = 2.1·T, over the 1.3 bound) and two binary siblings always sum to their parent, which did not fit,
  so the sibling merge can never fire (not coded). The cut moves to the nearest gap between distinct sample
  coordinates and is clamped to keep both cells ≥ 4·m; an uncuttable longest axis passes to the next. Cells tile the
  grown AABB as before (box = cell, core = box − m). Estimate rows carry `max_frames`. Chunks at x < 40 m: canal-ride
  72 → 24, drone 10 → 6, hero-boat 27 → 12.
- lead (S4c 2): scene `recon.quality: refined | draft | auto` (default refined; the spec key `recon.chunk_quality` is an
  accepted alias, `Recon.chunk_quality` a read-only property). "Not the finest of its region" = some sample of the
  chunk is also in level l + 1 (the last level never drafts). Chunks split by the draft limit (32) only for `draft`;
  `auto` splits by 512 and drafts chunks that already have ≤ 32 frames. Chunks carry `quality` and `draftable`; every
  estimate block prints "Recon quality (scene: …): refined X | auto Y, n of N level chunks draft" with the draft vs
  refined output quality UNVERIFIED (E2); the L0 recon keeps `l0.quality`. The spec text (§2 step, §8 table) still
  says `chunk_quality` (not edited: lead owns the spec).
- lead: no double eye height. Every preset file carries `viewer: {eye_height_m}` (required like every preset key) and
  `scene_defaults` passes it to the scene: 0 for boat-ride and walkthrough (their path is drawn at eye height), 1.6 for
  the presets whose zones lie on the ground, water or object. A scene `viewer.eye_height_m` still overrides it.
  `test_viewer`: the canal-ride probes sit at the path height (y = 1 m).

- S5a models: request models and every schema with `additionalProperties: false` forbid extra keys; response-only
  schemas that allow extras ignore unknown keys (a live answer with fields we do not read still parses). Shared models
  carry every schema property that can come back (`TaskAsset` assetId/url/base64, `maskAsset`). Defaults sent:
  `enhancePrompt` false, `returnDepth` true (generate, chisel), `refine` true, `canonicalizeToFirstFrame`/`refinePoses`
  false; bodies are dumped in JSON mode without `None` (`models.body`). `models.TASKS` maps task → (request, response).
- S5a client errors: 401 and 403 stop the run like 402 (`RunStopped`, line `failed`); other 4xx → failed, no retry.
  429: 5 tries in all (`Retry-After` seconds or HTTP date, else 10 s); 5xx/timeout/transport: 6 tries (backoff 2…32 s).
  Exhausted → `TransientError`, the journal stays `submitting` (POST) or `submitted` (wait), so a resume repeats the same
  key. The policy covers every call, free ones too. `wait` has no client sleep (the server long-polls), optional
  `max_polls`. One task in flight per profile = a process lock per profile name (not tested across processes).
  `client.asset_hashes` (assetId → sha256 of uploaded and downloaded bytes) feeds `TaskRequest.asset_hashes`; the
  asset cache path is the caller's (S7: `work/<project>/assets.jsonl`).
- S5a mock: routes and schemas from the OpenAPI `paths`; API routes need the key header (401), file URLs refuse it
  (400); order per task POST: count → validate (422) → injected error → unknown or not-READY assetId (422) → same key →
  new operation. Frames render at 1/8 of the size, repeated up (`render_downscale`; the full-size numpy render took 12 s
  for 5.7 k splats). Compose captions `{"frame": i}`; an injected operation error ends with code 13;
  posedImages2Splats draws `splats_per_run` with replacement when the ROI holds fewer (seed = body sha), key
  `"<splats_per_run>"` (0 when the ROI is empty). With `check_responses` (default) every 2xx JSON answer of the mock
  is validated against the route's response schema.
- S5a finding (no spec change): `CreateAssetRequest`/`AssetCreate` have no `additionalProperties: false`, so a typo there
  is not a 422; the §5.1 "additionalProperties: false catches typos" holds for every task body.

- S5b run-time context: the plan's `Request.context` is used as is (L0 batches keep their view-direction choice);
  `render:<id>` → numpy render of level l−1 (`Session.previous`) at that camera, uploaded as PNG + EXR + a valid-depth
  mask PNG, cached per camera id; a planned frame never accepted (its batch failed) → the render at its camera (count
  kept), dropped when there is no level l−1 (L0). Price = `price_request` on the counts of the body as sent.
- S5b accepted frames: response frame i = target i (count mismatch raises); the camera is ours (the planned pose), not
  the returned one; image and depth downloaded to `work/frames/{rgb,depth}/<id>` (image suffix sniffed), so every
  assetId has a file hash for the journal key. A frame without depth gets the render depth (`depth_source numpy`) in
  every strategy, not only long-rollout. A failed task (422, op error) gives no frames, the level goes on.
- S5b compose: body = image + prompt, no seed, so the journal key makes it once per project and prompt (a second scene
  reuses the answer by `get_operation`, free). Failure of images2PosedRGBD or compose raises `TaskFailed`.
- S5b limits are checked on the body before the POST (`LimitError`, no journal line): anchored ≤ 32 targets, ≤ 11
  context, ≥ 1 context, ≥ 2 target centres, not 720×1280; rollout targets + context ≤ 128, same context/centre rules;
  chisel ≤ 30 targets and slots ≤ 128 (checked again before the target renders), 1280×720. Long-rollout preflight
  (`PreflightError`) checks every target and context camera: aspect = the first target's (1e-6), principal point within
  5 % of W and H.
- S5b restyle: context = restyled frames accepted in this run; renders (RGB only, no depth) fill up only with
  `send_rgb`; prompt and recon prompt = `style_prompt`; the style image uploaded once per strategy object.
- S5b recon: frames with depth among `frame_ids`, 2–32 draft / 2–512 refined (else `LimitError`); refined takes the
  largest `refinedSplats` count; SPZ to `work/splats/<request id>.spz`.
- S5b render speed: `render_scaled(splats, cam, k)` caps the radius at 64/k px (the mock capped at 64 px of the small
  image, 8× the full-size cap) and upsamples float32 by broadcast; a 1/8 render of the density-2 canal went from 490 ms
  to 48 ms. Tests render at 1/16; anchored two-batch tests use 528×704 frames.

- S6 U15 measured (Blender 5.3.1): `wm.ply_import` of an INRIA PLY gives a POINTCLOUD with `position`, `scale` (linear),
  `rotation` (w x y z), `radiance:base` (f_dc, opacity linear), file order, no axis change with forward Y / up Z. Cycles
  draws it as spheres of a default radius: Z pass on 36 % of the 30° plane's pixels, so not usable as is. Depth =
  one quad per splat with opacity ≥ 0.1 in the plane of its two largest axes, half-sizes 3σ (method `splats`); cubes on
  occupied voxels (method `voxels`, edge `voxel_m`, default median 3·max σ, else 0.1) when the import has no
  scale/rotation, and per camera when the splat depth is empty (`auto`). The imported cloud is hidden from renders.
  Per-camera method and hits in `depth/blender.json` (cumulative over batches).
- S6 depth render: Cycles CPU, 1 sample, filter width 0.01 px (the ray goes through the pixel centre), Z pass in a
  multilayer EXR (`media_type` MULTI_LAYER_IMAGE: Blender 5 has no `OPEN_EXR_MULTILAYER` file format without it); the
  host reads parts `ViewLayer.Depth` / `ViewLayer.Combined`, alpha ≤ 0.5 or z ≥ 1e9 → NaN, writes our `Z` EXR. Cycles Z
  is planar z (centre 1.9948055 vs analytic 1.9948052, pixel (100, 100) 1.6805254 vs 1.6805251). `--rgb`: EEVEE, emission
  from a face colour attribute, Standard view transform, sRGB→linear so the PNG holds clip(0.5 + C0·f_dc).
- S6 cameras: horizontal sensor fit 36 mm, lens = fx·36/W, principal point as lens shift in units of the larger side
  (`shift_x = (W/2 − cx)/max(W, H)`, `shift_y = (cy − H/2)/max(W, H)`, tested off-centre to 2e-3 m); fx ≠ fy refused;
  clip 0.01–10,000. Object matrices = `A4 @ m` (Blender's camera looks −Z with +Y up like `rub`).
- S6 bridge protocol: one file per script with host and Blender sides; inside Blender the repo root goes on `sys.path`
  and `gigasplat/blender/bl.py` (bpy helpers) is imported; args JSON in, result JSON out, `--python-exit-code 1`, log
  kept next to the args (`<out>/blender_logs/`, `<workdir>/preview_logs/`), timeout 110 s. `depth` renders 40 cameras
  per Blender run (34 s on hero-boat). `find_blender`: env, PATH, then the laptop path of spec §7 (so `pytest -q` runs
  the Blender tests here without an env var).
- S6 work dir (`gigasplat/workdir.py`): `plan` writes `plan/samples.npz` (id, pos, g_mm = unrelaxed field after viewer
  zones, s in world units) and `plan/l0.ply` (synthetic or SPZ) or `plan/l0_source.json` (PLY input, not copied);
  `state.json` `l0_hash` → `../L0/<hash>/l0.ply` wins once S7 writes it. `depth` level ≤ 1 renders L0, level ≥ 2 the
  `master/tiles/*.ply` (S7) or exits 1. Outputs `<workdir>/depth/<id>.exr`, `<workdir>/rgb/<id>.png`.
- S6 preview: samples as octahedra (mesh, face colour) of radius 0.35·s, uncovered (union of the levels'
  `uncovered_ids`) magenta at 1.4×; Cycles 5.3.1 gave black for a `col` attribute on a point cloud (meshes work), and
  point clouds carrying the splat attributes rendered as soft blobs absent from the orthographic view. L0 left as
  imported, hidden in the thumbnails. Camera markers = pyramids to depth h = 0.006 × scene diagonal, one colour per
  level. Thumbs: `top.png` orthographic (≤ 1600 px wide) and `oblique.png` 1280×720, Cycles 4 samples, legend drawn with
  Pillow; `preview.json` summary. Viridis = 8 stops, log10 between the min and max sample GSD.
- S6 finding (no change made): the numpy oracle draws screen-facing discs at the centre depth and keeps the nearest, so
  on oblique surfaces with large splats it reads closer than the surface: hero-boat L1-00000 (σ 0.22 m) Blender − numpy
  = +2.0 % median (p5 1.5 %, p95 8.5 %); on the σ 4 mm test plane they agree within 0.01 m. Blender is the better
  depth for chisel targets at mock density; the oracle stays the test reference.

- S7 driver `gigasplat/pipeline.py` `run_scene(scene, work, backend, profile, budget, strategy, until, retry_failed,
  mock=None, splats=None)`: plans first (prepare + caps loop, writes `plan/` like `plan`), then L0, then each level
  (requests in plan order → chunk recon → merge). Frames keep the S5b layout (`frames/rgb/<id>.jpg`,
  `frames/depth/<id>.exr`, not the spec tree's `frames/<id>.jpg`, `depth/<id>.exr`: `depth/` is the `depth` command's
  output) plus `frames.json`; chunk SPZ moved to `chunks/<chunk_id>.spz`; `master/{tiles/,manifest.json,stats.json}`.
- S7 resume: a `merged` level is skipped, a request whose targets are all in `frames.json` is skipped, a chunk SPZ on
  disk is not rebuilt; the rest goes through the journal. A finished work dir makes no call (second run: 0 requests,
  0.01 s). Frames read back are re-uploaded: on atlas a cache hit (accepted assets are put into `assets.jsonl` at
  acceptance), on the mock a fresh upload (no `assets.jsonl` for the mock: its asset ids die with the process).
- S7 binding: `state.json` `scene_hash` = sha256(scene model JSON + "\n" + effective strategy)[:16]; another scene
  hash, profile or backend → refused (exit 1), never a silent replan.
- S7 L0: `l0_hash` = sha256(input bytes + "\n" + canonical {plan: `L0Plan.canonical()`, prompt, l0.quality,
  metres_per_unit, extent_m})[:16] (prompt and quality change the L0 bodies; superseded rig rule: see "lead: one L0
  per input image"). A synthetic L0 without `inputs.image` uploads the PNG of the 1/8 numpy render
  of the canal at the input camera. L0 journal lines carry the scene that ran them (charged to its `caps.max_credits`);
  the posed camera from images2PosedRGBD replaces the planned input camera in the context.
- S7 `l0.source generate` is refused by `run` (exit 1): planning the L0 rig on the API's posed input depth needs
  `prepare` to take that camera; left for after E1. `ply` / `inputs.scan`: no compose (no image), prompt = scene prompt.
- S7 merge: ownership half-open `[lo, hi)` (a splat on a shared face goes to one chunk); L0 box = AABB of the L0 splats,
  upper faces one ulp up; ramp distance = Chebyshev distance to the core (exactly m on every box face; Euclidean
  exceeds m in the corners); finer = every chunk of a higher level whose box intersects; the master is rebuilt from
  all chunk inputs after each level (a finer level changes coarse tiles); a chunk with nothing kept writes no tile;
  tile bbox = bbox of the kept splats.
- S7 manifest: JSON schema in `merge/manifest.py` (2020-12, no extra keys), frames `atlas-yup` / `blender-zup`,
  `scale_unverified` = no factor and no points; `local` outputs "local reconstruction: no World Labs output"; atlas
  without tier free|paid → error.
- S7 export: `<workdir>/export/<scene>[.<frame>].{spz,sog,rad}`; SOG and RAD read a streamed merged PLY
  `<scene>.<frame>.ply`; `--frame blender` rotates positions and quaternions, refused for `sh_degree > 0` (SH rotation
  not built); missing tool → exit 3 "skipped"; Spark `build-lod` command line verified at S7b (lead (S7b 4)).
- S7 ledger (`jobs/ledger.py`): last line per key (a key's history is not new spend), by profile, task, state.
- S7 preview: master tiles go into a `master` collection (hidden in the thumbnails like L0); `preview.json` adds
  `master_tiles`, `master_splats`, `master_points`. `depth --level ≥ 2` reads the tiles (S6 code), now tested.
- S7 tests: the default run uses the hero-boat on the reduced canal (x < 40 m) at density 2 with the inscription at
  20 mm (one level), `splats_per_run` 3000, mock frames at 1/16 (~4 s); the full hero-boat at density 2 is `-m slow`.
- lead (S7b 1): one L0 per input image (D21). The L0 rig is planned on its own voxel `v_L0 = clamp(extent/128, 0.02,
  0.25)` m, extent = largest side of the AABB of the L0 splat centres with opacity ≥ 0.1, in metres (scale hint
  applied, rounded to 1 µm) (`plan.pipeline.l0_voxel_m`); the level proxy keeps `v` of the finest GSD. The key
  (`pipeline.l0_key`) = input bytes, rig, prompt, l0.quality, metres_per_unit, extent_m: never the finest GSD or the
  level count. The Egypt canal (200 m, and the x < 40 m cut) gets v_L0 0.25 m for every scene.
- lead (S7b 2): a process death is a `BaseException` raised by the mock while the client waits on the
  (n_L0 + 2)-th accepted task (`tests/test_pipeline_mock.py::KillingMock`); the second run is a new `run_scene` call
  against the same mock instance, because the server outlives the client: every client object (client, session,
  journal, frames) is rebuilt from disk. The mock seeds recon samples and the composed prompt from the body with
  asset ids replaced by the sha256 of the asset bytes, as a server would see content: re-uploaded frames get new ids.
- lead (S7b 3): `@pytest.mark.slow` (comment "S7b 3") on the slowest default tests; each stays in `-m slow`:
  estimate x40 canal-ride and drone (hero-boat x40 stays), `test_quality` auto (2), `test_cover` canal, `test_proxy`
  canal (2), `test_canal` seeded colour, `test_strategies` limits and anchored context, `test_visibility` dense vs
  sparse, `test_blender` depth command RGB and preview thumbs. The Blender depth test (tilted plane), the lead tests
  (dilated wall, L0 key, resume) and the x40 mock run stay in the default run.
- lead (S7b 4): npm has no build-lod (the `@sparkjsdev/spark` package ships the renderer only, no bin; GitHub
  releases carry no binaries), so "npm into a local folder" became the repo's own route `cargo build` of
  `rust/build-lod` from the v2.4.0 tag tarball, with rustup and cargo homes in `work/tools/rust/` (no PATH change, no
  admin, nothing global) and `--no-default-features` (no wgpu). `find_tool` order: `GIGASPLAT_<NAME>`, `node_modules/.bin`,
  `work/tools/bin/`, PATH. Only the pin file is committed.

- S8 MCP: mcp 2.4.0 (`mcp.server.mcpserver.MCPServer`, FastMCP's v2 name; tests use `mcp.Client(server)` in-process).
  Each tool runs the Typer command through `typer.testing.CliRunner` (same validation, messages, exit codes); text =
  stdout + stderr in order; any non-zero exit (export's exit 3 "skipped" too) → `ToolError` "exit <code>: …". A lock
  runs tools one at a time (the runner swaps the process-wide `sys.stdout`; the protocol keeps the real stdout and
  every child process has captured output). Tool arguments mirror the CLI options (`field_only`, `as_json`,
  `retry_failed`); relative paths resolve against the server's cwd. `run` has no `profile` argument and refuses any
  backend other than mock/local before loading the scene; `journal` keeps `profile` as a filter. Annotations:
  estimate, status, journal read-only.
- S8 `.mcp.json`: `{"type": "stdio", "command": "gigasplat", "args": ["mcp"]}`; `gigasplat` must be on PATH (activated
  venv) or replaced by the absolute path (quickstart says how). `*.egg-info/` ignored (editable install).
- S8 test: the `estimate` call is `field_only` + `as_json` on drone at mock density 2 (0.5 s), compared with
  `field_only_estimate` on the same scene; a full estimate costs ≥ 10 s of planning.
- S8 docs: Blender MCP facts only from `docs/research/02-*.ru.md` (no web access in this build); U16 stays UNVERIFIED
  with the list of checks in `docs/blender.md`. Quickstart numbers are today's runs: mock master 913,438 splats,
  51.2 MB, 82.2 s (S7's 909,428 / 50.9 MB / 98 s predate S7b's L0 rig: 311 → 312 cameras).
- S9 doctor client: plain `httpx.Client` on `GetOnlyTransport` (refuses any non-GET before it is sent), not
  `AtlasClient` (its retry backoff waits up to 62 s; a doctor answers in one try, timeout 15 s). Health goes without
  the key; the key is sent only on `GET /operations?pageSize=1` (the E0 read); response text is scrubbed of the key
  and only the upper-case error code (`REGION_NOT_DECLARED`) or 120 chars are shown.
- S9 exit codes: 0 ok, 3 no key (auth skipped, like `export` with a missing tool), 1 everything else (no network,
  health ≠ 200, 401, 403, profile error). Every outcome prints exactly one `next step:`; without a profile it is one
  paid key in `~/.gigasplat/profiles.toml` (`key_env`, the key itself in the environment) and the E0 command
  `python -X utf8 -m gigasplat doctor --profile main`. Paths under the home folder print as `~/…` (no user name).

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
- S4b (about 33 replies): most turns went to the full-scene runtime (73 s per level before the distance-field skip) and
  to diagnosing the uncovered bank tops; one scratch timing script per scene from the start would have saved ~3 turns.
  The estimate snapshot test costs 75 s (three scenes planned once each); a smaller "test" density would need its own
  snapshots, so it was kept.
- S4c (about 45 replies): most turns went to one commit per decision, each with its own snapshot refresh, negative
  control and lane edits (5 tool calls per decision), and to two test expectations corrected after a first run (tomb
  corner cell, a non-zone point that caps G everywhere); doing the test-time commit first kept every refresh at ~12 s.
  Batching edit + snapshot + neg control + commit into one command per decision would save about 10 replies.
- S5a (about 32 replies, lead's eye-height commit included): most turns went to reading the OpenAPI schemas and the S1–S4 signatures (journal, camera, render, exr) and to four first-run test fixes (an addl-false caption model, journal asset hashes, a schema without addl false, float32 depth); one compact schema dump (props, required, addl) into the lane file at S1 would have saved ~3 turns, and the numpy render cost (12 s at 1280×720) should be in the S2 notes.
- S5b (about 27 replies): most turns went to reading the S1–S5a signatures (batching, client, mock, models, journal,
  render: 4 reads) and to test time (first run 32 s for the file: 0.5 s per mock render until the radius cap was scaled,
  then EXR writes and Windows file opens ~25 ms per frame); code and all five negative controls passed on the first
  run after that. A per-module API line in this file and a "test frame cost" note at S5a would have saved ~5 turns.
- S6 (about 30 replies): most turns went to discovering Blender 5.3.1 behaviour (3D-GS point-cloud import, multilayer EXR
  media type and parts, point clouds ignoring a colour attribute in Cycles: 4 probe runs and 3 preview reruns). A
  one-page "Blender 5.x API facts" note (importer output, EXR settings, what Cycles draws) in the spec would have saved
  ~6 turns; the depth code and tests passed on the first run once the probe had answered.
- S7 (about 30 replies): most turns went to reading the S1–S6 APIs before designing the driver (plan pipeline, gen
  base, workdir, cli, chunks, estimate, mock, client: 7 reads) and to the default-run time budget (two full-suite
  runs to separate today's slower CPU from the new tests); code and 6 negative controls passed on the first run except
  one test tolerance (SPZ-quantised quaternions). A per-stage seconds budget for the default run and one "machine
  speed" reference test would have saved the two full runs.
- S7b (about 40 replies): most turns went to the per-item commit + negative-control loop (make_mutants needs the code
  committed first, so each item cost commit, control, lane edit) and to one stray `cat` that hung a command for 120 s;
  the RAD build itself was cheap (86 s cargo in the background). A `neg_control --mutant` mode that applies one
  old/new pair to the working tree would save the commit-before-control step and about 6 replies.
- S8 (about 25 replies): most turns went to finding the mcp 2.4.0 API (FastMCP renamed, in-process `Client`, tool
  errors: 3 reads of the installed SDK) and to running every quickstart command (two background scripts, one fresh
  clone); code and test passed on the first run. Recording the installed SDK's entry points in this file at S1 would
  have saved ~2 reads; one script that runs and logs every doc command is reusable for the S9 report.
- S9 (about 20 replies): most turns went to the closing whole-suite run (a wait loop that got moved to the background
  at 180 s, then a second wait) and to gathering the §12 numbers from 500 lines of this file; code, test and NEG OK
  took 4 replies. A `scripts/suite.sh` that runs default + slow and prints one summary line, and a running totals block
  at the top of this file, would have saved about 5 replies.
