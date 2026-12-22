"""S19c step 6 (Y8): the FOV sweep table of finished s18_run.py plans (summary.json + req.json).

  python scripts/proto/s19_sweep_table.py <N views for "coverage at N"> <label=plan dir> ...
Prints one markdown row per plan: FOV, views, coverage x1, views to 0.5 / 0.6 at x1 (x2), coverage at vppd >= 15, the
>= 15 share, coverage at N views (req.json measures.viewer_curve; the final coverage when the plan has <= N views),
plan time."""
import json
import sys
from pathlib import Path


def main():
    n = int(sys.argv[1])
    print(f"| run | FOV | views | cov x1 | to 0.5 / 0.6 x1 | (x2) | cov vppd>=15 | >=15 share | cov at {n} | plan s |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for spec in sys.argv[2:]:
        label, d = spec.split("=", 1)
        s = json.loads((Path(d) / "summary.json").read_text(encoding="utf-8"))
        req = json.loads((Path(d) / "req.json").read_text(encoding="utf-8"))
        curve = (req.get("measures") or {}).get("viewer_curve")
        at = (curve[n - 1] if len(curve) >= n else curve[-1]) if curve else (
            s["coverage"] if s["views"] <= n else None)
        x2 = s.get("need_x2") or {}
        print(f"| {label} | {s.get('fov_mix')} | {s['views']} | {s['coverage']} | {s['views_for_0.5']} / "
              f"{s['views_for_0.6']} | {x2.get('views_for_0.5')} / {x2.get('views_for_0.6')} | "
              f"{s['coverage_at_detail']} | {s['vppd15_share_of_covered']} | {at} | {s['plan_s']} |")


if __name__ == "__main__":
    main()
