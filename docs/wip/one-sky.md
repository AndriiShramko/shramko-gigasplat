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
- [ ] trial of these two on the forest and on a drawn day sky, looked at
- [ ] sky_splats, trial
- [ ] put_sky, trial with 300 steps
- [ ] README, card test, agent map line
- [ ] status file away

## Cost notes

## Borders in the sky picture (asked for by the lead, 12:22)
- [x] every picture inside a request is levelled to the soft tone of the request; sources come into the common tone over 12 degrees and are brought to one light first
- [x] measure `borders()` printed by sky_picture.py; test with dark corners and haze: 5.8 of 255 without the levelling, passes with it
- [ ] forest before / after with the measure, look at the places the lead named
