# STATUS — read this first

Single hand-over point (decision D12). Any agent, any computer: read this file, then `docs/decisions.md`,
then the stage you continue. Update this file in the same commit as your step.

## Now

Phase 0 done (research and design). Phase 1 (offline prototype) is specified in `docs/build-spec.md` v0.2 and is
built on branch `build-v01`, one worker per stage (S1, S2, S3, S4a, S4b, S5a, S5b, S6, S7, S8, S9).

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

## In progress

- [~] Phase 1 build (branch build-v01).

## Next

- [ ] Phase 1 build: stages S1–S9 of `docs/build-spec.md` §10, all tests green offline, no paid calls.
- [ ] Live experiments, run by the lead with the maintainer's paid credits, each with a hard credit cap:
      - E0 health + auth (free);
      - E1 Egypt image → L0 draft world, then one focus point (boat inscription) with each generation strategy
        (D16), same cameras, compare consistency and readable detail;
      - E2 one chunk reconstructed with `regionOfInterest`, splat count vs. estimate (calibrates `k`);
      - E3 restyle: a scan rendered from planned cameras, depth-only vs. depth + RGB context.
- [ ] Project page on a subdomain of flyreelstudio.eu.

## Blockers

None for Phase 1. Live experiments E1–E3 need a World Labs key with paid credits (decision D11).

## Cost notes

- 2026-12-20 spec v0.2: most turns went to fitting the spec under ~450 lines (stage block rewritten as a table, rows merged); writing the stage list as a table from the start and a compact OpenAPI field dump script kept in `tools/` would have saved about 5 turns.
