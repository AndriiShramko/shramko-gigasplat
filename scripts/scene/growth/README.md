# Where to put the next cameras

A scene made of generated views looks right from where its pictures were taken. Step aside, and you see the side of a trunk or a table that no picture
shows: there the splats smear. These scripts measure which sides that are, and plan the next groups of cameras so that each of them continues what is
already shown. They work for a room, one object, a street or a wood: nothing about the kind of scene is written in them, every length is a share
of one length measured from the first photos.

## What you need

- A scene folder made by [`atlas_to_scene.py`](../atlas_to_scene.py) and judged by [`vote.py`](../vote.py). Without `votes.json` every view counts as known.
- The splats trained from it as `.ply`, **in the same coordinates**. Some trainers move or scale a scene; then the plan is worthless.
- An NVIDIA card, Python with `torch` (CUDA), [`gsplat`](https://github.com/nerfstudio-project/gsplat), and this repository with its requirements.

## The order

```text
python scripts/scene/growth/scene_scale.py scene
python scripts/scene/growth/blind_sides.py scene --model scene.ply --out growth
python scripts/scene/growth/plan_growth.py growth
python scripts/scene/growth/pick_context.py scene --model scene.ply --plan growth/growth.json --group 1
```

1. `scene_scale.py` prints which way is up and `reach`, how far a visitor may leave the walk. It needs no graphics card. If `reach` is not what you
   want, give your own to `blind_sides.py` with `--reach`.
2. `blind_sides.py` draws `blind.jpg`, a map from above: green is shown, red is blind. Look at it first.
3. `plan_growth.py` draws `growth.jpg`, the same map with the cameras, one colour and number for each request, and writes `request-N-cameras.json`: the
   list for `targetCameras` of `atlasGenerate`. `--views 64` plans less, `--width 960 --height 720` another picture size.
4. `pick_context.py` names the known pictures that go along with request N (`request-N-context.json`): always the walk, then those that show the same
   surfaces from the nearest angle, 90 in all. `views.json` tells which picture came from which request. It also prints how
   far the nearest known look is from each new view. The first ones should be within 15 degrees; the later ones hold on to them, because the views of a
   request are drawn together. When no view is within 15 degrees, the request jumps into the unknown: do not send it.

How to send a request, what it costs and why to ask before each one: [generated-views.md](../../../skills/splat-scene/references/generated-views.md).

**Then one request at a time.** Make the scene folder again with the new request, let the frames vote, and run only step 4 for the next group, with the
new folder and the old plan and model. A group whose neighbours were voted down has nothing to hold on to: start again at step 2 with the new folder.
After the last group train the scene again and measure it with step 2.

## What was tested

