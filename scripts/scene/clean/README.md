# Clean the whole scene, not one place

Generated pictures quarrel about the fine drawing of one wall, and a trainer averages them to specks and mush. Pictures drawn **from the trained scene** agree perfectly, they are only dirty. So: draw drives of the camera from the
scene, let a model clean each drive as a whole with the bought pictures as its pattern, and train on. For any scene: a room, a street, a wood. Nothing is sent anywhere and no credits are spent.

```text
python scripts/scene/clean/plan_drives.py   SCENE scene.ply --out PACKS --way "X,Y X,Y" --dry      first look at the table, then without --dry
python scripts/scene/clean/run_worldverse.py --code WORLDVERSE --model WORLDVERSE-AR --out CLEANED PACKS/*
python scripts/scene/clean/mix_frames.py    SCENE PACKS CLEANED --out SCENE-MIXED
spirula train 3dgs --disable-viewer 1 --data SCENE-MIXED --init-ply scene.ply --mask-mode ignore --num-iterations 10000 --means-lr 0.00003 --means-lr-final 0.000001 --noise-lr 0 --noise-lr-final 0 --refine-start-iter 1000000 --refine-stop-num-iter 1 --scales-lr 0.005 --scales-lr-final 0.001 --calib-correction off
```

The training goes on from the trained scene, not from nothing: small steps, no noise, no new splats. The numbers below were made with these settings in a small loop of our own on gsplat; Spirula has read the same folder and
trained on it in a short trial, the whole run with it is not measured yet.

| Program | What it does | Needs |
|---|---|---|
| [`plan_drives.py`](plan_drives.py) | drives planned from what a **walker** sees on the walk and on every way you name; each takes the bought pictures along that show most of it | an NVIDIA card with gsplat, alone on it |
| [`run_worldverse.py`](run_worldverse.py) | [WorldVerse-AR](https://github.com/YuxueYang1204/WorldVerse) (December 2026, Apache-2.0) on **one card of 24 GB**: its blocks wait in the computer's memory and come to the card one after another; the next one travels while this one works | see below |
| [`sage_windows.py`](sage_windows.py) | prepares [SageAttention](https://github.com/thu-ml/SageAttention), the fast attention of the authors, for a build on Windows | Microsoft's C++ Build Tools, the CUDA toolkit |
| [`mix_frames.py`](mix_frames.py) | cleaned frames and bought pictures in one folder; a bought picture is masked where a cleaned frame shows the same place | a processor |
| [`ungrid.py`](ungrid.py) | finds and removes the **fine woven grid** (like cloth) on generated pictures, before they go along as context or into training: `python scripts/scene/clean/ungrid.py PICTURES --out CLEAN`; pictures under 3 % woven area are copied unchanged. Six views asked again with cleaned context: 15.2 % woven area became 2.3 % | a processor |

## What you need for the model

- A card with 24 GB, and nothing else working on it: a drive of 23 frames at 1280 × 720 takes 15 GB, and the screen its part. Two jobs that do not fit together do not fail, they crawl: both of ours stood still.
- **128 GB of memory**; drives of 11 and 19 frames at 1280 × 720 took up to 96 GB (66 GB of it the model), 832 × 480 takes less. When programs ask for more than there is, Windows makes its page file larger and may fill the drive it lies on. So the runner looks at the free memory and at the card before it starts.
- 84 GB on a disk for [the weights](https://huggingface.co/Yuppie1204/WorldVerse-AR), Python 3.11, torch 2.6 or newer. `--dry` tries your computer with invented weights before you fetch them.
- Time on an RTX 4090: 13 to 16 s a frame at 1280 × 720 with `--attention sage`. A drive is saved when it is done, and a run that was stopped goes on with the next one. **Give many packs in one call**: the model is read once, about a minute.

## Where the time went

Two drives at 1280 × 720 on an RTX 4090 behind a slot with 8 lanes (5.8 GB a second), the same frames each time:

| | 11 frames | 19 frames | memory of the computer |
|---|---|---|---|
| first version | 328 s | 412 s | not measured |
| the next block travels while this one works; the words are read once | 193 s | 386 s | not measured |
| and SageAttention | **143 s** | **305 s** | 135 GB, now **96 GB** |

- The second row gives the very same pixels as the first. SageAttention rounds: 48 dB to the exact frames, LPIPS .001, sharpness the same to three digits. By eye they are one picture.
- **torch for Windows comes without the fast attention kernel** and does not say so. If your numbers are far from ours, look there first.
- **`pin_memory()` of torch rounds every piece up to a power of two**: 1.58 GB of weights took 3.01 GB. The runner registers the weights where they lie; that takes nothing more and is as fast.
- The attention of cuDNN won a small test and then filled the card on a drive of 20 frames: 19 minutes and no frame. Try a kernel on the longest drive you have, not on a small one.
- **100 % load at a third of the usual power means waiting**, not work: something travels between the card and the memory, or a second program sits on the card.

## What was measured

One scene: a street with colossal statues, 798 generated views, 12 million splats. 32 drives, 493 frames at 832 × 480, then 10,000 steps.

| Frames of the drives that no training saw | dB | LPIPS (lower is better) |
|---|---|---|
| the scene before | 23.2 | .382 |
| after | **28.1** | **.272** |

The specks on the street and the statues are gone, thin things stay whole. Bought pictures that were kept out hardly moved (20.0 to 20.3 dB), because each of them has its own drawing. Compared with other cleaners, and what went wrong on the way:
[what works](../../../skills/splat-scene/references/what-works.md).

- **Name every way people will go** with `--way`. A place that no drive shows stays as bad as it was.
- **Do not train long.** After 20,000 steps the drives were sharper, but dark veils and shards hung before the eyes where few drives go.
- The model does not squeeze a frame into another shape, it cuts the middle out. `mix_frames.py` corrects the cameras for that.
- Not tried: rooms, single things, nature, and cards with less than 24 GB. A line with your numbers is welcome.
