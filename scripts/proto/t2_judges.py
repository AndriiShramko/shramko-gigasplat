"""Lane walk-plan N2 (docs/wip/walk-plan.md "## N2"): how well the overlap predicted BEFORE a request says which frames
will judge its views, on the 77 bought views of requests 1-3 of «тест 2».

For every bought view: the frames that were accepted and checked before its request (his 11 and ours without
``walk_judges.UNCHECKED``), the overlap predicted from what was known then (the target's depth = the points of those frames)
and the overlap gen_checks measured with the returned depth.

  venv, under memguard, from the worktree root:
  ... t2_judges.py calib OUT     -> OUT/calib.json (one row per view and earlier frame), about a minute
  ... t2_judges.py score OUT     -> OUT/calib_score.json, prints the tables
"""
import json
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
    return ("photo" if f == "000" else f"his-{f}") if d.startswith("web_t2") else f.split("_", 1)[1]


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
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    grid, his, _, fr = t2_run.load()
    rows, acc_all = [], []
    c = SimpleNamespace(grid=grid, fr=fr, acc=[], ref=[])
    for q, (d, tree) in enumerate(t2_run.BOUGHT_ALL, 1):
        known, _ = pk.load_frames(c, t2_run.BOUGHT_ALL)          # his 11 + the accepted, checked views before request q
        V = {v["id"]: v for v in _load(tree)["views"] if v.get("c2w")}
        plan, ver = _load(Path(d) / "plan.json"), {v["view"]: v for v in _load(Path(d) / "verdict.json")["views"]}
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
        a, x, _ = t2_run.load_bought_n(grid, his, bought=[(d, tree)], skip=wj.UNCHECKED)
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
    y = np.array([r["checked"] and r["turn"] <= wj.TURN_MAX_DEG for r in R])
    fail = np.array([bool(r["fails"]) for r in R]) & y
    ins = np.array([r["inside"] for r in R])
    turn = np.array([r["turn_pred"] for r in R])
    print("pairs", len(R), "judges", int(y.sum()), "of them turned over the limit, checked:",
          sum(r["checked"] and r["turn"] > wj.TURN_MAX_DEG for r in R), "| failing pairs inside", int((fail & ins).sum()), "/",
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
            s = np.where(turn <= wj.TURN_MAX_DEG, f(P[:, 0], P[:, 1]), -1.0)
            res.append(dict(variant=name, measure=mn, auc=auc(s, y), ap=average_precision(s, y), at={}))
            for rec in (0.8, 0.9, 0.95):
                L = float(np.sort(s[y])[::-1][int(np.ceil(rec * y.sum())) - 1])
                k = s >= L
                res[-1]["at"][rec] = [round(L, 3), round(float(y[k].mean()), 3), round(k.sum() / len(views), 2)]
            print(f"{name:11s} {mn:26s} auc {res[-1]['auc']:.4f} ap {res[-1]['ap']:.3f}  limit / precision / frames per view at "
                  f"recall .8 .9 .95: {list(res[-1]['at'].values())}")
    P = np.array([r["pred"]["160"] for r in R]).min(1)
    y_any = np.array([r["checked"] for r in R])                    # the check itself has no turn limit
    req = np.array([r["request"] for r in R])
    rows = {}
    for tag, lab, s in ((f"turn <= {wj.TURN_MAX_DEG:g}", y, np.where(turn <= wj.TURN_MAX_DEG, P, -1)), ("any turn", y_any, P)):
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
    for r, p, j, g in zip(R, P, y, turn <= wj.TURN_MAX_DEG):
        k = (r["request"], r["view"])
        best[k], real[k] = max(best.get(k, 0.0), float(p) if g else 0.0), real.get(k, False) or bool(j)
    rows["checkable"] = {m: [sum(real[k] for k in best if best[k] >= m), sum(b >= m for b in best.values())]
                         for m in (0.10, 0.12, 0.15, 0.18, 0.20, 0.22, 0.25, 0.30)}
    print("views whose best predicted judge is >= m: with a real judge / all", rows["checkable"])
    (Path(out) / "calib_score.json").write_text(json.dumps({"measures": res, "min_160": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"calib": calib, "score": score}[sys.argv[1]](*sys.argv[2:])
