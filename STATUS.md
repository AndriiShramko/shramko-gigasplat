# STATUS — read this first

Single hand-over point (decision D12). Any agent, any computer: read this file, then `docs/decisions.md`,
then the stage you continue. Update this file in the same commit as your step.

## Now

Phase 0 — research and design. No code yet.

## Done

- [x] 2026-12-20 Project started, name and licence chosen (D1).
- [x] 2026-12-20 Architecture v0.1: detail field, detail pyramid, money safety, formats (`docs/architecture.md`).
- [x] 2026-12-20 Decisions D1–D12 (`docs/decisions.md`).
- [x] 2026-12-20 Blender 5.3.1 installed on the maintainer's laptop (portable zip, SHA-256 verified).
- [x] 2026-12-20 Measured: Blender 5.3.1 has `wm.ply_import` and `wm.spz_import`; a 2,000,000-splat World Labs PLY
      loads headless in 0.2 s as a `POINTCLOUD` with attributes `position`, `radiance:base`, `scale`, `rotation`.
- [x] 2026-12-20 Detail presets v0.1 (`docs/detail-presets.md`); competitor research (`docs/research/03-*.ru.md`).

## In progress

- [~] Verified facts about the World Labs API (endpoints, limits, prices, ToS) → `docs/research/`.
- [~] Survey of open-source tools, formats and Blender MCP → `docs/research/`.
- [~] Competitors and prices → `docs/research/`.

## Next

- [ ] Build spec for a one-pass implementation (`docs/build-spec.md`) and the prompt that runs it.
- [ ] Phase 1 prototype: CLI + planner + estimate + mock API + Blender depth renders + job journal, all tests green, no network.
- [ ] Phase 2 first live run on free credits: Egypt canal example, one focus point, one batch, one chunk.
- [ ] Public README (SEO/GEO), contributor files, first issues for two audiences.
- [ ] Project page on a subdomain of flyreelstudio.eu.

## Blockers

None.
