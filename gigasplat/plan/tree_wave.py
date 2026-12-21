"""S16d H2-H4 (docs/wip/growth-tree-s16.md): the wave planner. The trunk closes its sphere; then rings of geodesic
distance (``ring_m``) from the trunk are generated one after the other, in every direction at once, each ring as one
sweep by azimuth around the trunk; a node's views are consecutive, outward-facing first. Height tiers: tier 0 at
``cam_height`` over the walkable ground, up tiers at + k x ``tier_dz_up``, down tiers at - k x ``tier_dz_down`` where
free space continues down (over drops). ``plan`` uses this when ``growth`` is "wave" (the default)."""
from __future__ import annotations

import math

import numpy as np

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import band_of, geo_field, los_free

PARENT_TRIES = 6        # per candidate: the parents tried (highest ring first, then nearest)
BATCH = 8               # nodes whose views are marched in one call
_FIELDS = {}


def cached_field(grid, src, S):
    """H1 field per grid and trunk position (the live panel re-plans on the same grid)."""
    key = (id(grid), tuple(np.round(np.asarray(src, np.float64), 3)), band_of(S))
    if key not in _FIELDS:
        if len(_FIELDS) >= 4:
            _FIELDS.pop(next(iter(_FIELDS)))
        _FIELDS[key] = geo_field(grid, src, S)
    return _FIELDS[key]


class WavePlanner(tp._Planner):
    def __init__(self, grid, S):
        super().__init__(grid, S)
        self.reach = grid.surf          # new cells count over every surface cell: up tiers see tops the probes miss
        self.n_surf_cov = 0
        self.field, self.C, self.rings, self.cut = None, None, [], None
        self.gv = {"o": [], "R": [], "th": [], "node": []}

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
        e["order"], e["reason"] = self.n_gen, None
        self.curve.append([self.n_gen, round(self.n_cov / max(1, self.n_reach), 5)])
        nd = e["node"]
        self.gv["o"].append(e["o"])
        self.gv["R"].append(e["R"])
        self.gv["th"].append(math.tan(math.radians(e["fov"]) / 2))
        self.gv["node"].append(nd["k"])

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
        Z = np.zeros(len(X))
        W = g.walk_at(np.c_[X, Y, Z])
        filled = ~np.isfinite(W)
        W = np.where(filled, F.walk_at(np.c_[X, Y, Z]), W)
        keep = np.isfinite(W)
        base = np.c_[X, Y, W + S["cam_height"]][keep]
        filled = filled[keep]
        thr = int(math.ceil(S["clearance_m"] / g.vox))
        tiers = [0] + list(range(1, S["tiers_up"] + 1)) + [-k for k in range(1, S["tiers_down"] + 1)]
        pos, tier, geo, hag = [], [], [], []
        for t in tiers:
            P = base + [0.0, 0.0, t * S["tier_dz_up"] if t > 0 else t * S["tier_dz_down"]]
            q = g.ijk(P)
            ok = g.inb(q)
            ok[ok] = g.dist[g.flat(q[ok])] >= thr
            gb = np.full(len(P), np.nan)
            gb[ok] = g.ground_below(P[ok])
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
        geo = np.concatenate(geo)
        self.C = {"pos": np.concatenate(pos), "tier": np.concatenate(tier), "geo": geo, "hag": np.concatenate(hag),
                  "ring": np.maximum(1, np.floor(geo / S["ring_m"])).astype(np.int64),
                  "used": np.zeros(len(geo), bool), "step": step}

    # ------------------------------------------------------------ one ring (H2, H3)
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

    def grow_ring(self, k):
        S, g, C = self.S, self.g, self.C
        st = {"ring": k, "pool": 0, "admissible": 0, "placed": 0, "placed_tiers": {}, "nodes": 0, "tiers": {},
              "views": 0, "dropped": {}}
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
        ok = ~((D < gap[:, None] - 1e-9) & (Tc[:, None] == Nt[None])).any(1)
        I, J = np.nonzero((D < S["ring_m"]) & (Nr[None] <= k - 2) & ok[:, None])   # H6 (c) at placement
        if len(I):
            bad = np.unique(I[los_free(g, Pc[I], Np[J])])
            ok[bad] = False
            st["dropped"]["sees an older ring"] = int(len(bad))
        par, via = self.parents(Pc, Gc, D, ok, k)
        ok &= par >= 0
        st["admissible"] = int(ok.sum())
        idx = np.flatnonzero(ok)
        idx = idx[np.argsort(np.abs(Gc[idx] - (k + 0.5) * S["ring_m"]) + 0.01 * np.abs(Tc[idx]), kind="stable")]
        acc = []
        for i in idx:                                  # spread node_gap / density apart within the tier
            if acc:
                a = np.array(acc)
                same = Tc[a] == Tc[i]
                if (np.linalg.norm(Pc[a][same] - Pc[i], axis=1) < gap[i] - 1e-9).any():
                    continue
            acc.append(i)
        acc = np.array(acc, np.int64)
        st["placed"] = int(len(acc))
        for t in Tc[acc]:
            st["placed_tiers"][int(t)] = st["placed_tiers"].get(int(t), 0) + 1
        if not len(acc):
            return 0, None
        clr = g.clearance(Pc[acc], cap=S["clearance_m"] + 0.25)
        good = clr >= S["clearance_m"] - 1e-6
        if good.any():
            opn = np.zeros(len(acc))
            opn[good] = g.open_share(Pc[acc[good]])
            good &= opn >= S["open_min"]
        st["dropped"]["invalid"] = int((~good).sum())
        acc, clr = acc[good], clr[good]
        root = self.nodes[0]
        h0 = math.radians(root["heading"])
        az = (np.arctan2(Pc[acc, 1] - root["pos"][1], Pc[acc, 0] - root["pos"][0]) - h0) % (2 * math.pi)
        o = np.argsort(az, kind="stable")
        new = []
        for i, c_, a_ in zip(acc[o], clr[o], az[o]):
            pn = self.nodes[par[i]]
            u = Pc[i][:2] - pn["pos"][:2]
            if np.linalg.norm(u) < 1e-6:
                u = Pc[i][:2] - root["pos"][:2]
            if np.linalg.norm(u) < 1e-6:
                u = np.array([math.cos(h0), math.sin(h0)])
            depth = pn["depth"] + 1
            nd = {"id": None, "parent": pn["id"], "depth": depth, "pos": Pc[i].copy(), "real": False,
                  "heading": math.degrees(math.atan2(u[1], u[0])), "out": u / np.linalg.norm(u),
                  "fov": tp.fov_for_depth(S["fov_schedule"], depth, self.photo_hfov), "clearance": float(c_),
                  "hag": float(Hc[i]), "step": round(float(D[i, par[i]]), 3), "tier": int(Tc[i]), "ring": k,
                  "geo": float(Gc[i]), "az": float(math.degrees(a_)), "via_view": None}
            vv = via[i]
            if vv >= 0:
                nd["via_view"] = f"{pn['id']}-{self._gv_dir(vv)}"
            self.make_views(nd, tp.node_layout(nd["fov"], S))
            new.append(nd)
        self.march_views([e for nd in new for e in nd["views"]], lo=True)
        added = 0
        drop = st["dropped"]
        for b in range(0, len(new), BATCH):
            batch = new[b:b + BATCH]
            todo = []
            for nd in batch:
                need = self.need_cells(nd["tier"])
                nd["cand"] = []
                for e in nd["views"]:
                    self.measure(e)
                    if e["empty"] <= tp.SKY and e["new_cells"] * tp.COARSE_SAFETY >= need and \
                            e["new_frac"] * tp.COARSE_SAFETY >= S["min_new"]:
                        nd["cand"].append(e)
                todo += nd["cand"]
            self.march_views(todo)
            for nd in batch:
                passing = []
                for e in nd["cand"]:
                    self.measure(e)
                    if self.rule(e, overlap=False) is None:
                        passing.append(e)
                if not passing:
                    drop["nothing new"] = drop.get("nothing new", 0) + 1
                    continue
                if max(e["overlap_frac"] for e in passing) < S["min_overlap"]:
                    drop["no overlap"] = drop.get("no overlap", 0) + 1
                    continue
                if len(self.nodes) >= S["max_nodes"]:
                    return added, f"node cap {S['max_nodes']}: ring {k} cut at azimuth {nd['az']:.0f} deg"
                out = np.r_[nd["out"], 0.0]
                passing.sort(key=lambda e: (-float(-e["R"][:, 2] @ out), e["i"]))   # outward-facing first
                nd["k"], nd["id"], nd["real"] = len(self.nodes), f"N{len(self.nodes)}", True
                nd["anchor"] = max(passing, key=lambda e: e["overlap_frac"])["dir"]
                self.nodes.append(nd)
                st["nodes"] += 1
                st["tiers"][nd["tier"]] = st["tiers"].get(nd["tier"], 0) + 1
                for e in passing:
                    if self.n_gen >= self.budget:
                        self.cut = {"ring": k, "azimuth_deg": round(nd["az"], 1), "node": nd["id"]}
                        msg = f"view budget {S['max_views']}" if S["max_views"] > 0 else \
                            f"view safety cap {tp.MAX_VIEWS_SAFETY}"
                        return added, f"{msg}: ring {k} cut at azimuth {nd['az']:.0f} deg (node {nd['id']})"
                    self.measure(e)
                    r = self.rule(e, overlap=False)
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
        root = {"id": "N0", "k": 0, "parent": None, "depth": 0, "via_view": None, "pos": pos, "heading": heading,
                "fov": tp.fov_for_depth(S["fov_schedule"], 0, hfov), "hag": hag, "step": None, "real": True,
                "tier": 0, "ring": 0, "geo": float(self.field.at(pos)[0]), "az": 0.0,
                "clearance": float(self.g.clearance(pos[None])[0])}
        self.nodes.append(root)
        self.grow_trunk(root, photo=(pitch, hfov))
        self.build_candidates()
        self.stop = self.wave()
        self.finalize()
        return self

    def wave(self):
        S = self.S
        top = int(self.C["ring"].max()) if len(self.C["ring"]) else 0
        k = 1
        while True:
            if self.n_gen >= self.budget:
                return f"view budget {S['max_views']}: after ring {k - 1}" if S["max_views"] > 0 else \
                    f"view safety cap {tp.MAX_VIEWS_SAFETY}"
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
                "field": self.field.info, "cut": self.cut,
                "gap_m": {str(t): self.S["node_gap"] / self.density(t)
                          for t in range(-self.S["tiers_down"], self.S["tiers_up"] + 1)},
                "coverage_surface": round(self.n_surf_cov / max(1, int(self.g.surf.sum())), 4)}
