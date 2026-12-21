"""S16d H2-H4, H8-H10 (docs/wip/growth-tree-s16.md): the wave planner. The trunk closes its sphere; then rings of
geodesic distance (``ring_m``) from the trunk are generated one after the other, in every direction at once, each ring
as one sweep by azimuth around the trunk; a node's views are consecutive, outward-facing first. Height tiers: tier 0
at ``cam_height`` over the walkable ground, up tiers at + k x ``tier_dz_up``, down tiers at - k x ``tier_dz_down``
where free space continues down (over drops).

H8: inside a ring, nodes go where the food is (the unseen surface a candidate's sphere would see), greedily under the
``node_gap`` spacing; no node below ``min_new_cells`` / tier density, except a relay: one forward view, placed only
where it is the way on to food that no other node can reach (a corridor). H9: a node takes at most
``node_views_max`` views, by the most new cells; fewer than ``node_views_min`` useful views = no node. H10: after the
wave, views whose unique cells are few and that no later view or node depends on are retracted (``prune``). H2: a
node whose views would not overlap the earlier rings moves back toward its parent (``ring_shrink``).
``plan`` uses this when ``growth`` is "wave" (the default)."""
from __future__ import annotations

import heapq
import math

import numpy as np

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import band_of, geo_field, los_free

PARENT_TRIES = 6        # per candidate: the parents tried (highest ring first, then nearest)
BATCH = 8               # nodes whose views are marched in one call
FOOD_RAYS = 256         # H8: rays of a candidate's food sphere (cast once per candidate, recounted per ring)
RELAY_HORIZON = 2.0     # H8: a relay looks for food up to this x max_dist beyond its ring
RELAY_MAX_VISIT = 6000  # H8: candidates the relay search may visit per ring
SHRINK = (0.75, 0.5)    # H2: fractions of the parent -> candidate step tried when a node's views do not overlap
_FIELDS = {}


def cached_field(grid, src, S):
    """H1 field per grid and trunk position (the live panel re-plans on the same grid)."""
    key = (id(grid), tuple(np.round(np.asarray(src, np.float64), 3)), band_of(S))
    if key not in _FIELDS:
        if len(_FIELDS) >= 4:
            _FIELDS.pop(next(iter(_FIELDS)))
        _FIELDS[key] = geo_field(grid, src, S)
    return _FIELDS[key]


def prune_order(hits, covs, nhit, min_cells, min_overlap, fixed=None, node_of=None, seers=None, pairs=None):
    """H10 on the generated views in their order (index 0 = first generated). ``pairs`` (S17c E2, the mould): an
    object with ``loss(v, kept)`` = the cells whose pair score would fall under R* without view v, added to v's unique
    cells, and ``drop(v, kept)`` called after v goes.

    ``hits[i]`` = (cells, ray counts) view i hit; ``covs[i]`` = the cells it covers; ``nhit[i]`` = its rays that hit;
    ``fixed`` = views never dropped (the photo); ``node_of[i]`` = its node; ``seers[n]`` = the views of earlier rings
    that see node n (its stand in seen space). Walk the views in reverse order; drop view v when (i) its unique cells
    (covered by no other kept view) are below ``min_cells``, (ii) no later kept view whose overlap with the earlier
    kept views is >= ``min_overlap`` falls below it (views already below are not protected: their node's anchor is),
    and (iii) no kept node is left without a kept seer. Returns (kept mask, overlap before, overlap after)."""
    n = len(hits)
    kept = np.ones(n, bool)
    if not n:
        return kept, np.zeros(0), np.zeros(0)
    nhit = np.maximum(1, np.asarray(nhit, np.float64))
    hv = np.concatenate([np.full(len(c), i, np.int64) for i, (c, _) in enumerate(hits)])
    hc = np.concatenate([np.asarray(c, np.int64) for c, _ in hits])
    hn = np.concatenate([np.asarray(w, np.float64) for _, w in hits])
    o = np.lexsort((hv, hc))
    hv, hc, hn = hv[o], hc[o], hn[o]
    ucell, start = np.unique(hc, return_index=True)
    end = np.r_[start[1:], len(hc)]
    first = np.repeat(hv[start], end - start)                  # first hitter of each pair's cell
    ov = np.bincount(hv, weights=hn * (first < hv), minlength=n)
    ov0 = ov / nhit
    by_view_c = [np.asarray(c, np.int64) for c in covs]
    cc = np.concatenate(by_view_c)
    ncov = np.bincount(cc, minlength=int(cc.max()) + 1 if len(cc) else 1)
    seg = np.searchsorted(ucell, np.concatenate([np.asarray(c, np.int64) for c, _ in hits]))
    seg_of = np.split(seg, np.cumsum([len(c) for c, _ in hits])[:-1])
    fixed = set(fixed or [])
    node_of = np.asarray(node_of if node_of is not None else np.arange(n))
    nodes = np.unique(node_of)
    nkept = {int(k): int((node_of == k).sum()) for k in nodes}
    seers = seers or {}
    seer_cnt = {k: len(v) for k, v in seers.items()}
    seer_of = {}
    for k, vs in seers.items():
        for v in vs:
            seer_of.setdefault(int(v), []).append(k)
    for v in range(n - 1, -1, -1):
        if v in fixed:
            continue
        cells = by_view_c[v]
        uniq = int((ncov[cells] == 1).sum())
        if uniq >= min_cells:
            continue
        if pairs is not None and uniq + pairs.loss(v, kept) >= min_cells:
            continue                                               # E2: its exclusive pairs count as well
        if any(nkept.get(k, 0) > 0 and seer_cnt.get(k, 0) <= 1 for k in seer_of.get(v, [])):
            continue                                               # (iii) the last kept view that sees a node
        sg = seg_of[v]
        lo, hi = start[sg], end[sg]
        cnt = hi - lo
        rows = np.repeat(np.arange(len(sg)), cnt)
        pidx = np.repeat(lo, cnt) + (np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt))
        m = kept[hv[pidx]]
        rows, pidx = rows[m], pidx[m]
        f_ = np.flatnonzero(np.r_[True, rows[1:] != rows[:-1]])   # first kept hitter of each of v's cells
        is_v = hv[pidx[f_]] == v
        sec = f_ + 1                                               # the second kept hitter, if any
        has2 = np.r_[rows, -1][np.minimum(sec, len(rows))] == rows[f_]
        sel = is_v & has2
        w = hv[pidx[sec[sel]]]
        loss = np.bincount(w, weights=hn[pidx[sec[sel]]], minlength=n)
        aff = np.flatnonzero(loss > 0)
        if len(aff):
            b = ov[aff] / nhit[aff]
            a = (ov[aff] - loss[aff]) / nhit[aff]
            if ((b >= min_overlap - 1e-12) & (a < min_overlap - 1e-12)).any():
                continue                                           # (ii) a later view loses the overlap it had
        kept[v] = False
        if pairs is not None:
            pairs.drop(v, kept)
        ov -= loss
        ncov[cells] -= 1
        nkept[int(node_of[v])] -= 1
        for k in seer_of.get(v, []):
            seer_cnt[k] -= 1
    return kept, ov0, ov / nhit


class WavePlanner(tp._Planner):
    def __init__(self, grid, S):
        super().__init__(grid, S)
        # S16e K1: the wave grows with no budget (only the safety cap); max_views counts the views kept after pruning
        self.max_keep, self.budget, self.budget_info = S["max_views"], tp.MAX_VIEWS_SAFETY, None
        self.reach = grid.surf          # new cells count over every surface cell: up tiers see tops the probes miss
        self.n_surf_cov = 0
        self.field, self.C, self.rings, self.cut = None, None, [], None
        self.gv = {"o": [], "R": [], "th": [], "node": []}
        self.food_dirs = tp.fib_dirs(FOOD_RAYS)
        self.fcache = {}
        self.pruned_nodes, self.prune_info = [], None
        self.tmp = np.zeros(len(grid.reach), bool)

    # ------------------------------------------------------------ rules per tier (H4)
    def density(self, tier):
        S = self.S
        return 1.0 if tier == 0 else S["tier_density_up"] if tier > 0 else S["tier_density_down"]

    def need_cells(self, tier):
        return self.S["min_new_cells"] / self.density(tier)

    def rule(self, e, overlap=True):
        S = self.S
        if e["photo"]:
            return None
        if e["empty"] > tp.SKY:
            return "sky"
        if e["new_frac"] < S["min_new"] or e["new_cells"] < self.need_cells(e["node"].get("tier", 0)):
            return "nothing new"
        if overlap and e["overlap_frac"] < S["min_overlap"]:
            return "no overlap"
        return None

    def generate(self, e):
        newm = ~self.covered[e["cu"]]
        nc = e["cu"][newm]
        self.n_cov += int(self.g.reach[nc].sum())          # coverage stays against the reachable cells
        self.n_surf_cov += len(nc)
        self.covered[nc] = True
        self.known[e["hu"]] = True
        self.n_gen += 1
        e["order"], e["reason"], e["grown"] = self.n_gen, None, self.n_gen
        self.curve.append([self.n_gen, round(self.n_cov / max(1, self.n_reach), 5)])
        nd = e["node"]
        self.gv["o"].append(e["o"])
        self.gv["R"].append(e["R"])
        self.gv["th"].append(math.tan(math.radians(e["fov"]) / 2))
        self.gv["node"].append(nd["k"])
        self.gv.setdefault("e", []).append(e)

    def trunk_layout(self, node, photo):
        """H7: the photo view, ``trunk_narrow`` - 1 narrow views beside it (photo FOV, yaw steps of FOV x (1 -
        overlap), right, left, right), then ``sphere_layout(trunk_fill_fov)`` with its ring yawed to the photo
        direction. The fill views are measured against what the narrow views already know (grow_trunk order)."""
        S = self.S
        pitch, hfov = (0.0, node["fov"]) if photo is None else (float(photo[0]), float(photo[1]))
        step = hfov * (1.0 - S["overlap"])
        lay = [("F", 0.0, pitch, hfov)]
        for j in range(1, S["trunk_narrow"]):
            n = (j + 1) // 2
            lay.append((f"NR{n}", -n * step, pitch, hfov) if j % 2 else (f"NL{n}", n * step, pitch, hfov))
        fill = float(S["trunk_fill_fov"])
        return lay + [("W" + d, y, p, fill) for d, y, p in tp.sphere_views(fill, S["overlap"], S["row_overlap"])]

    # ------------------------------------------------------------ candidates (H4)
    def build_candidates(self):
        S, g, F = self.S, self.g, self.field
        step = S["cand_step"] if S["cand_step"] > 0 else 0.5 * min(S["ring_m"], S["node_gap"])
        lo, hi = g.bounds()
        xs, ys = np.arange(lo[0] + step / 2, hi[0], step), np.arange(lo[1] + step / 2, hi[1], step)
        X, Y = (a.ravel() for a in np.meshgrid(xs, ys, indexing="ij"))
        IX, IY = (a.ravel() for a in np.meshgrid(np.arange(len(xs)), np.arange(len(ys)), indexing="ij"))
        Z = np.zeros(len(X))
        W = g.walk_at(np.c_[X, Y, Z])
        filled = ~np.isfinite(W)
        W = np.where(filled, F.walk_at(np.c_[X, Y, Z]), W)
        keep = np.isfinite(W)
        base = np.c_[X, Y, W + S["cam_height"]][keep]
        filled, IX, IY, Wk = filled[keep], IX[keep], IY[keep], W[keep]
        thr = int(math.ceil(S["clearance_m"] / g.vox))
        tiers = [0] + list(range(1, S["tiers_up"] + 1)) + [-k for k in range(1, S["tiers_down"] + 1)]
        pos, tier, geo, hag, ix, iy = [], [], [], [], [], []
        for t in tiers:
            P = base + [0.0, 0.0, t * S["tier_dz_up"] if t > 0 else t * S["tier_dz_down"]]
            q = g.ijk(P)
            ok = g.inb(q)
            ok[ok] = g.dist[g.flat(q[ok])] >= thr
            gb = np.full(len(P), np.nan)
            gb[ok] = g.ground_below(P[ok])
            if t >= 0:
                # S16 stage 8: on sparse far terrain the exact 0.15 m column under a point often holds no occupied
                # voxel although the walkable ground (0.6 m cells) is there; a point over the walk map stands on it,
                # as in every other height rule (validate, the node gate). This rule dropped 640 of 672 valid
                # lattice spots beyond ring 6 at ring_m 10 (the wave ended at ring 8 for want of candidates).
                wf = ok & ~np.isfinite(gb) & ~filled
                gb[wf] = Wk[wf]
            ok &= np.isfinite(gb) & (P[:, 2] - gb >= S["height_range"][0])
            if t < 0 and ok.any():                     # free space continues down from the tier-0 height
                i = np.flatnonzero(ok)
                ok[i] = g.segment_free(base[i], P[i])
            G = np.full(len(P), np.inf)
            i = np.flatnonzero(ok)
            G[i] = F.at(base[i]) + abs(P[i, 2] - base[i, 2]) if t < 0 else F.at(P[i])
            ok &= np.isfinite(G)
            h = np.where(filled | (t < 0), P[:, 2] - gb, S["cam_height"] + (P[:, 2] - base[:, 2]))
            pos.append(P[ok]), tier.append(np.full(int(ok.sum()), t)), geo.append(G[ok]), hag.append(h[ok])
            ix.append(IX[ok]), iy.append(IY[ok])
        geo = np.concatenate(geo)
        tier = np.concatenate(tier)
        ix, iy = np.concatenate(ix), np.concatenate(iy)
        lut = np.full((len(xs), len(ys), S["tiers_up"] + S["tiers_down"] + 1), -1, np.int64)
        lut[ix, iy, tier + S["tiers_down"]] = np.arange(len(geo))
        self.C = {"pos": np.concatenate(pos), "tier": tier, "geo": geo, "hag": np.concatenate(hag),
                  "ring": np.maximum(1, np.floor(geo / S["ring_m"])).astype(np.int64),
                  "used": np.zeros(len(geo), bool), "step": step, "ix": ix, "iy": iy, "lut": lut}

    # ------------------------------------------------------------ food (H8)
    def food(self, ci, claimed=None):
        """New surface cells each candidate's sphere would see (area estimate, FOOD_RAYS rays to max_dist), against
        ``covered`` and the cells ``claimed`` by the nodes already picked in this ring. Spheres are cast once."""
        ci = [int(i) for i in np.atleast_1d(ci)]
        miss = [i for i in dict.fromkeys(ci) if i not in self.fcache]
        n = len(self.food_dirs)
        for b in range(0, len(miss), 400):
            m = miss[b:b + 400]
            cell, t, valid = self.cast(np.repeat(self.C["pos"][m], n, 0), np.tile(self.food_dirs, (len(m), 1)),
                                       tmax=self.S["max_dist"])
            a = np.where(valid, (4 * math.pi / n) * np.where(valid, t, 0.0) ** 2 / self.cell_area, 0.0)
            cell, a, valid = cell.reshape(len(m), n), a.reshape(len(m), n), valid.reshape(len(m), n)
            for j, i in enumerate(m):
                self.fcache[i] = (cell[j][valid[j]], a[j][valid[j]])
        out = np.zeros(len(ci))
        for j, i in enumerate(ci):
            c, a = self.fcache[i]
            new = ~self.covered[c]
            if claimed is not None:
                new &= ~claimed[c]
            out[j] = float(a[new].sum())
        return out

    def orphans(self, V, Np):
        """True where candidate V sees no node of ``Np`` within max_dist (free line of sight): no node can be its
        parent. The nearest three nodes are tried first."""
        P = self.C["pos"][V]
        if not len(Np):
            return np.ones(len(V), bool)
        D = np.linalg.norm(P[:, None] - Np[None], axis=2)
        D[D > self.S["max_dist"]] = np.inf
        seen = np.zeros(len(V), bool)
        o = np.argsort(D, axis=1)
        for cols in (slice(0, 3), slice(3, None)):
            J = o[:, cols]
            I = np.repeat(np.arange(len(V))[:, None], J.shape[1], 1)
            m = np.isfinite(D[I, J]) & ~seen[I]
            I, J = I[m], J[m]
            if len(I):
                seen[np.unique(I[los_free(self.g, P[I], Np[J])])] = True
        return ~seen

    def find_relays(self, k, low, Np):
        """H8 relays of ring k. From the low-food admissible candidates ``low`` (global indices) follow the candidate
        lattice outward (geo increasing, free segment, rings >= k) through orphans (candidates no node and no picked
        node of this ring can parent). A low candidate is a relay when such a chain reaches a candidate of a later
        ring with food >= its need. Returns {candidate: (target candidate, food reached)}."""
        S, C = self.S, self.C
        if not len(low):
            return {}
        td, lut = S["tiers_down"], C["lut"]
        hor = (k + 1) * S["ring_m"] + RELAY_HORIZON * S["max_dist"]
        offs = np.array([(dx, dy, dt) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dt in (-1, 0, 1)
                         if (dx, dy, dt) != (0, 0, 0)])
        state = {int(i): "src" for i in low}
        eu, ev = [], []
        frontier = np.array(sorted(state), np.int64)
        while len(frontier) and len(state) < RELAY_MAX_VISIT:
            U = np.repeat(frontier, len(offs))
            O = np.tile(offs, (len(frontier), 1))
            qx, qy, qt = C["ix"][U] + O[:, 0], C["iy"][U] + O[:, 1], C["tier"][U] + td + O[:, 2]
            ok = (qx >= 0) & (qy >= 0) & (qt >= 0) & (qx < lut.shape[0]) & (qy < lut.shape[1]) & (qt < lut.shape[2])
            V = np.full(len(U), -1, np.int64)
            V[ok] = lut[qx[ok], qy[ok], qt[ok]]
            ok = V >= 0
            U, V = U[ok], V[ok]
            ok = (C["geo"][V] > C["geo"][U]) & (C["ring"][V] >= k) & (C["geo"][V] <= hor)
            U, V = U[ok], V[ok]
            if not len(U):
                break
            ok = los_free(self.g, C["pos"][U], C["pos"][V])
            U, V = U[ok], V[ok]
            newV = np.unique([v for v in V.tolist() if v not in state]).astype(np.int64)
            orph = self.orphans(newV, Np) if len(newV) else np.zeros(0, bool)
            for v, o_ in zip(newV.tolist(), orph):
                state[v] = "orph" if o_ else "no"
            keep = np.array([state[v] != "no" for v in V.tolist()], bool)
            eu += U[keep].tolist()
            ev += V[keep].tolist()
            frontier = newV[orph]
        orph = np.array([v for v, s in state.items() if s == "orph" and C["ring"][v] > k], np.int64)
        val = dict.fromkeys(state, 0.0)
        if len(orph):
            f = self.food(orph)
            for v, fv in zip(orph.tolist(), f):
                if fv >= self.need_cells(int(C["tier"][v])):
                    val[v] = float(fv)
        tgt = {}
        if eu:
            eu, ev = np.array(eu), np.array(ev)
            for j in np.argsort(-C["geo"][eu], kind="stable"):    # children (farther) are final before parents
                u, v = int(eu[j]), int(ev[j])
                if val[v] > val[u]:
                    val[u], tgt[u] = val[v], v
        return {i: (tgt[i], val[i]) for i in low if val.get(int(i), 0.0) > 0 and int(i) in tgt}

    # ------------------------------------------------------------ one ring (H2, H3, H8, H9)
    def parents(self, Pc, Gc, D, ok, k):
        """Per candidate the parent node index (-1 = none): a node of an earlier ring within max_dist whose generated
        view contains the candidate (frustum) with a free line of sight, geo(child) >= geo(parent) + ring_m / 2;
        highest ring first, then nearest."""
        S = self.S
        Nr = np.array([n["ring"] for n in self.nodes])
        Ng = np.array([n["geo"] for n in self.nodes])
        near = (D <= S["max_dist"]) & (Nr[None] <= k - 1) & (Gc[:, None] >= Ng[None] + 0.5 * S["ring_m"])
        near &= ok[:, None]
        par = np.full(len(Pc), -1, np.int64)
        via = np.full(len(Pc), -1, np.int64)
        I, J = np.nonzero(near)
        if not len(I):
            return par, via
        o = np.lexsort((D[I, J], -Nr[J], I))
        I, J = I[o], J[o]
        first = np.r_[0, np.flatnonzero(I[1:] != I[:-1]) + 1]
        rank = np.arange(len(I)) - np.repeat(first, np.diff(np.r_[first, len(I)]))
        m = rank < PARENT_TRIES
        I, J = I[m], J[m]
        gnode = np.array(self.gv["node"])
        go, gR, gth = np.array(self.gv["o"]), np.array(self.gv["R"]), np.array(self.gv["th"])
        order = np.argsort(gnode, kind="stable")
        starts = np.searchsorted(gnode[order], np.arange(len(self.nodes)))
        ends = np.searchsorted(gnode[order], np.arange(len(self.nodes)), side="right")
        cnt = ends[J] - starts[J]
        rows = np.repeat(np.arange(len(I)), cnt)
        offs = np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        vid = order[np.repeat(starts[J], cnt) + offs]
        d = Pc[I[rows]] - go[vid]
        c = np.einsum("nk,nkj->nj", d, gR[vid])
        z = -c[:, 2]
        th = gth[vid]
        inside = (z > 1e-9) & (np.abs(c[:, 0]) <= th * z) & (np.abs(c[:, 1]) <= th / (16 / 9) * z)
        pok = np.bincount(rows, weights=inside, minlength=len(I)) > 0
        vfirst = np.full(len(I), -1, np.int64)
        r_in = rows[inside]
        u, fi = np.unique(r_in, return_index=True)
        vfirst[u] = vid[inside][fi]
        P = np.array([n["pos"] for n in self.nodes])
        idx = np.flatnonzero(pok)
        if len(idx):
            pok[idx] = los_free(self.g, P[J[idx]], Pc[I[idx]])
        v = np.flatnonzero(pok)
        u, fi = np.unique(I[v], return_index=True)
        par[u] = J[v[fi]]
        via[u] = vfirst[v[fi]]
        return par, via

    def pick_food(self, sel, idx, Pc, Tc, gap, need):
        """H8: lazy greedy by food (new cells not claimed by the nodes picked before) under the same-tier gap.
        Returns (picked, low): low = admissible candidates whose food is below their need."""
        f = self.food(sel[idx])
        heap = [(-fv, int(j)) for fv, j in zip(f, idx)]
        heapq.heapify(heap)
        claimed = np.zeros(len(self.covered), bool)
        acc, low = [], []
        while heap:
            nf, j = heapq.heappop(heap)
            if acc:
                a = np.array(acc)
                same = Tc[a] == Tc[j]
                if (np.linalg.norm(Pc[a][same] - Pc[j], axis=1) < gap[j] - 1e-9).any():
                    continue
            fj = float(self.food([sel[j]], claimed)[0])
            if heap and fj < -heap[0][0] - 1e-9:
                heapq.heappush(heap, (-fj, j))
                continue
            if fj < need[j]:
                low.append(j)
                continue
            acc.append(j)
            c, _ = self.fcache[int(sel[j])]
            claimed[c[~self.covered[c]]] = True
        return acc, low

    def pick_views(self, nd, passing):
        """H9: up to node_views_max of the passing views, by the most new cells (marginal); the anchor (the passing
        view overlapping the earlier views most) is kept when no pick reaches min_overlap."""
        S = self.S
        mx, need = S["node_views_max"], self.need_cells(nd["tier"])
        nr = tp.RAYS_W * tp.RAYS_H

        def fresh(e):
            m = ~self.covered[e["cu"]] & ~self.tmp[e["cu"]]
            return int(m.sum()), float(e["ccnt"][m].sum()) / nr

        left, out = list(passing), []
        while left and len(out) < mx:
            gains = [fresh(e)[0] for e in left]
            b = int(np.argmax(gains))
            if gains[b] < need and out:
                break
            e = left.pop(b)
            out.append(e)
            self.tmp[e["cu"]] = True
        for e in out:
            self.tmp[e["cu"]] = False
        if max(e["overlap_frac"] for e in out) < S["min_overlap"]:
            out[-1] = max(passing, key=lambda e: e["overlap_frac"])
        # H3 emits a node's views outward-facing first: keep only the picks that still pass in that order
        o3 = np.r_[nd["out"], 0.0]
        out.sort(key=lambda e: (-float(-e["R"][:, 2] @ o3), e["i"]))
        keep = []
        for e in out:
            n, f = fresh(e)
            if n >= need and f >= S["min_new"]:
                keep.append(e)
                self.tmp[e["cu"]] = True
        for e in keep:
            self.tmp[e["cu"]] = False
        for e in passing:
            if not any(e is x for x in keep):
                e["reason"] = "node max views" if not any(e is x for x in out) else "nothing new"
        return keep

    def node_views(self, nd):
        """Passing views of a fully marched node (H9 min), or (None, reason)."""
        S = self.S
        passing = []
        for e in nd["cand"]:
            self.measure(e)
            if self.rule(e, overlap=False) is None:
                passing.append(e)
        if not passing:
            return None, "nothing new"
        if len(passing) < S["node_views_min"]:
            return None, "few views"
        if max(e["overlap_frac"] for e in passing) < S["min_overlap"]:
            return None, "no overlap"
        return passing, None

    def coarse_cand(self, nd):
        S = self.S
        need = self.need_cells(nd["tier"])
        nd["cand"] = []
        for e in nd["views"]:
            self.measure(e)
            if e["empty"] <= tp.SKY and e["new_cells"] * tp.COARSE_SAFETY >= need and \
                    e["new_frac"] * tp.COARSE_SAFETY >= S["min_new"]:
                nd["cand"].append(e)
        return nd["cand"]

    def shrink(self, nd, k):
        """H2: a node whose passing views do not overlap the earlier views by min_overlap moves back toward its
        parent (SHRINK fractions of the step), on its tier surface, while geo >= parent + ring_m / 2 and every
        placement rule holds. Returns (node, passing views) or None."""
        S, g, F = self.S, self.g, self.field
        if not S["ring_shrink"] or nd["tier"] < 0 or nd.get("relay"):
            return None
        pn = self.nodes[nd["pk"]]
        thr = int(math.ceil(S["clearance_m"] / g.vox))
        gap = S["node_gap"] / self.density(nd["tier"])
        Np = np.array([n["pos"] for n in self.nodes])
        Nt = np.array([n["tier"] for n in self.nodes])
        Nr = np.array([n["ring"] for n in self.nodes])
        dz = nd["tier"] * S["tier_dz_up"]
        for f in SHRINK:
            P = pn["pos"] + f * (nd["pos"] - pn["pos"])
            w = g.walk_at(P[None])[0]
            on_walk = bool(np.isfinite(w))
            if not on_walk:
                w = F.walk_at(P[None])[0]
            if not np.isfinite(w):
                continue
            P = np.array([P[0], P[1], w + S["cam_height"] + dz])
            geo = float(F.at(P)[0])
            if not geo >= pn["geo"] + 0.5 * S["ring_m"]:
                break                                     # a smaller fraction only comes nearer
            q = g.ijk(P[None])
            if not g.inb(q)[0] or g.dist[g.flat(q)][0] < thr:
                continue
            gb = g.ground_below(P[None])[0]
            if on_walk and not np.isfinite(gb):
                gb = w                                    # the walkable ground (build_candidates, stage 8)
            if not (np.isfinite(gb) and P[2] - gb >= S["height_range"][0]):
                continue
            D = np.linalg.norm(Np - P, axis=1)
            if ((D < gap - 1e-9) & (Nt == nd["tier"]) & (Nr == k)).any():
                continue
            J = np.flatnonzero((D < S["ring_m"]) & (Nr <= k - 2))
            if len(J) and los_free(g, np.repeat(P[None], len(J), 0), Np[J]).any():
                continue
            if not los_free(g, pn["pos"], P)[0]:
                continue
            clr = float(g.clearance(P[None], cap=S["clearance_m"] + 0.25)[0])
            if clr < S["clearance_m"] - 1e-6 or g.open_share(P[None])[0] < S["open_min"]:
                continue
            n2 = dict(nd, pos=P, geo=geo, clearance=clr, step=round(float(np.linalg.norm(P - pn["pos"])), 3),
                      shrink=f, hag=S["cam_height"] + dz)
            self.make_views(n2, tp.node_layout(n2["fov"], S))
            self.march_views(n2["views"], lo=True)
            self.march_views(self.coarse_cand(n2))
            passing, why = self.node_views(n2)
            if passing:
                return n2, passing
        return None

    def grow_ring(self, k):
        S, g, C = self.S, self.g, self.C
        st = {"ring": k, "pool": 0, "admissible": 0, "placed": 0, "placed_tiers": {}, "nodes": 0, "tiers": {},
              "views": 0, "relays": 0, "low_food": 0, "shrunk": 0, "dropped": {}}
        self.rings.append(st)
        sel = np.flatnonzero((C["ring"] == k) & ~C["used"])
        st["pool"] = int(len(sel))
        if not len(sel):
            return 0, None
        C["used"][sel] = True                          # a candidate is considered in its ring only
        Pc, Tc, Gc, Hc = C["pos"][sel], C["tier"][sel], C["geo"][sel], C["hag"][sel]
        Np = np.array([n["pos"] for n in self.nodes])
        Nt = np.array([n["tier"] for n in self.nodes])
        Nr = np.array([n["ring"] for n in self.nodes])
        D = np.linalg.norm(Pc[:, None] - Np[None], axis=2)
        gap = np.array([S["node_gap"] / self.density(t) for t in Tc])
        need = np.array([self.need_cells(t) for t in Tc])
        ok = ~((D < gap[:, None] - 1e-9) & (Tc[:, None] == Nt[None])).any(1)
        I, J = np.nonzero((D < S["ring_m"]) & (Nr[None] <= k - 2) & ok[:, None])   # H6 (c) at placement
        if len(I):
            bad = np.unique(I[los_free(g, Pc[I], Np[J])])
            ok[bad] = False
            st["dropped"]["sees an older ring"] = int(len(bad))
        par, via = self.parents(Pc, Gc, D, ok, k)
        ok &= par >= 0
        idx = np.flatnonzero(ok)
        clr = np.zeros(len(sel))
        if len(idx):                                   # exact clearance and open share before the food pick
            clr[idx] = g.clearance(Pc[idx], cap=S["clearance_m"] + 0.25)
            good = clr[idx] >= S["clearance_m"] - 1e-6
            if good.any():
                opn = np.zeros(len(idx))
                opn[good] = g.open_share(Pc[idx[good]])
                good &= opn >= S["open_min"]
            st["dropped"]["invalid"] = int((~good).sum())
            idx = idx[good]
        st["admissible"] = int(len(idx))
        acc, low = self.pick_food(sel, idx, Pc, Tc, gap, need) if len(idx) else ([], [])
        st["low_food"] = len(low)
        relay = {}
        if low:
            Nall = np.vstack([Np, Pc[acc]]) if acc else Np
            rel = self.find_relays(k, sel[np.array(low)], Nall)
            loc = {int(sel[j]): j for j in low}
            racc = []
            for gi, (tg, fv) in sorted(rel.items(), key=lambda x: -x[1][1]):
                j = loc[gi]
                a = np.array(acc + racc, np.int64)
                if len(a):
                    same = Tc[a] == Tc[j]
                    if (np.linalg.norm(Pc[a][same] - Pc[j], axis=1) < gap[j] - 1e-9).any():
                        continue
                racc.append(j)
                relay[j] = C["pos"][tg]
            acc = acc + racc
            st["relays_found"] = len(racc)
        acc = np.array(acc, np.int64)
        st["placed"] = int(len(acc))
        for t in Tc[acc]:
            st["placed_tiers"][int(t)] = st["placed_tiers"].get(int(t), 0) + 1
        if not len(acc):
            return 0, None
        root = self.nodes[0]
        h0 = math.radians(root["heading"])
        az = (np.arctan2(Pc[acc, 1] - root["pos"][1], Pc[acc, 0] - root["pos"][0]) - h0) % (2 * math.pi)
        o = np.argsort(az, kind="stable")
        new = []
        for i, a_ in zip(acc[o], az[o]):
            pn = self.nodes[par[i]]
            u = Pc[i][:2] - pn["pos"][:2]
            if np.linalg.norm(u) < 1e-6:
                u = Pc[i][:2] - root["pos"][:2]
            if np.linalg.norm(u) < 1e-6:
                u = np.array([math.cos(h0), math.sin(h0)])
            depth = pn["depth"] + 1
            nd = {"id": None, "parent": pn["id"], "pk": int(par[i]), "depth": depth, "pos": Pc[i].copy(),
                  "real": False, "heading": math.degrees(math.atan2(u[1], u[0])), "out": u / np.linalg.norm(u),
                  "fov": tp.fov_for_depth(S["fov_schedule"], depth, self.photo_hfov), "clearance": float(clr[i]),
                  "hag": float(Hc[i]), "step": round(float(D[i, par[i]]), 3), "tier": int(Tc[i]), "ring": k,
                  "geo": float(Gc[i]), "az": float(math.degrees(a_)), "via_view": None, "via_gv": int(via[i]),
                  "relay": i in relay}
            vv = via[i]
            if vv >= 0:
                nd["via_view"] = f"{pn['id']}-{self._gv_dir(vv)}"
            if nd["relay"]:                            # H8: one forward view, toward the food beyond
                d = relay[i] - Pc[i]
                nd["heading"] = math.degrees(math.atan2(d[1], d[0]))
                pitch = float(np.clip(math.degrees(math.atan2(d[2], max(1e-6, np.hypot(d[0], d[1])))), -45, 45))
                self.make_views(nd, [("F", 0.0, pitch if abs(pitch) > 10 else 0.0, nd["fov"])])
            else:
                self.make_views(nd, tp.node_layout(nd["fov"], S))
            new.append(nd)
        self.march_views([e for nd in new for e in nd["views"]], lo=True)
        added = 0
        drop = st["dropped"]
        for b in range(0, len(new), BATCH):
            batch = new[b:b + BATCH]
            todo = []
            for nd in batch:
                if nd["relay"]:
                    nd["cand"] = list(nd["views"])
                else:
                    self.coarse_cand(nd)
                todo += nd["cand"]
            self.march_views(todo)
            for nd in batch:
                if nd["relay"]:
                    e = nd["views"][0]
                    self.measure(e)
                    if e["empty"] > tp.SKY:
                        drop["relay sky"] = drop.get("relay sky", 0) + 1
                        continue
                    pick = [e]
                else:
                    passing, why = self.node_views(nd)
                    if why == "no overlap":
                        sh = self.shrink(nd, k)
                        if sh:
                            nd, passing = sh
                            why = None
                            st["shrunk"] += 1
                    if why:
                        drop[why] = drop.get(why, 0) + 1
                        continue
                    pick = self.pick_views(nd, passing)
                    if len(pick) < S["node_views_min"]:
                        drop["few views"] = drop.get("few views", 0) + 1
                        continue
                if len(self.nodes) >= S["max_nodes"]:
                    return added, f"node cap {S['max_nodes']}: ring {k} cut at azimuth {nd['az']:.0f} deg"
                out = np.r_[nd["out"], 0.0]
                pick.sort(key=lambda e: (-float(-e["R"][:, 2] @ out), e["i"]))   # outward-facing first
                nd["k"], nd["id"], nd["real"] = len(self.nodes), f"N{len(self.nodes)}", True
                nd["anchor"] = max(pick, key=lambda e: e["overlap_frac"])["dir"]
                for e in nd["views"]:
                    e["node"] = nd
                self.nodes.append(nd)
                st["nodes"] += 1
                st["relays"] += int(nd["relay"])
                st["tiers"][nd["tier"]] = st["tiers"].get(nd["tier"], 0) + 1
                for e in pick:
                    if self.n_gen >= self.budget:
                        self.cut = {"ring": k, "azimuth_deg": round(nd["az"], 1), "node": nd["id"]}
                        msg = f"view safety cap {tp.MAX_VIEWS_SAFETY}"
                        return added, f"{msg}: ring {k} cut at azimuth {nd['az']:.0f} deg (node {nd['id']})"
                    self.measure(e)
                    r = None if nd["relay"] and e["empty"] <= tp.SKY else self.rule(e, overlap=False)
                    if r:
                        e["reason"] = r
                        continue
                    self.generate(e)
                    added += 1
                    st["views"] += 1
                if self.coverage() >= S["target_coverage"]:
                    return added, f"target coverage {S['target_coverage']:.2f} reached"
        return added, None

    def _gv_dir(self, vid):
        """dir of a generated view by its index in ``gv`` (for via_view)."""
        k = self.gv["node"][vid]
        R = self.gv["R"][vid]
        for e in self.nodes[k]["views"]:
            if e["R"] is R:
                return e["dir"]
        return "?"

    # ------------------------------------------------------------ retraction (H10)
    def seers(self):
        """Per node index (not the trunk): the generated views (gv index) of nodes of earlier rings and smaller geo
        whose frustum holds the node within max_dist with a free line of sight."""
        S = self.S
        P = np.array([n["pos"] for n in self.nodes])
        Nr = np.array([n["ring"] for n in self.nodes])
        Ng = np.array([n["geo"] for n in self.nodes])
        go, gR, gth = np.array(self.gv["o"]), np.array(self.gv["R"]), np.array(self.gv["th"])
        gn = np.array(self.gv["node"])
        d = P[:, None] - go[None]
        c = np.einsum("mnk,nkj->mnj", d, gR)
        z = -c[..., 2]
        inside = (z > 1e-9) & (np.abs(c[..., 0]) <= gth * z) & (np.abs(c[..., 1]) <= gth / (16 / 9) * z)
        inside &= (np.linalg.norm(d, axis=2) <= S["max_dist"]) & (Nr[gn][None] < Nr[:, None])
        inside &= Ng[gn][None] < Ng[:, None]
        inside[0] = False
        I, J = np.nonzero(inside)
        if len(I):
            ok = los_free(self.g, go[J], P[I])
            I, J = I[ok], J[ok]
        out = {int(i): [] for i in range(1, len(P))}
        for i, j in zip(I.tolist(), J.tolist()):
            out[i].append(j)
        return out

    def prune(self):
        S = self.S
        gen = self.gv.get("e", [])
        n = len(gen)
        mc = S["prune_min_cells"] or 2 * S["min_new_cells"]
        info = {"views_before": n, "coverage_before": round(self.coverage(), 4), "nodes_before": len(self.nodes),
                "prune_min_cells": mc}
        seers = self.seers()
        unseen = [k for k, v in seers.items() if not v]
        if S["prune"]:
            kept, ov0, ov1 = prune_order([(e["hu"], e["hcnt"]) for e in gen], [e["cu"] for e in gen],
                                         [e["nhit"] for e in gen], mc, S["min_overlap"],
                                         fixed=[j for j, e in enumerate(gen) if e["photo"]],
                                         node_of=[e["node"]["k"] for e in gen],
                                         seers={k: v for k, v in seers.items() if v})
        else:
            kept = np.ones(n, bool)
            ov0 = ov1 = np.array([e["overlap_frac"] for e in gen], np.float64)
        # S16e K1: the budget counts kept views only; the excess is cut from the end of the wave order (whole outer
        # rings first, then the last ring by azimuth from its end), so H3 / H6 hold by construction. A kept node's
        # parent and seers belong to earlier rings, hence to the kept prefix.
        kb = int(kept.sum())
        cut = np.zeros(n, bool)
        self.budget_info = {"max_views": self.max_keep, "views_grown": n, "views_kept_before_budget": kb,
                            "views_cut_by_budget": 0, "rings_cut_whole": [], "cut": None}
        if 0 < self.max_keep < kb:
            idx = np.flatnonzero(kept)
            cut[idx[self.max_keep:]] = True
            kept &= ~cut
            ring_of = np.array([e["node"]["ring"] for e in gen])
            r_cut = sorted(set(ring_of[cut].tolist()))
            whole = [r for r in r_cut if not (kept & (ring_of == r)).any()]
            nd = gen[idx[self.max_keep]]["node"]
            self.cut = {"ring": int(nd["ring"]), "azimuth_deg": round(nd["az"], 1), "node": nd["id"],
                        "partial": int(nd["ring"]) not in whole}
            self.budget_info.update(views_cut_by_budget=int(cut.sum()), rings_cut_whole=[int(r) for r in whole],
                                    cut=self.cut)
            self.stop = (f"view budget {self.max_keep} (kept views): rings {whole} cut whole; ring {nd['ring']} cut at "
                         f"azimuth {nd['az']:.0f} deg (node {nd['id']}); the wave grew {n} views and stopped: "
                         f"{self.stop}")
        for j, e in enumerate(gen):
            if cut[j]:
                e["budget_from"], e["order"], e["reason"] = e["order"], None, "budget"
            elif not kept[j]:
                e["pruned_from"], e["order"], e["reason"] = e["order"], None, "pruned"
        alive = np.zeros(len(self.nodes), bool)
        alive[0] = True
        for j, e in enumerate(gen):
            if kept[j]:
                alive[e["node"]["k"]] = True
        kgen = [e for j, e in enumerate(gen) if kept[j]]
        for o, e in enumerate(kgen, 1):
            e["order"] = o
        # re-parent: a kept node whose parent was dropped, or whose via view was pruned, takes the kept seer of the
        # highest ring (then nearest) as parent
        repar = 0
        for k, nd in enumerate(self.nodes):
            if k == 0 or not alive[k]:
                continue
            pk, vg = nd["pk"], nd.get("via_gv", -1)
            if alive[pk] and (vg < 0 or kept[vg]):
                continue
            ks = [j for j in seers.get(k, []) if kept[j]]
            if not ks:
                continue
            j = max(ks, key=lambda j: (self.nodes[self.gv["node"][j]]["ring"],
                                       -float(np.linalg.norm(self.gv["o"][j] - nd["pos"]))))
            pn = self.nodes[self.gv["node"][j]]
            nd["pk"], nd["parent"], nd["via_gv"] = pn["k"], pn["id"], j
            nd["via_view"] = f"{pn['id']}-{self._gv_dir(j)}"
            repar += 1
        lost = [self.nodes[k]["id"] for k in range(1, len(self.nodes))
                if alive[k] and seers.get(k) and not any(kept[j] for j in seers[k])]
        self.pruned_nodes = [nd for k, nd in enumerate(self.nodes) if not alive[k]]
        self.nodes = [nd for k, nd in enumerate(self.nodes) if alive[k]]
        # coverage and curve over the kept views
        self.covered[:] = False
        self.known[:] = False
        first = np.full(len(self.covered), np.iinfo(np.int64).max, np.int64)
        for o, e in enumerate(kgen, 1):
            self.known[e["hu"]] = True
            c = e["cu"][~self.covered[e["cu"]]]
            self.covered[c] = True
            first[c] = o
        self.n_cov = int((self.covered & self.g.reach).sum())
        self.n_surf_cov = int(self.covered.sum())
        self.n_gen = len(kgen)
        gain = np.bincount(first[self.covered & self.g.reach], minlength=len(kgen) + 1)[1:]
        cum = np.cumsum(gain)
        self.curve = [[o, round(float(cum[o - 1]) / max(1, self.n_reach), 5)] for o in range(1, len(kgen) + 1)]
        info.update({"views_after": len(kgen), "coverage_after": round(self.coverage(), 4),
                     "nodes_after": len(self.nodes), "nodes_dropped": [nd["id"] for nd in self.pruned_nodes],
                     "views_pruned": int((~kept & ~cut).sum()), "reparented": repar,
                     "nodes_without_seer_before": len(unseen), "nodes_lost_seer": lost,
                     "overlap_below_min_before": int((ov0[kept] < S["min_overlap"]).sum()),
                     "overlap_below_min_after": int((ov1[kept] < S["min_overlap"]).sum())})
        self.prune_info = info
        self.log.append(f"prune: {n} -> {len(kgen)} views, coverage {info['coverage_before']} -> "
                        f"{info['coverage_after']}, nodes {info['nodes_before']} -> {info['nodes_after']}")

    # ------------------------------------------------------------ the run
    def run(self, photo_pose):
        S = self.S
        c2w = np.asarray(photo_pose.get("c2w", np.eye(4)), np.float64)
        p0 = np.asarray(photo_pose.get("position", c2w[:3, 3]), np.float64)
        f = -c2w[:3, 2]
        heading = float(photo_pose.get("heading", tp.heading_of(f) if np.hypot(f[0], f[1]) > 1e-6 else 0.0))
        pitch = float(photo_pose.get("pitch", math.degrees(math.asin(np.clip(f[2], -1, 1)))))
        hfov = float(photo_pose.get("hfov", 60.0))
        pos, clr, hag, how = self.place_trunk(p0)
        self.trunk_moved = float(np.linalg.norm(pos - p0))
        self.trunk_moved_xy = float(np.linalg.norm(pos[:2] - p0[:2]))
        self.photo_position, self.trunk_how, self.photo_hfov = p0, how, hfov
        self.log.append(f"trunk: {how}; moved {self.trunk_moved:.2f} m")
        self.field = cached_field(self.g, pos, S)
        root = {"id": "N0", "k": 0, "pk": -1, "parent": None, "depth": 0, "via_view": None, "pos": pos,
                "heading": heading, "fov": tp.fov_for_depth(S["fov_schedule"], 0, hfov), "hag": hag, "step": None,
                "real": True, "tier": 0, "ring": 0, "geo": float(self.field.at(pos)[0]), "az": 0.0,
                "clearance": float(self.g.clearance(pos[None])[0]), "relay": False}
        self.nodes.append(root)
        self.grow_trunk(root, photo=(pitch, hfov))
        self.build_candidates()
        self.stop = self.wave()
        if S["prune"] or self.max_keep > 0:
            self.prune()
        self.finalize()
        return self

    def finalize(self):
        kept = self.nodes
        self.nodes = kept + self.pruned_nodes          # dropped nodes' views stay in tree.json ("pruned")
        super().finalize()
        self.nodes = kept

    def wave(self):
        S = self.S
        top = int(self.C["ring"].max()) if len(self.C["ring"]) else 0
        k = 1
        while True:
            if self.n_gen >= self.budget:
                return f"view safety cap {tp.MAX_VIEWS_SAFETY}: after ring {k - 1}"
            if self.coverage() >= S["target_coverage"]:
                return f"target coverage {S['target_coverage']:.2f} reached"
            if k > top:
                return f"no candidates beyond ring {k - 1}"
            added, stop = self.grow_ring(k)
            if stop:
                return stop
            # a ring over ground the earlier rings already saw adds nothing, yet the rings behind it may (a plain
            # before a trench): stop only when the empty rings span max_dist, past which no node can be a parent
            empty = 0 if added else empty + 1 if k > 1 else 1
            if empty * S["ring_m"] >= S["max_dist"] - 1e-9:
                return (f"rings {k - empty + 1}..{k} added no view (each needs >= {S['min_new_cells']} new cells / "
                        f"tier density and >= {S['min_new']:.0%} of its rays)")
            k += 1

    def info(self):
        tiers = {}
        for n in self.nodes:
            tiers[n["tier"]] = tiers.get(n["tier"], 0) + 1
        placed = {}
        for r in self.rings:
            for t, c in r["placed_tiers"].items():
                placed[t] = placed.get(t, 0) + c
        return {"rings": len(self.rings), "ring_stats": self.rings, "nodes_per_tier": tiers,
                "placed_per_tier": placed, "candidates": int(len(self.C["geo"])), "cand_step_m": self.C["step"],
                "field": self.field.info, "cut": self.cut, "relays": [n["id"] for n in self.nodes if n.get("relay")],
                "shrunk": {n["id"]: n["shrink"] for n in self.nodes if n.get("shrink")},
                "food_spheres": len(self.fcache), "prune": self.prune_info, "budget": self.budget_info,
                "pruned_nodes": [{"id": n["id"], "position": np.round(n["pos"], 4).tolist(), "ring": n["ring"],
                                  "tier": n["tier"], "geo_dist": round(n["geo"], 3), "parent": n["parent"]}
                                 for n in self.pruned_nodes],
                "gap_m": {str(t): self.S["node_gap"] / self.density(t)
                          for t in range(-self.S["tiers_down"], self.S["tiers_up"] + 1)},
                "coverage_surface": round(self.n_surf_cov / max(1, int(self.g.surf.sum())), 4)}
