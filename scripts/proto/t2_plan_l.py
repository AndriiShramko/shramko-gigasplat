"""Lane walk-plan N2 (docs/wip/walk-plan.md "## N2"): plan_l of «тест 2» = the unsent rest of request 3 (plan_k's operations 1
and 3), the failed directions the objective still needs and replacements for the views nobody compared, with contexts that hold
every accepted, checked frame that will judge a target (``gigasplat/plan/walk_judges.py``). It goes out as request 4 (request
3 stays what was sent: its operation 2).

  venv, under memguard, from the worktree root; OUT = work/t2/n2 (stages), PLAN = work/t2/plan_l:
  ... t2_plan_l.py gains OUT            -> OUT/gains.json, cover.npz: what every wanted direction is worth, who judges it
  ... t2_plan_l.py moves OUT [i/n]      -> OUT/moves_<i>.json: moved / turned poses for the ones nobody can judge
  ... t2_plan_l.py build OUT PLAN       -> PLAN/{requests,fusion,tree,prediction}.json, rows.json, table.md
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
        from gigasplat.plan import walk_judges as wj
        from gigasplat.plan import walk_plan as wp
        self.bought = bought or t2_run.BOUGHT_ALL
        self.grid, self.his, _, self.fr = t2_run.load()
        self.acc, self.ref, self.rep = t2_run.load_bought_n(self.grid, self.his, bought=self.bought, skip=wj.UNCHECKED)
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
        tg = vc.Targets(g, vps, tier)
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


def judges(T, frames):
    """[(frame id, overlap both ways, turn, how much of the target it sees)] of a predicted target, best first."""
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    out = []
    for f in frames:
        a = wc.overlap(T, f)
        b = wc.overlap(f, T) if a >= 0.05 else 0.0
        out.append((f.id, round(min(a, b), 4), round(wj.turn_deg(T.R, f.R), 1), round(a, 4)))
    return sorted(out, key=lambda r: -r[1])


def wanted(w):
    """The directions asked for: [(view with c2w, group)]: the 10 held views, the failed ones, the unchecked ones."""
    from gigasplat.plan import walk_judges as wj
    k = next(r for r in _load(PLAN_K / "requests.json") if r["request"] == 3)
    done = {v["view"] for v in _load(t2_run.P3_O2 / "plan.json")["views"]}
    V = {}
    for _, tree in w.bought:
        V.update({v["id"]: v for v in _load(tree)["views"] if v.get("c2w") and v["id"] not in V})
    out = [(V[x], "held") for x in k["views"] if x not in done]
    out += [(V[b["id"]], f"failed {b['request']}") for b in w.ref if b["why"] == "failed"]
    return out + [(V[x], "unchecked") for x in wj.UNCHECKED]


def gains(out):
    from gigasplat.plan import walk_context as wc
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
        J = judges(T, w.real)
        rows.append(dict(id=v["id"], group=grp, arc_m=round(float(w.arc([v])[0]), 1), yaw=v.get("yaw_deg"), pitch=v.get("pitch_deg"),
                         gain_now=round(C.gain(v["id"], u), 5), shares=[round(x, 3) for x in shares(w.grid, _c2w(v), v["fov_h_deg"])],
                         near=[f.id for f in w.real if np.linalg.norm(f.p - T.p) < 0.5],
                         judges=[j for j in J if j[1] >= 0.10], best=wj.best_judge(J)))
        r = rows[-1]
        print(f"{r['id']:14s} {grp:10s} arc {r['arc_m']:5.1f} gain {r['gain_now']:.4f} judges {sum(j[1] >= 0.12 for j in J):2d} best <= 60 deg "
              f"{r['best'][0]} {r['best'][1]:.3f} at {r['best'][2]:.0f}; sky near med {r['shares']}", flush=True)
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
                if -50 <= b <= 50:
                    y = (yaw + dy) % 360
                    out.append((pose(p, y, b), y, b, float(np.linalg.norm(p - M[:3, 3]))))
    return out


def screen(out, part="1/1", keep=12):
    """Per wanted view that nobody can judge: its variants with a predicted judge >= JUDGE_MIN at <= TURN_MAX_DEG, the
    ``keep`` with the most unseen picture and with the least change, in turn."""
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import walk_context as wc
    from gigasplat.plan import walk_judges as wj
    i, n = map(int, part.split("/"))
    G = _load(Path(out) / "gains.json")["rows"]
    w = World()
    V = {v["id"]: v for v, _ in wanted(w)}
    todo = [r for r in G if r["gain_now"] >= w.S["min_gain_weight"] and (r["best"] or [0, 0])[1] < wj.JUDGE_MIN][i - 1::n]
    res = {}
    for r in todo:
        t0, v, good = time.time(), V[r["id"]], []
        cand = variants(w.grid, v, w.real)
        for M, y, b, d in cand:
            near = [f for f in w.real if wj.turn_deg(M[:3, :3], f.R) <= wj.TURN_MAX_DEG and np.linalg.norm(f.p - M[:3, 3]) < 30]
            blank = np.full((45, 80), np.nan)
            T = wc.splat_frame(wc.Frame("t", M, v["fov_h_deg"], blank, np.ones(blank.shape, bool)), near)
            J = [(min(wc.overlap(T, f), wc.overlap(f, T)), f.id) for f in near]
            best = max(J, default=(0.0, None))
            if best[0] >= wj.JUDGE_MIN:
                good.append((round(float(T.unknown.mean()), 2), -(d + abs((y - v["yaw_deg"] + 180) % 360 - 180) / 15 +
                                                                   abs(b - v["pitch_deg"]) / 15), y, b, d, best, M))
        a, b = sorted(good, key=lambda x: (-x[0], -x[1])), sorted(good, key=lambda x: (-x[1], -x[0]))
        pick = []
        for x in (q for pair in zip(a, b) for q in pair):     # most unseen and least change in turn; no near doubles
            if len(pick) < keep and all(np.linalg.norm(x[6][:3, 3] - q[6][:3, 3]) > 1 or wj.turn_deg(x[6][:3, :3], q[6][:3, :3]) > 20
                                        for q in pick) and bool(tr.shares_ok(*shares(w.grid, x[6], v["fov_h_deg"]))):
                pick.append(x)
        res[r["id"]] = [dict(yaw=x[2], pitch=x[3], moved_m=round(x[4], 2), unseen=x[0], judge=x[5][1], both=round(x[5][0], 3),
                             c2w=np.round(x[6], 6).tolist()) for x in pick]
        print(f"{r['id']:14s} {len(cand)} poses, {len(good)} with a judge, kept {len(pick)}, {time.time() - t0:.0f} s; "
              f"{[(p['yaw'], p['pitch'], p['moved_m'], p['unseen'], p['both']) for p in res[r['id']][:3]]}", flush=True)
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
    from gigasplat.plan import walk_bought as wb
    t0, out = time.time(), Path(out)
    G = _load(out / "gains.json")["rows"]
    w = World()
    scr = {}
    for f in sorted(out.glob("screen_*.json")):
        scr.update(_load(f))
    un = _unchecked_frames(w, wb, wc)
    opts = []
    for (v, grp), r in zip(wanted(w), G):
        if r["gain_now"] < w.S["min_gain_weight"]:
            continue
        ok = (r["best"] or [0, 0])[1] >= wj.JUDGE_MIN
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
        J = judges(T, w.real)
        v["judges"], v["best"] = [j for j in J if j[1] >= 0.05 or j[3] >= 0.1], wj.best_judge(J)
        if v["best"] is None or v["best"][1] < wj.JUDGE_MIN:
            continue
        v["frees"] = [[u.id, round(min(wc.overlap(T, u), wc.overlap(u, T)), 3)] for u in un
                      if wj.turn_deg(T.R, u.R) <= wj.TURN_MAX_DEG and min(wc.overlap(T, u), wc.overlap(u, T)) >= wj.JUDGE_MIN]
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


def _unchecked_frames(w, wb, wc):
    """The bought views nobody compared, with their real depth (only to see what a new view would make comparable)."""
    from gigasplat.plan import walk_judges as wj
    out = []
    for d, tree in w.bought:
        a, _ = wb.accepted_views(d, _load(tree)["views"])
        load = wb.file_loader(Path(d) / "real")
        out += [wc.real_frame(x["id"], x["c2w"], x["fov"], *load(x)) for x in a if x["id"] in wj.UNCHECKED]
    return out


if __name__ == "__main__":
    {"gains": gains, "screen": screen, "moves": moves}[sys.argv[1]](*sys.argv[2:])
