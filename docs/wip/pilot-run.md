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
- [x] 2 rehearse (p1) end to end on the mock (14 s, peak 0.65 GB; `work/pilot/t2_p1/rehearse.log`): copy of the lane
  journal `p1/journal.jsonl` (absent: empty), dummy key, profile t2acc3, backend atlas: paid run sent (1 POST), the same
  command again refused (already sent, prints the result), journal resume without POST, cap 1399 < 1400 refused before
  any POST, no flag held; POSTs in all 1. after: request_report vs his 000-010 and the photo: mock views pass 20, warn
  1, fail 7 (the mock renders his point world; holes), confidence placeholders 28 (the mock returns none).
- [x] 3 draft-build / draft-rehearse (8 s, peak 0.84 GB; `draft_rehearse.log`): 32 frames (21 passing mock views +
  photo + his 10), refine false; red disc in 27_N11-Y90P-45 at (616, 236) r 76 px (5 other frames see the spot), blue
  disc + mask in 26_N5-Y90P30 at (616, 540) (support 4); paid path as in 2 (1 POST, cap 499 refused, held); the fusing
  mock (back-projects the posed frames, drops mask 0) -> 776,734 splats, 6.75 MB SPZ; red share 0.317 appears, blue
  0.0 absent: "mask works" read right. Pictures `rehearse/draft/show/disc_{red,blue}.png` (original | planted | render).
  On the real draft the spots are chosen again from the real passing views (draft-build after the lead's send).
- [x] 4 `tests/test_pilot_t2_p1.py`: 8 passed in 4.6 s (`work/pilot/t2_p1/tests.log`): request-1 body vs schema
  (28 targets, context 6 <= 11, his <= 10, depth + confidence, no mask, enhancePrompt false, seed 52, his prompt,
  local ids only, quote 1120 / 1400; a bad body is caught), pose round trip on his 11 frames (< 1e-6), send /
  draft-send without --paid-send hold (also through main, no client made, no journal), refusal when the journal shows
  the request sent, one POST + refused rerun + journal resume + cap 99 < 100 refused (mock), draft frame limit (40
  views -> 31 + photo = 32; 33 frames rejected), mask only on the planted blue view (0 over the disc, 255 elsewhere,
  colour only inside the disc), disc colour test on synthetic oracle renders (red / blue appear, masked absent, 50 %
  appears, 10 % not). NEG OK for the refusal (mutant c7dbb4b without the `if not paid` hold) and for the frame limit
  (mutant 7178e3a without the 32 cap and check): dangling commits, not on a branch (`neg_refusal.log`,
  `neg_framelimit.log`).
- [x] 5 pilot-checks merged again (c7b1a1c, recalibrated thresholds); rehearse, draft-rehearse and the tests re-run
  with the same results; pushed `pilot-run`.

## P2-R: requests 2-4 (`scripts/pilot/t2_pn.py --plan <dir> --request <n>`, outputs `work/pilot/t2_p<n>/`)
Brief P2-R (22.12.2026), base 0820628. Prices from `scripts/pilot/rate_card.json` (World Labs developer rate card read
22.12.2026, coordinator's update): RGBD 50 for the first target + 10 per further one (RGB 40 + 8), draft 500, refined
5,000; quote = that, the journal books quote x 1.25 = the send cap. Lane spend line = rate-card cost of every succeeded
operation in `work/pilot/t2_*/*/journal.jsonl` (now 820 = request 1 320 + draft 500), the booked caps apart as the worst
case (1900); old journal lines are not rewritten. t2_p1.py stays as it is (its quote is still views x 40).
- [x] P2-1 `t2_pn.py` build / mock / rehearse / send (only --paid-send, --retry-failed) / after: context ids -> photo,
  his-NNN, bought views (latest earlier request that bought it: real/ files + the returned camera); refused at build
  with the reason: failed check, holdout, not bought, bought but not downloaded / not checked, missing files; a target
  already bought and passed is refused; probes / holdout per request (or flagged tree views) carried into plan.json and
  verdict.json (holdout out of context and fusion); seed = next unused (53 for request 2); build refuses once sent.
  plan_i request 2 build: refused, `N2-Y90P0: failed its check in request 1 (verdict fail: free_space ... doubled ...)`.
- [x] P2-2 rehearse request 2 (logs in `work/pilot/t2_p2/`): plan_i refused at build (`rehearse_plan_i.log`, exit 1,
  nothing written). Test plan copy `work/pilot/t2_p2/plan_test` (N2-Y90P0 -> N0-S180P25, the nearest passing request-1
  view not in the context yet): 29 targets + 11 context (5 bought views of request 1), seed 53, quote 330 / 412.5 worst;
  lane journal `t2_p2/p2/journal.jsonl` absent: empty; paid run 1 POST, again refused (already sent), journal resume
  without POST, cap 411.5 refused before any POST, no flag held, POSTs in all 1: PASSED; after on the mock views with
  earlier = his 000-010 + the 27 accepted views of request 1: 20 of 29 pass or warn, 9 fail (the mock renders his point
  world), confidence placeholders 29; 35 s, peak 0.69 GB (`rehearse.log`). Lane line unchanged: 820 cost, 1900 booked.
- [x] P2-3 `tests/test_pilot_t2_pn.py`: 8 passed in 1.6 s (`work/pilot/t2_p2/tests.log`): context mapped to bought
  files (asset paths, returned camera with None fields dropped, context_map, seed 53 kept on rebuild, quote 70 / 87.5);
  failed view refused, nothing written; not bought / failed / bad his id in one refusal, holdout, not checked, not
  bought yet; probe and holdout flags in plan.json, a probe outside the views refused; rate-card quote (1 target 50 /
  62.5, 28 targets 320 / 400, RGB 40 and 256); lane cost 820 / 1900 and a failed draft not counted; send held without
  --paid-send (also through main, no client, no journal); one POST + refused rerun + journal resume + build refused once
  sent + cap 74 < 75 refused (mock). NEG OK for the failed-view refusal vs mutant 9f18577 (the check disabled; a
  dangling commit, not on a branch; `neg_failed_view.log`).

## For the lead (the paid steps; from `C:\dev\gigasplat-wt\pilot-run`, request 1 is built in work/pilot/t2_p1/p1)
1. `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 --
   C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/pilot/t2_p1.py send --paid-send --budget 1400`
   (then `after` runs by itself: request_report, `p1/verdict.json`, `p1/report/report.html`).
2. same prefix + `scripts/pilot/t2_p1.py draft-build`, then same prefix + `scripts/pilot/t2_p1.py draft-send
   --paid-send --budget 500` (then `draft-after`: `draft/report.json`, `draft/show/disc_{red,blue}.png`).

3. Request n >= 2 (after request n-1's `after`; plan = `C:\dev\gigasplat-wt\walk-plan\work\t2\plan_j\<B77|B62>` once it
   exists): same prefix + `scripts/pilot/t2_pn.py rehearse --request n --plan <dir>`, then `... t2_pn.py build --request
   n --plan <dir>`, then `... t2_pn.py send --request n --paid-send --budget <the worst case build printed>` (then
   `after` runs by itself: `p<n>/verdict.json`, `p<n>/report/report.html`). A context refusal at build goes back to the
   planner (plan_i request 2: N2-Y90P0 failed in request 1).

## Not verified (no real POST from this lane)
- P2-R: the plan_j schema of `probes` / `holdout` is assumed (per request lists of view ids or dicts with id / view, or
  flagged tree views, or a dict-form requests.json); `t2_pn.py mock` was not run on the lane (request 2 of plan_i is
  refused at build; its paid path is the one the rehearsal and the tests ran); the rate card numbers are the
  coordinator's reading of the settings page, not read here; t2_p1.py still quotes views x 40 (left as it is).
- The real answer: base64Outputs true as in his walk (28 frames inline: a large operation body); confidence maps come
  back (the mock gave none, `after` writes all-ones placeholders only when missing and lists them).
- The real draft SPZ is read as the rub world of the posed frames (S17 G2 holds it for PLY; SPZ not checked); the
  mask PNG is 8-bit 0 / 255 (0 = remove; any reading of 1 / 255 as keep works); the render is the numpy oracle
  (nearest disc, no alpha), so the shares are a presence test, not a picture match.
- Not ported from growth_round1: the 403 CONTENT_POLICY drop of an optional asset and resend (a 403 stops the run;
  nothing is charged without an operation).

## Cost notes
- 2026-12-22, P1-R (~32 calls, all 5 steps): most turns went to reading the paid path across growth_round_n,
  growth_round1.run_request, the client, journal, budget, mock and the planner-frame chain before writing one script.
  Cheaper: an agent-map section for the paid path (run_request -> run_task -> J.execute, mock hooks, the rub <->
  planner chain `walk_plan.rub_to_plan`) so a runner can be written from the map.
- 2026-12-22, P2-R (~22 calls, all 3 steps): most turns went to reading t2_p1.py whole (1048 lines) to reuse its helpers;
  the mutant commit for the NEG of a new file took one call with a temp index. Cheaper: a short index of t2_p1's
  reusable functions at its top, and neg_control accepting a patch file for new-file mutants.
