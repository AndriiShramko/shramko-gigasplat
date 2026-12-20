# Known issues (found on real worlds, not yet fixed)

Found 2026-12-20 while loading the maintainer's World Labs world `splats-1.ply` (about 2M splats) into the Studio.
Evidence and scripts: branch `view-planning-v2`, commit 72b2625 (`scripts/proto/vp2_rdf_to_rub.py`, `vp2_splats1_blender.py`).

- [ ] **World Labs PLY exports are y-down.** The planner assumes +Y up; the world came in upside down. The import must
  detect the convention (ground side vs empty sky side from the origin, or the export's metadata) and turn it, with a
  test on a real export.
- [ ] **The y-up converter drops view-dependent colour.** It stops on files with higher-order colour data; the copy keeps
  plain colours only. Convert those coefficients too (rotation of the colour coefficients), or keep them untouched.
- [ ] **`gigasplat plan` on a 2M-splat world ran 11.5 minutes with no output and no work folder.** It needs progress
  output, a size check with a decimated proxy (or one level first), and a time estimate before it starts.
- [ ] **Studio "Show world" clears other scenes.** The Studio's collections are shared by name across Blender scenes, so
  showing a world in one scene empties it in the others. Name collections per scene.
