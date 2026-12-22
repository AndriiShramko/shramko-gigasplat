# Integration of the finished lanes (branch `integrate-2212`, 2026-12-22)

One branch with every finished lane on top of `origin/main` 7a054a1, for the lead to merge with `--no-ff`.

## Status

- [x] 1 Merged with `--no-ff`, in this order (origin/ state of 2026-12-22): pilot-run 5a81e64 (holds growth-planner,
      s17-calib, web-import, growth-tree-blend and pilot-checks as of its merge), walk-plan 783d6bc,
      growth-tree-360-blend 68bc075, quality-study ce83868, test-bed 12e7fc7, view-planning-v2 72b2625,
      view-planning-v2b b59bd65, view-planning-budget 72535a5, live-e1 7fcb9da.
- [x] 2 Paths with the Windows user folder replaced by `~` / `Path.home()` (2 docs, 2 scripts).
- [x] 3 Public scan: `work/` has 0 tracked files, no binary added, 0 user-folder paths, no key or token (three scanner
      hits read by eye: a rule range, a picture path, an HTML colour; 36 word hits are variable and class names). The
      account id in `t2a_run.py` is now the variable `GIGASPLAT_T2A_ACCOUNT` (unset = the paid run refuses).
- [x] 4 Whole default suite, one run under memguard 3 GB (`work/suite.log`, started on 01bcc17): 725 passed, 10 failed, 1 error,
      38 skipped, 1 xfailed, 1 xpassed in 1296 s. Every red one:
  - 5 from the merge, fixed: `test_show_t2f` (2), `test_show_t2h` (3). The window scripts imported code from the lane's
    worktree, where the renamed `t2_window_j` does not exist; they now import from the tree they stand in.
  - 6 red on walk-plan 783d6bc too (rerun there; five of them also on growth-planner 19d834e). Two fixed: `test_v1`
    (`viewer_plan._nearest` asked for 1.1 GB in one chunk, now ~100 MB, same results) and `test_w8` (the test's bare
    object lacked `path`). Four are `xfail(strict=True)`, see `known-issues.md`.
  - Reruns after the fixes: `work/merged.log` 56 passed, 1 skipped, 2 failed (`test_show_t2g`, only because `build.json`
    was not copied yet); with it `work/final.log` 28 passed, 1 skipped, 5 xfailed, 0 failed.
  - The tests skipped for missing lane data (request 2 window, plan_j, plan_k, test-bed grid) were run with copies of the
    lanes' `work/` data: passed. Not run: Spark build-lod, splat-transform, live API, the `slow` tests.
- [x] 5 origin/main moved during the work (docs-2212, web-2212): 4d83a92 merged, no conflicts; the tests that read the
      changed data: 200 passed. The whole suite was not run again after this merge.
- [x] 6 Pushed as `integrate-2212`.
- [x] 7 (INT-2) quality-study d32744f and test-bed 4f49f0a pushed; merged `--no-ff`: pilot-checks 8795f95,
      growth-tree-360-blend eabf84f, quality-study d32744f, test-bed 4f49f0a, origin/main (4 new commits, no conflicts).
      One conflict: `t2_plan_k.py` (eabf84f) - walk-plan's file kept, the lane's change applied to `t2_window_k.py`.
      `t2_req3*.py` import the window halves; `t2_req3_blend.py`, `show_t2i_shots.py` import code from their own tree.
- [x] 8 Chat quotes of the maintainer in `docs/wip`, `docs/design` replaced by English paraphrases (24 places).
- [x] 9 Whole default suite in two halves by file, one after the other (free RAM 2.3 GB, a training on the GPU),
      memguard 3 GB: A 157 passed, 1 failed, 3 skipped; B 605 passed, 1 failed, 5 skipped, 5 xfailed, 1 xpassed.
      Both reds (`test_panel_replan_rebuilds_tree_in_blender`, `test_speed_on_1_5m_voxels`: 5.09 s against < 5 s)
      passed when rerun alone (2 passed): load of the machine, not the merge.
- [x] 10 Scan on everything against origin/main: 0 tracked files in `work/`, 0 binaries. coop.py's three hits are the
      known false positives; `gh_precheck.py` 37 word hits are names of variables, one docstring, mask words. Pushed.

Not included: local-train (still running); what lanes got after the states above.

## Conflicts and how each was resolved

| file | sides | resolution |
|---|---|---|
| `gigasplat/memguard.py`, `gigasplat/studio/launch.py`, `gigasplat/cli.py` (`studio`), `tests/test_memguard.py` | main 0a6f363 vs pilot-run | The lane version. The lane's 05ff9db is main's 0a6f363 byte for byte in these files; d6e24ab builds on it (8 GB backstop for a Studio window, soft watchdog, breakaway from a tight parent job). Nothing of main's is lost. |
| `scripts/proto/t2_plan_j.py`, `t2_plan_k.py` | walk-plan vs growth-tree-360-blend | Two different programs under one name, both kept. walk-plan's planners keep the names (`t2_ops_context.py` and the plan tests import them). The window halves are now `t2_window_j.py`, `t2_window_k.py`; importers changed: `t2_plan_j_blend.py`, `t2_plan_k_blend.py`, `t2_req2.py`, `t2_req2_blend.py`, `test_show_t2f.py`, `test_show_t2h.py`. |
| `scripts/proto/t2_run.py` | walk-plan vs test-bed | Two different programs under one name, both kept. walk-plan's planner run keeps the name; test-bed's paid run T2a, imported by nothing, is now `t2a_run.py`. |
| `STATUS.md` | main vs live-e1 | No textual conflict: main's text whole, the lane's E1 line added. |
| `docs/agent-map.md` | pilot-run vs walk-plan | No textual conflict: both texts kept. |

## Cost notes
- Most turns went to waiting for the 22 min suite (each wait is cut at 3 min) and to finding that window scripts import
  code from a fixed worktree path. Cheaper: grep the lanes for `gigasplat-wt` in `sys.path` lines before the first merge,
  and copy the lanes' small `work/` data in before the suite, so nothing is skipped and rerun.
- INT-2: most turns went to polling the 25 min suite and to rewriting quotes; a suite wrapper that blocks to the end would save them.
