"""Lane walk-plan N1i (docs/wip/walk-plan.md, "## N1i"): the photo sphere's up and down views under unknown space.

On «тест 2» the sphere's cameras stand inside the W10 tube, whose wall is unknown space stored blocked; up and down
hit it about 0.8 m out and ``view_ok``'s Z5 (median depth >= DEPTH_MIN_M) refused both. The N1f holed path start
gets an unknown roof over the photo (x < ROOF_X, z above the photo + ROOF_M, carved by the tube near his line): the
up view must pass, judged on seen-occupied hits only."""
import copy

import numpy as np
import pytest
from test_walk_n1e import PHOTO
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_n1h import _plan

from gigasplat.plan import tree_plan as tp

ROOF_X, ROOF_M = 6.0, 1.0


@pytest.fixture(scope="module")
def roofed(holed):  # noqa: F811
    g = copy.copy(holed)
    occ = (g.dist == 0).reshape(g.shape)
    x = g.origin[0] + (np.arange(g.shape[0]) + 0.5) * g.vox
    z = g.origin[2] + (np.arange(g.shape[2]) + 0.5) * g.vox
    roof = (x[:, None, None] < ROOF_X) & (z[None, None, :] > float(PHOTO["position"][2]) + ROOF_M)
    blocked = occ | roof
    cap = int(g.dist.max())
    dist = np.full(g.shape, cap, np.uint8)
    dist[blocked] = 0
    cur = blocked
    for s in range(1, cap):
        nxt = tp._dilate(cur, cube=bool(s % 2))
        dist[nxt & ~cur] = s
        cur = nxt
    g.dist = dist.ravel()                           # known_occ unchanged: the roof is unknown space
    return _plan(g, True)


def test_sphere_up_and_down_pass_under_an_unknown_roof(roofed):
    _, tree = roofed
    w15 = tree["viewer"]["walk"]["w15"]
    poles = sorted(v["dir"] for v in tree["views"] if v.get("order") and v["node"] == "N0"
                   and str(v["dir"]) in ("S0P90", "S0P-90"))
    assert w15["up_down"] == 2 and poles == ["S0P-90", "S0P90"], (w15, poles)
    assert w15["w9_station0_sphere"] >= 0.9, w15
