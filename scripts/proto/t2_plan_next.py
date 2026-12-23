"""Lane walk-plan N3 (docs/wip/walk-plan.md "## N3"): the next batch of «тест 2» as one command, for any list of bought batches.

  venv, under memguard, from the worktree root:
  ... t2_plan_next.py --out DIR [--max-views 27] [--state state.json]
  exit 0: DIR/{requests,fusion,tree,batch,prediction}.json, table.md (plan_l's files); exit 3: nothing worth buying, the reason
  is printed and nothing is written; anything else: an error.

The rules are plan_l's (``t2_plan_l.py``, ``walk_judges.py``): a direction is worth what it adds to the planner's objective
(>= min_gain_weight), a view needs an accepted frame that can judge it (else a pose up to 3 m / 45 deg / 30 deg away that has one),
judges stand in the contexts, 2 probes and a holdout next to the last batch. New: the pool is every direction of the walk plan
(plan_k's requests 3-5) that is not bought yet, the failed and the unchecked ones; the best worth goes first; a direction that
failed twice is dropped; at most 3 operations when that can be had.
"""
import argparse
import contextlib
import io
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")           # the threads below share the work instead
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_judges  # noqa: E402
import t2_plan_k as pk  # noqa: E402
import t2_plan_l as pl  # noqa: E402
import t2_state as ts  # noqa: E402

FAILS_MAX = 2                  # a direction that failed so often is dropped
NEXT_M, NEXT_DEG = 3.0, 20.0   # the same direction from a neighbouring place: as far as a pose is moved (``t2_plan_l.variants``),
#                                turned less than two poses that count as different (``t2_plan_l.screen``)
FEW_OPS = 3
WORKERS = 4
SCREEN_K = 2                   # directions looked at for a moved pose: so many times the free places, the most gain first
_c2w, _load = pk._c2w, pl._load


class Nothing(Exception):
    """No view brings more than the planner's threshold: exit 3."""


class Clock:
    def __init__(self):
        self.t0 = self.t = time.time()
        self.parts = {}

    def __call__(self, name):
        now = time.time()
        self.parts[name], self.t = round(now - self.t, 1), now
        print(f"  [{self.parts[name]:5.1f} s] {name}", flush=True)


# ------------------------------------------------------------------------------------------------ the pool
def _same_camera(a, b):
    from gigasplat.plan import walk_judges as wj
    return np.linalg.norm(a[:3, 3] - b[:3, 3]) <= 0.05 and wj.turn_deg(a[:3, :3], b[:3, :3]) <= 3.0


def fails_near(M, failed):
    """The failed views {id: c2w} that looked the way ``M`` does from its place or a neighbouring one."""
    from gigasplat.plan import walk_judges as wj
    return {x for x, F in failed.items() if np.linalg.norm(F[:3, 3] - M[:3, 3]) <= NEXT_M + 1e-3 and wj.turn_deg(F[:3, :3], M[:3, :3]) <= NEXT_DEG}


def directions(planned, bought):
    """What may still be bought. ``planned`` [(view, request of the walk plan)]; ``bought`` [(view, its state, request)] in the
    order of the batches; state: accepted, failed, unchecked, holdout. A view made for another one ("stands_for") or
    standing on its camera belongs to the same direction; failures at neighbouring places count too. -> ([(view at the direction's own pose, group)], {dropped: why})"""
    V, D = {v["id"]: v for v, _ in planned}, {}
    for v, _, _ in bought:
        V.setdefault(v["id"], v)
    of = {v["id"]: v.get("stands_for") for v, _, _ in bought}

    def root(x):
        seen = set()
        while of.get(x) and of[x] != x and of[x] in V and x not in seen:
            seen.add(x)
            x = of[x]
        return next((r for r in D if _same_camera(_c2w(V[r]), _c2w(V[x]))), x)
    for v, state, q in bought:
        r = root(v["id"])
        d = D.setdefault(r, dict(fails=set(), state=None, request=q, done=False))
        d.update(state=state, last=q, fails=d["fails"] | ({v["id"]} if state == "failed" else set()))
        d["done"] |= state in ("accepted", "holdout") and _same_camera(_c2w(v), _c2w(V[r]))
    n, out, drop = {v["id"]: q for v, q in planned}, [], {}
    bad = {v["id"]: _c2w(v) for v, state, _ in bought if state == "failed"}
    for v, q in planned:
        if v["id"] not in D and root(v["id"]) == v["id"]:
            f = fails_near(_c2w(v), bad)
            if len(f) >= FAILS_MAX:
                drop[v["id"]] = f"рядом туда же не прошли проверку {len(f)}: {', '.join(sorted(f))}"
            else:
                out.append((v, f"held {q}"))
    for r, d in D.items():
        if d["done"]:
            continue
        f = d["fails"] | fails_near(_c2w(V[r]), bad)
        if len(f) >= FAILS_MAX:
            drop[r] = f"направление не прошло проверку {len(f)} раза: {', '.join(sorted(f))}"
        else:
            out.append((V[r], {"failed": f"failed {d['last']}", "unchecked": "unchecked"}.get(d["state"], f"held {n.get(r, d['request'])}")))
    return out, drop


def pool(pairs):
    """``directions`` of the bought folders and plan_k's requests."""
    from gigasplat.plan import walk_bought as wb
    V = {v["id"]: v for v in _load(pl.PLAN_K / "tree.json")["views"] if v.get("c2w")}
    planned = [(V[x], r["request"]) for r in _load(pl.PLAN_K / "requests.json") if r["request"] >= 3 for x in r["views"]]
    bought = []
    for d, tree in pairs:
        T, ver = {v["id"]: v for v in _load(tree)["views"] if v.get("c2w")}, wb.read_verdict(d, compared=True)
        st = {x: s for s, xs in zip(("accepted", "failed", "holdout"), wb.verdict_parts(ver)) for x in xs}
        st.update({x: "unchecked" for x in wb.unchecked_views(ver)})
        bought += [(T[x["view"]], st[x["view"]], ts.request_of(d)[0]) for x in _load(Path(d) / "plan.json")["views"]]
    return directions(planned, bought)


# ------------------------------------------------------------------------------------------------ judges, fast
class Rig:
    """All accepted frames as one list of points: a planned view is filled (``walk_context.splat_frame``) and the frames none
    of whose points it meets are left out in one projection; the others are judged as ``walk_judges.judges`` does."""

    def __init__(self, frames):
        self.fr, self.n = list(frames), np.array([max(f.n, 1) for f in frames])
        self.P = np.array([f.p for f in frames]).reshape(-1, 3)
        self.c = self.P.mean(0)                                 # float32 around the middle of the frames: 1e-5 m
        self.X = np.ascontiguousarray((np.concatenate([f.X for f in frames]) - self.c).T.astype(np.float32))
        self.i = np.repeat(np.arange(len(self.fr)), [len(f.X) for f in frames])

    def near(self, p, r=None):
        """The points (3 x n) around a camera at ``p``, of the frames standing within ``r``."""
        o = (np.asarray(p) - self.c).astype(np.float32)[:, None]
        if r is None or (near := np.linalg.norm(self.P - p, axis=1) < r).all():
            return SimpleNamespace(n=self.n, X=self.X - o, i=self.i)
        k = np.flatnonzero(near[self.i])
        return SimpleNamespace(n=self.n, X=self.X[:, k] - o, i=self.i[k])

    @staticmethod
    def splat(s, R, fov, w, h):
        """-> (z-depth (h, w), inf where no point; per frame the share of its pixels that fall into the picture)"""
        f = (w / 2.0) / math.tan(math.radians(float(fov)) / 2.0)
        x, y, d = (np.asarray(R, np.float64) * [1, 1, -1]).T.astype(np.float32) @ s.X
        k = np.flatnonzero((d > 1e-6) & (np.abs(x) <= np.float32(w / 2.0 / f * 1.0001) * d) & (np.abs(y) <= np.float32(h / 2.0 / f * 1.0001) * d))
        d = d[k].astype(np.float64)
        u, v = np.floor(x[k] / d * f + w / 2.0), np.floor(-y[k] / d * f + h / 2.0)
        a = (u >= 0) & (v >= 0) & (u < w) & (v < h)
        share = np.bincount(s.i[k][a], minlength=len(s.n)) / s.n
        a &= d > 0.05
        z = np.full(h * w, np.inf)
        np.minimum.at(z, (v[a] * w + u[a]).astype(np.int64), d[a])
        return z.reshape(h, w), share


def _frame(fid, M, fov, z, sky):
    from gigasplat.plan import walk_context as wc
    got = np.isfinite(z)
    return wc.Frame(fid, M, fov, np.where(got, z, np.nan), ~got & ~sky)


def sky_mask(g, M, fov, w, h):
    """``walk_context.predicted_frame``'s sky: the pixels whose ray leaves the grid through its top within PRED_FAR_M."""
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import walk_context as wc
    f = (w / 2.0) / math.tan(math.radians(float(fov)) / 2.0)
    ys, xs = np.mgrid[0:h, 0:w]
    D = np.stack(((xs + 0.5 - w / 2.0) / f, -(ys + 0.5 - h / 2.0) / f, -np.ones((h, w))), -1).reshape(-1, 3)
    D = (D / np.linalg.norm(D, axis=1, keepdims=True)) @ M[:3, :3].T
    hit, t = g.march(np.repeat(M[None, :3, 3], len(D), 0), D, tmax=wc.PRED_FAR_M, maxit=tp.MARCH_MAXIT)
    top = g.origin[2] + g.shape[2] * g.vox
    return ((hit < 0) & (t < wc.PRED_FAR_M) & (M[2, 3] + D[:, 2] * t >= top - 1e-6)).reshape(h, w)


def judge(g, rig, v, unchecked=()):
    """(judges of the view as in options.json, the best one, checkable, the unchecked bought views it would settle)."""
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    M, fov, w, h = _c2w(v), v["fov_h_deg"], wc.PRED_W, int(round(wc.PRED_W * 9 / 16))
    sky = sky_mask(g, M, fov, w, h)
    z, share = rig.splat(rig.near(M[:3, 3]), M[:3, :3], fov, w, h)
    T, J = _frame(v["id"], M, fov, z, sky), []
    for f, s in zip(rig.fr, share):
        a = wc.overlap(T, f) if s >= 0.005 else 0.0
        turn = wj.turn_deg(T.R, f.R)
        judge = a >= 0.02 and turn <= wj.TURN_MAX_DEG
        J.append((f.id, round(min(a, wc.overlap(f, T)) if judge else 0.0, 4), round(turn, 1), round(a, 4)))
    J.sort(key=lambda r: -r[1])
    frees = []
    for u in unchecked:
        zu, s = Rig.splat(SimpleNamespace(X=(u.X - M[:3, 3]).T.astype(np.float32), i=np.zeros(len(u.X), int), n=np.array([max(u.n, 1)])), M[:3, :3], fov, w, h)
        if s[0] >= wj.CHECK_OVERLAP:
            o = round(wj.both_ways(_frame(v["id"], M, fov, np.minimum(z, zu), sky), u), 3)
            if o >= wj.CHECK_OVERLAP:
                frees.append([u.id, o])
    return [j for j in J if j[1] >= 0.02 or j[3] >= 0.05], wj.best_judge(J), wj.checkable(J), frees


def screen(g, frames, light, v, keep=12):
    """``t2_plan_l.screen`` of one wanted view: the poses near it that somebody can judge, ``keep`` of them. ``light``: every
    third pixel of the frames (the poses that stay are judged again on all of them)."""
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import walk_judges as wj
    fov, good, at, sky = v["fov_h_deg"], [], None, np.zeros((45, 80), bool)
    for M, y, b, d in pl.variants(g, v, frames):
        if at is None or not np.array_equal(at, M[:3, 3]):
            at, s = M[:3, 3].copy(), light.near(M[:3, 3], 30)
        if not s.X.shape[1]:
            continue
        z, share = light.splat(s, M[:3, :3], fov, 80, 45)
        k = np.flatnonzero(share >= wj.JUDGE_MIN)              # a frame it can see less of is no judge: overlap <= share
        if not len(k):
            continue
        T = _frame("t", M, fov, z, sky)
        J = [(light.fr[i].id, round(wj.both_ways(T, light.fr[i]), 4), round(wj.turn_deg(T.R, light.fr[i].R), 1)) for i in k]
        best = wj.best_judge(J)
        if best[1] >= wj.JUDGE_MIN:
            good.append((round(float(T.unknown.mean()), 2), -(d + abs((y - v["yaw_deg"] + 180) % 360 - 180) / 15 +
                                                               abs(b - v["pitch_deg"]) / 15), y, b, d, best, M))
    far = lambda x: x[5][2] > wj.TURN_PREFER_DEG
    a, b = sorted(good, key=lambda x: (far(x), -x[0], -x[1])), sorted(good, key=lambda x: (far(x), -x[1], -x[0]))
    out = []
    for x in (q for pair in zip(a, b) for q in pair):
        if len(out) < keep and all(np.linalg.norm(x[6][:3, 3] - q[6][:3, 3]) > 1 or wj.turn_deg(x[6][:3, :3], q[6][:3, :3]) > 20
                                   for q in out) and bool(tr.shares_ok(*pl.shares(g, x[6], fov))):
            out.append(x)
    return [dict(id=f"{v['id']}#{k}", c2w=np.round(x[6], 6).tolist(), fov_h_deg=fov, yaw_deg=round(x[2], 4), pitch_deg=x[3],
                 moved_m=round(x[4], 2), turned=[round((x[2] - v["yaw_deg"] + 180) % 360 - 180, 1), round(x[3] - v["pitch_deg"], 1)])
            for k, x in enumerate(out)]


# ------------------------------------------------------------------------------------------------ what views add
class Gains:
    """The planner's objective of the bought views (``t2_plan_l.Cover``) and what other views add, tested only on the targets the
    bought ones do not cover: the rest cannot change."""

    def __init__(self, w):
        self.C = pl.Cover(w)
        self.C.add(w.A)
        self.base = self.C.union([v["id"] for v in w.A])
        self.v0 = self.C.value(self.base)
        self.t, self.s = np.flatnonzero(~self.base[0]), np.flatnonzero(~self.base[1])
        self.W, self.ns = self.C.W[self.t], max(len(self.base[1]), 1)
        self.memo = (None, None)

    def masks(self, views, ex):
        """Per view (new targets, new shell directions)."""
        from gigasplat.plan import viewer_cover as vc
        C, sub = self.C, self.C.ins[self.t]
        L = [dict(x, w=vc.ATLAS_W, h=vc.ATLAS_H) for x in vc.view_list({"views": [dict(v, order=k + 1) for k, v in enumerate(views)]})]

        def some(a):
            ci, si = vc.cover_pairs(C.g, C.tg, L[a:a + 6], sub)
            return [(np.isin(sub, si[ci == k]), np.asarray(C.sh.covered([x]), bool)[self.s]) for k, x in enumerate(L[a:a + 6])]
        return [m for part in ex.map(some, range(0, len(L), 6)) for m in part]

    def fit(self, M):
        """``value(ids)``, ``gain(i, ids)`` over the views whose masks are ``M``."""
        def union(ids):
            ids = tuple(ids)
            if self.memo[0] != ids:
                a, b = np.zeros(len(self.t), bool), np.zeros(len(self.s), bool)
                for i in ids:
                    a, b = a | M[i][0], b | M[i][1]
                self.memo = (ids, (a, b))
            return self.memo[1]
        add = lambda a, b: 0.5 * (float(self.W[a].sum()) + float(b.sum()) / self.ns)
        return (lambda ids: self.v0 + add(*union(ids))), (lambda i, ids: add(M[i][0] & ~union(ids)[0], M[i][1] & ~union(ids)[1]))

    def full(self, M):
        """The masks over all targets, as options.npz holds them (``t2_plan_l.assemble``)."""
        T, S = np.zeros((len(M), len(self.base[0])), bool), np.zeros((len(M), len(self.base[1])), bool)
        for k, (a, b) in enumerate(M):
            T[k, self.t], S[k, self.s] = a, b
        return self.C.W, self.base, T, S


def probes(w, rig, last, ex):
    """``t2_plan_l.probe_pool`` next to the accepted views of the last batch (``last``: the numbers of its folders)."""
    import t2_plan_j as pj
    from gigasplat.plan import walk_context as wc
    t = _load(pl.PLAN_K / "tree.json")
    sent = {v["view"] for d, _ in w.bought for v in _load(Path(d) / "plan.json")["views"]}
    refs = [pk._as_view(b) for b in w.acc if b["request"] in last]
    if not refs:
        return []
    P = np.array([f.p for f in w.real] + [np.asarray(b["c2w"])[:3, 3] for b in w.ref])
    Pr, ri = np.array([_c2w(v)[:3, 3] for v in refs]), {v["id"] for v in refs}
    cands = [v for v in t["views"] if v.get("c2w") and not v.get("photo") and not v.get("bought") and v["id"] not in sent
             and "copy" not in str(v.get("skip_reason") or v.get("reason") or "")
             and np.linalg.norm(P - _c2w(v)[:3, 3], axis=1).min() >= 0.5
             and np.linalg.norm(Pr - _c2w(v)[:3, 3], axis=1).min() <= pj.PROBE_NEAR_M]

    def seam(v):                                             # ``t2_plan_k.seam_cands``
        M, h = _c2w(v), int(round(wc.PRED_W * 9 / 16))
        z, _ = rig.splat(rig.near(M[:3, 3]), M[:3, :3], v["fov_h_deg"], wc.PRED_W, h)
        med = float(np.median(z[np.isfinite(z)])) if np.isfinite(z).any() else 5.0
        if any(np.linalg.norm(f.p - M[:3, 3]) <= med / 3 and float(f.axis @ -M[:3, 2]) >= math.cos(math.radians(5.0)) for f in w.real):
            return False
        return max((j[1] for j in judge(w.grid, rig, v)[0] if j[0] in ri), default=0.0) >= pk.SEAM_MIN
    cd = [v for v, ok in zip(cands, ex.map(seam, cands)) if ok]
    return pj.pick_probes(w.grid, w.S, cd, pj.cast_cells(w.grid, w.S, refs), refs, set(), n=6) if cd else []


# ------------------------------------------------------------------------------------------------ the command
def evaluate(w, items, room, last, clock):
    """-> (directions as ``t2_plan_l.pick`` takes them, options with judges, their masks, the ``Gains``, {id: why not})"""
    from gigasplat.plan import walk_context as wc
    G, floor, why = Gains(w), w.S["min_gain_weight"], {}
    clock("targets and what the bought views cover")
    rig, light = Rig(w.real), Rig([wc.Frame(f.id, pl._mat(f), f.fov, f.depth[1::3, 1::3]) for f in w.real])
    un = pl._unchecked_frames(w)
    with ThreadPoolExecutor(WORKERS) as ex:
        V = [v for v, _ in items]
        rows = [dict(id=v["id"], group=grp, view=v, gain_now=round(G.fit([m])[1](0, ()), 5)) for (v, grp), m in zip(items, G.masks(V, ex))]
        clock(f"gain of {len(items)} directions")
        up = sorted((r for r in rows if r["gain_now"] >= floor), key=lambda r: -r["gain_now"])
        opts, blind = [], []
        for r, (J, best, ok, frees) in zip(up, ex.map(lambda r: judge(w.grid, rig, r["view"], un), up)):
            if ok and r["group"] == "unchecked":
                why[r["id"]] = "купленный кадр теперь есть с чем сверить: сверить заново, без покупки"
            elif ok:
                opts.append(dict(r["view"], item=r["id"], group=r["group"], moved_m=0.0, turned=[0, 0]))
            else:
                blind.append(r)
        for r in blind[SCREEN_K * room:]:
            why[r["id"]] = "партия полна: в следующий запрос"
        blind = blind[:SCREEN_K * room]
        clock(f"judges of {len(up)} directions above the threshold")
        for r, xs in zip(blind, ex.map(lambda r: screen(w.grid, w.real, light, r["view"]), blind)):
            opts += [dict(x, item=r["id"], group=r["group"]) for x in xs]
        clock(f"poses with a judge for {len(blind)} directions without one")
        opts += [dict(v, item=v["id"], group="probe", moved_m=0.0, turned=[0, 0], probe_share=u, probe_of=b)
                 for v, u, b in probes(w, rig, last, ex)]
        clock("probes")
        taken = [np.asarray(b["c2w"]) for b in w.acc] + [np.asarray(b["c2w"]) for b in w.ref if b["why"] == "holdout"]
        bad = {b["id"]: np.asarray(b["c2w"]) for b in w.ref if b["why"] == "failed"}
        opts = [o for o in opts if not any(_same_camera(_c2w(o), M) for M in taken) and len(fails_near(_c2w(o), bad)) < FAILS_MAX]
        good = []
        for o, (J, best, ok, frees) in zip(opts, ex.map(lambda o: judge(w.grid, rig, o, un), opts)):
            if ok:
                good.append(dict({k: o[k] for k in ("id", "item", "group", "c2w", "fov_h_deg", "yaw_deg", "pitch_deg", "moved_m", "turned",
                                                    "probe_share", "probe_of") if k in o}, judges=J, best=best, frees=frees,
                                 shares=[round(x, 3) for x in pl.shares(w.grid, _c2w(o), o["fov_h_deg"])]))
        clock(f"judges of {len(opts)} poses, {len(good)} stay")
        M = G.masks(good, ex)
    one = G.fit(M)[1]
    for k, (o, a) in enumerate(zip(good, pk.arc_of(w.path, np.array([_c2w(o)[:3, 3] for o in good]).reshape(-1, 3)) if good else [])):
        o.update(gain_now=round(one(k, ()), 5), arc_m=round(float(a), 1))
    clock("gain of the poses")
    return [{k: r[k] for k in ("id", "group", "gain_now")} for r in rows if r["id"] not in why], good, M, G, why


def world(s):
    """The state (``t2_state.load``) with the planner's settings, as ``t2_plan_l.World`` has them."""
    from gigasplat.plan import walk_plan as wp
    t = _load(pl.PLAN_K / "tree.json")
    s.ws = wp.walk_settings(s.fr, variant="drone")
    s.S, s.photo = t["settings"], next(v for v in t["views"] if v.get("order") == 1)
    s.nodes = [n for n in t["nodes"] if n["id"] == s.photo["node"]]
    s.A, s.path = [pk._as_view(b) for b in s.acc], np.asarray(s.ws["walks"][0], np.float64)
    return s


def choose(rows, good, gain, floor, room, why):
    """``t2_plan_l.pick`` over the whole pool -> (taken, why not); ``Nothing`` when no direction is worth a view."""
    top = max(rows, key=lambda r: r["gain_now"], default=None)
    if top is None:
        raise Nothing("no direction is left: all are bought, dropped or wait for a new check")
    if top["gain_now"] < floor:
        raise Nothing(f"the best of {len(rows)} directions ({top['id']}) adds {top['gain_now']:.4f}, the planner's threshold is {floor:g}")
    taken, no, _ = pl.pick(good, gain, rows, floor, room, greedy=True)
    if not taken:
        raise Nothing(f"{sum(r['gain_now'] >= floor for r in rows)} directions are above the threshold {floor:g}, but no accepted frame "
                      "could judge a view of any of them that still adds that much")
    return taken, dict(no, **why)


def plan_next(out, max_views=27, state=None, cache=ts.CACHE):
    out, clock = Path(out), Clock()
    if (out / "requests.json").exists():
        raise SystemExit(f"{out} holds a plan already: every cycle needs a folder of its own")
    pairs = ts.bought_now(state)
    items, dropped = pool(pairs)
    nprobe = min(pl.PROBES, max(int(max_views) - 1, 0) // 3)
    room = int(max_views) - nprobe
    req = [ts.request_of(d) for d, _ in pairs]
    number, last = max(q for q, _ in req) + 1, {k for k, q in enumerate(req, 1) if q == req[-1]}
    if not items:
        raise Nothing("no direction is left: all are bought or dropped")
    w = world(ts.load(pairs, cache=cache))
    clock(f"state of {len(pairs)} folders ({sum(w.hits)} from the cache)")
    rows, good, M, G, why = evaluate(w, items, room, last, clock)
    value, gain = G.fit(M)
    taken, why = choose(rows, good, gain, w.S["min_gain_weight"], room, why)
    clock("choice")
    extra = {"dropped_failed_twice": dropped, "recheck": [k for k, x in why.items() if "сверить заново" in x],
             "bought": [str(d) for d, _ in pairs]}
    q, J = pl.assemble(out, good, taken, dict(why, **dropped), value, G.full(M), pairs, number, lambda n: f"B{number}N{n}",
                       few=FEW_OPS, nprobe=nprobe, extra=extra)
    q["probes_of"] = req[-1][0]
    (out / "requests.json").write_text(json.dumps([q], indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    clock("operations and files")
    t2_judges.write_prediction(J, q, out)
    with contextlib.redirect_stdout(io.StringIO()):
        pl.table(out)
    clock("prediction and table")
    total = round(time.time() - clock.t0, 1)
    (out / "timing.json").write_text(json.dumps(dict(clock.parts, total=total), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"request {number}: {len(q['views'])} views, {len(q['operations'])} operations, {q['credits']} credits, {total:.0f} s -> {out}")
    return q


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-views", type=int, default=27)
    ap.add_argument("--state", help=f"the loop's state.json (default {ts.LOOP_STATE}, when it exists)")
    a = ap.parse_args(argv)
    try:
        plan_next(a.out, a.max_views, a.state)
    except Nothing as e:
        print(f"nothing worth buying: {e}")
        raise SystemExit(3)


if __name__ == "__main__":
    main()
