# From pictures to a scene you can walk through

Every program behind the forest on our [comparison page](https://gigasplat.flyreelstudio.eu/en/compare/), in the order of use. They work on any scene: a room, a thing on a table, a street, a wood. You do not have to run them yourself: give your AI agent
the [guide](../../skills/splat-scene/SKILL.md), it knows this order and asks you only what it cannot see.

**What you need:** Python with torch, numpy, scipy and Pillow, an NVIDIA card with [gsplat](https://github.com/nerfstudio-project/gsplat) for the steps marked "card", and a trainer; the commands here are for
[Spirula](https://github.com/harry7557558/spirula-studio). An 8 GB laptop card is enough.

**First of all** `python scripts/scene/check_tools.py`: it starts the trainer, draws one splat with gsplat, and says for everything that is missing where to get it. Get it, do not swap it: the settings and checks below were made with these programs, and
we have tried no other trainer with them, even if one happens to be installed already. [Other trainers](../../skills/splat-scene/references/train.md) are for people who ask for one, or whose computer cannot run Spirula.

## 1. Which pictures to ask for

| Program | What it does |
|---|---|
| [`first_folder.py`](first_folder.py) | the beginning: writes the request that measures the person's photo, makes the first scene folder from the answer (and from a short walk), and plans that walk. No card, nothing is sent |
| [`growth/look_round.py`](growth/look_round.py) | the first request of a scene made from one photo: to all sides at once; with `--along` such a round at every step of the walk |
| [`things/`](things/README.md) | finds the things of the scene and plans closed rings of cameras round them |
| [`growth/`](growth/README.md) | finds what a visitor would see and no picture has shown, and plans cameras for it |
| [`growth/even_cover.py`](growth/README.md#even-over-the-whole-scene) | how much of what a walker sees is known from near, and the smallest set of new cameras for the rest, each holding on to what is known. With `--levels --gate`: is the scene ready to train and to show, on every floor? No card |
| [`growth/walk_behind.py`](growth/README.md#behind-a-row-of-columns) | cameras for a passage that is only seen from outside: behind columns, a side aisle, a corridor. No card |
| [`send_request.py`](send_request.py) | writes a planned request with the known pictures that go along, checks it and tells its price. It sends only with `--paid-send`, and never above `--budget` for all requests of the folder together |

Generating pictures costs credits at the service; everything below costs nothing but time.

## 2. One folder, and what the pictures agree about

| Program | What it does |
|---|---|
| [`atlas_to_scene.py`](atlas_to_scene.py) | requests and their downloaded views become one scene folder |
| [`vote.py`](vote.py) | all pictures vote on every picture: what does not fit the others is masked. `--verdicts` takes out a view that looks bad to you although the others trust it |
| [`growth/what_came.py`](growth/README.md#after-every-round-which-cameras-were-good) | after every round of requests: which views came home whole, and what they had in common, so that the next plan is better than the last. No card |
| [`near_depth.py`](near_depth.py) | keeps the depth only where it can be trusted, near by |
| [`start_points.py`](start_points.py) | new pictures of a new place in a scene that is trained already: the training begins with their own points, so the place does not stay fog. No card |

Do you have cameras of your own? The programs of step 3 read a `transforms.json` (Nerfstudio) with the pictures and a depth for each of them.

## 3. One light, one drawing, one sky

| Program | What it does |
|---|---|
| [`even/one_light.py`](even/README.md#one-light) | one light for all pictures; dark places keep their drawing |
| [`even/mark_surfaces.py`](even/README.md#water-glass-mirrors-and-sky) | marks water, glass, mirrors, screens and sky (card) |
| [`even/carry_drawing.py`](even/README.md#one-drawing) | leads the drawing of bark, plaster and gravel from the first photo outwards, never over the marks (card) |
| [`even/same_drawing.py`](even/README.md#does-the-one-drawing-help-here) | says how much the pictures quarrel about the fine lines, and whether the step before made it better or worse (card) |
| [`clean/`](clean/README.md) | after the training, with a card of 24 GB: a model cleans whole drives of the camera through the scene, and the training goes on with them. The largest gain we measured on a whole scene |
| [`repair/`](repair/README.md) | after the training: an open model gives the crispness back (card; for research, can be switched off) |
| [`sky/`](sky/README.md) | last: one clean sky behind the scene (card; leave it out in a room); under water the deep is that sky, `far_water.py` marks it |

All of it in one go, with `SCENE` as the folder of step 2:

```
python scripts/scene/even/one_light.py     SCENE     --out light.json --apply SCENE-LIT
python scripts/scene/even/get_recogniser.py
python scripts/scene/even/mark_surfaces.py SCENE-LIT --out MARKS --sheet marks.jpg
spirula train 3dgs --disable-viewer 1 --data SCENE-LIT --output-dir-prefix runs --output-dir-name trial --train-resolution-divisor 2 --cap-max 1000000 --num-iterations 3000 --depth-supervision-weight 0.2 --depth-unit-scale-factor 0.0025 --calib-correction off
python scripts/scene/even/carry_drawing.py SCENE-LIT --out SCENE-ONE --ply runs/trial/trial.ply --marks MARKS --sheet one.jpg
python scripts/scene/even/same_drawing.py  SCENE-LIT SCENE-ONE --ply runs/trial/trial.ply

# SCENE-ONE does not agree better? Then go on with SCENE-LIT. The full training gives runs/full/full.ply: skills/splat-scene/references/train.md

python scripts/scene/sky/sky_marks.py   SCENE-ONE --marks MARKS/sky --out SKY2 --sheet skymarks.jpg
python scripts/scene/sky/sky_picture.py SCENE-ONE --marks SKY2 --out sky.png
python scripts/scene/sky/sky_splats.py  sky.png --scene SCENE-ONE --out sky.ply
python scripts/scene/sky/put_sky.py     SCENE-ONE runs/full/full.ply sky.ply --marks SKY2 --out NEW.ply
```

Look at the sheets `marks.jpg`, `one.jpg`, `skymarks.jpg` and at `sky.png` before you go on: a wrong mark is seen there in seconds.

**Try it on a few pictures first.** We ran exactly these commands from a fresh copy of this repository on 70 pictures of our forest, with trainings of 800 steps: seven minutes on a laptop with an RTX 3070. The whole forest, 2,462 pictures, needs about two hours
for the light, the marks and the drawing, and the trainings come on top.

## 4. Is it good?

| Program | What it does |
|---|---|
| [`score.py`](score.py) | **after every training:** is the new scene BETTER, WORSE, MIXED or SAME against the one before, as a whole and by kind of place? Picture by picture, on pictures the training never saw and on older ones; says which places broke, draws the pictures that lost and won most, keeps a history. A card, or slowly and coarser the processor |
| [`growth/step_aside.py`](growth/step_aside.py) | compares scenes on the walk **and beside it**, where weak places show first (card) |
| [`things/thing_score.py`](things/thing_score.py) | how well one thing is shown in pictures the training never saw (card) |
| [`cut_floaters.py`](cut_floaters.py) | cuts scraps out of the air. The judge: the depth of the pictures, sky marks (`--sky`), a closed ring round a thin thing (`--outline`), or a cleaner scene. No card |
| [`cut_by_depth.py`](cut_by_depth.py) | for a scene that is good already and still has a veil: every picture votes with its own depth, does it look through a splat or have its surface there. Checks the scale first and takes the margin from your pictures. Finer than the one above. A short training must follow. No card |

## 5. Hand it over

| Program | What it does |
|---|---|
| [`levels/`](levels/README.md) | the four files of a finished scene: the full `.ply`, a small `.sog`, levels of detail for superspl.at and weak phones, and the pictures with their cameras in the layout of COLMAP, to train on in any program. Every level is joined from the one above and trained shortly (card), then packed and checked (processor) |
| [`flight/`](flight/README.md) | a flight of the camera through the finished scene: says where the camera comes too near to something and to which side there is air (no card), writes the settings file for superspl.at (no card), a sheet of pictures and a film (card) |

## Found something better?

Most of this was measured on one forest and on small trials; the guides say where it fails. A better way, or a scene where a step does harm, is a welcome pull request: [`tricks/`](../../tricks/README.md) shows how one is written and checked.
