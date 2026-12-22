"""Lane walk-plan N1o (docs/wip/walk-plan.md "## N1o"): plan_j of «тест 2» from runs made with the bought request 1
(``t2_run.py plan ... --bought``): requests numbered from 2, overlap probes (pilot.md «Зонды»), 3 holdout probes out of
the fusion, the fusion with the bought views; rows measured on the grid with request 1's depth (plan_i rest vs the
runs), credits by the rate card, W9 / objective / NMV against the number of views (diminishing returns).

  venv, under memguard, from the worktree root:
  ... t2_plan_j.py build OUT NAME=RUN_DIR [NAME=RUN_DIR ...]     -> OUT/NAME/{requests,fusion,tree}.json, OUT/table.md
  system python: t2_run.py pics OUT/NAME OUT/NAME/show
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_run  # noqa: E402

PROBE_NEAR_M = 8.0        # a probe's camera within this of a reference view's camera ("next to accepted views")
PROBES_PER = 3            # pilot.md: 2-4 probes per probed request
PROBE_YAW_SEP = 45.0      # probes of one request look >= this apart
HOLDOUT = 3               # pilot.md: 3 probes stay out of the fusion
COPY_K1 = 0.5             # no single reference frame holds half of a probe (the export copy check's known1)
CTX_MAX = 11              # photo + 10
DR_STEP = 10              # diminishing returns: W9 every 10 views
DR_GAIN = 0.005           # "stops improving": W9 mean gain per 10 views below this


def _c2w(v):
    return np.asarray(v["c2w"], np.float64)


def cast_cells(grid, S, views):
    """Hit cells per ray (planner cast, 48 x 27) of each view (c2w, fov_h_deg) -> list of int arrays (-1 = none)."""
    from gigasplat.plan import photogrammetry as pg
    if not views:
        return []
    O = np.array([_c2w(v)[:3, 3] for v in views])
    R = [_c2w(v)[:3, :3] for v in views]
    c4 = pg.cast_views(grid, O, R, [float(v["fov_h_deg"]) for v in views], S["max_dist"], S["max_incidence"])[0]
    return [np.asarray(c, np.int64).ravel() for c in c4]


def shares(c, refs):
    """(share of the view's hit rays on cells any ``refs`` sees, the largest share one ref frame holds)."""
    h = c[c >= 0]
    if not len(h) or not refs:
        return 0.0, 0.0
    U = np.unique(np.concatenate([r[r >= 0] for r in refs]))
    return float(np.isin(h, U).mean()), max(float(np.isin(h, r[r >= 0]).mean()) for r in refs)


def yaw(v):
    f = -_c2w(v)[:3, 2]
    return math.degrees(math.atan2(f[1], f[0]))


def pick_probes(grid, S, cands, refs, ref_views, taken, n=PROBES_PER):
    """Probes next to ``ref_views``: candidate views (not kept by the planner, no copy) whose camera stands within
    PROBE_NEAR_M of a reference camera, whose union share on the references' cells is inside the planner's known
    window (KNOWN_LO..KNOWN_HI: the overlap band) and that no single reference holds by COPY_K1 or more. Best first:
    share nearest the band's middle, yaws >= PROBE_YAW_SEP apart. -> [(view, union share, best ref id)]."""
    from gigasplat.plan import tree_requirements as tr
    lo, hi = tr.KNOWN_LO, tr.KNOWN_HI
    Pr = np.array([_c2w(v)[:3, 3] for v in ref_views])
    near = [v for v in cands if v["id"] not in taken and
            float(np.linalg.norm(Pr - _c2w(v)[:3, 3], axis=1).min()) <= PROBE_NEAR_M]
    C = cast_cells(grid, S, near)
    rows = []
    for v, c in zip(near, C):
        u, m = shares(c, refs)
        if lo <= u <= hi and m < COPY_K1:
            h = c[c >= 0]
            best = int(np.argmax([np.isin(h, r[r >= 0]).mean() for r in refs]))
            rows.append((abs(u - 0.5 * (lo + hi)), v, u, ref_views[best]["id"]))
    rows.sort(key=lambda r: r[0])
    out = []
    for _, v, u, b in rows:
        if all(abs((yaw(v) - yaw(o) + 180) % 360 - 180) >= PROBE_YAW_SEP for o, _, _ in out):
            out.append((v, round(u, 4), b))
        if len(out) >= n:
            break
    return out


def measure(grid, ws, his_pos, photo, nodes, views, nmv=True):
    """W9 (his frames counted), objective, NMV and R9 of a fusion set (photo + ``views``) on ``grid``."""
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import walk_plan as wp
    lines = [np.asarray(x) for x in ws["walks"]]
    V = [{"c2w": v["c2w"], "fov_h": float(v["fov_h_deg"]), "fov_v": math.degrees(2 * math.atan(
        math.tan(math.radians(float(v["fov_h_deg"])) / 2) * 9 / 16)), "id": v["id"]} for v in views]
    w9 = wp.w9_cover(lines, V, ws["walk_frames"])
    out = {"w9_mean": w9["mean"], "w9_min": w9["min"], "w9_last": w9["shares"][-1], "w9_shares": w9["shares"]}
    if nmv:
        tree = {"views": [dict(photo, order=1)] + [dict(v, order=k + 2, w=480, h=270) for k, v in enumerate(views)],
                "nodes": nodes}
        _, w10 = wp.w10_measure(grid, grid.known_occ, tree, lines, his_pos, his_frames=ws["walk_frames"],
                                nmv_at=wp.path_stations(lines, 2.0)[:4])
        out.update(objective=w10["objective"], known=w10["known_coverage"], shell=w10["shell_coverage"],
                   nmv2=(w10.get("nmv") or {}).get("ge2"), r9=w10["known_pair_share"],
                   r9_own=w10["known_pair_share_own_views"], r9_pass=bool(w10["known_pair_share"] >= tr.VIEWER_R9))
    return out


def credits(sizes):
    from gigasplat.plan import walk_bought as wb
    return int(sum(wb.rate_card_credits(n) for n in sizes))


def build(out, runs):
    from gigasplat.plan import walk_plan as wp
    out = Path(out)
    grid, his, pose, fr = t2_run.load()
    bo, brep = t2_run.load_bought(grid, his)
    ws = wp.walk_settings(fr, variant="drone")
    his_pos = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]
    ti = json.loads((t2_run.PLAN_I / "tree.json").read_text(encoding="utf-8"))
    S = ti["settings"]
    byi = {v["id"]: v for v in ti["views"]}
    photo = next(v for v in ti["views"] if v.get("order") == 1)
    nodes = [n for n in ti["nodes"] if n["id"] == photo["node"]]
    bought = [dict(byi[b["id"]], bought=True) for b in bo]
    failed = brep["failed"]
    bc = cast_cells(grid, S, bought)
    rows, extra = {}, {}

    # plan_i rest: its requests 2-4 as planned, after the bought request 1 (failed view out)
    ri = [q for q in ti["requests"] if q["request"] > 1]
    vi = [byi[x] for q in ri for x in q["views"]]
    rows["plan_i rest"] = dict(measure(grid, ws, his_pos, photo, nodes, bought + vi), views=len(vi),
                               per_request=[len(q["views"]) for q in ri], probes=0, holdout=0,
                               credits=credits([len(q["views"]) for q in ri]), fusion=1 + 10 + len(bought) + len(vi),
                               ctx_failed=sum(f in q["context"] for q in ri for f in failed))
    # which plan_i request-2 targets request 1 already covers (their hit cells seen by the accepted views)
    r2 = [byi[x] for x in ri[0]["views"]]
    cov2 = [(v["id"], round(shares(c, bc)[0], 3)) for v, c in zip(r2, cast_cells(grid, S, r2))]
    fv = byi[failed[0]] if failed else None

    for name, rd in runs.items():
        t = json.loads((Path(rd) / "tree.json").read_text(encoding="utf-8"))
        V = {v["id"]: v for v in t["views"]}
        reqs = [dict(q, request=q["request"] + 1) for q in t["requests"]]
        bid = {b["id"] for b in bought}               # the W15 sphere re-emits a bought direction (t2: N0-S0P-90)
        rebought = [x for q in reqs for x in q["views"] if x in bid]
        for q in reqs:
            q["views"] = [x for x in q["views"] if x not in bid]
        kept = [V[x] for q in reqs for x in q["views"]]
        kid = {v["id"] for v in kept}
        P_taken = np.array([_c2w(v)[:3, 3] for v in kept + bought] + his_pos)
        cands = [v for v in t["views"] if not v.get("order") and v.get("c2w") is not None and not v.get("photo")
                 and "copy" not in str(v.get("skip_reason") or v.get("reason") or "") and v["id"] not in kid
                 and v["id"] not in failed and v["id"] not in {b["id"] for b in bought}
                 and float(np.linalg.norm(P_taken - _c2w(v)[:3, 3], axis=1).min()) >= wp.HIS_MIN_M]
        probes, taken = {}, set()
        last = len(reqs) - 1
        plan_q = [0] + ([2] if len(reqs) > 2 else [last] if last > 0 else [])      # request 2 and request 4
        for qi in plan_q:
            ref_views = bought if qi == 0 else [V[x] for x in reqs[qi - 1]["views"]]
            refs = bc if qi == 0 else cast_cells(grid, S, ref_views)
            p = pick_probes(grid, S, cands, refs, ref_views, taken)
            mode = "extra"
            if len(p) < 2:                                # fallback: the request's own views in the band
                p = pick_probes(grid, S, [V[x] for x in reqs[qi]["views"]], refs, ref_views, taken)
                mode = "marked"
            taken |= {v["id"] for v, _, _ in p}
            probes[qi] = (p, mode)
        allp = [(qi, v, u, b) for qi, (p, _) in probes.items() for v, u, b in p]
        hold = []
        for qi in probes:                                 # one per probed request first, then the best covered
            c = sorted([x for x in allp if x[0] == qi], key=lambda x: -x[2])
            if c:
                hold.append(c[0])
        hold += sorted([x for x in allp if x not in hold], key=lambda x: -x[2])
        hold = [x[1]["id"] for x in hold[:HOLDOUT]]
        for qi, (p, mode) in probes.items():
            q = reqs[qi]
            q["probes"] = [v["id"] for v, _, _ in p]
            q["probe_mode"] = mode
            q["probe_share"] = {v["id"]: u for v, u, _ in p}
            q["holdout"] = [x for x in q["probes"] if x in hold]
            if mode == "extra":
                q["views"] = list(q["views"]) + q["probes"]
            for v, _, b in p:                             # the probe's best reference frame in the context
                if b not in q["context"] and len(q["context"]) < CTX_MAX:
                    q["context"].append(b)
        for q in reqs:
            q.setdefault("probes", [])
            q.setdefault("holdout", [])
        pv = {v["id"]: dict(v, probe=True) for _, (p, _) in probes.items() for v, _, _ in p}
        fus_views = [V.get(x) or pv[x] for q in reqs for x in q["views"] if x not in hold]
        fus = dict(t["fusion"])
        fus["frames"] = list(dict.fromkeys(list(fus["frames"]) + [x for x in pv if x not in hold]))
        fus.update(bought=[b["id"] for b in bought], failed=failed, probes=list(pv), holdout=hold)
        assert not set(failed) & set(fus["frames"]) or set(failed) & {v["id"] for v in fus_views}
        m = measure(grid, ws, his_pos, photo, nodes, bought + fus_views)
        rows[name] = dict(m, views=sum(len(q["views"]) for q in reqs), per_request=[len(q["views"]) for q in reqs],
                          probes=len(pv), holdout=len(hold), credits=credits([len(q["views"]) for q in reqs]),
                          fusion=len(fus["frames"]), ctx_failed=sum(f in q["context"] for q in reqs for f in failed),
                          context=[len(q["context"]) for q in reqs], rebought_dropped=rebought,
                          bought_in_context=[sum(c in bid for c in q["context"]) for q in reqs])
        # diminishing returns: W9 mean every DR_STEP views in plan order, objective / NMV at a few counts
        order = sorted(fus_views, key=lambda v: (v.get("order") or 10 ** 6))
        ks = list(range(0, len(order) + 1, DR_STEP)) + ([len(order)] if len(order) % DR_STEP else [])
        w9c = [[k, measure(grid, ws, his_pos, photo, nodes, bought + order[:k], nmv=False)["w9_mean"]] for k in ks]
        ko = sorted({0, len(order) // 4, len(order) // 2, 3 * len(order) // 4, len(order)})
        objc = [[k, *(lambda d: [d["objective"], d["nmv2"]])(measure(grid, ws, his_pos, photo, nodes,
                                                                      bought + order[:k]))] for k in ko]
        stop = next((a[0] for a, b in zip(w9c, w9c[1:]) if b[1] - a[1] < DR_GAIN), None)
        extra[name] = {"w9_curve": w9c, "objective_nmv_curve": objc, "w9_gain_below_at": stop}
        # the failed view's direction: who sees its cells now
        if fv is not None:
            fc = cast_cells(grid, S, [fv])[0]
            sees = [(v["id"], round(shares(fc, [c])[0], 3)) for v, c in
                    zip(bought + fus_views, cast_cells(grid, S, bought + fus_views))]
            extra[name]["failed_seen_by"] = sorted(sees, key=lambda x: -x[1])[:4]
        # export (plan_i schema; tree.json carries request 1 as bought for the pictures)
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "requests.json").write_text(json.dumps(reqs, indent=1, ensure_ascii=False), encoding="utf-8")
        (d / "fusion.json").write_text(json.dumps(fus, indent=1, ensure_ascii=False), encoding="utf-8")
        nb = max((v.get("order") or 0) for v in t["views"])
        t2 = dict(t, requests=[{"request": 1, "bought": True, "views": [b["id"] for b in bought], "context":
                                [q for q in ti["requests"][0]["context"] if q not in failed], "probes": [], "holdout": []}]
                  + reqs, fusion=fus)
        t2["views"] = ([dict(b, order=nb + 1 + k, request=1) for k, b in enumerate(bought)] + t["views"] +
                       [dict(v, order=nb + 1 + len(bought) + k) for k, v in enumerate(pv.values())])
        t2["w9"] = {"mean": m["w9_mean"], "min": m["w9_min"], "shares": m["w9_shares"]}
        t2["w10_measure"] = {"known_coverage": m["known"], "shell_coverage": m["shell"], "objective": m["objective"]}
        t2["viewer"] = dict(t["viewer"], export=dict(t["viewer"].get("export") or {}, fusion={"frames": len(fus["frames"])}))
        t2["plan_j"] = {"row": rows[name], **extra[name]}
        (d / "tree.json").write_text(json.dumps(t2, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
        fix_rebought(d)
    rep = {"rows": {k: {a: b for a, b in r.items() if a != "w9_shares"} for k, r in rows.items()}, "extra": extra,
           "plan_i_req2_seen_by_bought": cov2, "bought": {k: v for k, v in brep.items() if k != "accepted"}}
    (out / "rows.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
    print(json.dumps(rep["rows"], default=float)[:3000])


def fix_rebought(d):
    """The planner's own copy of a bought view (same id, dropped from the requests) is not a kept view of plan_j:
    order None, skip_reason "rebought" (else the pictures draw it in request 1 and count it as new)."""
    p = Path(d) / "tree.json"
    t = json.loads(p.read_text(encoding="utf-8"))
    rb = set(t["plan_j"]["row"].get("rebought_dropped") or [])
    # the failed pose bought again under the failed id (t2 P_dense: N2-Y90P0, "doubled vs his 001"): dropped too,
    # its direction stays covered from the next station (N3-Y90P0 sees 0.83 of its cells)
    fl = set(t["fusion"].get("failed") or [])
    req = json.loads((Path(d) / "requests.json").read_text(encoding="utf-8"))
    if fl & {x for q in req for x in q["views"]}:
        for q in req:
            q["views"] = [x for x in q["views"] if x not in fl]
            q["context"] = [x for x in q["context"] if x not in fl]
        t["fusion"]["frames"] = [x for x in t["fusion"]["frames"] if x not in fl]
        t["plan_j"]["row"]["failed_pose_dropped"] = sorted(fl)
        rb |= fl
        for q in t["requests"]:
            q["views"] = [x for x in q["views"] if x not in fl]
            q["context"] = [x for x in q["context"] if x not in fl]
        (Path(d) / "requests.json").write_text(json.dumps(req, indent=1, ensure_ascii=False), encoding="utf-8")
        (Path(d) / "fusion.json").write_text(json.dumps(t["fusion"], indent=1, ensure_ascii=False), encoding="utf-8")
    n = 0
    for v in t["views"]:
        if v.get("id") in rb and not v.get("bought") and v.get("order"):
            v["order"], v["skip_reason"] = None, "rebought"
            n += 1
    p.write_text(json.dumps(t, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return n


def table(out):
    """OUT/table.md from OUT/rows.json (all numbers printed by ``build``)."""
    out = Path(out)
    rep = json.loads((out / "rows.json").read_text(encoding="utf-8"))
    f = lambda x, n=4: "-" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))
    L = ["| plan | new views [per request] | probes / holdout | objective | W9 mean / min | W9 last | NMV >=2 | "
         "R9 own / with his | fusion frames | credits (50 + 10 (n-1) per request) | failed in context |",
         "|" + "---|" * 11]
    for k, r in rep["rows"].items():
        L.append(f"| {k} | {r['views']} {r['per_request']} | {r['probes']} / {r['holdout']} | {f(r.get('objective'))} | "
                 f"{f(r['w9_mean'], 3)} / {f(r['w9_min'], 3)} | {f(r['w9_last'], 3)} | {f(r.get('nmv2'), 3)} | "
                 f"{f(r.get('r9_own'))} / {f(r.get('r9'))} {'pass' if r.get('r9_pass') else 'fail'} | {r['fusion']} | "
                 f"{r['credits']} | {r['ctx_failed']} |")
    L.append("\nRows on the grid with request 1's real depth; every row's fusion = photo + his 10 + the 27 accepted "
             "views of request 1 + its views (holdout probes out). plan_i rest = plan_i's requests 2-4 unchanged.")
    sb = sorted(rep["plan_i_req2_seen_by_bought"], key=lambda x: -x[1])
    L.append("\nplan_i request 2 views by the share of their hit cells request 1's accepted views already see "
             "(>= 0.85 = above the planner's known window, a second look): " +
             ", ".join(f"{a} {b:.2f}" for a, b in sb if b >= 0.85) + f" ({sum(b >= 0.85 for _, b in sb)} of {len(sb)})")
    for k, e in rep["extra"].items():
        L.append(f"\n{k}: W9 mean by views (plan order) {e['w9_curve']}; objective / NMV by views "
                 f"{e['objective_nmv_curve']}; W9 gain per {DR_STEP} views falls below {DR_GAIN} after "
                 f"{e['w9_gain_below_at']} views. Failed view N2-Y90P0: its hit cells seen by {e.get('failed_seen_by')}.")
    (out / "table.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def main():
    if sys.argv[1] == "build":
        build(sys.argv[2], dict(a.split("=", 1) for a in sys.argv[3:]))
        table(sys.argv[2])
    elif sys.argv[1] == "table":
        table(sys.argv[2])
    elif sys.argv[1] == "fix":                         # fix_rebought on exported plans
        print({d: fix_rebought(d) for d in sys.argv[2:]})
    elif sys.argv[1] == "remeasure":                   # the row of OUT/NAME again from its exported files
        remeasure(sys.argv[2], sys.argv[3])


def remeasure(out, name):
    from gigasplat.plan import walk_plan as wp
    out, d = Path(out), Path(out) / name
    grid, his, pose, fr = t2_run.load()
    bo, _ = t2_run.load_bought(grid, his)
    ws = wp.walk_settings(fr, variant="drone")
    t = json.loads((d / "tree.json").read_text(encoding="utf-8"))
    req = json.loads((d / "requests.json").read_text(encoding="utf-8"))
    fus = json.loads((d / "fusion.json").read_text(encoding="utf-8"))
    V = {v["id"]: v for v in t["views"] if v.get("order")}
    photo = next(v for v in t["views"] if v.get("order") == 1)
    bought = [V[b] for b in fus["bought"]]
    views = [V[x] for q in req for x in q["views"] if x not in fus["holdout"]]
    m = measure(grid, ws, [np.asarray(f["c2w"])[:3, 3] for f in fr], photo,
                [n for n in t["nodes"] if n["id"] == photo["node"]], bought + views)
    row = dict(t["plan_j"]["row"], **{k: v for k, v in m.items() if k != "w9_shares"},
               views=sum(len(q["views"]) for q in req), per_request=[len(q["views"]) for q in req],
               credits=credits([len(q["views"]) for q in req]), fusion=len(fus["frames"]))
    t["plan_j"]["row"] = row
    t["w9"] = {"mean": m["w9_mean"], "min": m["w9_min"], "shares": m["w9_shares"]}
    (d / "tree.json").write_text(json.dumps(t, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    rep = json.loads((out / "rows.json").read_text(encoding="utf-8"))
    rep["rows"][name] = {k: v for k, v in row.items() if k != "w9_shares"}
    (out / "rows.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
    print(json.dumps(rep["rows"][name], default=float))


if __name__ == "__main__":
    main()
