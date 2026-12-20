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
- [ ] 4. Pictures in `work/web/show/`, window left on the "web" overview.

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
- Holes: 30 % of the path's rays are seen by no frame: 61 % of the rays steeper than 45 deg up (sky, left to the
  splats' sky), 50 % of those steeper than 45 deg down, 20 % around. 20 new level views (HFOV 144) at path eyes take
  the holes below 45 deg from 25 % to 2.5 %.
- Extension: installed in the user_default repository (`%APPDATA%\Blender Foundation\Blender\5.3\extensions\
  user_default\worldlabs_atlas`); online access stays off, no key entered. Uninstall: Blender, Edit > Preferences >
  Get Extensions > Atlas > Uninstall, or with Blender closed delete that folder. Its frame store for this walk is
  `work/web/atlas_store_light` (and `atlas_store` of the heavy import), inside gitignored work/.

## Cost notes
