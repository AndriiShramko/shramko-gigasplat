"""S16d (docs/wip/growth-tree-s16.md): the wave planner (H1-H4), the order checks (H6) and the trunk FOV mix (H7).
Synthetic scenes only; each test fails on the S16c greedy planner (negative controls in the brief's Status)."""
import copy

import numpy as np
import pytest
from test_tree_plan_s16 import PHOTO, ROOM_S, _plane, box_points, hall_points, make_grid, room_points

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import check_order, los_free

WROOM = dict(ROOM_S, growth="wave", ring_m=2.0, node_gap=2.0, target_coverage=1.0)
# the 4 m defaults are sized for a 120 m scene; the room is 16 x 10. S16d H8: food placement reaches 0.95 in the west
# room (it sees through the door), so the tests pin target 1.0 to let the wave pass the door


@pytest.fixture(scope="module")
def room():
    return make_grid(room_points())


@pytest.fixture(scope="module")
def wave_room(room):
    return tp.plan(room, WROOM, PHOTO)


def _pos(t):
    return np.array([n["position"] for n in t["nodes"]])


def test_wave_rings_pass_the_door_far_numbers_only_behind_the_wall(room, wave_room):
    t = wave_room
    rep = check_order(t, room)
    assert rep["ok"], rep["problems"]
    P = _pos(t)
    ring = np.array([n.get("ring") if n.get("ring") is not None else -99 for n in t["nodes"]])
    geo = np.array([n.get("geo_dist") if n.get("geo_dist") is not None else np.nan for n in t["nodes"]])
    east = np.flatnonzero(P[:, 0] > 8.5)
    assert len(east), "the wave did not pass the door"
    blocked = ~los_free(room, np.repeat(P[:1], len(east), 0), P[east])
    assert blocked.any()
    # behind the wall the geodesic distance is longer than the straight line: the wave came around through the door
    assert (geo[east][blocked] >= np.linalg.norm(P[east][blocked] - P[0], axis=1) + 0.3).all()
    west = np.flatnonzero(P[:, 0] < 7.5)
    for i in west:
        for j in east:
            if np.linalg.norm(P[i] - P[j]) < 3.0 and abs(ring[i] - ring[j]) > 1:
                assert not los_free(room, P[i], P[j])[0], (t["nodes"][i]["id"], t["nodes"][j]["id"])


def test_check_order_flags_each_broken_rule(room, wave_room):
    """H6: the wave plan passes; each corruption fails its own check."""
    t = wave_room
    assert check_order(t, room)["ok"]
    gen = sorted((v for v in t["views"] if v["order"]), key=lambda v: v["order"])
    multi = [n["id"] for n in t["nodes"] if sum(1 for v in gen if v["node"] == n["id"]) >= 2 and n["parent"]]
    assert multi
    # (a) a node's views split by another node's view
    a = copy.deepcopy(t)
    va = sorted((v for v in a["views"] if v["order"] and v["node"] == multi[0]), key=lambda v: v["order"])
    other = next(v for v in a["views"] if v["order"] and v["node"] not in (multi[0], "N0"))
    va[-1]["order"], other["order"] = other["order"], va[-1]["order"]
    assert check_order(a, room)["a"]["nodes_split"] >= 1
    # (b) a view of the last ring generated first
    b = copy.deepcopy(t)
    rmax = max(n["ring"] for n in b["nodes"])
    vb = next(v for v in b["views"] if v["order"] and v["ring"] == rmax)
    v0 = next(v for v in b["views"] if v["order"] == 1)
    vb["order"], v0["order"] = 1, vb["order"]
    assert check_order(b, room)["b"]["views_after_a_higher_ring_started"] >= 1
    # (c) two close, mutually visible nodes two rings apart
    c = copy.deepcopy(t)
    P = _pos(c)
    D = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(D > 0, 1))
    vis = los_free(room, P[I], P[J])
    k = np.argmin(np.where(vis, D[I, J], np.inf))
    i, j = I[k], J[k]
    c["nodes"][j]["ring"] = c["nodes"][i]["ring"] + 2        # stored rings stay; the radius is widened to reach them
    assert check_order(c, room, settings={"ring_m": float(D[i, j]) + 0.5})["c"]["ring_gap_gt_1"] >= 1
    # (d) a child nearer the trunk than its parent
    d = copy.deepcopy(t)
    child = next(n for n in d["nodes"] if n["parent"])
    child["geo_dist"] = -1.0
    rep = check_order(d, room)
    assert rep["d"]["children_not_farther"] >= 1 and not rep["ok"]


def cliff_points(lips=False):
    """A plateau (z = 0) cut by a 4 m wide, 4 m deep trench across it (x 15..19), 5 m outer walls. ``lips``: 1 m
    ledges at the rim (z 0, x 15..16 and 18..19) hide the trench walls under them from the tier-0 nodes above, so
    only a down-tier node sees them (without them the tier-0 nodes see the walls at ~62 deg: no food below)."""
    step = 0.1
    P = [_plane(0, 15, 0, 12, step, lambda a, b: np.c_[a, b, np.zeros(len(a))]),
         _plane(19, 24, 0, 12, step, lambda a, b: np.c_[a, b, np.zeros(len(a))]),
         _plane(15, 19, 0, 12, step, lambda a, b: np.c_[a, b, np.full(len(a), -4.0)])]
    for x in (15.0, 19.0):
        P.append(_plane(0, 12, -4, 0, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
    for y in (0.0, 12.0):
        P.append(_plane(15, 19, -4, 0, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
        P.append(_plane(0, 24, 0, 5, step, lambda a, b: np.c_[a, np.full(len(a), y), b]))
    for x in (0.0, 24.0):
        P.append(_plane(0, 12, 0, 5, step, lambda a, b: np.c_[np.full(len(a), x), a, b]))
    if lips:
        for x0, x1 in ((15.0, 16.0), (18.0, 19.0)):
            P.append(_plane(x0, x1, 0, 12, step, lambda a, b: np.c_[a, b, np.zeros(len(a))]))
    return np.concatenate(P)


def test_cliff_down_tier_over_the_drop_never_in_the_ground():
    """S16d H4, stage 7: target 1.0 (WROOM) and rim lips; a tier -1 node stands over the trench, below the rim."""
    g = make_grid(cliff_points(lips=True))
    t = tp.plan(g, WROOM, {"position": [3.0, 6.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0})
    down = [n for n in t["nodes"] if n.get("tier") == -1]
    assert down, t.get("wave", {}).get("nodes_per_tier")
    for n in down:
        p = np.array(n["position"])
        assert 15.0 < p[0] < 19.0, p                                          # over the trench
        assert p[2] < 0.0 and p[2] - g.ground_below(p[None])[0] >= 0.4, p   # below the rim, over the trench floor
        assert not g.occupied(p[None])[0] and g.clearance(p[None])[0] >= 0.5
    assert check_order(t, g)["ok"]


PILLAR = (9.0, 12.0, 4.5, 7.5, 0.0, 3.0)      # a 3 x 3 m block, 3 m tall: taller than the camera (1.6 m)


@pytest.fixture(scope="module")
def pillar_hall():
    return make_grid(np.concatenate([hall_points(L=20.0, W=12.0, H=5.0), box_points(*PILLAR)]))


HALL_PHOTO = {"position": [3.0, 6.0, 1.6], "heading": 0.0, "pitch": 0.0, "hfov": 60.0}


def test_up_tier_sees_the_pillar_top(pillar_hall):
    g = pillar_hall
    t = tp.plan(g, dict(WROOM, tier_density_up=1.0), HALL_PHOTO)
    x0, x1, y0, y1, _, z1 = PILLAR
    top = np.array([(x0 + x1) / 2, (y0 + y1) / 2, z1 + 0.1])
    seen = []
    ids = {n["id"]: n for n in t["nodes"]}
    for v in t["views"]:
        if not v["order"] or ids[v["node"]].get("tier", 0) < 1:      # views of pruned nodes: no order
            continue
        c2w = np.array(v["c2w"])
        o = c2w[:3, 3]
        if o[2] > z1 and tp._in_frustum((top - o)[None], c2w[:3, :3], v["fov_h_deg"])[0] and \
                los_free(g, o, top)[0] and np.linalg.norm(top - o) <= t["settings"]["max_dist"]:
            seen.append(v["id"])
    assert seen, [(n["id"], n.get("tier")) for n in t["nodes"]]


def test_tier_density_one_gives_ground_spacing(pillar_hall):
    """H4: density 1.0 places the up tier like tier 0 (same node_gap); 0.5 places it twice as far apart."""
    out = {}
    for dens in (1.0, 0.5):
        t = tp.plan(pillar_hall, dict(WROOM, tier_density_up=dens), HALL_PHOTO)
        w = t["wave"]
        out[dens] = (w["placed_per_tier"].get(0, 0), w["placed_per_tier"].get(1, 0), w["gap_m"])
    (p0, p1, gap1), (q0, q1, gap05) = out[1.0], out[0.5]
    assert gap1["1"] == gap1["0"] == WROOM["node_gap"] and gap05["1"] == 2 * WROOM["node_gap"]
    assert p1 >= 0.6 * p0, out                                  # about as many up-tier spots as ground spots
    assert q1 <= 0.6 * p1, out                                  # S16d H8: food placement moves the ground count


def _trunk(t):
    return [v for v in t["views"] if v["node"] == "N0"]


def test_h7_default_trunk_one_narrow_view_rest_wide(wave_room):
    tr = _trunk(wave_room)
    narrow = [v for v in tr if v["order"] and abs(v["fov_h_deg"] - PHOTO["hfov"]) < 1e-6]
    assert len(narrow) <= 1, [v["id"] for v in narrow]
    fill = wave_room["settings"]["trunk_fill_fov"]
    assert all(abs(v["fov_h_deg"] - fill) < 1e-6 for v in tr if v["dir"] != "F"), [(v["id"], v["fov_h_deg"]) for v in tr]
    assert sum(1 for v in tr if v["order"]) < 16


def test_h7_trunk_narrow_three(room):
    t = tp.plan(room, dict(WROOM, trunk_narrow=3), PHOTO)
    tr = _trunk(t)
    narrow = [v for v in tr if abs(v["fov_h_deg"] - PHOTO["hfov"]) < 1e-6]
    assert 1 < len(narrow) <= 3 and sum(1 for v in narrow if v["order"]) <= 3, [v["id"] for v in narrow]
    assert all(abs(v["fov_h_deg"] - 120.0) < 1e-6 for v in tr if v not in narrow)
