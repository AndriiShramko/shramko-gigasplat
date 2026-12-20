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
- [ ] 2. Import into Blender scene "web" (Atlas extension 0.1.4 `project.import`), splats, path line, save .blend.
- [ ] 3. Analysis: per-camera table, coverage, keep / remove / regenerate / new, cost bound.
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

## Cost notes
