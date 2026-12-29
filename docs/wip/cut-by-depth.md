# Lane cut-by-depth: cut what hangs in the air by the votes of the depth maps

Branch `cut-by-depth`. Files: `scripts/scene/cut_by_depth.py`, `tests/test_cut_by_depth.py`, one row in `scripts/scene/README.md`, a part in `CHANGELOG.md`,
one sentence in `docs/agent-map.md`. The method is the section "A finished scene made better" of `skills/splat-scene/references/what-works.md`; the skill
folder itself is not touched here.

## Status

- [x] 1 the program
- [x] 2 the tests, with a negative control for each rule (21 rules broken once, each found by a test)
- [x] 3 the speed test of `test_tree_plan_s16.py` takes the better of two measurements (a commit of its own)
- [x] 4 real runs: 13,770,012 splats, 2,327 pictures with depth, 8 processes: 249 s when the computer was free, about 1,400 s of processor, 4.0 GB.
  Scale 0.988. Pairs that look through a true surface: 3.2 % at a margin of 2 %, 2.5 % at 3 %, 1.8 % at 5 %, so 5 % is taken. 40,279 splats go (0.29 %).
- [x] 5 README row, CHANGELOG, agent map

## The first port cut 14,440 where the lab program had cut 25,862

The first port counted pictures, as the guide said. What the guide praises was measured with a program that does three things more. Switched on one after
another for the splats that either of the two cut (share of the lab's cut that is found again): counting pictures 19 %; a look weighs 1 / distance 67 %; "has its
surface there" is asked within one pixel instead of two 97 %; without the 175 pictures that the others contradict most 100 %.

Decided: the program does what was measured. The weight and the one pixel are in; the worst pictures keep their voice, for they change 3 % of the cut.

## What stands far away is not cut

With the weight the program cut 46,618 splats. 6,274 of them stood outside of the city, solid and large: the backdrop. The lab program never judged them, it was given
boxes. A limit for the distance of a voice does not part them (3 times the middle depth: 90 % of the lab's cut, 3,013 of the backdrop still go). The distance to the
nearest camera does it better: 98 % of the lab's cut lies within one middle depth of a camera, of the backdrop's 6,274 only 3,012. So `--reach 1`.

The result: 40,279 splats, among them 86 % of the lab's cut. 36 places drawn before and after: no hole in a surface or in the backdrop, 0.9 % of the pixels change
(the lab's cut: 0.6 %). Behind one arcade blue blots of the backdrop are seen more clearly, as with the lab's cut. Not measured: a training that begins from this very cut.

## Cost notes

- Most turns: waiting. Another program held the quiet lock of the computer for an hour, and the queue then gives 1 % of the processor. Look at the lock before
  the first long run, and judge speed by processor seconds. Three large matrix products at once crashed numpy without a message; one at a time they do not.
