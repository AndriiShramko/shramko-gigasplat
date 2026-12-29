# The four files of a finished scene

A finished scene hands over four files, side by side, the same way up and in the same place. One command makes them, for any scene: a cup, a room, a street, a valley. Nothing is sent anywhere and no credits are spent.

```text
python scripts/scene/levels/make_levels.py SCENE.ply DATA --out FOLDER --name NAME --turn 0,0,180
```

| File | What it is | For |
|---|---|---|
| `NAME.ply` | all splats, every value as trained, only turned | other programs, the archive |
| `NAME.sog` | the same scene, all splats, packed small | one file for a viewer on a good computer |
| `NAME-lod.zip` | the scene in several levels of detail (Streamed SOG, `lod-meta.json` in the root) | [superspl.at](https://superspl.at), also on weak phones |
| `NAME-colmap.zip` | the pictures, their cameras and points with tracks, in the layout of [COLMAP](https://colmap.github.io/format.html) | to train on, or to train anew in another program, without buying or finding cameras again |

`SCENE.ply` is the scene as it came out of the training, `DATA` the folder of that training: `transforms.json` and the pictures, or, for real photos, `images/` and `sparse/0/` of COLMAP (without distortion). The same command goes on where it stopped.

**You need** an NVIDIA card with [gsplat](https://github.com/nerfstudio-project/gsplat) (`python scripts/scene/check_tools.py` says where to get it), and
[splat-transform](https://github.com/playcanvas/splat-transform) of PlayCanvas (MIT, Node.js 22 or newer): `npm install -g @playcanvas/splat-transform@3.8.0`, or name an existing one with `--splat-transform` and `--node`.

## The turn, and the file you train on

SuperSplat and superspl.at show a file turned by half a circle round z, and scenes lie differently in their files. So the four files are turned, and you say how: `--turn` has no default.

| Up in your scene | `--turn` |
|---|---|
| +y (most scenes made with this guide) | `0,0,180` |
| +y points down (often with COLMAP) | `0,0,0` |
| +z (many scans) | `--turn=-90,0,0` |

The program looks at the heads of your cameras and says so when the scene would lie on its side or stand upside down. Another `--turn` later makes only the four files anew, not the levels.

**A scene is turned only for handing over. Never train on from `NAME.ply` with the old cameras:** they no longer fit. Go on from `SCENE.ply` in its training folder, or from `NAME.ply` with `NAME-colmap.zip`, whose cameras are turned with it. The program refuses a turned scene, for it does not look like its pictures.

## How a level is made

1. The best scene is trained first, as large as the card allows. The levels are made **from** it, never beside it.
2. Every level comes from the one above. The two neighbours whose joining is seen least become one splat, again and again, until half are left.
3. Then **all** splats of the level are trained shortly at that size, the far ones and the sky too. No splitting, no moving.
4. Two teachers. Half of the looks are the pictures, with the best scene painted in where a picture teaches nothing (masks, sky). Half are looks of the best scene from free cameras between the pictures, so a level looks the same as the scene also where nobody took a picture.
5. The smaller the level, the more steps, the larger the steps and the smaller the pictures: it is looked at from afar.
6. Down to at most 100,000 splats. A viewer loads the last level whole before it shows anything.

## Why not thin only, and why not grow the levels from few splats

One street of 13.4 million splats, 150 pictures that were kept back from the levels. dB: more is better. LPIPS: less is better. "Quarter" is drawn at a quarter of the width, as far away as a small level is really seen.

| Splats | How | full width, dB / LPIPS | a quarter, dB / LPIPS |
|---|---|---|---|
| 1.1 million | thinned only | 21.73 / .585 | 22.58 / .444 |
| | **thinned, then 8,000 steps** | **22.28 / .547** | **23.24 / .379** |
| | grown from few splats, 8,000 steps | 20.08 / .650 | 20.65 / .570 |
| 140,000 | thinned only | 19.66 / .696 | 20.34 / .619 |
| | **thinned, then 8,000 steps** | **21.09 / .638** | **22.01 / .515** |
| | grown from few splats, 8,000 steps | 19.54 / .685 | 20.17 / .650 |

The best scene had been taught these 150 pictures, the levels had not. Small levels now get 6,000 steps, which saves about three minutes of the card; `--steps 3000,4000,6000,8000` is the way of the table. A scene that grows first gets a rough picture of everything and needs tens of thousands of steps to put its splats where they belong; 15,000 steps did not bring it up to plain thinning. The large scene knows that already.

What else was tried, on the 140,000 splats at a quarter of the width:

- **Moving the weakest splats to where they are missed made the level worse:** 60 % / 30 % / none of them moved: 20.60 / 21.01 / 21.24 dB. Holes open where they are taken away.
- Looks of the scene from free cameras, 20 % / 50 % / 80 % of all: 21.42 / 21.59 / 21.64 dB. They help even against the real pictures, for pictures contradict each other and the scene does not.
- Steps three times as large: 0.2 to 0.3 dB better; six times as large: worse than three times. 3,000 -> 8,000 steps: 0.4 dB better.
- A finer step between the levels (0.7 instead of 0.5) showed 1 % more splats at best, for nearly twice as many levels to train and 1.7 times the archive.

## Time and memory

13.4 million splats, 3,730 pictures of 1280 × 720, eight levels, on an RTX 4090 that others used at the same time: the card worked 26 minutes, with 3.8 GB at most; packing and checking took 13 minutes on 8 cores, 20 on 6 cores of a busier computer. The archive has 337 MB, the `.sog` 155 MB, the `.ply` 753 MB.

- Speed and memory of the card stand in the log after 20 steps, a few seconds into the training. When a step takes more than `--slow` seconds or the card is nearly full, the program ends with code 4 and loses nothing.
- **A card that others use too:** run the parts one by one, `--only read` (processor), `--only train` (card), `--only pack` (processor), `--only colmap` (card), and give the card back with `--minutes 14`: code 3 means "call me again".
- It takes at most `--cores` threads of the processor. Only one run works in a folder; a second one ends with code 9.
- While it works it needs the unpacked pictures on the disk (3 GB for 1,000 of 1280 × 720) and three times the size of the scene.

## The pictures and cameras: `NAME-colmap.zip`

```text
images/        every picture once, byte for byte, under its name in transforms.json
masks/         NAME.jpg.png for pictures that hide something: white = use, black = do not
sparse/0/      cameras.bin (PINHOLE), images.bin, points3D.bin
test.txt       the pictures the scene was not trained on
README.txt     what lies where
```

- **Its world is the world of `NAME.ply`.** Poses and points are turned with the scene, so another trainer can begin from both as they are.
- **The points come from the finished scene, not from matching pictures.** They are solid splats, spread evenly as seen from the cameras. A picture has seen a point when the depth drawn from the scene at its camera agrees within 1 % and no mask hides it. Programs that cut a large
  scene into parts need these tracks. The error in `points3D.bin` is 0 by definition: it says nothing about how exact the cameras are.
- Pictures are named by `name` in `transforms.json`, because files of two requests may be called alike. Two pictures with one name are refused.
- Pictures you kept back from the training go in too, and `test.txt` lists them. `transforms_kept_out.json` in `DATA` is taken by itself; for another list, `--held FILE` has their names and `--held-from FILE` their cameras. Leave them out when you train anew, and measure with them.
- **This archive holds the pictures themselves.** Before you publish it, read the terms of the service they came from, and look for people's faces.
- Is only this file missing? `python scripts/scene/levels/colmap_out.py SCENE.ply DATA --turn 0,0,180 --out FOLDER/NAME-colmap.zip`. To check any such archive: `colmap_check.py NAME-colmap.zip NAME.ply`.
- A scene from real photos has a COLMAP folder already. Give it as `DATA`: the archive has the same layout, turned with the scene, and with points of the finished scene.

## What is checked

A file gets its name only after it was read back: the archive byte by byte, `lod-meta.json` in the root, more than one level, counts that fall and are those of the levels, every unit there and filled as the tree says; the `.sog` whole and with all splats; both lying where the turn puts the scene;
the `.ply` with colour, opacity and size bit for bit as trained and every place where the turn puts it.
The COLMAP archive is read by a reader of its own (`colmap_check.py`): every picture there and of the size of its camera, both sides of every track, every point on its stored pixel and on a splat of `NAME.ply`. Then `NAME.ply` is drawn from cameras
of the archive, and must look clearly more like its picture than like the same picture turned or mirrored. A level that its training made worse is not kept. Otherwise the exit code is not 0. The list of codes: `make_levels.py --help`.

Look at the scene files yourself before you hand them over; the program does not draw them. `splat-transform NAME.sog look.webp --camera-pos X,Y,Z --camera-target X,Y,Z` does, without a browser; after `--turn 0,0,180` a camera stands where `transforms.json` says.

## Limits

- **Plain colours only.** A scene whose colours change with the direction (`f_rest_*`) is refused: the levels would lose that. `splat-transform IN.ply -H 0 OUT.ply` makes the colours plain, if that is good enough.
- The numbers above come from one scene, a street with an open sky. The rules hold no length of that scene: all of them are shares of the middle viewing distance.
- Not checked: the levels on a phone, and a training that begins from the COLMAP archive.

Tests: `tests/test_level_files.py` (numpy), `tests/test_levels_card.py` and `tests/test_colmap_out.py` (torch on a processor); no card, no Node.js, no COLMAP.
