# Lane levels-of-detail: a finished scene becomes the three files it hands over

Branch `levels-of-detail`. Files: `scripts/scene/levels/` (`make_levels.py`, `level_card.py`, `level_files.py`, `README.md`), `tests/test_level_files.py`, `tests/test_levels_card.py`,
`tests/toy_packer.py`, one row in `scripts/scene/README.md`, one line in `docs/agent-map.md`, a part in `CHANGELOG.md`, an entry in `docs/journal.md`. The guide in `skills/` follows on the
branch `guide-levels`, because agents are steered by it.

## Status

- [x] 1 the program: read (processor), train (card), pack (processor), each by itself or all in one go
- [x] 2 tests without a card and without Node.js
- [x] 3 one break at a time in a copy of the program, 28 in all: every one found by a test. Among them: the light of two joined splats (their larger one instead of the sum), the checksum of the archive,
  one level only, levels that do not fall, a missing unit, pressed files, the lock, a folder of another scene, a level made again after a stop, a turned scene, a picture that is not painted over its mask
- [x] 4 README, table row, agent map, changelog, journal
- [ ] 5 on the real scene of 13.4 million splats: the smallest two levels on the card, then the packing of all nine
- [x] 6 pull request 65 (this) and one for the guide (`guide-levels`), which can be merged only after this one

## What is different from the lab program

- Every length is a share of the middle viewing distance of the scene. The lab had 5 cm for the nearest thing drawn, 5 units between two cameras and 16 units for a piece of the archive; in its scene the
  middle distance is about 5.
- The far sky and the near things lie on one curve (asinh of the place), so no number says how large a scene may be.
- The training that moved weak splats is left out: it lost in every trial.
- A folder belongs to one scene and one set of settings (checksums). The lab took a level for ready when only its number of splats was right.
- The scene is compared with its pictures before anything is painted or trained: a turned scene is refused.
- A file gets its name after its check, never before.

- The `.sog` and the archive are compared with the turned scene by how far they reach along each axis. The lab counted their splats only.

## Cost notes

- splat-transform says its version on stderr; a stand-in that said it on stdout hid that until the first real run. Ask the real program once before writing a stand-in for it.
- Waiting for the card took the longest. The packing needs no card: it was run meanwhile, with levels that were there already.

