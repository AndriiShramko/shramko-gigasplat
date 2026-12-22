"""S16 stage 8 (docs/wip/growth-tree-s16.md): why the uncapped WAVE plan leaves reachable cells uncovered.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/s16h_wave_diag.py
        [--out work/tree_s16h] [--tag name] [--set key=value ...]

Runs the wave planner (defaults, ``<out>/settings.json`` and ``--set`` on top, ``max_views`` 0), records the fate of
every ring candidate, then classifies every uncovered reachable cell by its first failing reason:
  w1  no E2-valid lattice point (the probe lattice of build_reach, grid.lat) sees it within max_dist;
  w2  the valid lattice points that see it are not reached by the geodesic field (H1);
  w3  reached, but every seeing lattice point lies in a ring beyond the last ring the wave grew (stop rule / target);
  w6  a generated view covered it before pruning (H10);
  then by the most advanced fate of the ring candidates (rings <= last) whose sphere sees it:
  w5  a candidate was picked or placed, but food was low (H8), its views failed (nothing new / few views / no
      overlap, H9) or its kept views miss the cell;
  w4  a candidate had no parent: no generated view of an earlier ring saw its spot (G1);
  w7  other: the same-tier gap to an older node or to a node picked in the ring, the H6 (c) guard, the candidate
      failed exact clearance / open share, or no candidate of rings <= last sees it (candidate lattice too sparse).
Writes ``<out>/diag/reasons[_tag].json``, ``<out>/show/s16h_reasons[_tag].png`` and ``s16h_order_top[_tag].png``.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree_s16 as gts  # noqa: E402
import s16_reach_diag as rd  # noqa: E402

from gigasplat.plan import tree_wave as tw  # noqa: E402

tp, gt = gts.tp, gts.gt

# candidate fates, most advanced first (rank = index)
FATES = ["kept", "pruned", "node drop", "picked", "low food", "food gap", "invalid", "no parent", "guard", "gap",
         "never"]
FR = {f: i for i, f in enumerate(FATES)}
CLASS_OF_FATE = {"kept": "w5 views miss", "pruned": "w5 views miss", "node drop": "w5 node views",
                 "picked": "w5 node views", "low food": "w5 low food", "food gap": "w7 gap in ring",
                 "invalid": "w7 invalid", "no parent": "w4 no parent", "guard": "w7 guard", "gap": "w7 gap old",
                 "never": "w7 no candidate"}
CATS = ["covered", "w1", "w2", "w3", "w6", "w5 views miss", "w5 node views", "w5 low food", "w4 no parent",
        "w7 gap in ring", "w7 invalid", "w7 guard", "w7 gap old", "w7 no candidate"]
LABEL = {"covered": "увидено", "w1": "w1: ни одна допустимая точка решётки не видит (20 м)",
         "w2": "w2: видящие точки вне геодезического поля", "w3": "w3: волна остановилась раньше этого кольца",
         "w6": "w6: кадр снят обрезкой (H10)", "w5 views miss": "w5: узел стоит, его кадры мимо",
         "w5 node views": "w5: кадры узла не прошли (H9)", "w5 low food": "w5: мало еды у кандидата (H8)",
         "w4 no parent": "w4: нет родителя (G1: место не видел кадр)", "w7 gap in ring": "w7: зазор к узлу кольца",
         "w7 invalid": "w7: кандидат не прошёл зазор/открытость", "w7 guard": "w7: охрана H6 (c)",
         "w7 gap old": "w7: зазор к старому узлу", "w7 no candidate": "w7: ни один кандидат не видит"}
COL = {"covered": (60, 170, 70), "w1": (90, 90, 110), "w2": (120, 70, 20), "w3": (255, 120, 170),
       "w6": (0, 190, 200), "w5 views miss": (40, 90, 230), "w5 node views": (150, 80, 200),
       "w5 low food": (240, 150, 0), "w4 no parent": (225, 30, 30), "w7 gap in ring": (250, 220, 0),
       "w7 invalid": (150, 150, 150), "w7 guard": (0, 120, 120), "w7 gap old": (200, 200, 120),
       "w7 no candidate": (110, 0, 60)}


class DiagWave(tw.WavePlanner):
    """The wave planner, recording the fate of every candidate and the coverage before pruning."""

    def build_candidates(self):
        super().build_candidates()
        self.fate = np.full(len(self.C["geo"]), FR["never"], np.int8)
        self.posmap = {tuple(np.round(p, 3)): i for i, p in enumerate(self.C["pos"])}
        self.nopar = {"none in range": 0, "geo rule": 0, "frustum or sight": 0}
        self.drop_why = {}

    def grow_ring(self, k):
        C = self.C
        self._sel = np.flatnonzero((C["ring"] == k) & ~C["used"])
        return super().grow_ring(k)

    def parents(self, Pc, Gc, D, ok, k):
        S, C = self.S, self.C
        sel = self._sel
        Tc = C["tier"][sel]
        Nt = np.array([n["tier"] for n in self.nodes])
        Nr = np.array([n["ring"] for n in self.nodes])
        Ng = np.array([n["geo"] for n in self.nodes])
        gap = np.array([S["node_gap"] / self.density(t) for t in Tc])
        okgap = ~((D < gap[:, None] - 1e-9) & (Tc[:, None] == Nt[None])).any(1)
        self.fate[sel[~okgap]] = FR["gap"]
        self.fate[sel[okgap & ~ok]] = FR["guard"]
        par, via = super().parents(Pc, Gc, D, ok, k)
        nop = ok & (par < 0)
        self.fate[sel[nop]] = FR["no parent"]
        self.fate[sel[ok & (par >= 0)]] = FR["invalid"]       # pick_food overrides the admissible ones
        r0 = (D <= S["max_dist"]) & (Nr[None] <= k - 1)
        r1 = r0 & (Gc[:, None] >= Ng[None] + 0.5 * S["ring_m"])
        self.nopar["none in range"] += int((nop & ~r0.any(1)).sum())
        self.nopar["geo rule"] += int((nop & r0.any(1) & ~r1.any(1)).sum())
        self.nopar["frustum or sight"] += int((nop & r1.any(1)).sum())
        I, J = np.nonzero(r1 & nop[:, None])                  # split: is any such node in free sight at all?
        if len(I):
            Np = np.array([n["pos"] for n in self.nodes])
            fr = tw.los_free(self.g, Np[J], Pc[I])
            seen = np.zeros(len(Pc), bool)
            seen[I[fr]] = True
            self.nopar["frustum (a node in sight)"] = self.nopar.get("frustum (a node in sight)", 0) + int(seen.sum())
            self.nopar["sight (no node in sight)"] = (self.nopar.get("sight (no node in sight)", 0)
                                                      + int((nop & r1.any(1) & ~seen).sum()))
        return par, via

    def pick_food(self, sel, idx, Pc, Tc, gap, need):
        acc, low = super().pick_food(sel, idx, Pc, Tc, gap, need)
        self.fate[sel[idx]] = FR["food gap"]
        self.fate[sel[np.array(low, np.int64)]] = FR["low food"]
        self.fate[sel[np.array(acc, np.int64)]] = FR["picked"]
        return acc, low

    def _ci(self, nd):
        return self.posmap.get(tuple(np.round(nd["pos"], 3)))

    def node_views(self, nd):
        passing, why = super().node_views(nd)
        ci = self._ci(nd)
        if why and ci is not None:
            self.fate[ci] = FR["node drop"]
            self.drop_why[why] = self.drop_why.get(why, 0) + 1
        return passing, why

    def pick_views(self, nd, passing):
        keep = super().pick_views(nd, passing)
        ci = self._ci(nd)
        if len(keep) < self.S["node_views_min"] and ci is not None:
            self.fate[ci] = FR["node drop"]
            self.drop_why["few views (H9 order)"] = self.drop_why.get("few views (H9 order)", 0) + 1
        return keep

    def prune(self):
        self.cov_before = self.covered.copy()
        self.order_before = len(self.gv.get("e", []))
        super().prune()


def order_colour(t):
    r, g, b = colorsys.hsv_to_rgb(0.667 * (1.0 - float(np.clip(t, 0, 1))), 0.9, 0.85)
    return int(r * 255), int(g * 255), int(b * 255)


def column_picture(g, reason, cats, col, nodes, title, sub, legend, png):
    cs = g.cshape
    R = reason.reshape(cs)
    cnt = np.stack([(R == k).sum(2) for k in range(len(cats))], -1)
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
    pal = np.array([col[c] for c in cats], np.uint8)
    sel = okc.copy()
    sel[okc] = has[ci[okc], cj[okc]]
    rgb[sel] = pal[dom[ci[sel], cj[sel]]]
    canvas = Image.new("RGB", (w + 520, h + 80), (250, 250, 250))
    canvas.paste(Image.fromarray(rgb), (0, 80))
    dr = ImageDraw.Draw(canvas)
    f22, f16 = gt.font(22, True), gt.font(16)
    dr.text((10, 8), title, fill=(20, 20, 20), font=f22)
    dr.text((10, 40), sub, fill=(20, 20, 20), font=f16)
    nodes(dr, mp, 80)
    y = 90
    for c, line in legend:
        if c is not None:
            dr.rectangle([w + 10, y + 2, w + 28, y + 18], fill=col[c])
        dr.text((w + 34, y), line[0], fill=(20, 20, 20), font=f16)
        if len(line) > 1:
            dr.text((w + 34, y + 19), line[1], fill=(90, 90, 90), font=f16)
        y += 46 if len(line) > 1 else 24
    sb = 10.0 * mp.s
    dr.line([(20, canvas.size[1] - 20), (20 + sb, canvas.size[1] - 20)], fill=(0, 0, 0), width=3)
    dr.text((20, canvas.size[1] - 44), "10 м", fill=(0, 0, 0), font=f16)
    canvas.save(png)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(gts.ROOT / "work" / "tree_s16h"))
    ap.add_argument("--tag", default="")
    ap.add_argument("--set", nargs="*", default=[])
    a = ap.parse_args(argv)
    out = Path(a.out)
    t0 = time.perf_counter()
    S = json.loads((out / "settings.json").read_text(encoding="utf-8")) if (out / "settings.json").exists() else {}
    for kv in a.set:
        k, v = kv.split("=", 1)
        S[k] = json.loads(v) if v[:1] in "[{" or v.replace(".", "", 1).lstrip("-").isdigit() else v
    S["max_views"] = 0
    S = tp.normalize_settings(S)
    g = gts.load_plan_grid()
    pose = json.loads((gts.OUT / "pose.json").read_text(encoding="utf-8"))
    ph, _ = gts.photo_pose_corrected(pose, g.meta.get("frame_fix", np.eye(4).tolist()))
    t1 = time.perf_counter()
    PL = DiagWave(g, S).run(ph)
    t_plan = time.perf_counter() - t1
    C, K = PL.C, PL.rings[-1]["ring"] if PL.rings else 0
    for nd in PL.nodes[1:]:
        ci = PL._ci(nd)
        if ci is not None:
            PL.fate[ci] = FR["kept"]
    for nd in PL.pruned_nodes:
        ci = PL._ci(nd)
        if ci is not None:
            PL.fate[ci] = FR["pruned"]
    nc = len(g.reach)
    reach = g.reach
    U = reach & ~PL.covered
    cos_inc = math.cos(math.radians(S["max_incidence"]))
    print(f"plan {t_plan:.2f} s: nodes {len(PL.nodes)}, kept views {PL.n_gen}, coverage {PL.coverage():.4f}, "
          f"rings {K}, candidates {len(C['geo'])}; stop: {PL.stop}", flush=True)

    # lattice points: E2-valid, geodesic ring
    L = g.lat
    lpos = L["pos"].astype(np.float64)
    lv = PL.validate(lpos)[0]
    lgeo = PL.field.at(lpos)
    lring = np.where(np.isfinite(lgeo), np.maximum(1, np.floor(np.nan_to_num(lgeo, posinf=0) / S["ring_m"])), 10 ** 6)
    m = lv[L["pp"]] & (L["pt"].astype(np.float32) <= S["max_dist"]) & reach[L["pc"]]
    pc, pp = L["pc"][m].astype(np.int64), L["pp"][m]
    vis = np.zeros(nc, bool)
    vis[pc] = True
    best_ring = np.full(nc, 10 ** 7, np.int64)
    np.minimum.at(best_ring, pc, lring[pp].astype(np.int64))
    n_vis = int((vis & reach).sum())

    reason = np.full(nc, -1, np.int8)
    KK = {c: np.int8(i) for i, c in enumerate(CATS)}
    reason[reach & PL.covered] = KK["covered"]
    left = U.copy()
    w6 = left & PL.cov_before
    reason[w6] = KK["w6"]
    left &= ~w6
    reason[left & ~vis] = KK["w1"]
    left &= vis
    w2 = left & (best_ring >= 10 ** 6)
    reason[w2] = KK["w2"]
    left &= ~w2
    w3 = left & (best_ring > K)
    reason[w3] = KK["w3"]
    left &= ~w3

    # candidates of rings <= K: which of them see each cell left, most advanced fate wins
    t2 = time.perf_counter()
    ci = np.flatnonzero(C["ring"] <= K)
    cpid, ccel, cinc = rd.sphere_hits(g, S, C["pos"][ci], 1024, 1000, cos_inc)
    mm = cinc & left[ccel]
    best = np.full(nc, FR["never"], np.int64)
    np.minimum.at(best, ccel[mm], PL.fate[ci[cpid[mm]]].astype(np.int64))
    for f, r in FR.items():
        reason[left & (best == r)] = KK[CLASS_OF_FATE[f]]
    t_c = time.perf_counter() - t2

    counts = {c: int((reason == KK[c]).sum()) for c in CATS}
    nreach, nU = int(reach.sum()), int(U.sum())
    fate_counts = {f: int((PL.fate == r).sum()) for f, r in FR.items()}
    fate_by_ring = {}
    for r in range(1, K + 2):
        sel = C["ring"] == r
        fate_by_ring[r] = {f: int((PL.fate[sel] == FR[f]).sum()) for f in FATES if (PL.fate[sel] == FR[f]).any()}
    curve = PL.curve
    vf = lambda x: next((v for v, c in curve if c >= x), None)  # noqa: E731
    print(f"candidate spheres {len(ci)} in {t_c:.1f} s; lattice valid {int(lv.sum())} of {len(lpos)}, "
          f"field-reached {int((lv & np.isfinite(lgeo)).sum())}; lattice-visible reachable {n_vis} of {nreach}")
    print(f"coverage {PL.coverage():.4f} of reachable, {int((PL.covered & reach & vis).sum()) / max(1, n_vis):.4f} "
          f"of lattice-visible; views for 0.1/0.2/0.25/0.3: {vf(0.1)}/{vf(0.2)}/{vf(0.25)}/{vf(0.3)}")
    print(f"{'reason':<18}{'cells':>8}{'of uncovered':>14}{'of reachable':>14}")
    for c in CATS:
        print(f"{c:<18}{counts[c]:>8}{counts[c] / max(1, nU) if c != 'covered' else float('nan'):>14.3f}"
              f"{counts[c] / nreach:>14.3f}")
    print(f"candidate fates {fate_counts}")
    print(f"no-parent sub-reasons {PL.nopar}; node drops {PL.drop_why}")
    print("fates by ring " + json.dumps(fate_by_ring))
    print("rings " + json.dumps([{k: r[k] for k in ("ring", "pool", "admissible", "placed", "nodes", "views",
                                                     "low_food", "dropped")} for r in PL.rings]))
    print(f"lattice valid points by ring (field): "
          f"{dict(zip(*[x.tolist() for x in np.unique(np.minimum(lring[lv], 99), return_counts=True)]))}")

    tag = f"_{a.tag}" if a.tag else ""
    (out / "show").mkdir(parents=True, exist_ok=True)
    (out / "diag").mkdir(parents=True, exist_ok=True)
    kept = [e for nd in PL.nodes for e in nd["views"] if e.get("order")]
    nmax = max([e["order"] for e in kept] or [1])
    first = {}
    for e in kept:
        k_ = e["node"]["id"]
        first[k_] = min(first.get(k_, 10 ** 9), e["order"])
    byid = {nd["id"]: nd for nd in PL.nodes}

    def draw_nodes(dr, mp, y0, labels=False):
        for nd in PL.nodes:
            if nd.get("parent") in byid:
                p = byid[nd["parent"]]["pos"]
                u0, v0 = mp(p[0], p[1])
                u1, v1 = mp(nd["pos"][0], nd["pos"][1])
                dr.line([(u0, v0 + y0), (u1, v1 + y0)], fill=(120, 120, 120), width=1)
        f = gt.font(13, True)
        for nd in PL.nodes:
            o = first.get(nd["id"], 1)
            c = order_colour((o - 1) / max(1, nmax - 1)) if labels else (0, 0, 0)
            u, v = mp(nd["pos"][0], nd["pos"][1])
            r = 6 if nd["k"] == 0 else 4 if labels else 3
            shape = dr.rectangle if nd["tier"] > 0 else dr.ellipse
            shape([u - r, v + y0 - r, u + r, v + y0 + r], fill=c, outline=(0, 0, 0) if nd["tier"] < 0 else None)
            if labels:
                dr.text((u + 5, v + y0 - 7), str(o), fill=c, font=f)

    sub = (f"узлов {len(PL.nodes)}, кадров {PL.n_gen}, покрытие {PL.coverage():.3f} достижимых / "
           f"{int((PL.covered & reach & vis).sum()) / max(1, n_vis):.3f} видимых решёткой; стоп: {PL.stop[:70]}")
    leg = [(c, [LABEL[c], f"{counts[c]} ячеек, {counts[c] / nreach:.3f} достижимых"
                          + (f", {counts[c] / max(1, nU):.3f} непокрытых" if c != "covered" else "")]) for c in CATS]
    leg += [(None, ["серый фон: нет достижимой поверхности"]), (None, ["чёрные точки: узлы, линии: родитель"])]
    png1 = out / "show" / f"s16h_reasons{tag}.png"
    column_picture(g, reason, CATS, COL, lambda dr, mp, y0: draw_nodes(dr, mp, y0),
                   f"Волна: почему достижимая поверхность не покрыта (ring_m {S['ring_m']:g}, max_dist "
                   f"{S['max_dist']:g} м)", sub, leg, png1)
    # order picture: background covered / uncovered reachable, nodes numbered by their first view's order
    rb = np.full(nc, -1, np.int8)
    rb[reach & PL.covered] = 0
    rb[U] = 1
    leg2 = [("seen", ["покрыто кадрами плана"]), ("unseen", ["достижимо, не покрыто"]),
            (None, ["число = порядок первого кадра узла"]), (None, ["синий первый ... красный последний"]),
            (None, ["квадрат: верхний ярус, обводка: нижний"])]
    png2 = out / "show" / f"s16h_order_top{tag}.png"
    column_picture(g, rb, ["seen", "unseen"], {"seen": (190, 225, 190), "unseen": (240, 205, 205)},
                   lambda dr, mp, y0: draw_nodes(dr, mp, y0, labels=True),
                   f"Волна сверху: узлы по порядку кадров (1 ... {nmax})", sub, leg2, png2)
    res = {"settings": {k: S[k] for k in ("ring_m", "node_gap", "max_dist", "min_new", "min_new_cells",
                                          "min_overlap", "cand_step", "clearance_m", "prune_min_cells")},
           "nodes": len(PL.nodes), "kept_views": PL.n_gen, "coverage": round(PL.coverage(), 4),
           "coverage_lattice_visible": round(int((PL.covered & reach & vis).sum()) / max(1, n_vis), 4),
           "lattice_visible": n_vis, "stop": PL.stop, "rings": K, "reachable": nreach, "uncovered": nU,
           "counts": counts, "share_of_uncovered": {c: round(counts[c] / max(1, nU), 4) for c in CATS[1:]},
           "share_of_reachable": {c: round(counts[c] / nreach, 4) for c in CATS},
           "fates": fate_counts, "fates_by_ring": fate_by_ring, "no_parent": PL.nopar, "node_drops": PL.drop_why,
           "prune": PL.prune_info, "plan_s": round(t_plan, 2), "total_s": round(time.perf_counter() - t0, 1),
           "png": [str(png1), str(png2)]}
    (out / "diag" / f"reasons{tag}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    np.savez_compressed(out / "diag" / f"reasons{tag}.npz", reason=reason, cats=np.array(CATS))
    print(f"wrote {png1}, {png2}; total {time.perf_counter() - t0:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
