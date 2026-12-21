"""S17 mould planner (docs/wip/growth-tree-s16.md, "Decisions S17", S1-S9): spreading AND photogrammetry.

- S1 the unit is a view at a station; a station carries 1..``node_views_max`` views (the trunk its wider set).
- S2 stations: a Poisson-disk sample of the valid free 2 m lattice per height layer, radius b(D) / layer density,
  b(D) = (1 - 0.6) 2 D tan(fov / 2) (Pix4D 75 / 60, QGroundControl ``CameraCalc.cc``); two stations that see each
  other are never closer than 0.5 b (checked when a station becomes real).
- S3 layers: 0 at ``cam_height`` over the walkable ground; up layer k at ``cam_height`` 2^k (each no more than double
  the one below, Pix4D), kept where the layer below is not yet ``TOP_MARGIN_M`` above the tallest structure within
  ``TALL_R_M``; up views oblique -45 and nadir (DJI Terra); down layer k over drops at the rim's eye height - k
  ``tier_dz_down`` (kept where that is still ``cam_height`` over its own ground).
- S4 views per station: 8 yaw x pitch (layer 0: +30, 0, -45; up: -45 and nadir; down: 0, -45 and nadir), FOV by the
  schedule at the station's band; score = surface area (rays x t^2) of cells that are new, plus of covered cells that
  get their first good parallax partner (Smith 2018 w1 w3 >= 0.5, i.e. 11.25-45 deg), both weighted by the Koch 2019
  incidence weight. A view from the same spot at the same surface gains 0 (no new cell, no parallax).
- S5 Atlas gate: a view enters only if >= 50 % of its rays that hit something hit cells known before its band.
- S6 order: bands of geodesic distance [g, g + b_bar) from the trunk (b_bar the median ground-layer baseline); inside a
  band lazy greedy (Minoux 1978, keys refreshed every ``REFRESH`` picks, as v2 §2.6) until the best gain is under
  ``min_new_cells``; the band's views are numbered by a continuous azimuth sweep around the trunk (station by
  station), then the band advances.
- S7 budget ``max_views`` counts kept views and cuts at band boundaries (inside the first band that overflows only if
  no whole band fits). H10 pruning is not ported yet.

Scoring and pair rules come from ``photogrammetry`` (copied in form from view-planning-v2b, commit b59bd65); the
geodesic field, ``check_order``, validity and the tree contract v3 from the S16 code (``tree_order``, ``tree_plan``)."""
import heapq
import math

import numpy as np

from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import geo_field, los_free

LO_W, LO_H = 16, 9          # coarse rays that rank candidate views; the chosen view is re-cast at 48 x 27
YAWS = 8
PITCH = {0: (30.0, 0.0, -45.0), 1: (-45.0,), -1: (0.0, -45.0)}
NADIR = -90.0
TOP_MARGIN_M = 2.0          # ours: an up layer is useful until the one below clears the local tops by this
TALL_R_M = 10.0             # ours: "within D": the tallest structure within this radius (median D of the scene ~5-10 m)
GOOD_PAIR = 0.5             # Smith w1 w3 >= 0.5 <=> 11.25..45 deg
REFRESH = 25                # v2 §2.6
GATE = 0.5                  # Atlas: a frame about half known
SKY_HITS = 0.05
OBS_K = pg.PAIR_K
MOULD_DEFAULTS = tp.MOULD_DEFAULTS


def mould_band_top(S):
    """Height of the top up layer over the walkable ground (tree_order.band_of uses it for the mould)."""
    return float(S.get("cam_height", 1.6)) * 2.0 ** int(S.get("tiers_up", 3))


def solid_angle(fov_h, aspect=16 / 9):
    a = math.radians(fov_h) / 2
    b = math.atan(math.tan(a) / aspect)
    return 4.0 * math.asin(math.sin(a) * math.sin(b))


def _shift_max(A, r):
    out = A.copy()
    P = np.pad(A, r, constant_values=-np.inf)
    sx, sy = A.shape
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                out = np.maximum(out, P[r + dx:r + dx + sx, r + dy:r + dy + sy])
    return out


class MouldPlanner(tp._Planner):
    def __init__(self, grid, S):
        super().__init__(grid, S)
        nc = len(grid.surf)
        self.known_prev = np.zeros(nc, bool)
        self.paired = np.zeros(nc, bool)
        self.slot = np.full(nc, -1, np.int64)
        self.obsU = np.zeros((4096, OBS_K, 3), np.float32)
        self.obsQ = np.zeros((4096, OBS_K), np.float32)
        self.nobs = np.zeros(4096, np.int64)
        self.nslot = 0
        self.Sv = dict(S, height_range=[S["height_range"][0], 1.0e4])
        self.vmax = int(S["node_views_max"])
        self.field, self.bands, self.band_w, self.cinfo = None, [], None, {}
        self.chosen = []           # generated view dicts, numbered
        self.order_az = 0.0

    # ---------------------------------------------------------------- validity
    def valid(self, P):
        S0, self.S = self.S, self.Sv
        try:
            return tp._Planner.validate(self, P)[0]
        finally:
            self.S = S0

    def station_depth(self, P, hag):
        """D: the local median depth for layer 0 and down; the height over the ground (Pix4D) for up layers."""
        return pg.station_depth(self.g, P, hag, self.S["cam_height"], self.S["max_dist"])

    # ---------------------------------------------------------------- S2 / S3 stations
    def candidates(self, trunk_pos, trunk_fov):
        g, S = self.g, self.S
        bs = max(1, int(round(2.0 / g.vox)))
        sx, sy = g.shape[0] // bs, g.shape[1] // bs
        ii = np.arange(sx) * bs + bs // 2
        jj = np.arange(sy) * bs + bs // 2
        W = g.walk[np.ix_(ii, jj)].astype(np.float64)
        H = np.where(np.isfinite(g.ground - g.walk), g.ground - g.walk, 0.0)[:sx * bs, :sy * bs]
        H = H.reshape(sx, bs, sy, bs).max(axis=(1, 3))
        tall = _shift_max(H, int(math.ceil(TALL_R_M / (bs * g.vox))))
        X = g.origin[0] + (ii + 0.5) * g.vox
        Y = g.origin[1] + (jj + 0.5) * g.vox
        XX, YY = np.meshgrid(X, Y, indexing="ij")
        fin = np.isfinite(W)
        cam = S["cam_height"]
        pts, tier = [], []
        pts.append(np.c_[XX[fin], YY[fin], W[fin] + cam])
        tier.append(np.zeros(int(fin.sum()), np.int64))
        for k in range(1, S["tiers_up"] + 1):
            m = fin & (cam * 2.0 ** (k - 1) < tall + TOP_MARGIN_M)
            pts.append(np.c_[XX[m], YY[m], W[m] + cam * 2.0 ** k])
            tier.append(np.full(int(m.sum()), k, np.int64))
        Wm = _shift_max(np.where(fin, W, -np.inf), 2)
        for k in range(1, S["tiers_down"] + 1):
            z = Wm + cam - k * S["tier_dz_down"]
            m = fin & np.isfinite(Wm) & (z - W >= cam)
            pts.append(np.c_[XX[m], YY[m], z[m]])
            tier.append(np.full(int(m.sum()), -k, np.int64))
        P = np.concatenate(pts)
        T = np.concatenate(tier)
        ok = self.valid(P)
        P, T = P[ok], T[ok]
        geo = self.field.at(P)
        ok = np.isfinite(geo) & (np.linalg.norm(P - trunk_pos, axis=1) > 0.25)
        P, T, geo = P[ok], T[ok], geo[ok]
        hag = P[:, 2] - g.walk_at(P)
        D = self.station_depth(P, hag)
        deep = tp.fov_for_depth(S["fov_schedule"], 99, trunk_fov)
        b0 = pg.baseline(D, deep)
        bw = float(np.median(b0[T == 0])) if (T == 0).any() else float(np.median(b0))
        band = (np.floor(geo / bw) + 1).astype(np.int64)
        fov = np.array([tp.fov_for_depth(S["fov_schedule"], int(k), trunk_fov) for k in band])
        dens = np.where(T > 0, S["tier_density_up"], np.where(T < 0, S["tier_density_down"], 1.0))
        b = pg.baseline(D, fov)
        r = b / dens
        keep = np.zeros(len(P), bool)
        D_t = float(self.station_depth(trunk_pos[None], [cam])[0])
        b_t = float(pg.baseline(D_t, trunk_fov))
        for t in np.unique(T):
            acc_p, acc_r = ([trunk_pos], [b_t]) if t == 0 else ([], [])
            for i in np.flatnonzero(T == t)[np.argsort(geo[T == t], kind="stable")]:
                if acc_p:
                    d = np.linalg.norm(np.asarray(acc_p) - P[i], axis=1)
                    if (d < np.minimum(r[i], np.asarray(acc_r))).any():
                        continue
                acc_p.append(P[i])
                acc_r.append(r[i])
                keep[i] = True
        self.band_w, self.trunk_b = bw, b_t
        self.cinfo = {"lattice_m": round(bs * g.vox, 3), "points": int(len(ok)), "valid": int(len(P)),
                      "stations": int(keep.sum()), "per_tier": {int(t): int((keep & (T == t)).sum()) for t in np.unique(T)},
                      "band_m": round(bw, 3), "D_median_m": round(float(np.median(D)), 2)}
        k = keep
        return {"pos": P[k], "tier": T[k], "geo": geo[k], "band": band[k], "b": b[k], "fov": fov[k], "hag": hag[k]}

    # ---------------------------------------------------------------- views
    def layout(self, tier):
        ps = PITCH[int(np.sign(tier))]
        lay = [(y * 360.0 / YAWS, p) for p in ps for y in range(YAWS)]
        if tier != 0:
            lay.append((0.0, NADIR))
        return lay

    def cast_rays(self, O, R, FOV, w, h):
        g = self.g
        nr = w * h
        d = np.concatenate([tp._base_rays(f, w, h) @ r.T for r, f in zip(R, FOV)])
        o = np.repeat(np.asarray(O, np.float64), nr, 0)
        hit, t = g.march(o, d, tmax=self.S["max_dist"], maxit=tp.MARCH_MAXIT)
        self.rays += len(o)
        c = np.full(len(o), -1, np.int64)
        q = np.zeros(len(o), np.float32)
        v = np.zeros(len(o), bool)
        h_ = np.flatnonzero(hit >= 0)
        if len(h_):
            c[h_] = g.cell_of(hit[h_])
            nrm = g.view_normals(o[h_], d[h_], t[h_])
            flat = np.linalg.norm(nrm, axis=1) < 1e-6
            cv = np.where(flat, 1.0, -(nrm * d[h_]).sum(1))
            v[h_] = cv >= self.cos_inc - 1e-9
            q[h_] = pg.incidence_q(cv)
        n = len(R)
        area = np.array([solid_angle(f) / nr for f in FOV])[:, None] * (t.reshape(n, nr) ** 2) / self.cell_area
        return {"c": c.reshape(n, nr), "v": v.reshape(n, nr), "q": q.reshape(n, nr), "a": area.astype(np.float32),
                "u": (-d).reshape(n, nr, 3).astype(np.float32)}

    def gains(self, A, idx):
        c, v = A["c"][idx], A["v"][idx]
        m = v & (c >= 0)
        cc = np.where(m, c, 0)
        cov = self.covered[cc]
        new = m & ~cov
        pair = np.zeros_like(m)
        pm = m & cov & ~self.paired[cc]
        if pm.any():
            s = self.slot[cc[pm]]
            u = A["u"][idx][pm]
            cosv = np.einsum("kjd,kd->kj", self.obsU[s], u)
            w = pg.smith_w(np.arccos(np.clip(cosv, -1, 1)))
            have = np.arange(OBS_K)[None] < self.nobs[s][:, None]
            pair[pm] = ((w >= GOOD_PAIR) & have & (self.obsQ[s] > 0)).any(1)
        return (((new | pair) * A["q"][idx]) * A["a"][idx]).sum(1)

    def known_frac(self, A, idx):
        c = A["c"][idx]
        h = c >= 0
        n = h.sum(1)
        k = (self.known_prev[np.where(h, c, 0)] & h).sum(1)
        return np.where(n < SKY_HITS * c.shape[1], 1.0, k / np.maximum(n, 1)), n / c.shape[1]

    def observe(self, A, i):
        """Add view i of A (full res) to covered / known / the per-cell observations."""
        c, v = A["c"][i], A["v"][i]
        self.known[c[c >= 0]] = True
        m = v & (c >= 0)
        cu, first = np.unique(c[m], return_index=True)
        u = A["u"][i][m][first]
        q = A["q"][i][m][first]
        newc = cu[self.slot[cu] < 0]
        if len(newc):
            need = self.nslot + len(newc)
            if need > len(self.nobs):
                cap = max(need, 2 * len(self.nobs))
                self.obsU = np.concatenate([self.obsU, np.zeros((cap - len(self.nobs), OBS_K, 3), np.float32)])
                self.obsQ = np.concatenate([self.obsQ, np.zeros((cap - len(self.nobs), OBS_K), np.float32)])
                self.nobs = np.concatenate([self.nobs, np.zeros(cap - len(self.nobs), np.int64)])
            self.slot[newc] = np.arange(self.nslot, need)
            self.nslot = need
        s = self.slot[cu]
        cosv = np.einsum("kjd,kd->kj", self.obsU[s], u)
        w = pg.smith_w(np.arccos(np.clip(cosv, -1, 1)))
        have = np.arange(OBS_K)[None] < self.nobs[s][:, None]
        self.paired[cu[((w >= GOOD_PAIR) & have & (self.obsQ[s] > 0)).any(1) & (q > 0)]] = True
        room = self.nobs[s] < OBS_K
        self.obsU[s[room], self.nobs[s[room]]] = u[room]
        self.obsQ[s[room], self.nobs[s[room]]] = q[room]
        self.nobs[s[room]] += 1
        fresh = cu[~self.covered[cu]]
        self.covered[fresh] = True
        self.n_cov += int(self.g.reach[fresh].sum())
        return cu, np.unique(c[c >= 0])

    def emit(self, st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=False):
        """A generated view (numbered later for bands, now for the trunk)."""
        self.n_gen += 1
        cu, hu = self.observe(A, i)
        R = tp.cam_rot(yaw, pitch)
        o = st["pos"] + (0.0 if photo else tp.OFFSET) * (-R[:, 2])
        e = {"i": len(st["views"]), "dir": "F" if photo else f"Y{int(round(yaw)) % 360}P{int(round(pitch))}",
             "yaw": yaw, "pitch": pitch, "fov": float(fov), "R": R, "o": o, "photo": photo, "ring": False,
             "node": st, "order": None, "reason": None, "overlap_frac": float(kf), "empty": float(1.0 - hits),
             "new_frac": 0.0, "new_cells": int(round(gain)), "covers": 0.0, "res": f"{tp.RAYS_W}x{tp.RAYS_H}",
             "grown": self.n_gen, "cu": cu, "hu": hu}
        st["views"].append(e)
        self.curve.append([self.n_gen, round(self.coverage(), 4)])
        return e

    # ---------------------------------------------------------------- trunk (S1: the wider set, R10)
    def grow_trunk_mould(self, st, photo):
        S = self.S
        pitch, hfov = photo
        step = hfov * (1.0 - S["overlap"])
        lay = [(0.0, pitch, hfov, True)]
        for j in range(1, S["trunk_narrow"]):
            n = (j + 1) // 2
            lay.append((-n * step if j % 2 else n * step, pitch, hfov, False))
        fill = float(S["trunk_fill_fov"])
        lay += [(y, p, fill, False) for _, y, p in tp.sphere_views(fill, S["overlap"], S["row_overlap"])]
        Rs = [tp.cam_rot(st["heading"] + y, p) for y, p, f, ph in lay]
        O = [st["pos"] + (0.0 if ph else tp.OFFSET) * (-R[:, 2]) for R, (y, p, f, ph) in zip(Rs, lay)]
        A = self.cast_rays(O, Rs, [f for _, _, f, _ in lay], tp.RAYS_W, tp.RAYS_H)
        left = list(range(len(lay)))
        self.emit(st, st["heading"], pitch, hfov, A, 0, float(self.gains(A, [0])[0]), 1.0, 1.0, 0, photo=True)
        st["views"][-1]["order"] = 1
        left.remove(0)
        self.known_prev |= self.known
        while left and len(st["views"]) < tp.MAX_VIEWS_SAFETY:
            kf, hits = self.known_frac(A, left)
            gn = self.gains(A, left)
            ok = (kf >= GATE) & (gn >= S["min_new_cells"])
            if not ok.any():
                break
            j = int(np.flatnonzero(ok)[np.argmax(kf[ok])])
            i = left.pop(j)
            y, p, f, _ = lay[i]
            e = self.emit(st, st["heading"] + y, p, f, A, i, float(gn[j]), float(kf[j]), float(hits[j]), 0)
            e["order"] = self.n_gen
            e["dir"] = f"W{int(round(y)) % 360}P{int(round(p))}" if f == fill else f"N{int(round(y)) % 360}"
            self.known_prev |= self.known
        st["generated"] = len(st["views"])

    # ---------------------------------------------------------------- S6 bands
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
        self.field = geo_field(self.g, pos, S)
        trunk = {"id": "N0", "parent": None, "depth": 0, "via_view": None, "pos": pos, "heading": heading,
                 "fov": hfov, "hag": hag, "step": None, "real": True, "tier": 0, "ring": 0,
                 "geo": float(self.field.at(pos)[0]), "clearance": float(self.g.clearance(pos[None])[0]),
                 "views": [], "b": None}
        self.nodes.append(trunk)
        self.grow_trunk_mould(trunk, (pitch, hfov))
        C = self.candidates(pos, hfov)
        trunk["b"] = self.trunk_b
        S["ring_m"] = round(self.band_w, 3)          # check_order (c) compares bands within this distance
        self.C = C
        self.stop = self.grow_bands(C)
        self.finalize_mould()
        return self

    def grow_bands(self, C):
        S, g = self.S, self.g
        need = S["min_new_cells"]
        nst = len(C["pos"])
        real = np.zeros(nst, bool)
        dead = np.zeros(nst, bool)
        nodes_of = {}
        empty = 0
        top = int(C["band"].max()) if nst else 0
        trunk = self.nodes[0]
        for k in range(1, top + 1):
            if self.n_gen >= tp.MAX_VIEWS_SAFETY:
                return f"view safety cap {tp.MAX_VIEWS_SAFETY}: after band {k - 1}"
            sts = np.flatnonzero((C["band"] == k) & ~dead)
            vst, vy, vp, vf = [], [], [], []
            for s in sts:
                for y, p in self.layout(int(C["tier"][s])):
                    vst.append(s)
                    vy.append(y)
                    vp.append(p)
                    vf.append(float(C["fov"][s]))
            info = {"band": k, "stations": int(len(sts)), "views_cand": len(vst), "gate_ok": 0, "chosen": 0,
                    "spacing_killed": 0}
            chosen = []
            if vst:
                vst = np.array(vst)
                Rs = [tp.cam_rot(y, p) for y, p in zip(vy, vp)]
                O = [C["pos"][s] + tp.OFFSET * (-R[:, 2]) for s, R in zip(vst, Rs)]
                A = self.cast_rays(O, Rs, vf, LO_W, LO_H)
                self.n_lo += len(vst)
                kf, _ = self.known_frac(A, np.arange(len(vst)))
                gate = kf >= GATE
                info["gate_ok"] = int(gate.sum())
                gn = self.gains(A, np.arange(len(vst)))
                heap = [(-float(gn[i]), i) for i in np.flatnonzero(gate & (gn >= need))]
                heapq.heapify(heap)
                done = ~gate.copy()
                cnt = {}
                picks = 0
                while heap:
                    _, i = heapq.heappop(heap)
                    s = int(vst[i])
                    if done[i] or dead[s]:
                        continue
                    gi = float(self.gains(A, [i])[0])
                    if gi < need:
                        done[i] = True
                        continue
                    if heap and gi < -heap[0][0]:
                        heapq.heappush(heap, (-gi, i))
                        continue
                    if cnt.get(s, 0) >= self.vmax:
                        done[i] = True
                        continue
                    if not real[s] and not self.spacing_ok(C, s, real):
                        dead[s] = True
                        info["spacing_killed"] += 1
                        continue
                    F = self.cast_rays([O[i]], [Rs[i]], [vf[i]], tp.RAYS_W, tp.RAYS_H)
                    self.n_marched += 1
                    kfi, hits = self.known_frac(F, [0])
                    gf = float(self.gains(F, [0])[0])
                    done[i] = True
                    if kfi[0] < GATE or gf < need:
                        continue
                    if not real[s]:
                        real[s] = True
                        nd = {"id": f"N{len(self.nodes)}", "parent": None, "depth": k, "via_view": None,
                              "pos": C["pos"][s], "heading": vy[i], "fov": vf[i], "hag": float(C["hag"][s]),
                              "step": None, "real": True, "tier": int(C["tier"][s]), "ring": k,
                              "geo": float(C["geo"][s]), "clearance": float(g.clearance(C["pos"][s][None])[0]),
                              "views": [], "b": float(C["b"][s]), "ci": s}
                        self.nodes.append(nd)
                        nodes_of[s] = nd
                    cnt[s] = cnt.get(s, 0) + 1
                    chosen.append(self.emit(nodes_of[s], vy[i], vp[i], vf[i], F, 0, gf, float(kfi[0]),
                                            float(hits[0]), self.n_gen))
                    picks += 1
                    if picks % REFRESH == 0 and heap:
                        live = np.array(sorted({j for _, j in heap if not done[j]}), np.int64)
                        if len(live):
                            gl = self.gains(A, live)
                            heap = [(-float(x), int(j)) for x, j in zip(gl, live) if x >= need]
                            heapq.heapify(heap)
            info["chosen"] = len(chosen)
            self.number_band(chosen)
            self.known_prev |= self.known
            self.bands.append(info)
            empty = 0 if chosen else empty + 1
            if empty and empty * self.band_w >= S["max_dist"] - 1e-9:
                return f"bands {k - empty + 1}..{k} added no view (gain >= {need} cells and >= {GATE:.0%} known)"
        return f"no stations beyond band {top}"

    def spacing_ok(self, C, s, real):
        """S2 / R7: no station that sees this one is closer than 0.5 b (b = mean of the two). R3 and check_order (c):
        none that sees it within max(b, band width) is more than one band lower (the 26-neighbour geodesic field
        reads up to ~8 % long, so a pair just under a band width apart can fall two bands apart)."""
        p = C["pos"][s]
        others = [(n["pos"], n["b"], n["ring"]) for n in self.nodes if n.get("b") is not None]
        if not others:
            return True
        Q = np.array([o for o, _, _ in others])
        bb = 0.5 * (np.array([b for _, b, _ in others]) + C["b"][s])
        rg = np.array([r for _, _, r in others])
        d = np.linalg.norm(Q - p, axis=1)
        close = np.flatnonzero((d < 0.5 * bb) | ((d < np.maximum(bb, self.band_w)) & (rg < C["band"][s] - 1)))
        if not len(close):
            return True
        vis = los_free(self.g, np.repeat(p[None], len(close), 0), Q[close])
        return not vis.any()

    def number_band(self, chosen):
        """S6: a continuous azimuth sweep around the trunk, station by station (views of a station by yaw)."""
        if not chosen:
            return
        t = self.nodes[0]["pos"]
        by = {}
        for e in chosen:
            by.setdefault(e["node"]["id"], []).append(e)
        sts = []
        for vs in by.values():
            p = vs[0]["node"]["pos"]
            az = math.degrees(math.atan2(p[1] - t[1], p[0] - t[0]))
            sts.append(((az - self.order_az) % 360.0, vs))
        sts.sort(key=lambda x: x[0])
        n = max([e["order"] or 0 for nd in self.nodes for e in nd["views"]] + [0])
        for _, vs in sts:
            for e in sorted(vs, key=lambda x: (x["yaw"] % 360.0, x["pitch"])):
                n += 1
                e["order"] = n
        last = sts[-1][1][0]["node"]["pos"]
        self.order_az = math.degrees(math.atan2(last[1] - t[1], last[0] - t[0]))

    # ---------------------------------------------------------------- S7 budget, output
    def finalize_mould(self):
        S = self.S
        nodes = self.nodes
        cut = None
        if S["max_views"] > 0:
            n_tr = len(nodes[0]["views"])
            keep_band, tot = 0, n_tr
            for info in self.bands:
                if tot + info["chosen"] > S["max_views"]:
                    break
                tot += info["chosen"]
                keep_band = info["band"]
            gen = sorted((e for nd in nodes for e in nd["views"]), key=lambda e: e["order"])
            if keep_band == 0 and len(gen) > S["max_views"]:
                kept = gen[:S["max_views"]]
                cut = f"inside band {self.bands[0]['band'] if self.bands else 0} at {S['max_views']} views"
            else:
                kept = [e for e in gen if e["node"]["ring"] <= keep_band]
                cut = f"after band {keep_band} ({len(kept)} views <= {S['max_views']})"
            ks = {id(e) for e in kept}
            for nd in nodes:
                nd["views"] = [e for e in nd["views"] if id(e) in ks]
            self.nodes = [nodes[0]] + [nd for nd in nodes[1:] if nd["views"]]
            self.covered[:] = False
            for e in kept:
                self.covered[e["cu"]] = True
            self.n_cov = int((self.covered & self.g.reach).sum())
            self.n_gen = len(kept)
            self.curve = [c for c in self.curve if c[0] <= len(kept)]
            self.stop = f"view budget {S['max_views']}: cut {cut}; plan stop: {self.stop}"
        self.budget_cut = cut
        # parents: the nearest station of an earlier band (its geodesic distance is smaller by construction)
        for nd in self.nodes[1:]:
            prev = [m for m in self.nodes if m["ring"] < nd["ring"]]
            P = np.array([m["pos"] for m in prev])
            par = prev[int(np.argmin(np.linalg.norm(P - nd["pos"], axis=1)))]
            nd["parent"] = par["id"]
            first = min(par["views"], key=lambda e: e["order"])
            nd["via_view"] = f"{par['id']}-{first['dir']}"
            nd["step"] = round(float(np.linalg.norm(nd["pos"] - par["pos"])), 3)
        for nd in self.nodes:
            nd["generated"] = len(nd["views"])
            nd["coverage"] = 0.0
        self.views = [dict(e, node=nd["id"], level=nd["depth"], id=f"{nd['id']}-{e['dir']}")
                      for nd in self.nodes for e in nd["views"]]

    def info(self):
        tiers = {}
        for n in self.nodes:
            tiers[n["tier"]] = tiers.get(n["tier"], 0) + 1
        return {"method": "mould", "bands": len(self.bands), "band_m": round(self.band_w or 0.0, 3),
                "band_stats": self.bands, "nodes_per_tier": tiers, "candidates": self.cinfo, "field": self.field.info,
                "budget_cut": self.budget_cut, "rings": len(self.bands),
                "coverage_surface": round(float(self.covered[self.g.surf].mean()) if self.g.surf.any() else 0.0, 4)}
