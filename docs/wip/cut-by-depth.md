# Lane cut-by-depth: cut what hangs in the air by the votes of the depth maps

Branch `cut-by-depth`. Files: `scripts/scene/cut_by_depth.py`, `tests/test_cut_by_depth.py`, one row in `scripts/scene/README.md`, a part in `CHANGELOG.md`,
one sentence in `docs/agent-map.md`. The method is the section "A finished scene made better" of `skills/splat-scene/references/what-works.md`; the skill
folder itself is not touched here.

## Status

- [x] 1 the program
- [x] 2 the tests, with a negative control for each rule (15 rules broken once, each found by a test)
- [x] 3 the speed test of `test_tree_plan_s16.py` takes the better of two measurements (a commit of its own)
- [x] 4 one real run: 13,770,012 splats, 2,327 pictures with depth, 8 processes: 405 s (184 of them held back by the queue), 1,418 s of processor, 4.1 GB.
  Scale 0.988. Pairs that look through a true surface: 3.2 % at a margin of 2 %, 2.5 % at 3 %, 1.8 % at 5 %, so 5 % is taken. 14,440 splats go.
- [x] 5 README row, CHANGELOG, agent map

## Why it cuts 14,440 where the lab cut 25,862

The program counts pictures, as the guide says. The lab program does three things that the guide does not say. Switched on one after another for the splats
that either of the two cut (share of the lab's cut that is found again): counting pictures 19 %; a look counts 1 / distance 67 %; "has its surface there" is asked
within one pixel instead of two 97 %; without the 175 pictures that the others contradict most 100 %. So the port has no hidden fault, and the weight of near
looks is the difference that matters. Open for a decision: either the guide names the weight and the program gets it, or both stay as they are. Which cut looks
better after the training is not measured.

## Cost notes

- Most turns: waiting. Another program held the quiet lock of the computer for an hour, and the queue then gives 1 % of the processor. Look at the lock before
  the first long run, and judge speed by processor seconds. Three large matrix products at once crashed numpy without a message; one at a time they do not.
