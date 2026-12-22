# Lane pilot-checks: checks for generated views before the first paid request

Branch `pilot-checks` from web-import 82d024f. Brief (22.12.2026): detectors for copies, doubled surfaces, new objects
and depth / colour disagreement on posed RGBD frames (web-import `cameras.json`), calibrated on the World Labs walks
we already own: «тест 2» (`web-import/work/web_t2`, 11 frames) and mexica (`web-import/work/web`, 65 frames). No
network to World Labs, no paid call. Python `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8`,
heavy runs under `-m gigasplat.memguard --limit-gb 3 --min-free-gb 2`.

## Status

Open, in this order (a fresh worker starts here):
- [ ] L1 (lead, research note 08) multi-view agreement, MVSNet reference: per frame, share of confident pixels whose
      forward-backward reprojection error <= 1 px (full resolution; working px x 4) and relative depth <= 1 % in
      >= 3 views (min(3, checked neighbours)). Reference only: report it at 1 px / 1 % and calibrate a loose setting
      on t2 / mexica (frame-level, low is bad). Hook: check_direction already has ys, xs, ui, vi, z for the
      co-visible pixels; lift ref's pixel with its depth, project back into src, accumulate per-frame count maps in
      run(). Do NOT use MEt3R / DUSt3R (non-commercial licence).
- [ ] 3b. Look at the 3 worst pairs per scene with the calibrated thresholds (pictures from request_report), one
      phrase each: real defect or detector noise. Seen so far (pre-calibration pictures): t2 009 x 010 doubled
      regions = sky haze at depth ~27 (009 nearer than 010) and a patch right of the giant mushroom stem at depth
      12.9: generator drift, not clearly noise.
- [ ] 5. NEG with a disabled detector (monkeypatch) per planted defect; doubled-surface case raised so free-space
      fails; push.

Done (P0b, 22.12):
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

## Cost notes
- 2026-12-22, P0 worker: most turns went to the detector design against real data (fixed 20 % front threshold,
  occlusion counted as error, pooled thresholds across 68 / 144 deg scenes: 3 calibration runs). Cheaper: plant one
  defect and print per-direction stats on one clean pair of EACH scene before writing the calibration script.
