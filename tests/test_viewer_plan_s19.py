"""S19 (docs/wip/growth-tree-s16.md, "Decisions S19", Y1-Y5): one plan of the viewer planner on the bridge deck of
test_order_zone_s18 (one up layer, no pruning and no budget, so every grown view stays and its recorded known is the
known at its turn). Y1 one FOV, Y2 no two stations within 0.5 b in 3D and one view per station, Y3 the known window,
Y4 anchors farthest-first and known against earlier rounds only, Y5 a look-back view. The brief's Status names the
negative control against 65a16e9."""
import math

import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_plan as vp

EYE = DECK_Z + 1.6
PHOTO_FOV = 81.0


@pytest.fixture(scope="module")
def bridge():
    return make_grid(bridge_points())


@pytest.fixture(scope="module")
def plan(bridge):
    S = tp.normalize_settings({"tiers_up": 1, "prune": False, "max_views": 0})
    pl = vp.ViewerMould(bridge, S)
    pl.run({"position": np.array([4.0, 10.0, EYE]), "heading": 0.0, "pitch": 0.0, "hfov": PHOTO_FOV})
    views = sorted((e for nd in pl.nodes for e in nd["views"] if e["order"]), key=lambda e: e["order"])
    return pl, views


def test_y1_every_generated_view_has_one_fov(plan):
    pl, views = plan
    assert len(views) >= 6
    fovs = {round(float(e["fov"]), 3) for e in views if not e["photo"]}
    assert fovs == {PHOTO_FOV}, fovs                          # the photo's 81 deg lies in 60-110: every view takes it
    assert vp.view_fov({"fov_deg": 0.0}, 144.0) == 80.0 and vp.view_fov({"fov_deg": 0.0}, 50.0) == 80.0
    assert vp.view_fov({"fov_deg": 100.0}, 81.0) == 100.0


def test_y2_no_two_stations_within_half_b_in_3d_across_layers(plan, bridge):
    pl, views = plan
    nds = [nd for nd in pl.nodes if any(e["order"] for e in nd["views"])]
    P = np.array([nd["pos"] for nd in nds], np.float64)
    fov = np.array([float(nd["fov"]) for nd in nds])
    b = pg.spacing(pg.station_depth(bridge, P, P[:, 2] - bridge.walk_at(P), pl.S["cam_height"], pl.S["max_dist"]),
                   fov)                                       # R7's b
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    np.fill_diagonal(d, np.inf)
    bij = 0.5 * (b[:, None] + b[None])
    assert len({int(nd["tier"]) for nd in nds}) >= 2          # the plan uses more than one layer
    assert not (d < 0.5 * bij).any(), np.argwhere(d < 0.5 * bij)[:4]
    per = [sum(1 for e in nd["views"] if e["order"]) for nd in nds[1:]]   # the trunk N0 excepted
    assert max(per) == 1, per


@pytest.mark.xfail(strict=True, reason="known_lo is 0 by default since S22b (7a1923a), the test pins the old "
                                       "0.30; docs/wip/known-issues.md")
def test_y3_a_view_at_known_0_2_or_0_9_never_enters(plan):
    pl, views = plan
    assert not pl.admit(0.2, 1e9, 0) and not pl.admit(0.9, 1e9, 0) and pl.admit(0.5, 1e9, 0)
    assert pl.score(1.0, 0.5) > pl.score(1.0, 0.35) > pl.score(1.0, 0.8)
    for e in views[1:]:
        k = float(e["overlap_frac"])
        assert vp.KNOWN_LO <= k <= vp.KNOWN_HI or (k > vp.KNOWN_HI and e.get("second_look")), (e["dir"], k)


def test_y4_anchors_farthest_first_and_known_against_the_previous_round_only(plan):
    pl, views = plan
    sky = tr.SKY_HITS * tp.RAYS_W * tp.RAYS_H
    seen = np.zeros(len(pl.known4), bool)
    by = {}
    for e in views:
        by.setdefault(e["g0"], []).append(e)
    for g in sorted(by):
        for e in by[g]:
            if not e["photo"]:
                k = 0.0 if e["nhit4"] < sky else float(e["hcnt4"][seen[e["hu4"]]].sum()) / e["nhit4"]
                assert k == pytest.approx(float(e["overlap_frac"]), abs=1e-9), (g, e["dir"])
        for e in by[g]:
            seen[e["hu4"]] = True
    rounds = {g: sorted(vs, key=lambda e: e["round_pick"]) for g, vs in by.items() if "anchor" in vs[0]}
    assert rounds and sum(e["anchor"] for vs in rounds.values() for e in vs) >= 2
    created = {id(nd): (nd["g0"], min((e.get("round_pick") or 0) for e in nd["views"]) if nd["views"] else 0)
               for nd in pl.nodes}
    for g, vs in rounds.items():
        assert len(vs) <= int(pl.S["round_views_max"])
        flags = [e["anchor"] for e in vs]
        assert flags == sorted(flags, reverse=True)           # anchors first, then the fill by gain
        for j, a in enumerate(vs):
            if not a["anchor"]:
                continue
            Q = np.array([nd["pos"] for nd in pl.nodes if created[id(nd)][0] < g
                          or (created[id(nd)][0] == g and created[id(nd)][1] < a["round_pick"])])
            dist = lambda p: float(np.linalg.norm(Q - p, axis=1).min())   # noqa: E731
            da = dist(a["node"]["pos"])
            for x in vs[j + 1:]:
                assert da >= dist(x["node"]["pos"]) - 1e-6, (g, j, da)


@pytest.fixture(scope="module")
def plan2(bridge):
    """The same plan with views_per_station_max 2: on this short deck every free station near the far ends is used or
    ruled out by spacing, so the look-back view stands at the far-end station itself (yaw >= FOV / 2 from its view)."""
    S = tp.normalize_settings({"tiers_up": 1, "prune": False, "max_views": 0, "views_per_station_max": 2})
    pl = vp.ViewerMould(bridge, S)
    pl.run({"position": np.array([4.0, 10.0, EYE]), "heading": 0.0, "pitch": 0.0, "hfov": PHOTO_FOV})
    views = sorted((e for nd in pl.nodes for e in nd["views"] if e["order"]), key=lambda e: e["order"])
    return pl, views


@pytest.mark.xfail(strict=True, reason="S19 open: on the short deck look_back finds no candidate (Status)")
def test_y5_a_look_back_view_exists_when_it_adds_weight(plan2):
    pl, views = plan2
    assert pl.vmax == 2
    lb = [e for e in views if e.get("look_back")]
    assert lb, pl.look_info
    need = int(math.ceil(pl.S["min_gain_weight"] * vp.GAIN_UNITS))
    t = np.asarray(pl.nodes[0]["pos"], np.float64)
    last = max(e["g0"] for e in views)
    for e in lb:
        assert e["g0"] == last                                # the closing round comes after the outward rounds
        assert e["new_cells"] >= need                         # it adds covered or paired weight
        f = -np.asarray(e["R"], np.float64)[:, 2]
        v = t - np.asarray(e["o"], np.float64)
        cos = (f[:2] @ v[:2]) / max(np.linalg.norm(f[:2]) * np.linalg.norm(v[:2]), 1e-12)
        assert cos >= math.cos(math.radians(1.0)), cos       # it faces back toward the trunk
