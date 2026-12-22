# Lane pilot-checks: checks for generated views before the first paid request

Branch `pilot-checks` from web-import 82d024f. Brief (22.12.2026): detectors for copies, doubled surfaces, new objects
and depth / colour disagreement on posed RGBD frames (web-import `cameras.json`), calibrated on the World Labs walks
we already own: «тест 2» (`web-import/work/web_t2`, 11 frames) and mexica (`web-import/work/web`, 65 frames). No
network to World Labs, no paid call. Python `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8`,
heavy runs under `-m gigasplat.memguard --limit-gb 3 --min-free-gb 2`.

## Status

P0e (22.12, a view compared with nothing must not count as accepted):
- [x] 1. Verdict `unchecked` (no pair with overlap >= 0.2 both ways, no defect found): `use_for_context` and `use_for_fusion`
      False, counted apart, exit code 0. In gen_checks, request_report, drift_study (kept on the old pairs to reproduce the
      bought verdicts); calibrate_gen_checks needs nothing. `tests/test_unchecked.py` (synthetic floor), 6 of 7 fail on 8795f95.
- [x] 2. `scripts/qa/calibrate_turn.py` (pairs, plants, own, bought, fit) -> `gigasplat/qa/gen_thresholds_geometry.json`: free
      space and front regions of one-sided pairs, any turn, as a veto. See "One-sided pairs (P0e)".
- [x] 3. Re-score of the three requests (`scripts/qa/rescore_requests.py`, `work/qa/rescore/table.json`), pictures looked at.
- [x] 4. Planner guarantee (`scripts/qa/plan_checkable.py`, `work/qa/turn/plan_k.json`, `plan_k_now.json`).
- [ ] For the lead: the runner files below need the new state; colour at turns >= 60 deg (K45, K47 failed on it alone); 19 of
      the 48 accepted views were compared only with views of their own request. report.html not opened in a browser.

P0d (22.12, why do requests fail more and more; brief: colour drift, depth scale, counterfactual, thresholds, context):
- [x] 1. `gigasplat/qa/drift.py` (pair observations on the same surface, robust joint solution against the photo,
      `apply`; not wired into a runner) + `tests/test_drift.py` (planted gain / scale recovered).
- [x] 2. `scripts/qa/drift_study.py` (stages solve, cf, tied, plants, mexica, tables, page) -> `work/qa/drift/`: drift.json,
      drift.html (self-contained), fixes.jpg; the eye review is `work/qa/drift/findings.json`. Raw re-run reproduces the
      16 bought failures. 12 tests in tests/test_drift.py, negative control inside the suite.
- [x] 3. Findings and recommendation: "Drift (P0d)" below. drift.html not opened in a browser.
- [ ] For the lead: the paid test (iii) below; whether a runner should put the judging partners into the context.

P0c (22.12, noise filters; brief: far / sky limit, angle cap, recalibration, self-contained report):
- [x] 1. Far limit in gen_checks (PIX far_k: free space / doubled / new objects skip source pixels deeper than
      far_k x the frame's median confident depth). t2 sweep far_k none / 4 / 6 / 8 / 10 (`work/qa/sweep_t2.log`):
      6 chosen (see "Noise filters").
- [x] 2. Angle cap (PIX max_axis_deg 60, every detector, the cone of both frames; the cone is the frame for overlap
      and shares; copy statistics on the whole co-visible part). Mexica sweeps A / B / C (`work/qa/sweep_mx*.log`).
- [x] 3. Recalibrated (`work/qa/calib_p0c.log`, `work/qa/calibration_p0c/`, same plant pairs as P0), both reports
      re-run. Tests: 20 passed (`work/qa/pytest_p0c.log`); NEG OK vs 7ae99f2 for gen_checks.py + request_report.py,
      5 new tests failed on the old code (`work/qa/neg_p0c.log`; in_cone / angle-cap tests by AttributeError, far,
      wide-border and report tests by AssertionError). The near-object guard test passes on the old code by design.
- [x] 4. report.html self-contained: pictures inlined as data URIs, inline CSS; both reports 6 pictures, 0 "http",
      0 absolute paths (grep), ~3.9 MB each. Not opened in a browser.

Open (for the lead; the lane's steps are done):
- [ ] The angle cap drops the real mexica 040 x 056 (canal water on 056's border): its in-cone mutual overlap is
      below 0.2, so it is no longer a checked pair (free space 0.204 there, would fail).
- [ ] Mexica frame fails 17 -> 19 although clean pair fails dropped: 460 checked pairs (391 before) and 7 known
      000 pairs (4 before) now blame more frames; the 6 worst pairs (the pictures) are all 000 x 051..058.
- [ ] Provisional levels: scale |log s| warn 0.10 / fail 0.22 from t2 only; L1 warn 0.15 at 16px_10pct from two
      scenes; the narrow pair thresholds from 17 checked pairs. Recalibrate when real requests exist.
- [ ] Mexica's L2 against photo 000 means little until web-import fixes 000's 36.87 deg pose (4 scale fails there).
- [ ] report.html not opened in a browser (checked: verdict.json, the pair PNGs, `Review:` blocks present).

Done (P0b, 22.12):
- [x] 3b. Worst-pair review, final thresholds (phrases also in `work/qa/review_notes_*.json`, shown in the HTML):
      t2 007 x 009 new_object 0.65 % (fail 0.57 %): real but small, background trees right of the giant stem in
      007 land where 009 shows haze ~6 x farther. t2 009 x 010 free_space 0.140 (fail 0.137): noise, sky haze 28 %
      nearer in 009 (generated sky depth follows the camera); separator: far / sky layer out. t2 008 x 009 doubled
      3.62 % (fail 3.55 %): real marginal drift, cap underside / stem 17-79 % nearer in 008, same colour. Mexica
      000 x 059 / 011 / 038 (the 3 worst): real, the known 000 pose defect. Worst without 000: 040 x 056 free_space
      0.238, real (canal water takes the reflected buildings' depth in 056); 008 x 051 doubled 7.4 %, mostly noise
      of the 144 deg border (separator: off-axis cap).
- [x] L1. `gen_checks.fb_agree` (MVSNet forward-backward: ref pixel -> src with ref depth, src bilinear depth back
      -> ref; px in full-resolution pixels via Frame.px_scale) and per-frame `multiview` in run() (share of
      confident pixels supported by >= 2 other frames, settings ref_1px_1pct, 4px_3pct, 8px_5pct, 16px_10pct).
      Calibrated loose = 16px_10pct, warn < 0.15 (report only warns: new ground legitimately has no support).
- [x] 5. NEG in the suite: `test_disabled_detector_misses_its_defect` (6 cases: each detector monkeypatched blind,
      its planted case raises AssertionError). Doubled case raised to box 0.25..0.75 x 1.5: free_space 0.195 ->
      fail with thresholds unchanged (0.3..0.7 read 0.1265 = warn), so clean pairs gain no fail. 14 passed; NEG OK
      for the L1 / L2 tests against 07fa3dc.
- [x] L2 + 4. `scripts/qa/request_report.py REQUEST [--earlier ..] [--photo ..] [--out ..] [--notes ..]` ->
      `report.html`, `verdict.json` (per frame pass / warn / fail, reasons, use_for_context / use_for_fusion, depth
      scale vs photo, L1 support), `gen_checks.json`, `pairs/*.png` (regions boxed). Blame rule: a failing pair
      blames the request frame against an earlier frame, inside the request the frame with the larger fail share of
      its checked pairs (tie: both); unblamed -> warn. L2 `gen_checks.depth_scale` (median shift of log ratios from
      s = 1 inside a x1.2 window; shared = not > 1.2 s behind). Runs: t2 `work/qa/report_t2` (5 s), mexica
      `work/qa/report_mexica` (`web@1-64 --earlier web@0`, 73 s, peak 0.68 GB).

Done:
- [x] 1. `gigasplat/qa/gen_checks.py` (detectors, per pair / per frame scores and verdicts, heat-map pictures of the
      worst pairs; CLI `python -m gigasplat.qa.gen_checks SPEC [--earlier SPEC..] --out DIR`) and
      `gigasplat/qa/plant.py` (planted defects on real frames).
- [x] 2. `tests/test_gen_checks.py`, t2 frames 004-006: untouched 004 x 005 passes every detector and 004 x 006 the
      copy detector; pasted object -> new_object fail with its region on the paste; surface pushed x1.5 -> doubled
      fail (004 in front) and free_space >= warn; 006 given 004's content -> copy fail; 005 turned 30 deg ->
      geometry and colour fail. 6 passed; NEG OK against web-import (module absent). Skips without the t2 frames.
- [x] 3. `scripts/qa/calibrate_gen_checks.py` -> `gigasplat/qa/gen_thresholds.json` (date, sources, method,
      profiles narrow = t2, wide = mexica). Run: memguard limit 3 GB / 2 GB free, peak 0.66 GB, 51 s; full numbers in
      `work/qa/calibration/calibration.json`, log `work/qa/calib_run3.log`. Mexica frame 000 excluded from clean
      (known 36.87 deg pose defect, web-import T3 pose 3): its 4 checked pairs all fail.

## Calibration (2026-12-22, checked pairs = mutual co-visible overlap >= 0.2)

P0 numbers (no filters). gen_thresholds.json now holds the P0c levels (far_k 6, cap 60): see "Noise filters".
t2: 55 pairs, 51 overlapping, 17 checked, 10 planted pairs. Mexica: 2080 pairs, 1507 overlapping, 395 checked (391
clean), 12 planted pairs. Planted: object 0.5 x local depth in the centre, centre surface x1.5, exact copy, 30 deg turn.

| metric | narrow warn / fail | t2 clean p50 / p99 | planted p10 | planted fail | wide warn / fail | mexica clean p50 / p99 | planted p10 | planted fail |
|---|---|---|---|---|---|---|---|---|
| depth_med_rel | 0.080 / 0.184 | 0.034 / 0.105 | 0.324 | 100 % | 0.140 / 0.193 | 0.074 / 0.182 | 0.204 | 91 % |
| depth_share10 | 0.405 / 0.610 | 0.137 / 0.523 | 0.711 | 100 % | 0.691 / 0.868 | 0.353 / 0.868 | 0.770 | 55 % |
| colour_l1 | 0.071 / 0.099 | 0.048 / 0.074 | 0.132 | 100 % | 0.162 / 0.180 | 0.103 / 0.180 | 0.138 | 9 % |
| ssim (low bad) | 0.487 / 0.269 | 0.717 / 0.804 | 0.093 | 100 % | 0.107 / 0.081 | 0.271 | 0.025 | 27 % |
| freespace_share | 0.124 / 0.137 | 0.042 / 0.137 | 0.082 | 40 % | 0.114 / 0.152 | 0.045 / 0.152 | 0.113 | 67 % |
| doubled_share | 0.033 / 0.036 | 0.007 / 0.036 | 0.035 | 90 % | 0.031 / 0.047 | 0.004 / 0.047 | 0.025 | 50 % |
| new_share | 0.001 / 0.006 | 0.000 / 0.006 | 0.006 | 90 % | 0.017 / 0.026 | 0.000 / 0.026 | 0.003 | 25 % |
| copy_score | 0.087 / 0.174 | 0 / 0 | 0.348 | 100 % | 0.174 / 0.347 | 0 / 0 | 0.695 | 100 % |

Reading: on t2 (68 deg) every detector separates its planted defect from the clean pairs (clean fail rate 0-6 %:
1 of 17 pairs). On mexica (144 deg, frames only roughly agree) geometry and copies separate, colour / ssim / new
objects do not at this defect size: the generator's own noise floor is as high as the planted defect. t2 has only 17
checked pairs: its p95 and p99 are 1-2 pairs, the narrow thresholds are provisional until more requests exist.

## Noise filters (P0c, 2026-12-22)

Probe (`work/qa/probe_far.log`, clean checked pairs, share of tested pixels that read free space): t2 by depth / frame
median 0-1 0.012, 1-2 0.038, 3-6 0.07, > 6 0.47 (0.4 % of the pixels, 7 % of the hits; planted defects 0 hits
there); t2 frames' p99 / p50 depth 3.7-6.8. Mexica by angle off-axis 0-30 deg 0.012, 55-60 0.028, 60-65 0.038,
65-70 0.045, > 70 0.058 (regions 0.005 -> 0.036); mexica's far layer is mostly below conf 0.3 already.
- far_k 6: the knee of the t2 hit rate and ~ each frame's p99; a multiple of the frame's own median because generated
  sky depth follows the camera (a fixed scene depth would cut near frames' ground or keep far frames' sky). t2 sweep:
  4 lost a doubled plant (8/10), 8 and 10 kept 009 x 010 at fail. No change on mexica (22 / 391 either way).
- max_axis_deg 60: the only cap where no pair-level detection drops (sweep A: 70 / 65 / 60 / 55 -> clean fail 26 / 22
  / 21 / 23; 65 lost a colour plant, 55 lost doubled plants). Sweep B ("checked" on the whole frame) and C (plus >= 10 %
  tested) kept pairs whose in-cone overlap is tiny: free space 0.4..1.0 on few pixels, free-space detection 4/12 and
  1/12; so the cone is the frame. Copy statistics stay on the whole co-visible part (A lost a copy plant at 60).

| pair level (verdicts) | t2 before | t2 after (far 6) | mexica before | mexica after (far 6, cap 60) |
|---|---|---|---|---|
| clean checked pairs failing | 3 / 17 | 2 / 17 | 22 / 391 (5.6 %) | 21 / 453 (4.6 %) |
| pasted -> new_object | 9 / 10 | 9 / 10 | 3 / 12 | 8 / 12 |
| pushed -> doubled / free_space | 9 / 10, 4 / 10 | 9 / 10, 7 / 10 | 5 / 12, 7 / 12 | 10 / 12, 10 / 12 |
| copy -> copy | 10 / 10 | 10 / 10 | 12 / 12 | 12 / 12 |
| turned 30 -> geometry / colour (turned pairs often not checked) | 6 / 10, 6 / 10 | same | 4 / 12, 2 / 12 | 5 / 12, 5 / 12 |
| review pairs | 009 x 010 fs fail; 007 x 009 new fail; 008 x 009 dbl fail | 009 x 010 warn; others fail | 008 x 051 fail; 040 x 056 fail | 008 x 051 warn; 040 x 056 not checked |

Metric level (planted raw scores over the new fail levels, mexica): depth_med_rel 91 -> 67 %, depth_share10 55 -> 42 %
(both drop: the cap removes most of a turned frame's overlap), colour_l1 9 -> 33 %, ssim 27 -> 67 %, freespace 67 ->
92 %, doubled 50 -> 92 %, new 25 -> 67 %, copy 100 %. t2: freespace 40 -> 70 %, the rest unchanged.
Reports: t2 frames pass / warn / fail 2 / 7 / 2 -> 2 / 8 / 1 (009), pairs 11 / 4 / 2 of 17; mexica 14 / 33 / 17 ->
17 / 28 / 19, pairs 360 / 72 / 28 of 460 (`work/qa/report_t2/report.html`, `work/qa/report_mexica/report.html`).

## L1 / L2 (2026-12-22)

| | t2 (11 frames) | mexica (001-064 + earlier 000) |
|---|---|---|
| frames pass / warn / fail | 2 / 7 / 2 (009, 010) | 14 / 33 / 17 |
| checked pairs pass / warn / fail | 11 / 3 / 3 | 311 / 58 / 26 |
| copy share (fail; warn or fail) | 0; 0 | 0; 0 |
| L2 scale vs photo 000: measured, median, range | 10, 0.986, 0.833 .. 1.058 | 30 of 64, 0.993, 0.819 .. 1.554 |
| L2 median p95 abs log ratio | 0.509 | 0.538 |
| L1 median share ge2: ref 1px/1% / 4px 3% / 8px 5% / 16px 10% | 0.082 / 0.266 / 0.386 / 0.594 | 0.105 / 0.368 / 0.514 / 0.672 |
| L1 min over frames at 16px_10pct | 0.259 | 0.212 |

t2 005 turned 30 deg (added to the walk): L1 ge2 0.002 / 0.012 / 0.025 / 0.057. Scale plants (t2 005 vs 004, all
depths x 1.5 / x 1.2 / x 0.7): s 1.339 / 1.132 / 0.781; the median shift under-reads large scales. Two estimators
rejected on t2: a plain median over "not hidden" drifts low (004 0.87, 005 0.83) and the two-direction one reads
010 as 1.98 because generated sky depth follows the camera. Mexica fails: 4 frames vs 000 (its pose; 011, 038, 059 only there), 4 scale
fails vs 000, 001 fails 4 / 4 pairs (geometry, colour).

## Facts

- Working resolution 320 px wide (t2 and mexica: 320 x 180); colour block mean, depth and confidence block centre;
  confident = conf >= 0.3. Depth is z-depth (pose_check's convention).
- Overlap is co-visible: a pixel that lands > 20 % behind the other frame's surface is hidden there and not tested
  (first version counted it: t2 004 x 010, 27 units apart, read median depth error 3.16 from legal occlusion).
- Free-space violation (Merrell 2007): the source surface lies in front of what the other frame sees along the ray
  by more than front_thr = clip(4 x the direction's median |rel|, 0.1, 0.3); the other frame looks through it, never
  a legal occlusion. freespace_share = its pixel share; its connected regions (3 x 3 opening, >= 0.2 % of the frame)
  are new objects when the region's median colour difference > max(0.12, 2 x the direction's median), else doubled.
  A fixed 20 % threshold missed a near-ground pasted object seen from 5 units behind (17 % in the other frame).
- Copy = direct NCC (80-px greys) >= 0.8 while the warp predicts motion >= 2 % of the width; score = direct NCC minus
  NCC after the depth warp. Clean pairs: 0 on both scenes (no pair reaches NCC 0.8 unwarped).
- Profile by median HFOV of the frames under test: > 100 deg = wide (mexica thresholds), else narrow (t2).

## Drift (P0d, 2026-12-22)

88 frames: photo, 10 web frames, requests 1 / 2 / 3 part 1 (28 + 28 + 21 views; failed 1 / 6 / 9).

| | request 1 | request 2 | request 3 part 1 |
|---|---|---|---|
| failing / checked pairs | 1 / 53 = 1.9 % | 10 / 113 = 8.8 % | 16 / 86 = 18.6 % |
| checked pairs per view, mean (median; views with none) | 2.93 (3; 6) | 5.11 (4; 3) | 5.33 (4; 4) |
| failed views, all earlier frames (11 / 38 / 59) | 1 (3.6 %) | 6 (21.4 %) | 9 (42.9 %) |
| failed views, 11 random earlier frames (2000 draws, 95 %) | 1.0 (3.6 %) | 2.6 (9.2 %; 0..5) | 4.0 (19.2 %; 2..7) |
| fail on 1 / 2 random checked partners per view | 0.8 / 1.9 % | 7.9 / 13.5 % | 22 / 33 % |
| pairs, partner in the request's context | 1 / 24 | 2 / 46 | 4 / 34 |
| pairs, partner not in the context | none checked | 8 / 37 | 8 / 26 |
| pairs inside the request | 0 / 29 | 0 / 30 | 4 / 26 |
| failed views judged by context + own request only | 1 | 2 | 6 |
| colour gain on the same surface, median (well-tied views) | 1.09 (11) | 0.97 (20) | 0.91 (16) |
| target against its own context (step), median | x1.15 | x0.98 | x0.99 |
| red / blue against the photo (surface distance removed) | 1.18 (1.15) | 1.31 (1.23) | 1.45 (1.32) |
| depth scale, median (range) | 1.000 (0.979..1.026) | 0.990 (0.974..1.015) | 0.991 (0.973..0.999) |

- Not the drift: failed views raw 16, colour corrected 19, depth corrected 21, both 23; the same with only well-tied
  views corrected; corrections shuffled between views 21 / 22 / 32. No failed view is rescued. Two failing pairs (p1/18,
  p2/02 x web/001) pass with a depth correction made without them, but the view then fails against the photo.
- Context: in 7 / 104, not in 16 / 63 (Fisher p 0.001; difference 0.187, 95 % 0.043..0.359 with whole views resampled); holds
  for overlap < 0.3 and >= 0.3, rotation < 45 and >= 45. Observational: which frames are left out is not random.
- 8 of the 16 fail on one pair only: p1/18 (of 6), p2/02 (10), p2/10 (5), p2/18 (4), p3/02 (17), p3/07 (4), p3/15 (2),
  p3/19 (14).
- By eye: 6 content / depth conflicts with a frame outside the context (p2/04, 06, 10, p3/04, 09, 13), 4 colour-only on ground
  detail at another angle (p3/07, 14, 15, 18), 3 small sky / border objects against a context frame (p2/18, p3/02, 19), 3
  depth shapes of background objects near the photo, 13-15 % off (p1/18, p2/01, 02).
- His path, same surfaces: gain 1.12, 1.16, 0.88, 0.89, 0.95, 0.88, 0.92, 0.87, 0.84, 0.77 (001..010): darker, not brighter;
  the whole-image brightening is content. A gain is not the whole story: dark and bright halves of a pair differ by 0.12 (median log).
- Thresholds: his frames among themselves 2 / 17 pairs fail. Distance from the photo has no effect inside a request (p 0.66);
  baseline / depth has (AUC 0.71, p 0.001). A partner that fails elsewhere: 14 / 48 against 9 / 119 (p 0.0007). colour_l1 divided by
  brightness does not help (request 3: 9 -> 8 fails, requests 1 and 2: 0 -> 9 and 15).
- Inside the requests nothing else separates failed from passed views: best context overlap p 0.92, context gain 0.11, context scale 0.64,
  best context ours or his 0.52 (16 of 64 checkable views: only large effects would show).
- Planted defects caught (any detector), raw -> both corrected: t2 35 -> 35 of 40, bought views 47 -> 48 of 64, mexica 39 -> 37 of 48.
- Controls: gain 1.2 / 0.85 / 1.35 read 1.182 / 0.853 / 1.342, scale 1.1 / 0.92 / 1.06 read 1.100 / 0.920 / 1.060; a synthetic scene
  checks the absolute scale. The first estimator (no forward-backward test) read every view 3-7 % small and raised the failures to 29:
  a relative plant does not notice a bias common to all views.

Recommendation: (i) before the fusion no depth scale; colour gains only for well-tied views (`drift.tied`, 57 of 87), as an
exposure step, its effect on the splat is not tested. (ii) Do not colour-correct the context frames: targets take their context's
brightness (steps x0.98 and x0.99) and failure does not follow the context's gain. Put the accepted frames that will judge a target into
its context instead. (iii) Smallest test: one operation, 5 targets (90 credits): p2/04, p2/06, p2/10, p3/04, p3/13 again at the same poses with
their failing partners in the context (p1/04, 07, 08, 14, p2/05, 14, 27, web/006 = 8, + the photo and 2 near frames = 11), colours untouched. Context explains it if at least 4 of 5
pass against these partners; if they still fail, repeat with corrected colours. Parts 2 and 3 as planned (5 + 5 new views) are too few to
tell 7 % from 25 % per pair.

## One-sided pairs (P0e, 2026-12-22)

The gate is the overlap, not the turn: a pair is checked when BOTH frames see >= 0.2 of each other. There never was a turn limit
(max_axis_deg 60 is a pixel's angle off the optical axis): 13 / 10 / 7 pairs of requests 1 / 2 / 3 turned >= 60 deg were checked.
K36 x his 006 has 0.429 / 0.036. `walk_judges.TURN_MAX_DEG = 60` (walk-plan) describes a limit the check does not have.

Rule fixed before the plants were read: a detector is used up to the last turn bin with false alarms <= 5 % in every scene (>= 10
directions) and >= 50 % of the planted defects the partner can see. Clean one-sided directions with own overlap >= 0.2: t2 26 (his
frames never turn > 30 deg against each other), scan 287 (52 renders, test-bed), mexica 565. Held out: 200 directions between bought
views that passed a full check.

| turn | false alarm (any detector) scan / t2 / held out | pushed surface caught, narrow | false alarm mexica | caught, wide |
|---|---|---|---|---|
| 0-30 | 0 of 45 / 0 of 26 / 0 of 21 | 83 % of 36 | 1.2 % of 329 | 83 % of 12 |
| 30-60 | 1.5 % of 68 / - / 0 of 128 | 92 % of 24 | 1.0 % of 96 | 92 % of 12 |
| 60-90 | 3.8 % of 52 / - / 0 of 31 | 75 % of 24 | 0 of 52 | 92 % of 12 |
| 90-120 | 0 of 44 / - / 0 of 16 | 78 % of 23 | 0 of 42 | 100 % of 12 |
| 120-180 | 2.6 % of 78 / - / 0 of 4 | 71 % of 24 | 4.3 % of 46 | 92 % of 12 |

- Used to 180 deg: free space (fail 0.4068 narrow, 0.1166 wide) and front regions = doubled + new object (0.162, 0.0376; narrow
  120-180 deg catches exactly 50 % alone). The merge was decided after a synthetic case showed the hole: the rates of the split pair were known by then, its own were not.
- Off: new objects alone (narrow catches 0-40 %, wide 9-55 %); colour. Colour under the old thresholds on clean FULL pairs: scan 17 / 32 / 46 /
  62 / 75 % false alarms over the five bins, mexica 0.5 / 2.9 / 0 / 0 (of 4) / 25 % (of 4). Scan renders have view-dependent colour, so
  generated frames may do better; the old thresholds stay (D31).
- A one-sided pair can fail a view, not accept it. Defects planted in the view it would accept (stage `own`, 72 narrow / 60 wide):
  object 0 / 80 %, surface x0.67 7 / 40 %, x1.5 0 / 7 %, whole depth x0.67 39 / 87 %, x1.5 7 / 20 % caught. A surface too far reads as
  occluded; from a partner 4 x farther away a 40 % error is 10 %. So a view without a full pair stays `unchecked`.

| request | views | full check | pass | warn | unchecked | fail | was pass / warn / fail |
|---|---|---|---|---|---|---|---|
| 1 | 28 | 22 | 8 | 13 | 6 | 1 | 10 / 17 / 1 |
| 2 | 28 | 25 | 8 | 11 | 3 | 6 | 8 / 14 / 6 |
| 3 part 1 | 21 | 17 | 1 | 7 | 3 | 10 | 1 / 11 / 9 |

- Accepted 61 -> 48. Unchecked: p1/05, 09, 10, 13, 16, 27; p2/03, 09, 21; p3/08, 11, 17. Failed: p3/12_K36 against web/006 (turn 72, free space 0.76,
  front 0.311); by eye real: lit rock faces where 006 looks through dark mist. No view with a full pair changes.
- The table takes the accepted views of the new rule as partners. With the published partners request 2 has 3 more failing one-sided
  pairs, all against unchecked views of request 1 (p1/05, 09, 10): tree crowns that the later views look through. By eye real (2 looked at).
- Accepted but compared only inside their own request: 14 + 4 + 1 = 19 of 48.
- Planner guarantee: every planned view has at least one accepted frame with a full check of its own such that each sees >= 0.25 of the
  other (predicted with the real depth of accepted frames), any turn, <= 60 deg preferred while colour counts. 0.20 is the limit
  itself: of the 21 bought views of request 3 all 14 predicted >= 0.2 got a full pair with an accepted frame, none of the 7 below
  did; overlaps predicted with planned views of the same request (0.22-0.43) did not help K32, K36, K38, K46.
- plan_k, 93 views, against the frames accepted when it was made: 63 below 0.25 (18 / 19 / 26 per request), 52 below 0.20 (13 / 14 /
  25). Counting the planned views of earlier requests as partners (guessed surfaces): 40 and 29. The 72 not bought yet, today's
  accepted frames: 50 and 43 (with earlier requests 33 and 24); of request 3: K11-Y0P0, K20-Y315P30, K29-Y270P30, K41-Y135P-45,
  K46-Y180P30, K40-Y180P-45 below 0.20.
- Runner files that need the state (not edited): pilot-run `scripts/pilot/t2_p1.py` (stage after: `failed` takes every view that is not
  accepted), `t2_pn.py` (the same; "failed its check" in the context refusal; target_refusals lets an unchecked view be bought
  again), `t2_test.py` (`u["verdict"]["failed"]` as the failed views); its copies of gen_checks / request_report need this branch with
  gen_thresholds_geometry.json. walk-plan `gigasplat/plan/walk_bought.py` (verdict_parts: unchecked -> failed, the pose is never planned
  again), `walk_judges.py` (TURN_MAX_DEG; the fixed UNCHECKED list, K36 is a fail now), `scripts/proto/t2_plan_k.py` and
  `t2_ops_context.py` (context preference by verdict). Bought verdict.json files keep the old accepted lists: re-run or overlay them.

## Cost notes
- 2026-12-22, P0e worker (~25 replies): most turns went to learning what the check really gates (overlap, not turn) and to a rule that
  let one-sided pairs accept views, dropped after planting defects in the accepted frame. Cheaper: plant in both frames of a pair
  before writing the verdict code.
- 2026-12-22, P0 worker: most turns went to the detector design against real data (fixed 20 % front threshold,
  occlusion counted as error, pooled thresholds across 68 / 144 deg scenes: 3 calibration runs). Cheaper: plant one
  defect and print per-direction stats on one clean pair of EACH scene before writing the calibration script.
- 2026-12-22, P0b worker (~26 replies): most turns went to the L2 scale estimator (3 versions, each judged on the
  t2 report and a planted whole-frame scale) and to frame verdicts (worst-over-pairs failed half of mexica: blame
  rule). Cheaper: write the planted-scale probe first and try the estimators on it plus t2 004-010 in one script.
- 2026-12-22, P0c worker (~60 replies, over budget): most turns went to the angle-cap semantics (three 5-9 min mexica
  sweeps A / B / C, waits) and to a far-layer plant that works (a band of rows failed, real far pixels work). Cheaper:
  decide what "checked" means under a cap before sweeping, and sweep caps x semantics in one background script.
- 2026-12-22, P0d worker (~35 replies, over budget): most turns went to the depth-scale estimator (a bias common to all views that the
  relative plants did not show, found only by the counterfactual) and to waits on 2-6 min stages. Cheaper: judge an estimator by
  the pairs' own residual before and after it, first, and cache the raw counterfactual once.
