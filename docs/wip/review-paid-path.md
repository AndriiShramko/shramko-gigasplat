# Review of the paid path before the first Atlas run (2026-12-20)

Cold review of `main` at 5258835 (spec v0.2 §0, §6, §8; D19–D24). Question: can any path spend credits the user did not
cap, spend the same credits twice, leak the key, or send a paid request from a test or from the MCP server?
Tests: `tests/review/test_review_paid_path.py`, every finding test `xfail(strict=True, raises=AssertionError)`;
`pytest tests/review --runxfail` shows each one failing at its finding assertion (preconditions use `pytest.fail`).

**Counts: 1 blocker, 4 major, 6 minor.** No path sends a paid request from the MCP server or a scene YAML, and no key
leak was found; the double spends need `--retry-failed`, the cap gaps need a re-run or an unknown price.

## Findings

### B1 (blocker) A paid run reuses the L0 a mock run left in the same project — test R2
- `gigasplat/pipeline.py:71-84` `l0_hash` = input bytes + L0 plan + prompt + quality + scale + extent: no backend, no
  profile. `pipeline.py:254-260` reuses `L0/<hash>/` when its `state.json` says done, whoever made it.
  `pipeline.py:329-335` binds backend and profile per scene dir only; the project journal (`pipeline.py:361`) and the
  journal keys (`jobs/journal.py:47-48`) also ignore backend and profile.
- Scenario: the documented order is mock first. `gigasplat run hero-boat.yaml` (mock) finishes L0; then
  `run hero-boat.yaml --backend atlas --profile main --budget N` is refused ("bound to profile 'mock'"), the user or
  agent deletes `work/egypt-canal/hero-boat` (or uses another scene name) and runs again. The paid run skips
  images2PosedRGBD, compose, the L0 batches and the L0 recon, uploads the mock frames (free) and spends up to N credits
  on levels built on synthetic mock frames and the mock `l0.ply`. Same for an E1 YAML with `inputs.image` dry-run on
  the mock first. If the mock L0 is not done, its `succeeded` lines are REUSEd on Atlas: `get_operation` of a mock op
  id → 404, the run dies.
- Test R2: mock run of scene-a to L0, then an "atlas" run of scene-b (mock transport behind `make_client`) makes
  0 images2PosedRGBD POSTs (expected 1).
- Fix direction: put backend (and profile) into `l0_hash` and the journal key, or keep one work root per backend.

### M1 (major) `--retry-failed` pays again for requests that already ran — tests R1a, R1b
- `pipeline.py:268-269` re-runs every L0 batch through the journal on resume (`L0/frames.json` is written only when L0
  is done, `pipeline.py:277-278`). The body of a later request depends on which earlier frames were accepted:
  `gen/base.py:191-199` drops (L0) or renders (L≥1) a ref whose batch failed; `gen/base.py:233` builds the recon from
  accepted frames only. A retried batch that now succeeds changes the body, so the key (`journal.py:155-157`) of every
  dependent request changes and it is POSTed as new work.
- R1a: L0 batch 1 fails (operation error), batch 2 (context = batch 1 frames) is POSTed without them and succeeds, the
  L0 recon gets 402. `run --retry-failed`: batch 1 retried (expected) and batch 2 POSTed again (paid twice). Test: 2
  extra atlasGenerate POSTs, expected 1.
- R1b: same, but the recon is POSTed (journal `submitted`, paid) and the process dies while waiting (Ctrl-C during a
  minutes-long recon). `--retry-failed` adds batch 1's frames, the recon body changes and a second recon is POSTed
  (500 draft / 5,000 refined); the first operation is orphaned at `submitted` forever. Test: 2 recon POSTs, expected 1.
  At levels ≥ 1 the same holds for chunk recons (`pipeline.py:400-404`; level state is not `merged`, the failed batch
  is retried, the chunk body grows).
- Fix direction: on resume, match by `(scene, level, request_id)`: a request with a `submitted`/`succeeded` line keeps
  it (WAIT/REUSE) even if its body would now differ; or freeze each request's body on first POST.

### M2 (major) `--budget` is granted again on every run — test R6
- `jobs/budget.py:56-61` counts only `run_keys` of this process; `caps.max_credits` (`scene.py:188`) is optional and has
  no default for atlas. Spec §6 says "this run", but `--budget` reads as a total and D19 targets agents.
- Scenario: `run … --budget 1200` stops at "refused by run budget" after 1,140; an agent re-runs the same command and
  spends 800 more (L1 batch), then again at every re-run. Test R6 (mock, same budget path): 1,940 spent under
  `--budget 1200` in two runs.
- Fix direction: for atlas, count the scene's (or project's) journal spend of this profile against `--budget`, or
  require `caps.max_credits`, and print "already spent X of this scene" at start.

### M3 (major) The cap is on estimates, and unknown prices are lower bounds — no test (design)
- `plan/batching.py:130-140`, `jobs/prices.py:81-84`: images2PosedRGBD, atlasComposePrompt, atlasChisel and every
  atlasGenerate the strategies send (`returnDepth: true`, `gen/base.py:314`) are priced 40 × slots and shown `≥`.
  The guard (`budget.py:56-65`) compares that lower bound; `credits_actual` stays null; the OpenAPI has no balance or
  usage field (searched: no "credit", "usage", "balance", "billing").
- Scenario: first paid run with `--budget 2000`: if chisel or depth generation costs 100 credits per slot, a request
  estimated at 1,720 costs 4,300 and the "hard cap" is passed by 2× on one POST.
- Fix direction: first paid run `--until L0` with a small budget, read the platform usage before/after, write the real
  prices into the data file (U2); until then a safety factor on unknown prices in the guard.

### M4 (major) Test guards do not cover module/session fixtures — test R5
- `tests/conftest.py:67-77` patches sockets and `GIGASPLAT_PROFILES` in a function-scoped autouse fixture. Module and
  session fixtures are set up before it: 20 module fixtures in `tests/` run with real sockets and the user's real
  `~/.gigasplat/profiles.toml`, including `run_scene` in `tests/test_pipeline_mock.py:44-54`.
- Scenario: a fixture written as `run_scene(…, backend="atlas", profile="main", budget=100)` or `doctor` at module scope
  sends a real request with the real key; `test_guards.py` only checks function scope. Test R5: a module fixture sees
  `socket.socket` unpatched.
- Fix direction: patch in `pytest_configure`/`pytest_sessionstart` (and set the env there), keep the fixture as a check.

### m1 (minor) A budget refusal of a re-POST erases a possibly paid request — test R3
- `jobs/journal.py:183-186`: a `submitting` key (crash after the write-ahead line; POST may have been charged) whose
  REPOST is refused gets a `refused` line, its last state, which `SPENDING_STATES` (`budget.py:3`) and the ledger skip.
- Scenario: resume with a smaller `--budget`: `gigasplat journal` shows the request as refused, 0 credits; the scene cap
  undercounts it until a later run re-POSTs it. Test R3: spent 0, expected 100.

### m2 (minor) `--budget nan` or `inf` disables the cap — test R4
- `cli.py:117` (float), `budget.py:19-21` checks only `< 0`; `spent + est > nan` is always false. An agent passing an
  unset variable through `float()` or `--budget inf` gets an uncapped atlas run. Test R4: a 1e12 request passes.

### m3 (minor) Any other 4xx on a task POST marks it failed and loses a paid operation
- `api/client.py:246-248` + `journal.py:191-192`: 409/404/400 on a REPOST → `failed`, run continues. Atlas promises
  "same key + same request" (research facts); a REPOST can carry the same key with other asset ids: the input frame's
  depth from images2PosedRGBD is never put in the asset cache (`gen/base.py:155`, only `cache_frames` of generation
  frames, `pipeline.py:158-170`), so a later run uploads it under a new id. If Atlas answers 409/422, the first op's id
  is lost and `--retry-failed` pays again. Fix: treat 409 as stop, cache the input depth.

### m4 (minor) No lock across processes
- `api/client.py:39-40, 62-64` lock is a `threading.Lock`; the docstring (`client.py:6`) promises one task in flight per
  profile. Two `gigasplat run` processes on one project each get a full run budget, a stale journal snapshot and their
  own uploads (same journal key, different raw body → m3).

### m5 (minor) Operations expire; a `submitted` line can become a dead end
- `Operation.expiresAtSecs` exists; a WAIT after expiry gets 404 → `AtlasError` (`client.py:164-165`) uncaught on every
  resume. The obvious "fix" for the user is deleting the journal, which re-POSTs everything (pays again if the
  idempotency retention, U14, has passed).

### m6 (minor) Client errors carry raw response text unscrubbed
- `api/client.py:153, 165, 204` put `r.text` into exceptions; `doctor.py:75-85` scrubs the key, the client does not.
  Only matters if a server or proxy echoes request headers; one `_scrub` in `_send` closes it.

## Checked and sound
- CLI gate: `--backend atlas` without `--profile`/`--budget` exits 2 (`cli.py:126-128`), repeated in `run_scene`
  (`pipeline.py:319-320`) and `default_budget` (`budget.py:25-26`).
- Scene YAML cannot select atlas: `Literal["mock","local"]` + `_no_atlas` (`scene.py:238-247`), presets validate into
  the same model.
- MCP `run` refuses any backend but mock/local before loading (`mcp_server.py:88-90`), has no profile argument; one
  injected token in `scene`/`strategy`/`until`/`work` cannot add both `--backend` and `--profile`.
- Doctor: the only client sits on `GetOnlyTransport` (`doctor.py:35-57`); an explicit transport also turns off env
  proxies, so nothing bypasses it; redirects are not followed; the key is scrubbed from shown text.
- Write-ahead order: `submitting` fsynced before the POST, `submitted` after (`journal.py:75-79, 188-193`).
- 429 / 5xx / transport errors retry with the same key and leave `submitting`/`submitted` for resume
  (`client.py:135-155`).
- `Idempotency-Key` = journal key on every task POST (`client.py:242-245`), 64 hex ≤ 128.
- Keys hash file bytes, not account asset ids; an unknown asset id raises before any POST (`journal.py:25-38`).
- 401/402/403 → `failed` + `RunStopped`, caught and the run stops (`client.py:266-267`, `pipeline.py:425-428`).
- Retry after a terminal failure: new key `sha256(key:attempt)` and a new budget check (`journal.py:180-187`).
- Budget checked before every task POST including REPOST; submitting/submitted/succeeded/failed count as spent.
- A finished scene makes 0 POSTs; a resumed one reuses succeeded keys (existing `test_pipeline_mock`).
- Key never in journal, state.json, report, asset cache or ledger: profile name only.
- `SecretKey` masks repr/str/format and refuses pickle, copy and deepcopy; `Profile` repr shows it masked (`profiles.py:31-69`).
- Upload/download URLs go through the keyless `_raw` client; the auth header is stripped from upload headers
  (`client.py:116, 201-202, 229`).
- API paths are relative to the data-file base URL, so op/asset ids cannot send the key to another host.
- Asset cache is keyed by profile (`assets.py:73-80`): no asset id crosses accounts.
- Socket guard blocks `socket.socket` and `create_connection` (httpx, httpcore, urllib3, asyncio); live tests need
  `GIGASPLAT_LIVE=1` and `--budget`; no live test exists besides the guard self-test; `test_spz` subprocesses are local.
- Free calls are only health, `assets.*`, `operations.*` (data `free`); every task goes through `quote`.
- Chisel slots count 4 per target even for camera-only targets (over-estimate, safe side).

## Not verified
- Atlas behaviour for same key + different body, concurrent same-key POSTs, key retention (U14), operation expiry,
  real per-task prices (U2): no network and no key by instruction.
- Full suite and the slow full-canal L0 (≥ 2 real L0 batches) not run; R1 splits the reduced canal's one L0 batch in
  two the way the L0 plan links batches. Only `tests/review` was run (8 xfailed).

Cost note: most turns went to reading `pipeline.py`/`gen/base.py` to find where request bodies depend on earlier
outcomes; a map of "what goes into each journal key" in `docs/agent-map.md` would have made R1 a two-step check.
