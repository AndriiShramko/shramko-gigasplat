"""S19c step 1: the Y7 picture checks in numbers (system python, PYTHONPATH = this worktree).

  python scripts/proto/s19_y7pics.py <plan dir with tree.json> <grid.npz>

Same stations, zone and b as s18_show.py. Prints one JSON line:
- heaps: S20 Z1a, the planner's rule (``gigasplat.plan.heaps``): 3 stations pairwise closer than 0.5 max(b_i, b_j) in
  XY with each station's own b; triples joined where they share a station; the S19c count with the median b is kept
  as ``heaps_median_b``;
- empty: the viewer-zone share whose nearest station (XY) is farther than b (that is, inside an empty disk of
  diameter > 2 b), and the largest such distance in b;
- r3_open: visible station pairs closer than r more than one phase apart (R3, as s18_show)."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from gigasplat.plan import heaps as hp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan.tree_order import los_free
from gigasplat.plan.tree_requirements import phase_of, trunk_phase_gens


def main():
    out = Path(sys.argv[1])
    t = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    g = tp.load_grid(sys.argv[2])
    S = t["settings"]
    used = {v["node"] for v in t["views"] if v["order"]}
    nodes = [n for n in t["nodes"] if n["id"] in used]
    P = np.array([n["position"] for n in nodes])
    ng = np.array([int(n["gen"]) for n in nodes])
    trunk = next(n for n in nodes if n["parent"] is None)
    src = ((t.get("viewer") or {}).get("zone") or {}).get("trunk") or trunk["position"]
    Z, zst = vc.viewer_zone(g, src)
    drop = (((t.get("viewer") or {}).get("zone") or {}).get("z13c") or {}).get("drop_ij") or []
    if drop:                                                # S21 Z13c: the planner's unreachable zone cells
        Z[tuple(np.asarray(drop).T)] = np.nan
    r = pg.spacing(pg.station_depth(g, P, P[:, 2] - g.walk_at(P), S["cam_height"], S["max_dist"]),
                   [n["fov_h_deg"] for n in nodes])
    b = float(np.median(r))
    kd = cKDTree(P[:, :2])
    groups = kd.query_ball_point(P[:, :2], 0.5 * b)        # S19c's count (median b), kept for comparison
    sizes = np.array([len(x) for x in groups])
    heaps_med = {tuple(sorted(groups[i])) for i in np.flatnonzero(sizes >= 3)}
    triples, heaps = hp.heap_groups(P, r)                   # S20 Z1a: the planner's rule (own b per station)
    ii, jj = np.nonzero(np.isfinite(Z))
    C = np.c_[g.origin[0] + (ii + 0.5) * g.vox, g.origin[1] + (jj + 0.5) * g.vox]
    dist, _ = kd.query(C)
    far = dist > b
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.5 * (r[:, None] + r[None]), 1))
    vis = los_free(g, P[I], P[J]) if len(I) else np.zeros(0, bool)
    ph = phase_of(ng, trunk_phase_gens(t))
    bad = int(np.sum(np.abs(ph[I[vis]] - ph[J[vis]]) > 1))
    worst = C[np.argmax(dist)]
    print(json.dumps({
        "plan": str(out), "stations": len(P), "b_median_m": round(b, 2), "zone_m2": round(zst["area_m2"], 1),
        "heaps_3plus": len(heaps), "heap_triples": len(triples), "largest_heap": max((len(h) for h in heaps), default=0),
        "heap_xy": [np.round(P[list(h)][:, :2].mean(0), 1).tolist() for h in heaps[-3:]],
        "heaps_median_b": len(heaps_med), "largest_heap_median_b": int(sizes.max()),
        "zone_share_farther_than_b": round(float(far.mean()), 3),
        "zone_m2_farther_than_b": round(float(far.sum() * g.vox ** 2), 1),
        "max_empty_dist_b": round(float(dist.max() / b), 2), "max_empty_at_xy": np.round(worst, 1).tolist(),
        "r3_open_pairs": bad, "visible_pairs_lt_r": int(vis.sum()),
        # S20 Z2: views at the photo's station, and views at stations within 0.5 b of it in XY
        "photo_station_views": sum(1 for v in t["views"] if v["order"] and v["node"] == trunk["id"]),
        "views_within_half_b_of_photo": sum(1 for v in t["views"] if v["order"] and np.linalg.norm(
            np.asarray(next(n["position"] for n in nodes if n["id"] == v["node"]))[:2]
            - np.asarray(trunk["position"])[:2]) < 0.5 * b)}))


if __name__ == "__main__":
    main()
