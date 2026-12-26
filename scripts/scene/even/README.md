# One light for all pictures of a scene

Every request of a generator paints the same place a little lighter, paler or with more haze. The training averages this, and a visible frame stays round the first photo. `one_light.py` gives every generated picture one gain and one shift per
colour, solved for all pictures together from the points they share. The person's own photos are never touched and hold the solution.

```
python scripts/scene/even/one_light.py SCENE --out light.json --apply SCENE-LIT
```

It needs the depth of every picture, numpy, scipy, Pillow and torch. A graphics card is used when there is one, a processor is enough for some hundred pictures. The scene itself stays as it is; `SCENE-LIT` is a new folder that the trainer takes.

**Dark places keep their drawing.** Far from the photos a solved shift goes on growing, and crowns turn black. So the darkest twentieth of a picture has to stay above `--low`. Measured on 191 pictures of our forest (180 of them generated, drawn by lot):

| Limit | Error against the photos (lower is better) | Pictures pressed to black |
|---|---|---|
| none | 29.6 | 14 |
| one dark value for all pictures (what our published forest had) | 41.8 | 0 |
| the dark places each picture really has (now) | **31.3** | **0** |

The forest in the comparison was made with the middle row. The last one is newer and has not been trained with yet.

**Not here yet:** leading one drawing outwards and marking water, glass and mirrors. Both are open tasks: [`one-drawing-outward`](../../../tricks/WANTED.md#one-drawing-outward), [`not-solid`](../../../tricks/WANTED.md#not-solid).
The test draws its own small scene: `python -m pytest -q tests/test_one_light.py`.
