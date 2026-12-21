"""S17a (docs/wip/growth-tree-s16.md, "Decisions S17"): the mould planner, synthetic scenes only. Each test carries
its own contrast (the same plan with the rule switched off must fail the assert); the brief's Status names the
negative control against the S16 code."""
import math

import numpy as np
import pytest
from test_tree_plan_s16 import box_points, hall_points, make_grid

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan.tree_order import check_order, los_free

BLOCK = (11.0, 14.0, 6.0, 10.0, 0.0, 4.0)
PHOTO = {"position": [3.0, 8.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}
MS = {"min_new_cells": 10, "max_dist": 20.0}


@pytest.fixture(scope="module")
def hall():
    return make_grid(np.concatenate([hall_points(L=24.0, W=16.0, H=8.0), box_points(*BLOCK)]))


@pytest.fixture(scope="module")
def mould(hall):
    return tp.plan(hall, MS, PHOTO)


def _block_top_cells(g):
    x0, x1, y0, y1, _, z1 = BLOCK
    X, Y = np.meshgrid(np.arange(x0 + 0.2, x1 - 0.1, 0.3), np.arange(y0 + 0.2, y1 - 0.1, 0.3))
    P = np.c_[X.ravel(), Y.ravel(), np.full(X.size, z1 - 0.05)]
    q = g.ijk(P)
    return np.unique(g.cell_of(g.flat(q)))


def _seen_from_above(g, t, cells):
    gen = [v for v in t["views"] if v["order"]]
    C2W = [np.array(v["c2w"]) for v in gen]
    cell, valid, _, dirs = pg.cast_views(g, [c[:3, 3] for c in C2W], [c[:3, :3] for c in C2W],
                                         [v["fov_h_deg"] for v in gen], t["settings"]["max_dist"])
    down = valid & (cell >= 0) & (dirs[..., 2] < -0.17)
    return float(np.isin(cells, cell[down]).mean())


def test_mould_is_the_default_and_wave_greedy_stay_callable(hall, mould):
    assert mould["settings"]["growth"] == "mould" and mould["wave"]["method"] == "mould"
    w = tp.plan(hall, dict(MS, growth="wave", ring_m=4.0, node_gap=4.0), PHOTO)
    assert w["settings"]["growth"] == "wave" and w["n_generated"] > 0
    assert tp.plan(hall, dict(MS, max_nodes=2), PHOTO, method="greedy")["settings"]["growth"] == "greedy"


def test_upper_layer_stations_see_the_top_of_the_tall_block(hall, mould):
    cells = _block_top_cells(hall)
    tiers = {n["id"]: n["tier"] for n in mould["nodes"]}
    assert any(tiers[v["node"]] >= 1 and v["pitch_deg"] <= -40 for v in mould["views"] if v["order"])
    share = _seen_from_above(hall, mould, cells)
    assert share >= 0.8, share
    flat = tp.plan(hall, dict(MS, tiers_up=0), PHOTO)           # contrast: no up layers
    assert _seen_from_above(hall, flat, cells) < share


def _close_visible_pairs(g, t, S):
    nodes = [n for n in t["nodes"] if n["generated"]]
    P = np.array([n["position"] for n in nodes])
    hag = P[:, 2] - g.walk_at(P)
    b = pg.baseline(pg.station_depth(g, P, hag, S["cam_height"], S["max_dist"]), [n["fov_h_deg"] for n in nodes])
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.25 * (b[:, None] + b[None]), 1))
    return int(los_free(g, P[I], P[J]).sum()) if len(I) else 0


def test_no_two_visible_stations_closer_than_half_b(hall, mould, monkeypatch):
    assert _close_visible_pairs(hall, mould, mould["settings"]) == 0
    monkeypatch.setattr(mp.MouldPlanner, "spacing_ok", lambda self, C, s, real: True)   # contrast: S2 rule off
    loose = tp.plan(hall, MS, PHOTO)
    assert _close_visible_pairs(hall, loose, loose["settings"]) > 0


def test_same_spot_same_surface_gains_nothing(hall):
    S = tp.normalize_settings(dict(MS, growth="mould"))
    P = mp.MouldPlanner(hall, S)
    o = np.array([5.0, 8.0, 1.6])
    R = tp.cam_rot(0.0, 0.0)
    A = P.cast_rays([o, o + [0.0, 0.05, 0.0]], [R, R], [90.0, 90.0], tp.RAYS_W, tp.RAYS_H)
    g0 = float(P.gains(A, [0])[0])
    assert g0 > S["min_new_cells"]
    P.observe(A, 0)
    assert float(P.gains(A, [0])[0]) == 0.0                    # the same view again
    assert float(P.gains(A, [1])[0]) < 0.05 * g0               # 5 cm aside, same surface: no parallax, no new cell
    o2 = np.array([5.0, 4.0, 1.6])                             # 4 m aside, looking at the same wall at ~25 deg
    R2 = tp.cam_rot(math.degrees(math.atan2(4.0, 19.0)), 0.0)
    B = P.cast_rays([o2], [R2], [90.0], tp.RAYS_W, tp.RAYS_H)
    assert float(P.gains(B, [0])[0]) > 0.2 * g0                # a real parallax partner does gain


def test_every_view_half_known_at_its_turn(hall, mould, monkeypatch):
    rep = tr.check_requirements(mould, hall)
    r4 = next(r for r in rep["rows"] if r["R"] == "R4")
    assert r4["pass"], r4
    monkeypatch.setattr(mp, "GATE", 0.0)                       # contrast: S5 off
    rep2 = tr.check_requirements(tp.plan(hall, MS, PHOTO), hall)
    assert next(r for r in rep2["rows"] if r["R"] == "R4")["value"]["views_below_half_known"] > 0


def test_check_order_passes(hall, mould):
    rep = check_order(mould, hall, settings=mould["settings"])
    assert rep["ok"], rep["problems"]
    assert mould["order_check"]["ok"]
    gen = sorted((v for v in mould["views"] if v["order"]), key=lambda v: v["order"])
    rings = [v["ring"] for v in gen]
    assert rings == sorted(rings) and len(set(rings)) >= 3
    per = {}
    for v in gen:
        per[v["node"]] = per.get(v["node"], 0) + 1
    trunk = next(n["id"] for n in mould["nodes"] if n["parent"] is None)
    assert max(c for n, c in per.items() if n != trunk) <= 3
