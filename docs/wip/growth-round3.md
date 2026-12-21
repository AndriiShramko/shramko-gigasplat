# S13f: round 3 plan, closer to the known. Brief from the lead, 2026-12-21

After S13e, 3 of 8 generated views are kept: R1-1, R1-2 and R2-2. Views planned at about 40 % known contradict the walk
in 5 of 8 cases. His own walk steps, which all hold together, were about 90 % known (median). Lead's decision: round 3 is
also an experiment on that lever. The known-fraction window moves from 0.35–0.85 to 0.6–0.8, aiming at about 0.7, with
smaller steps. If the keep rate rises, that becomes the default.

1. **Context.** Frame 000 (his photo) stays in the context: World Labs posed it itself and used it as context in all 16
   of his steps. Leave it out only of the agreement evidence. The context is therefore his 17 frames plus R1-1, R1-2 and
   R2-2, 20 frames in all.
2. **Plan.** Plan round 3 from the current fusion (the kept views only) with the new window. Use 4 views in one request,
   or fewer if the window allows fewer. Quote it.
3. **Pictures and Blender.** Draw `r3_00_plan_top.png`: the top map with all rounds coloured by sending order and kept
   versus dropped, plus round 3 as planned. In the Studio window, add the R3 cameras to the result scene in their round
   colour, so the maintainer sees them before the send. Use memguard and reopen in place of pid 3048.
4. **Command.** Prepare `growth_round_n.py send --round 3 --paid-send --budget <cap>`, with the cap as a parameter
   (default 2000, which round 3 will exceed: the journal stands at 1480). Run the policy retry. Rehearse the command on
   the mock.
5. **Do NOT send.** Commit and push `growth-planner`. Reply in at most 8 lines with the command, the quote, the k of each
   view, and the picture path.

## Status

- [x] 1 context. `his_frames()` again returns all 17 of his frames as context, with `evidence` False for 000. The check (`growth_check.judge`) still leaves 000 out through `dropped_his` in the calibration. The round-3 context is his 17 plus R1-1, R1-2 and R2-2: 20 frames. The pictures say 000 is in the context but not in the check.
- [x] 2 plan. `growth_round_n.py plan --round 3 [--window 0.6,0.8]` plans from the fusion after round 2 (his walk plus R1-1, R1-2 and R2-2), then builds `work/growth/round3/request.json` and `plan.json`. `WINDOW` (0.6, 0.8) is now the planner's default; the walk's 0.35–0.85 stays as `WINDOW_WALK`. The previous plan is kept as `round3_plan-s13e.json`.
  - 109 of 434 candidates fall in the window. It allows 4 views: known 61, 73, 71 and 74 % (mean 70 %), against 39–45 % in round 1 and 38–53 % in round 2.

    | view | position (Blender, m) | yaw, pitch | known | gain | parent |
    |---|---|---|---|---|---|
    | R3-1 | −43.2, 64.8, 16.9 | 161°, −60° | 61 % | 0.30 | 001 |
    | R3-2 | −1.6, 11.8, 3.7 | −101°, +30° | 73 % | 0.20 | 000 |
    | R3-3 | −45.3, 54.3, 14.1 | 161°, −60° | 71 % | 0.20 | 001 |
    | R3-4 | −35.5, 55.0, 10.2 | −56°, 0° | 74 % | 0.18 | 001 |

  - One request: 4 targets plus 20 context frames = 24 slots, quote >= 960 credits (unknown-price rule, 40 per slot; `known: false`). The journal has spent 1480, so the send needs a cap >= 2440. Seed, prompt and fields are as in round 1.
  - Watch R3-2: it sits at the start and shares most with frame 000. The planner's known space is the walk fusion, which still includes 000's rays, while the check leaves 000 out. R3-2 will likely be judged as new content (little checked depth), by its edges.
- [x] 3 pictures, Blender. `growth_round_n.py plan-show --round 3` under memguard 3 GB (peak 2.37 GB).
  - `work/growth/show/r3_00_plan_top.png` is the top map. Rounds are coloured by sending order (round 1 blue, round 2 orange, round 3 green squares) and dropped views are crossed. Each R3 camera carries its known share. The caption gives round 3's known shares against those of rounds 1–2, the 20 context frames and the quote.
  - `work/growth/round3/round3_plan.blend` is the round-2 result scene (walk, rounds 1–2 by the S13e verdicts) plus the collection `Раунд 3 план, не отправлен` (green tag). It holds 4 cameras and 4 markers in round 3's green; the scene camera is R3-1.
  - It is open in the Studio window in place of pid 3048: the new pid is 17980. Shot: `r3_00_blender.png`.
- [x] 4 command rehearsed. The command, from the worktree root, for the lead to run in the maintainer's chat: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/proto/growth_round_n.py send --round 3 --paid-send --budget <cap>`.
  - **The cap.** The journal has spent 1480, so the cap must be >= 2440 (1480 + 960). `--budget` applies to `build`, `rehearse` and `send` and defaults to 2000. Without `--paid-send`, `send` prints the minimum cap and says that the default 2000 would be refused before any POST.
  - **Policy retry** (`policy-mock --round 3`): PASSED. A refused confidence map is dropped, noted in the journal and sent once more (2 POSTs); a resume posts nothing; a refused image stops after 1 POST.
  - **Rehearsal** (`rehearse --round 3 --budget 2440`, mock transport, dummy key, copy of the real journal): 1 POST for two runs; a cap of 2439 is refused before any POST. It then runs the check, the round-4 plan (window 0.6–0.8: k 61, 67, 62, 72 %), the three pictures and `round3/rehearsal/round3_result.blend` headless.
  - **The mock's verdicts are not a forecast.** The mock renders his walk points as blobs up to 2 m wide, so its depth likely sits in front of the surfaces. R3-1, R3-3 and R3-4 lock (depth lock +4, +4, +9; edges +0.06, +0.11, +0.28) but fail the 58 % ceiling at 70, 59 and 60 %. R3-2 is kept as new content. Worth watching on the real answer: whether the ceiling, set on his horizontal frames, is tight for views looking down 60°.
  - The first rehearsal stopped at the checks on the RAM guard: 2.0 GB free, with the Studio window and another lane's Blender (pid 4200) open. The second passed (peak 0.89 GB).
- [x] 5 pushed: `growth-planner` at 3ebcb04, ae39d86, 3cbfb9e, the step-4 commit and this one; not merged to main; nothing sent.
