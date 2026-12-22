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

### Z13b (lead, 22.12.2026): the four S21 questions
1. Rung views are exempt from the 0.85 upper bound of the known-share window (a rung's job is to be anchored); the
   0.30 lower bound stays; rungs count against the cap; chains ranked by needed coverage per paid view.
2. A rung never adds views to a full station: it is always a move to a new station within 1/3 of the typical depth;
   turning happens at the new station within its own `node_views_max` (never exceeded).
3. Behind a wall is judged per target cell (as Z8b): a rung view is out of the order law when it faces at least one
   goal cell no earlier view saw. Built as: the goal cell inside the view's half FOV and within max_dist, no line of
   sight test (a rung on the way round a wall does not see its target yet). Implementation note (worker): all rungs
   get one ring, 1 + the highest ring of the wave, so order (b) holds by construction; (c) still applies.
4. Find out why the kitchen2 corridor fails; out of the zone by a general rule if no viewer can stand there (Z13c),
   else fix the one wrong check with a test.
5. Clarification (lead, S21c): order rule (c) is waived too for a rung view that faces at least one goal cell no
   earlier view saw (decision 3 is about the whole order law). Bug fixed in S21c: the "faces" test used only the goal's
   deep cells (>= 0.8 of the largest distance to a station); it now takes every far cell of the goal.
6. Clarification (lead, S21c): the chain's first rung may start from any station within 2 b_eff of the path start.
   Built as `chain_first`: among the tier-0 stations with a view within 2 b_eff of `chain_start`'s station (and a
   finite path), the view whose yaw (+ |pitch|) is closest to the path direction at its own station (toward the path
   point one rung step ahead) is the first parent; ties by path length. Within 1/2 FOV the first rung faces the path.

### Z13c (worker, from decision 4, 22.12.2026): the viewer zone is what a station can reach
- **What the corridor is** (`work/s21/probe_corr.py`, `corr_width.py`, picture `work/s21/corr/corridor_slices.png`):
  an indoor passage at ground level (zone ground -0.2..0.4 m), x -4.4..-2.2, y -6..10, between a wall line at
  x ~ -4.3 and the kitchen; free width at 1.6 m above the floor 1.2-2.9 m (5-6 m at y -3, 0..2), ceiling 2.1-2.9 m
  above the floor (p5 2.1, p50 2.55-2.85 for y -2..9), an upper level 4-7 m up; the room north of it (y 10-14) is
  where 220 cells pass. Of the 1530 cells of the probe box (x -8..-2.5, y -6..14), refusals per check (a cell can
  fail several): clearance 0.5 m 859 (cheap field test 208), enclosed (open_share < 0.6 at 2 m reach) 1159, R1 probe
  under the zone 56, height / outside / ground / inside-solid 0; first failure: clearance field 208, clearance exact
  651, enclosed 395, R1 56, pass 220.
- **No single check opens it** (`probe_corr2.py`, the chains' free-space grid from the 15 stations to the north room):
  enclosed off 0 of 15 stations connected (cells y -4..0 still fail clearance), clearance 0.4 m alone 0, enclosed off
  + clearance 0.4 m 0, enclosed off + clearance 0.3 m 14 of 15 (path 19.7 m). The passage has a pinch narrower than
  2 x 0.4 m of free space at camera height; a station there would stand <= 0.3 m from a surface, which the
  plan-level node gate (`NODE_CLEAR_MIN` 0.5) and Z5 reject. So it is not a place a camera station can stand.
- **Rule** (any scene, setting `zone_reach`, default true): the viewer zone keeps a cell only when its nearest
  station-free cell (tier-0 station at cam_height passing valid + node_ok, the chains' 0.5 m grid with line-of-sight
  edges) is connected to the source's cell; the dropped cells leave the zone, the targets' viewpoints, the empty
  share and the pictures (`viewer.zone.z13c.drop_ij`, read by s19_y7pics and s18_show).

### Z13d (lead, 22.12.2026): the two S21c questions
1. **A goal cell counts as unseen for the order-law waiver unless an earlier view saw it from within b_eff.** Seen only
   from farther than b_eff is seen without the needed detail (vppd law). Built as `cells_seen(XY, near_m=b_eff)`: a
   view counts only when its origin stands within b_eff (XY) of the cell and one of its hit cells (`hu`) lies in the
   cell's column; `run_chain` uses it for `unseen` (setting `chain_seen_near`, default true).
2. **A chain is pruned as a whole.** Rung views are never pruned one by one (they are `fixed` in `prune_viewer`). A
   chain is kept when its goal views add more needed coverage per paid view (rungs plus goal views) than the planner's
   worst kept non-chain view; otherwise all its views are dropped. Built as `prune_chains`: needed coverage = target
   weight `tW` the chain's goal views cover and no kept non-chain view covers, divided by the chain's view count;
   the worst view = the smallest unique `tW` weight among the kept non-chain views (photo out). A goal view is a chain
   view that faces its goal's cells (`goal_view`; ring views are goal views). Report: `wave.prune.chains`; setting
   `chain_prune_whole` (default true). The budget cut (`max_views`) still runs after pruning (chains count against
   the cap, Z13b 1).

### Z13e (lead, 22.12.2026): chains paused by the paid test T2a/T2b (test-bed 12e7fc7)
Evidence (test-bed `docs/wip/test-bed.md`, T2b): on kitchen2, the same 24 views sent as 3 growing requests (A) or as
one request with only the photo as context (E) came out equally accurate (median invented 0.47 against 0.41; within
10 %: 0.27 against 0.29). The one-view chain (C, the owner's old method) was the worst from its first step (0.65) and
copied context views in 3 of 12 steps. About half of every view farther than 3 m from the photo is invented whatever
the plan. So growing step by step through separate requests bought no accuracy in the one test we paid for, and the
ladder's premise (a far camera needs rungs to keep the structure) is not supported.
1. **Chains and rungs are off by default** (`goal_chains` and the ring climb). The code and its tests stay; they are
   turned on only if a later paid result shows rungs help.
2. **The goal ring, when on, places its views directly** (no climb), as targets of the request that carries the
   most context. It is a viewer-zone setting for a flying viewer, as Z13 4 says.
3. **Request packing waits for T2c** (test-bed), which checks whether E's higher cross-view consistency (far 0.69
   against 0.25) survives a fair per-request depth scale. If it does, export packs the plan into as few requests as the
   API allows (32 targets with depth, 11 context).
4. **The copy check from T2b goes into the export check:** a view whose one context frame shows half of it, or that
   shares a context frame's heading within 5 degrees at a short distance, is flagged before any paid send.

### Z14b (lead, 22.12.2026): the known-share lower bound off by default
The known-share lower bound is off by default (`known_lo` = 0). Evidence S22 (82f7704, `s22-requests.md`): at cap 32,
mexica coverage 0.611 -> 0.758, empty 0.214 -> 0.194, the south-arm bulb 0 -> 4 stations; kitchen2 empty 0.322 -> 0.234,
coverage flat; sky max 0.245, under the 0.25 cap. The setting stays; 0.30 is available by setting it.


## Status
- Stage S21d (planner worker, 22.12.2026), from 6a123d3.
  - [x] 1 Z13d in code (`viewer_plan.cells_seen` near_m, `prune_chains`, `goal_view`). Tests `tests/test_z13d_s21.py`:
    decision 1 (kitchen2 A cap 24, defaults, 24 s) **NEG OK against 6a123d3** (old: east yard chain `order` 9);
    decision 2 (L corridor, prune on, `prune_min_weight` 0.01 kept whole, 0.03 dropped whole) **NEG OK against
    6a123d3** (old keeps rungs 2 4 6 7 10 12 of 12). A first decision-1 test on kitchen2 with `z2b_photo_views` 0 was
    NEG BAD (that plan already gets 2 rungs on old code), replaced. L test `test_chains_s21.py` passes.
    Re-runs (`work/s21d/runs.sh k2 mex`, memguard 3 GB, no refusal; rows by `work/s21c/table.py`):

    | R5 coverage x1 | mexica before | mexica Z13d | kitchen2 A 24 before | kitchen2 A 24 Z13d |
    |---|---|---|---|---|
    | empty share | 0.126 | 0.168 | 0.509 | 0.509 |
    | coverage x1 | 0.7804 | 0.7846 | 0.479 | 0.479 |
    | views; requests | 54; 5 | 58; 7 (2 check_gate, 1 view each) | 25; 3 | 25; 3 (0 check_gate) |
    | rungs (kept) | 1 (0, pruned) | 2 (2, chains 1 and 5 kept whole: 0.00084, 0.00218 per view > worst 0.0) | 0 | 0 |
    | R9 | pass 0.495 | pass 0.4913 | fail 0.2879 | fail 0.2879 |
    | plan time | 54.5 s | 54.1 s | 22.5 s | 22.2 s |

    - Refusals now: kitchen2 east yard chain `spacing` 9 (was `order` 9), west chain `spacing` 6 + `order` 3; mexica
      `spacing`, `gain`, `known_lo`, `invalid`, chain 7 still "no station reaches the goal". The order law is no
      longer what stops the chains; spacing (Y2 + Z1a) next to the start station is.
    - mexica empty share rose 0.126 -> 0.168 with 4 more views: not explained (not verified; likely the fixed rungs
      take unique targets from wave views, which per-view pruning then drops elsewhere: pruned 36 now, 39 before).
    - Pictures (looked at): `work/s21d/mex/show/s18_top.png`: the **mexica south-arm bulb** (y -22..-35) still has no
      station, the nearest is (-5, -20); the two rungs stand in the north ((-6, 32) and (14, 45)).
      `work/s21d/k2/show/s18_top.png`: the **kitchen2 east yard** (x 6..12) still has no station east of (5.5, -10).
  - [~] 2 Goal ring: **in code, not finished** (no test, mexica not run). `viewer_plan.py`: `ring_goals` (n 4..8
    stations at `goal_ring_h` over the zone ground; radius per station = min(p75 zone distance, median distance of the
    zone cells in its sector), so an elongated zone keeps them inside; snapped to the nearest zone cell where a
    station at h passes valid + node_ok, else that station is skipped; yaw to the zone centroid, pitch down to the
    median zone ground), `ring_start` (the view with the fewest estimated rungs along an air path: straight, else
    straight up then across, every leg a free line of sight), `goal_ring` (rungs through `try_rung` with `z` = height
    above ground and `pitch`; a station in the air keeps its parent's geo), `ring_view` (all ring views in one final
    open request, `ring_goal`, check_gate false; rung requests check_gate true), helpers `_fwd`, `_ang`, `_turn`.
    Report `viewer.chains.ring` and ring chain records (`ring_goal`, `start`, `est_rungs`, `path`, `stop`).
    - **Worker decision, for the lead to confirm:** the viewer's `node_views_max` is 1, so a pure turn (a second view
      at a station) is impossible and Z13b 2 forbids exceeding it. Each ring rung is therefore a new station with one
      step budget: move / (1/3 depth) + turn / (1/2 FOV) <= 1, split so the move and the turn end together; never a
      full move plus a full turn. The ring view is the last step when the remaining budgets sum to <= 1.
    - **Worker decision:** ring rungs are out of the order law when they face a zone cell no view saw within b_eff
      (Z13d 1 with the whole far zone as the ring's goal cells); ring views are `behind_wall`.
    - Probe (`work/s21d/probe_ring.py`, open-top room 24 x 16 x 3 m, h 6, n 4, prune off): 4 chains, 0-2 rungs each
      (move+turn, pitch -4 .. -24), stop "no rung passed": refusals `invalid` 1-3 per chain at about z 3.9-4.0 m (the
      synthetic grid ends about 1 m over the 3 m walls, so a station at 6 m cannot pass `valid`), `spacing` 1-2,
      `gain` 1-3; 0 ring views; order check ok; sky max 0.198.
    - Left for the next worker: a synthetic test scene with a tall feature so the grid reaches h (for example a 10 m
      pole in the room, or h 3.5 inside walls of 5 m), assert rungs reach the ring, one final ring request with
      check_gate false, rung requests check_gate true, every rung within the step budget; NEG against 9e2f2b2. Then
      mexica `bash work/s21d/runs.sh ring` (h 12) and the report: rungs, ring views, total views, coverage x1, sky
      max, export request list, an oblique picture (no script for it yet: s18_show makes the top view only).
  - [ ] 3 plan-time profile: not started.
- Stage S21c (planner worker, 22.12.2026), from 8e7de1e.
  - [x] 1 Z13c test `tests/test_zone_reach_s21.py` (kitchen2 A cap 24, chains off, 24 s): passes; **NEG OK against
    2607429** (Z7a zone 218.81 m2 there, 186.32 now; 1444 cells / 32.49 m2 dropped: 1332 the passage and the north
    room x -10..-1, y 2..14, 112 a pocket at x 8..12, y -24..-21).
  - [x] 2 Z13b clarifications 5 and 6 in code (`chain_first`, `_path_at`, faces over all goal cells, rung yaws
    wrapped to 0..360). L test `test_chains_s21.py` passes, no xfail (12 s); **NEG OK against 5122f5a** and against
    8e7de1e (both: no station in the far half of arm B). L chain: first parent (9.72, 1.92) yaw 315 (off 83.8 deg, 2
    stations within 2 b_eff = 2.36 m), 12 rungs (12 moves, 5 turned) round the corner to (17.68, 15.8), every one
    facing unseen goal cells; stop "goal not reachable", left 89.0 of 131.2 m2. Probe `work/s21/probe_l4.py`.
  - [x] 3 Re-runs (memguard 3 GB, no refusal; `work/s21/runs.sh c_k2off c_k2 c_mex c_mexoff`, outputs
    `work/s21c/*`, rows by `work/s21c/table.py`). Coverage x1 = R5 (mexica 100,000 of 381,800 targets; kitchen2 all
    46,172, fewer than 100,000). Empty share = s19_y7pics zone farther than b.

    | | mexica S20f (old zone) | mexica Z13c, chains off | mexica after | kitchen2 Z13c, chains off | kitchen2 after |
    |---|---|---|---|---|---|
    | empty share | 0.156 | 0.126 (zone 1522.7 m2) | 0.126 | 0.509 (zone 218.8 m2) | 0.509 |
    | coverage x1 | 0.8117 | 0.7804 | 0.7804 | 0.479 | 0.479 |
    | views; requests | 57; 6 | 54; 5 | 54; 5 (0 check_gate) | 25; 3 (9 7 8) | 25; 3 (0 check_gate) |
    | goals / rungs | - | - | 7 / 1 (pruned) | - | 2 / 0 |
    | R9 (pair share) | pass 0.516 | pass 0.495 | pass 0.495 | fail 0.2879 | fail 0.2879 |
    | plan time | 38.5 s | 69.4 s | 54.5 s | 22.1 s | 22.5 s |

    - **Chains still add nothing on the real scenes.** Refusals per chain: kitchen2 both `order` 9; mexica `order`
      9, 4 + `invalid` 2, `known_lo` 6 + `invalid` 3 (south arm), `order` 9, the one rung (chain 5, N90) then
      `spacing` 5 + `order` 4, `order` 9, and goal 7 (-15.3, 66.4) "no station reaches the goal". The `order` refusals
      are rule (c) on rungs that face no unseen goal cell (the goals' cells were seen from afar, only farther than b),
      so decision 5 does not exempt them: by the rule, not a bug. First parents are poor: 1-2 stations within 2 b_eff,
      their best view 109-135 deg off the path on 4 mexica chains (6.2 deg on one). The single mexica rung was cut by
      pruning (uncapped mexica prunes 39 views), so the views did not change.
    - Pictures (looked at): `work/s21c/mex/show/s18_top.png`: the **mexica south arm** (x -18..0, y -22..-35) still
      has no station; the nearest is (-5, -20), gen 7, so the whole bulb at the arm's end is empty.
      `work/s21c/k2/show/s18_top.png`: the **kitchen2 east yard** (x 6..12, y -8..-21) has no station east of
      (5.5, -10); the passage west of the kitchen stays in the zone only south of y 2.7 (Z13c cut the rest).
  - [ ] 4 Goal ring: **not started, it is not in code** (the `goal_ring` setting exists, no code places a ring; S21
    note). What it needs: ring stations (`goal_ring_n` at `goal_ring_h` over the zone ground around the zone centroid,
    radius about the p75 zone distance, yaw to the centre, pitch -atan(h / r)); a climb: `try_rung` builds q at
    walk + cam_height only, it needs a z (3D moves <= 1/3 depth through air, LOS-free) and `chain_station` a hag from
    it; the ring views in one generation with `ring_goal` set (`form_requests` already makes that one request with
    check_gate false). [ ] 5 plan-time profile, N18 xfail: not started.
  - For the lead: should rung views be out of pruning (the one mexica rung was pruned), and should a goal whose cells
    were seen only from afar (farther than b) count as unseen for decision 5? Without one of these the chains stay at
    0 rungs on both real scenes.
- Stage S21b (planner worker, 22.12.2026), from 2607429. **Not finished** (call budget).
  - [x] 1 Corridor: Z13c above; code `viewer_plan.zone_reach` (commit 1fd1c5a). kitchen2 A 25: 1444 zone cells
    (32.5 m2) dropped. Test for Z13c: **not written**.
  - [~] 2 Z13b in code (1fd1c5a): `run_chain` candidates are moves only (1.0 / 0.8 / 0.6 of the step) with the parent
    yaw or turned toward the path ahead by 1/4 or 1/2 FOV at the new station; `try_emit(rung=True)` skips the second
    look; `faces` (per goal cell); `chain_ring`; `order_station_ok(b_rule=False)` for rungs. **L test still xfail**
    (strict, reason updated): 2 rungs ((13.48, 2.38) yaw 150, (14.45, 2.38) yaw 135), then refused `gain` 4 and
    `spacing` 6: the start station's only view faces west (180), so the chain turns 30 deg per rung while its views
    look back along arm A and fall under the gain floor. NEG against 5122f5a not run (the test does not pass yet).
    Options for the next worker: pick the chain's parent view among all nearby stations' views by path direction
    (not only the start station's), or let a rung's view at the new station face the path directly when known >= 0.30.
  - kitchen2 A 25 after (`work/s21/runs.sh k2`, outputs `work/s21/k2`): empty share 0.509 (before 0.545; zone 218.8
    m2), worst 5.97 b at (-4.0, 2.5); summary `coverage` 0.479 (S21 table says 0.4872, maybe a different key: not
    checked); views 25; R9 fail (value not read); goals 2 / rungs 0 (both `order` 9: (c), the goals' cells seen);
    plan 24.6 s. Requests not read. mexica not re-run; top views not made.
  - Left: Z13c test with NEG against 2607429; the L test (parent view choice above), NEG against 5122f5a; mexica
    uncapped and kitchen2 re-runs with the full table; top views (mexica south arm, kitchen2 north area); step 3
    plan-time profile (chain_free now runs in place_trunk for Z13c too); N18 xfail and the S17-S21 suite.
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
- S21b planner worker (about 45 calls): the corridor took 8 (three probe runs: per-check counts, width, which check
  opens it); the L chain took most of the rest (the order law (b) refused every rung of ring parent + 1, then the
  start view faced away). A one-call L probe that logs every rung candidate with yaw, known, gain and refusal, run
  before any edit, would have shown the start-view direction and ring problems together.
- S21c planner worker (about 42 calls): the cheapest part was the L fix (one probe with per-candidate refusals showed
  the deep-cells-only `faces` bug in one run); most calls went to the Z13c test's bounds (two runs to learn the
  real dropped areas and the old zone size) and the runs/table; reading an old run's tree.json before writing the
  test's numbers, and knowing up front that the goal ring was not in code, would have saved about 5 calls.
- S21d planner worker (about 45 calls): Z13d took 14 (code, a probe, tests, one NEG BAD because the first kitchen2
  test used `z2b_photo_views` 0 where old code already made rungs, re-runs); the ring took the rest: two probe rounds
  showed `node_views_max` 1 (no turn in place) and the synthetic grid ending 1 m over the walls. Reading
  VIEWER_DEFAULTS and the grid z extent before writing the ring would have saved about 4 calls.
- [ ] T3: the ladder test above, after T2 and the owner's yes.
