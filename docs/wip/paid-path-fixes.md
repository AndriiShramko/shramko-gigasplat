# S10 paid-path fixes (branch review-paid-path)

Input: `docs/wip/review-paid-path.md` (B1, M1-M4, six minors) and `tests/review/test_review_paid_path.py`.
Each fix removes its xfail mark (or adds a test where the review had none) and has a negative control.

## Status

- [x] B1 backend and profile in the L0 key, cache keys and journal keys (R2 + R2b pass, NEG OK)
- [ ] M1 frozen logical steps (`--retry-failed` resends only failed steps)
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

## Cost notes
