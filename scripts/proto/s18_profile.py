"""S18b step 2: profile one mexica plan (cProfile, cumulative), write the tree and the top costs.

  venv, PYTHONPATH = this worktree:
  python -X utf8 scripts/proto/s18_profile.py --out work/s18/prof_b65 [--set max_views=65 ...]
Writes <out>/tree.json, <out>/profile.txt (top 25 cumulative, top 25 tottime), <out>/plan_s.json."""
import argparse
import cProfile
import io
import json
import pstats
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

import s18_run                                         # noqa: E402
from gigasplat.plan import tree_plan as tp            # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", nargs="*", default=["max_views=65"])
    ap.add_argument("--no-profile", action="store_true")
    ap.add_argument("--scene", choices=("mexica", "splats1"), default="mexica")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    S = {k: s18_run._val(v) for k, v in (x.split("=", 1) for x in a.set)}
    if a.scene == "mexica":
        grid, _, pose = s18_run.mexica()
    else:                                             # S19c: splats-1, loaded as s18_run.py does
        import growth_tree_s16 as gs
        grid = gs.load_plan_grid(None)
        pj = json.loads((gs.OUT / "pose.json").read_text(encoding="utf-8"))
        pose, _ = gs.photo_pose_corrected(pj, grid.meta.get("frame_fix", np.eye(4).tolist()))
    pr = cProfile.Profile()
    t0 = time.perf_counter()
    if a.no_profile:
        tree = tp.plan(grid, S, pose)
    else:
        tree = pr.runcall(tp.plan, grid, S, pose)
    dt = time.perf_counter() - t0
    tree["photo_pose"] = {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v)
                          for k, v in pose.items()}
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    if not a.no_profile:
        buf = io.StringIO()
        ps = pstats.Stats(pr, stream=buf)
        ps.sort_stats("cumulative").print_stats(25)
        ps.sort_stats("tottime").print_stats(25)
        (out / "profile.txt").write_text(buf.getvalue(), encoding="utf-8")
    vi = {k: v for k, v in (tree.get("viewer") or {}).items() if k != "zone"}
    info = {"plan_s": round(dt, 1), "profiled": not a.no_profile, "settings": S,
            "views": sum(1 for v in tree["views"] if v.get("order")), "generations": len(tree.get("generations") or []),
            "coverage_plan": vi.get("coverage_plan"), "views_for_plan": vi.get("views_for_plan"),
            "stop": str(tree.get("stop_reason"))[:160], "prune": (tree.get("wave") or {}).get("prune")}
    (out / "plan_s.json").write_text(json.dumps(info, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in info.items() if k != "prune"}, default=float), flush=True)


if __name__ == "__main__":
    main()
