# Lane S13: growth planner ("mould in a 3D maze")

Decision D29 (`docs/decisions.md` on main). Base: branch `web-import` at 1a8da3c. Branch: `growth-planner`.

## Why

The maintainer generated a 65-frame walk in the World Labs web app and learned by hand that the order of
generation decides whether the scene is coherent. His words (Russian, summary): a new view that sees little of
what is already generated invents its own world; a forward view and then a backward view give two unrelated
scenes; turning a little and stepping a little each time, with overlap, gives a correct scene. He pictures it as
mould growing through a 3D maze from his walked path: from every frame, branches grow outward through openings,
never through walls; branches of frame 1 and frame 2 meet and close into one scene; how far it grows from the
path must be a setting (much further sideways than up into the ceiling or sky). Several walked paths in one scene
must merge into one world.

Our last plan for the web walk broke this: it chose 27 hole-filling views at once and sent them as one request.
That plan is withdrawn.

World Labs' own method says the same, read it first:
`C:\dev\ext\worldlabs-skills\skills\atlas-splats\references\scene.md` ("Build the scene out") and
`references\example.md`. Key rules there: rounds of a few views, each placed from what the last round revealed;
a new frame about half filled with known points is a good step, nearly full is wasted, a sliver of known points
tends to disagree; cameras stand in space the frames show as empty (never inside objects or behind walls);
each view has its own position (turning in place adds little; a request whose cameras share one position cannot
return depth); drop a view that disagrees with the others; built = blocked out with no gaps.
Robotics has the same algorithm: frontier-based exploration (Yamauchi 1997), 3D frontier selection for MAVs
(Cieslewski et al. 2017), receding-horizon next-best-view (Bircher et al. 2016). Generative scene work that grows
views with overlap: Text2Room (Höllein 2023, generation trajectory then completion), WonderJourney, LucidDreamer.
Take methods and numbers from these with links; check whether a ready open implementation of the occupancy and
frontier part exists (e.g. Open3D VoxelBlockGrid, OctoMap bindings) before writing your own.

## Goal

A design and a working offline prototype of the growth planner, tested on the maintainer's real web walk, so the
lead can show him in pictures how the scene would grow round by round, with which settings, and at what cost.
No paid World Labs calls. No GUI Blender.

## Inputs

- The web walk, read-only: `C:\dev\gigasplat-wt\web-import\work\web\` (65 frames 000–064 with jpg, exr depth,
  png confidence, poses in the downloaded operation JSONs; 2M splats .spz). Loader code: `scripts/web_import/`.
  Poses are camera-to-world, "rub", Y-up. Frame 000 is his photo, 001–064 his steps in generation order.
- The step rules already in `docs/design/view-planning-v2.md` (on branch view-planning-v2) and the budget method
  in `docs/design/budget-and-fov.md` (branch view-planning-budget): reuse, do not redo.
- Atlas limits: context plus targets at most 128 per request; frames 1280×720; the web app used HFOV 144° for 62
  of 64 steps and 1 target per request with 16–63 context frames.

## What to build

1. `docs/design/growth-planner.md`: the algorithm and its settings, with sources.
   - Space model: occupancy voxels (free / occupied / unknown) fused from frame depths, confidence-weighted,
     decimated to fit memory; free space along each ray up to the surface.
   - Frontier: free voxels next to unknown, reachable from the trunk through free space (geodesic distance, so
     walls block growth).
   - Trunks and roots: every walked path is a trunk; growth starts from all trunk frames, nearest-first
     (breadth-first by geodesic distance), so branches from neighbouring frames meet. Several paths in one scene
     are branches of one frame set; say how a second path is started and merged, and why two independently
     generated scenes cannot simply be joined.
   - Candidate view: position in free space with clearance, its own position (min step from every existing camera),
     looking toward unknown, known fraction of the frame in a window around one half (set the window from the
     World Labs example numbers), anisotropic reach (sideways, up, down, sky separately).
   - Round: a few views per request (state why and how many), chosen so they do not invent the same unknown
     region from different sides unless they are in the same request; context = frames whose frustums overlap the
     targets, up to the 128 limit.
   - After each round (real run): fuse returned depth, check agreement against the known points (drop or redo a
     disagreeing view, with the threshold), recompute frontier. Stop when no frontier inside reach, or budget.
   - Settings table with defaults and units: reach sideways, up, down, sky views, round size, known-fraction
     window, min step, clearance, FOV per tier, budget in credits, detail by distance from the trunk.
   - How walk mode (D28) uses it: the maintainer grows the trunk by hand one view per click; a "Grow" button runs
     rounds automatically within the settings; he can add another path at any time.
2. `scripts/proto/growth_proto.py`: offline simulation on the web walk. Since unseen space has no real answer
   before generation, simulate growth against the 2M splats as a stand-in world (ray-cast or render depth from
   them for each simulated view), and say what that stand-in cannot tell.
   Output: the planned rounds (views per round, pose, parent frames, known fraction, context size), holes per round
   (sky, horizon, ground, within reach), total views and the cost range per reach setting (at least three reach
   presets: tight, normal, wide). Use the project's "≥" cost model and say which numbers are measured.
3. Pictures (PIL, no Blender, Russian captions), in `work\growth\show\`:
   - a top map: the trunk (his walk) as a thick line, then each round's new cameras as dots with a short arrow,
     coloured by round number (a legend with the round colours), thin lines from each new camera to its parent;
   - the same in a side view;
   - for 3 sample views: what the camera sees of the known points (the "about half known" check) next to the
     splat render from that pose;
   - a holes-per-round chart.
   Cameras as dot plus arrow only, no frustums.

## Memory rules (16 GB laptop, about 3 GB free)

Run heavy Python under the memory guard (`gigasplat/memguard.py`, now on main; the branch already has it). Check
free RAM before each heavy step and stop below 2 GB. Decimate: voxel size so the grid fits in 1 GB; a splat
subsample (e.g. 500k) for ray casting; process frames in chunks. Never open `work/web/web.blend`.

## Done means

Design doc, prototype and pictures committed and pushed on `growth-planner`; this Status filled; a reply of at
most 12 lines: rounds and views per reach preset, holes before and after, cost range, the 3 most important
settings with defaults, PNG paths, what the stand-in world cannot tell.

## Status

- [x] Read World Labs scene.md and example.md; list rules with numbers (design doc §1, W1–W8)
- [x] Design doc (algorithm, settings, sources; §7 results filled after the prototype)
- [x] Occupancy and frontier: maze walk web2 (main case, coordinator 21.12) and web walk; k of his own steps measured
- [x] Growth simulation, three reach presets (web2 forecast: tight 1/4, normal 13/40, wide 28/109 rounds/views; web stand-in: tight 0, normal 3/9, wide 6/22)
- [x] Pictures: `work/growth/show/w2_*` (maps, strip, GIF, views, holes) and `w1_*`
- [x] Cost notes

## Cost notes

- S13 (21.12.2026): about a third of the turns went into re-writing the prototype after the switch to the maze walk and one rejected Write (read-before-write); plan case-generic code (settings relative to depth, forecast vs stand-in) from the start. Runs: web2 world 11 s, grow 23 min (wide alone 20 min, about 1 min per round), pictures 4 s, peak 0.9 GB under memguard; no API calls.
