"""P3-R (docs/wip/walk-plan.md "## N1p"): the contexts of the operations of one request that are not sent yet, built
again from the verdicts of everything bought so far.

The operations of one request do not see each other, so they go one by one, the largest first; after each check the
others get the accepted frames of the checked ones as context candidates. The targets stay as the plan has them; the
rule is ``t2_plan_k.py``'s: every target's two best-seeing accepted frames (``walk_context.deep_needs``), a probe keeps a
frame of the request it probes, at most 11 frames, the photo always in. A failed or holdout view is no candidate. When
11 frames cannot do it the command names the targets that miss and by how much; it never splits an operation.

  venv, under memguard, from the worktree root:
  ... t2_ops_context.py --plan work/t2/plan_k --request 3 [--ops DIR] [--out FILE]
      --ops: the folder that holds the runner's operation folders p<n>_o<k> (default the lane's work/pilot/t2_p<n>;
             a rehearsal has its own)
      --out: default PLAN/context_r<n>_after_o<k>[_o<k>..].json, with _2, _3 .. when that exists. An existing file is
             never overwritten; requests.json is never written.

A plan whose request says ``context_rule: judges`` (N2, plan_l) is rebuilt by ``gigasplat/plan/walk_judges.py`` instead: every
accepted, checked frame that will judge a target stands in its context; the verdicts are read with the state unchecked
(verdict_v2.json where a folder has one): a view compared with nothing is no candidate and not known ground.

The file: the plan's hash, the hash of every verdict it was made from (the runner ``t2_pn.py`` refuses a file whose
hashes are not those of the verdicts on disk) and per operation the old and the new context.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_plan_k as pk  # noqa: E402
import t2_run  # noqa: E402
import t2_state as ts  # noqa: E402

PILOT = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot")
_load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
sha12 = lambda p: hashlib.sha1(Path(p).read_bytes()).hexdigest()[:12]


def send_order(ops):
    """Operation numbers (1-based) in the order they are sent: the largest first, equal ones as listed."""
    return sorted(range(1, len(ops) + 1), key=lambda k: (-len(ops[k - 1]["views"]), k))


def _journal_state(d):
    p = Path(d) / "journal.jsonl"
    x = [json.loads(s) for s in p.read_text(encoding="utf-8").splitlines() if s.strip()] if p.exists() else []
    return (x[-1]["state"], x[-1].get("op_id")) if x else (None, None)


def finished_ops(ops_dir, n, ops):
    """{operation number: folder} of the checked operations of request ``n`` (p<n>_o<k> with a verdict). An operation
    that is sent but not checked, or a folder made of other targets than the plan's, stops the command."""
    done = {}
    for k in send_order(ops):
        d = Path(ops_dir) / f"p{n}_o{k}"
        if not (d / "verdict.json").exists():
            state, op = _journal_state(d)
            if op or state in ("submitting", "submitted", "succeeded", "needs_check"):
                raise SystemExit(f"operation {k} of request {n} is sent ({state}) but not checked: run its after first ({d})")
            continue
        own = [v["view"] for v in _load(d / "plan.json")["views"]]
        if own != list(ops[k - 1]["views"]):
            raise SystemExit(f"{d} was made of other targets than operation {k} of the plan")
        done[k] = d
    return done


def bought_units(plan_dir, n, done, state=None):
    """Everything bought before the operations left: [(folder, its tree.json, request, operation or None)]."""
    out = []
    for d, tree in ts.bought_now(state):                      # N3: the known folders and what the loop lists
        p = _load(Path(d) / "plan.json")
        other = p["request"] == n and p.get("plan_sha1") != sha12(Path(plan_dir) / "requests.json")
        if p["request"] < n or other:                         # N2: also what was sent of request n from another plan
            out.append((Path(d), Path(tree), p["request"], p.get("operation")))
    gone = sorted(set(range(1, n)) - {u[2] for u in out})
    if gone:
        raise SystemExit(f"requests {gone} are neither in t2_run.BOUGHT_ALL nor in the loop's state.json: add them first")
    return out + [(d, Path(plan_dir) / "tree.json", n, k) for k, d in done.items()]


def rebuild(plan_dir, n, ops_dir, state=None):
    """-> the dict of the context file."""
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_context as wc
    plan_dir = Path(plan_dir)
    data = _load(plan_dir / "requests.json")
    q = next((r for r in (data["requests"] if isinstance(data, dict) else data) if r["request"] == n), None)
    if q is None or len(q.get("operations") or []) < 2:
        raise SystemExit(f"request {n} of {plan_dir} has no operations: nothing to rebuild")
    ops = q["operations"]
    done = finished_ops(ops_dir, n, ops)
    left = [k for k in send_order(ops) if k not in done]
    if not left:
        raise SystemExit(f"every operation of request {n} is checked: nothing to rebuild")
    units = bought_units(plan_dir, n, done, state)
    pairs = [(d, tree) for d, tree, _, _ in units]
    judged = q.get("context_rule") == "judges"
    if judged:                                                # N3: from the cache what did not change
        c = ts.load(pairs)
        grid, acc, ref, real, src = c.grid, c.acc, c.ref, c.real, c.src
    else:
        grid, his, _, fr = t2_run.load()
        acc, ref, _ = t2_run.load_bought_n(grid, his, bought=pairs)
        c = SimpleNamespace(grid=grid, fr=fr, acc=acc, ref=ref)
        real, src = pk.load_frames(c, pairs)
    ver = pk.verdicts(pairs)
    pref = [2.0 if s == 0 else 1.0 if ver.get(f.id) == "pass" else 0.0 for f, s in zip(real, src)]
    seam_ids = {b["id"] for b in acc if units[b["request"] - 1][2] == n - 1}
    V = {v["id"]: v for v in _load(plan_dir / "tree.json")["views"] if v.get("c2w")}
    bad = {b["id"]: b["why"] for b in ref}
    rows = []
    for k in left:
        o = ops[k - 1]
        views = [V[x] for x in o["views"]]
        pred = {v["id"]: wc.predicted_frame(grid, grid.known_occ, v["id"], pk._c2w(v), v["fov_h_deg"]) for v in views}
        if judged:
            rows.append(dict(operation=k, **judged_operation(views, pred, real, o, bad)))
            continue
        rows.append(dict(operation=k, **one_operation(pk.Table(c, views, real, (), pred), o,
                                                      [x for x in q.get("probes") or [] if x in o["views"]], seam_ids, pref, bad)))
    return {"plan": str(plan_dir.resolve()), "plan_sha1": sha12(plan_dir / "requests.json"), "request": n,
            "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "order": send_order(ops), "after": list(done),
            "bought": [{"request": r, "operation": k, "folder": str(d.resolve()), "verdict_sha1": sha12(_verdict_file(d, judged)),
                        **_parts(wb, d, judged)} for d, _, r, k in units],
            "rule": "every accepted, checked frame that will judge a target (walk_judges), <= 11 frames, the photo always in; targets "
                    "unchanged; failed, unchecked and holdout views are no candidates" if judged else f"the {pk.DEEP} best-seeing accepted frames of every target, <= {wc.CTX_MAX} frames, the photo always "
                    "in; targets unchanged; failed and holdout views are no candidates",
            "operations": rows}


def _verdict_file(d, judged):
    """The file the states were read from (the runner takes the hash of either one)."""
    v2 = Path(d) / "verdict_v2.json"
    return v2 if judged and v2.exists() else Path(d) / "verdict.json"


def _parts(wb, d, judged):
    v = wb.read_verdict(d, compared=judged)
    return dict(zip(("accepted", "failed", "holdout"), wb.verdict_parts(v)), **({"unchecked": wb.unchecked_views(v)} if judged else {}))


def judged_operation(views, pred, real, o, bad):
    """N2: the context of one operation by who will judge its targets, next to its old one (``one_operation``'s fields)."""
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    from gigasplat.plan import walk_plan as wp
    ids, his = {f.id for f in real}, [f.id for f in real if f.id.startswith("his-")]
    T = {v["id"]: wc.splat_frame(pred[v["id"]], real) for v in views}
    JD = {t: wj.judges(T[t], real) for t in T}
    blocked = {t: [f.id for f in real if np.linalg.norm(f.p - T[t].p) < wp.HIS_MIN_M] for t in T}
    old = list(o["context"])
    new, need, left = wj.context(list(o["views"]), JD, blocked, his)
    near = {f for x in blocked.values() for f in x}

    def misses(ctx):
        out = []
        for t in o["views"]:
            sc = {j[0]: j[1] for j in JD[t]}
            gone = [(f, x) for f, x in sc.items() if x >= wj.CTX_LIMIT and f != "photo" and f not in ctx]
            if gone:
                best, got = max(sc.values()), max((sc.get(f, 0.0) for f in ctx), default=0.0)
                out.append({"view": t, "best": round(best, 3), "got": round(got, 3), "short": round(max(0.0, best - got), 3), "rule": True,
                            "frames": [{"frame": f, "overlap": round(x, 3), "why": "its camera is too close to another target"
                                        if f in near else "no free slot"} for f, x in gone]})
        return out
    best = lambda ctx: [round(max((j[1] for j in JD[t] if j[0] in ctx), default=0.0), 3) for t in o["views"]]
    return {"views": list(o["views"]), "old_context": old, "context": new, "added": [x for x in new if x not in old],
            "removed": [x for x in old if x not in new], "context_for_rule": need, "satisfied": not left, "misses": misses(new),
            "old_context_misses": misses(old), "old_context_lost": {x: bad.get(x, "not accepted") for x in old if x not in ids},
            "best_overlap_old": best(old), "best_overlap_new": best(new),
            "judges": {t: [list(j[:3]) for j in JD[t] if j[1] >= wj.CTX_LIMIT] for t in o["views"]},
            "not_checkable": [t for t in o["views"] if not wj.checkable(JD[t])]}


def one_operation(tb, o, probes, seam_ids, pref, bad):
    """The new context of operation ``o`` (its targets are the rows of ``tb``) next to its old one."""
    from gigasplat.plan import walk_context as wc
    good, best = wc.good_frames(tb.OV, allowed=tb.allowed)
    seam = [tb.idx[x] for x in tb.ids if x in seam_ids]
    pr = [i for i, x in enumerate(o["views"]) if x in probes]
    for i in pr:                                          # as t2_plan_k.operations: a probe measures the seam
        if good[i] is not None and len(np.intersect1d(good[i], seam)):
            good[i] = np.intersect1d(good[i], seam)
    ctx, need, miss = wc.fixed_context(tb.OV, tb.MK, tb.allowed, good, wc.CTX_MAX, (0,), pref, pk.DEEP)
    new, old = [tb.ids[j] for j in ctx], list(o["context"])
    r = range(len(o["views"]))
    j_old = [tb.idx[x] for x in old if x in tb.idx]
    m_old = wc.need_misses(tb.OV, j_old, tb.allowed, wc.deep_needs(tb.OV, pk.DEEP, tb.allowed, good))
    rep = pk.op_report(tb, r, ctx, best)
    return {"views": list(o["views"]), "old_context": old, "context": new, "added": [x for x in new if x not in old],
            "removed": [x for x in old if x not in new], "context_for_rule": need, "satisfied": not miss,
            "misses": _name(miss, o["views"], tb.ids), "old_context_misses": _name(m_old, o["views"], tb.ids),
            "old_context_lost": {x: bad.get(x, "not accepted") for x in old if x not in tb.idx},
            "best_overlap_old": [round(x, 3) for x in wc.best_in_context(r, j_old, tb.OV)],
            "best_overlap_new": [round(x, 3) for x in wc.best_in_context(r, ctx, tb.OV)],
            "new_territory": rep["new_territory"], "best": rep["best"], "copy_heading": rep["copy_heading"],
            "probe_without_seam_frame": [o["views"][i] for i in pr if not set(ctx) & set(seam)]}


def _name(miss, views, ids):
    return [{"view": views[i], "best": round(m["best"], 3), "got": round(m["got"], 3), "short": round(m["short"], 3),
             "rule": m["rule"], "frames": [{"frame": ids[j], "overlap": round(x, 3),
                                            "why": "its camera is too close to another target" if u else "no free slot"}
                                           for j, x, u in m["frames"]]} for i, m in miss.items()]


def free_name(plan_dir, n, after):
    stem = f"context_r{n}_after" + ("".join(f"_o{k}" for k in after) or "_none")
    p, i = Path(plan_dir) / f"{stem}.json", 1
    while p.exists():
        i += 1
        p = Path(plan_dir) / f"{stem}_{i}.json"
    return p


def default_ops(plan_dir, n, state=None):
    """The runner's folder for this plan's operations: t2_p<n>, or t2_p<n>_<name> when request n was sent from another
    plan before (its batch folder: the plan folder's name without "plan_")."""
    sent = [_load(Path(d) / "plan.json") for d, _ in ts.bought_now(state)]
    if any(p["request"] == n and p.get("plan_sha1") != sha12(Path(plan_dir) / "requests.json") for p in sent):
        return PILOT / f"t2_p{n}_{Path(plan_dir).resolve().name.lower().removeprefix('plan_')}"
    return PILOT / f"t2_p{n}"


def show(res, out):
    b = "; ".join(f"request {u['request']}" + (f" operation {u['operation']}" if u["operation"] else "") +
                  f": {len(u['accepted'])} accepted, {len(u['failed'])} failed, {len(u['holdout'])} holdout" for u in res["bought"])
    print(f"request {res['request']}, order {res['order']}, checked {res['after'] or 'none'}; bought: {b}")
    for o in res["operations"]:
        f = lambda x: f"{min(x):.3f} / {float(np.median(x)):.3f}"
        print(f"operation {o['operation']} ({len(o['views'])} targets): {len(o['added'])} of {len(o['context'])} context frames "
              f"changed: + {o['added']} - {o['removed']}; best overlap min / median {f(o['best_overlap_old'])} -> "
              f"{f(o['best_overlap_new'])}; the old context would miss the rule for {len(o['old_context_misses'])} targets")
        if not o["satisfied"]:
            print(f"  {len(o['context'])} FRAMES DO NOT SATISFY THE RULE for operation {o['operation']} (not split here; the "
                  "lead decides):")
            for m in o["misses"]:
                print(f"    {m['view']}: best {m['best']}, got {m['got']} (short {m['short']}); out: " + ", ".join(
                    f"{x['frame']} {x['overlap']} ({x['why']})" for x in m["frames"]))
    print(f"-> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--request", type=int, required=True)
    ap.add_argument("--ops")
    ap.add_argument("--out")
    ap.add_argument("--state", help="the loop's state.json (default: the runner's, when it exists)")
    a = ap.parse_args(argv)
    if a.out and Path(a.out).exists():
        raise SystemExit(f"{a.out} exists: not overwritten")
    res = rebuild(a.plan, a.request, a.ops or default_ops(a.plan, a.request, a.state), a.state)
    out = Path(a.out) if a.out else free_name(a.plan, a.request, res["after"])
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    show(res, out)
    return out


if __name__ == "__main__":
    main()
