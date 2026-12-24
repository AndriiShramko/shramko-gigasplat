# Lane growth-public: the growth planner for any scene folder

Branch `growth-any-scene`. Files: `scripts/scene/growth/**`, `tests/test_growth_kinds.py`. Input is the folder of `scripts/scene/atlas_to_scene.py` and
`vote.py`, and the `.ply` trained from it. Order of commands: `scripts/scene/growth/README.md`.

## Status

- [x] 1 The scripts: `scene_scale.py`, `splat_depth.py`, `blind_sides.py`, `plan_growth.py`, `pick_context.py`.
- [x] 2 Tests without a graphics card: scale and up of a turned and 25 times larger room, which pictures count as known, the camera of a request.
- [ ] 3 Tests on the graphics card: drawn room, thing, street; one request later; negative control.
- [ ] 4 One comparison with the version these scripts come from, on a real scene.
- [ ] 5 README.md.
