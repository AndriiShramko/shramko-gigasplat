# Lane: web import (World Labs web app to Blender, camera triage)

Maintainer's request (verbatim, Russian):

> А ты можешь из веб-интерфейса это все перенести в Blender? Все, что я сделал в веб-интерфейсе, чтобы оказалось там,
> чтобы мы могли доработать его. … Но учти, что в веб-интерфейсе я мог сделать много ненужных камер с неправильными
> ракурсами. И было бы правильнее оптимизировать это, что-то поудалять, перегенерировать, чтобы уменьшить общее
> количество, но сохранить качество.

Rules: free read calls only (whitelist in `scripts/web_import/atlas_read.py`), no task submission, no credits. Key from
HKCU\Environment, never printed. Images, depth and splats belong to World Labs (free tier): they stay in gitignored
`work/web/`, never committed. Run the scripts from the worktree root with a Python that has numpy and Pillow (the
blender-panel venv was used).

## Status

- [x] 0. Memory guard in the product (`gigasplat/memguard.py`, wired into `gigasplat studio`, background Blender runs
      and the add-on install; `studio --blend`, `--mem-limit-gb`; tests `tests/test_memguard.py`, NEG OK against
      origin/main). Commit "memory guard" (separate, mergeable early).
- [x] 1. List all operations (all pages), index, walks, download frames, sources, splats
      (`scripts/web_import/fetch_ops.py`, `scripts/web_import/download.py`).
- [x] 2. Import, light (after the freeze): `scripts/web_import/light_prep.py` (display plan, SPZ cut to 500k,
      numpy arrays for the analysis; peak 1.25 GB under a 2 GB guard) and `scripts/web_import/blender_build_light.py`
      (background Blender under a 4 GB guard, peak 0.57 GB, 15 s) -> `work/web/web_light.blend` (36.7 MB): scene "web",
      65 Atlas cameras "web 000".."web 064" with images, 1,190,550 cloud points (even grid, confidence >= 0.3, strides
      4-7), splats 500,000 of 2,000,000 (native SPZ import), orange path line; Solid shading, colour attribute.
      NEVER open `work/web/web.blend` (first, heavy import: 6.7 M points + 2 M splats in the shared window).
- [x] 3. Analysis `scripts/web_import/analyze.py` (numpy, under a 2 GB guard, peak 1.29 GB, 90 s) ->
      `work/web/analysis_np/triage.json`: keep 28, remove 35, regenerate 2, new views 20; cost >= 2,000 credits
      batched (>= 25,520 web-app style) + 5,000 for a new refined splats run.
- [x] 4. Pictures `scripts/web_import/blender_show.py` (bridge exec in the Studio window started with
      `gigasplat studio --blend work/web/web_light.blend`, alone, 6 GB guard; uses
      `C:/dev/gigasplat-wt/view-planning-v2/scripts/proto/vp2_cam_draw.py`, not on main yet): `work/web/show/`
      01_import_splats_path (frame clouds + path; the splats seen from outside cover every camera and viewport clip
      planes do not cut splats, so they are shown in 05-06), 02_keep, 03_remove, 04_regenerate_new (labels 001, 060,
      N1-N20), 05_camera_027 and 06_camera_010 (splats through the camera above, the generated frame below; no
      caption). Window left on the "web" overview, Solid with colours, file saved. Window peak commit 3.78 GB
      (working set 1.25 GB).
- [x] 4b. Readable pictures (lead: frustum pictures rejected) `scripts/web_import/sheets.py` (PIL + numpy, no Blender,
      2.5 GB guard, peak 1.28 GB, 16 s): `work/web/show/` 01_frames_classes (65 frames, border by class, reason),
      02_new_views (point render of the splats from each new pose, N01-N20, the hole it fills), 03_map_top_side (map
      from above and from the side, dots + one-length arrows, walk line, new views hollow; PIL instead of matplotlib,
      which the venv does not have), 04_splats_vs_frame_027 and 05_splats_vs_frame_010 (with captions). The frustum
      pictures are in `work/web/show/old/`.
- Freeze of 2026-12-20 23:52, corrected facts: the first import (`work/web/web.blend`) already cut the clouds to every
  3rd pixel, 6.7 M points (not 60 M), plus the 2 M splat object, inside the shared window with three other scenes;
  the freeze came while `analyze.py` (about 1.3 GB, no guard) ran next to it (its log is empty at 23:52).
- [x] 4c. Sky hole closed (his rule: no holes, the budget lowers detail, never coverage). `analyze.py` runs the same
      greedy a second time over the whole view sphere from the path eyes (fib(200) candidates up to straight up,
      HFOV 144, 1280x720) after the 20 ground views: +7 views, 27 new in all, 9 of them tilted up (pitch > 30; 2 of the
      first 20 already were). Holes (share of path rays no frame sees), before -> after the 20 -> after all 27:
      sky > 45 deg up 0.607 -> 0.262 -> 0.030; horizon 0.201 -> 0.022 -> 0.013; ground > 45 deg down 0.501 -> 0.035
      -> 0.035; whole sphere 0.304 -> 0.059 -> 0.019 (2 GB guard, peak 1.29 GB, 76 s). Pictures: 02_new_views and
      03_map_top_side show the sky views in violet, new 06_holes (bars by band, before and after, Russian caption).
- Final plan: keep 28 (incl. the photo 000), remove 35, regenerate 2 (001, 060), new 27 (18 ground/horizon + 9 sky).
  Cost: 29 targets + 28 context = 57 slots, one batched request (<= 128). Model (build-spec §6, ">=", unknown price
  40 per slot): batched >= 2,280; one view per request (web-app style, 28 context each) >= 33,640; if context is
  free >= 1,160. Refined splats run 5,000 (documented price). Measured: counts, coverage, the 5,000. Not verified: the
  40-per-slot price; the budget agent found the per-context-frame part likely wrong: the same model prices his free
  web walk (64 steps) at 85,240 by this script's count (the budget agent's figure was about 104k).
- Left for the lead: decide whether 05-06 need a caption.

## Facts

- `GET /operations` (2 pages, pageSize 50): 67 operations, all surface "NOVA", one session, 2026-12-20 12:11–13:42:
  1 `images2PosedRGBD` (his photo posed), 1 `atlasEnhancePrompt`, 64 `atlasGenerate`, 1 `posedImages2Splats`
  (refined, 2,000,000 splats, 64 posed frames).
- Frames: 65 (frame 000 = the posed photo, 001–064 = generated, in creation order). One walk: every generate step
  uses earlier responses as context (connected); no context asset outside the responses. HFOV 144° on 62, 113.3° on 2,
  81.3° on the photo. Frame 051 is the only one not in the splats run.
- Downloaded (work/web): 65 images (jpg), 65 depth (exr), 65 confidence (png); images are jpg, 2 source images, 1 splat (.spz),
  120.8 MB total.

- Alignment: splats from `posedImages2Splats` (SPZ, imported by Blender's SPZ importer) line up with the frame clouds
  as imported: median nearest-point distance 1.06 (p90 3.3) for splats within 40 units of a camera, against 6.0 turned
  180 about X and 3.6 about Z. No y-down flip (that trap is in the web app's PLY export, not the API's SPZ).
- Coverage model (why not the splat grid): rays from a camera through its own pixels hit the splat-centre grid at ~0.7 of
  its own depth (floaters, no opacity in Blender's import), the grid of all frame points at ~0.5; the consensus grid
  (voxels with confident points from >= 2 frames) gives 1.18. Consecutive frames agree (median depth ratio ~1.0-1.1)
  but the generated frames only roughly agree with each other, so an exact cover keeps all 65; the subset is the
  greedy prefix keeping 97 % of single-view and 94 % of two-view coverage (29 cameras with the photo).
- Holes: 30 % of the path's rays are seen by no frame: 61 % of the rays steeper than 45 deg up, 50 % of those
  steeper than 45 deg down, 20 % around. 20 views (HFOV 144) at path eyes take the holes below 45 deg from 25 % to
  2.5 %; 7 more over the whole sphere take the sky to 3.0 % and the whole sphere to 1.9 % (see 4c).
- Extension: installed in the user_default repository (`%APPDATA%\Blender Foundation\Blender\5.3\extensions\
  user_default\worldlabs_atlas`); online access stays off, no key entered. Uninstall: Blender, Edit > Preferences >
  Get Extensions > Atlas > Uninstall, or with Blender closed delete that folder. Its frame store for this walk is
  `work/web/atlas_store_light` (and `atlas_store` of the heavy import), inside gitignored work/.

## T3 intake

Maintainer, 22.12.2026: new World Labs account (key `WLT_API_KEY_3`, run with `WLT_KEY_VAR=WLT_API_KEY_3`), test
scene «тест 2» with images along a path, into `work/web_t2/` for the camera planner. Free reads only.

- [x] 1. Output folder setting: `scripts/web_import/wi_out.py` (`--out DIR`, env `WEB_IMPORT_OUT`, the old positional
      argument, default `work/web` unchanged; name tag `t2` for `work/web_t2`, env `WEB_IMPORT_TAG`), used by
      fetch_ops, download, light_prep, analyze, sheets, blender_build_light. Test `tests/test_web_import_out.py`
      (4 passed; NEG OK against 9ae9425: old download.py ignores --out and the env).
- [x] 2. List the account, find the scene, download into `work/web_t2/`, sha256 manifest
      (`fetch_ops.py --out work/web_t2`, `download.py --out work/web_t2`, new `sha_manifest.py` ->
      `work/web_t2/manifest_sha256.json`). Account: 12 operations, 1 page, one session, surface NOVA, 22.12.2026
      12:03-12:07: 1 images2PosedRGBD, 1 atlasEnhancePrompt, 10 atlasGenerate; NO posedImages2Splats (no splats).
      The scene name is in no API field (operations list and traces searched for тест/test: 0 hits); the scene is
      the account's only session. Frames 11 = the posed photo 000 + 10 generated (not 11 + photo); one walk, each
      step takes all earlier frames as context (1..10); HFOV 68.0 on all 11; 1280x720, rub. Sources: 2 (frame 000's
      photo `source_01_b2abb18a.jpg`, the enhance-prompt image `source_00_75401fc8.jpg`). Downloaded 12.6 MB.
- [x] 3. Path numbers: `scripts/web_import/path_report.py --out work/web_t2` (3 GB guard, peak 0.71 GB, 4 s) ->
      `work/web_t2/path_report.json` (+ `.log`). Up measured by code: RANSAC plane through the lower thirds of all
      frames (74,603 inliers of 192,014), normal toward the cameras = rub +Y (6.1 deg off; -Y 174 deg), all 11
      cameras above it, 3.3 % of points below it, image-up of the cameras 5.7 deg (max 8.2) from it; frame_fix = the
      6.1 deg tilt (planner frame Z up). One line, 0-10, straight: travel turns 0.0 deg; the view turns once, 35.0
      deg from the photo 000 to 001, then looks along the travel direction (0.0). Steps 0.84, 1.74, 4.56, 4.59, 4.96,
      5.08, 4.87, 5.53, 6.41, 7.36 (units of the generator, about metres, not measured); length 45.94. Pitch 8.0 deg
      (photo), 5.7 deg up on 001-010 and the camera moves along its view, so it CLIMBS: height over the ground plane
      1.15, 1.04, 1.21, 1.66, 2.12, 2.61, 3.11, 3.59, 4.14, 4.77, 5.50; over the local surface (lower-third points
      within 4.9 of the foot) -, 1.17, 1.44, 1.95, 2.46, 3.09, 3.36, 3.70, 4.01, 4.59, 5.01. Roll -1.8 / -0.5 deg.
      HFOV 68.01, VFOV 41.56 on all 11. Frame 000 = the posed photo: same 1280x720, mean abs diff 0.0, correlation
      1.0; its pose rub position (0, 0.757, 0). Planner input written by the same script: `points.npz` (P, C;
      300,000 of 527,660 confident depth points, walk_run's POINTS format), `splat_like.npz` (pos, cov6, opacity,
      rgb: the points as isotropic splats of one sampled-pixel footprint, tree_plan.build_grid's input),
      `tree_his.json` (frame_fix, up, ground_level, 11 views: order, c2w planner frame, fov_h_deg, w, h, pitch_deg).
- [x] 4. Lead decisions (a) grid from his 11 depth maps, unseen space unknown not free, (b) units as returned,
      (c) no-splat path with NEG. Done: `light_prep.py` writes `"splats_file": null` when the walk has no splats
      run, `blender_build_light.py` then skips the splat import and the alignment and draws the frames' depth
      clouds; names from the tag (`t2 000`..), numbers shown for walks of <= 20 cameras (test
      `tests/test_web_import_nosplat.py`, NEG OK: old light_prep stops with StopIteration). path_report's
      frame_fix is now stored in walk_plan's chain (frame_fix @ (x, z, -y), i.e. F @ diag(1,-1,-1)); the planner's
      own `load_atlas_walk` puts his cameras on tree_his.json within 2.3e-5. `t2_light.blend` 3.4 MB: 11 cameras,
      205,333 depth points, path line (4 GB guard, peak 0.33 GB, 2 s; Blender `U:/tools/blender-5.3.1-windows-x64`).
      Grid `scripts/web_import/depth_grid.py` (planner's tree_plan imported read-only, no bytecode; 3 GB guard,
      peak 2.39 GB, 46 s) -> `grid_t2.npz` (save_grid format; load_grid reads it back): 828 x 1040 x 206 at 0.15 =
      177.4 M voxels (124 x 156 x 31 units); seen occupied 0.87 %, seen free 20.33 %, unknown 78.79 % (stored as
      dist 0); check_up ok (normal 0.4 deg from Z); 841 probes, 36,135 reachable cells; his cameras: 0 inside,
      clearance p50 1.35, over the surface below p10/50/90 1.67/2.94/4.58, 2 of 11 without a walk-map cell.
      `grid_known.npz` keeps seen occupied / seen free apart. `work/web_t2/README.txt` names every file.
- [x] 5. `scripts/web_import/path_pics.py` -> `work/web_t2/show/01_top.png` (straight path through the trees, the
      photo 0 looking 35 deg right of it, steps growing) and `02_side.png` (the camera climbs along its view from
      1.1 to 5.5 over the ground plane, the trees stand on the plane). Manifest refreshed: 136 files, 66.0 MB.

## T3 pose

Maintainer, 22.12.2026: «нулевое фото направлено вправо, хотя все фотографии я делал четко вперед». Answer: our pose
of the photo 000 was wrong, his walk is straight.

- [x] 1. Image proof `scripts/web_import/pose_check.py --out DIR [--pairs 0-1,1-2] [--thr PX] [--json NAME]` (numpy
      only: Harris + NCC patches, RANSAC essential matrix and a far-point rotation fit; frames of different FOV are
      resampled to one pinhole first; 3 GB guard, peak 0.58 GB, 2 s) -> `work/web_t2/pose_check_thr1.5.json`.
      t2 000->001 from the images: 3.1 deg in all (yaw 1.4 right, pitch 1.0 down; 66 of 113 matches inliers), far-point
      fit 3.5 deg; our poses 35.3 deg (yaw 34.9 left); the walk's context camera of 000: 2.8 deg, 0.31 deg from the
      images (ours 37.1 deg from the images). Travel 000->001 seen from 000: images (-0.03, -0.23, -0.97), walk context
      (0.02, -0.24, -0.97) = along 000's view; ours (-0.58, -0.22, -0.78) = 35 deg left. Control 001->002: images
      0.16 deg, poses 0.0. Reprojecting 000's confident depth into 001: ours lands 44.5 % inside, median depth
      disagreement 47.7 %, grey diff 37.1, 1034 px from the image pose; walk context 78.7 % inside, 5.6 %, 11.0, 5.7 px.
- [x] 2. Cause: `scripts/web_import/download.py` (frames loop, `"camera": f["camera"]`) took 000's camera from the
      images2PosedRGBD response. That pose is in the posing op's world; the web app turns this world by 36.87 deg about
      +Y (position kept, it lies on the Y axis) before the walk and sends the photo as context with that camera in all
      10 requests (spread 0.0); the generated frames 001-010 live in the walk's world. Not a convention error: same
      rub, xyzw, camera-to-world in both; the delta is a world-frame yaw (ctx = Ry(36.87) @ ours). Fix: download.py
      takes every frame's camera from the first later request that sends it (contextFrames / posedFrames) when it
      differs (|q.q'| < 1 - 1e-9 or position > 1e-6), keeps the response as `camera_response` in frames.json, intrinsics
      untouched. Test `tests/test_web_import_walk_pose.py` (photo gets the walk camera; float noise does not swap a
      generated frame), NEG OK against 3b87e36; web-import tests 6 passed.
- [x] 3. Mexica (`work/web/`, `--thr 3`, the 144 deg frames resampled): the same defect, the same 36.87 deg about +Y
      on frame 000 only (64 requests send it, spread 0.0); 000->001 images 6.1 deg (yaw 2.3 right, pitch 4.1 up), ours
      31.3 deg (yaw 31.3 left), walk context 5.7 deg (7.4 from the images; the mexica image estimate is noisy: the
      001->002 control is 7.5 deg off poses that agree). His splats run (op 7cc0f05a) got the walk camera for the photo
      too. Touches 1 of 65 frames: 000's depth cloud and frustum in web_light.blend, its rays in the coverage/triage
      and its points in the alignment check; the 64 generated frames and the splats are not touched. Not rebuilt.
- [x] 4. t2 rebuilt with the walk camera (old outputs in `work/web_t2/old_pose/`, incl. show/ and analysis_np/):
      download (no network: assets on disk; prints the one swapped frame), light_prep, path_report (3 GB guard, peak
      0.71 GB, 3 s), depth_grid (3 GB guard, peak 2.18 GB, 41 s), blender_build_light (4 GB guard, peak 0.35 GB, 2 s),
      path_pics, sha_manifest (225 files, 122.3 MB, old_pose included). Path: view turn 000->001 -1.2 deg (was 35.0),
      0.0 after; travel turns 0.1 / 0.0; view vs travel 0.1 deg at 000 (was -0.4). Up: ground normal 6.5 deg from rub
      +Y (was 6.1), RANSAC 73,860 of 192,014, all 11 cameras above, 2.4 % of points below (was 3.3 %). Heights over
      the ground plane 1.22, 1.12, 1.29, 1.75, 2.20, 2.70, 3.20, 3.69, 4.24, 4.88, 5.62 (was 1.15 .. 5.50); over the
      local surface -, 1.27 .. 4.97. Pitch 6.6 (photo) / 5.7; roll -0.1 / -2.4 (was -1.8 / -0.5: the plane tilt
      direction moved). Steps and length unchanged (45.94). Grid 725 x 1040 x 207 at 0.15 (was 828 x 1040 x 206):
      seen occupied 0.99 %, seen free 21.78 %, unknown 77.23 %; his cameras 0 inside, clearance p50 1.5, 2 of 11 without
      a walk-map cell. Pictures: `show/01_top.png` (all 11 arrows, 0 included, along one straight line; the photo's
      cloud now continues the others), `show/02_side.png` (the camera climbs 1.2 -> 5.6 along its view, trees on the
      ground plane); old ones in `old_pose/show/`. Mexica outputs not rebuilt (brief: report only).

## T3 world

Maintainer, 22.12.2026, on the reloaded t2 window: the camera looks right now, the world generated from it is still
turned. Measured in growth-tree-360-blend (SH-T3w, `scripts/proto/t2_world_check.py`, `work/show/t2/t3w_check.json`).

- [x] The web_t2 outputs are right: yaw that takes frame 000's points onto 001-002's: points.npz -0.05 deg,
      splat_like -0.25, analysis_np / t2_light clouds -0.1 (old_pose: 36.2 / 36.2 / 36.75); 000's points in the
      current grid's seen-occupied cells 1.00 (old pose 0.027); sha256 of points, splat_like, tree_his, grid,
      t2_light = manifest_sha256.json. No change in this lane's code or data.
- [x] Cause was in the window builder: growth-tree `scripts/proto/show_sh1.py` build() copied web_t2/points.npz only
      when its cached copy was missing, so the window kept the old_pose cloud (sha256 a1fbb177… = old_pose/points.npz).
      Fixed there (`sync_points`, test `tests/test_show_t2_world.py`, NEG OK), window rebuilt, new pid 21612.
- [x] Planner inputs (web_t2 grid / points / cameras) unchanged by this stage; walk-plan plan_g was built on the
      current ones (frame_fix equal, photo_pose = his new 000). The first plan `walk-plan/work/t2/plan` predates them.
- [x] Mexica (report only): frame 000's cloud in `work/web/analysis_np` still turned, 41.7 deg at 1.0 voxels (control
      001 onto 002: 0.4 deg); finer / coarser voxels inconclusive. Rebuild = the T3 pose step 4 chain on `work/web`.

## Cost notes
- 2026-12-21, web import: most turns went to the coverage model (splat-centre grid full of floaters, frames only
  roughly consistent: 6 diagnostic runs) and to the freeze recovery. Cheaper: measure self-consistency (own depth vs
  the world grid) before the first full analysis, and run every heavy step under `gigasplat.memguard` from the start.
- 2026-12-21, sky step: the first whole-sphere greedy recomputed every eye's near-ray mask per candidate (over 3 min,
  stopped); precomputing the rays per eye once made it 76 s. Cheaper: precompute per-eye ray sets from the start.
- 2026-12-22, T3 intake (steps 1-3): most turns went to finding what the walk planner reads (walk_run -> s18_run ->
  tree_plan grid, web65 tree.json, points.npz: four files in three worktrees). Cheaper: a short "planner inputs"
  list (file, format, frame) in the walk-plan status file, and a scene-name probe first (the name is not in the API).
- 2026-12-22, T3 steps 4-5: most turns went to the planner grid (reading build_grid, finish_grid, save_grid and the
  frame chain: rub_to_plan is frame_fix @ (x, z, -y), not the Blender (x, -z, y)). Cheaper: a grid builder for
  depth maps inside the planner package, and the frame chain written in one line in walk_plan.py.
- 2026-12-22, T3 pose: most turns went to the image check (no OpenCV/scipy in the venv: features, essential matrix
  and FOV resampling for mexica's 144 deg frames written in numpy); the cause itself was one context-vs-response
  comparison of the trace JSON. Cheaper: audit "camera sent as context == camera in our manifest" in download.py from
  the start, and opencv-python in the analysis venv.
- 2026-12-22, T3 world: most turns went to the alignment measurement and the shots (no scipy: frames labelled by
  re-drawing path_report's rng and splat_like's footprint); the cause was one sha256 of the window's cached copy.
  Cheaper: hash every consumer's copy against manifest_sha256.json first; a frame index in points.npz would save the
  labelling.
