# Decisions S20 (lead, 22.12.2026)

## Inputs
- The S19c Y7 verdict in growth-tree-s16.md: the rows and the time pass, the pictures do not.
- Lane T's T1c plans on kitchen2, in test-bed docs/wip/test-bed.md, Status T1c. They show:
  - plan A puts 10 of its 19 views at the photo spot;
  - the planner makes one request per generation (A 10 requests, B 7);
  - +30 views are 56–69 % sky, and C's level views are 30–54 % sky;
  - the vppd ≥ 15 share is 0.0001 on all three.
- Method sources: research note 07, П1–П15 (vault). П5: each view gets its own point, translation and not rotation. П6: one round = one request of 6–12 targets. П10: shallow chains. П14: no views into the sky.

## Decisions
- **Z1 Heaps.** At most 2 stations in any XY disk of radius 0.5·b, all tiers counted together. A second station in such a disk must be on another tier; this vertical pair is allowed for parallax. Picture check: heaps (XY clusters of ≥ 3 within 0.5·b, as `s19_y7pics.py` counts them) = 0.
- **Z2 Photo station.** No generated view stands at the photo's own station; the exception is the single wide view of `trunk_widen`. The first request's anchors stand ≥ 0.5·b from the photo (П5).
- **Z3 Requests.**
  - Views are batched into requests of 6–12; only the last may be smaller.
  - A view's known share counts only the photo and the frames of earlier requests.
  - Generations inside one request are not sequential: the request is the round.
  - Report the number of requests and the views per request.
  - A setting `request_size_max` (default 12) lets variant C keep its chain with 1.
- **Z4 Sky.**
  - A view's sky share is the share of its rays that leave the grid with no hit, at or above the horizon.
  - Refuse every candidate with sky share > 0.25.
  - New row R13: every view ≤ 0.25 (П14). The +30 pitch stays only where it passes.
- **Z5 Walls.**
  - A view's near share is the share of its rays hitting within 0.5 m.
  - Refuse a candidate whose near share is > 0.30, or whose median hit depth is < 1.0 m.
  - New row R14, the same test on every view.
- **Z6 GSD floor.**
  - The 30 mm/px floor is a measured property of his mexica world, not a planning law. On kitchen2, which is a 15 × 32 m scene, it turns vppd ≥ 15 off almost everywhere.
  - Make it a per-scene setting `gsd_floor_mm`, default 0 (off).
  - Reports on mexica give vppd ≥ 15 both with the floor at 30 and without it.
- **Z7 Empty areas under a cap.**
  - Define b_eff = max(b, sqrt(A_zone / (2.6·cap))).
  - Run splats-1 b120 two ways: as now (dense middle), and spread with spacing b_eff. Keep as the default the one with the higher R5 at need ×1, and report both.
  - The picture check uses 2·b_eff.
- **Z8 Frontier fallback** (the empty south arm of mexica).
  - When a band adds no view while zone cells farther than b from any station remain on walkable ground, step from the nearest station toward those cells at ½ and then ¼ of the normal step.
  - Accept a station when its known share is in the window.
  - Bands end only when no such cell can be reached.
- **Z9 Acceptance** (amends Y7).
  - Scenes: mexica uncapped, splats-1 uncapped and b120, and kitchen2 (test-bed's photo, grid and zone; read them from the test-bed worktree) with budget 24.
  - Rows: R1–R4, R7, R9, R13 and R14 pass.
  - Heaps: 0.
  - Empty share (zone farther than b from any station): ≤ 5 % on mexica and kitchen2; ≤ 5 % farther than b_eff on splats-1 b120 if the spread run wins Z7.
  - Requests: on kitchen2 at 24, 2–3 requests, each with ≥ 6 views except the last.
  - Plan time: ≤ 180 s.
  - If a check cannot pass as written, write why with numbers and stop that check.

## Amendments after S20a (lead, 22.12.2026)
- **Z1a.** The planner and the picture check use the same heap rule. A heap is 3 stations that are pairwise within 0.5·max(b_i, b_j) in XY, where b_i and b_j are those stations' own spacings. The planner refuses a station only when it would complete such a triple. It drops the stricter "a station in its disk already has a partner" chain rule. Reason: local b follows the depth, so a dense spot near close geometry is not a heap, and the scene median b (8.08 m on mexica) is larger than most stations' own b.
- **Z10 Regression first.**
  - mexica fell from 59 views and coverage 0.80 (S19c) to 30 views and 0.48 (S20a). Before Z3, Z7 or Z8, measure the cost of each new rule: switch each of Z1, Z2, Z4 and Z5 off by a setting, one at a time; then all off, which must reproduce S19c's 59 views and 0.8047.
  - A rule that costs more than 0.05 of coverage gets a look at why. Either it refuses views that the method wants, or the wave then stops instead of going around the refusal.
  - Fix the cause, not the rule's threshold.

## Amendment after S20b (lead, 22.12.2026)
- **S20b found the cause.** Z2 refuses only views the method does not want. The loss comes from what happens next: with the photo alone, the first band has 33 usable candidates instead of 155. 1943 later candidates fail known ≥ 0.30 on the full cast, and since each band is visited only once, the wave stops.
- **World Labs' own guide** (docs.atlas.worldlabs.ai, "Build a scene", step 3; copy in the lead's scratchpad wl/build-a-scene.md):
  - send 6–12 target cameras in one request;
  - "Generate the views in one request. Atlas then decides the unseen parts of the scene once, for all of them.";
  - "From a single image, a camera can turn about half the field of view, or move about a third of the typical depth, and still show mostly what the image showed. Beyond that, Atlas invents what the view shows. These views are where that happens";
  - give each camera its own position (a request whose cameras all share one position cannot return depth);
  - keep every camera in space the posed images show as empty.
- **Z11 Anchoring per request**, built together with Z3. A view in a request qualifies when either:
  - its known share against the photo and earlier requests is in [0.30, 0.85]; or
  - it overlaps ≥ 0.30 with a view of the same request that qualifies by that first test. This is one hop inside the request, never a chain of hops.

  Its own station must still be in space that the photo and earlier requests show as empty. All other rules stay on. A one-hop view's known share is reported as its own column. Target: mexica coverage ≥ 0.75 at need ×1 with Z1a, Z2, Z4 and Z5 on.
- **Z3 stays.** Requests hold 6–12 views, and only the last may be smaller.

## Amendment after S20c (lead, 22.12.2026)
- **S20c result.** Requests as the unit of known share stall the wave: the photo shows enough empty space for only 3 views. With early close, mexica reached 0.5053 and kitchen2 0.4350. The ring order blocks stations that only a later request shows as empty.
- **New evidence** (Atlas paper, worldlabs.ai):
  - inside one request Atlas orders the views itself: it first generates and caches distant keyframes, then the segments between them. Each view attends to the inputs, all keyframes and earlier views in its segment;
  - at 2,048 views the hierarchical rollout scores LPIPS 0.219, against 0.839 for a sequential sliding window;
  - the docs say not to split a sequence into small batches. One request holds about 1,500 targets with 8 context frames.
- **So the request is not where known share is counted. It is how we hand Atlas a set of views that it orders itself.**
- **Z12 Planning model.**
  - Known share is counted per generation again, as in S19c: `anchor_mode = "generation"`, the default.
  - The S20c request-level mode stays behind `anchor_mode = "request"` for experiments. Delete nothing.
  - Requests are formed at export: consecutive generations are merged into requests of ≤ 12 views, in generation order. Variant E on test-bed sends everything as one request.
  - Report, as a column, the share of views whose station is not shown as empty by the photo and earlier requests. It is reported only, not used as a gate.
- **Z2b replaces Z2** (World Labs: "A request whose cameras all share one position cannot return depth").
  - The photo station may hold up to 3 generated views at pitch 0, at least FOV/2 apart in yaw from each other and from the photo.
  - They count only when the same request also holds views at ≥ 2 other positions.
  - Z4 sky and Z5 walls apply to them as to every view.
- **Kept:** Z1a, Z4, Z5 and Z6. Z8 frontier fallback next, then Z7 and Z9. The target is unchanged: mexica coverage ≥ 0.75 at need ×1 with all kept rules on.

## Amendment after S20d (lead, 22.12.2026)
- **Z8a.** Z8 steps are fractions of the distance from the nearest station to its nearest empty cell, as S20d proposed. They are not fractions of b. The spacing rule and the heap rule Z1a still apply to every fallback station.

## Amendment after S20e (lead, 22.12.2026)
- **Z8b.** The owner's rule is "close numbers only behind a wall": a view may come back near earlier stations only if the earlier views do not see that area.
  - A Z8a fallback station gets its source station's ring + 1.
  - Its views are exempt from order rules (b) and (c), exactly as look-back views are exempt from (b), but only when the empty cells it targets are not seen by any earlier view (the same visibility the planner already computes).
  - Spacing, heaps (Z1a), sky (Z4), walls (Z5) and the known share still apply.
- **Z7a.** Read Z7 per station: b_eff_i = max(b_i, sqrt(A/(2.6·cap))). It is on only when a cap is set.

## Status
- Stage S20a (planner worker, 22.12.2026): Z6, Z2, Z1, Z4, Z5 in code, each with a test and a negative control against
  28d3755; check runs on mexica uncapped and kitchen2 plan A at 24; the S17-S20 suite.
  - [x] 1 **Z6** `gsd_floor_mm` (tree_plan settings, default 0, mm/px): the viewer planner floors the targets' need at
    it (`viewer_plan.setup_targets`), `viewer_cover.tree_measure` reads it from the tree's settings and `evaluate`
    floors vppd at it; the report adds `vppd15_share_of_covered_floor30` and `coverage_at_detail_floor30` (the mexica
    30 mm/px, `vc.GSD_FLOOR_M`). Test `tests/test_viewer_plan_s20.py::test_z6...` (bridge deck: vppd >= 15 share
    with the floor at 30 is below the share without it): 1 passed; **NEG OK** against 28d3755.
  - [x] 2 **Z2** `MouldPlanner.trunk_extra` (False in the viewer planner): the trunk emits the photo (or
    `trunk_widen`'s one wide view) and no further view at the photo station; `ViewerMould.z_ok`: every station of the
    first request (generation 2) stands >= 0.5 b (the larger of its and the trunk's) from the photo station in XY.
    Tests: `test_viewer_plan_s20.py::test_z2...[True]` (bridge, `trunk_widen` at 100 deg) **NEG OK** (old: 'F',
    'W0P30' at the photo station); `[False]` **NEG BAD** (on the bridge the old trunk kept no extra view either);
    `test_kitchen2_s20.py::test_kitchen2_z2...` (lane T's kitchen2 grid and photo, read from test-bed, plan A at 24)
    **NEG OK** (old: 'F', 'W36P0', 'W0P30', 'W72P30', ... at the photo station).
  - [x] 3 **Z1** `ViewerMould.z_ok` from `spacing_at` (new `tier` argument; `spacing_ok` passes the candidate's
    tier, the trunk steps tier 0): a station is refused when a same-tier station stands in its XY disk of radius
    0.5 max(b, b_other), when 2 stations already stand there, or when a station in its disk already has a partner
    (no station's disk ever holds 3, the `s19_y7pics` heap rule). Test `test_viewer_plan_s20.py::test_z1...` (fake
    stations, every 3D distance >= 0.5 b so Y2 lets them through): **NEG OK**; `test_kitchen2_z1_no_heaps` **NEG
    BAD** (old kitchen2 A had no 3-station heap; its heap was 10 views on one station, Z2's case).
  - [x] 4 **Z4** sky share of each candidate's full cast (48 x 27 rays to 300 m, the cast its known and gain come
    from; `tr.ray_shares`, no second cast): no hit at or above the horizon; refused above 0.25 in `try_emit` and in the
    trunk / step loops (`view_ok` hook); `sky_share` written to tree.json; **R13** re-casts every view
    (`tr.view_shares`, same rays), order 1 (the photo / its widen view) reported only. Tests:
    `test_z4_z5...` (bridge, own cast in the test) **NEG BAD** (the old bridge plan had no view over 0.25);
    `test_kitchen2_z4_z5...` **NEG OK** (old: N6-Y0P0 sky 0.37, N12-Y45P30 sky 0.686); `test_r13_r14_rows` **NEG OK**
    (no R13 on old code).
  - [x] 5 **Z5** near share (hits within 0.5 m) and median hit depth of the same cast; refused when near > 0.30 or
    median < 1.0 m; `near_share`, `depth_median_m` in tree.json; **R14**. Same tests as Z4; **not separately
    NEG-proven**: no old view on the bridge or kitchen2 had near > 0.30 or median < 1 m (the kitchen2 NEG fails on
    sky only). Refusal counts are in `viewer.share_refused`, Z1 / Z2 refusals in `viewer.z_refused`.
  - [x] 6 **Check runs** (`scripts/proto/s18_run.py mexica | kitchen2`, new scene `kitchen2` = test-bed's grid and
    photo read in place; under memguard 3 GB, no refusal; pictures by `s19_y7pics.py` and `s18_show.py`, system
    python). Outputs in `work/s20/mexica_unc` and `work/s20/kitchen2_A` (tree.json, req.json, summary.json, show/).

    | | mexica uncapped | kitchen2 A at 24 (max_views 25) |
    |---|---|---|
    | views / stations / generations | 30 / 30 / 12 (S19c: 59 / 56 / 19) | 25 / 25 / 9 (T1c at 24: 0.434 cov) |
    | rows failing | R2 (Spearman gen 0.883), R5, R6, R9 (consecutive 0.31) | R5, R6, R9 (consecutive 0.17) |
    | R13 sky: over / max / photo | 0 / 0.058 / 0.104 | 0 / 0.234 / 0.022 |
    | R14 near: over / max / min median depth | 0 / 0.0 / 5.1 m | 0 / 0.0 / 1.05 m |
    | coverage x1, pair share | 0.4832 (S19c 0.8047), 0.2648 | 0.4769, 0.2799 |
    | vppd >= 15 share: floor 0 / floor 30 | 0.1066 / 0.0381 | 0.2156 / 0.0001 |
    | heaps (>= 3 in 0.5 b, b median) | **3, largest 4** at (19-21, -7) (b 8.08 m) | **0** (b 1.86 m) |
    | empty (zone farther than b) | 30 % (457 m2), worst 5.6 b at (-18.2, 72.2) | 56.5 % (124 m2), worst 12.6 b at (-8.9, 13.8) |
    | views at the photo station / within 0.5 b | 1 / 1 | 1 / 2 (a tier-1 station over it, gen 3) |
    | refused: sky / near / depth; Z1 tier / three | 37 / 0 / 0; 45 / 80 | 43 / 6 / 13; 3 / 1 |
    | plan / total time | 31.2 s / 52.8 s, peak 1.17 GB | 4.2 s / 7.4 s, peak 0.64 GB |

    - mexica top view `work/s20/mexica_unc/show/s18_top.png`: 30 stations spread along the central valley and the
      east arm with no pile at the photo, but the north-west arm (y 40-72) and the south arm (y -20 to -38) are
      empty and 4 stations stack at (19-21, -7) on different tiers.
    - kitchen2 A top view `work/s20/kitchen2_A/show/s18_top.png`: no pile at the photo star (one tier-1 station
      over it), 25 stations on a lattice of about 2 m across the south yard (x -4.3 to 7.5, y -20 to -8); the north
      strip (y > -6) is still empty.
    - **Mexica regressed**: coverage 0.80 -> 0.48 with half the views, and R2 / R9 now fail. Not verified which of
      Z1 (125 refusals), Z4 (37) or Z2 (the trunk's wide views were the photo's neighbours in known) costs most;
      the mexica heaps remain because the planner's Z1 disk uses 0.5 max(b pair) while the picture check uses the
      median b (8.08 m, larger than most stations' own b). Next step: Z1 with the scene's median b, then a split run.
  - [x] 7 **S17-S20 suite** (gain_s19, mould_s17, order_zone_s18, planner_gate_s18c, prune_gate_s19c,
    r1_origin_s19c, r7_evenness_s18d, viewer_plan_s18, viewer_plan_s19, viewer_cover, viewer_plan_s20, kitchen2_s20;
    no Blender), memguard 3 GB: **45 passed, 1 failed, 1 skipped, 1 deselected, 1 xfailed in 73.6 s**. The failure
    was `test_gain_s19::test_gsd_floor_and_pair_stop_at_r2`, which asserted the old default 30 mm floor; it now
    passes `gsd_floor_m=vc.GSD_FLOOR_M` and checks the `_floor30` key at the default (re-run: 1 passed).
  - Left for the next stage: Z3, Z7, Z8, Z9; the mexica regression above (Z1 radius by the median b, split runs);
    Z5 has no negative control that isolates the near / depth refusal.
- Stage S20b (planner worker, 22.12.2026): agent map, Z10 split, Z1a, the cause of the mexica regression.
  - [x] 0 `docs/agent-map.md` (planner hooks, runs, test patterns), commit 7768a01.
  - [x] 1 **Z10 split** (settings `z1_heaps`, `z2_photo`, `z4_sky`, `z5_walls`, default true; tree_plan settings,
    read in `ViewerMould.__init__`; Z2 off = `trunk_extra` true and no first-request distance). mexica uncapped,
    memguard 3 GB, outputs `work/s20/z10/<run>` (tree / req / summary / y7pics.json, show/).

    | run | views | cov x1 | pair | R2 spearman gen | R9 consec. | rows failing | heaps (median b), largest | empty | refused sky; Z1 tier / three | trunk views |
    |---|---|---|---|---|---|---|---|---|---|---|
    | all on (S20a) | 30 | 0.4832 | 0.265 | 0.883 | 0.31 | R2 R5 R6 R8 R9 | 3, 4 | 0.300 | 37; 45 / 80 | 1 |
    | Z1 off | 44 | 0.6125 | 0.367 | 0.911 | 0.21 | R2 R8 | 6, 3 | 0.321 | 60; - | 1 |
    | Z2 off | 61 | 0.7749 | 0.432 | 0.982 | 0.28 | R8 | 0, 2 | 0.419 | 133; 68 / 141 | 6 |
    | Z4 off | 30 | 0.4832 | 0.265 | 0.883 | 0.31 | as all on | 3, 4 | 0.300 | -; 45 / 80 | 1 |
    | Z5 off | 30 | 0.4832 | 0.265 | 0.883 | 0.31 | as all on | 3, 4 | 0.300 | 37; 45 / 80 | 1 |
    | all off | **59** | **0.8047** | 0.563 | 0.971 | 0.31 | R8 R13 | 7, 4 | 0.294 | -; - | 6 |
    | all off, floor 30 | 59 | 0.8047 | 0.563 | 0.971 | 0.31 | R8 R13 | 7, 4 | 0.294 | -; - | 6 |

    (R5old = the S18 0.85 row, fails everywhere, left out; near / depth refusals 0 in every run.)
    - All off reproduces S19c exactly (59 views, 0.8047, rounds [8, 3, 12, ...]), with the floor at 0 and at 30:
      Z6 does not change the mexica plan.
    - Z4 and Z5 cost 0 (the plan is identical with each off: the 37 sky candidates also fail the gain or the window).
    - **Z1 (old chain rule) costs 0.13**: 125 refusals (45 same tier, 80 "a partner already in the disk"); with it
      off, bands 2-3 emit 30 + 21 views instead of 21 + 8 and the wave reaches the south arm. Z1a (step 2) drops the
      same-tier and chain refusals.
    - **Z2 costs 0.29**: with it on, the trunk keeps the photo alone (1 view instead of 6). Band 1 then has 33
      candidates with coarse known >= 0.3 instead of 155 and emits 3 views instead of 7-11; bands 4-5 have 210 / 376
      live candidates but emit 1 / 3. Station azimuths from the trunk (8 sectors of 45 deg from east): all off
      [4, 2, **26**, 5, 2, 2, 7, 7], all on [3, 5, 2, 1, 0, 3, 6, 9]: the north-west arm (90-135 deg), where S19c
      put 26 stations, is never entered. Why bands 4-5 refuse their live candidates: measured in step 3 (try_emit
      refusal counts `emit_refused`, new in tree.json).
    - Pictures (`work/s20/z10/montage_split.png`, top views of all off, Z1 off, Z2 off, all on): all off and Z2 off
      fill the north-west arm with late stations (gen 14-25, several just west of the zone line) and leave the south
      arm nearly empty; Z1 off fills the south arm (y -25 to -35) but not the north-west arm; all on keeps to the
      centre and the east arm.
  - [x] 2 **Z1a** `gigasplat/plan/heaps.py` (`close_matrix`, `completes_heap`, `heap_triples`, `heap_groups`): a heap
    is 3 stations pairwise closer than 0.5 max(b_i, b_j) in XY, own b each, any tiers. `ViewerMould.z_ok` refuses a
    station only when it completes one (no same-tier or chain refusal any more); `s19_y7pics.py` counts heaps with
    `heap_groups` on the stations' own b (the median-b count stays as `heaps_median_b`). Tests
    `test_viewer_plan_s20.py::test_z1a_a_station_is_refused_only_when_it_completes_a_heap` (replaces the S20a Z1
    test) and `::test_z1a_planner_and_picture_check_share_one_heap_rule` (80 random stations, local b 0.8-5 m: the
    planner accepts exactly what the shared rule accepts, and the accepted set has 0 heaps): 2 passed; **NEG OK**
    against da1fefc (both fail on the old `z_ok`). The S20a mexica plan has 0 heaps by this rule (3 by the median b).
  - [x] 1b **Z2 cause, measured with Z1a** (runs `work/s20/z10/allon`, `z2off_z1a`; `emit_refused` in tree.json):

    | mexica, Z1a | views | cov x1 | pair | rows failing | heaps | empty | band 1 live / emitted | try_emit refused: known < 0.3 / sky / 2nd look | sky refused | Z1a refused |
    |---|---|---|---|---|---|---|---|---|---|---|
    | all on | 38 | 0.5821 | 0.365 | R2 (Spearman gen 0.939) R4 R5 R6 R7 R8 | 0 | 0.334 | 33 / 3 | 1943 / 60 / 6 | 60 | 47 |
    | Z2 off | 60 | 0.7650 | 0.497 | R8 | 0 | 0.453 | 155 / 10 | 5276 / 200 / 24 | 200 | 68 |

    - Z1a gains 0.10 over the S20a rule (0.4832 -> 0.5821, 30 -> 38 views); **Z2 still costs 0.18**.
    - Z2 refuses only what П5 does not want (5 views turned at the photo station). The cost is that **the wave then
      stops instead of going around**: those 5 views were the known in every direction. With the photo alone as
      known, band 1 has 33 coarse-live candidates (155 with them) and emits 3; every later band then rests on a
      narrow sector. The refusals are almost all the full-cast known window: 1943 candidates (all on) pass the coarse
      known >= 0.3 and fail it on R4's exact cast. Bands 4-5 have 275 / 446 live candidates and emit 5 / 4; bands 6
      and 7 (95 / 47 live) emit none and the wave ends ("bands 6..7 added no view"). The north-west arm stays empty.
    - Each band is visited once, in order. A candidate of band 1-3 that looks west or south has no known overlap
      while its band is open; later views in band 4-5 would give it overlap, but its band is closed by then.
  - [ ] 3 **Fix the cause: not done.** Experiment (not committed): setting `band_revisit` that, when a band adds no
    view, runs further rounds over every band so far with the grown known. mexica stopped in the order check:
    `OrderError: (b) 1 views come after a higher ring started; 1 ring pairs overlap in order` (`tree_order.check_order`
    (b): no view of a lower ring after a higher ring started). So going around must stay inside the ring order: the
    candidate fix is Z8's frontier fallback in the current band (new stations stepped from the nearest station toward
    the far zone cells at 1/2 and 1/4 step, these new stations get the current band / round, not an inner one), or
    a wider first request (6-12 anchors at distinct points >= 0.5 b from the photo, spread in yaw by the known of the
    photo only, Z3), so band 1 starts with known in more than one sector. Not verified which one reaches 0.75.
  - Left for the next worker: step 3 (fix with a test and a negative control, mexica uncapped and kitchen2 A at 24
    re-run, target mexica coverage >= 0.75 with all rules on), Z3, Z8, Z7, Z9. kitchen2 was not re-run with Z1a.
    `work/s20/runs_z10.sh <spec>` runs a named plan under memguard and writes y7pics.json and show/ (specs inside).
- Stage S20c (planner worker, 22.12.2026): Z3 + Z11 from 8a79dd2.
  - [x] 1 **Z3 + Z11 in code** (settings `request_size_min` 6, `request_size_max` 12, `one_hop`, `station_empty`, all
    on; tree_plan). `viewer_plan.py`: an open request (`req_open` / `req_add` / `req_close`); rounds fill it and known
    (coarse and R4's) is committed only when it closes, at >= 6 views; the trunk steps open the first request
    (`grow_steps`, `_defer`); look-back joins the open request and splits at 12; the last request closes after it.
    **One hop**: `try_emit(hop_ok)` takes a view under 0.30 when its R4 cast overlaps >= 0.30 with one window view of
    the open request (anchors are window views only, never hop views); `grow_round` runs a hop pass after the direct
    passes; pruning (`exact_gate_pass`, `gate_fn`), the budget fill (`fill_hop`) and **R4** (tree_requirements, when
    the tree's settings have `one_hop`; older trees: off; reports `one_hop_views`) use the same rule. **Empty space**:
    committed views keep ray directions and march depths; `shown_empty`: within one ray spacing of a ray and >= 0.5 m
    before its hit; judged per station, again after each request closes; in `grow_round`, `peek_live`, `look_back`;
    not on the trunk steps (stepped inside the photo frustum with a free line from the trunk).
    - **Z3 as written stalls the wave**. Strict (no early close): kitchen2 A **4 views, coverage 0.0686**; mexica
      **4 views, 0.1918**. The photo's free space holds stations for 3 views (kitchen2: 2 steps + 1 in band 3), the
      request never reaches 6, known never grows, and bands 4..12 (mexica 4..5) add nothing. So an open request under
      6 closes early (`stall_closed`) when its band added nothing or no view of the next band can join it
      (`peek_live`, coarse); the band then goes on. With `station_empty=false` kitchen2 meets Z3: grown requests
      [11, 12, 6, 7, 7, 5], coverage 0.4984, so the empty-space rule is what starves the first requests.
    - **Ring order**: (b) holds in both runs below (`plan` raises `OrderError` otherwise). Z11 itself works inside it
      (hop views kept: mexica 3, kitchen2 2). What the ring order blocks is the empty-space rule: a band's station
      that only a later request shows empty can never be used once a higher ring started (mexica: 430 of 589 judged
      stations shown empty by the end, kitchen2 51 of 105; how many of them were shown only after their band closed
      is **not measured**). Smallest change proposed (not made): in `check_order` (b), exempt a view whose station
      was not shown empty while its ring was open (flag it at emit, as `look_back` views are exempt), so a band is
      re-entered only for stations that the last request opened.
    - Tests `tests/test_kitchen2_s20c.py` (kitchen2 A at 25): `test_z11_one_hop_views_pass_r4` **NEG OK**;
      `test_z3_requests_are_generations_of_at_most_12` NEG OK only through the missing `request_size_max` setting
      (behaviour **NEG BAD**: old rounds were already one generation of <= 12); `test_z11_every_station_shown_empty...`
      (exact frustum 16:9 + march from each earlier view) is **xfail**: N18 (gen 5, ring 6) stands 26.5 deg above the
      photo's axis and 29.5 deg above N2-Y111P0's (vertical half FOV 22.2 deg), yet the planner's nearest-ray test
      passed it. Cause not found; next: log which free view clears N18 in `shown_empty`.
  - [x] 2 **Runs** (all rules on, memguard 3 GB, no refusal; `work/s20/runs_s20c.sh mex|k2`, numbers by
    `work/s20/s20c/show.py`; outputs `work/s20/s20c/{mex,k2}`):

    | | mexica uncapped | kitchen2 A at 24 (max_views 25) |
    |---|---|---|
    | views / requests (with the photo) | 22 / 8 | 23 / 7 |
    | kept views per request | 1, 1, 3, 6, 5, 2, 1, 3 | 1, 2, 4, 8, 3, 3, 2 |
    | grown request sizes; early closes | 1, 6, 7, 7, 3, 1, 3; 3 | 2, 5, 10, 6, 3, 2, 2; 4 |
    | one-hop views kept [known, overlap] | N10-Y180P0 [0.287, 0.982], N11-Y225P-45 [0.001, 0.512], N21-Y90P-45 [0.132, 0.771] | N7-Y45P-45 [0.013, 0.356], N12-Y90P-45 [0.019, 0.581] |
    | coverage x1, pair | **0.5053**, 0.2695 | 0.4350, 0.1927 |
    | rows failing | R2 R4 R5 R6 R9 | R2 R5 R6 R9 |
    | heaps (own b) / by median b | 0 / 7 | 0 / 0 |
    | empty (zone farther than b) | 0.242 (369 m2), worst 4.64 b at (-18.2, 72.2) | 0.494 (108 m2), worst 9.08 b at (-8.9, 13.8) |
    | plan / total time | 34.6 s / 57.4 s | 3.5 s / 6.5 s |

    - mexica `work/s20/s20c/mex/show/s18_top.png`: 22 stations in the centre and the east loop (y -20 to 37), no pile
      at the photo, but the north-west arm (y 40-72) and the south arm (y < -22) are still empty.
    - kitchen2 `work/s20/s20c/k2/show/s18_top.png`: 23 stations over the south yard (x -4 to 9.4, y -22 to -8) and one
      at (-2.3, -2.2); the north strip (y > -2) is empty; no pile at the photo.
    - **Target missed**: mexica 0.5053 against 0.75, short by 0.245 (S20b all on: 0.5821, 38 views). Why: known grows
      only per request and the first requests are small (1, then 6 at a stall), 159 of 589 stations are never shown
      empty, the wave stops at "bands 6..7 added no view" and pruning keeps 22 of 28 grown. R4 fails on mexica: not
      looked at (a hop view whose anchor was pruned, or the median known, are the suspects).
  - [ ] 3 Z8 frontier fallback: not started. [ ] 4 S17-S20 suite: not run in S20c.
  - Left for the next worker: the N18 cause (xfail test); R4 on mexica; the lead's call on the ring-order exemption
    above or on Z3's early close; then Z8, the suite, Z7, Z9.

- Stage S20d (planner worker, 22.12.2026): Z12, Z2b, runs, Z8, suite, from 9a8f1c9.
  - [x] 1 **Z12** setting `anchor_mode` ("generation" default, "request" = S20c; tree_plan settings). Generation mode
    (`ViewerMould.req_mode` false): request_size_min 1 (every round closes its own generation), `one_hop` and
    `station_empty` forced off in S (R4 reads them from the tree), trunk steps as S19c (`grow_steps` skips the
    deferred request), look-back not split. Export: `form_requests` merges consecutive generations in order into
    requests of <= request_size_max (12) views (a generation that does not fit starts a new request; one over 12 is
    split); `export_requests` writes view `req` and `station_shown_empty` (photo + earlier requests' rays,
    `shown_empty(P, free)`; the photo station and a station an earlier request used count as shown), tree
    `requests` [{request, gens, views}], `viewer.export` {requests, views_per_request, not_shown_empty_share, z2b};
    `tree_requirements` counts requests from tree `requests` when present. Test
    `tests/test_kitchen2_s20d.py::test_z12_known_per_generation_requests_merged_at_export` (kitchen2 A at 25: requests
    hold every kept view once in order, <= 12, merged whenever the next generation fits, 2-3 requests, no hop view,
    R4 passes, the column matches the flags): passed, **NEG OK** against 9a8f1c9 (old: requests not merged, (2 + 4)
    <= 12). kitchen2 A at 25: 3 requests [8, 8, 8], coverage 0.5009, not shown empty 0.4583.
  - [x] 2 **Z2b** (setting `z2b_photo_views` 3; 0 = S20a's Z2): `MouldPlanner.trunk_pick_ok` hook in the trunk loop;
    `ViewerMould.trunk_pick_ok`: wide view, pitch 0, `yaw_ok` (>= FOV / 2 from the photo and the others), at most 3;
    Z4 / Z5 through `view_ok` as before; `form_requests` keeps filling a request with photo-station views from the next
    generation until it holds >= 2 other positions, `viewer.export.z2b` reports it. Test
    `test_kitchen2_s20d.py::test_z2b_up_to_three_level_turned_views_at_the_photo_station`: passed, **NEG OK** (old: 0
    views at the photo station). kitchen2: W324P0, W36P0 (gen 2), W72P0 (gen 3), request 1 holds 5 other positions.
    Older tests pinned: `test_kitchen2_s20.py` and the bridge `BASE` use `z2b_photo_views 0`; `test_kitchen2_s20c.py`
    uses `anchor_mode request` (kitchen2 tests: 7 passed, 1 xfailed). Steps 1 and 2 share one commit (one code change).
    - **Z2b fix found in step 3**: on mexica the first build added no view at the photo station. The trunk's yaw grid
      is 360 / ny (9 steps of 40.0 deg from the photo's 81.3 deg); FOV / 2 = 40.66, so 40.0 fails `yaw_ok`, and 80.0
      has known 0.125 (window 0.30). Fix of the cause, not the threshold: `trunk_extra_dirs` lays level views at
      exactly +-FOV / 2 and +-FOV (deduplicated against the grid; kitchen2's 36 deg grid already holds them, its plan is
      unchanged). mexica then: W41P0 (known 0.457) and, a round later, W81P0. Test
      `test_kitchen2_s20d.py::test_z2b_turns_by_exactly_half_the_fov_off_the_trunk_grid` (kitchen2 at fov_deg 81.3):
      passed, **NEG OK** against dade9e7 (old: 0 views at the photo station).
  - [x] 3 **Runs** (all kept rules on: Z1a, Z2b, Z4, Z5, Z6 default, anchor_mode generation; memguard 3 GB, no
    refusal; `work/s20/runs_s20d.sh mex|k2`, numbers by `work/s20/s20d/show.py`; outputs `work/s20/s20d/{mex,k2}`):

    | | mexica uncapped | kitchen2 A at 24 (max_views 25) |
    |---|---|---|
    | views / stations / generations | 57 / 55 / 20 | 25 / 22 / 9 |
    | requests (export), views per request, mean | 6: 9, 10, 12, 11, 12, 2; 9.33 | 3: 8, 8, 8; 8.0 |
    | not shown empty (share of views) | 0.25 | 0.4583 |
    | views at the photo station | F, W41P0, W81P0 (request 1 holds 7 other positions) | F, W324P0, W36P0, W72P0 (5 others) |
    | coverage x1, pair | **0.8117**, 0.516 (S20b all on 0.5821, S19c 0.8047) | 0.4661, 0.2783 (S20a 0.4769, S20c 0.4350) |
    | rows failing | none (R8 not judged) | R5, R6, R9 |
    | heaps (own b) / by median b | 0 / 7 | 0 / 0 |
    | empty (zone farther than b) | 0.156 (238 m2), worst 2.92 b at (-19.4, -37.6) | 0.575 (126 m2), worst 11.43 b at (-8.9, 13.8) |
    | vppd >= 15: floor 0 / floor 30 | 0.1204 / 0.0593 | 0.2156 / 0.0001 |
    | refused: sky / near / depth; Z1a | 96 / 0 / 0; 99 | 78 / 6 / 13; 0 |
    | plan / total time | 50.3 s / 76.4 s | 4.5 s / 7.7 s |

    - **Target met**: mexica 0.8117 >= 0.75 with all kept rules on (no split by rule needed). Z12 (known per
      generation) gives back S20b's 38 views / 0.5821; Z2b's two level views at the photo station then give band 1
      9 views instead of 3, and the wave reaches the north-west arm.
    - mexica top view `work/s20/s20d/mex/show/s18_top.png`: 55 stations over the centre, the east loop and the
      north-west arm up to y 57 (a few just west of the zone line at x -25 to -30), but the south arm (y < -22) holds
      one station and the north-west tip (y 60-72) none.
    - kitchen2 top view `work/s20/s20d/k2/show/s18_top.png`: 22 stations over the south yard (x -4.3 to 5.5, y -18
      to -8), 4 views at the photo star; the north strip (y > -6) is empty.
    - Z9 on kitchen2: requests pass (3, each >= 6); R9 fails and the empty share is 0.575 (Z8 next).
  - [ ] 4 **Z8 frontier fallback: not started** (stopped at the call budget). Findings for the next worker:
    - Where: `ViewerMould.grow_bands` (viewer_plan.py ~881), when a band ends with `n_band == 0`, and after the last
      band (k > top) while it still adds views. Far cells: columns of the planner's zone (`self.g.walk` finite; the
      zone replaces walk on the planner's grid copy) whose XY distance to every station is > that station's own b.
    - New stations must be appended to the candidate dict C (keys pos, tier, geo, band, b, fov, hag, D; b by
      `spacing_b`, D by `station_depth`, geo by `self.field.at`) and to `self.real_st` / `self.dead_st`; give them
      `band = k` (the current band). `tree_order.check_order` takes the ring from node `ring` when present, so (b)
      holds. Build their B with a variant of `band_B(C, k)` restricted to the new station indices (band_B caches and
      pops per band), then `grow_round` as usual (it applies the known window, Z1a, Z4, Z5 and Y2).
    - Conflict to settle: the normal step is b (`POISSON_R` 1.0) and Y2 refuses any station within 0.5 x mean b in
      3D (`NN_MIN`), so a 1/4 b step is always refused and 1/2 b sits on the edge. Proposed reading: 1/2 and 1/4 of
      the distance from the nearest station to its nearest far cell (that distance is > b, so 1/2 passes Y2).
    - Before numbers: mexica empty 0.156 (worst 2.92 b at (-19.4, -37.6), south arm), kitchen2 0.575 (worst 11.43 b
      at (-8.9, 13.8), north strip); kitchen2's plan stops on "no station" with bands 10-14 empty.
  - [x] 5 **S17-S20 suite** (gain_s19, kitchen2_s20, kitchen2_s20c, kitchen2_s20d, mould_s17, order_zone_s18,
    planner_gate_s18c, prune_gate_s19c, r1_origin_s19c, r7_evenness_s18d, viewer_cover, viewer_plan_s18,
    viewer_plan_s19, viewer_plan_s20; `-m "not blender"`), memguard 3 GB: **53 passed, 1 skipped, 2 xfailed in
    155.9 s**, 0 failed (log `work/s20/s20d/suite.log`). Run before Z8; Z8 changes need the suite again.
  - Left for the next worker: step 4 (Z8, with a test, a negative control and both scenes re-run, empty share
    before / after), then the suite once more, Z7, Z9 (kitchen2 R9 fails at 24).

- Stage S20e (planner worker, 22.12.2026): Z8a, kitchen2 R9, Z7, Z9, suite, from efe3c4b.
  - [x] 1a **Z8a in code** (setting `frontier_fallback`, default true; tree_plan). `ViewerMould.frontier(C, k, info,
    kmax)` at the end of every band k (`grow_bands`), and once more after the bands over every far cell: far cells =
    zone cells (`zone_xy`, saved in `place_trunk`) farther than b (median own b of the stations with a view, as
    `s19_y7pics`) from every such station, during the bands only cells of geodesic band <= k (cells the wave has
    passed; without this limit band 1 chased cells that later bands fill anyway and spent the budget on 0.9 m steps).
    Each station that is the nearest station of a far cell steps toward its own nearest far cell at 1/2, then 1/4 of
    that distance (`Z8_STEPS`), tier 0 on the zone ground; `valid`, `node_ok`, finite field, Y2 + Z1a
    (`spacing_ok`), and the order law (c) as a station rule (refused within ring_m of a visible node of ring <= k - 2;
    the fallback station takes ring k). Rounds as usual (known window, Z4, Z5). Repeats while a step adds views. View
    field `frontier` [source position, fraction, distance]; `viewer.frontier` (steps with refusal counts,
    stations_tried, views, refused_order_c, refused_spacing). Test
    `tests/test_kitchen2_s20e.py::test_z8a_fallback_stations_step_a_fraction_of_the_way_to_the_nearest_empty_cell`
    (kitchen2 A at 25): 1 passed, **NEG OK** against efe3c4b.
  - [x] 1b **Runs** (all kept rules on + Z8a; memguard 3 GB, no refusal; `work/s20/runs_s20e.sh mex|k2`; outputs
    `work/s20/s20e/{mex,k2}`; before = S20d step 3):

    | | mexica before | mexica after | kitchen2 A 24 before | kitchen2 A 24 after |
    |---|---|---|---|---|
    | empty share (zone farther than b) | 0.156 | **0.156** (238 m2, worst 2.92 b at (-19.4, -37.6)) | 0.575 | **0.592** (130 m2, worst 11.91 b at (-8.9, 13.8)) |
    | coverage x1, pair | 0.8117, 0.516 | **0.8117**, 0.516 | 0.4661, 0.2783 | **0.4757**, 0.2144 |
    | views / stations / generations | 57 / 55 / 20 | 57 / 55 / 20 (same plan) | 25 / 22 / 9 | 25 / 23 / 10 |
    | fallback views grown / kept; stations tried; refused by order (c) / by spacing | - | 0 / 0; 7; 386 / 29 | - | 6 / 1; 50; 277 / 19 |
    | requests (export) | 6: 9, 10, 12, 11, 12, 2 | same | 3: 8, 8, 8 | 3: 10, 11, 3 |
    | rows failing; heaps | none; 0 | none; 0 | R5 R6 R9; 0 | R5 R6 R9; 0 |
    | plan / total time | 50.3 / 76.4 s | 55.5 / 90.0 s | 4.5 / 7.7 s | 8.7 / 12.1 s |

    - mexica top view `work/s20/s20e/mex/show/s18_top.png`: the south arm (y -22 to -38) still holds only the one
      station at (-5, -20); nothing was added there.
    - kitchen2 top view `work/s20/s20e/k2/show/s18_top.png`: the north strip (the 5 m wide corridor x -8 to -2.5,
      y -6 to 14) is still empty; the northmost station stands at (1.6, -8).
    - **Z8a does not reach the empty areas. Why, measured** (`viewer.frontier.steps`: band, fraction, stations,
      views, candidate views, first station XY, refusals): (1) the order law (c) (close, mutually visible nodes at
      most one ring apart; ring_m = band width, 12 m on mexica) refuses a fallback station of ring k near any visible
      node of ring <= k - 2, 386 times on mexica and 277 on kitchen2; a 1/2 step is always within ring_m of its
      source, so a frontier can only be stepped from while the wave is within one ring of it. (2) Where (c) let it
      through, the views fail the known window: mexica's one south-arm fallback station (band 3, (-5.9, -22.7)) had
      24 candidate views and none had coarse known >= 0.30 with gain over the floor (no full cast was even tried);
      kitchen2's late steps (bands 7-14, (5.6, -18.7), (10.4, -11.9)) fail on sky (5-6) and the second look (4).
      Which cells the (c) refusals face (the kitchen2 corridor mouth?) is **not verified**.
    - **Proposal for the lead (not made):** a fallback station takes the ring of its source station + 1 and its
      views are exempt from (b) / (c) as the look-back views are from (b) (`look_back` flag), so a frontier can be
      re-entered after the wave moved on; the known window stays. Without such a change Z8 cannot lower the empty
      share on these two scenes.
  - [x] 2 **kitchen2 R9 at 24: why it fails.** R9 is pair share >= 0.35 of all viewer targets; kitchen2 A after Z8a:
    pair share 0.2144, pair share of the covered targets 0.4507, coverage 0.4757 (consecutive overlap >= 0.3:
    0.0833). The pairs on what is covered are fine (0.45 > 0.35); R9 fails because coverage is under half: at the
    covered share 0.45, R9 needs coverage >= 0.78. So R9 is the empty-share problem again (0.592 of the zone farther
    than b, mostly the north corridor), not a pairing rule. No decided rule fixes it: Z8a is blocked as above; Z7 (b_eff,
    step 3) spreads the 24 views and is the next candidate. **Not changed.**
  - [ ] 3 Z7 kitchen2 at cap 24 both ways; [ ] 4 Z9 table; [ ] 5 S17-S20 suite: **not started** (call budget).
  - Left for the next worker: steps 3-5. Z7: `b_eff = max(b, sqrt(A / (2.6 cap)))`; kitchen2 zone A 218.8 m2, cap
    24 -> b_eff 1.873 m, under the median b 2.027 m, so with the scene's median b the spread run equals the plain
    run; applied to each station's own b it raises 10 of the 23 kept stations (measured on `work/s20/s20e/k2`).
    Decide that reading first (per station, in `candidates` / `spacing_b`, is the one that changes anything). The
    suite must run again (Z8a changed the planner; only `test_kitchen2_s20e.py` was run).

- Stage S20f (planner worker, 22.12.2026): Z8b, Z7a, Z9 table, suite, from d6fc3c9.
  - [x] 1 **Z8b** (setting `z8b_behind_wall`, default true; false = S20e's Z8a). `frontier_stations`: a fallback station
    takes its source station's ring + 1 (`z8_ring`, used by `spacing_ok` and as the node's ring in `try_emit`);
    besides Z8a's targets (each source's nearest far cell) the stations nearest the **unseen** far cells step toward
    their nearest unseen far cell (a station nearest a seen gap never targets an area behind a wall otherwise).
    Unseen (`cells_seen`): no `known_prev` coverage cell (hit by the photo or a committed view, the planner's known)
    in the cell's column from one voxel under the zone ground up to cam_height. Target unseen: node and views
    `behind_wall`; `check_order` leaves those views out of (b) (as look-back) and their nodes out of (c)
    (`c.behind_wall_pairs`); `spacing_at` drops the ring clause for them and for pairs with them (F1 = R3, Y2, Z1a
    stay). Target seen: (b) and (c) as a station rule (`order_station_ok`: ring + 1 must be the top ring; no visible
    node within ring_m more than one ring away), counts `refused_order_b` / `refused_order_c`. Test
    `tests/test_kitchen2_s20f.py::test_z8b_fallback_ring_is_source_plus_one_and_behind_wall_views_are_out_of_b_and_c`
    (kitchen2 A at 25: ring = source + 1, a kept behind-wall view, order passes with the flags and fails without
    them): 1 passed, **NEG OK** against d6fc3c9.
    - Runs (`work/s20/runs_s20f.sh k2 mex`, memguard 3 GB, no refusal; outputs `work/s20/s20f/{k2,mex}`):

    | | mexica before (S20e) | mexica after | kitchen2 A 24 before (S20e) | kitchen2 A 24 after |
    |---|---|---|---|---|
    | empty share (zone farther than b) | 0.156 | **0.156** (worst 2.92 b at (-19.4, -37.6)) | 0.592 | **0.601** (worst 12.18 b at (-8.9, 13.8)) |
    | coverage x1, pair | 0.8117, 0.516 | **0.8117**, 0.516 | 0.4757, 0.2144 | **0.4694**, 0.2583 |
    | views / stations / generations; requests | 57 / 55 / 20; 9 10 12 11 12 2 | same plan | 25 / 23 / 10; 10 11 3 | 25 / 23 / 9; 10 7 7 |
    | fallback views grown; behind-wall stations / views kept | 0 | 0; 0 / 0 | 6 | 2; 1 / 1 (N8-Y225P0, ring 3, (1.3, -10.9)) |
    | refused: order (b) / (c) / spacing | - / 386 / 29 | 366 / 47 / 25 | - / 277 / 19 | 267 / 5 / 11 |
    | rows failing; heaps | none; 0 | none; 0 | R5 R6 R9; 0 | R5 R6 R9; 0 |
    | plan / total time | 55.5 / 90.0 s | 38.5 / 62.4 s | 8.7 / 12.1 s | 6.4 / 9.4 s |

    - mexica `work/s20/s20f/mex/show/s18_top.png`: the south arm (y -22 to -38) still holds only the station at
      (-5, -20). Cause (probe `work/s20/s20f/probe_region.py`): at the end 1083 far cells there, 646 unseen, 662 valid
      station points; the fallback reached the arm mouth (-5.9, -22.7) in bands 3-6, but its 24-48 candidate views
      fail the known window (coarse known < 0.30 / `known_lo`), and stepping stops when a step adds no view. Not the
      order law any more: the known window blocks the south arm.
    - kitchen2 `work/s20/s20f/k2/show/s18_top.png`: the north corridor (x -8 to -2.5, y -6 to 14) is still empty;
      the northmost stations stand at y -8. Cause (probe `work/s20/s20f/probe_far.py`): 1192 of its 1530 zone cells
      are far, only 431 are seen, yet only 2 distinct unseen targets ever reached the order test: a straight 1/2 or
      1/4 step from a yard station toward a corridor cell lands in or beside the wall between them (fails `valid` /
      `node_ok` / the field). Z8a's straight step cannot go around a wall; a step along the geodesic field would.
  - [x] 2 **Z7a** (setting `z7a_b_eff`, default true; on only when `max_views` > 0): `ViewerMould.spacing_b` returns
    max(b_i, b_cap) per station, b_cap = sqrt(A_zone / (2.6 cap)), cap = max_views - 1 (the photo is not planned),
    A_zone from `place_trunk` (zone cells x vox^2); every user of the station b sees it (candidates, trunk steps,
    fallback stations, Y2, Z1a); `viewer.z7a` {on, cap, zone_m2, b_cap_m}. Test
    `tests/test_kitchen2_s20f_z7a.py::test_z7a_stations_keep_y2_spacing_by_b_eff_under_a_cap` (kitchen2 A at 25: >= 3
    kept stations have own b under the floor; every kept pair keeps Y2 with b_eff; the report): 1 passed, **NEG OK**
    against 113c42c, but only through the missing report: the Y2-by-b_eff assertion also holds on the old plan
    (behaviour NEG BAD). The Z8b test passes with Z7a on (its fixture is the default).

    | kitchen2 A at 24 (max_views 25), Z8b on | Z7a off (`work/s20/s20f/k2z7off`) | Z7a on (`work/s20/s20f/k2z7`, default) |
    |---|---|---|
    | views / stations / generations; requests | 25 / 23 / 9; 10 7 7 | 25 / 24 / 9; 8 6 10 |
    | coverage x1, pair | 0.4694, 0.2583 | **0.4872**, 0.2872 |
    | empty share (zone farther than b, median own b) | 0.601 | **0.545** |
    | R9 (pair share >= 0.35) | fail, 0.2583 | fail, 0.2872 (of covered 0.5894) |
    | b_cap | - | 1.8726 m (A 218.81 m2, cap 24) |

    - R9 still fails: at 0.5894 pairs on what is covered it needs coverage >= 0.594; Z7a gives 0.4872. The empty
      share by 2 b_eff (Z7's picture check) was not computed (`s19_y7pics` uses the median own b).
  - [x] 3 **Z9 acceptance** (default settings: Z1a, Z2b, Z4, Z5, Z8a + Z8b, Z7a under a cap; numbers by
    `work/s20/s20f/z9.py` from req.json / summary.json / y7pics.json):

    | Z9 item | mexica uncapped (`s20f/mex`) | kitchen2 A at 24 (`s20f/k2z7`) |
    |---|---|---|
    | R1 | pass (0 inside, min clearance 0.515 m) | pass (0.525 m) |
    | R2 | pass ((b) late 0, (c) gap 0, Spearman gen 0.9657) | pass (0, 0, 0.9751) |
    | R3 | pass (0 of 26 close visible pairs > 1 gen apart) | pass (0 of 5) |
    | R4 | pass (0 views out of the window, min known 0.301) | pass (0, 0.314) |
    | R7 | pass (0 pairs < 0.5 b, min nn / b 0.391) | pass (0, 0.503) |
    | R9 | pass (pair share 0.516) | **fail** (0.2872 < 0.35) |
    | R13 | pass (0 over, sky max 0.1489) | pass (0, 0.2338) |
    | R14 | pass (0 over, min median depth 2.1 m) | pass (0, 1.05 m) |
    | heaps | pass (0) | pass (0) |
    | empty share <= 0.05 | **fail** (0.156, worst 2.92 b) | **fail** (0.545, worst 11.81 b) |
    | requests: 2-3, each >= 6 but the last | not judged (uncapped; 6: 9 10 12 11 12 2) | pass (3: 8, 6, 10) |
    | plan time <= 180 s | pass (38.5 s, total 62.4 s) | pass (6.0 s, total 9.0 s) |

    - Fails: empty share on both (mexica: south arm blocked by the known window at its mouth; kitchen2: the north
      corridor behind a wall that straight Z8a steps cannot pass), and kitchen2 R9 (follows from the empty share).
    - **The two coverage numbers.** 0.8516 is the planner's own estimate (`viewer.coverage_plan` in tree.json, the
      same as summary `coverage_plan`, `coverage_after`, `weight_covered_after`): the weighted share (`tW`) of its
      30,000-target plan sample (of 381,800) that its 48 x 27-ray casts covered while planning. 0.8117 is R5's
      coverage x1 (`viewer_cover.tree_measure`, summary `coverage`): the exported tree re-measured on 100,000 uniformly
      sampled targets (seed 0) at 3 tiers, need x 1, every frame at 1280 x 720. Every Status table reports the second;
      the planner's coarse rays and weighted sample read it 0.04 high on mexica (kitchen2: 0.534 against 0.4872).
  - [x] 4 **S17-S20 suite** (the S20d list + kitchen2_s20e, kitchen2_s20f, kitchen2_s20f_z7a; `-m "not blender"`),
    memguard 3 GB, one run: **55 passed, 1 failed, 1 skipped, 2 xfailed in 203.2 s** (log `work/s20/s20f/suite.log`).
    The failure was `test_kitchen2_s20c.py::test_z11_one_hop_views_pass_r4` (no hop view kept once Z7a / Z8b change
    the plan); its fixture now pins `z7a_b_eff` and `z8b_behind_wall` false (S20c's rules, as S20d pinned Z2b). That
    file re-run: 2 passed, 1 xpassed, the same as on d6fc3c9's planner: the N18 xfail already xpassed after S20e's
    Z8a (S20e ran only its own test). The whole suite was not run again.
  - Left: (1) Z8 needs a step along the geodesic field (or a path around the wall), not a straight one, to reach the
    kitchen2 corridor; (2) the mexica south arm is held by the known window at its mouth (no view there has known
    >= 0.30); (3) kitchen2 R9 follows the empty share; (4) splats-1 uncapped and b120 (Z7 both ways, Z9) not run;
    (5) empty share by 2 b_eff not computed; (6) the S20c N18 xfail now xpasses: lift the marker or re-pin.
## Cost notes
- S20f planner worker (about 40 calls): most turns went to finding why Z8b changed nothing (three probe runs: the
  unseen targets were never reached, then the straight step into the wall); a probe that logs every fallback
  target with its seen flag and the reason its station failed, written once in scripts/proto, would have shown
  both causes in one run.
- S20e planner worker (about 43 calls): most turns went to Z8a's first two shapes on kitchen2 (fallback at every
  band over all far cells spent the budget on 0.9 m steps; the ring filter blocked everything) and to the test's node
  ids (pruned nodes are not exported, ids are renumbered: record positions, not ids). Logging the refusal reason of
  every fallback step from the first run, and knowing that the order law (c) is a hard station rule with ring_m = the
  band width, would have shown in one run that Z8a cannot reach a frontier the wave has left.
- S20d planner worker (about 42 calls): most turns went to understanding S20c's request code well enough to put it
  behind `anchor_mode` (one 500-line diff read paid off) and to the Z2b miss on mexica (a trunk-only probe found the
  40.0 vs 40.66 deg grid gap in one run). A trunk-only probe script kept in `scripts/proto` and a note in the agent
  map that the trunk yaw grid is 360 / ny would have saved 2-3 turns; Z8 did not fit in the budget after that.
- S20c planner worker (about 50 calls): most turns went to finding that the empty-space rule starves the first
  request (3 runs and band dumps) and to a test that disagreed with the planner on one station; measuring the photo's
  shown-empty stations per band before writing the request code would have shown the conflict in one run.
- S20b planner worker (about 46 calls): most turns went to the split itself (6 runs plus the instrumented re-runs)
  and to a background run that started while I was editing viewer_plan.py (had to park the edits); a run script with
  named specs from the start and never editing planner code while a run is in flight would have saved 3-4 turns. The
  ring order check (`tree_order.check_order` (b)) is not in the agent map's list of laws; knowing it first would have
  saved the revisit experiment.
- S20a planner worker (about 50 calls): most turns went to reading viewer_plan / mould_plan by slices to find the trunk,
  spacing and cast hooks (6 reads) and to negative controls that came out BAD on the bridge deck (its old plan had no
  extra trunk view and no sky view); kitchen2 from test-bed gave real NEG OK at once. A docs/agent-map.md entry for the
  planner hooks and starting with the kitchen2 scene for tests would have saved 5-6 turns.
