# A camera flight through a finished scene

You write down a few places of the camera. `fly.py` makes one smooth way of them, measures whether there is air round the camera on the whole way, and then writes the settings file for the
[SuperSplat viewer](https://github.com/playcanvas/supersplat-viewer) and [superspl.at](https://superspl.at), a sheet of pictures, and a film. It works for any scene. Nothing is sent anywhere.

```text
python scripts/scene/flight/fly.py check    NAME.ply route.json
python scripts/scene/flight/fly.py settings route.json --out settings.json
python scripts/scene/flight/fly.py sheet    NAME.ply route.json --out sheet.jpg
python scripts/scene/flight/fly.py film     NAME.ply route.json --wide flight.mp4 --upright flight-upright.mp4
```

`check` and `settings` need Python with numpy and Pillow, no graphics card. `sheet` and `film` need an NVIDIA card with [gsplat](https://github.com/nerfstudio-project/gsplat)
(`python scripts/scene/check_tools.py` says where to get it), and `film` needs ffmpeg: on the PATH, named with `--ffmpeg`, or from `pip install imageio-ffmpeg`.

## Which file

The places of a route are in the world **the viewer shows**, +y is up. The viewer turns every file by half a circle round z, so the numbers in the file are other ones.

| Your file | What to do |
|---|---|
| `NAME.ply`, the one that is handed over and uploaded ([`levels/`](../levels/README.md)) | nothing: the program turns it as the viewer does, (x, y, z) becomes (-x, -y, z) |
| the scene as it came out of the training, with +y up in it | `--as-is` |
| a scene with another side up | make `NAME.ply` first |

Both files of one scene give the same answer. With the wrong one the camera flies through another place. `check` compares the points the camera looks at with the scene, both ways round; when only the other
way fits it warns, says NOT SURE and ends with code 1. It cannot notice this in every scene, so look at the sheet too.

## The route

```json
{"seconds": 20, "soft": 1.5, "knots": [
  [0,  [0.0, 1.6, 2.0],  [0.0, 1.4, -4.0], 50],
  [8,  [0.6, 1.6, 5.0],  [0.0, 1.5, -4.0], 56],
  [14, [0.2, 1.9, 8.0],  [0.5, 1.5, -2.0], 60],
  [20, [0.0, 2.4, 11.0], [0.0, 1.5, 0.0],  58]]}
```

A knot is: second, place of the camera, the point it looks at, and the angle from top to bottom of a 16:9 picture in degrees.

- **Places.** When +y is up in the training, the cameras of the pictures are good places to begin with: in `transforms.json` the last column of `transform_matrix` is the place, and the third column with its sign
  changed is the direction.
- **What to look at.** Put these points on things, not into the air. After the flight the visitor turns round the last one.
- **Few knots.** One every three to five seconds. The way is straight between them, and a soft window rounds the corners: it never swings beyond a knot. `soft` is the width of that window in seconds; left out, it is 0.4 of the
  usual time between two knots. More is calmer and cuts the corners more.
- **Begin and end.** The camera is moving already at second 0 and still at the end. To let it come to rest, give the last knot twice, three times `soft` apart.
- **Backwards.** A flight that draws back shows more and more of the scene, but nobody sees what the camera is about to run into. There the check is needed most.

## Is there air?

A splat close to the camera fills the picture with a blot. `check` measures the way to the nearest splat that is more solid than 0.2, every quarter second and more often when the camera is fast. It also says how
fast the camera moves and turns.

```text
nearest to anything: 0.806 at second 19.5 (169 moments looked at)
TOO NEAR from second 18.5 to 20.2: 0.806 at second 19.5. The thing is 0.54 to the left, 0.527 below, 0.284 behind of the camera
  free air for the whole stretch: 0.665 right and up, 0.788 right, 0.798 up, 1.22 right and down, 2.28 left and up, 2.73 down
  none within 5.78, or only through something: left
  add at least [0.457, 0.47, -0.108] to the camera of the knots from second 16 to 23, then check again
NOT CLEAR
```

This is a real one, a street of 20.7 million splats, 25 seconds on a processor. After that one step it said 1.45 and CLEAR.

**Go where it says, not where the eye says.** On the same street a large trident on the right seemed to be in the way. The camera went to the left, and the air shrank from 0.9 to 0.3: the near thing was the
fist of a statue on the left. The way that was measured gave 2.1.

**How much air?** The program does not know what a unit of your scene is. Without `--clear` it wants a twentieth of the distance from the middle of the scene within which half of its solid splats lie. For the street that was
1.44; 0.9 was too near, 2.1 was good. That is one scene, so take it as a start: look at the sheet, where every picture carries its number, and set `--clear` to the smallest number that still looks good. In a narrow
room or for one thing on a table it will be less.

It measures to the middle of a splat. In a scene of few, large splats want more.

Codes: 0 clear, 1 too near or not sure, 2 a wrong file or option.

## The settings file

`settings` writes version 2 of the viewer's settings: one key a second, the flight starts when the scene opens, and the first camera is the end of the flight. `--loop repeat` begins anew after the end (with a cut, unless
the last knot is the first one), `--loop pingpong` flies back, without it the camera stays. `--name` and `--background R,G,B` do what they say.

- **An import in the Studio of superspl.at replaces all settings of the scene,** notes, effects and sound too. Import first, then set the rest.
- The viewer counts the angle over the **longer** side of the screen. The program works that out from your angle. On a phone held upright the longer side is the height: there one sees more above and below and less
  at the sides.
- The viewer takes 0.1 to 600 seconds and 10 to 120 degrees over the longer side, which is 5.6 to 88.5 degrees in a route.
- The viewer draws its own curve through the keys. The program says how far that lies from the way that was checked; with a `soft` of a second or more it is next to nothing.

## The sheet and the film

**First the sheet, then the film.** `sheet` puts 24 pictures of the way on one page (`--count`, `--from`, `--to`, `--upright`), each with its second and its air, red when too near.

`film` flies once and writes one or both files: `--wide` (3840x2160, 60 a second) and `--upright` (1080x1920, 30 a second). Change that with `--wide-size`, `--wide-rate`, `--upright-size`, `--upright-rate`.
The upright picture shows 1.25 times as much from top to bottom as the wide one and much less at the sides (`--upright-more`); look at `sheet --upright` before you film. The card encodes when it can
(`h264_nvenc`), otherwise the processor (`libx264`); `--quality` is 17, less is better and larger. A film gets its name only when it is whole. On a card with 24 GB the 42 seconds of the street, 1080p and a small upright one, took under a minute.

Colours that change with the direction are drawn too.

Test: `tests/test_scene_flight.py`, no card, no ffmpeg.
