# Lane pilot-run: P1 of the paid pilot on «тест 2» (request 1 and the draft fusion), rehearsed on the mock

Branch `pilot-run` from walk-plan 2c78cee, pilot-checks merged (668f539). Brief P1-R (22.12.2026). Method: vault skill
`gigasplat/references/pilot.md` (P1). Script `scripts/pilot/t2_p1.py`; outputs `work/pilot/t2_p1/` (not in git).
No real POST to World Labs from this lane: send and draft-send are run by the lead only.

Inputs (read only): `C:/dev/gigasplat-wt/walk-plan/work/t2/plan_i/` (requests.json request 1 = 28 views, context
photo + his 001-005; tree.json cameras in the planner frame), `C:/dev/gigasplat-wt/web-import/work/web_t2/` (frames
000-010, cameras.json, depth, confidence, his 10 atlasGenerate bodies: one prompt, enhancePrompt false, returnDepth
true, base64Outputs true, seeds 42-51, numSteps null). Account: profile `t2acc3` bound to `WLT_API_KEY_3` (set in
HKCU\Environment; read into the process only by the paid stages; no profiles.toml entry needed).

Decisions: seed 52 (the next after his 42-51, as growth rounds did with 59); target cameras = plan_i c2w through the
inverse of `walk_plan.rub_to_plan` (pure rotation, frame_fix of plan_i = tree_his.json), intrinsics of his frame 001
(1280 x 720, fx 948.58, hfov 68.01 = the plan's 68.014); quote = views x 40, worst +25 % for depth; the journal books
the worst case and the send cap is the worst case. Each paid request has its own journal (`p1/journal.jsonl`,
`draft/journal.jsonl`) so the draft cap is 500 on its own; the cost line sums both against the 10,000.

## Status
- [x] 1 Worktree, merge pilot-checks; `t2_p1.py` build / mock / send (held without the flag): request 1 = 28 targets
  + 6 context, quote 1120 normal / 1400 worst; mock: 1 POST for two runs, body passed the OpenAPI check.
- [ ] 2 rehearse (p1) end to end on the mock with the lane journal path; after = request_report + verdict.json
- [ ] 3 draft-build / draft-rehearse (fusing mock that honours the mask) / draft-after (disc test)
- [ ] 4 tests + NEG (refusal, frame limit)
- [ ] 5 push

## Cost notes
