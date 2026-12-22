"""S17 mould planner (docs/wip/growth-tree-s16.md, "Decisions S17", S1-S9, and "Decisions S17b", D1-D5):
spreading AND photogrammetry.

- S1 the unit is a view at a station; a station carries 1..``node_views_max`` views (the trunk its wider set).
- S2 / D4 stations: a Poisson-disk sample of the valid free 2 m lattice per height layer, radius r(D) / layer density,
  r(D) = clamp(b_overlap(D), 0.2 D, 0.6 D) (``photogrammetry.spacing``; b_overlap = (1 - 0.6) 2 D tan(fov / 2), Pix4D
  75 / 60, QGroundControl ``CameraCalc.cc``; the clamp keeps a neighbour pair's angle in Smith 2018's 11-45 deg); two
  stations that see each other are never closer than 0.5 r (checked when a station becomes real).
- S3 layers: 0 at ``cam_height`` over the walkable ground; up layer k at ``cam_height`` 2^k (each no more than double
  the one below, Pix4D), kept where the layer below is not yet ``TOP_MARGIN_M`` above the tallest structure within
  ``TALL_R_M``; up views oblique -45 and nadir (DJI Terra); down layer k over drops at the rim's eye height - k
  ``tier_dz_down`` (kept where that is still ``cam_height`` over its own ground).
- S4 views per station: 8 yaw x pitch (layer 0: +30, 0, -45; up: -45 and nadir; down: 0, -45 and nadir), FOV by the
  schedule at the station's band; gain = surface area (rays x t^2) of cells that are new, plus of covered cells that
  get their first good parallax partner (Smith 2018 w1 w3 >= 0.5, i.e. 11.25-45 deg), both weighted by the Koch 2019
  incidence weight. A view from the same spot at the same surface gains 0 (no new cell, no parallax).
- S5 / D2 Atlas gate: a view enters only if >= ``GATE`` (0.25) of its rays that hit something hit known cells, and
  its gain is >= ``min_new_cells``; the ranking score is gain x min(1, known / ``GATE_TARGET``) (0.5: Atlas docs,
  neighbouring views share ~50 %, ~10 % floor).
- D3 trunk by the Atlas step rule (from one image: turn ~half the FOV, or move ~a third of the depth): the trunk
  station's candidates are the wide ``trunk_fill_fov`` views at yaw steps of half the photo FOV, plus narrow views at
  the photo FOV turned by half and one FOV; a narrow view enters only when no wide one passes, and the trunk holds at
  most ``trunk_narrow`` narrow views (the photo is one, R10). Then stations stepped a third of the photo's median depth
  forward and sideways inside the photo frustum (ring 0) take wide views, station by station. Each trunk-phase view
  gates against everything known before it (its order is its turn).
- S6 / D1 order: bands of geodesic distance [g, g + r_bar) from the trunk (r_bar the median ground-layer spacing);
  inside a band rounds: round r gates against what earlier bands and rounds made known, picks by lazy greedy (Minoux
  1978, keys refreshed every ``REFRESH`` picks, as v2 §2.6), and numbers its views by a continuous azimuth sweep
  around the trunk; the band ends when a round adds no view (each view adds >= ``min_new_cells``). A station takes
  views in one round only, so its views stay consecutive (check_order (a)); a round is a sub-band for check (b).
- S7 / D5 H10 pruning (``tree_wave.prune_order``) on the views in order: a view goes when fewer than
  ``prune_min_cells`` (0 = 2 x ``min_new_cells``) of its covered cells are covered by no other kept view, unless a
  later view would fall under ``GATE`` known; pruned views stay in tree.json with reason "pruned". The budget
  ``max_views`` then counts kept views and cuts at band / round boundaries (inside the first unit only if none fits);
  cut views keep reason "budget".

S17c (the brief's "Decisions S17c"):
- E1 a covered cell keeps paying pair gain for a good partner while its Smith R (pairs among its first ``PAIR_K``
  observations, w1 w3 min(q)) is under ``R_STAR`` = 2, not only for its first partner.
- E2 pruning counts a view's exclusive pairs: its unique covered cells plus the cells whose R would fall from >= 2 to
  under 2 without it (``PairBook``); it goes only when that sum is under ``prune_min_cells``.
- E3 one 3D Poisson sample over all layers (sorted by geodesic distance, seeded with the trunk-phase stations), so no
  two candidate stations stand closer than min(r_i, r_j) in 3D, across layers too.
- E5 the budget keeps whole generations (band, round) and fills the next one with its best-scoring views (gain x
  min(1, known / 0.5)) that pass the gate against the kept earlier generations, up to ``max_views`` exactly.

S17d (the brief's "Decisions S17d"):
- F1 a new station may not stand within r (the mean of the two b(D), as R3) of a station it sees whose generation is
  <= g - 2, g the generation it would join (``spacing_at``; growth numbers generations as they form, ``g0``).
- F2 every trunk-phase view (the photo, each gated trunk view, each view of a stepped station) is its own generation.
- F3 sequential pruning (``prune_sequential``): remove the single view with the smallest exclusive contribution
  (cells it alone covers plus R >= 2 cells it alone holds), recount the views that share its cells, repeat. By
  default (``prune`` true) only views whose contribution is 0 qualify, so no cell loses coverage or R >= 2;
  ``prune = "aggressive"`` lets views under ``prune_min_cells`` go. Ties: the latest view first (as H10's reverse
  walk). A later view may still not fall under ``GATE`` known; a view that would make one fall stays for good.

Scoring and pair rules come from ``photogrammetry`` (copied in form from view-planning-v2b, commit b59bd65); the
geodesic field, ``check_order``, validity and the tree contract v3 from the S16 code (``tree_order``, ``tree_plan``),
pruning from ``tree_wave``."""
import functools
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
GATE = 0.25                 # S17b D2: the hard gate (our L0 threshold between Atlas' ~10 % floor and ~50 % target)
GATE_TARGET = 0.5           # S17b D2: the score multiplies by min(1, known / GATE_TARGET)
MAX_GROWN = 8000            # S17c: grown views before pruning; E1 grows ~150 per band, the S16 cap 1,500 stopped
                            # the uncapped real plan after band 10 (S17b grew 1,457 over 23 bands)
MAX_ROUNDS = 60             # safety cap on rounds inside one band (D1)
STEP_DEPTH = 1.0 / 3.0      # D3 (Atlas): move about a third of the typical depth
TURN_FRAC = 0.5             # D3 (Atlas): turn about half the FOV
STEP_ANGLES = (0.0, -0.25, 0.25, -0.45, 0.45)   # D3: stepped stations at these fractions of the photo FOV off its axis
NN_MIN = 0.5                # S2 / R7: two stations that see each other are never closer than NN_MIN x r
F1_GAP = 2                  # S17d F1: no visible station within r from generation <= g - F1_GAP
POISSON_R = 1.0             # S2: the candidate Poisson-disk radius in units of r / layer density
SKY_HITS = 0.05
OBS_K = pg.PAIR_K
R_STAR = pg.R_STAR          # E1 / E2: Smith 2018 target
SHARE_MIN = 0.10            # E4: two views see each other when they share >= 10 % (Atlas' lower bound) of the cells
REQ_MAX = 12                # E4: Atlas takes 6-12 targets per request
MOULD_DEFAULTS = tp.MOULD_DEFAULTS


def group_requests(hus, share_min=SHARE_MIN, cap=REQ_MAX):
    """E4: Atlas requests of one generation. ``hus[i]`` = the cells view i hit, views in their order (the azimuth
    sweep). Views i, j see each other when they share >= ``share_min`` of the smaller one's hit cells; the components
    of that graph are split, in order, into near-equal runs of at most ``cap``. Returns lists of indices, ordered by
    their first view."""
    n = len(hus)
    if not n:
        return []
    allc = np.concatenate([np.asarray(h, np.int64) for h in hus])
    uc, inv = np.unique(allc, return_inverse=True)
    M = np.zeros((n, len(uc)), np.float32)
    M[np.repeat(np.arange(n), [len(h) for h in hus]), inv] = 1.0
    sh = M @ M.T
    sz = np.diag(sh).copy()
    adj = sh >= share_min * np.maximum(1.0, np.minimum(sz[:, None], sz[None]))
    comp = np.full(n, -1)
    for i in range(n):
        if comp[i] >= 0:
            continue
        comp[i], todo = i, [i]
        while todo:
            j = todo.pop()
            for k in np.flatnonzero(adj[j] & (comp < 0)):
                comp[k] = i
                todo.append(int(k))
    out = []
    for c in np.unique(comp):
        idx = np.flatnonzero(comp == c)
        out += [r.tolist() for r in np.array_split(idx, -(-len(idx) // cap))]
    return sorted(out, key=lambda r: r[0])


class PairBook:
    """E2: Smith R per cell over the kept views (the first ``PAIR_K`` by order, as ``pg.pair_R``), and how many cells a
    view's removal would drop from R >= R_STAR to under it. ``covs[v]`` the cells view v covers, ``us[v]`` / ``qs[v]``
    the unit direction cell -> camera and the incidence weight per cell."""

    def __init__(self, covs, us, qs):
        n = len(covs)
        v = np.concatenate([np.full(len(c), i, np.int64) for i, c in enumerate(covs)]) if n else np.zeros(0, np.int64)
        c = np.concatenate([np.asarray(x, np.int64) for x in covs]) if n else np.zeros(0, np.int64)
        o = np.lexsort((v, c))
        self.v, c = v[o], c[o]
        self.u = np.concatenate([np.asarray(x, np.float64).reshape(-1, 3) for x in us])[o] if n else np.zeros((0, 3))
        self.q = np.concatenate([np.asarray(x, np.float64) for x in qs])[o] if n else np.zeros(0)
        start = np.r_[True, c[1:] != c[:-1]] if len(c) else np.zeros(0, bool)
        self.seg = np.cumsum(start) - 1
        self.s0 = np.flatnonzero(start)
        self.s1 = np.r_[self.s0[1:], len(c)].astype(np.int64)
        ov = np.argsort(self.v, kind="stable")
        cut = np.searchsorted(self.v[ov], np.arange(n + 1))
        self.segs_of = [np.unique(self.seg[ov[cut[i]:cut[i + 1]]]) for i in range(n)]
        self.R = self.r_of(np.arange(len(self.s0)), np.ones(n, bool), -1)

    def r_of(self, segs, kept, without):
        if not len(segs):
            return np.zeros(0)
        lo, hi = self.s0[segs], self.s1[segs]
        cnt = hi - lo
        idx = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))
        grp = np.repeat(np.arange(len(segs)), cnt)
        m = kept[self.v[idx]] & (self.v[idx] != without)
        idx, grp = idx[m], grp[m]
        out = np.zeros(len(segs))
        g, R = pg.pair_R(grp, self.v[idx], self.u[idx], self.q[idx])
        out[g] = R
        return out

    def loss(self, v, kept):
        s = self.segs_of[v]
        s = s[self.R[s] >= R_STAR - 1e-9]
        return int((self.r_of(s, kept, v) < R_STAR - 1e-9).sum()) if len(s) else 0

    def crit(self, segs, kept):
        """F3: for every cell in ``segs`` with R >= R_STAR and every kept view w on it, whether R without w falls
        under R_STAR. Returns (w, critical) per (cell, w) pair."""
        segs = np.asarray(segs, np.int64)
        segs = segs[self.R[segs] >= R_STAR - 1e-9]
        if not len(segs):
            return np.zeros(0, np.int64), np.zeros(0, bool)
        lo, hi = self.s0[segs], self.s1[segs]
        cnt = hi - lo
        idx = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))
        g = np.repeat(np.arange(len(segs)), cnt)
        mk = kept[self.v[idx]]
        idx, g = idx[mk], g[mk]
        n = np.bincount(g, minlength=len(segs))
        gs = np.cumsum(n) - n
        m = n[g]                                       # rows of each pair = the kept rows of its cell
        pair = np.repeat(np.arange(len(idx)), m)
        row = np.repeat(gs[g], m) + (np.arange(int(m.sum())) - np.repeat(np.cumsum(m) - m, m))
        keep = row != np.repeat(np.arange(len(idx)), m)
        pair, row = pair[keep], idx[row[keep]]
        Rp = np.zeros(len(idx))
        if len(pair):
            gg, R = pg.pair_R(pair, self.v[row], self.u[row], self.q[row])
            Rp[gg] = R
        return self.v[idx], Rp < R_STAR - 1e-9

    def seg_views(self, segs, kept):
        """The kept views on each of ``segs``: (seg position, view)."""
        lo, hi = self.s0[segs], self.s1[segs]
        cnt = hi - lo
        idx = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))
        g = np.repeat(np.arange(len(segs)), cnt)
        m = kept[self.v[idx]]
        return g[m], self.v[idx[m]]

    def drop(self, v, kept):
        s = self.segs_of[v]
        self.R[s] = self.r_of(s, kept, -1)


def prune_sequential(hits, nhit, book, min_cells, min_overlap=GATE, fixed=None, aggressive=False, chunk=20000):
    """F3 on the generated views in their order (index 0 = first). ``hits[i]`` = (cells, ray counts) view i hit,
    ``nhit[i]`` its rays that hit, ``book`` the ``PairBook`` of the covered cells (``book.R`` is kept current).
    Returns (kept mask, overlap before, overlap after, steps, blocked)."""
    n = len(hits)
    kept = np.ones(n, bool)
    if not n:
        return kept, np.zeros(0), np.zeros(0), 0, 0
    nhit = np.maximum(1, np.asarray(nhit, np.float64))
    hv = np.concatenate([np.full(len(c), i, np.int64) for i, (c, _) in enumerate(hits)])
    hc = np.concatenate([np.asarray(c, np.int64) for c, _ in hits])
    hn = np.concatenate([np.asarray(w, np.float64) for _, w in hits])
    o = np.lexsort((hv, hc))
    hv, hc, hn = hv[o], hc[o], hn[o]
    ucell, start = np.unique(hc, return_index=True)
    end = np.r_[start[1:], len(hc)]
    first = np.repeat(hv[start], end - start)
    ov = np.bincount(hv, weights=hn * (first < hv), minlength=n)
    ov0 = ov / nhit
    seg_of = np.split(np.searchsorted(ucell, np.concatenate([np.asarray(c, np.int64) for c, _ in hits])),
                      np.cumsum([len(c) for c, _ in hits])[:-1])

    def gate_loss(v):
        """tree_wave.prune_order (ii): the rays each later view would lose from its known share without v."""
        sg = seg_of[v]
        lo, hi = start[sg], end[sg]
        cnt = hi - lo
        rows = np.repeat(np.arange(len(sg)), cnt)
        pidx = np.repeat(lo, cnt) + (np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt))
        m = kept[hv[pidx]]
        rows, pidx = rows[m], pidx[m]
        f_ = np.flatnonzero(np.r_[True, rows[1:] != rows[:-1]])
        sec = f_ + 1
        has2 = np.r_[rows, -1][np.minimum(sec, len(rows))] == rows[f_]
        sel = (hv[pidx[f_]] == v) & has2
        return np.bincount(hv[pidx[sec[sel]]], weights=hn[pidx[sec[sel]]], minlength=n)

    nk = (book.s1 - book.s0).astype(np.int64)          # kept views per covered cell
    uniq = np.array([int((nk[s] == 1).sum()) for s in book.segs_of], np.int64)
    loss = np.zeros(n, np.int64)
    allseg = np.arange(len(book.s0))
    for a in range(0, len(allseg), chunk):
        w, cr = book.crit(allseg[a:a + chunk], kept)
        loss += np.bincount(w[cr], minlength=n)
    thr = int(min_cells) if aggressive else 1
    fixm = np.zeros(n, bool)
    fixm[list(fixed or [])] = True
    blocked = np.zeros(n, bool)
    steps = 0
    while True:
        cand = np.flatnonzero(kept & ~fixm & ~blocked & (uniq + loss < thr))
        if not len(cand):
            break
        con = uniq[cand] + loss[cand]
        v = int(cand[np.lexsort((-cand, con))[0]])     # the smallest contribution; ties: the latest view
        gl = gate_loss(v)
        aff = np.flatnonzero(gl > 0)
        if len(aff) and ((ov[aff] / nhit[aff] >= min_overlap - 1e-12)
                         & ((ov[aff] - gl[aff]) / nhit[aff] < min_overlap - 1e-12)).any():
            blocked[v] = True
            continue
        segs = book.segs_of[v]
        w0, c0 = book.crit(segs, kept)
        kept[v] = False
        book.drop(v, kept)
        w1, c1 = book.crit(segs, kept)
        loss += np.bincount(w1[c1], minlength=n) - np.bincount(w0[c0], minlength=n)
        loss[v] = 0
        nk[segs] -= 1
        g1, h1 = book.seg_views(segs[nk[segs] == 1], kept)
        np.add.at(uniq, h1, 1)
        ov -= gl
        steps += 1
    return kept, ov0, ov / nhit, steps, int(blocked.sum())


def admit(kf, gain, need):
    """D2: the hard gate (known >= GATE) and the gain floor."""
    return (np.asarray(kf) >= GATE) & (np.asarray(gain) >= need)


def score(gain, kf):
    """D2: the ranking score; half-known views win."""
    return np.asarray(gain, np.float64) * np.minimum(1.0, np.asarray(kf, np.float64) / GATE_TARGET)


@functools.lru_cache(maxsize=8192)
def _rot(yaw, pitch):
    """S18b: ``tp.cam_rot`` cached per (yaw, pitch) of the band layout (read-only: one array per pair)."""
    R = tp.cam_rot(yaw, pitch)
    R.flags.writeable = False
    return R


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
        self.Rc = np.zeros(nc, np.float64)          # E1: Smith R per cell over its first OBS_K observations
        self.slot = np.full(nc, -1, np.int64)
        self.obsU = np.zeros((4096, OBS_K, 3), np.float32)
        self.obsQ = np.zeros((4096, OBS_K), np.float32)
        self.nobs = np.zeros(4096, np.int64)
        self.nslot = 0
        self.Sv = dict(S, height_range=[S["height_range"][0], 1.0e4])
        self.vmax = int(S["node_views_max"])
        self.field, self.bands, self.band_w, self.cinfo = None, [], None, {}
        self.order_az = 0.0
        self.trunk_info, self.prune_info, self.pruned_nodes, self.budget_cut = {}, {}, [], None
        self.generations = []
        self.gen_cnt = 0                           # F1 / F2: generations formed so far in growth
        self.prefilter_spacing = False             # S18c W2 (viewer planner): rule spacing out before scoring
        self.trunk_rounds = False                  # S19 Y4 (viewer planner): trunk views and steps gated per round
        self.known_lo = GATE                       # the lower known bound of the E5 fill (S19 Y3 in the viewer planner)
        self.round_max = REQ_MAX
        self.trunk_extra = True                    # S20 Z2 (viewer planner): False = no further view at the photo station

    # ---------------------------------------------------------------- hooks (the viewer planner overrides them)
    def view_ok(self, A, idx):
        """Per-view refusal on the view's own full cast (the viewer planner: S20 Z4 sky, Z5 walls)."""
        return np.ones(len(np.atleast_1d(idx)), bool)

    def trunk_extra_dirs(self, fov):
        """S20 Z2b (viewer planner): further (relative yaw, pitch) wide trunk directions at the photo station."""
        return []

    def trunk_pick_ok(self, st, yaw, pitch, fov, kind):
        """S20 Z2b (viewer planner): may the trunk add this extra view at the photo station? (yaw relative)"""
        return True

    def fill_hop(self, e, taken):
        """S20 Z11 (viewer planner): a view under the gate may still fill by one hop from a taken view."""
        return False

    def commit_known(self):
        """The cells of the views generated so far become 'known' for the gate of later views."""
        self.known_prev |= self.known

    def spacing_b(self, P, hag, fov):
        """b(D) of stations ``P`` (S17b D4) for the spacing rules."""
        return pg.spacing(self.station_depth(P, hag), fov)

    def phase(self, g):
        """The generation number the F1 rule compares (the viewer planner collapses the trunk phase, S18c W3)."""
        return np.asarray(g)

    def fill_hits(self, e):
        """(cells, ray counts, rays hit, known of a view with too few hits) of view ``e`` for the E5 budget gate."""
        return e["hu"], e["hcnt"], e["nhit"], 1.0

    def admit(self, kf, gain, need):
        """D2 gate of the trunk and its steps (the viewer planner: the S19 Y3 window)."""
        return admit(kf, gain, need)

    def score(self, gain, kf):
        return score(gain, kf)

    # ---------------------------------------------------------------- validity
    def valid(self, P):
        S0, self.S = self.S, self.Sv
        try:
            return tp._Planner.validate(self, P)[0]
        finally:
            self.S = S0

    def node_ok(self, P, T):
        """The per-node test of ``tp.check_up`` (plan() refuses a plan with a node that fails it): a finite ground
        under the station (walkable ground; the ground below for down layers or off the walk map), the station above
        it and above the ground below, clearance >= NODE_CLEAR_MIN."""
        g = self.g
        P = np.atleast_2d(np.asarray(P, np.float64))
        w = g.walk_at(P)
        gb = g.ground_below(P)
        gg = np.where((np.asarray(T) < 0) | ~np.isfinite(w), gb, w)
        with np.errstate(invalid="ignore"):
            return (np.isfinite(gg) & (P[:, 2] - gg > 0) & ~(gb >= P[:, 2])
                    & (g.clearance(P) >= tp.NODE_CLEAR_MIN - 1e-6))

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
        ok = self.node_ok(P, T)
        P, T = P[ok], T[ok]
        geo = self.field.at(P)
        ok = np.isfinite(geo) & (np.linalg.norm(P - trunk_pos, axis=1) > 0.25)
        P, T, geo = P[ok], T[ok], geo[ok]
        hag = P[:, 2] - g.walk_at(P)
        D = self.station_depth(P, hag)
        deep = tp.fov_for_depth(S["fov_schedule"], 99, trunk_fov)
        b0 = pg.spacing(D, deep)
        bw = float(np.median(b0[T == 0])) if (T == 0).any() else float(np.median(b0))
        band = (np.floor(geo / bw) + 1).astype(np.int64)
        fov = np.array([tp.fov_for_depth(S["fov_schedule"], int(k), trunk_fov) for k in band])
        dens = np.where(T > 0, S["tier_density_up"], np.where(T < 0, S["tier_density_down"], 1.0))
        b = pg.spacing(D, fov)
        r = POISSON_R * b / dens
        keep = np.zeros(len(P), bool)
        seed = [(n["pos"], n["b"]) for n in self.nodes if n.get("b") is not None]
        # E3: one Poisson sample over all layers in 3D, outward by geodesic distance, seeded with the trunk phase
        acc_p = np.zeros((len(P) + len(seed), 3))
        acc_r = np.zeros(len(P) + len(seed))
        na = len(seed)
        if na:
            acc_p[:na] = [p for p, _ in seed]
            acc_r[:na] = [x for _, x in seed]
        for i in np.argsort(geo, kind="stable"):
            if na:
                d = np.linalg.norm(acc_p[:na] - P[i], axis=1)
                if (d < np.minimum(r[i], acc_r[:na])).any():
                    continue
            acc_p[na], acc_r[na] = P[i], r[i]
            na += 1
            keep[i] = True
        self.band_w = bw
        self.cinfo = {"lattice_m": round(bs * g.vox, 3), "points": int(len(ok)), "valid": int(len(P)),
                      "stations": int(keep.sum()), "per_tier": {int(t): int((keep & (T == t)).sum()) for t in np.unique(T)},
                      "band_m": round(bw, 3), "D_median_m": round(float(np.median(D)), 2),
                      "r_over_D": [round(float(np.min(b / D)), 3), round(float(np.max(b / D)), 3)]}
        k = keep
        return {"pos": P[k], "tier": T[k], "geo": geo[k], "band": band[k], "b": b[k], "fov": fov[k], "hag": hag[k],
                "D": D[k]}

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
        hit, t = g.march(o, d, tmax=getattr(self, "ray_tmax", None) or self.S["max_dist"], maxit=tp.MARCH_MAXIT)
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
                "u": (-d).reshape(n, nr, 3).astype(np.float32), "t": t.reshape(n, nr).astype(np.float32)}

    def gains(self, A, idx):
        c, v = A["c"][idx], A["v"][idx]
        m = v & (c >= 0)
        cc = np.where(m, c, 0)
        cov = self.covered[cc]
        new = m & ~cov
        pair = np.zeros_like(m)
        pm = m & cov & (self.Rc[cc] < R_STAR - 1e-9)      # E1: pays until the cell's R reaches 2
        if pm.any():
            s = self.slot[cc[pm]]
            u = A["u"][idx][pm]
            cosv = np.einsum("kjd,kd->kj", self.obsU[s], u)
            w = pg.smith_w(np.arccos(np.clip(cosv, -1, 1)))
            have = np.arange(OBS_K)[None] < self.nobs[s][:, None]
            pair[pm] = ((w >= GOOD_PAIR) & have & (self.obsQ[s] > 0)).any(1) & (self.nobs[s] < OBS_K)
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
        room = self.nobs[s] < OBS_K
        inc = (w * np.minimum(self.obsQ[s], q[:, None]) * have).sum(1)     # E1: as pg.pair_R, first OBS_K only
        self.Rc[cu[room]] += inc[room]
        self.obsU[s[room], self.nobs[s[room]]] = u[room]
        self.obsQ[s[room], self.nobs[s[room]]] = q[room]
        self.nobs[s[room]] += 1
        fresh = cu[~self.covered[cu]]
        self.covered[fresh] = True
        self.n_cov += int(self.g.reach[fresh].sum())
        hu, hcnt = np.unique(c[c >= 0], return_counts=True)
        return cu, hu, hcnt, u, q

    def emit(self, st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=False):
        """A generated view (numbered later for bands, now for the trunk phase)."""
        self.n_gen += 1
        cu, hu, hcnt, cuu, cuq = self.observe(A, i)
        R = tp.cam_rot(yaw, pitch)
        o = st["pos"] + (0.0 if photo else tp.OFFSET) * (-R[:, 2])
        e = {"i": len(st["views"]), "dir": "F" if photo else f"Y{int(round(yaw)) % 360}P{int(round(pitch))}",
             "yaw": yaw, "pitch": pitch, "fov": float(fov), "R": R, "o": o, "photo": photo, "ring": False,
             "node": st, "order": None, "reason": None, "overlap_frac": float(kf), "empty": float(1.0 - hits),
             "new_frac": 0.0, "new_cells": int(round(gain)), "covers": 0.0, "res": f"{tp.RAYS_W}x{tp.RAYS_H}",
             "grown": self.n_gen, "cu": cu, "hu": hu, "hcnt": hcnt, "nhit": int(hcnt.sum()), "round": 0,
             "cu_u": cuu.astype(np.float32), "cu_q": cuq.astype(np.float32)}
        st["views"].append(e)
        self.curve.append([self.n_gen, round(self.coverage(), 4)])
        return e

    def new_node(self, pos, heading, fov, hag, tier, ring, geo, b, ci=None, g0=None):
        nd = {"id": f"N{len(self.nodes)}", "parent": None, "depth": ring, "via_view": None, "pos": pos,
              "heading": heading, "fov": fov, "hag": float(hag), "step": None, "real": True, "tier": int(tier),
              "ring": int(ring), "geo": float(geo), "clearance": float(self.g.clearance(pos[None])[0]), "views": [],
              "b": float(b), "ci": ci, "g0": g0}
        self.nodes.append(nd)
        return nd

    # ---------------------------------------------------------------- D3 trunk (S1: the wider set, R10)
    def grow_trunk_mould(self, st, photo):
        S = self.S
        need = S["min_new_cells"]
        pitch, hfov = photo
        fill = float(S["trunk_fill_fov"])
        turn = TURN_FRAC * hfov
        ny = max(4, int(round(360.0 / turn)))
        pitches = sorted({round(float(pitch), 3), *PITCH[0]})
        lay = [(0.0, pitch, hfov, "photo")]
        lay += [(j * 360.0 / ny, p, fill, "wide") for p in pitches for j in range(ny)]
        lay += [(s * j * turn, pitch, hfov, "narrow") for j in (1, 2) for s in (-1, 1)]
        lay += [(y, p, fill, "wide") for y, p in self.trunk_extra_dirs(fill)    # S20 Z2b: off the 360 / ny grid
                if not any(k0 == "wide" and abs((y - y0 + 180.0) % 360.0 - 180.0) < 1e-6 and abs(p - p0) < 1e-3
                           for y0, p0, _, k0 in lay)]
        Rs = [tp.cam_rot(st["heading"] + y, p) for y, p, f, kd in lay]
        O = [st["pos"] + (0.0 if kd == "photo" else tp.OFFSET) * (-R[:, 2]) for R, (y, p, f, kd) in zip(Rs, lay)]
        A = self.cast_rays(O, Rs, [f for _, _, f, _ in lay], tp.RAYS_W, tp.RAYS_H)
        kind = np.array([kd for *_, kd in lay])
        self.emit(st, st["heading"], pitch, hfov, A, 0, float(self.gains(A, [0])[0]), 1.0, 1.0, 0, photo=True)
        st["views"][-1]["order"] = 1
        st["views"][-1]["g0"] = self.gen_cnt = 1          # F2: the photo is generation 1
        self.commit_known()
        hit0 = A["c"][0] >= 0
        D_photo = float(np.median(A["t"][0][hit0])) if hit0.sum() >= SKY_HITS * hit0.size else None
        left = np.ones(len(lay), bool)
        left[0] = False
        for i, (y, p, f, kd) in enumerate(lay):    # S19 Y1: at fill = the photo's FOV the yaw-0 wide view repeats it
            if i and kd == "wide" and abs(y) < 1e-9 and abs(p - pitch) < 1e-3 and abs(f - hfov) < 1e-6:
                left[i] = False
        if not self.trunk_extra:                   # S20 Z2: the photo (or trunk_widen's one wide view) stays alone
            left[:] = False
        narrow = 1
        rnd = []

        def close():                                    # S19 Y4: a trunk round is one generation, gated as a whole
            self.gen_cnt += 1
            for x in rnd:
                x["g0"] = self.gen_cnt
            self.commit_known()
            rnd.clear()

        while left.any() and len(st["views"]) < tp.MAX_VIEWS_SAFETY:
            idx = np.flatnonzero(left)
            kf, hits = self.known_frac(A, idx)
            gn = self.gains(A, idx)
            ok = self.admit(kf, gn, need) & self.view_ok(A, idx)
            ok &= np.array([self.trunk_pick_ok(st, *lay[i]) for i in idx], bool)
            sc = self.score(gn, kf)
            wide = ok & (kind[idx] == "wide")
            if wide.any():
                j = int(np.flatnonzero(wide)[np.argmax(sc[wide])])
            elif narrow < S["trunk_narrow"] and (ok & (kind[idx] == "narrow")).any():
                nm = ok & (kind[idx] == "narrow")
                j = int(np.flatnonzero(nm)[np.argmax(sc[nm])])
                narrow += 1
            elif rnd:
                close()
                continue
            else:
                break
            i = int(idx[j])
            left[i] = False
            y, p, f, kd = lay[i]
            e = self.emit(st, st["heading"] + y, p, f, A, i, float(gn[j]), float(kf[j]), float(hits[j]), 0)
            e["order"] = self.n_gen
            e["dir"] = f"W{int(round(y)) % 360}P{int(round(p))}" if kd == "wide" else f"N{int(round(y)) % 360}"
            if self.trunk_rounds:
                rnd.append(e)
                if len(rnd) >= self.round_max:
                    close()
                continue
            self.gen_cnt += 1
            e["g0"] = self.gen_cnt                      # F2: each gated trunk view its own generation
            self.commit_known()
        if rnd:
            close()
        st["generated"] = len(st["views"])
        self.trunk_info = {"trunk_views": len(st["views"]), "narrow": narrow, "photo_depth_m":
                           None if D_photo is None else round(D_photo, 2)}
        self.grow_steps(st, pitch, hfov, D_photo)

    def grow_steps(self, st, pitch, hfov, D_photo):
        """D3: stations stepped STEP_DEPTH x the photo's median depth forward / sideways inside the photo frustum
        (ring 0), wide views turned by half the photo FOV; station by station, each view gated in turn."""
        S, g = self.S, self.g
        need = S["min_new_cells"]
        fill = float(S["trunk_fill_fov"])
        cam = S["cam_height"]
        D = D_photo if D_photo is not None else float(self.station_depth(st["pos"][None], [cam])[0])
        step = STEP_DEPTH * D
        h = st["heading"]
        P = []
        for a in STEP_ANGLES:
            yaw = math.radians(h + a * hfov)
            q = st["pos"] + step * np.array([math.cos(yaw), math.sin(yaw), 0.0])
            w = g.walk_at(q[None])[0]
            if np.isfinite(w):
                q[2] = w + cam
            P.append(q)
        P = np.array(P)
        ok = self.valid(P) & self.node_ok(P, np.zeros(len(P))) & los_free(g, np.repeat(st["pos"][None], len(P), 0), P)
        P = P[ok]
        self.trunk_info.update(step_m=round(step, 2), step_candidates=int(len(P)), steps=0)
        if not len(P):
            return
        hag = P[:, 2] - g.walk_at(P)
        bst = self.spacing_b(P, hag, fill)
        turn = TURN_FRAC * hfov
        yl = [h + s * j * turn for j in (0, 1, 2) for s in ((1,) if j == 0 else (-1, 1))]
        pl = sorted({round(float(pitch), 3), -45.0})
        lay = [(k, y, p) for k in range(len(P)) for p in pl for y in yl]
        Rs = [tp.cam_rot(y, p) for _, y, p in lay]
        O = [P[k] + tp.OFFSET * (-R[:, 2]) for (k, _, _), R in zip(lay, Rs)]
        A = self.cast_rays(O, Rs, [fill] * len(lay), tp.RAYS_W, tp.RAYS_H)
        sk = np.array([k for k, _, _ in lay])
        left = np.ones(len(lay), bool)
        done = np.zeros(len(P), bool)
        g_steps, stepped = self.gen_cnt + 1, []
        while not done.all():
            idx = np.flatnonzero(left & ~done[sk])
            if not len(idx):
                break
            kf, _ = self.known_frac(A, idx)
            gn = self.gains(A, idx)
            ok = self.admit(kf, gn, need) & self.view_ok(A, idx)
            if not ok.any():
                break
            sc = self.score(gn, kf)
            k = int(sk[idx[np.flatnonzero(ok)[np.argmax(sc[ok])]]])
            done[k] = True
            if not self.spacing_at(P[k], float(bst[k]), 0, self.gen_cnt + 1):
                continue
            nd = None
            while nd is None or len(nd["views"]) < self.vmax:
                ii = np.flatnonzero(left & (sk == k))
                if not len(ii):
                    break
                kf, hits = self.known_frac(A, ii)
                gn = self.gains(A, ii)
                ok = self.admit(kf, gn, need) & self.view_ok(A, ii)
                if not ok.any():
                    break
                sc = self.score(gn, kf)
                j = int(np.flatnonzero(ok)[np.argmax(sc[ok])])
                i = int(ii[j])
                left[i] = False
                _, y, p = lay[i]
                if nd is None:
                    nd = self.new_node(P[k], y, fill, hag[k], 0, 0, self.field.at(P[k][None])[0], bst[k],
                                       g0=self.gen_cnt + 1)
                    nd["step_from_trunk"] = True
                    self.trunk_info["steps"] += 1
                e = self.emit(nd, y, p, fill, A, i, float(gn[j]), float(kf[j]), float(hits[j]), 0)
                e["order"] = self.n_gen
                if self.trunk_rounds:                   # S19 Y4: the steps are one round against the trunk rounds
                    e["g0"] = g_steps
                    stepped.append(e)
                    continue
                self.gen_cnt += 1
                e["g0"] = self.gen_cnt                  # F2
                self.commit_known()
        if stepped:
            self.gen_cnt = g_steps
            self.commit_known()

    # ---------------------------------------------------------------- S6 bands, D1 rounds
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
        b_t = float(np.asarray(self.spacing_b(pos[None], [S["cam_height"]], hfov)).reshape(-1)[0])
        trunk = {"id": "N0", "parent": None, "depth": 0, "via_view": None, "pos": pos, "heading": heading,
                 "fov": hfov, "hag": hag, "step": None, "real": True, "tier": 0, "ring": 0,
                 "geo": float(self.field.at(pos)[0]), "clearance": float(self.g.clearance(pos[None])[0]),
                 "views": [], "b": b_t, "g0": 1}
        self.nodes.append(trunk)
        self.grow_trunk_mould(trunk, (pitch, hfov))
        C = self.candidates(pos, hfov)
        S["ring_m"] = round(self.band_w, 3)          # check_order (c) compares bands within this distance
        self.C = C
        self.stop = self.grow_bands(C)
        self.finalize_mould()
        return self

    def grow_bands(self, C):
        S = self.S
        need = S["min_new_cells"]
        nst = len(C["pos"])
        real = np.zeros(nst, bool)
        dead = np.zeros(nst, bool)
        nodes_of = {}
        empty = 0
        top = int(C["band"].max()) if nst else 0
        for k in range(1, top + 1):
            if self.n_gen >= MAX_GROWN:
                return f"view safety cap {MAX_GROWN}: after band {k - 1}"
            sts = np.flatnonzero((C["band"] == k) & ~dead)
            vst, vy, vp, vf = self.band_views(C, sts)
            info = {"band": k, "stations": int(len(sts)), "views_cand": len(vst), "gate_ok": 0, "chosen": 0,
                    "spacing_killed": 0, "rounds": []}
            n_band = 0
            if vst:
                vst = np.array(vst)
                Rs = [_rot(y, p) for y, p in zip(vy, vp)]
                O = [C["pos"][s] + tp.OFFSET * (-R[:, 2]) for s, R in zip(vst, Rs)]
                A = self.cast_rays(O, Rs, vf, LO_W, LO_H)
                self.n_lo += len(vst)
                allv = np.arange(len(vst))
                used = np.zeros(len(vst), bool)
                closed = np.zeros(nst, bool)        # a station takes views in one round only (check_order (a))
                full = {}
                cnt = {}
                for r in range(1, MAX_ROUNDS + 1):
                    if self.n_gen >= MAX_GROWN:
                        break
                    g_r = self.gen_cnt + 1                  # F1: the generation this round would form
                    kf, _ = self.known_frac(A, allv)
                    wgt = np.minimum(1.0, kf / GATE_TARGET)
                    if self.prefilter_spacing:      # S18c W2: spacing rules a station out before it is scored
                        for s in np.unique(vst[~used & ~dead[vst] & ~closed[vst]]):
                            if not real[s] and not self.spacing_ok(C, int(s), real, g_r):
                                dead[s] = True
                                info["spacing_killed"] += 1
                    gate = (kf >= GATE) & ~used & ~dead[vst] & ~closed[vst]
                    gn = self.gains(A, allv)
                    heap = [(-float(gn[i] * wgt[i]), int(i)) for i in np.flatnonzero(gate & (gn >= need))]
                    heapq.heapify(heap)
                    done = ~gate
                    chosen = []
                    while heap:
                        _, i = heapq.heappop(heap)
                        s = int(vst[i])
                        if done[i] or dead[s]:
                            continue
                        gi = float(self.gains(A, [i])[0])
                        if gi < need:
                            done[i] = True
                            continue
                        key = gi * float(wgt[i])
                        if heap and key < -heap[0][0]:
                            heapq.heappush(heap, (-key, i))
                            continue
                        if cnt.get(s, 0) >= self.vmax:
                            done[i] = True
                            continue
                        if not real[s] and not self.spacing_ok(C, s, real, g_r):
                            dead[s] = True
                            info["spacing_killed"] += 1
                            continue
                        if i not in full:
                            full[i] = self.cast_rays([O[i]], [Rs[i]], [vf[i]], tp.RAYS_W, tp.RAYS_H)
                            self.n_marched += 1
                        F = full[i]
                        kfi, hits = self.known_frac(F, [0])
                        gf = float(self.gains(F, [0])[0])
                        done[i] = True
                        if not admit(kfi[0], gf, need):
                            continue
                        if not real[s]:
                            real[s] = True
                            nodes_of[s] = self.new_node(C["pos"][s], vy[i], vf[i], C["hag"][s], C["tier"][s], k,
                                                        C["geo"][s], C["b"][s], ci=s, g0=g_r)
                        cnt[s] = cnt.get(s, 0) + 1
                        used[i] = True
                        full.pop(i, None)
                        e = self.emit(nodes_of[s], vy[i], vp[i], vf[i], F, 0, gf, float(kfi[0]), float(hits[0]),
                                      self.n_gen)
                        e["round"] = r
                        e["g0"] = g_r
                        chosen.append(e)
                        if len(chosen) % REFRESH == 0 and heap:
                            live = np.array(sorted({j for _, j in heap if not done[j]}), np.int64)
                            if len(live):
                                gl = self.gains(A, live) * wgt[live]
                                heap = [(-float(x), int(j)) for x, j in zip(gl, live) if x > 0]
                                heapq.heapify(heap)
                    self.number_band(chosen)
                    if chosen:
                        self.gen_cnt = g_r
                    self.commit_known()
                    info["rounds"].append([int(gate.sum()), len(chosen)])
                    for e in chosen:
                        closed[e["node"]["ci"]] = True
                    n_band += len(chosen)
                    if not chosen:
                        break
                info["gate_ok"] = info["rounds"][0][0] if info["rounds"] else 0
            info["chosen"] = n_band
            self.bands.append(info)
            empty = 0 if n_band else empty + 1
            if empty and empty * self.band_w >= S["max_dist"] - 1e-9:
                return f"bands {k - empty + 1}..{k} added no view (gain >= {need} cells and >= {GATE:.0%} known)"
        return f"no stations beyond band {top}"

    def band_views(self, C, sts):
        """The candidate views of a band's stations: (station, yaw, pitch, fov) lists, FOV by the schedule."""
        vst, vy, vp, vf = [], [], [], []
        for s in sts:
            for y, p in self.layout(int(C["tier"][s])):
                vst.append(s)
                vy.append(y)
                vp.append(p)
                vf.append(float(C["fov"][s]))
        return vst, vy, vp, vf

    def spacing_at(self, p, b, band, gen=None, ring_rule=True):
        """S2 / R7: no station that sees p is closer than 0.5 r (r = mean of the two). R3 and check_order (c): none
        that sees it within max(r, band width) is more than one band lower (the 26-neighbour geodesic field reads up
        to ~8 % long, so a pair just under a band width apart can fall two bands apart). F1: none that sees it within r
        has a generation <= ``gen`` - 2 (``gen`` the generation it would join). S20 Z8b: ``ring_rule`` False (a
        fallback station behind a wall) and stations flagged ``behind_wall`` are out of the ring clause ((c))."""
        others = [(n["pos"], n["b"], n["ring"]) for n in self.nodes if n.get("b") is not None]
        g0 = np.array([n.get("g0") or 0 for n in self.nodes if n.get("b") is not None])
        if not others:
            return True
        wall = np.array([bool(n.get("behind_wall")) for n in self.nodes if n.get("b") is not None])
        Q = np.array([o for o, _, _ in others])
        bb = 0.5 * (np.array([x for _, x, _ in others]) + b)
        rg = np.array([x for _, _, x in others])
        d = np.linalg.norm(Q - p, axis=1)
        far = (d < np.maximum(bb, self.band_w or 0.0)) & (rg < band - 1) & ~wall & bool(ring_rule)
        if gen is not None:
            far |= (d < bb) & (self.phase(g0) <= self.phase(gen) - F1_GAP)
        close = np.flatnonzero((d < NN_MIN * bb) | far)
        if not len(close):
            return True
        vis = los_free(self.g, np.repeat(np.asarray(p)[None], len(close), 0), Q[close])
        return not vis.any()

    def spacing_ok(self, C, s, real, gen=None):
        return self.spacing_at(C["pos"][s], float(C["b"][s]), int(C["band"][s]), gen)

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

    # ---------------------------------------------------------------- D5 pruning, S7 budget, output
    def prune_mould(self, gen):
        """F3 sequential pruning (``prune_sequential``) of the generated views in order; the photo is fixed, a later
        view may not fall under GATE known. Returns the kept mask."""
        import time
        S = self.S
        mc = S["prune_min_cells"] or 2 * S["min_new_cells"]
        aggressive = S["prune"] == "aggressive"
        self.prune_info = {"views_before": len(gen), "mode": "aggressive" if aggressive else "lossless",
                           "prune_min_cells": mc if aggressive else None,
                           "coverage_before": round(self.coverage(), 4)}
        if not S["prune"] or not gen:
            return np.ones(len(gen), bool)
        t0 = time.perf_counter()
        book = PairBook([e["cu"] for e in gen], [e["cu_u"] for e in gen], [e["cu_q"] for e in gen])   # E2
        r2_before = int((book.R >= R_STAR - 1e-9).sum())
        cov_before = int(len(book.s0))
        kept, ov0, ov1, steps, blocked = prune_sequential(
            [(e["hu"], e["hcnt"]) for e in gen], [e["nhit"] for e in gen], book, mc, GATE,
            fixed=[j for j, e in enumerate(gen) if e["photo"]], aggressive=aggressive)
        nk = np.zeros(len(book.s0), np.int64)
        np.add.at(nk, np.concatenate([book.segs_of[j] for j in np.flatnonzero(kept)]), 1)
        self.prune_info.update(cells_R2_before=r2_before, cells_R2_after=int((book.R >= R_STAR - 1e-9).sum()),
                               cells_covered_before=cov_before, cells_covered_after=int((nk > 0).sum()),
                               views_pruned=int((~kept).sum()), steps=steps, blocked_by_gate=blocked,
                               known_below_gate_after=int((ov1[kept][1:] < GATE - 1e-9).sum()),
                               seconds=round(time.perf_counter() - t0, 1))
        return kept

    def finalize_mould(self):
        S = self.S
        gen = sorted((e for nd in self.nodes for e in nd["views"]), key=lambda e: e["order"])
        kept = self.prune_mould(gen)
        for j, e in enumerate(gen):
            if not kept[j]:
                e["pruned_from"], e["order"], e["reason"] = e["order"], None, "pruned"
        kgen = [e for j, e in enumerate(gen) if kept[j]]
        cut = None
        # S22 Z14 4: the viewer's goal ring counts against the cap but is kept whole (the wave gives way)
        ring = [e for e in kgen if e.get("ring_goal")] if S["max_views"] > 0 else []
        if ring:
            kgen = [e for e in kgen if not e.get("ring_goal")]
        mv = S["max_views"] - len(ring)
        if S["max_views"] > 0 and len(kgen) > mv:
            unit = [e["g0"] for e in kgen]              # F2: generations as formed in growth
            n_keep = 0
            for j in range(1, len(kgen) + 1):            # the last whole generation (band, round) within the budget
                if j <= mv and (j == len(kgen) or unit[j] != unit[j - 1]):
                    n_keep = j
            # E5: fill the next generation with its best-scoring views that pass the gate against the kept ones
            part = [j for j in range(n_keep, len(kgen)) if unit[j] == unit[n_keep]]
            known = np.zeros(len(self.covered), bool)
            for e in kgen[:n_keep]:
                known[self.fill_hits(e)[0]] = True
            sky = SKY_HITS * tp.RAYS_W * tp.RAYS_H
            take = []
            for j in sorted(part, key=lambda j: (not kgen[j]["photo"], -float(self.score(kgen[j]["new_cells"],
                                                                                     kgen[j]["overlap_frac"])), j)):
                if n_keep + len(take) >= mv:
                    break
                e = kgen[j]
                hu, hcnt, nhit, ksky = self.fill_hits(e)
                kf = ksky if nhit < sky else float(hcnt[known[hu]].sum()) / max(1, nhit)
                if e["photo"] or kf >= self.known_lo - 1e-9 or self.fill_hop(e, [kgen[t] for t in take]):
                    take.append(j)
            take = set(take)
            e0 = kgen[n_keep]
            cut = f"after {n_keep} views (whole generations) + {len(take)} of {len(part)} views of band " \
                  f"{e0['node']['ring']} round {e0.get('round') or 0} (best score, gate passed) = {n_keep + len(take)} <= {mv}"
            stay = [e for j, e in enumerate(kgen) if j < n_keep or j in take]
            for j, e in enumerate(kgen):
                if not (j < n_keep or j in take):
                    e["budget_from"], e["order"], e["reason"] = e["order"], None, "budget"
            kgen = stay
            self.stop = f"view budget {S['max_views']} (kept views): cut {cut}; plan stop: {self.stop}"
        kgen = kgen + ring
        self.budget_cut = cut
        for o, e in enumerate(kgen, 1):
            e["order"] = o
        self.make_generations(kgen)
        alive = [self.nodes[0]] + [nd for nd in self.nodes[1:] if any(e["order"] for e in nd["views"])]
        ids = {id(nd) for nd in alive}
        self.pruned_nodes = [nd for nd in self.nodes if id(nd) not in ids]
        self.nodes = alive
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
        self.n_gen = len(kgen)
        gain = np.bincount(first[self.covered & self.g.reach], minlength=len(kgen) + 1)[1:len(kgen) + 1]
        cum = np.cumsum(gain)
        self.curve = [[o, round(float(cum[o - 1]) / max(1, self.n_reach), 5)] for o in range(1, len(kgen) + 1)]
        self.prune_info.update(views_after=len(kgen), coverage_after=round(self.coverage(), 4),
                               nodes_dropped=len(self.pruned_nodes))
        # parents: the nearest kept station of an earlier ring that is geodesically nearer (else the trunk)
        trunk = self.nodes[0]
        for nd in self.nodes[1:]:
            prev = [m for m in self.nodes if m is trunk or (m["ring"] < nd["ring"] and m["geo"] < nd["geo"])]
            P = np.array([m["pos"] for m in prev])
            par = prev[int(np.argmin(np.linalg.norm(P - nd["pos"], axis=1)))]
            nd["parent"] = par["id"]
            fv = min((e for e in par["views"] if e["order"]), key=lambda e: e["order"])
            nd["via_view"] = f"{par['id']}-{fv['dir']}"
            nd["step"] = round(float(np.linalg.norm(nd["pos"] - par["pos"])), 3)
        for nd in self.nodes + self.pruned_nodes:
            nd["generated"] = sum(1 for e in nd["views"] if e["order"])
            nd["coverage"] = 0.0
        self.views = [dict(e, node=nd["id"], level=nd["depth"], id=f"{nd['id']}-{e['dir']}")
                      for nd in self.nodes + self.pruned_nodes for e in nd["views"]]

    def make_generations(self, kgen):
        """E4: generation = (band, round) of the kept views, numbered 1, 2, ... outward (the trunk phase, band 0
        round 0 with the photo, is generation 1); requests by ``group_requests``. Sets view ``gen``, ``request`` (1..
        within its generation), ``gen_k`` (1.. within its generation, the label gen.k) and node ``gen`` (its first)."""
        units = {}
        for e in kgen:
            units.setdefault(int(e["g0"]), []).append(e)      # F2: (band, round), each trunk-phase view alone
        self.generations = []
        for g, vs in enumerate(units.values(), 1):
            band, rnd = int(vs[0]["node"]["ring"]), int(vs[0].get("round") or 0)
            reqs = group_requests([e["hu"] for e in vs])
            for q, r in enumerate(reqs, 1):
                for i in r:
                    vs[i]["request"] = q
            for k, e in enumerate(vs, 1):
                e["gen"], e["gen_k"] = g, k
                nd = e["node"]
                nd["gen"] = min(nd.get("gen") or g, g)
            self.generations.append({"gen": g, "band": band, "round": rnd, "views": len(vs),
                                     "requests": [[f"{vs[i]['node']['id']}-{vs[i]['dir']}" for i in r] for r in reqs]})

    def info(self):
        tiers = {}
        for n in self.nodes:
            tiers[n["tier"]] = tiers.get(n["tier"], 0) + 1
        rs = [len(r) for g in self.generations for r in g["requests"]]
        gs = {"generations": len(self.generations), "requests": len(rs),
              "request_size": {"min": min(rs), "median": float(np.median(rs)), "max": max(rs),
                               "singletons": sum(1 for x in rs if x == 1)} if rs else None,
              "views_per_generation": {"min": min(g["views"] for g in self.generations),
                                       "median": float(np.median([g["views"] for g in self.generations])),
                                       "max": max(g["views"] for g in self.generations)} if self.generations else None}
        return {"method": "mould", "generation_stats": gs, "bands": len(self.bands), "band_m": round(self.band_w or 0.0, 3),
                "band_stats": self.bands, "nodes_per_tier": tiers, "candidates": self.cinfo, "field": self.field.info,
                "budget_cut": self.budget_cut, "rings": len(self.bands), "trunk": self.trunk_info,
                "prune": self.prune_info, "gate": GATE, "gate_target": GATE_TARGET,
                "coverage_surface": round(float(self.covered[self.g.surf].mean()) if self.g.surf.any() else 0.0, 4)}
