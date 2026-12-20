"""Greedy view cover of a level (spec §4.4).

Bins of a view (c − x) at sample x with normal n: elevation from n in [0, 30), [30, 60), [60, 85]° and azimuth 8 × 45°
in the tangent plane from t0 (``candidates.tangent_frame``). A sample is covered by ≥ ``min_views`` counting views
spread over ≥ 2 bins; coverable when all candidates together would cover it. Greedy: score = Σ over samples (+1 per
new counting view while views < min_views, +1 per new bin while bins < 2); ties → smaller distance of the camera centre
to the nearest primitive, then lower candidate id. Stops when every coverable sample is covered or the best score is 0.
The score never grows as views are added, so a lazy heap gives the exact greedy order.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field

import numpy as np

from gigasplat.detail.field import path_foot
from gigasplat.plan.candidates import Candidates, make_candidates, tangent_frame
from gigasplat.plan.gsd import pair_gsd_m
from gigasplat.plan.levels import PlanParams, counts, group_median
from gigasplat.plan.visibility import visibility_occupancy, visible_pairs

ELEV_EDGES_DEG = (30.0, 60.0)
N_AZIMUTH = 8
N_BINS = (len(ELEV_EDGES_DEG) + 1) * N_AZIMUTH
MIN_BINS = 2
D_MAX_RADIUS = 1.5  # samples within 1.5·d_max of a candidate are tested


def view_bins(pos, normal, centres) -> np.ndarray:
    """Bin id ``elevation·8 + azimuth`` of the views from ``centres`` at samples ``pos`` with ``normal``."""
    pos, normal = np.asarray(pos, np.float64).reshape(-1, 3), np.asarray(normal, np.float64).reshape(-1, 3)
    to = np.asarray(centres, np.float64).reshape(-1, 3) - pos
    to /= np.linalg.norm(to, axis=1, keepdims=True)
    elev = np.degrees(np.arccos(np.clip(np.sum(normal * to, axis=1), -1.0, 1.0)))
    eb = np.searchsorted(np.asarray(ELEV_EDGES_DEG), elev, side="right")
    t0, t1 = tangent_frame(normal)
    az = np.degrees(np.arctan2(np.sum(to * t1, axis=1), np.sum(to * t0, axis=1))) % 360.0
    ab = np.minimum((az // (360.0 / N_AZIMUTH)).astype(np.int64), N_AZIMUTH - 1)
    return eb.astype(np.int64) * N_AZIMUTH + ab


def primitive_distance(primitives, points) -> np.ndarray:
    """World distance of each point to the nearest primitive (point, polyline, box with 0 inside); 0 without any."""
    x = np.asarray(points, np.float64).reshape(-1, 3)
    best = np.full(len(x), np.inf)
    for p in primitives:
        if p.kind == "point":
            d = np.linalg.norm(x - np.asarray(p.at_m), axis=1)
        elif p.kind == "volume":
            lo, hi = np.asarray(p.box_min_m), np.asarray(p.box_max_m)
            d = np.linalg.norm(np.maximum(np.maximum(lo - x, 0.0), x - hi), axis=1)
        else:
            d = path_foot(np.asarray(p.points_m, np.float64), x)[0]
        best = np.minimum(best, d)
    return np.where(np.isfinite(best), best, 0.0)


@dataclass
class CoverResult:
    chosen: np.ndarray  # candidate ids in greedy order
    views: np.ndarray  # per sample, counting views of the chosen candidates
    n_bins: np.ndarray  # per sample, distinct bins of those views
    covered: np.ndarray  # bool per sample
    coverable: np.ndarray  # bool per sample

    @property
    def uncovered(self) -> np.ndarray:
        return np.nonzero(~self.covered)[0]


def cover(pair_cand, pair_sample, pair_bin, n_cand: int, n_samples: int, min_views: int, tie=None) -> CoverResult:
    """Greedy cover over counting-view pairs (candidate, sample, bin); samples are 0 … n_samples−1.
    ``tie`` (per candidate) breaks equal scores, smaller first; then the lower candidate id."""
    pc, ps, pb = (np.asarray(a, np.int64) for a in (pair_cand, pair_sample, pair_bin))
    order = np.argsort(pc, kind="stable")
    pc, ps, pb = pc[order], ps[order], pb[order]
    ptr = np.searchsorted(pc, np.arange(n_cand + 1))
    tie = np.zeros(n_cand) if tie is None else np.asarray(tie, np.float64)

    all_views = np.bincount(ps, minlength=n_samples)
    all_mask = np.zeros(n_samples, np.int64)
    np.bitwise_or.at(all_mask, ps, np.left_shift(np.int64(1), pb))
    all_bins = np.array([bin(int(m)).count("1") for m in all_mask], np.int64)
    coverable = (all_views >= min_views) & (all_bins >= MIN_BINS)

    views = np.zeros(n_samples, np.int64)
    mask = np.zeros(n_samples, np.int64)
    n_bins = np.zeros(n_samples, np.int64)

    def score(c: int) -> int:
        s, b = ps[ptr[c]:ptr[c + 1]], pb[ptr[c]:ptr[c + 1]]
        new_bin = ((mask[s] >> b) & 1) == 0
        return int(np.sum(views[s] < min_views) + np.sum(new_bin & (n_bins[s] < MIN_BINS)))

    heap = [(-2 * int(ptr[c + 1] - ptr[c]), float(tie[c]), c) for c in range(n_cand) if ptr[c + 1] > ptr[c]]
    heapq.heapify(heap)
    left = int(coverable.sum())
    chosen = []
    while heap and left > 0:
        _, t, c = heapq.heappop(heap)
        sc = score(c)
        if sc <= 0:
            continue
        key = (-sc, t, c)
        if heap and key > heap[0]:
            heapq.heappush(heap, key)
            continue
        s, b = ps[ptr[c]:ptr[c + 1]], pb[ptr[c]:ptr[c + 1]]
        was = (views[s] >= min_views) & (n_bins[s] >= MIN_BINS)
        views[s] += 1
        new_bin = ((mask[s] >> b) & 1) == 0
        mask[s] |= np.left_shift(np.int64(1), b)
        n_bins[s] += new_bin
        now = (views[s] >= min_views) & (n_bins[s] >= MIN_BINS)
        left -= int(np.sum(now & ~was & coverable[s]))
        chosen.append(c)
    covered = (views >= min_views) & (n_bins >= MIN_BINS)
    return CoverResult(np.asarray(chosen, np.int64), views, n_bins, covered, coverable)


@dataclass
class LevelPlan:
    level: int
    samples: np.ndarray  # proxy rows of the level samples
    g_l_m: np.ndarray  # target per level sample (m/px)
    candidates: Candidates
    result: CoverResult
    cameras: list = field(default_factory=list)  # Camera L{l}-nnnnn of the chosen candidates, by candidate id
    achieved_m: np.ndarray | None = None  # median g_c of the chosen cameras that see each level sample (NaN: none)
    seen_cam: np.ndarray | None = None  # visible pairs of the chosen cameras: row in ``cameras``
    seen_sample: np.ndarray | None = None  # … and level-sample index

    @property
    def uncovered_ids(self) -> np.ndarray:
        """Proxy sample ids left uncovered (they go to the report)."""
        return self.samples[self.result.uncovered]


def plan_cover(params: PlanParams, proxy, occ_near, idx, g_l_m, level: int, primitives=()) -> LevelPlan:
    """Candidates, visibility, counting views, bins and the greedy cover for the level samples ``idx``.
    Visibility marches on ``visibility_occupancy(proxy)`` (dilated, cached); ``occ_near`` rejects candidates."""
    occ = visibility_occupancy(proxy)
    idx = np.asarray(idx, np.int64)
    g_l_m = np.asarray(g_l_m, np.float64)
    cands = make_candidates(proxy, idx, g_l_m, params, occ_near)
    if len(cands):
        d_max = float(cands.d.max())
        ci, si = visible_pairs(cands.c2w, params.hfov_deg, params.width, params.height, occ, proxy.pos[idx],
                               proxy.normal[idx], max_dist=D_MAX_RADIUS * d_max)
    else:
        ci = si = np.zeros(0, np.int64)
    g_c = pair_gsd_m(cands.centres[ci], proxy.pos[idx][si], params.hfov_deg, params.width, params.factor)
    ok = counts(g_c, g_l_m[si])
    bins = view_bins(proxy.pos[idx][si[ok]], proxy.normal[idx][si[ok]], cands.centres[ci[ok]])
    tie = primitive_distance(primitives, cands.centres)
    res = cover(ci[ok], si[ok], bins, len(cands), len(idx), params.min_views, tie)
    rows = np.sort(res.chosen)
    chosen = np.isin(ci, rows)
    achieved = group_median(si[chosen], g_c[chosen], len(idx))
    return LevelPlan(level, idx, g_l_m, cands, res, cands.cameras(rows, level, params), achieved,
                     np.searchsorted(rows, ci[chosen]), si[chosen])
