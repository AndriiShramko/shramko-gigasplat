"""S16d H9 (views per node) and H10 (retraction) of the wave planner (docs/wip/growth-tree-s16.md, stage 6).
Imports of the new API sit inside the tests so each fails on its own against the stage-5 code (negative control)."""
import numpy as np
import pytest
from test_tree_plan_s16 import PHOTO, make_grid, room_points
from test_tree_wave_s16d import WROOM

from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import check_order


@pytest.fixture(scope="module")
def room():
    return make_grid(room_points())


def _view(cells):
    c = np.asarray(cells, np.int64)
    return (c, np.ones(len(c))), c


def test_h10_fully_redundant_view_is_pruned():
    from gigasplat.plan.tree_wave import prune_order
    (ha, ca), (hb, cb) = _view(range(10)), _view(range(10))
    kept, _, _ = prune_order([ha, hb], [ca, cb], [10, 10], min_cells=5, min_overlap=0.4)
    assert kept.tolist() == [True, False]


def test_h10_view_carrying_overlap_for_a_later_view_is_kept():
    """B adds no unique cell (A and C cover it all), but C's overlap (cells 10-14) comes only from B: B stays. When C's
    overlap is already below min_overlap it is not protected and B goes."""
    from gigasplat.plan.tree_wave import prune_order
    A, B, C = _view(range(10)), _view(range(5, 15)), _view(range(10, 20))
    hits, covs = [A[0], B[0], C[0]], [A[1], B[1], C[1]]
    kept, ov0, ov1 = prune_order(hits, covs, [10, 10, 10], min_cells=5, min_overlap=0.4)
    assert kept.tolist() == [True, True, True] and abs(ov0[2] - 0.5) < 1e-9
    kept, _, _ = prune_order(hits, covs, [10, 10, 10], min_cells=5, min_overlap=0.6)
    assert kept.tolist() == [True, False, True]


def test_h10_plan_prunes_renumbers_and_keeps_order(room):
    t = tp.plan(room, WROOM, PHOTO)
    pr = t["wave"]["prune"]
    assert pr and pr["views_after"] < pr["views_before"], pr
    gen = sorted(v["order"] for v in t["views"] if v["order"])
    assert gen == list(range(1, len(gen) + 1)) and len(gen) == pr["views_after"] == t["n_generated"]
    pruned = [v for v in t["views"] if v["skip_reason"] == "pruned"]
    assert len(pruned) == pr["views_before"] - pr["views_after"] and all(v["order"] is None for v in pruned)
    assert check_order(t, room)["ok"] and not pr["nodes_lost_seer"]
    cov = [c for _, c in t["curve"]]
    assert len(cov) == len(gen) and all(b >= a for a, b in zip(cov, cov[1:])) and abs(cov[-1] - t["coverage_total"]) < 1e-3
    ids = {n["id"] for n in t["nodes"]}
    assert all(v["node"] in ids for v in t["views"] if v["order"])


def test_h9_views_per_node_min_and_max(room):
    for mn, mx in ((1, 2), (3, 4)):
        t = tp.plan(room, dict(WROOM, node_views_min=mn, node_views_max=mx, prune=False), PHOTO)
        n = {}
        for v in t["views"]:
            if v["order"]:
                n[v["node"]] = n.get(v["node"], 0) + 1
        relay = set(t["wave"]["relays"])
        last = max(t["views"], key=lambda v: v["order"] or 0)["node"]       # a budget cut may end a node early
        ring = [k for k in n if k != "N0" and k not in relay]
        assert ring, n
        assert all(n[k] <= mx for k in ring), (mn, mx, n)
        assert all(n[k] >= mn for k in ring if k != last), (mn, mx, n)
        if mx == 2:
            assert any(v["skip_reason"] == "node max views" for v in t["views"]), "the max never bound"
