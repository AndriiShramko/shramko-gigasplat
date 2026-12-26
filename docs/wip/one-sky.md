# Lane one-sky (status file, goes away with the last commit)

Brief: one sky for a scene as scripts of this repository, `scripts/scene/sky/`.

## Cut
- `sky_io.py`: pictures with marks, level frame, round picture mapping, blur on the sphere.
- `sky_marks.py`: marks made even in strength, dark things out, small bright bodies in.
- `sky_picture.py`: tone from all, drawing from one source at a time, holes from the same sky turned.
- `sky_splats.py`: the picture as splats on a far sphere (card).
- `put_sky.py`: paint weighed, marks corrected, sky splats out, gentle fit (card).

## Status
- [x] sky_io, sky_marks, sky_picture with tests on a CPU
- [x] trial of these two on the forest and on a drawn day sky, looked at
- [x] sky_splats, trial: forest 66 s, 37.6 dB; day 32 s
- [x] put_sky, trial with 300 steps: 276 s, card 5.6 GB; comparison views still to be looked at
- [x] README, card test (11 passed), agent map line; negative controls by hand: plain mean and raw marks fail
- [ ] status file away

## Cost notes

## Borders in the sky picture (asked for by the lead, 12:22)
- [x] every picture inside a request is levelled to the soft tone of the request; sources come into the common tone over 12 degrees and are brought to one light first
- [x] measure `borders()` printed by sky_picture.py; test with dark corners and haze: 5.8 of 255 without the levelling, passes with it
- [x] forest: named places 5.8 -> 0.7, 6.0 -> 0.4, 7.5 -> 0.7 of 255; all borders 3.2 -> 2.4 (sky by itself 2.8); day sky 0.2 (by itself 0.5); left: a faint level line 60 degrees up, 2.6 (usual 1.1), copies overhead are now chosen like their surroundings
- [x] sky between leaves gives no drawing (GAP 4 degrees), one moon only once; looked at: lianas gone, both crescents of photo 000 whole; borders 2.5 against 2.8
- [x] exchange looked at: veil gone, close to the private result; a teal patch at 52 degrees up is 18 floating splats that paint things (share of sky 1-46 %), not old sky
- [ ] last run of the final code on the card, delete trial files, this file away
