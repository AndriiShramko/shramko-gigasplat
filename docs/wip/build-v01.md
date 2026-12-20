# Lane build-v01 — Phase 1 build (spec `docs/build-spec.md` v0.2)

Worktree `C:\dev\gigasplat-wt\build-v01`, branch `build-v01`, BASE = main. One stage per run.

## Status

- [x] S1 skeleton — 9a7fca3 + this commit; 6 test files 70 passed, 1 skipped (live marker) / 71; `-m gigasplat --help`
  lists the 10 commands, each stub exits 2 "built in Sx"; NEG OK units, build_api_data, profiles, journal, budget,
  guards (`scripts/mutants/S1.json`).
- [ ] S2 geometry
- [ ] S3 detail + scene
- [ ] S4a planner core
- [ ] S4b slots, chunks, estimate
- [ ] S5a client + mock
- [ ] S5b strategies
- [ ] S6 Blender
- [ ] S7 merge, master, driver
- [ ] S8 MCP + docs
- [ ] S9 live check

## Setup (for every stage)

`py -3.13 -m venv .venv` then `.venv/Scripts/python.exe -m pip install numpy "pydantic>=2" pyyaml httpx typer mcp Pillow OpenEXR pytest jsonschema`.
Tests run from the worktree root with `.venv/Scripts/python.exe -X utf8 -m pytest -q <files>` (`pythonpath = ["."]` in
`pyproject.toml`, no editable install needed). Rebuild the API data with `python -X utf8 tools/build_api_data.py`
(`--check` tells whether the committed file is stale).
Negative controls: write `scripts/mutants/<stage>.json` (one mutant per file, with its test), run
`python -X utf8 scripts/make_mutants.py . neg/<stage> scripts/mutants/<stage>.json`, then `scripts/neg_control.py` per
mutant as its docstring shows (`--expect "[0-9]+ failed"`), then `git branch -D neg/<stage>`.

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

## Cost notes

- S1 (about 20 replies): most turns went to writing six modules and six tests; one collection error (a module loaded by
  `spec_from_file_location` must be in `sys.modules` before a dataclass is defined) cost one turn. Six negative
  controls took one command thanks to `scripts/make_mutants.py`; later stages should reuse it with a mutants file.
