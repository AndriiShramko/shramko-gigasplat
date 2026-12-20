import functools
import json
import os

import pytest

from gigasplat.jobs import journal as J
from gigasplat.jobs.budget import BudgetGuard


class Crash(BaseException):
    """The process dies here."""


def make_req(**over):
    base = dict(project="egypt-canal", scene="hero-boat", level=1, request_id="L1-R0001", task="atlasChisel",
                body={"targetFrames": [{"camera": {"z": 1, "a": 2}}], "prompt": "mock", "enhancePrompt": False},
                credits_est=40.0, price_known=False, profile=None, backend="mock")
    base.update(over)
    return J.TaskRequest(**base)


class Recorder:
    def __init__(self, op_id="op-1", error=None, crash_post=False, crash_wait=False):
        self.posts, self.waits = [], []
        self.op_id, self.error, self.crash_post, self.crash_wait = op_id, error, crash_post, crash_wait

    def post(self, key):
        self.posts.append(key)
        if self.crash_post:
            raise Crash()
        return self.op_id

    def wait(self, op_id):
        self.waits.append(op_id)
        if self.crash_wait:
            raise Crash()
        return self.error


def test_key_stable_under_dict_order():
    a = {"prompt": "é", "frames": [{"imageAsset": {"assetId": "A1"}, "camera": {"x": 1, "y": 2}}], "seed": 42}
    b = {"seed": 42, "frames": [{"camera": {"y": 2, "x": 1}, "imageAsset": {"assetId": "A1"}}], "prompt": "é"}
    h = {"A1": "f" * 64}
    key = functools.partial(J.idem_key, backend="atlas", profile="main")
    assert key("atlasGenerate", a, h) == key("atlasGenerate", b, h)
    assert len(key("atlasGenerate", a, h)) == 64
    assert key("atlasChisel", a, h) != key("atlasGenerate", a, h)
    # another account's assetId for the same file -> the same key
    c = json.loads(json.dumps(a).replace("A1", "B9"))
    assert key("atlasGenerate", c, {"B9": "f" * 64}) == key("atlasGenerate", a, h)
    assert '"prompt":"é"' in J.canonical(a, h) and "sha256:" + "f" * 64 in J.canonical(a, h)
    with pytest.raises(ValueError):
        key("atlasGenerate", a)  # unknown assetId hash
    # review B1: the backend id and the profile name are part of the key (mock work never satisfies a paid run)
    assert J.idem_key("atlasGenerate", a, h, backend="mock", profile="mock") != key("atlasGenerate", a, h)
    assert J.idem_key("atlasGenerate", a, h, backend="atlas", profile="other") != key("atlasGenerate", a, h)


def test_happy_path_write_ahead(tmp_path, monkeypatch):
    jr = J.Journal(tmp_path / "journal.jsonl")
    fsyncs = []
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (fsyncs.append(fd), real_fsync(fd)))
    req = make_req()

    def post(key):
        # the submitting line is on disk before the POST
        on_disk = [json.loads(x) for x in (tmp_path / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
        assert on_disk[-1]["state"] == "submitting" and on_disk[-1]["idem_key"] == key
        return "op-7"

    final = J.execute(jr, req, post=post, wait=lambda op: None, guard=BudgetGuard(1e9))
    assert final["state"] == "succeeded" and final["op_id"] == "op-7"
    assert [l["state"] for l in jr.lines()] == ["submitting", "submitted", "succeeded"]
    assert len(fsyncs) == 3
    assert set(jr.lines()[0]) == set(J.FIELDS) and jr.lines()[0]["credits_actual"] is None


def test_crash_at_submitting_reposts_same_key(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    req = make_req()
    with pytest.raises(Crash):
        J.execute(jr, req, post=Recorder(crash_post=True).post, wait=lambda op: None, guard=BudgetGuard(1e9))
    assert jr.lines()[-1]["state"] == "submitting"
    rec = Recorder(op_id="op-2")
    final = J.execute(jr, req, post=rec.post, wait=rec.wait, guard=BudgetGuard(1e9))
    assert rec.posts == [req.key]
    assert final["state"] == "succeeded"
    assert {l["idem_key"] for l in jr.lines()} == {req.key}


def test_submitted_waits_without_post(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    req = make_req()
    with pytest.raises(Crash):
        J.execute(jr, req, post=Recorder(op_id="op-1").post, wait=Recorder(crash_wait=True).wait,
                  guard=BudgetGuard(1e9))
    assert jr.lines()[-1]["state"] == "submitted"
    rec = Recorder()
    final = J.execute(jr, req, post=rec.post, wait=rec.wait, guard=BudgetGuard(1e9))
    assert rec.posts == [] and rec.waits == ["op-1"]
    assert final["state"] == "succeeded" and final["idem_key"] == req.key
    # succeeded -> reuse: neither POST nor wait
    rec2 = Recorder()
    assert J.execute(jr, req, post=rec2.post, wait=rec2.wait, guard=BudgetGuard(1e9))["state"] == "succeeded"
    assert rec2.posts == [] and rec2.waits == []


def test_failed_needs_retry_flag_and_gets_new_key(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    req = make_req()
    J.execute(jr, req, post=Recorder().post, wait=Recorder(error="INTERNAL").wait, guard=BudgetGuard(1e9))
    rec = Recorder()
    assert J.execute(jr, req, post=rec.post, wait=rec.wait, guard=BudgetGuard(1e9))["state"] == "failed"
    assert rec.posts == []
    final = J.execute(jr, req, post=rec.post, wait=rec.wait, guard=BudgetGuard(1e9), retry_failed=True)
    assert rec.posts == [J.retry_key(req.key, 1)] and final["state"] == "succeeded"
    # the retry is found again on the next run: reuse
    rec3 = Recorder()
    J.execute(jr, req, post=rec3.post, wait=rec3.wait, guard=BudgetGuard(1e9), retry_failed=True)
    assert rec3.posts == []


def test_post_rejected_is_failed(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")

    def post(key):
        raise J.PostRejected("422")

    final = J.execute(jr, make_req(), post=post, wait=lambda op: None, guard=BudgetGuard(1e9))
    assert final["state"] == "failed" and final["error_code"] == "422"


def test_bad_lines_rejected(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    with pytest.raises(ValueError):
        jr.append(state="done", idem_key="k")
    with pytest.raises(ValueError):
        jr.append(state="planned", idem_key="k", api_key="x")
