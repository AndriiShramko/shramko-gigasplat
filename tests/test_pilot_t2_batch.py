"""P5-R: the runner and the state "unchecked", published verdicts that stay, a second plan of a partly sent request as its own
batch, failure rates per pair next to the plan's prediction, no paid run without a named key variable. The fake lane is the
one of ``test_pilot_t2_pn.py``; request_report is replaced where only its files matter. Nothing leaves the PC."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil
import sys
import types

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_pilot_t2_pn as T  # noqa: E402

m, p1, inputs, lane, ops_lane = T.m, T.p1, T.inputs, T.lane, T.ops_lane
OK = ("pass", "warn")


def states(d, name, **by_view):
    """A verdict file ``name`` in the bought folder ``d``: its views with the given verdicts (default pass)."""
    vs = [dict(name=t["name"], view=t["view"], verdict=v, use_for_context=v in OK, use_for_fusion=v in OK, reasons=[])
          for t in m.jload(d / "plan.json")["views"] for v in [by_view.get(t["view"].replace("-", "_"), "pass")]]
    m.jdump(d / name, dict(views=vs, passing=[v["name"] for v in vs if v["use_for_fusion"]]))


def stub_report(monkeypatch, verdicts, pairs=(), earlier=()):
    def main(argv):
        out, rows = pathlib.Path(argv[argv.index("--out") + 1]), []
        for f in m.jload(pathlib.Path(argv[0]) / "cameras.json")["frames"]:
            x = pathlib.Path(f["imageAsset"]["localPath"]).stem
            v = verdicts.get(x.split("_", 1)[1], "pass")
            rows.append(dict(frame=f"real/{x}", verdict=v, use_for_context=v in OK, use_for_fusion=v in OK, reasons=[],
                             checked_pairs=0 if v == "unchecked" else 2))
        out.mkdir(parents=True, exist_ok=True)
        m.jdump(out / "verdict.json", dict(frames=rows, summary=dict(verdict_counts={})))
        m.jdump(out / "gen_checks.json", dict(earlier=list(earlier), pairs=list(pairs)))
    monkeypatch.setitem(sys.modules, "request_report", types.SimpleNamespace(main=main))


def pair(a, b, verdict="pass", checked=True, **kw):
    return dict(a=a, b=b, checked=checked, verdict=verdict, verdicts=dict(colour=verdict), **kw)


# --------------------------------------------------------------------------------------------- the state unchecked
@inputs
def test_unchecked_goes_into_no_context_and_does_not_judge(lane):
    pilot, plan = lane
    d1 = pilot / "t2_p1" / "p1"
    p1.write_cameras(d1 / "real")
    T.write_plan(plan, ["photo", "N3-Y0P0"])
    m.stage_build(plan, 2)                                     # verdict.json: N3 passed, N2 failed
    assert m.earlier_specs(2)[1].endswith("@0")
    before = m.file_sha(d1 / "verdict.json")
    states(d1, "verdict_v2.json", N3_Y0P0="unchecked")         # checked again: N3 unchecked, N2 passes
    with pytest.raises(SystemExit, match="N3-Y0P0: came back unchecked in request 1 .*in no context and no fusion"):
        m.stage_build(plan, 2)
    assert m.earlier_specs(2)[1].endswith("@1")
    T.write_plan(plan, ["photo", "N2-Y90P0"])
    assert m.jload(m.stage_build(plan, 2) / "plan.json")["context"] == ["photo", "N2-Y90P0"]
    meta = m.jload(d1 / "real" / "frames.json")
    assert [v["id"] for v in p1.draft_candidates(d1)[0]] == [f["name"] for f in meta["frames"] if f["view"] == "N2-Y90P0"]
    assert m.file_sha(d1 / "verdict.json") == before


@inputs
def test_an_unchecked_direction_is_bought_again_only_when_the_plan_says_so(lane, capsys):
    pilot, plan = lane
    d1 = pilot / "t2_p1" / "p1"
    states(d1, "verdict_v2.json", N3_Y0P0="unchecked", N2_Y90P0="pass")
    row = [r for r in p1.jload(p1.PLAN_I / "requests.json") if r["request"] == 2][0]
    write = lambda views, **kw: m.jdump(plan / "requests.json", [dict(row, views=views, context=["photo"], **kw)])  # noqa: E731
    new = row["views"][0]
    write(["N3-Y0P0", new])
    with pytest.raises(SystemExit, match="N3-Y0P0: came back unchecked in request 1; .*\"rebuy\": \\[\"N3-Y0P0\"\\]"):
        m.stage_build(plan, 2)
    write(["N3-Y0P0", new], rebuy=["N3-Y0P0"])
    assert m.jload(m.stage_build(plan, 2) / "plan.json")["rebuy"] == ["N3-Y0P0"]
    assert "bought again because the plan says so (they came back unchecked): ['N3-Y0P0']" in capsys.readouterr().out
    write(["N2-Y90P0", new], rebuy=["N2-Y90P0"])               # the plan's word does not buy an accepted view twice
    with pytest.raises(SystemExit, match="N2-Y90P0: bought and passed in request 1"):
        m.stage_build(plan, 2)
    tree = m.jload(plan / "tree.json")                         # the unchecked camera under a new id
    c2w = next(v["c2w"] for v in tree["views"] if v["id"] == new)
    cam = p1.api_camera(p1.plan_to_rub(c2w, tree["frame_fix"]), dict(p1.his_manifest()[1]["camera"]["intrinsics"]))
    m.jdump(d1 / "request.json", {"targetCameras": [cam] + [{}] * 27, "returnDepth": True})
    write([new])
    with pytest.raises(SystemExit, match=f"{new} \\(the camera of N3-Y0P0\\): came back unchecked"):
        m.stage_build(plan, 2)
    cam["extrinsics"]["position"][0] += 0.3                    # a moved camera is another direction
    m.jdump(d1 / "request.json", {"targetCameras": [cam] + [{}] * 27, "returnDepth": True})
    assert "rebuy" not in m.jload(m.stage_build(plan, 2) / "plan.json")


@inputs
def test_after_never_writes_over_a_published_verdict(lane, ops_lane, monkeypatch, capsys):
    pilot, plan, write = ops_lane
    d1 = pilot / "t2_p1" / "p1"
    _, big, _ = write((1, 3, 1))
    d2 = m.stage_build(plan, 2, op=2)
    T.finish(d2, use=big)
    old = {d: (d / "verdict.json").read_bytes() for d in (d1, d2)}
    stub_report(monkeypatch, {"N3-Y0P0": "unchecked", "N2-Y90P0": "fail", big[0]: "unchecked", big[1]: "fail"})
    for d, names, after in ((d1, ("17_N3-Y0P0", "18_N2-Y90P0"), p1.stage_after),
                            (d2, (f"01_{big[0]}", f"02_{big[1]}"), m.stage_after)):
        for _ in range(2):
            v = after(d, make_client=T.boom)
            assert (d / "verdict.json").read_bytes() == old[d] and not (d / "report").exists()
            assert m.jload(d / "verdict_v2.json") == json.loads(json.dumps(v)) and v["report"].endswith("report_v2\\report.html")
            assert (v["unchecked"], v["failed"]) == ([names[0]], [names[1]]) and names[0] not in v["passing"]
        assert f"  unchecked: 1 (no full pair to compare with; not a failure, in no context and in no fusion) ['{names[0]}']\n" \
            in capsys.readouterr().out
    (d2 / "verdict.json").unlink()
    (d2 / "verdict_v2.json").unlink()
    m.stage_after(d2, make_client=T.boom)                      # a new purchase: one file, the new rule
    m.stage_after(d2, make_client=T.boom)
    assert m.jload(d2 / "verdict.json")["check_rule"] == "P0e" and not (d2 / "verdict_v2.json").exists()


# --------------------------------------------------------------------------------------------- rates per pair
def test_rates_split_by_the_place_of_the_partner():
    chk = dict(earlier=["web_t2/000", "web_t2/003", "real/04_N4-Y0P0", "real/05_N5-Y0P0"], pairs=[
        pair("web_t2/000", "real/01_K1-Y0P0"), pair("web_t2/003", "real/01_K1-Y0P0", "fail"),
        pair("real/04_N4-Y0P0", "real/02_K2-Y0P0", "fail"), pair("real/05_N5-Y0P0", "real/02_K2-Y0P0"),
        pair("real/01_K1-Y0P0", "real/02_K2-Y0P0", "fail"),
        pair("real/05_N5-Y0P0", "real/01_K1-Y0P0", "fail", checked=False, geometry={}),        # a one-sided veto: no rate
        pair("web_t2/000", "real/02_K2-Y0P0", "fail", checked=False),                          # a copy
        pair("web_t2/003", "real/02_K2-Y0P0", "n/a", checked=False)])
    r = m.tp.pair_rates(chk, ["photo", "his-003", "N4-Y0P0"])
    assert r["checked"] == dict(in_context=[2, 3], not_in_context=[0, 1], same_request=[1, 1])
    assert r["one_sided"] == dict(in_context=[0, 0], not_in_context=[1, 1], same_request=[0, 0]) and r["copies"] == 1
    assert [(x["view"], x["partner"], x["group"], x["kind"]) for x in r["failed"]][:2] == [
        ("K1-Y0P0", "his-003", "in_context", "checked"), ("K2-Y0P0", "N4-Y0P0", "in_context", "checked")]
    assert m.tp.with_earlier(m.tp.add([r, r])) == [4, 8]
    assert m.tp.rate_lines(r)[0] == ("pairs: partner in the context 2 of 3 fail (66.7 %); partner not in the context 0 of 1 fail "
                                     "(0.0 %); same request 1 of 1 fail (100.0 %)")


def test_the_prediction_is_compared_and_never_stops_after(tmp_path):
    f, tot = tmp_path / "prediction.json", dict(checked=dict(in_context=[4, 40], not_in_context=[1, 5], same_request=[9, 9]))
    rec, lines = m.tp.against(f, tot, [1], [1, 2])
    assert rec is None and "no prediction.json" in lines[0]
    m.jdump(f, dict(holds=dict(rate=0.07, failed_pairs=3.2), separating=dict(error_rate=0.08, failed_pairs=6)))
    rec, lines = m.tp.against(f, tot, [1], [1, 2])
    assert (rec["failed_pairs_with_earlier"], rec["pairs_with_earlier"], rec["separating_count"], rec["side"]) == (5, 45, 6, "below")
    assert not rec["complete"] and "operations [1] of [1, 2], the batch is not complete" in lines[1]
    assert "holds.failed_pairs 3.2" in lines[0]
    rec, _ = m.tp.against(f, dict(checked=dict(in_context=[7, 40], not_in_context=[0, 5])), [2, 1], [1, 2])
    assert rec["complete"] and rec["side"] == "above"
    m.jdump(f, ["another", "shape", True])
    rec, lines = m.tp.against(f, tot, [], [])
    assert rec["separating_count"] is None and rec["complete"] and "compare by hand" in lines[1]
    f.write_text("{", encoding="utf-8")
    assert "not readable" in m.tp.against(f, tot, [], [])[1][0]


# --------------------------------------------------------------------------------------------- a second plan of a request
@pytest.fixture
def two_plans(ops_lane, tmp_path):
    """Request 2 of 1 + 3 + 1 views whose big operation 2 is sent; the rest planned again in plan_l (operations 1 and 2)."""
    pilot, plan, write = ops_lane
    small, big, last = write((1, 3, 1))
    d2 = m.stage_build(plan, 2, op=2)
    T.finish(d2, use=big, failed=[big[1]])
    m.jdump(d2 / "verdict.json", dict(m.jload(d2 / "verdict.json"), failed=[f"02_{big[1]}"], held_out=[], report="r"))
    p1.write_cameras(d2 / "real")
    p1.write_cameras(pilot / "t2_p1" / "p1" / "real")
    new = tmp_path / "plan_l"
    new.mkdir()
    shutil.copyfile(plan / "tree.json", new / "tree.json")
    row = m.jload(plan / "requests.json")[0]
    m.jdump(new / "requests.json", [dict(row, views=[*last, *small], operations=[
        dict(views=last, context=["photo", big[0]]), dict(views=small, context=["photo", "his-004"])])])
    m.jdump(new / "prediction.json", dict(separating_count=2))
    return pilot, plan, new, d2, small, big, last


def rebuilt(path, new, units, k, views, context):
    m.jdump(path, dict(plan=str(new), plan_sha1=m.file_sha(new / "requests.json"), request=2, after=[1], bought=[
        dict(request=r, operation=j, folder=str(d), verdict_sha1=m.file_sha(d / "verdict.json")) for r, j, d in units],
        operations=[dict(operation=k, views=views, context=context, misses=[], added=[], removed=[])]))
    return path


@inputs
def test_a_new_plan_is_a_batch_of_its_own_and_the_sent_operation_stays(two_plans, tmp_path, monkeypatch, capsys):
    from gigasplat.api.mock import MockAtlas

    pilot, plan, new, d2, small, big, last = two_plans
    files = lambda: {f.name: f.read_bytes() for f in d2.iterdir() if f.is_file()}  # noqa: E731
    before = files()
    monkeypatch.setattr(m, "real_client", T.boom)
    m.main(["build", "--request", "2", "--plan", str(new), "--operation", "1"])
    d = pilot / "t2_p2_l" / "p2_o1"
    pl = m.jload(d / "plan.json")
    assert [v["view"] for v in pl["views"]] == last and pl["request_id"] == "t2-p2-request2-l-op1" and pl["order"] == [1, 2]
    assert pl["seed"] == 54 and pl["context_map"][1]["operation"] == 2 and pl["verdicts"].keys() == {"1", "2 operation 2"}
    assert (d / "prediction.json").exists()
    for s in ("mock", "send", "after"):                        # which plan? operation 1 or 2 alone does not say it any more
        with pytest.raises(SystemExit, match="batches of several plans.*--plan"):
            m.main([s, "--request", "2", "--operation", "2"])
    capsys.readouterr()
    m.main(["send", "--request", "2", "--plan", str(plan), "--operation", "2", "--paid-send"])         # sent: no client, no POST
    assert "already shows t2-p2-request2-op2 sent" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not rebuilding a sent request"):
        m.main(["build", "--request", "2", "--plan", str(plan), "--operation", "2"])
    with pytest.raises(SystemExit, match="operation 1 of request 2 goes before operation 2"):
        m.main(["build", "--request", "2", "--plan", str(new), "--operation", "2"])
    m.main(["send", "--request", "2", "--plan", str(new), "--operation", "1"])
    assert f"send --request 2 --plan {new} --operation 1 --paid-send --budget 62.5" in capsys.readouterr().out
    mock = MockAtlas(splats=p1.t2_splats(64))
    monkeypatch.setattr(m, "real_client", p1.mock_factory(mock))
    e = ["web_t2/000", f"real/01_{big[0]}"]
    stub_report(monkeypatch, {}, [pair(e[0], f"real/01_{last[0]}", "fail"), pair(e[1], f"real/01_{last[0]}", "fail")], e)
    args = ["send", "--request", "2", "--plan", str(new), "--operation", "1", "--paid-send"]
    m.main(args)
    out = capsys.readouterr().out
    assert "partner in the context 2 of 2 fail" in out and "the separating count is 2 (separating_count): at it" in out
    m.main(args)
    assert mock.posts_by_task["atlasGenerate"] == 1 and files() == before
    assert json.loads((d / "journal.jsonl").read_text(encoding="utf-8").splitlines()[0])["step"] == "t2/p2_l/o1/t2-p2-request2-l-op1"
    assert [r["tag"] for r in m.bought_requests(3)] == ["1", "2 operation 2", "2 (l) operation 1"]                # the next request


@inputs
def test_the_context_file_of_a_batch_goes_by_the_folders(two_plans, tmp_path):
    pilot, plan, new, d2, small, big, last = two_plans
    d = m.stage_build(new, 2, op=1)
    T.finish(d, use=last)
    u1, u2, u3 = (1, None, pilot / "t2_p1" / "p1"), (2, 2, d2), (2, 1, d)
    f, build = tmp_path / "c.json", lambda: m.stage_build(new, 2, op=2, context_file=tmp_path / "c.json")
    rebuilt(f, new, [u1, u3], 2, small, ["photo", last[0]])    # made without the operation sent from the other plan
    with pytest.raises(SystemExit, match="older than the verdict of request 2 operation 2"):
        build()
    rebuilt(f, new, [u1, u2, u3], 2, small, ["photo", last[0]])
    states(d2, "verdict_v2.json", **{big[0].replace("-", "_"): "unchecked"})             # the file knows verdict.json: still good
    c = m.jload(build() / "plan.json")["context_map"][1]
    assert (c["id"], c["operation"], c["batch"]) == (last[0], 1, "l")
    rebuilt(f, new, [u1, u2, u3], 2, small, ["photo", big[0]])                           # but its frames are held against v2
    with pytest.raises(SystemExit, match=f"{big[0]}: came back unchecked in request 2 operation 2"):
        build()


@inputs
def test_a_changed_plan_neither_goes_out_nor_mixes_with_what_is_sent(two_plans, monkeypatch):
    pilot, plan, new, d2, small, big, last = two_plans
    monkeypatch.setattr(m, "real_client", T.boom)
    d = m.stage_build(new, 2, op=1)
    rows = m.jload(new / "requests.json")
    m.jdump(new / "requests.json", [dict(rows[0], note="planned again")])
    with pytest.raises(SystemExit, match="requests.json of .* changed since .* was built"):
        m.main(["send", "--request", "2", "--plan", str(new), "--operation", "1", "--paid-send"])
    m.stage_build(new, 2, op=1)
    T.finish(d, use=last)
    m.jdump(new / "requests.json", rows)
    with pytest.raises(SystemExit, match="\\['p2_o1'\\] of this batch went out from another requests.json"):
        m.stage_build(new, 2, op=2)
    twin = new.parent / "x" / "plan_l"                         # another plan in a folder of the same name
    shutil.copytree(new, twin)
    with pytest.raises(SystemExit, match="sent from another plan folder with this name"):
        m.stage_build(twin, 2, op=1)


# --------------------------------------------------------------------------------------------- the key
@inputs
def test_no_paid_send_without_a_named_key_variable(lane, monkeypatch):
    import gigasplat.api.client as client

    monkeypatch.delenv("GIGASPLAT_KEY_ENV", raising=False)
    spec = importlib.util.spec_from_file_location("t2_p1_fresh", T.ROOT / "scripts" / "pilot" / "t2_p1.py")
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert fresh.KEY_ENV == ""
    pilot, plan = lane
    T.write_plan(plan, ["photo"])
    d = m.stage_build(plan, 2)
    monkeypatch.setattr(p1, "KEY_ENV", fresh.KEY_ENV)
    monkeypatch.setattr(client, "AtlasClient", T.boom)         # built with keywords: any call is an error
    with pytest.raises(SystemExit, match="set GIGASPLAT_KEY_ENV to the name of the variable"):
        m.main(["send", "--request", "2", "--paid-send"])
    assert sorted(f.name for f in d.iterdir()) == ["plan.json", "quote.json", "request.json"]          # no journal, no upload
