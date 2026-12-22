"""Lane walk-plan N1p (docs/wip/walk-plan.md "## N1p"): plan_k of «тест 2» from a planner run made with the bought
requests 1 and 2 (``t2_run.py plan foot3 --cap 160 --out RUN --bought 2 --set walk_path_views=3 walk_node_prefix=K``).

The next request (3) = the redo of the directions the failed views of request 2 covered (only those the objective still
needs) + the views along the part of his path plan_j's request 3 covered; the planner's other views near the start wait
for request 4. Every operation's context holds, for each of its targets, its best-seeing accepted frame
(``gigasplat/plan/walk_context.py``); a request splits into operations when 11 frames do not do it. Requests after the
next one are provisional: their contexts may name views of earlier plan_k requests (``context_unbought``), they are
planned again when request 3 is bought.

  venv, under memguard, from the worktree root:
  ... t2_plan_k.py failed RUN OUT       -> OUT/failed.json (what each failed direction is still worth, ~5 min)
  ... t2_plan_k.py build RUN OUT        -> OUT/{requests,fusion,tree}.json, rows.json, table.md
  system python: t2_run.py pics OUT OUT/show
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_plan_j as pj  # noqa: E402
import t2_run  # noqa: E402

PLAN_J = t2_run.OUT / "plan_j" / "P_full"
REQ_MAX = 32              # targets of one request (request_targets_max)
PROBES = {0: 3, 2: 2}     # probes: the next request against request 2, every second one after it (pilot.md)
REDO_SHARE = 0.5          # a failed direction is redone when the next request sees this much of its unseen cells
REDO_VIEW = 0.15          # a view that sees less of them alone is not its redo
DEEP = 2                  # every target's DEEP best predicted frames stand in its context (walk_context.deep_needs)
SEAM_MIN = 0.2            # gen_checks verdict_overlap: under it a pair gets no seam verdict
_c2w = pj._c2w


def arc_of(path, P):
    """Arc length along his path (polyline ``path``) of the point nearest each of ``P``."""
    seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    out = []
    for q in np.atleast_2d(P):
        v = np.diff(path, axis=0)
        s = np.clip(((q - path[:-1]) * v).sum(1) / np.maximum((v * v).sum(1), 1e-9), 0, 1)
        d = np.linalg.norm(path[:-1] + s[:, None] * v - q, axis=1)
        k = int(d.argmin())
        out.append(seg[k] + s[k] * float(np.linalg.norm(v[k])))
    return np.array(out)


def _new(t):
    return [v for v in t["views"] if (v.get("order") or 0) > 1]


def _as_view(b):
    return {"id": b["id"], "node": b["id"].split("-")[0], "c2w": b["c2w"], "fov_h_deg": b["fov"]}


class Ctx:
    """What every stage needs: the grid with requests 1 and 2 in it, the planner run, the measures."""

    def __init__(self, run):
        from gigasplat.plan import walk_plan as wp
        self.t = json.loads((Path(run) / "tree.json").read_text(encoding="utf-8"))
        self.grid, self.his, _, self.fr = t2_run.load()
        self.acc, self.ref, self.rep = t2_run.load_bought_n(self.grid, self.his)
        self.ws = wp.walk_settings(self.fr, variant="drone")
        self.his_pos = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in self.fr]
        self.path = np.asarray(self.ws["walks"][0], np.float64)
        self.S = self.t["settings"]
        self.photo = next(v for v in self.t["views"] if v.get("order") == 1)
        self.nodes = [n for n in self.t["nodes"] if n["id"] == self.photo["node"]]
        self.A, self.F = [_as_view(b) for b in self.acc], [_as_view(b) for b in self.ref]

    def measure(self, views):
        return pj.measure(self.grid, self.ws, self.his_pos, self.photo, self.nodes, views)

    def cells(self, views):
        return pj.cast_cells(self.grid, self.S, views)

    def arc(self, views):
        return arc_of(self.path, np.array([_c2w(v)[:3, 3] for v in views]).reshape(-1, 3))


# ---------------------------------------------------------------------------------------------- the failed directions
def failed(run, out):
    c = Ctx(run)
    new = _new(c.t)
    m0, m1 = c.measure(c.A), c.measure(c.A + new)
    seen = np.unique(np.concatenate([x[x >= 0] for x in c.cells(c.A)]))
    cN = c.cells(new)
    res = {"objective_bought": m0["objective"], "objective_with_run": m1["objective"], "floor": c.S["min_gain_weight"],
           "views": []}
    for f, b, x in zip(c.F, c.ref, c.cells(c.F)):
        h = x[x >= 0]
        un = h[~np.isin(h, seen)]
        s = [float(np.isin(un, n).mean()) if len(un) else 0.0 for n in cN]
        res["views"].append({
            "id": f["id"], "why": b["why"], "request": b["request"], "arc_m": round(float(c.arc([f])[0]), 1),
            "unseen_by_accepted": round(len(un) / max(len(h), 1), 3),
            "gain_now": round(c.measure(c.A + [f])["objective"] - m0["objective"], 4),
            "gain_after_run": round(c.measure(c.A + new + [f])["objective"] - m1["objective"], 4),
            "seen_by": sorted(([v["id"], round(k, 3)] for v, k in zip(new, s) if k >= 0.05), key=lambda r: -r[1])})
        print(json.dumps(res["views"][-1])[:600], flush=True)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "failed.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


# ---------------------------------------------------------------------------------------------- contexts
def load_frames(c, bought=None):
    """The accepted frames with real depth: photo, his 001-010, the bought views; and which request each is of (its
    place in ``bought``, default t2_run.BOUGHT)."""
    from PIL import Image

    from gigasplat.geometry.exr import read_depth
    from gigasplat.plan import walk_context as wc

    def conf(p):
        a = np.asarray(Image.open(p))
        return a[..., 0] if a.ndim == 3 else a
    out, src = [], []
    for f in c.fr:
        n = f"{int(f['id']):03d}"
        d = t2_run.T2 / "frames"
        out.append(wc.real_frame("photo" if n == "000" else f"his-{n}", f["c2w"], f["fov"],
                                 read_depth(d / f"{n}-depth.exr"), conf(d / f"{n}-confidence.png")))
        src.append(0)
    for q, (d, _) in enumerate(bought or t2_run.BOUGHT, 1):
        rec = {r["view"]: r for r in json.loads((d / "real" / "frames.json").read_text(encoding="utf-8"))["frames"]}
        for b in [b for b in c.acc if b["request"] == q]:
            r = rec[b["id"]]
            out.append(wc.real_frame(b["id"], b["c2w"], b["fov"], read_depth(d / "real" / r["depth"]),
                                     conf(d / "real" / r["confidence"])))
            src.append(q)
    return out, src


def verdicts(bought=None):
    v = {}
    for d, _ in bought or t2_run.BOUGHT:
        for x in json.loads((d / "verdict.json").read_text(encoding="utf-8"))["views"]:
            v[x["view"]] = x["verdict"]
    return v


class Table:
    """Overlaps of a request's targets with the frames that may stand in its contexts."""

    def __init__(self, c, views, real, planned=(), pred=None):
        from gigasplat.plan import walk_context as wc
        from gigasplat.plan import walk_plan as wp
        self.views, self.frames = views, list(real) + [wc.solid_frame(pred[v["id"]]) for v in planned]
        self.ids = [f.id for f in self.frames]
        self.idx = {x: i for i, x in enumerate(self.ids)}
        base = [pred[v["id"]] for v in views]
        if planned:                                   # provisional: the unknown wall as a surface, seen by nobody real
            T = [wc.solid_frame(p) for p in base]
            self.OV, self.MK = wc.cover_table(T, self.frames)
            for i, f in enumerate(T):
                self.MK[i][:len(real)] &= ~f.new
                self.OV[i] = self.MK[i].sum(1) / max(f.n, 1)
        else:
            self.OV, self.MK = wc.cover_table([wc.splat_frame(p, real) for p in base], self.frames)
        self.new = [wc.unknown_cells(c.grid, p) for p in base]
        P = np.array([_c2w(v)[:3, 3] for v in views])
        R = np.array([f.p for f in self.frames])
        self.allowed = np.linalg.norm(P[:, None] - R[None], axis=2) >= wp.HIS_MIN_M     # Atlas 422
        med = [np.nanmedian(np.where(p.valid, p.depth, np.nan)) if p.valid.any() else 5.0 for p in base]
        self.look = np.array([o - _c2w(v)[:3, 2] * min(float(m), 6.0) for o, v, m in zip(P, views, med)])
        ax = np.array([-_c2w(v)[:3, 2] for v in views])
        ang = np.degrees(np.arccos(np.clip(ax @ np.array([f.axis for f in self.frames]).T, -1, 1)))
        self.heading = (ang <= 5.0) & (np.linalg.norm(P[:, None] - R[None], axis=2) <= np.array(med)[:, None] / 3)

    def usable(self, rows):
        return self.allowed[list(rows)].all(0)


def operations(tb, probes, seam_ids, prefer):
    """The operations of one request: the rule for every target, probes with a frame of the request they probe."""
    from gigasplat.plan import walk_context as wc
    good, best = wc.good_frames(tb.OV, allowed=tb.allowed)
    seam = [tb.idx[x] for x in seam_ids if x in tb.idx]
    for i, v in enumerate(tb.views):                  # a probe measures the seam: its frame is one of the probed request
        if v["id"] in probes and good[i] is not None and len(np.intersect1d(good[i], seam)):
            good[i] = np.intersect1d(good[i], seam)
    needs = wc.deep_needs(tb.OV, DEEP, tb.allowed, good)
    parts = wc.split_operations(tb.look, needs, tb.OV, wc.CTX_MAX, first=(0,), prefer=prefer, new_cells=tb.new,
                                usable=tb.usable)
    out = []
    for rows, ctx in parts:
        for i in rows:
            if tb.views[i]["id"] in probes and len(ctx) < wc.CTX_MAX and not np.isin(ctx, seam).any():
                ctx = list(ctx) + [max(seam, key=lambda j: tb.OV[i, j])]
        need = len(ctx)
        ctx = wc.fill_context(rows, ctx, tb.OV, tb.MK, wc.CTX_MAX, tb.usable(rows))
        out.append((rows, ctx, need))
    return out, best


def op_report(tb, rows, ctx, best):
    from gigasplat.plan import walk_context as wc
    b = np.array(wc.best_in_context(rows, ctx, tb.OV))
    terr = [i for i in rows if best[i] < wc.SEEN_MIN]
    seen = [k for k, i in enumerate(rows) if best[i] >= wc.SEEN_MIN]
    q = lambda f, a: round(float(f(a)), 3) if len(a) else None

    def top(m):                                       # targets whose m best frames (that overlap) all stand in ctx
        O = np.where(tb.allowed, tb.OV, -1.0)
        return int(sum(all(j in ctx or O[i, j] < wc.SEEN_MIN for j in np.argsort(-O[i], kind="stable")[:m]) for i in rows))
    return {"targets": len(rows), "best_overlap_min": q(np.min, b[seen]), "best_overlap_median": q(np.median, b[seen]),
            "best_overlap_min_all": q(np.min, b), "best_overlap_median_all": q(np.median, b),
            "rule_misses": [tb.views[i]["id"] for i in wc.rule_misses(rows, ctx, tb.OV, allowed=tb.allowed)],
            "new_territory": [tb.views[i]["id"] for i in terr],
            "best": {tb.views[i]["id"]: [tb.ids[int(np.where(tb.allowed[i], tb.OV[i], -1).argmax())],
                                         round(float(best[i]), 3), round(float(x), 3)] for i, x in zip(rows, b)},
            "top2_in_context": top(2), "top3_in_context": top(3), "copy_known1": int((b >= pj.COPY_K1).sum()),
            "copy_heading": [[tb.views[i]["id"], tb.ids[j]] for i in rows for j in ctx if tb.heading[i, j]]}


# ---------------------------------------------------------------------------------------------- the build
def pick_next(c, new, arcs, fl, room):
    """The next request's views: whole stations while there is room: the redo of every needed failed direction, then
    the stations in plan_j request 3's part of his path by growth order."""
    J = json.loads((PLAN_J / "tree.json").read_text(encoding="utf-8"))
    JV = {v["id"]: v for v in J["views"]}
    rj = {q["request"]: q["views"] for q in json.loads((PLAN_J / "requests.json").read_text(encoding="utf-8"))}
    lo = float(c.arc([JV[x] for x in rj[2]]).max())
    hi = float(c.arc([JV[x] for x in rj[3]]).max())
    by = {}
    for v, a in zip(new, arcs):
        by.setdefault(v["node"], []).append((v, a))
    first = {n: min(v["order"] for v, _ in x) for n, x in by.items()}
    cN = {v["id"]: x for v, x in zip(new, c.cells(new))}
    seen = np.unique(np.concatenate([x[x >= 0] for x in c.cells(c.A)]))
    redo, dropped, take = {}, {}, []

    def add(n):
        k = sum(len(by[m]) for m in take)
        if n in take:
            return True
        if k + len(by[n]) > room:
            return False
        take.append(n)
        return True
    F = {f["id"]: x for f, x in zip(c.F, c.cells(c.F))}
    for f in fl["views"]:
        if f["why"] != "failed":
            continue
        if f["gain_now"] < fl["floor"]:
            dropped[f["id"]] = f"gain {f['gain_now']} under the planner's floor {fl['floor']}"
            continue
        h = F[f["id"]][F[f["id"]] >= 0]
        un = h[~np.isin(h, seen)]
        left, who = un, []
        while len(left) > (1 - REDO_SHARE) * len(un):
            s = {i: float(np.isin(left, x).sum()) / len(un) for i, x in cN.items() if i not in who}
            i = max(s, key=s.get)
            if s[i] < REDO_VIEW or not add(next(v["node"] for v in new if v["id"] == i)):
                break
            who.append(i)
            left = left[~np.isin(left, cN[i])]
        redo[f["id"]] = {"views": who, "share_of_unseen": round(1 - len(left) / max(len(un), 1), 3)}
    mid = {n: float(np.median([a for _, a in x])) for n, x in by.items()}
    end = {v["node"] for v in new if v.get("end_sphere") or v["dir"].startswith("E")}
    for n in sorted((n for n in by if lo < mid[n] <= hi and n not in end), key=first.get):
        add(n)
    return take, redo, dropped, (round(lo, 1), round(hi, 1)), end


def seam_cands(c, cands, ref_views, ref_frames, all_frames, real):
    """Probe candidates that will get a seam verdict: the predicted overlap with one frame of the probed request is >=
    SEAM_MIN both ways (gen_checks checks a pair only then), and no accepted or probed frame looks within 5 deg of it
    from within a third of its median depth (the T2b copy rule)."""
    from gigasplat.plan import walk_context as wc
    Pr = np.array([_c2w(v)[:3, 3] for v in ref_views])
    out = []
    for v in cands:
        o = _c2w(v)[:3, 3]
        if float(np.linalg.norm(Pr - o, axis=1).min()) > pj.PROBE_NEAR_M:
            continue
        p = wc.predicted_frame(c.grid, c.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"])
        med = float(np.nanmedian(np.where(p.valid, p.depth, np.nan))) if p.valid.any() else 5.0
        if any(float(np.linalg.norm(f.p - o)) <= med / 3 and float(f.axis @ p.axis) >= math.cos(math.radians(5.0))
               for f in all_frames):
            continue
        q = wc.splat_frame(p, real) if ref_frames[0].id in {f.id for f in real} else wc.solid_frame(p)
        if max(min(wc.overlap(q, f), wc.overlap(f, q)) for f in ref_frames) >= SEAM_MIN:
            out.append(v)
    return out


def build(run, out):
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_plan as wp
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    c = Ctx(run)
    t = c.t
    fl = json.loads((out / "failed.json").read_text(encoding="utf-8"))
    new = sorted(_new(t), key=lambda v: v["order"])
    arcs = c.arc(new)
    V = {v["id"]: v for v in t["views"]}
    n0 = PROBES[0]
    take, redo, dropped, area, end = pick_next(c, new, arcs, fl, REQ_MAX - n0)
    sets = [[v for v in new if v["node"] in take], [v for v in new if v["node"] not in take and v["node"] not in end],
            [v for v in new if v["node"] in end]]
    # the end sphere's request takes the path views nearest the end while it has room (the planner's W21), then the
    # middle request is cut at REQ_MAX (whole stations, by growth order)
    room = REQ_MAX - PROBES[2] - len(sets[2])
    arc_n = {v["node"]: a for v, a in zip(new, arcs)}
    for n in sorted({v["node"] for v in sets[1]}, key=lambda n: -arc_n[n]):
        x = [v for v in sets[1] if v["node"] == n]
        if len(x) <= room and len(sets[1]) > REQ_MAX:
            sets[2] = x + sets[2]
            sets[1] = [v for v in sets[1] if v["node"] != n]
            room -= len(x)
    mids, cur = [], []
    for n in dict.fromkeys(v["node"] for v in sorted(sets[1], key=lambda v: v["order"])):
        x = [v for v in sets[1] if v["node"] == n]
        if len(cur) + len(x) > REQ_MAX:
            mids.append(cur)
            cur = []
        cur = cur + x
    sets = [sets[0]] + mids + ([cur] if cur else []) + ([sets[2]] if sets[2] else [])
    # ---- probes from the planner's pruned views, never on a bought, failed or kept camera
    kept = [v for s in sets for v in s]
    taken_P = np.array([_c2w(v)[:3, 3] for v in kept + c.A + c.F] + c.his_pos)
    cands = [v for v in t["views"] if not v.get("order") and v.get("c2w") is not None and not v.get("photo")
             and "copy" not in str(v.get("skip_reason") or v.get("reason") or "")
             and float(np.linalg.norm(taken_P - _c2w(v)[:3, 3], axis=1).min()) >= wp.HIS_MIN_M]
    b2 = [v for v, b in zip(c.A, c.acc) if b["request"] == 2]
    real, src = load_frames(c)
    pred = {v["id"]: wc.predicted_frame(c.grid, c.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"]) for v in kept}
    probes, tk = {}, set()
    for k, n in PROBES.items():
        if k >= len(sets):
            continue
        refs = b2 if k == 0 else sets[k - 1]
        rid = {v["id"] for v in refs}
        rf = [f for f in real if f.id in rid] if k == 0 else [wc.solid_frame(pred[v["id"]]) for v in refs]
        own = np.array([_c2w(v)[:3, 3] for v in sets[k]])           # a seam: near the probed AND its own request
        cd = [v for v in cands if v["id"] not in tk and
              float(np.linalg.norm(own - _c2w(v)[:3, 3], axis=1).min()) <= pj.PROBE_NEAR_M]
        cd = seam_cands(c, cd, refs, rf, real + ([] if k == 0 else rf), real)
        p = pj.pick_probes(c.grid, c.S, cd, c.cells(refs), refs, tk, n=n)
        print("probes", k + 3, "candidates", len(cd), [(v["id"], u) for v, u, _ in p], flush=True)
        tk |= {v["id"] for v, _, _ in p}
        probes[k] = p
    hold0 = [b["id"] for b in c.ref if b["why"] == "holdout"]
    hold = [max(p, key=lambda x: x[1])[0]["id"] for p in probes.values() if p][:pj.HOLDOUT - len(hold0)]
    # ---- contexts
    ver = verdicts()
    base_pref = [2.0 if s == 0 else 1.0 if ver.get(f.id) == "pass" else 0.0 for f, s in zip(real, src)]
    pv = [v for p in probes.values() for v, _, _ in p]
    pred.update({v["id"]: wc.predicted_frame(c.grid, c.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"]) for v in pv})
    reqs, earlier, rows3 = [], [], None
    for k, s in enumerate(sets):
        p = probes.get(k) or []
        views = s + [v for v, _, _ in p]
        tb = Table(c, views, real, earlier, pred)
        seam_ids = [b["id"] for b in b2] if k == 0 else [v["id"] for v in sets[k - 1]]
        pid = [v["id"] for v, _, _ in p]
        ops, best = operations(tb, set(pid), seam_ids, base_pref + [0.0] * len(earlier))
        q = {"request": 3 + k, "gens": sorted({int(v["gen"]) for v in s if v.get("gen") is not None}),
             "views": [v["id"] for v in views], "check_gate": False, "chain": [], "goal_ring": False,
             "context": list(dict.fromkeys(tb.ids[j] for _, x, _ in ops for j in x)),
             "probes": pid, "probe_mode": "extra", "probe_share": {v["id"]: u for v, u, _ in p},
             "holdout": [x for x in pid if x in hold], "provisional": k > 0,
             "context_unbought": sorted({tb.ids[j] for _, x, _ in ops for j in x if j >= len(real)}),
             "operations": [dict({"views": [views[i]["id"] for i in r], "context": [tb.ids[j] for j in x],
                                  "context_for_rule": n, "credits": wb.rate_card_credits(len(r))},
                                 **op_report(tb, r, x, best)) for r, x, n in ops]}
        U = [np.unique(np.concatenate([tb.new[i] for i in r])) for r, _, _ in ops]
        q["operations_shared_unknown"] = [round(len(np.intersect1d(a, b)) / max(1, min(len(a), len(b))), 3)
                                          for x, a in enumerate(U) for b in U[x + 1:]]
        q["credits"] = sum(o["credits"] for o in q["operations"])
        q["probe_seam_overlap"] = {}
        for o in q["operations"]:
            for x in o["views"]:
                if x in pid:
                    j = [tb.idx[y] for y in o["context"] if y in seam_ids]
                    i = q["views"].index(x)
                    b = max(j, key=lambda j: tb.OV[i, j]) if j else None
                    q["probe_seam_overlap"][x] = [tb.ids[b], round(float(tb.OV[i, b]), 3)] if j else None
        reqs.append(q)
        earlier += [v for v in views if v["id"] not in hold]
        print(k + 3, len(views), [(o["targets"], len(o["context"]), o["best_overlap_min"], o["best_overlap_median"])
                                  for o in q["operations"]], q["operations_shared_unknown"], flush=True)
    # ---- plan_j's request 3 under the same rule (its own context without the frames that failed since)
    J = json.loads((PLAN_J / "tree.json").read_text(encoding="utf-8"))
    JV = {v["id"]: v for v in J["views"]}
    jr = json.loads((PLAN_J / "requests.json").read_text(encoding="utf-8"))
    jq = next(q for q in jr if q["request"] == 3)
    jv = [JV[x] for x in jq["views"]]
    jp = {v["id"]: wc.predicted_frame(c.grid, c.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"]) for v in jv}
    tb = Table(c, jv, real, (), jp)
    jc = [tb.idx[x] for x in jq["context"] if x in tb.idx]
    old3 = dict(op_report(tb, list(range(len(jv))), jc, wc.good_frames(tb.OV, allowed=tb.allowed)[1]),
                context=len(jc), context_lost=[x for x in jq["context"] if x not in tb.idx])
    jo, jb = operations(tb, set(), [], base_pref)       # the same targets under the rule: the rule's own effect
    old3["same_targets_under_the_rule"] = [dict(op_report(tb, r, x, jb), context=len(x), context_for_rule=n) for r, x, n in jo]
    # ---- rows
    rest = [q for q in jr if q["request"] > 2]
    jhold = {x for q in rest for x in q["holdout"]}
    mj = c.measure(c.A + [JV[x] for q in rest for x in q["views"] if x not in jhold])
    fus = [v for q in reqs for v in (V[x] for x in q["views"]) if v["id"] not in hold]
    mk = c.measure(c.A + fus)
    m0 = c.measure(c.A)
    lo = area[0]                                      # the planner's views before plan_j request 3's part, not redo
    near = {v["id"] for v, a in zip(new, arcs) if v["node"] not in take and v["node"] not in end and a <= lo}
    mn = c.measure(c.A + [v for v in fus if v["id"] not in near])
    bad = {b["id"] for b in c.ref}
    row = lambda m, qs, ops, h, own: dict(
        m, views=sum(len(q["views"]) for q in qs), per_request=[len(q["views"]) for q in qs], operations=ops,
        probes=sum(len(q["probes"]) for q in qs), holdout=h, credits=pj.credits([n for o in own for n in o]),
        ctx_refused=sum(x in bad for q in qs for x in q["context"]))
    rows = {"bought so far": dict(m0, views=0, per_request=[], operations=[], probes=0, holdout=0, credits=0, ctx_refused=0),
            "plan_j rest": row(mj, rest, [1] * len(rest), len(jhold), [[len(q["views"])] for q in rest]),
            "plan_k": row(mk, reqs, [len(q["operations"]) for q in reqs], len(hold),
                          [[len(o["views"]) for o in q["operations"]] for q in reqs])}
    rn = [[len([x for x in o["views"] if x not in near]) for o in q["operations"]] for q in reqs]
    rows["plan_k without its near-start views"] = dict(
        rows["plan_k"], **mn, views=sum(map(sum, rn)), per_request=[sum(x) for x in rn], credits=pj.credits(
            [n for x in rn for n in x]))
    # ---- the failed directions after the assembly
    r3 = [V[x] for x in reqs[0]["views"] if x not in hold]
    seen = np.unique(np.concatenate([x[x >= 0] for x in c.cells(c.A)]))
    c3, call = (np.unique(np.concatenate([x[x >= 0] for x in c.cells(v)])) for v in (r3, fus))
    dirs = []
    for f, x in zip(fl["views"], c.cells(c.F)):
        h = x[x >= 0]
        un = h[~np.isin(h, seen)]
        dirs.append(dict({k: f[k] for k in ("id", "why", "request", "arc_m", "unseen_by_accepted", "gain_now",
                                            "gain_after_run")},
                         redo=redo.get(f["id"]), dropped=dropped.get(f["id"]),
                         next_request_sees=round(float(np.isin(un, c3).mean()), 3) if len(un) else None,
                         plan_sees=round(float(np.isin(un, call).mean()), 3) if len(un) else None))
    # ---- export
    f0 = {"frames": ["photo"] + [f"his-{int(f['id']):03d}" for f in c.fr if int(f["id"])] + [b["id"] for b in c.acc] +
          [v["id"] for v in fus], "fusion_only": [f"his-{int(f['id']):03d}" for f in c.fr if int(f["id"])] +
          [b["id"] for b in c.acc], "max": t["fusion"].get("max"), "bought": [b["id"] for b in c.acc],
          "failed": [b["id"] for b in c.ref if b["why"] == "failed"], "probes": [v["id"] for v in pv],
          "holdout": hold0 + hold}
    for r in rows.values():
        r["fusion"] = 11 + len(c.acc)
    rows["plan_j rest"]["fusion"] += sum(len(q["views"]) for q in rest) - len(jhold)
    rows["plan_k"]["fusion"] = len(f0["frames"])
    rows["plan_k without its near-start views"]["fusion"] = len(f0["frames"]) - len(near)
    src_v = {}
    for q, (_, tree) in enumerate(t2_run.BOUGHT, 1):
        by = {v["id"]: v for v in json.loads(Path(tree).read_text(encoding="utf-8"))["views"]}
        src_v.update({b["id"]: by[b["id"]] for b in c.acc if b["request"] == q})
    nb = max((v.get("order") or 0) for v in t["views"])
    t2 = dict(t, fusion=f0, requests=[{"request": q, "bought": True, "views": [b["id"] for b in c.acc if b["request"] == q],
                                       "context": [], "probes": [], "holdout": []} for q in (1, 2)] + reqs)
    pid = {v["id"] for v in pv}
    t2["views"] = ([dict(src_v[b["id"]], order=nb + 1 + k, request=b["request"], bought=True)
                    for k, b in enumerate(c.acc)] +
                   [v for v in t["views"] if v["id"] not in pid] +
                   [dict(v, order=nb + 1 + len(c.acc) + k, probe=True, holdout=v["id"] in hold, skip_reason=None)
                    for k, v in enumerate(pv)])
    t2["w9"] = {"mean": mk["w9_mean"], "min": mk["w9_min"], "shares": mk["w9_shares"]}
    t2["w10_measure"] = {"known_coverage": mk["known"], "shell_coverage": mk["shell"], "objective": mk["objective"]}
    t2["viewer"] = dict(t["viewer"], export=dict(t["viewer"].get("export") or {}, fusion={"frames": len(f0["frames"])}))
    slim = {k: {a: b for a, b in r.items() if a != "w9_shares"} for k, r in rows.items()}
    rep = {"rows": slim, "plan_j_request_3": old3, "failed_directions": dirs, "next_request_arc_m": area,
           "bought": {k: v for k, v in c.rep.items() if k != "accepted"}}
    t2["plan_k"] = rep
    dump = lambda n, x: (out / n).write_text(json.dumps(x, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    dump("requests.json", reqs)
    dump("fusion.json", f0)
    dump("tree.json", t2)
    dump("rows.json", rep)
    table(out)


def table(out):
    out = Path(out)
    rep = json.loads((out / "rows.json").read_text(encoding="utf-8"))
    reqs = json.loads((out / "requests.json").read_text(encoding="utf-8"))
    f = lambda x, n=4: "-" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))
    L = ["| plan | new views [per request] | operations | probes / holdout | objective | W9 mean / min | W9 last | NMV >=2 "
         "| R9 own / with his | fusion frames | credits | refused frames in context |", "|" + "---|" * 12]
    for k, r in rep["rows"].items():
        L.append(f"| {k} | {r['views']} {r['per_request']} | {r['operations']} | {r['probes']} / {r['holdout']} | "
                 f"{f(r['objective'])} | {f(r['w9_mean'], 3)} / {f(r['w9_min'], 3)} | {f(r['w9_last'], 3)} | "
                 f"{f(r['nmv2'], 3)} | {f(r['r9_own'])} / {f(r['r9'])} {'pass' if r['r9_pass'] else 'fail'} | "
                 f"{r['fusion']} | {r['credits']} | {r['ctx_refused']} |")
    L.append("\nAll rows on the grid with the real depth of requests 1 and 2; fusion = photo + his 10 + the 48 accepted "
             "views + the row's views (holdouts out). plan_j rest = P_full's requests 3-5 unchanged. Credits = 50 + 10 "
             "(n - 1) per operation.")
    L += ["\n| operation | targets | context (for the rule) | best overlap min / median | two best in context | seen by nobody | "
          "rule misses | credits |", "|" + "---|" * 8]
    o = rep["plan_j_request_3"]
    L.append(f"| plan_j request 3, its context | {o['targets']} | {o['context']} (lost: {o['context_lost']}) | "
             f"{f(o['best_overlap_min'], 3)} / {f(o['best_overlap_median'], 3)} | {o['top2_in_context']} | "
             f"{len(o['new_territory'])} | {len(o['rule_misses'])}: {', '.join(o['rule_misses'])} | {pj.credits([o['targets']])} |")
    for o in o["same_targets_under_the_rule"]:
        L.append(f"| the same targets under the rule | {o['targets']} | {o['context']} ({o['context_for_rule']}) | "
                 f"{f(o['best_overlap_min'], 3)} / {f(o['best_overlap_median'], 3)} | {o['top2_in_context']} | "
                 f"{len(o['new_territory'])} | {len(o['rule_misses'])} | {pj.credits([o['targets']])} |")
    for q in reqs:
        for k, o in enumerate(q["operations"], 1):
            L.append(f"| request {q['request']} op {k}{' (provisional)' if q['provisional'] else ''} | {o['targets']} | "
                     f"{len(o['context'])} ({o['context_for_rule']}) | {f(o['best_overlap_min'], 3)} / "
                     f"{f(o['best_overlap_median'], 3)} | {o['top2_in_context']} | {len(o['new_territory'])}: {', '.join(o['new_territory'])} | "
                     f"{len(o['rule_misses'])} | {o['credits']} |")
    L.append(f"\nBest overlap = the share of the target its best context frame sees (gen_checks' overlap on the predicted "
             f"depth), min / median over the targets some accepted frame sees >= 0.10. Next request: his path "
             f"{rep['next_request_arc_m']} m = plan_j request 3's part.")
    L.append("\nThe first frames of a context (their number in brackets) are the ones the rule needs, the rest fill free slots. "
             "Operations of one request do not see each other; shared unseen space (share of the smaller one's) per "
             "pair: " + "; ".join(f"request {q['request']} {q['operations_shared_unknown']}" for q in reqs) + ".")
    L += ["\n| failed view | unseen by accepted | objective gain now | after plan | redone by (request 3) | request 3 / "
          "plan sees of the unseen | dropped |", "|" + "---|" * 7]
    for d in rep["failed_directions"]:
        r = d["redo"] or {}
        L.append(f"| {d['id']} ({d['why']}, request {d['request']}) | {d['unseen_by_accepted']} | {d['gain_now']} | "
                 f"{d['gain_after_run']} | {', '.join(r.get('views') or []) or '-'} | {d['next_request_sees']} / "
                 f"{d['plan_sees']} | {d['dropped'] or '-'} |")
    (out / "table.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    {"failed": failed, "build": build, "table": lambda o: table(o)}[sys.argv[1]](*sys.argv[2:])
