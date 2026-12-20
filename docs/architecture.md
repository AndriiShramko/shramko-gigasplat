# Shramko Gigasplat — architecture

Status: design v0.1 (2026-12-20). Numbers that depend on the World Labs API live in
`docs/research/worldlabs_api_facts.json` (verified, dated); this file never hard-codes them.

## 1. The problem in one paragraph

A world model such as World Labs turns one image into a 3D Gaussian Splatting (3DGS) world, but one
generation spends its splat budget (about 2M) evenly over the whole scene. A 300 m canal hall at 2M splats
cannot show a readable inscription on one boat. Detail is a budget: to get it where people look, we must
(1) decide where detail is needed, (2) create images that show those places up close and agree with each
other and with the rest of the world, (3) reconstruct them into dense local splats in one shared coordinate
frame, (4) merge everything into one master and stream it with level of detail (LOD).

## 2. What we do not do

- We do not generate each close-up with an independent 2D image model and then train 3DGS on it.
  Independent generations disagree (different seeds, different details), and the trained scene turns to mush.
  Consistency must come from a model that generates many posed views jointly (World Labs today, open
  weights later), conditioned on poses, depth and context frames.
- We do not write a world model, a trainer or a renderer. We orchestrate existing ones behind adapters.

## 3. Detail is a number: target GSD

Detail is specified as target ground sampling distance (GSD): millimetres of surface per image pixel.

| Wish | Target GSD |
|---|---|
| Read 2 cm letters on a boat (≈10 px per letter) | 2 mm |
| See carving, brick joints, cloth folds | 5 mm |
| Recognise a statue face from 5 m | 1 cm |
| Street readable as a street, signs not readable | 5 cm |
| City block from a drone at 100 m | 10–20 cm |

For a pinhole view of width `W` px and horizontal field of view `θ`, a surface at distance `d` gets
`GSD = 2·d·tan(θ/2) / W`. So a target GSD fixes the camera distance `d = GSD·W / (2·tan(θ/2))`.
Splat density follows image density: about `k / GSD²` splats per m² of visible surface (`k` measured per
reconstruction backend, start with 0.25). This gives a splat and cost estimate before any paid call.

## 4. Detail field

A scalar field `G(x)` = target GSD at every surface point `x`, built from primitives and combined with `min`:

- **Base**: uniform GSD everywhere (drone / overview).
- **Focus point**: centre, full-detail radius, falloff (`linear-log`, `smoothstep`, `step-tiers`), outer GSD.
- **Path / corridor**: polyline or spline, half-width (can differ left and right), falloff along the normal,
  optional tiers along the path (for example: 0–200 m sharp, then weaker in one direction, weaker still in the
  other).
- **Volume**: box or sphere with a fixed GSD.
- **Viewer zone rule** (the default for VR): the viewer stays inside a zone (point, path at eye height,
  boat path above water, drone volume). The eye cannot resolve more than the display does, so
  `G(x) = clamp(dist(x, zone) · α, G_min, G_max)`, with `α` the display angular resolution in radians per pixel
  (headset or monitor preset). Detail falls off with distance automatically.

Every primitive has a weight and a name; the field is serialised in `scene.yaml` and can be drawn in Blender
or the web viewer as a heat map.

## 5. Detail pyramid (the core algorithm)

Levels `L0…Ln` halve the GSD: `L0` is the draft world (one generation), `L1` ≈ 2× finer, and so on until the
finest target in the field. A region enters level `Li` only if its target GSD is finer than what `L(i-1)`
achieved. For each level:

1. **Proxy geometry** from the previous level: splat centres → occupancy voxels → surface samples with
   normals (pure Python); optional mesh for depth rendering.
2. **Camera planning**: for every surface sample that needs this level, candidate cameras at distance
   `d(G)` along the normal and at ±20–35° side angles (parallax for geometry), preferring positions inside
   or near the viewer zone (view-dependent appearance as people will see it). Reject cameras inside
   geometry, under water planes, or clipping. Greedy set cover over (sample, angle-bin) pairs until each
   sample is seen by ≥ `min_views` cameras with ≥ `overlap` between neighbours.
3. **Batching**: cameras grouped spatially into requests that respect the API slot limit; every batch carries
   context frames (the input image, renders of the previous level near the batch, and already generated
   neighbour views) so neighbouring batches agree.
4. **Guided generation**: per target view, depth (and optionally a low-resolution RGB render) of the previous
   level + scene prompt + fixed seed. Variants to compare in the prototype: depth-only, depth+RGB,
   depth+RGB+neighbour context.
5. **Reconstruction per chunk** via an adapter (cloud posed-images-to-splats, or a local trainer on the
   owner's GPU) using the exact known poses, in the shared coordinate frame.
6. **Hand-over**: the new chunk replaces the coarser splats inside its region (with a feather margin).

Restyle of an existing scan is the same loop with `mode: restyle`: the scan is `L0`, the style prompt drives
generation, RGB of the scan is withheld so the model does not copy the old finish.

## 6. Chunks and merge

- Chunks come from an octree over surface samples weighted by target splat count; target splats per chunk =
  backend capacity (cloud reconstruction cap, or VRAM of the local GPU).
- Ownership: each splat belongs to the chunk whose core cell contains its centre; overlap margins are
  trimmed or opacity-feathered; coarser levels are kept only where no finer chunk owns the space.
- QA per chunk: holdout views (PSNR, SSIM, LPIPS), seam check across chunk borders, achieved splat density
  vs target, sharpness inside focus regions.

## 7. Formats

- **Master (RAW)**: tiled PLY in the standard INRIA 3DGS layout (one file per chunk, any SH degree the
  backend produced) + `manifest.json` (tile bounds, transform, level, splat count, source job, licence).
  Tiling keeps 500M-splat scenes workable: one 100 GB PLY is not.
- **Derived**: SPZ (compact exchange), streamed SOG with LOD (PlayCanvas `splat-transform`), RAD with LOD
  (Spark `build-lod`), glTF `KHR_gaussian_splatting` when the extension is stable. Converters are adapters.

## 8. Money safety

- `plan` and `estimate` are free and run before every paid step; they print views, batches, chunks,
  expected splats, credits and euros, per level.
- Every paid call goes through the job journal (append-only JSONL): idempotency key → task id → status →
  credits. A restart polls existing tasks; it never resubmits a submitted call.
- Hard budget cap per job and per run; the run stops before a call that would cross it.
- Tests never touch the network: mock API + recorded fixtures. Live smoke tests run only with an explicit
  flag and a tiny budget.
- API keys live outside the repository, as named profiles; one job is bound to one profile because uploaded
  assets and worlds belong to one account.

## 9. Components

```
gigasplat/
  cli.py            init · plan · estimate · draft · refine · recon · merge · export · status · profiles
  mcp_server.py     thin MCP wrapper over the same functions
  detail/           field primitives, falloff, viewer-zone rule, presets/*.yaml
  geometry/         PLY streaming IO, occupancy, surface samples, proxy mesh
  plan/             GSD maths, candidate cameras, set cover, batching, chunking, estimate
  api/              World Labs client (upload, submit, poll, download), mock server, fixtures
  jobs/             journal, idempotency, budget guard, resume
  blender/          scripts run inside Blender: import proxy, place cameras, render depth EXR, export poses
  recon/            cloud adapter, local trainer adapter
  merge/            ownership, feather, tiled master writer, manifest
  export/           SPZ, SOG, RAD, glTF adapters
  qa/               metrics and reports
examples/egypt-canal/  scene.yaml with three presets: hero boat, canal ride, drone
```
