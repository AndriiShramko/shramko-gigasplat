"""S4a candidates + greedy cover (spec §4.4): box room and canal; every coverable sample gets ≥ min_views counting
views in ≥ 2 bins, checked again from scratch on the chosen cameras."""
import math

import numpy as np
import pytest

from gigasplat.examples import box_room
from gigasplat.examples import synthetic_canal as canal
from gigasplat.geometry.proxy import build_proxy
from gigasplat.plan.candidates import make_candidates, tangent_frame, thin
from gigasplat.plan.cover import cover, plan_cover, view_bins
from gigasplat.plan.gsd import pair_gsd_m
from gigasplat.plan.levels import PlanParams, counts
from gigasplat.plan.visibility import Occupancy, visibility_occupancy, visible_pairs

G_L = 0.005  # 5 mm: d = 5.54 m, candidate cells 2 m


def setup(splats, params, idx_filter=None):
    proxy = build_proxy(splats, v=0.25, s=0.5)
    occ, near = visibility_occupancy(proxy), Occupancy.from_proxy(proxy, dilate=1)
    idx = np.arange(len(proxy)) if idx_filter is None else np.nonzero(idx_filter(proxy.pos))[0]
    plan = plan_cover(params, proxy, near, idx, np.full(len(idx), G_L), level=1)
    return proxy, occ, idx, plan


def recount(params, proxy, occ, idx, plan):
    """Views and bins of the chosen cameras, recomputed from their poses."""
    c2w = np.stack([c.c2w for c in plan.cameras])
    ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, occ, proxy.pos[idx], proxy.normal[idx])
    g = pair_gsd_m(c2w[ci, :3, 3], proxy.pos[idx][si], params.hfov_deg, params.width)
    ok = counts(g, G_L)
    ci, si = ci[ok], si[ok]
    views = np.bincount(si, minlength=len(idx))
    b = view_bins(proxy.pos[idx][si], proxy.normal[idx][si], c2w[ci, :3, 3])
    bins = np.array([len(set(b[si == k])) for k in range(len(idx))])
    return views, bins


def check(params, proxy, occ, idx, plan):
    res = plan.result
    views, bins = recount(params, proxy, occ, idx, plan)
    ok = res.coverable
    assert ok.sum() > 0
    assert np.all(views[ok] >= params.min_views) and np.all(bins[ok] >= 2)
    np.testing.assert_array_equal(res.covered, ok)  # greedy covers every coverable sample and no other
    np.testing.assert_array_equal(np.sort(plan.uncovered_ids), np.sort(idx[~ok]))
    assert len(plan.cameras) < len(plan.candidates)
    assert [c.id for c in plan.cameras] == [f"L1-{n:05d}" for n in range(len(plan.cameras))]


def test_room_cover():
    params = PlanParams(min_views=3)
    proxy, occ, idx, plan = setup(box_room.make_room((12.0, 6.0, 12.0), density_per_m2=100.0), params)
    check(params, proxy, occ, idx, plan)
    assert plan.result.coverable.mean() > 0.9
    assert plan.candidates.rejected["occupied"] > 0  # tilted cameras near the walls end inside them
    assert np.nanmedian(plan.achieved_m) <= 1.25 * G_L  # chosen cameras reach the level target


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_canal_cover():
    params = PlanParams(min_views=3, water_y=0.0)
    s = canal.make_canal(density_per_m2=2.0)
    proxy, occ, idx, plan = setup(s, params, lambda p: p[:, 0] < 40.0)
    check(params, proxy, occ, idx, plan)
    assert plan.result.coverable.mean() > 0.8
    assert np.all(plan.candidates.centres[:, 1] >= 0.1)  # water clearance


def test_greedy_order_and_ties():
    # one sample, min_views 2; candidate 1 wins the tie on distance, then candidate 2 brings the second bin
    res = cover([0, 1, 2], [0, 0, 0], [0, 0, 1], 3, 1, 2, tie=[1.0, 0.5, 2.0])
    assert res.chosen.tolist() == [1, 2] and res.covered.tolist() == [True]
    # equal ties -> lower id
    assert cover([0, 1, 2], [0, 0, 0], [0, 0, 1], 3, 1, 2).chosen.tolist() == [0, 2]
    # a sample seen in one bin only is not coverable and costs no camera
    res = cover([0, 1, 2], [0, 0, 0], [5, 5, 5], 3, 1, 2)
    assert res.chosen.tolist() == [] and res.coverable.tolist() == [False]


def test_candidate_geometry():
    params = PlanParams(side_angle_deg=25.0, water_y=0.0, keep_out=(((0.0, 5.0, -1.0), (1.0, 7.0, 1.0)),))
    s = canal.make_canal(density_per_m2=2.0)
    proxy = build_proxy(s, v=0.25, s=0.5)
    near = Occupancy.from_proxy(proxy, dilate=1)
    idx = np.nonzero((proxy.pos[:, 1] < 0.01) & (proxy.pos[:, 0] < 20))[0]  # water samples
    c = make_candidates(proxy, idx, np.full(len(idx), G_L), params, near)
    d = 0.005 * 1280 / (2 * math.tan(math.radians(30)))
    to = c.centres - proxy.pos[c.sample]
    np.testing.assert_allclose(np.linalg.norm(to, axis=1), d)
    n = proxy.normal[c.sample]
    ang = np.degrees(np.arccos(np.clip(np.sum(to / d * n, axis=1), -1, 1)))
    np.testing.assert_allclose(ang[c.direction == 0], 0.0, atol=1e-6)
    np.testing.assert_allclose(ang[c.direction > 0], 25.0, atol=1e-6)
    fwd = -c.c2w[:, :3, 2]
    np.testing.assert_allclose(fwd, -to / d, atol=1e-9)  # each camera looks at its sample
    assert not np.any(np.all((c.centres >= [0, 5, -1]) & (c.centres <= [1, 7, 1]), axis=1))
    # thinning keeps one sample per 2 m cell (edge 0.4·5 mm·1280 = 2.56 m rounded down to 2 m)
    kept = np.unique(c.sample)
    cells = np.floor(proxy.pos[kept] / 2.0).astype(int)
    assert len({tuple(k) for k in cells}) == len(kept)
    t0, t1 = tangent_frame(np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]))
    np.testing.assert_allclose(t0, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    assert thin([[0.1, 0, 0], [0.2, 0, 0], [2.5, 0, 0]], [7, 3, 9], [2.56, 2.56, 2.56]).tolist() == [False, True, True]
