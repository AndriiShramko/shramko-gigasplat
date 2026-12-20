# View planning v2: cameras from published capture methods and pair reconstructability

Status: **design, not implemented** (2026-12-20, revised the same day as **v2b: no holes**, §2.12–2.14). Replaces
spec §4.4 (candidates and cover), the L0 rig of spec §2 step 3 and the batch order of spec §2 "Strategies" once
accepted as decision D27. Numbers in §1 and §3 come from the prototypes `scripts/proto/vp2_proto.py` and
`scripts/proto/vp2b_proto.py` run on the three synthetic Egypt scenes and on the maintainer's World Labs world
`splats-1.ply` (2 M splats, §3.1); the prototypes are for estimates only and are not the planner. No World Labs call
was made.

v2b why: the maintainer looked at the v2 cameras in Blender: «Ты сделал камеры, направил только на стены, на пол, а на
потолок, на небо вообще ничего нету… Если на объекты ни на какие ничего не направлено, они не сняты, то там будет
просто дырка. Зачем нам дырки?» Measured, he is right: from the viewing positions 41–?? % of the view sphere (all of
the sky and what the input photo does not show) was covered by no planned view (§3.1). v2b makes "every direction a
viewer can see is covered" a hard constraint (§2.12), adds azimuth diversity along walls (§2.5), makes the L0 rig
check its own rules (§2.8) and decides how the draft world serves as proxy (§2.13).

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
  when it lies in an accepted frame's frustum and that frame saw sky there; for a finished draft world (`l0.source:
  ply`) everything is known, because context frames render from the draft at any pose.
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
6. **L0 rig**: every round-1 target has its own centre (pairwise ≥ D/20 apart, none at c0), shift ≤ D/3 + 1e−6,
   turn ≤ hfov/2 + 1e−6, `k ≥ 0.5` against the input depth; no request has a single centre.
7. **Ordering**: in every request the seed has `k ≥ 0.5` against frames accepted before it; requests with seed
   `k < 0.8` hold ≤ 12 targets; consecutive targets obey the step rule or are separated by an in-between; the context
   of a hand-built fixture equals the COLMAP rule's top 10 (shared samples, triangulation angle ≥ 1°).
8. **Negative controls** (`scripts/make_mutants.py`): a mutant that collapses F1 to the normal direction fails test 3;
   one that drops the pair term (Q only) fails test 2; one that orders by Morton code fails test 7.
9. **Cost guard**: planning time ≤ 3 × the current planner per scene (now 19.9 / 38.4 / 40.3 s; the prototype's
   selection alone takes 64 / 250 / 261 s), memory ≤ 4 GB.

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
`depth-guided-generation.md`, `how-to-use-atlas.md`; github.com/worldlabsai/skills `atlas-splats/references/scene.md`.
The maintainer's capture notes checked in §2.10 are not sources.
