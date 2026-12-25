# Lane growth-public: the growth planner for any scene folder

Branch `growth-any-scene`. Files: `scripts/scene/growth/**`, `tests/test_growth_kinds.py`. Input is the folder of `scripts/scene/atlas_to_scene.py` and
`vote.py`, and the `.ply` trained from it. Order of commands: `scripts/scene/growth/README.md`.

## Status

- [x] 1 The scripts: `scene_scale.py`, `splat_depth.py`, `blind_sides.py`, `plan_growth.py`, `pick_context.py`.
- [x] 2 Tests without a graphics card: scale and up of a turned and 25 times larger room, which pictures count as known, the camera of a request.
- [x] 3 Tests on the graphics card: 8 passed in 59 s, the longest 20 s (hot laptop RTX 3070 at 780 of 2100 MHz). At that speed, with other work on the
  card, a longer street took 110 s, so its walk was cut from 35 to 20 metres and its plan to 64 views.
  Negative control: with the known pictures ignored in `plan_growth.py` the room fails ("a view jumps into the unknown").
- [x] 4 Against the version these scripts come from:

  | world | mended after 160 views, before | now |
  |---|---|---|
  | drawn room | 66.7 % | 68.0 % |
  | drawn object | 57.5 % | 57.3 % |
  | drawn street, walk of 35 m | 29.7 % | 30.0 % |
  | real forest path, 794 pictures, 128 views | 23 % | 23 % |

  Blind shares of the real scene in four bands beside the walk: equal within 1 point. The plans are not camera for camera the same: the looks are drawn
  by chance from a list that is a little longer now.
- [x] 5 README.md.

## Changed on purpose

- Floors (24 December): places below and above the eye, looks at -42, -28 and +38 degrees too, four starts for every request, a side view of the plan. More sides are asked for, so the shares are smaller.
- Only looks from at most twice the distance of the visitor count in the plan, as they always did in `blind_sides.py`. `test_one_request_later` found it: 36.9 points promised, 12.0 came; now 12.1 and 12.5. The table above was made
  with the old counting and one floor, both numbers of a row are too high in the same way.

- The outermost row of places lies exactly at `reach`; rounding decided whether it counted (street: 1158 places, turned 1107). Now it always counts (754
  and 754 in the shorter street). The table above was made before this change.
- `plan_growth.py` reads only the folder of `blind_sides.py`, so scale, places and known sides always belong together.
- Views kept out of the training count as known and may go along with a request.
- When `near_depth.py` was run, the full depth it put aside is read.
- Pictures of different sizes are allowed: every depth is read 160 pixels wide.
- A walk longer than `--room` does not go along whole; the best of it are picked, with a note.

## Not verified

- A real room, object or street; requests planned here and sent; `.npy` depth of another tool; the real scene after the change of the outermost row.
- The lane table of STATUS.md, CHANGELOG.md and the guide `skills/splat-scene/` do not name these scripts yet.

## Cost notes

- Most turns went into waiting for the shared graphics card. Cheaper: one queue script from the start that waits for a free card before each step.
