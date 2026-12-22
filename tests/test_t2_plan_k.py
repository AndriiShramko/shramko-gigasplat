"""N1p (docs/wip/walk-plan.md "## N1p"): the exported plan_k of «тест 2» (work/t2/plan_k/, not in git; skipped when
absent). Negative control inside: plan_j's request 3 (made before request 2 was checked) breaks the same rules."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_context as wc
from gigasplat.plan import walk_plan as wp

ROOT = Path(__file__).resolve().parents[1]
T2 = ROOT / "work" / "t2"
PK, PJ = T2 / "plan_k", T2 / "plan_j" / "P_full"
PILOT = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot")
REQS = ((PILOT / "t2_p1" / "p1", T2 / "plan_i" / "tree.json"), (PILOT / "t2_p2" / "p2", PJ / "tree.json"))
pytestmark = pytest.mark.skipif(not (PK / "requests.json").exists() or not all(d.exists() and t.exists() for d, t in REQS),
                                reason="plan_k or the bought requests are not here")
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bought():
    """-> ({accepted id: c2w}, {failed or holdout id: c2w}) straight from the verdict files and the source trees."""
    acc, ref = {}, {}
    for d, tree in REQS:
        by = {v["id"]: np.asarray(v["c2w"], np.float64) for v in load(tree)["views"] if v.get("c2w")}
        for v in load(d / "verdict.json")["views"]:
            ok = v["verdict"] != "fail" and v["use_for_context"] and v["use_for_fusion"]
            (acc if ok else ref)[v["view"]] = by[v["view"]]
    return acc, ref


def check_context(req, acc, first=3):
    """No failed, unbought or holdout view in a context. The next request: accepted frames only. A later one may name
    views of earlier requests of this plan (bought by then), all listed in ``context_unbought``, no holdout."""
    ok = {"photo"} | {f"his-{i:03d}" for i in range(1, 11)} | set(acc)
    earlier, hold = set(), set()
    for q in req:
        ops = q.get("operations") or [q]
        assert sorted(x for o in ops for x in o["views"]) == sorted(q["views"])
        for o in ops:
            unb = [x for x in o["context"] if x not in ok]
            assert len(o["context"]) <= wc.CTX_MAX and len(set(o["context"])) == len(o["context"])
            if q["request"] == first:
                assert not unb, ("not accepted", unb)
            assert set(unb) <= earlier - hold and set(unb) <= set(q.get("context_unbought", [])), unb
        earlier |= set(q["views"])
        hold |= set(q["holdout"])


def check_poses(req, tree, acc, ref):
    pos = {v["id"]: np.asarray(v["c2w"], np.float64) for v in tree["views"] if v.get("c2w")}
    A = np.array([m[:3, 3] for m in acc.values()])
    for x in (x for q in req for x in q["views"]):
        assert x not in acc and x not in ref, (x, "the id of a bought view")
        m = pos[x]
        assert float(np.linalg.norm(A - m[:3, 3], axis=1).min()) >= wp.HIS_MIN_M - 1e-9, (x, "on a bought camera")
        for r, b in ref.items():
            assert not (np.linalg.norm(m[:3, 3] - b[:3, 3]) < wp.HIS_MIN_M and
                        float(m[:3, 2] @ b[:3, 2]) >= math.cos(math.radians(22.5))), (x, "repeats", r)


def test_contexts_hold_only_what_is_accepted(bought):
    check_context(load(PK / "requests.json"), bought[0])


def test_no_bought_or_failed_pose_is_planned(bought):
    check_poses(load(PK / "requests.json"), load(PK / "tree.json"), *bought)


def test_plan_j_breaks_them(bought):
    rest = [q for q in load(PJ / "requests.json") if q["request"] > 2]
    with pytest.raises(AssertionError, match="N17-Y180P30"):
        check_context(rest, bought[0])


def test_every_target_of_every_operation_has_its_best_frame():
    for q in load(PK / "requests.json"):
        for o in q["operations"]:
            assert o["rule_misses"] == [] and set(o["best"]) == set(o["views"])
            assert o["top2_in_context"] == o["targets"] == len(o["views"])
            for x, (_, best, got) in o["best"].items():
                assert got >= best - wc.COVER_TOL - 2e-3, (q["request"], x)
    assert load(PK / "rows.json")["plan_j_request_3"]["rule_misses"], "the same check finds misses in plan_j's request 3"


@pytest.fixture(scope="module")
def next_table(bought):
    """The next request's overlaps computed again from the files, without the builder."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts" / "proto"))
    import t2_plan_k as pk
    import t2_run
    c = object.__new__(pk.Ctx)
    c.grid, c.his, _, c.fr = t2_run.load()
    c.acc, c.ref, c.rep = t2_run.load_bought_n(c.grid, c.his)
    real, _ = pk.load_frames(c)
    return c, real


def test_the_rule_holds_when_computed_again(next_table):
    c, real = next_table
    V = {v["id"]: v for v in load(PK / "tree.json")["views"] if v.get("c2w")}
    ids = [f.id for f in real]
    q = load(PK / "requests.json")[0]
    for o in q["operations"]:
        T = [wc.splat_frame(wc.predicted_frame(c.grid, c.grid.known_occ, x, V[x]["c2w"], V[x]["fov_h_deg"]), real)
             for x in o["views"]]
        OV, _ = wc.cover_table(T, real)
        ctx = [ids.index(x) for x in o["context"]]
        assert wc.rule_misses(range(len(T)), ctx, OV) == []
        # the negative: without the frame that is best for the most targets the rule breaks
        j = max(ctx[1:], key=lambda j: int((OV.argmax(1) == j).sum()))
        assert wc.rule_misses(range(len(T)), [k for k in ctx if k != j], OV)


def test_probes_holdout_and_fusion(bought):
    req, fus = load(PK / "requests.json"), load(PK / "fusion.json")
    acc, ref = bought
    b2 = {v["view"] for v in load(REQS[1][0] / "verdict.json")["views"]} & set(acc)
    assert req[0]["request"] == 3 and 2 <= len(req[0]["probes"]) <= 4
    for x in req[0]["probes"]:
        frame, ov = req[0]["probe_seam_overlap"][x]
        assert frame in b2 and ov >= 0.2, (x, "no request 2 frame to measure the seam with")
    assert len(fus["holdout"]) == 3 and "N13-Y90P30" in fus["holdout"]
    assert not set(fus["frames"]) & (set(ref) | set(fus["holdout"]))
    assert set(acc) <= set(fus["frames"]) and len(fus["frames"]) <= 512


def test_credits_are_per_operation():
    req = load(PK / "requests.json")
    for q in req:
        assert all(o["credits"] == 50 + 10 * (len(o["views"]) - 1) for o in q["operations"])
        assert q["credits"] == sum(o["credits"] for o in q["operations"])
    assert load(PK / "rows.json")["rows"]["plan_k"]["credits"] == sum(q["credits"] for q in req)
    assert wb.rate_card_credits(20) + wb.rate_card_credits(11) == wb.rate_card_credits(31) + 40
