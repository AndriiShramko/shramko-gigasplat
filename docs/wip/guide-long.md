# Lane guide-long: twenty looks, depth in the loss, five questions, a request judged by itself

Merged on 30 December 2026 (pull requests 76 and 77). Two commits, because files that steer agents need a pull request of their own: the first holds only `skills/splat-scene/`, the second the journal and this note.

## Status

- [x] 1 `train.md`: the rule for the steps (twenty looks, before: ten), depth in the loss, what the training begins with, depth along the axis of the camera
- [x] 2 `check-and-clean.md`: five questions in a fixed order before the scores; symptoms point to them
- [x] 3 `what-works.md`: the table of the stretch; older rows no longer say "stop early" or "a loss that forgives the quarrel"
- [x] 4 `generated-views.md`: a third known instead of half; a whole new request judged by itself; the last batch is three pictures of one request
- [x] 5 `why.md`, `real-photos.md`, `SKILL.md` (under 14,000 characters)
- [x] 6 journal
- [x] 7 tests of the guide (`tests/test_skill_guide.py`, `test_tricks.py`, `test_recipes.py`): 117 passed; `scripts/ci_gate.py` OK for each of the two commits
- [x] 8 the numbers of the whole street (31 December, branch `guide-last-round`): it came out better than both scenes before it, so the rules stay; halls inside are the weakest kind

## Programs that still follow the old rules (not changed here)

- `even_cover.py` and `plan_growth.py` plan a camera only when it knows half (`HOLD = 0.5`); `scripts/scene/growth/README.md` says so in words, and its table has the older count (under half known: 63 % whole).
- `vote.py --verdicts`: the word `whole` leaves the mask on, so the older drawing still covers the new one. No public program silences older pictures pixel by pixel.
- `even_cover.py --gate` lets 1.5 times the visitor's distance pass and does not ask whether the pictures come from one request.
- `scripts/scene/README.md` and `even/README.md` show trials of 3,000 steps; as trials they stay right.
- No public program lists what lies outside the boxes of a training, trains a missing part with the rest frozen, or asks every piece what it stands on.

## Not verified

- Everything new was measured on one street, first on a stretch and then on the whole of it, with a training loop of our own, not with Spirula Studio.
- The split of 40 looks for new pictures and 14 for old ones is a choice: the whole street was trained with it, equal shares were not compared. The same for `--walk-times 3`.
- Spirula Studio: with a depth weight of 1 and 1.5 forest trials got worse (few looks, half size). Nobody has tried it with twenty looks and pictures that agree.
- 1,481 older views said that a view under half known comes home whole less often (63 against 80 %), 480 newer ones saw no difference from 30 % on. Judge and kind of request differed too; which of them explains it was not separated.
- Asking a request about itself through a copy of the folder and the word `lost` for all others was read out of the code, not run on real requests.

## Cost notes

- Most turns went into reading: seven files of the guide, the heads of eight programs and the journal had to be known before a rule could be replaced. A table "rule, where it stands, which program enforces it" would have saved half of it.
