"""S18b step 1: the R-table of an existing mexica tree.json on the exact calibration measure (no re-plan), his 65 vs
ours under the same measure, the sampled planning curve against the exact one, and covered weight per view by pitch.

  venv, PYTHONPATH = this worktree:
  python -X utf8 scripts/proto/s18_compare.py --tree work/s18/mexica_b65/tree.json [--no-his]
Writes <tree dir>/req.json, summary.json, compare.json; prints one JSON line."""
import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

import s18_run                                         # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402
from gigasplat.plan import viewer_cover as vc         # noqa: E402

UP = np.array([0.0, 0.0, 1.0])


def mixes(tree):
    views = vc.view_list(tree)
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    per = Counter(v.get("node") for v in gen)
    return {"views": len(views), "stations": len(per),
            "views_per_station": dict(sorted(Counter(per.values()).items())),
            "fov_mix": dict(sorted(Counter(int(round(v["hfov"])) for v in views).items())),
            "pitch_mix": dict(sorted(Counter(int(round(v["pitch"])) for v in views).items()))}


def per_view(grid, tg, sample, views):
    """Covered target weight per view (share of the sampled total): alone, unique (no other view covers it) and first
    (its step of the curve), grouped by pitch class; for up views (pitch > 10) what they cover."""
    ci, si = vc.cover_pairs(grid, tg, views, sample)
    idx = np.arange(len(tg)) if sample is None else np.asarray(sample)
    W = np.zeros(len(tg))
    W[idx] = tg.weight[idx]
    W /= W.sum()
    nv = len(views)
    alone = np.bincount(ci, weights=W[si], minlength=nv)
    cnt = np.bincount(si, minlength=len(tg))
    u = cnt[si] == 1
    uniq = np.bincount(ci[u], weights=W[si[u]], minlength=nv)
    first = np.full(len(tg), nv, np.int64)
    np.minimum.at(first, si, ci)
    fw = np.bincount(first[first < nv], weights=W[first < nv], minlength=nv)
    pitch = np.array([int(round(v["pitch"])) for v in views])
    out = {}
    for p in sorted(set(pitch)):
        m = pitch == p
        out[str(p)] = {"views": int(m.sum()), "alone_mean": round(float(alone[m].mean()), 4),
                       "unique_mean": round(float(uniq[m].mean()), 4), "first_mean": round(float(fw[m].mean()), 4),
                       "unique_sum": round(float(uniq[m].sum()), 4), "first_sum": round(float(fw[m].sum()), 4)}
    upv = np.flatnonzero(pitch > 10)
    if len(upv):
        m = np.isin(ci, upv)
        s, c = si[m], ci[m]
        nz = tg.normal[s] @ UP
        cz = np.array([v["c"][2] for v in views])[c]
        dz = tg.pos[s, 2] - cz
        w = W[s]
        sw = max(w.sum(), 1e-12)
        um = np.isin(ci[u], upv)
        su = si[u][um]
        out["up_views_cover"] = {
            "pairs": int(m.sum()), "weight_pairs": round(float(sw), 4),
            "normal_down_share": round(float(w[nz < -0.5].sum() / sw), 4),
            "normal_side_share": round(float(w[np.abs(nz) <= 0.5].sum() / sw), 4),
            "normal_up_share": round(float(w[nz > 0.5].sum() / sw), 4),
            "above_camera_share": round(float(w[dz > 0].sum() / sw), 4),
            "target_dz_m_median": round(float(np.median(dz)), 2),
            "dist_m_median": round(float(np.median(np.linalg.norm(tg.pos[s] - np.array([v["c"] for v in views])[c],
                                                                    axis=1))), 2),
            "unique_targets": int(len(su)), "unique_weight": round(float(W[su].sum()), 4),
            "unique_normal_down_share": round(float(W[su][tg.normal[su] @ UP < -0.5].sum() / max(W[su].sum(), 1e-12)), 4)}
    return out


def measure(grid, tree):
    t0 = time.perf_counter()
    rep, tg, sample, cov, pair = vc.tree_measure(grid, tree)
    k = np.flatnonzero(np.asarray(rep["curve"]) >= tr.VIEWER_R5)
    rep["views_for_R5"] = int(k[0]) + 1 if len(k) else None
    pv = per_view(grid, tg, sample, vc.view_list(tree))
    return rep, pv, round(time.perf_counter() - t0, 1)


def row(rep, mx):
    return {"coverage": rep["coverage"], "pair_share": rep["pair_share"], "tops_share": rep["tops_share"],
            "views_for_0.5": rep["views_for_0.5"], "views_for_0.6": rep["views_for_0.6"],
            "views_for_R5": rep.get("views_for_R5"), "coverage_at_detail": rep.get("coverage_at_detail"),
            "vppd15_share_of_covered": rep.get("vppd15_share_of_covered"),
            "vppd24_share_of_covered": rep.get("vppd24_share_of_covered"), **mx}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    ap.add_argument("--no-his", action="store_true")
    a = ap.parse_args()
    tp_ = Path(a.tree)
    out = tp_.parent
    t0 = time.perf_counter()
    grid, his, _ = s18_run.mexica()
    ours = json.loads(tp_.read_text(encoding="utf-8"))
    rep_o, pv_o, s_o = measure(grid, ours)
    # S19 Y6: R6's reference is his 65 on the same measure (need x 1), not the x 2 numbers of HIS_REF
    if a.no_his:
        hr = vc.tree_measure(grid, his)[0]
        k = np.flatnonzero(np.asarray(hr["curve"]) >= tr.VIEWER_R5)
        hr["views_for_R5"] = int(k[0]) + 1 if len(k) else None
    else:
        hr, pv_h, s_h = measure(grid, his)
    ref = {"views_for_0.5": hr["views_for_0.5"] or 65, "views_for_R5": hr["views_for_R5"] or 65}
    req = tr.check_requirements(ours, grid, ref=ref, viewer_report=rep_o)
    (out / "req.json").write_text(json.dumps(req, indent=1, default=float), encoding="utf-8")
    st = s18_run.stats(ours, req)
    st.update(scene="mexica", from_tree=str(tp_), total_s=round(time.perf_counter() - t0, 1))
    (out / "summary.json").write_text(json.dumps(st, indent=1, default=float), encoding="utf-8")
    plan_curve = [c[1] for c in ours.get("curve") or []]       # [view k, planning coverage after it]
    exact = rep_o["curve"]
    gap = {str(k): {"plan": plan_curve[k - 1] if len(plan_curve) >= k else None,
                    "exact": exact[k - 1] if len(exact) >= k else None} for k in (9, 14, 25, 46, 65) if k <= len(exact)}
    cmp = {"ours": row(rep_o, mixes(ours)), "ours_per_pitch": pv_o, "ours_measure_s": s_o,
           "plan_vs_exact": gap, "curve_of": ours.get("curve_of"),
           "viewer_plan": {k: v for k, v in (ours.get("viewer") or {}).items() if k != "zone"},
           "rows": [{"R": r["R"], "pass": r["pass"], "value": r.get("value")} for r in req["rows"]]}
    cmp["ref_R6"] = ref
    if not a.no_his:
        cmp.update(his=row(hr, mixes(his)), his_per_pitch=pv_h, his_measure_s=s_h)
    (out / "compare.json").write_text(json.dumps(cmp, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: cmp.get(k) for k in ("ours", "his", "plan_vs_exact")}, default=float), flush=True)
    print(json.dumps([[r["R"], r["pass"]] for r in req["rows"]]), flush=True)


if __name__ == "__main__":
    main()
