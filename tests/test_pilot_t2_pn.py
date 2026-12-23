"""Runner of requests 2-4 of the paid pilot (scripts/pilot/t2_pn.py) on a fake lane in tmp (a bought request 1 whose
two views are copies of his frame 001: one passed, one failed): context ids mapped to the bought files, a failed /
unbought / unchecked / holdout context view refused at build, probes and holdout carried into plan.json, the rate-card
quote, the send held without --paid-send, one POST with an idempotent resume, a cap that refuses (mock). Nothing leaves
the PC."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("t2_pn", ROOT / "scripts" / "pilot" / "t2_pn.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
p1 = m.p1

inputs = pytest.mark.skipif(not ((p1.PLAN_I / "requests.json").exists() and (p1.WEB_T2 / "cameras.json").exists()),
                            reason="plan_i or web_t2 not on this PC")
BOUGHT = [("17_N3-Y0P0", "N3-Y0P0", True), ("18_N2-Y90P0", "N2-Y90P0", False)]


def boom(d):
    raise AssertionError("a client was made: the paid path went past its refusal")


def jline(rid, key, state, op, est, task="atlasGenerate"):
    return json.dumps({"ts": "2026-12-22T00:00:00Z", "request_id": rid, "idem_key": key, "state": state, "op_id": op,
                       "credits_est": est, "backend": "atlas", "profile": m.PROFILE, "scene": "t2", "task": task})


@pytest.fixture
def lane(tmp_path, monkeypatch):
    pilot = tmp_path / "pilot"
    d1 = pilot / "t2_p1" / "p1"
    real = d1 / "real"
    real.mkdir(parents=True)
    his = p1.his_record(1)
    frames = []
    for name, view, _ in BOUGHT:
        for src, suf in ((his["image"], ".jpg"), (his["depth"], "-depth.exr"), (his["confidence"], "-confidence.png")):
            shutil.copyfile(src, real / f"{name}{suf}")
        cam = json.loads(json.dumps(his["camera"]))
        cam["intrinsics"]["skew"] = None                       # a None field of the returned camera is dropped
        frames.append(dict(name=name, view=view, camera=cam, image=f"{name}.jpg", depth=f"{name}-depth.exr",
                           confidence=f"{name}-confidence.png"))
    m.jdump(real / "frames.json", dict(op_id="op_1", frames=frames))
    m.jdump(d1 / "plan.json", dict(request=1, request_id="t2-p1-request1", seed=52,
                                   views=[dict(name=n, view=v) for n, v, _ in BOUGHT]))
    m.jdump(d1 / "request.json", {"targetCameras": [{}] * 28, "returnDepth": True})
    (d1 / "journal.jsonl").write_text(jline("t2-p1-request1", "k1", "succeeded", "op_1", 1400.0) + "\n",
                                      encoding="utf-8")
    m.jdump(d1 / "verdict.json", dict(views=[dict(name=n, view=v, verdict="pass" if ok else "fail", use_for_context=ok,
                                                  use_for_fusion=ok, reasons=[] if ok else ["doubled fail"])
                                             for n, v, ok in BOUGHT], passing=[n for n, _, ok in BOUGHT if ok]))
    dd = pilot / "t2_p1" / "draft"
    dd.mkdir()
    m.jdump(dd / "request.json", {"posedFrames": [], "refine": False})
    (dd / "journal.jsonl").write_text(jline("t2-p1-draft", "k2", "succeeded", "op_2", 500.0, "posedImages2Splats")
                                      + "\n", encoding="utf-8")
    plan = tmp_path / "plan"
    plan.mkdir()
    shutil.copyfile(p1.PLAN_I / "tree.json", plan / "tree.json")
    monkeypatch.setattr(m, "PILOT", pilot)
    return pilot, plan


def write_plan(plan, context, views=3, **extra):
    r2 = [r for r in p1.jload(p1.PLAN_I / "requests.json") if r["request"] == 2][0]
    req = dict(r2, views=r2["views"][:views], context=context, **extra)
    m.jdump(plan / "requests.json", [req])
    return req["views"]


@inputs
def test_context_maps_to_bought_files(lane):
    pilot, plan = lane
    write_plan(plan, ["photo", "his-003", "N3-Y0P0"])
    d = m.stage_build(plan, 2)
    body, pl = m.jload(d / "request.json"), m.jload(d / "plan.json")
    assert d == pilot / "t2_p2" / "p2" and p1.check_p1_body(body, 3) == []
    ctx = body["contextFrames"]
    assert ctx[0]["imageAsset"]["assetId"] == p1.LOCAL + pathlib.Path(p1.his_record(0)["image"]).resolve().as_posix()
    assert ctx[1]["imageAsset"]["assetId"] == p1.LOCAL + pathlib.Path(p1.his_record(3)["image"]).resolve().as_posix()
    view = pilot.resolve() / "t2_p1" / "p1" / "real"
    assert ctx[2]["imageAsset"]["assetId"] == p1.LOCAL + (view / "17_N3-Y0P0.jpg").as_posix()
    assert ctx[2]["depth"]["depthAsset"]["assetId"].endswith("17_N3-Y0P0-depth.exr")
    assert "skew" not in ctx[2]["camera"]["intrinsics"] and ctx[2]["camera"]["extrinsics"]["coordinateSystem"] == "rub"
    assert [(c["id"], c["request"]) for c in pl["context_map"]] == [("photo", 0), ("his-003", 0), ("N3-Y0P0", 1)]
    assert pl["seed"] == 53 and body["modelParameters"]["seed"] == 53
    assert (pl["quote"]["normal"], pl["quote"]["worst"], pl["quote"]["cap"]) == (70, 87.5, 87.5)
    assert m.stage_build(plan, 2) == d and m.jload(d / "plan.json")["seed"] == 53      # a rebuild keeps its seed


@inputs
def test_failed_view_refused_at_build(lane):
    pilot, plan = lane
    write_plan(plan, ["photo", "N3-Y0P0", "N2-Y90P0"])
    with pytest.raises(SystemExit, match="N2-Y90P0: failed its check in request 1 \\(verdict fail: doubled fail\\)"):
        m.stage_build(plan, 2)
    assert not (pilot / "t2_p2").exists()


@inputs
def test_unbought_unchecked_and_holdout_refused(lane):
    pilot, plan = lane
    write_plan(plan, ["photo", "N27-Y90P0", "N2-Y90P0", "his-099"])
    with pytest.raises(SystemExit) as e:
        m.stage_build(plan, 2)
    msg = str(e.value)
    assert "N27-Y90P0: not bought (no earlier request 1..1" in msg and "N2-Y90P0: failed" in msg and "his-099" in msg
    d1 = pilot / "t2_p1" / "p1"
    v = m.jload(d1 / "verdict.json")
    v["views"][0]["holdout"] = True
    m.jdump(d1 / "verdict.json", v)
    write_plan(plan, ["photo", "N3-Y0P0"])
    with pytest.raises(SystemExit, match="N3-Y0P0: a holdout view of request 1"):
        m.stage_build(plan, 2)
    (d1 / "verdict.json").unlink()
    with pytest.raises(SystemExit, match="N3-Y0P0: bought in request 1 but not checked yet"):
        m.stage_build(plan, 2)
    (d1 / "journal.jsonl").write_text(jline("t2-p1-request1", "k1", "failed", None, 1400.0) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="N3-Y0P0: not bought yet"):
        m.stage_build(plan, 2)
    assert not (pilot / "t2_p2").exists()


@inputs
def test_probe_and_holdout_flags_carried(lane):
    pilot, plan = lane
    views = write_plan(plan, ["photo"])
    views = write_plan(plan, ["photo"], probes=[views[1]], holdout=[{"id": views[2]}])
    pl = m.jload(m.stage_build(plan, 2) / "plan.json")
    assert [(v["view"], v["probe"], v["holdout"]) for v in pl["views"]] == [
        (views[0], False, False), (views[1], True, False), (views[2], False, True)]
    assert pl["probes"] == [f"02_{views[1]}"] and pl["holdout"] == [f"03_{views[2]}"]
    write_plan(plan, ["photo"], probes=["N27-Y90P0"])
    with pytest.raises(SystemExit, match="probes \\['N27-Y90P0'\\] are not among its views"):
        m.stage_build(plan, 2)


def test_quote_by_the_rate_card():
    card = m.rate_card()
    assert card["date"] == "2026-12-22" and "worldlabs" in card["source"]
    assert (m.quote(1)["normal"], m.quote(1)["worst"]) == (50, 62.5)
    assert (m.quote(28)["normal"], m.quote(28)["worst"], m.quote(28)["cap"]) == (320, 400, 400)
    assert (m.quote(1, False)["normal"], m.quote(28, False)["normal"]) == (40, 256)
    assert m.quote(28)["estimate"] == m.quote(28)["worst"]


@inputs
def test_lane_cost_sums_succeeded_operations(lane):
    pilot, _ = lane
    assert m.lane_cost() == (820, 1900)                                         # 50 + 27 x 10 + draft 500
    (pilot / "t2_p1" / "draft" / "journal.jsonl").write_text(
        jline("t2-p1-draft", "k2", "failed", None, 500.0, "posedImages2Splats") + "\n", encoding="utf-8")
    assert m.lane_cost()[0] == 320
    (pilot / "t2_draft9" / "rehearse").mkdir(parents=True)                      # a draft folder directly under work/pilot counts too
    (pilot / "t2_draft9" / "request.json").write_text('{"refine": false}', encoding="utf-8")
    line = jline("t2-scene-t2_draft9", "k3", "succeeded", None, 500.0, "posedImages2Splats") + "\n"
    for f in ("journal.jsonl", "rehearse/w/journal.jsonl"):                      # its rehearsal does not
        (pilot / "t2_draft9" / f).parent.mkdir(exist_ok=True)
        (pilot / "t2_draft9" / f).write_text(line, encoding="utf-8")
    assert m.lane_cost()[0] == 820


@inputs
def test_send_held_without_the_flag(lane, monkeypatch, capsys):
    pilot, plan = lane
    write_plan(plan, ["photo", "N3-Y0P0"])
    d = m.stage_build(plan, 2)
    assert m.paid_stage(d, False, 87.5, boom) == "held"
    monkeypatch.setattr(m, "real_client", boom)
    m.main(["send", "--request", "2"])
    out = capsys.readouterr().out
    assert out.count("held: this is the paid step") == 2 and "send --request 2 --paid-send --budget 87.5" in out
    assert not (d / "journal.jsonl").exists()


@inputs
def test_one_post_resume_and_cap_on_the_mock(lane):
    from gigasplat.api.mock import MockAtlas

    pilot, plan = lane
    write_plan(plan, ["photo", "N3-Y0P0"], views=2)
    d = m.stage_build(plan, 2)
    mock = MockAtlas(splats=p1.t2_splats(64))
    mk = p1.mock_factory(mock)
    assert m.paid_stage(d, True, 75, mk) == "sent"
    assert m.paid_stage(d, True, 75, mk) == "already-sent"
    with mk(d) as c:
        m.run_paid(c, d, 75)
    assert mock.posts_by_task["atlasGenerate"] == 1
    assert len(m.jload(d / "real" / "frames.json")["frames"]) == 2
    assert p1.spent(d / "journal.jsonl") == 75 and m.lane_cost() == (880, 1975)   # + 50 + 10
    with pytest.raises(SystemExit, match="not rebuilding a sent request"):
        m.stage_build(plan, 2)
    cap = pilot / "t2_p2" / "cap"
    p1.copy_request(d, cap)
    with pytest.raises(SystemExit, match="refused before any upload or POST"):
        m.paid_stage(cap, True, 74, mk)
    assert mock.posts_by_task["atlasGenerate"] == 1 and not (cap / "journal.jsonl").exists()


# ---------------------------------------------------------------------------------------------- P3-R: operations
@pytest.fixture
def ops_lane(lane):
    """The lane with a request 2 of 5 + 21 + 5 views, one operation each (the big one is the second, as in plan_k)."""
    pilot, plan = lane
    rows = p1.jload(p1.PLAN_I / "requests.json")
    ids = list(dict.fromkeys(x for r in rows if r["request"] >= 2 for x in r["views"]))[:31]
    return pilot, plan, lambda sizes=(5, 21, 5), **kw: write_ops(plan, ids, sizes, **kw)


def write_ops(plan, ids, sizes, **extra):
    parts, i = [], 0
    for s in sizes:
        parts.append(ids[i:i + s])
        i += s
    r2 = [r for r in p1.jload(p1.PLAN_I / "requests.json") if r["request"] == 2][0]
    ctx = [["photo", "his-002"], ["photo", "his-003", "N3-Y0P0"], ["photo", "his-004"]]
    m.jdump(plan / "requests.json", [dict(r2, views=[x for p in parts for x in p], context=["photo"], **extra, operations=[
        dict(views=p, context=c) for p, c in zip(parts, ctx)])])
    return parts


def finish(d, use=(), failed=(), holdout=()):
    """Operation folder ``d`` (built) bought and checked: the views ``use`` have files (his frame 001), all passed but
    the ``failed`` and ``holdout`` ones."""
    pl, his, frames = m.jload(d / "plan.json"), p1.his_record(1), []
    (d / "real").mkdir(exist_ok=True)
    for t in pl["views"]:
        if t["view"] in use:
            for src, suf in ((his["image"], ".jpg"), (his["depth"], "-depth.exr"), (his["confidence"], "-confidence.png")):
                shutil.copyfile(src, d / "real" / f"{t['name']}{suf}")
            frames.append(dict(name=t["name"], view=t["view"], camera=his["camera"], image=f"{t['name']}.jpg",
                               depth=f"{t['name']}-depth.exr", confidence=f"{t['name']}-confidence.png"))
    m.jdump(d / "real" / "frames.json", dict(op_id="op_7", frames=frames))
    (d / "journal.jsonl").write_text(jline(pl["request_id"], pl["request_id"], "succeeded", "op_7", pl["quote"]["cap"])
                                     + "\n", encoding="utf-8")
    verdict(d, failed, holdout)


def verdict(d, failed=(), holdout=()):
    use = lambda x: x not in failed and x not in holdout
    vs = [dict(name=t["name"], view=t["view"], verdict="fail" if t["view"] in failed else "pass", use_for_context=use(t["view"]),
               use_for_fusion=use(t["view"]), holdout=t["view"] in holdout, reasons=["doubled fail"] if t["view"] in failed else [])
          for t in m.jload(d / "plan.json")["views"]]
    m.jdump(d / "verdict.json", dict(views=vs, passing=[v["name"] for v in vs if v["use_for_fusion"]]))


def context_file(path, plan, pilot, ops, contexts, done, n=2):
    """What walk-plan's t2_ops_context.py writes: the verdict hashes it was made from, the new context per operation."""
    q = m.jload(plan / "requests.json")[0]
    units = [(1, None, pilot / "t2_p1" / "p1")] + [(n, k, ops / f"p{n}_o{k}") for k in done]
    m.jdump(path, dict(plan=str(plan), plan_sha1=m.file_sha(plan / "requests.json"), request=n, after=list(done),
                       bought=[dict(request=r, operation=k, verdict_sha1=m.file_sha(d / "verdict.json")) for r, k, d in units],
                       operations=[dict(operation=k, views=q["operations"][k - 1]["views"], context=c, misses=[],
                                        added=[x for x in c if x not in q["operations"][k - 1]["context"]], removed=[])
                                   for k, c in contexts.items()]))
    return path


@inputs
def test_ops_quote_cap_folder_and_flags_per_operation(ops_lane, tmp_path):
    pilot, plan, write = ops_lane
    small, big, last = write()
    write(probes=[big[3], big[20]], holdout=[big[20]])
    ops = pilot / "t2_p2"
    d2 = m.stage_build(plan, 2, op=2)
    finish(d2, use=[big[0]], holdout=[big[20]])
    f = context_file(tmp_path / "c1.json", plan, pilot, ops, {1: ["photo", big[0]], 3: ["photo", big[0]]}, [2])
    d1 = m.stage_build(plan, 2, op=1, context_file=f)
    finish(d1)
    f = context_file(tmp_path / "c2.json", plan, pilot, ops, {3: ["photo", big[0]]}, [2, 1])
    d3 = m.stage_build(plan, 2, op=3, context_file=f)
    pl = {k: m.jload(d / "plan.json") for k, d in ((1, d1), (2, d2), (3, d3))}
    assert [d.name for d in (d1, d2, d3)] == ["p2_o1", "p2_o2", "p2_o3"] and not (ops / "p2").exists()
    assert {k: (p["quote"]["normal"], p["quote"]["cap"]) for k, p in pl.items()} == {1: (90, 112.5), 2: (250, 312.5), 3: (90, 112.5)}
    assert sum(p["quote"]["normal"] for p in pl.values()) == 430
    assert [pl[k]["request_id"] for k in (1, 2, 3)] == [f"t2-p2-request2-op{k}" for k in (1, 2, 3)]
    assert [pl[k]["seed"] for k in (2, 1, 3)] == [53, 54, 55] and pl[1]["order"] == [2, 1, 3]
    assert [[v["view"] for v in pl[k]["views"]] for k in (1, 2, 3)] == [small, big, last]
    assert pl[2]["context"] == ["photo", "his-003", "N3-Y0P0"] and pl[2]["context_file"] is None
    assert pl[2]["probes"] == [f"04_{big[3]}", f"21_{big[20]}"] and pl[2]["holdout"] == [f"21_{big[20]}"]
    assert pl[1]["probes"] == pl[1]["holdout"] == pl[3]["probes"] == []
    assert pl[3]["context_file"] == dict(path=str(f.resolve()), sha1=m.file_sha(f), after=[2, 1], added=[big[0]], removed=[], misses=[])
    c = pl[1]["context_map"][1]
    assert (c["id"], c["request"], c["operation"]) == (big[0], 2, 2) and "p2_o2" in c["image"]
    assert m.lane_cost()[0] == 820 + 250 + 90


@inputs
def test_ops_a_request_of_several_operations_needs_the_operation(ops_lane):
    pilot, plan, write = ops_lane
    write()
    for a in (["build", "--plan", str(plan)], ["rehearse", "--plan", str(plan)]):
        with pytest.raises(SystemExit, match="request 2 goes out as 3 operations.*order \\[2, 1, 3\\]"):
            m.main([a[0], "--request", "2", *a[1:]])
    assert not (pilot / "t2_p2").exists()
    m.stage_build(plan, 2, op=2)
    for s in ("mock", "send", "after"):
        with pytest.raises(SystemExit, match="goes out as several operations \\(built: \\['p2_o2'\\]\\)"):
            m.main([s, "--request", "2"])
    with pytest.raises(SystemExit, match="no operation 4: it has 1..3"):
        m.stage_build(plan, 2, op=4)
    write_plan(plan, ["photo"])
    with pytest.raises(SystemExit, match="no operation 1: it is one operation"):
        m.stage_build(plan, 2, op=1)


@inputs
def test_ops_a_later_operation_waits_for_the_verdict_and_a_fresh_context(ops_lane, tmp_path):
    pilot, plan, write = ops_lane
    _, big, _ = write((2, 3, 2))
    ops, f = pilot / "t2_p2", tmp_path / "c.json"
    with pytest.raises(SystemExit, match="operation 2 of request 2 goes before operation 1 .* has no verdict \\(not sent"):
        m.stage_build(plan, 2, op=1)
    d2 = m.stage_build(plan, 2, op=2)
    finish(d2, use=big)
    (d2 / "verdict.json").rename(d2 / "v")
    with pytest.raises(SystemExit, match="has no verdict \\(succeeded"):
        m.stage_build(plan, 2, op=3)
    (d2 / "v").rename(d2 / "verdict.json")
    with pytest.raises(SystemExit, match="operation 1 of request 2 goes after \\[2\\]: it needs --context-file"):
        m.stage_build(plan, 2, op=1)
    context_file(f, plan, pilot, ops, {1: ["photo", big[0]], 3: ["photo", big[1]]}, [2])
    with pytest.raises(SystemExit, match="operation 1 of request 2 goes before operation 3"):
        m.stage_build(plan, 2, op=3, context_file=f)
    verdict(d2, failed=[big[2]])                                               # checked again after the file was made
    with pytest.raises(SystemExit, match="older than the verdict of request 2 operation 2"):
        m.stage_build(plan, 2, op=1, context_file=f)
    context_file(f, plan, pilot, ops, {1: ["photo", big[0]], 3: ["photo", big[1]]}, [2])
    d1 = m.stage_build(plan, 2, op=1, context_file=f)
    finish(d1)
    with pytest.raises(SystemExit, match="older than the verdict of request 2 operation 1"):
        m.stage_build(plan, 2, op=3, context_file=f)                            # made before operation 1 was checked
    write((2, 3, 2), note="planned again")
    with pytest.raises(SystemExit, match="another requests.json"):
        m.stage_build(plan, 2, op=3, context_file=f)
    assert not (ops / "p2_o3").exists()


@inputs
def test_ops_failed_and_holdout_views_never_in_a_context(ops_lane, tmp_path):
    pilot, plan, write = ops_lane
    _, big, _ = write((2, 3, 2))
    write((2, 3, 2), holdout=[big[1]])
    ops, f = pilot / "t2_p2", tmp_path / "c.json"
    d2 = m.stage_build(plan, 2, op=2)
    finish(d2, use=big, failed=[big[0]], holdout=[big[1]])
    for x, why in ((big[0], "failed its check in request 2 operation 2"), (big[1], "a holdout view of request 2 operation 2")):
        context_file(f, plan, pilot, ops, {1: ["photo", big[2], x]}, [2])
        with pytest.raises(SystemExit, match=f"{x}: {why}"):
            m.stage_build(plan, 2, op=1, context_file=f)
    assert not (ops / "p2_o1").exists()
    context_file(f, plan, pilot, ops, {1: ["photo", big[2]]}, [2])
    assert m.jload(m.stage_build(plan, 2, op=1, context_file=f) / "plan.json")["context"] == ["photo", big[2]]


@inputs
def test_ops_one_post_each_resume_and_the_gate_at_send(ops_lane, tmp_path, capsys):
    from gigasplat.api.mock import MockAtlas

    pilot, plan, write = ops_lane
    _, big, _ = write((1, 2, 1))
    ops, f = pilot / "t2_p2", tmp_path / "c.json"
    mock = MockAtlas(splats=p1.t2_splats(64))
    mk = p1.mock_factory(mock)
    posts = lambda: mock.posts_by_task["atlasGenerate"]
    d2 = m.stage_build(plan, 2, op=2)
    assert m.paid_stage(d2, True, 75, mk) == "sent" and m.paid_stage(d2, True, 75, mk) == "already-sent"
    with mk(d2) as c:
        m.run_paid(c, d2, 75)                                                  # the journal's own resume
    assert posts() == 1 and p1.journal_lines(d2 / "journal.jsonl")[0]["step"] == "t2/p2/o2/t2-p2-request2-op2"
    p1.write_cameras(d2 / "real")
    verdict(d2)
    context_file(f, plan, pilot, ops, {1: ["photo", big[0]], 3: ["photo", big[1]]}, [2])
    d1 = m.stage_build(plan, 2, op=1, context_file=f)
    assert m.paid_stage(d1, False, 62.5, boom) == "held"
    assert "send --request 2 --operation 1 --paid-send --budget 62.5" in capsys.readouterr().out
    verdict(d2, failed=[big[1]])
    with pytest.raises(SystemExit, match="the build of operation 1 is older than the verdict of request 2 operation 2"):
        m.paid_stage(d1, True, 62.5, boom)
    verdict(d2)
    x = m.jload(f)
    m.jdump(f, dict(x, note="edited"))
    with pytest.raises(SystemExit, match="changed since the build of operation 1"):
        m.paid_stage(d1, True, 62.5, boom)
    m.jdump(f, x)
    with pytest.raises(SystemExit, match="cap 62 < estimate 62.5"):
        m.paid_stage(d1, True, 62, boom)
    assert m.paid_stage(d1, True, 62.5, mk) == "sent" and m.paid_stage(d1, True, 62.5, mk) == "already-sent"
    assert posts() == 2 and [p1.spent(d / "journal.jsonl") for d in (d2, d1)] == [75, 62.5]
    assert m.lane_cost() == (820 + 60 + 50, 1900 + 75 + 62.5)
    with pytest.raises(SystemExit, match="request2-op1 sent"):
        m.stage_build(plan, 2, op=1, context_file=f)
    p1.write_cameras(d1 / "real")
    verdict(d1)
    assert [r["tag"] for r in m.bought_requests(3)] == ["1", "2 operation 2", "2 operation 1"]     # for the next request


@inputs
def test_ops_plans_without_operations_as_before(lane, tmp_path):
    pilot, plan = lane
    views = write_plan(plan, ["photo", "N3-Y0P0"])
    d = m.stage_build(plan, 2)
    pl = m.jload(d / "plan.json")
    assert d == pilot / "t2_p2" / "p2" and pl["request_id"] == "t2-p2-request2" and "--operation" not in m.command(2, 1)
    assert not {"operation", "order", "ops_root", "verdicts", "context_file"} & set(pl)
    assert all("operation" not in c for c in pl["context_map"])
    write_plan(plan, ["photo", "N3-Y0P0"], operations=[dict(views=views, context=["photo", "N3-Y0P0"])])
    assert m.jload(m.stage_build(plan, 2) / "request.json") == m.jload(d / "request.json")         # one operation: the same
    with pytest.raises(SystemExit, match="--context-file is for one operation"):
        m.stage_build(plan, 2, context_file=tmp_path / "c.json")
