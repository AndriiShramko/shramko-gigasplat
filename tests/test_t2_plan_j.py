"""N1o (docs/wip/walk-plan.md "## N1o"): the exported plan_j of «тест 2» (work/t2/plan_j/<plan>/, not in git; skipped
when absent). The negative control is plan_i itself: made before request 1 was bought, it fails the same checks."""
import json
from pathlib import Path

import numpy as np
import pytest

from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_plan as wp

ROOT = Path(__file__).resolve().parents[1]
PJ = ROOT / "work" / "t2" / "plan_j"
FAILED, BOUGHT_N = "N2-Y90P0", 27
CREDITS_MAX, VIEWS_MAX, FRAMES_MAX = 3250, 310, 512     # lead 22.12: credits for views, the fusion frame cap


def check_plan(d, bought):
    """Raise AssertionError when the plan in ``d`` breaks a rule; ``bought``: {id: camera position}."""
    req = json.loads((d / "requests.json").read_text(encoding="utf-8"))
    fus = json.loads((d / "fusion.json").read_text(encoding="utf-8"))
    tree = json.loads((d / "tree.json").read_text(encoding="utf-8"))
    pos = {v["id"]: np.asarray(v["c2w"], np.float64)[:3, 3] for v in tree["views"] if v.get("c2w")}
    assert req[0]["request"] == 2, "numbering continues at request 2"
    new = [x for q in req for x in q["views"]]
    assert not set(new) & set(bought), "a bought view is bought again"
    P = np.array(list(bought.values()))
    for x in new:
        assert float(np.linalg.norm(P - pos[x], axis=1).min()) >= wp.HIS_MIN_M - 1e-9, (x, "on a bought camera")
    assert FAILED not in fus["frames"] and all(FAILED not in q["context"] for q in req), "the failed view is known"
    assert set(bought) <= set(fus["frames"]) and set(fus.get("bought", [])) == set(bought)
    assert all(len(q["context"]) <= 11 for q in req)
    pr = [p for q in req for p in q.get("probes", [])]
    assert 4 <= len(pr) and req[0]["probes"] and req[min(2, len(req) - 1)]["probes"], "probes in requests 2 and 4"
    for q in req:
        for p, s in (q.get("probe_share") or {}).items():
            assert tr.KNOWN_LO <= s <= tr.KNOWN_HI, (p, s, "probe outside the overlap band")
    assert len(fus["holdout"]) == 3 and set(fus["holdout"]) <= set(pr) and not set(fus["holdout"]) & set(fus["frames"])
    assert len(fus["frames"]) <= FRAMES_MAX and len(new) <= VIEWS_MAX
    assert sum(wb.rate_card_credits(len(q["views"])) for q in req) <= CREDITS_MAX


@pytest.fixture(scope="module")
def bought():
    t = json.loads((ROOT / "work" / "t2" / "plan_i" / "tree.json").read_text(encoding="utf-8"))
    by = {v["id"]: v for v in t["views"]}
    ids = [x for x in t["requests"][0]["views"] if x != FAILED]
    assert len(ids) == BOUGHT_N
    return {x: np.asarray(by[x]["c2w"], np.float64)[:3, 3] for x in ids}


PLANS = sorted(p.name for p in PJ.iterdir() if (p / "requests.json").exists()) if PJ.exists() else []


@pytest.mark.skipif(not PLANS, reason="work/t2/plan_j not built (t2_plan_j.py build)")
@pytest.mark.parametrize("name", PLANS)
def test_plan_j_keeps_the_rules(name, bought):
    check_plan(PJ / name, bought)


@pytest.mark.skipif(not (ROOT / "work" / "t2" / "plan_i" / "requests.json").exists(), reason="plan_i not exported")
def test_plan_i_breaks_them(bought, tmp_path):
    """Negative control: plan_i's requests 2-4 (failed view in request 2's context, no probes) fail check_plan."""
    src = ROOT / "work" / "t2" / "plan_i"
    req = json.loads((src / "requests.json").read_text(encoding="utf-8"))[1:]
    (tmp_path / "requests.json").write_text(json.dumps(req), encoding="utf-8")
    for f in ("fusion.json", "tree.json"):
        (tmp_path / f).write_text((src / f).read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(AssertionError):
        check_plan(tmp_path, bought)
