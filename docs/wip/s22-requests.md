# S22: requests by the paid evidence T2b and T2c (lane S22, planner)

## Decision
### Z14 (lead, 22.12.2026): requests by the paid evidence T2b and T2c
T2c settled it: one joint request keeps views consistent with each other (far agreement 0.68 against 0.21 across 3
requests), and per-request rescaling does not change that.
1. **Pack into as few requests as possible.** Request 1 takes up to 32 targets (the returnDepth limit) with the photo
   as context. Further requests are made only when the plan has more than 32 views; each takes the photo plus the 10
   earlier views that overlap its targets most (11 context frames at most). The planner's generation order only
   places views; it no longer cuts requests. Z12's per-generation request forming is replaced at export.
2. **The default cap is 32 views,** so a world is one coherent request. Uncapped stays available, and the report
   shows both.
3. **Copy check in the export check** (T2b rule): flag a view when one context frame shows half of it, or when it
   shares a context frame's heading within 5° at short range. A flagged view is moved or dropped before any paid send.
4. **Chains off by default** (Z13e 1). The goal ring, when on, places its views directly (Z13e 2): no climb, no
   rungs, in the request with the most context.

### How it is built (worker, S22)
- **Packing** (`viewer_plan.pack_requests`, `ViewerMould.pack`, used by `form_requests` when `request_packing` is
  "z14", the default in generation mode; "z12" = S20's forming; request mode unchanged): targets in placement order,
  `request_targets_max` (32) per request; request 1 context = the photo; a later request = the photo + the
  `request_context_max` (10) views of earlier requests with the most hit cells (`hu4`) among its targets' hit cells
  (zero overlap left out). Tree `requests[k].context` lists them; `viewer.export.context_frames`.
- **Copy check** (`viewer_plan.copy_flags`, `ViewerMould.copy_check`, in `make_generations` before the generations):
  a target is flagged when one of its context frames (the photo included) holds >= `copy_known1` (0.5) of its hits,
  or looks within `copy_heading_deg` (5°) of its direction from within 1/3 of the frame's median depth (short range =
  the one-image move, `chain_step_m`). `copy_drop` (default true) drops the flagged views (reason "copy"), renumbers
  and packs again (at most 5 rounds). Report: `viewer.export.copy`, `copy_flagged`, `copy_flags` (first 60).
- **Defaults**: `VIEWER_DEFAULTS.max_views` 33 (32 generated views + the photo; "cap N" below = `max_views` N + 1, as
  in S21), `chains` false. Ring: `goal_ring_climb` false = `ring_direct` (each ring view at its ring station, band of
  the nearest station, one final generation, placed last so packing puts it in the last request); ring views are
  fixed in pruning and kept whole by the budget cut (they count against the cap; the wave gives way).
- **Step 4 switch**: setting `known_lo` (None = 0.30; 0 = no lower bound), read as `self.known_lo` everywhere the
  viewer planner used `KNOWN_LO`.

## Status
- Stage S22 (planner worker, 22.12.2026), from daa7b64.
  - [x] 1 Export packing and the copy check, and 2 the defaults in code (one commit: both touch the same settings
    block). Tests `tests/test_requests_s22.py`: `test_pack_requests_context` (40 fake views: 32 + 8, request 2 context
    = the 10 most overlapping views 22..31), `test_copy_flags_rule` (heading 3° at 1 m against depth 9 m flagged;
    0.6 of hits in one frame flagged; same heading at 5 m and 0.4 share not), `test_kitchen2_cap32_one_request`
    (kitchen2 `max_views` 33: one request, context photo only, every flagged view dropped),
    `test_ring_direct_kept_under_cap` (open room 24 x 16 x 3 m with a 10 m pole so the grid reaches h 6 m; cap 12:
    ring views kept, no rung, last request): **4 passed; NEG OK against daa7b64** (all 4 fail on the old code:
    2 import errors, kitchen2 several requests, ring 0 views kept). Measured on the room: 2 of 4 ring views placed,
    the other two refused by the gain floor (they add no new cell); the copy check dropped 1 view.
    `test_chains_s21` and `test_z13d_s21` now set `chains: true` (they test the chain code, which stays).
  - [ ] Touched suites (test_chains_s21, test_z13d_s21, test_zone_reach_s21, test_viewer_plan_s20, test_kitchen2_s20)
    after the change: not run yet.
  - [ ] 2b mexica with `goal_ring` at h 12 m and cap 32 (in step 3's table).
  - [ ] 3 Runs and table. [ ] 4 Empty areas with `known_lo` 0. [ ] 5 Pictures.

## Cost notes
