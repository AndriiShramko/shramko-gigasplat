# Levels of detail: the last step of a scene

A finished scene hands over three files, side by side, the same way up and in the same place. One command makes them, for any scene: a cup, a room, a street, a valley. Nothing is sent anywhere and no credits are spent.

```text
python scripts/scene/levels/make_levels.py SCENE.ply DATA --out FOLDER --name NAME --turn 0,0,180
```

| File | What it is | For |
|---|---|---|
| `NAME.ply` | all splats, every value as trained, only turned | other programs, the archive |
| `NAME.sog` | the same scene, all splats, packed small | one file for a viewer on a good computer |
| `NAME-lod.zip` | the scene in several levels of detail (Streamed SOG, `lod-meta.json` in the root) | [superspl.at](https://superspl.at), also on weak phones |

`SCENE.ply` is the scene as it came out of the training, `DATA` the folder of that training with `transforms.json` and the pictures. The same command goes on where it stopped.

**You need** an NVIDIA card with [gsplat](https://github.com/nerfstudio-project/gsplat) (`python scripts/scene/check_tools.py` says where to get it), and
[splat-transform](https://github.com/playcanvas/splat-transform) of PlayCanvas (MIT, Node.js 22 or newer): `npm install -g @playcanvas/splat-transform@3.8.0`, or name an existing one with `--splat-transform` and `--node`.

## The turn, and the file you train on

SuperSplat and superspl.at show a file turned by half a circle round z, and scenes lie differently in their files. So the three files are turned, and you say how: `--turn` has no default.

| Up in your scene | `--turn` |
|---|---|
| +y (most scenes made with this guide) | `0,0,180` |
| +y points down (often with COLMAP) | `0,0,0` |
| +z (many scans) | `--turn=-90,0,0` |

The program looks at the heads of your cameras and says so when the scene would lie on its side or stand upside down. Another `--turn` later makes only the three files anew, not the levels.

**A scene is turned only for handing over. Never train on from `NAME.ply`:** it no longer fits the cameras of the pictures. Go on from `SCENE.ply` in its training folder. The program refuses a turned scene, for it does not look like its pictures.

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

13.4 million splats, 3,730 pictures of 1280 × 720, eight levels, on an RTX 4090 that others used at the same time: the card worked 26 minutes, with 3.8 GB at most; packing and checking took 13 minutes on 8 cores. The archive has 337 MB, the `.sog` 155 MB, the `.ply` 753 MB.

- Speed and memory of the card stand in the log after 20 steps, a few seconds into the training. When a step takes more than `--slow` seconds or the card is nearly full, the program ends with code 4 and loses nothing.
- **A card that others use too:** run the parts one by one, `--only read` (processor), `--only train` (card), `--only pack` (processor), and give the card back with `--minutes 14`: code 3 means "call me again".
- It takes at most `--cores` threads of the processor. Only one run works in a folder; a second one ends with code 9.
- While it works it needs the unpacked pictures on the disk (3 GB for 1,000 of 1280 × 720) and three times the size of the scene.

## What is checked

A file gets its name only after it was read back: the archive byte by byte, `lod-meta.json` in the root, more than one level, counts that fall and are those of the levels, every unit there and filled as the tree says; the `.sog` whole and with all splats; both lying where the turn puts the scene;
the `.ply` with colour, opacity and size bit for bit as trained and every place where the turn puts it. A level that its training made worse is not kept. Otherwise the exit code is not 0. The list of codes: `make_levels.py --help`.

Look at all three yourself before you hand them over; the program does not draw them. `splat-transform NAME.sog look.webp --camera-pos X,Y,Z --camera-target X,Y,Z` does, without a browser; after `--turn 0,0,180` a camera stands where `transforms.json` says.

## Limits

- **Plain colours only.** A scene whose colours change with the direction (`f_rest_*`) is refused: the levels would lose that. `splat-transform IN.ply -H 0 OUT.ply` makes the colours plain, if that is good enough.
- The numbers above come from one scene, a street with an open sky. The rules hold no length of that scene: all of them are shares of the middle viewing distance.
- Not checked: the archive on a phone.

Tests: `tests/test_level_files.py` (numpy) and `tests/test_levels_card.py` (torch on a processor); no card, no Node.js.
