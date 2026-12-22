"""Brief N1e (docs/wip/walk-plan.md, "## N1e"): W10, a path scene without a splat.

Synthetic one-way cone like «тест 2»: the S18 bridge (valley floor, deck at DECK_Z, side walls) moved to x 3..33 and
closed by an end wall at x 33; his line of 5 frames on the deck at x 4..12, eye height, all looking +x. The depth
grid ends just behind his first frame (nothing was seen behind him), and space above z DECK_Z + 4 is unknown, stored
blocked like occupied (the grid_t2 format); the seen-occupied voxels in ``grid.known_occ``. The same grid planned
with ``walk_scene: path`` (W10) and without it (the N1d planner)."""
import copy

import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, _plane, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan import walk_plan as wp

EYE = DECK_Z + 1.6
LINE = [[x, 10.0, EYE] for x in (4.0, 6.0, 8.0, 10.0, 12.0)]
PHOTO = {"position": np.array(LINE[0]), "heading": 0.0, "pitch": 0.0, "hfov": 81.0}
CAP = 13


def _frames():
    out = []
    for i, p in enumerate(LINE):
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = tp.cam_rot(0.0, 0.0), p
        out.append({"id": i, "c2w": c2w, "fov": 81.0, "position": np.asarray(p, np.float64)})
    return out


@pytest.fixture(scope="module")
def cone():
    pts = bridge_points() + [3.0, 0.0, 0.0]
    end = _plane(0, 20, 0, 14, 0.1, lambda a, b: np.c_[np.full(len(a), 33.0), a, b])
    g = make_grid(np.concatenate([pts, end]))
    occ = (g.dist == 0).reshape(g.shape)
    z = g.origin[2] + (np.arange(g.shape[2]) + 0.5) * g.vox
    blocked = occ | (z[None, None, :] > DECK_Z + 4.0)
    cap = int(g.dist.max())
    dist = np.full(g.shape, cap, np.uint8)
    dist[blocked] = 0
    cur = blocked
    for s in range(1, cap):                           # the distance field again (web-import depth_grid.py)
        nxt = tp._dilate(cur, cube=bool(s % 2))
        dist[nxt & ~cur] = s
        cur = nxt
    g.dist = dist.ravel()
    g.known_occ = occ.ravel()
    return g


def _plan(g, **kw):
    g = copy.copy(g)
    g.dist = g.dist.copy()                            # W10 carves its tube into dist
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, **kw}
    return tp.plan(g, S, dict(PHOTO))


@pytest.fixture(scope="module")
def w10(cone):
    return _plan(cone, walk_scene="path", walk_photo_sphere=False)   # N1h: W15 off at cap 13 (it takes the budget)


@pytest.fixture(scope="module")
def old(cone):
    return _plan(cone)


def _new(tree):
    return [v for v in tree["views"] if (v.get("order") or 0) > 1]      # order 1 = the photo


def _back(tree):
    """New views looking back (heading within 60 deg of -x, away from where his frames look)."""
    f = [-np.asarray(v["c2w"], np.float64)[:3, 2] for v in _new(tree)]
    return sum(1 for d in f if np.degrees(np.arccos(np.clip(-d[0] / max(np.linalg.norm(d[:2]), 1e-9), -1, 1))) <= 60)


def test_w10_known_targets_in_the_corridor_only_and_shell_targets_where_he_never_looked(w10):
    w = w10["viewer"]["walk"]["w10"]
    assert w["known_outside_corridor"] > 0 and w["known_max_xy_m"] <= wp.CORRIDOR_M, w
    assert w["known_on_unknown"] > 0, w                # the unknown ceiling is no known target
    assert w["shell"]["targets"] > 0 and w["shell"]["seen_dropped"] > 0, w["shell"]
    assert abs(w["weights"]["known"] - 0.5) < 1e-6 and abs(w["weights"]["shell"] - 0.5) < 1e-6


def _shell_cov(g, tree):
    views = [dict(v, w=vc.ATLAS_W, h=vc.ATLAS_H) for v in vc.view_list(tree)]
    return float(wp.Shell(g, g.known_occ, [LINE]).covered(views).mean())


def test_w10_views_turn_to_what_he_never_saw_only_with_w10_and_none_on_his_frames(cone, w10, old):
    # the N1d planner looks back too (the deck behind a station was seen by his first frame); W10 adds the
    # directions no frame saw: the shell coverage rises
    sw, so = _shell_cov(cone, w10), _shell_cov(cone, old)
    assert _back(w10) >= 1 and sw > so + 0.05, (_back(w10), _back(old), sw, so)
    H = np.array(LINE)
    P = np.array([np.asarray(v["c2w"], np.float64)[:3, 3] for v in _new(w10)])
    assert np.linalg.norm(P[:, None] - H[None], axis=2).min() >= wp.HIS_MIN_M
    assert w10["viewer"]["walk"]["w10"].get("photo_station_views")      # no pure rotation of his frame 000


def test_shell_sees_through_unknown_but_not_through_seen_occupied(cone):
    sh = wp.Shell(cone, cone.known_occ, [LINE])
    back = np.flatnonzero(sh.dir[:, 0] < -0.9)
    assert len(back)                                   # behind him: never seen (out of the grid)
    assert not np.any((sh.dir[:, 0] > 0.9) & (np.abs(sh.dir[:, 2]) < 0.1))   # ahead: the end wall was seen
    ids, _, _ = sh.visible([20.0, 10.0, EYE])          # back along the deck air, past his line
    assert np.isin(back, ids).any()
    ids, _, _ = sh.visible([20.0, 10.0, DECK_Z - 2.0])  # under the deck: the seen deck blocks the view up
    assert not np.isin(np.flatnonzero(sh.dir[:, 2] > 0.5), ids).any()


def test_tube_frees_unknown_along_his_line_only(cone):
    g = copy.copy(cone)
    g.dist = g.dist.copy()
    a, b = g.flat(g.ijk([[8.0, 10.0, EYE + 1.0], [8.0, 10.0, EYE + 2.5]]))
    col = g.flat(g.ijk([[8.0, 10.0, DECK_Z + dz] for dz in np.arange(-0.3, 0.31, 0.05)]))
    deck = int(next(f for f in col if g.known_occ[f]))
    assert g.known_occ[deck] and g.dist[deck] == 0
    g.dist[[a, b]] = 0                                 # two unknown voxels: 1 m and 2.5 m over his line
    assert wp.carve_tube(g, g.known_occ, [LINE]) >= 1
    assert g.dist[a] > 0 and g.dist[b] == 0 and g.dist[deck] == 0
