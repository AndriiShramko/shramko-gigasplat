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

## Status
- Stage S20a (planner worker, 22.12.2026): Z6, Z2, Z1, Z4, Z5 in code, each with a test and a negative control against
  28d3755; check runs on mexica uncapped and kitchen2 plan A at 24; the S17-S20 suite.
  - [x] 1 **Z6** `gsd_floor_mm` (tree_plan settings, default 0, mm/px): the viewer planner floors the targets' need at
    it (`viewer_plan.setup_targets`), `viewer_cover.tree_measure` reads it from the tree's settings and `evaluate`
    floors vppd at it; the report adds `vppd15_share_of_covered_floor30` and `coverage_at_detail_floor30` (the mexica
    30 mm/px, `vc.GSD_FLOOR_M`). Test `tests/test_viewer_plan_s20.py::test_z6...` (bridge deck: vppd >= 15 share
    with the floor at 30 is below the share without it): 1 passed; **NEG OK** against 28d3755.
  - [ ] 2 Z2 photo station
  - [ ] 3 Z1 heaps
  - [ ] 4 Z4 sky, R13
  - [ ] 5 Z5 walls, R14
  - [ ] 6 check runs: mexica uncapped, kitchen2 A at 24
  - [ ] 7 S17-S20 suite

## Cost notes
