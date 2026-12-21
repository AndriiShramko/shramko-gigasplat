"""S18 mould planner on the viewer measure (docs/wip/growth-tree-s16.md, "Decisions S18", V1-V4).

``ViewerMould`` is the S17 mould (``mould_plan.MouldPlanner``: stations, bands, rounds, the Atlas gate, generations,
the budget) with the objective moved from the 20 m reach cells to the viewer measure of ``viewer_cover`` (lane
s17-calib, M1-M3). ``tree_plan.plan`` uses it when ``growth`` is "mould" and ``objective`` is "viewer" (the default);
``objective = "reach"`` keeps the S17 planner.

- V1 targets: the surface a viewer sees from the M1 zone of the trunk, at eye height plus the ``tiers_up`` layers,
  need x 2 (``viewer_cover.NEED_FACTOR``) at the Atlas output width 1,280 x 720 px. A uniform sample of at most
  ``VIEWER_SAMPLE`` targets (seed 0) carries the plan; weights are the viewers' solid angles, as shares of the total.
  Gain of a view = the weight of the targets it newly covers + the weight of covered targets that get their first good
  pair from it (11.25-45 deg, Smith 2018), in ``GAIN_UNITS`` per total weight; growth stops under ``min_gain_weight``.
- Covered, for planning: in the frustum (2 % border), GSD at 1,280 px within the target's need, incidence <= 75 deg or
  within 30 deg of the viewer's line (the ``viewer_cover`` rules), and visible from the station: no further than the
  station's cube-map depth in its direction + ``VIS_TOL_VOX`` voxels + ``VIS_TOL_REL`` of the distance (ours: one
  6 x 24 x 24 ray cube per station, cached, instead of one ray per target; the report uses ``viewer_cover.evaluate``
  with exact rays).
- Ground (ours): the M1 zone overrides the walk map where it is defined, because a viewer stands where the trunk
  stands (on mexica the walk map is the valley floor and his frame 0 stands on the bridge). The zone grows from the
  photo position when it stands free over a surface that is not under the walk map, else from the S16 trunk.
- V2 FOV: each view direction of a band station is a candidate at every ``VIEW_FOVS`` value up to the station's
  schedule FOV (so schedule 144 offers 90 / 120 / 144 and schedule 120 offers 90 / 120); the default schedule is
  "photo:1,144:*" (``tree_plan.VIEWER_DEFAULTS``) and the trunk's wide views are ``trunk_fill_fov`` (144).
- V4 pruning (``prune_viewer``), sequential as F3: drop the view whose removal costs the least covered-or-paired target
  weight while that cost is under ``prune_min_weight``, recount the views that share its targets, repeat; the photo
  stays; a view whose removal would drop a later view under the Atlas gate stays for good (F3, H10 rule (ii)).
  Pairs are checked among the first ``PRUNE_PAIR_CAP`` covering views of a target (by order).
The Atlas gate (known share of a view's rays, S17b D2) of the coarse candidate casts stays on grid cells cast to
``VIEW_TMAX``; it only pre-filters and ranks.

S18c (docs/wip/growth-tree-s16.md, "Decisions S18c"):
- W1 a view enters only if its known share >= ``mp.GATE`` computed as R4 computes it (``pg.cast_views`` to max_dist,
  RAYS_W x RAYS_H, the share of hitting rays whose cell an earlier view hit), except that a view with fewer than
  ``SKY_HITS`` hitting rays (mostly sky) gets known 0 and never enters. Growth compares against the views of earlier
  rounds only (a subset of its predecessors in the final order, so R4's value is never lower); pruning keeps the gate
  on the same cells; a last exact pass in the final order drops any view still under it.
- W2 spacing uses R7's b: ``pg.spacing`` of ``pg.station_depth`` on the original walk map (not the M1 zone), and the
  spacing rules (E3 0.5 b, F1) rule a station out before its views are scored, each round.
- W3 F1 compares phases: the trunk phase (generations 1..T) is phase 1, the first band generation phase 2.
"""
import copy
import math
import time

import numpy as np

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_cover as vc

VIEW_FOVS = (90.0, 120.0, 144.0)      # V2
VIEWER_SAMPLE = 30_000                # targets that carry the plan (ours)
GAIN_UNITS = 1.0e5                    # gain per total target weight (ours; min_new_cells is set to the floor in these)
VIEW_TMAX = 300.0                     # rays of views and station cubes (the calibration's TMAX)
VIS_N = 24                            # station cube texels per face edge (as the viewer measure)
VIS_TOL_VOX, VIS_TOL_REL = 2.0, 0.08  # ours
GPX_FLOOR = 2.0 * math.tan(math.radians(20.0)) / vc.ATLAS_W   # a station keeps targets a 40 deg frame could resolve
PAIR_OBS = 4                          # camera directions kept per target for the pair test
PRUNE_PAIR_CAP = 8
CACHE_MAX = 600
_LO, _HI = math.cos(math.radians(vc.PAIR_DEG[1])), math.cos(math.radians(vc.PAIR_DEG[0]))
_CH = 500_000


def _unit(v):
    v = np.asarray(v, np.float64)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _take(s0, s1, sel):
    """Concatenated row indices s0[k]..s1[k] for k in ``sel`` and the position in ``sel`` of each."""
    lo, hi = s0[sel], s1[sel]
    cnt = hi - lo
    idx = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))
    return idx.astype(np.int64), np.repeat(np.arange(len(sel)), cnt)


def _good(obs, nobs, u):
    """Rows whose kept camera directions ``obs`` (k x PAIR_OBS x 3, ``nobs`` valid) make a good pair with ``u``."""
    cs = np.einsum("kjd,kd->kj", obs, u)
    have = np.arange(obs.shape[1])[None] < nobs[:, None]
    return ((cs >= _LO) & (cs <= _HI) & have).any(1)


def prune_viewer(tcs, cams, tpos, W, min_w, fixed=None, hits=None, nhit=None, min_overlap=mp.GATE):
    """V4 on views in order (index 0 first). ``tcs[v]`` the target ids view v covers, ``cams[v]`` its centre, ``W`` the
    target weights (shares of the total), ``min_w`` the floor. ``hits[v]`` = (cells, ray counts) and ``nhit[v]`` feed
    the gate rule (None: no gate rule). Returns (kept mask, info)."""
    n = len(tcs)
    kept = np.ones(n, bool)
    if not n:
        return kept, {"steps": 0}
    cams = np.asarray(cams, np.float64).reshape(-1, 3)
    W = np.asarray(W, np.float64)
    tv = np.concatenate([np.full(len(t), i, np.int64) for i, t in enumerate(tcs)])
    tt = np.concatenate([np.asarray(t, np.int64) for t in tcs])
    o = np.lexsort((tv, tt))
    tv, tt = tv[o], tt[o]
    ut, s0 = np.unique(tt, return_index=True)
    s1 = np.r_[s0[1:], len(tt)].astype(np.int64)
    seg = np.repeat(np.arange(len(ut)), s1 - s0)
    Wt = W[ut]
    ncov = (s1 - s0).astype(np.int64)
    ov = np.argsort(tv, kind="stable")
    cut = np.searchsorted(tv[ov], np.arange(n + 1))
    seg_of = [np.unique(seg[ov[cut[i]:cut[i + 1]]]) for i in range(n)]
    ea, eb, es = [], [], []
    mm = np.minimum(ncov, PRUNE_PAIR_CAP)
    for m in range(2, PRUNE_PAIR_CAP + 1):           # good pairs among the first PRUNE_PAIR_CAP covering views
        ks = np.flatnonzero(mm == m)
        if not len(ks):
            continue
        ia, ib = np.triu_indices(m, 1)
        for a in range(0, len(ks), 20000):
            k = ks[a:a + 20000]
            V = tv[s0[k][:, None] + np.arange(m)[None]]
            U = _unit(cams[V] - tpos[ut[k]][:, None])
            G = np.einsum("kid,kjd->kij", U, U)[:, ia, ib]
            r, c = np.nonzero((G >= _LO) & (G <= _HI))
            ea.append(V[r, ia[c]])
            eb.append(V[r, ib[c]])
            es.append(k[r].astype(np.int64))
    ea, eb, es = (np.concatenate(x) if x else np.zeros(0, np.int64) for x in (ea, eb, es))
    e0 = np.searchsorted(es, np.arange(len(ut)))
    e1 = np.searchsorted(es, np.arange(len(ut)), "right")

    def crit(segs):
        """(view, weight): for every target in ``segs`` with a good pair, the views that all its kept pairs use."""
        idx, g = _take(e0, e1, segs)
        al = kept[ea[idx]] & kept[eb[idx]]
        idx, g = idx[al], g[al]
        if not len(idx):
            return np.zeros(0, np.int64), np.zeros(0)
        cnt = np.bincount(g, minlength=len(segs))
        uk, c = np.unique(np.r_[g, g] * n + np.r_[ea[idx], eb[idx]], return_counts=True)
        gk, vk = uk // n, uk % n
        cr = c == cnt[gk]
        return vk[cr], Wt[segs[gk[cr]]]

    def paired_w():
        al = kept[ea] & kept[eb]
        has = np.zeros(len(ut), bool)
        has[es[al]] = True
        return float(Wt[has & (ncov > 0)].sum())

    allseg = np.arange(len(ut))
    one = ncov[seg] == 1
    uniq = np.bincount(tv[one], weights=Wt[seg[one]], minlength=n).astype(np.float64)
    v_, w_ = crit(allseg)
    ploss = np.bincount(v_, weights=w_, minlength=n).astype(np.float64)
    info = {"weight_covered_before": round(float(Wt.sum()), 4), "weight_paired_before": round(paired_w(), 4)}
    gate = hits is not None
    if gate:                                          # tree_wave.prune_order (ii), as mould_plan.prune_sequential
        nh = np.maximum(1, np.asarray(nhit, np.float64))
        hv = np.concatenate([np.full(len(c), i, np.int64) for i, (c, _) in enumerate(hits)])
        hc = np.concatenate([np.asarray(c, np.int64) for c, _ in hits])
        hn = np.concatenate([np.asarray(w, np.float64) for _, w in hits])
        o = np.lexsort((hv, hc))
        hv, hc, hn = hv[o], hc[o], hn[o]
        ucell, start = np.unique(hc, return_index=True)
        end = np.r_[start[1:], len(hc)]
        first = np.repeat(hv[start], end - start)
        ovl = np.bincount(hv, weights=hn * (first < hv), minlength=n)
        hseg = np.split(np.searchsorted(ucell, np.concatenate([np.asarray(c, np.int64) for c, _ in hits])),
                        np.cumsum([len(c) for c, _ in hits])[:-1])

        def gate_loss(v):
            sg = hseg[v]
            idx, rows = _take(start, end, sg)
            m = kept[hv[idx]]
            rows, idx = rows[m], idx[m]
            f_ = np.flatnonzero(np.r_[True, rows[1:] != rows[:-1]])
            sec = f_ + 1
            has2 = np.r_[rows, -1][np.minimum(sec, len(rows))] == rows[f_]
            sel = (hv[idx[f_]] == v) & has2
            return np.bincount(hv[idx[sec[sel]]], weights=hn[idx[sec[sel]]], minlength=n)

    fixm = np.zeros(n, bool)
    fixm[list(fixed or [])] = True
    blocked = np.zeros(n, bool)
    steps = 0
    while True:
        con = uniq + ploss
        cand = np.flatnonzero(kept & ~fixm & ~blocked & (con < min_w - 1e-15))
        if not len(cand):
            break
        v = int(cand[np.lexsort((-cand, con[cand]))[0]])   # the smallest cost; ties: the latest view
        if gate:
            gl = gate_loss(v)
            aff = np.flatnonzero(gl > 0)
            if len(aff) and ((ovl[aff] / nh[aff] >= min_overlap - 1e-12)
                             & ((ovl[aff] - gl[aff]) / nh[aff] < min_overlap - 1e-12)).any():
                blocked[v] = True
                continue
        segs = seg_of[v]
        v0_, w0_ = crit(segs)
        kept[v] = False
        v1_, w1_ = crit(segs)
        ploss += np.bincount(v1_, weights=w1_, minlength=n) - np.bincount(v0_, weights=w0_, minlength=n)
        ncov[segs] -= 1
        lone = segs[ncov[segs] == 1]
        if len(lone):
            idx, g = _take(s0, s1, lone)
            m = kept[tv[idx]]
            np.add.at(uniq, tv[idx[m]], Wt[lone[g[m]]])
        uniq[v] = ploss[v] = 0.0
        if gate:
            ovl -= gl
        steps += 1
    info.update(weight_covered_after=round(float(Wt[ncov > 0].sum()), 4), weight_paired_after=round(paired_w(), 4),
                steps=steps, blocked_by_gate=int(blocked.sum()),
                known_below_gate_after=int((ovl[kept][1:] / nh[kept][1:] < min_overlap - 1e-9).sum()) if gate else None)
    return kept, info


class ViewerMould(mp.MouldPlanner):
    def __init__(self, grid, S):
        super().__init__(copy.copy(grid), S)        # the zone replaces walk on this copy only
        self.ray_tmax = VIEW_TMAX
        self.vis_cache = {}
        self.vinfo = {}
        self.tW = np.zeros(0)
        self.g0 = grid                                # the original walk map: R7's b (S18c W2)
        self.known4 = np.zeros(len(grid.surf), bool)  # W1: cells hit by R4's casts of the generated views
        self.known4_prev = np.zeros(len(grid.surf), bool)
        self.trunk_T = None                           # W3: generations of the trunk phase (set when it ends)
        self.prefilter_spacing = True                 # W2
        self.exact_gate_dropped = 0

    # ---------------------------------------------------------------- S18c W1 gate as R4, W2 spacing as R7, W3 phases
    def r4_known(self, c, prev):
        """R4's known share of each row of cells ``c`` (n, RAYS_W x RAYS_H) against the known cells ``prev``; a row
        with fewer than R4's SKY_HITS hitting rays (mostly sky) gets 0 (W1), not R4's 1."""
        c = np.atleast_2d(c)
        h = c >= 0
        n = h.sum(1)
        k = (prev[np.where(h, c, 0)] & h).sum(1)
        return np.where(n < tr.SKY_HITS * c.shape[1], 0.0, k / np.maximum(n, 1))

    def known_frac(self, A, idx):
        kf, hf = super().known_frac(A, idx)
        if "c4" not in A:                             # coarse candidate casts: pre-filter and rank only
            return kf, hf
        return self.r4_known(A["c4"][np.atleast_1d(idx)], self.known4_prev), hf

    def commit_known(self):
        super().commit_known()
        self.known4_prev |= self.known4

    def fill_hits(self, e):
        return e["hu4"], e["hcnt4"], e["nhit4"], 0.0

    def spacing_b(self, P, hag, fov):
        """R7's b: ``pg.spacing`` at ``pg.station_depth`` with the height over the original walk map (``hag`` is
        ignored; the planner's own hag is over the M1 zone)."""
        G = self.g0
        P = np.atleast_2d(np.asarray(P, np.float64))
        D = pg.station_depth(G, P, P[:, 2] - G.walk_at(P), self.S["cam_height"], self.S["max_dist"])
        return pg.spacing(D, fov)

    def node_ok(self, P, T):
        """The mould's test on the zone ground, and the node test ``tp.plan`` makes afterwards (``check_up`` on the
        original walk map: above its walkable ground, or the ground below for down layers and off the map); without
        it a station over the zone but under the original walk map stops the plan (S18c mexica run 1, node 48)."""
        ok = super().node_ok(P, T)
        G = self.g0
        P = np.atleast_2d(np.asarray(P, np.float64))
        w, gb = G.walk_at(P), G.ground_below(P)
        gg = np.where((np.asarray(T) < 0) | ~np.isfinite(w), gb, w)
        with np.errstate(invalid="ignore"):
            return ok & np.isfinite(gg) & (P[:, 2] - gg > 0) & ~(gb >= P[:, 2])

    def phase(self, g):
        g = np.asarray(g)
        if self.trunk_T is None:
            return np.ones_like(g)
        return np.where(g <= self.trunk_T, 1, g - self.trunk_T + 1)

    def candidates(self, trunk_pos, trunk_fov):
        self.trunk_T = int(self.gen_cnt)              # the trunk phase is over when the band stations are laid
        C = super().candidates(trunk_pos, trunk_fov)
        if len(C["pos"]):
            C["b"] = self.spacing_b(C["pos"], None, C["fov"])   # = R7's b at every FOV >= 73.7 (clamped to 0.6 D)
        return C

    def exact_gate(self, gen, kept):
        """W1 in the final order: drop the first non-photo view under the gate, recount, repeat."""
        while True:
            seen = np.zeros(len(self.known4), bool)
            drop = None
            for j in np.flatnonzero(kept):
                e = gen[j]
                if not e["photo"]:
                    kf = 0.0 if e["nhit4"] < tr.SKY_HITS * tp.RAYS_W * tp.RAYS_H else \
                        float(e["hcnt4"][seen[e["hu4"]]].sum()) / max(1, e["nhit4"])
                    if kf < mp.GATE:
                        drop = j
                        break
                seen[e["hu4"]] = True
            if drop is None:
                return kept
            kept[drop] = False
            self.exact_gate_dropped += 1

    # ---------------------------------------------------------------- V1 zone and targets
    def zone_source(self, p0):
        g, S = self.g, self.S
        p = np.asarray(p0, np.float64)
        if not g.occupied(p[None])[0] and g.clearance(p[None])[0] >= S["clearance_m"] - 1e-6:
            gb, w = float(g.ground_below(p[None])[0]), float(g.walk_at(p[None])[0])
            if np.isfinite(gb) and (not np.isfinite(w) or gb >= w - 0.5):
                return p, "the photo position"
        pos, _, _, how = tp._Planner.place_trunk(self, p)
        return pos, f"the S16 trunk ({how})"

    def place_trunk(self, p0):
        g = self.g
        src, how = self.zone_source(p0)
        Z, zst = vc.viewer_zone(g, src)
        fin = np.isfinite(Z)
        g.walk = np.where(fin, Z, g.walk).astype(g.walk.dtype)
        zst.update(source=how)
        self.vinfo["zone"] = zst
        res = super().place_trunk(p0)
        self.setup_targets(Z)
        return res

    def setup_targets(self, Z):
        g, S = self.g, self.S
        t0 = time.perf_counter()
        vps, tier = vc.zone_viewpoints(g, Z, tiers_up=S["tiers_up"], cam_height=S["cam_height"])
        tg = vc.Targets(g, vps, tier)
        sel = np.arange(len(tg))
        if len(tg) > VIEWER_SAMPLE:
            sel = np.sort(np.random.default_rng(0).choice(len(tg), VIEWER_SAMPLE, replace=False))
        w = tg.weight[sel]
        self.tW = w / max(w.sum(), 1e-12)
        self.tpos, self.tnrm, self.tvd = tg.pos[sel], tg.normal[sel], tg.view_dir[sel]
        self.tneed = tg.need[sel] * vc.NEED_FACTOR
        self.tflat = np.linalg.norm(self.tnrm, axis=1) < 1e-6
        T = len(sel)
        self.vis_tmax = float(min(VIEW_TMAX, self.tneed.max() / GPX_FLOOR + 1.0)) if T else VIEW_TMAX
        self.tcov, self.tpair = np.zeros(T, bool), np.zeros(T, bool)
        self.tobs, self.tnobs = np.zeros((T, PAIR_OBS, 3), np.float32), np.zeros(T, np.int64)
        self.vinfo.update(viewpoints=int(len(tg.vps)), dropped_enclosed=tg.dropped_enclosed, targets_all=int(len(tg)),
                          targets_plan=int(T), tiers_up=int(S["tiers_up"]), vis_tmax_m=round(self.vis_tmax, 1), need_factor=vc.NEED_FACTOR,
                          frame=[vc.ATLAS_W, vc.ATLAS_H], fovs=list(VIEW_FOVS),
                          min_gain_weight=S["min_gain_weight"], prune_min_weight=S["prune_min_weight"],
                          seconds_targets=round(time.perf_counter() - t0, 1))

    def station_vis(self, P):
        """Per station (row of P): (target ids, offsets target - station, distances) of the targets it sees that pass
        incidence / line of sight and a 40 deg frame's GSD. Cached by position (1 cm)."""
        g = self.g
        keys = [tuple(np.round(p, 2)) for p in np.asarray(P, np.float64).reshape(-1, 3)]
        miss = list(dict.fromkeys(k for k in keys if k not in self.vis_cache))
        if miss:
            dirs, _ = vc.cube_dirs(VIS_N)
            D = len(dirs)
            cos_inc, cos_los = math.cos(math.radians(vc.INC_DEG)), math.cos(math.radians(vc.LOS_DEG))
            for a in range(0, len(miss), 64):
                Q = np.array(miss[a:a + 64], np.float64)
                # S18b: rays stop at the farthest distance any target can be resolved at (exact: a target further
                # than the first hit is hidden either way, and none passes the GSD test beyond vis_tmax)
                pre = []
                for q in Q:
                    rel = self.tpos - q
                    dist = np.linalg.norm(rel, axis=1)
                    c = np.flatnonzero((GPX_FLOOR * dist <= self.tneed) & (dist > 1e-6))   # cheap tests first
                    r, d = rel[c], dist[c]
                    geo = (self.tflat[c] | (-np.einsum("ij,ij->i", r, self.tnrm[c]) >= cos_inc * d)
                           | (np.einsum("ij,ij->i", r, self.tvd[c]) >= cos_los * d))
                    c, r, d = c[geo], r[geo], d[geo]
                    ti = vc.cube_index(r / d[:, None], VIS_N)
                    pre.append((c, r, d, ti, np.unique(ti)))
                # S18b: only the cube texels that hold a candidate target are cast (the others are never looked up)
                nt = [len(p[4]) for p in pre]
                h, t = g.march(np.repeat(Q, nt, 0), dirs[np.concatenate([p[4] for p in pre])],
                               tmax=getattr(self, "vis_tmax", VIEW_TMAX), maxit=vc.MAXIT)
                self.rays += int(sum(nt))
                depth = np.split(np.where(h >= 0, t, np.inf), np.cumsum(nt)[:-1])
                for j, (c, r, d, ti, ut) in enumerate(pre):
                    dep = depth[j][np.searchsorted(ut, ti)]
                    vis = d <= dep + VIS_TOL_VOX * g.vox + VIS_TOL_REL * d
                    self.vis_cache[miss[a + j]] = (c[vis], r[vis].astype(np.float32), d[vis].astype(np.float32))
        out = [self.vis_cache[k] for k in keys]
        if len(self.vis_cache) > CACHE_MAX:
            for k in list(self.vis_cache)[:len(self.vis_cache) - CACHE_MAX]:
                del self.vis_cache[k]
        return out

    def view_targets(self, O, R, FOV):
        """Target ids each view (centre O, rotation R, horizontal FOV) covers (V1, planning approximation)."""
        O = np.asarray(O, np.float64).reshape(-1, 3)
        Rm = np.array([np.asarray(r, np.float64) for r in R]).reshape(-1, 3, 3)
        st = O + tp.OFFSET * Rm[:, :, 2]                                    # views stand OFFSET ahead of the station
        vis = self.station_vis(st)
        th = np.tan(np.radians(np.asarray(FOV, np.float64)) / 2)
        groups = {}
        for k, v in enumerate(vis):                     # S18b: all views of one station in one product
            groups.setdefault(id(v), []).append(k)
        out = [None] * len(O)
        for ks in groups.values():
            ids, rel, dist = vis[ks[0]]
            ks = np.array(ks)
            Rk = Rm[ks]
            loc = (rel.astype(np.float64) @ Rk.transpose(1, 0, 2).reshape(3, -1)).reshape(len(ids), len(ks), 3)
            loc -= np.einsum("vd,vde->ve", O[ks] - st[ks], Rk)[None]          # (targets, views, 3), one BLAS product
            z = -loc[..., 2]
            t = th[ks][None]
            m = (z > 1e-6) & (np.abs(loc[..., 0]) <= t * (1 - vc.BORDER) * z) \
                & (np.abs(loc[..., 1]) <= t * (1 - vc.BORDER) * vc.ATLAS_H / vc.ATLAS_W * z) \
                & (2 * t / vc.ATLAS_W * dist[:, None] <= self.tneed[ids][:, None])
            m = np.ascontiguousarray(m.T)
            for i, k in enumerate(ks):
                out[k] = ids[m[i]]
        return out

    # ---------------------------------------------------------------- V1 gain on the targets
    def cast_rays(self, O, R, FOV, w, h):
        if (w, h) == (mp.LO_W, mp.LO_H) and len(FOV) > 1 and getattr(self, "share_coarse", True):
            # S18b: coarse rays only feed the gate (known_frac; the viewer gain counts targets): the FOV variants of
            # one direction share the cast of the widest one; the chosen view's own full cast decides admit()
            O = np.asarray(O, np.float64).reshape(-1, 3)
            key = [(tuple(np.round(o, 4)), tuple(np.round(np.asarray(r)[:, 2], 6))) for o, r in zip(O, R)]
            wide = {}
            for i, k in enumerate(key):
                if k not in wide or FOV[i] > FOV[wide[k]]:
                    wide[k] = i
            u = list(wide.values())
            pos = {k: j for j, k in enumerate(wide)}
            A0 = super().cast_rays(O[u], [R[i] for i in u], [FOV[i] for i in u], w, h)
            rep = np.array([pos[k] for k in key], np.int64)
            A = {k: v[rep] for k, v in A0.items()}
            self.coarse_shared = getattr(self, "coarse_shared", 0) + len(O) - len(u)
        else:
            A = super().cast_rays(O, R, FOV, w, h)
        A["o"] = np.asarray(O, np.float64).reshape(-1, 3)
        if (w, h) == (tp.RAYS_W, tp.RAYS_H):          # W1: the cast R4 makes of this view
            A["c4"] = pg.cast_views(self.g, A["o"], [np.asarray(r, np.float64) for r in R], [float(f) for f in FOV],
                                    self.S["max_dist"], self.S["max_incidence"])[0]
        A["tc"] = self.view_targets(A["o"], R, FOV)
        return A

    def gains(self, A, idx):
        idx = np.atleast_1d(np.asarray(idx, np.int64))
        tcl = [A["tc"][i] for i in idx]
        lens = np.array([len(x) for x in tcl], np.int64)
        out = np.zeros(len(idx))
        if not lens.sum():
            return out
        tt = np.concatenate(tcl).astype(np.int64)
        vv = np.repeat(np.arange(len(idx)), lens)
        cv = self.tcov[tt]
        out += np.bincount(vv, weights=self.tW[tt] * ~cv, minlength=len(idx))
        pm = np.flatnonzero(cv & ~self.tpair[tt])
        for a in range(0, len(pm), _CH):
            k = pm[a:a + _CH]
            t2 = tt[k]
            good = _good(self.tobs[t2], self.tnobs[t2], _unit(A["o"][idx[vv[k]]] - self.tpos[t2]))
            out += np.bincount(vv[k], weights=self.tW[t2] * good, minlength=len(idx))
        return out * GAIN_UNITS

    def observe_targets(self, tc, cam):
        tc = np.asarray(tc, np.int64)
        if not len(tc):
            return
        u = _unit(np.asarray(cam, np.float64) - self.tpos[tc])
        cv = self.tcov[tc]
        if cv.any():
            t2 = tc[cv]
            self.tpair[t2[_good(self.tobs[t2], self.tnobs[t2], u[cv])]] = True
        room = self.tnobs[tc] < PAIR_OBS
        t3 = tc[room]
        self.tobs[t3, self.tnobs[t3]] = u[room]
        self.tnobs[t3] += 1
        self.tcov[tc] = True

    def observe(self, A, i):
        r = super().observe(A, i)
        self.observe_targets(A["tc"][i], A["o"][i])
        if "c4" in A:
            c = A["c4"][i]
            self.known4[c[c >= 0]] = True
        return r

    def emit(self, st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=False):
        e = super().emit(st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=photo)
        e["tc"] = np.asarray(A["tc"][i], np.int64)
        c = A["c4"][i]
        e["hu4"], e["hcnt4"] = np.unique(c[c >= 0], return_counts=True)
        e["nhit4"] = int((c >= 0).sum())
        return e

    def coverage(self):
        return float(self.tW[self.tcov].sum()) if len(self.tW) else 0.0

    def run(self, photo_pose):
        keep = self.S["min_new_cells"]
        self.S["min_new_cells"] = int(math.ceil(self.S["min_gain_weight"] * GAIN_UNITS))   # the floor in gain units
        try:
            return super().run(photo_pose)
        finally:
            self.S["min_new_cells"] = keep

    # ---------------------------------------------------------------- V2 FOV candidates
    def band_views(self, C, sts):
        vst, vy, vp, vf = [], [], [], []
        sts = np.asarray(sts, np.int64)
        if len(sts) and len(self.tW) and "pos" in C:     # S18b: a station whose visible unpaired weight is under the floor gets none
            need = float(self.S["min_new_cells"]) / GAIN_UNITS                # (exact: a view's gain is at most it)
            bound = np.array([self.tW[ids[~self.tpair[ids]]].sum() for ids, _, _ in self.station_vis(C["pos"][sts])])
            self.skipped_stations = getattr(self, "skipped_stations", 0) + int((bound < need).sum())
            sts = sts[bound >= need]
        for s in sts:
            fs = [f for f in VIEW_FOVS if f <= float(C["fov"][s]) + 0.5] or [float(C["fov"][s])]
            for y, p in self.layout(int(C["tier"][s])):
                for f in fs:
                    vst.append(s)
                    vy.append(y)
                    vp.append(p)
                    vf.append(f)
        return vst, vy, vp, vf

    # ---------------------------------------------------------------- V4 pruning, output
    def prune_mould(self, gen):
        S = self.S
        self.prune_info = {"views_before": len(gen), "mode": "viewer weight (S18 V4)",
                           "prune_min_weight": S["prune_min_weight"], "coverage_before": round(self.coverage(), 4)}
        if not S["prune"] or not gen:
            return np.ones(len(gen), bool)
        t0 = time.perf_counter()
        kept, info = prune_viewer([e["tc"] for e in gen], [e["o"] for e in gen], self.tpos, self.tW,
                                  S["prune_min_weight"], fixed=[j for j, e in enumerate(gen) if e["photo"]],
                                  hits=[(e["hu4"], e["hcnt4"]) for e in gen], nhit=[e["nhit4"] for e in gen])
        kept = self.exact_gate(gen, kept)
        self.prune_info.update(info, views_pruned=int((~kept).sum()), exact_gate_dropped=self.exact_gate_dropped,
                               seconds=round(time.perf_counter() - t0, 1))
        return kept

    def finalize_mould(self):
        super().finalize_mould()
        kgen = sorted((e for nd in self.nodes for e in nd["views"] if e["order"]), key=lambda e: e["order"])
        self.tcov[:] = False
        self.tpair[:] = False
        self.tnobs[:] = 0
        self.curve = []
        for e in kgen:
            self.observe_targets(e["tc"], e["o"])
            self.curve.append([e["order"], round(self.coverage(), 5)])
        self.prune_info["coverage_after"] = round(self.coverage(), 4)

    def viewer_info(self):
        c = np.array([x for _, x in self.curve]) if self.curve else np.zeros(0)

        def first(q):
            k = np.flatnonzero(c >= q)
            return int(k[0]) + 1 if len(k) else None

        return dict(self.vinfo, coverage_plan=round(self.coverage(), 4),
                    pair_share_plan=round(float(self.tW[self.tpair].sum()), 4) if len(self.tW) else 0.0,
                    views_for_plan={"0.5": first(0.5), "0.6": first(0.6)}, gain_units=GAIN_UNITS,
                    stations_skipped_by_bound=int(getattr(self, "skipped_stations", 0)),
                    coarse_casts_shared=int(getattr(self, "coarse_shared", 0)),
                    trunk_phase_generations=self.trunk_T, exact_gate_dropped=self.exact_gate_dropped,
                    measure="planning approximation (station cube visibility, target sample); R5 / R8 / R9 use "
                            "viewer_cover.tree_measure")
