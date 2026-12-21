# S15: full-sphere tree and per-level FOV in the Blender panel

Lead brief, 2026-12-21. The maintainer's words are in the vault brief, sections «угол по уровням веток» and «полная сфера и угол каждой ветки». In short:
- every node must cover the whole scene, 360° around the horizon plus up and down, not only front, right and left;
- he must be able to set the field of view of every branch level in advance, for example 120° for all.

Base: growth-planner at the merge d9fafc6. That merge holds the planner (S14a), the Blender tree with the slider, and the Studio crash fix (S14b).

## Why the back views were missing (diagnosis, done)
1. `growth_tree_planner.py` had a rule «70–90 % known → skip» (lines 21, 122–130). The B view and many F views at child nodes fell into that band and were never generated.
2. The skipped views went into a hidden collection, so the tree in Blender showed only F, R and L.
3. The synth tree did the same: B was skipped at every node.

## Lead decisions (replace points 1, 2, 4, 5 of the S14 method)
1. **Fixed sphere layout per node (D1).** A node no longer searches yaws. Its views form a fixed layout that covers the whole sphere, built from its FOV:
   - Horizontal ring at pitch 0. The yaw step is `fov_h × (1 − overlap)`, with overlap 0.5 by default. That gives 6 views at 120°, 8 at 90° and 12 at 60°. The ring is evenly spaced, starts at the node's forward direction and includes the view straight back.
   - More rows at ± pitch, then up and down, until every direction of a Fibonacci sphere (2,000 points) falls inside at least one view of the node. Neighbouring rows overlap ≥ 20 % in pitch.
   - Aspect stays 16:9: `fov_v = 2·atan(tan(fov_h/2)·9/16)`.
   - At 120° the expected layout is 6 ring views plus U and D, so 8 views.
2. **In-node order (D2).** View 1 at the trunk is the photo (its own FOV, never scheduled). At every node the views go in this order:
   - F, then alternating R1, L1, R2, L2 … and B last on the ring;
   - then the upper rows, and U;
   - then the lower rows, and D.
   Every next view touches a view already done. At a child node, F is the direction it walked.
3. **Skip only real duplicates (D3).** A view is not generated if over `skip_known` of it is already known, measured on the real scene against views generated earlier; the default `skip_known` is 0.9. "Empty" sky (> 97 %) is also skipped.
   - The 70–90 % rule is gone: those views are generated.
   - The trunk node never skips.
   - A skipped view stays in tree.json with `order: null` and `skip_reason`. Blender shows it grey (see the Blender part).
   - Coverage check: for every node, every sphere direction is covered by a view that is generated or skipped as known. Either kind counts, so the coverage is 100 %.
4. **FOV per level (D4).**
   - Level = node depth: 0 trunk, 1 first branch, 2 second, and so on.
   - Schedule = list of (FOV, number of levels); the last entry holds for all deeper levels. Default `photo:1,90:1,120:*`, where "photo" means the photo's FOV, about 60°. Example from the maintainer: `120:*` makes all generated views 120°.
   - The photo view itself keeps its FOV in every case.
   - Note the cost: a trunk at the photo's FOV needs many rows (about 12 per row). The `plan` summary prints the view count per level, so the maintainer sees what a schedule costs.
5. **Children (unchanged).**
   - A child grows from a generated horizontal ring view, stepping along it: step = 30 % of free distance, clipped to 0.5–3 m.
   - Free distance must be ≥ 1.5 steps, and no child may stand within 0.6 steps of a node.
   - BFS order. Caps: depth 3, 15 nodes, 160 views (raised for the full sphere; the summary says when a cap cut the tree).
6. **Settings file (D5).** `work/tree/settings.json` is the single source. `plan --settings <file>` reads it, and CLI flags override single fields. tree.json copies it into `"settings"`. Keys:
   - `fov_schedule` (list of [fov|"photo", count|null]), `overlap` (0.5), `row_overlap` (0.2), `skip_known` (0.9; 1.0 means generate everything);
   - `max_depth` (3), `max_nodes` (15), `max_views` (160), `render_w` (480), `render_h` (270).
7. **Fast plan (D6).** No yaw search, so `plan` renders each view once, at small size, to measure known %: about 2.6 s at 160×90. Target: a full plan under 8 minutes. `render` makes the pictures afterwards, as a separate step.

## tree.json contract v2 (v1 plus these fields; v1 readers must not break)
- `"version": 2` and `"settings": {…}`, as above.
- A node gains `level` (= depth) and `fov_h_deg`.
- A view gains:
  - `level`;
  - `yaw_deg` and `pitch_deg`, relative to the node's forward direction;
  - `skip_reason` (null, or "known 93 %" / "empty (sky)");
  - `covers` (fraction of the node's sphere that this view adds).
- Skipped views have `order: null`, `image: null` and `color: [0.55,0.55,0.55]`.
- `coverage` per node: 1.0 expected. `check` fails a node below 0.99.

## Part A: planner (worker A, in this worktree `growth-planner`)
Files: `scripts/proto/growth_tree_planner.py`, `scripts/proto/growth_tree.py` (CLI only), `tests/test_growth_tree_plan.py`.
1. Implement D1–D6 and contract v2. Remove the 70–90 % rule and the yaw search. Keep `alpha_render` and the scene loader.
2. Add tests:
   - the layout covers the sphere at 60°, 90° and 120° (and fails if one row is removed);
   - the count at 120° is 6 + U + D;
   - the schedule `120:*` gives every generated view 120° and the photo keeps its FOV;
   - `skip_known` 1.0 skips nothing;
   - order: every view after the first touches an earlier view of its node.
   Each with a negative control.
3. Run the real tree with the default schedule, under memguard and with the wait-for-2-GB loop (the existing `work/tree/tree_chain.sh` pattern): plan, then render, then show, then check plus negative controls. Then run a second plan only, with `120:*`, into `work/tree_120/`, to compare the counts.
4. Finally, write the numbers in "## Status":
   - views per level;
   - generated vs skipped;
   - coverage per node;
   - plan time and render time.

## Part B: Blender panel (worker B, worktree `growth-tree-360-blend`)
Files: `scripts/proto/growth_tree_show.py`, `scripts/proto/growth_tree_blend.py`, the add-on panel, `tests/test_growth_tree_show.py`.
1. Read contract v2 and keep v1 working.
2. **Skipped views visible.**
   - A skipped view is a thin grey frustum with the label «уже известно 93 %», with no image.
   - It appears on the slider at the step where its node's next generated view appears.
   - The collection is no longer hidden.
3. **Settings in the «Рост деревом» panel.** Section «План (настройки)», with these fields:
   - Угол ствола (photo or number), Уровней с ним;
   - Средний угол, Уровней с ним;
   - Широкий угол (all deeper levels);
   - Перекрытие соседних %, Пропускать, если известно больше %, Глубина, Узлов максимум.

   The fields load from `settings.json` beside the tree and save to it. Next to them, the panel shows a line «Видов: ствол N, ветка 1 N, …» from the current tree.
4. **Button «Пересчитать план».** It runs the planner as a subprocess, in this order:
   - `python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python scripts/proto/growth_tree.py plan --settings <file>`;
   - then `render`.

   Blender must not freeze while this runs (use a modal timer). The panel shows progress from the log. When the plan is done, the frusta are rebuilt; when the render is done, the images fill in. Errors show in the panel, never as a crash.
5. Develop against a synth tree v2. Write `synth` to emit v2 with a full-sphere layout, using the same layout function as Part A: import it from the planner module, which defines D1 as `sphere_layout(fov_h, overlap, row_overlap) -> [(yaw, pitch)]`. **Worker A commits `sphere_layout` first, within its first 3 replies.** Until then, worker B uses a local copy marked TEMP.
6. **Proof.** Open the synth tree in a Studio window from your worktree:
   - the panel fields show;
   - change the schedule to `120:*`, press the button, and the tree rebuilds;
   - drag the slider 1 → N → 1;
   - no crash file and no dialog;
   - shots `t6_panel.png`, `t6_all_sphere.png`.

## Shared rules
- Never close Blender windows you did not open. Studio windows use the watchdog launch from d6e24ab.
- Free-tier outputs stay in gitignored `work/`.
- No World Labs API calls.
- Commit after every step. Update "## Status" below in the same commit; worker B mirrors its own status in `docs/wip/growth-tree-360-blend.md`.

## Status
- [x] Diagnosis and lead decisions (this file)
- [x] A1 `sphere_layout` committed: `sphere_layout(fov_h, overlap, row_overlap)` -> [(yaw, pitch)] (+ yaw = left), `sphere_views` adds the names (F R L R2 L2 ... B, U1F U1R ... U, D1F ... D). Counts: 120° -> 10, 90° -> 22, 60° -> 52, 63.4° -> 46. **Deviation from D1:** 6 + U + D at 120° covers only 99.45 % of the sphere (16:9: the ring reaches 44.3° up, a view straight up starts at 45.7°, no roll closes it), so each pole takes a 2-view row at pitch ±70.8° (U1F U1B / D1F D1B), 6 + 2 + 2. Tests `-k layout` 8 passed, NEG OK on 740aece.
- [x] A2 D1–D6, contract v2, tests: 70–90 % rule and yaw search removed; `plan --settings F --out DIR` + one flag per settings key; trunk F = photo when the trunk FOV is the photo's, else photo F then layout `FW`; a node the view cap would cut is dropped whole (nodes are complete or absent); `check` rules: photo pose, FOV per level, skips recomputed (only > skip_known or sky, trunk never), layout names/angles/touch, coverage ≥ 0.99, children along generated ring views, BFS + caps, colours; negative controls `--perturb swap|back|fov|hole`. Tests: test_growth_tree_plan.py + test_growth_tree.py + test_growth_tree_show.py 46 passed; new tests NEG OK on 740aece (20 failed there). Real photo is the fallback (60°, pitch 0): default layout per level L0 60° 52, L1 90° 22, L2+ 120° 10.
- [x] A3 real tree (default) and plan `120:*`, numbers (21.12.2026, chain `work/tree/tree_chain.sh`, S14 outputs moved to `work/tree/old_s14/`). The scene photo is the fallback pose (60°, pitch 0).
  - Default `photo:1,90:1,120:*` (`work/tree/`): L0 1 node × 52 = 52 (gen 52, skip 0); L1 6 × 22 = 132 (gen 55, skip 77); L2 8 × 10 = 80 (gen 14, skip 66). Total 264 views: 121 generated, 143 skipped (134 known > 90 %, 9 sky). Coverage 1.0 at all 15 nodes. Node cap 15 cut the tree (depth 3 not reached); view cap 160 not hit. Plan 515 s (264 renders, 1.94 s each at 160×90; memguard peak 1.95 GB): **misses the 8 min target by 35 s**. Render 121 views at 480×270: mean 4.0 s, max 19.1 s, 487 s wall, peak 2.60 GB. `check` PASS 9/9; negative controls swap / back / fov / hole each exit 1 (4, 4, 2 and 5 rules FAIL; hole: N0 coverage 0.8485).
  - `120:*` plan only (`work/tree_120/`): L0 1 × 11 = 11 (photo + FW + 9; gen 11); L1 6 × 10 = 60 (gen 36, skip 24); L2 8 × 10 = 80 (gen 20, skip 60). Total 151: 67 generated, 84 skipped (83 known, 1 sky). Coverage 1.0 at all 15 nodes; node cap cut it the same way. Plan 455 s (151 renders, 3.0 s each: the laptop was slower in this run). `check` PASS 9/9.
  - Pictures (`work/tree/show/`): t1_top the trunk's 12 ring wedges close the full circle with B (#12), 14 children around it; t2_sheet 121 thumbnails, the trunk ring shows scenery all round, its upper rows are mostly black sky (generated: the trunk never skips); t3_growth.gif 121 frames, mid frame 61 shows the full trunk ring and N1 growing; t4_side U/D wedges above and below every node, crowded and hard to read.
  - Not verified: the grey skipped views in Blender (Part B); the chain's own exit lines for show/check/controls (`$(date)` resets `$?`; controls rerun by hand, exit codes above; the script is fixed for the controls).
- [ ] B1 v2 reader, grey skipped views
- [ ] B2 panel settings and «Пересчитать план»
- [ ] B3 Studio proof, shots

## Cost notes
- Worker A (S15): most turns went to waiting on the detached chain (the Bash tool backgrounds any wait over ~180 s, so 7 wait replies) and to splicing large code blocks; cheaper: one until-loop wait of <= 170 s per reply from the start, and the planner split into a pure layout module and a CLI module so blocks are replaced by Write, not spliced.
