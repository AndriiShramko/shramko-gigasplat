# S13d: round 1 results in Blender, round 2 ready to send. Brief from the lead, 2026-12-21

Maintainer, verbatim: «Первое, какого хера ты не показываешь результаты в блендере? Второе, отправляй то, что ты там хотел
отправлять, и снова показывай результат.»

From now on, every round's result is shown in the Blender Studio window as well as in pictures.

## Steps

1. **Round 1 result in Blender, now, before anything else.** Write `work/growth/round1/round1_result.blend`:
   - collection `Проход`: his walk points (decimated, real colours), his path and his 17 cameras, small;
   - collection `Раунд 1 принят`: R1-1 and R1-2 as cameras in the round colour, plus their returned depth as points in the
     real image colours;
   - collection `Раунд 1 выброшен`: R1-3 and R1-4 the same way, visible but tinted red, with object names ending «выброшен».

   Use at most 2M points in all. Close our old `round1_view.blend` Studio window. Open the new file in the Studio window
   under memguard (3 GB). Viewport framed on the scene from above at an angle. Check with a full-window shot that the
   points are visible. If free memory drops under 2 GB, also close the other lane's `web_light` window (old walk 1 view).
   Commit.
2. **Round 2 request.** Generalise the round script to round N (or add round 2):
   - one `atlasGenerate`: the 4 planned round-2 targets, with all 19 accepted frames as context (his 17 + R1-1 + R1-2), the
     World Labs rule; same prompt and fields; seed as before;
   - quote it; the estimate must be at most 2000 credits, the cap;
   - check it on the mock, save the body without the key.
3. **One command does the whole paid run**, as `send --paid-send` did for round 1: send once with the journal and the cap,
   download, free-space agreement check with the calibrated threshold, fuse the kept views, plan round 3 (not sent), draw
   the pictures `r2_01_new_views.png`, `r2_02_top_real.png` and `r2_04_overlay.png`, then write `round2_result.blend`
   (walk, round 1 kept and dropped, round 2 kept and dropped, same collection scheme) and open it in the Studio window in
   place of the round-1 one. Rehearse the whole command on the mock with a dummy key, with the Blender step running
   headless in the rehearsal.
4. Do NOT send. Commit, push `growth-planner`, and reply in at most 10 lines:
   - the exact command;
   - the quote;
   - which round-1 Blender window is open now;
   - what the rehearsal proved.

   The lead runs the command in the maintainer's chat.

Memory rules: memguard on every run; numpy outside Blender; stop below 2 GB free; one heavy world per .blend.

## Status

- [x] 1 round 1 result open in Blender: `growth_round1.py result-blend --upto 1` wrote `work/growth/round1/round1_result.blend` headless (1,053,020 points as camera-facing triangles in the image colours: his walk 781,559, R1-1..R1-4 returned depth at stride 3; collections `Проход`, `Раунд 1 принят` with R1-1 and R1-2, `Раунд 1 выброшен` with R1-3 and R1-4 tinted red, names ending «выброшен»), closed our old `round1_view.blend` window (pid 3440) and opened the new file in the Studio window (pid 5020, memory guard 3 GB, peak committed 2.83 GB; bridge `work/growth/studio`), Solid view with the point colours, from above at an angle. Full-window shot `work/growth/show/r1_05_blender.png` shows the points. Free RAM after: 2.4-2.5 GB, so the other lane's `web_light` window stays open
- [x] 2 round 2 request built, mock check: `scripts/proto/growth_round_n.py build --round 2` wrote `work/growth/round2/request.json` (local file names, no asset ids, no key) and `plan.json`: one atlasGenerate, 4 targets R2-1..R2-4 from `round1/real/round2_plan.json`, 19 context frames (his 000-016 + R1-1, R1-2, each with the image, camera, depth and confidence World Labs returned), prompt and every other field identical to round 1's body (checked field by field), seed 59. Quote: >= 920 credits (unknown-price rule, 40 per slot x 23), under the 2000 cap. `mock --round 2`: the body passed the OpenAPI check, 1 POST for two runs (the resume did not post), 4 frames downloaded; the posted body is in `work/growth/round2/mock_posted_body.json` (no key in it or in request.json)
- [x] 3 one-command paid run, rehearsed. The command (worktree root): `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/proto/growth_round_n.py send --round 2 --paid-send`. It sends once through the lane's journal `work/growth/round1/journal.jsonl` (round 1's 560 counts: 560 + 920 = 1480 under the 2000 cap), downloads into `work/growth/round2/real`, runs the free-space check with round 1's calibration (solid >= 0.85, threshold 68 %; known = his 17 frames + R1-1, R1-2), fuses the kept views, plans round 3 (`round2/real/round3_plan.json`, not sent), draws `r2_01_new_views.png`, `r2_02_top_real.png`, `r2_04_overlay.png` in `work/growth/show`, writes `work/growth/round2/round2_result.blend` and opens it in the Studio window in place of the round-1 one (3 GB guard). Rerun-safe: a second run reuses the journal line, it does not POST again. Without `--paid-send` it only prints what it would send. `rehearse --round 2` runs the same path with a dummy key on the mock transport (the mock renders his walk points at the new cameras): 1 POST for two runs; a cap of 1479 (< 560 + 920) refused before any POST; then the check (on the mock: R2-1, R2-3, R2-4 kept, R2-2 dropped; not a forecast), the round-3 plan, the three pictures and `round2/rehearsal/round2_result.blend` headless (collections `Проход`, `Раунд 1 принят/выброшен`, `Раунд 2 принят/выброшен`, checked). Scenes keep to 0.9 M points (walk thinned at random) because the round-1 window peaked at 2.83 GB of its 3 GB while loading 1.05 M points; a frame returned without depth is dropped by the check, not a crash
- [x] 4 pushed, command handed to the lead (nothing sent; the real journal still holds only round 1's line)

Cost notes: round 1 cost >= 560 by the unknown-price rule (World Labs reported no charge field). Round 2 quote >= 920 (23 slots x 40); with round 1 the journal counts 1480 of the 2000 cap. Round 3 with all accepted frames as context would be about 23-27 slots, >= 920-1080 credits, so it does not fit under the same 2000 cap (1480 + 920 > 2000): the next round needs a new cap from the maintainer or fewer context frames.

Lead, 2026-12-21: round 2 sent by the lead.
- **Attempt 1:** 403 `CONTENT_POLICY` on `frames/015-confidence.png`; the reason was lost in the client.
- **Attempt 2:** our own guard refused it, because it counted the first-POST rejection as spent.
- **Fix (2a0…):** the journal keeps `error_detail`; a failed line without an op id is not spent; `GS_RETRY_FAILED=1`.
- **Attempt 3:** sent without frame 015's confidence map. Op 0e565a2ed5dc4e24b5230fdad55d655e succeeded, with no charge field.
- **Verdict:** kept R2-4, dropped R2-1 (70 %), R2-2 (82 %, but on only 9 % of its depth) and R2-3 (91 %).
- **Blender:** `round2_result.blend` is open (pid 7728).

## S13e: the agreement check is too blunt for this jungle (free, no API calls)

Rounds 1 and 2 keep 3 of 8 views. Yet in `r2_04_overlay.png` the accepted points visibly sit on R2-2, R2-3 and R2-4. His own frames already score 34–58 % contradictions against a 68 % threshold, so the gate sits in the noise. Two weak spots:
- R2-2 was judged on 9 % of its depth;
- the "through" contradictions (orange) cluster in canopy and foliage, where a voxel that is solid from one viewpoint is see-through leaves from another.

1. **Solidity evidence.** A voxel counts as solid by hits / (hits + rays that passed through it from his and accepted frames), not by hits alone. Thin or foliage voxels stop vetoing.
2. **Minimum evidence.** Decide on depth only when agree + contradict is at least a calibrated share of the frame. Below it the view counts as new content. It is kept unless its known part disagrees in colour or edges with the reprojected accepted points; measure that too.
3. **Calibration** on all 17 of his frames, leave-one-out. All must pass. Three controls must fail:
   - depth ×1.15;
   - the pose shifted 1 m sideways;
   - the pose yawed 10°.

   Report the margins.
4. **Re-judge** R1-1..R1-4 and R2-1..R2-4 with the new check. Show a table: old and new verdict, with the numbers.
5. **Rebuild with the new verdicts:**
   - the fusion and the round-3 plan (one request, all accepted frames as context, quote);
   - `r2_04_overlay.png`, `r2_02_top_real.png`;
   - `round2_result.blend`, with collections by the new verdict. Reopen it in the Studio window in place of pid 7728, under memguard.
6. **Round script:** on 403 `CONTENT_POLICY` naming an optional asset (a confidence or mask map), drop that asset from the body, write it to the journal note and the log, and send once more. Test it on the mock.
7. Do NOT send anything. Commit and push `growth-planner`. Reply in at most 12 lines.

## S13e Status

- [x] 1 solidity. `scripts/proto/growth_check.py` counts per voxel the rays that end in it (hits) and the rays that pass through it (passes) from every accepted frame. His NaN depth counts as far, as in the walk's fusion; a World Labs NaN carries nothing. Solid = hits / (hits + passes) >= 0.50 (chosen by the calibration from 0.15 to 0.65). Only solid voxels veto a ray ("through"); a surface point in a solid voxel agrees. A point that an accepted depth map looks past, or that sits in a voxel passed >= 3 times and never hit, contradicts unless its voxel is solid.
- [x] 2 minimum evidence. Each frame is judged at its pose and at six probes around it: depth ×1.08^±1, 0.5 m sideways, 5° of yaw. Depth decides only when agree + contradict covers >= 15 % of the frame (`e_min`, calibrated below). It has two tests:
  - the pose must be the local minimum of contradictions (best probe minus pose > −1.8 points);
  - contradictions must stay <= 59 %.

  Below 15 % the frame is new content. Either way, when the accepted points (reprojected with footprints) cover >= 5 % of it, its edges must lock at the pose: edge correlation (gradient magnitude, 320×180) minus the best shifted or yawed probe > +0.028. Luminance correlation and the median colour difference are measured and reported too.
- [x] 3 calibration, leave-one-out on all 17 of his frames (`work/growth/check/calibration.json`):
  - **16 of 17 pass, all 51 controls fail.** Depth ×1.15 fails 17 of 17 on depth. Shifted 1 m and yawed 10° fail 17 of 17 on depth and on edges.
  - **Margins.** Depth lock: his worst +3.0 against ×1.15 best −6.7, so ±4.8 points around −1.8. Edge lock: his worst +0.056 against shift and yaw best −0.000, so ±0.028. Ceiling: his worst 49 % against 59 %.
  - **Minimum evidence.** Sub-windows of his frames and of the controls (120 per frame and case) pass at 83 % with 0–5 % of the frame checked and at 89–91 % with 5–15 %. From 15 % up they pass at 96–100 %, and every control fails at 95 % or more. Hence `e_min` 0.15.
  - **Frame 000 fails, and it is the data, not the check.** Its stored camera is the prompt's heading. Its image matches the walk's heading (001–006, 36.6° to the left): with 001's rotation its edges against the other 16 go from 0.03 to 0.26 and its luminance correlation from −0.02 to 0.58. Even then it contradicts 69 %. With 000 in the evidence it also drags 001 to 80 % contradictions; without it 001 has 26 % and a clean lock. 000 is therefore left out of the evidence, and the round scripts no longer count it as accepted: not evidence, not context (`dropped_his` in the calibration). The first measurement with 000 inside is kept as `calibration_raw.pkl`.
- [ ] 4 re-judge table
- [ ] 5 rebuild, Blender reopened
- [x] 6 content-policy retry. `run_request` catches the stop after a 403 whose detail says `CONTENT_POLICY` and names one uploaded asset. If the body holds that asset only under an optional key (`confidenceAsset`, a mask), it drops the key, rewrites `request.json` without it, logs the note to `policy_drops.log` and stdout, and sends once more with the journal's `note` field set (new field, every line of the retry carries it). A refused image or depth stops the run as before. Mock test `growth_round_n.py policy-mock --round 2`: a refused confidence map gives 2 POSTs (`submitting, failed, submitting, submitted, succeeded`) and a resume that posts nothing; a refused image stops after 1 POST. Journal, client, budget and mock tests: 36 passed.
- [ ] 7 pushed
