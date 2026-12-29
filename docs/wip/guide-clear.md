# Lane guide-clear: an agent that has never seen the project gets from the first message to the scene

Two branches. `first-folder` (programs, tests, this file), then `guide-clear` (only `skills/`, because agents are steered by it; it names `first_folder.py`, so it can be merged only after the first).

## Status

- [x] 1 `scripts/scene/first_folder.py`: body of the measuring request, the first scene folder, the cameras of a short walk; tests `tests/test_first_folder.py` against the free stand-in of the service
- [x] 2 found on the way: `scene_scale.py` stopped with an error when the scene had one picture, so no plan could begin from one photo without a walk
- [x] 3 `vote.py --verdicts`: a view that looks bad leaves the training, the vote and the context, and comes back without the word; `what_came.py` counts it as lost
- [x] 4 `scripts/qa/cameras_inside.py`: 16-bit depth is read as it is; the radius is measured, no longer one unit
- [x] 5 `send_request.py --walk` takes PNG and WebP pictures as well and names the programs that make its file
- [x] 6 the guide: 17 places where a fresh reader stopped or read two things (branch `guide-clear`, pull request 70, merged after 69)

## Not verified

- No request was sent. The posing of a photo, a paid walk from `--ahead` and a real download of `worldlabs operations download` have not gone through `first_folder.py`.
- The spacing of `--ahead` (half a reach) is the short end of the rule for rounds, not a measurement of walks.
- No program of the repository writes the body of `posedImages2Splats` from a scene folder, and `walk_behind.py` takes the lowest floor under a passage, so it plans no passage on an upper storey.
- The rule of ten looks a picture is measured for going on with a finished scene (3,682 pictures); for a training from nothing the repository holds no table yet.

## Cost notes

- Most turns went into reading: the guide, four READMEs and eight programs had to be read before a sentence could be changed. A table "which program needs a card, what it reads, what it writes" in the agent map would have saved half of it.
