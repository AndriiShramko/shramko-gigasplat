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
