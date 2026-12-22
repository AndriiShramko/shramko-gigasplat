# Z13: ladder to far and high cameras (lead decision, 22.12.2026)

## Source
The owner's idea (22.12.2026, kept verbatim in the vault brief): grow step by step, like slime mould, up to a far or high camera that sees the whole scene from 4 sides. One example is a ring 20–30 m above the mexica bridge. Then delete the intermediate views. One red-team pass checked it against the local World Labs docs and published methods. The lead's draft was corrected where the critic showed it was wrong.

## Evidence
- **Growing step by step is a documented Atlas workflow.** "add useful returned RGBD views to your context… Repeat" (how-to-use-atlas.md:95). Generated RGBD views are valid context (atlas-generate.md:104–107).
- **Step limit from one image:** turn about half the FOV, *or* move about ⅓ of the typical depth (build-a-scene.md:72–73). That is one or the other, not both.
- **A ladder makes invention consistent, not smaller.** Seeds "diverge where they do not" observe (Atlas paper). What no view saw is invented either way.
- **No doc gives the generation order inside a 12-view request.** The hierarchical keyframe rollout is described for sequences beyond the 128-frame window. The docs say: "Generate the views in one request" (build-a-scene.md:69). Errors "can carry into later requests" (how-to-use-atlas.md:164).
- **Fusion cost does not depend on the view count:** a refined splat costs a flat 5,000 credits for 2–512 frames, a draft 500 credits for 2–32 (posed-images-to-splats.md:19, 38–39). Deleting a generated view saves nothing at generation (it is already paid) and nothing at fusion.
- **Published methods keep the generated views and filter by quality, not by role:**
  - CAT3D (arXiv 2405.10314): anchors first, reconstruct from observed and generated views;
  - SEVA (2503.14489): anchors first, then fill in chunks with a memory of earlier anchors;
  - ViewCrafter (2409.02048): plan, generate, update the point cloud, 3DGS on all generated views;
  - LucidDreamer (2311.13384) and Text2Room (2303.11989): fuse every step and filter bad geometry;
  - WonderJourney (2312.03884): a check regenerates a bad step before moving on;
  - Skyfall-GS (2510.15869): steps the camera height down from satellite level and keeps those views as training data.

## Decision
1. **Goal-driven growth.**
   - Goal cameras are chosen first for coverage, for example a ring at heights taken from the viewer zone.
   - The planner then grows chains to each goal. Every step is within the one-image limit: turn ≤ ½ FOV or move ≤ ⅓ of the typical depth.
   - Chains are ranked by needed coverage per paid view, not by length. The planner counts the steps. The critic expects about 8–15 views for a 4-side ring over mexica.
2. **Requests are chained only as a check gate.**
   - A rung request is checked before its views become context: a view that disagrees with the others is dropped or regenerated (WonderJourney style).
   - All cameras of one goal ring go together in one final request, so Atlas decides the unseen far side once for the ring.
3. **No deletion by role.**
   - After generation every view, rung or not, goes through the same disagreement check.
   - A view that adds less than X % unique coverage at the needed vppd becomes context only. X is set from the T2 results.
4. **The height ring is a viewer-zone setting.**
   - It is on when the viewer flies. On mexica, the owner's own flight sits at p50 12 m and p90 48 m above the surface, so rungs at 10–15 m are viewer views there, not scaffolding.
   - It is off for a walking viewer, because a camera 30 m up gives a standing viewer little detail (vppd law).
5. **Test before building it into the default** (paid, needs the owner's yes, after T2): on mexica, the same 3 rungs and 4 ring cameras generated three ways.
   - **A:** one request ordered near to far, plus 2 held-out targets at his 12 m walk cameras (9 views).
   - **B:** chained requests of 1 + 1 + 1 + 4 (7 views).
   - **C:** the ring alone from the photo (4 views).

   Score:
   - the depth reprojection error of each ring view against the photo and against its ring neighbours;
   - from A, two draft splats, with and without the rungs, rendered at the held-out cameras (LPIPS, holes, floaters).

   Fix the pass margins before the run. The cost is 20 views × 40 + 2 drafts × 500 = 1,800 credits.

   Reading:
   - A as good as B means the check gate is not needed;
   - C as good as A means the ladder is not needed;
   - "without rungs" no worse means deleting is harmless but saves nothing.

### Z13a (lead, 22.12.2026): the decision widened
- **Goals**: after the wave, each cluster of empty zone cells larger than b_eff^2; optional viewer-zone ring
  (`goal_ring`, off by default) of 4-8 stations at height h around the scene centre, looking inward and down.
- **Chains**: from the nearest station, the shortest path to each goal through cells earlier generations showed
  empty (free-space grid, A* / Dijkstra, never through walls; may rise through air when the zone allows height).
  Rungs: each moves <= 1/3 of the typical depth or turns <= 1/2 FOV from its parent, never both; each rung is a new
  generation and passes the per-generation known-share rule, Z4, Z5, spacing and Z1a; rungs facing cells no earlier
  view saw are out of the order law (as Z8b). Chains ranked by needed coverage per paid view; a chain stops when its
  goal is covered or at the cap.
- **Export**: rung generations as requests in chain order; one goal ring = one final request; `check_gate: true` on
  the requests whose output must pass the check gate before it becomes context.
- **Ring heights for mexica**: the owner's flight, p50 12 m (work/s19 or web-import cameras.json, read-only).

## Status
- Stage S21 (planner worker, 22.12.2026), from 5122f5a. **Not finished**: step 1 is in code but adds no rung on
  either scene; steps 2 and 3 not started (call budget).
  - [~] 1 **Goals and chains** (commit 0e9d464; settings `chains` (default true), `chain_rungs_max` 24, `goal_ring`
    false, `goal_ring_h` 12, `goal_ring_n` 6; the ring itself is NOT built). `viewer_plan.py`: `chain_free` (zone
    cells at cam_height that pass `valid` + `node_ok`, coarsened to 0.5 m cells; an edge between two cells only with
    a free line of sight between their points, because a coarse cell can straddle a thin wall), `geodist` (numpy
    Dijkstra-by-relaxation, no scipy in the venv), `descend`, `label8`, `chain_goals` (8-connected clusters of
    `far_cells` > b_eff^2, b_eff = max(median own b, b_cap)), `goal_left` (the chain heads for the goal's deep cells,
    >= 0.8 of its largest distance to a station: far cells also run as thin strips along walls next to every station,
    so "nearest goal cell" was always beside the start), `chains` (rank = goal m2 / estimated rungs), `run_chain`
    (turn first when the path leaves the parent yaw by > 1/4 FOV; moves only over path cells `shown_empty`; covered =
    left <= b_eff^2 or deep distance <= 1.5 b_eff), `try_rung` (turn: same station, `yaw_ok`, `vmax`, order (b) unless
    behind a wall; move: valid, node_ok, field, `order_station_ok` unless behind a wall, ring = parent + 1, Y2 + Z1a;
    then `try_emit`; a rung closes its own generation), behind a wall = >= 0.5 of the goal's far cells unseen
    (`cells_seen`). Export: a rung generation is its own request, `check_gate` / `chain` / `goal_ring` per request,
    `export.check_gate_requests`, `viewer.chains` per chain (start, goal, rank, rungs, stop, refusal counts, path).
    - Test `tests/test_chains_s21.py` (synthetic L corridor, wave held west of x 12 so the chain starts where a
      straight half step toward arm B lands in the wall block): **xfail (strict)**, NEG not run (the test fails on
      both codes). Without the hold the wave itself goes round the corner (stations every 2 m up arm B), so the L
      only discriminates with the hold. Why it fails: start (11.68, 1.92), 0 rungs; refusals `second` 3 (a forward
      move <= 1/3 depth has known > 0.85 and no near-pair gain: Y3's second look) and `station_full` 2 (the start
      station holds `node_views_max` views, so no turn).
    - Runs (memguard 3 GB, no refusal; `work/s21/runs.sh mex k2`, outputs `work/s21/{mex,k2}`): **0 rungs on both, the
      plan is the S20f plan.**

    | | mexica before | mexica after | kitchen2 A 24 before | kitchen2 A 24 after |
    |---|---|---|---|---|
    | empty share (zone farther than b) | 0.156 | same plan (worst 2.92 b at (-19.4, -37.6)) | 0.545 | same plan (worst 11.81 b at (-8.9, 13.8)) |
    | coverage x1 | 0.8117 | 0.8117 | 0.4872 | 0.4872 |
    | views; requests | 57; 6 | 57; 6 (0 check_gate) | 25; 3: 8 6 10 | 25; 3: 8 6 10 (0 check_gate) |
    | R9 | pass 0.516 | pass 0.516 | fail 0.2872 | fail 0.2872 |
    | goals / rungs | - | 7 / 0 | - | 4 / 0 |
    | plan time | 38.5 s | 58.4 s | 6.0 s | 27.9 s |

    - **Why no rung (measured, `viewer.chains`):** mexica south arm = goal 2 ((-8.6, -29.6), 97.5 m2, deep 21.0 m,
      start (-5.25, -20.19)): turns `station_full` 2, moves `order` 2 + `invalid` 1 (the goal counted as seen: < 0.5
      of its far cells unseen, so the order law held). Every other goal on both scenes stops the same way: turns
      refused by `station_full` (or `turn_at_photo`: the trunk station has no candidate index), moves by the order
      law. kitchen2 north corridor = goal 3 ((-3.9, 9.4), 28.8 m2): **no station reaches it**: of its 1530 zone cells
      only 220 pass `valid` + `node_ok` at cam_height, none from y -6 to 10 (probe `work/s21/probe_k2.py`), so no
      station can stand in that corridor under the current station rules; neither a chain nor Z8a can enter it.
    - Pictures: not made again (same plans as S20f: `work/s20/s20f/{mex,k2z7}/show/s18_top.png`); `work/s21/*/show`
      was written by the run script but not looked at.
  - [ ] 2 Goal ring (mexica, h 12 m): not started. [ ] 3 N18 xfail marker in S20c tests and the S17-S21 suite: not
    started.
  - **For the lead (decisions needed, not made):** (a) a rung's forward move <= 1/3 depth is > 0.85 known in a
    corridor, so Y3's second look refuses it: exempt rungs from the upper bound, or accept only turns + lateral moves;
    (b) a turn needs a free view slot at the parent station: let a rung station exceed `node_views_max`, or start the
    chain with a move to a new station; (c) the order law blocks moves toward goals that earlier views saw from afar
    (wall flag by the goal's unseen share 0.5; Z8b used the one target cell); (d) the kitchen2 corridor fails
    `valid` at cam_height on every cell from y -6 to 10: why (grid occupancy, clearance) is not verified.
  - Left: the decisions above, then the L test passing with a NEG against 5122f5a, the before/after runs and top
    views, step 2 (ring: stations, climb, one final request), step 3; plan time grew 20 s on mexica and kitchen2 with
    0 rungs (chain_free + geodist per goal), not profiled.
- [ ] T3: the ladder test above, after T2 and the owner's yes.

## Cost notes
- S21 planner worker (about 48 calls): most turns went to finding why chains place no rung (four probe runs: coarse
  cells straddling walls, goal strips next to every station, then the second-look and view-cap refusals); a probe on
  the synthetic L that prints every rung candidate with its refusal before any real-scene run would have shown the
  rule conflicts in one run, and checking `valid` on the kitchen2 corridor first would have shown it unreachable.
- [ ] T3: the ladder test above, after T2 and the owner's yes.
