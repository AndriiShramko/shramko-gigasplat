# Lane cut-by-depth: cut what hangs in the air by the votes of the depth maps

Branch `cut-by-depth`. Files: `scripts/scene/cut_by_depth.py`, `tests/test_cut_by_depth.py`, one row in `scripts/scene/README.md`, a part in `CHANGELOG.md`,
one sentence in `docs/agent-map.md`. The method is the section "A finished scene made better" of `skills/splat-scene/references/what-works.md`; the skill
folder itself is not touched here.

## Status

- [x] 1 the program
- [x] 2 the tests, with a negative control for each rule (15 rules broken once, each found by a test)
- [x] 3 the speed test of `test_tree_plan_s16.py` takes the better of two measurements (a commit of its own)
- [ ] 4 one real run: 13.8 million splats, 2,327 pictures
- [x] 5 README row, CHANGELOG, agent map
