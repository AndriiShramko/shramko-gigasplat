# Clean read v0.1 → build spec v0.2: where each blocker and major is resolved

Source of truth: `docs/build-spec.md` v0.2 (sections §, appendices App.) and `docs/decisions.md` (D18–D24).
"lead" = `docs/wip/spec-v02-lead-decisions.md`; "own" = the spec writer's deterministic choice.

## Blockers (4: lead 3, own 1)

- A2 → §4.1 synthetic canal (Y-up), §4.2 hand values, App. A Egypt files (lead A2, C2)
- B1 → §6 backends table, §1 demo, S7 `test_pipeline_mock` `--budget 0`; D19, D20 (lead B1)
- C1 → §5.2 pydantic models named after OpenAPI schemas + `test_openapi_names`, §5.1 mock validates bodies against `atlas-openapi.json`, App. C (own)
- C2 → §3 frames and pose IO, S5a `test_convert` (documented 30° and RDF examples); D18 (lead C2)

## Majors (42: lead 38, own 4)

- A1 → §0 Units, App. A key suffixes (lead A1)
- A3 → §4.3 levels (lead A3)
- A4 → §4.2 one field rule, path tiers; D23 (lead A4)
- A6 → §4.2 presets table, display α list (lead A6)
- A7 → §3 Camera intrinsics, App. A `camera.*` (lead A7)
- A8 → §4.4 candidate spacing, bins, coverage (lead A8)
- A9 → §4.2 voxel and sample spacing (lead A9; sample spacing own)
- A10 → §4.5 Caps and relaxation (lead A10)
- A11 → §3 Splats layout (lead A11)
- A12 → §4.5 core box and margin, §5.3 merge (lead A12)
- A13 → §6 Journal (canonical JSON, states, write-ahead, Idempotency-Key); D24 (own)
- A14 → §2 L0 step 3 (lead A14)
- A15 → §4.5 chunk split and estimate columns (lead A15)
- A16 → §2 Strategies (default anchored-batches), App. A `strategy`, §4.5 `--strategy all` (lead A16)
- A20 → App. A SceneSpec (lead A20)
- B2 → §5.3 merge stats, S7 `test_merge` (lead B2)
- B3 → §8 CLI and MCP table (lead B3)
- B4 → §6 Ledger, `gigasplat journal --profile` (lead B4)
- B5 → §6 Budget unknown rule; D20 (lead B5)
- C3 → §3 Depth (z-depth VERIFIED in research 04), §7 off-centre pixel of a tilted plane (own)
- C4 → §3 World, App. A `scale_hint`, App. D U1 (lead C4)
- C5 → §2 `long-rollout` automatic depth step + render fallback, App. D U11 (lead C5)
- C6 → App. B `limits` and `slots`, §6 Budget, App. D U4 (lead C6)
- C7 → App. C note (`refine` is a hidden field in the OpenAPI schema), App. A `l0.quality`/`recon.chunk_quality`, §5.1 schema-validating mock (own)
- C8 → §4.5 split at 0.8 × `roi_share` × cap, App. B `calibration.roi_share`, App. D U5 (own)
- C9 → §6 Budget, App. B `prices` with `known`/`confidence`, App. D U2–U3 (lead B5)
- D1 → §10 S3 `estimate --field-only`, S4b full `estimate` (lead D1–D4)
- D2 → §10 S7 pipeline driver and end-to-end mock run (lead D1–D4)
- D3 → §10 S5a client + mock, S5b strategies (lead D1–D4)
- D4 → §10 S4a planner core, S4b slots/chunks/estimate (lead D1–D4)
- D6 → §10 S8 `test_mcp` in-process (lead D6)
- D7 → §7 test rule, §10 S6 done on the laptop (lead D7)
- D8 → §9 mutant procedure, §10 S1 `scripts/neg_control.py` and a mutant per test (lead D1–D4; procedure own)
- E1 → §5 `RenderedFrame`, §7 numpy and Blender RGB+depth (lead E1)
- E2 → §3 SPZ, §5.1 mock writes SPZ; D22 (lead E2)
- E3 → §0 deps: Pillow, OpenEXR (lead E3; OpenEXR picked over imageio)
- E4 → App. B data file schema and builder table (lead E4)
- F1 → §6 backends: atlas needs explicit `--budget`, mock default 10^9 (lead B1, F1)
- F2 → §6, App. A `backend`, §8 MCP `run` mock/local only; D19 (lead F2)
- F3 → §0 conftest guards; D19 (lead F3)
- F4 → §2 L0 project artifact, §1 work tree; D21 (lead F4)
- F5 → §2 L0 step 2, App. C `enhancePrompt: false`; D21 (lead F5)

## Minors

Addressed in the spec: A5, A17–A19, A21–A28, B7–B10, C10–C17, D5, D9–D15, E5–E10, F6–F10. Not edited: B6 and B11
(architecture.md wording); covered by the rule in the spec header that this spec and D18+ win over architecture.md.
