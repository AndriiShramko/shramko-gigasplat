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
**axis of the camera** (straight ahead), not along the ray of the pixel: in the corner of a picture 85° wide the ray is 45 % longer. Read the wrong way, flat walls come out curved. Store `round(depth / 0.0025)` as 16-bit and tell the trainer the same number (it reaches 163 units). Write 0 for NaN, for infinity and where the confidence is low. Resize the picture to the grid of the depth, or give the camera of that grid.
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

Look at the trial for what is missing or stands wrong. Do not judge the surfaces or a setting by it, every picture had far too few looks: in our street 27 % of the pixels lay on one surface in the trial, 73 % after the full training of the same pictures.

For generated views with depth and masks these flags gave our best run: `--sh-degree 1 --cap-max SPLATS --num-iterations STEPS --depth-supervision-weight 0.2 --depth-unit-scale-factor 0.0025 --depth-distortion-reg 0.1
--distortion-reg-warmup THIRD --refine-stop-num-iter QUARTER --min-opacity 0.05 --opacity-reg 0.001 --noise-lr 16 --noise-lr-final 0.16 --alpha-reg-weight 0.05 --alpha-reg-warmup THIRD --background-transparency-suppression noise
--floater-suppression strong --calib-correction off --use-bilateral-grid 0 --use-ppisp 0`. Put numbers for the four words: STEPS from [how many steps](#how-many-steps), THIRD and QUARTER are those shares of it, SPLATS from [the ladder](#how-many-splats). In our forest that was 24,000, 8,000, 6,000 and 8,000,000: one scene on an 8 GB card, not a setting to copy. The 0.2 is our tested weight of the depth in this program ([why not more](#depth-in-the-loss)). Why each is there: [how one scene was made](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/docs/how-one-scene-was-made.md#training-what-went-in-and-why). `--calib-correction off` is for generated views, whose cameras are exact; leave it and the last two out for real photos.

Pictures of different requests differ in brightness, 5 to 20% on the same surface. Do not drop a view for it and do not correct pictures by hand: `one_light.py` does it for all together ([before the training](generated-views.md#one-light-and-one-drawing-before-the-training)). The trainer cannot do it instead. We trained 289 views of nine requests with and without the
trainer's own per-photo correction (`--use-bilateral-grid 1`): 22.49 against 22.47 dB on kept-out views. What a view must get right is the form.

**A penalty on faint splats is no cure for haze.** We had set `--opacity-reg` to 0.03, three times the default, against rubbish in the air. It thins every surface until many half-transparent splats stand where one solid one should. With 0.001
and the noise settings above surfaces came out more solid in both short trials. We tried the default (0.01) again on better views: the worst of five.

Close other programs that use the graphics card. A full card does not stop, it gets many times slower. Do not delete splats while a scene trains; it lowered our scores.

### How many steps

**About twenty looks at every picture: steps = 20 x the entries of `transforms.json`** (the trainer takes one picture a step), for a training from nothing and for going on alike. This is the one place for the rule.

Why: with too few looks the scene never takes in its pictures. Measured on one stretch of one street with colonnades (674 pictures, a training loop of our own): with 4 looks a picture (median) the scene showed 22 to 46 % of the fine drawing of its own pictures and half of the places for splats
stayed empty; with 21 looks it showed 63 to 70 %. Two older trials point the same way: a whole street gained [until 31 looks](what-works.md#a-finished-scene-made-better-near-views-a-training-then-the-cut-by-depth), and the crown of a tree went from LPIPS .80 at 18 looks to .47 at 129. A whole street trained like this, anew and in one go, [came out better than both scenes before it](what-works.md#go-on-or-build-anew).

- **The check** is [the first of the five questions](check-and-clean.md#five-questions-in-this-order): the scene shows at least half of the fine drawing of its own pictures, better two thirds. Less: go on from the result (`--init-ply`) and buy nothing.
- **Room:** at the end no place for a splat may lie empty. Compare the splats of the finished file with `--cap-max`, and look into the log for idle (dead) ones. Many empty: steps are missing. All full and its own pictures still dull: allow more, by [the ladder](#how-many-splats).
- **Long only with [the depth in the loss](#depth-in-the-loss).** Without it the long training pushed more light before the surface (34 to 40 % and 44 to 50 % on two requests): grain, and far walls torn when seen from beside the cameras.
- **Share the looks out** when the count gets too long: up to 40 for the new pictures from near, about 14 for the old ones from far. `start_points.py --times 3` puts the new ones in three times; the steps are then 14 x the entries of the file it writes. The whole street was trained with this split; it was not compared with equal shares.
- **Stop** when a further part brings the scene's own pictures under 0.2 dB and the places halfway between two cameras look the same. [`score.py`](check-and-clean.md#judge-every-training) then says SAME.
- **Few pictures need more:** with 70 pictures twenty looks are 1,400 steps. A trial of 800 steps had 12 % of the pixels on one surface; the finished forest had 90 %. There the check decides, not the rule.
- **Real photos:** not measured by us; begin with the trainer's own number and ask the same question.
- Repairs are shorter and say so themselves: about four looks after a cut with frozen places, about one after `cut_by_depth.py`.

### Depth in the loss

**When the pictures come with depth and agree about it, the depth belongs into the loss from early on.** Colour alone does not say where along the ray a splat stands, so more than half of the light lay beside the pictured surface. What we measured, with our own loop: for every pixel the distance of its light from the pictured depth (the root of the mean square, as a share of that depth),
at weight 1 beside the error of the colour, from step 300 of 30,000 on, the rims of things left out. The light within 2 % of the surface rose from 36 to 46 % to 56 to 65 %; edges came out clean, far walls stood in their place again, and the fine drawing of its own pictures stayed (61 against 63 %). It was the best in every place we looked at. A weight of .2 hardly helped **there**. One scene, one stretch.

1. **Do the pictures agree?** Lay the depth of neighbours over each other: `atlas_to_scene.py` prints how many points fit, and with a trained scene `cut_by_depth.py --dry` says from which margin on one picture hardly ever looks through the surface of another. On our stretch half of the shared spots lay within 1 to 2 % of the distance. Where they are much farther apart, more weight on the depth only builds the quarrel in:
   let [one whole request lead](generated-views.md#a-whole-new-request-is-judged-by-itself), or take the depth out there (point 4).
2. **In Spirula Studio** the switch is `--depth-supervision-weight`, and our tested number is **0.2**. Do not carry the 1 over: it belongs to another program, and how Spirula measures the distance we have not checked. In short trials in a forest 0.2 took the haze from 12 to 7 % on the path and from 25 to 18 % around it, 1 tore holes and cost 4.6 dB, 1.5 cost 1.7 dB. Those trials had few looks.
   So begin with 0.2. Is there still much light before the surface after twenty looks, although the pictures agree? Then try 0.4 on one stretch, everything else alike, and keep it only when `score.py` shows less `haze`, no new `holes` and as many `lines`. That trial is open: [tell us](what-works.md#add-what-you-found).
3. **Another trainer?** Its own help says whether it takes depth maps into the loss ([table above](#what-a-set-of-views-looks-like)); never guess a switch. It cannot, or nobody knows? Say so to the person, stop as soon as the scene shows its own pictures, and afterwards [cut by the depth maps](what-works.md#a-finished-scene-made-better-near-views-a-training-then-the-cut-by-depth).
4. **Far away the depth ends.** The service keeps the look of far things from request to request, but not their distance: told all of it, the trainer puts a far tree in several places. `python scripts/scene/near_depth.py scene` takes the far depth out; there the pictures decide. Without `--within N` it cuts at the middle depth of the walk's frames and prints the number. The full depth is kept in
   `depths_full/`; `--undo` brings it back. Do it after the votes, they need all depth. In a short trial with four rings the share of neighbouring pixels on one surface rose from 56 to 60 % on the walk, and from 49 to 52 % two units aside, with the cut at 15 units. Real photos do not need this. Do your far pictures agree as well as the near ones (point 1), leave it out.

Tried on the same views and not worth the trouble (one point at most): a higher weight for structure (SSIM), masks that leave far things to one frame.

### What the training begins with

- **Start points only on surfaces that a picture has measured:** `points3d.ply` after the vote, `start_points.py` for new pictures. Look at the points from the side before you train: one that hangs in the air becomes a splat in the air.
- **"Must stay empty" never lies on measured matter.** Whatever you tell the trainer to keep free (a box, the sky, the space over water): count the sure depth points inside it first. There must be none, or it eats what the pictures show.
- **Open water and sky are masked, and one clean background stands behind** ([one sky](check-and-clean.md#one-sky)). A pixel without depth means "not known": where such pixels teach a distance, blots hang in the openings.
- **No splats of a dirty older scene round a new one.** Old splats, frozen behind the new walls, shone through the arches: at six of seven places we checked 81 to 98 % of the colour was theirs. Frozen neighbours are right only for [a missing part](#boxes-nothing-may-be-cut-off) of a scene that is clean: it shows its own pictures and nothing hangs in it.

### Boxes: nothing may be cut off

A box, a piece, a ring round the path, a rule like "only what is near teaches": whatever limits where new splats may live also cuts off what is above it or beyond it. Heads, the top of a tower, the crown of a tree, a lamp over a table, what a raised hand holds: few pixels, so no score shows the loss. Your training has no such limit? Then only the look from every place is left (point 1). No public program of ours makes the list yet, so here a short script of your own is right.

1. **Before the training, list what lies outside.** Put every pixel with a sure depth at its place, for the first photo and for all generated pictures, and paint those outside the boxes. Write down every *thing* you see there; the share of the pixels says nothing. Look from every place a visitor walks, all round and up, not from the main view only.
2. **A box ends in open air, never inside a thing.** It holds the thing with its top and its foot. A higher lid costs almost nothing. A thing without a foot is the sign that a box cuts through it.
3. **A far thing that nobody can walk up to** gets a box of its own and learns from the pictures that show it largest, also from far away.
4. **What does it stand on?** Ask it of every thing on the list before you train it, by [the support test](check-and-clean.md#five-questions-in-this-order) (question 5).
5. **Already trained, and something is missing? Do not train everything again.** Train the missing volume only: boxes round it that reach a little into the finished part, the pictures that show it, [the same looks and the depth](#how-many-steps). All other splats are drawn along and stay frozen; no new one may leave its box. Then the support test, and the look from every place once more.
   [What it gave](what-works.md#works): minutes instead of hours. It ran in a loop of our own that is not public, and we have not tried it in Spirula Studio: say so.

### How often the walk comes

The frames of the walk are the reference that everything else is built on, and the visitor sees most from there. Eleven of them drown among 900 generated views. We put each in again and again and finished the same scene twice:

| The walk's share of all looks | On the walk | On kept-out views | Hangs in the air |
|---|---|---|---|
| 7 % | .178, 25.6 dB | .591 | 3.3 % |
| 19 % | **.152, 26.6 dB** | .592 | 3.5 % |

(LPIPS, lower is better.) The walk became sharper and the rest lost nothing. `atlas_to_scene.py` does it by itself; `--walk-times N` sets another number.

**A fifth of the looks, but at most 6 times each:** the program stops there. With 2,000 pictures a fifth would mean that each photo comes nearly 50 times. It is then learned by heart, and its frame stands in the scene: crisp inside, soft behind the edge. Measured on one tree at the edge of a photo: the fine drawing behind the edge was 58 % of that inside with 43 turns and 66 % with 4. The trainer sees the frames of the walk, so
their number says how well the scene keeps them; whether it is right elsewhere say [the places between the cameras](check-and-clean.md#five-questions-in-this-order) and the kept-out views. The trials of this section had about ten looks a picture: at twenty, `--walk-times 3` gives the walk the same number of looks (reckoned, not tried).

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
- the trainer did not use what it was allowed, although every picture had [its looks](#how-many-steps). After too few looks places stay empty because steps are missing, not because the pictures hold no more;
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

The trainer stopped adding at 3.1 million: half-size pictures had no place for more. Then the same with full-size pictures, 926 of them, and 10,000 steps, eleven looks a picture:

| Allowed | Used | Time | Card memory | On the walk | On kept-out views |
|---|---|---|---|---|---|
| 4 million | 3.96 | 30 min (hot card) | 1.9 GB | .176 | .614 |
| 8 million | 3.96 | stopped after 800 steps | | | |

With twice the limit the count stood at the same 3.96 million: the trainer only moved idle splats and added none. So about 4 million was the answer for that set of views at eleven looks a picture, although the card had room for more; with twenty we have not climbed it again. Better pictures would help it, a
higher number would not. And so it was: 800 views of the second world, which agree with each other, took 8.1 million with 8 million allowed.

**Read the log before you stop a run.** Spirula first moves idle splats (the log calls them dead and relocated) and adds new ones only when few idle ones are left. In a long run of ours nothing was added for the first 6,700 of 12,000 steps, then
the count rose by half. So a count that stands still means something only after the idle ones are used up.

For a first trial take 1 million.

## Pieces, when the card is full

`spirula partition split scene` cuts a set into parts, `spirula train ... --partition FILE --partition-part K` trains one, `spirula partition merge FILE` joins them (docs). In our own trial two pieces joined without a visible seam. With a large overlap
the result equalled training in one go, with a small overlap it was worse. Pieces bring no detail by themselves; they only make room for more frames and splats. The outer edge of a piece is [a box](#boxes-nothing-may-be-cut-off) like any other.
