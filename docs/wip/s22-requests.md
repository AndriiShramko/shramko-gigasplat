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
  - [x] Touched suites (test_chains_s21, test_z13d_s21, test_zone_reach_s21, test_viewer_plan_s20, test_kitchen2_s20,
    memguard): 13 passed, 2 failed, both from the new export, now fixed in the tests: the L chain test asserted
    S20 Z12's one-request-per-rung export (now sets `request_packing: z12`); the kitchen2 Z2 test (gen 2 away from
    the photo) failed because the copy check drops kitchen2's first gen-2 view `N1-Y3P0` (0.574 of its hits in the
    photo) and gen 3 is renumbered gen 2 (it passed on daa7b64; fixture now `copy_drop: false`, the growth rule is
    what it tests). After the fix: 4 passed. Not run: the other S20 suites (s20c-f, cover), the full suite.
  - [x] 2b + 3 **Runs and table** (`work/s22/runs.sh`, memguard 3 GB, no refusal; rows by `work/s22/table.py`;
    "cap N" = `max_views` N + 1; views = with the photo, targets in brackets; R5 coverage x1; empty = zone share
    farther than b from a station, `s19_y7pics`):

    | row | coverage x1 | empty share | views (targets) | requests (sizes; context frames) | sky max | copy flags (dropped) | R9 pair share |
    |---|---|---|---|---|---|---|---|
    | mexica uncapped | 0.7804 | 0.126 | 54 (53) | 2 (32, 21; 1, 11) | 0.1883 | 0 | 0.495 pass |
    | mexica cap 32 | 0.6112 | 0.214 | 33 (32) | 1 (32; 1) | 0.1883 | 0 | 0.3552 pass |
    | mexica cap 32, ring 12 m | 0.6193 | 0.211 | 33 (32, 1 ring) | 1 (32; 1) | 0.1883 | 0 | 0.3625 pass |
    | kitchen2 cap 24 | 0.477 | 0.532 | 24 (23) | 1 (23; 1) | 0.2338 | 1 (1) | 0.2857 fail |
    | kitchen2 cap 32 | 0.5221 | 0.322 | 32 (31) | 1 (31; 1) | 0.2338 | 1 (1) | 0.3459 fail |

    - S21c reference for mexica: 0.7804 / 0.126 / 54 views; the uncapped row reproduces it exactly (packing and the
      copy check change no view on mexica: 0 flags). The cap costs mexica 0.169 coverage and 0.088 empty share.
    - kitchen2's one copy flag is `N1-Y3P0`, known1 0.574 against the photo (heading rule: none); dropped, so cap 24
      exports 23 targets and cap 32 exports 31.
    - **Ring at 12 m on mexica: 1 of 6 ring views placed**; 4 refused by spacing (the wave already flies at about
      5-15 m, so a wave station stands within spacing of each ring point), 1 by the gain floor. The ring view takes a
      wave slot under the cap: coverage +0.008, empty -0.003. No rung, no climb (`viewer.chains.ring.direct`).
  - [x] 4 **Empty areas, `known_lo` 0** (one run each, default unchanged):

    | row | coverage x1 | empty share | sky max | R9 | stations in the empty area | worst empty |
    |---|---|---|---|---|---|---|
    | mexica cap 32 | 0.6112 | 0.214 | 0.1883 | 0.3552 pass | bulb (y -35..-22): 0 | 4.46 b at (-18.2, 72.2) |
    | mexica cap 32, `known_lo` 0 | **0.7583** | 0.194 | 0.2454 | 0.3747 pass | bulb: **4** ((-15.8, -32.8), (-11.6, -28.6), (-5.3, -28.6), (-3.2, -26.5)) | 4.20 b at (-8.3, 72.8) |
    | kitchen2 cap 32 | 0.5221 | 0.322 | 0.2338 | 0.3459 fail | east yard (x 6..12): 4 | 2.86 b at (11.8, -16.2) |
    | kitchen2 cap 32, `known_lo` 0 | 0.5225 | **0.234** | 0.2446 | 0.3361 fail | east yard: 5 | 2.56 b at (11.8, -4.8) |

    - Without the lower bound the same 32 views spread out: mexica +0.147 coverage and the bulb gets 4 stations;
      kitchen2 coverage is flat but the empty share falls 0.088. Sky max rises to 0.245 on both (still under Z4's
      0.25). Plan time mexica 53 s -> 78 s. Copy flags unchanged (mexica 0, kitchen2 the same `N1-Y3P0`).
  - [x] 5 **Pictures** (looked at each):
    - `work/s22/mex32/show/s18_top.png`: the 32 views stop at y about -20 in the south and y about 41 in the north;
      the south-arm bulb (y -22..-35) and the whole north arm (y 45..72) have no station.
    - `work/s22/mex32ring/show/s18_top.png`: the same plan with the one ring view (13·1) at about (-8, -3) beside the
      trunk, with 3 red visible pairs to generations 1 and 4: the ring point snapped into the wave, not outside it.
    - `work/s22/k2_32/show/s18_top.png`: 31 targets reach x about 9.4 in the east and y about -21.7 in the south; the
      corridor north of y -2 and the east edge x 10-12 have no station.
    - `work/s22/mex32ring/show/s22_oblique.png` (`work/s22/oblique.py`): the red ring view stands among the upper wave
      stations at their height and looks inward and down; the wave already flies at the ring's height, which is why
      the other ring points failed spacing.
  - **For the lead:** (a) `known_lo` 0 under cap 32: mexica 0.6112 -> 0.7583, kitchen2 empty 0.322 -> 0.234, sky
    under 0.25 (default not changed); (b) the ring at 12 m adds 1 view on mexica because the wave is already at that
    height: a higher h, or ring stations exempt from spacing against wave stations, would be the next setting.
  - Left: the full suite and browser checks (lead); the other S20 suites (s20c-f) were not run after the default
    change (chains off, packing, cap 33) and may assert the old request sizes.

## Cost notes
- S22 planner worker (about 52 calls): most went to the runs and waiting for them (7 plans, the suites, 6 wait or
  table calls) and to the oblique picture (3 draws: wrong grid layout, then the view keys `yaw_deg` / `pitch_deg`);
  reading one tree.json view's keys and the grid's `dist` layout before writing the picture script would have saved
  3 calls, and putting the table and the pictures into the run script would have saved the polling calls.
- S22b worker (22.12.2026): the planner part took ~25 calls, most on the 6 failing S20 suites (run, run on 82f7704,
  pin, rerun: ~2 min each). Cheaper: run every suite that plans with default settings in the stage that changes a
  default (S22 left s20c-f), and pin the fixtures to named settings from the start.

## S22b

Lead decision Z14b (written into `z13-ladder.md` after Z13e): the known-share lower bound is off by default.

### Status
- Stage S22b (worker, 22.12.2026), from 82f7704. Runs: `work/s22b/run.sh t1 neg suites` (memguard 3 GB).
  - [x] 1 `known_lo` default 0 in code (`tree_plan` settings `"known_lo": 0.0`; None = 0.30 as before; commit
    7a1923a). Test `tests/test_known_lo_s22b.py` (slow, 83 s, memguard peak 2.76 GB): the default mexica plan (cap 32,
    one request) has stations in the bulb (y -35..-22) and coverage x1 >= 0.74: **1 passed**, printed coverage 0.7583,
    33 views, bulb (-3.2, -26.5), (-11.6, -28.6), (-5.3, -28.6), (-15.8, -32.8) (= S22's `known_lo` 0 row).
    **NEG OK against 82f7704** (1 failed; tree_plan.py and viewer_plan.py swapped). Log `work/s22b/t1.log`, `neg.log`.
  - [x] 2 S20 suites (s20c, s20d, s20e, s20f, s20f_z7a, cover, viewer_cover) under the new default, memguard:
    13 run, 6 failed, 7 passed (`work/s22b/suites.log`). The 6 run again on 82f7704 (`old6_full.log`): 3 passed there,
    3 failed there too.
    - Pinned (they test a mechanism of the 0.30 bound or of S20's request forming, which stays as a setting):
      `test_kitchen2_s20c` fixture `known_lo` 0.30 (Z11 one-hop views pass R4); `test_kitchen2_s20d` `plan_d`
      `request_packing` "z12" + `known_lo` 0.30 (Z12 per-generation requests: [23] under Z14 packing, then R4 with 4
      views under 0.30), and its Z2b half-FOV plan `known_lo` 0.30; `test_kitchen2_s20e` fixture `known_lo` 0.30 (Z8a
      fallback stations: none needed without the bound). After pinning: s20c + s20d 5 passed, 1 xpassed
      (`test_z11_every_station_shown_empty_by_earlier_requests`, an xfail of S20c, now passes), s20e passed
      (`pin1.log`, `pin2.log`).
    - **Failing, not pinned** (fail on 82f7704 too, and still fail with all four old settings pinned: known_lo 0.30,
      chains on, packing z12, copy_drop off; so no old default explains them; not bisected further):
      `test_kitchen2_s20f::test_z8b_...behind_wall...` (old code: `frontier.behind_wall_views` 0; new: behind-wall
      views counted but none exported) and `test_kitchen2_s20f_z7a::test_z7a_...` (`viewer.z7a.b_cap_m` 1.728 against
      sqrt(zone area / (2.6 x 24)) = 1.873 from the reported zone area: the cap floor and the reported zone disagree).
    - **R4 under the new default**: R4 judges every view against the constant `KNOWN_LO` 0.30, not the setting, so
      the default mexica plan fails R4 (S22 `mex32_lo0`: R4 false, it passed at 0.30); kitchen2 fails R4 either way.
      Not changed (a requirement row is the lead's).
  - [x] 2b Z14 default plans for the Blender show (`run.sh plans`, no `--set`): `work/s22b/mexica_z14` coverage
    0.7583, 32 targets, 1 request, bulb 4 stations, sky max 0.2454; `work/s22b/kitchen2_z14` coverage 0.5225, 31
    targets, 1 request, copy check dropped 1 (`N1-Y3P0`, known1 0.574 against the photo).
  - [x] 3 Pushed growth-planner (this commit).
