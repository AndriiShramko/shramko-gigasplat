# What works, what does not, and what to work on next

Read this before you try to make a scene better, and before you tell the person that something will help. It saves a day: every line below was measured. "Does not work" means: do not try it again without a new
reason. **A way that brings no clear gain in one fair trial is dropped.** Look for a finished program first; write your own last.

The numbers come from one scene unless a line says otherwise: a street 100 units long with colossal statues, made from one picture, 798 different generated views. Another kind of scene may answer differently; then
[add your line](#add-what-you-found).

## Why a scene is soft

The generated pictures stand in the right place: the shift between two of them is 0.5 to 0.8 of a pixel. They quarrel about the **drawing**. So many places show the same fine lines in both pictures (260 pairs, in brackets how many stand behind each number):

| Angle between the two cameras | Both from one request | From two requests |
|---|---|---|
| 0 to 8 degrees | 45 % (55) | 66 % (54) |
| 8 to 16 degrees | 60 % (29) | 49 % (55) |
| 16 to 35 degrees | 34 % (19) | 37 % (48) |

- A surface was seen in 29 pictures (median). The training averages 29 drawings, and the result is a stack of half-transparent splats: median opacity 0.29.
- 250 of the 890 views we bought carry 93 % of the surface. **We bought three to four times too many**, and 290 of them were taken from only ten spots. More views of a surface that is already shown make it softer, not sharper.
- So plan cameras evenly along everything a person can walk along, behind columns and round corners too, and stop at a surface once a near view has shown it from the front.

## Works

| What | Measured | Needs |
|---|---|---|
| [DualDiff3D](https://github.com/Akaneqwq/DualDiff3D) cleans drawn looks of the trained scene; the bought picture of the same camera is its pattern | fine drawing 65 % of that of the bought pictures before, 75 % after (5 pictures); a trident that was only shreds from behind came back whole; shapes stay in place | 15.3 GB of video memory at 1280 × 704, 1.2 s a picture on an RTX 4090. At 1024 × 576 only 69 %. Parts of its code are for non-commercial use: read its licence |
| [Difix3D+](https://github.com/nv-tlabs/Difix3D) does the same ([our script](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/repair/README.md)) | stones a little crisper, thin things worse: one prong of the trident was lost (13 places, by eye) | 8.2 GB, 1.2 s a picture. Research and evaluation only |

These are single pictures. How much of it stays when the scene is trained on them is being measured now; do not promise it yet.

## Does not work

| What | Measured |
|---|---|
| Buying more views of the same surface | see above |
| `carry_drawing.py` on this scene | places with the same drawing fell from 47 % to 29 %, worse in 197 of 260 pairs. It helped a little in our forest. **Ask `scripts/scene/even/same_drawing.py` before and after; if the pictures agree less, train on `SCENE-LIT`** |
| Training on few pictures only (112 and the walk) | pictures the scene never saw: 15.6 dB against 20.0 with all; what lies behind falls apart |
| Bending the pictures onto each other | nothing to bend, the shift is under a pixel |
| Splats straight from the pixels of the best pictures | the surface tears: the depths of two pictures differ by a percent or two |
| Painting every picture anew with the drawing of one picture for each place, laid by the depth of the trained scene | fine pictures, no better scene: a soft scene has another depth from every side |
| Teaching the sky as empty space from sky marks | eats thin things: the trident, the points of a crown |
| [ReSplat](https://github.com/cvg/resplat), a network that makes splats in seconds, 16 pictures at 960 × 512 | 19.5 dB and a blur on 13 pictures of the same request that it had not seen; our cameras stand too far apart for it |

## How to judge a trial

- Same places, same number of steps, weak places first. 12,000 steps on 800 pictures are too few to judge a scene: it did not even reach its own pictures (20 to 23 dB).
- Pictures kept out for judging have their own drawing, so they punish a sharp scene. Beside dB always give the share of fine drawing (a picture minus its own blur) and look with your eyes.

## Open: what to work on next

Take one, try it, tell us. A no with a number is as welcome as a yes.

1. **Cleaned looks back into the scene.** Which share of them, how many rounds, how many steps, from the old scene or from nothing?
2. **How few views are enough?** Plan by surface that nobody has shown from the front, not by rings, and stop there. Rooms, single things and nature are not measured at all.
3. **Do new views agree better when cleaned looks of the scene go along as context**, instead of the views of earlier requests?
4. **One clean surface for all pictures** (a mesh or a fused depth) to paint by, instead of the depth of a soft scene.
5. **Whole objects from a few pictures** as a mesh first, for the backs of statues and furniture. Check the licence for your country: some of these models are not offered in the EU.
6. **A free model for the cleaning step** that may be used in commercial scenes.

## Add what you found

One line with a number, the kind of scene, the number of pictures and the graphics card. [How to share it](show.md#share-what-you-two-found); your agent can do the work.
