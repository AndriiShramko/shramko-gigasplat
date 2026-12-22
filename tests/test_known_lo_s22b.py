"""S22b Z14b (lead, 22.12.2026): the known-share lower bound is off by default (``known_lo`` = 0).

The default mexica plan (cap 32 = ``max_views`` 33, one request) must reach the south-arm bulb (y -35..-22 in the
tree frame), which S22 measured empty at ``known_lo`` 0.30 (0 stations) and reached at 0 (4 stations), and keep
coverage x1 >= 0.74 (S22: 0.6112 at 0.30, 0.7583 at 0). Old code (82f7704): ``known_lo`` None = 0.30, so the bulb
stays empty and coverage is about 0.61. The plan takes about 80 s, so the test is ``slow`` (run with ``-m slow``).
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import s18_run  # noqa: E402  (mexica loader: lane s17-calib grid, his frame 0 as the photo)

from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan import viewer_cover as vc  # noqa: E402

BULB_Y = (-35.0, -22.0)

pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(not (s18_run.MEXICA_GRID.exists() and s18_run.HIS_TREE.exists()),
                                 reason="no s17-calib mexica grid / his tree")]


def _pos(v, nodes):
    p = v.get("position")
    if p is None:
        n = nodes.get(v.get("node")) or {}
        p = n.get("pos", n.get("position"))
    return None if p is None else np.asarray(p, np.float64)


def test_z14b_default_mexica_cap32_reaches_the_south_bulb():
    grid, _his, pose = s18_run.mexica()
    t = tp.plan(grid, {}, pose)
    kept = [v for v in t["views"] if v.get("order")]
    assert len(kept) <= 33
    assert len(t["requests"]) == 1
    nodes = {n["id"]: n for n in t["nodes"]}
    gen = [v for v in kept if not v.get("photo") and v["order"] != 1]
    P = [_pos(v, nodes) for v in gen]
    bulb = [p[:2].round(1).tolist() for p in P if p is not None and BULB_Y[0] <= p[1] <= BULB_Y[1]]
    cov = float(vc.tree_measure(grid, t)[0]["coverage"])
    print("S22b mexica default:", {"views": len(kept), "coverage": round(cov, 4), "bulb": bulb})
    assert bulb, "no station in the south-arm bulb"
    assert cov >= 0.74, cov
