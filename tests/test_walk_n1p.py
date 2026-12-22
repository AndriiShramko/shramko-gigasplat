"""N1p (docs/wip/walk-plan.md "## N1p"): bought and failed poses are never planned again; new node ids never repeat a
bought id; the verdict files split into accepted / failed / holdout."""
import math

import numpy as np
import pytest
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_n1l import _plan

from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_plan as wp


def _new(t):
    return [v for v in t["views"] if v.get("order") and not v.get("photo") and v["order"] != 1]


def _entry(v, **k):
    return dict({"id": v["id"], "c2w": v["c2w"], "fov": float(v["fov_h_deg"])}, **k)


def _same_pose(v, b, deg=22.5):
    A, B = np.asarray(v["c2w"], np.float64), np.asarray(b["c2w"], np.float64)
    return (float(np.linalg.norm(A[:3, 3] - B[:3, 3])) < wp.HIS_MIN_M and
            float(A[:3, 2] @ B[:3, 2]) >= math.cos(math.radians(deg)))


@pytest.fixture(scope="module")
def base(holed):  # noqa: F811
    return _plan(holed, walk_end_sphere=True)[1]


@pytest.fixture(scope="module")
def split(base):
    """The base plan's first third is bought: every sphere pole is accepted; of the others one sphere view and one path
    view (when there is one) failed, one is a holdout, the rest are accepted."""
    V = sorted(_new(base), key=lambda v: v["order"])
    path = [v for v in V if v["dir"].startswith("Y")]
    B = V[:max(4, len(V) // 3)]
    B += [v for v in path[:3] if v not in B]
    poles = [v for v in B if abs(v["pitch_deg"]) >= 89]
    rest = [v for v in B if v not in poles]
    ref = [_entry(rest[0], why="failed"), _entry(rest[-1], why="failed"), _entry(rest[1], why="holdout")]
    ids = {r["id"] for r in ref}
    return [_entry(v) for v in B if v["id"] not in ids], ref


@pytest.fixture(scope="module")
def replan(holed, split):  # noqa: F811
    return _plan(holed, walk_end_sphere=True, walk_bought=split[0], walk_refused=split[1], walk_node_prefix="K")[1]


def test_no_failed_or_holdout_pose_is_planned_again(replan, split):
    again = [(v["id"], r["id"], r["why"]) for v in _new(replan) for r in split[1] if _same_pose(v, r)]
    assert not again
    assert replan["viewer"]["walk"]["bought"]["replanned"] == []


def test_no_bought_sphere_direction_at_another_radius(replan, split):
    """t2 P_full bought N0-S0P-90 twice: the up / down views are taken without the W9 test, at another radius."""
    p0 = np.asarray(replan["nodes"][0]["position"], np.float64)
    B = [np.asarray(b["c2w"], np.float64) for b in split[0]]
    B = [b for b in B if np.linalg.norm(b[:3, 3] - p0) <= 3.5 and
         np.linalg.norm(np.cross(p0 - b[:3, 3], -b[:3, 2])) <= wp.HIS_MIN_M]
    assert B, "the fixture has bought sphere views"
    for v in [v for v in _new(replan) if v["node"] == replan["nodes"][0]["id"]]:
        f = np.asarray(v["c2w"], np.float64)[:3, 2]
        assert max(float(f @ b[:3, 2]) for b in B) < math.cos(math.radians(12.5)), v["id"]


def test_new_ids_never_repeat_a_bought_id(replan, split):
    assert all(v["id"].startswith("K") for v in _new(replan))
    assert not {v["id"] for v in _new(replan)} & {b["id"] for b in split[0] + split[1]}


def test_refused_views_are_not_known(replan, split):
    ref = {r["id"] for r in split[1]}
    assert not ref & set(replan["fusion"]["frames"])
    assert all(not ref & set(q["context"]) for q in replan["requests"])


def test_verdict_parts_reads_both_files():
    v = {"views": [{"view": "N1-Y0P0", "verdict": "pass", "use_for_context": True, "use_for_fusion": True},
                   {"view": "N1-Y90P0", "verdict": "fail", "use_for_context": False, "use_for_fusion": False},
                   {"view": "N2-Y0P0", "verdict": "pass", "holdout": True, "use_for_context": False,
                    "use_for_fusion": False}]}
    assert wb.verdict_parts(v) == (["N1-Y0P0"], ["N1-Y90P0"], ["N2-Y0P0"])
    f = {"frames": [{"frame": "real/01_N0-S30P0", "verdict": "warn"}, {"frame": "real/02_N2-Y90P0", "verdict": "fail"}]}
    assert wb.verdict_parts(f) == (["N0-S30P0"], ["N2-Y90P0"], [])
