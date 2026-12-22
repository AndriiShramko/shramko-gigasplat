"""S16d H1 and H6 (docs/wip/growth-tree-s16.md): the geodesic distance from the trunk through free space (the
"temperature" of the wave) and the order checks of a growth tree.

H1. The field runs on the coverage cells (``grid.cell`` voxels a side, 0.6 m on the real grid) in the camera band:
from the walkable ground up to the top tier plus ``GEO_MARGIN_M``. A cell is free when none of its voxels is occupied;
moves go to the 26 neighbours with Euclidean weights and never cut a corner (every cell of the move's bounding box
is free). So the wave passes every gap of at least 7 voxels (1.05 m, about 2 x clearance) and no thin wall. Down-tier
positions lie under this band; the planner gives them the field value of the tier-0 point above plus the drop.

H6. ``check_order(tree, grid)`` checks (a) every node's views are consecutive, (b) every view of ring k comes before
every view of a higher ring, (c) two nodes closer than ``ring_m`` with a free line of sight are at most one ring apart,
(d) geo_dist(child) > geo_dist(parent), (e) Spearman(view order, geo_dist) >= ``SPEARMAN_MIN``.
"""
from __future__ import annotations

import itertools
import math
import time

import numpy as np

GEO_MARGIN_M = 1.0      # the band reaches this far above the top tier's camera height
WALK_FILL_M = 4.0       # columns without walkable ground within this of one that has it take its height (over drops)
SPEARMAN_MIN = 0.9      # H6 (e)


class OrderError(RuntimeError):
    """plan(): the order checks (a)-(d) failed."""


def band_of(S):
    """(lo, hi) of the camera band over the walkable ground, metres."""
    cam = float(S.get("cam_height", 1.6))
    if str(S.get("growth", "wave")).lower() == "mould":     # S17: up layers at cam x 2^k (mould_plan.mould_band_top)
        return 0.0, cam * 2.0 ** int(S.get("tiers_up", 3)) + GEO_MARGIN_M
    return 0.0, cam + int(S.get("tiers_up", 1)) * float(S.get("tier_dz_up", 2.5)) + GEO_MARGIN_M


class GeoField:
    """Geodesic distance (m) from the source through the free cells of the band. ``at(P)``: per point, the smallest
    (cell value + distance to that cell's centre) over the 27 cells around it; inf where none is reached."""

    def __init__(self, corner, cs, shape, D, src, info, W=None):
        self.corner, self.cs, self.shape, self.D, self.src, self.info, self.W = corner, cs, shape, D, src, info, W
        n = np.array(shape) + 2
        self.st = np.array([n[1] * n[2], n[2], 1], np.int64)

    def at(self, P):
        P = np.atleast_2d(np.asarray(P, np.float64))
        q = np.floor((P - self.corner) / self.cs).astype(np.int64)
        best = np.full(len(P), np.inf)
        hi = np.array(self.shape)
        for d in itertools.product((-1, 0, 1), repeat=3):
            qq = q + d
            ok = ((qq >= 0) & (qq < hi)).all(1)
            if not ok.any():
                continue
            v = np.full(len(P), np.inf)
            v[ok] = self.D[(qq[ok] + 1) @ self.st]
            c = self.corner + (qq + 0.5) * self.cs
            best = np.minimum(best, v + np.linalg.norm(P - c, axis=1))
        return best


    def walk_at(self, P):
        """The band's walkable ground (filled over drops, ``WALK_FILL_M``) at each point's column; NaN = none."""
        P = np.atleast_2d(np.asarray(P, np.float64))
        q = np.floor((P[:, :2] - self.corner[:2]) / self.cs).astype(np.int64)
        ok = (q >= 0).all(1) & (q[:, 0] < self.W.shape[0]) & (q[:, 1] < self.W.shape[1])
        out = np.full(len(P), np.nan)
        out[ok] = self.W[q[ok, 0], q[ok, 1]]
        return out


def fill_walk(W, n):
    """NaN columns next to walkable ground take the highest neighbour, ``n`` rings outward (8-neighbours)."""
    W = W.copy()
    for _ in range(n):
        nan = ~np.isfinite(W)
        if not nan.any():
            break
        P = np.pad(W, 1, constant_values=np.nan)
        sx, sy = W.shape
        m = np.fmax.reduce([P[1 + dx:1 + dx + sx, 1 + dy:1 + dy + sy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                            if dx or dy])
        W[nan] = m[nan]
    return W


def geo_field(grid, src, settings=None, seeds=None):
    """H1: label-correcting Dijkstra from ``src`` (the trunk) over the free cells of the camera band.
    ``seeds`` (walk plan N1b W1): extra sources (points n x 3, start distances n); each takes the nearest free band
    cell within 2 cells (start distance + the way to the cell centre); a seed with no such cell is skipped."""
    t0 = time.perf_counter()
    S = settings or {}
    c, vox = grid.cell, grid.vox
    cs = c * vox
    sx, sy, sz = grid.shape
    cx, cy = sx // c, sy // c
    lo_rel, hi_rel = band_of(S)
    W = fill_walk(grid.walk[c // 2::c, c // 2::c][:cx, :cy].astype(np.float64), int(math.ceil(WALK_FILL_M / cs)))
    fin = np.isfinite(W)
    if not fin.any():
        raise ValueError("the grid has no walkable ground")
    oz = float(grid.origin[2])
    k0 = max(0, int(math.floor((np.nanmin(W) + lo_rel - oz) / cs)))
    k1 = min(sz // c, int(math.ceil((np.nanmax(W) + hi_rel - oz) / cs)))
    nz = k1 - k0
    d3 = grid.dist.reshape(sx, sy, sz)
    blk = np.empty((cx, cy, nz), np.uint8)
    for i in range(cx):                                # min of the distance field per cell: 0 = an occupied voxel
        blk[i] = d3[i * c:(i + 1) * c, :cy * c, k0 * c:k1 * c].reshape(c, cy, c, nz, c).min(axis=(0, 2, 4))
    zc = oz + (np.arange(k0, k1) + 0.5) * cs
    Wn = np.where(fin, W, np.inf)[..., None]
    free = (blk >= 1) & (zc >= Wn + lo_rel) & (zc <= Wn + hi_rel)
    del blk
    t1 = time.perf_counter()
    shape = (cx, cy, nz)
    F = np.zeros((cx + 2, cy + 2, nz + 2), bool)
    F[1:-1, 1:-1, 1:-1] = free
    Ff = F.ravel()
    st = np.array([(cy + 2) * (nz + 2), nz + 2, 1], np.int64)
    corner = np.array([grid.origin[0], grid.origin[1], oz + k0 * cs])
    moves = []                                         # (flat offset, weight m, allowed-from mask)
    for d in itertools.product((-1, 0, 1), repeat=3):
        if d == (0, 0, 0):
            continue
        ok = Ff.copy()
        for s in itertools.product(*[(0, x) if x else (0,) for x in d]):
            if any(s):
                so = int(np.dot(s, st))
                sh = np.zeros_like(Ff)
                if so > 0:
                    sh[:-so] = Ff[so:]
                else:
                    sh[-so:] = Ff[:so]
                ok &= sh
        moves.append((int(np.dot(d, st)), cs * math.sqrt(sum(x * x for x in d)), ok))
    q = np.floor((np.asarray(src, np.float64) - corner) / cs).astype(np.int64)
    D = np.full(Ff.size, np.inf, np.float32)
    s0, best = None, np.inf
    for d in sorted(itertools.product(range(-2, 3), repeat=3), key=lambda x: sum(v * v for v in x)):
        qq = q + d
        if ((qq >= 0) & (qq < shape)).all() and free[tuple(qq)]:
            r = float(np.linalg.norm(corner + (qq + 0.5) * cs - src))
            if r < best:
                s0, best = int((qq + 1) @ st), r
    if s0 is None:
        raise ValueError(f"no free band cell within 2 cells of the source {np.round(src, 2).tolist()}")
    D[s0] = best
    frontier = np.array([s0], np.int64)
    n_seed = n_seeded = 0
    if seeds is not None and len(seeds[0]):
        SP, sd = np.atleast_2d(np.asarray(seeds[0], np.float64)), np.asarray(seeds[1], np.float64).reshape(-1)
        n_seed = len(SP)
        qs = np.floor((SP - corner) / cs).astype(np.int64)
        bd, bc = np.full(n_seed, np.inf), np.full(n_seed, -1, np.int64)
        for d in itertools.product(range(-2, 3), repeat=3):
            qq = qs + d
            ok = ((qq >= 0) & (qq < shape)).all(1)
            ok[ok] = free[qq[ok, 0], qq[ok, 1], qq[ok, 2]]
            r = np.where(ok, np.linalg.norm(corner + (qq + 0.5) * cs - SP, axis=1), np.inf)
            m = r < bd
            bd[m], bc[m] = r[m], ((qq[m] + 1) @ st)
        k = bc >= 0
        n_seeded = int(k.sum())
        for c_, v in zip(bc[k], (sd + bd)[k]):
            D[c_] = min(D[c_], np.float32(v))
        frontier = np.unique(np.r_[frontier, bc[k]])
    rounds = relax = 0
    while frontier.size:
        rounds += 1
        dF = D[frontier]
        out = []
        for of, w, ok in moves:
            m = ok[frontier]
            nb = frontier + of
            cand = dF + np.float32(w)
            m &= cand < D[nb]
            if m.any():
                nb = nb[m]
                D[nb] = cand[m]
                out.append(nb)
        frontier = np.unique(np.concatenate(out)) if out else np.zeros(0, np.int64)
        relax += frontier.size
    reached = np.isfinite(D)
    info = {"cell_m": round(cs, 3), "band_m": [lo_rel, round(hi_rel, 3)], "shape": list(shape),
            "free_cells": int(free.sum()), "reached_cells": int(reached.sum()), "rounds": rounds, "updates": relax,
            "max_m": round(float(D[reached].max()), 2), "build_s": round(t1 - t0, 2),
            "dijkstra_s": round(time.perf_counter() - t1, 2)}
    if n_seed:
        info.update(seeds=n_seed, seeds_in_band=n_seeded)
    return GeoField(corner, cs, shape, D, np.asarray(src, np.float64), info, W)


def _rank(x):
    x = np.asarray(x, np.float64)
    o = np.argsort(x, kind="mergesort")
    xs = x[o]
    starts = np.r_[0, np.flatnonzero(xs[1:] != xs[:-1]) + 1]
    ends = np.r_[starts[1:], len(x)]
    r = np.empty(len(x))
    r[o] = np.repeat((starts + ends - 1) / 2.0, ends - starts)
    return r


def spearman(a, b):
    if len(a) < 3:
        return 1.0
    ra, rb = _rank(a), _rank(b)
    ra, rb = ra - ra.mean(), rb - rb.mean()
    den = math.sqrt(float((ra * ra).sum() * (rb * rb).sum()))
    return float((ra * rb).sum() / den) if den > 0 else 1.0


def los_free(grid, A, B):
    """True where the straight segment A[i] -> B[i] crosses no occupied voxel."""
    A, B = np.atleast_2d(A).astype(np.float64), np.atleast_2d(B).astype(np.float64)
    out = np.ones(len(A), bool)
    L = np.linalg.norm(B - A, axis=1)
    m = L > 1e-6
    if m.any():
        hit, _ = grid.march(A[m], (B[m] - A[m]) / L[m, None], tmax=float(L[m].max()))
        # march's tmax is shared: a hit past a pair's own length does not block it
        hit_t = np.full(int(m.sum()), np.inf)
        h = hit >= 0
        if h.any():
            hp = grid.centre(grid.unflat(hit[h]))
            hit_t[h] = np.linalg.norm(hp - A[m][h], axis=1) - 0.5 * math.sqrt(3) * grid.vox
        out[m] = hit_t >= L[m]
    return out


def node_geo(tree, field):
    """geo_dist of every node: the stored value, else the field at its position."""
    pos = np.array([n["position"] for n in tree["nodes"]], np.float64)
    geo = np.array([np.nan if n.get("geo_dist") is None else float(n["geo_dist"]) for n in tree["nodes"]])
    miss = np.isnan(geo)
    if miss.any():
        geo[miss] = field.at(pos[miss])
    return pos, geo


def order_ground(grid, tree):
    """S18b: the ground the tree was planned on. A viewer-objective tree (``tree["viewer"]["zone"]``) stood on the M1
    zone of its source (``viewer_plan.ViewerMould.place_trunk``), which replaces the walk map where it is defined; its
    geodesic field must be seeded there too (on mexica the walk map is the valley floor and the trunk stands on the
    bridge, so the band over the walk map holds no free cell near the trunk). -> a shallow copy of ``grid`` with that
    walk map, or ``grid`` itself for other trees."""
    src = ((tree.get("viewer") or {}).get("zone") or {}).get("trunk")
    if src is None or grid.walk is None:
        return grid
    import copy
    from gigasplat.plan import viewer_cover as vc
    Z, _ = vc.viewer_zone(grid, src)
    g = copy.copy(grid)
    g.walk = np.where(np.isfinite(Z), Z, grid.walk).astype(grid.walk.dtype)
    return g


def check_order(tree, grid, field=None, settings=None) -> dict:
    """H6 on a tree.json dict. Nodes without ``ring`` / ``geo_dist`` (older trees) get them from the field (rings of
    ``ring_m``; the trunk is ring 0, every other node at least ring 1). Returns a report: ``ok`` ((a)-(d)),
    ``spearman_ok`` ((e)), per check its counts, and ``problems``."""
    S = dict(tree.get("settings") or {})
    S.update(settings or {})
    ring_m = float(S.get("ring_m", 4.0))
    nodes = tree["nodes"]
    idx = {n["id"]: k for k, n in enumerate(nodes)}
    trunk = next(k for k, n in enumerate(nodes) if n.get("parent") is None)
    t0 = time.perf_counter()
    if field is None:
        field = geo_field(order_ground(grid, tree), np.array(nodes[trunk]["position"], np.float64), S)
    pos, geo = node_geo(tree, field)
    ring = np.array([int(n["ring"]) if n.get("ring") is not None else
                     (0 if k == trunk else max(1, int(geo[k] // ring_m)) if np.isfinite(geo[k]) else -1)
                     for k, n in enumerate(nodes)])
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    o = np.array([v["order"] for v in gen], np.int64)
    vn = np.array([idx[v["node"]] for v in gen], np.int64)
    rep = {"ring_m": ring_m, "nodes": len(nodes), "views": len(gen), "field": field.info,
           "geo_from_field": int(sum(1 for n in nodes if n.get("geo_dist") is None)),
           "geo_unreached_nodes": int((~np.isfinite(geo)).sum())}
    # (a) consecutive views per node
    bad_a = []
    for k in np.unique(vn):
        ok_ = o[vn == k]
        if ok_.max() - ok_.min() + 1 != len(ok_):
            bad_a.append(nodes[k]["id"])
    rep["a"] = {"nodes_split": len(bad_a), "examples": bad_a[:8]}
    # (b) ring order: no view of a higher ring before a view of a lower ring
    lb = np.array([bool(v.get("look_back")) or bool(v.get("behind_wall")) for v in gen], bool)   # S19 Y5: the
    # closing look-back round; S20 Z8b: a fallback view toward an area no earlier view saw (behind a wall)
    rv = np.where(lb, np.iinfo(np.int64).min, ring[vn])            # is not outward growth: out of (b)
    rings = np.unique(rv[~lb])
    first = {r: int(o[rv == r].min()) for r in rings}
    last = {r: int(o[rv == r].max()) for r in rings}
    minhigher = {r: min([first[s] for s in rings if s > r], default=np.iinfo(np.int64).max) for r in rings}
    late = int(sum(int((o[rv == r] > minhigher[r]).sum()) for r in rings))
    pairs_b = [[int(r), int(s)] for r, s in zip(rings[:-1], rings[1:]) if last[r] > first[s]]
    rep["b"] = {"rings": len(rings), "views_after_a_higher_ring_started": late, "ring_pairs_overlapping": len(pairs_b),
                "examples": pairs_b[:8]}
    # (b) S17b D1: a round inside a band counts as a sub-band: within a ring no view of an earlier round comes after
    # a view of a later round (views without "round" count as round 0)
    rd = np.array([int(v.get("round") or 0) for v in gen], np.int64)
    late_r = 0
    for r in rings:
        m = np.flatnonzero(rv == r)
        rr = rd[m][np.argsort(o[m], kind="stable")]
        if len(rr) > 1:
            late_r += int((rr[1:] < np.maximum.accumulate(rr)[:-1]).sum())
    rep["b"]["round_views_out_of_order"] = late_r
    # (c) close, mutually visible nodes are at most one ring apart
    dd = np.linalg.norm(pos[:, None] - pos[None], axis=2)
    I, J = np.nonzero(np.triu(dd < ring_m, 1))
    vis = los_free(grid, pos[I], pos[J]) if len(I) else np.zeros(0, bool)
    I, J = I[vis], J[vis]
    wall = np.array(sorted({idx[v["node"]] for v in gen if v.get("behind_wall")}), np.int64)   # S20 Z8b: out of (c)
    keep = ~(np.isin(I, wall) | np.isin(J, wall))
    n_wall = int((~keep).sum())
    I, J = I[keep], J[keep]
    far = np.abs(ring[I] - ring[J]) > 1
    fo = {}
    for v in gen:
        fo.setdefault(idx[v["node"]], v["order"])
    gaps = np.array([abs(fo.get(i, 0) - fo.get(j, 0)) for i, j in zip(I, J) if i in fo and j in fo])
    worst = []
    if len(gaps):
        for t in np.argsort(-gaps)[:3]:
            i, j = [(i, j) for i, j in zip(I, J) if i in fo and j in fo][t]
            worst.append({"nodes": [nodes[i]["id"], nodes[j]["id"]], "first_orders": [fo[i], fo[j]],
                          "rings": [int(ring[i]), int(ring[j])], "dist_m": round(float(dd[i, j]), 2)})
    rep["c"] = {"visible_close_pairs": int(len(I)), "ring_gap_gt_1": int(far.sum()), "behind_wall_pairs": n_wall,
                "examples": [[nodes[i]["id"], nodes[j]["id"], int(ring[i]), int(ring[j])]
                             for i, j in zip(I[far][:8], J[far][:8])],
                "max_first_order_gap": int(gaps.max()) if len(gaps) else 0, "worst_order_gaps": worst}
    # (d) children strictly farther than their parents
    bad_d = [[n["id"], n["parent"], round(float(geo[k]), 2), round(float(geo[idx[n["parent"]]]), 2)]
             for k, n in enumerate(nodes) if n.get("parent") is not None and not geo[k] > geo[idx[n["parent"]]]]
    rep["d"] = {"children_not_farther": len(bad_d), "examples": bad_d[:8]}
    # (e) Spearman(order, geo)
    fin = np.isfinite(geo[vn])
    rho = spearman(o[fin], geo[vn][fin]) if fin.any() else 0.0
    rep["e"] = {"spearman": round(rho, 4), "min": SPEARMAN_MIN}
    P = []
    if bad_a:
        P.append(f"(a) {len(bad_a)} nodes have views that are not consecutive")
    if late or pairs_b:
        P.append(f"(b) {late} views come after a higher ring started; {len(pairs_b)} ring pairs overlap in order")
    if late_r:
        P.append(f"(b) {late_r} views of an earlier round come after a later round of their ring started")
    if far.any():
        P.append(f"(c) {int(far.sum())} of {len(I)} visible pairs closer than {ring_m:g} m are > 1 ring apart")
    if bad_d:
        P.append(f"(d) {len(bad_d)} children are not farther from the trunk than their parents")
    if rep["geo_unreached_nodes"]:
        P.append(f"(d) {rep['geo_unreached_nodes']} nodes are not reached by the geodesic field")
    rep["ok"] = not P
    rep["spearman_ok"] = rho >= SPEARMAN_MIN
    if not rep["spearman_ok"]:
        P.append(f"(e) Spearman(order, geo_dist) {rho:.3f} < {SPEARMAN_MIN}")
    rep["problems"] = P
    rep["check_s"] = round(time.perf_counter() - t0, 2)
    return rep
