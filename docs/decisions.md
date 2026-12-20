# Decisions

Each decision has a reason. Stages do not reopen them; a fact that contradicts one goes into the stage report
and to the maintainer, it is not silently changed. Newest at the bottom.

| # | Date | Decision | Why |
|---|---|---|---|
| D1 | 2026-12-20 | Name **Shramko Gigasplat**, repo `shramko-gigasplat`, MIT licence. | Searchable ("splat"), says scale; MIT is compatible with the Apache-2.0 and MIT tools we build on. |
| D2 | 2026-12-20 | Build an orchestrator, not a world model, trainer or renderer. | World models, trainers and LOD renderers exist; what is missing is detail planning, camera planning, budget-safe batching and merge. |
| D3 | 2026-12-20 | Geometry consistency comes only from joint, pose-conditioned multi-view generation. Never from independent 2D generations. | Independent generations disagree; 3DGS trained on them is mush. Maintainer requirement. |
| D4 | 2026-12-20 | Detail = target GSD (mm per pixel on the surface), from a detail field: base, focus point, path/corridor, volume, viewer-zone rule. Presets are YAML. | One number links the wish ("read the sign") to camera distance, view count, splat count and cost. |
| D5 | 2026-12-20 | Progressive detail pyramid: each level halves GSD only where the field asks, guided by the previous level's geometry and renders. | Spends credits only where people look; each level is a consistency anchor for the next. |
| D6 | 2026-12-20 | Money safety: free plan/estimate before spending, append-only job journal with idempotency keys, hard budget cap, no network in tests, live tests opt-in. | Credits are the scarce resource; a crash or retry must never pay twice. |
| D7 | 2026-12-20 | Reconstruction behind an adapter: cloud (World Labs) for the prototype, local trainer (owner's RTX 4090 or rented GPU) for scale. | Cloud needs no GPU on day one; local removes per-chunk fees at 200–500M splats. |
| D8 | 2026-12-20 | Master = tiled PLY (INRIA layout) + `manifest.json`. Derived: SPZ, streamed SOG, RAD, glTF KHR when stable. | PLY is the de-facto raw format every tool reads; tiling keeps 500M-splat scenes workable. |
| D9 | 2026-12-20 | Blender 5.3.1 = visual workspace and headless renderer (depth EXR, camera export); core maths in pure Python. | Testable without Blender; the maintainer does not use Blender, agents drive it by script. |
| D10 | 2026-12-20 | Interfaces in order: CLI, thin MCP server, then a web page with clicks on a Spark viewer. | One code path; agents use CLI/MCP from day one; non-experts get clicks later. |
| D11 | 2026-12-20 | API keys as named profiles outside the repo; one job bound to one profile; per-profile ledger; no automatic rotation across accounts. | Uploaded assets and worlds belong to one account; ToS limits on multiple accounts are being verified. |
| D12 | 2026-12-20 | `STATUS.md` is the single hand-over point: done, in progress, next, blockers. Every stage commits and updates it. | Any agent on any computer continues from git, not from a chat. |
