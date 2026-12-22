"""N1l (docs/wip/walk-plan.md "## N1l"): W21, the outside-in sphere at the last station of his path."""
import copy

import numpy as np
import pytest
from test_walk_n1e import LINE, PHOTO, _frames
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_n1k import _views

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

CAP_L = 60                                             # room for both spheres and the path between them


def _plan(holed, **kw):  # noqa: F811
    g = copy.copy(holed)
    g.dist, g.walk = g.dist.copy(), np.array(g.walk, copy=True)
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP_L, **wp.walk_settings(_frames(), variant="foot"),
         "walk_height": "his", "zone_reach": False, "walk_scene": "path", **kw}
    return g, tp.plan(g, S, dict(PHOTO))


@pytest.fixture(scope="module")
def end_on(holed):  # noqa: F811
    return _plan(holed, walk_end_sphere=True)


@pytest.fixture(scope="module")
def end_off(holed):  # noqa: F811
    return _plan(holed, walk_end_sphere=False)          # N1m: W21 is on by default


def test_w21_end_sphere_gives_the_last_station_all_directions(end_on, end_off):
    _, on = end_on
    _, off = end_off
    line = [np.array(LINE)]
    w_on = wp.w9_cover(line, _views(on), _frames())["shares"][-1]
    w_off = wp.w9_cover(line, _views(off), _frames())["shares"][-1]
    pe0 = wp.path_stations(line, 2.0)[-1]
    gone = lambda t: [(v["node"], v["dir"], {k: x for k, x in v.items() if "from" in k or "reason" in k or  # noqa: E731
                                                 "prun" in k or "copy" in k}) for v in t["views"] if not v.get("order") and
                      np.linalg.norm(np.asarray(v["c2w"])[:3, 3] - pe0) <= 4.0]
    kept = lambda t: [(v["node"], v["dir"]) for v in t["views"] if v.get("order") and  # noqa: E731
                      np.linalg.norm(np.asarray(v["c2w"])[:3, 3] - pe0) <= 4.0 and not str(v["dir"]).startswith("E")]
    assert w_on >= 0.9 > w_off, f"{w_on} {w_off} on {gone(on)} {kept(on)} off {gone(off)} {kept(off)}"
    assert "w21" not in off["viewer"]["walk"]
    w21 = on["viewer"]["walk"]["w21"]
    E = [v for v in on["views"] if v.get("order") and str(v["dir"]).startswith("E")]
    assert len(E) >= 4 and w21["w9_end_sphere"] >= 0.9, (len(E), w21)
    pe = np.asarray(w21["station"], np.float64)       # the end, or up to 3 m back where the node clears 0.5 m
    assert float(np.linalg.norm(pe - wp.path_stations(line, 2.0)[-1])) <= 3.0 + 1e-6, w21
    H = np.array([np.asarray(f["c2w"], np.float64)[:3, 3] for f in _frames()])
    for v in E:                                         # outside-in: behind the station, looking through it
        m = np.asarray(v["c2w"], np.float64)
        c, f = m[:3, 3], -m[:3, 2]
        r = float(np.linalg.norm(pe - c))
        assert any(abs(r - x) < 1e-6 for x in wp.SPHERE_OUT_R_M), r
        assert float((pe - c) @ f) > 0.99 * r, (v["dir"], c)
        assert float(np.min(np.linalg.norm(H - c, axis=1))) >= wp.HIS_MIN_M - 1e-9
    orders = [v["order"] for v in on["views"] if v.get("order")]
    assert sorted(v["order"] for v in E) == sorted(orders)[-len(E):]           # last in order
    last = on["requests"][-1]                                                  # all in the last request
    assert {f"{v['node']}-{v['dir']}" for v in E} <= set(last["views"]), last["views"]
    his = [c for c in last["context"] if c.startswith("his")]
    assert his and w21["last_request"]["his_context"], last["context"]         # his nearest frames as context
    near = [h["dir"] for h in sorted(({"dir": f"{int(f['id']):03d}", "d": float(np.linalg.norm(
        np.asarray(f["c2w"], np.float64)[:3, 3] - pe))} for f in _frames()), key=lambda h: h["d"])]
    assert f"his-{w21['last_request']['his_context'][0]}" in his
    assert w21["last_request"]["his_context"][0] in near[:3]
    assert not any(c.startswith("his") for q in on["requests"][:-1] for c in q["context"])   # poses mode elsewhere
