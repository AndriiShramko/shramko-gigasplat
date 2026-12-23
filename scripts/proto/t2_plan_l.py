"""Lane walk-plan N2 (docs/wip/walk-plan.md "## N2"): plan_l of «тест 2» = the unsent rest of request 3 (plan_k's operations 1
and 3), the failed directions the objective still needs and replacements for the views nobody compared, with contexts that hold
every accepted, checked frame that will judge a target (``gigasplat/plan/walk_judges.py``). It goes out as request 3
again, a batch of its own (the runner's folder work/pilot/t2_p3_l); plan_k's operation 2 stays bought.

  venv, under memguard, from the worktree root; OUT = work/t2/n2 (stages), PLAN = work/t2/plan_l:
  ... t2_plan_l.py gains OUT            -> OUT/gains.json, cover.npz: what every wanted direction is worth, who judges it
  ... t2_plan_l.py moves OUT [i/n]      -> OUT/moves_<i>.json: moved / turned poses for the ones nobody can judge
  ... t2_plan_l.py build OUT PLAN       -> PLAN/{requests,fusion,tree}.json, batch.json (seconds; no grid)
  ... t2_plan_l.py measure PLAN         -> PLAN/rows.json: objective, W9, NMV, R9 (three times a minute)
  ... t2_judges.py backtest OUT | predict OUT PLAN;  t2_plan_l.py table PLAN;  system python: t2_plan_l.py pics PLAN
"""
import json
import math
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

PLAN_K = t2_run.OUT / "plan_k"
REQUEST = 3               # the rest of request 3; the runner keeps it apart as the batch "l" (work/pilot/t2_p3_l)
VIEWS_MAX = 28            # with the probes
PROBES = 3                # one of them the holdout
FAR_JUDGE = 0.6           # an option whose only judge is turned > TURN_PREFER_DEG is worth this much of the same one
SETTLE = 0.5              # a bought unchecked view an option would settle counts half its own gain (it may fail its check)
_load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
_c2w = pk._c2w


def pose(p, yaw, pitch):
    """c2w (OpenGL axes, planner frame) of a level camera at ``p``."""
    a, b = math.radians(yaw), math.radians(pitch)
    f = np.array([math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)])
    r = np.array([math.sin(a), -math.cos(a), 0.0])
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, np.cross(r, f), -f, p
    return M


class World:
    """Everything bought and checked so far, in the grid; the real frames; the planner's measures."""

    def __init__(self, bought=None, frames=True):
        from gigasplat.plan import walk_plan as wp
        self.bought = bought or t2_run.BOUGHT_ALL
        self.grid, self.his, _, self.fr = t2_run.load()
        self.acc, self.ref, self.rep = t2_run.load_bought_n(self.grid, self.his, bought=self.bought, now=True)
        self.ws = wp.walk_settings(self.fr, variant="drone")
        t = _load(PLAN_K / "tree.json")
        self.S, self.photo = t["settings"], next(v for v in t["views"] if v.get("order") == 1)
        self.nodes = [n for n in t["nodes"] if n["id"] == self.photo["node"]]
        self.A = [pk._as_view(b) for b in self.acc]
        self.real, self.src = pk.load_frames(SimpleNamespace(fr=self.fr, acc=self.acc), self.bought) if frames else ([], [])
        self.path = np.asarray(self.ws["walks"][0], np.float64)

    def arc(self, views):
        return pk.arc_of(self.path, np.array([_c2w(v)[:3, 3] for v in views]).reshape(-1, 3))


class Cover:
    """``walk_plan.w10_measure``'s objective of any set of views, one view at a time: per view the corridor targets and
    the shell directions it covers; a set covers their union."""

    def __init__(self, w):
        from gigasplat.plan import viewer_cover as vc
        from gigasplat.plan import walk_plan as wp
        g, known, lines = w.grid, w.grid.known_occ, [np.asarray(x) for x in w.ws["walks"]]
        trunk = np.asarray(w.nodes[0]["position"], np.float64)
        Z, _ = vc.viewer_zone(g, trunk)
        vps, tier = vc.zone_viewpoints(g, Z, tiers_up=vc.EVAL_TIERS, cam_height=vc.EYE_M)
        tg = vc.Targets(g, vps, tier, chunk=48, workers=4)
        tg.need = tg.need * vc.NEED_FACTOR
        dk = wp.seg_dist(tg.pos, lines, horizontal=True)
        ins = np.flatnonzero(known[tg.voxel] & (dk <= wp.CORRIDOR_M))
        if len(ins) > 100_000:
            ins = np.sort(np.random.default_rng(0).choice(ins, 100_000, replace=False))
        self.g, self.tg, self.ins, self.W = g, tg, ins, tg.weight[ins] / tg.weight[ins].sum()
        self.sh, self.M = wp.Shell(g, known, lines), {}
        self.add([dict(w.photo, id="photo")])

    def add(self, views):
        from gigasplat.plan import viewer_cover as vc
        new = [v for v in views if v["id"] not in self.M]
        if not new:
            return self
        L = [dict(x, w=vc.ATLAS_W, h=vc.ATLAS_H) for x in vc.view_list({"views": [dict(v, order=k + 1) for k, v in enumerate(new)]})]
        ci, si = vc.cover_pairs(self.g, self.tg, L, self.ins)
        for k, (v, x) in enumerate(zip(new, L)):
            self.M[v["id"]] = (np.isin(self.ins, si[ci == k]), np.asarray(self.sh.covered([x]), bool))
        return self

    def union(self, ids):
        a, b = self.M["photo"]
        for i in ids:
            a, b = a | self.M[i][0], b | self.M[i][1]
        return a, b

    def value(self, u):
        return 0.5 * (float(self.W[u[0]].sum()) + (float(u[1].mean()) if len(u[1]) else 0.0))

    def gain(self, i, u):
        """What view ``i`` adds to the objective of the union ``u``."""
        return self.value((u[0] | self.M[i][0], u[1] | self.M[i][1])) - self.value(u)


def shares(g, M, fov):
    """The planner's view test on a path scene (S20 Z4 / Z5, W10: a ray counts as sky only through the grid's top)."""
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import tree_requirements as tr
    d = tp._base_rays(float(fov), tp.RAYS_W, tp.RAYS_H) @ _rub(M).T
    o = np.repeat(M[None, :3, 3], len(d), 0)
    hit, t = g.march(o, d, tmax=tr.SHARE_TMAX, maxit=tp.MARCH_MAXIT)
    top = g.origin[2] + g.shape[2] * g.vox
    h = (hit >= 0) | (o[:, 2] + d[:, 2] * t < top - 1e-6)
    seen = (hit >= 0) & g.known_occ[np.maximum(hit, 0)]
    sky = tr.ray_shares(h, t, d[:, 2])[0]
    _, near, med = tr.ray_shares(seen, t, d[:, 2])
    return float(sky[0]), float(near[0]), float(med[0])


def _rub(M):
    return np.asarray(M, np.float64)[:3, :3]


def _mat(f):
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = f.R, f.p
    return M


def wanted(w):
    """The directions asked for: [(view with c2w, group)]: the 10 held views, the failed ones, the unchecked ones."""
    k = next(r for r in _load(PLAN_K / "requests.json") if r["request"] == 3)
    done = {v["view"] for v in _load(t2_run.P3_O2 / "plan.json")["views"]}
    V = {}
    for _, tree in w.bought:
        V.update({v["id"]: v for v in _load(tree)["views"] if v.get("c2w") and v["id"] not in V})
    out = [(V[x], "held") for x in k["views"] if x not in done]
    out += [(V[b["id"]], f"failed {b['request']}") for b in w.ref if b["why"] == "failed"]
    return out + [(V[x], "unchecked") for x in w.rep["unchecked"]]


def gains(out):
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    t0 = time.time()
    w = World()
    C = Cover(w)
    W = wanted(w)
    C.add(w.A).add([v for v, _ in W])
    u = C.union([v["id"] for v in w.A])
    base = C.value(u)
    print(f"{len(w.A)} accepted and checked, objective {base:.4f}, targets {len(C.ins)}, shell {len(C.sh)}, {time.time() - t0:.0f} s",
          flush=True)
    rows = []
    for v, grp in W:
        T = wc.splat_frame(wc.predicted_frame(w.grid, w.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"]), w.real)
        J = wj.judges(T, w.real)
        rows.append(dict(id=v["id"], group=grp, arc_m=round(float(w.arc([v])[0]), 1), yaw=v.get("yaw_deg"), pitch=v.get("pitch_deg"),
                         gain_now=round(C.gain(v["id"], u), 5), shares=[round(x, 3) for x in shares(w.grid, _c2w(v), v["fov_h_deg"])],
                         near=[f.id for f in w.real if np.linalg.norm(f.p - T.p) < 0.5],
                         judges=[j for j in J if j[1] >= 0.10], best=wj.best_judge(J)))
        r = rows[-1]
        print(f"{r['id']:14s} {grp:10s} arc {r['arc_m']:5.1f} gain {r['gain_now']:.4f} judges {sum(j[1] >= wj.CTX_LIMIT for j in J):2d} "
              f"best {r['best'][0]} {r['best'][1]:.3f} at {r['best'][2]:.0f} deg; sky near med {r['shares']}", flush=True)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "gains.json").write_text(json.dumps({"objective": base, "accepted": [v["id"] for v in w.A], "rows": rows}, indent=1),
                                          encoding="utf-8")
    print(f"{time.time() - t0:.0f} s")


# ---------------------------------------------------------------------------------------- moved and turned poses
def variants(g, v, frames):
    """Poses near a wanted view (the camera up to 3 m aside at its height, up to 45 deg of yaw and 30 of pitch) where a
    camera may stand: not in anything, the planner's clearance, >= HIS_MIN_M from every frame that may be its context
    (Atlas 422). -> [(c2w, yaw, pitch, metres moved)]"""
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import walk_plan as wp
    M, yaw, pitch = _c2w(v), float(v["yaw_deg"]), float(v["pitch_deg"])
    P = np.array([M[:3, 3]] + [M[:3, 3] + np.array([r * math.cos(a), r * math.sin(a), 0.0]) for r in (1.5, 3.0)
                               for a in np.arange(8) * math.pi / 4])
    F = np.array([f.p for f in frames])
    ok = ~g.occupied(P) & (g.clearance(P) >= min(tp.NODE_CLEAR_MIN, float(g.clearance(P[:1])[0])) - 1e-6)
    ok &= np.linalg.norm(P[:, None] - F[None], axis=2).min(1) >= wp.HIS_MIN_M
    out = []
    for p in P[ok]:
        for dy in (0, -15, 15, -30, 30, -45, 45):
            for dp in (0, -15, 15, -30, 30):
                b = pitch + dp
                if abs(b) <= max(50, abs(pitch) - 30):
                    y = (yaw + dy) % 360
                    out.append((pose(p, y, b), y, b, float(np.linalg.norm(p - M[:3, 3]))))
    return out


def screen(out, part="1/1", keep=12):
    """Per wanted view that nobody can judge: its variants with a predicted judge (>= JUDGE_MIN both ways), the
    ``keep`` with the most unseen picture and with the least change, in turn; those with a judge turned <= TURN_PREFER_DEG
    before the others."""
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    i, n = map(int, part.split("/"))
    G = _load(Path(out) / "gains.json")["rows"]
    w = World()
    V = {v["id"]: v for v, _ in wanted(w)}
    todo = [r for r in G if r["gain_now"] >= w.S["min_gain_weight"] and not wj.checkable(r["judges"])][i - 1::n]
    light = [wc.Frame(f.id, _mat(f), f.fov, f.depth[::2, ::2]) for f in w.real]      # a quarter of the points
    res = {}
    for r in todo:
        t0, v, good = time.time(), V[r["id"]], []
        cand = variants(w.grid, v, w.real)
        for M, y, b, d in cand:
            near = [f for f in light if np.linalg.norm(f.p - M[:3, 3]) < 30]
            blank = np.full((45, 80), np.nan)
            T = wc.splat_frame(wc.Frame("t", M, v["fov_h_deg"], blank, np.ones(blank.shape, bool)), near)
            best = wj.best_judge(wj.judges(T, near))
            if best is not None and best[1] >= wj.JUDGE_MIN:
                good.append((round(float(T.unknown.mean()), 2), -(d + abs((y - v["yaw_deg"] + 180) % 360 - 180) / 15 +
                                                                   abs(b - v["pitch_deg"]) / 15), y, b, d, best, M))
        far = lambda x: x[5][2] > wj.TURN_PREFER_DEG
        a, b = sorted(good, key=lambda x: (far(x), -x[0], -x[1])), sorted(good, key=lambda x: (far(x), -x[1], -x[0]))
        pick = []
        for x in (q for pair in zip(a, b) for q in pair):     # most unseen and least change in turn; no near doubles
            if len(pick) < keep and all(np.linalg.norm(x[6][:3, 3] - q[6][:3, 3]) > 1 or wj.turn_deg(x[6][:3, :3], q[6][:3, :3]) > 20
                                        for q in pick) and bool(tr.shares_ok(*shares(w.grid, x[6], v["fov_h_deg"]))):
                pick.append(x)
        res[r["id"]] = [dict(yaw=x[2], pitch=x[3], moved_m=round(x[4], 2), unseen=x[0], judge=x[5][0], both=x[5][1], turn=x[5][2],
                             c2w=np.round(x[6], 6).tolist()) for x in pick]
        print(f"{r['id']:14s} {len(cand)} poses, {len(good)} with a judge, kept {len(pick)}, {time.time() - t0:.0f} s; "
              f"{[(round(p['yaw']), p['pitch'], p['moved_m'], p['unseen'], p['both'], p['turn']) for p in res[r['id']][:3]]}", flush=True)
    (Path(out) / f"screen_{i}.json").write_text(json.dumps(res), encoding="utf-8")


def probe_pool(w):
    """Probe candidates: plan_k's views that were never sent (its requests 4-5, the planner's pruned ones) and K11-Y180P0 (held,
    nothing new left to see), >= HIS_MIN_M from every bought camera and next to request 3's checked frames
    (``t2_plan_k.seam_cands``). -> [(view, share on request 3's cells, best frame)] (``t2_plan_j.pick_probes``)."""
    import t2_plan_j as pj
    t = _load(PLAN_K / "tree.json")
    sent = {v["view"] for d, _ in w.bought for v in _load(Path(d) / "plan.json")["views"]}
    P = np.array([f.p for f in w.real] + [np.asarray(b["c2w"])[:3, 3] for b in w.ref])
    cands = [v for v in t["views"] if v.get("c2w") and not v.get("photo") and not v.get("bought") and v["id"] not in sent
             and "copy" not in str(v.get("skip_reason") or v.get("reason") or "")
             and np.linalg.norm(P - _c2w(v)[:3, 3], axis=1).min() >= 0.5]
    refs = [pk._as_view(b) for b in w.acc if b["request"] == 3]
    rf = [f for f in w.real if f.id in {v["id"] for v in refs}]
    cd = pk.seam_cands(w, cands, refs, rf, w.real, w.real)
    return pj.pick_probes(w.grid, w.S, cd, pj.cast_cells(w.grid, w.S, refs), refs, set(), n=6), len(cands), len(cd)


def moves(out):
    """Every option of every wanted view judged again on the full raster and measured: OUT/options.json, options.npz (what
    each option covers), the unchecked bought views it would make comparable (``frees``), and the probe candidates."""
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    t0, out = time.time(), Path(out)
    G = _load(out / "gains.json")["rows"]
    w = World()
    scr = {}
    for f in sorted(out.glob("screen_*.json")):
        scr.update(_load(f))
    un = _unchecked_frames(w)
    opts = []
    for (v, grp), r in zip(wanted(w), G):
        if r["gain_now"] < w.S["min_gain_weight"]:
            continue
        ok = wj.checkable(r["judges"])
        opts += [dict(v, item=v["id"], group=grp, moved_m=0.0, turned=[0, 0])] if ok and grp != "unchecked" else [
            dict(id=f"{v['id']}#{k}", item=v["id"], group=grp, c2w=x["c2w"], fov_h_deg=v["fov_h_deg"], yaw_deg=round(x["yaw"], 4),
                 pitch_deg=x["pitch"], moved_m=x["moved_m"], turned=[round((x["yaw"] - v["yaw_deg"] + 180) % 360 - 180, 1),
                                                                   round(x["pitch"] - v["pitch_deg"], 1)])
            for k, x in enumerate(scr.get(v["id"], []))]
    pr, n1, n2 = probe_pool(w)
    print(f"{len(opts)} options; probes: {n1} candidates, {n2} with a seam, picked {[(v['id'], u, b) for v, u, b in pr]}, "
          f"{time.time() - t0:.0f} s", flush=True)
    opts += [dict(v, item=v["id"], group="probe", moved_m=0.0, turned=[0, 0], probe_share=u, probe_of=b) for v, u, b in pr]
    good = []
    for v in opts:
        T = wc.splat_frame(wc.predicted_frame(w.grid, w.grid.known_occ, v["id"], _c2w(v), v["fov_h_deg"]), w.real)
        J = wj.judges(T, w.real)
        v["judges"], v["best"] = [j for j in J if j[1] >= 0.02 or j[3] >= 0.05], wj.best_judge(J)
        if not wj.checkable(J):
            continue
        v["frees"] = [[u.id, round(wj.both_ways(wc.splat_frame(T, w.real + [u]), u), 3)] for u in un]
        v["frees"] = [x for x in v["frees"] if x[1] >= wj.CHECK_OVERLAP]
        v["shares"] = [round(x, 3) for x in shares(w.grid, _c2w(v), v["fov_h_deg"])]
        good.append(v)
    print(f"{len(good)} of {len(opts)} options keep a judge on the full raster, {time.time() - t0:.0f} s", flush=True)
    C = Cover(w)
    C.add(w.A)
    print(f"cover of the bought views, {time.time() - t0:.0f} s", flush=True)
    C.add(good)
    u = C.union([v["id"] for v in w.A])
    keep = ("id", "item", "group", "c2w", "fov_h_deg", "yaw_deg", "pitch_deg", "moved_m", "turned", "judges", "best", "frees", "shares",
            "probe_share", "probe_of", "node", "dir")
    rows = [dict({k: v[k] for k in keep if k in v}, gain_now=round(C.gain(v["id"], u), 5), arc_m=round(float(a), 1))
            for v, a in zip(good, w.arc(good))]
    np.savez_compressed(out / "options.npz", W=C.W, base_t=np.packbits(u[0]), base_s=np.packbits(u[1]), n=[len(u[0]), len(u[1])],
                        t=np.packbits(np.array([C.M[v["id"]][0] for v in good]), 1),
                        s=np.packbits(np.array([C.M[v["id"]][1] for v in good]), 1))
    (out / "options.json").write_text(json.dumps(rows), encoding="utf-8")
    for r in rows:
        print(f"{r['id']:17s} {r['group']:10s} gain {r['gain_now']:.4f} moved {r['moved_m']:.1f} m, turned {r['turned']} best {r['best'][:3]} "
              f"frees {[x[0] for x in r['frees']]}")
    print(f"{time.time() - t0:.0f} s")


def _unchecked_frames(w):
    """The bought views nobody compared, with their real depth (only to see which of them a new view would settle)."""
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_context as wc
    out = []
    for d, tree in w.bought:
        a, _ = wb.accepted_views(d, _load(tree)["views"])
        load = wb.file_loader(Path(d) / "real")
        out += [wc.real_frame(x["id"], x["c2w"], x["fov"], *load(x)) for x in a if x["id"] in w.rep["unchecked"]]
    return out


# --------------------------------------------------------------------------------------------------- the batch
def frame_poses(bought=None):
    """{id: c2w} of his frames and of our accepted, checked ones (no grid needed)."""
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_plan as wp
    his = _load(t2_run.T2 / "tree_his.json")
    fr = wp.load_atlas_walk(t2_run.T2 / "cameras.json", his["frame_fix"])
    out = {"photo" if int(f["id"]) == 0 else f"his-{int(f['id']):03d}": np.asarray(f["c2w"], np.float64) for f in fr}
    for d, tree in bought or t2_run.BOUGHT_ALL:
        a, _ = wb.accepted_views(d, _load(tree)["views"], compared=True)
        out.update({x["id"]: np.asarray(x["c2w"], np.float64) for x in a})
    return out


def pick(rows, gain, G, floor, room, greedy=False):
    """The batch: per wanted direction its best option on top of what is already taken: the held views, the failed
    directions, then replacements of unchecked views while there is room. Worth = the gain of the objective + SETTLE x the
    gain of every unchecked bought view the option would settle, x FAR_JUDGE when its only judge is turned far.
    ``gain(i, taken)``. ``greedy`` (N3, a pool larger than a batch): no group goes first, the best worth of all is taken until
    the batch is full. -> (rows taken [(index, gain at that moment)], {item: why not})"""
    from gigasplat.plan import walk_judges as wj
    own = {g["id"]: g["gain_now"] for g in G}
    items, why, taken, settled = {}, {}, [], set()
    for i, x in enumerate(rows):
        if x["group"] != "probe":
            items.setdefault(x["item"], []).append(i)
    for g in G:
        if g["gain_now"] < floor:
            why[g["id"]] = f"прирост {g['gain_now']:.4f} ниже порога планировщика {floor:g}"
        elif g["id"] not in items:
            why[g["id"]] = "рядом нет позы, которую мог бы проверить принятый кадр"

    def worth(i):
        x, g = rows[i], gain(i, [k for k, _ in taken])
        w = g + SETTLE * sum(own.get(u, 0.0) for u, o in x["frees"] if o >= wj.JUDGE_MIN and u not in settled)
        return w * (1.0 if x["best"][2] <= wj.TURN_PREFER_DEG else FAR_JUDGE), g

    def take(k):
        (w, g), i = max((worth(i), i) for i in items[k])
        if g < floor:
            why[k] = f"остальные кадры партии уже видят это место (прирост {g:.4f})"
            return
        taken.append((i, g))
        settled.update(u for u, o in rows[i]["frees"] if o >= wj.JUDGE_MIN)

    todo = lambda *grp: [g["id"] for g in G if g["id"] in items and g["group"].split()[0] in grp]
    if not greedy:
        for k in todo("held") + sorted(todo("failed"), key=lambda k: -own[k]):
            take(k)
    left = todo("held", "failed", "unchecked") if greedy else todo("unchecked")
    while left and len(taken) < room:
        left = [k for k in left if k not in settled]
        if not left:
            break
        k = max(left, key=lambda k: max(worth(i)[0] for i in items[k]))
        left.remove(k)
        take(k)
    for k in left:
        why[k] = "партия полна: в следующий запрос"
    for k in todo("unchecked"):
        if k in settled and k not in {rows[i]["item"] for i, _ in taken}:
            why[k] = "сам купленный кадр получит полную пару с кадром партии"
    return taken, why, settled


def build(out, plan):
    out = Path(out)
    G, rows, z = _load(out / "gains.json")["rows"], _load(out / "options.json"), np.load(out / "options.npz")
    tk = _load(PLAN_K / "tree.json")
    nt, ns = map(int, z["n"])
    W, B = z["W"], (np.unpackbits(z["base_t"], count=nt).astype(bool), np.unpackbits(z["base_s"], count=ns).astype(bool))
    T, S = np.unpackbits(z["t"], 1, count=nt).astype(bool), np.unpackbits(z["s"], 1, count=ns).astype(bool)

    def value(ids):
        a, b = B
        for i in ids:
            a, b = a | T[i], b | S[i]
        return 0.5 * (float(W[a].sum()) + float(b.mean()))
    gain = lambda i, ids: value(list(ids) + [i]) - value(ids)
    taken, why, _ = pick(rows, gain, G, tk["settings"]["min_gain_weight"], VIEWS_MAX - PROBES)
    assemble(plan, rows, taken, why, value, (W, B, T, S), t2_run.BOUGHT_ALL, REQUEST, lambda n: f"L{n}",
             "plan_k request 3, operations 1 and 3 (never sent)")


def assemble(plan, rows, taken, why, value, cover, bought, request, station, supersedes="", few=0, nprobe=PROBES, extra=None):
    """The files of a batch: ``rows`` (options with their judges), ``taken`` [(row, gain in turn)], ``cover`` (weights, base
    masks, target and shell masks per row), ``bought`` [(folder, tree.json)] in order, ``station(n)`` the name of the n-th
    station. ``few`` (N3): at most so many operations when it can be had. -> (request, {view: judges})"""
    from gigasplat.plan import walk_bought as wb
    from gigasplat.plan import walk_judges as wj
    from gigasplat.plan import walk_plan as wp
    plan, (W, B, T, S), tk = Path(plan), cover, _load(PLAN_K / "tree.json")
    at = lambda i: _c2w(rows[i])
    same = lambda a, b: np.linalg.norm(a[:3, 3] - b[:3, 3]) < 1.0 and wj.turn_deg(a[:3, :3], b[:3, :3]) < 20
    probes = [i for i, x in enumerate(rows) if x["group"] == "probe" and not any(same(at(i), at(k)) for k, _ in taken)][:nprobe]
    use = [i for i, _ in taken] + probes
    hold = min(probes, key=lambda i: rows[i]["gain_now"], default=None)      # it stays out of the fusion: the one the world misses least
    # ---- names: L<station along his path>-Y<yaw>P<pitch>
    use.sort(key=lambda i: rows[i]["arc_m"])
    st, names = [], {}
    for i in use:
        n = next((k for k, p in enumerate(st, 1) if np.linalg.norm(p - at(i)[:3, 3]) < 0.3), None)
        if n is None:
            st.append(at(i)[:3, 3])
            n = len(st)
        names[i] = f"{station(n)}-Y{round(rows[i]['yaw_deg']) % 360}P{round(rows[i]['pitch_deg'])}"
    if len(set(names.values())) != len(use):
        raise SystemExit("two views of the batch have one name")
    held_out = [] if hold is None else [names[hold]]
    # ---- operations: every judge of every target in its context
    poses = frame_poses(bought)
    his = [k for k in poses if k.startswith("his-")]
    blocked = {names[i]: [k for k, M in poses.items() if np.linalg.norm(M[:3, 3] - at(i)[:3, 3]) < wp.HIS_MIN_M] for i in use}
    JD = {names[i]: [tuple(j) for j in rows[i]["judges"]] for i in use}
    needs, over = {}, {}
    for t, J in JD.items():
        needs[t], x = wj.need(J, his, blocked[t])
        if x:
            over[t] = x
    new = {names[i]: (T[i] & ~B[0], S[i] & ~B[1]) for i in use}
    links = {(a, b): 0.5 * (float(W[new[a][0] & new[b][0]].sum()) + float((new[a][1] & new[b][1]).mean()))
             for k, a in enumerate(new) for b in list(new)[k + 1:]}
    links = {k: x for k, x in links.items() if x > 0}
    parts, limit = wj.pack_few(JD, his, blocked, links, few) if few else (wj.pack(needs, blocked, links), wj.CTX_LIMIT)
    by, g_at = {names[i]: rows[i] for i in use}, {names[i]: g for i, g in taken}
    pid = [names[i] for i in probes]
    ops = []
    for p in parts:
        ctx, n, left = wj.context(p, JD, blocked, his)
        ops.append({"views": p, "context": ctx, "context_for_rule": n, "credits": wb.rate_card_credits(len(p)),
                    "judges_left_out": left, "judges": {t: [list(j[:3]) for j in JD[t] if j[1] >= wj.CTX_LIMIT] for t in p}})
    views = [x for o in ops for x in o["views"]]
    req = {"request": request, "gens": [request], "views": views, "check_gate": False, "chain": [], "goal_ring": False,
           "context": list(dict.fromkeys(x for o in ops for x in o["context"])), "context_rule": "judges", "probes": pid,
           "probe_mode": "extra", "probe_share": {names[i]: rows[i]["probe_share"] for i in probes}, "holdout": held_out,
           "provisional": False, "context_unbought": [], "operations": ops, "credits": sum(o["credits"] for o in ops),
           "order": sorted(range(1, len(ops) + 1), key=lambda k: (-len(ops[k - 1]["views"]), k)),
           "supersedes": supersedes}
    if few:
        req["context_must"] = limit                       # judges from here are sure of a slot; "best": the best one of each target
    # ---- files
    plan.mkdir(parents=True, exist_ok=True)
    acc = [k for k in poses if k != "photo" and not k.startswith("his-")]
    V = {}
    for q, (_, tree) in enumerate(bought, 1):
        V.update({v["id"]: dict(v, request=q) for v in _load(tree)["views"] if v["id"] in acc and v["id"] not in V})
    photo = next(v for v in tk["views"] if v.get("order") == 1)
    vs = [photo] + [dict(V[x], order=2 + k, bought=True) for k, x in enumerate(acc)]
    for k, x in enumerate(views):
        v = by[x]
        vs.append({"id": x, "node": x.split("-")[0], "dir": x.split("-")[1], "order": len(vs) + 1, "c2w": v["c2w"], "fov_h_deg": v["fov_h_deg"],
                   "w": 480, "h": 270, "yaw_deg": v["yaw_deg"] % 360, "pitch_deg": v["pitch_deg"], "gen": request, "request": request,
                   "depth_median_m": v["shares"][2], "sky_share": v["shares"][0], "near_share": v["shares"][1], "arc_m": v["arc_m"],
                   "probe": x in pid, "holdout": x in held_out, "stands_for": v["item"], "group": v["group"], "skipped": False,
                   "skip_reason": None})
    nodes = [n for n in tk["nodes"] if n["id"] == photo["node"]]
    nodes += [{"id": station(k), "position": p.tolist()} for k, p in enumerate(st, 1)]
    bad, unc = [], []
    for d, _ in bought:
        v = wb.read_verdict(d, compared=True)
        a, b, h = wb.verdict_parts(v)
        bad, unc = bad + [(x, "failed") for x in b] + [(x, "holdout") for x in h], unc + wb.unchecked_views(v)
    fus = {"frames": ["photo"] + his + acc + [x for x in views if x not in held_out], "fusion_only": his + acc, "max": tk["fusion"].get("max"),
           "bought": acc, "failed": [x for x, y in bad if y == "failed"], "unchecked": unc, "probes": pid,
           "holdout": [x for x, y in bad if y == "holdout"] + held_out}
    tree = dict({k: v for k, v in tk.items() if k not in ("plan_k", "w9", "w10_measure")}, views=vs, nodes=nodes, fusion=fus, requests=[
        {"request": q, "bought": True, "views": [x for x in acc if V[x]["request"] == q], "context": [], "probes": [], "holdout": []}
        for q in range(1, len(bought) + 1)] + [req])
    # the runner sells a camera twice only when the plan says so: a target on the camera of a failed or unchecked view
    old = {v["id"]: v for _, tree in bought for v in _load(tree)["views"] if v["id"] in fus["failed"] + unc}
    req["rebuy"] = [names[i] for i in use for v in old.values()
                    if np.linalg.norm(_c2w(v)[:3, 3] - at(i)[:3, 3]) <= 0.05 and wj.turn_deg(_c2w(v)[:3, :3], at(i)[:3, :3]) <= 3.0]
    vb = value([])
    ids = [i for i, _ in taken] + [i for i in probes if i != hold]
    batch = {"objective_bought": round(vb, 4), "objective_with_batch": round(value(ids), 4), "left_out": why, "settles": {}, "over": over, "unchecked": len(unc), **(extra or {}), "views": {
        x: {"stands_for": by[x]["item"], "group": by[x]["group"], "moved_m": by[x]["moved_m"], "turned": by[x]["turned"], "arc_m": by[x]["arc_m"],
            "gain_now": by[x]["gain_now"], "gain_in_turn": round(g_at[x], 5) if x in g_at else None,
            "best_judge": by[x]["best"], "judges": len(needs[x]), "operation": next(k for k, o in enumerate(ops, 1) if x in o["views"]),
            "frees": by[x]["frees"], "probe_share": by[x].get("probe_share")} for x in views}}
    for x in views:
        for u, o in by[x]["frees"]:
            batch["settles"].setdefault(u, []).append([x, o])
    cut = {t: k for k, o in enumerate(ops) for t in o["views"]}
    batch["shared_new_between_operations"] = round(sum(x for (a, b), x in links.items() if cut[a] != cut[b]) / max(sum(links.values()), 1e-12), 3)
    for n, x in (("requests.json", [req]), ("fusion.json", fus), ("tree.json", tree), ("batch.json", batch)):
        (plan / n).write_text(json.dumps(x, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    if few:
        print(f"request {request}, judges sure of a slot: {limit if limit == 'best' else f'from {limit:.2f}'}")
    print(f"{len(views)} views in {len(ops)} operations {[len(o['views']) for o in ops]}, contexts {[(len(o['context']), o['context_for_rule']) for o in ops]}, "
          f"{req['credits']} credits; objective {vb:.4f} -> {batch['objective_with_batch']:.4f}")
    for x in views:
        b = batch["views"][x]
        print(f"  op {b['operation']} {x:13s} for {b['stands_for']:13s} {b['group']:10s} moved {b['moved_m']:.1f} {b['turned']} gain {b['gain_in_turn']} "
              f"judges {b['judges']} best {b['best_judge'][:3]} settles {[u[0] for u in b['frees'] if u[1] >= wj.JUDGE_MIN]}")
    print("settled at >= 0.25:", sorted(u for u, x in batch["settles"].items() if max(y for _, y in x) >= wj.JUDGE_MIN), "| at 0.20-0.25 only:",
          sorted(u for u, x in batch["settles"].items() if max(y for _, y in x) < wj.JUDGE_MIN))
    print("rebuy", req["rebuy"], "| links between operations", batch["shared_new_between_operations"])
    print("left out:", why, "\nover 10 judges:", over, "| left out of a context:", {t: x for o in ops for t, x in o["judges_left_out"].items()})
    return req, JD


def measure(plan):
    """The planner's own measure of the bought set, plan_k's 10 held views and this batch, on today's grid."""
    import t2_plan_j as pj
    w = World(frames=False)
    his_pos = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in w.fr]
    t = {v["id"]: v for v in _load(Path(plan) / "tree.json")["views"]}
    q = _load(Path(plan) / "requests.json")[0]
    held = [v for v, g in wanted(w) if g == "held"]
    rows = {}
    for n, vs in (("куплено и проверено", []), ("+ 10 отложенных plan_k", held), ("+ партия plan_l", [t[x] for x in q["views"] if x not in q["holdout"]])):
        m = pj.measure(w.grid, w.ws, his_pos, w.photo, w.nodes, w.A + vs)
        rows[n] = {k: v for k, v in m.items() if k != "w9_shares"}
        print(n, rows[n], flush=True)
    (Path(plan) / "rows.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


# --------------------------------------------------------------------------------------------------- for people
def _num(x, n=1):
    return f"{x:.{n}f}".replace(".", ",")


def _frame_ru(f):
    return "фото" if f == "photo" else f"его кадр {f[4:]}" if f.startswith("his-") else f"наш {f}"


def _look_ru(v):
    p = round(v["pitch_deg"])
    return f"курс {round(v['yaw_deg']) % 360}°, " + ("прямо" if abs(p) < 5 else f"вверх {p}°" if p > 0 else f"вниз {-p}°")


def _why_ru(b, x, req):
    m = []
    if b["moved_m"] >= 0.05:
        m.append(f"камера сдвинута на {_num(b['moved_m'])} м")
    if any(b["turned"]):
        m.append("повёрнута на " + " и ".join(f"{abs(round(t))}° {w}" for t, w in zip(b["turned"], ("вбок", "по высоте")) if t))
    m = f" ({', '.join(m)}, чтобы было с чем сверить)" if m else ""
    if x in req["holdout"]:
        return "контроль: в сплав не идёт, им проверяем готовый мир"
    if b["group"] == "probe":
        return f"проба: сходится ли новая партия с запросом {req.get('probes_of', 3)}"
    if b["group"].startswith("held "):
        return f"из плана прогулки (его запрос {b['group'][5:]}), место ещё пустое; был {b['stands_for']}{m}"
    if b["group"] == "held":
        return f"из неотправленной части запроса 3, место ещё пустое; был {b['stands_for']}{m}"
    if b["group"] == "unchecked":
        return f"вместо {b['stands_for']}: тот куплен, но сверить его было не с чем{m}"
    return f"переснимаем {b['stands_for']}: он не прошёл проверку{m}"


def table(plan):
    from gigasplat.plan import walk_judges as wj
    plan = Path(plan)
    req, B, P = _load(plan / "requests.json")[0], _load(plan / "batch.json"), _load(plan / "prediction.json")
    V = {v["id"]: v for v in _load(plan / "tree.json")["views"]}
    R = _load(plan / "rows.json") if (plan / "rows.json").exists() else {}
    W = B["views"]
    L = ["# Следующая партия кадров «тест 2»", "",
         f"{len(req['views'])} кадров, {len(req['operations'])} отправок, {req['credits']} кредитов по прайсу (50 за первый кадр отправки и 10 за каждый "
         "следующий). Ничего не отправлено.", "",
         "Правило партии: каждый принятый кадр, который потом будет сверяться с новым, лежит в контексте его отправки (до 11 кадров, "
         "которые модель видит перед собой). И у каждого нового кадра есть хотя бы один принятый кадр, с которым его можно сверить: "
         f"каждый видит не меньше {round(100 * wj.JUDGE_MIN)} % другого.", "",
         "## Кадры", "", "| № | Кадр | Отправка | Место на пути | Куда смотрит | Зачем | Кто проверит |", "|" + "---|" * 7]
    for n, x in enumerate(req["views"], 1):
        b = W[x]
        f, o, t = b["best_judge"][:3]
        L.append(f"| {n} | {x} | {b['operation']} | {_num(b['arc_m'])} м от старта | {_look_ru(V[x])} | {_why_ru(b, x, req)} | {_frame_ru(f)}: общего вида "
                 f"{round(100 * o)} %, поворот {round(t)}°; всего таких кадров {max(b['judges'], 1)} |")
    L += ["", "Курс 90° на карте вверх, 0° вправо.", "", "## Отправки", "",
          "Порядок: сначала самая большая. После её проверки контексты остальных собираем заново: в них войдут принятые кадры первой.", "",
          "| Отправка | Новых кадров | Кредиты | Контекст | Из них проверяющих |", "|---|---|---|---|---|"]
    for k in req["order"]:
        o = req["operations"][k - 1]
        L.append(f"| {k} | {len(o['views'])} | {o['credits']} | {', '.join(_frame_ru(f) for f in o['context'])} | {o['context_for_rule'] - 1} и фото |")
    left = {t: x for o in req["operations"] for t, x in o["judges_left_out"].items()}
    L.append("")
    L.append("Все проверяющие кадры поместились." if not left else "Не поместились: " + "; ".join(
        f"для {t}: {', '.join(f'{_frame_ru(f)} ({round(100 * o)} %)' for f, o in x)}" for t, x in left.items()) + ".")
    if R:
        L += ["", "## Что даёт партия", "", "| Набор | Видно с пути | Все направления, среднее / худшее | Видно с двух и больше кадров |", "|---|---|---|---|"]
        L += [f"| {k} | {_num(r['objective'], 3)} | {_num(r['w9_mean'], 3)} / {_num(r['w9_min'], 3)} | {_num(r['nmv2'], 3)} |" for k, r in R.items()]
    ok = sorted(u for u, x in B["settles"].items() if max(y for _, y in x) >= wj.JUDGE_MIN)
    L += ["", f"Заодно партия даст с чем сверить уже купленные кадры, которые до сих пор сверить было не с чем: {len(ok)} из {B.get('unchecked', 12)} ({', '.join(ok) or 'нет'}). "
          "Если они сойдутся, это принятые кадры без новых кредитов.",
          "", "## Что ждём (записано до отправки)", ""]
    i, g = P["batch"]["independent"], P["batch"]["together"]
    c, h, k = P["separating_count"], i["pairs"], i["views"]
    L += [f"Полных сверок новых кадров с уже принятыми будет около {round(i['pairs_expected'])} (от {i['pairs_range'][0]} до {i['pairs_range'][1]}).", "",
          "| | если дело в контексте (спорит 7 % сверок) | если нет (19 %) |", "|---|---|---|",
          f"| спорных сверок | около {_num(h['expected_context'])} | около {_num(h['expected_not'])} |",
          f"| кадров с такой сверкой | около {_num(k['expected_context'])} | около {_num(k['expected_not'])} |", "",
          f"Граница: {c} спорных сверок или больше значит «дело не в контексте», меньше значит «контекст помог». Ошибка в каждую сторону "
          f"{round(100 * g['pairs']['false_alarm'])} и {round(100 * g['pairs']['missed'])} % (споры у одного кадра идут пачкой, это учтено).",
          f"Сверку при повороте больше 60°, которая не сошлась только по цвету, из счёта вычитаем: там цвет часто врёт и на верных кадрах. Таких "
          f"сверок в партии ждём около {round(P['pairs_turned_over_60_deg'])}."]
    L += ["", "## Что не вошло", ""] + [f"- {x}: {y}." for x, y in B["left_out"].items()]
    (plan / "table.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def pics(plan):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plan = Path(plan)
    out = plan / "show"
    out.mkdir(exist_ok=True)
    req, B = _load(plan / "requests.json")[0], _load(plan / "batch.json")["views"]
    V = {v["id"]: v for v in _load(plan / "tree.json")["views"]}
    z = np.load(t2_run.T2 / "points.npz")
    k = np.random.default_rng(0).choice(len(z["P"]), min(60000, len(z["P"])), replace=False)
    P, C = z["P"][k], z["C"][k] / 255.0
    H = np.array([np.asarray(v["c2w"])[:3, 3] for v in sorted(_load(t2_run.T2 / "tree_his.json")["views"], key=lambda v: v["order"])])
    acc = [v for v in V.values() if v.get("bought")]
    col = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#e377c2", "#17becf", "#8c564b", "#bcbd22", "#7f7f7f", "#000000"]
    fig, ax = plt.subplots(figsize=(15, 10), dpi=110)
    X = np.array([_c2w(V[x])[:3, 3] for x in req["views"]])
    lo, hi = np.r_[H, X].min(0) - 5, np.r_[H, X].max(0) + 5
    m = ((P[:, :2] > lo[:2]) & (P[:, :2] < hi[:2])).all(1)
    ax.scatter(P[m, 0], P[m, 1], s=0.4, c=C[m], alpha=0.35, linewidths=0)
    A = np.array([_c2w(v)[:3, 3] for v in acc])
    ax.scatter(A[:, 0], A[:, 1], s=16, color="#999999", edgecolors="k", linewidths=0.3, label=f"принятые кадры: {len(acc)}", zorder=3)
    ax.plot(H[:, 0], H[:, 1], "-o", color="#ff7f00", lw=1.2, ms=4, label="его путь, кадры 000-010", zorder=4)
    for i, c in enumerate(H):
        ax.annotate(f"{i:03d}", c[:2], fontsize=8, color="#b35900", xytext=(-4, -12), textcoords="offset points", zorder=6)
    n = {x: i for i, x in enumerate(req["views"], 1)}
    seen = []
    for o, op in enumerate(req["operations"]):
        for j, x in enumerate(op["views"]):
            M = _c2w(V[x])
            f = -M[:3, 2] * 2.2
            ax.annotate("", M[:2, 3] + f[:2], M[:2, 3], arrowprops=dict(arrowstyle="-|>", color=col[o % 10], lw=1.8,
                        ls=":" if x in req["probes"] else "-"), zorder=5)
            ax.scatter(*M[:2, 3], s=30, color=col[o % 10], edgecolors="k", linewidths=0.5, zorder=5,
                       label=f"отправка {o + 1}: {len(op['views'])} кадров" if not j else None)
            e = M[:2, 3] + f[:2] * 1.18                    # the number at the arrow's head, pushed off its neighbours
            while any(np.linalg.norm(e - q) < 0.75 for q in seen):
                e = e + np.array([0.0, 0.4])
            seen.append(e)
            ax.text(*e, str(n[x]), fontsize=10, weight="bold", color=col[o % 10], ha="center", va="center", zorder=7,
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.8))
    ax.set(xlabel="x, м", ylabel="y, м", xlim=(lo[0], hi[0]), ylim=(lo[1], hi[1]), aspect="equal")
    ax.set_title(f"Следующая партия, вид сверху: {len(n)} новых кадров, {len(req['operations'])} отправок, {req['credits']} кредитов.\n"
                 "Стрелка показывает, куда смотрит камера, номер как в таблице. Пунктир: пробы шва и контрольный кадр", fontsize=11)
    ax.legend(fontsize=9, loc="best")
    fig.tight_layout()
    fig.savefig(out / "top.png")
    plt.close(fig)
    rows = []
    for o in req["order"]:
        op = req["operations"][o - 1]
        jm = min(B[x]["best_judge"][1] for x in op["views"])
        rows.append([str(o), str(len(op["views"])), ", ".join(str(n[x]) for x in op["views"]), str(op["credits"]),
                     ", ".join(f if f == "photo" else f[4:] if f.startswith("his-") else f for f in op["context"]).replace("photo", "фото"),
                     f"{op['context_for_rule']} из {len(op['context'])}", f"{round(100 * jm)} %"])
    wrap = lambda t, w: "\n".join(__import__("textwrap").wrap(t, w))
    rows = [[wrap(c, w) for c, w in zip(r, (8, 8, 30, 8, 50, 10, 12))] for r in rows]
    rows.append(["всего", str(len(n)), "", str(req["credits"]), "", "", ""])
    lines = [max(c.count("\n") + 1 for c in r) for r in rows]
    fig, ax = plt.subplots(figsize=(15, 1.6 + 0.27 * sum(x + 0.6 for x in lines)), dpi=110)
    ax.axis("off")
    head = ["Отправка", "Кадров", "Номера кадров", "Кредиты", "Контекст (001-010: его кадры)", "Мест занято\nпроверяющими", "Общий вид с\nпроверяющим,\nне меньше"]
    tb = ax.table(cellText=rows, colLabels=head, colWidths=[0.07, 0.06, 0.22, 0.07, 0.36, 0.11, 0.11], cellLoc="left", loc="center")
    tb.auto_set_font_size(False)
    tb.set_fontsize(9.5)
    tot = sum(x + 0.6 for x in lines) + 3.4
    for (r, c), cell in tb.get_celld().items():
        cell.set_height((3.4 if r == 0 else lines[r - 1] + 0.6) / tot)
        if r == 0:
            cell.set_facecolor("#e8e8e8")
        elif c == 0 and r <= len(req["order"]):
            cell.get_text().set_color(col[(req["order"][r - 1] - 1) % 10])
            cell.get_text().set_weight("bold")
    ax.set_title("Отправки по порядку: сначала самая большая, контексты остальных после её проверки собираем заново", fontsize=11)
    fig.savefig(out / "operations.png", bbox_inches="tight")
    print(out / "top.png", out / "operations.png")


if __name__ == "__main__":
    {"gains": gains, "screen": screen, "moves": moves, "build": build, "measure": measure, "table": table,
     "pics": pics}[sys.argv[1]](*sys.argv[2:])
