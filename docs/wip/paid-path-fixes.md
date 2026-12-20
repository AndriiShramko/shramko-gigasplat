# S10 paid-path fixes (branch review-paid-path)

Input: `docs/wip/review-paid-path.md` (B1, M1-M4, six minors) and `tests/review/test_review_paid_path.py`.
Each fix removes its xfail mark (or adds a test where the review had none) and has a negative control.

## Status

- [x] B1 backend and profile in the L0 key, cache keys and journal keys (R2 + R2b pass, NEG OK)
- [x] M1 frozen logical steps (`--retry-failed` resends only failed steps) (R1a, R1b, new M1 unit test pass, NEG OK)
- [x] M2 `--budget` cumulative per project and profile, `status` shows spent / budget (R6 passes: 2 runs, NEG OK)
- [x] M3 unknown prices need `--accept-unknown-prices` (new M3 test passes, NEG OK)
- [x] M4 test guards installed in `pytest_configure` (R5 passes, module fixture opening a socket fails; NEG OK)
- [x] m1 poll submitted operations before any budget check; refused re-POST keeps its credits (R3 + new poll test,
  NEG OK both)
- [x] m2 `--budget` finite and > 0 (R4 passes, CLI exit 2 for nan/inf/0/-5; NEG OK)
- [x] m3 4xx on a re-POST: `needs_check`, never resent (new test, NEG OK)
- [x] m4 one lock file per project (new test: live pid refused, dead pid taken over; NEG OK)
- [x] m5 expired operation: `expired`, charge unknown, run stops (new test, step wait and resume poll; NEG OK)
- [x] m6 client error text scrubbed of the key (new test: 400 and 5xx echoes; NEG OK)
- [x] whole suite: default 346 passed, 2 skipped in 36.25 s; `-m slow` 34 passed in 240.20 s; STATUS.md line; branch
  pushed. Not verified: Atlas behaviour itself (409 on a re-POST, 404/410 on expiry, real prices), no network or key
  by instruction. First default run: 348 passed, 2 skipped in 53.2 s
  (> 45 s: the review's whole-run tests cost ~17 s), so the 7 tests that run whole mock scenes are `slow` and
  `tests/review/test_paid_path_units.py` checks B1, M1, M2, M3, m4 at unit level by default (NEG OK vs 5258835).

## Choices

- lead: B1 the backend id and the profile name (never the key) are in `l0_hash`, every journal key
  (`idem_key = sha256(backend \n profile \n task \n canonical body)`) and the asset cache key; the L0 `state.json`
  records backend and profile and is refused on mismatch; a paid run refuses a PLY input whose `manifest.json` (beside
  it or one folder up) names another backend. The manifest gained a required `backend` field for that.
- lead: M1 a logical step is frozen once submitting, submitted or succeeded. Step id = scope + level + request id
  (scope `L0@<l0_hash>` for L0 steps, shared by every scene on that L0; `<scene>@<scene_hash>` otherwise, so a changed
  scene never reuses old outputs), matched with backend and profile. Choice: a `submitting` step whose body changed is
  not POSTed at all (the first body is not stored, so its key cannot be resent safely); it gives no output.
  A refused retry of a failed step stays failed without `--retry-failed`.
- lead: M2 `--budget` caps spent (last journal line per key in a spending state, this backend and profile, every
  scene of the project) + next estimate. Choice: the run prints `credits: spent X of --budget Y` at start; `state.json`
  keeps the last budget so `status` shows `credits: spent X / budget Y`; the cap is named `budget` (was `run budget`).
- lead: M3 an atlas run whose plan (L0 + levels up to `--until`, generation and recon requests) has a task without a
  published price is refused (exit 1, nothing sent) unless `--accept-unknown-prices`; then it prints the bound used
  (40 credits per slot) and a line to read the World Labs balance before and after the run.
- lead: real prices are calibrated in E0/E1 from the dashboard balance (read before and after) and written to the
  dated data file (`gigasplat/data/worldlabs_api.json` via `tools/build_api_data.py`, U2).
- lead: M4 `pytest_configure` patches `socket.socket`, `create_connection`, `socketpair` and points
  `GIGASPLAT_PROFILES` at an empty temp file for the whole session (`pytest_unconfigure` restores); the function
  fixture only re-asserts them, and gives real sockets and profiles back to `live` tests when GIGASPLAT_LIVE=1 and
  `--budget` were set at start.
- lead: m1 `run_scene` calls `AtlasClient.settle_submitted` right after the client is made: every key whose last line
  is `submitted` (this backend and profile, any scene of the project) is waited on and gets its final line before
  the first budget check. A budget refusal of a re-POST writes no `refused` line (the key stays `submitting`, counted).
- lead: m2 `--budget` must be a finite number > 0 for every backend: CLI exit 2, `run_scene` RunError,
  `default_budget` ValueError. This contradicts D20's "`--budget 0` refuses the first task": 0 is now refused before
  any task (still 0 POSTs); tests and the spec example use `--budget 1` for "refused at the first task POST".
- lead: m3 any 4xx answer to a re-POST (a `submitting` key sent again) writes `needs_check` (op id of the step kept if
  any line had one), counted as spent, never resent (not even `--retry-failed`). Choice: the run goes on without that
  step's output, as with a failed one; 401/402/403 still stop it. Also the posed input frame (incl. its depth) goes
  into the asset cache, so a resumed L0 does not upload the depth under a new id (not tested separately: the mock
  backend has no asset cache).
- lead: m4 `run_scene` takes `work/<project>/run.lock` (pid, host, start time; `O_CREAT|O_EXCL`) before reading any
  state and releases it in `finally`. Stale = same host and the pid is not alive (Windows: OpenProcess +
  GetExitCodeProcess, never `os.kill`), or an unreadable lock older than 30 s; a lock of another host is never
  taken over (the message names the file to delete).
- lead: m5 a wait (in the step or in the resume poll) answered 404 or 410 writes `expired` (counted as spent) and
  raises `RunStopped` with "expired, charge unknown … never resent; check the World Labs dashboard". Choice: later
  runs hold the step (no output, message printed) and go on; no flag resends it. `Operation` has no expiry field in
  our models, so only the server's 404/410 is used.
- lead: m6 every client error text (`_call` 4xx, `_send` 5xx/timeout detail, upload) goes through `scrub`: the key
  itself and any token of the key's format become `<key>`. Format = the key's letter prefix up to `_`/`-` (first 9
  characters) + at least min(16, rest) characters of its alphabet; a key without such a prefix: any run of its
  alphabet at least as long as the key.

## Cost notes

- 2026-12-20 S10: most turns went to negative controls that had to be redone (the script's `python` resolved to the
  system Python without the venv's packages; one test passed on old code because two scenes had the same bodies)
  and to the default-suite time (the review's whole-run tests pushed it to 53 s). Passing the venv python's full path
  in the test command from the start, and writing each finding's unit-level test first (whole-run tests `slow` from
  the start), would have saved about 6 turns.
