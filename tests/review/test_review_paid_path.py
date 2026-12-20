"""Review of the paid path (docs/wip/review-paid-path.md): one test per finding (B1, M1-M4, six minors). They were
written as ``xfail(strict=True)`` against main 5258835; S10 (docs/wip/paid-path-fixes.md) fixed each finding and
removed the mark, and every test fails on the code before its fix (negative control). Preconditions use
``pytest.fail`` (not ``assert``), so a broken setup is reported as a failure, never hidden.

Everything runs on the in-process mock; R2 stands the mock in for the Atlas server by replacing ``make_client``.
"""
import os
import socket
from pathlib import Path

import pytest
import yaml

from gigasplat.api.client import AtlasClient, RunStopped
from gigasplat.api.mock import MockAtlas
from gigasplat.examples.synthetic_canal import reduced_canal
from gigasplat.gen import Session
from gigasplat.jobs.budget import BudgetGuard, BudgetRefused, spent_credits
from gigasplat.jobs.journal import Journal, TaskRequest, execute
from gigasplat.jobs.profiles import SecretKey
from gigasplat import pipeline
from gigasplat.pipeline import run_l0, run_scene
from gigasplat.plan import pipeline as plan_pipeline
from gigasplat.plan.batching import INPUT_FRAME, Request
from gigasplat.scene import scene_from_dict

ROOT = Path(__file__).resolve().parents[2]
HERO = ROOT / "examples" / "egypt-canal" / "hero-boat.yaml"
PER_RUN = 3000
DOWNSCALE = 16


def hero(name="hero-boat"):
    data = yaml.safe_load(HERO.read_text(encoding="utf-8"))
    data["name"] = name
    data["mock"] = {"density_per_m2": 2.0, "splats_per_run": PER_RUN}
    data["detail"]["primitives"][0]["gsd_min_mm"] = 20.0
    return scene_from_dict(data, base_dir=HERO.parent)


def new_mock(splats):
    return MockAtlas(splats, splats_per_run=PER_RUN, render_downscale=DOWNSCALE)


# ---------------------------------------------------------------- R1: --retry-failed re-pays work that already ran

class Killed(Exception):
    """The process dies (Ctrl-C, power) while it waits on an operation."""


def _l0_two_batches(scene, splats):
    """The L0 plan of the reduced canal has one generation batch; split it in two the way the L0 plan links batches
    (spec §2: later L0 batches carry frames of batch 1 as context)."""
    prep = plan_pipeline.prepare(scene, splats)
    l0reqs = plan_pipeline.l0_requests(prep, "mock")
    gen = [r for r in l0reqs if r.task == "atlasGenerate"]
    rec = next(r for r in l0reqs if r.task == "posedImages2Splats")
    if len(gen) != 1:
        pytest.fail(f"precondition: one L0 batch, got {len(gen)}")
    t, cams = gen[0].targets, dict(prep.l0.cameras)
    # 10 rig cameras share one centre, 3 stand apart: each half needs >= 2 centres (returnDepth rule)
    ta, tb = t[:5] + t[10:12], t[5:10] + t[12:]
    for part in (ta, tb):
        if len({tuple(cams[x["camera_id"]].centre.round(6)) for x in part}) < 2:
            pytest.fail("precondition: each half of the L0 batch has >= 2 camera centres")
    ra = Request("L0-G0000", "atlasGenerate", 0, targets=ta, context=[INPUT_FRAME], return_depth=True)
    rb = Request("L0-G0001", "atlasGenerate", 0, targets=tb,
                 context=[INPUT_FRAME] + [x["camera_id"] for x in ta][:10], return_depth=True)
    return prep, [ra, rb, rec]


def _session(mock, scene, work, retry_failed):
    client = AtlasClient.for_mock(mock, sleep=lambda s: None)
    project = Path(work) / scene.project
    return Session(client, Journal(project / "journal.jsonl"), BudgetGuard.for_backend("mock", None), scene.project,
                   scene.name, project / scene.name, seed=scene.seed, prompt=scene.prompt,
                   render_downscale=DOWNSCALE, retry_failed=retry_failed)


@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_r1a_retry_failed_does_not_repay_succeeded_l0_batch(tmp_path, capsys):
    scene, splats = hero(), reduced_canal(40.0, 2.0)
    prep, l0reqs = _l0_two_batches(scene, splats)
    mock = new_mock(splats)
    mock.inject("atlasGenerate", "op_error")       # batch 1 fails inside the operation
    mock.inject("posedImages2Splats", 402)          # the L0 recon stops the run: L0 is not "done"
    try:
        run_l0(_session(mock, scene, tmp_path, False), scene, prep, splats, l0reqs, tmp_path / scene.project,
               lambda m: None)
        pytest.fail("precondition: run 1 must stop at the L0 recon")
    except RunStopped:
        pass
    if mock.posts_by_task["atlasGenerate"] != 2:
        pytest.fail(f"precondition: run 1 POSTs both batches, got {mock.posts_by_task['atlasGenerate']}")
    before = mock.posts_by_task["atlasGenerate"]
    run_l0(_session(mock, scene, tmp_path, True), scene, prep, splats, l0reqs, tmp_path / scene.project,
           lambda m: None)
    # only the failed batch may be paid again; batch 2 succeeded in run 1 and must be reused
    assert mock.posts_by_task["atlasGenerate"] - before == 1
    assert "L0-G0001: frozen: body changed, not resent" in capsys.readouterr().err


@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_r1b_retry_failed_does_not_repay_recon_in_flight(tmp_path):
    scene, splats = hero(), reduced_canal(40.0, 2.0)
    prep, l0reqs = _l0_two_batches(scene, splats)
    mock = new_mock(splats)
    mock.inject("atlasGenerate", "op_error")
    s1 = _session(mock, scene, tmp_path, False)
    real_wait = s1.client.wait

    def wait(op_id):
        if mock.operations[op_id]["task"] == "posedImages2Splats":
            raise Killed()  # the recon was POSTed (journal: submitted) and is paid; the process dies while waiting
        return real_wait(op_id)

    s1.client.wait = wait
    with pytest.raises(Killed):
        run_l0(s1, scene, prep, splats, l0reqs, tmp_path / scene.project, lambda m: None)
    if mock.posts_by_task["posedImages2Splats"] != 1:
        pytest.fail("precondition: run 1 POSTs the L0 recon once")
    run_l0(_session(mock, scene, tmp_path, True), scene, prep, splats, l0reqs, tmp_path / scene.project,
           lambda m: None)
    # the recon of run 1 is submitted (paid): resume must wait on it, not POST a second recon
    assert mock.posts_by_task["posedImages2Splats"] == 1


def test_m1_frozen_step_is_never_posted_under_a_new_body(tmp_path, capsys):
    """A step at submitting (maybe paid) whose body changed is not POSTed with either body; a failed step is resent
    only with --retry-failed."""
    j = Journal(tmp_path / "journal.jsonl")

    def req(body, rid="L1-G0000"):
        return TaskRequest(project="p", scene="s", level=1, request_id=rid, task="atlasGenerate", body=body,
                           credits_est=40.0, price_known=False, profile="main", backend="atlas")

    first = req({"context": 1})
    j.append(state="submitting", **first.line_fields(first.key))
    posts = []
    guard = BudgetGuard.for_backend("atlas", 1e6)
    line = execute(j, req({"context": 2}), post=lambda k: posts.append(k) or "op", wait=lambda o: None, guard=guard)
    assert posts == [] and line["state"] == "submitting" and line["idem_key"] == first.key
    assert "L1-G0000: frozen: body changed, not resent" in capsys.readouterr().err
    failed = req({"context": 1}, rid="L1-G0001")
    j.append(state="failed", error_code="13", **failed.line_fields(failed.key))
    execute(j, req({"context": 2}, rid="L1-G0001"), post=lambda k: posts.append(k) or "op", wait=lambda o: None,
            guard=guard)
    assert posts == []
    execute(j, req({"context": 2}, rid="L1-G0001"), post=lambda k: posts.append(k) or "op", wait=lambda o: None,
            guard=guard, retry_failed=True)
    assert len(posts) == 1


# ---------------------------------------------------------------- R2: a mock L0 feeds a paid run

def _paid_client(monkeypatch, paid):
    """``make_client`` of an atlas run, with the mock standing in for api.atlas.worldlabs.ai."""
    def make_client(backend, profile, scene, project_dir, mock=None, splats=None):
        if backend != "atlas":
            pytest.fail("precondition: atlas backend")
        client = AtlasClient(SecretKey("k"), profile=profile, backend="atlas", transport=paid.transport,
                             sleep=lambda s: None)
        return client, None, profile, "paid"

    monkeypatch.setattr(pipeline, "make_client", make_client)


def test_r2_atlas_run_does_not_reuse_mock_l0(tmp_path, monkeypatch):
    splats = reduced_canal(40.0, 2.0)
    a = run_scene(hero("scene-a"), work=tmp_path, mock=new_mock(splats), splats=splats, until="L0")
    if a.stopped or a.state["backend"] != "mock":
        pytest.fail("precondition: mock run of scene-a finishes L0")
    paid = new_mock(splats)
    _paid_client(monkeypatch, paid)
    run_scene(hero("scene-b"), work=tmp_path, backend="atlas", profile="main", budget=1e6, splats=splats, until="L0",
              accept_unknown_prices=True)
    # a paid run must build (and pay for) its own L0, not build paid levels on mock output
    assert paid.posts_by_task["images2PosedRGBD"] == 1


@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_r2_atlas_run_refuses_a_mock_master_as_input(tmp_path, monkeypatch):
    splats = reduced_canal(40.0, 2.0)
    a = run_scene(hero("scene-a"), work=tmp_path, mock=new_mock(splats), splats=splats, until="L0")
    tiles = sorted((a.workdir / "master" / "tiles").glob("*.ply"))
    if a.stopped or not tiles:
        pytest.fail("precondition: mock run of scene-a writes master tiles")
    paid = new_mock(splats)
    _paid_client(monkeypatch, paid)
    scene = hero("scene-c").model_copy(update={"l0": hero().l0.model_copy(update={"source": "ply", "ply": tiles[0]})})
    with pytest.raises(pipeline.RunError, match="names backend 'mock'"):
        run_scene(scene, work=tmp_path, backend="atlas", profile="main", budget=1e6, splats=splats, until="L1",
                  accept_unknown_prices=True)
    assert sum(paid.posts_by_task.values()) == 0


# ---------------------------------------------------------------- M3: unknown prices are bounds, not prices

@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_m3_atlas_run_with_unknown_prices_needs_explicit_acceptance(tmp_path, monkeypatch):
    splats = reduced_canal(40.0, 2.0)
    paid = new_mock(splats)
    _paid_client(monkeypatch, paid)
    with pytest.raises(pipeline.RunError, match="--accept-unknown-prices"):
        run_scene(hero(), work=tmp_path, backend="atlas", profile="main", budget=1e6, splats=splats, until="L0")
    assert sum(paid.posts_by_task.values()) == 0
    log = []
    run_scene(hero(), work=tmp_path, backend="atlas", profile="main", budget=1e6, splats=splats, until="L0",
              accept_unknown_prices=True, log=log.append)
    assert any("40 credits per slot" in m and "upper bound" in m for m in log)
    assert any("balance" in m and "after this run" in m for m in log)
    assert paid.posts_by_task["images2PosedRGBD"] == 1


# ---------------------------------------------------------------- R3: refused hides a possibly paid POST

def test_r3_refused_repost_keeps_its_credits_counted(tmp_path):
    j = Journal(tmp_path / "journal.jsonl")
    req = TaskRequest(project="p", scene="s", level=0, request_id="L0-G0000", task="atlasGenerate", body={"x": 1},
                      credits_est=100.0, price_known=False, profile="main", backend="atlas")
    j.append(state="submitting", **req.line_fields(req.key))  # crash after the write-ahead line: POST may be charged
    with pytest.raises(BudgetRefused):
        execute(j, req, post=lambda k: pytest.fail("no POST expected"), wait=lambda o: None,
                guard=BudgetGuard.for_backend("atlas", 50.0))
    assert spent_credits(j.last_by_key().values()) == 100.0


def test_m3_4xx_on_a_repost_needs_check_and_is_never_resent(tmp_path):
    from gigasplat.jobs.journal import PostRejected

    j = Journal(tmp_path / "journal.jsonl")
    req = TaskRequest(project="p", scene="s", level=0, request_id="L0-G0000", task="atlasGenerate", body={"x": 1},
                      credits_est=100.0, price_known=False, profile="main", backend="atlas")
    j.append(state="submitting", **req.line_fields(req.key))  # crash after the write-ahead line: POST may be charged
    posts = []

    def conflict(key):
        posts.append(key)
        raise PostRejected("409")  # same key, other raw body (asset ids): Atlas refuses the re-POST

    guard = BudgetGuard.for_backend("atlas", 1e6)
    line = execute(j, req, post=conflict, wait=lambda o: None, guard=guard)
    assert line["state"] == "needs_check" and line["error_code"] == "409" and posts == [req.key]
    assert spent_credits(j.last_by_key().values()) == 100.0
    line = execute(j, req, post=conflict, wait=lambda o: None, guard=guard, retry_failed=True)
    assert line["state"] == "needs_check" and posts == [req.key]  # never resent, not even with --retry-failed


@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_m1_resume_polls_submitted_operations_before_any_budget_check(tmp_path, monkeypatch):
    """Scene A dies while its first L1 request is in flight (journal: submitted); scene B of the same project is then
    refused by the budget at its first POST. The run must have polled A's operation first."""
    splats = reduced_canal(40.0, 2.0)
    mock = new_mock(splats)
    run_scene(hero("scene-a"), work=tmp_path, mock=mock, splats=splats, until="L0")
    real_wait = AtlasClient.wait

    def wait(self, op_id):
        if mock.operations[op_id]["task"] == "atlasGenerate":
            raise Killed()
        return real_wait(self, op_id)

    monkeypatch.setattr(AtlasClient, "wait", wait)
    with pytest.raises(Killed):
        run_scene(hero("scene-a"), work=tmp_path, mock=mock, splats=splats)
    monkeypatch.setattr(AtlasClient, "wait", real_wait)
    j = Journal(tmp_path / "egypt-canal" / "journal.jsonl")
    pending = [k for k, ln in j.last_by_key().items() if ln["state"] == "submitted"]
    if len(pending) != 1:
        pytest.fail(f"precondition: one submitted request of scene-a, got {len(pending)}")
    # another seed: scene-b's L1 bodies (and keys) differ from scene-a's, its run never waits on A's key by itself
    b = run_scene(hero("scene-b").model_copy(update={"seed": 7}), work=tmp_path, mock=mock, splats=splats, budget=1.0)
    if not (b.stopped and "budget" in b.stopped):
        pytest.fail(f"precondition: scene-b is refused by the budget, got {b.stopped!r}")
    assert j.last_by_key()[pending[0]]["state"] == "succeeded"


# ---------------------------------------------------------------- m5: an operation that is gone

def test_m5_expired_operation_stops_the_run_and_is_never_resent(tmp_path):
    mock = new_mock(reduced_canal(40.0, 2.0))
    client = AtlasClient.for_mock(mock, sleep=lambda s: None)
    j = Journal(tmp_path / "journal.jsonl")
    guard = BudgetGuard.for_backend("mock", None)

    def req(rid):
        return TaskRequest(project="p", scene="s", level=1, request_id=rid, task="atlasGenerate", body={"r": rid},
                           credits_est=100.0, price_known=False, profile="mock", backend="mock")

    a = req("L1-G0000")
    j.append(state="submitted", op_id="op-gone", **a.line_fields(a.key))  # its operation expired on the server
    with pytest.raises(RunStopped, match="expired, charge unknown"):
        client.run_task(j, a, guard)
    assert j.last_by_key()[a.key]["state"] == "expired" and spent_credits(j.last_by_key().values()) == 100.0
    res = client.run_task(j, a, guard, retry_failed=True)  # later runs: held, no POST, no new key
    assert res.line["state"] == "expired" and sum(mock.posts_by_task.values()) == 0
    b = req("L1-G0001")
    j.append(state="submitted", op_id="op-gone-2", **b.line_fields(b.key))
    with pytest.raises(RunStopped, match="expired, charge unknown"):  # the resume poll (m1) finds it too
        client.settle_submitted(j)
    assert j.last_by_key()[b.key]["state"] == "expired"


# ---------------------------------------------------------------- m6: error texts carry no key

def test_m6_client_errors_are_scrubbed_of_the_key_and_its_format():
    import httpx

    from gigasplat.api.client import AtlasError, TransientError

    key, other = "wlt_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6", "wlt_" + "Z" * 32  # other: same format, not ours

    def echo(request):  # a proxy or server that echoes request headers into the error body
        status = 500 if request.url.path.endswith(":wait") else 400
        return httpx.Response(status, text=f"bad header WLT-Api-Key: {request.headers.get('WLT-Api-Key')} or {other}")

    client = AtlasClient(SecretKey(key), profile="main", transport=httpx.MockTransport(echo), sleep=lambda s: None)
    with pytest.raises(AtlasError) as e400:
        client.get_operation("op-1")
    with pytest.raises(TransientError) as e500:
        client.wait("op-1")
    for exc in (e400.value, e500.value):
        assert key not in str(exc) and other not in str(exc) and "<key>" in str(exc)


# ---------------------------------------------------------------- m4: one lock file per project

@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_m4_one_process_per_project_and_stale_locks_are_taken_over(tmp_path):
    import json
    import platform
    import subprocess
    import sys

    splats = reduced_canal(40.0, 2.0)
    mock = new_mock(splats)
    lock = tmp_path / "egypt-canal" / "run.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"pid": os.getpid(), "host": platform.node(), "started": 0}), encoding="utf-8")
    with pytest.raises(pipeline.RunError, match="project locked by pid"):  # a live run holds the project
        run_scene(hero(), work=tmp_path, mock=mock, splats=splats, until="L0")
    assert sum(mock.posts_by_task.values()) == 0
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock.write_text(json.dumps({"pid": dead.pid, "host": platform.node(), "started": 0}), encoding="utf-8")
    log = []
    res = run_scene(hero(), work=tmp_path, mock=mock, splats=splats, until="L0", log=log.append)
    assert not res.stopped and any("stale lock" in m for m in log)
    assert not lock.exists()  # released at the end


# ---------------------------------------------------------------- R4: non-finite budget

@pytest.mark.parametrize("value", ["nan", "inf"])
def test_r4_non_finite_budget_is_refused(value):
    try:
        guard = BudgetGuard.for_backend("atlas", float(value))
    except ValueError:
        return
    refused = False
    try:
        guard.check({}, scene="s", idem_key="k", est=1e12)
    except BudgetRefused:
        refused = True
    assert refused, f"--budget {value} accepted and a 1e12-credit request passes the guard"


# ---------------------------------------------------------------- R5: guards do not cover module fixtures

@pytest.fixture(scope="module")
def module_env():
    try:  # an unconnected socket: even without the guard nothing leaves the machine
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()
        opened = "opened"
    except Exception as exc:  # noqa: BLE001 - the guard's own exception class
        opened = type(exc).__name__
    return {"socket": socket.socket.__name__, "profiles": os.environ.get("GIGASPLAT_PROFILES"), "opened": opened}


def test_r5_module_fixtures_run_inside_the_guards(module_env):
    assert module_env["opened"] == "NetworkBlocked"  # a module-scoped fixture that opens a socket fails
    assert module_env["socket"] == "_GuardedSocket"
    profiles = Path(module_env["profiles"] or Path.home() / ".gigasplat" / "profiles.toml")
    assert profiles.read_text(encoding="utf-8") == ""


# ---------------------------------------------------------------- R6: the budget is granted again on every run

@pytest.mark.slow  # whole mock runs: in the -m slow run (default suite <= 45 s); unit check below runs by default
def test_r6_rerun_with_same_budget_does_not_spend_more_than_it(tmp_path):
    splats, budget = reduced_canal(40.0, 2.0), 1200.0
    mock = new_mock(splats)
    a = run_scene(hero(), work=tmp_path, mock=mock, splats=splats, budget=budget)
    if not (a.stopped and "budget" in a.stopped):
        pytest.fail(f"precondition: run 1 stops at the budget, got {a.stopped!r}")
    run_scene(hero(), work=tmp_path, mock=mock, splats=splats, budget=budget)
    spent = spent_credits(Journal(tmp_path / "egypt-canal" / "journal.jsonl").last_by_key().values())
    assert spent <= budget, f"two runs with --budget {budget:g} spent {spent:g}"
    # `gigasplat status` shows the project's spend of this profile against the budget
    assert f"credits: spent {spent:,.0f} / budget 1,200" in pipeline.status_text(a.workdir)
