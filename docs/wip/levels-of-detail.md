# Lane levels-of-detail: a finished scene becomes the four files it hands over

Branch `levels-of-detail`. Files: `scripts/scene/levels/` (`make_levels.py`, `level_card.py`, `level_files.py`, `colmap_out.py`, `colmap_check.py`, `README.md`), `tests/test_level_files.py`, `tests/test_levels_card.py`, `tests/test_colmap_out.py`,
`tests/toy_packer.py`, one row in `scripts/scene/README.md`, one line in `docs/agent-map.md`, a part in `CHANGELOG.md`, an entry in `docs/journal.md`. The guide in `skills/` follows on the
branch `guide-levels`, because agents are steered by it.

## Status

- [x] 1 the program: read (processor), train (card), pack (processor), each by itself or all in one go
- [x] 2 tests without a card and without Node.js
- [x] 3 one break at a time in a copy of the program, 28 in all: every one found by a test. Among them: the light of two joined splats (their larger one instead of the sum), the checksum of the archive,
  one level only, levels that do not fall, a missing unit, pressed files, the lock, a folder of another scene, a level made again after a stop, a turned scene, a picture that is not painted over its mask
- [x] 4 README, table row, agent map, changelog, journal
- [x] 5 on the real scene of 13.4 million splats, 3,730 pictures. The smallest two levels on the card, from six levels that were there already (so going on works too), joined -> trained, at a quarter of the width:
  105,033 splats 21.92 -> 22.81 dB against the pictures, 23.66 -> 24.90 against the scene from free cameras; 52,516 splats 21.33 -> 22.19 and 22.79 -> 23.91. The lab program with 8,000 steps instead of 6,000: 22.97 / 24.97
  and 22.46 / 23.94. At most 0.9 GB of the card. The computer was busy, so the seconds of this run count for nothing. Packing of all nine levels on 6 cores, processor only: archive 337.0 MB with 101 units,
  .sog 154.9 MB, .ply 752.9 MB, all checks OK
- [x] 5a the COLMAP archive: written, read back by a reader of its own, and the scene drawn from its cameras. 29 rules broken once in a copy (five of them in the reader of COLMAP folders), every break found by a test. COLMAP itself (pycolmap 4.2.1) reads the
  archive of the toy: 116 points, 419 looks, worst error 3e-14 pixels
- [x] 5b the COLMAP archive at full size, on the processor only: the depth maps that came with the pictures stood in for the depth drawn from the scene, and 2,419 of the 3,774 pictures have none, so those got no looks.
  2.76 GB, written in 602 s and checked in 40 s on 6 cores; 44 pictures held back, 2,949 masks, 34 cameras, 297,076 points with 1,533,253 looks, worst error 3.8e-07 pixels. pycolmap reads the same counts and
  the same worst error (219,631 looks tried)
- [ ] 5c **not run on a card:** the COLMAP archive of the real scene with depth drawn from the scene, and the drawing of the scene from the cameras of the archive (on the toy scene only its rule is tested).
  The card did not come within an hour. The command is in the README, with `--held` and `--held-from`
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

- Pictures and cameras go along as a fourth file. Its points are splats of the scene and its tracks come from the depth drawn at each camera: the pictures are never matched.

## Cost notes

- Two turns that look harmless, -90,0,180 and -90,20,160, are their own inverse: a test with one of them cannot see a turn the wrong way round. Compare the matrix with its transpose first.

- splat-transform says its version on stderr; a stand-in that said it on stdout hid that until the first real run. Ask the real program once before writing a stand-in for it.
- Tests that take their depth from outside also let the writer run at full size without a card: that found out size, time and errors while the card was busy.
- Waiting for the card took the longest. The packing needs no card: it was run meanwhile, with levels that were there already.

