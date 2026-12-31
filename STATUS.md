# STATUS — read this first

Single hand-over point (decision D12). Any agent, any computer: read this file, then `docs/decisions.md`,
then the stage you continue. Update this file in the same commit as your step.

## Now

31 December 2026. **A second kind of scene is made from beginning to end: a street with colonnades and statues, from one picture.** 6,092 pictures teach it (more than 200 requests), 108,000 steps, one card with 24 GB, under four hours of training. Then missing tops of statues, one dark hall and one arch were trained on by themselves with 34 more pictures, and loose pieces went out: 20.7 million splats. The table is of the long training; the test of the finished scene says "same" everywhere else.

| | Best scene before | Now |
|---|---|---|
| Fine drawing halfway between two cameras (1 is a picture), 241 places | .14 | .56 |
| The same at 77 places where a visitor stands | .27 | .53 |
| Matter hanging before things | 13.5 % | .6 % |
| Blots in open water | 12.5 % | 6.4 % |

What made the difference: every picture is looked at about 14 to 40 times instead of 4, the depth of the pictures is in the loss, a new request is judged by itself ([journal](docs/journal.md), 30 December). Weak: the ends of dark halls, walls one step away, the edge of one upper floor seen from right below. The training loop (gsplat) and the scene test are not in this repository yet.

24 December 2026. **The scene was made a second time, ring by ring (D43), and this is the way to do it now.** 32 looks around one place in one request, from the photos of the walk outwards, each request shown the rings before it:

| | First world (D36 to D39) | Second world (D43) |
|---|---|---|
| Requests, views | 11, 928 | 25, 800 |
| Trusted by the votes | 627 | 792 |
| Drawn anew of what was shared with earlier views | 16 to 25 % in the last wide requests | 2 to 11 % |
| Pixels on one surface: path / 2 / 4 units aside | 76 / 66 / 54 % | 84 / 77 / 72 % |
| Splats, credits by the rate card | 4.0 million, 9,720 | 8.1 million, 9,000 |

Then the same world grew round its things (D44): cameras that face a tree and go round it in steps of at most 15°, planned over the whole scene by the sides that nobody had shown.

| | Rings alone | Rings and growth |
|---|---|---|
| Requests, views, trusted | 25, 800, 792 | 50, 1600, 1585 |
| Directions with no camera within 15°: path / 4 / 7 / 10 units aside | 20 / 36 / 57 / 64 % | 14 / 20 / 25 / 34 % |
| Pixels on one surface: path / 2 / 4 units aside | 84 / 77 / 72 % | 87 / 79 / 76 % |
| Splats, credits by the rate card | 8.1 million, 9,000 | 7.9 million, 18,000 |

The planner works for any scene, room, object or street: [scripts/scene/growth](scripts/scene/growth/README.md), tested on drawn ones; real requests were made in this one scene only.

The story and the reasons: [docs/how-one-scene-was-made.md](docs/how-one-scene-was-made.md#a-second-world-grown-ring-by-ring). How an agent does it: [generated-views.md](skills/splat-scene/references/generated-views.md).
Two more rings were withheld by the content filter of the service (720 credits); the cause and the cure are in the story. What follows below is the first world.

23 December 2026. The offline prototype (Phase 1) is in `main`. The real scene "test 2" (one photo plus 10 frames made while walking
forward in the World Labs web app) now holds together along the whole path in all directions. The first plan, eleven small requests
of narrow views, gave a broken scene and was dropped. The new plan (D36) starts with one large request of wide views:

| Request | Views | Width | Pass or warn | Fail | Unchecked | Credits by the rate card |
|---|---|---|---|---|---|---|
| 1, around the whole path | 32 | 110° | 16 | 14 | 2 | 360 |
| 2, between those places | 64 | 85° | 48 | 15 | 1 | 680 |
| 3, by measurement | 80 | 85° | 50 | 23 | 7 | 840 |
| 4, by measurement | 16 | 85° | 9 | 3 | 4 | 200 |

Then the field of cameras became seven times wider (D37 to D39). These requests are judged by the votes of all frames, not by pairs:

| Request | Views | Width | Trusted | Credits by the rate card |
|---|---|---|---|---|
| f1, three widths to each side | 96 | 110° | 69 | 1,000 |
| f2, one and two storeys above | 96 | 100° | 87 | 1,000 |
| f3, details on the left | 96 | 85° | 57 | 1,000 |
| f4, details everywhere | 96 | 85° | 67 | 1,000 |
| f5, details after the cleaning of the plan | 80 | 85° | 46 | 840 |

- **Local training.** [Spirula Studio](https://github.com/harry7557558/spirula-studio) with 4 million splats, 16 minutes on an 8 GB laptop GPU, 635 of 667 frames (32 are kept out for scoring), two small penalties against haze. Pixels that other frames contradict are masked.
  Surfaces shown with less than half the detail the eye could see, or not at all: 11 % for a visitor on the path, 22 % at 8 units aside, 21 % at 16,
  32 % at 24.
- **The story with pictures of all cameras:** [docs/how-one-scene-was-made.md](docs/how-one-scene-was-made.md). **The skill for agents:**
  [skills/splat-scene/SKILL.md](skills/splat-scene/SKILL.md) (D42).
- **One refined reconstruction** of this scene: 512 frames in one request, 2,000,000 splats back. What it taught us about our cameras:
  [docs/how-one-scene-was-made.md](docs/how-one-scene-was-made.md#the-refined-run-what-came-back).
- **Chunks joined, on the laptop only:** no visible seam. With a wide overlap as good as one piece, with a small one worse, never better: they make room, not detail.
- **Rubbish in the air** down by a third at full picture size, from 4.9 to 3.5 % by the count of that day, by three moves that work together (suppression, cut by a cleaner scene, repair with frozen positions); the first cuts also took
  half of a real trunk, which no score showed, so now a splat that the frames confirm is never cut:
  [docs/how-one-scene-was-made.md](docs/how-one-scene-was-made.md#rubbish-in-the-air-and-how-it-went-away). The scripts are in `scripts/scene/`.
- **How people start:** one prompt for their own AI agent, the same on the site, in [README.md](README.md) and [AGENT_SETUP.md](AGENT_SETUP.md). The agent reads the skill and leads the person. `tests/test_skill_guide.py` keeps the text the
  same everywhere and the links alive.
- **How many splats** is measured with `scripts/qa/splat_ladder.py`, not named. Our scene of 926 frames took 3.96 million and no more, although 8 million were allowed.
- **Not done.** World Labs chunks past about 2 million splats, any measured 50-million-splat scene, any
  published world.

What was tried, what failed and what follows: [docs/journal.md](docs/journal.md).

## Lanes

State on 23 December 2026. The finished lanes are merged into `main`. The default test suite was run on the merged tree in two halves: 846
passed, 14 failed. Ten of these came from two scripts with one name (one is renamed), four from a machine that was out of memory during a
training; all of them passed when run again. Expected failures are listed in [known issues](docs/wip/known-issues.md). Each lane keeps its own status file in `docs/wip/`.

| Branch | What it holds | State |
|---|---|---|
| `web-import` | Web walk to Blender by free reads, camera and depth checks | merged |
| `growth-planner` | Growth in rounds, viewer coverage measure, packing into requests | merged |
| `walk-plan` | Plan along the walked path, context per target, rebuild of the context after a check | merged; for scenes along a path replaced by the wide requests in `pilot-run` |
| `pilot-checks` | Checks of generated views, calibration with planted defects, report page | merged, with the state "unchecked" and checks of one-sided pairs |
| `pilot-run` | Runner for the batches: rehearsal on the mock, quote, cap, one send, check | merged, with the wide requests (`t2_wide.py`) |
| `growth-tree-360-blend` | Plans, bought views and checks shown in Blender | merged |
| `test-bed` | A scene with a scan as ground truth; joint request against chained requests | merged; the variants left were not needed |
| `quality-study` | What makes a generated world sharp or blurry | merged, study started |
| `view-planning-v2`, `view-planning-v2b`, `view-planning-budget` | Design notes and prototypes of earlier planners | merged, ideas used in `growth-planner` |
| `live-e1` | Experiment E1 on the Egypt image, prepared with an estimate | merged, not run |
| local training | Spirula Studio on generated frames (D41) | in use; how to do it is in [`train.md`](skills/splat-scene/references/train.md), scenes are compared with [`step_aside.py`](scripts/scene/growth/step_aside.py) |
| `scene-tools` | From downloaded views to a training folder, votes and masks, the cut of floaters | merged: `scripts/scene/` |

## Next

In this order:

- [x] 1. A closed scene of "test 2" along the whole path (D36).
- [x] 2. Whole surfaces beside the path: the world is grown ring by ring from the photos (D43).
- [ ] 2b. Far things that agree between rings: trees at the horizon still change their depth from ring to ring.
- [x] 2c. One sky behind a scene ([scripts/scene/sky](scripts/scene/sky/README.md)), marks of water, glass and mirrors, and one drawing led from the first photo outwards ([scripts/scene/even](scripts/scene/even/README.md)).
- [ ] 2d. The ring plan on a second scene of another kind (a room, one object, an open field).
- [x] 3. Refined reconstruction of "test 2" from the best 512 frames.
- [x] 4. Merge of the finished lanes into `main`, with the whole default test suite.
- [ ] 5. Put the rate card into the price data that `gigasplat estimate` reads (D14).
- [ ] 6. The ring planner as a command of the package. Today an agent builds a ring by the table in the guide.
- [ ] 7. First real chunk with `regionOfInterest`: splat count against the estimate, calibrates `k` (E2).
- [ ] 8. Restyle test: a scan rendered from planned cameras, depth only against depth plus colour (E3).

Every step that spends credits runs under a hard cap, after a free rehearsal and local checks (D40).

## Blockers

No technical blocker.

## Done

- [x] 2026-12-20 Project started, name and licence chosen (D1).
- [x] 2026-12-20 Architecture v0.1: detail field, detail pyramid, money safety, formats (`docs/architecture.md`).
- [x] 2026-12-20 Decisions D1–D17 (`docs/decisions.md`); D11 revised after the ToS check (one account, no pooling).
- [x] 2026-12-20 Blender 5.3.1 installed on the maintainer's laptop (portable zip, SHA-256 verified).
- [x] 2026-12-20 Measured: Blender 5.3.1 has `wm.ply_import` and `wm.spz_import`; a 2,000,000-splat World Labs PLY
      loads headless in 0.2 s as a `POINTCLOUD` with attributes `position`, `radiance:base`, `scale`, `rotation`.
- [x] 2026-12-20 Detail presets v0.1 (`docs/detail-presets.md`).
- [x] 2026-12-20 Research, checked against sources, in `docs/research/`: World Labs Atlas API facts
      (`worldlabs_api_facts.json`, `01-*.ru.md`), open source / Blender / formats (`02-*.ru.md`),
      competitors and prices (`03-*.ru.md`).
- [x] 2026-12-20 Build spec v0.1 for a one-pass implementation (`docs/build-spec.md`).
- [x] 2026-12-20 Build spec v0.2 after clean read: 4 blockers and 42 majors resolved
      (`docs/wip/spec-v02-resolution.md`), decisions D18–D24, Atlas OpenAPI mapping and UNVERIFIED list U1–U16.

- [x] 2026-12-20 Public surface merged (branch `public-launch`): README (SEO/GEO), NOTICE, CITATION.cff,
      CONTRIBUTING (DCO), AGENTS.md, AGENT_SETUP.md, llms.txt, SECURITY.md, `docs/warnings.md`, issue forms,
      `level:` labels, 18 topics, first issues #1–#12 (#12 "Start here").
- [x] Phase 0 (research and design) and Phase 1 (offline prototype) are done and merged into `main` on 2026-12-20:
      360 tests pass offline (333 default in ~42 s, 27 `slow`), 58 negative controls, no paid call made.
      `gigasplat doctor` without a key: Atlas health 200, outcome "no key, endpoints reachable".
- [x] 2026-12-20 Independent review of the paid path: 1 blocker, 4 major, 6 minor, all fixed with tests and negative
      controls (S10), rules in D25.
- [x] 2026-12-20 Project page <https://gigasplat.flyreelstudio.eu> (source in `web/`).
- [x] 2026-12-21 Import of a 65-frame web walk into Blender; two rounds of four generated views, 3 of 8 kept; planner
      changed from known share to viewer coverage (journal, 21 December).
- [x] 2026-12-22 One joint request against chained requests on a scene with ground truth; ladder chains off by default.
- [x] 2026-12-22 Checks of generated views calibrated with planted defects; first three batches and one draft
      reconstruction on "test 2"; masks proved to work in the draft; rate card read.

## Phase 1 log (all steps done)

- [x] 2026-12-20 Phase 1 build (branch build-v01, merged into main; lane file `docs/wip/build-v01.md`): S1–S9 plus lead-fix rounds S4c and S7b.
- [x] 2026-12-20 S1 skeleton: package, CLI stubs, `units.py`, `tools/build_api_data.py` → `gigasplat/data/worldlabs_api.json`
      (29 table rows; U1–U16 flagged in its `unverified`), profiles, write-ahead journal, budget, test guards. Python pin
      3.13.3. 70 passed, 1 skipped (live) / 71. NEG OK units, NEG OK build_api_data, NEG OK profiles, NEG OK journal,
      NEG OK budget, NEG OK guards.
- [x] 2026-12-20 S2 geometry: `Splats`, streamed INRIA PLY, SPZ codec (read v2/v3, write v2), `Camera`, normals, proxy
      (occupancy + samples), numpy render oracle + `RenderedFrame`, EXR depth IO, synthetic canal (+ tilted-plane
      fixture). 26 passed, 1 skipped / 27 (whole suite 96 passed, 2 skipped). NEG OK ply, NEG OK spz, NEG OK canal,
      NEG OK normals, NEG OK proxy, NEG OK render. Canal at 100 splats/m², s = 0.25 m: sample area 13,904 m² (−0.83 %).
      splat-transform 3.13.1 reads our SPZ v2 identically; it writes SPZ v4 (zstd), which D22's reader (v2, v3) refuses.
- [x] 2026-12-20 lead addition: SPZ reader extended to v4 (zstd streams, `zstandard` wheel); writer stays v2.
      `tests/test_spz.py` 8 passed / 8 (cross-check with splat-transform v4 output no longer skips). NEG OK spz-v4.
- [x] 2026-12-20 S3 detail + scene: detail field (D23), 6 presets, SceneSpec (Appendix A), Egypt scenes
      `examples/egypt-canal/{hero-boat,canal-ride,drone}.yaml`, `estimate --field-only`. 52 passed / 52 (whole suite
      152 passed, 1 skipped). NEG OK field (max), NEG OK field (tier side), NEG OK scene, NEG OK presets. Field-only
      splats (canal at 20/m², proxy area 13,754.8 m²): drone 16.9 M, hero-boat 7.1 M, canal-ride 52.5 M (k = 0.25, U).
- [x] 2026-12-20 S4a planner core: `gigasplat/plan/{gsd,l0,levels,candidates,visibility,cover}.py` (L0 rig 36 + 3,
      batches ≤ 32 with ≥ 2 centres, §4.3 levels, §4.4 candidates, visibility march, lazy greedy cover; `plan_cover`
      per level for S4b). 20 passed / 20. NEG OK gsd, NEG OK l0, NEG OK levels, NEG OK visibility, NEG OK cover,
      NEG OK candidates. hero-boat canal (20/m², v 0.1, s 0.5, 55,019 samples): L0 keeps 13/39 (1 batch), D 19.41 m,
      0.3 s; L0 visibility 3.1 s, n_levels 4. Finding: at 20/m² and v 0.1 only 254,124 voxels are occupied, so the
      march leaks through mock surfaces (lane file).
- [x] 2026-12-20 S4b slots, chunks, estimate: `gigasplat/plan/{slots,batching,chunks,relax,estimate,pipeline}.py`,
      commands `estimate` and `plan`; lead decision: visibility marches on the occupancy dilated over 6 face neighbours
      (cached per proxy). Whole suite 214 passed, 1 skipped (live), 1 failed / 216 (the S3 stub check of `estimate`; rewritten, test_field 14 passed). NEG OK visibility (undilated), NEG OK slots,
      NEG OK batching, NEG OK chunks, NEG OK relax, NEG OK estimate. `estimate` (anchored-batches, Atlas prices, ≥ =
      unknown at 40/slot, U2): hero-boat 468 cameras, 56 chunks, 11.7 M splats, ≥ 301,380 credits (≥ $301.38);
      canal-ride 2,220 / 313 / 89.7 M / ≥ 1,681,100; drone 496 / 75 / 28.8 M / ≥ 397,940. Findings (lane file): the
      6-dilated grid still leaks 36.5 % of perpendicular rays through a density-20 wall; bank-top normals point down
      (all L0 centres below the banks), so most bank tops are uncovered.
- [x] 2026-12-20 S4c lead fixes of the S4b findings: kd chunks (cut at floor(n/2)/n of the expected splats), scene
      `recon.quality: refined | draft | auto` (draft vs refined quality UNVERIFIED until E2), viewer zones (samples no
      eye-height probe sees drop the zone primitives), normals to the empty side / nearest seeing L0 camera / up,
      visibility voxel max(v, 2 × median splat spacing) 26-dilated, `slow` marker + reduced-canal snapshots. Default
      run 228 passed, 1 skipped, 6 deselected in 51.8 s; `-m slow` 6 passed. NEG OK visibility, orient, viewer, chunks,
      quality. `estimate` (anchored-batches, refined | auto): hero-boat 324 cameras, 15 chunks, 11.7 M splats,
      ≥ 88,860 | ≥ 79,860 credits; canal-ride 1,938 / 103 / 74.9 M / ≥ 615,420 | ≥ 538,920; drone 821 / 38 / 28.8 M /
      ≥ 230,780 | ≥ 217,280.
- [x] 2026-12-20 S5a client + mock: `gigasplat/api/{models,convert,assets,client,mock}.py`. Models named as the
      OpenAPI schemas (fields checked against properties and `required`); pose IO rub ↔ CoordinateFrame xyzw (rdf read
      back); client upload flow, Idempotency-Key = journal key, wait loop, 402/401/403 stop, 429 same key, 422 no retry,
      5xx backoff; in-process mock validating every body against `atlas-openapi.json`. 66 passed / 66; default run 295
      passed, 1 skipped, 6 deselected in 39.9 s. NEG OK openapi_names, convert, client, mock. Lead: no double eye height
      (boat-ride, walkthrough presets `viewer.eye_height_m: 0`; canal-ride ≥ 598,540 | ≥ 526,540 credits, was ≥ 615,420).
- [x] 2026-12-20 S5b strategies: `gigasplat/gen/{base,anchored,rollout,chisel,restyle}.py` — plan request → body →
      local limit check → journaled task → accepted frames (downloaded); posed input, compose once per project and
      prompt, level l−1 renders (RGB, depth, mask) for context and chisel targets, per-chunk recon. `test_strategies`
      8 passed / 8 in ~9 s; default run 303 passed, 1 skipped, 6 deselected in 48.3 s. NEG OK limits (chisel 31
      targets), enhancePrompt true, anchored context = input only, rollout preflight skipped, restyle always sends.
- [x] 2026-12-20 S6 Blender: `gigasplat/blender/{run,axes,bl,render_depth,build_preview}.py`, `gigasplat/workdir.py`;
      commands `preview`, `depth` (`plan` also writes `plan/samples.npz` and the L0). Blender 5.3.1 headless (laptop,
      not skipped): `tests/test_{axes,blender}.py -rs` 12 passed / 12 in 7.0 s; default run 315 passed, 1 skipped, 6
      deselected in 51.8 s. NEG OK axes (x, z, y), depth (splat rotation ignored = plane without the tilt), no voxel
      fallback, preview colours linear in GSD. U15 measured: the imported 3DGS point cloud's Z pass hits 36 % of the
      plane; depth comes from one 3σ quad per splat (plane z exact to 1e-6 m). hero-boat L1: 147 depth frames
      1280×720 in 127 s (0.8 s each, 4 Blender runs of 40); 2M-splat World Labs PLY: 11.4 s for one frame.
- [x] 2026-12-20 S7 merge, master, driver: `gigasplat/merge/{ownership,master,manifest}.py`, `gigasplat/export/`,
      `gigasplat/pipeline.py`; commands `run`, `status`, `journal`, `export`; `preview` shows `master/tiles`, `depth
      --level ≥ 2` renders them. 20 passed, 1 skipped (no Spark build-lod) / 21; `-m slow` full hero-boat 4 passed in
      59.9 s; default run 335 passed, 2 skipped in 78.4 s (S6 set alone 72.4 s today, 51.8 s at S6: slower CPU). NEG OK
      merge (coarse kept in core), manifest (MIT outputs), pipeline (scene name in L0 key), export (blender frame),
      depth level 2 from L0, preview without master. `gigasplat run hero-boat.yaml --backend mock`: 30 requests,
      ≥ 88,860 mock credits (= estimate), master 909,428 splats in 15 tiles, 50.9 MB, 98.0 s; second run 0 requests.
      Not verified: atlas path of `run` (no live calls), RAD export (build-lod absent), `l0.source generate` (refused).
- [x] 2026-12-20 S7b lead fixes: one L0 per input image (rig on the extent voxel; hero-boat, canal-ride, drone share one
      key; canal-ride full ≥ 574,540 credits, hero-boat full ≥ 88,900); resume after a killed process (0 duplicate POSTs,
      master equal to the uninterrupted run); default test run 78.0 s → 42.6 s (slowest tests to `-m slow`); RAD export
      through Spark v2.4.0 build-lod built locally (pin `tools/spark-build-lod.pin.json`). Default 324 passed, 1 skipped
      (live); `-m slow` 27 passed in 245.3 s; NEG OK ×3 (`scripts/mutants/S7b.json`).
- [x] 2026-12-20 S8 MCP + docs: `gigasplat mcp` (stdio, official `mcp` SDK 2.4.0) with the 8 tools of spec §8, each
      running its CLI command in-process; MCP `run` refuses `atlas` (D19). `.mcp.json`, `docs/blender.md` (headless
      bridge; live Blender MCP options), `docs/quickstart.md` (agent prompts for non-coders, commands with real output).
      `test_mcp` 1 passed / 1; NEG OK mcp (atlas accepted). Default run 325 passed, 1 skipped (live) in 41.9 s. Every
      quickstart command run once: mock hero-boat master 913,438 splats, 15 tiles, 51.2 MB, 83 s (mock numbers); fresh
      clone install 61 s. Not verified: U16 Blender Lab MCP URL and version (no web access; checks listed in
      `docs/blender.md`), Linux and macOS, how agent apps prompt for a project `.mcp.json`.
- [x] 2026-12-20 S9 live check: `gigasplat doctor` (GET only: its transport refuses any other method before sending;
      `GET /health` without a key, then with a profile one free `GET /operations?pageSize=1` = E0; the key is never
      printed, error text scrubbed). `test_doctor` 8 passed / 8; NEG OK doctor (POST allowed). Live outcome, run once on
      the laptop 18:52 UTC: **no key, endpoints reachable** (health 200 in 0.6 s, auth skipped: no profile, exit 3).
      The output names the single next step: one paid World Labs key in `~/.gigasplat/profiles.toml`, then
      `python -X utf8 -m gigasplat doctor --profile main`. Not verified: 401 / 403 REGION_NOT_DECLARED / ok against the
      live API (no key here; covered by the mock tests only), U13 (GET reads free) needs a balance check with a key.
- [x] 2026-12-20 E1 prepared, nothing paid (branch `live-e1`, `docs/experiments/E1-plan.md`): no local World Labs
      world is Egypt, so L0 is generated from the photo; `examples/egypt-real/*.yaml` (photo via `${GIGASPLAT_E1_IMAGE}`,
      scene paths expand env vars); `estimate --requests` lists the L0 block and flags the 40-frame draft recon
      (limit 2-32); predicted rig on a photo-fitted relief 9 + 3 cameras, one batch, >= 1,100 credits (upper bound
      >= 2,620); Blender preview `scripts/e1_rig_blender.py`. NEG OK x4 (`scripts/mutants/E1.json`). Blocker for the
      paid step: `run` refuses `l0.source: generate` until the two-phase L0 is built.
- [x] 2026-12-20 S10 paid-path fixes done (branch `review-paid-path`, lane `docs/wip/paid-path-fixes.md`): all review
      findings closed (B1, M1–M4, six minors), each with a test and NEG OK; default suite 346 passed, 2 skipped in
      36.3 s, `-m slow` 34 passed in 240.2 s.
- [x] 2026-12-20 S11 Blender panel "Gigasplat Studio" (branch `blender-panel`, lane `docs/wip/blender-panel.md`,
      merged): `gigasplat studio [scene]` opens Blender with the sidebar tab (Scene, World, Detail, Plan, Run, Export),
      `--install-addon`, `export --to ply`; buttons run the CLI commands in background processes. `tests/test_studio.py`
      7 default passed in 2.9 s, 2 slow passed (estimate = CLI on hero-boat, install); 5 NEG OK; default suite 353
      passed, 2 skipped in 39.2 s. Docs `docs/studio.md` (pictures from background Blender). Not verified: the GUI
      window itself (background Blender only), Linux and macOS.

## Phase 1 build report (spec §12, 2026-12-20, branch `build-v01`)

- Stages S1–S9 done, plus lead-fix rounds S4c and S7b; commits per stage in `docs/wip/build-v01.md` "## Status".
- Tests, whole suite once at the end: default 333 passed, 1 skipped (live) in 41.7 s; `-m slow` 27 passed in 240.4 s;
  360 passed / 361, offline (sockets blocked by `tests/conftest.py`).
- Negative controls: 58 NEG OK = 52 mutants in `scripts/mutants/*.json` (S1 6, S2 6, S3 4, S4a 6, S4b 6, S5a 4, S5b 5,
  S6 4, S7 6, S7b 3, S8 1, S9 1) + 6 lead-fix controls (S4c 5, S5a eye height 1); each test kind fails on its mutant.
- Estimate of the three Egypt scenes (anchored-batches, refined, Atlas prices; `≥` = unknown price at 40 per slot):
  hero-boat 325 cameras, 30 requests, 15 chunks, 11.7 M splats, ≥ 88,900 credits; canal-ride 1,916 / 160 / 95 /
  73.8 M / ≥ 574,540; drone 821 / 69 / 38 / 28.8 M / ≥ 230,780. Planning 19.9 / 38.4 / 40.3 s (S4c, laptop).
- Mock run hero-boat: master 913,438 splats in 15 tiles, 51.2 MB, 83 s; second run 0 POSTs. Blender depth level 1:
  147 frames 1280×720 in 127 s; 2M-splat World Labs PLY import + one frame 11.4 s. `GIGASPLAT_SAMPLE_PLY` not wired.
- `doctor` live: no key, endpoints reachable (health 200, 0.6 s). `gigasplat mcp` lists its 8 tools.
- UNVERIFIED touched: U1–U14 stay defaults in data and `estimate` (no paid call made); U15 checked on Blender 5.3.1
  (splat quads give a Z pass, plane z within 2e-3, voxel fallback tested); U16 docs only.
- Open for contributors: run E0–E2 with a capped paid key (prices U2–U4, `k` U6, ROI U5/U7, axes U8); planner timing
  on `GIGASPLAT_SAMPLE_PLY`; Linux and macOS check of the quickstart; Blender Lab MCP URL (U16); `local` backend.

## Cost notes

- 2026-12-20 spec v0.2: most turns went to fitting the spec under ~450 lines (stage block rewritten as a table, rows merged); writing the stage list as a table from the start and a compact OpenAPI field dump script kept in `tools/` would have saved about 5 turns.
- 2026-12-31 landing, the sunken city: most turns went to finding out where a picture of a scene may lie (the rule says not in git, the forest poster is in git); one line about it in `web/deploy/README.md` is there now. Screenshots of four languages take about four minutes: run them in the background.
