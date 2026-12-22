# Lane pilot-run: P1 of the paid pilot on «тест 2» (request 1 and the draft fusion), rehearsed on the mock

Branch `pilot-run` from walk-plan 2c78cee, pilot-checks merged (668f539). Brief P1-R (22.12.2026). Method: vault skill
`gigasplat/references/pilot.md` (P1). Script `scripts/pilot/t2_p1.py`; outputs `work/pilot/t2_p1/` (not in git).
No real POST to World Labs from this lane: send and draft-send are run by the lead only.

Inputs (read only): `C:/dev/gigasplat-wt/walk-plan/work/t2/plan_i/` (requests.json request 1 = 28 views, context
photo + his 001-005; tree.json cameras in the planner frame), `C:/dev/gigasplat-wt/web-import/work/web_t2/` (frames
000-010, cameras.json, depth, confidence, his 10 atlasGenerate bodies: one prompt, enhancePrompt false, returnDepth
true, base64Outputs true, seeds 42-51, numSteps null). Account: profile `t2acc3` bound to the variable named in `GIGASPLAT_KEY_ENV` (set in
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

## P3-R: a request of several operations, one at a time (`t2_pn.py --operation k`, outputs `work/pilot/t2_p<n>/p<n>_o<k>/`)
Brief P3-R (22.12.2026), base 1cacf16; the context rebuild is walk-plan's `scripts/proto/t2_ops_context.py` (commit there).
Operation numbers are 1-based as plan_k lists them; request 3 goes out in the order 2 (21 views), 1 (5), 3 (5).
- [x] P3-1 `t2_pn.py --operation k` (build, mock, rehearse, send, after): own folder, journal (step `t2/p3/o<k>/..`), request
  id `t2-p3-request3-op<k>`, seed, quote, cap (x 1.25), verdict; the checked operations count as bought for the contexts,
  the target check and `after`'s earlier frames, and for later requests. Refused: such a request without `--operation`;
  an operation while an earlier one has no verdict; an operation after the first without `--context-file`; a context file
  whose verdict hashes are not those on disk (older than a check), of another requests.json or other targets; the same
  again at send (a verdict or the file changed after the build). `plan.json` records the file's path and sha1. "Older" is
  strict: operation 3 needs a file made after operation 1's verdict too, so the rebuild runs twice (free, 15-25 s).
- [x] P3-2 Rehearsal of request 3 on the mock in the real order (`rehearse --chain`: the earlier operations are the
  rehearsed ones, `rehearse_ops/`; logs `work/pilot/t2_p3/*.log`; lane journals absent: empty): 1 POST for each operation,
  again refused, resume without POST, cap - 1 refused, no flag held: PASSED x 3; 250 + 90 + 90 = 430 credits by the rate
  card (caps 312.5 + 112.5 + 112.5). Operation 1 without a file and operation 3 with the file made before operation 1's
  verdict: refused. Rebuild after operation 2 (16 of 21 mock views accepted): 2 of 11 context frames of operation 1 and 4
  of 11 of operation 3 changed (6 of 22); after operation 1 operation 3's stayed the same; the rule holds with 11 frames.
  Whole chain 77 s, peak 1.27 GB. The mock's views are not Atlas's: the real numbers will differ.
- [x] P3-3 `tests/test_pilot_t2_pn.py` 14 passed (6 new) + `test_pilot_t2_p1.py` 8. NEG OK against 1cacf16 (the 6 new fail,
  the 8 old pass) and against six mutants of the gates (`neg_base.log`, `neg_mutants.log`). Plans without operations: the
  base runner and this one write the same request.json / plan.json / quote.json for plan_j's and plan_test's request 2.

## P4-R: the paired test "does the judging frame in the context fix the failure?" (`t2_test.py`, outputs `work/pilot/t2_test1/`)
Brief P4-R (22.12.2026), base 5a81e64. Reads the bought requests 1-3; nothing is sent from here.
- [x] P4-1 `t2_test.py` build / mock / rehearse / send / after on t2_pn.py's paid path (`plan["step"]`, `plan["command"]` are new
  there); `t2_rule_cost.py` (what the rule would cost); `tests/test_pilot_t2_test.py`.
- [x] P4-2 Built, rehearsed, tested. Six targets, the same cameras, prompt, parameters and new seed 55 in both arms (request 2: N4-Y270P0,
  N1-Y315P0, N7-Y0P-45; request 3 operation 2: K27-Y0P0, K45-Y270P-45, K47-Y270P-45). 57 accepted frames judge (70 less the 13 that never had
  a checked pair; the reports give the same 13 as the coordinator's list).
  A = the old contexts of the two requests cut to 11: the 3 frames both had, then those that see most of one of their own targets (a dropped
  frame sees <= 10 % of any own target). No frame a target failed against is in A. N11-Y90P-45 is the only one of the 13 in the old contexts; kept.
  B = the photo + his judges first (none of his frames judges these six; the photo sees most of each target any of his frames sees), then the
  frames a target failed against, then by overlap: 15 of 17 judge pairs inside. Outside: N3-Y135P-45 for N7-Y0P-45 (0.22, no slot),
  N7-Y135P-45 for K45-Y270P-45 (0.27, its camera is 0.39 m from the target N7-Y0P-45; the planner keeps 0.5 m because of Atlas 422).
  Left out: the 10 other failed views, reasons in `table.md`. Quote 100 + 100, cap 250.
- [x] P4-3 The measure, fixed in `plan.json` before any send: failed targets in A less failed targets in B, unchanged thresholds, judged only by
  frames that form a checked pair in BOTH arms (a target without one is left out, it is no pass: found on the mock, where 5 of 6 targets
  had no checked pair and read as "luck"). net >= 3: B better; <= 2 of 6 fail in both: luck; >= 4 of 6 in both, |net| <= 1: not the context.
  Power (40,000 runs, 2 s): P0d's effect shows as "B better" in 18-19 % of tests, the missing frame as the only cause in 92 %; false alarm 2-5 %.
- [x] P4-4 Mock rehearsal PASSED (`rehearse.log`): 2 POSTs, one per arm; the same command again 0; cut after A: B only; cap 249 refused; no flag
  held. Tests: 11 new, 33 passed with the two older runner files (`tests.log`); the old failed views read 6 of 6 failed against the named
  frames. NEG OK against six mutants and against t2_pn.py at 5a81e64 (`neg_mutants.log`).

If B wins, the planner's rule (nothing of it is built): every accepted frame that had a checked pair of its own and shares >= 0.2 of the view,
both ways, with a target stands in that target's context, his frames first, then by overlap, the photo always in; no context camera within
0.5 m of a target; targets whose frames do not fit into 10 + the photo go into another operation (+40 credits each); a target with more than 10
such frames takes the 10 best. Cost (`t2_rule_cost.py`, `rule_cost.json`): held operations 1 and 3 of request 3: 2 operations, 180 credits, as now;
the 9 failed directions: 4 operations, 250 credits (3 and 180 without the three that are in this test). K22-Y90P30 (13 frames) and K20-Y135P30
(11) do not fit even alone. The held ones are predicted: on the 9 failed views the prediction found 30 of 47 frames, so an operation more
(+40) is possible in each part.


## P5-R: the state "unchecked", the next batch (`t2_pn.py --request n --plan DIR`, `t2_pairs.py`)
Brief P5-R (22.12.2026), base 3b7be36, `origin/pilot-checks` 0bc1794 merged (rule P0e). Mock only, nothing was sent.
- [x] P5-1 Consumers of the verdict (`t2_p1.py`, `t2_pn.py`, `t2_test.py`): an `unchecked` view is in no context, in no
  fusion, judges nothing, is not among `failed`, and has a line of its own in `after` and in every "existing result".
  A target with the id OR the camera (0.05 m, 3 deg) of an unchecked view is refused unless the plan has `"rebuy": [ids]` in
  the request or the operation; `rebuy` never buys an accepted view again; a failed direction is free to buy as before.
- [x] P5-2 `after` on a request checked before P0e leaves `verdict.json` and `report/` as they are and writes `verdict_v2.json`
  and `report_v2/`; contexts, fusions, hashes and the paired test read v2 when it is there. Done for the bought ones
  (accepted counts the holdout that passed; it still goes nowhere):
  | request | accepted | pass / warn | unchecked | fail |
  |---|---|---|---|---|
  | 1 | 21 | 8 / 13 | 6 | 1 |
  | 2 | 19 | 8 / 11 | 3 | 6 |
  | 3 operation 2 | 8 | 1 / 7 | 3 | 10 |
  The hashes of the old verdicts, journals, bodies and cameras did not change (`work/pilot/p5r_before.sha1`).
- [x] P5-3 `after` prints and keeps (`pairs` in the verdict) the failure rate per PAIR: partner in the context / not in the
  context / same request; one-sided geometry vetoes and copies apart. Request 2: 2 of 42 / 8 of 37 / 0 of 30; request 3
  operation 2: 4 of 34 / 8 of 26 / 4 of 26. With request 1 that is 7 of 100 inside and 16 of 63 outside (P0d had 7 of 104: four
  pairs were with N11-Y90P-45, now unchecked). `prediction.json` of the plan is copied into the operation's folder at build
  (fixed before the send); `after` prints its numbers and holds the failed pairs with earlier frames of the batch so far
  against the first whole number under a key with "separat" (`{"separating_count": 9}`); another shape is printed, never an error.
- [x] P5-4 A new plan of a partly sent request is a batch of its own: `--request 3 --plan .../plan_l` works in
  `work/pilot/t2_p3_l/p3_o<k>`, request ids `t2-p3-request3-l-op<k>`, operations numbered from plan_l's list; plan_k's
  operation 2 counts as bought and can be neither sent again nor rebuilt. With two batches every stage needs `--plan`.
  Refused: a plan changed after the build, operations of one batch from two versions of requests.json, two plan folders of one name.
  As `--request 4` (walk-plan's `t2_plan_l.py` says it goes out as 4) the same plan works in `t2_p4/p4_o<k>`.
- [x] P5-5 Rehearsed with plan_k's operations 1 and 3 as a plan of their own (`t2_p3/plan_standin`, logs `t2_p3/p5r_rehearse_*.log`):
  1 POST each, again refused, resume without POST, cap - 1 refused, no flag held: PASSED x 2, 10 and 12 s, peak 0.68 GB; also as
  request 4. plan_k's old context of operation 1 is refused (N22-Y315P30 is unchecked): the stand-in went without it.
- [x] P5-6 The key: `GIGASPLAT_KEY_ENV` names the variable that holds it; unset = the send refuses before a client is built.
- Tests: `tests/test_pilot_t2_batch.py` 9 new, with t2_p1, t2_pn, t2_test and unchecked 49 passed; NEG OK against 3b7be36
  (9 of 9 fail) and against 16 faults put in one at a time (`work/pilot/p5r_mutants.log`).
- `t2_test1` was built again under the new verdicts (arm A lost N11-Y90P-45, which came back unchecked); still not sent.

## L1: the loop, batches back to back (`scripts/pilot/t2_loop.py`, outputs `work/pilot/loop/`, rehearsals `work/pilot/loop_rehearsal/`)
Brief L1 (22.12.2026), base ece36b2; the contract of three lanes: plan -> show -> send -> check -> show -> next, no model in between. Mock only.
- [x] L1-1 `t2_loop.py run | rehearse | status`; every step a subprocess in its worktree under memguard (2.5 GB, waits up to 15 min for 1.5 GB free),
  state.json before and after every step, one line per step with its time (log.txt). `t2_pn.py`: `--no-after`, `--mock-root` (a marked copy of
  work/pilot only), a later `after` keeps the loop's verdict_v2.json up to date. `t2_loop_context.py`: walk-plan's context command with the loop's batches.
- [x] L1-2 Cycle 1 is a batch sent by hand (`--adopt work/pilot/t2_p3_l`: read only, counted from its journals: 1,390 + 470 = 1,860 by the rate card)
  or a plan that exists (`--first-plan`). state.json "bought" also gets what was sent by hand. It does not plan over an operation without a verdict.
- [x] L1-3 Money: rate card of everything the loop did not send + quote x 1.25 of everything it sent + that of the next one <= cap_total; the file is
  read before every send. Directions that failed twice (same id or camera) and unchecked ones without a judge are cut out of the plan (a copy `<plan>_cut`).
- [x] L1-4 `tests/test_pilot_t2_loop.py` 32 passed; 36 faults put in one at a time, in a copy of the lane: each makes its test fail (`l1_mutants_1.log`: 35, the
  36th after its test was made sharper).
- [x] L1-5 Rehearsal on the mock, plan_l adopted + 3 cycles of made-up plans, 15 operations, 558 s (`l1_rehearse.log`): held without approval.json (0 POSTs), cut
  between send and check and continued (1 POST per operation), stopped at two bad batches and went on with --reviewed; the files of t2_p3_l unchanged.
  Steps, mean (longest) s: context 10 (37), rehearse 34 (48), build 1.4 (2.2), send 3 (6, mock), check 17 (44). Before that plan_l itself as
  `--first-plan`: 5 operations in 3.1 min (`l1_rehearse_first_plan.log`). On the mock nearly every view fails (it shows his point world next to real frames).
- [x] L1-6 One cycle with walk-plan's real `t2_plan_next.py` (4ffd608 + its uncommitted work) after plan_l, sends on the mock (`l1_rehearse_real_plan.log`): plan 245 s
  (180 s before; that lane makes it faster), request 4 = 27 views in 2 operations (18 + 9), 350 credits, 437.5 at worst; the runner takes it as it is.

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

4. Request 3 of plan_k = three operations (only `send --paid-send` costs: 250, 90, 90). In PowerShell:
   `$V = "C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe"; $P = "C:\dev\gigasplat-wt\walk-plan\work\t2\plan_k"`
   `function G { & $V -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- $V -X utf8 @args }`
   a. `cd C:\dev\gigasplat-wt\pilot-run`
      `G scripts/pilot/t2_pn.py build --request 3 --operation 2 --plan $P`
      `G scripts/pilot/t2_pn.py send --request 3 --operation 2 --paid-send --budget 312.5` (`after` runs by itself)
   b. `cd C:\dev\gigasplat-wt\walk-plan; G scripts/proto/t2_ops_context.py --plan $P --request 3`
      -> `$P\context_r3_after_o2.json` (use the name it prints; read whether it says the rule is not satisfied)
   c. `cd C:\dev\gigasplat-wt\pilot-run; $F = "$P\context_r3_after_o2.json"`
      `G scripts/pilot/t2_pn.py rehearse --request 3 --operation 1 --plan $P --context-file $F` (mock, free)
      `G scripts/pilot/t2_pn.py build --request 3 --operation 1 --plan $P --context-file $F`
      `G scripts/pilot/t2_pn.py send --request 3 --operation 1 --paid-send --budget 112.5`
   d. as b again -> `$P\context_r3_after_o2_o1.json`; then as c with that file and `--operation 3`.
   When `after` stops half way: `G scripts/pilot/t2_pn.py after --request 3 --operation k` (free GETs). `requests.json` must
   not change between a and d (the files carry its hash).

5. The paired test (P4-R), only after the maintainer's yes; it is built, both arms together cost 200, cap 250. In PowerShell:
   `cd C:\dev\gigasplat-wt\pilot-run; $V = "C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe"`
   `& $V -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- $V -X utf8 scripts/pilot/t2_test.py send --paid-send --budget 250`
   A, then B, then `after` by itself (`result.md`, `result.json`). Cut half way: the same command again (a sent arm is never posted twice).
   A new verdict of requests 1-3 makes it refuse: `... t2_test.py build` first (free).

6. The corrected batch (plan_l; P5-R). `$P` = its folder, `$N` = 3 (or 4, whatever its requests.json says), k in the order
   build names. `GIGASPLAT_KEY_ENV` has to be set in that window to the name of the variable that holds the key.
   `cd C:\dev\gigasplat-wt\pilot-run` and the function `G` of step 4
   `G scripts/pilot/t2_pn.py rehearse --request $N --plan $P --operation k` (mock, free)
   `G scripts/pilot/t2_pn.py build --request $N --plan $P --operation k` (prints the worst case = the cap)
   `G scripts/pilot/t2_pn.py send --request $N --plan $P --operation k --paid-send --budget <that cap>`
   From the second operation on rehearse and build also take `--context-file F`, made by walk-plan's `t2_ops_context.py --plan $P
   --request $N --ops C:\dev\gigasplat-wt\pilot-run\work\pilot\t2_p3_l` (for request 4 `t2_p4`, the default). The file has to list
   every bought folder, plan_k's `t2_p3\p3_o2` too, or the runner refuses it as older than that verdict.
   A plan of one operation: the same without `--operation`. Step 4 (plan_k's operations 1 and 3) is replaced by this.

7. The loop (L1). `$env:GIGASPLAT_KEY_ENV` = the name of the key's variable; approval.json = `{"cap_total": N, "words": "..."}` in `work/pilot/loop/`, N over
   the whole lane (1,860 before cycle 2; a cycle of 27 views is about 590 at worst). From `C:\dev\gigasplat-wt\pilot-run`:
   `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/pilot/t2_loop.py run --adopt work/pilot/t2_p3_l`
   The same command again continues after any stop; `... t2_loop.py status` reads only. plan_l counts as the first bad batch (14 of 27 failed or
   unchecked), so one more such batch stops the loop; `--reviewed` starts that count anew. Remove approval.json to hold it before the next send.

## Not verified (no real POST from this lane)
- `tests/test_pilot_t2_test.py`: 6 errors since plan_l was bought (its list of views without a checked pair is fixed in `t2_test.py`; L23-Y240P-45 is new);
  not touched here, the paired test was never sent.
- L1: a real send from the loop; the real show command inside it (rehearsed with a stand-in, the t2 window is the maintainer's); the show command
  reads only verdict_v2.json, the hand-sent folders of t2_p3_l have verdict.json: without a copy it leaves plan_l's views out of the picture.
- P5-R: plan_l was not there yet: the runner was tried on the stand-in and on made-up plans; the shape of its `prediction.json`
  and the use of `rebuy` are this lane's proposal; walk-plan's `t2_ops_context.py` was not run on a batch folder.
- P4-R: a real answer; whether Atlas really refuses a context camera 0.39 m away (0.53 m was accepted); the power model holds the overlaps of the
  old rolls: a new roll with other depth can push a pair of 0.20-0.22 (7 of the 17) under the 0.2 limit, then it is not judged.
- P3-R: a real answer for an operation; `t2_pn.py mock --operation k` was not run on the lane (nothing is built there; the
  rehearsal and the tests ran the paid path); the runner does not refuse a context file that names rule misses, it prints
  them (the lead decides); request 4 needs request 3's operation folders added to walk-plan's `t2_run.BOUGHT`.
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
- 2026-12-22, P3-R (~17 calls, all 5 steps, both lanes): most of the context went to reading `t2_pn.py`, `t2_plan_k.py` and
  `walk_context.py` whole; the chain rehearsal in one script (77 s) and one edit script per file kept the calls low.
  Cheaper: the agent map now has the paid path; a rebuild that reads only the operations left would not need them.
- 2026-12-22, P4-R (~20 calls): most of the context went to reading the check code, the runner and walk-plan's context code whole, and to two
  rebuilds of the contexts (a distance rule tested on overlapping pairs only; the late rule about unchecked views). Cheaper: a measured table of
  every failed view against every accepted frame kept by the check itself, and one stray `cat` less (it hung a command).
- 2026-12-22, P5-R (~19 calls): most of the context went to reading `t2_pn.py`, `t2_test.py` and their tests whole, and to a second
  reading of outputs over the display limit; edits went as scripts of exact replacements, the faults as one script. Cheaper: the
  prediction's format agreed with the planner's lane before both sides write it.
- 2026-12-22, L1 (~32 calls): most turns went to waiting for rehearsals under low RAM and to the change of the start (plan_l was sent by hand while this was
  made). Cheaper: the state of the lane and the commands' arguments (`--state`) fixed in the contract before three lanes start.
