"""S19: compact R-table and stats of s18_run.py outputs (summary.json + req.json per run dir), one block per dir.

  python -X utf8 scripts/proto/s19_table.py work/s19/mexica work/s19/mexica_b65 ...
"""
import json
import sys
from pathlib import Path


def short(v, n=70):
    s = json.dumps(v, default=float)
    return s if len(s) <= n else s[:n] + "..."


def main():
    for d in sys.argv[1:]:
        p = Path(d)
        if not (p / "summary.json").exists():
            print(f"== {d}: no summary.json")
            continue
        st = json.loads((p / "summary.json").read_text(encoding="utf-8"))
        rq = json.loads((p / "req.json").read_text(encoding="utf-8")) if (p / "req.json").exists() else {}
        vp = st.get("viewer_plan") or {}
        lb = st.get("look_back") or {}
        rs = st.get("round_sizes") or []
        x2 = st.get("need_x2") or {}
        print(f"== {d}")
        for r in rq.get("rows") or []:
            print(f"  {r['R']} {'PASS' if r['pass'] else 'FAIL'} {short(r.get('value'))}")
        print(f"  x1: cov {st.get('coverage')} detail15 {st.get('coverage_at_detail')} share15 "
              f"{st.get('vppd15_share_of_covered')} share24 {st.get('vppd24_share_of_covered')} pair {st.get('pair_share')} "
              f"to0.5 {st.get('views_for_0.5')} to0.6 {st.get('views_for_0.6')}")
        print(f"  x2: cov {x2.get('coverage')} pair {x2.get('pair_share')} to0.5 {x2.get('views_for_0.5')} "
              f"to0.6 {x2.get('views_for_0.6')} detail15 {x2.get('coverage_at_detail')}")
        print(f"  views {st.get('views')} stations {st.get('stations')} per_station {st.get('views_per_station')} "
              f"generations {st.get('generations')} rounds {len(rs)} round_sizes {rs}")
        print(f"  look_back {short(lb, 160)}")
        print(f"  fov {st.get('fov_mix')} fov_deg {st.get('fov_deg')} pitch {st.get('pitch_mix')}")
        print(f"  plan_s {st.get('plan_s')} check_s {st.get('check_s')} total_s {st.get('total_s')} ref_R6 "
              f"{st.get('ref_R6')} stop {short(st.get('stop'), 120)}")
        cov600 = (vp.get("views_for_plan") or {})
        print(f"  plan curve views_for_plan {cov600} skipped_stations {vp.get('skipped_stations')}")


if __name__ == "__main__":
    main()
