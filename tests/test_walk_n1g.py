"""Lane walk-plan N1g (docs/wip/walk-plan.md, "## N1g"): W14, the grid of a path scene grown over his whole path
tube plus a margin (unknown voxels), so W11 fills ground and W10 carves the tube where his path leaves the depth grid."""
import numpy as np
import pytest
from test_walk_n1e import LINE as LINE_N1F, PHOTO
from test_walk_n1f import holed, start_plan  # noqa: F401 (fixtures: no seen ground under the first 4 m)

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

VOX, CELL, SHAPE = 0.5, 4, (20, 12, 10)
LINE = np.array([[-3.0, 3.0, 2.0], [4.0, 3.0, 2.0], [8.0, 3.0, 2.0]])     # starts 3 m before the grid's x- face
MARGIN = 2.0


@pytest.fixture(scope="module")
def small():
    z = (np.arange(SHAPE[2]) + 0.5) * VOX
    occ = np.zeros(SHAPE, bool)
    occ[:, :, 0] = True                                # seen floor
    occ[12:14, :, :6] = True                           # a seen wall at x 6-7 m
    blocked = occ | (z[None, None, :] > 4.0)           # unknown space above 4 m, stored blocked
    cap = 8
    dist = np.full(SHAPE, cap, np.uint8)
    dist[blocked] = 0
    cur = blocked
    for s in range(1, cap):
        nxt = tp._dilate(cur, cube=bool(s % 2))
        dist[nxt & ~cur] = s
        cur = nxt
    cs = tuple(-(-s // CELL) for s in SHAPE)
    surf = np.zeros(cs, bool)
    surf[:, :, 0] = True
    walk = np.full(SHAPE[:2], VOX, np.float32)
    g = tp.Grid([0.0, 0.0, 0.0], VOX, SHAPE, None, dist.ravel(), walk.copy(), surf.ravel(), surf.ravel().copy(),
                CELL, {"ground_level": VOX}, walk=walk)
    g.known_occ = occ.ravel()
    g.lat = {"pos": np.zeros((1, 3), np.float32), "ij": np.zeros((1, 2), np.int32),
             "pc": np.array([int(np.ravel_multi_index((2, 1, 0), cs))], np.int32), "pp": np.zeros(1, np.int32),
             "pt": np.zeros(1, np.float16), "step": 1.0}
    return g


def test_w14_pad_covers_his_tube_and_keeps_the_old_grid(small):
    g = small
    G, info = wp.pad_grid(g, LINE, MARGIN)
    lo, hi = G.bounds()
    assert (lo <= LINE.min(0) - MARGIN + 1e-9).all() and (hi >= LINE.max(0) + MARGIN - 1e-9).all(), info
    assert np.allclose((g.origin - G.origin) / (VOX * CELL), np.round((g.origin - G.origin) / (VOX * CELL)))
    # old voxels keep their world positions and values (the distance field only clamped near a grown face)
    Q = g.unflat(np.arange(len(g.dist)))
    F = G.flat(G.ijk(g.centre(Q)))
    assert (G.dist[F] <= g.dist).all() and (G.known_occ[F] == g.known_occ).all()
    inner = Q[:, 0] >= 8                               # far from the grown x- face (dist cap 8)
    assert (G.dist[F[inner]] == g.dist[inner]).all()
    assert (G.dist[F[Q[:, 0] == 0]] <= 1).all()        # next to the new blocked voxels
    # new voxels: unknown space (blocked, not seen), no ground, no walk map, no surface cell
    new = np.ones(len(G.dist), bool)
    new[F] = False
    assert new.any() and (G.dist[new] == 0).all() and not G.known_occ[new].any()
    P = np.array([[-2.0, 3.0, 2.0]])
    assert np.isnan(G.walk_at(P)).all() and np.isnan(g.walk_at(P)).all()
    assert np.isclose(G.walk_at([[1.0, 3.0, 2.0]]), VOX).all()
    cell_old = g.cell_of(g.flat(g.ijk(g.centre(Q[g.surf[g.cell_of(np.arange(len(g.dist)))]]))))
    assert len(cell_old) and G.surf[G.cell_of(F[g.surf[g.cell_of(np.arange(len(g.dist)))]])].all()
    assert int(G.surf.sum()) == int(g.surf.sum()) and int(G.reach.sum()) == int(g.reach.sum())
    c_old = np.unravel_index(int(g.lat["pc"][0]), g.cshape)
    c_new = np.unravel_index(int(G.lat["pc"][0]), G.cshape)
    assert np.allclose(g.origin + np.array(c_old) * CELL * VOX, G.origin + np.array(c_new) * CELL * VOX)
    assert g.dist.shape == (int(np.prod(SHAPE)),)      # the input grid is not changed


@pytest.mark.xfail(strict=True, reason="N1g open: the start rule is not relaxed yet (node 0 with its own b gave "
                                       "OrderError (d) here: stations between the photo and the moved trunk)")
def test_start_stations_stand_inside_the_photo_stations_cap_spacing(holed, start_plan):
    """N1g: node 0's Z7a b_cap no longer clears the path start (ring clause / F1 of mould_plan.spacing_at)."""
    g, tree = start_plan
    bcap = tree["viewer"]["z7a"]["b_cap_m"]
    t0 = np.asarray(tree["nodes"][0]["position"], np.float64)
    used = {v["node"] for v in tree["views"] if (v.get("order") or 0) > 1}
    d = [float(np.linalg.norm(np.asarray(n["position"]) - t0)) for n in tree["nodes"][1:] if n["id"] in used]
    assert bcap > 1.0 and d and min(d) < 0.5 * bcap, (bcap, sorted(np.round(d, 2))[:6])
    H = np.r_[np.array(LINE_N1F), [np.asarray(PHOTO["position"], np.float64)]]
    P = np.array([np.asarray(v["c2w"], np.float64)[:3, 3] for v in tree["views"] if (v.get("order") or 0) > 1])
    assert np.linalg.norm(P[:, None] - H[None], axis=2).min() >= wp.HIS_MIN_M       # the copy distance stays
    w11 = tree["viewer"]["walk"]["w10"]["w11"]
    assert w11["samples_without_seen_ground"] > 0 and w11["columns_filled"] > 0 and w11["still_without"] == 0, w11


def test_w14_then_w11_and_w10_stand_where_his_path_left_the_grid(small):
    G, _ = wp.pad_grid(small, LINE, MARGIN)
    G.walk = np.array(G.walk, copy=True)
    start = np.array([[x, 3.0, 2.0] for x in (-2.5, -1.5, -0.5)])
    assert wp.fill_walk(G, [LINE], 1.5) > 0
    assert np.allclose(G.walk_at(start), 0.5)          # his height 2.0 minus his height over the ground 1.5
    assert wp.carve_tube(G, G.known_occ, [LINE]) > 0
    assert (G.dist[G.flat(G.ijk(start))] > 0).all()    # free to stand in the tube before the old grid
    far = np.array([[-2.5, 3.0 + wp.TUBE_M + 1.0, 2.0]])
    assert (G.dist[G.flat(G.ijk(far))] == 0).all()     # outside the tube the new space stays blocked
