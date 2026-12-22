"""Brief N1f (docs/wip/walk-plan.md, "## N1f"): W11, the path start without seen ground gets stations.

The N1e cone (the S18 bridge moved to x 3..33, his line of 5 frames on the deck at x 4..12, eye height, looking +x,
unknown space above DECK_Z + 4 stored blocked), with the deck and the valley floor cut away under the first 4 m of
his line (x < START_X): like «тест 2», where nothing was seen under his first frames (walk map and ground below
empty); the walk map is the deck under his line beyond. Planned with ``walk_scene: path``."""
import copy

import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, _plane, bridge_points
from test_tree_plan_s16 import make_grid
from test_walk_n1e import CAP, LINE, PHOTO, _frames, cone, w10  # noqa: F401 (fixtures)

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

START_X = 8.0                                         # no seen ground under his line before this x


@pytest.fixture(scope="module")
def holed():
    pts = bridge_points() + [3.0, 0.0, 0.0]
    cut = (pts[:, 0] < START_X) & ((np.abs(pts[:, 2] - DECK_Z) < 0.05) | (pts[:, 2] < 0.05))
    pts = pts[~cut]
    end = _plane(0, 20, 0, 14, 0.1, lambda a, b: np.c_[np.full(len(a), 33.0), a, b])
    g = make_grid(np.concatenate([pts, end]))
    occ = (g.dist == 0).reshape(g.shape)
    z = g.origin[2] + (np.arange(g.shape[2]) + 0.5) * g.vox
    blocked = occ | (z[None, None, :] > DECK_Z + 4.0)
    cap = int(g.dist.max())
    dist = np.full(g.shape, cap, np.uint8)
    dist[blocked] = 0
    cur = blocked
    for s in range(1, cap):
        nxt = tp._dilate(cur, cube=bool(s % 2))
        dist[nxt & ~cur] = s
        cur = nxt
    g.dist = dist.ravel()
    g.known_occ = occ.ravel()
    x = g.origin[0] + (np.arange(g.walk.shape[0]) + 0.5) * g.vox
    g.walk = np.array(g.walk, copy=True)
    y = g.origin[1] + (np.arange(g.walk.shape[1]) + 0.5) * g.vox
    g.walk[np.ix_(x >= START_X, (y > 8.2) & (y < 11.8))] = DECK_Z   # he walks the deck (the trunk lands there)
    g.walk[x < START_X] = np.nan                       # no ground_level plane: web-import grids have none
    return g


@pytest.fixture(scope="module")
def start_plan(holed):
    g = copy.copy(holed)
    g.dist, g.walk = g.dist.copy(), np.array(g.walk, copy=True)
    # N1h: the path-start tests run without the W15 photo sphere (at cap 13 it takes the whole budget; its own test
    # is tests/test_walk_n1h.py)
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, "walk_scene": "path", "walk_photo_sphere": False}
    return g, tp.plan(g, S, dict(PHOTO))


def test_w11_path_start_without_seen_ground_gets_stations(holed, start_plan):
    under = np.array([[x, 10.0, DECK_Z + 1.6] for x in np.arange(4.0, START_X - 0.4, 0.5)])
    assert not np.isfinite(holed.walk_at(under)).any() and not np.isfinite(holed.ground_below(under)).any()
    g, tree = start_plan
    st = [n for n in tree["nodes"][1:] if np.asarray(n["position"])[0] < START_X - 0.3]
    views = [v for v in tree["views"] if (v.get("order") or 0) > 1 and np.asarray(v["c2w"])[0, 3] < START_X - 0.3]
    assert st and views, [np.round(n["position"], 2).tolist() for n in tree["nodes"]]
    H = np.array(LINE)                                 # the copy distance from his frames (and the photo) holds
    P = np.array([np.asarray(v["c2w"], np.float64)[:3, 3] for v in views])
    assert np.linalg.norm(P[:, None] - H[None], axis=2).min() >= wp.HIS_MIN_M
    w11 = tree["viewer"]["walk"]["w10"]["w11"]
    assert w11["samples_without_seen_ground"] > 0 and w11["columns_filled"] > 0 and w11["still_without"] == 0, w11


def test_w13_his_fusion_frames_count_in_the_pair_share(cone, w10):
    """W13: his frames are in the fusion (fusion-only), so the corridor pair share (R9) counts them; coverage stays
    our views'."""
    rep, out = wp.w10_measure(cone, cone.known_occ, w10, [LINE], LINE, his_frames=_frames())
    rep0, out0 = wp.w10_measure(cone, cone.known_occ, w10, [LINE], LINE)
    assert out["his_frames_in_pairs"] == len(LINE) - 1                 # his 000 is the photo, already in the tree
    assert rep["pair_share"] > rep0["pair_share"] == out["known_pair_share_own_views"], (rep["pair_share"], rep0)
    assert rep["coverage"] == rep0["coverage"]


@pytest.fixture(scope="module")
def w12(cone):
    g = copy.copy(cone)
    g.dist = g.dist.copy()
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, "walk_scene": "path", "walk_path_views": 3,
         "walk_photo_sphere": False}                   # N1h: W15 off at cap 13 (it takes the budget)
    return tp.plan(g, S, dict(PHOTO))


def test_w12_path_station_takes_several_directions_in_one_request(w12):
    """W12: in a path scene a station along his line takes up to ``walk_path_views`` directions (the viewer's one
    view per station left W9 directions open), and all views of one station go into one request (a later request
    would have a pure rotation of its context frame, Atlas 422)."""
    w10 = w12
    by = {}
    for v in w10["views"]:
        if (v.get("order") or 0) > 1:
            by.setdefault(v["node"], []).append(v["id"])
    assert max(len(x) for x in by.values()) > 1, by
    assert max(len(x) for x in by.values()) <= 3
    req = {vid: q for q, r in enumerate(w10["requests"]) for vid in r["views"]}
    assert all(len({req.get(i) for i in ids}) == 1 for ids in by.values()), (by, req)
