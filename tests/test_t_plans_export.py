"""T1f: the T2 export check (``t_plans.check_export``) and B's widened photo view.

Every target yaw is in [0, 360) and pitch in [-90, 90], and no request has all its cameras (sources and targets) at one
position. Old code (0a99f2e): B's 120 deg view at the photo pose went alone in request 1 with the photo as its only
source, so both cameras of that request stood at the photo position."""
import json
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


def _cam(pos):
    return {"extrinsics": {"coordinateSystem": "rub", "position": list(pos), "quaternion": [0, 0, 0, 1]}}


def _doc(targets_per_request):
    reqs, done = [], []
    for n, T in enumerate(targets_per_request, 1):
        src = [{"frame": "photo"}] + [{"frame": f, "from_request": k} for k, f in done]
        tg = [{"frame": f, "yaw_deg": y, "pitch_deg": p, "camera": _cam(pos)} for f, y, p, pos in T]
        reqs.append({"request": n, "sources": src, "targets": tg})
        done += [(n, t["frame"]) for t in tg]
    return {"photo": {"camera": _cam([0.0, 0.0, 1.6])}, "variants": {"X": {"requests": reqs}}}


def test_check_export_passes_a_good_export():
    assert t_plans.check_export(_doc([[("a", 0.0, 0.0, [2, 0, 1.6]), ("b", 359.9, -90.0, [0, 3, 1.6])],
                                      [("c", 90.0, 90.0, [4, 4, 1.6])]])) == []


@pytest.mark.parametrize("y, p, what", [(360.0, 0.0, "yaw"), (-0.5, 0.0, "yaw"), (10.0, 90.5, "pitch"),
                                        (10.0, -91.0, "pitch")])
def test_check_export_refuses_angles_out_of_range(y, p, what):
    bad = t_plans.check_export(_doc([[("a", y, p, [2, 0, 1.6])]]))
    assert len(bad) == 1 and what in bad[0], bad


def test_check_export_refuses_a_request_at_one_position():
    bad = t_plans.check_export(_doc([[("a", 10.0, 0.0, [0.2, 0.1, 1.6]), ("b", 50.0, 0.0, [0.0, 0.3, 1.6])]]))
    assert len(bad) == 1 and "request 1" in bad[0] and "cameras" in bad[0], bad


@pytest.fixture(scope="module")
def plan_b(tmp_path_factory):
    out = tmp_path_factory.mktemp("t_plans_b")
    old = t_plans.OUT
    t_plans.OUT = out
    try:
        t_plans.cmd_plan(Namespace(variants=["B"], budget=24, set=[]))
        t_plans.cmd_export(Namespace(variants=["B"]))
    finally:
        t_plans.OUT = old
    return json.loads((out / "t2_requests.json").read_text(encoding="utf-8"))


def test_b_first_request_has_a_base(plan_b):
    photo = np.asarray(plan_b["photo"]["camera"]["extrinsics"]["position"])
    r1 = plan_b["variants"]["B"]["requests"][0]
    P = np.array([photo] + [t["camera"]["extrinsics"]["position"] for t in r1["targets"]])
    assert len(r1["targets"]) > 1
    assert np.linalg.norm(P[:, None] - P[None], axis=2).max() >= 1.0      # ONE_POS_M (literal: old code lacks it)
    # the widened 120 deg view at the photo pose is generated in request 1, from the photo
    at_photo = [t for t in r1["targets"] if np.linalg.norm(np.asarray(t["camera"]["extrinsics"]["position"]) - photo) < 0.05]
    assert at_photo and all(t["fov_h_deg"] == 120.0 for t in at_photo)
    assert [s["frame"] for s in r1["sources"]] == ["photo"]
