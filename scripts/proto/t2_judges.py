"""Lane walk-plan N2 (docs/wip/walk-plan.md "## N2"): how well the overlap predicted BEFORE a request says which frames
will judge its views, on the 77 bought views of requests 1-3 of «тест 2».

For every bought view: the frames that were accepted and checked before its request (his 11 and ours by today's verdicts,
without the unchecked ones), the overlap predicted from what was known then (the target's depth = the points of those frames)
and the overlap gen_checks measured with the returned depth.

  venv, under memguard, from the worktree root:
  ... t2_judges.py calib OUT     -> OUT/calib.json (one row per view and earlier frame), about a minute
  ... t2_judges.py score OUT     -> OUT/calib_score.json, prints the tables
  ... t2_judges.py backtest OUT  -> OUT/backtest.json: requests 1-3 under the rule (predicted with what was known then)
  ... t2_judges.py predict OUT PLAN -> PLAN/prediction.json: failures to expect from the batch, the count that separates
"""
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_plan_k as pk  # noqa: E402
import t2_run  # noqa: E402

_load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
VARIANTS = {"160": (160, 0), "160 filled": (160, 1), "80": (80, 0), "80 filled": (80, 1)}


def vid(name):
    """A gen_checks frame name -> the plan's id."""
    d, f = name.replace("\\", "/").split("/")[-2:]
    return ("photo" if f == "000" else f"his-{f}") if d.startswith("web") else f.split("_", 1)[1]


def report_pairs(d):
    """{(view, earlier frame): the measured pair} of a bought folder: how much of the view the frame sees, of the frame
    the view, turn, checked, verdict; the pairs inside the request too (``same``)."""
    r = _load(Path(d) / "report" / "gen_checks.json")
    own = {vid(x if isinstance(x, str) else x["frame"]) for x in r["frames_checked"]}
    out = {}
    for p in r["pairs"]:
        a, b = vid(p["a"]), vid(p["b"])
        for t, j, s, w in ((a, b, "overlap_ab", "overlap_ba"), (b, a, "overlap_ba", "overlap_ab")):
            if t in own:
                v = p.get("verdicts") or {}
                out[t, j] = dict(seen=p[s] or 0.0, shows=p[w] or 0.0, turn=p["rot_deg"], checked=bool(p["checked"]),
                                 fails=sorted(k for k, x in v.items() if x == "fail"), same=j in own)
    return out


def calib(out):
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    grid, his, _, fr = t2_run.load()
    rows, acc_all = [], []
    c = SimpleNamespace(grid=grid, fr=fr, acc=[], ref=[])
    for q, (d, tree) in enumerate(t2_run.BOUGHT_ALL, 1):
        known, _ = pk.load_frames(c, t2_run.BOUGHT_ALL)          # his 11 + the accepted, checked views before request q
        V = {v["id"]: v for v in _load(tree)["views"] if v.get("c2w")}
        plan, ver = _load(Path(d) / "plan.json"), {v["view"]: v for v in wb.read_verdict(d, compared=True)["views"]}
        ctx = plan["context"]
        meas = report_pairs(d)
        for w in plan["views"]:
            v = V[w["view"]]
            T = {}
            for name, (px, fill) in VARIANTS.items():
                b = T.get(px) or wc.predicted_frame(grid, grid.known_occ, v["id"], pk._c2w(v), v["fov_h_deg"], w=px)
                T[px] = b
                T[name] = wj.filled_frame(b, known, fill) if fill else wc.splat_frame(b, known)
            for f in known:
                m = meas.get((v["id"], f.id))
                rows.append(dict(view=v["id"], request=q, frame=f.id, inside=f.id in ctx, verdict=ver[v["id"]]["verdict"],
                                 turn_pred=round(wj.turn_deg(T["160"].R, f.R), 2),
                                 near=round(float(np.linalg.norm(T["160"].p - f.p)), 3),
                                 pred={k: [round(wc.overlap(T[k], f), 4), round(wc.overlap(f, T[k]), 4)] for k in VARIANTS},
                                 **({k: m[k] for k in ("seen", "shows", "turn", "checked", "fails")} if m else {})))
        print(q, len(plan["views"]), "views,", len(known), "frames known before", flush=True)
        a, x, _ = t2_run.load_bought_n(grid, his, bought=[(d, tree)], now=True)
        acc_all += [dict(b, request=q) for b in a]
        c.acc = list(acc_all)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "calib.json").write_text(json.dumps(rows), encoding="utf-8")
    print(len(rows), "rows, without a measured pair", sum("checked" not in r for r in rows))


def auc(s, y):
    s, y = np.asarray(s, float), np.asarray(y, bool)
    b = np.sort(s[~y])                                # ties count half
    return float((np.searchsorted(b, s[y], "left") + np.searchsorted(b, s[y], "right")).mean() / (2 * len(b)))


def average_precision(s, y):
    o = np.argsort(-np.asarray(s), kind="stable")
    y = np.asarray(y)[o]
    return float((np.cumsum(y) / np.arange(1, len(y) + 1))[y].mean())


MEASURES = {"target seen by the frame": lambda t, f: t, "frame seen by the target": lambda t, f: f,
            "both ways (min)": lambda t, f: np.minimum(t, f), "larger of both": lambda t, f: np.maximum(t, f)}


def score(out):
    from gigasplat.plan import walk_judges as wj
    R = [r for r in _load(Path(out) / "calib.json") if "checked" in r]
    y = np.array([r["checked"] for r in R])           # a full check: both ways >= CHECK_OVERLAP, at any turn
    fail = np.array([bool(r["fails"]) for r in R]) & y
    ins = np.array([r["inside"] for r in R])
    turn = np.array([r["turn_pred"] for r in R])
    print("pairs", len(R), "judges", int(y.sum()), "of them turned >= 60 deg:",
          sum(r["checked"] and r["turn"] >= wj.TURN_PREFER_DEG for r in R), "| failing pairs inside", int((fail & ins).sum()), "/",
          int((y & ins).sum()), "outside", int((fail & ~ins).sum()), "/", int((y & ~ins).sum()))
    views = sorted({(r["request"], r["view"]) for r in R})
    has = {k: False for k in views}
    for r, j in zip(R, y):
        has[r["request"], r["view"]] |= bool(j)
    print("views with an earlier judge:", {q: [sum(has[k] for k in views if k[0] == q), sum(k[0] == q for k in views)] for q in (1, 2, 3)})
    res = []
    for name in VARIANTS:
        P = np.array([r["pred"][name] for r in R])
        for mn, f in MEASURES.items():
            s = f(P[:, 0], P[:, 1])
            res.append(dict(variant=name, measure=mn, auc=auc(s, y), ap=average_precision(s, y), at={}))
            for rec in (0.8, 0.9, 0.95):
                L = float(np.sort(s[y])[::-1][int(np.ceil(rec * y.sum())) - 1])
                k = s >= L
                res[-1]["at"][rec] = [round(L, 3), round(float(y[k].mean()), 3), round(k.sum() / len(views), 2)]
            print(f"{name:11s} {mn:26s} auc {res[-1]['auc']:.4f} ap {res[-1]['ap']:.3f}  limit / precision / frames per view at "
                  f"recall .8 .9 .95: {list(res[-1]['at'].values())}")
    P = np.array([r["pred"]["160"] for r in R]).min(1)
    req = np.array([r["request"] for r in R])
    rows = {}
    near = turn <= wj.TURN_PREFER_DEG
    for tag, lab, s in (("any turn", y, P), (f"turn <= {wj.TURN_PREFER_DEG:g}", y & near, np.where(near, P, -1))):
        t = rows[tag] = {"judges": int(lab.sum()), "ap": round(average_precision(s, lab), 3), "at": {}, "left_out": {}}
        for L in (0.10, 0.12, 0.15, 0.18, 0.20):
            k = s >= L
            t["at"][L] = [int((k & lab).sum()), int(k.sum()), {int(q): [int((k & lab & (req == q)).sum()), int((lab & (req == q)).sum()),
                                                                 int((k & (req == q)).sum())] for q in (1, 2, 3)}]
        for q in (1, 2, 3):                                        # the limit from the two other requests
            o = req != q
            L = float(np.sort(s[lab & o])[::-1][int(np.ceil(0.9 * (lab & o).sum())) - 1])
            k = (s >= L) & ~o
            t["left_out"][q] = [round(L, 3), int((k & lab).sum()), int((lab & ~o).sum()), int(k.sum())]
        print(tag, json.dumps(t))
    best, real = {}, {}
    for r, p, j in zip(R, P, y):
        k = (r["request"], r["view"])
        best[k], real[k] = max(best.get(k, 0.0), float(p)), real.get(k, False) or bool(j)
    rows["checkable"] = {m: [sum(real[k] for k in best if best[k] >= m), sum(b >= m for b in best.values())]
                         for m in (0.10, 0.12, 0.15, 0.18, 0.20, 0.22, 0.25, 0.30)}
    print("views whose best predicted judge is >= m: with a real judge / all", rows["checkable"])
    (Path(out) / "calib_score.json").write_text(json.dumps({"measures": res, "min_160": rows}, indent=1), encoding="utf-8")


def partners(d):
    """{failed view: the frames it fails against} by today's verdicts (the reasons name them), one-sided pairs too."""
    from gigasplat.plan import walk_bought as wb
    out = {}
    for v in wb.read_verdict(d, compared=True)["views"]:
        if v["verdict"] == "fail":
            out[v["view"]] = sorted({vid(x) for t in v["reasons"] for x in re.findall(r"^\w+ fail vs (\S+):", t)})
    return out


def backtest(out):
    """What the rule would have done with requests 1-3: the operations it needs, and which failed views would have had
    the frame they failed against in their context."""
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    R = _load(Path(out) / "calib.json")
    res = {"requests": {}, "failed": []}
    for q, (d, _) in enumerate(t2_run.BOUGHT_ALL, 1):
        JD, blocked, full, sent = {}, {}, {}, set(_load(Path(d) / "plan.json")["context"])
        for x in (x for x in R if x["request"] == q):
            JD.setdefault(x["view"], []).append((x["frame"], min(x["pred"]["160"]), x["turn_pred"], x["pred"]["160"][0]))
            blocked.setdefault(x["view"], [])
            if x["near"] < 0.5:
                blocked[x["view"]].append(x["frame"])
            if x.get("checked"):
                full.setdefault(x["view"], []).append(x["frame"])
        JD = {t: sorted(j, key=lambda r: -r[1]) for t, j in JD.items()}
        his = {f[0] for j in JD.values() for f in j if f[0].startswith("his-")}
        row = {"views": len(JD), "sent_credits": wb.rate_card_credits(len(JD))}
        for lim in (0.12, 0.15, 0.18, 0.20):
            nd = {t: wj.need(j, his, blocked[t], lim) for t, j in JD.items()}
            parts = wj.pack({t: x[0] for t, x in nd.items()}, blocked)
            got = {t: set(wj.context(p, JD, blocked, his, lim)[0]) for p in parts for t in p}
            row[f"limit {lim:.2f}"] = {"operations": [len(p) for p in parts], "credits": sum(wb.rate_card_credits(len(p)) for p in parts),
                                      "judging_pairs_inside": sum(f in got[t] for t in full for f in full[t]),
                                      "over_10": {t: len(x[1]) for t, x in nd.items() if x[1]}}
            if lim == wj.CTX_LIMIT:
                ctx = got
        row["judging_pairs"] = {"all": sum(map(len, full.values())), "in_the_sent_context": sum(f in sent for t in full for f in full[t])}
        res["requests"][q] = row
        for v, fs in partners(d).items():
            early = [f for f in fs if f in {j[0] for j in JD[v]}]
            res["failed"].append(dict(view=v, request=q, against=fs, earlier=early, had=[f for f in early if f in sent],
                                      would=[f for f in early if f in ctx[v]],
                                      overlap={f: next(round(j[1], 3) for j in JD[v] if j[0] == f) for f in early}))
    F = res["failed"]
    E = [x for x in F if x["earlier"]]
    res["summary"] = {"failed": len(F), "against_an_earlier_frame": len(E),
                      "had_all": sum(x["had"] == x["earlier"] for x in E), "had_any": sum(bool(x["had"]) for x in E),
                      "would_all": sum(x["would"] == x["earlier"] for x in E), "would_any": sum(bool(x["would"]) for x in E),
                      "without_any_would_get_one": sum(not x["had"] and bool(x["would"]) for x in E),
                      "without_any": sum(not x["had"] for x in E)}
    (Path(out) / "backtest.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    for q, x in res["requests"].items():
        print(q, json.dumps(x))
    for x in F:
        print(x["request"], x["view"], "against", x["against"], "| had", x["had"], "| would have", x["would"], x["overlap"])
    print(res["summary"])


# failed share of the full pairs: 7 of 104 with the judge in the context, 12 of 63 without it (16 less the 4 that are turned
# >= 60 deg and fail on colour alone)
P_CTX, P_NOT = 0.07, 0.19
VIEW_SD = 1.6                   # pairs of one view fail together (pilot-run t2_test1: logit-normal view effect)


def rate(R):
    """P(a full check happens | predicted overlap both ways), from the 77 known views in bins."""
    e = np.array([0.02, 0.05, 0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 1.01])
    p = np.array([min(x["pred"]["160"]) for x in R if "checked" in x])
    y = np.array([x["checked"] for x in R if "checked" in x])
    k = np.digitize(p, e) - 1
    t = [[float(e[i]), int((k == i).sum()), int(y[k == i].sum())] for i in range(len(e) - 1)]
    return (lambda v: 0.0 if v < e[0] else t[min(int(np.digitize(v, e)) - 1, len(t) - 1)][2] / max(t[min(int(np.digitize(v, e)) - 1, len(t) - 1)][1], 1)), t


def separate(Q, n=40000, seed=1):
    """Failed pairs (and views) of a batch under both explanations. ``Q``: per view the chances of its pairs. ->
    dict with the count of failed pairs from which "the context is not the reason" is the better reading: the count with
    the smallest larger error, pairs independent or failing together inside a view."""
    rng, res = np.random.default_rng(seed), {}
    x, w = np.polynomial.hermite_e.hermegauss(41)

    def shift(p):                                         # the logit whose mean over the view effect is p
        lo, hi = -12.0, 6.0
        for _ in range(60):
            m = 0.5 * (lo + hi)
            lo, hi = (m, hi) if float((w / (1 + np.exp(-(m + VIEW_SD * x)))).sum() / w.sum()) < p else (lo, m)
        return lo
    q = [np.asarray(v, float) for v in Q]
    for name in ("independent", "together"):
        F, V, N = {}, {}, None
        for h, p in (("context", P_CTX), ("not", P_NOT)):
            tot, vs, npr = np.zeros(n, int), np.zeros(n, int), np.zeros(n, int)
            for v in q:
                k = (rng.random((n, len(v))) < v).sum(1)
                pi = np.full(n, p) if name == "independent" else 1 / (1 + np.exp(-(shift(p) + VIEW_SD * rng.standard_normal(n))))
                f = rng.binomial(k, pi)
                tot, vs, npr = tot + f, vs + (f > 0), npr + k
            F[h], V[h], N = tot, vs, npr
        e = {}
        for what, D in (("pairs", F), ("views", V)):
            c = min(range(1, 60), key=lambda c: (max((D["context"] >= c).mean(), (D["not"] < c).mean()), c))
            e[what] = dict(count=c, false_alarm=round(float((D["context"] >= c).mean()), 3), missed=round(float((D["not"] < c).mean()), 3),
                           expected_context=round(float(D["context"].mean()), 2), expected_not=round(float(D["not"].mean()), 2),
                           range_context=[int(a) for a in np.percentile(D["context"], (5, 95))], range_not=[int(a) for a in np.percentile(D["not"], (5, 95))])
        res[name] = dict(e, pairs_expected=round(float(N.mean()), 1), pairs_range=[int(a) for a in np.percentile(N, (5, 95))])
    return res


# ``rate`` of the 77 known views (N2): [predicted overlap both ways from here, pairs, of them fully checked]
RATE = [[0.02, 175, 0], [0.05, 130, 0], [0.08, 65, 1], [0.1, 58, 1], [0.12, 63, 10], [0.15, 65, 29], [0.18, 20, 11], [0.2, 50, 46],
        [0.25, 65, 65]]


def known_rate(v):
    r = [x for x in RATE if v >= x[0]]
    return r[-1][2] / r[-1][1] if r else 0.0


def predict(out, plan):
    f, table = rate(_load(Path(out) / "calib.json"))
    rows = {}
    for x in _load(Path(out) / "options.json"):
        rows[x["item"], x["best"][0], round(x["best"][1], 4), round(x["gain_now"], 5)] = x
    B, q = _load(Path(plan) / "batch.json")["views"], _load(Path(plan) / "requests.json")[0]
    J = {v: rows[b["stands_for"], b["best_judge"][0], round(b["best_judge"][1], 4), round(b["gain_now"], 5)]["judges"] for v, b in B.items()}
    write_prediction(J, q, plan, f, table)


def write_prediction(J, q, plan, f=known_rate, table=RATE):
    """PLAN/prediction.json of a request ``q``; ``J`` {view: its ``judges``}, ``f``: chance of a full check by overlap."""
    from gigasplat.plan import walk_judges as wj
    Q = {v: [f(j[1]) for j in J[v]] for v in J}
    ins = {v: next(set(o["context"]) for o in q["operations"] if v in o["views"]) for v in J}
    big = q["operations"][q["order"][0] - 1]["views"]
    grp = {"in_context": lambda v, j: j[0] in ins[v], "not_in_context": lambda v, j: j[0] not in ins[v]}
    n = {g: round(sum(f(j[1]) for v in J for j in J[v] if h(v, j)), 1) for g, h in grp.items()}
    b, o1 = separate(list(Q.values())), separate([Q[v] for v in big])
    t = b["together"]["pairs"]
    res = {"separating_count": t["count"],                   # the runner (t2_pairs.py) reads the first number under "separat"
           "separating_share_of_pairs": round(t["count"] / b["together"]["pairs_expected"], 3),
           "expected_pairs": n,
           "expected_failed_pairs": {"context_explains": {g: round(P_CTX * x, 1) for g, x in n.items()},
                                     "context_does_not_explain": {g: round(P_NOT * x, 1) for g, x in n.items()}},
           "error_rates": {"false_alarm": t["false_alarm"], "missed": t["missed"]},
           "reading": "failed pairs with earlier frames (in the context or not, the runner's count) >= separating_count: the context "
                      "does not explain the failures; fewer: it does. When there are clearly more or fewer pairs than expected "
                      "(accepted frames of the first operation judge the later ones too), take the share instead",
           "pairs_turned_over_60_deg": round(sum(f(j[1]) for v in J for j in J[v] if j[2] > wj.TURN_PREFER_DEG), 1),
           "subtract_first": "failed pairs turned >= 60 deg whose only detector is colour (far_pairs lists the pairs to expect there): "
                             "the 19 % is counted without them (12 of 63; 16 of 63 with them) and on clean scan pairs 46-75 % fail there "
                             "(pilot-checks P0e). The runner's own count does not subtract them",
           "far_pairs": {v: [j[0] for j in J[v] if j[2] >= wj.TURN_PREFER_DEG and f(j[1]) >= 0.4] for v in J},
           "p_context": P_CTX, "p_not": P_NOT, "view_sd": VIEW_SD, "rate_by_predicted_overlap": table,
           "pairs_expected_by_view": {v: round(sum(x), 2) for v, x in Q.items()}, "batch": b, "first_operation": o1}
    (Path(plan) / "prediction.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print("prediction", json.dumps({k: v for k, v in res.items() if k not in ("reading", "rate_by_predicted_overlap", "subtract_first", "far_pairs", "batch", "first_operation", "pairs_expected_by_view")}, indent=None))


if __name__ == "__main__":
    {"calib": calib, "score": score, "backtest": backtest, "predict": predict}[sys.argv[1]](*sys.argv[2:])
