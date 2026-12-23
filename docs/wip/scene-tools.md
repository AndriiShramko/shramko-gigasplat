# Lane scene-tools: the scripts between "views have arrived" and "a clean scene"

Branch `scene-tools`. Files: `scripts/scene/**`, `tests/test_scene_*.py`, some lines of `skills/splat-scene/references/`.
Shared code: `scripts/scene/scene_io.py`.

## Status

- [x] 1 `atlas_to_scene.py`: requests and downloaded views -> scene folder. Tests `tests/test_scene_atlas.py`; dry run on two real requests:
  11 + 96 frames, 9 s, 99 % of the points lie on the surface the neighbour sees.
- [x] 2 `vote.py`: votes of all frames -> masks, votes.json. Tests `tests/test_scene_vote.py`. Two real requests: the same verdict as
  `t2_votes.py` (run on the same two) on 95 of 96 views; eight requests (587 frames): 529 of 574 like the stored votes.json, 248 s, 1.3 GB.
- [~] 3 `cut_floaters.py`: a clean scene as the judge, numpy only. Tests `tests/test_scene_cut.py`; dry run on the real scene running.
- [ ] 4 The three reference files.
- [ ] 5 `work/` deleted, guide test green.

## Choices

- World Labs' command line names files `frames_03_image.jpg`, `frames_03_depth.exr`, `frames_03_depth_confidence.png` and writes
  `operation.json` with `path` (read in the package `@worldlabsai/cli` 0.7.0, 23 December 2026).
- A context frame whose camera is a view of a named request is that view; every other one is the walk.

## Cost notes
