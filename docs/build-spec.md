# Build spec v0.1 — Shramko Gigasplat prototype

Written 2026-12-20 for a one-pass build by one agent session. Read with: `STATUS.md` (where we are),
`docs/decisions.md` (do not reopen), `docs/architecture.md` (why), `docs/detail-presets.md` (defaults),
`docs/research/worldlabs_api_facts.json` + `docs/research/01-worldlabs-api-verified.ru.md` (API truth, dated).

## 0. Ground rules

- **Facts come from data, not memory.** Endpoints, slot rules, resolutions, frame limits, prices and the
  2M-splat assumption are loaded from `gigasplat/data/worldlabs_api.json`, generated from
  `docs/research/worldlabs_api_facts.json` by `tools/build_api_data.py` (keeps `source_url` and `checked`).
  Your training data predates this API (it opened 2026-11-12): never guess a field name; if the facts file
  lacks it, mark it `UNVERIFIED` in code and in `STATUS.md`.
- **Target the Atlas API only** (`https://api.atlas.worldlabs.ai/api/v2`, header `WLT-Api-Key`). The Marble API
  dies 2027-01-08; do not write code for it.
- **No network in tests. No paid calls in this session.** The only live call allowed is `GET /api/v2/health`
  and, if a profile exists, one authenticated free call that lists operations or assets (stage S9).
- **One profile per job, one account.** No code that rotates keys across accounts (ToS 1.10(c)(iv), D11).
- **Resumable stages.** Commit after every finished step and update `STATUS.md` in the same commit.

## 1. What the prototype must do (acceptance demo)

```
gigasplat estimate examples/egypt-canal/hero-boat.yaml          # free: table per level
gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock --budget 0
#  -> work/egypt-canal/hero-boat/master/manifest.json + tiles/*.ply, report.md, journal.jsonl
gigasplat blender preview work/egypt-canal/hero-boat             # .blend with L0 splats, cameras, focus heat map
gigasplat mcp                                                     # MCP server over the same functions
pytest -q                                                         # all green, offline
```

`estimate` prints, per level and total: target GSD range, surface area, cameras, requests, slots, reconstruction
chunks, expected splats, credits and USD (from the price table; unknown prices printed as `?` with the source
note), and which cap binds. `run --backend mock` walks the whole pipeline against the mock server and writes a
real tiled master from synthetic splats.

## 2. Pipeline on Atlas (names exactly as in the facts file)

**L0 — draft world from one image** (`mode: enhance`):
1. Upload the image (`/assets` flow) → `tasks:images2PosedRGBD` → camera + linear depth for the input.
2. `tasks:atlasComposePrompt` once on the input image (+ user text) → `enhancedPrompt`, reused by every later
   request (consistency, fewer tokens).
3. `tasks:atlasGenerate` with the posed input as context and a coverage set of target cameras from the input
   pose (orbit/forward sweep inside the visible volume), depth returned → posed RGBD views.
4. `tasks:posedImages2Splats` (draft or refined, per budget) → L0 SPZ in the same frame as the cameras.

**L1…Ln — detail pyramid** (architecture §5): proxy geometry from the previous level → detail field → camera
plan → generation → `posedImages2Splats` with `regionOfInterest` boxes = the chunk box(es) → merge.
Generation strategy is a plug-in with three implementations, because which one gives the most consistent
close-ups is the first live experiment (E1), not a decision:
- `anchored-batches`: `atlasGenerate` with depth, batches inside the documented with-depth limits, each batch
  anchored on accepted neighbour views as context frames;
- `long-rollout`: one `atlasGenerate` request with many targets (no depth in the same call), depth afterwards
  by the documented route;
- `chisel-depth`: `atlasChisel` with target depth rendered from the previous level (1280×720 only).

**Restyle** (`mode: restyle`): input is an existing PLY/SPZ scan as L0; targets are `atlasChisel` frames with
depth rendered from the scan, a style prompt and an optional style reference image. Scan RGB as context is a
switch (`restyle.send_rgb`, default off): whether it helps or drags the old look back is live experiment E3.

Camera convention: camera-to-world, quaternion XYZW, `coordinateSystem` `rub` (OpenGL) or `rdf` (OpenCV),
pinhole intrinsics in pixels. Write one conversion module and test it with a round trip and with the worked
example from the facts file.

## 3. Package layout and contracts

Python 3.13, `pyproject.toml`, deps kept small (numpy, pyyaml, pydantic, httpx, typer, `mcp` SDK, pytest,
respx or an in-process fake). Layout as in `docs/architecture.md` §9. Contracts between stages:

| Object | Fields (minimum) | Producer → consumer |
|---|---|---|
| `SceneSpec` (YAML) | name, mode, inputs, prompt, preset, field primitives, viewer zone, caps (`max_splats`, `max_credits`), backend, profile | user → all |
| `Splats` | N×(position, scale, rotation, opacity, SH dc [+rest]) numpy arrays, memmap-able | io → geometry, merge |
| `Proxy` | voxel grid (origin, size, occupancy), surface samples (position, normal, area) | geometry → detail, plan |
| `DetailField.eval(points)` | target GSD in metres per pixel | detail → plan, estimate |
| `Camera` | id, c2w 4×4, fx fy cx cy, width, height, level, convention | plan → api, blender |
| `Request` | endpoint, targets, context, prompt ref, seed, expected slots, credit estimate, idempotency key | plan → jobs |
| `Chunk` | id, level, oriented box, frame ids, target splats | plan → recon, merge |
| Journal line | ts, idem_key, endpoint, request_sha256, op_id, state, credits_est, credits_actual, profile | jobs (append-only) |
| `manifest.json` | tiles (file, bbox, level, count, sh_degree, source chunk, sha256), transform, units, licence | merge → export |

Key rules:
- **Normals from splats:** a surface splat is flat, so its smallest-scale axis is the normal; fall back to PCA.
- **GSD maths** (architecture §3) and **splat estimate** `k / GSD²` with `k` in data (default 0.25, calibrate).
- **Visibility** by ray-marching the voxel grid; cameras inside occupied voxels or below a declared water plane are
  rejected.
- **Set cover**: greedy over (surface sample, angle bin) until `min_views` and `overlap` are met; stop at caps,
  trimming the coarsest detail first.
- **Slots**: one function computes slots for any request from the data rules; batching never exceeds them.
- **Chunks**: octree split until expected splats ≤ backend capacity (cloud: the 2M assumption from data);
  frames per chunk ≤ the reconstruction frame limit.
- **Merge**: ownership by chunk core box; coarser splats removed inside finer boxes except a feather margin with
  an opacity ramp; tiles written streaming, never the whole scene in RAM.
- **SPZ ↔ PLY** via an adapter (official spz library if installable, else `@playcanvas/splat-transform` CLI);
  exports to streamed SOG (`splat-transform`) and RAD (Spark `npm run build-lod`) are optional adapters that skip
  with a clear message when the tool is missing.

## 4. Money safety (decision D6)

- `jobs/journal.py`: idempotency key = sha256(endpoint + canonical JSON + input asset hashes). Before submit, an
  existing key means poll/wait, never resubmit. Write the op id with fsync immediately after submit.
- `jobs/budget.py`: estimate before each request; refuse a request that would cross `--budget` (credits) or the
  scene cap; `--budget 0` allows only free calls. Unknown price counts as the highest known price of that kind.
- Profiles in `~/.gigasplat/profiles.toml` (path override `GIGASPLAT_PROFILES`): name, key or key env var,
  default. Keys never printed or logged; journal stores the profile name only.

## 5. Blender bridge (decision D9)

Blender is `U:\tools\blender-5.3.1-windows-x64\blender.exe` on the maintainer's laptop (path from env
`GIGASPLAT_BLENDER`, else `PATH`). Measured: `bpy.ops.wm.ply_import` and `wm.spz_import` exist; a 2M-splat PLY
imports headless in 0.2 s as a `POINTCLOUD` (`position`, `radiance:base`, `scale`, `rotation`). Blender cannot
export splats; we never round-trip splats through it.
- `blender/build_preview.py`: import L0, add planned cameras (named by id and level), colour surface samples by
  target GSD, save `preview.blend` and PNG thumbnails.
- `blender/render_depth.py`: linear depth EXR at the request resolution for given cameras, from the L0 splats if
  Blender's Z pass works on splats, else from a voxel proxy mesh. A pure-numpy point-splat depth renderer
  (`geometry/depth.py`) is the reference and the test oracle.
- Test: synthetic plane at 2.000 m → Blender depth 2.000 ± 0.01 at the centre pixel; skipped when Blender is
  absent, never silently passed.

## 6. MCP (decision D10)

`gigasplat/mcp_server.py` (official `mcp` Python SDK) exposes: `estimate`, `plan`, `run_stage` (with budget),
`status`, `journal_summary`, `preview`. Same functions as the CLI. Repo `.mcp.json` registers it for Claude Code.
`docs/blender.md` explains installing a Blender MCP for live viewing (official Blender Lab MCP first, community
`blender-mcp` second), localhost only, with the warning that it runs model-written Python.

## 7. Tests (offline, each kind with a negative control)

GSD↔distance round trip; field primitives (point, path with per-side tiers, volume, viewer-zone) on known points;
preset parsing and validation errors; normals from splat scales; voxel visibility (wall blocks the view);
set cover meets `min_views` on a box room and a canal mock-up; slot counting equals the data rules and batching
never exceeds them; chunking respects capacity and frame limits; estimate arithmetic equals a hand-computed case;
journal: crash after submit → restart polls, no second submit; budget refuses the crossing request; camera
convention round trip `rub`↔`rdf` and the facts-file example; PLY streaming round trip on 100k synthetic splats;
merge: no splat counted twice, coarse splats gone inside fine boxes, feather ramp monotone; manifest schema;
mock end-to-end run produces tiles whose total count equals the sum of chunk outputs; CLI `estimate` output
snapshot for the three Egypt scenes. Negative control: `scripts/neg_control.sh` (or `.py`) breaks one rule per
kind and shows the test fails.

## 8. Stages (commit + `STATUS.md` line at the end of each)

| Stage | Done when |
|---|---|
| S1 skeleton | package, CLI stub, `build_api_data.py`, data file, profiles, journal, budget; tests green |
| S2 geometry | PLY/SPZ IO, proxy, normals, numpy depth renderer; tests green |
| S3 detail | field, presets YAML, three Egypt scene files, `estimate` table; snapshot test |
| S4 planner | candidates, visibility, set cover, slots, batching, chunks; tests green |
| S5 API + mock | Atlas client (assets, tasks, operations wait/poll), mock server, three generation strategies, e2e mock run |
| S6 Blender | preview and depth scripts, Blender test |
| S7 merge + export | ownership, feather, tiled master, manifest, SOG/RAD adapters |
| S8 MCP + docs | MCP server, `.mcp.json`, `docs/blender.md`, README "Quick start" section only |
| S9 live check | `/health`; with a profile, one free authenticated call; result in `STATUS.md` |

## 9. Out of scope for v0.1

Web UI with clicks on a Spark viewer; local trainer adapter beyond an interface stub; seam blending beyond
the feather ramp; VLM detection of signs; any paid live experiment (E1–E3 are run later by the lead with the
maintainer's credits).

## 10. Report (≤ 20 lines, also appended to `STATUS.md`)

Stages done with commits; test count and negative-control result; what is `UNVERIFIED`; measured numbers
(planner time on the 2M-splat PLY if available locally, estimate for the three Egypt scenes); open issues for
contributors (one line each, two audiences).
