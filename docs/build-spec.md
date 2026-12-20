# Build spec v0.2 — Shramko Gigasplat prototype

v0.2, 2026-12-20, after the clean read (`docs/wip/spec-v01-clean-read.md`; finding IDs in brackets) and the lead's
answers (`docs/wip/spec-v02-lead-decisions.md`). One worker per stage, hand-over through `STATUS.md` (D12).
Read with: `STATUS.md`, `docs/decisions.md` (D1–D24, do not reopen), `docs/research/04-atlas-schemas-and-conventions.md`
and `docs/research/atlas-openapi.json` (API truth). Where `docs/architecture.md` or `docs/detail-presets.md` differ
from this spec, this spec and D18+ win.

## 0. Ground rules

- **Facts come from data.** Endpoints, limits, slot rules, prices and calibration live in `gigasplat/data/worldlabs_api.json`
  (Appendix B), built by `tools/build_api_data.py`. Field names come from `atlas-openapi.json` (copied verbatim to
  `gigasplat/data/atlas-openapi.json`); Appendix C maps every call. Anything in neither is `UNVERIFIED` (Appendix D):
  flagged in data, printed by `estimate`, listed in `STATUS.md`. Never guess a field name.
- **Atlas API only** (`https://api.atlas.worldlabs.ai/api/v2`, header `WLT-Api-Key`; D13). One profile per job, one
  account (D11); no code that rotates keys.
- **No network, no money in tests** (D6, D19) [F3]. `tests/conftest.py` (autouse) monkeypatches `socket.socket` and
  `socket.create_connection` to raise `NetworkBlocked`, and sets `GIGASPLAT_PROFILES` to an empty temp file. The mock is
  `httpx.MockTransport`, in-process [A27]. Live tests carry `@pytest.mark.live`, run only with `GIGASPLAT_LIVE=1` and
  still need `--budget`. The build makes no paid call; the only live calls are the GETs of `gigasplat doctor` (S9).
- **Units** [A1]: code works in world units (= metres × 1/`scale_hint.factor`), seconds and credits. User-facing GSD is
  millimetres per pixel. YAML key suffixes state the unit (`_m`, `_mm`, `_deg`). Only `gigasplat/units.py` converts.
- **Python 3.13** (3.12 if a wheel is missing; S1 records the pin) [D14]. Runtime deps: numpy, pydantic 2, pyyaml,
  httpx, typer, mcp, Pillow, OpenEXR (PyPI wheels; not imageio, whose EXR plugin downloads at run time). Dev: pytest,
  jsonschema. Nothing else [E3].
- **Resumable**: commit after every finished step, `STATUS.md` line in the same commit.

## 1. Acceptance demo

```
gigasplat estimate examples/egypt-canal/hero-boat.yaml               # free; table per level
gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock     # mock budget default 10^9 mock credits
gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock --budget 1   # refused at the first task POST (S10: --budget must be finite and > 0, 0 = exit 2)
gigasplat preview work/egypt-canal/hero-boat                          # preview.blend: L0, cameras, GSD heat map
gigasplat mcp                                                         # stdio MCP server, same commands
python -X utf8 -m pytest -q                                           # green, offline
```

Work tree (root `--work`, default `./work`) [A22, E7, F4]:
```
work/<project>/journal.jsonl          one journal per project (L0 + all scenes)
work/<project>/assets.jsonl           {profile, sha256, assetId} upload cache
work/<project>/L0/<l0_hash>/          input.png, l0.spz, l0.ply, cameras.json, frames/, state.json
work/<project>/<scene>/state.json     scene_hash, l0_hash, profile, backend, levels{l: planned|generating|reconstructing|merged}
work/<project>/<scene>/plan/level_<l>.json, frames/<camera_id>.jpg, depth/<camera_id>.exr, chunks/<chunk_id>.spz
work/<project>/<scene>/master/manifest.json, master/tiles/<chunk_id>.ply, report.md
```
`report.md` sections: Scene, Estimate vs journal, Relaxations, Levels (samples, covered, uncovered), Chunks,
Merge stats, UNVERIFIED used, Licence.

## 2. Pipeline on Atlas (Appendix C has every body)

**L0, a project artifact** (D21) [F4, A14, F5]. `l0_hash = sha256(input bytes + canonical L0 plan + backend + profile)[:16]`; scenes of one
project with the same input reuse it; journal keys make a second payment impossible.
1. Upload the input; `tasks:images2PosedRGBD` with `targetResolution: [1280, 720]` (so intrinsics match the image) →
   input camera, linear depth, `centroidWorld`.
2. `tasks:atlasComposePrompt` once per project (image + scene `prompt`) → `enhancedPrompt`, journaled. Every later
   request sends it as `prompt` with `enhancePrompt: false`.
3. L0 cameras from the input camera c0: yaw 0, 30 … 330° about world +Y through c0 × pitch −15, 0, +15° (36 rotations),
   plus dolly steps c0 + i·0.25·D·forward, i = 1…3, D = median input depth. L0 proxy = input depth unprojected
   (`generate`), the synthetic canal (`synthetic`) or the PLY (`ply`). Keep a rotation if ≥ 25 % of a 32 × 18 probe-ray
   grid hits the proxy within 1 voxel; keep a dolly step if its centre is in free space and closer than the centre-pixel
   depth minus 1 voxel. Batches: kept rotations split evenly into ceil(n/30) requests; dolly cameras dealt round-robin,
   every batch gets ≥ 1 (repeat one if needed) so no batch has a single camera centre (`returnDepth` would be rejected).
   `atlasGenerate`, `returnDepth: true`; context = the posed input; batch ≥ 2 adds ≤ 10 frames of batch 1, nearest by
   view direction.
4. `tasks:posedImages2Splats` on the input + all L0 frames, no ROI, `refine` from `l0.quality` (default draft:
   ≤ 32 frames) → `l0.spz` → `l0.ply`.

**L1…Ln, per level l** (D5): proxy from level l−1 (§4.2) → level targets (§4.3) → candidates, visibility, cover (§4.4)
→ batches per strategy (below) → frames with depth → chunks (§4.5) → one `posedImages2Splats` per chunk with
`regionOfInterest` = chunk ROI, `refine` from `recon.chunk_quality` (default refined) → merge (§5.3). Stop when every
sample meets its target or at `plan.max_levels`.

**Strategies** (D16; default `anchored-batches` until E1) [A16, A25, C5, C6, C16]. Batches: cameras sorted by Morton
code of position (21 bits per axis over the scene AABB), cut consecutively; requests run in that order, one at a time,
so neighbours exist. Accepted frame = every frame of a succeeded operation.

| Strategy | Task | Request size | Depth | Context |
|---|---|---|---|---|
| `anchored-batches` | atlasGenerate, `returnDepth: true` | ≤ 32 targets, ≤ 11 context, size ≠ 720×1280, ≥ 2 centres | in call | posed input + ≤ 10 accepted frames nearest the batch centroid; if fewer, RGB+depth renders of level l−1 at the nearest batch cameras (U10) |
| `long-rollout` | atlasGenerate, `returnDepth: true` | targets + context ≤ `long_rollout_max_views` (128, approximate) | documented automatic depth step (U11). Preflight refuses locally unless context aspect = target aspect and \|cx − W/2\| ≤ 0.05 W, \|cy − H/2\| ≤ 0.05 H. A frame without depth gets our render of level l−1 | posed input + ≤ 8 accepted |
| `chisel-depth` | atlasChisel, `returnDepth: true` | 4·targets + context ≤ 128 → 30 targets + 8 context, 1280×720 only | `MaskedLinearDepthBufferAsset` rendered from level l−1, mask = valid depth; `voxelSize` omitted | ≤ 8 accepted frames as `PosedRGBAsset` |

**Restyle** (`mode: restyle`) [E9]: L0 = `inputs.scan` (PLY/SPZ), never written to the master; strategy forced to
`chisel-depth`; level 1 covers every sample; `prompt` = `restyle.style_prompt` (no compose call), `enhancePrompt: false`;
`styleReferenceImageAsset` = `inputs.style_image` if set; `restyle.send_rgb` (default false) adds RGB renders of the scan
as context (E3 decides).

## 3. Frames and conventions (D18) [C2, C3, C4, A11, A26]

- **World** = Atlas world: right-handed, **Y-up**, world units; `metres = world × scale_hint.factor` (default 1.0, U1).
- **Camera** internally: c2w 4×4 float64, local axes `rub` (looks −Z, up +Y); intrinsics in pixels from `hfov_deg`:
  `fx = fy = W / (2·tan(hfov/2))`, `cx = W/2`, `cy = H/2` [A7].
- **Pose IO** only in `api/convert.py`: c2w ↔ `CoordinateFrame{position, quaternion [x,y,z,w], coordinateSystem}`. We send
  `rub`; an `rdf` pose read back becomes `rub` by `c2w · diag(1, −1, −1, 1)` (the flag names camera axes only).
- **Splats** in memory and master PLY: INRIA float32 `x y z`, `scale_0..2` (log), `rot_0..3` = quaternion **w x y z**
  (normalised), `opacity` (logit), `f_dc_0..2`, `f_rest_*` in INRIA order. Helpers `scale_lin()`, `opacity_lin()`.
  Only `api/` converts XYZW ↔ WXYZ.
- **Depth** = z along the optical axis (VERIFIED), EXR float32 channel `Z`, world units, NaN = no data. Reader: `Z`, else
  the only channel, else error (U12).
- **Blender** (Z-up): `blender/axes.py` `to_blender(x, y, z) = (x, −z, y)` and its inverse, used only in the bridge.
- **SPZ** (D22): own codec `geometry/spz.py` from the public format (github.com/nianticlabs/spz, MIT): read versions
  2 and 3, error on others; write version 2; axes as stored, no flip (U8).

## 4. Detail field and planner maths

### 4.1 Synthetic canal [A2] (`gigasplat/examples/synthetic_canal.py`, Y-up, metres)

| Part | Geometry |
|---|---|
| water | plane y = 0, x 0…200, z −10…10, minus the boat footprint |
| walls | planes z = ±10, x 0…200, y 0…4, facing the canal |
| bank tops | y = 4, x 0…200, z 10…30 and −30…−10, minus tomb footprints |
| boat | box x 20…28, y 0…1, z −3…−1, 5 faces (no bottom) |
| inscription panel | on boat face z = −1: x 23.25…24.75, y 0.45…0.75, own colour |
| tombs | 20 boxes 3 × 2 × 2 m (x × y × z), x centres 10 + 20i (i = 0…9), base y = 4, z centres ±14, 5 faces |
| visible area | **14,020 m²** (3,984 water + 1,600 walls + 7,880 banks + 36 boat + 520 tombs) |
| input camera | position (−5, 3, 0), quaternion [0, −0.70711, 0, 0.70711] `rub` (looks +X), hfov 60°, 1280×720 |

Splats: `density_per_m2` (default 20; tests 2), uniform seeded positions on each face (seed 0), `scale_lin = (σ, σ, σ/10)`,
σ = 1/sqrt(density), local z = face normal, opacity_lin 0.9, colour per part. The three Egypt scene files use these
coordinates; a comment in each says the real Egypt L0 replaces the canal after E1 and primitives are re-placed in the
Blender preview.

### 4.2 Field, proxy, samples (D23) [A4, A5, A6, A9, A18]

- Primitive i: `G_i(x) = clamp(gsd_min_i + 1000·α·dist_m(x, P_i), gsd_min_i, gsd_max_i)` mm; `dist` to a point, a
  polyline or an axis-aligned box (0 inside). Field `G(x) = min(base_gsd_mm, min_i G_i(x))`. No weights, no falloff
  variants. α (rad/px) by `display`: `quest3` 0.00070, `hmd35` 0.00050, `monitor1080` 0.00083, `monitor4k` 0.00041,
  `uniform` 0.
- Path tiers: the foot point of x on the polyline gives arc length s and side: left if `(t × (x − foot))·(0,1,0) > 0`,
  right if < 0, both sides match when 0. The first tier with matching side and `from_m ≤ s < to_m` replaces `gsd_min_i`.
- Voxel `v = clamp(min(0.25, 50·G_min_scene_m), 0.02, 0.25)` m. Occupancy = sorted int64 keys of voxels holding ≥ 1
  splat centre with opacity_lin ≥ 0.1 (sparse; membership by `searchsorted`).
- Samples on a grid of spacing `s = clamp(0.5·(1 − overlap)·G_min_scene_m·W, 0.05, 0.5)` m: centroid of the centres in a
  cell, area = s², normal = mean splat normal in the cell (smallest-scale axis; PCA of centres when the three scales
  are within 10 %), sign towards the nearest L0 camera centre.

Presets, `gigasplat/presets/<name>.yaml` (heights are guidance for placing primitives; scenes hold absolute coordinates):

| Preset | display | gsd_min_mm | gsd_max_mm = base | Primitive | overlap | min_views | side_angle_deg |
|---|---|---|---|---|---|---|---|
| `hero-object` | quest3 | 2 | 50 | point | 0.6 | 3 | 25 |
| `walkthrough` | quest3 | 2 | 100 | path, 1.6 m above ground | 0.6 | 3 | 25 |
| `boat-ride` | quest3 | 2 | 100 | path, 1.0 m above water | 0.6 | 3 | 25 |
| `drone-flight` | quest3 | 10 | 200 | volume, 5–60 m above ground | 0.6 | 3 | 25 |
| `city-overview` | uniform | 100 | 500 | volume, 50–300 m | 0.6 | 3 | 25 |
| `restyle-room` | uniform | 5 | 20 | volume (room), `mode: restyle` | 0.6 | 3 | 25 |

Hand values (test oracle, ±0.001 mm):

| Scene | Point (x, y, z) → G mm | Point → G mm | Point → G mm |
|---|---|---|---|
| hero-boat | (24, 0.6, −1.0) panel → 2.000 | (10, 6, −14) tomb top → 15.897 | (100, 0, 0) → 50.000 (cap) |
| canal-ride | (50, 2, −10) left wall → 9.035 | (150, 2, 10) right wall, tier → 12.035 | (50, 2, 10) right wall → 9.035 |
| drone | (100, 4, 20) bank top → 13.500 | (100, 0, 0) water → 16.300 | |

Field-only splat oracle: drone bank tops 7,880 m² at 13.5 mm, k = 0.25 → 10,809,328 splats (±1 %).

### 4.3 Levels [A3]

View GSD `g_c(x) = 2·|c − x|·tan(hfov/2)/W` (m). Achieved GSD of a level `G_ach(x)` = median g_c over that level's
cameras that see x; a sample no L0 camera sees uses the nearest L0 camera centre without visibility. Level target
`G_l(x) = max(G(x), G_ach_L0(x)/2^l)`. x is in level l ≥ 1 iff `G_ach_L0(x)/2^(l−1) > 1.001·G(x)`.
`n_levels = min(max_levels, max_x ceil(log2(G_ach_L0(x)/G(x))))`. A view counts for x at level l only if
`g_c(x) ≤ 1.25·G_l(x)`.

### 4.4 Candidates, visibility, cover [A8, A18, A19]

- Candidates: thin level-l samples to one per cell of edge `(1 − overlap)·G_l·W` (lowest sample id wins); per kept
  sample, `d = G_l·W/(2·tan(hfov/2))`, 5 directions: n and n tilted ±side_angle about each tangent axis; look at the
  sample, up hint +Y (+Z if |dir·Y| > 0.99). Reject a centre in or within v of an occupied voxel, below
  `water_plane_y_m + 0.1`, inside a `keep_out` box, or outside `plan.camera_y_range_m`.
- Visibility of x from c: projects inside the image with a 2 % border; angle(n, c − x) ≤ 85°; a ray march from
  `x + 1.5·v·n` to c in steps of v/2 meets no occupied voxel; only samples within 1.5·d_max of c are tested.
- Bins: elevation of (c − x) from n in [0, 30), [30, 60), [60, 85]°; azimuth 8 × 45° in the tangent plane from
  `t0 = normalise(Y − (Y·n)n)` (X if |n·Y| > 0.99). Covered = ≥ `min_views` counting views spread over ≥ 2 bins.
- Greedy: score = Σ over samples (+1 per new counting view while views < min_views, +1 per new bin while bins < 2);
  ties → smaller distance to the nearest primitive, then lower candidate id. Stop when all coverable samples are
  covered or the best score is 0; uncovered samples go to the report.

### 4.5 Chunks, caps, estimate [A10, A12, A15, C8, E5, E8]

- Per level, an octree over the level's samples (AABB grown by margin m). Cell estimate `E = Σ k·area/G_l²` (metres).
  Split while `E > 0.8·roi_share·splats_per_run` (defaults 0.5 × 2,000,000, U5) or frames > recon frame limit
  (refined 512, draft 32); minimum cell edge 4·m. Leaf = chunk `box`; `core_box` = box shrunk by
  `m = max(0.25, 2·v)`. Frames = level cameras that see ≥ 1 sample of the cell (frames may feed several chunks).
  ROI = axis-aligned AABB of the box and its frames' camera centres, identity quaternion, one box per request (U7).
- Caps: tier `t(x) = floor(log2(G(x)/G_min_scene))`. While the estimate exceeds `caps.max_splats` or `caps.max_credits`,
  multiply G by 2 for the samples of the highest tier that still has level work and replan; at most 20 rounds, then
  refuse. Every round (tier, samples, binding cap) goes to `estimate` and `report.md`.
- `estimate` columns: level · samples · area m² · target GSD mm min–max · cameras · requests · slots · chunks ·
  splats (k-estimate) · cloud ceiling (chunks × splats_per_run) · credits · USD (credits/1000) · binding cap. Unknown
  prices print `≥` and their source note; `--strategy all` prints one block per strategy; a `generate` scene without
  L0 prints the L0 block and "levels need L0". QA in v0.2 = splat count vs estimate only [B10].

## 5. Contracts

| Object | Module | Fields | Producer → consumer |
|---|---|---|---|
| `SceneSpec` | `scene.py` | Appendix A | YAML → all |
| `Splats` | `geometry/splats.py` | float32: pos N×3, log scale N×3, quat wxyz N×4, logit opacity N, f_dc N×3, f_rest N×K; `sh_degree`; memmap-able | IO → proxy, merge |
| `Proxy` | `geometry/proxy.py` | v, origin, occupied keys; samples: pos N×3, normal N×3, area N, id | proxy → plan |
| `DetailField` | `detail/field.py` | `eval(points_world) → gsd_mm` (N) | detail → plan, estimate |
| `Camera` | `geometry/camera.py` | id `L{l}-{n:05d}`, level, c2w 4×4 (`rub`), fx fy cx cy, width, height | plan → api, render, blender |
| `RenderedFrame` [E1] | `geometry/render.py`, `blender/` | camera_id, rgb_path (PNG), depth_path (EXR `Z`), source numpy\|blender\|atlas | render → gen, api |
| `Box` [E5] | `plan/chunks.py` | center[3], rotation_xyzw[4], half_extents[3]; `to_roi()` → `OrientedBoundingBox` | chunks → api |
| `Chunk` | `plan/chunks.py` | id `L{l}-C{n:04d}`, level, box, core_box, margin, frame_ids, expected_splats, roi | plan → recon, merge |
| `Request` [E6] | `plan/batching.py` | id, task, level, body (Appendix C model), targets [{camera_id, depth_ref?, image_ref?, mask_ref?}], context [frame ids], slots, credits_est, price_known, idem_key | gen → jobs |
| `LocalAsset` | `api/assets.py` | path, sha256, content_type; assetId cached per profile in `assets.jsonl` | api |
| Journal line | `jobs/journal.py` | ts, project, scene, level, request_id, idem_key, task, request_sha256, state, op_id, credits_est, price_known, credits_actual (null [C10]), profile, backend, error_code | jobs → budget, ledger |
| `manifest.json` [A21, F10] | `merge/manifest.py` | schema_version 1, scene, project, frame `atlas-yup`, transform 4×4 (internal → export, identity; `--frame blender` = Z-up), units `world`, metres_per_unit, scale_unverified, tiles [{file, chunk_id, level, bbox_min, bbox_max, count, sh_degree, sha256}], licence {code `MIT`, outputs: mock = "synthetic test data", free tier = "World Labs ToS 2.3(a): World Labs owns outputs, non-commercial", paid = "ToS 2.3(b): outputs owned by the customer"} | merge → export |

### 5.1 Mock server (S5a) [A27, A28, C1, E2]

`api/mock.py`: `httpx.MockTransport` with in-memory assets and operations. Every JSON body is validated with
`jsonschema` (Draft 2020-12) against its `#/components/schemas/<Name>` in `gigasplat/data/atlas-openapi.json`
(`additionalProperties: false` catches typos) → 422 on mismatch. Behaviour: `images2PosedRGBD` returns the synthetic
input camera and a numpy depth render; `atlasComposePrompt` returns `enhancedPrompt = "mock:<sha8 of body>"`;
`atlasGenerate`/`atlasChisel` return numpy RGB (JPEG) and depth (EXR when `returnDepth`) renders of the canal at the
target cameras; `posedImages2Splats` returns SPZ from our writer, `mock.splats_per_run` splats (default 200,000; tests
≤ 100,000) sampled from the canal inside the ROI (whole scene without ROI), under `refinedSplats["<count>"]` or
`draftSplat`. Operations finish after `mock.polls_until_done` (default 1) polls. Injectable errors per task (402, 422,
429 + `Retry-After`, 500). Same `Idempotency-Key` → same operation; POST counts per key are exposed to tests. Upload
URLs `https://mock.invalid/upload/<id>` are served by the same transport.

### 5.2 Atlas client (S5a) [C1, C12]

`api/models.py`: pydantic models named exactly as the OpenAPI schemas of Appendix C, camelCase fields,
`extra="forbid"`. `test_openapi_names.py` asserts per model: name exists in `components.schemas`, every field is a
schema property, every schema `required` field is a model field. Assets are always sent as `TaskAsset{assetId}`.
Downloads: `TaskAsset.url`, else `POST /assets/{id}:createReadUrl` → `readUrl`. Waiting: loop
`POST /operations/{id}:wait` `{timeoutSecs: 30}` until `done`; success = `done` and `error` null. One task in flight per
profile.

### 5.3 Merge (S7) [A12, B2, E9]

L0 is chunk `L0-C0000` with box = scene AABB (absent in restyle). A splat of chunk C is kept only if its centre is in
`C.box`. A kept splat of level l inside the `core_box` of any chunk of a finer level is removed; inside that chunk's
margin its `opacity_lin` is multiplied by `min over such chunks of (distance outside core / m)` (0 at the core edge,
1 at the box edge); weight 0 = removed. Tiles are written per chunk, streaming, never the whole scene in RAM; finer
chunks are known only as a list of boxes. Stats per chunk: input, kept, removed, ramped; `Σ tiles = Σ inputs − removed`.

## 6. Money safety (D6, D19, D20, D24)

| Backend | Selected by | Budget | Prices |
|---|---|---|---|
| `mock` | default; YAML `backend: mock` | default 10^9 mock credits; `--budget` overrides | `mock_prices` (copy of `prices`, unit `mock_credit`) |
| `local` | YAML `backend: local` | n/a | stub: raises "local backend not built" |
| `atlas` | only CLI `--backend atlas --profile <name> --budget <credits>`; a missing flag = exit 2 | none by default | `prices` + unknown rule |

YAML `backend: atlas` is a validation error; MCP `run` refuses `atlas` [B1, F1, F2].

- **Budget** [B5, C9]: before every task POST, `credits_est`; refuse (journal `refused`) if `spent + est > budget`
  (S10, review M2: `--budget` caps the project's journal spend of this backend and profile over every run; `status`
  shows spent / budget) or `spent_scene + est > caps.max_credits`. Free: health, assets, operations (data `free`). Known: posedImages2Splats
  refined 5,000 / draft 500; atlasGenerate without depth `40 + 8·(targets − 1)` (low-medium). Unknown (atlasGenerate
  with `returnDepth`, atlasChisel, images2PosedRGBD, atlasComposePrompt): `40 × slots`, 40 = highest known generation
  price per view; printed `≥`. Slots: atlasChisel per docs (4 per target with depth or image, 1 camera-only, 1 per
  context); atlasGenerate `targets + context` (U4); images2PosedRGBD and compose = frames. `spent_*` sums `credits_est`
  of lines in submitting, submitted, succeeded and failed.
- **Journal** [A13, C11, F6, F9]: `work/<project>/journal.jsonl`, append + flush + fsync per line.
  `idem_key = sha256(backend + "\n" + profile + "\n" + task + "\n" + canonical(body))` hex (64 chars; backend
  and profile name since S10, review B1: mock work never satisfies a paid run), canonical = `json.dumps(sort_keys=True,
  separators=(",", ":"), ensure_ascii=False)` after replacing every `assetId` value with `sha256:<file hash>`. States:
  planned → **submitting (fsynced before the POST)** → submitted (op_id, fsynced after 201) → succeeded | failed;
  refused; needs_check (S10: a 4xx answer to a re-POST, charge unknown, counted as spent, never resent by any flag);
  expired (S10: a wait got 404/410, charge unknown, counted, the run stops, never resent).
  Header `Idempotency-Key: <idem_key>`. Resume, by the last state per logical step (S10, review M1: step =
  `L0@<l0_hash>` or `<scene>@<scene_hash>` + level + request id, backend, profile; a submitting, submitted or
  succeeded step is frozen and never POSTed again, even when its body would now differ: "frozen: body changed, not
  resent"): succeeded → reuse outputs;
  submitted → wait (a run first waits on every submitted operation of its backend and profile, before any budget
  check, S10); submitting → re-POST with the same key (a budget refusal keeps the line at submitting, counted); failed → only with `run --retry-failed`, new key
  `sha256(idem_key + ":" + attempt)` and a new budget check. Errors: 402 → failed, stop the run; 422 → failed, no retry;
  429 → wait `Retry-After` (default 10 s), same key, ≤ 5 tries; 5xx/timeout → same key, backoff 2, 4, 8, 16, 32 s.
- **Ledger** [B4]: `gigasplat journal [--profile p] [--work dir]` scans `work/**/journal.jsonl` and sums `credits_est`
  by profile, task and state.
- **Profiles** [E10]: `~/.gigasplat/profiles.toml` (override `GIGASPLAT_PROFILES`): `[profiles.<name>]` with
  `key_env = "VAR"` or `key = "..."`, `access_tier = "free"|"paid"`, `default = true|false`. Keys never printed, logged
  or journaled (masked `repr`). `state.json` binds the profile; resume with another one is refused.

## 7. Blender bridge (D9) [D7, A23, A24, C3]

- Blender = `GIGASPLAT_BLENDER`, else `PATH`; on the maintainer's laptop `U:\tools\blender-5.3.1-windows-x64\blender.exe`.
  Scripts run as `blender -b --python <script> -- <args.json>`; splats import with `wm.ply_import` (measured).
- `build_preview.py`: L0 PLY, cameras named by id in one collection per level, samples as points coloured by
  log10 gsd_mm (viridis); saves `preview.blend` and `thumbs/*.png`.
- `render_depth.py`: `depth/<camera_id>.exr`, channel `Z`, float32 z-depth, world units, from the splats if the Z pass
  returns values, else from a mesh of the occupied voxels (the log says which, U15); `--rgb` writes `rgb/<id>.png`
  (EEVEE). Both RGB and depth renders become `RenderedFrame`s [E1].
- Numpy oracle `geometry/render.py`: z-buffer of projected discs of radius `3·max(scale_lin)`, colour
  `clip(0.5 + 0.28209479·f_dc, 0, 1)`.
- Test: plane tilted 30° at 2.000 m: centre pixel and pixel (100, 100) equal the analytic z within 0.01 m and match the
  numpy oracle. It skips with a printed reason only when no Blender is found; S6 done on the laptop needs it to run,
  elsewhere `STATUS.md` records "not verified: no Blender on <host>".

## 8. CLI and MCP (D10) [B3, D6, D11, F8]

| Command | Arguments | MCP tool |
|---|---|---|
| `estimate` | `<scene.yaml> [--strategy s\|all] [--field-only] [--json]` | yes |
| `plan` | `<scene.yaml> [--level l]` → `plan/level_<l>.json` | yes |
| `run` | `<scene.yaml> [--backend mock\|local\|atlas] [--profile p] [--budget n] [--strategy s] [--until L0\|L<n>] [--retry-failed] [--accept-unknown-prices]` (atlas: needed when a planned task has no published price, S10 M3) | yes, mock/local only |
| `status` | `<workdir>` | yes |
| `journal` | `[--profile p] [--work dir]` | yes |
| `preview` | `<workdir>` | yes |
| `depth` | `<workdir> --level l [--engine numpy\|blender] [--rgb]` | yes |
| `export` | `<workdir> --to spz\|sog\|rad [--frame atlas\|blender]` | yes |
| `doctor` | `[--profile p]`: GET `/health`, then with a profile GET `/operations?pageSize=1`; its client refuses any non-GET | no |
| `mcp` | stdio server | no |

`gigasplat/mcp_server.py` (official `mcp` SDK) wraps the same functions; `.mcp.json` registers `gigasplat mcp`.
`docs/blender.md`: Blender MCP for live viewing, localhost only, warns it runs model-written Python; official Blender
Lab MCP (`lab.blender.org/mcp-server`, page 403 during research: UNVERIFIED, U16) first, `ahujasid/mcp-for-blender`
(GPL-3.0) second. Exports: SOG via `splat-transform`, RAD via Spark `build-lod`; never auto-installed, skip with a
message when absent [F7].

## 9. Tests and negative controls [D8, D9, D13]

Every stage names its test files and, per test kind, a **mutant**: a one-line wrong variant the test must catch.
Procedure: `git switch -c neg/<stage>`, apply the mutant, commit, `git switch -`; then
`python -X utf8 scripts/neg_control.py --repo . --ref neg/<stage> --files <file> -- python -X utf8 -m pytest -q <test file>`
must print `NEG OK`; delete the branch (never pushed); the stage's `STATUS.md` line lists `NEG OK <kind>` per mutant.
Snapshots are never the only check: each scene also asserts a hand value (§4.2).

## 10. Stages (one worker each; commit + `STATUS.md` line at the end) [D1–D5, D7, D10, D12]

Done = `cd C:/dev/shramko-gigasplat && python -X utf8 -m pytest -q <files>` plus the extra command, green. Tests column:
`test_x`: what it checks ⇒ the mutant for the negative control (§9).

| Stage | Files | Tests | Done (files; extra command) |
|---|---|---|---|
| **S1 skeleton** | `pyproject.toml`; `gigasplat/{__init__,__main__,cli,units}.py` (every command stubbed: exit 2 "built in Sx"); `tools/build_api_data.py`; `gigasplat/data/{worldlabs_api.json,atlas-openapi.json}`; `gigasplat/jobs/{profiles,journal,budget,prices}.py`; `tests/conftest.py`; `scripts/neg_control.py` (copy of `~/.claude/skills/limit-safe-work/scripts/neg_control.py`, MIT header) | `test_units`: mm↔m with factor ⇒ drop the factor. `test_build_api_data`: every table row; unmapped → `unverified` ⇒ parse "40 + 8" as 48. `test_profiles`: key absent from repr and logs ⇒ raw key in repr. `test_journal`: key stable under dict order; after a crash at `submitting` the same key is re-POSTed; `submitted` → wait, no POST ⇒ new key on resume. `test_budget`: crossing request refused; `--budget 0` refuses the first task; unknown = 40 × slots ⇒ unknown priced 0. `test_guards`: socket blocked, profiles empty ⇒ conftest without the socket patch | `tests/test_{units,build_api_data,profiles,journal,budget,guards}.py`; `python -X utf8 -m gigasplat --help` |
| **S2 geometry** | `gigasplat/geometry/{splats,ply,spz,camera,proxy,normals,render,exr}.py`; `gigasplat/examples/synthetic_canal.py` | `test_ply`: 100k streamed round trip read in 10k blocks ⇒ write quaternion xyzw. `test_spz`: round trip within quantisation, `splat-transform` cross-check skips with reason ⇒ drop one position byte. `test_canal`: area 14,020 m² ±1 %, nothing below y = 0 ⇒ wall height 5. `test_normals`: flat splat → smallest axis, isotropic → PCA ⇒ largest axis. `test_proxy`: sample area sum = canal area ±1 % ⇒ area = v². `test_render`: tilted plane, off-centre z-depth ±1 %, red plane RGB ⇒ ray distance instead of z | `tests/test_{ply,spz,canal,normals,proxy,render}.py` |
| **S3 detail + scene** | `gigasplat/detail/{field,presets}.py`; `gigasplat/presets/*.yaml` (6); `gigasplat/scene.py`; `examples/egypt-canal/{hero-boat,canal-ride,drone}.yaml`; `estimate --field-only` (per tier: area, GSD, k-estimate splats) | `test_field`: §4.2 hand values and the bank-top splat oracle ⇒ combine by max; tier side flipped. `test_scene`: `backend: atlas` and unknown keys rejected, deep merge, lists replaced ⇒ no backend validator. `test_presets`: 6 files load with every key ⇒ default `display` when missing | `tests/test_{field,scene,presets}.py`; `python -X utf8 -m gigasplat estimate examples/egypt-canal/drone.yaml --field-only` |
| **S4a planner core** | `gigasplat/plan/{gsd,l0,levels,candidates,visibility,cover}.py` | `test_gsd`: d ↔ GSD round trip ⇒ tan without /2. `test_l0`: 36 + 3 candidates, batches ≤ 32 with ≥ 2 centres ⇒ no dolly in batch 2. `test_levels`: §4.3 on a two-sample case ⇒ 2^l for 2^(l−1). `test_visibility`: a wall blocks ⇒ ignore occupancy. `test_cover`: box room and canal at density 2, every coverable sample ≥ min_views in ≥ 2 bins ⇒ stop at 1 view | `tests/test_{gsd,l0,levels,visibility,cover}.py` |
| **S4b slots, chunks, estimate** | `gigasplat/plan/{slots,batching,chunks,relax,estimate}.py`; commands `estimate`, `plan` | `test_slots`: chisel 32 depth targets = 128, generate flagged UNVERIFIED ⇒ 3 per target. `test_batching`: no strategy limit exceeded ⇒ limit 33. `test_chunks`: split at 0.8 × roi_share × cap, frame limits, shared frames, core = box − m ⇒ ignore roi_share. `test_relax`: coarsest tier first, listed in the report ⇒ relax finest. `test_estimate`: 1 refined chunk = 5,000; generate 10 targets no depth = 112; 32 targets + 1 context with depth = ≥ 1,320; snapshot of the 3 scenes ⇒ USD = credits/1250 | `tests/test_{slots,batching,chunks,relax,estimate}.py`; `python -X utf8 -m gigasplat estimate examples/egypt-canal/hero-boat.yaml` |
| **S5a client + mock** | `gigasplat/api/{models,convert,assets,client,mock}.py` | `test_openapi_names`: Appendix C models vs schemas ⇒ rename `extrinsics` to `pose`. `test_convert`: doc 30° right turn = [0, −0.2588, 0, 0.9659] ±1e-4; doc RDF camera [0, 1.6, 4], q [0,0,0,1] → `rub` q ±[1,0,0,0], same position; random round trip ⇒ wxyz order. `test_client`: upload flow, `Idempotency-Key` sent, wait loop, 402 stops, 429 same key, 422 no retry ⇒ drop the header. `test_mock`: unknown field → 422 ⇒ skip validation | `tests/test_{openapi_names,convert,client,mock}.py` |
| **S5b strategies** | `gigasplat/gen/{base,anchored,rollout,chisel,restyle}.py` | `test_strategies` on the mock: every request within limits ⇒ chisel 31 targets; `enhancePrompt` false everywhere and compose POSTed once per project ⇒ true; anchored context holds accepted neighbours ⇒ input only; rollout preflight refuses an off-centre principal point ⇒ skip preflight; restyle without `send_rgb` has no context ⇒ always send | `tests/test_strategies.py` |
| **S6 Blender** | `gigasplat/blender/{run,axes,build_preview,render_depth}.py`; commands `preview`, `depth` | `test_axes`: round trip, +Y → +Z ⇒ `(x, z, y)`. `test_blender`: §7 ⇒ plane without the tilt | `tests/test_{axes,blender}.py -rs` (on the laptop: passed, not skipped) |
| **S7 merge, master, driver** | `gigasplat/merge/{ownership,master,manifest}.py`; `gigasplat/export/{spz,sog,rad}.py`; `gigasplat/pipeline.py` (level loop, `state.json`, `report.md`); commands `run`, `status`, `journal`, `export` | `test_merge`: Σ tiles = Σ inputs − removed, no splat outside every chunk box, no duplicate row, ramp monotone ⇒ keep coarse splats in the core. `test_manifest`: schema, sha256, licence by tier ⇒ MIT for outputs. `test_pipeline_mock`: hero-boat at density 2 writes tiles, report, journal; second `run` makes 0 POSTs; `--budget 0` refused at the first task; two scenes share one L0 POST set ⇒ scene name in the L0 key. `test_export`: skips without tools | `tests/test_{merge,manifest,pipeline_mock,export}.py`; `python -X utf8 -m gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock` |
| **S8 MCP + docs** | `gigasplat/mcp_server.py`; `.mcp.json`; `docs/blender.md`; `docs/quickstart.md` | `test_mcp`: in-process server, tool list = §8, one `estimate` call, `run` with `atlas` refused ⇒ accept atlas | `tests/test_mcp.py` |
| **S9 live check** | command `doctor` | `test_doctor` (mock): non-GET refused ⇒ allow POST | `tests/test_doctor.py`; then `python -X utf8 -m gigasplat doctor` once; outcome in `STATUS.md`: ok / no network / 401 / 403 REGION_NOT_DECLARED |

## 11. Out of scope for v0.2

Web UI; local trainer beyond the stub; seam blending beyond the feather; QA metrics beyond splat count vs estimate (no
PSNR/LPIPS, no torch); VLM detection of signs; glTF export; any paid live experiment (E0–E3 run later by the lead).

## 12. Report (≤ 20 lines, also appended to `STATUS.md`)

Stages done with commits; test count and `NEG OK` list; `UNVERIFIED` items touched; measured numbers (estimate of the
three Egypt scenes; planner time on `GIGASPLAT_SAMPLE_PLY` if set); open issues for contributors, one line each.

## Appendix A. SceneSpec (`gigasplat/scene.py`, pydantic 2, `extra="forbid"`) [A20, A17, C4]

Load: preset YAML, then the scene YAML on top (dicts deep-merged, lists replaced), then validate. Primitive
`gsd_min_mm`/`gsd_max_mm` default to the preset's.

| Key | Type | Unit | Default | Validation |
|---|---|---|---|---|
| `schema_version` | int | — | 1 | == 1 |
| `name`, `project` | str | — | required | `^[a-z0-9-]{1,64}$` |
| `mode` | `enhance`\|`restyle` | — | enhance | restyle needs `inputs.scan` |
| `inputs.image`, `.scan`, `.style_image` | path\|null each | — | null | image required when `l0.source = generate`; scan `.ply`/`.spz`; style PNG/JPEG |
| `prompt` | str | — | "" | ≤ 4,000 chars |
| `preset` | str | — | required | file in `gigasplat/presets/` |
| `l0.source`, `l0.ply`, `l0.quality` | `generate`\|`synthetic`\|`ply`, path\|null, `draft`\|`refined` | — | generate, null, draft | `ply` needs an existing `l0.ply` |
| `scale_hint.factor` | float | m per world unit | 1.0 (U1) | > 0; exclusive with `points` |
| `scale_hint.points`, `.length_m` | [[3 floats], [3 floats]], float | world, m | null | distinct points, length > 0 |
| `display` | enum §4.2 | — | preset | |
| `detail.base_gsd_mm` | float | mm/px | preset `gsd_max_mm` | ≥ every primitive `gsd_min_mm` |
| `detail.primitives[]` | point\|path\|volume (field `kind`) | — | [] | names unique |
| point | `name`, `at_m` [3], `gsd_min_mm`, `gsd_max_mm` | world, mm | preset | min ≤ max, > 0 |
| path | `name`, `points_m` [[3]…], `gsd_min_mm`, `gsd_max_mm`, `tiers[]` | world, mm | — | ≥ 2 points |
| tier | `side` left\|right\|both, `from_m`, `to_m`, `gsd_min_mm` | m arc length, mm | — | 0 ≤ from < to |
| volume | `name`, `box_min_m` [3], `box_max_m` [3], `gsd_min_mm`, `gsd_max_mm` | world, mm | preset | min < max per axis |
| `water_plane_y_m` | float\|null | world | null | |
| `keep_out[]` | {`box_min_m`, `box_max_m`} | world | [] | min < max |
| `camera.hfov_deg`, `.width`, `.height` | float, int, int | deg, px | 60, data default 1280 × 720 | 40–90; size in data `limits.resolutions` |
| `plan.overlap`, `.min_views`, `.side_angle_deg`, `.max_levels` | float, int, float (deg), int | — | preset (0.6, 3, 25), 6 | 0.1–0.9, 1–8, 0–45, 1–8 |
| `plan.camera_y_range_m` | [float, float]\|null | world | null | min < max |
| `caps.max_splats`, `caps.max_credits` | int\|null | splats, credits | null | > 0 |
| `strategy` | `anchored-batches`\|`long-rollout`\|`chisel-depth` | — | anchored-batches | restyle forces chisel |
| `recon.chunk_quality` | `draft`\|`refined` | — | refined | |
| `restyle.send_rgb`, `restyle.style_prompt` | bool, str | — | false, "" | style prompt required in restyle |
| `backend` | `mock`\|`local` | — | mock | `atlas` → error "use --backend atlas on the CLI" |
| `seed` | int | — | 42 | ≥ 0 |
| `mock.splats_per_run`, `mock.polls_until_done`, `mock.density_per_m2` | int, int, float | — | 200000, 1, 20 | > 0 |

Egypt files (`project: egypt-canal`, `l0.source: synthetic`, `water_plane_y_m: 0`): `hero-boat` = `hero-object`,
point `inscription` at (24, 0.6, −1.0); `canal-ride` = `boat-ride`, path `centre-line` (0, 1, 0)→(200, 1, 0), tier
`{side: right, from_m: 100, to_m: 200, gsd_min_mm: 5}`; `drone` = `drone-flight`, volume `flight` (0, 9, −30)…(200, 64, 30).

## Appendix B. Data file `gigasplat/data/worldlabs_api.json` [E4, B9, C15]

```
{ "schema_version": 1, "checked": "YYYY-MM-DD", "source": ["docs/research/worldlabs_api_facts.json", "docs/research/atlas-openapi.json"],
  "base_url": str, "auth_header": "WLT-Api-Key", "credits_per_usd": 1000,
  "endpoints": { "<task>": {"method": "GET|POST|PUT", "path": "/tasks:atlasGenerate", "request_schema": str|null, "response_schema": str|null} },
  "free": ["health", "assets.*", "operations.*"],
  "limits": { "resolutions": [[1280,720],[720,1280],[960,720],[528,704]], "default_resolution": [1280,720], "chisel_resolution": [1280,720],
              "generate_depth_max_context": 11, "generate_depth_max_targets": 32, "generate_depth_forbidden_resolution": [720,1280],
              "generate_targets_8_context_approx": 1500, "long_rollout_max_views": 128, "chisel_max_slots": 128,
              "recon_frames_refined": [2,512], "recon_frames_draft": [2,32], "roi_max_boxes": 16, "splats_per_run": 2000000,
              "images2posed_frames": [1,64], "compose_frames": [1,32], "wait_timeout_s": 30, "idempotency_key_max": 128 },
  "slots": { "atlasChisel": {"target_with_depth_or_image": 4, "target_camera_only": 1, "context": 1, "max": 128},
             "atlasGenerate": {"formula": "targets+context", "unverified": true},
             "images2PosedRGBD": {"per_frame": 1, "unverified": true}, "atlasComposePrompt": {"per_frame": 1, "unverified": true} },
  "prices": { "<task>[.<variant>]": {"credits": number|null, "credits_first": number?, "credits_each_next": number?,
              "unit": "run|request|slot", "known": bool, "confidence": "high|low-medium|none", "source": url} },
  "unknown_price_rule": {"credits_per_slot": 40, "basis": "atlasGenerate first frame, highest known generation price per view"},
  "mock_prices": { same keys as "prices", "unit": "mock_credit" },
  "calibration": {"k_splats_per_px2": 0.25, "roi_share": 0.5, "source": "product default"},
  "sources": { "<dotted key>": {"url": str, "checked": "YYYY-MM-DD", "inherited": bool} },
  "unverified": [ {"id": "U1", "what": str, "experiment": "E1"} ] }
```
Price keys: `posedImages2Splats.refined` (5000, run, known), `posedImages2Splats.draft` (500, run, known),
`atlasGenerate` (first 40, each next 8, request, known, low-medium), `atlasGenerate.returnDepth`, `atlasChisel`,
`images2PosedRGBD`, `atlasComposePrompt` (null, unknown). `build_api_data.py` holds one explicit table: facts path →
data key → parser → expected value, each row with a test case; free text never becomes a number otherwise; an entry
without its own `source_url`/`checked` inherits the nearest parent's with `inherited: true`; `calibration` comes from
the builder's `PRODUCT_DEFAULTS` constant. The output is committed; tests read only the data file.

## Appendix C. Our calls → Atlas OpenAPI schemas [C1]

| Our call | Request schema (fields we set) | Response schema (fields we read) |
|---|---|---|
| health | `GET /health` | status 200 |
| create asset | `CreateAssetRequest{asset: AssetCreate{displayName}}` | `CreateAssetResponse{id, state}` |
| upload URL | `CreateUploadUrlRequest{contentType, contentLength}` | `CreateUploadUrlResponse{uploadUrl, method, headers, expiresAt}`; PUT bytes with `headers`, no `WLT-Api-Key` |
| complete upload | `CompleteUploadRequest{width, height}` | `Asset{id, state = READY}` |
| read URL | `POST /assets/{id}:createReadUrl` | `CreateReadUrlResponse{readUrl, expiresAt}` |
| images2PosedRGBD | `Images2PosedRGBDRequest{frames: [FrameRGBAsset{imageAsset}], targetResolution: [1280,720], canonicalizeToFirstFrame: false, refinePoses: false}` | `Images2PosedRGBDResponse{frames: [Images2PosedRGBDPerImageResult{imageAsset, camera, depth: LinearDepthBufferAsset{depthAsset, confidenceAsset}, centroidWorld}]}` |
| atlasComposePrompt | `AtlasComposePromptRequest{frames: [AtlasComposePromptImageInput{imageAsset}], prompt, seed}` | `AtlasComposePromptResponse{enhancedPrompt}` |
| atlasGenerate | `AtlasGenerateRequest{contextFrames: [PosedRGBDAsset{imageAsset, camera, depth: LinearDepthBufferAsset}], targetCameras: [PinholeCamera], prompt, enhancePrompt: false, returnDepth: true, modelParameters: AtlasGenerateModelParameters{seed}}` | `AtlasGenerateResponse{frames: [PosedRGBAsset{imageAsset, camera, depth}], promptUsed}` |
| atlasChisel | `AtlasChiselRequest{targetFrames: [AtlasChiselTargetFrameAsset{camera, depth: MaskedLinearDepthBufferAsset{depthAsset, maskAsset}}], prompt, enhancePrompt: false, contextFrames: [PosedRGBAsset], styleReferenceImageAsset, returnDepth: true, modelParameters: AtlasChiselModelParameters{seed}}` | `AtlasChiselResponse{frames, promptUsed}` |
| posedImages2Splats | `PosedImages2SplatsRequest{posedFrames: [PosedRGBDAsset], refine, regionOfInterest: OrientedBoundingBox{frame: CoordinateFrame, halfExtents}, prompt, enhancePrompt: false}` | `PosedImages2SplatsResponse{refinedSplats{"<count>": TaskAsset}, draftSplat}` |
| operation | `GET /operations/{id}`; `POST …:wait` `WaitOperationRequest{timeoutSecs: 30}` | `Operation{id, done, error: OperationError{code, message}, response}` |
| doctor list | `GET /operations?pageSize=1` | `ListedOperationsResponse{operations}` |

Shared: `TaskAsset{assetId}`; `PinholeCamera{extrinsics: CoordinateFrame{position, quaternion, coordinateSystem}, intrinsics:
PinholeCameraIntrinsics{fx, fy, cx, cy, width, height}}`. `refine` is in the schema as a hidden field (`x-wlt-docs-hidden`,
"billed as a draft" when false) [C7]. All request schemas have `additionalProperties: false` except `AtlasGenerateRequest`.

## Appendix D. UNVERIFIED items and the experiment that checks each

| ID | Item | Default in code | Checked by |
|---|---|---|---|
| U1 | images2PosedRGBD output is metric | `scale_hint.factor` 1.0 | E1: boat length in L0 vs known |
| U2 | API prices of atlasGenerate with depth, atlasChisel, images2PosedRGBD, atlasComposePrompt; `enhancePrompt: false` bills nothing extra | 40 × slots, `≥`; 0 | E0 rate card in the platform; E1 balance before/after each call |
| U3 | atlasGenerate press price 40 + 8 | known, low-medium | E1 balance delta |
| U4 | atlasGenerate slot formula | targets + context | E1: 32 + 11 request accepted, balance |
| U5 | `roi_share` and whether ROI densifies the box | 0.5 | E2: splats inside the box vs total |
| U6 | k splats per px² | 0.25 | E2 |
| U7 | ROI `halfExtents` in metres vs world units when factor ≠ 1 | world units | E2 |
| U8 | Atlas SPZ axes and version vs the camera frame | as stored, read v2–v3 | E1: project L0 centres into the input camera, compare with returned depth |
| U9 | Refined output splat count (~2M) | 2,000,000 | E2 |
| U10 | Renders of the previous level accepted and useful as context | used when < 10 accepted | E1, E3 |
| U11 | long-rollout: automatic depth step returns depth beyond 32 targets; `long_rollout_max_views` 128 holds | fallback render; 128 | E1 |
| U12 | EXR channel name of Atlas depth | `Z`, else only channel | E1 first download |
| U13 | GET `/operations` and `/assets` are free | free | E0 balance before/after |
| U14 | Idempotency-Key retention time | journal is the source of truth | not tested live |
| U15 | Blender Z pass on splat point clouds | voxel-mesh fallback | S6 on the laptop (no API) |
| U16 | Blender Lab MCP URL and version | docs only | S8 docs, maintainer's browser |
