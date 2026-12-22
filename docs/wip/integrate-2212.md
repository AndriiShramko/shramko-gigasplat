# Integration of the finished lanes (branch `integrate-2212`, 2026-12-22)

One branch with every finished lane on top of `origin/main` 7a054a1, for the lead to merge with `--no-ff`.

## Status

- [x] 1 Merged with `--no-ff`, in this order (origin/ state of 2026-12-22): pilot-run 5a81e64 (holds growth-planner,
      s17-calib, web-import, growth-tree-blend and pilot-checks as of its merge), walk-plan 783d6bc,
      growth-tree-360-blend 68bc075, quality-study ce83868, test-bed 12e7fc7, view-planning-v2 72b2625,
      view-planning-v2b b59bd65, view-planning-budget 72535a5, live-e1 7fcb9da.
- [x] 2 Paths with the Windows user folder replaced by `~` / `Path.home()` (2 docs, 2 scripts).
- [ ] 3 Public scan of the tree.
- [ ] 4 Whole default suite once; every red test explained.
- [ ] 5 Pushed.

Not included: local-train (still running); commits made on pilot-checks, quality-study and test-bed after the states
above.

## Conflicts and how each was resolved

| file | sides | resolution |
|---|---|---|
| `gigasplat/memguard.py`, `gigasplat/studio/launch.py`, `gigasplat/cli.py` (`studio`), `tests/test_memguard.py` | main 0a6f363 vs pilot-run | The lane version. The lane's 05ff9db is main's 0a6f363 byte for byte in these files; d6e24ab builds on it (8 GB backstop for a Studio window, soft watchdog, breakaway from a tight parent job). Nothing of main's is lost. |
| `scripts/proto/t2_plan_j.py`, `t2_plan_k.py` | walk-plan vs growth-tree-360-blend | Two different programs under one name, both kept. walk-plan's planners keep the names (`t2_ops_context.py` and the plan tests import them). The window halves are now `t2_window_j.py`, `t2_window_k.py`; importers changed: `t2_plan_j_blend.py`, `t2_plan_k_blend.py`, `t2_req2.py`, `t2_req2_blend.py`, `test_show_t2f.py`, `test_show_t2h.py`. |
| `scripts/proto/t2_run.py` | walk-plan vs test-bed | Two different programs under one name, both kept. walk-plan's planner run keeps the name; test-bed's paid run T2a, imported by nothing, is now `t2a_run.py`. |
| `STATUS.md` | main vs live-e1 | No textual conflict: main's text whole, the lane's E1 line added. |
| `docs/agent-map.md` | pilot-run vs walk-plan | No textual conflict: both texts kept. |

## Cost notes

