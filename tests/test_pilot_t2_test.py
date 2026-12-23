"""The paired test (scripts/pilot/t2_test.py): the two contexts by their rules, a body pair that differs in the context only,
one POST per arm with a safe resume, the gates before a send, and the measure on views whose answer is known (the old
failed views themselves must read "failed in both arms"). The mock transport only: nothing leaves the PC."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("t2_test", ROOT / "scripts" / "pilot" / "t2_test.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
pn, p1 = m.pn, m.p1

LANE = m.pn.PILOT
lane = pytest.mark.skipif(not (LANE / "t2_p3" / "p3_o2" / "verdict.json").exists() or not (p1.WEB_T2 / "cameras.json").exists(),
                          reason="the bought requests 1-3 are not on this PC")


OLD = "_before_turn90.json"   # the verdicts the test was designed on, kept next to the ones judged again under the turn limit


@pytest.fixture(scope="module", autouse=True)
def as_designed():
    """The state the test was designed on, whatever was bought or judged since: the first batch of every request only (the
    test belongs to requests 1-3), its kept verdicts and reports, no turn limit on a pair."""
    from gigasplat.qa import gen_checks as g
    read, report = p1.verdict_file, p1.report_dir

    def kept(d):
        for f in ("verdict_v2", "verdict"):
            if (pathlib.Path(d) / (f + OLD)).exists():
                return pathlib.Path(d) / (f + OLD)
        return read(d)

    def kept_report(d):
        return pathlib.Path(d) / "report_v2" if kept(d).name == "verdict_v2" + OLD else report(d)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(p1, "verdict_file", kept)
        mp.setattr(p1, "report_dir", kept_report)
        mp.setattr(pn, "batches", lambda n: [("", pn.out_dir(n))])
        mp.setitem(g.PIX, "verdict_turn", 180.0)
        yield


def boom(d):
    raise AssertionError("a client was made: the paid path went past its refusal")


def pair(judge, ov, verdict="pass", **kw):
    return dict(dict(judge=judge, ov=ov, seen=ov, checked=ov >= 0.2, verdict=verdict, same_request=False,
                     fails=["colour"] if verdict == "fail" else []), **kw)


def fake(views, pos=None):
    acc = sorted({p["judge"] for v in views.values() for p in v["pairs"]} | set(pos or {}))
    return dict(accepted=acc, accepted_pos=[(pos or {}).get(a, [9.0, 9.0, 9.0]) for a in acc], views=views, p0d=[])


# --------------------------------------------------------------------------------------------- the contexts
def test_arm_b_order_limit_and_what_never_enters():
    un = sorted(m.UNCHECKED)[0]
    M = fake({"T1": dict(pos=[0, 0, 0], request="2", old_context=["photo"], pairs=[
        pair("J-low-fail", 0.21, "fail"), pair("J-high", 0.6), pair("J-weak", 0.19), pair("his-006", 0.2), pair(un, 0.9)]),
        "T2": dict(pos=[5, 0, 0], request="2", old_context=["photo"], pairs=[pair("J-mid", 0.4), pair("J-near", 0.5, "fail")])},
        pos={"J-near": [0.3, 0.0, 0.0]})                      # 0.3 m from T1, which it does not even overlap
    ctx, out = m.arm_b(M, ["T1", "T2"], 4)
    assert ctx == ["photo", "his-006", "J-high", "J-low-fail"]      # his frame first, a failing partner before J-mid
    assert {(t, j) for t, j, _, _ in out} == {("T2", "J-mid"), ("T2", "J-near")}
    assert "0.3 m from T1" in next(w for _, j, _, w in out if j == "J-near")
    assert un not in m.checked(M, "T1") and "J-weak" not in ctx
    assert m.arm_b(M, ["T1", "T2"], 11)[0].count("J-near") == 0


def test_arm_a_keeps_the_shared_frames_and_the_old_order():
    un = sorted(m.UNCHECKED)[0]                                # it stood in both old contexts: out all the same
    M = fake({"T1": dict(pos=[0, 0, 0], request="2", old_context=["photo", un, "a", "b", "s"], pairs=[pair("b", 0.3), pair("a", 0.1)]),
              "T2": dict(pos=[5, 0, 0], request="3", old_context=["photo", "s", un, "c", "d"], pairs=[pair("d", 0.4), pair("a", 0.9)])})
    ctx, dropped = m.arm_a(M, ["T1", "T2"], 4)
    assert ctx == ["photo", "s", "b", "d"]                     # a sees 0.9 of T2, but it was never in T2's context
    assert dropped == {"a": 0.1, "c": 0.0}


def test_the_words_of_the_result():
    say = {k: m.decide(*k) for k in ((6, 1), (5, 2), (1, 5), (2, 1), (2, 2), (6, 5), (4, 4), (5, 3), (3, 3), (6, 4))}
    assert say == {(6, 1): "b_better", (5, 2): "b_better", (1, 5): "a_better", (2, 1): "luck", (2, 2): "luck",
                   (6, 5): "not_context", (4, 4): "not_context", (5, 3): "undecided", (3, 3): "undecided", (6, 4): "undecided"}
    assert [m.decide(*k) for k in ((1, 1, 5), (2, 2, 5), (4, 4, 5), (3, 0, 5), (0, 0, 4), (3, 0, 3))] == \
        ["luck", "undecided", "not_context", "b_better", "undecided", "b_better"]     # fewer checked targets: the same shares


def test_compare_counts_by_the_place_of_the_judge():
    p = lambda place, v="pass", weak=False, j=None: dict(judge=j or place, place=place, overlap=0.3, checked=not weak, weak=weak, verdict="pass" if weak else v,  # noqa: E731
                                                 would_be=v, fails=[], badness=1.0)
    r = lambda ps: dict(missing=False, scale_fail=False, fail=any(x["verdict"] == "fail" for x in ps), worst=1.0, normal_verdict="pass",  # noqa: E731
                        failed_against=[dict(judge=x["judge"], place=x["place"], overlap=0.3, fails=[]) for x in ps if x["verdict"] == "fail"],
                        pairs=ps, inside_request=[])
    plan = dict(test="t", targets=[dict(view=v) for v in ("T1", "T2", "T3")])
    res = dict(A={"T1": r([p("B only", "fail"), p("neither")]), "T2": r([p("both")]), "T3": dict(missing=True)},
               B={"T1": r([p("B only"), p("neither", "fail"), p("neither", "fail", weak=True, j="w")]), "T2": r([p("both")]),
                  "T3": r([p("both", "fail")])})
    c = m.compare(plan, res)
    assert c["targets"] == ["T1", "T2"] and c["missing"] == ["T3"] and c["failed"] == dict(A=1, B=1)
    assert c["not_checked"] == []
    assert c["pairs_failed_of_checked"]["neither"] == dict(A=[0, 1], B=[1, 1])
    assert c["pairs_failed_of_checked"]["B only"] == dict(A=[1, 1], B=[0, 1])
    assert c["weak_pairs_failed_of"]["neither"]["B"] == [1, 1]
    assert c["fails_only_outside_own_context"] == dict(A=["T1"], B=["T1"])


def test_a_view_nobody_could_check_is_no_pass():
    """Both arms are judged by the same frames; a target without one is left out, it does not become "luck"."""
    row = lambda *ps: dict(missing=False, scale_fail=False, fail=any(v == "fail" for _, v in ps), worst=0.0, normal_verdict="pass",  # noqa: E731
                           failed_against=[dict(judge=j, place="both", overlap=0.3, fails=["colour"]) for j, v in ps if v == "fail"],
                           pairs=[dict(judge=j, place="both", overlap=0.3, checked=True, weak=False, verdict=v, would_be=v) for j, v in ps],
                           inside_request=[])
    T = [f"T{i}" for i in range(6)]
    plan = dict(test="t", targets=[dict(view=t) for t in T])
    c = m.compare(plan, {a: {t: row() for t in T} for a in m.ARMS})
    assert c["targets"] == [] and c["not_checked"] == T and c["says"] == "undecided"
    c = m.compare(plan, dict(A={t: row(("j", "pass"), ("k", "fail")) for t in T}, B={t: row(("j", "pass")) for t in T}))
    assert c["failed"] == dict(A=0, B=0)                       # k could not be checked in B, so it does not count in A
    assert c["per_target"]["T0"]["A"]["fail_against_any"] and c["judges_in_both_arms"]["T0"] == ["j"]


# --------------------------------------------------------------------------------------------- on the bought requests
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("t2test") / "test"
    cache, kept = d.parent / "pairs.json", LANE / m.NAME / "pairs.json"
    if kept.exists():                                      # a copy: a measure that does not fit is made again, never over it
        shutil.copyfile(kept, cache)
    m.stage_build(d, cache, sim=2000)
    return d


@lane
def test_the_pair_differs_in_the_context_only(built):
    plan = m.jload(built / "plan.json")
    A, B = (m.jload(built / a / "request.json") for a in m.ARMS)
    assert {k for k in A if A[k] != B[k]} == {"contextFrames"} and m.pair_problems(dict(A=A, B=B)) == []
    assert (plan["quote_per_arm"]["normal"], plan["quote"]) == (100, dict(normal=200, cap=250))
    olds = {t: m.jload(LANE / f / "request.json") for t, f in (("2", "t2_p2/p2"), ("3 operation 2", "t2_p3/p3_o2"))}
    seeds = {o["modelParameters"]["seed"] for o in olds.values()} | {52}
    assert A["modelParameters"]["seed"] == plan["seed"] and plan["seed"] not in seeds and A["prompt"] == olds["2"]["prompt"]
    for t, cam in zip(plan["targets"], A["targetCameras"]):    # the very cameras that failed
        assert cam in olds[t["old"].split(" / ")[0]]["targetCameras"]
    sent = [c for o in olds.values() for c in o["contextFrames"]]
    assert all(c in sent for c in A["contextFrames"])          # arm A: nothing the old contexts did not hold
    assert len(A["contextFrames"]) == len(B["contextFrames"]) == m.CTX


@lane
def test_the_contexts_follow_the_rules_of_the_brief(built):
    plan = m.jload(built / "plan.json")
    M = m.jload(LANE / m.NAME / "pairs.json") if (LANE / m.NAME / "pairs.json").exists() else m.measure()
    T, (A, B) = [t["view"] for t in plan["targets"]], (plan["contexts"][a] for a in m.ARMS)
    assert not set(A + B) & m.UNCHECKED and plan["a_unchecked"]["kept_in_a"] == []       # in no arm (P5-R)
    assert "N11-Y90P-45" in plan["a_unchecked"]["in_the_old_contexts"]
    assert B[0] == A[0] == "photo" and not set(A + B) & set(m.too_close(M, T))
    out = {(x["target"], x["judge"]) for x in plan["b_left_out"]}
    assert out == {(t, j) for t in T for j in m.checked(M, t)} - {(t, j) for t in T for j in B}
    assert out == {("N7-Y0P-45", "N3-Y135P-45"), ("K45-Y270P-45", "N7-Y135P-45")}
    assert [t for t in T if not any(j in B for j in m.failing(M, t))] == []      # every target gets a frame it failed against
    assert all(j not in A for t in T for j in m.failing(M, t))                   # and none of them stands in A
    cams = m.jload(built / "cameras.json")["cameras"]
    assert len(cams) == 2 * (len(T) + m.CTX) and len({c["id"] for c in cams}) == len(cams)
    tree = {v["id"]: v for v in m.jload(pathlib.Path(pn.bought_requests(3)[1]["plan"]["plan"]) / "tree.json")["views"]}
    for c in cams:                                             # the pose is the planner's own camera
        if c["role"] == "target" and c["view"] in tree:
            assert abs(__import__("numpy").array(c["pose"])[:3] - __import__("numpy").array(tree[c["view"]]["c2w"])[:3]).max() < 1e-4
    text = (built / "table.md").read_text(encoding="utf-8")
    assert all(t in text for t in T) and "None" not in text


@lane
def test_one_post_per_arm_and_a_safe_resume(built, tmp_path, capsys):
    from gigasplat.api.mock import MockAtlas

    mock = MockAtlas(splats=p1.t2_splats(32))
    d = m.copy_test(built, tmp_path / "run")
    m.rehearse_paid(d, mock, 250)
    assert "PASSED" in capsys.readouterr().out
    assert mock.posts_by_task[m.TASK] == 3                     # 2 for the run, 1 for arm B of the run cut after A
    lines = [json.loads(x) for a in m.ARMS for x in (d / a / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {x["step"] for x in lines} == {"t2/test1/A", "t2/test1/B"} and {x["credits_est"] for x in lines} == {125.0}


@lane
def test_nothing_goes_out_without_the_flag_over_the_cap_or_changed(built, tmp_path, capsys):
    assert m.stage_send(built, False, 250, boom) == "held"
    assert "t2_test.py send --paid-send --budget 250" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="refused before any upload"):
        m.stage_send(built, True, 249, boom)
    d = m.copy_test(built, tmp_path / "moved")
    body = m.jload(d / "B" / "request.json")
    body["modelParameters"]["seed"] += 1
    m.jdump(d / "B" / "request.json", body)
    with pytest.raises(SystemExit, match="changed since the build"):
        m.stage_send(d, True, 250, boom)
    plan = m.jload(d / "plan.json")
    plan["body_sha1"]["B"] = pn.file_sha(d / "B" / "request.json")
    m.jdump(d / "plan.json", plan)
    with pytest.raises(SystemExit, match="not a fair pair.*modelParameters"):
        m.stage_send(d, True, 250, boom)
    d = m.copy_test(built, tmp_path / "verdict")
    plan = m.jload(d / "plan.json")
    plan["verdicts"]["2"] = "0" * 12
    m.jdump(d / "plan.json", plan)
    with pytest.raises(SystemExit, match="verdict of request 2 changed"):
        m.stage_send(d, True, 250, boom)


@lane
def test_the_old_failed_views_read_as_failed(built, tmp_path):
    """The known answer: the very views that failed, given to the measure as both arms, fail in both (6 and 6)."""
    d = m.copy_test(built, tmp_path / "old")
    plan = m.jload(d / "plan.json")
    real, frames = d / "A" / "real", []
    real.mkdir()
    for t in plan["targets"]:
        src = LANE / dict([("2", "t2_p2/p2"), ("3 operation 2", "t2_p3/p3_o2")])[t["old"].split(" / ")[0]] / "real"
        rec = next(f for f in m.jload(src / "frames.json")["frames"] if f["view"] == t["view"])
        new = dict(rec, name=t["name"])
        for k in ("image", "depth", "confidence"):
            new[k] = rec[k].replace(rec["name"], t["name"])
            shutil.copyfile(src / rec[k], real / new[k])
        frames.append(new)
    m.jdump(real / "frames.json", dict(op_id="old", frames=frames))
    a = m.judge_arm(d / "A", plan)
    c = m.compare(plan, dict(A=a, B=a))
    assert c["failed"] == dict(A=6, B=6) and c["says"] == "not_context"
    for t in plan["targets"]:                                  # against the frames the plan names
        want = {j["judge"] for j in plan["judges"][t["view"]] if j["old_verdict"] == "fail"}
        assert {p["judge"] for p in a[t["view"]]["failed_against"]} == want


@lane
def test_power_is_repeatable_and_honest(built):
    pw = m.jload(built / "plan.json")["power"]
    assert pw["p0d_inside"] == [7, 100] and pw["p0d_outside"] == [16, 63]
    s = pw["scenarios"]
    assert max(s["none_luck"]["net_ge_3"], s["none_view"]["net_ge_3"]) < 0.08
    assert s["luck"]["net_ge_3"] < 0.3 and s["view"]["net_ge_3"] < 0.3 and s["cause"]["net_ge_3"] > 0.8
