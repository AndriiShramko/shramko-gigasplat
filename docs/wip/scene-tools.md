# Lane scene-tools: the scripts between "views have arrived" and "a clean scene"

Branch `scene-tools`. Files: `scripts/scene/**`, `tests/test_scene_*.py`, some lines of `skills/splat-scene/references/`.
Shared code: `scripts/scene/scene_io.py`.

## Status

- [x] 1 `atlas_to_scene.py`: requests and downloaded views -> scene folder. Tests `tests/test_scene_atlas.py`; dry run on two real requests:
  11 + 96 frames, 9 s, 99 % of the points lie on the surface the neighbour sees.
- [x] 2 `vote.py`: votes of all frames -> masks, votes.json. Tests `tests/test_scene_vote.py`. Two real requests: the same verdict as
  `t2_votes.py` (run on the same two) on 95 of 96 views; eight requests (587 frames): 529 of 574 like the stored votes.json, 248 s, 1.3 GB.
- [x] 3 `cut_floaters.py`: a clean scene as the judge, numpy only. Tests `tests/test_scene_cut.py`. Real scene, 240 cameras: 2.9 % of the splats
  and 0.7 % of the opaque ones went (stored cut h1c: 3.4 % and 0.7 %); 62 % of the stored cut found, 73 % of ours are in it; 607 s with two
  workers on a computer at full load, 1.75 GB. With 60 cameras only 0.8 %: three cameras must see through a splat.
- [x] 3b 24 December 2026: the judge does not decide alone any more. The depth and masks of the scene folder are asked about every splat it would cut
  (`with_depth`, `frame_depth`, `tally`); `--judge-alone` is the old way, `--depth-step` names another unit, a depth of another unit is refused.
  Test room: the judge alone takes 2,668 of the 4,000 splats of a post that every frame shows, with the frames none; the 300 scraps go both times.
  Real scene, 4 million splats, 240 cameras, 893 frames with depth, two workers: 1.8 % go (70,039), 123,403 stay because of the frames; 701 s, 72 of
  them for the frames; peak memory 0.92 GB without `--measure`. In the square of the ground with most of what the frames save (next to the walk,
  1 to 4 units high) 97 % of it stays, weighed by opacity.
- [x] 4 The three reference files, after merging `web-2212` (4fc4dda).
- [x] 5 `work/` deleted, guide test green.

## Not verified

- The cut with the frames asked (3b): counted, not looked at in pictures; `--measure` with the frames was run on the test room only.
- Far away (40 units) the depth that is given to the trainer and the depth as it came differ: of the splats that our own version saves, the frames
  confirm 74 % with the first and 88 % with the second. Not looked into.
- The repair with Spirula after this cut: the graphics card was busy. The printed flags are those of the repair that was run on h1c.
- The eight-request vote ran before twins were told apart by file (585 of 587 frames had a voice of their own); not repeated after the fix.
- A real folder of `worldlabs operations download`: names are read from the package and tested with made-up files.
- Colour in the air by `--measure`: 6.2 % before, 4.4 % after, with the judge alone. The older GPU measure looked from other places (3.3 % and 2.0 %).

## Choices

- World Labs' command line names files `frames_03_image.jpg`, `frames_03_depth.exr`, `frames_03_depth_confidence.png` and writes
  `operation.json` with `path` (read in the package `@worldlabsai/cli` 0.7.0, 23 December 2026).
- A context frame whose camera is a view of a named request is that view; every other one is the walk.

- `cut_floaters.py` has no gsplat path: `--measure` runs on the processor too, so everybody can use it and it could be tested here.
- An object only one view has is outvoted; a view that lacks an object is not, because the others see something before that place.

## Cost notes

- 2026-12-23: most turns went into the cut (the first drawing was four times too slow, then too few cameras) and into waiting for it on a
  loaded processor. Cheaper: keep the judge's depth of each camera in a file on the first real run and try the rules on that.
- 2026-12-24: most turns went into the real run (twelve minutes, ten of them for drawing the judge) and into a second look at its result after the
  cut file had been deleted. Cheaper: an option that keeps the judge's depth in a file, and keeping the output until the comparison is done.
