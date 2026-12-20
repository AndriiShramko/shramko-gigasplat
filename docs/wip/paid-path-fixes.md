# S10 paid-path fixes (branch review-paid-path)

Input: `docs/wip/review-paid-path.md` (B1, M1-M4, six minors) and `tests/review/test_review_paid_path.py`.
Each fix removes its xfail mark (or adds a test where the review had none) and has a negative control.

## Status

- [x] B1 backend and profile in the L0 key, cache keys and journal keys (R2 + R2b pass, NEG OK)
- [x] M1 frozen logical steps (`--retry-failed` resends only failed steps) (R1a, R1b, new M1 unit test pass, NEG OK)
- [ ] M2 `--budget` cumulative per project and profile, `status` shows spent / budget
- [ ] M3 unknown prices need `--accept-unknown-prices`
- [ ] M4 test guards installed in `pytest_configure`
- [ ] m1 poll submitted operations before any budget check; refused re-POST keeps its credits
- [ ] m2 `--budget` finite and > 0
- [ ] m3 4xx on a re-POST: `needs_check`, never resent
- [ ] m4 one lock file per project
- [ ] m5 expired operation: `expired`, charge unknown, run stops
- [ ] m6 client error text scrubbed of the key
- [ ] whole suite (default and `-m slow`), STATUS.md line, push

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

## Cost notes
