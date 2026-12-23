"""What the rule of the paired test (``t2_test.py``) would cost if arm B wins (P4-R; free, reads only): every accepted and
really checked frame that shares >= 0.2 of the view with a target, both ways, stands in its context; targets that do not
fit into the photo + 10 frames go into another operation (+40 credits each by the rate card).

  venv, under memguard, from the worktree root: python -X utf8 scripts/pilot/t2_rule_cost.py

Counted for the held operations 1 and 3 of request 3 (plan_k; not bought, so the overlaps are predicted: the target's depth
is the nearest point of the accepted frames, ``walk_context.splat_frame``) and for the 9 failed directions of its operation
2 (measured with their returned depth, ``work/pilot/t2_test1/pairs.json``; the prediction next to it shows how far it can be
trusted). The planner's modules come from the worktree walk-plan. The fewest operations are found exactly (all subsets)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.dont_write_bytecode = True                       # walk-plan is another lane's worktree: nothing is written there
WALK = Path("C:/dev/gigasplat-wt/walk-plan")
HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "work" / "pilot" / "t2_test1"
OV_MIN, SLOTS, MIN_M = 0.2, 10, 0.5
_load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))


def capped(judges):
    """The judges that go into a context, best first; a view with more than SLOTS keeps the best SLOTS."""
    return sorted(judges, key=lambda j: -judges[j])[:SLOTS]


def fewest(items, near):
    """``items`` {target: {judge: overlap}}, ``near`` {target: frames within MIN_M of its camera}. -> the smallest list of
    groups whose judges fit into SLOTS frames, none of them too close to a target of the group."""
    ids = list(items)
    need = {t: {j for j in capped(items[t]) if j not in near[t]} for t in ids}

    def fits(mask):
        T = [ids[i] for i in range(len(ids)) if mask >> i & 1]
        u = set().union(*(need[t] for t in T))
        return len(u) <= SLOTS and not any(u & near[t] for t in T)

    full = (1 << len(ids)) - 1
    ok = [m for m in range(1, full + 1) if fits(m)]
    ok_set, best = set(ok), {0: []}
    for m in range(1, full + 1):
        low, s, b = m & -m, m, None
        while s:
            if s & low and s in ok_set and (b is None or len(best[m ^ s]) + 1 < len(b)):
                b = best[m ^ s] + [s]
            s = (s - 1) & m
        best[m] = b
    return [[ids[i] for i in range(len(ids)) if g >> i & 1] for g in best[full]]


def credits(groups):
    return sum(50 + 10 * (len(g) - 1) for g in groups)


def main():
    sys.path[:0] = [str(WALK), str(WALK / "scripts" / "proto")]
    import t2_ops_context as oc
    import t2_plan_k as pk
    import t2_run
    from gigasplat.plan import walk_context as wc

    plan_dir = WALK / "work" / "t2" / "plan_k"
    data = _load(plan_dir / "requests.json")
    ops = next(r for r in (data["requests"] if isinstance(data, dict) else data) if r["request"] == 3)["operations"]
    un = oc.bought_units(plan_dir, 3, oc.finished_ops(oc.PILOT / "t2_p3", 3, ops))
    pairs = [(d, tree) for d, tree, _, _ in un]
    grid, his, _, fr = t2_run.load()
    acc, ref, _ = t2_run.load_bought_n(grid, his, bought=pairs)
    real, _ = pk.load_frames(SimpleNamespace(grid=grid, fr=fr, acc=acc, ref=ref), pairs)
    skip = set(_load(OUT / "plan.json")["unchecked"])
    real_j = [f for f in real if f.id not in skip]
    V = {v["id"]: v for v in _load(plan_dir / "tree.json")["views"] if v.get("c2w")}

    def predicted(ids):
        items, near = {}, {}
        for k in ids:
            v = V[k]
            T = wc.splat_frame(wc.predicted_frame(grid, grid.known_occ, k, pk._c2w(v), v["fov_h_deg"]), real)
            near[k] = {f.id for f in real if np.linalg.norm(f.p - T.p) < MIN_M}
            ov = {f.id: min(wc.overlap(T, f), wc.overlap(f, T)) for f in real_j if f.id != "photo"}
            items[k] = {j: round(o, 3) for j, o in ov.items() if o >= OV_MIN}
        return items, near

    M = _load(OUT / "pairs.json")
    failed = [k for k, v in M["views"].items() if v["request"].startswith("3")]
    P = np.asarray(M["accepted_pos"], float)
    meas = {k: {p["judge"]: p["ov"] for p in M["views"][k]["pairs"] if p["checked"] and p["judge"] not in skip | {"photo"}}
            for k in failed}
    near_f = {k: {M["accepted"][i] for i in np.flatnonzero(np.linalg.norm(P - np.asarray(M["views"][k]["pos"]), axis=1) < MIN_M)}
              for k in failed}
    test = {t["view"] for t in _load(OUT / "plan.json")["targets"]}
    p1, n1 = predicted(ops[0]["views"])
    p3, n3 = predicted(ops[2]["views"])
    pf, _ = predicted(failed)
    out = {}
    for name, items, near in (("request 3 operation 1 (5 held)", p1, n1), ("request 3 operation 3 (5 held)", p3, n3),
                              ("both held operations together (10)", {**p1, **p3}, {**n1, **n3}),
                              ("the 9 failed directions", meas, near_f),
                              ("the 9 failed without the 3 of the test", {k: v for k, v in meas.items() if k not in test}, near_f)):
        g = fewest(items, near)
        out[name] = dict(targets=len(items), operations=len(g), credits=credits(g), groups=g,
                         judges={k: len(v) for k, v in items.items()},
                         over_the_limit=[k for k, v in items.items() if len(v) > SLOTS],
                         no_judge=[k for k, v in items.items() if not v],
                         judge_overlaps=items)
        print(f"{name}: {len(items)} targets -> {len(g)} operations {[len(x) for x in g]}, {credits(g)} credits; judges per "
              f"target {out[name]['judges']}; more than {SLOTS}: {out[name]['over_the_limit']}")
    agree = {k: [len(set(pf[k]) & set(meas[k])), len(pf[k]), len(meas[k])] for k in failed}
    out["prediction_on_the_9"] = agree
    print("prediction on the 9 failed (judges in common, predicted, measured):", agree)
    (OUT / "rule_cost.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
