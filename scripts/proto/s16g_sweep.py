"""S16e K2 (docs/wip/growth-tree-s16.md, stage 7): sweep ring_m = node_gap over the real grid, uncapped default
settings otherwise. One process, the grid loaded once. Writes work/tree/s16g_sweep.json and prints one line per value.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python scripts/proto/s16g_sweep.py > work/tree/s16g_sweep.log
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree_s16 as g16  # noqa: E402

from gigasplat.plan import tree_plan as tp  # noqa: E402

VALUES = [float(v) for v in (sys.argv[1].split(",") if len(sys.argv) > 1 else (4, 6, 8, 10))]


def views_for(curve, frac):
    return next((v for v, c in curve if c >= frac), None)


def main():
    t = time.perf_counter()
    grid = g16.load_plan_grid(None)
    print(f"grid load {time.perf_counter() - t:.1f} s, reachable {grid.n_reach}", flush=True)
    pose = json.loads((g16.OUT / "pose.json").read_text(encoding="utf-8"))
    ph, _ = g16.photo_pose_corrected(pose, grid.meta.get("frame_fix", np.eye(4).tolist()))
    rows = []
    for r in VALUES:
        S = dict(tp.settings_defaults(), ring_m=r, node_gap=r, max_views=0)
        t = time.perf_counter()
        try:
            tree = tp.plan(grid, S, ph)
            err = None
        except Exception as e:                       # an OrderError is a result of the sweep, not a crash
            tree, err = None, f"{type(e).__name__}: {e}"
        dt = time.perf_counter() - t
        if tree is None:
            row = {"ring_m": r, "error": err, "wall_s": round(dt, 2)}
        else:
            w, oc, cv = tree["wave"], tree["order_check"], tree["curve"]
            tiers = {}
            for v in tree["views"]:
                if v["order"]:
                    tiers[v["tier"]] = tiers.get(v["tier"], 0) + 1
            row = {"ring_m": r, "views_grown": w["budget"]["views_grown"], "views_kept": tree["n_generated"],
                   "nodes": len(tree["nodes"]), "rings": w["rings"], "coverage": tree["coverage_total"],
                   "v50": views_for(cv, 0.5), "v80": views_for(cv, 0.8), "v90": views_for(cv, 0.9),
                   # none of the values reached 0.5 in the first sweep: the lower levels decide (brief, Status)
                   "v10": views_for(cv, 0.1), "v20": views_for(cv, 0.2), "v25": views_for(cv, 0.25),
                   "curve": cv,
                   "cov_at_120": next((c for v, c in cv if v == 120), None),
                   "plan_s": tree["summary"]["plan_s"], "order_check_s": tree["summary"].get("order_check_s"),
                   "wall_s": round(dt, 2), "order_ok": oc["ok"],
                   "abcd": [oc["a"]["nodes_split"], oc["b"]["views_after_a_higher_ring_started"],
                            oc["c"]["ring_gap_gt_1"], oc["d"]["children_not_farther"]],
                   "spearman": oc["e"]["spearman"], "nodes_per_tier": w["nodes_per_tier"], "views_per_tier": tiers,
                   "stop": tree["stop_reason"]}
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "curve"}), flush=True)
        tree = None
    Path(g16.OUT / "s16g_sweep.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("| ring_m = node_gap | grown | kept | nodes | coverage | views 0.5 / 0.8 / 0.9 | views 0.1 / 0.2 / 0.25 | "
          "cov at 120 | plan s | check (a)-(d) | Spearman |")
    for x in rows:
        if "error" in x:
            print(f"| {x['ring_m']:g} | error: {x['error'][:80]} |")
            continue
        print(f"| {x['ring_m']:g} | {x['views_grown']} | {x['views_kept']} | {x['nodes']} | {x['coverage']} | "
              f"{x['v50']} / {x['v80']} / {x['v90']} | {x['v10']} / {x['v20']} / {x['v25']} | {x['cov_at_120']} | {x['plan_s']} | "
              f"{'ok' if x['order_ok'] else 'FAIL'} {x['abcd']} | {x['spearman']} |")


if __name__ == "__main__":
    main()
