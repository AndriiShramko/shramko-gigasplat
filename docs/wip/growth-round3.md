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
- [ ] 2 plan
- [ ] 3 pictures, Blender
- [ ] 4 command rehearsed
- [ ] 5 pushed
