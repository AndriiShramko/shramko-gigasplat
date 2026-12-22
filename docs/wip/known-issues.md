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

## Tests that were red before the integration of 2026-12-22 (`xfail(strict=True)`)

All four are red on growth-planner 19d834e and on walk-plan 783d6bc with the same assertion; the merge changed none of
the code they run. Strict: whoever fixes one gets a failure and removes the mark.

- [ ] `tests/test_kitchen2_s20f_z7a.py::test_z7a_stations_keep_y2_spacing_by_b_eff_under_a_cap`: the plan reports a cap
  floor `b_cap_m` 0.145 m away from sqrt(A / (2.6 x 24)) of the zone area it also reports (1.728 against 1.873). Find
  out which area the floor is computed from, then correct the code or the test.
- [ ] `tests/test_requests_s22.py::test_ring_direct_kept_under_cap`: with `max_views` 13 one ring view is kept, the test
  expects at least two.
- [ ] `tests/test_viewer_plan_s19.py::test_y3_a_view_at_known_0_2_or_0_9_never_enters`: the setting `known_lo` is 0 by
  default since S22b (7a1923a), so a view at known 0.2 is admitted; the test still pins the old lower bound 0.30.
  Rewrite it with `known_lo` 0.30 set.
- [ ] `tests/test_z13d_s21.py::test_z13d_2_chain_kept_or_dropped_whole[0.01-True]`: the chain's weight per view 0.01902
  is under the worst kept view's 0.020259, so the chain is dropped; the test expects it kept at w 0.01.

Also: `tests/test_kitchen2_s20c.py::test_z11_every_station_shown_empty_by_earlier_requests` has a non-strict `xfail` and
passes (since S20e); the mark can go.
