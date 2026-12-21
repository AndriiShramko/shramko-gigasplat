"""S16 (docs/wip/growth-tree-s16.md): up-axis gate, occupancy grid, planner on the grid; synthetic scenes only."""
import time

import numpy as np
import pytest

from gigasplat.plan import tree_plan as tp

SIG = 0.03


def _plane(a0, a1, b0, b1, step, make):
    A, B = np.meshgrid(np.arange(a0, a1 + 1e-9, step), np.arange(b0, b1 + 1e-9, step))
    return make(A.ravel(), B.ravel())


def room_points(L=16.0, W=10.0, H=4.0, wall_x=8.0, door=(3.75, 6.25, 2.6), pillars=((4.0, 5.0),), step=0.1):
    """Open-top box: floor z = 0, outer walls, an inner wall at x = wall_x with a door, square 1 m pillars."""
    z0 = np.zeros
    P = [_plane(0, L, 0, W, step, lambda a, b: np.c_[a, b, z0(len(a))])]
    for x in (0.0, L):
        P.append(_plane(0, W, 0, H, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
    for y in (0.0, W):
        P.append(_plane(0, L, 0, H, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
    w = _plane(0, W, 0, H, step, lambda a, b: np.c_[np.full(len(a), wall_x), a, b])
    P.append(w[~((w[:, 1] >= door[0]) & (w[:, 1] <= door[1]) & (w[:, 2] <= door[2]))])
    for cx, cy in pillars:
        for x in (cx - 0.5, cx + 0.5):
            P.append(_plane(cy - 0.5, cy + 0.5, 0, H, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
        for y in (cy - 0.5, cy + 0.5):
            P.append(_plane(cx - 0.5, cx + 0.5, 0, H, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
        P.append(_plane(cx - 0.5, cx + 0.5, cy - 0.5, cy + 0.5, step, lambda a, b: np.c_[a, b, np.full(len(a), H)]))
    return np.concatenate(P)


def sky_points(n=3000, r=40.0, centre=(8.0, 5.0, 0.0), seed=0):
    d = tp.fib_dirs(2 * n)[:n]                       # upper hemisphere
    return np.asarray(centre) + r * d


def make_grid(pts, **params):
    cov = np.tile([SIG ** 2, 0, 0, SIG ** 2, 0, SIG ** 2], (len(pts), 1))
    p = {"probe_step": 1.0}
    p.update(params)
    return tp.build_grid(pts, cov, np.ones(len(pts)), params=p, ground_level=0.0, log=lambda s: None)


PHOTO = {"position": [2.5, 2.5, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}


@pytest.fixture(scope="module")
def room():
    return make_grid(room_points())


ROOM_S = {"min_gain_cells": 20, "min_new_cells": 10}   # the 50-cell and 40-cell floors are sized for real scenes (130 k cells); this room has ~1,260


@pytest.fixture(scope="module")
def room_plan(room):
    return tp.plan(room, ROOM_S, PHOTO)


def test_upside_down_scene_fails_gate_then_passes_after_fix():
    pts = np.concatenate([room_points(), sky_points()])
    flipped = pts * [1.0, -1.0, -1.0]
    before = tp.check_up(flipped, up=[0, 0, 1])
    assert not before["ok"] and before["up_share"] < 0.2
    det = tp.detect_up(flipped)
    assert det["up"][2] < -0.99
    fix = tp.frame_fix_from_up(det["up"])
    after = tp.check_up(flipped @ fix[:3, :3].T, up=[0, 0, 1])
    assert after["ok"], after["problems"]
    assert np.allclose(flipped @ fix[:3, :3].T, pts, atol=0.05)


def test_plan_refuses_upside_down_grid():
    g = make_grid(room_points() * [1.0, -1.0, -1.0] + [0, 0, 4.0])
    with pytest.raises(tp.UpAxisError):
        tp.plan(g, {}, {"position": [2.5, -2.5, 2.0], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})


def test_room_nodes_free_and_through_door(room, room_plan):
    t = room_plan
    P = np.array([n["position"] for n in t["nodes"]])
    assert len(P) >= 3
    assert (P[:, 2] > 0.4).all()                                        # never under the floor
    inside_pillar = (np.abs(P[:, 0] - 4.0) < 0.5 + 0.5) & (np.abs(P[:, 1] - 5.0) < 0.5 + 0.5)
    assert not inside_pillar.any()                                     # not in the pillar, nor within 0.5 m of it
    assert all(n["clearance"] >= 0.5 - 1e-6 for n in t["nodes"])
    assert all(0.4 <= n["height_above_ground"] <= 3.0 for n in t["nodes"])
    assert (P[:, 0] > 8.5).any(), "growth did not pass through the door"
    for n in t["nodes"][1:]:                                            # every branch passes the wall at the door
        par = P[[m["id"] for m in t["nodes"]].index(n["parent"])]
        assert room.segment_free(par[None], np.array(n["position"])[None])[0]
    assert t["coverage_total"] >= 0.95, t["stop_reason"]
    assert t["version"] == 3 and "stop_reason" in t and "trunk_moved_m" in t
    v = [x for x in t["views"] if x["order"]][0]
    assert {"new_frac", "overlap_frac"} <= set(v)


def box_points(x0, x1, y0, y1, z0, z1, step=0.1):
    """Four sides and the top of a box."""
    P = []
    for x in (x0, x1):
        P.append(_plane(y0, y1, z0, z1, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
    for y in (y0, y1):
        P.append(_plane(x0, x1, z0, z1, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
    P.append(_plane(x0, x1, y0, y1, step, lambda a, b: np.c_[a, b, np.full(len(a), z1)]))
    return np.concatenate(P)


def test_trunk_beside_box_over_photo_xy():
    """S16 stage 2: a box stands over the photo xy; the trunk goes beside it at floor + cam_height, not on top."""
    g = make_grid(np.concatenate([room_points(pillars=()), box_points(1.5, 3.5, 1.5, 3.5, 0.0, 2.5)]))
    t = tp.plan(g, {"max_nodes": 1}, {"position": [2.5, 2.5, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})
    x, y, z = t["nodes"][0]["position"]
    assert abs(z - 1.6) < 0.2, (x, y, z, t["trunk_note"])                 # floor + 1.6, not box top + 1.6 (4.1)
    assert not (1.0 < x < 4.0 and 1.0 < y < 4.0), (x, y)                 # beside the box, >= 0.5 m from it
    assert 0.0 < t["trunk_moved_xy_m"] < 2.5 and abs(t["nodes"][0]["height_above_ground"] - 1.6) < 0.2


def test_nodes_do_not_stand_on_table_plate():
    """S16 stage 2: a table-height plate (0.8 m, free under it) in front of the trunk; nodes over it stay at floor +
    cam_height (the walkable ground is the floor, not the plate)."""
    plate = _plane(3.0, 7.5, 1.0, 4.5, 0.1, lambda a, b: np.c_[a, b, np.full(len(a), 0.8)])
    g = make_grid(np.concatenate([room_points(pillars=()), plate]))
    t = tp.plan(g, {"max_nodes": 12, "min_gain_cells": 5, "min_new_cells": 10}, {"position": [1.6, 2.5, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})
    P = np.array([n["position"] for n in t["nodes"]])
    over = (P[:, 0] > 3.0) & (P[:, 0] < 7.5) & (P[:, 1] > 1.0) & (P[:, 1] < 4.5)
    assert over.any(), P                                                 # the test reaches the plate
    assert (np.abs(P[:, 2] - 1.6) < 0.2).all(), P[np.abs(P[:, 2] - 1.6) >= 0.2]


def test_path_through_wall_rejected(room):
    pl = tp._Planner(room, tp.normalize_settings({}))
    ok, _, _, why = pl.validate(np.array([[9.0, 2.0, 1.6], [9.0, 5.0, 1.6]]), parent=np.array([7.0, 2.0, 1.6]))
    assert not ok[0] and why[0] == "path blocked"
    ok, _, _, _ = pl.validate(np.array([[9.0, 5.0, 1.6]]), parent=np.array([7.0, 5.0, 1.6]))
    assert ok[0]                                                        # through the door


def test_trunk_under_floor_moves_up(room):
    t = tp.plan(room, {"max_nodes": 1}, {"position": [2.5, 2.5, -1.0], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})
    n0 = t["nodes"][0]
    assert abs(n0["position"][2] - 1.6) < 0.16 and t["trunk_moved_m"] > 2.4


def test_views_minimal_rules(room_plan):
    S = room_plan["settings"]
    for v in room_plan["views"]:
        if v["order"] and not (v["node"] == "N0" and v["dir"] == "F"):
            assert v["new_frac"] >= S["min_new"] - 1e-9 and v["new_cells"] >= S["min_new_cells"]   # S16b F3
            assert v["empty"] <= 0.97
        if v["skip_reason"] == "nothing new":
            assert v["new_frac"] < S["min_new"] or v["new_cells"] < S["min_new_cells"]
    assert any(v["skip_reason"] == "sky" for v in room_plan["views"])      # the open top is sky


def test_trunk_sphere_closes(room_plan):
    """S16 stage 2 (S15 D3 / E5): the trunk skips only sky and "nothing new"; deferred views are generated in an
    order where each overlaps the views generated before it."""
    trunk = [v for v in room_plan["views"] if v["node"] == "N0"]
    assert {v["skip_reason"] for v in trunk if v["skipped"]} <= {"sky", "nothing new"}
    gen = sorted((v for v in trunk if v["order"]), key=lambda v: v["order"])
    assert all(v["overlap_frac"] > 0 for v in gen[1:]), [(v["id"], v["overlap_frac"]) for v in gen]


def test_fov_120_gives_fewer_views(room, room_plan):
    t120 = tp.plan(room, dict(ROOM_S, fov_schedule="120:*"), PHOTO)
    assert t120["n_generated"] < room_plan["n_generated"]


def test_speed_on_1_5m_voxels():
    g = make_grid(room_points(L=30.0, W=20.0, H=6.0, wall_x=15.0, door=(8.5, 11.5, 2.6),
                              pillars=((5.0, 5.0), (5.0, 15.0), (22.0, 10.0)), step=0.12))
    n = int(np.prod(g.shape))
    assert 1.3e6 <= n <= 2.0e6, n
    t0 = time.perf_counter()
    t = tp.plan(g, {}, {"position": [2.5, 2.5, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})
    dt = time.perf_counter() - t0
    print(f"speed: {n} voxels, {len(t['nodes'])} nodes, {len(t['views'])} candidate views, "
          f"{t['n_generated']} generated, {dt:.2f} s, coverage {t['coverage_total']}, {t['stop_reason']}")
    assert dt < 5.0
