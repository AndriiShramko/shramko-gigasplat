"""S17b step 3 diagnosis on the real grid: what limits R5 / R7 / R8 / R9 on the uncapped mould plan.

One plan per variant (settings of work/tree_s17 plus overrides given as JSON on the command line), then the R-table
rows R4-R9, the per-band rounds and why each band ended (the gate or the gain floor), and where the uncovered
lattice-visible cells are. Usage:
  python scripts/proto/s17b_diag.py <grid.npz> <label>=<json overrides> ...   (e.g. off='{"prune": false}')"""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree_s16 as gt  # noqa: E402

from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan import tree_requirements as tr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def main():
    grid = gt.load_plan_grid(sys.argv[1])
    base = json.loads((ROOT / "work" / "tree_s17" / "settings.json").read_text(encoding="utf-8"))
    pose = json.loads((gt.OUT / "pose.json").read_text(encoding="utf-8"))
    ph, _ = gt.photo_pose_corrected(pose, grid.meta.get("frame_fix", np.eye(4).tolist()))
    for arg in sys.argv[2:]:
        label, js = arg.split("=", 1)
        S = tp.normalize_settings(dict(base, max_views=0, **json.loads(js)))
        t0 = time.perf_counter()
        t = tp.plan(grid, S, ph)
        dt = time.perf_counter() - t0
        w = t["wave"]
        rep = tr.check_requirements(t, grid)
        rows = {r["R"]: r for r in rep["rows"]}
        print(f"== {label} {js}: plan {dt:.1f} s, views {t['n_generated']}, coverage {t['coverage_total']}, "
              f"prune {w['prune']}", flush=True)
        for R in ("R4", "R5", "R6", "R7", "R8", "R9"):
            print(f"  {R} {'PASS' if rows[R]['pass'] else 'FAIL'} "
                  f"{ {k: v for k, v in rows[R]['value'].items() if k != 'examples'} }")
        m = rep["measures"]
        print(f"  measures stations {m['stations']} per layer {m['stations_per_layer']} vps {m['views_per_station']} "
              f"nn {m['nn']['3d']} pitch {m['pitch_mix']}")
        ends = {"gate": 0, "gain floor": 0, "no candidate": 0}
        per = []
        for b in w["band_stats"]:
            rs = b["rounds"]
            if not rs:
                ends["no candidate"] += 1
                continue
            ends["gate" if rs[-1][0] == 0 else "gain floor"] += 1
            per.append(f"{b['band']}:{b['stations']}st/{b['views_cand']}v/r1gate{rs[0][0]}/" +
                       "+".join(str(x[1]) for x in rs))
        print(f"  band ends {ends}; per band (stations / views / round-1 gate ok / chosen per round): {' '.join(per)}")
        # uncovered lattice-visible cells: are they in reach of a chosen station (within max_dist, any band)?
        LV = tr.lattice_visible(grid, t["settings"])
        cov = np.zeros(len(grid.surf), bool)
        gen = [v for v in t["views"] if v["order"]]
        C2W = [np.array(v["c2w"]) for v in gen]
        from gigasplat.plan import photogrammetry as pg
        cell, valid, _, dirs = pg.cast_views(grid, [c[:3, 3] for c in C2W], [c[:3, :3] for c in C2W],
                                             [v["fov_h_deg"] for v in gen], t["settings"]["max_dist"])
        cov[cell[valid & (cell >= 0)]] = True
        unc = np.flatnonzero(LV & ~cov)
        cpos = grid.cell_centres(unc) if hasattr(grid, "cell_centres") else None
        msg = f"  uncovered lattice-visible {len(unc)} of {int(LV.sum())}"
        if cpos is not None:
            st = np.array([n["position"] for n in t["nodes"]])
            d = np.min(np.linalg.norm(cpos[:, None, :2] - st[None, :, :2], axis=2), axis=1)
            msg += f"; XY distance to the nearest station p50 / p90 {np.percentile(d, 50):.1f} / {np.percentile(d, 90):.1f} m"
        print(msg, flush=True)


if __name__ == "__main__":
    sys.exit(main())
