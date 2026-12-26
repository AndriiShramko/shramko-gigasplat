# One light and one drawing for all pictures of a scene

Three steps, in this order, before the training that counts. Any scene: a room, a thing on a table, a street or a forest. Each step leaves your scene as it is and writes a new folder, and a stopped run goes on where it stood. Look at the two sheets.

```
python scripts/scene/even/one_light.py     SCENE     --out light.json --apply SCENE-LIT
python scripts/scene/even/get_recogniser.py                                                     # once
python scripts/scene/even/mark_surfaces.py SCENE-LIT --out MARKS --sheet marks.jpg
spirula train 3dgs --disable-viewer 1 --data SCENE-LIT --output-dir-prefix runs --output-dir-name trial --train-resolution-divisor 2 --cap-max 1000000 --num-iterations 3000 --depth-supervision-weight 0.2 --depth-unit-scale-factor 0.0025 --calib-correction off
python scripts/scene/even/carry_drawing.py SCENE-LIT --out SCENE-ONE --ply runs/trial/trial.ply --marks MARKS --sheet one.jpg
python scripts/scene/even/same_drawing.py  SCENE-LIT SCENE-ONE --ply runs/trial/trial.ply
```

The fourth line is a trial training of about four minutes; a scene trained in full leads better, see [below](#one-drawing) ([other trainers](../../../skills/splat-scene/references/train.md)). Only its depth is used, one form for all pictures. **The last line decides which folder the trainer takes:** `SCENE-ONE` when it says "agrees better", otherwise `SCENE-LIT`; see [below](#does-the-one-drawing-help-here). SCENE is what `atlas_to_scene.py` and `vote.py` made.

## One light

Every request of a generator paints the same place a little lighter, paler or with more haze. The training averages this, and a visible frame stays round the first photo. `one_light.py` gives every generated picture one gain and one shift per
colour, solved for all pictures together from the points they share. The person's own photos are never touched and hold the solution.

```
python scripts/scene/even/one_light.py SCENE --out light.json --apply SCENE-LIT
```

It needs the depth of every picture, numpy, scipy, Pillow and torch. A graphics card is used when there is one, a processor is enough for some hundred pictures. The scene itself stays as it is; `SCENE-LIT` is a new folder that the trainer takes.

**Fog is not light.** In fog, dust or water a wall is paler from far away than from near by. Compared at any distance, the near pictures were pulled towards the pale far looks. So two pictures are compared only at places that both see from
about as far, within 1.5 times. On an underwater street, 161 generated pictures against 23 frames of the walk:

| Compared | Gain of a picture (middle) | What it does to near pictures |
|---|---|---|
| at any distance | 0.72 | grey and flat, a third of the contrast is gone |
| from a like distance (now) | **1.03** | as they were drawn, in the light of the walk |

It needs looks back along the way: when every picture stands nearer than the one before, nothing tells fog from light, and the correction still goes wrong. The rounds to all sides that the [guide](../../../skills/splat-scene/SKILL.md) begins with give such looks.
Pictures that share too little with any other from a like distance, mostly pictures of the sky, get the middle light; the script says how many. We have not trained our forest again with this rule.

**Dark places keep their drawing.** Far from the photos a solved shift goes on growing, and crowns turn black. So the darkest twentieth of a picture has to stay above `--low`. Measured on 191 pictures of our forest (180 of them generated, drawn by lot):

| Limit | Error against the photos (lower is better) | Pictures pressed to black |
|---|---|---|
| none | 29.6 | 14 |
| one dark value for all pictures (what our published forest had) | 41.8 | 0 |
| the dark places each picture really has (now) | **31.3** | **0** |

The forest in the comparison was made with the middle row. The last one is newer; only small trials were trained with it, no whole scene yet.

## Water, glass, mirrors and sky

There every camera sees something else, so no drawing may be led over them. `mark_surfaces.py` asks an open segmentation network about every picture, and then the pictures vote by depth: what one picture calls a window and three others trees is no window.

- **The network** is Mask2Former by Meta (Swin-L, taught on ADE20K). `get_recogniser.py` fetches one fixed version from its owner's page and checks every file by a SHA-256 written in the script; the 0.9 GB lie in `~/.gigasplat/models`. Its weights are for **non-commercial use** (CC BY-NC 4.0); they are not part of this repository.
- **A commercial scene, or a better program?** Set `GIGASPLAT_MARKS=off` and give your own marks, a PNG for each picture with 255 on such surfaces: `mark_surfaces.py SCENE --out MARKS --by-own-marks DIR`. Save an empty PNG for a picture without such surfaces, so that it has a voice too.
- `vote_marks.py SCENE MARKS --out VOTED` is the vote alone, for any other kind of mark.

**Where it fails, so look at the sheet.** In a room with a winter garden it found the upright windows and the mirror, but not the sloping glass roof and not the very clean panes behind which trees stand. In the forest it now and then missed thin haze and far water. The vote repairs single pictures, not a surface that no picture
has named: mark that one by hand. Shop windows, a bathroom and a car are not tried yet.

## One drawing

Every request draws bark, plaster, gravel and grass anew. The shapes agree, the fine lines do not; the training averages them, and a sharp frame stays visible round every photo. `carry_drawing.py` gives each place of a surface the drawing of the first picture that saw it, counted from the person's own photos.
Next comes always the picture of which most is drawn already, so every step into the unseen is small. Where the earlier picture saw the place from farther away, only its colours and large lines are taken. In every case both pictures must have drawn the same shapes there: a leaf of another drawing is not laid over a wall.

Nothing is led over marked surfaces, over places without depth, over loose leaves and crumbs, nor where the large lines of two pictures differ: that is another thing, not another drawing. Masks of `vote.py` are opened where the common drawing was led.

- `--only 300` first, look at the sheet, then again without it.
- `--ply` needs an NVIDIA card with [gsplat](https://github.com/nerfstudio-project/gsplat).
- `--own-depth` stands instead of `--ply` when the depth of the pictures is exact: a drawn scene, a scan. Not for the depth of a generator, see below.
- Do you have a scene that was trained in full on the same pictures? Give that one to `--ply`: the better the scene, the more exact the drawing lies.

**How exact it lies depends on `--ply`.** We asked how well the fine lines of two pictures agree where both see the same place (1 = the same lines, 0 = nothing in common), in our forest, with 150 pictures. The judge is the depth of the scene trained in full. About 25 pairs stand behind each number, so the second digit is loose:

| Pictures | Two pictures of one request | Of two requests | A generated one and a photo |
|---|---|---|---|
| as they came | .40 | .37 | .38 |
| led by a trial of 3,000 steps, 4 minutes (the command above) | .39 | .39 | .46 |
| led by a trial of 8,000 steps | .39 | .40 | .48 |
| led by the scene trained in full on these pictures | .47 | .48 | .67 |

A longer trial brings little; the full scene brings much. Do you want the most and have the time, then train in full on `SCENE-LIT`, lead the drawing by that scene and train in full once more.

The last row judges itself a little, because the same depth led and judged. So we also trained three small scenes, 143 pictures each and all else equal, and compared their fine lines with those of the person's photos: .49 as the pictures came, .51 led by the
trial of 4 minutes, .52 led by the full scene. That is a small gain, and the sharpness between the generated pictures stayed the same or fell by a few percent. Expect a calmer border round the photos, not a new scene. With the depth that the generator sent the lines agreed worse
than before (.42 became .34 in another draw of pairs), therefore `--ply`.

### Does the one drawing help here?

Not everywhere. In the forest it was a small gain. In our second scene, a street between giant statues with 798 pictures, it did harm: 47 % of the places looked alike before and 29 % after, 197 pairs of 260 got worse. `same_drawing.py` asks the same pairs of
pictures in both folders and takes about a minute on a card. Without a second folder it says how much your pictures quarrel, by the angle between the cameras; the street:

| Angle between the two cameras | Both from one request | From two requests |
|---|---|---|
| 0 to 8 degrees | 45 % (55) | 66 % (54) |
| 8 to 16 degrees | 60 % (29) | 49 % (55) |
| 16 to 35 degrees | 34 % (19) | 37 % (48) |

In brackets the number of pairs. Even two close looks share only about half of the fine lines, looks from the side a third, and coming from one request helps little. Many pictures of one surface average into a soft one.

Ask for 200 pairs or more before you believe a row: with 49 pairs our own first table said 80 % for close looks of one request.

Speed on a laptop with an RTX 3070: 1.4 seconds for a picture for the marks, 1.2 seconds for the drawing. A scene of 2,462 pictures takes about an hour and fifty minutes for both.

## Tests

They draw their own small scenes, no card and no net: `python -m pytest -q tests/test_one_light.py tests/test_one_drawing_outward.py tests/test_same_drawing.py`.
