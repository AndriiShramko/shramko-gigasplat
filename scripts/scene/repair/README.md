# The last step: crisp looks from one scene

Pictures from different requests draw the fine lines of one bark or one wall differently, and a trainer averages them to a soft surface. This step takes looks of the **trained scene**, lets
an open model clean them, and puts them in the place of the added pictures. All of them come from one scene, so they show one drawing. Then the training goes on for about a quarter of its steps.

```text
python scripts/scene/repair/repair_looks.py scene scene.ply --out scene-repaired
spirula train 3dgs --disable-viewer 1 --data scene-repaired --init-ply scene.ply --num-iterations 10000
```

**On by default, for research and evaluation.** The model is [Difix3D+](https://github.com/nv-tlabs/Difix3D) by NVIDIA, and its
[licence](https://huggingface.co/nvidia/difix_ref) allows research and evaluation. Making a scene for commercial use? Switch the step off with `GIGASPLAT_REPAIR=off` (or `--off`): the trained
scene is then the result, and nothing else changes. The model is not part of this repository: [`get_model.py`](get_model.py) fetches one fixed version from its owner's page the first time and
refuses a file whose SHA-256 is not the one we wrote down. It reads 5.2 GB and keeps 2 GB.

## What it does

1. The person's own pictures stay as they are. They are the beginning.
2. Each look is cleaned beside the picture that shares most of the place with it: an own picture first, then looks cleaned before. So one drawing is led outward.
3. **What the model makes up is refused.** On dark, empty water it drew a forest of roots. A cleaned look counts only where it draws no more than the look or the old picture did and
   keeps their colour. When less than 80 % of a look is left, the old picture stays, and no other look leans on it.
4. **What the scene has lost is not taught away.** A trained sky often has no stars any more, and then its looks have none. Where a cleaned look has less than about a third of the old picture's fine
   drawing, that place is left out.

**Look at `repair.jpg`** in the new folder: old picture, look of the scene, cleaned look; red is what was left out.

## What was measured

On a part of one real scene (a tree at the edge of the first photo, a laptop card with 8 GB): 160 places, 3,000 more steps, against the same 160 places with their old pictures and the same steps.

| Fine drawing in looks of the trained part | Old pictures | Cleaned looks |
|---|---|---|
| Inside the first photo | 11.6 | 12.7 |
| Right behind its edge | 7.5 | 9.0 |
| Farther away | 9.8 | 11.4 |

25 of the 160 looks were refused. A look takes 1.9 seconds and 3.8 GB of the card. More fine drawing is not yet more truth, so here is the whole scene of 8.4 million splats, before and after the step
(1,200 looks, 617 of them refused whole, 2.5 seconds and 4.1 GB each, then 10,000 steps), on pictures that no training saw:

| Kept-out pictures | Before | After |
|---|---|---|
| of the walk: dB, LPIPS (lower is better) | 26.3, .172 | **26.9, .149** |
| of the things: dB, LPIPS | **20.8**, .380 | 20.5, **.370** |
| of the rings and of the growth: dB | **21.3** and **22.4** | 20.9 and 21.8 |

Crisper everywhere, truer on the walk, a little farther from the picture pixel by pixel elsewhere. You can [see both forests](https://gigasplat.flyreelstudio.eu/en/compare/). `--as-is` makes the same comparison on yours. A room, one object and a street were not tried with the model; the guard and the order of work are tested by `tests/test_repair_step.py`.

Other open ways we compared by their papers: [FreeFix](https://github.com/hyzhou404/FreeFix) (MIT; its larger model scores higher on two of three sets of scenes, and we doubt that it fits on 8 GB) and
[video_to_world](https://github.com/lukasHoel/video_to_world) (MIT; it mends pictures that are shifted, not pictures that are drawn anew, and needs about 20 GB for 50 pictures). We ran neither. With a large card FreeFix is
the one to try next: a pull request with a measured comparison is welcome.
