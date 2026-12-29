# Lane scene-score: is the new scene better than the one before?

Branch `scene-score`. Files: `scripts/scene/score.py`, `tests/test_scene_score.py`, one row in `scripts/scene/README.md`, a part in `CHANGELOG.md`, one sentence in
`docs/agent-map.md`. The skill folder is not touched: the words for it are proposed below.

## Status

- [x] 1 the program: test pictures and older ones, pairs, intervals from the pairs, margins, places that broke, sheet, history
- [x] 2 the drawing without a card (`by_processor`)
- [x] 3 tests on a made-up room, processor only
- [ ] 4 a run on a large real scene with a card
- [ ] 5 the words below into the shared guide (another branch works on it)

## Why it is built this way

- **Pairs.** Pictures differ from each other far more than two scenes do. So the same picture is compared in both scenes, and only the differences are looked at.
- **Intervals and a margin.** With enough pictures any tiny difference is "sure". The margin is what two trainings differ by that differ only in their lot.
- **Fine drawing apart from noise.** The size of the fine drawing alone rewards noise. `lines` asks how much of the drawing *of the picture* is in the scene.
- **Blur buys gains.** Larger splats close holes and flicker less. Found by the spoiled copy "every splat 1.4 times larger": at first the word was MIXED. Now these two gains do
  not count where fine drawing was lost.
- **Places.** Found by the spoiled copy with splats deleted in one place: two pictures of many saw it, and the mean of the kind did not move. So every picture is cut into 16 x 9
  pieces, and the pictures in which pieces broke are counted against those in which pieces healed.
- **Unfair pictures stay out.** A scene draws a picture it was trained on far better than one it never saw. Comparing a scene that knew the picture with one that did not measures
  the training set, not the scene.

## Proposal for the shared guide

> ### After every training: one word, then look
>
> Before the first training, keep pictures out: `atlas_to_scene.py --keep-out 20` does it, and `transforms_kept_out.json` holds them. Never train on them later, not even when
> pictures are short: from then on nobody can say what a visitor sees. The list may grow with new requests; what is in it stays in it.
>
> 1. **Once for a scene**, before you trust the word: `score.py --prove SCENE.ply --scene SCENE`. It spoils copies in five ways. A line NOT SEEN means that the test cannot see this kind of
>    damage on your pictures: there are too few of them, or none looks at that place. Then `--margin-from RUN1.ply RUN2.ply` with two short trainings that differ only in their lot.
> 2. **After every training:** `score.py NEW.ply --was OLD.ply --scene SCENE --note "the one thing that was changed"`. Change one thing at a time, or the history says nothing.
> 3. **Read it in this order:** the word; "places that broke"; the kinds that are WORSE; the line "test pictures only"; then the sheet. Older pictures better and test pictures not: the scene
>    learned its pictures by heart, and more steps will not help. More, nearer pictures will.
> 4. **What to do with the word.** BETTER: show it, go on from it. SAME: the change is not worth its time, do not repeat it. WORSE: go back to the scene before; the worst line says why
>    (sharpness: too few splats or too strong a cleaning; haze: cut by the votes of the depth maps; holes: something was cut that was a surface, or no picture shows the place; steadiness:
>    splats that hang before a surface). MIXED: look at the sheet and decide with the person who asked for the scene; do not call it better.
> 5. **When to stop.** Two trainings in a row SAME on the test pictures: more steps are over. What is left are places without a near picture: ask for pictures there, or end.
> 6. **During a long training** save the scene at 10, 25 and 50 of 100 steps and compare it with the scene before in the same way with few pictures at half the width. Likeness or fine drawing clearly WORSE at a quarter:
>    stop and find out why, the rest rarely brings it back. Haze and holes at this time are no reason to stop.

Point 6: that a scene which is worse at a quarter stays worse was not measured. It is a rule of thumb to save hours, and says so.

## Not verified

- LPIPS and the drawing with a card are not part of the tests of this repository (no card there).
- The two limits for a broken piece (15 of 100 of the light, 6 of 100 of the colour) are choices, checked by eye on sheets of one scene.
- The processor draws a scene of many millions of splats slowly; not timed on one.
