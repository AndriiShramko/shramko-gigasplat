"""T1e: the test-bed plan export writes every yaw in [0, 360) and every pitch in [-90, 90].

The planner leaves some skipped views of kitchen2 plan A at yaw 363-399 or -121 (seen in the Blender show; the panel
refuses them). ``t_plans`` normalises the angles in tree.json and in t2_requests.json. Old code (1f32e6f): tree.json
of plan A holds yaw 399 and the export has no yaw at all."""
import json
import math
import sys
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

import t_plans  # noqa: E402

pytestmark = pytest.mark.skipif(not (t_plans.GRID.exists() and t_plans.PHOTO.exists()),
                                reason="no test-bed kitchen2 grid / photo")


def _in_range(y, p):
    return 0.0 <= y < 360.0 and -90.0 <= p <= 90.0


def _fwd(y, p):
    y, p = math.radians(y), math.radians(p)
    return np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])


@pytest.mark.parametrize("y, p", [(399.0, 30.0), (363.0, -0.0), (-120.887, -6.5988), (-1e-14, 0.0), (720.0, -45.0),
                                  (10.0, 100.0), (10.0, -100.0), (370.0, 270.0)])
def test_norm_angles_range_and_same_direction(y, p):
    ny, np_ = t_plans.norm_angles(y, p)
    assert _in_range(ny, np_), (ny, np_)
    assert np.allclose(_fwd(ny, np_), _fwd(y, p), atol=1e-9)


@pytest.fixture(scope="module")
def plan_a(tmp_path_factory):
    out = tmp_path_factory.mktemp("t_plans")
    old = t_plans.OUT
    t_plans.OUT = out
    try:
        t_plans.cmd_plan(Namespace(variants=["A"], budget=24, set=[]))
        t_plans.cmd_export(Namespace(variants=["A"]))
    finally:
        t_plans.OUT = old
    return (json.loads((out / "A" / "tree.json").read_text(encoding="utf-8")),
            json.loads((out / "t2_requests.json").read_text(encoding="utf-8")))


def test_plan_tree_angles_in_range(plan_a):
    tree, _ = plan_a
    bad = [(v["id"], v["yaw_deg"], v["pitch_deg"], v.get("skipped")) for v in tree["views"]
           if not _in_range(float(v["yaw_deg"]), float(v["pitch_deg"]))]
    assert not bad, bad
    pp = tree["photo_pose"]
    assert _in_range(float(pp["heading"]), float(pp["pitch"]))


def test_export_angles_in_range_and_match_the_camera(plan_a):
    _, doc = plan_a
    T = [t for r in doc["variants"]["A"]["requests"] for t in r["targets"]]
    assert T
    for t in T:
        y, p = float(t["yaw_deg"]), float(t["pitch_deg"])
        assert _in_range(y, p), (t["frame"], y, p)
        R = t_plans.xyzw_to_matrix(t["camera"]["extrinsics"]["quaternion"])
        assert np.allclose(-np.asarray(R)[:, 2], _fwd(y, p), atol=1e-3), t["frame"]
