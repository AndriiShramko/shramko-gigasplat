# Growth tree in Blender with an order slider (lane growth-tree-blend)

Worktree `C:\dev\gigasplat-wt\growth-tree-blend`, branch `growth-tree-blend` (from `growth-planner` at 897611b). Python: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe`. Blender: `U:/tools/blender-5.3.1-windows-x64/blender.exe` (see `gigasplat/blender/run.py`).

## Why

The maintainer wants to check, in the Blender Studio window, how we grow a scene as a tree of generated views.

- **The method.** Read "The method as we build it" in `docs/wip/growth-tree.md`, in short: a ring of views around a node, then a small step into a view, then branch.
- **The slider.** It runs left to right. At the far left it shows only picture #1, and each step adds the next generated picture, until the whole tree (trunk and branches) is visible.

The planner lane (`growth-planner`) produces the real `tree.json` in parallel. This lane builds the Blender side **only from the tree.json contract v1** (section "tree.json contract v1" in `docs/wip/growth-tree.md`), so it does not wait.

## Deliverable

Code only. Never commit the data under `work/`.

1. **`scripts/proto/growth_tree_show.py synth --out work/tree_synth`** writes a synthetic tree that follows contract v1, for development and tests:
   - two levels;
   - node 0 with a ring F, R, L, U, D, R2, L2, B (B skipped);
   - two children with F, R, L, U, D;
   - one more grandchild;
   - about 20 views;
   - images: coloured cards with the number drawn on them (PIL);
   - points: a random box-shaped cloud.
2. **`scripts/proto/growth_tree_blend.py`** runs inside Blender through the repo's existing runner (`gigasplat/blender/run.py`, the way `scripts/proto/growth_round1.py` calls `round_result_blend.py`). It builds `<tree dir>/tree.blend` from `tree.json` plus `points.npz`:
   - **Collection «Сцена»:** the points as a vertex-coloured mesh or point cloud. Reuse how `round_result_blend.py` shows his walk points: same shading, Studio-safe.
   - **Collection «Дерево генерации», one child collection per view** (`#007 N1-R`). Each holds:
     - a camera with the view's c2w and FOV;
     - a frustum wireframe in the view's `color`;
     - a large text label with the order number, facing up and readable from above;
     - the view's image on a plane at the frustum base (emission or shadeless so it reads in Solid and Material view). Size it so the picture is readable from the overview, not tiny.
   - **Branch lines** from parent node to child node (thick curve, colour of the child's first view), and a small sphere per node.
   - **Collection «Пропущены (уже известны)»:** skipped views as thin grey frustums. Hidden by default.
   - **The slider:**
     - an integer scene property `gs_step` named «Шаг генерации», 1..N, `slider=True`, shown in a sidebar panel (View3D › Sidebar › tab «Gigasplat»);
     - drivers on `hide_viewport` and `hide_render` of every view object, so a view shows while order ≤ step;
     - branch lines and node spheres appear with the first view of their node;
     - the newest view (order == step) is highlighted: thicker frustum or a white outline;
     - the panel also shows the newest view's picture large (`template_icon` with the image preview scaled up, or an Image Editor area kept in sync by a property update callback), with the line «#7 · узел N1 · вправо · известно 52 %».
   - **Persistence:** the panel code must load with the file, as a text block registered on load or through the repo's Studio add-on (`gigasplat/studio/addon.py`); pick whichever survives reopening.
   - **On open:** the sidebar is open on the «Gigasplat» tab, the viewport is framed on the tree from above at an angle, and `gs_step` is in the middle.
3. **`growth_tree_show.py blend --tree <dir>/tree.json [--open]`** builds the blend under `gigasplat.memguard` (3 GB, stop below 2 GB free). With `--open` it opens the blend in the Studio window: reuse `studio_open` from `scripts/proto/growth_round1.py` with this worktree's Studio work dir. It then takes full-window shots at step 1, mid and N into `<dir>/show/t5_blender_step1.png`, `t5_blender_mid.png`, `t5_blender_all.png` (the area shot returns an empty PNG). It leaves the window open at mid.
4. **Tests** (`tests/test_growth_tree_show.py`):
   - synth output passes a contract validator, which lives in `growth_tree_show.py` and is used by `blend` before building;
   - the validator rejects a broken file (negative control);
   - a headless Blender run on the synth tree: setting `gs_step` to 1, mid and N gives exactly that many visible view collections, checked through `depsgraph` / `hide_get` after a driver update. Skip if Blender is missing.

## Rules

- No World Labs calls. Every Blender and Studio run goes under `gigasplat.memguard` (Studio 3 GB, points ≤ 900k).
- The Studio window of the `growth-planner` worktree (pid 18012, `maze_project.blend`) and another lane's Blender (pid 4200) stay open: never close them. For your proof, open your own Studio window from this worktree with the synth tree, take the shots, then close only your window.
- Reuse before writing: `scripts/proto/round_result_blend.py`, `scripts/proto/growth_round1.py` (`run_script`, `studio_open`, `VIEW_EXEC`, `_bridge`), `gigasplat/studio/`.
- Commit and push `growth-tree-blend` after each step. Do not merge.

## Status

- [x] 1 synth tree + contract validator + tests (`tests/test_growth_tree_show.py`: 10 passed; 20 generated views, 4 skipped B)
- [x] 2 tree.blend builder (scene, views, labels, images, branches, skipped). Solid view, colour type TEXTURE, flat
  light: pictures as image planes, scene points as triangles with a packed colour atlas. Material Preview (EEVEE)
  was dropped: it crashed the 3 GB window.
- [x] 3 slider: scene custom property `gs_step` (1..N, ui min/max), drivers are simple expressions on
  hide_viewport/hide_render (no Python auto-run needed). Panel «Рост деревом» (`gigasplat/studio/growth_panel.py`,
  registered first by the Studio add-on, load handler sets the window up) shows the slider, the caption and the
  newest picture; a viewport overlay shows the newest picture large in the lower left. Headless test at 1 / mid / N
  passes; mutation `s <= o` fails it.
- [x] 4 `blend --open` on synth: t5 shots at 1 / 10 / 20 checked by eye, own window closed, pushed.
- [x] Crash fix (coordinator, 21.12.2026): the window leaves the parent job (breakaway), has an 8 GB backstop, and
  `gigasplat/studio/watchdog.py` saves a copy and quits below 2 GB available (kill 20 s later). Proof on synth,
  slider 1..20..1 plus 12 orbit steps: no crash, peak private 1.42 GB, minimum available 2.34 GB.
- Not verified: the real tree from the planner lane (not built yet when this lane ran); a real save-and-quit by the
  watchdog (the machine never went below 2 GB).

## Cost notes

- Most turns went to the Studio crash: EEVEE in a 3 GB job died in the driver, and two windows hung in the crash
  dialog. Cheaper next time: open new view types in a Solid window first and read `studio.log` for the
  watchdog lines before taking shots.
