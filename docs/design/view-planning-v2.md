# View planning v2: cameras from published capture methods and pair reconstructability

Status: **design, not implemented** (2026-12-20, revised the same day as **v2b: no holes**, §2.12–2.14). Replaces
spec §4.4 (candidates and cover), the L0 rig of spec §2 step 3 and the batch order of spec §2 "Strategies" once
accepted as decision D27. Numbers in §1 and §3 come from the prototypes `scripts/proto/vp2_proto.py` and
`scripts/proto/vp2b_proto.py` run on the three synthetic Egypt scenes and on the maintainer's World Labs world
`splats-1.ply` (2 M splats, §3.1); the prototypes are for estimates only and are not the planner. No World Labs call
was made.

v2b why: the maintainer looked at the v2 cameras in Blender: «Ты сделал камеры, направил только на стены, на пол, а на
потолок, на небо вообще ничего нету… Если на объекты ни на какие ничего не направлено, они не сняты, то там будет
просто дырка. Зачем нам дырки?» Measured, he is right: from the viewing positions 19–58 % of the view sphere (mean per
scene, up to 63 % at one viewpoint: the sky on the synthetic scenes, what lies behind and around the source on
splats-1) was covered by no planned view (§3.1). v2b makes "every direction a viewer can see is covered" a hard
constraint (§2.12; after it 0 % on all four scenes), adds azimuth diversity along walls (§2.5), makes the L0 rig
check its own rules (§2.8), decides how the draft world serves as proxy (§2.13) and turns the plan into a generation
order from the source image (§2.14, D29).

Why: the maintainer rejected the current camera plan: «Почему у камер только в одном направлении они смотрят?
Почему ты не проанализировал и не используешь те методики, которые уже продуманы пользователем, как правильно
сканировать местность…» ("Why do the cameras look in one direction only? Why did you not use the methods users have
already worked out for scanning terrain and placing cameras for the best result with fewer photos?") and «Нужно
использовать самые продуманные методики фотограмметрии с минимальным количеством картинок». Every rule and number
below rests on a published method (vendor capture guidance, peer-reviewed view planning, open-source code in use),
linked in place or under Sources. Numbers that are our own choice say "ours" and name what calibrates them. The
maintainer's own capture notes were treated as hypotheses and checked against those sources (§2.10); none of them is
the reason for a parameter. §2.11 lists the existing code we reuse and why the rest is not reused.

## 1. Diagnosis of the current planner

### 1.1 What it does
Per thinned level sample (one per cell of edge `(1 − overlap)·G_l·W`): 5 candidates at distance `d(G_l)`, looking
along the normal n and along n tilted ±25° (`side_angle_deg`) about each tangent axis (`plan/candidates.py`). A sample
is "covered" with ≥ 3 counting views (`g_c ≤ 1.25·G_l`) spread over ≥ 2 of 24 direction bins (`plan/cover.py`).
Greedy with a lazy heap. Requests: Morton order, ≤ 32 targets, context = input + ≤ 10 accepted frames nearest the batch
centroid (`plan/batching.py`). L0: 36 pure rotations about the input centre (keep if ≥ 25 % of probe rays hit) plus
3 dolly steps of 0.25·D (`plan/l0.py`).

### 1.2 Numbers (prototype, synthetic scenes, levels 1…n after caps, `anchored-batches`)
Pair quality uses Smith et al. 2018 (§2.5): `R(s)` = sum of pair terms over the views that count for sample s;
`R ≥ 2` needs at least three views 15–30° apart. "Band pairs" = view pairs of a sample with parallax 10–30°.

| Measure | hero-boat now | hero-boat v2 | canal-ride now | canal-ride v2 | drone now | drone v2 |
|---|---|---|---|---|---|---|
| cameras (levels, L0 excluded) | 312 | 286 | 1,903 | 2,270 | 808 | 1,123 |
| pitch ≤ −60° (looking down) | 73 % | 62 % | 88 % | 62 % | 88 % | 75 % |
| pitch −60…−10° | 20 % | 37 % | 6 % | 27 % | 8 % | 25 % |
| pitch > −10° | 6 % | 1 % | 6 % | 11 % | 4 % | 0 % |
| oblique cameras (pitch > −60°) in their busiest 45° heading sector | 60 % | 44 % | 56 % | 45 % | 55 % | 41 % |
| (sample, counting view) pairs 45–60° from the normal | 7 % | 24 % | 10 % | 25 % | 6 % | 13 % |
| samples with ≥ 3 counting views, per level | 0.92–1.00 | 0.95–1.00 | 0.90–1.00 | 0.95–1.00 | 0.90–0.95 | 0.96 |
| samples with R ≥ 2, per level | 0.65–0.81 | 0.91–1.00 | 0.67–0.88 | 0.90–0.98 | 0.77–0.80 | 0.92–0.95 |
| samples with ≥ 2 band pairs (10–30°), per level | 0.80–1.00 | 0.93–1.00 | 0.78–0.94 | 0.93–0.99 | 0.77–0.87 | 0.93–0.96 |
| viewer-visible samples with a view ≤ 30° from the viewer direction | – | – | 0.22–0.42 | 0.62–0.99 | 0.75–0.82 | 0.91–0.99 |

"now" = the current planner's cameras (`plan_with_caps`, default strategy), scored with the v2 measures; "v2" =
the prototype (§2 without trajectory order, bridges and gate). Camera totals match `STATUS.md` (325 / 1,916 / 821
with the 13 L0 targets). Pitch is of the camera's forward axis; heading only for cameras not looking down.
L0 of all three scenes (same synthetic input): 13 targets, 10 of them at the input centre, 4 with < 25 % known.

### 1.3 Causes
1. **All candidates lie within 25° of the surface normal.** 86 % of the synthetic hero-boat proxy area faces up
   (|n_y| > 0.7; 13 % is vertical), so on ground and water every candidate looks down within 25° of nadir. Oblique
   cameras exist only where a vertical surface's normal points, so their headings follow the bank normals: that is the
   "one direction" the maintainer saw.
2. **Coverage counts views, not view pairs.** Three views from one side 4° apart satisfy "≥ 3 views in ≥ 2 bins"
   when they straddle a bin edge, yet triangulate nothing: Smith's pair weight is 0.017 at 4°, 0.5 at 11.25°, 0.96 at
   20°. Hence the gap between "≥ 3 views" and "R ≥ 2" in the table.
3. **No viewer term.** Nothing prefers views from where the scene is watched. 3DGS quality "significantly
   deteriorates when test views deviate" from training views (SplatFormer, arXiv 2411.06390); on canal-ride the
   current plan has a view within 30° of the direction to the boat for only 22–42 % (per level) of the samples the
   boat sees (table).
4. **L0 has no parallax.** On the synthetic canal 10 of the 13 kept L0 targets share the input centre (pure
   rotations); only the 3 dolly steps move. Atlas: cameras at the same position "cannot return depth"
   (`atlas-splats/references/scene.md`); the spec's "≥ 2 centres per batch" only avoids the 422, not the missing
   baseline. 4 of the 13 targets see < 25 % of what the input sees, so their content is invented.
5. **Batch order ignores what is known.** Morton order starts at a corner of the bounding box; context is picked by
   centre distance, not shared visibility; requests hold 32 targets even at the edge of known content, where Atlas
   advises 6–12 new cameras per request and a next frame "about half filled with known points"
   (`build-a-scene.md`, `scene.md`).
6. **(v2b) Only proxy surface samples are targets.** The sky has no samples (the synthetic proxy has none; Atlas
   returns no depth for sky, `depth-guided-generation.md`), so no camera is ever chosen for it; F3 stations reach at
   most +15° + vfov/2 ≈ +32°, so nothing above is even a candidate. What the input photo does not show has no samples
   either, so it is never planned.
7. **(v2b) Spec §4.3 hides holes.** "A sample no L0 camera sees uses the nearest L0 camera centre without visibility"
   makes an unseen near sample look achieved, so it enters no level and stays a hole.
8. **(v2b) v2 §2.8 rounds 2…N covered only the primitives' samples**: "the world beyond the primitives stays as the
   input shows it", i.e. only the input's sector exists.
9. **(v2b) Two v2 defects found by the show agent.** On hero-boat 57–74 % of the oblique cameras per level face one
   pair of opposite headings (across the canal), with one orbit camera in all levels (§3.1). The v2 L0 rig broke its
   own rules on the E1 depth model: targets 8–9 reused the strafe centres (7 distinct centres, not 9), the orbit chord
   was 10.1 m > D/3 = 9.8 m, targets 8–9 knew 27 % < 50 % (`work/show/data/l0_rigs.json`).

## 2. Method

### 2.1 Overview
1. **Candidates from published capture patterns** (Pix4D, DJI, QGroundControl, PlayCanvas, KIRI, Postshot, Varjo),
   not only around the normal: a per-sample direction lattice up to 45° off the normal (F1), orbits around focus
   points (F2), stations at hip, eye and above-head height along viewer paths (F3), drone grid with five-direction
   obliques (F4), bridge views for ordering (F5).
2. **Score = pair reconstructability** (Smith 2018) with an incidence taper (Koch 2019), the existing GSD gate, and a
   viewer-direction term; saturating per sample, so a sample stops pulling cameras once it is good.
3. **Selection = lazy greedy** on that score, stopped at the target or when a pick adds < 1 % of the first pick.
4. **Order = waves from what is known**: next request starts at the camera whose view is most known (≥ 50 %),
   6–12 targets at the edge, ≤ 32 inside known geometry, targets ordered as a trajectory, context by shared visibility.
5. **L0 from one photo = translation rig** (strafe, orbit arc, dolly, rise, each its own centre) plus outward rounds,
   instead of 36 rotations about one point; the rig checks its own rules and shrinks until they hold (§2.8).
6. **(v2b) No holes**: the coverage target is everything a viewer can see, the full sphere from every test viewpoint,
   straight up and the sky included; a set-cover pass adds sphere-rig and lattice views until no direction is left
   uncovered. Coverage is a hard constraint, detail is what the budget trades (§2.12).

### 2.2 Inputs (unchanged sources)
Level samples `x` with normal `n`, area, target `G_l(x)` (spec §4.2–4.3); plain and dilated occupancy; water plane,
`keep_out`, `camera_y_range_m`; detail primitives; viewer probes: `detail/viewer.py` probes for path and point zones
(every 5 m at eye height) and, new, a volume probe grid (§2.5). Camera model: hfov, 1280 × 720 (spec §3).

### 2.3 Candidate families
All candidates pass the existing rejections (centre in or within v of occupied voxels, below water + 0.1 m, in
`keep_out`, outside `camera_y_range_m`). Every candidate looks at its target point, up hint +Y.

| Family | Where | Geometry | Source of each number |
|---|---|---|---|
| F1 surface lattice | every thinned level sample (thinning as now: cell `(1 − overlap)·G_l·W`, overlap 0.6) | distance `d = G_l·W/(2·tan(hfov/2))`; 13 directions: n; n tilted 25° at azimuths 0, 60 … 300°; n tilted 45° at azimuths 30, 90 … 330° (tangent frame of spec §4.4). Neighbouring directions are 24–26° apart (45° ring among itself 41°), inside the best band of the pair term (§2.5) | n: QGroundControl Structure Scan points the camera "directly at the surface" (docs.qgroundcontrol.com, Structure Scan); 45°: Pix4D "Fly around the building a first time with a 45° camera angle" (support.pix4d.com 115002471546), DJI P1 Smart Oblique tilt "from -45° to -90°" (enterprise.dji.com/zenmuse-p1/faq); 25° ring: midway, so neighbours fall in Smith's 15–30° band; ≤ 30° between neighbours: RealityScan "do not change a view point more than 30 degrees" (rshelp.capturingreality.com); overlap 0.6: Pix4D "at least 60% side overlap" |
| F2 orbits | each point primitive (and later each field minimum) | three rings around the point P at elevation 0°, 22.5°, 45° above the horizontal; azimuth every 15°; radii `r1 = d(G_l)` at the sample nearest P and `r2 = 2·r1` | rings at several heights: PlayCanvas "Capture 3-4 rings at different heights", "high, medium, low angles" (developer.playcanvas.com, taking photos), KIRI "Three orbits, three heights" (kiriengine.app), Postshot "two to five rings around the scene, each with a different tilt" (jawset.com, capturing guidelines); top ring 45°: Pix4D (F1 row); 22.5°: ours, midway; 15°: PlayCanvas "every 15-20 degrees (18-24 photos per ring)" (Pix4D's "one image every 5-10 degrees" serves dense photogrammetry; Atlas `scene.md` "Take big steps"); `r2 = 2·r1`: Pix4D "flight height should not be increased more than twice between the flights" (202557459) |
| F3 viewer stations | each path or point viewer zone | stations every 2.5 m along the path; three heights relative to the viewer's eye: hip `eye − 0.6 m` with pitch +15°, eye with pitch 0°, above the head `eye + 0.5 m` with pitch −15°; headings every ½ hfov (30° at hfov 60°) | three loops at hip, eye and above-head height, the low one "angle it slightly upwards", the high one slightly down: Varjo Teleport scan paths (teleport.varjo.com/help); several heights: PlayCanvas, KIRI, Postshot "Shoot upward when the camera is low, and downward when it's high"; heading step: Atlas `build-a-scene.md` "turn about half FOV". Ours: the −0.6 / +0.5 m offsets and ±15° (the sources give no numbers) and the 2.5 m step (half the 5 m probe step of `viewer.py`; within Atlas' "move about a third of typical depth" for depths ≥ 7.5 m); E1 calibrates them |
| F4 drone grid | each volume primitive | two layers: `h1` = median `d(G_l)` of the samples under the box, `h2 = 2·h1`, clamped into the box; grid step = footprint × (1 − overlap), 75 % forward (image height) and 60 % side (image width); per node: nadir and 4 × pitch −45° (N, E, S, W) | five directions: DJI Terra "5 flight routes correspond to the 5 camera headings" (enterprise.dji.com/dji-terra/faq), DJI P1 Smart Oblique photos "at five different angles" (enterprise.dji.com/zenmuse-p1/faq); −45°: Pix4D, DJI (F1 row); 75 / 60 %: Pix4D "at least 75% frontal overlap", "at least 60% side overlap" (115002471546), Metashape 80 / 60; step formula: QGroundControl `CameraCalc.cc` (footprint × (100 − overlap) / 100); `h2 = 2·h1`: Pix4D (F2 row). Facades under the grid get F1's normal views (QGC Structure Scan) |
| F5 bridge views | made by the ordering step only (§2.7) | from an accepted frame, a step ≤ ⅓ of its median depth and a turn ≤ ½ hfov toward the wanted camera | Atlas `build-a-scene.md`: "turn about half FOV, move about a third of typical depth" |

### 2.4 Visibility
Unchanged (spec §4.4 second bullet): 2 % border, angle to normal ≤ 85°, free ray march on the visibility grid, only
samples within `1.5·d_max` of the centre, where `d_max = d(1.25·max G_l)`.

### 2.5 Score
Per sample s and view v with direction `u = (c − x)/|c − x|`:
- **View quality** `q(s,v) = I(θ) · [g_c ≤ 1.25·G_l]`, θ = angle(n, u); `I = 1` for θ ≤ 15°,
  `½·(1 + cos(π·(θ − 15°)/60°))` for 15–75°, 0 above 75° (Koch et al. 2019, Remote Sensing 11(13):1550: incidence
  reward with αmin 15°, αmax 75°). The GSD gate is spec §4.3 unchanged.
- **Pair term** `c(s,u,v) = w1(α)·w3(α)·min(q_u, q_v)`, α = angle between the two view directions,
  `w1 = 1/(1 + e^(−32(α − π/16)))`, `w3 = 1 − 1/(1 + e^(−8(α − π/4)))` (Smith, Moehrle, Goesele, Heidrich 2018,
  "Aerial Path Planning for Urban Scene Reconstruction", ACM TOG 37(6), constants k1 = 32, α1 = 11.25°, k3 = 8,
  α3 = 45°). Values: 0.017 at 4°, 0.33 at 10°, 0.88 at 15°, 0.96 at 20°, 0.89 at 30°, 0.5 at 45°, 0.11 at 60°.
  Smith's distance factor w2 and cos θ are replaced by q, which already carries our GSD gate and incidence.
- **Reconstructability** `R(s) = Σ c` over pairs among the first K = 8 counting views of s (K bounds the cost; R
  saturates long before). Target `R* = 2`: two views alone give at most 0.97, so R ≥ 2 needs at least three views with
  good mutual parallax, the same count as today's `min_views = 3` and above RealityScan's "at least two images per
  point"; Smith clamps at 3.
- **Viewer term** `V(s) = max over chosen v of a(s,v)·q(s,v)`, `a = 1` when angle(u, viewer direction) ≤ 15°,
  cosine taper to 0 at 45°. Viewer direction of s: to the nearest unblocked viewer probe that s faces; probes of path
  and point zones from `viewer.py`; for a volume a 10 m grid at three heights (bottom + 2 m, middle, top), only
  directions 30–80° from n. 15°: the low end of PlayCanvas' 15–20° viewpoint spacing; 45°: Smith α3. Method: 3DGS
  renders degrade as test views leave the training views (SplatFormer, arXiv 2411.06390), so the directions the viewer
  will look from are sampled directly. What the viewer must see (inscriptions from the boat, both banks, flight
  everywhere) is the brief's requirement, not a capture method. Ours: the 30–80° band and the 10 m probe grid of the
  volume case (E1 calibrates).
- **(v2b) Azimuth term** `A(s) = min(m(s), 2)/2`, m = number of azimuth quadrants of the sample's tangent plane
  holding a chosen counting view 30–75° from the normal. Quadrants are centred on t0 (up the slope; on a wall, up),
  90°, 180° and 270° of the tangent frame of spec §4.4. On a canal wall, views from the opposite bank lie within 30°
  of the normal and do not count; a 45° view from above fills the "up" quadrant; A = 1 needs a second quadrant, i.e.
  a view from along the wall or from below. That is the along-wall parallax the v2 plan lacked (cause 9). Method:
  Roberts et al. 2017 (ICCV, "Submodular trajectory optimization for aerial 3D scanning") reward a view by the part of
  each surface point's hemisphere it covers, as discs on the hemisphere, which is submodular; four quadrant cells
  are our coarse version (Roberts' disc radius is not published in the paper or its supplement).
- **Objective** `F(S) = Σ_s [w_q·min(1, Q(s)/2) + w_r·min(R(s), R*)/R* + w_v·V(s) + w_a·A(s)]`, `Q = Σ q`
  (single-view coverage, the saturating form of Hepp et al. 2018 and Roberts et al. 2017). Weights (ours, tests 3
  and 5 check what they yield) `0.35 / 0.35 / 0 / 0.3` for samples without a viewer direction, `0.3 / 0.3 / 0.2 / 0.2`
  with one (v2 was `0.5 / 0.5 / 0` and `0.4 / 0.4 / 0.2` without A). One weight per sample (thinned samples have
  similar density per level; area weighting is an option, not needed for the tests).

### 2.6 Selection
- Lazy greedy (Minoux 1978): heap of stale gains; the popped candidate's gain is recomputed and it is taken only if it
  still beats the next key; every 25 picks all keys are recomputed (ours, because F is not submodular, see below).
- Honest limit: the `R` part is a sum over pairs, supermodular before its cap, so F is not submodular and neither the
  lazy bound nor the (1 − 1/e) guarantee (Nemhauser, Wolsey, Fisher 1978) holds for it; they hold for the Q and V
  parts. The periodic refresh catches candidates whose gain grew. Smith 2018 and Zhou 2020 use the same greedy
  heuristics on pair scores.
- Stop when every coverable sample has `R ≥ R*`, `Q ≥ 2` and (if it has a viewer direction) `V = 1`, or when a pick
  adds < 1 % of the first pick's gain (`STOP_REL = 0.01`, ours; prototype: 90 % of the full greedy's F comes with
  11–52 % of its cameras, see §3).
- Ties: smaller distance to the nearest primitive, then lower candidate id (as now). Uncovered samples go to the
  report with their best achievable R.
- Optional cleanup (stage S3): walk the chosen cameras in reverse pick order and drop one if F falls by < 0.1 % of the
  first gain. Not measured in the prototype.

### 2.7 Ordering into requests (all strategies; size limits per strategy as now)
- **Known**: a sample is known when an accepted frame sees it (input and frames of succeeded operations).
  `k(v)` = share of the samples camera v sees that are known. (v2b) Sky counts: a sky direction in v's frame is known
  when it lies in an accepted frame's frustum and that frame saw sky there. Known means *generated*, counted from the
  source image (D29, §2.14), also for a finished draft world (`l0.source: ply`): context frames rendered from a
  draft at any pose would make every view "known" and hide the maintainer's failure (a view that sees little of what
  is generated invents its own world); whether draft renders may serve as context is open (§6).
- **Seed**: the remaining camera with the highest `k`. If the best `k < 0.5`, build F5 bridge views from the
  accepted frame sharing the most samples with it until a view reaches `k ≥ 0.5` (Atlas `scene.md`: "A frame about
  half filled with known points is a good step"); never generate a target with `k < 0.25` (the current L0 keep rule,
  spec §2 step 3).
- **Grow**: add the remaining camera sharing the most samples with the request so far; if none shares any, the
  nearest centre (the trajectory continues).
- **Size**: ≤ 12 targets while the seed's `k < 0.8` (`build-a-scene.md`: 6–12 new cameras per request), ≤ 32 inside
  known geometry (API limit, `generate_depth_max_targets`). A leftover of < 6 joins the previous request if it fits.
- **Trajectory order**: inside a request, a nearest-neighbour chain from the seed; a step above ⅓ of the median depth
  seen or a turn above ½ hfov inserts an in-between target or cuts the request there. A continuous path (orbit arc,
  station run) is not split across requests (`atlas-generate.md`; `how-to-use-atlas.md` "submit the full ordered path").
- **Centres**: ≥ 2 per request (returnDepth rule; F3 stations and F4 nodes give several directions per centre).
- **Context** (v2b: no 11-frame cap): every accepted depth frame that shares samples with the request's targets,
  up to `128 − targets` views per request. Source: the official World Labs Blender extension "Atlas" 0.1.4
  (Apache-2.0) rejects only "context plus target views" above 128 (`cameras.py` `validate_generation`) and sends
  every visible depth-ready frame as context (`frames.py` `context_frames`); the World Labs web app, measured on
  49 `atlasGenerate` steps (`GET /operations`, `:trace`), sent 16–63 context frames per request, one more each step
  (all previous frames). Above 128, COLMAP's multi-view-stereo source-image rule ranks them
  (`src/colmap/mvs/patch_match.cc`, `__auto__` branch; BSD-3), with proxy samples in place of sparse points: keep
  frames whose 75th-percentile triangulation angle to the targets over shared samples is ≥ 1°
  (`min_triangulation_angle`), by shared samples, the posed input always. More context per request means fewer,
  more consistent batches; its price is open (§6). Replaces "nearest the batch centroid" and the v2 "≤ 11 total".
- **Loop closure**: a request whose targets touch accepted frames at both ends (ring or path closing) takes half of
  its context from each end.
- **Acceptance gate** (runtime, `gen/anchored.py`): a returned frame becomes "accepted" only if its depth agrees with
  the proxy where the proxy is known. The test is the depth-consistency check of COLMAP's stereo fusion
  (`src/colmap/mvs/fusion.h`: relative depth difference ≤ `max_depth_error` = 0.01): a pixel passes when
  |z − z_proxy| ≤ max(0.01·z, 2 voxels) (the voxel floor is ours: the proxy is coarser than MVS depth), and the frame
  passes when ≥ 50 % of its known pixels do (ours; Atlas gives no number). A failed frame is not used as context; its
  targets return to the queue with half the step. E1 calibrates both numbers.

### 2.8 L0 rig from one photo (replaces spec §2 step 3; revised in v2b)
D = median input depth, P = centroid of the input depth points (`centroidWorld`), c0 = input centre, `r_h` = the
horizontal distance from c0 to the vertical through P.
- **Rules every round-1 target must pass** (checked by the planner, not assumed): shift `|c − c0| ≤ D/3`, turn
  ≤ hfov/2 (Atlas `build-a-scene.md`: "move about a third of typical depth", "turn about half FOV"); known fraction
  `k ≥ 0.5` against the input depth (`scene.md`: "about half filled with known points"), with sky counted as in §2.7;
  centre not in a solid, water or `keep_out`; centre ≥ D/20 from c0 and from every other target (ours: distinct
  centres, the returnDepth rule needs ≥ 2 and parallax needs all).
- **Round 1**, one request, 9 targets at magnitude s = 1: 1–2 strafe ±s·D/6 along the input's right vector, looking at
  P; 3–4 orbit ±s·φmax about the vertical through P, `φmax = 2·asin(D/(6·r_h))` so the chord is exactly D/3 (v2 used
  a fixed 15°, chord 10.1 m > D/3 on E1); 5–6 dolly s·D/6 and s·D/3 along the flattened forward; 7 rise s·D/6 (if
  `camera_y_range_m` allows), looking at P; 8–9 their own centres, dolly D/6 plus strafe ±D/6 (shift 0.236·D), yaw
  outward by y·hfov/2 with y bisected 1, ¾, ½, ¼, 0 until `k ≥ 0.5` (v2 put them at the strafe centres with the full
  half-FOV yaw).
- **Adapt**: a target that fails a rule is retried at s = 0.75, 0.5, 0.35, 0.25; one that still fails is replaced from
  a fallback list (rise + strafe left, rise + strafe right, dolly D/6 + rise D/12, dolly D/4), never by a rotation
  about c0. A validator asserts all rules on the final rig (test 6).
- **E1 depth model** (`scripts/proto/vp2b_l0.py` on `live-e1/work/e1`, D = 29.48 m): 9 distinct centres (v2: 7),
  smallest gap 4.91 m ≥ D/20 = 1.47 m, largest shift 9.83 m = D/3 (v2: 10.09 m), largest turn 16.1° ≤ 32.5°, smallest
  k 0.60 (v2: 0.27). Targets 8–9 pass at yaw ½ of half-FOV (16.3°): at the full 32.5° they know 40 %, at ¾ 49 %. All
  other targets pass at s = 1: strafe k 0.81, orbit 0.64 (φmax 14.6°), dolly 0.99, rise 0.88.
- **Context**: the posed input (and, from round 2, every accepted depth frame, §2.7).
- **Rounds 2…N, coverage rounds** (v2b, replaces "the primitives only"): the coverage pass of §2.12 on the L0 proxy
  (input depth + accepted L0 depth) until no test viewpoint has a hole above the bar, candidates restricted to
  `k ≥ 0.5` and one Atlas step from an accepted frame, ordered as a trajectory, ≤ 12 targets per request at the edge of
  the known content. Method: Atlas' rounds outward from what is known (`build-a-scene.md`; `scene.md`: a room takes
  3–4 rounds and 12–16 views, a hole means "put a view on it"); Marble's pano-first world (a 2:1 equirect start,
  `pano-prompt.md`) and Text2Room's completion stage (arXiv 2303.11989 §3.4) do the same outward closing. Then the
  levels add detail. N is not fixed: the stop is "no holes", and the round count goes to the report.
- Reconstruction as now (draft, ≤ 32 frames per chunk).

### 2.9 Parameters and presets
New `plan` fields (scene and preset): `method: v1|v2` (default v1 until stage S6 passes), `families`, `lattice_tilts_deg
[25, 45]`, `orbit_elevations_deg [0, 22.5, 45]`, `orbit_step_deg 15`, `station_step_m 2.5`, `station_offsets_m [-0.6,
0, 0.5]`, `station_pitch_deg [15, 0, -15]`, `grid_overlap [0.75, 0.6]`, `r_target 2.0`, `weights`, `stop_rel 0.01`,
`edge_targets 12`. Presets: `hero-object` F1 + F2; `boat-ride` F1 + F3 with viewer weight; `drone-flight` F1 + F4
with the volume viewer grid.

### 2.10 Checked against the maintainer's notes
His capture notes were treated as hypotheses. A note stays only where an outside source supports it, and then that
source, not the note, is the reason.

| Note | Verdict |
|---|---|
| Five-direction obliques, nadir + four sides at 45° (his oblique capture app, a village scan) | supported by DJI Terra and P1 Smart Oblique (five headings, tilt to −45°) and Pix4D (45°): F4 nodes, F1 45° ring |
| Low passes with pitch −20° … +20° for facades (village scan) | partly: QGroundControl Structure Scan points the camera at the facade in layers, which F1's normal view covers; no source for the −20 … +20° set, so it is not in F4 |
| Two orbit radii and two elevations, arcs from front and back (a partner tutorial) | supported by Pix4D (rounds ≤ 2× apart, angle changes per round), PlayCanvas (3–4 rings), KIRI, Postshot: F2; the arcs are parts of the full rings |
| Three camera heights 0.5 / 1.6 / 3 m (a city-scale backpack-rig spec) | three heights supported (Varjo hip / eye / above head, KIRI, PlayCanvas); the 0.5 and 3 m values are not, replaced by Varjo's hip and above-head |
| "Shoot at flight height and higher, at least 3 heights" (own-scan research) | partly: Postshot and PlayCanvas (several heights), Pix4D (rounds ≤ 2× apart): F4 layers h and 2h; "at least 3" has no source for aerial grids |
| Flythrough check at 0.3 / 1.5 / 2.4 m (own-scan research) | not supported as numbers; test 5 checks from the viewer zone's own probes |
| 8,171 photos in ≈ 3 h, 59.7 M splats (village scan) | a result, not a rule; not used |
| "Sit in the boat and read the inscriptions", both banks, drone everywhere (brief) | a requirement, kept as the goal; the method serving it is the viewer term (SplatFormer) |

### 2.11 Existing code: what we reuse
Searched for open-source view planners, coverage and next-best-view code; licences read from each repository
(December 2026).

| Code | Licence | What we take |
|---|---|---|
| QGroundControl `src/MissionManager/CameraCalc.cc`, `SurveyComplexItem.cc`, `StructureScanComplexItem.cc` (github.com/mavlink/qgroundcontrol) | Apache-2.0 / GPL-3.0 dual | the formulas, not the C++/Qt code: GSD and footprint, step = footprint × (100 − overlap) / 100 (F4), Structure Scan's camera at the surface in layers (F1's normal view) |
| COLMAP `src/colmap/mvs/patch_match.cc`, `src/colmap/mvs/fusion.h` (github.com/colmap/colmap; `pycolmap` on PyPI) | BSD-3 | two rules re-implemented on the proxy (about 40 lines): context frames by shared points and triangulation angle ≥ 1°, and the depth-consistency gate (§2.7). `pycolmap` is a later option for real photos |
| apricot (github.com/jmschrei/apricot), submodlib (github.com/decile-team/submodlib) | MIT | not a dependency: F is outside their function classes and needs our vectorised gains; apricot's last PyPI release is from 2021. Our lazy greedy is about 60 lines |
| mav_active_3d_planning (github.com/ethz-asl/mav_active_3d_planning) | BSD-3 | reference only: online exploration on ROS; nothing needed offline |
| Plan3D code, `Quad3DR` (github.com/bennihepp/Quad3DR) | no licence file | cannot be reused; the method from the paper only |
| Smith 2018, Roberts 2017, Koch 2019, Zhou 2020, Zhang 2021, Liu 2022 | no public code found | implemented from the papers' equations; test 1 pins the constants |
| FisherRF (github.com/JiangWenPL/FisherRF); ActiveGS, ActiveSplat | Inria non-commercial (FisherRF, and the rasterizers the other two need) | not reused because of the licence; Fisher-information view selection stays a later option |
| hotosm drone-flightplan, UAV-GeoLAB flight_planner | AGPL-3.0, GPL-2.0 | not reused: nadir grids only, copyleft |

Result: no permissively licensed implementation of a pair-reconstructability planner exists. The planner code is
ours; its patterns, constants and two rules come from the sources above.

### 2.12 Full view-sphere coverage and sky (v2b)
**What published systems do about holes and sky.**
- *Holes get a view.* Text2Room's completion stage samples poses in each voxel cell of the scene and keeps the one
  that sees the most unobserved pixels; small leftovers are inpainted, the rest closed by Poisson (Höllein et al.,
  ICCV 2023, arXiv 2303.11989 §3.4). ViewCrafter scores candidate poses by the hole ratio of their render, capped at
  Θ = 0.6 so a view that is mostly hole is not taken (arXiv 2409.02048 §III-D). Volumetric next-best-view counts the
  unobserved voxels a candidate's rays reach (Isler et al., ICRA 2016, "unobserved voxel" gain). Atlas: work outward
  in rounds, a hole means put a view on it, turning in place adds little (`atlas-splats/references/scene.md`). CAT3D
  admits its hand-made paths are hard to design for large open scenes (arXiv 2405.10314 §5): hence a measured target,
  not a fixed path.
- *Sky is its own far layer.* WonderWorld generates the whole sky first as an enclosing dome layer (arXiv 2406.09394);
  WonderJourney segments the sky and gives it a fixed far depth (arXiv 2312.03884 §3.2, App. E); Street Gaussians and
  PVG put a learned 1024² sky cube map behind the Gaussians (arXiv 2401.01339; arXiv 2311.18561 §3.4); Hierarchical
  3DGS places 100,000 fixed points on a sphere at 10 × the scene size (Kerbl et al. 2024, arXiv 2406.12080; the code
  fills the upper cap and a band below the horizon). Atlas, for depth sent to it: mark sky as no surface, "Do not model
  the sky as a distant sphere or dome" (`depth-guided-generation.md`). So the dome below is a *planning* target only;
  no dome depth is ever sent.
- *Full-sphere capture.* Panoramas are shot in rows, about 20 % overlap, fewer frames per row toward the poles, plus
  zenith and nadir shots for the top and bottom holes (PTGui FAQ §6.21, www.ptgui.com/faq; PTGui gigapixel example,
  5 rows × 16); a Street View photo sphere must wrap the horizon 360° without gaps (support.google.com/maps/answer/
  13808002); a VR light-field capture records every ray needed for any view inside its viewing volume (Overbeck et
  al. 2018, arXiv 1810.08860 §7.2). Marble starts from a 2:1 equirect panorama (`pano-prompt.md`) and cannot expand
  up or down (`expand.md` FAQ): the vertical has to be planned.

**Method.**
1. *Test viewpoints = where a viewer can be*: the viewer-zone probes (every 5 m at eye height), the volume grid (20 m
   step, three heights), a viewing ring around a hero point without a zone (2·r1, elevations 0° and 22.5°, every
   30°), and the input centre. A viewpoint inside geometry (> 25 % of its sphere hits within 0.5 m, ours) is dropped.
2. *Targets*: from each viewpoint a cube map of 6 × 24 × 24 rays (3.75° texels, exact texel solid angles: Greene
   1986, IEEE CG&A 6(11); Driscoll 2012) marched on the occupancy grid. A hit is a surface target (hits merged per
   voxel); a miss is a sky texel of the dome.
3. *Covered*: a surface target when it lies in a planned view's frustum (2 % border), at incidence ≤ 75° (Koch) *or*
   within 30° of the direction the viewer sees it from (ours: a view near the viewer's own ray records what the viewer
   will see whatever the normal, as a light-field capture records the rays a viewer needs, Overbeck et al. 2018 §7.2;
   on splats-1 the normals are 42° off the fused surface, §2.13, and with incidence alone 92 % of the last 101
   targets read as grazing from every candidate), GSD ≤ 4 × the display-limited need `clamp(1000·α·r, g_min, base)` (two octaves, ours), and the ray from the view's
   centre reaches it (first hit at most 2 voxels before it: the same march that defines the targets); a sky texel when
   it lies inside a planned view's frustum (2 % border) and that view's own ray in that direction leaves the world.
   Spec §4.4 `visible_pairs` marches from 2.5 voxels out along the sample normal; on a generated world with noisy
   normals that start lands in nearby geometry and reads a seen target as hidden, so the hole test marches from the
   camera.
4. *Hole metric* per viewpoint = uncovered solid angle / 4π; the report gives mean, max, the sky and overhead
   (pitch > +30°) parts and the share of viewpoints ≤ 1 %. The bar: every viewpoint ≤ 1 % (test 10).
5. *Coverage pass*: greedy weighted set cover (Chvátal 1979, doi 10.1287/moor.4.3.233; ratio ≤ ln n + 1) over the
   uncovered targets, weight = solid angle. Candidates: first F6 sphere rigs at the viewpoints with holes (panorama
   rows at the horizon and at k·0.8·vfov up and down, yaw step 0.8·hfov / cos(row's inner edge), a zenith and a nadir
   shot: PTGui's rows and poles), then, twice, F1 lattice views at the remaining surface targets (at the distance meeting
   the need and at a third of it) together with *viewer-ray* views: per target one view on the free ray along which a
   viewpoint sees it best, looking at it (visible by construction; holes closed from where they are seen, as
   Text2Room's completion poses). Coverage views are L0 rounds (§2.8); the levels add detail after them.
   **Coverage is a hard constraint; the budget trades detail only**: the cheapest plan is coverage + level 1.

**Details that each left holes on hero-boat until fixed.** 10 of 23 ring viewpoints lay inside the boat hull (hits
0.11–0.3 m away): the enclosed-viewpoint test. The proxy signs splat normals toward the input camera (spec §4.2), so
the far side of a hull points into the solid: a target takes the normal of the side its rays arrive from (267
flipped) and, at corners where that still points into the solid (171), the free-space normal (mean of the free
directions among the 26 neighbours at 2 voxels). Targets are the hit points per voxel, not the nearest proxy sample
(often a hidden one). A lattice at one distance was blocked by nearby geometry: the second distance fixed it. Spec
§4.3 "a sample no L0 camera sees uses the nearest L0 centre without visibility" (`plan/levels.py`) is dropped: it
marks unseen samples as achieved (cause 7, mutant in test 12).

**Ordering**: sky texels count in `k` (§2.7); the covering set is generated in the order of §2.14 (D29). F6 rig views
stand at their own centres (§2.14).

**Frame.** World Labs PLY exports are y-down (OpenCV: x right, y down, camera looks +z; `docs/wip/known-issues.md`,
main 7237065). The planner turns a draft 180° about X on import: position (x, −y, −z), quaternion (w, x, y, z) →
(−x, w, −z, y); then the source camera sits at the origin looking −Z with +Y up, the project frame. Check on splats-1:
from the origin, an OpenCV render looking +z shows sky above and ground below, and the densest band near the origin
lies 1.4–1.8 m on +y (the ground under a standing camera). The first v2b numbers for splats-1 were run in the raw frame
(the walk lay under the ground) and are withdrawn.

**Machine budget.** Planning runs on the maintainer's laptop (i7-11800H, 16 GB RAM, RTX 3070 Laptop 8 GB) next to
other jobs; on 2026-12-20 a 60 M-point Blender import by another job froze it with 3 GB free. Rules: no GUI Blender
for planning, background Blender only on decimated inputs; a draft world above 600 k splats is planned on a uniform
random decimated copy (`scripts/proto/vp2b_decimate.py`, seed 0; the copy stays in `work/`); the planner checks
available memory at start and refuses below 1.5 GB (`memory_guard`); dense grids stay ≤ 2^27 cells (`DENSE_MAX`; the
hole grid is the planner's visibility voxel, max(v, 2 × median splat spacing), over the 0.5–99.5 percentile box of
the splats padded 2 m, ≤ 64 M cells, else 1.25 × coarser: 0.27 m and 41 M cells on splats-1; a 0.5 m grid dilated
one ring made the ground reach 1–1.5 m up and stopped eye-height rays a few metres out); point work goes in numpy
chunks of ≤ 2 M (TSDF voxel centres built per chunk). Measured peak memory per run is in §3.1. No GPU is needed: ray marching is numpy on the CPU.

### 2.13 Proxy: splats or mesh (v2b)
**Question**: plan on the draft world's splats, or first turn them into a surface (a local fused mesh, or the paid
Atlas `splats2Mesh`)? Measured on the maintainer's World Labs world `splats-1.ply` with
`scripts/proto/vp2b_proxy_measure.py`, on a 500 k-splat decimated copy (§2.12 machine budget), full 2 M in brackets
(run before the 2026-12-20 freeze). Reference surface: a TSDF fused from 36 depth renders (6 viewer probes × 6 cube
faces, 90°, 512 px, small discs), τ = 3 voxels of 0.25 m over 59 × 32 × 72 m (8.7 M voxels, 47 % observed): the
method 2DGS uses with Open3D (arXiv 2403.17888 §6.1), in numpy.

| Normal source, vs the fused surface (30,160 samples at its zero level) | median angle | within 30° |
|---|---|---|
| proxy as built (shortest splat axis averaged, signed toward +Y when there are no cameras) | 54° | 20 % |
| PCA of the 32 nearest opaque splat centres (Hoppe et al. 1992) | 42° | 35 % |
| free-space normal of the occupancy | 49° | 26 % |
| density-field gradient | 47° | 28 % |

- No source agrees with another within 30° for most samples: at 0.25 m this generated geometry is noisy, so a mesh
  fused from it would carry the same disagreement; it is not a better truth. With 256 px renders and large discs the
  numbers are 53.5° / 21 % (proxy) and 39° / 37 % (PCA). The proxy fails on walls: against PCA it is 52° off on steep
  surfaces and 35° on flat ground (the signs of the shortest axes cancel when averaged without a camera to sign them;
  GaussianShader §3.3 notes the shortest axis is only an ambiguous normal). Splats: all opacity ≥ 0.1, 45 % flat
  (smallest / middle scale < 0.3), shortest axis vs PCA 37.5° median on flat splats, 50° on round ones.
- **Frame**: the table above was measured before the y-down turn (§2.12 "Frame"), with the probes at the walk points
  read in the raw frame. Angles between normal sources do not depend on the frame, but the probes stood elsewhere.
  Rerun in the Y-up frame with the probes at the true eye points (`work/vp2b/proxy_measure_500k_yup.json`): proxy vs
  PCA 38° median (52° on steep surfaces, 31° on flat ground), flat splats' shortest axis vs PCA 36°; against the
  fused surface every source is 59–60° off with 15 % within 30° (5,115 samples), which is what random directions
  give: renders from 1.6 m see the ground at grazing angles, where a TSDF band is smeared. The fused surface is no
  reference there either, which supports the decision below.
- **Floaters** (26-connected components of ≤ 8 cells on a 0.5 m grid; 3DGS §5.2 and §7.3 explain where they come
  from): 9,524 of 9,693 components are small, holding 9.1 % of the occupied cells and 2.8 % of the opaque splats
  [2 M at 0.35 m: 8.1 % and 2.0 %]. From the true eye points they stop 20 % of the probe rays' solid angle early
  (4.6 % from the raw-frame probes). The planner treats a floater as surface to cover: extra views, never a hidden
  hole in the plan; but a surface behind a floater is no target, and if the generated world lacks that floater the
  viewer sees it uncovered (§6).
- **Cost**: hole cast 20,736 rays in 0.9 s (23–24 k rays/s on the dense 0.5 m grid) [5.2 k rays/s on the sparse
  0.25 m grid of the full world]; PCA normals 0.5–1.2 s for 148 k samples; 36 depth renders 22–24 s [219 s]; TSDF
  30–34 s; peak memory 0.96–1.02 GB; 0 credits. `splats2Mesh` has no published price (`billing.md` does not list it); Marble's
  high-quality mesh export costs 3,500 credits.

**Decision**: plan on the draft splats. Visibility and hole rays march an occupancy grid of the opaque splat centres
(dilated one voxel); for a draft world without cameras the sample normals are the PCA normals, signed toward free
space (`pca_normals` in the prototype); hole targets keep their side-aware and free-space normals (§2.12). A fused
surface (numpy TSDF, or Open3D `ScalableTSDFVolume`, MIT) is a check, not a planning input. No `splats2Mesh` call for
planning: the measurement does not show splats failing (rays, holes and coverage all run on them in seconds), and a
mesh of this geometry would not be cleaner. Effect on the plan (splats-1, §3.1): with PCA normals level 1 takes
183 cameras and coverage 109 (292, 0 % holes); with the proxy normals 130 and 113 (243, 0.02 % mean, 0.09 % max,
3 targets left), 22,000 credits against 23,960. The normal source moves level 1 by 29 %; the coverage pass closes the
holes either way, because a target also counts as covered near the viewer's line of sight (§2.12 point 3).

Для мейнтейнера: «Планируем прямо по черновым сплатам: лучи и дырки считаются по ним за секунды и бесплатно, а меш
(splats2Mesh) не нужен: его поверхность так же шумит, как сами сплаты, а стоит он кредиты.»

### 2.14 Generation order (D29, v2b)
**Rule** (D29, main 7a054a1): the planner's output is a generation order, not a set of cameras. World Labs
`atlas-splats/references/scene.md` §3 "Build the scene out": generate in rounds of a few views; "a frame about half
filled with known points is a good step"; cameras stand in space the frames so far show as empty; each view has its own
position. Known means generated: shown by the source image or by a view of an earlier round.

**Who does what.** Frontier growth (which space is known, empty or unknown, and new views where the known region
stops: Yamauchi 1997) belongs to S13 (branch `growth-planner`); it is not built here. This design keeps selection
(§2.5–2.6) and the hole metric (§2.12) and adds one step, **order**, which turns the selected set into rounds and
reports what the set cannot reach. For S13 the selected set is the list of what must be covered, and the hole metric
(every viewpoint ≤ 1 %) is the stop test.

**Method** (`scripts/proto/vp2b_order.py`, prototype).
1. *Frame content*: each camera looks through 32 × 18 rays (its hfov, 16:9) marched on the hole grid (§2.12). A hit
   names a 0.5 m cell, a miss names a sky texel of the §2.12 cube map. The source image is looked through the same way.
2. *Known*: a pixel is known when its cell or one of its 26 neighbours (one cell for depth noise, ours), or its sky
   texel, was shown by the source or by an earlier round. `k(v)` = known pixels / pixels.
3. *Source*: the camera of the source image. A World Labs world puts it at the origin looking −Z (in the Y-up frame,
   see "Frame" in §2.12); a synthetic scene has its input camera. Variant: the source as a 360° panorama (6 cube faces).
4. *Rounds*: a view with `k ≥ 0.5` is admissible. Seed = the admissible view with the most unknown content; grow by
   the admissible view sharing the most content with the round; ≤ 12 views, ≤ 32 when the seed knows ≥ 80 %
   (`build-a-scene.md` 6–12 at the edge; API 32 targets). A round with one centre swaps its last view for the best
   admissible view at another centre (returnDepth needs ≥ 2). Then the round's content becomes known.
5. *Unreachable*: a view never admissible is listed last with `unreachable_half_known` and its final `k`; it is not
   sent. It needs bridge views from S13's growth (or the coverage pass drops it).
6. *Credits*: per round, targets + min(11, frames generated before) slots at 40 credits, the upper bound of §6 (no rule
   here depends on 11).

**Own positions.** `scene.md`: "each view its own position". An F6 rig (§2.12) now stands its views 0.35 m behind the
viewpoint along their look directions (in front if that is solid; ours), so a rig has as many centres as views; before,
the 107 rig views on splats-1 shared 6 centres.

**Numbers** (splats-1; the other scenes in §3.1). 36 rounds; 286 of 292 views generated, **6 unreachable**: five
level-1 lattice views and one coverage lattice view, behind the source and 4–32 m below it, looking up into the
part of the world that falls away there (splats down to 40 m below the source, content no round shows; final `k`
0.03–0.43). `k` at generation p10 / p50 / p90 = 0.54 / 0.78 / 1.00; 27 % of the
views are generated almost fully known (> 0.95), detail inside known content. Credits ≤ 26,520 (≤ 11 context) against
16,960 for the same cameras packed by selection (+56 %): rounds are smaller, and each round carries context. Variants:
the source as a 360° panorama 30 rounds, same 6 unreachable; `k ≥ 0.25` (the spec's L0 keep rule) 36 rounds, none
unreachable; sky pixels not counted as known 20 rounds, 99 unreachable (sky is 58.5 % of an average frame, so the sky
rule of §2.7 decides reachability). Two `scene.md` rules are reported, not fixed here: 34 of the 286 generated views
stand where no earlier frame looked (centre in no earlier frustum with a free ray: "cameras in empty space"), and one
round (the last, a single view) has one centre. Run time 6.4 s, no credits.

**Open** (§6): whether renders of a finished draft may serve as context (then every view is known and the order is
trivial; we count generated frames only); the price of context above 11; Atlas's 144° FOV.

## 3. Predicted effect (prototype, labelled)

Run: `python -X utf8 scripts/proto/vp2_proto.py examples/egypt-canal/<scene>.yaml --out work/vp2/<scene>.json`
(98 / 308 / 335 s on the i7-11800H laptop; families as in §2.3). Same price function for both plans (`price_request`, 40 credits per
generate slot as upper bound, refined chunk 5,000). Levels only; L0 below.

| Scene | plan | cameras | generate requests | generate credits | chunks | recon credits | levels total |
|---|---|---|---|---|---|---|---|
| hero-boat | now | 312 | 12 | 17,760 | 14 | 70,000 | 87,760 |
| hero-boat | v2, stop at 1 % | 286 | 11 | 16,280 | 14 | 70,000 | 86,280 (−2 %) |
| hero-boat | v2 at the current F | 170 | 7 | 9,880 | 14 | 70,000 | 79,880 (−9 %) |
| canal-ride | now | 1,903 | 62 | 103,400 | 94 | 470,000 | 573,400 |
| canal-ride | v2, stop at 1 % | 2,270 | 74 | 123,360 | 94 | 470,000 | 593,360 (+3 %) |
| canal-ride | v2 at the current F | 1,011 | 34 | 55,400 | 94 | 470,000 | 525,400 (−8 %) |
| drone | now | 808 | 28 | 44,640 | 37 | 185,000 | 229,640 |
| drone | v2, stop at 1 % | 1,123 | 37 | 61,200 | 37 | 185,000 | 246,200 (+7 %) |
| drone | v2 at the current F | 512 | 19 | 28,840 | 37 | 185,000 | 213,840 (−7 %) |

- **Fewer views at equal score**: v2 reaches the current plan's F with 55 % / 53 % / 63 % of its cameras and
  44 % / 46 % / 35 % fewer generation credits. Run at its own stop, v2 spends about the same (−2 % to +7 %) and lifts the
  share of samples with R ≥ 2 from 0.65–0.88 to 0.90–1.00 and the boat-direction coverage from 0.22–0.42 to 0.62–0.99.
  Which of the two is the default is one preset value (`stop_rel`). Design default: the 1 % stop, which buys clearly
  better pairs and viewer coverage for about today's credits; the "same quality, fewest views" stop is the
  `--minimal` option and the number the tests check (test 4).
- **Chunks do not change**: chunk count follows the splat estimate `k·area/G_l²` (spec §4.5), not cameras, so
  reconstruction (80–82 % of the credits) is untouched by view planning.
- **Families chosen** (prototype): the lattice F1 carries 86–100 % of cameras per level; viewer stations F3 are 12–14 % of
  canal-ride's levels 1–4; drone F4 nodes 1–10 %; orbits F2 one camera (hero-boat L3). On these flat synthetic proxies
  orbits add nothing the lattice lacks; they stay as candidates and as trajectory shape for ordering, and E1 decides.
- **Diminishing returns**: 90 % of the full greedy's F comes with 11–52 % of its cameras; the 1 % stop ends at
  16–98 % of them (levels with ≥ 50 cameras).
- **L0**: now one request of 13 targets + 1 context (≤ 560 credits) + draft recon 500; E1 on the real photo predicted
  12 targets, ≥ 1,100 credits. v2 round 1: 9 targets + 1 context (≤ 400) + draft recon 500; rounds 2–3, when the
  primitives reach beyond the input view, add ≤ 2 × 920 (12 targets + 11 context). All nine round-1 targets carry parallax; now 10 of 13 do not.
- **Planning time**: the prototype's v2 selection takes 64 / 250 / 261 s against 20 / 38 / 40 s for the whole current
  planner (pure Python gain loop); stage S3 must vectorise it (test 9).

### 3.1 v2b: holes, generation order, memory (prototype)
Run: `python -X utf8 scripts/proto/vp2b_proto.py <scene.yaml> --out work/vp2b/<scene>.json --cameras
work/vp2b/<scene>_cameras.json`, then `scripts/proto/vp2b_order.py <scene.yaml> --cameras <same> --write`;
splats-1 is the 500 k decimated copy turned to Y-up (`work/splats1/splats-1_500k.yaml`, walk of 4 eye points over
22 m, 6 test viewpoints, 3,879 surface targets and 1,537 sky texels; PCA normals). Credits as in §3 (40 per slot,
11 context, refined chunk 5,000). "Hole" = mean / max over the test viewpoints of the uncovered share of the view
sphere (§2.12). "Order" = rounds / views unreachable by the half-known rule (§2.14) and the order's credits. The v2b
"before" hole is its levels without the coverage pass. Peak memory is the process's resident peak on the laptop.

| Scene | plan | cameras (coverage) | hole before → after | generate credits | total credits | R ≥ 2, L1 | busiest opposite pair, L1 | order | peak memory |
|---|---|---|---|---|---|---|---|---|---|
| **splats-1** | v2 | 228 | 19.4 / 33.3 % | 13,080 | 18,080 | 0.41 | 0.31 | | |
| **splats-1** | v2b = budget (one level) | 292 (109: 100 F6 rig, 8 lattice, 1 viewer ray) | 27.9 / 64.1 % → **0 / 0 %** | 16,960 | 23,960 (+33 %) | 0.39 | 0.32 | 36 / 6, ≤ 26,520 | 1.16 GB |
| hero-boat | v2 | 286 | 40.4 / 59.4 % | 16,280 | 86,280 | 0.92 | 0.69 | | |
| hero-boat | v2b | 330 (39 F6 rig) | 39.4 / 56.3 % → 0 / 0 % | 20,240 | 91,240 (+6 %) | 0.89 | 0.44 | 32 / 15, ≤ 26,720 | 1.13 GB |
| hero-boat | budget: coverage + L1 | 190 (61) | 68.0 / 71.8 % → 0 / 0 % | 17,720 | 48,720 (−44 %) | 0.89 | 0.44 | | |
| canal-ride | v2 | 2,270 | 32.1 / 50.3 % | 123,360 | 593,360 | 0.90 | 0.89 | | |
| canal-ride | v2b | 2,496 (40 F6 rig) | 32.0 / 51.6 % → 0 / 0 % | 138,120 | 609,120 (+3 %) | 0.87 | 0.60 | 125 / 7, ≤ 154,680 | 0.94 GB |
| canal-ride | budget: coverage + L1 | 677 (587) | 87.1 / 96.3 % → 0 / 0 % | 38,520 | 78,020 (−87 %) | 0.87 | 0.60 | | |
| drone | v2 | 1,123 | 57.6 / 62.6 % | 61,200 | 246,200 | 0.92 | 0.85 | | |
| drone | v2b | 1,257 (38 F6 rig) | 52.0 / 56.2 % → 0 / 0 % | 70,960 | 256,960 (+4 %) | 0.92 | 0.54 | 66 / 15, ≤ 78,600 | 1.75 GB |
| drone | budget: coverage + L1 | 236 (66) | 65.2 / 83.9 % → 0 / 0 % | 13,400 | 44,900 (−82 %) | 0.92 | 0.54 | | |

- **No holes**: after the coverage pass every test viewpoint of every scene has 0 % uncovered (bar 1 %), sky
  included. The pass costs 3–6 % of the credits on the synthetic scenes and 33 % on splats-1, a world seen from 6
  eye points with almost nothing behind the source covered by its one level. With the line-of-sight rule (§2.12
  point 3) the synthetic scenes need F6 rigs only; before it, hero-boat left 0.06 % / 0.83 % with 334 cameras and
  splats-1 2.4 % / 5.5 % with 328 (101 targets grazing from every candidate).
- **Budget**: coverage + level 1 is the cheapest plan without holes, −44 % / −87 % / −82 % of the v2 credits (fewer
  levels, so fewer chunks). Coverage is not traded; detail is.
- **Azimuth**: the busiest opposite pair of 45° headings among oblique cameras falls in every level on hero-boat
  (0.57–0.74 → 0.44) and drone (0.59–0.91 → 0.45–0.63); on canal-ride levels 1–5 fall by 0.24–0.29 to 0.51–0.66 and
  level 6 rises 0.38 → 0.43: the canal's walls face each other. Orbits chosen on hero-boat: 1 → 4. The pair term
  loses little: R ≥ 2 at level 1 drops by 0.00–0.04.
- **Order** (§2.14): every scene orders into rounds from its source; 98–100 % of the views are reachable. Unreachable:
  on splats-1 6 lattice views (§2.14); on the synthetic scenes only F6 views looking up (rows at 29°, 58° and the
  zenith; canal-ride only 58° and zenith), all of them: PTGui's 20 % row overlap is below the 50 % the rule asks, and
  nothing generated from a level photo shows the upper sky. With the source as a 360° panorama all are reachable.
  The fix is a pitch ladder (an in-between row at half the step, bridge views, §2.7 F5), which S13's growth or S8's
  rig must supply; not built here. Views whose centre no earlier frame looked at: splats-1 34, hero-boat 103,
  canal-ride 18, drone 77 (panorama source: 31 / 0 / 2 / 0). Views sharing a centre: canal-ride's 207 F3 station
  views and the current spec L0 rig of the synthetic scenes (10 rotations at the input centre; §2.8 replaces it).
  The order's credits are 11–56 % above the selection's packing: smaller rounds, each with context.
- **Memory and time** (laptop, another agent's job running alongside): peak 0.94–1.75 GB, drone above the 1.5 GB of
  test 9 (133 test viewpoints; S8 must chunk the coverage matrix); planning 232 / 896 / 587 s and 468 s for
  splats-1 (both plans); ordering 6–65 s.

## 4. Tests that prove it
Fixtures: the three synthetic scenes and `examples/box_room.py`, `examples/tilted_plane.py`. New files
`tests/test_recon_score.py`, `tests/test_families.py`, `tests/test_select.py`, extended `tests/test_batching.py`,
`tests/test_l0.py`, `tests/test_cover.py`.
1. **Pair terms** (unit): `w1(11.25°) = 0.5`, `w3(45°) = 0.5`, `w1·w3(20°) ∈ [0.95, 0.97]`, `I(15°) = 1`,
   `I(45°) = 0.5`, `I(75°) = 0`; two views give `R < 1`; three views 20° apart give `R ≥ 2`.
2. **Parallax** (hero-boat, every level): ≥ 95 % of the samples whose best achievable R (all candidates) is ≥ R* end with
   `R ≥ R*` and ≥ 2 view pairs with parallax 10–30°.
3. **Not one-sided** (all three scenes): the share of (sample, counting view) pairs at 45–60° from the normal is
   ≥ 2 × the v1 share on the same scene (now 7 / 10 / 6 %, prototype 24 / 25 / 13 %); the busiest 45° heading
   sector holds ≤ 50 % of the cameras with pitch > −60° (now 60 / 56 / 55 %, prototype 44 / 45 / 41 %); on a vertical
   wall fixture (`tilted_plane` at 90°) the chosen views of the central samples span ≥ 2 azimuth sectors of 90° in the
   wall's tangent plane.
4. **Fewer views at equal score**: on each scene v2's greedy reaches the current plan's F with ≤ 70 % of its cameras
   (prototype 55 / 53 / 63 %).
5. **Viewer** (canal-ride): at every level ≥ 60 % of the viewer-visible samples, and ≥ 2 × the v1 share, have a chosen
   view within 30° of the direction to the boat (now 22–42 %, prototype 62–99 %, 2.2–4.1 ×); drone with the volume
   grid ≥ 85 % (now 75–82 %,
   prototype 91–99 %).
6. **L0 rig**: every round-1 target has its own centre (pairwise ≥ D/20 apart, none at c0), shift ≤ D/3 + 1e−6
   (unrounded), turn ≤ hfov/2 + 1e−6, `k ≥ 0.5` against the input depth with sky counted; no request has a single
   centre. The validator runs on the final rig and on two mutants, which it must reject: targets 8–9 at the strafe
   centres (the v2 rig: 7 centres, k 0.27) and a fixed 15° orbit on E1 (chord 10.1 m > D/3).
7. **Ordering**: in every request the seed has `k ≥ 0.5` against frames accepted before it; requests with seed
   `k < 0.8` hold ≤ 12 targets; consecutive targets obey the step rule or are separated by an in-between; the context
   of a hand-built fixture equals the COLMAP rule's top 10 (shared samples, triangulation angle ≥ 1°).
8. **Negative controls** (`scripts/make_mutants.py`): a mutant that collapses F1 to the normal direction fails test 3;
   one that drops the pair term (Q only) fails test 2; one that orders by Morton code fails test 7.
9. **Cost guard**: planning time ≤ 3 × the current planner per scene (now 19.9 / 38.4 / 40.3 s; the prototype's
   selection alone takes 64 / 250 / 261 s), peak memory ≤ 1.5 GB on a ≤ 600 k-splat draft (§2.12 machine budget;
   measured in §3.1); a larger draft is refused unless decimated.
10. **No holes** (v2b; hero-boat, canal-ride, drone, splats-1 and `examples/box_room.py`): after the coverage pass
    every kept test viewpoint has ≤ 1 % of its sphere uncovered, the sky part is 0 and the zenith texel of every
    viewpoint with open sky is covered. The v2 plan without the pass fails it (19–58 % mean, §3.1).
11. **Budget keeps coverage**: the cheapest plan, coverage + level 1, passes test 10 on the same scenes.
12. **Negative controls for holes**: a mutant without F6 rigs (lattice only) leaves sky holes > 1 %; a mutant that
    keeps the spec §4.3 nearest-centre rule reports targets as achieved that no view sees (an independent ray check
    finds them); a mutant without the enclosed-viewpoint test reports > 1 % on a hull fixture.
13. **Azimuth** (hero-boat, canal-ride, drone): in every level with ≥ 20 oblique cameras (pitch > −60°) the busiest
    pair of opposite 45° heading sectors holds ≤ 50 % of them. Prototype: hero-boat passes (v2 57–74 %, v2b 44 %);
    drone 45–63 % and canal-ride 43–66 % do not yet (§3.1), so S3 must strengthen the term before this test can pass.
14. **Generation order** (D29; the three scenes and splats-1): the plan is a list of rounds from the source image; in
    every round each view has `k ≥ 0.5` against the source and the earlier rounds (frame pixels, §2.14), every round
    has ≥ 2 centres, a round whose seed knows < 80 % holds ≤ 12 views; a view that cannot meet the rule is listed as
    unreachable, last and flagged, never sent in a round. Negative controls: the same set in selection order, and in
    one request, each have views with `k < 0.5`; an F6 rig at one centre per viewpoint (the v2b rig before this rule)
    fails "own position" (`scene.md`).

## 5. Implementation stages (each ≤ 30 agent steps, one commit + STATUS line)
- **S1 score** – new `gigasplat/plan/recon_score.py` (q, I, w1, w3, pair table, R, viewer alignment, volume probes in
  `gigasplat/detail/viewer.py`); `tests/test_recon_score.py` (test 1).
- **S2 families** – new `gigasplat/plan/families.py` (F1–F4, F4 step by the QGroundControl `CameraCalc` formula;
  rejections moved from `plan/candidates.py`, which keeps
  `tangent_frame`, `look_at_many`, `thin`); `PlanParams` fields in `gigasplat/plan/levels.py`, `gigasplat/scene.py`
  `Plan`, `gigasplat/detail/presets.py` and `gigasplat/presets/*.yaml`; `tests/test_families.py`.
- **S3 selection** – new `gigasplat/plan/select.py` (lazy greedy with refresh, stop rule, optional cleanup);
  `plan/cover.py` `plan_cover` dispatches on `plan.method`; `tests/test_select.py` and `tests/test_cover.py`
  (tests 2–5), gain loop vectorised over candidates (test 9); snapshot update in `tests/snapshots/estimate_*.txt`.
- **S4 ordering** – `gigasplat/plan/batching.py`: known fraction, wave seeds, shared-visibility growth, context by
  the COLMAP source-image rule,
  trajectory chain, bridge views (F5), loop-closure context; `gen/anchored.py`, `gen/chisel.py`, `gen/rollout.py`
  read the new context lists; `tests/test_batching.py` (test 7).
- **S5 L0 rig** – `gigasplat/plan/l0.py` round 1 and rounds 2…N; `plan/pipeline.py` L0 requests; `tests/test_l0.py`
  (test 6); update `docs/experiments/E1-plan.md` on the `live-e1` branch (one request of 9 targets instead of 12
  rotations and dollies).
- **S6 docs, estimate, Blender** – `docs/build-spec.md` §2 step 3, §2 strategies, §4.4 rewritten from this file;
  `docs/decisions.md` D27; `plan/estimate.py` new columns (R ≥ R* share, band-pair share, viewer share, pitch
  histogram); `blender/build_preview.py` colours cameras by family for the D26 review; negative controls (test 8)
  and the cost guard (test 9); `STATUS.md`. Default `method: v2` only after this stage passes.
- **S7 acceptance gate** – `gen/anchored.py` (and the strategy base in `gen/base.py`): COLMAP-style depth check, queue
  return with half step; mock server returns a bad frame on demand; `tests/test_pipeline_mock.py`.
- **S8 no holes** (v2b) – new `gigasplat/plan/coverage.py` (test viewpoints, cube map, hole targets with side-aware
  and free-space normals, hole metric, F6 sphere rig, weighted set cover; port of `scripts/proto/vp2b_proto.py`);
  `plan/pipeline.py` runs it as L0 rounds 2…N before the levels; `plan/levels.py` drops the nearest-centre rule;
  `plan/select.py` gains the azimuth term; `plan/l0.py` the self-checking rig (`scripts/proto/vp2b_l0.py`);
  `plan/estimate.py` reports the hole metric per viewpoint; `memory_guard` and the decimation step in
  `plan/pipeline.py`; `blender/build_preview.py` shows F6 and the dome; tests 6 and 10–13 in `tests/test_coverage.py`
  and `tests/test_l0.py`; the y-down turn of World Labs drafts in the PLY import (§2.12 "Frame").
- **S9 generation order** (v2b, D29) – new `gigasplat/plan/order.py` (port of `scripts/proto/vp2b_order.py`: frame
  content, known share from the source, rounds, unreachable list, credits); `plan/pipeline.py` writes the order and
  the unreachable views into the plan; test 14 in `tests/test_order.py`. It replaces the seed/grow part of S4 for
  coverage and level views; S4 keeps context, trajectory and loop closure. Frontier growth and bridge views for the
  unreachable list are S13 (`growth-planner`), which calls `order` and the hole metric, not the reverse.

## 6. Open risks
- Synthetic proxies are 86 % horizontal; the real canal (facades, boats, palms) will shift the family mix. Re-run the
  prototype on the E1 proxy before S6 decides the default.
- No permissive open-source implementation of the method exists (§2.11); the equations are ours to get right, and
  test 1 is the only guard on them.
- F is not submodular; the greedy is a heuristic. Learned reconstructability (Liu et al. 2022, arXiv 2209.10174)
  correlates with error better than Smith's; replacing the pair term is a later option.
- Atlas behaviour is assumed from its docs: the 50 % known rule, 6–12 targets at the edge, depth from camera
  centres. The acceptance-gate thresholds need E1.
- Credits are dominated by refined chunk reconstruction (5,000 per chunk); view planning moves only the generation
  share (§3). Chunk count and quality are a separate lever.
- Prices of `atlasGenerate` with depth are unknown (40 credits per slot is the upper bound used everywhere).
- (v2b) **Context price**: `plan/slots.py` counts generate slots as targets + context (unverified). With context up
  to `128 − targets` (§2.7) a full request of 12 targets + 116 context would be 128 slots, ≤ 5,120 credits, against
  ≤ 920 at 11 context. All credit numbers in this file keep 11 context frames for comparison with v2; the real bill per
  context frame needs one priced request (E1).
- (v2b) **returnDepth limits disagree**: the Atlas docs give depth in the same call for ≤ 11 context frames and ≤ 32
  targets (`scene.md`, `docs/research/04-atlas-schemas-and-conventions.md`; ≤ 11 / ≤ 4 only for inline `wait=true`
  completion), larger requests getting depth in a separate step; the Blender extension allows 128 views in all and the
  web app sent up to 63 context frames. Until a test request settles it, no rule here depends on 11: ordering and the
  L0 rig use ≤ 12 targets and ≤ 128 views.
- (v2b) **Field of view**: the web app generated at HFOV 144° (47 steps) and 113° (2 steps), 1280 × 720; we plan at
  60–65°. A 144° frame has 5.3 × the GSD of a 60° frame at the same distance (tan 72° / tan 30°) but covers a
  sphere with about a sixth of the frames. Wide frames for the coverage pass (sky, far content) and narrow ones for
  detail is the obvious split; whether Atlas keeps quality at 144° and how it prices it is open.
- (v2b) **Sky in returned depth** is undocumented (half-float EXR: above 65504 reads as infinity, NaN = no reliable
  geometry). The sky rule of §2.12 needs only colour, not depth; dome depth is never sent (Atlas rule).
- (v2b) **Selected set against growth** (D29): selection plans every view at once on the draft; generation can only
  reach a view whose frame is half known. On splats-1, 6 of 292 views (2 %) cannot be reached by the rule and 34
  stand where no earlier frame looked. Until S13 supplies bridges, unreachable views are not sent; if S13 grows from
  the frontier anyway, the selected set may only serve as its target list and stop test.
- (v2b) **Floaters near the viewer**: on splats-1 small components stop 20 % of the eye-point rays (§2.13); the
  surfaces behind them are not targets. S8 should cast hole rays once more with components ≤ 8 cells within a few
  metres of a viewpoint ignored and cover what that reveals.
- (v2b) **Upper sky from a level photo**: on the synthetic scenes every F6 view looking 29° or more up is unreachable
  (§3.1): the rig's 20 % row overlap is below the half-known rule. Until a pitch ladder exists (S13 bridges, or S8 rig
  rows at half overlap above the horizon) the sky above about 45° stays a hole in the generated world although the
  plan covers it. F3 stations (several directions per centre) also break "each view its own position" (207 views on
  canal-ride); S2 must give them small per-direction offsets as the F6 rig has.
- (v2b) **Draft renders as context**: if a finished draft world's renders may be sent as context, every view is
  "known" and order is free; we assume not (a view that sees little of what is generated invents its own world). One
  E1 request with and without draft context settles it.
- (v2b) **y-down import**: a World Labs PLY read without the turn puts the viewer zone under the ground and all
  numbers are wrong without any error (it happened here once). The import must assert the turn (the source camera at
  the origin must see free space ahead and ground below).
- (v2b) The 1 % hole bar, the 30° line-of-sight rule, the two-octave need, the 25 % / 0.5 m enclosed test and the 4-quadrant azimuth term are
  ours; E1 calibrates them. On synthetic proxies the sky is empty space; a World Labs world (splats-1) carries its sky
  as far splats, so there the dome counts as far surface.

## Sources
View planning: Smith, Moehrle, Goesele, Heidrich 2018 (https://download.hrz.tu-darmstadt.de/media/FB20/GCC/paper/Smith-2018-APP.pdf);
Koch, Körner, Fraundorfer 2019 (https://www.mdpi.com/2072-4292/11/13/1550/htm); Hepp et al. 2018 Plan3D
(arXiv 1705.09314); Roberts et al. 2017 (arXiv 1705.00703); Zhou et al. 2020 offsite planning (doi 10.1145/3414685.3417791);
Zhang et al. 2021 continuous aerial path planning (hanzhang.netlify.app/publication/siga21path; 33–54 % fewer images
than Smith, 69–81 % fewer than oblique photography on their scenes); Liu et al. 2022 (arXiv 2209.10174);
Nemhauser, Wolsey, Fisher 1978 (doi 10.1007/BF01588971); Minoux 1978 (doi 10.1007/BFb0006528); FisherRF
(arXiv 2311.17874); SplatFormer (arXiv 2411.06390).
Vendor capture guidance: Pix4D image acquisition (https://support.pix4d.com/hc/en-us/articles/115002471546) and plan
types (https://support.pix4d.com/hc/en-us/articles/202557459); Agisoft Metashape Pro 2.1 manual; RealityScan help
(rshelp.capturingreality.com, taking pictures, alignment settings); DJI Terra FAQ (https://enterprise.dji.com/dji-terra/faq);
DJI Zenmuse P1 FAQ (https://enterprise.dji.com/zenmuse-p1/faq); DJI Smart Oblique
(https://enterprise-insights.dji.com/blog/smart-oblique-capture); QGroundControl Structure Scan
(https://docs.qgroundcontrol.com/master/en/qgc-user-guide/plan_view/pattern_structure_scan_v2.html); PlayCanvas
(https://developer.playcanvas.com/user-manual/gaussian-splatting/creating/taking-photos/); KIRI Engine
(https://www.kiriengine.app/blog/how-to-capture-3d-gaussian-splats-kiri-engine); Jawset Postshot
(https://jawset.com/docs/d/Postshot+User+Guide/Capturing+Guidelines); Varjo Teleport
(https://teleport.varjo.com/help/en_US/scan-paths-).
Code: QGroundControl (https://github.com/mavlink/qgroundcontrol, `src/MissionManager/CameraCalc.cc`); COLMAP
(https://github.com/colmap/colmap: `src/colmap/mvs/patch_match.cc`, `src/colmap/mvs/fusion.h`, `incremental_mapper.h`
init 16° and filter 1.5°, `patch_match_options.h` 1° / 3°); apricot, submodlib, mav_active_3d_planning, Quad3DR,
FisherRF, drone-flightplan (licences in §2.11).
Atlas: https://docs.atlas.worldlabs.ai/ `build-a-scene.md`, `splat-best-practices.md`, `atlas-generate.md`,
`depth-guided-generation.md`, `how-to-use-atlas.md`, `api-reference/splats2-mesh.md`, `billing.md`;
github.com/worldlabsai/skills `atlas-splats/references/scene.md`; Marble https://docs.worldlabs.ai/ `pano-prompt.md`,
`expand.md`, `export/mesh.md`; the official Blender extension "Atlas" 0.1.4 (Apache-2.0) `cameras.py`
`validate_generation`, `frames.py` `context_frames`.
v2b holes and sky: Text2Room (arXiv 2303.11989); ViewCrafter (arXiv 2409.02048); CAT3D (arXiv 2405.10314);
LucidDreamer (arXiv 2311.13384); Isler, Sabzevari, Delmerico, Scaramuzza, ICRA 2016
(https://rpg.ifi.uzh.ch/docs/ICRA16_Isler.pdf); WonderJourney (arXiv 2312.03884); WonderWorld (arXiv 2406.09394);
Street Gaussians (arXiv 2401.01339); PVG (arXiv 2311.18561); Hierarchical 3DGS (arXiv 2406.12080,
github.com/graphdeco-inria/hierarchical-3d-gaussians `scene/gaussian_model.py`); Overbeck et al. 2018
(arXiv 1810.08860); PTGui FAQ (https://www.ptgui.com/faq) and gigapixel example
(https://ptgui.com/examples/creating_gigapixel_panoramas_with_a_robotic_panohead.html); Google Maps photo sphere
requirements (https://support.google.com/maps/answer/13808002); Greene 1986, "Environment Mapping and Other
Applications of World Projections", IEEE CG&A 6(11):21–29; Driscoll 2012
(https://www.rorydriscoll.com/2012/01/15/cubemap-texel-solid-angle/); Chvátal 1979, Math. Oper. Res. 4(3):233–235
(doi 10.1287/moor.4.3.233).
v2b proxy: 2DGS (arXiv 2403.17888, TSDF fusion of rendered depth with Open3D); Gaussian Opacity Fields
(arXiv 2404.10772); SuGaR (arXiv 2311.12775); GaussianShader (arXiv 2311.17977 §3.3: shortest axis is an ambiguous
normal); 3DGS (Kerbl et al. 2023, ACM TOG 42(4) §5.2, §7.3: floaters); Open3D (MIT,
https://www.open3d.org/docs/release/tutorial/pipelines/rgbd_integration.html).
v2b generation order (D29): github.com/worldlabsai/skills `atlas-splats/references/scene.md` §3 "Build the scene out"
(rounds, "a frame about half filled with known points is a good step", cameras in space shown as empty, each at its
own position); Yamauchi 1997, "A frontier-based approach for autonomous exploration", IEEE CIRA (the growth S13 builds);
`docs/decisions.md` D29; World Labs PLY exports are y-down (`docs/wip/known-issues.md`, main 7237065).
The maintainer's capture notes checked in §2.10 are not sources.
