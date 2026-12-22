"""S16 stage 4 diagnosis: why the uncapped plan stops near 0.38 of the reachable cells (docs/wip/growth-tree-s16.md).

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/s16_reach_diag.py
        [--out work/tree_s16] [--max-dist 20] [--fov-schedule 120:*] [--tag name]

Runs the planner (``<out>/settings.json``, ``max_views`` 0), then classifies every reachable cell it leaves uncovered
by its first failing reason:
  a   no valid camera position (E2 at cam_height over the walkable ground: clearance, height, open) sees it within
      max_dist with a free line of sight (positions: the probe lattice of ``build_reach``, the real nodes, the
      candidate children);
  b   a valid position sees it, but never at incidence < max_incidence;
  c   a view the planner rejected sees it (valid); the rule that rejects that view at the end: sky, min_new,
      min_new_cells, min_overlap, or "passes" (dropped earlier by an estimate or a node gap);
  e1  a view sees it (valid) only when the march runs past the planner's MARCH_MAXIT steps;
  e2  a real node sees it (dense sphere, valid) but no view ray of any node does;
  d   only positions off the tree see it: growth never reached them. By the best valid probe that sees it:
      d1 within the longest step of a real node with a free path, d3 farther but joined to the tree by free moves on
      the probe lattice, d2 within the longest step but every path blocked and not joined, d4 an island.
Writes ``<out>/diag/reasons[_tag].json`` and ``<out>/show/s16_reasons[_tag].png``.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree_s16 as gts  # noqa: E402

tp, gt = gts.tp, gts.gt

CATS = ["covered", "a", "b", "c", "e1", "e2", "d1", "d2", "d3", "d4"]
LABEL = {"covered": "увидено", "a": "a: нет допустимой точки съёмки в 20 м с прямой видимостью",
         "b": "b: видно, но угол всегда >= 75°", "c": "c: видит только отвергнутый кадр (правило)",
         "e1": "e1: кадр видит лишь за пределом 64 шагов марша", "e2": "e2: узел видит, лучи кадров мимо",
         "d1": "d1: точка в шаге <= 10 м от узла, путь свободен", "d2": "d2: в 10 м, но путь закрыт",
         "d3": "d3: дальше 10 м, есть свободный путь по решётке", "d4": "d4: остров, пути нет"}
COL = {"covered": (60, 170, 70), "a": (90, 90, 110), "b": (150, 80, 200), "c": (240, 150, 0), "e1": (0, 190, 200),
       "e2": (40, 90, 230), "d1": (225, 30, 30), "d2": (140, 0, 0), "d3": (255, 120, 170), "d4": (120, 70, 20)}
RULES = ["sky", "min_new", "min_new_cells", "min_overlap", "passes"]


class DiagPlanner(tp._Planner):
    """The planner, keeping every candidate child it spawns and every failed spawn."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.cands, self.spawn_fail = [], {"no usable step": 0, "sphere below need": 0, "max depth": 0}

    def spawn_child(self, node, e):
        n0 = len(self.log)
        c = super().spawn_child(node, e)
        if c is not None:
            self.cands.append(c)
        elif len(self.log) > n0:
            self.spawn_fail["no usable step" if "no usable step" in self.log[-1] else "sphere below need"] += 1
        else:
            self.spawn_fail["max depth"] += 1
        return c


def cast(g, S, o, d, maxit, cos_inc):
    """(cell or -1, incidence-ok) of each ray within max_dist."""
    hit, t = g.march(o, d, tmax=S["max_dist"], maxit=maxit)
    cell = np.full(len(o), -1, np.int64)
    ok = np.zeros(len(o), bool)
    h = np.flatnonzero(hit >= 0)
    if len(h):
        cell[h] = g.cell_of(hit[h])
        n = g.view_normals(o[h], d[h], t[h])
        ok[h] = ((np.linalg.norm(n, axis=1) < 1e-6) | (-(n * d[h]).sum(1) >= cos_inc)) & (t[h] <= S["max_dist"])
    return cell, ok


def sphere_hits(g, S, P, nrays, maxit, cos_inc, chunk=50000):
    """Rays from each position: (position index, cell, incidence ok) of every hit within max_dist."""
    D = tp.fib_dirs(nrays)
    k = max(1, chunk // nrays)
    pid, cel, inc = [], [], []
    for s in range(0, len(P), k):
        Q = P[s:s + k]
        cell, ok = cast(g, S, np.repeat(Q, nrays, 0), np.tile(D, (len(Q), 1)), maxit, cos_inc)
        h = np.flatnonzero(cell >= 0)
        pid.append(s + h // nrays)
        cel.append(cell[h])
        inc.append(ok[h])
    return np.concatenate(pid), np.concatenate(cel), np.concatenate(inc)


def view_hits(g, S, V, maxit, cos_inc):
    """Per view: (unique hit cells, counts, unique valid reachable cells, counts, hits)."""
    nr = tp.RAYS_W * tp.RAYS_H
    out = []
    for s in range(0, len(V), 40):
        B = V[s:s + 40]
        o = np.repeat(np.array([e["o"] for e in B]), nr, 0)
        d = np.concatenate([tp._base_rays(e["fov"]) @ e["R"].T for e in B])
        cell, ok = cast(g, S, o, d, maxit, cos_inc)
        cell, ok = cell.reshape(len(B), nr), ok.reshape(len(B), nr)
        for k in range(len(B)):
            c = cell[k]
            hit = c >= 0
            v = hit & ok[k] & g.reach[np.maximum(c, 0)]
            out.append(np.unique(c[hit], return_counts=True) + np.unique(c[v], return_counts=True) + (int(hit.sum()),))
    return out


def probes(g):
    """The probe lattice of build_reach: positions, lattice (i, j)."""
    P = dict(tp.GRID_DEFAULTS, **(g.meta.get("params") or {}))
    lo, hi = g.bounds()
    xs = np.arange(lo[0] + P["probe_step"] / 2, hi[0], P["probe_step"])
    ys = np.arange(lo[1] + P["probe_step"] / 2, hi[1], P["probe_step"])
    I, J = (a.ravel() for a in np.meshgrid(np.arange(len(xs)), np.arange(len(ys)), indexing="ij"))
    X, Y = xs[I], ys[J]
    wz = g.walk_at(np.c_[X, Y, np.zeros(len(X))])
    keep = np.isfinite(wz)
    pr = np.c_[X, Y, wz + P["probe_height"]][keep]
    I, J = I[keep], J[keep]
    inb = g.inb(g.ijk(pr))
    return pr[inb], I[inb], J[inb], P


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(gts.default_out()))
    ap.add_argument("--max-dist", type=float)
    ap.add_argument("--fov-schedule")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    out = Path(a.out)
    t0 = time.perf_counter()
    S = json.loads((out / "settings.json").read_text(encoding="utf-8")) if (out / "settings.json").exists() else {}
    S["max_views"] = 0
    if a.max_dist:
        S["max_dist"] = a.max_dist
    if a.fov_schedule:
        S["fov_schedule"] = a.fov_schedule
    S = tp.normalize_settings(S)
    g = gts.load_plan_grid()
    pose = json.loads((gts.OUT / "pose.json").read_text(encoding="utf-8"))
    ph, _ = gts.photo_pose_corrected(pose, g.meta.get("frame_fix", np.eye(4).tolist()))
    tp_ = time.perf_counter()
    PL = DiagPlanner(g, S).run(ph)
    t_plan = time.perf_counter() - tp_
    cos_inc = math.cos(math.radians(S["max_incidence"]))
    nc = len(g.reach)
    U = g.reach & ~PL.covered
    print(f"plan {t_plan:.2f} s: nodes {len(PL.nodes)}, generated {PL.n_gen}, coverage {PL.coverage():.4f}, "
          f"candidates {len(PL.cands)}, uncovered reachable {int(U.sum())}; stop: {PL.stop}", flush=True)

    # positions: probes (validated as nodes), real nodes, candidate children (valid by construction)
    pr, PI, PJ, GP = probes(g)
    pv, _, _, pwhy = PL.validate(pr)
    why_counts = {str(w): int(c) for w, c in zip(*np.unique(pwhy[~pv].astype(str), return_counts=True))}
    real = np.array([n["pos"] for n in PL.nodes])
    cand = [c for c in PL.cands if not c["real"]]
    cpos = np.array([c["pos"] for c in cand]) if cand else np.zeros((0, 3))
    print(f"probes {len(pr)}: valid {int(pv.sum())}, invalid {why_counts}", flush=True)
    t1 = time.perf_counter()
    ppid, pcel, pinc = sphere_hits(g, S, pr, int(GP["probe_rays"]), 1000, cos_inc)
    npid, ncel, ninc = sphere_hits(g, S, np.r_[real, cpos], 4096, 1000, cos_inc)
    t_pos = time.perf_counter() - t1
    vis_any, vis_ok = np.zeros(nc, bool), np.zeros(nc, bool)
    for pid, cel, inc, valid in ((ppid, pcel, pinc, pv), (npid, ncel, ninc, np.ones(len(real) + len(cpos), bool))):
        m = valid[pid]
        vis_any[cel[m]] = True
        vis_ok[cel[m & inc]] = True
    reason = np.full(nc, -1, np.int8)
    K = {c: np.int8(i) for i, c in enumerate(CATS)}
    reason[g.reach & PL.covered] = K["covered"]
    left = U.copy()
    reason[left & ~vis_any] = K["a"]
    left &= vis_any
    reason[left & ~vis_ok] = K["b"]
    left &= vis_ok

    # c: rejected views (real nodes and candidate children), at the planner's march, rules at the end state
    V = [e for n in PL.nodes for e in n["views"]] + [e for c in cand for e in c["views"]]
    t2 = time.perf_counter()
    H = view_hits(g, S, V, tp.MARCH_MAXIT, cos_inc)
    nr = tp.RAYS_W * tp.RAYS_H
    rej = []
    for e, (hu, hc, cu, cc, nhit) in zip(V, H):
        if e["order"]:
            continue
        newm = ~PL.covered[cu]
        new_cells, new_frac = int(newm.sum()), float(cc[newm].sum()) / nr
        overlap = float(hc[PL.known[hu]].sum()) / max(1, nhit)
        empty = 1.0 - nhit / nr
        r = ("sky" if empty > tp.SKY else "min_new" if new_frac < S["min_new"] else "min_new_cells"
             if new_cells < S["min_new_cells"] else "min_overlap" if overlap < S["min_overlap"] else "passes")
        rej.append((new_cells, r, cu[newm], e["node"]["real"]))
    rej.sort(key=lambda x: x[0])
    rule_of = np.full(nc, -1, np.int64)
    by_real = np.zeros(nc, bool)
    for new_cells, r, cells, is_real in rej:          # the view closest to passing wins
        rule_of[cells] = RULES.index(r)
        by_real[cells] = is_real
    view_rules = {r: sum(1 for x in rej if x[1] == r) for r in RULES}
    cm = left & (rule_of >= 0)
    reason[cm] = K["c"]
    left &= ~cm
    c_rules = {r: int((cm & (rule_of == k)).sum()) for k, r in enumerate(RULES)}
    c_real = int((cm & by_real).sum())
    # e1: any view (generated ones too) past the march cap; e2: real nodes' dense spheres
    H2 = view_hits(g, S, V, 1000, cos_inc)
    e1 = np.zeros(nc, bool)
    for hu, hc, cu, cc, nhit in H2:
        e1[cu] = True
    reason[left & e1] = K["e1"]
    left &= ~e1
    nr_real = len(real)
    m = (npid < nr_real) & ninc
    e2 = np.zeros(nc, bool)
    e2[ncel[m]] = True
    reason[left & e2] = K["e2"]
    left &= ~e2
    t_views = time.perf_counter() - t2

    # d: valid probes off the tree; their relation to the tree
    smax = max(S["step_m"])
    dmin = np.full(len(pr), np.inf)
    near_free = np.zeros(len(pr), bool)
    near_any = np.zeros(len(pr), bool)
    for k, p in enumerate(pr):
        if not pv[k]:
            continue
        dd = np.linalg.norm(real - p, axis=1)
        dmin[k] = dd.min()
        close = np.flatnonzero(dd <= smax)
        if len(close):
            near_any[k] = True
            near_free[k] = bool(g.segment_free(real[close], np.repeat(p[None], len(close), 0)).any())
    # lattice moves between valid probes (8 neighbours, free segment): the component of the tree
    key = {(int(i), int(j)): k for k, (i, j) in enumerate(zip(PI, PJ)) if pv[k]}
    A, B = [], []
    for (i, j), k in key.items():
        for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1)):
            q = key.get((i + di, j + dj))
            if q is not None:
                A.append(k)
                B.append(q)
    A, B = np.array(A, np.int64), np.array(B, np.int64)
    free = g.segment_free(pr[A], pr[B]) if len(A) else np.zeros(0, bool)
    parent = np.arange(len(pr))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for u, v in zip(A[free], B[free]):
        ru, rv = find(u), find(v)
        if ru != rv:
            parent[ru] = rv
    roots = np.array([find(k) for k in range(len(pr))])
    tree_roots = set(roots[near_free].tolist())
    joined = np.isin(roots, list(tree_roots)) & pv
    pclass = np.where(near_free, 1, np.where(joined, 3, np.where(near_any, 2, 4)))   # 1 < 3 < 2 < 4
    pref = {1: 0, 3: 1, 2: 2, 4: 3}
    rank = np.vectorize(pref.get)(pclass)
    best = np.full(nc, 9, np.int64)
    m = pv[ppid] & pinc & left[pcel]
    np.minimum.at(best, pcel[m], rank[ppid[m]])
    names = {0: "d1", 1: "d3", 2: "d2", 3: "d4"}
    for k, nm in names.items():
        reason[left & (best == k)] = K[nm]
    rest = left & (best == 9)                    # seen validly only from a candidate child: one step from the tree
    reason[rest] = K["d1"]
    n_cand_only = int(rest.sum())

    counts = {c: int((reason == K[c]).sum()) for c in CATS}
    nreach = int(g.reach.sum())
    nU = int(U.sum())
    print(f"positions {t_pos:.1f} s, views {t_views:.1f} s ({len(V)} views, {len(rej)} rejected)", flush=True)
    print(f"{'reason':<8}{'cells':>8}{'of uncovered':>14}{'of reachable':>14}")
    for c in CATS:
        print(f"{c:<8}{counts[c]:>8}{counts[c] / max(1, nU) if c != 'covered' else float('nan'):>14.3f}"
              f"{counts[c] / nreach:>14.3f}")
    print(f"c by rule {c_rules} (seen by a real node's view: {c_real}); rejected views by rule {view_rules}")
    print(f"spawn failures {PL.spawn_fail}; d1 cells seen only from candidates {n_cand_only}")
    steps = {}
    for n in PL.nodes:
        for trials in n.get("step_trials", {}).values():
            for s, w, _ in trials:
                steps.setdefault(f"{s:g}", {}).setdefault(w, 0)
                steps[f"{s:g}"][w] += 1
    print(f"step trials by length: {steps}")

    # picture: per column the dominant class among its reachable cells
    cs = g.cshape
    R = reason.reshape(cs)
    cnt = np.stack([(R == K[c]).sum(2) for c in CATS], -1)
    has = cnt.sum(-1) > 0
    dom = cnt.argmax(-1)
    ii, jj = np.nonzero(has)
    cm_ = g.cell * g.vox
    xy = g.origin[:2] + (np.c_[ii, jj] + 0.5) * cm_
    lo, hi = xy.min(0) - 3, xy.max(0) + 3
    mp = gts.Map2(lo, hi, 1100)
    w, h = mp.size
    uu, vv = np.meshgrid(np.arange(w), np.arange(h))
    ci = np.floor((lo[0] + (uu + 0.5) / mp.s - g.origin[0]) / cm_).astype(int)
    cj = np.floor((hi[1] - (vv + 0.5) / mp.s - g.origin[1]) / cm_).astype(int)
    okc = (ci >= 0) & (ci < cs[0]) & (cj >= 0) & (cj < cs[1])
    rgb = np.full((h, w, 3), 238, np.uint8)
    pal = np.array([COL[c] for c in CATS], np.uint8)
    sel = okc.copy()
    sel[okc] = has[ci[okc], cj[okc]]
    rgb[sel] = pal[dom[ci[sel], cj[sel]]]
    canvas = Image.new("RGB", (w + 470, h + 80), (250, 250, 250))
    canvas.paste(Image.fromarray(rgb), (0, 80))
    dr = ImageDraw.Draw(canvas)
    f22, f16 = gt.font(22, True), gt.font(16)
    dr.text((10, 8), f"Почему достижимая поверхность не покрыта (вид сверху, преобладающая причина в колонке), "
            f"max_dist {S['max_dist']:g} м", fill=(20, 20, 20), font=f22)
    dr.text((10, 40), f"узлов {len(PL.nodes)}, кадров {PL.n_gen}, покрытие {PL.coverage():.3f} из {nreach} ячеек; "
            f"не покрыто {nU}; стоп: {PL.stop[:80]}", fill=(20, 20, 20), font=f16)
    for k, p in enumerate(real):
        u, v = mp(p[0], p[1])
        r = 6 if k == 0 else 3
        dr.ellipse([u - r, v + 80 - r, u + r, v + 80 + r], fill=(0, 0, 0))
    y = 90
    for c in CATS:
        dr.rectangle([w + 10, y + 2, w + 28, y + 18], fill=COL[c])
        share = counts[c] / nreach
        dr.text((w + 34, y), f"{LABEL[c]}", fill=(20, 20, 20), font=f16)
        dr.text((w + 34, y + 19), f"{counts[c]} ячеек, {share:.3f} достижимых", fill=(90, 90, 90), font=f16)
        y += 46
    dr.text((w + 10, y + 6), "серый: нет достижимой поверхности", fill=(90, 90, 90), font=f16)
    dr.text((w + 10, y + 28), "чёрные точки: узлы плана", fill=(20, 20, 20), font=f16)
    sb = 10.0 * mp.s
    dr.line([(20, canvas.size[1] - 20), (20 + sb, canvas.size[1] - 20)], fill=(0, 0, 0), width=3)
    dr.text((20, canvas.size[1] - 44), "10 м", fill=(0, 0, 0), font=f16)
    tag = f"_{a.tag}" if a.tag else ""
    (out / "show").mkdir(parents=True, exist_ok=True)
    (out / "diag").mkdir(parents=True, exist_ok=True)
    png = out / "show" / f"s16_reasons{tag}.png"
    canvas.save(png)
    res = {"settings": {k: S[k] for k in ("max_dist", "min_new", "min_new_cells", "min_overlap", "step_m")},
           "fov_schedule": tp.schedule_text(S["fov_schedule"]), "nodes": len(PL.nodes), "generated": PL.n_gen,
           "coverage": round(PL.coverage(), 4), "stop": PL.stop, "reachable": nreach, "uncovered": nU,
           "counts": counts, "share_of_uncovered": {c: round(counts[c] / max(1, nU), 4) for c in CATS[1:]},
           "c_rules": c_rules, "c_seen_by_real_node_view": c_real, "rejected_views_by_rule": view_rules,
           "probes": int(len(pr)), "probes_valid": int(pv.sum()), "probe_invalid": why_counts,
           "spawn_fail": PL.spawn_fail, "step_trials": steps, "d1_candidate_only": n_cand_only,
           "candidates": len(cand), "plan_s": round(t_plan, 2), "total_s": round(time.perf_counter() - t0, 1),
           "png": str(png)}
    (out / "diag" / f"reasons{tag}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    np.savez_compressed(out / "diag" / f"reasons{tag}.npz", reason=reason, cats=np.array(CATS))
    print(f"wrote {png}, {out / 'diag' / f'reasons{tag}.json'}; total {time.perf_counter() - t0:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
