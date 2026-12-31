# Changelog

All notable changes. Dates are UTC. No release has been published yet.

## Unreleased

### A camera flight through a finished scene (2026-12-31)

- `scripts/scene/flight/fly.py`: a few places of the camera become one smooth way through any finished scene. `check` measures the air round the camera on the whole way, says what is too near, on which side it is, and how far to go to which side; it ends with a code other than 0 when the way is not clear or the scene seems to be turned the wrong way. `settings` writes the flight as a settings file for the SuperSplat viewer and superspl.at. Both need no graphics card. `sheet` draws pictures of the way on one page, `film` makes a wide and an upright film in one pass; both need an NVIDIA card with gsplat.
- The street of 31 December has 20.7 million splats, not 20.8 as some pages said.

### Articles on the page (2026-12-29)

- The page has a section with articles in English, Spanish, Polish and Russian. The first one tells how a forest grew out of one picture, what fell apart in the first version, and how to repeat it.
- The next article is a folder with four text files in `web/site/content/articles/`. The build stops when a language, a picture, a number or a link is missing.

### From one photo to the first scene folder (2026-12-29)

- `scripts/scene/first_folder.py`: writes the request that measures a photo (2 credits), turns the answer, or a walk, into the first scene folder and the list of known frames for `send_request.py`, and plans a short walk straight ahead as far as the photo shows free air. Nothing is sent. Before, this step had no program.
- `scripts/scene/growth/scene_scale.py`: a scene with one picture no longer stops with an error.
- `scripts/scene/vote.py --verdicts`: a view that looks bad to you leaves the training, the vote and the context of later requests; without the word it is back. `what_came.py` counts it as lost.
- `scripts/qa/cameras_inside.py`: reads the 16-bit depth of a scene folder, and measures its radius from the scene instead of one unit.

### The four files of a finished scene (2026-12-29)

- `scripts/scene/levels/make_levels.py`: one command makes the four files a finished scene hands over: the full PLY, the SOG, an archive with levels of detail (Streamed SOG) for superspl.at and weak phones, and the pictures with their cameras (COLMAP). Every level is joined from the one above and then trained shortly at its size; thinning alone and growing from few splats were both worse. It goes on where it stopped, reads every file back before it gets its name, and ends with a code other than 0 when a check fails. NVIDIA card with gsplat, and splat-transform. Scenes with colours that change with the direction are refused.
- `scripts/scene/levels/colmap_out.py`: the fourth file by itself. Pictures under unique names, masks, poses in the world of the turned PLY, and about 300,000 points of the finished scene with real tracks. `colmap_check.py` reads such an archive back, draws the scene from its cameras and says whether turn and axes are right.

### One word after every training (2026-12-29)

- `scripts/scene/score.py`: compares a new scene with the one before, picture by picture, and says BETTER, WORSE, MIXED or SAME for the whole scene and by kind of place: likeness, fine drawing, haze, holes, flicker, and single places that broke. A blurred scene cannot win. Pictures only one of the two was trained on stay out. `--prove` spoils copies of your own scene and says which of them the test sees, `--margin-from` measures how much two trainings differ by chance. Keeps a history; draws on the processor when there is no card.

### Which cameras were good, and one rule for what is known (2026-12-29)

- `scripts/scene/growth/what_came.py`: after every batch of requests a table of all views, whole, with a mask or lost, and what they had in common. Any scene, no graphics card.
- `scripts/scene/growth/even_cover.py`: a spot is known from at most 1.5 times as far and within 37 degrees, with and without switches (`--old-rule` counts as before). A camera is planned only when it knows half of what it will see. The forecast counts the share of your views that came home whole, two thirds at most.

### The last veil, cut by the votes of the depth maps (2026-12-29)

- `scripts/scene/cut_by_depth.py`: every picture says of every splat whether it looks through it or has its surface there. First it checks that scene and pictures have one scale, then it takes the margin from the pictures themselves. A look from near weighs more, and what is far from every camera (sky, backdrop) stays. No graphics card. A short training must follow.
- `cut_floaters.py`: the drawing of a scene does its large products one at a time. Three at once crashed numpy on a scene of 13.8 million splats.

### A gate before a scene is shown (2026-12-28)

- `scripts/scene/growth/even_cover.py --levels --gate`: stands on every known floor, counts how many pictures show each spot from near and from the visitor's side, says how many views the rest needs, and ends with READY or NOT READY and an exit code. Writes `cover.json`. Without the two options it plans as before.

### An honest forecast (2026-12-26)

- `scripts/scene/growth/even_cover.py` lets the pictures vote on the known points first. A stray point near a camera stood in the plan as a wall: the forecast promised twice what the bought pictures gave. Now they give two thirds of it.

### Even cameras, and pictures as judges of the air (2026-12-26)

- `scripts/scene/growth/even_cover.py`: how much of what a walking person sees is known from near, and the smallest set of new cameras for the rest, even over the whole scene. No graphics card, no trained scene.
- `scripts/scene/cut_floaters.py` needs no second scene any more: the depth of the pictures decides. `--sky` takes away what hangs before the sky or paints it, `--outline` cuts a thin thing to the outline that a closed ring shows.

### Walk behind the columns (2026-12-26)

- `scripts/scene/growth/walk_behind.py`: draws a scene from above with a grid and plans the cameras for a passage that is only seen from outside, such as an arcade, a side aisle or a corridor.
- `scripts/scene/start_points.py`: new pictures of a new place join a trained scene with their own points, and fog that hung there goes. Without it, a few new pictures among many old ones stay fog.

### Measure whether the pictures quarrel (2026-12-26)

- `scripts/scene/even/same_drawing.py`: how many places two pictures of a scene draw alike, by the angle between their cameras, and whether a step that changes pictures made it better or worse.
- `carry_drawing.py` is no longer a step for every scene. In our second scene it made the pictures quarrel more. Train on its result only when `same_drawing.py` says so.

### Cameras in the right place the first time (2026-12-26)

- `scripts/scene/growth/look_round.py --along`: places all-round requests along the whole walk by itself, close together where things stand close, on every branch.
- `scripts/scene/things/plan_rings.py`: tall things are valued from below, where people stand; every storey is closed before any gets a second request; `--credits N` spends a budget by itself.
- `scripts/scene/things/plan_rings.py`: what a thing holds up (a mast, a spire, a raised arm) gets into the frame, and a wide thing is no longer cut into storeys that show the same. Three real statues: 2,750 credits instead of 6,400 for nearly the same sides.
- The journal tells how the public scripts planned a second real place, a street between giants.
- `scripts/scene/sky/far_water.py`: under water and by the open sea the far water is the sky of the scene. `mark_surfaces.py` says when the step is needed.
- `scripts/scene/sky/sky_marks.py`: a lit thing before a dark sky stays in the scene, such as a mast at night or a trident under water. Before, only things darker than the sky were spared.

### One drawing, marks and one sky (2026-12-26)

- `scripts/scene/even/mark_surfaces.py`: marks of water, glass, mirrors, screens and sky in every picture, by an open network and a vote of the pictures (`vote_marks.py`). `get_recogniser.py` fetches the network once, checked by SHA-256. Its weights are for non-commercial use; `GIGASPLAT_MARKS=off` and marks of your own instead.
- `scripts/scene/even/carry_drawing.py`: one drawing of bark, plaster, stone and ground for the whole scene, led outward from the person's photos by the depth of a short trial training.
- `scripts/scene/sky/`: one sky for all pictures, as splats far behind the scene.
- `scripts/scene/growth/step_aside.py`: compares trained scenes where a visitor may stand, on the walk and beside it: loose layers, specks, detail, veils before the eyes.
- GitHub runs the tests of the scene scripts as well.
- The skill `splat-scene` has the commands for all of them. The tasks `one-drawing-outward`, `not-solid`, `one-sky-panorama` and `solid-or-crumbs` are done and off the list.

### The first forest can be compared (2026-12-26)

- The page has a comparison: one forest made in three ways, three windows, one camera.
- `scripts/scene/growth/look_round.py`: the first request from one photo looks to all sides, 31 views, so that the border of the photo does not become a seam.
- `scripts/scene/even/one_light.py`: all generated pictures in the light of the person's photos, with a limit that keeps dark places from turning black.
- The skill `splat-scene` teaches both, the second ring 22° higher, the order "one light, one drawing, training, repair", and to look from the first photo's place past its border.

### Crisp looks at the end (2026-12-25)

- `scripts/scene/repair/`: `repair_looks.py` puts looks of the trained scene, cleaned by the open model Difix3D+, in the place of the generated views; `get_model.py` fetches the model once, checked by SHA-256. On by default, for research and
  evaluation; `GIGASPLAT_REPAIR=off` for commercial scenes. What the model makes up is refused.
- `atlas_to_scene.py` puts each frame of the walk in at most 6 times. More often made the frame of the photo visible in the scene.

### Thing by thing: closed rings and one drawing (2026-12-25)

- `scripts/scene/things/`: `find_things.py`, `thing_trust.py`, `plan_rings.py`, `one_drawing.py`, `thing_score.py`. They find the things of a scene from its pictures with depth, tell which pictures drew one of them otherwise, plan a closed ring round each in one request and the higher rings in the next, close the odd drawings in the masks before the training, and score one thing or its upper part in kept-out pictures. Tested on a drawn room, an object, a street and a garden, each also turned and 25 times larger.
- `scripts/scene/growth/pick_context.py` takes the rings as well: `--model things/things.npz` needs no trained scene, `--also N` keeps the pictures of request N that older ones have voted down.

### Growth round every thing, for any scene (2026-12-24)

- `scripts/scene/growth/`: `scene_scale.py`, `blind_sides.py`, `plan_growth.py`, `pick_context.py`, `check_gain.py`. They measure from which sides the things of a scene were never shown, plan the next requests in small steps from what is known, choose the pictures that go along by angle, and compare after each request what the plan promised with what came. No length and no kind of scene is written in them; tested on a drawn room, an object and a street, each also turned and 25 times larger.
- The skill `splat-scene` teaches the same: rings along the path first, then round the things, both known sides in one request; judge the form, not the brightness.
- The story of the scene has the step: 25 requests, 793 of 800 views accepted.

### Phase 0: research and design (2026-12-20)

- Architecture v0.1: detail field in mm per pixel, detail pyramid, money safety, chunks and merge, formats.
- Decisions D1–D17 with reasons, including D11 (one World Labs account per installation, no key pooling) and
  D13 (target the Atlas API only; the Marble API closes on 2027-01-08).
- Detail presets v0.1: hero object, walkthrough, boat ride, drone flight, city overview, restyle room.
- World Labs Atlas API facts checked against the official docs, dated, in `docs/research/`.
- Measured: Blender 5.3.1 imports a 2,000,000-splat PLY headless in 0.2 s.
- Build spec v0.1 for the offline prototype (stages S1–S9).
- Contributor and agent files: CONTRIBUTING (DCO), AGENTS, AGENT_SETUP, llms.txt, SECURITY, warnings, issue
  forms, `level:` labels.

### Phase 1: offline prototype (2026-12-20)

- Detail field with six presets, free `estimate` and `plan`, camera planner with visibility, batching inside the API
  limits, chunk planning.
- Atlas API client and an in-process mock that checks every request against the official OpenAPI file. Journal written
  before each send, idempotency keys, one budget cap per project.
- Generation strategies: anchored batches, long rollout, depth-guided, restyle (all on the mock).
- Blender 5.3.1 headless: preview, depth renders. Merge into a tiled PLY master with a manifest, export to SPZ, SOG and
  RAD. MCP server. `gigasplat doctor`.
- 360 tests and 58 negative controls, all offline.
- Fixed after an independent review of the paid path: 1 blocker, 4 major and 6 minor findings (D25).
- Added: Blender panel "Gigasplat Studio" and a file bridge for agents (D27), a memory limit for every Blender run.

### Phase 2: first real generations (2026-12-21 and 2026-12-22)

Code of this phase was merged into `main` on 22 December 2026 (lane table in `STATUS.md`); local training is still on its own branch.

- Added: import of a World Labs web walk into Blender by free reads. Fixed: the photo's camera was turned by 36.87
  degrees, because the web app turns the world before the walk starts.
- Added: planner that grows cameras outward from the walked path (D29), scored by what a viewer can see. Changed: ladder
  chains to far cameras are off by default after a test against ground truth.
- Added: checks of every generated view against its neighbours, with thresholds calibrated on planted defects.
- Added: runner for the batches with a rehearsal on the mock, a quote by the rate card and a hard cap.
- Run: "test 2", 77 generated views in three batches (61 accepted, 16 failed) and one draft reconstruction of 524,288
  splats, about 1,390 credits by the rate card.
- Measured: per-frame masks are honoured by the draft reconstruction, and it does not remove a colour that only one view
  shows.
- Changed: price facts. A generated view with depth costs 50 credits for the first in an operation and 10 for each
  further one. The earlier estimate was about four times too high.
- Stopped: the failure rate rose with every batch, so the rest of request 3 was not sent (D35).
- Docs: `docs/journal.md`, decisions D30 to D35, rate card in `docs/warnings.md`.

### First closed scene (2026-12-23)

- Changed: a scene along a path starts with one large request of wide views around the whole path (D36, `scripts/pilot/t2_wide.py`). The
  small batches are dropped.
- Run: "test 2", 192 views in four requests, 2,080 credits by the rate card. Trained locally into a scene that is closed in all directions
  along the path.
- Added: context frames chosen by what they show, so that context and targets fit into 128; a spending limit in a local file, without which no
  paid request goes out; the draft tool picks the 32 frames that show the most.
- Fixed: the spend counter did not include drafts kept directly under `work/pilot`.
- Added: a trained scene is drawn in the Blender window as splats, not as points (`scripts/proto/t2_show_world.py`).
- Added: recipes, numbers of other people's scenes that agents can read safely (`skills/recipes/`, `scripts/recipes.py`), and an issue form for them.
- Added: one road for everything that comes back, also for people who have never used GitHub (`docs/first-contribution.md`, `skills/recipes/give-back.md`).
- Fixed: `scripts/recipes.py privacy` said "0 found" about a text file that Windows PowerShell had written in UTF-16.
