"""N1p (docs/wip/walk-plan.md "## N1p"): the context rule per target and the split into operations on small synthetic
frames, and our overlap against gen_checks' own numbers on the bought request 2 (skipped when the files are absent)."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_context as wc
from gigasplat.plan import walk_plan as wp


def _cam(x, y=0.0, yaw=0.0):
    """Camera at (x, y, 0) looking along +y turned by ``yaw`` degrees around z."""
    a = math.radians(yaw)
    R = np.array([[math.cos(a), 0.0, math.sin(a)], [math.sin(a), 0.0, -math.cos(a)], [0.0, 1.0, 0.0]])
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, (x, y, 0.0)
    return M


def _wall(fid, x, y=0.0, wall=5.0):
    """A frame that looks straight at the wall y = ``wall``."""
    return wc.Frame(fid, _cam(x, y), 68.0, np.full((45, 80), wall - y))


def test_overlap_of_shifted_frames_on_a_wall():
    a, b = _wall("a", 0.0), _wall("b", 2.0)
    width = 2 * 5.0 * math.tan(math.radians(34.0))
    assert wc.overlap(a, a) == 1.0
    assert abs(wc.overlap(a, b) - (1 - 2.0 / width)) < 0.03
    assert wc.overlap(a, _wall("c", 20.0)) == 0.0
    behind = wc.Frame("d", _cam(0.0), 68.0, np.full((45, 80), 2.0))      # d has a surface at 2 m: a's wall is hidden
    assert wc.overlap(a, behind) == 0.0


def _row(n, step=12.0, near=1.0):
    """``n`` targets far apart along a wall, each with its own near frame, plus one wide frame set in the middle."""
    T = [_wall(f"t{i}", i * step) for i in range(n)]
    F = [_wall("photo", -100.0)] + [_wall(f"f{i}", i * step + near) for i in range(n)]
    return T, F


def test_every_target_has_its_best_frame_and_the_split_is_minimal():
    T, F = _row(16)
    OV, MK = wc.cover_table(T, F)
    good, best = wc.good_frames(OV)
    assert best.min() > 0.5
    ops = wc.split_operations([t.p for t in T], good, OV, cmax=11, first=(0,))
    assert len(ops) == 2 and sorted(i for r, _ in ops for i in r) == list(range(16))
    for rows, ctx in ops:
        assert ctx[0] == 0 and len(ctx) <= 11 and not wc.rule_misses(rows, ctx, OV)
        full = wc.fill_context(rows, ctx, OV, MK, 11)
        assert set(ctx) <= set(full) and len(full) <= 11
        assert rows == list(range(rows[0], rows[-1] + 1)), "an operation is one area"
    one = wc.hit_context(range(16), good, OV, 11, first=(0,))
    assert one is None, "11 frames cannot serve 16 separate places"


def test_a_context_by_total_area_breaks_the_rule():
    """The old way (one context by the largest shared area, ``patch_context``) leaves a target without its frame."""
    from gigasplat.plan import viewer_plan as vpl
    T, F = _row(16)
    OV, MK = wc.cover_table(T, F)
    cells = lambda i: {"hu4": np.arange(i * 1000, i * 1000 + 400 - 10 * i)}
    pick = vpl.patch_context([cells(i) for i in range(16)], [dict(cells(i), k=i) for i in range(16)], 10)
    ctx = [0] + [p["k"] + 1 for p in pick]
    assert len(wc.rule_misses(range(16), ctx, OV)) == 6


def test_a_frame_within_the_tolerance_counts_and_a_forbidden_one_does_not():
    OV = np.array([[0.0, 0.60, 0.57, 0.30], [0.0, 0.02, 0.0, 0.0]])
    good, best = wc.good_frames(OV)
    assert good[0].tolist() == [1, 2] and good[1] is None and best[1] == 0.02
    good, _ = wc.good_frames(OV, allowed=np.array([[1, 0, 0, 1], [1, 1, 1, 1]], bool))
    assert good[0].tolist() == [3]


def test_the_second_best_frame_is_needed_too():
    """The prediction may be wrong about the best frame: with ``deep_needs`` 2 one frame per target is not enough."""
    OV = np.zeros((8, 17))
    OV[range(8), range(1, 9)], OV[range(8), range(9, 17)] = 0.8, 0.5
    good, _ = wc.good_frames(OV)
    pts = np.c_[np.arange(8.0), np.zeros(8)]
    assert len(wc.split_operations(pts, good, OV, cmax=11, first=(0,))) == 1
    ops = wc.split_operations(pts, wc.deep_needs(OV, 2), OV, cmax=11, first=(0,))
    assert len(ops) == 2
    for rows, ctx in ops:
        assert all(i + 1 in ctx and i + 9 in ctx for i in rows) and len(ctx) <= 11


def test_the_split_shares_the_least_unknown_space():
    """Four areas on a square need two operations; the cells to paint new join them in pairs along y."""
    P = np.array([[0, 0], [0, 10], [10, 0], [10, 10]], float).repeat(3, 0) + np.tile([[0, 0], [.1, .2], [.2, .1]], (4, 1))
    OV = np.zeros((12, 13))
    OV[range(12), range(1, 13)] = 0.8
    good, _ = wc.good_frames(OV)
    cells = [np.arange(100) + 1000 * (i // 3 // 2) for i in range(12)]      # pairs (0,0)-(0,10) and (10,0)-(10,10)
    ops = wc.split_operations(P, good, OV, cmax=8, first=(0,), new_cells=cells)
    assert sorted(r for r, _ in ops) == [list(range(6)), list(range(6, 12))]


def test_sphere_direction_of_a_bought_view():
    """The up / down pole an accepted view holds at another radius (t2: N0-S0P-90 bought again)."""
    M = np.eye(4)                                     # looks down (-z) from 2.5 m above the station
    M[:3, 3] = (0.0, 0.0, 2.5)
    me = SimpleNamespace(S={"walk_bought": [{"id": "N0-S0P-90", "c2w": M, "fov": 68.0}]})
    p0 = np.zeros(3)
    assert wp.WalkMould.sphere_bought(me, p0, np.array([0.0, 0.0, -1.0]))
    assert not wp.WalkMould.sphere_bought(me, p0, np.array([0.0, 0.0, 1.0]))
    assert not wp.WalkMould.sphere_bought(me, np.array([2.0, 0.0, 0.0]), np.array([0.0, 0.0, -1.0]))


P2 = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p2/p2")
TREE = Path(__file__).resolve().parents[1] / "work" / "t2" / "plan_j" / "P_full" / "tree.json"


@pytest.mark.skipif(not (P2 / "report" / "gen_checks.json").exists() or not TREE.exists(), reason="no bought request 2")
def test_overlap_is_gen_checks_overlap():
    from PIL import Image

    from gigasplat.geometry.exr import read_depth
    by = {v["id"]: v for v in json.loads(TREE.read_text(encoding="utf-8"))["views"]}
    F = {}
    for r in json.loads((P2 / "real" / "frames.json").read_text(encoding="utf-8"))["frames"][:8]:
        v = by[r["view"]]
        F["real/" + r["name"]] = wc.real_frame(r["view"], v["c2w"], v["fov_h_deg"], read_depth(P2 / "real" / r["depth"]),
                                               np.asarray(Image.open(P2 / "real" / r["confidence"])))
    n = 0
    for p in json.loads((P2 / "report" / "gen_checks.json").read_text(encoding="utf-8"))["pairs"]:
        if p["a"] in F and p["b"] in F and p["overlap_ba"] is not None:
            assert abs(wc.overlap(F[p["a"]], F[p["b"]]) - p["overlap_ab"]) <= 0.002, p["a"]
            assert abs(wc.overlap(F[p["b"]], F[p["a"]]) - p["overlap_ba"]) <= 0.002, p["b"]
            n += 1
    assert n >= 10


def test_credits_per_operation():
    assert wb.rate_card_credits(1) == 50 and wb.rate_card_credits(28) == 320
    assert wb.rate_card_credits(16) + wb.rate_card_credits(12) == wb.rate_card_credits(28) + 40
