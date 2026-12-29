# From views to a scene: three ways, one set of views

Facts about other programs were read on their own pages on 23 December 2026. Things change: open the linked page before you promise anything.

## What a set of views looks like

One folder serves all ways:

```text
scene/
  transforms.json     cameras, one entry per picture (the format of Nerfstudio)
  images/000.jpg
  depths/000.png      16-bit; 0 = not known
  masks/000.png       white = use, black = ignore; for all pictures or for none
  points3d.ply        some coloured start points, for example every 50th sure depth point
```

At the top of `transforms.json`: `"camera_model": "OPENCV"`, `"ply_file_path": "points3d.ply"` and the list `frames`. Each entry: `file_path`, `depth_file_path`, `mask_path`, `fl_x`, `fl_y`, `cx`, `cy`, `w`, `h` and `transform_matrix`, the 4 x 4 camera-to-world matrix with the axes right, up, back.

**From Atlas views.** A camera with `"coordinateSystem": "rub"` has these axes already: rotation from the quaternion (order x, y, z, w), position into the last column, nothing to turn. Depth comes as an EXR in world units, measured along the
viewing direction. Store `round(depth / 0.0025)` as 16-bit and tell the trainer the same number (it reaches 163 units). Write 0 for NaN, for infinity and where the confidence is low. Resize the picture to the grid of the depth, or give the camera of that grid.
`python scripts/scene/atlas_to_scene.py --request r1.json --views views/request-1 --out scene` does all this ([with several requests](generated-views.md#7-the-frames-vote)), and `python scripts/scene/vote.py scene` adds the masks. The first script puts each frame
of the walk in several times, up to a fifth of all looks and at most 6 times ([why](#how-often-the-walk-comes)). **Look at the check before you train:** the script lays the depth of frames into their neighbours, prints how many points fit and draws `check.jpg`. The pictures must lie on each other. If you
write a converter of your own, make the same check. Run on our one scene.

**From real photos** the folder of COLMAP (`images/` and `sparse/0/`) is enough; no `transforms.json` needed.

| Takes | Spirula Studio | gsplat | Nerfstudio | Brush | LichtFeld Studio | Postshot | World Labs API |
|---|---|---|---|---|---|---|---|
| `transforms.json` | yes | example trainer: no, COLMAP | yes | yes | COLMAP named | COLMAP and others | no: a JSON request per frame |
| depth maps | yes | own option, from COLMAP points | only methods with a depth loss | not named | not checked | not named | required for every frame |
| masks | yes | yes, if the data has them | yes | yes, folder `masks` | not checked | own masking | yes, for all frames or none |

"Not named" and "not checked" mean: we did not find it on the page we read. Ask the program, do not guess.

## (a) Own card, Spirula Studio: the way we tested

[Spirula Studio](https://github.com/harry7557558/spirula-studio): GPL-3.0, one program without Python, Windows, Linux, macOS on Apple Silicon, cards of NVIDIA, AMD, Intel and Apple through Vulkan (docs). We ran version 2026.12.15 on Windows with an 8 GB
NVIDIA laptop card: 635 pictures of 1280 x 720, 4 million splats, 10,000 steps, 16 minutes. Costs nothing but electricity.

**Is it here?** `spirula --version` answers, or `python scripts/scene/check_tools.py --spirula PLACE`. If not, get it; that is one download and no installation. Tell the person the file and its size, wait for the yes, load it from the
[release 2026.12.15](https://github.com/harry7557558/spirula-studio/releases/tag/v2026.12.15), check it with `check_tools.py --file DOWNLOAD`, unpack it into a folder of its own and call the program by its full path:

| Computer | File | Size |
|---|---|---|
| Windows | `spirula-2026.12.15-windows-vulkan-x86_64.zip` | 89 MB |
| Linux, Intel or AMD processor | `spirula-2026.12.15-ubuntu-vulkan-x86_64.zip` | 83 MB |
| Linux, ARM processor | `spirula-2026.12.15-ubuntu-vulkan-arm64.zip` | 81 MB |
| Mac, Apple Silicon | `spirula-2026.12.15-macos-vulkan-arm64.dmg` | 89 MB |

Another trainer that is already installed is no replacement: the settings below, the depth, the masks and the checks were tried with this one only.

**Always with `--disable-viewer 1`.** Without it the program does not end after the last step: it keeps a web page of the scene open for the whole network (port 7007), holds the graphics card, and a script waits for it for ever.

A trial first (half size, a few minutes), then the full run. The scene comes out as `runs/trial/trial.ply`:

```text
spirula train 3dgs --disable-viewer 1 --data scene --output-dir-prefix runs --output-dir-name trial --train-resolution-divisor 2 --cap-max 1000000 --num-iterations 3000
```

Look at the trial for what is missing or stands wrong. Do not judge the surfaces or a setting by it: in our street 27 % of the pixels lay on one surface in the trial, 73 % after the full training of the same pictures.

For generated views with depth and masks these flags gave our best run: `--sh-degree 1 --cap-max SPLATS --num-iterations STEPS --depth-supervision-weight 0.2 --depth-unit-scale-factor 0.0025 --depth-distortion-reg 0.1
--distortion-reg-warmup THIRD --refine-stop-num-iter QUARTER --min-opacity 0.05 --opacity-reg 0.001 --noise-lr 16 --noise-lr-final 0.16 --alpha-reg-weight 0.05 --alpha-reg-warmup THIRD --background-transparency-suppression noise
--floater-suppression strong --calib-correction off --use-bilateral-grid 0 --use-ppisp 0`. Put numbers for the four words: STEPS from [how many steps](#how-many-steps), THIRD and QUARTER are those shares of it, SPLATS from [the ladder](#how-many-splats). In our forest that was 24,000, 8,000, 6,000 and 8,000,000: one scene on an 8 GB card, not a setting to copy. Why each is there: [how one scene was made](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/docs/how-one-scene-was-made.md#training-what-went-in-and-why). `--calib-correction off` is for generated views, whose cameras are exact; leave it and the last two out for real photos.

Pictures of different requests differ in brightness, 5 to 20% on the same surface. Do not drop a view for it and do not correct pictures by hand: `one_light.py` does it for all together ([before the training](generated-views.md#one-light-and-one-drawing-before-the-training)). The trainer cannot do it instead. We trained 289 views of nine requests with and without the
trainer's own per-photo correction (`--use-bilateral-grid 1`): 22.49 against 22.47 dB on kept-out views. What a view must get right is the form.

**A penalty on faint splats is no cure for haze.** We had set `--opacity-reg` to 0.03, three times the default, against rubbish in the air. It thins every surface until many half-transparent splats stand where one solid one should. With 0.001
and the noise settings above surfaces came out more solid in both short trials. We tried the default (0.01) again on better views: the worst of five.

Close other programs that use the graphics card. A full card does not stop, it gets many times slower. Do not delete splats while a scene trains; it lowered our scores.

### How many steps

**About ten looks at every picture, for a training from nothing and for going on alike: steps = 10 x the entries of `transforms.json`** (the trainer takes one picture a step). More brought little. This is the one place for the rule; the numbers behind it are [here](what-works.md#a-finished-scene-made-better-near-views-a-short-training-then-the-depth), measured for going on.

- **It is where you begin, not a proof.** Go on from the result (`--init-ply`) as long as [`score.py`](check-and-clean.md#judge-every-training) says BETTER on the pictures kept out, and stop when a further part brings under 0.2 dB.
- **Few pictures need more:** with 70 pictures ten looks are 700 steps, and a trial of 800 was only a trial (12 % of the pixels on one surface; the finished forest had 90 %). There the scores decide, not the rule.
- **A few new pictures among many old ones** come two or three times as often (`start_points.py --times 3`) instead of more steps for all.
- **Real photos:** not measured by us; begin with the trainer's own number.
- Repairs are shorter and say so themselves: about four looks after a cut with frozen places, about one after `cut_by_depth.py`.

### Depth only near by

The service keeps the look of far things from request to request, but not their distance. If the trainer is told all of it, a far tree stands in several places. So give it depth near the visitor only and let the pictures decide about
the rest. In a short trial with four rings the share of neighbouring pixels on one surface rose from 56 to 60 % on the walk, and from 49 to 52 % two units aside, with the depth cut at 15 units.

`python scripts/scene/near_depth.py scene` does it: without `--within N` it cuts at the middle depth of the walk's frames and prints the number. The full depth is kept in `depths_full/`; `--undo` brings it back. Do it after the votes, they need all
depth. Real photos do not need this.

Tried on the same views and not worth the trouble: each near frame several times, a higher weight for structure (SSIM), masks that leave far things to one frame (one point at most).

### How often the walk comes

The frames of the walk are the reference that everything else is built on, and the visitor sees most from there. Eleven of them drown among 900 generated views. We put each in again and again and finished the same scene twice:

| The walk's share of all looks | On the walk | On kept-out views | Hangs in the air |
|---|---|---|---|
| 7 % | .178, 25.6 dB | .591 | 3.3 % |
| 19 % | **.152, 26.6 dB** | .592 | 3.5 % |

(LPIPS, lower is better.) The walk became sharper and the rest lost nothing. `atlas_to_scene.py` does it by itself; `--walk-times N` sets another number.

**A fifth of the looks, but at most 6 times each:** the program stops there. With 2,000 pictures a fifth would mean that each photo comes nearly 50 times. It is then learned by heart, and its frame stands in the scene: crisp inside, soft behind the edge. Measured on one tree at the edge of a photo: the fine drawing behind the edge was 58 % of that inside with 43 turns and 66 % with 4. The trainer sees the frames of the walk, so
their number says how well the scene keeps them; only the kept-out views say whether it is right elsewhere.

### The last step: crisp looks

When the scene is trained, `python scripts/scene/repair/repair_looks.py scene scene.ply --out scene-repaired` puts cleaned looks of the scene in the place of the generated views, and the training goes on from `scene.ply` for a quarter of its steps.
The program runs unless it is switched off (`GIGASPLAT_REPAIR=off`), but it is not for every scene. **Leave it out**

- when the scene is for commercial use;
- when thin things matter: a railing, a mast, twigs, a raised trident. In one trial a prong was lost;
- when there is no NVIDIA card.

Otherwise make it, keep the scene from before, and let [`score.py`](check-and-clean.md#judge-every-training) judge it like any training. In our forest the pictures of the walk won (26.3 to 26.9 dB) and those farther out lost 0.3 to 0.6. Not BETTER: go back. Tell the person in one calm sentence: *"The last step uses an open model of NVIDIA that is free for research and evaluation; if the scene is for commercial use, I leave it out."*
The steps after the repair learn from the training pictures too, not only from the repaired looks, and every look is matched to its picture by the camera, not by the file name.
Look at `repair.jpg` before you train on. Numbers, limits and the guard against made-up things: [README](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/repair/README.md). It needs an NVIDIA card with about 4 GB free and fetches 5.2 GB once: say so before.

## (b) Another trainer

| Program | Licence and price | Runs on | Good to know |
|---|---|---|---|
| [Brush](https://github.com/ArthurBrussee/brush) | Apache-2.0, free | Windows, macOS, Linux, Android; NVIDIA, AMD, Intel; also in Chrome and Edge ([demo](https://arthurbrussee.github.io/brush-demo)) | easiest to try without installing; last release September 2025 |
| [gsplat](https://github.com/nerfstudio-project/gsplat) | Apache-2.0, free | Python with CUDA, so NVIDIA; Linux, Windows | a library for people who program; its example trainer reads COLMAP folders |
| [Nerfstudio](https://github.com/nerfstudio-project/nerfstudio) | Apache-2.0, free | Python, NVIDIA; Linux recommended, [Windows less tested](https://docs.nerf.studio/quickstart/installation.html) | many methods, more to install |
| [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) | GPL-3.0; source free, ready Windows program through paid access | NVIDIA, GTX 16 or RTX 20 series and newer | also an editor for splats |
| [Postshot](https://www.jawset.com/) | closed; the free plan is non-commercial and does not export PLY or SPZ | Windows, NVIDIA RTX 2060 or better | a window for everything; read plans and prices on its site. Its command line refused to train without a Studio licence (version 1.1.69) |

None of these was tested by us with our views. Take one only when the person asks for it by name, or when Spirula was started on their computer and failed; then say what is lost (the depth, the masks, our settings) before you begin. That one of them is installed and Spirula is not is no
reason: an agent of ours did that, wrote a converter for nothing and had to begin again.

## (c) World Labs API: `posedImages2Splats`

[Their guide](https://docs.atlas.worldlabs.ai/posed-images-to-splats) (docs) and one run of ours:

- **Takes** 2 to 512 frames, each with picture, camera and depth, all on one grid (1280x720, 720x1280, 960x720 or 528x704). Masks for all frames or for none. A draft (`"refine": false`) takes 2 to 32.
- **Gives** an SPZ file in the frame of your cameras. Our refined run came back with 2,000,000 splats. It takes up to about 30 minutes, a draft about 30 seconds (docs).
- **From the SPZ to the hand-over.** The [`splat-transform`](https://github.com/playcanvas/splat-transform) page lists SPZ as input (docs): `splat-transform scene.spz -r 0,0,180 NAME.ply`, and the same with `NAME.sog`. Not tried by us with a file of this service: look which turn makes it stand upright ([how](show.md#what-a-finished-scene-hands-over)). That is two of the four files.
  The levels and the COLMAP archive need an NVIDIA card. Say so, and keep the scene folder: with it both can be made later on another computer.
- **The request itself.** No program of ours that is public writes it from the scene folder. Their guide and their own skills for agents show its form; check it with the free rehearsal of [section 6](generated-views.md#6-rehearse-pay-look), schema `PosedImages2SplatsRequest`.
- **Costs** on 22 December 2026: draft 500, refined 5,000 credits (1,000 = $1). Failed runs are free (docs). The person reads today's price in their account.
- **Rights.** Free credits: personal, non-commercial use only, and the service may train on the content. Paid access: the result is theirs ([terms](https://docs.atlas.worldlabs.ai/terms-of-service) 2.3, 2.6; [our summary](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/docs/warnings.md)).

Choose it when there is no usable card, or for a refined version of a scene that is already good at home. Before you pay:

1. Look for cameras inside things (`scripts/qa/cameras_inside.py`) and leave them out.
2. Choose the frames: the walk, all trusted views except the kept-out ones, then the best of the rest with masks.
3. **Think in splats per volume.** The run has one budget for all that the frames show. Ours spent 26 % on the 8 units around the path and 57 % on what lies beyond 15. Leave the far field out, or give it a run of its own.
4. The run keeps what the frames agree on. It does not repair views that contradict each other.

Draw the result with anti-aliasing (`rasterize_mode="antialiased"` in gsplat) when the SPZ header has the flag `0x40`. Otherwise it is strewn with black and white dots.

## How many splats

Nobody names a number. [`scripts/qa/splat_ladder.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/qa/splat_ladder.py) trains with 1, 2, 4, 8 million and so on, scores each step on pictures the scene never saw, and stops when

- twice as many splats make no score better by 3 %: the step before is enough;
- the trainer did not use what it was allowed;
- the next step would not fit into the card while quality still grows: then train in pieces.

It needs a training command, a command that prints the scores as one line of JSON, and Python; nothing else. With Spirula Studio, which writes the scores of kept-out pictures into `metrics.json`:

```text
python scripts/qa/splat_ladder.py --out runs/ladder --start 1000000 --max 16000000 --higher psnr
    --train "spirula train 3dgs --disable-viewer 1 --data scene --output-dir-prefix runs/ladder --output-dir-name {name} --cap-max {cap} FLAGS --eval-mode interval --eval-interval 20 --eval-lpips 0"
    --file "runs/ladder/{name}/{name}.ply"
    --score "python -c \"import json; print(json.dumps(json.load(open('runs/ladder/{name}/metrics.json'))))\""
```

**FLAGS are the flags of your full training** without `--cap-max`: the same steps, the same depth, and no `--train-resolution-divisor`. Left out, the ladder answers for a training you will never run.
We score with a script of our own; this command follows Spirula's help and was tried with a stand-in trainer. Write it as one line; paths with forward slashes, on Windows too. Look into the first `metrics.json` for the exact name of the score you give to `--higher`. PSNR forgives blur, so look at pictures of the last two steps as well. The memory is read from
NVIDIA cards only; on others the ladder goes by quality and time.

**Climb at the picture size of the real training.** The answer holds only for the size and the number of steps you climbed with. Ours, with half-size pictures and 3,000 steps on an 8 GB laptop card (LPIPS, lower is better):

| Allowed | Used | Time | Card memory | On the walk | On kept-out views |
|---|---|---|---|---|---|
| 1 million | 1.0 | 4 min | 0.5 GB | .296 | .716 |
| 2 million | 2.0 | 6 min | 0.8 GB | .248 | .684 |
| 4 million | 3.1 | 8 min | 1.6 GB | .206 | .663 |

The trainer stopped adding at 3.1 million: half-size pictures had no place for more. Then the same with full-size pictures, 926 of them, and 10,000 steps:

| Allowed | Used | Time | Card memory | On the walk | On kept-out views |
|---|---|---|---|---|---|
| 4 million | 3.96 | 30 min (hot card) | 1.9 GB | .176 | .614 |
| 8 million | 3.96 | stopped after 800 steps | | | |

With twice the limit the count stood at the same 3.96 million: the trainer only moved idle splats and added none. So about 4 million was the answer for that set of views, although the card had room for more. Better pictures would help it, a
higher number would not. And so it was: 800 views of the second world, which agree with each other, took 8.1 million with 8 million allowed.

**Read the log before you stop a run.** Spirula first moves idle splats (the log calls them dead and relocated) and adds new ones only when few idle ones are left. In a long run of ours nothing was added for the first 6,700 of 12,000 steps, then
the count rose by half. So a count that stands still means something only after the idle ones are used up.

For a first trial take 1 million.

## Pieces, when the card is full

`spirula partition split scene` cuts a set into parts, `spirula train ... --partition FILE --partition-part K` trains one, `spirula partition merge FILE` joins them (docs). In our own trial two pieces joined without a visible seam. With a large overlap
the result equalled training in one go, with a small overlap it was worse. Pieces bring no detail by themselves; they only make room for more frames and splats.
