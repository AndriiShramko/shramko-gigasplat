"""S16e K1 (docs/wip/growth-tree-s16.md, stage 7): the budget counts the views kept after pruning, and the excess is
cut from the end of the wave order. Negative control: both fail with tree_wave.py + tree_plan.py of 224f467 (the
budget was counted while growing, before pruning)."""
import numpy as np
import pytest
from test_tree_plan_s16 import PHOTO, make_grid, room_points
from test_tree_wave_s16d import WROOM

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import check_order


@pytest.fixture(scope="module")
def room():
    return make_grid(room_points())


@pytest.fixture(scope="module")
def full(room):
    return tp.plan(room, WROOM, PHOTO)


def _order(t):
    return [v["id"] for v in sorted((v for v in t["views"] if v["order"]), key=lambda v: v["order"])]


def _budget(full):
    """A budget that ends inside the last ring of the uncapped plan (or cuts it whole when it has one view)."""
    order = _order(full)
    ring = {v["id"]: v["ring"] for v in full["views"]}
    last = ring[order[-1]]
    before = sum(1 for i in order if ring[i] < last)
    n_last = len(order) - before
    return (before + n_last // 2 if n_last >= 2 else before), order, ring


def test_k1_budget_cut_never_leaves_a_ring_started_before_an_earlier_ring_is_complete(room, full):
    B, order, ring = _budget(full)
    assert 1 < B < len(order), (B, len(order))
    t = tp.plan(room, dict(WROOM, max_views=B), PHOTO)
    got = _order(t)
    assert got == order[:B]                        # a suffix of the wave order is cut, nothing in between
    r_end = ring[got[-1]]
    for r in sorted(set(ring[i] for i in got)):
        if r < r_end:                               # every ring before the last kept one is complete
            assert {i for i in got if ring[i] == r} == {i for i in order if ring[i] == r}, r
    rings = [ring[i] for i in got]
    assert all(a <= b for a, b in zip(rings, rings[1:]))
    cut = [v for v in t["views"] if v["skip_reason"] == "budget"]
    assert len(cut) == len(order) - B and all(v["order"] is None for v in cut)
    assert all(ring[v["id"]] >= r_end for v in cut)
    bud = t["wave"]["budget"]
    assert bud["views_kept_before_budget"] == len(order) and bud["views_cut_by_budget"] == len(order) - B
    rep = check_order(t, room)
    assert rep["ok"], rep["problems"]
    cov = [c for _, c in t["curve"]]
    assert len(cov) == B and abs(cov[-1] - t["coverage_total"]) < 1e-3


def test_k1_redundant_view_is_pruned_before_the_budget_counts(room, full):
    B, order, _ = _budget(full)
    t = tp.plan(room, dict(WROOM, max_views=B), PHOTO)
    assert t["n_generated"] == B                    # pruned views took no slot of the budget
    bud = t["wave"]["budget"]
    assert bud["views_grown"] == full["wave"]["budget"]["views_grown"] > bud["views_kept_before_budget"]
    last = max(v["grown_order"] for v in t["views"] if v["order"])
    early = [v for v in t["views"] if v["skip_reason"] == "pruned" and v["grown_order"] < last]
    assert early, "no redundant view inside the kept span was pruned"
    kept_grown = sorted(v["grown_order"] for v in t["views"] if v["order"])
    assert len(kept_grown) == B and kept_grown[-1] - len(early) == B   # the span holds B kept + the pruned ones
