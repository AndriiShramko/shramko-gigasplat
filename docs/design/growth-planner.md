# Growth planner: the scene grows out of the walked path ("mould in a 3D maze")

Lane S13, decision D29. Prototype: `scripts/proto/growth_proto.py` (offline, no World Labs calls). Pictures:
`work/growth/show/` (gitignored, free-tier outputs). Main case: the maintainer's maze walk (`work/web2`, 17 frames,
HFOV 68°, each step generated with all previous frames as context, no splats). Round 1 is planned exactly from his
frames; rounds 2+ are a **forecast** (§6). Second case: his first walk (`work/web`, 65 frames, HFOV 144°, 2M splats).
Everything labelled "ours" is a choice to be calibrated by the first real run.

## 0. The problem in one paragraph

The maintainer learned by hand that the order of generation decides whether a World Labs scene is coherent: a new
view that sees little of what is already generated invents a world of its own; turning a little and stepping a
little with overlap gives one scene. The withdrawn plan for his web walk chose 27 hole-filling views at once and
sent them as one request, so every view was placed on knowledge that did not yet exist. The growth planner instead
grows the scene in rounds from the walked path (the trunk), through openings and never through walls, nearest
first, each round placed from what the last round returned.

## 1. Rules taken from World Labs (read first)

Source: `worldlabs-skills/skills/atlas-splats/references/scene.md` §3 "Build the scene out" and `example.md`.

| # | Rule | Number in the source | How the planner uses it |
|---|------|----------------------|-------------------------|
| W1 | Work in rounds: place a few cameras, generate them as one request with depth, look, place the next few from what was revealed | example: rounds of 3, 3, 4 views; a room takes 3–4 rounds and 12–16 views; rounds took 18–30 s | round size default 4; candidates are recomputed from the fused result every round |
| W2 | A frame about half filled with known points is a good step; nearly full is wasted; a sliver tends to disagree | "about half"; the dropped view 6 saw 27 % known, the kept detail view saw 82 % | growth window k ∈ [0.35, 0.75]; detail (second-look) views up to 0.90; never below 0.30 |
| W3 | Cameras stand in space the frames show as empty, never inside objects, behind walls or outside what was seen | — | camera voxel and a clearance ball must be known-free and reachable from the trunk through free space |
| W4 | Each camera has its own position; turning in place adds little; a request whose cameras share one position returns no depth | — | min step from every existing camera; ≥ 2 centres per request |
| W5 | Drop a view that disagrees with the others; dropping is cheapest when it arrives | view 6 dropped, round 3 regenerated without it | agreement gate after every round (§3.6) |
| W6 | Built = blocked out with no gaps: opposite sides, a view back toward the start, every wall, corner and floor in ≥ 1 view | — | stop rule: no frontier left inside reach |
| W7 | Context: with ≤ 11 context frames and ≤ 32 targets depth comes back in the same step; pass the frames nearest the new cameras | 11 / 32; the hard cap is 128 views per request (Blender extension `validate_generation`) | context = overlapping frames, cap 11 (depth needed every round) |
| W8 | Surfaces seen by one view at close range reconstruct poorly; places seen only from far away are a backdrop, not somewhere to walk | example: the hall seen by 4 views from the room is "soft" | detail falls off with distance from the trunk (§4) |

Measured on the web app (lane S12/web-import): HFOV 144° for 62 of 64 steps, one target per request with 16–63
context frames, one refined reconstruction of 2,000,000 splats at the end.

## 2. Related methods (what we take, with sources)

- **Frontier exploration** (Yamauchi 1997, "A frontier-based approach for autonomous exploration", CIRA,
  doi:10.1109/CIRA.1997.613851): an occupancy grid with free / occupied / unknown cells; a frontier is free space next
  to unknown; the robot goes to the nearest reachable frontier by a grid search. We take the frontier definition and
  nearest-first by geodesic distance.
- **3D frontier selection for fast MAVs** (Cieslewski, Kaufmann, Scaramuzza 2017, IROS,
  doi:10.1109/IROS.2017.8206030): prefer frontiers that need no sharp change of direction. We take it as a
  tie-break: candidates looking roughly along the trunk's direction at their parent win ties.
- **Receding-horizon next-best-view** (Bircher et al. 2016, ICRA, doi:10.1109/ICRA.2016.7487281, code
  github.com/ethz-asl/nbvplanner): sample candidate poses in known free space, score each by the unknown volume it
  would see (ray cast with occlusion), execute only the first step, replan. We take the sampling, the gain by ray
  casting and "replan after every round".
- **Occupancy update** (OctoMap, Hornung et al. 2013, Autonomous Robots, octomap.github.io, BSD): log-odds per voxel,
  hit p = 0.7, miss p = 0.4, clamping 0.12 / 0.97, occupied above 0.5; each voxel updated once per scan, hits win.
  We use the same rule, weighted by World Labs' depth confidence.
- **Generative scenes grown with overlap**: Text2Room (Höllein et al. 2023, ICCV, arXiv:2303.11989) builds along a
  generation trajectory first, then adds completion views chosen to see the most unobserved area; LucidDreamer
  (Chung et al. 2023, arXiv:2311.13384) renders the current point cloud into each next camera, inpaints only the
  missing part, lifts it with depth aligned to the known part; WonderJourney (Yu et al. 2024, CVPR,
  arXiv:2312.03884) outpaints scene after scene from the previous one with depth and rejects inconsistent ones with
  a checker. All three keep each new view anchored in what is already known, which is W2 in other words. We take
  "trunk first, completion views after" (Text2Room) and "render the known cloud into the candidate first"
  (LucidDreamer) as the known-fraction test.
- **Ready implementations checked.** OctoMap (BSD, C++, Python bindings built from source) is a sparse octree for
  maps far larger than ours; Open3D `VoxelBlockGrid` (MIT) integrates a TSDF inside a truncation band around
  surfaces, so free space far from a surface stays "unseen" and cannot carry the free / unknown split a frontier
  needs. Neither is installed in the project venv (nor is scipy). The planning grid of one walk is a few million
  voxels, so a dense numpy grid with OctoMap's update rule is enough; the production version can swap in OctoMap if a
  scene outgrows memory.

## 3. Algorithm

### 3.1 Space model
- Dense voxel grid over the trunk's bounding box plus the widest reach, voxel size `vox` = max(0.25, D / 30) m, where
  D is the median frame depth (maze walk D = 21.1 m, vox 0.7 m, 3.8 M voxels; web walk D = 29.4 m, vox 1.0 m). All
  lengths below scale with D, so one set of defaults serves a 5 m maze step and a 12 m city step.
- Per frame (depth at a stride, confidence ≥ 0.3): the end voxel of each ray is a hit, every voxel the ray passes
  before it is a miss; OctoMap log-odds, each voxel once per frame, update × confidence.
- A ray whose end lies outside the grid, or a pixel World Labs marks as far, is **far**: misses up to the grid
  edge, and its direction is marked in a **sky map** (2° bins of azimuth × elevation). Far content is at infinity, so
  direction alone says whether it was seen.
- State: **unknown** (never updated), **free** (log-odds < 0), **occupied** (> 0).

### 3.2 Trunks, roots and reach
- Every walked path is a **trunk**; its frames are the roots. A breadth-first wave from all trunk camera voxels
  through free voxels gives each free voxel its geodesic distance `g` and its source frame (walls and unknown space
  block the wave, so growth goes through openings only).
- **Reach** is anisotropic: horizontal geodesic `g ≤ reach_side`, height relative to the source frame's camera
  `−reach_down ≤ Δz ≤ reach_up`, and a separate count of **sky views** (pitch > 30°), because the sky is a dome at
  infinity, not a place to walk to.
- **Frontier**: free voxels inside reach with an unknown 6-neighbour.
- **Several paths in one scene.** A second path is started from the existing frame set: its first step is a view
  placed in known-free space with the frames nearest it as context (or a second photo posed together with the
  existing frames), so it is a new trunk of the same scene. Its wave joins the same breadth-first growth, and fronts
  of the two trunks that meet are generated in one request (§3.4). Two independently generated scenes cannot simply be
  joined: each is anchored to its own input camera and its own monocular scale, the space between them was invented
  twice and differently, and with no shared frames there are no correspondences to register them; aligned by hand,
  the overlap shows two versions of the same place (the example's dropped view 6, at scene scale).

### 3.3 Candidate views
- Sample frontier voxels nearest first (lowest `g`); for each, stand back along the frontier normal (from free to
  unknown) by `0.25 D` and `0.5 D` (D = median trunk depth), look along the normal (pitch clipped to −60°…+30°),
  plus yaw ± HFOV/2, plus pitch +45° while sky views remain. One seed per cell of `min_step`, at most 160 seeds.
- Valid when the camera voxel is reachable, inside reach, with a clearance ball of `clearance` m all known-free
  (W3), at least `min_step(g)` from every existing camera (W4).
- Render the known map into the candidate (32 × 18 rays, ray cast with occlusion): a ray ending on an occupied voxel
  or in a seen sky direction is **known**; a ray entering unknown space is **new**. `k` = known share; **gain** =
  share of new rays whose first unknown voxel lies inside reach, minus voxels already claimed by views picked this
  round.
- Keep candidates with `k` in the window (W2) and gain ≥ `min_gain`.
- **Openings** (reported per round): connected pieces (6-neighbour, ≥ 8 voxels) of the frontier, i.e. the places where
  the known space still opens into unknown space within reach.

### 3.4 Round
- Pick up to `round_size` views (default 4, W1): lowest distance band first (band = reach_side / 3, so the mould grows
  outward evenly from every trunk frame and neighbouring branches meet), highest gain in the band, ties by
  Cieslewski's direction rule.
- Why a few: every view must be placed on what the previous round revealed (receding horizon, W1/Bircher); a large
  round places views on stale knowledge, so they come back with `k` far from the planned value, overlap or disagree,
  and a bad view costs a whole round to undo.
- **Requests.** Views that would reveal the same unknown voxels go into the same request (they are invented together,
  consistently). Groups that share nothing and lie more than `2 D` apart may be separate requests, each with its own
  context; otherwise one request per round.
- **Context**: accepted frames whose frustum contains the targets' known points, ranked by shared points, cap 11 (W7);
  up to 128 − targets if depth is taken in a separate step.

### 3.5 After a round (real run; simulated in the prototype)
- Fuse the returned depth (§3.1), mark sky directions.
- **Agreement gate** (v2 §2.7, COLMAP fusion test): a pixel agrees when |z − z_known| ≤ max(0.01 z, 2 vox); the view is
  kept when ≥ 50 % of its known pixels agree, else dropped and its frontier re-queued with half the stand-back (W5).
- Recompute the wave, frontier and candidates. **Stop** when no valid candidate is left inside reach, or the budget
  is reached, or `max_rounds`.

### 3.6 Cost (project model, `docs/build-spec.md` §6, printed "≥")
Per request ≥ 40 × (targets + context) credits (U2/U4 unknown-price rule), plus one refined reconstruction 5,000 per
≤ 512 frames. The low end prices context at 0 (U4 is doubtful, budget-and-fov §1.5). Measured: nothing on price; the
web app's request shapes (1 target, 16–63 context) are measured.

## 4. Settings (relative to D, the median frame depth of the walk; units)

| Setting | Default | tight / normal / wide | Maze walk (D 21.1 m) | Unit | Source |
|---------|---------|------------------------|----------------------|------|--------|
| reach_side (geodesic, horizontal) | 1.0 D | 0.5 D / 1.0 D / 2.0 D | 11 / 21 / 42 | m | maintainer: far more sideways than up; ours |
| reach_up = reach_down | side / 3 | same | 3.7 / 7 / 14 | m | ours |
| sky_views (pitch > 30°) | 2 | 0 / 2 / 4 | — | views | ours |
| round_size | 4 | 4 | — | views | W1 (3, 3, 4) |
| known window k (growth) | 0.35–0.85 | same | — | share | W2 lower bound ("about half", 27 % failed); upper bound from his own steps, measured k p10/50/90 = 0.70 / 0.90 / 0.99 (maze), 0.69 / 0.87 / 0.98 (web) |
| min_gain | 0.10 | same | — | share of rays | ours |
| min_step at the trunk | D / 7 | same | 3.0 | m | W4; his maze steps 2.5–7.1 m |
| detail by distance | min_step × (1 + g / (reach_side/2)) | same | — | — | W8 |
| clearance | 2 vox | same | 1.4 | m | W3 |
| stand-back | 0.25 D, 0.5 D | same | 5.3, 10.6 | m | ours |
| HFOV | as walked | same | 68 | ° | his frames (maze 68, web 144) |
| context cap | 11 | same | — | frames | W7 |
| vox | max(0.25, D/30) | same | 0.7 | m | §3.1 |
| budget | none in the prototype | — | — | credits | §3.6 |

## 5. Walk mode (D28)

The maintainer grows the trunk by hand, one view per click, as in the web app. After each click the planner shows
the frontier and the reach envelope in the viewport. A **Grow** button runs rounds automatically inside the reach
and budget settings and stops at the stop rule, showing each round's cameras coloured by round, so he can stop,
drop a view or walk further. He can start another path at any time from a known-free spot; it joins the same frame
set (§3.2).

## 6. Exact round 1, then a forecast (what it can and cannot tell)

**Round 1 is exact**: occupancy, frontier, openings, candidates and their known share come only from his frames
(depth with confidence ≥ 0.3). What a round returns is not known until World Labs generates it, so rounds 2+ need an
assumption about the unseen world:
- **Maze walk (forecast)**: unknown space beyond the frontier is assumed open up to the reach limits and blocked where
  his frames show walls; a ray of a planned view runs until an occupied voxel or the edge of the reach envelope (a
  Euclidean box: horizontal distance ≤ reach_side from the nearest trunk frame, height within up/down), and that end
  is fused as a surface (a backdrop at the reach limit). No agreement gate (nothing to compare with).
- **Web walk (stand-in)**: a hybrid world: his frames' fused surfaces where they looked, splat voxels (opacity ≥ 0.5)
  where no frame looked, and a floor at the bottom of the splats. Splats alone failed the check against his own depths
  (median own / splat distance 1.29, 29 % within 20 %: splat centres float in front of the surfaces), hence the hybrid.

The forecast tells how the frontier, reach, round rule and grouping behave on his real geometry, how many rounds and
views each reach preset needs, the order of sending, and the cost range. It cannot tell: what the model invents
behind the frontier (open space keeps the frontier wide, so more walls mean fewer growth views, while more corners
and occluders mean more detail views: the forecast count is no bound either way); whether a view will agree (the gate is
untested); how a 27 % view really fails; real prices.

## 7. Prototype results (21.12.2026, `work/growth/<case>/growth.json`)

**Maze walk (web2, main case).** 17 frames, D = 21.1 m, grid 206 × 229 × 80 at 0.7 m; after his frames: 400 k free,
24 k occupied voxels. His own steps saw k = 0.70 / 0.90 / 0.99 (p10/50/90) already known: he steps much more
conservatively than "about half". Holes = share of 600 directions from each of his 17 positions that end in unknown
space (not a surface, not a seen far direction); "in reach" = those whose unknown lies inside the preset's reach.

| Preset (side / up=down) | Rounds | Views (per round) | Requests | Holes all | In reach | Sky / horizon / ground | Cost ≥ (credits) |
|---|---|---|---|---|---|---|---|
| tight (11 / 3.7 m) | 1 | 4 | 1 | 45 → 41 % | 17 → 15 % | 66→63 / 41→36 / 42→40 % | 5,160–5,600 |
| normal (21 / 7 m) | 13 | 40 (4+4+4+4+3+3+2+1+4+4+3+2+2) | 19 | 45 → 16 % | 28 → 6 % | 66→31 / 41→14 / 42→9 % | 6,600–14,520 |
| wide (42 / 14 m) | 28 | 109 (4 per round, last 2) | 37 | 45 → 5 % | 35 → 3 % | 66→7 / 41→6 / 42→2 % | 9,360–25,520 |

- Round 1 (exact) picks 4 views with k 0.36–0.68 in one request (4 targets + 10–11 context) in every preset.
- All presets stop on "no valid candidate inside reach". Tight stops after round 1: the remaining in-reach holes are
  closer than `min_step` to an existing camera. No view was dropped (the forecast has no agreement gate).
- Openings (frontier pieces ≥ 8 voxels) before → after: 38 → 41 / 208 → 199 / 473 → 454. The maze is fragmented
  into many small pockets, and the forecast first opens space (frontier voxels normal 12 k → peak 18 k → 13 k, wide
  60 k → peak 144 k → 33 k), so the count of openings is a poor progress measure; holes in reach are the useful one.
- Cost = 40 × (targets + context) per request, low end context-free, plus 5,000 for one refined reconstruction.

**Web walk (stand-in, second case).** 65 frames, D = 29.4 m, 11.1 M voxels at 0.98 m. His steps k = 0.66 / 0.87 / 0.99.
Tight (15 m): nothing to grow (in-reach holes 0.03 %, his walk already covers it). Normal (29 / 9.7 m): 3 rounds,
9 views (4+4+1), 3 requests, holes 17 → 13 % (sky 45 → 35 %, ground 39 % unchanged: the chasms lie below the
9.7 m downward reach), ≥ 5,360–6,680 credits. Wide (59 / 19.7 m): 6 rounds, 22 views (4+4+4+4+4+2), 11 requests, holes 17 → 10 % (sky
45 → 26 %, ground 39 → 31 %), in reach 3 → 1 %, ≥ 5,880–10,720 credits (9 min run). No view was dropped by the
agreement gate on the hybrid stand-in (it agrees with his frames where they looked, by construction).
