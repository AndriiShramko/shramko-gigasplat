"""Lane walk-plan N1d (docs/wip/walk-plan.md, "## N1d"): the walk plan along «тест 2» (his straight foot path, 11
frames). Inputs read in place (read only): C:/dev/gigasplat-wt/web-import/work/web_t2 (README.txt there).

  venv, under memguard, from the worktree root:
  ... t2_run.py check                                        -> his 11 cameras vs tree_his, grid load, W9 of his own
  ... t2_run.py plan foot|foot3 --cap N [--out DIR] [--set k=v ...]   (cap = new views; foot3 = foot + one tier +3 m)
  ... t2_run.py sweep work/t2/sweep                         -> table.md, rows.json, elbow per variant
  ... t2_run.py export DIR [OUT]                            -> work/t2/plan/ or OUT (tree.json, requests.json, fusion.json)
  ... t2_run.py r9 DIR                                      -> N1f W13: R9 pair share without / with his fusion-only frames
  system python (matplotlib): t2_run.py pics DIR OUTDIR      -> top.png, side.png (Russian labels)
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

T2 = Path("C:/dev/gigasplat-wt/web-import/work/web_t2")
OUT = ROOT / "work" / "t2"


def load():
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import walk_plan as wp
    grid = tp.load_grid(str(T2 / "grid_t2.npz"))
    k = np.load(T2 / "grid_known.npz")               # N1e W10: the seen-occupied voxels apart from unknown space
    grid.known_occ = np.unpackbits(k["seen_occupied"], count=int(np.prod(grid.shape))).astype(bool)
    his = json.loads((T2 / "tree_his.json").read_text(encoding="utf-8"))
    v0 = min((v for v in his["views"] if v.get("order")), key=lambda v: v["order"])
    c2w = np.asarray(v0["c2w"], np.float64)
    f = -c2w[:3, 2]
    pose = {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))), "hfov": float(v0["fov_h_deg"])}
    fr = wp.load_atlas_walk(T2 / "cameras.json", his["frame_fix"])
    # N1g W14: the grid covers his whole path tube plus PAD_M around it (unknown voxels; web-import files untouched)
    grid, _ = wp.pad_grid(grid, np.array([np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]))
    return grid, his, pose, fr


def view_list(tree, his_only=False):
    """Views of a tree for W9: [{"c2w", "fov_h", "fov_v", "id"}] (new views: order set, not the photo)."""
    out = []
    for v in tree["views"]:
        if not v.get("order") or (not his_only and (v.get("photo") or v["order"] == 1)):   # N1e: order 1 = photo
            continue
        fh = float(v.get("fov_h_deg") or v.get("fov") or 0)
        w, h = float(v.get("w") or 16), float(v.get("h") or 9)
        fv = float(v.get("fov_v_deg") or math.degrees(2 * math.atan(math.tan(math.radians(fh) / 2) * h / w)))
        out.append({"c2w": v["c2w"], "fov_h": fh, "fov_v": fv, "id": v.get("id")})
    return out


def w9(lines, views, frames=None):
    """W9 (N1k W20: his frames ``frames`` count as views too, they are in the fusion)."""
    from gigasplat.plan import walk_plan as wp
    return wp.w9_cover(lines, views, frames)


def sphere_views(tree):
    """The photo sphere's views (W15 / W18: node N0, dir S<yaw>P<pitch>) as direction_cover dicts."""
    sub = dict(tree, views=[v for v in tree["views"] if str(v.get("dir", "")).startswith("S") and v.get("node") == "N0"])
    return view_list(sub)


def check():
    from gigasplat.plan import walk_plan as wp
    grid, his, pose, fr = load()
    P = np.array([f["position"] for f in fr])
    Q = np.array([np.asarray(v["c2w"])[:3, 3] for v in sorted(his["views"], key=lambda v: v["order"])])
    lines = [P[ln] for ln in wp.walk_lines(P)]
    rep = {"cams_vs_tree_his_max_m": round(float(np.abs(P - Q).max()), 6), "lines": [len(x) for x in lines],
           "hfov": round(pose["hfov"], 3), "grid_shape": list(grid.shape),
           "his_over_walk_m": np.round(P[:, 2] - grid.walk_at(P), 2).tolist(),
           "w9_his_11": {k: v for k, v in w9(lines, view_list(his, True)).items() if k != "shares"}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "check.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps(rep))


VARIANTS = {"foot": {"walk_variant": "foot"},
            "foot3": {"walk_variant": "drone", "walk_tiers_m": [3.0], "walk_ring": False}}


PLAN_I = OUT / "plan_i"
P1 = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p1/p1")      # N1o: the bought request 1 (read only)
P2 = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p2/p2")      # N1p: the bought request 2 (read only)
BOUGHT = ((P1, PLAN_I / "tree.json"), (P2, OUT / "plan_j" / "P_full" / "tree.json"))   # with the tree each was made of
P3_O2 = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p3/p3_o2")  # N2: request 3, its operation 2 (read only)
BOUGHT_ALL = BOUGHT + ((P3_O2, OUT / "plan_k" / "tree.json"),)        # N2: everything bought and checked so far
QA = Path("C:/dev/gigasplat-wt/pilot-checks/work/qa/rescore")        # P0e: the bought requests scored again (read only)
RESCORED = {P1: QA / "new_p1" / "verdict.json", P2: QA / "new_p2" / "verdict.json", P3_O2: QA / "new_p3" / "verdict.json"}


def states(d):
    """N2: how a bought folder's verdicts are read since P0e (``walk_bought.read_verdict``'s keywords): unchecked is a
    state of its own, a re-score replaces the verdicts the folder was delivered with."""
    return dict(compared=True, rescored=RESCORED.get(Path(d)))


def load_bought(grid, his, p1=P1, plan_tree=PLAN_I / "tree.json", now=False):
    """N1o: the accepted views of the bought request 1 (cameras of plan_i's tree, the request was made from them) and
    their real depth put into ``grid`` / ``grid.known_occ`` in place. ``now`` (N2): the verdicts as ``states`` reads
    them: a view compared with nothing is not known ground. -> (walk_bought setting, report)."""
    from gigasplat.plan import walk_bought as wb
    t = json.loads(Path(plan_tree).read_text(encoding="utf-8"))
    acc, bad = wb.accepted_views(p1, t["views"], his["frame_fix"], **(states(p1) if now else {}))
    rep = wb.add_depth(grid, grid.known_occ, acc, wb.file_loader(Path(p1) / "real"))
    rep.update(accepted=[a["id"] for a in acc], failed=bad,
               camera_pos_err_max_m=max(a.get("pos_err_m", 0.0) for a in acc))
    return [{"id": a["id"], "c2w": a["c2w"], "fov": a["fov"]} for a in acc], rep


def load_bought_n(grid, his, n=None, bought=None, now=False):
    """N1p: the first ``n`` bought requests: accepted views (their real depth goes into ``grid`` in place, in order)
    and the poses that are bought but not known (failed, holdout). ``bought``: other (folder, tree.json) pairs than
    BOUGHT (P3-R: with the checked operations of a request). ``now`` (N2): the verdicts of today (``states``); the
    report then lists the ``unchecked`` views, neither known nor refused. -> (walk_bought, walk_refused, report)."""
    from gigasplat.plan import walk_bought as wb
    acc, ref, rep = [], [], {"requests": [], "accepted": [], "failed": [], "holdout": []}
    for q, (d, tree) in enumerate((bought or BOUGHT)[:n], 1):
        a, r = load_bought(grid, his, d, tree, now)
        x = wb.refused_views(d, json.loads(Path(tree).read_text(encoding="utf-8"))["views"], **(states(d) if now else {}))
        if now:
            rep["unchecked"] = rep.get("unchecked", []) + wb.unchecked_views(wb.read_verdict(d, **states(d)))
        acc += [dict(b, request=q) for b in a]
        ref += [dict(b, request=q) for b in x]
        rep["requests"].append({k: v for k, v in r.items() if k not in ("accepted", "failed")})
        rep["accepted"] += r["accepted"]
        rep["failed"] += [b["id"] for b in x if b["why"] == "failed"]
        rep["holdout"] += [b["id"] for b in x if b["why"] == "holdout"]
    return acc, ref, rep


def plan(variant, cap, extra, out, bought=0):
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import viewer_cover as vc
    from gigasplat.plan import walk_plan as wp
    import s18_run as s18
    t0 = time.perf_counter()
    grid, his, pose, fr = load()
    ws = wp.walk_settings(fr, variant=VARIANTS[variant]["walk_variant"])
    # zone_reach off: Z13c chain_free tries every viewer-zone cell (valid + node_ok) and took > 8 min on t2 (stack
    # dumps, work/t2/stack_foot_c32.txt); with it off the plan takes ~50 s
    S = {"max_views": cap + 1, **ws, "walk_height": "his", "walk_context": "frames", "zone_reach": False,
         "walk_scene": "path", **VARIANTS[variant], **extra}          # N1e W10: «тест 2» has no splat
    brep = None
    if bought:                                        # N1o: request 1 bought; its accepted views and depth are known
        S["walk_bought"], S["walk_refused"], brep = load_bought_n(grid, his, int(bought))
        print(json.dumps({"bought": {k: v for k, v in brep.items() if k != "accepted"}}), flush=True)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tree = tp.plan(grid, S, pose)
    if brep is not None:
        tree["bought"] = brep
    tree["photo_pose"] = {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v)
                          for k, v in pose.items()}
    lines = [np.asarray(x) for x in ws["walks"]]
    tree["w9"] = {k: v for k, v in w9(lines, view_list(tree), ws["walk_frames"]).items()}   # N1k W20
    tree["w9_own_views"] = {k: v for k, v in w9(lines, view_list(tree)).items() if k != "shares"}
    tree["anchor"] = wp.anchor_share(grid, grid.known_occ, sphere_views(tree))                 # N1k W19
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    hm = dict(his, nodes=[{"id": v["id"], "position": np.asarray(v["c2w"])[:3, 3].tolist()} for v in his["views"]],
              views=[dict(v, node=v["id"]) for v in his["views"]])     # his 11 as a tree for tree_measure
    try:
        hr = vc.tree_measure(grid, hm)[0]
        k = np.flatnonzero(np.asarray(hr["curve"]) >= tr.VIEWER_R5)
        ref = {"views_for_0.5": hr["views_for_0.5"] or 11, "views_for_R5": int(k[0]) + 1 if len(k) else 11}
    except ValueError as e:                            # his photo camera has no surface under it in grid_t2
        hr, ref = {"error": str(e)}, {"views_for_0.5": 11, "views_for_R5": 11}
    his_pos = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]
    # N1e: R checks on the corridor; N1f W13: his fusion-only frames count in the pair share (R9)
    krep, w10 = wp.w10_measure(grid, grid.known_occ, tree, lines, his_pos, his_frames=ws["walk_frames"],
                               nmv_at=wp.path_stations(lines, 2.0)[:4])                        # N1k W19 NMV
    tree["w10_measure"] = w10
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    rep = tr.check_requirements(tree, grid, ref=ref, viewer_report=krep)
    (out / "req.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
    st = s18.stats(tree, rep)
    st.update(scene="t2", variant=variant, settings={k: v for k, v in S.items() if k not in ("walks", "walk_frames")},
              walk=tree["viewer"].get("walk"), his11_coverage=hr.get("coverage"), his11_pair_share=hr.get("pair_share"),
              w9={k: v for k, v in tree["w9"].items() if k != "shares"}, w10=w10,
              w9_shares=tree["w9"]["shares"], w9_own_views=tree["w9_own_views"], anchor=tree["anchor"],
              nmv=w10.get("nmv"), w15=(tree["viewer"].get("walk") or {}).get("w15"),
              total_s=round(time.perf_counter() - t0, 1))
    (out / "summary.json").write_text(json.dumps(st, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: st.get(k) for k in ("variant", "views", "coverage", "pair_share", "w9", "w10",
                                             "total_s")}, default=float)[:2000], flush=True)


def _row(d):
    import walk_run as wr
    r = wr._row(d)
    s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    t = json.loads((d / "tree.json").read_text(encoding="utf-8"))
    r["w9_mean"], r["w9_min"] = s["w9"]["mean"], s["w9"]["min"]
    r["w9_worst"] = s["w9"]["worst"]
    sh = s.get("w9_shares") or []                                   # N1k: stations 0-3 and 20-23, NMV, ANCHOR
    r["w9_0_3"], r["w9_20_23"] = sh[:4], sh[20:24]
    nm, an, w15 = s.get("nmv") or {}, s.get("anchor") or {}, s.get("w15") or {}
    r["nmv2"], r["nmv3"], r["anchor_med"], r["anchor_min"] = nm.get("ge2"), nm.get("ge3"), an.get("median"), an.get("min")
    r["sphere"], r["sphere_ring_to_w9"] = w15.get("views"), w15.get("ring_views_to_target")
    r["copy_vs_his"] = ((t["viewer"].get("walk") or {}).get("copy_vs_his") or {}).get("flagged")
    r["second_w9"] = (((t["viewer"].get("walk") or {}).get("w10") or {}).get("second_w9") or {}).get("passed")  # row D
    r["his_in_ctx"] = sum(c.startswith("his") for q in t["requests"] for c in q.get("context", []))
    w = s.get("w10") or {}
    r["known"], r["shell"], r["objective"] = w.get("known_coverage"), w.get("shell_coverage"), w.get("objective")
    r["his_min"] = w.get("min_dist_to_his_m")
    r["overlap"] = [x["shared_share"] for x in (t["viewer"].get("export") or {}).get("per_request", [])[1:]]
    r["r9_own"] = w.get("known_pair_share_own_views")             # N1f W13: R9 without his fusion-only frames
    V = [v for v in t["views"] if (v.get("order") or 0) > 1]
    per = {}
    for v in V:
        per[v["node"]] = per.get(v["node"], 0) + 1
    r["per_station_max"] = max(per.values()) if per else 0
    st = ((t["viewer"].get("walk") or {}).get("start") or {}).get("stations") or []
    near = [v for v in V if (v["c2w"][0][3] - t["photo_pose"]["position"][0]) ** 2 + (v["c2w"][1][3] -
            t["photo_pose"]["position"][1]) ** 2 <= wp_start() ** 2]
    r["start_stations"], r["start_views"] = len(st), len(near)    # N1f W11: the first 6 m (views: xy from the photo)
    return r


def wp_start():
    from gigasplat.plan import walk_plan as wp
    return wp.START_M


def sweep_table(root):
    from gigasplat.plan import cap_sweep as cs
    rows = {d.name: _row(d) for d in sorted(root.iterdir()) if (d / "summary.json").exists()}
    f = lambda x, n=4: "-" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))
    L = ["| run | corridor known | shell | objective (mean) | W9 mean / min | W9 worst 3 (i: share) | targets | "
         "per station max | start 6 m stations / views | requests | cross pairs | overlap share (req 2..) | "
         "copy flags (dropped) | copy vs his | R9 own / with his | fusion frames | min m to his |", "|" + "---|" * 17]
    for k, r in rows.items():
        wst = ", ".join(f"{x[0]}: {x[2]:.2f}" for x in r["w9_worst"])
        L.append(f"| {k} | {f(r['known'])} | {f(r['shell'])} | {f(r['objective'])} | {f(r['w9_mean'], 3)} / "
                 f"{f(r['w9_min'], 3)} | {wst} | {r['targets']} | {r['per_station_max']} | {r['start_stations']} / "
                 f"{r['start_views']} | {r['requests']} | {f(r['cross'])} | {r['overlap']} | "
                 f"{r['copy']} ({r['dropped']}) | {r['copy_vs_his']} | {f(r['r9_own'])} / {f(r['pair'])} "
                 f"{'pass' if r['R9'] else 'fail'} | {r['fusion']} | {r['his_min']} |")
    picks = {}
    for v in sorted({k.split("_c")[0] for k in rows}):
        cov = {int(k.split("_c")[1]): r["objective"] for k, r in rows.items() if k.startswith(v + "_c") and
               k.split("_c")[1].isdigit()}
        if cov:
            picks[v] = cs.elbow_cap(cov)
            L.append(f"\nelbow {v}: cap {picks[v][0]} ({picks[v][1]})")
    txt = "\n".join(L)
    (root / "table.md").write_text(txt + "\n", encoding="utf-8")
    (root / "rows.json").write_text(json.dumps({"rows": rows, "picks": picks}, indent=1), encoding="utf-8")
    print(txt)


def diag(d):
    """N1e step 1: where the measured coverage of an N1d t2 plan (0.105) came from: the viewer measure's targets
    (tree_measure: zone from the trunk, tiers 3, 100k sample seed 0) split by seen-occupied / unknown voxel and by the
    15 m corridor (xy) around his line; the grid faces next to his line."""
    from gigasplat.plan import viewer_cover as vc
    from gigasplat.plan import walk_plan as wp
    grid, his, pose, fr = load()
    tree = json.loads((Path(d) / "tree.json").read_text(encoding="utf-8"))
    rep, tg, sample, cov, pair = vc.tree_measure(grid, tree)
    P = np.array([f["position"] for f in fr])
    lines = [P[ln] for ln in wp.walk_lines(P)]
    m = np.zeros(len(tg), bool)
    m[sample if sample is not None else np.arange(len(tg))] = True
    kn = grid.known_occ[tg.voxel]
    ins = wp.seg_dist(tg.pos, lines, horizontal=True) <= wp.CORRIDOR_M
    W = np.where(m, tg.weight, 0.0)
    tot = W.sum()
    rows = {}
    for name, sel in (("known, in corridor", kn & ins), ("known, outside", kn & ~ins), ("unknown voxel, in corridor",
                      ~kn & ins), ("unknown voxel, outside", ~kn & ~ins)):
        rows[name] = {"targets": int((sel & m).sum()), "weight_share": round(float(W[sel].sum() / tot), 4),
                      "covered_share_of_all": round(float(W[sel & cov].sum() / tot), 4),
                      "coverage_within": round(float(W[sel & cov].sum() / max(W[sel].sum(), 1e-12)), 4)}
    lo, hi = grid.bounds()
    out = {"tree": str(d), "coverage_reproduced": rep["coverage"], "targets_all": int(len(tg)),
           "sampled": int(m.sum()), "zone_m2": rep.get("zone_m2"), "zone_reach": (tree.get("settings") or {}).get(
               "zone_reach"), "rows": rows,
           "grid_faces_from_his_cameras_m": {"x-": round(float((P[:, 0] - lo[0]).min()), 1), "x+": round(float(
               (hi[0] - P[:, 0]).min()), 1), "y-": round(float((P[:, 1] - lo[1]).min()), 1), "y+": round(float(
               (hi[1] - P[:, 1]).min()), 1), "z+": round(float((hi[2] - P[:, 2]).min()), 1)},
           "target_xy_dist_m_p10_50_90": np.round(np.percentile(wp.seg_dist(tg.pos[m], lines, True), [10, 50, 90]),
                                                  1).tolist()}
    (OUT / "n1e").mkdir(parents=True, exist_ok=True)
    (OUT / "n1e" / "diag.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out))


def r9(d):
    """N1f W13: the corridor pair share (R9) of a planned tree without and with his fusion-only frames."""
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import walk_plan as wp
    grid, his, pose, fr = load()
    tree = json.loads((Path(d) / "tree.json").read_text(encoding="utf-8"))
    ws = wp.walk_settings(fr, variant="foot")
    lines = [np.asarray(x) for x in ws["walks"]]
    rep, w = wp.w10_measure(grid, grid.known_occ, tree, lines, [f["position"] for f in fr], his_frames=ws["walk_frames"])
    out = {"tree": str(d), "own_views": rep["pair_share_own_views"], "with_his": rep["pair_share"],
           "his_frames": rep["his_frames_in_pairs"], "R9_min": tr.VIEWER_R9, "coverage": rep["coverage"]}
    print(json.dumps(out))
    return out


def export(d, out=None):
    t = json.loads((Path(d) / "tree.json").read_text(encoding="utf-8"))
    out = Path(out) if out else OUT / "plan"
    out.mkdir(parents=True, exist_ok=True)
    (out / "tree.json").write_text(json.dumps(t, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "requests.json").write_text(json.dumps(t["requests"], indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "fusion.json").write_text(json.dumps(t["fusion"], indent=1, ensure_ascii=False), encoding="utf-8")
    nv = sum(len(q["views"]) for q in t["requests"])
    print(json.dumps({"from": str(d), "requests": len(t["requests"]), "new_views": nv,
                      "fusion_frames": len(t["fusion"]["frames"]), "context": [len(q["context"]) for q in t["requests"]]}))


def pics(d, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = json.loads((Path(d) / "tree.json").read_text(encoding="utf-8"))
    his = json.loads((T2 / "tree_his.json").read_text(encoding="utf-8"))
    z = np.load(T2 / "points.npz")
    P, C = z["P"], z["C"]
    rng = np.random.default_rng(0)
    k = rng.choice(len(P), min(60000, len(P)), replace=False)
    P, C = P[k], C[k] / 255.0
    H = sorted(his["views"], key=lambda v: v["order"])
    Hc = np.array([np.asarray(v["c2w"])[:3, 3] for v in H])
    Hf = np.array([-np.asarray(v["c2w"])[:3, 2] for v in H])
    V = [v for v in t["views"] if (v.get("order") or 0) > 1]          # order 1 = the photo (his 000)
    req = {}
    for q, r in enumerate(t["requests"], 1):
        for vid in r["views"]:
            req[vid] = q
    Vc = np.array([np.asarray(v["c2w"])[:3, 3] for v in V])
    Vf = np.array([-np.asarray(v["c2w"])[:3, 2] for v in V])
    Vq = np.array([req.get(v.get("id"), 0) for v in V])
    nq = max(1, len(t["requests"]))
    req_col = ["#1f77b4", "#2ca02c", "#9467bd", "#e377c2", "#17becf", "#8c564b"]   # no orange: his colour
    cmap = lambda i: req_col[i % len(req_col)]
    w9 = t.get("w9") or {}
    ex = t["viewer"].get("export") or {}
    m10 = t.get("w10_measure") or {}
    nb = sum(bool(v.get("bought")) for v in V)        # N1o: plan_j draws the bought request 1 too
    head = (f"«тест 2»: план по его пешей прогулке · новых кадров {len(V) - nb}"
            f"{f' + куплено {nb}' if nb else ''} · запросов {nq} · "
            f"охват известного в коридоре 15 м {m10.get('known_coverage')} · охват неизвестных направлений "
            f"{m10.get('shell_coverage')}\nвсе направления (W9) среднее {w9.get('mean')} / мин {w9.get('min')} · "
            f"кадров в слиянии {(ex.get('fusion') or {}).get('frames')} (фото + его 11 + новые)")
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    lo = np.r_[Hc, Vc].min(0) - 12
    hi = np.r_[Hc, Vc].max(0) + 12
    for name, (a, b), lab in (("top", (0, 1), ("x, м", "y, м")), ("side", (0, 2), ("x, м", "высота z, м"))):
        fig, ax = plt.subplots(figsize=(13, 9 if name == "top" else 6), dpi=110)
        m = (P[:, 0] > lo[0]) & (P[:, 0] < hi[0]) & (P[:, 1] > lo[1]) & (P[:, 1] < hi[1])
        if name == "side":
            m &= np.abs(P[:, 1] - np.interp(P[:, 0], Hc[:, 0], Hc[:, 1])) < 6
        ax.scatter(P[m, a], P[m, b], s=0.3, c=C[m], alpha=0.5, linewidths=0)
        L = 2.5
        for q in range(1, nq + 1):
            s = Vq == q
            ax.quiver(Vc[s, a], Vc[s, b], Vf[s, a], Vf[s, b], color=cmap((q - 1) % 10), angles="xy",
                      scale_units="xy", scale=1 / L, width=0.003)
            ax.scatter(Vc[s, a], Vc[s, b], s=22, color=cmap((q - 1) % 10), edgecolors="k", linewidths=0.3,
                       label=(f"запрос {q} (куплен, принятые): {int(s.sum())} кадров" if
                              t["requests"][q - 1].get("bought") else f"запрос {q}: {int(s.sum())} новых кадров"),
                       zorder=3)
        ax.plot(Hc[:, a], Hc[:, b], "-", color="#ff7f00", lw=1.0, zorder=4)
        ax.quiver(Hc[:, a], Hc[:, b], Hf[:, a], Hf[:, b], color="#ff7f00", angles="xy", scale_units="xy",
                  scale=1 / 1.5, width=0.002, zorder=4)
        ax.scatter(Hc[:, a], Hc[:, b], s=10, color="#ff7f00", zorder=5, label="его 11 кадров (000 = фото), стрелка = куда смотрит")
        for i, c in enumerate(Hc):
            ax.annotate(f"{i:03d}", (c[a], c[b]), fontsize=7, color="#b35900", xytext=(3, 3),
                        textcoords="offset points", zorder=6)
        ax.set_xlabel(lab[0])
        ax.set_ylabel(lab[1])
        ax.set_aspect("equal")
        ax.set_xlim(lo[a], hi[a])
        ax.set_ylim(lo[b], hi[b] if name == "top" else hi[b] + 4)
        ax.set_title(("Вид сверху. " if name == "top" else "Вид сбоку (полоса ±6 м вдоль пути). ") + head,
                     fontsize=8)
        ax.legend(fontsize=7, loc="upper left")
        fig.tight_layout()
        fig.savefig(outdir / f"{name}.png")
        plt.close(fig)
    sphere_top(t, P, C, Hc, Hf, V, Vc, Vf, outdir, plt)
    end_top(t, P, C, Hc, Hf, V, Vc, Vf, outdir, plt)               # N1l W21
    print("pics", outdir)


def sphere_title(t, n, half=5.0):
    """Title of sphere_top.png: ``n`` is the number of views DRAWN (after the trim and pruning), not the planner's
    count before the trim."""
    w15 = (t["viewer"].get("walk") or {}).get("w15") or {}
    return (f"Сфера у первой точки, вид сверху ±{half:g} м · режим {w15.get('mode')} · кадров {n} · "
            f"камеры в {sorted(set(w15.get('camera_m') or []))} м от фото\nW9 в точке фото "
            f"{w15.get('w9_station0_sphere')} (стрелка 1 м = куда смотрит)")


def end_title(t, n, half=5.0):
    """Title of end_top.png: ``n`` views drawn; the long text is wrapped to fit the 9 inch picture."""
    import textwrap
    w21 = (t["viewer"].get("walk") or {}).get("w21") or {}
    sh = (t.get("w9") or {}).get("shares") or [None]
    lr = w21.get("last_request") or {}
    parts = [f"Сфера в конце его пути, вид сверху ±{half:g} м · кадров {n} · камеры в "
             f"{sorted(set(w21.get('camera_m') or []))} м от последней точки",
             f"W9 в последней точке {sh[-1]} (до сферы {w21.get('w9_end_before')}) · последний запрос: "
             f"{lr.get('targets')} кадров, его кадры в контексте {lr.get('his_context')} (стрелка 1 м = куда смотрит)"]
    return "\n".join("\n".join(textwrap.wrap(x, 85)) for x in parts)


def sphere_top(t, P, C, Hc, Hf, V, Vc, Vf, outdir, plt, half=5.0):
    """N1k2: a close top view of the photo sphere (``half`` m around the photo): the sphere views (node of the photo,
    dir S...) as arrows coloured by elevation, the other new views grey, his frames orange, the photo a star."""
    p0 = np.asarray(t["photo_pose"]["position"], np.float64)
    n0 = next((v["node"] for v in t["views"] if v.get("order") == 1), "N0")      # the photo's station
    sph = np.array([str(v.get("dir", "")).startswith("S") and v["node"] == n0 for v in V]) if V else np.zeros(0, bool)
    title = sphere_title(t, int(sph.sum()), half)
    close_top(P, C, Hc, Hf, Vc, Vf, sph, p0, title, Path(outdir) / "sphere_top.png", plt, half,
              f"сфера у фото: {int(sph.sum())} кадров (цвет = наклон)", "точка фото")


def end_top(t, P, C, Hc, Hf, V, Vc, Vf, outdir, plt, half=5.0):
    """N1l: a close top view of the W21 end sphere (``half`` m around the last station of his path)."""
    w21 = (t["viewer"].get("walk") or {}).get("w21") or {}
    if not w21.get("station"):
        return
    pe = np.asarray(w21["station"], np.float64)
    sph = np.array([str(v.get("dir", "")).startswith("E") for v in V]) if V else np.zeros(0, bool)
    title = end_title(t, int(sph.sum()), half)
    close_top(P, C, Hc, Hf, Vc, Vf, sph, pe, title, Path(outdir) / "end_top.png", plt, half,
              f"сфера в конце: {int(sph.sum())} кадров (цвет = наклон)", "последняя точка его пути")


def close_top(P, C, Hc, Hf, Vc, Vf, sph, p0, title, path, plt, half, label, star):
    """A close top view around ``p0``: the sphere views ``sph`` coloured by elevation, other new views grey, his
    frames orange, ``p0`` a star."""
    m = (np.abs(P[:, 0] - p0[0]) < half) & (np.abs(P[:, 1] - p0[1]) < half) & (P[:, 2] > p0[2] - 8.0) & (P[:, 2] < p0[2] + 3.0)
    near = (np.abs(Vc[:, 0] - p0[0]) < half) & (np.abs(Vc[:, 1] - p0[1]) < half) if len(Vc) else np.zeros(0, bool)
    fig, ax = plt.subplots(figsize=(9, 9), dpi=110)
    ax.scatter(P[m, 0], P[m, 1], s=1.5, c=C[m], alpha=0.6, linewidths=0)
    o = near & ~sph
    ax.quiver(Vc[o, 0], Vc[o, 1], Vf[o, 0], Vf[o, 1], color="0.55", angles="xy", scale_units="xy", scale=1.0,
              width=0.003, label=f"другие новые кадры рядом: {int(o.sum())}")
    if sph.any():
        el = np.degrees(np.arcsin(np.clip(Vf[sph, 2], -1, 1)))
        q = ax.quiver(Vc[sph, 0], Vc[sph, 1], Vf[sph, 0], Vf[sph, 1], el, cmap="coolwarm", angles="xy",
                      scale_units="xy", scale=1.0, width=0.005, clim=(-90, 90), zorder=4)
        ax.scatter(Vc[sph, 0], Vc[sph, 1], s=18, c=el, cmap="coolwarm", vmin=-90, vmax=90, edgecolors="k",
                   linewidths=0.3, zorder=5, label=label)
        fig.colorbar(q, ax=ax, shrink=0.6, label="наклон взгляда, градусы")
    h = (np.abs(Hc[:, 0] - p0[0]) < half) & (np.abs(Hc[:, 1] - p0[1]) < half)
    ax.quiver(Hc[h, 0], Hc[h, 1], Hf[h, 0], Hf[h, 1], color="#ff7f00", angles="xy", scale_units="xy", scale=1.0,
              width=0.004, zorder=6, label="его кадры (000 = фото)")
    for i in np.flatnonzero(h):
        ax.annotate(f"{i:03d}", (Hc[i, 0], Hc[i, 1]), fontsize=7, color="#b35900", xytext=(3, 3),
                    textcoords="offset points", zorder=6)
    ax.scatter([p0[0]], [p0[1]], marker="*", s=220, color="k", zorder=7, label=star)
    ax.set_xlim(p0[0] - half, p0[0] + half)
    ax.set_ylim(p0[1] - half, p0[1] + half)
    ax.set_aspect("equal")
    ax.set_xlabel("x, м")
    ax.set_ylabel("y, м")
    ax.set_title(title, fontsize=9)
    ax.legend(fontsize=7, loc="upper left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    cmd = sys.argv[1]
    if cmd == "check":
        check()
    elif cmd == "plan":
        import s18_run as s18
        a = sys.argv[3:]
        cap = int(a[a.index("--cap") + 1]) if "--cap" in a else 32
        out = a[a.index("--out") + 1] if "--out" in a else OUT / f"{sys.argv[2]}_c{cap}"
        sets = a[a.index("--set") + 1:] if "--set" in a else []
        bought = 0                                    # N1o: before --set (everything after --set is k=v)
        if "--bought" in a:                           # N1p: --bought [N]: the first N bought requests (default all)
            i = a.index("--bought")
            bought = int(a.pop(i + 1)) if i + 1 < len(a) and a[i + 1].isdigit() else len(BOUGHT)
            a.pop(i)
            sets = a[a.index("--set") + 1:] if "--set" in a else []
        plan(sys.argv[2], cap, {k: s18._val(v) for k, v in (x.split("=", 1) for x in sets)}, out, bought)
    elif cmd == "sweep":
        sweep_table(Path(sys.argv[2]))
    elif cmd == "diag":
        diag(sys.argv[2])
    elif cmd == "export":
        export(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)   # N1f: work/t2/plan_f until the lead swaps
    elif cmd == "r9":
        r9(sys.argv[2])
    elif cmd == "pics":
        pics(sys.argv[2], sys.argv[3])


if __name__ == "__main__":
    main()
