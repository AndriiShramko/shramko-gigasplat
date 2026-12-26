# Lane things-port: rings round every thing, as public tools

Branch `guide-growth`. Files: `scripts/scene/things/**`, `tests/test_things_kinds.py`, small additions in `scripts/scene/growth/` (`frames(scene, also)`,
`splat_depth.load` reads `things.npz`, `pick_context.py --also`).

## Status

- [x] 1 The five tools written on the public scene folder: `find_things.py`, `thing_trust.py`, `plan_rings.py`, `one_drawing.py`, `thing_score.py`; shared `shapes.py` (numpy), `cubes.py` (card)
- [x] 2 `tests/test_things_kinds.py`: 7 numpy tests without a card, 5 tests on the card (room, thing, street, garden, from two drawings to one)
- [x] 3 `README.md` of the folder; the line `RESULT_FULL_SCENE` waits for the numbers of the full scene
- [x] 4 Links: `skills/splat-scene/references/generated-views.md`, `docs/agent-map.md`, `growth/README.md`, `CHANGELOG.md`

## What was run

- Card, 25 December 2026: `tests/test_things_kinds.py` and `tests/test_growth_kinds.py` 20 of 21 passed in 306 s; the one that failed had a wrong bound for the smeared scene, corrected, passed alone in 31 s.
- Negative controls without the card: five faults put in on purpose (nothing closed, what stands before a thing closed too, `also` ignored, no walls, no limit), each
  makes exactly the test of its part fail. On the card the tests found three real faults first: a camera 6 cm from a far wall, ring pictures that were not judged, ring pictures closed in their own ring.
- Differences from the private version, all from these faults: `Room.clear` also asks the pictures about walls beyond the cubes; a ring is judged on the cubes it shows itself and from its real distance.
- Real scene: `find_things.py` 29 s and `thing_trust.py` 78 s on 1,592 pictures. `plan_rings.py`, `one_drawing.py`, `thing_score.py`: not run on a real scene by the public scripts.

## Left

- `RESULT_FULL_SCENE` in `scripts/scene/things/README.md`.
- A flat thing that stands alone (arch, hedge) counts as a wall in `shapes.shell`; the rule was ported as it is.
- `plan_rings.py` asks every picture for a thing: 15 to 40 s each with 300 pictures. It begins with the largest before the walk and leaves out those that cannot get into the plan.

## Cost notes

- Most turns went into the test of two drawings (four runs on the card). A numpy scene like `room_with_two_drawings` for `thing_trust.py` too would have shown the same faults without the card.
- The run on the real scene held the card for 9 minutes while others waited: ask first, and one thing (`--only`) is enough.
