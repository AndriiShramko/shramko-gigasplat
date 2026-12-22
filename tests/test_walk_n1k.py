"""N1k (docs/wip/walk-plan.md "## N1k"): W18 the outside-in photo sphere, W19 the comparison metrics NMV and ANCHOR,
W20 his frames count in W9, row C (path views pulled back in the tube)."""
import copy
import math

import numpy as np
import pytest
import test_walk_plan as twp
from test_walk_n1e import LINE, PHOTO, _frames
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_plan import bridge  # noqa: F401 (fixture)

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

CAP_S = 30


def _plan(holed, **kw):  # noqa: F811
    g = copy.copy(holed)
    g.dist, g.walk = g.dist.copy(), np.array(g.walk, copy=True)
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP_S, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, "walk_scene": "path", **kw}
    return g, tp.plan(g, S, dict(PHOTO))


@pytest.fixture(scope="module")
def outside(holed):  # noqa: F811
    return _plan(holed, walk_photo_sphere_mode="outside")


def _views(tree):
    vs = []
    for v in tree["views"]:
        if not v.get("order") or v["order"] == 1:
            continue
        fh = float(v["fov_h_deg"])
        fv = float(np.degrees(2 * np.arctan(np.tan(np.radians(fh) / 2) * float(v["h"]) / float(v["w"]))))
        vs.append({"c2w": v["c2w"], "fov_h": fh, "fov_v": fv})
    return vs


def test_w18_outside_in_sphere_looks_through_the_photo(outside):
    g, tree = outside
    p0 = np.asarray(PHOTO["position"], np.float64)
    sph = [v for v in tree["views"] if v.get("order") and v["node"] == "N0" and str(v["dir"]).startswith("S")]
    assert len(sph) >= 4, len(sph)
    kocc = np.asarray(g.known_occ, bool)
    radii = []
    for v in sph:
        m = np.asarray(v["c2w"], np.float64)
        c, f = m[:3, 3], -m[:3, 2]
        r = float(np.linalg.norm(p0 - c))
        radii.append(r)
        assert any(abs(r - x) < 1e-6 for x in wp.SPHERE_OUT_R_M), r
        assert float((p0 - c) @ f) > 0.99 * r, (v["dir"], c)          # the camera stands behind the photo
        assert not g.occupied(c[None])[0]
        P = c[None] + np.linspace(0, 1, 200)[:, None] * (p0 - c)[None]
        q = g.ijk(P)
        assert not kocc[g.flat(q[g.inb(q)])].any(), v["dir"]          # the segment to the photo is free
    assert max(radii) >= 1.5, radii                                    # really pulled out, not W15's 0.55-1 m
    w9 = wp.w9_cover([np.array(LINE)], _views(tree), _frames())["shares"][0]
    assert w9 >= 0.9, w9
    w15 = tree["viewer"]["walk"]["w15"]
    assert w15["mode"] == "outside" and w15["views"] == len(sph), w15
    assert tree["requests"][0]["views"][:len(sph)] == [f"{v['node']}-{v['dir']}" for v in
                                                       sorted(sph, key=lambda v: v["order"])]


def test_w20_his_frames_count_in_w9():
    fr = _frames()
    line = [np.array(LINE)]
    alone = wp.w9_cover(line, [], fr)
    assert alone["shares"][0] > 0.08, alone["shares"]                # his frames 000-002 within 4 m of station 0
    assert wp.direction_cover(wp.path_stations(line, 2.0), [], 4.0)["shares"][0] == 0.0
    assert alone["views"] == len(fr)


def test_w20_sphere_counts_his_frames_at_station_0(outside):
    _, tree = outside
    w15 = tree["viewer"]["walk"]["w15"]
    assert w15["his_frames_near"] >= 2 and w15["w9_station0_his"] > 0.08, w15   # frames 000, 001 (002 at 4 m)
    assert w15["w9_station0_sphere"] >= 0.9, w15


def test_w19_nmv_counts_views_with_spread():
    tpos = np.zeros((5, 3))                            # all targets at the origin, cameras on a 10 m circle
    cams = np.array([[10 * math.cos(math.radians(a)), 10 * math.sin(math.radians(a)), 0.0] for a in (0.0, 4.0, 12.0)])
    # target 0: views 0, 1 (4 deg: no); 1: views 0, 2 (12 deg); 2: views 0, 1, 2; 3: view 0 only; 4: not selected
    ci = np.array([0, 1, 0, 2, 0, 1, 2, 0, 0, 2])
    si = np.array([0, 0, 1, 1, 2, 2, 2, 3, 4, 4])
    r = wp.nmv_share(tpos, ci, si, cams, [0, 1, 2, 3], deg=8.0)
    assert r["targets"] == 4 and r["ge2"] == 0.5 and r["ge3"] == 0.25, r


def test_w19_anchor_is_the_seen_first_hit_share(holed):  # noqa: F811
    g = holed
    kocc = np.zeros_like(np.asarray(g.known_occ, bool))
    fake = copy.copy(g)
    hits = []

    def march(o, d, tmax=300.0, maxit=None):
        h = np.where(d[:, 0] > 0, 5, -1)               # rays to +x hit voxel 5, the rest nothing
        hits.append(len(d))
        return h, np.ones(len(d))
    fake.march = march
    kocc[5] = True
    c2w = np.eye(4)
    c2w[:3, :3] = tp.cam_rot(0.0, 0.0)                 # heading 0 looks along +x
    side = np.eye(4)
    side[:3, :3] = tp.cam_rot(180.0, 0.0)
    r = wp.anchor_share(fake, kocc, [{"c2w": c2w, "fov_h": 60.0, "fov_v": 40.0},
                                     {"c2w": side, "fov_h": 60.0, "fov_v": 40.0}])
    assert hits == [32 * 18, 32 * 18]
    assert r["per_view"] == [1.0, 0.0] and r["median"] == 0.5 and r["min"] == 0.0, r


def _cam(yaw, pos):
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = tp.cam_rot(yaw, 0.0), pos
    return {"c2w": m, "fov_h": 90.0, "fov_v": 60.0}


def test_row_d_new_dir_share_counts_near_frusta_only():
    D = wp.w9_dirs()
    R = tp.cam_rot(0.0, 0.0)
    full = wp.new_dir_share([0, 0, 0], R, 90.0, 60.0, [], D=D)
    assert 0.1 < full < 0.3, full                                       # one 90 x 60 frustum of the +-60 deg band
    assert wp.new_dir_share([0, 0, 0], R, 90.0, 60.0, [_cam(0.0, [1, 0, 0])], D=D) == 0.0     # same look, 1 m
    assert wp.new_dir_share([0, 0, 0], R, 90.0, 60.0, [_cam(0.0, [5, 0, 0])], D=D) == full    # beyond W9_NEAR_M
    assert wp.new_dir_share([0, 0, 0], R, 90.0, 60.0, [_cam(180.0, [1, 0, 0])], D=D) == full  # looks the other way
    half = wp.new_dir_share([0, 0, 0], R, 90.0, 60.0, [_cam(45.0, [0, 1, 0])], D=D)
    assert 0.3 * full < half < 0.7 * full, (half, full)


def test_row_d_relaxed_second_look_passes_new_directions(holed):  # noqa: F811
    # N1l: pinned to row B (pull-back 0): with the default pull-back 2 m the synthetic path refuses no second look.
    # N1m: and without the end sphere (now default): it takes the last W9 directions either way, so the W9 mean of
    # row D fell under row B's (0.808 < 0.8305) though the second look still passes
    _, pair = _plan(holed, walk_photo_sphere_mode="outside", walk_pullback_m=0.0, walk_end_sphere=False)
    g, tree = _plan(holed, walk_photo_sphere_mode="outside", walk_pullback_m=0.0, walk_second_look="w9",
                    walk_end_sphere=False)
    w10p, w10 = pair["viewer"]["walk"]["w10"], tree["viewer"]["walk"]["w10"]
    sw = w10["second_w9"]
    assert "second_w9" not in w10p
    assert sw["tested"] >= sw["passed"] > 0, sw
    rp, rd = pair["viewer"]["emit_refused"]["second"], tree["viewer"]["emit_refused"]["second"]
    assert rp >= 1 and rd < rp, (rp, rd)                                # the refused second look now passes
    w9p = wp.w9_cover([np.array(LINE)], _views(pair), _frames())
    w9d = wp.w9_cover([np.array(LINE)], _views(tree), _frames())
    assert w9d["mean"] >= w9p["mean"], (w9p["mean"], w9d["mean"])
    with pytest.raises(ValueError):
        _plan(holed, walk_second_look="cells")


def test_n1l_path_defaults_are_row_c(holed, bridge):  # noqa: F811
    """N1l (lead): row C (outside-in sphere + path pull-back 2 m) is the path-scene default in both places and is
    what a path plan without these settings does; a non-path walk plan does not read them (unchanged). N1m (lead):
    the pick C+W21 adds the end sphere (W21) to the default; the budget trim stays off by default."""
    win = {"walk_photo_sphere_mode": "outside", "walk_pullback_m": 2.0, "walk_second_look": "pair",
           "walk_end_sphere": True, "walk_view_budget": None}
    for D in (wp.WALK_DEFAULTS, tp.VIEWER_DEFAULTS):
        assert {k: D[k] for k in win} == win
    _, tree = _plan(holed)
    w = tree["viewer"]["walk"]
    assert w["w15"]["mode"] == "outside" and w["w10"]["pullback"]["tested"] > 0, (w["w15"], w["w10"].get("pullback"))
    assert w["w21"]["views"] > 0 and "budget_trim" not in w, w.get("w21")
    a = twp._plan(bridge, "foot")
    b = twp._plan(bridge, "foot", walk_photo_sphere_mode="inside", walk_pullback_m=0.0, walk_end_sphere=False)
    key = lambda t: [(v["node"], v["dir"], v.get("order"), np.round(v["c2w"], 6).tolist()) for v in t["views"]]  # noqa: E731
    assert key(a) == key(b) and a["requests"] == b["requests"]
    assert not {"w15", "w10", "w21"} & set(a["viewer"]["walk"])


def test_row_c_pullback_keeps_path_views_in_the_tube(holed):  # noqa: F811
    g, tree = _plan(holed, walk_photo_sphere_mode="outside", walk_pullback_m=2.0)
    pl = tree["viewer"]["walk"]["w10"]["pullback"]
    assert pl["tested"] > 0 and pl.get("emitted_moved", 0) > 0, pl
    # N1m: the end sphere (default) stands its cameras up to 3 m behind the last station by design (SPHERE_OUT_R_M)
    path = [v for v in tree["views"] if (v.get("order") or 0) > 1 and v["node"] != "N0" and not str(v["dir"]).startswith("E")]
    C = np.array([np.asarray(v["c2w"], np.float64)[:3, 3] for v in path])
    assert (wp.seg_dist(C, [np.array(LINE)]) <= wp.TUBE_M + 1e-6).all()
