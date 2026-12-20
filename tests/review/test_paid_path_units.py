"""Default-run unit checks of the S10 paid-path fixes whose whole-run tests in ``test_review_paid_path.py`` are marked
``slow`` (the default suite stays under 45 s). Each one fails on main 5258835, before the fixes (negative control)."""
import json
import os
import platform
import subprocess
import sys
from types import SimpleNamespace

import pytest

from gigasplat import pipeline
from gigasplat.jobs.budget import BudgetGuard, BudgetRefused
from gigasplat.jobs.journal import Journal, TaskRequest, execute


def test_b1_l0_hash_names_backend_and_profile():
    args = (b"input", "plan", "prompt", "draft", 1.0, 100.0)
    keys = {pipeline.l0_hash(*args, backend, profile)
            for backend, profile in (("mock", "mock"), ("atlas", "main"), ("atlas", "other"))}
    assert len(keys) == 3


def test_m1_retry_failed_keeps_a_succeeded_step_whose_body_changed(tmp_path, capsys):
    j = Journal(tmp_path / "journal.jsonl")

    def req(context):
        return TaskRequest(project="p", scene="s", level=0, request_id="L0-G0001", task="atlasGenerate",
                           body={"context": context}, credits_est=40.0, price_known=False, profile="main",
                           backend="atlas")

    posts = []
    guard = BudgetGuard.for_backend("atlas", 1e6)
    first = execute(j, req(["L0-00000"]), post=lambda k: posts.append(k) or "op-1", wait=lambda o: None, guard=guard)
    again = execute(j, req(["L0-00000", "L0-00001"]), post=lambda k: posts.append(k) or "op-2", wait=lambda o: None,
                    guard=guard, retry_failed=True)  # batch 1 now succeeded: this body changed
    assert len(posts) == 1 and again["idem_key"] == first["idem_key"] and again["state"] == "succeeded"
    assert "frozen: body changed, not resent" in capsys.readouterr().err


def test_m2_budget_counts_every_run_of_the_project_and_profile(tmp_path):
    j = Journal(tmp_path / "journal.jsonl")

    def run(rid, profile="main"):  # a new guard = a new run with the same --budget 100
        req = TaskRequest(project="p", scene="s", level=1, request_id=rid, task="atlasGenerate", body={"r": rid},
                          credits_est=60.0, price_known=False, profile=profile, backend="atlas")
        return execute(j, req, post=lambda k: "op", wait=lambda o: None,
                       guard=BudgetGuard.for_backend("atlas", 100, profile=profile))

    run("L1-G0000")
    with pytest.raises(BudgetRefused):  # 60 spent by the first run + 60 > 100
        run("L1-G0001")
    assert run("L1-G0002", profile="other")["state"] == "succeeded"  # another profile has its own cap


def test_m3_unknown_prices_refused_without_acceptance():
    reqs = [SimpleNamespace(task="images2PosedRGBD", price_known=False),
            SimpleNamespace(task="posedImages2Splats", price_known=True)]
    with pytest.raises(pipeline.RunError, match="--accept-unknown-prices"):
        pipeline.check_unknown_prices(reqs, [], "anchored", None, False, lambda m: None)
    log = []
    pipeline.check_unknown_prices(reqs, [], "anchored", None, True, log.append)
    assert any("40 credits per slot" in m for m in log) and any("balance" in m for m in log)


def test_m4_project_lock_refuses_a_live_holder_and_takes_over_a_dead_one(tmp_path):
    from gigasplat.jobs.lock import ProjectLock, ProjectLocked

    held = ProjectLock(tmp_path).acquire()
    with pytest.raises(ProjectLocked):
        ProjectLock(tmp_path).acquire()
    held.release()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    (tmp_path / "run.lock").write_text(json.dumps({"pid": dead.pid, "host": platform.node(), "started": 0}),
                                       encoding="utf-8")
    log = []
    lock = ProjectLock(tmp_path).acquire(log.append)
    assert lock.held and any("stale lock" in m for m in log)
    assert json.loads((tmp_path / "run.lock").read_text(encoding="utf-8"))["pid"] == os.getpid()
    lock.release()
    assert not (tmp_path / "run.lock").exists()
