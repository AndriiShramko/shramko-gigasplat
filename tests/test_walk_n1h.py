"""Lane walk-plan N1h (docs/wip/walk-plan.md, "## N1h"): W16, the trunk of a path scene stands at the photo (the
ground under it from W11) and carries the path station spacing, and W15, the photo view sphere first, on the N1f
holed path start (no seen ground under his first 4 m)."""
import copy

import numpy as np
import pytest
from test_walk_n1e import LINE, PHOTO, _frames
from test_walk_n1f import holed, start_plan  # noqa: F401 (fixtures)

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

CAP_S = 30                                            # room for the sphere (14 views here) and the path after it


def _plan(holed, sphere):  # noqa: F811
    g = copy.copy(holed)
    g.dist, g.walk = g.dist.copy(), np.array(g.walk, copy=True)
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP_S, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, "walk_scene": "path", "walk_photo_sphere": sphere,
         # N1l: row C is the default now; these tests pin W15's inside-out sphere (row A)
         "walk_photo_sphere_mode": "inside", "walk_pullback_m": 0.0}
    return g, tp.plan(g, S, dict(PHOTO))


@pytest.fixture(scope="module")
def sphere(holed):  # noqa: F811
    return _plan(holed, True)


@pytest.fixture(scope="module")
def no_sphere(holed):  # noqa: F811
    return _plan(holed, False)


def _w9_station0(tree):
    vs = []
    for v in tree["views"]:
        if not v.get("order") or v["order"] == 1:      # the photo is not counted (t2_run.view_list)
            continue
        fh = float(v["fov_h_deg"])
        fv = float(np.degrees(2 * np.arctan(np.tan(np.radians(fh) / 2) * float(v["h"]) / float(v["w"]))))
        vs.append({"c2w": v["c2w"], "fov_h": fh, "fov_v": fv})
    return wp.direction_cover(np.array(LINE[:1]), vs, 4.0, 60.0, 4000)["shares"][0]


def test_w16_trunk_stands_at_the_photo_and_carries_the_path_spacing(start_plan):  # noqa: F811
    g, tree = start_plan
    t0 = np.asarray(tree["nodes"][0]["position"], np.float64)
    assert np.linalg.norm(t0 - np.asarray(PHOTO["position"], np.float64)) < 1e-6, t0
    w16 = tree["viewer"]["walk"]["w16"]
    assert "S16 trunk" in w16["zone_source"], w16       # the viewer zone keeps the old rule's source on the deck
    assert w16["trunk_b_m"] < w16["trunk_b_cap_m"], w16  # the start rule: N0 with the path station spacing
    assert abs(w16["ground_m"] + w16["hag_m"] - t0[2]) < 1e-3


def test_w15_photo_sphere_gives_station_0_all_directions(sphere, no_sphere):
    _, tree = sphere
    _, old = no_sphere
    with_s, without = _w9_station0(tree), _w9_station0(old)
    assert with_s >= 0.9 > without, (with_s, without)
    sph = [v for v in tree["views"] if v.get("order") and v["node"] == "N0" and str(v["dir"]).startswith("S")]
    assert sph and sorted(v["order"] for v in sph) == list(range(2, 2 + len(sph)))   # first after the photo
    assert any(v.get("order") and v["node"] != "N0" for v in tree["views"])           # the path grows after it
    p0 = np.asarray(PHOTO["position"], np.float64)
    d = [float(np.linalg.norm(np.asarray(v["c2w"], np.float64)[:3, 3] - p0)) for v in sph]
    assert min(d) >= wp.HIS_MIN_M and max(d) <= 1.0 + 1e-6, d
    w15 = tree["viewer"]["walk"]["w15"]
    assert w15["views"] == len(sph) and w15["w9_station0_sphere"] >= 0.9, w15
    req1 = tree["requests"][0]
    ids = [f"{v['node']}-{v['dir']}" for v in sph]
    assert req1["views"][:len(ids)] == sorted(ids, key=lambda s: ids.index(s)), req1["views"][:len(ids) + 2]
