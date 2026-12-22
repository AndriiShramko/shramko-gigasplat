"""N1m (docs/wip/walk-plan.md "## N1m"): the view budget, trimmed by least objective loss, not by the cap."""
import numpy as np
import pytest
from test_walk_n1e import LINE, _frames
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_n1k import _views
from test_walk_n1l import CAP_L, _plan

CUT = 6                                                # views over the budget in the synthetic plan


def _new(t):
    return [v for v in t["views"] if v.get("order") and not v.get("photo") and v["order"] != 1]


@pytest.fixture(scope="module")
def full(holed):  # noqa: F811
    return _plan(holed, walk_end_sphere=True)[1]


@pytest.fixture(scope="module")
def budget(full):
    return len(_new(full)) - CUT


@pytest.fixture(scope="module")
def trimmed(holed, budget):  # noqa: F811
    return _plan(holed, walk_end_sphere=True, walk_view_budget=budget)[1]


@pytest.fixture(scope="module")
def capped(holed, budget):  # noqa: F811
    assert budget + 1 < CAP_L
    return _plan(holed, walk_end_sphere=True, max_views=budget + 1)[1]   # the cap counts the photo


def test_budget_trim_holds_the_budget_and_w9_at_both_ends(full, trimmed, budget):
    line = [np.array(LINE)]
    n = len(_new(trimmed))
    assert n <= budget < len(_new(full)), (n, budget)
    gone = [v for v in trimmed["views"] if v.get("skip_reason") == "budget_trim"]
    rep = trimmed["viewer"]["walk"]["budget_trim"]
    assert len(gone) == rep["removed"] >= 1 and not rep["blocked"], rep
    assert all(v.get("order") is None for v in gone)
    orders = sorted(v["order"] for v in trimmed["views"] if v.get("order"))
    assert orders == list(range(1, len(orders) + 1))
    wf = wp_w9(line, full)
    wt = wp_w9(line, trimmed)
    assert wt[0] >= min(0.9, wf[0]) - 1e-9, (wf[0], wt[0])
    assert wt[-1] >= min(0.9, wf[-1] - 0.03) - 1e-9, (wf[-1], wt[-1])
    assert abs(rep["objective_full_recompute"] - rep["objective_plan"][1]) < 1e-6, rep
    E = [v for v in trimmed["views"] if v.get("order") and str(v["dir"]).startswith("E")]
    if E:                                              # the end sphere still closes the walk in the last request
        assert {f"{v['node']}-{v['dir']}" for v in E} <= set(trimmed["requests"][-1]["views"])
    for q in trimmed["requests"][1:]:
        assert q["context"], q


def test_budget_trim_keeps_more_than_the_cap_cut(trimmed, capped, budget):
    assert len(_new(capped)) <= budget
    ct, cc = trimmed["viewer"]["coverage_plan"], capped["viewer"]["coverage_plan"]
    assert ct >= cc, (ct, cc)
    line = [np.array(LINE)]
    assert wp_w9(line, trimmed)[-1] >= wp_w9(line, capped)[-1], "the cap cuts the path end first"


def wp_w9(line, tree):
    from gigasplat.plan import walk_plan as wp
    return wp.w9_cover(line, _views(tree), _frames())["shares"]
