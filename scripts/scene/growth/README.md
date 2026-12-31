# Where to put the next cameras

A scene made of generated views looks right from where its pictures were taken. Step aside, and you see the side of a trunk or a table that no picture
shows: there the splats smear. These scripts measure which sides that are, and plan the next groups of cameras so that each of them continues what is
already shown. They work for a room, one object, a street or a wood: nothing about the kind of scene is written in them, every length is a share
of one length measured from the first photos.

**The rules, the numbers of views and the order are in one place: [where the cameras stand](../../../skills/splat-scene/references/generated-views.md#4-where-the-cameras-stand).** This page only says how the programs are used.

A new scene begins with `look_round.py scene --out plan --along`: one round of 31 looks at every step of the whole walk, branches and flights too, the first at the first photo. The steps are
short where things stand close and long on open ground. It needs no graphics card and no splats. Send the rounds one after the other, each with the views of the ones before.

Do things stand in the scene? Then close a ring round each of them when the way is known ([`things/`](../things/README.md)), and let these scripts fill what is still blind.
Two measures, on purpose: whether a view may be asked for is judged by what is known from within 37 degrees; whether a *side of a thing* is shown, by 15 degrees, because round a thing the fine drawing has to
fit as well. `blind_sides.py`, `plan_growth.py` and `plan_rings.py` use the second one and are therefore stricter.

## What you need

- A scene folder made by [`atlas_to_scene.py`](../atlas_to_scene.py) and judged by [`vote.py`](../vote.py). Without `votes.json` every view counts as known.
- The splats trained from it as `.ply`, **in the same coordinates**. Some trainers move or scale a scene; then the plan is worthless.
- An NVIDIA card, Python with `torch` (CUDA), [`gsplat`](https://github.com/nerfstudio-project/gsplat), and this repository with its requirements.
  gsplat may be there and still not draw: `python scripts/scene/check_tools.py` tries it and says how to get one that does.

## The order

```text
python scripts/scene/growth/scene_scale.py scene
python scripts/scene/growth/blind_sides.py scene --model scene.ply --out growth
python scripts/scene/growth/plan_growth.py growth
python scripts/scene/growth/pick_context.py scene --model scene.ply --plan growth/growth.json --group 1
```

1. `scene_scale.py` prints which way is up and `reach`, how far a visitor may leave the walk. It needs no graphics card. If `reach` is not what you
   want, give your own to `blind_sides.py` with `--reach`.
2. `blind_sides.py` draws `blind.jpg`, a map from above: green is shown, red is blind. Look at it first. A place that a picture looks through from that side is
   answered too, nothing is there: a trained scene holds haze, and nobody should buy pictures of it. It also prints the shares by the height of the visitor, from the
   ground to the crowns: cameras that all stand at the height of the eye leave the tops, the undersides and the ground behind things blind. `--flat` measures that height only.
3. `plan_growth.py` draws `growth.jpg`, the same map with the cameras, one colour and number (R1, R2, ...) for each request, and writes `request-N-cameras.json`: the
   list for `targetCameras` of `atlasGenerate`. `growth_side.jpg` shows the same cameras from the side: a plan whose cameras form one thin layer is not finished. `--views 64` plans less, `--width 960 --height 720` another picture size.
4. `pick_context.py` names the known pictures that go along with request N (`request-N-context.json`): always the walk, then those that show the same
   surfaces from the nearest angle, 90 in all. `views.json` tells which picture came from which request. It also
   prints how far the nearest known look is from each new view. Some views must be within 15 degrees; the others hold on to them, because the views of a
   request are drawn together. When none is, the request jumps into the unknown: do not send it.

How to send a request, what it costs and why to ask before each one: [generated-views.md](../../../skills/splat-scene/references/generated-views.md). To send it:

```
python scripts/scene/send_request.py REQUESTS --name r5 --cameras PLAN/request-1-cameras.json --context PLAN/request-1-context.json --scene SCENE --budget 2000
```

That is the rehearsal: it writes `REQUESTS/r5.json` and says the price; nothing is sent. The same line with `--paid-send` buys it, once, and puts the views into `REQUESTS/r5`.
The very first call of a folder also gets `--walk FIRST/frames.json` of [`first_folder.py`](../first_folder.py) and `--prompt`; `--help` says what they hold.

**Requests side by side wait for each other.** Make the scene folder again with the new request, let the frames vote, and ask whether the request showed what it was sent for:
`python scripts/scene/growth/check_gain.py scene growth --groups 1`. Less than half of the promise means stop. Else run only step 4 for the next group, with the
new folder and the old plan and model. A group whose neighbours were voted down has nothing to hold on to: start again at step 2 with the new folder.
After the last group train the scene again and measure it with step 2.

**If the next group stands where the last one stood, stop.** Then the plan asks for something the pictures cannot show. Do not send it, find out why first.

## Even over the whole scene

Rings close things, rounds show the walk, and between them stay places that no picture shows. This asks the walker, and needs no trained scene:

```text
python scripts/scene/growth/even_cover.py scene --out even
python scripts/scene/growth/even_cover.py scene --out even --requests 5
```

It says how much of what a walking person sees is known from near, and what every next request would add; then it plans the requests, one band across the walk each. In a street with 1,021 pictures 58 % was known: ten places
had been shown again and again, and most of one end never from near. The first request promises 8 %, the fifth 2 %.
**Expect two thirds of the promise at most:** for 134 views that we bought the plan said +11 % and the pictures gave +7 %; for 416 others, halls and upper floors among them, it was a little over half. The program takes the share of your own views
that came home whole when it is lower. **Stop where the gain gets small.** Every planned camera knows at least a third of what it will see, from pictures or from a camera before it (half until 31 December 2026: 480 later views that knew 30 to 50 % came home as good as those that knew more). `plan_growth.py` still asks for half, for it counts only what is shown from nearly the same side. What cannot be reached like that is named ("needs a jump"): buy the edge first and plan again. `map.jpg` shows the known looks green, the others red, the new cameras blue.

**Before the full training, and before you show a scene to anybody, run the gate:**

```text
python scripts/scene/growth/even_cover.py scene --out cover --levels --gate
```

The last line says `READY` or `NOT READY`, with the worst level, the worst height there and the number of requests that are missing. The exit code is 1 when the scene is not ready.

- `--levels` asks from every known floor, not only from that of the walk: galleries, terraces, stairs, a lower court. Without it a gallery that no picture was taken from is not noticed.
- `--gate` wants 80 % of what cameras in free air can show at all (the ceiling), on every level apart. `--gate 0.7` sets another share.
- A spot is known when a picture stands at most 1.5 times as far as the visitor and within 37 degrees of his look, with these switches and without them. Before 29 December 2026 the plain call counted
  1.6 times and 60 degrees; `--old-rule` does it still. Do not compare the numbers of the two.
- The table says how many pictures show a spot (0, 1, 2, 3 and more), for every level and every height of the surfaces. Then come the views, requests and credits for 50, 70 and 85 %, and the whole bill
  from nothing. "Count on" is the honest number: a third of every promise or more gets lost.
- `cover.json` has all numbers. Every level has a map of its own.
- With `--requests N` the cameras come from all levels. After new views let them vote and run the gate again: what they show for the first time counts from then on.
- It cannot count what no picture has shown yet. A room behind a closed door is not missing for it. Look at the maps, too.

Send every second band first, let the views vote, then plan again. Look at every view that goes out of the scene: there the service makes things up. Those views stay out.

## After every round: which cameras were good

```text
python scripts/scene/growth/what_came.py scene --bodies r1.json r2.json r3.json
```

A table of all requests (views whole, with a mask, lost), then every property of a view that could be the cause: how much of it was known, the angle to the nearest known look, distance, height, tilt, the number of
pictures that went along. Each one is cut into three parts, and "tells" says how well it parts the good views from the others, in all and inside the same request. **Change the next plan by what it says, and count only the share of views that came home whole.**

What it said for 1,481 views of 47 requests in one street with halls and galleries:

| | views | whole | with a mask | lost |
|---|---|---|---|---|
| half and more known before | 719 | 80 % | 17 % | 3 % |
| under half known | 762 | 63 % | 28 % | 9 % |
| under 35 % known | 436 | 60 % | 29 % | 11 % |
| nearest known look within 8° | 183 | 89 % | 10 % | 1 % |
| 8 to 60° | 723 | 76 % | 21 % | 4 % |
| over 120° or never seen | 396 | 58 % | 29 % | 13 % |
| from the street, eye height | 511 | 78 % | 20 % | 2 % |
| in the halls of the ground floor | 439 | 75 % | 21 % | 3 % |
| before the upper floors | 333 | 71 % | 21 % | 8 % |
| in the halls of the upper floor | 198 | 44 % | 36 % | 20 % |

- The distance to the surface and the number of pictures that went along (45 to 90) said nothing, the average of a request little: look at each view. Ten requests in which four or more views knew less than half came home with 56 % whole, the others with 76 %.
- The halls of the upper floor were bad even where half was known, so there is a second cause: the judge. Many far, older pictures looked in there and contradict each other. Three of the worst requests, judged again with one voice for each old request and only from cameras at most three times as far, went from 24 to 60 whole views of 96. In one round two requests went into such halls with the same known share: 32 of 32 came home whole in a new place, 9 of 32 where an earlier request had already failed. So look first why a place failed; the same request again fails again.
- "Whole" is the word of the older pictures. Where nothing was known they cannot object, so a request into an empty end of the street looked better than it was.
- These are the numbers of one scene. Run it on yours.

## Behind a row of columns

A visitor walks behind the columns, into the side aisle, along the corridor behind an arch. Cameras of the open place see only slices of it, and rings do not get in. One request that goes in and walks
through draws wall, floor, ceiling and the backs of the columns together:

```text
python scripts/scene/growth/walk_behind.py scene --out aisle
python scripts/scene/growth/walk_behind.py scene --out aisle --way=-9.5,-19 --way=-9.2,-42 --wall left
python scripts/scene/growth/pick_context.py scene --model scene.ply --plan aisle/growth.json --group 1
```

The first line draws `map.jpg`: the scene from above at the height of the eyes, with a grid. Read the corners of the passage from it; the second line plans the cameras. Seven such requests in
one street (206 views, 2,340 credits) gave seven passages that fit together inside, at the first try.

**The training must begin with these pictures.** Two hundred new ones among a thousand get few steps each, and the trainer fills the space before them with fog. So:

```text
python scripts/scene/start_points.py scene --requests 31 32 --base scene.ply --out start.ply --times 3
```

It puts every pixel of the new pictures at its own depth into the trained scene and takes away what hung in the way; the trainer goes on from `start.ply` (`--init-ply`). The program's head has the whole line.

## Did it help? Step aside and look

`python scripts/scene/growth/step_aside.py scene before=old.ply after=new.ply --out aside` compares trained scenes where a visitor may really stand: at five places of the walk and beside it (`--aside 0 0.3 0.6`, shares of `reach`), six directions
each. It prints the share of pixels whose splats lie on one surface, specks, detail, and how often a thin splat hangs right before the eyes, and it writes one sheet for each scene. The score at the pictures of the training shows none of this. To compare: our finished forest of 8 million splats has 90 % on one surface on the walk and 88 % beside it; a trial of 800 steps with 70 pictures had 12 % and 9 %. Two scenes of 8 million take 47 seconds on a laptop card.

## What was tested

`python -m pytest tests/test_growth_kinds.py` draws a room, one object and a street by code, each also turned, moved and 25 times larger, and runs these
commands on them. Up is found within 1 degree, both sizes give the same places, no camera stands at a surface or behind a wall, and every request holds
on to what is known. In the drawn room the first request alone brings the near surfaces that are over 30 degrees blind from 85 to about 33 % on the walk
and from 79 to about 24 % next to it, and what the plan promised is what comes (12.1 and 12.5 points). A veil that only the trained scene has does not make more sides blind. Without an NVIDIA card these tests are skipped, and only the scale, the choice of known pictures and the camera
format are tested.

On one real scene, a forest path with 794 known pictures and 2 million splats near the walk, all commands ran. `blind_sides.py` took three minutes on a
hot laptop card (RTX 3070, 8 GB), the others seconds. The drawn street needed under 2 GB of its memory.

Requests planned by the same rules were really sent in two places, the forest and a street between tall statues. Of a real room only the first request was; a real single object was never tried. Not tested either: depth in `.npy` from another tool;
walks of more than about ten pictures.
