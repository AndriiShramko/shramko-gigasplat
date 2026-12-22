# Lane pilot-checks: checks for generated views before the first paid request

Branch `pilot-checks` from web-import 82d024f. Brief (22.12.2026): detectors for copies, doubled surfaces, new objects
and depth / colour disagreement on posed RGBD frames (web-import `cameras.json`), calibrated on the World Labs walks
we already own: «тест 2» (`web-import/work/web_t2`, 11 frames) and mexica (`web-import/work/web`, 65 frames). No
network to World Labs, no paid call. Python `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8`,
heavy runs under `-m gigasplat.memguard --limit-gb 3 --min-free-gb 2`.

## Status

- [x] 1. `gigasplat/qa/gen_checks.py` (detectors, per pair / per frame scores, heat-map pictures) and
      `gigasplat/qa/plant.py` (planted defects on real frames).
- [ ] 2. Tests with planted defects on real t2 frames + NEG.
- [ ] 3. Calibration on t2 and mexica -> `gigasplat/qa/gen_thresholds.json`; 3 worst pairs per scene judged.
- [ ] 4. `scripts/qa/request_report.py` + example reports on t2 and mexica; push the branch.

## Facts

- Working resolution 320 px wide (t2 and mexica: 320 x 180); colour block mean, depth and confidence block centre;
  confident = conf >= 0.3. Depth is z-depth (pose_check's convention).
- Overlap is co-visible: a pixel that lands > 20 % behind the other frame's surface is hidden there and not tested
  (first version counted it: t2 004 x 010, 27 units apart, read median depth error 3.16 from legal occlusion).
- Doubled / new object = connected FRONT violations (source surface > 20 % in front of what the other frame sees
  along the ray, so the other frame looks through it; never a legal occlusion), 3 x 3 opening, >= 0.2 % of the frame;
  the region's median colour difference (offset-corrected RGB L1) > 0.12 -> new object, else doubled. Shares are
  region pixels / the frame's confident pixels.
- Copy = direct NCC (80-px greys) >= 0.8 while the warp predicts motion >= 2 % of the width; score = direct NCC minus
  NCC after the depth warp.

## Cost notes
