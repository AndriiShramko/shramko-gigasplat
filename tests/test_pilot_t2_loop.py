"""The loop of batches (scripts/pilot/t2_loop.py) on a made-up lane in tmp. The commands are replaced by ``World``, which writes the
files the real ones write (journal, verdict, plan); everything the loop decides is real: no send without the approval, the cap, every
stop, a restart after a crash between send and check, a direction that failed twice. Nothing leaves the PC."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys
import time

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "pilot" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


L = load("t2_loop")
C = load("t2_loop_context")
pn, p1 = L.pn, L.p1
WORST = {1: 62.5, 3: 87.5}                 # quote x 1.25 of an operation with so many views


class Crash(Exception):
    """The loop's process ends here."""


def c2w(x):
    m = np.eye(4)
    m[0, 3] = x
    return m.tolist()


def camera(x):
    return p1.api_camera(p1.plan_to_rub(c2w(x), np.eye(4)), {})


def write_plan(d, request=3, ops=(("A1", "A2", "A3"), ("B1",)), at=None, **extra):
    """A plan folder: its views stand 1 m apart (or at ``at[id]``)."""
    d.mkdir(parents=True)
    ids = [x for o in ops for x in o]
    at = {x: 10.0 * request + i for i, x in enumerate(ids)} | (at or {})
    req = dict(request=request, views=ids, context=["photo"], operations=[
        dict(views=list(o), context=["photo"], judges={x: [["photo", 0.5]] for x in o}) for o in ops], **extra)
    pn.jdump(d / "requests.json", [req])
    pn.jdump(d / "tree.json", dict(frame_fix=np.eye(4).tolist(), views=[dict(id=x, c2w=c2w(at[x]), fov_h_deg=68.0) for x in ids]))
    return d


def line(rid, state, op=None, est=100.0, key=None):
    return json.dumps(dict(ts="2026-12-22T00:00:00+00:00", request_id=rid, idem_key=key or rid, state=state, op_id=op, error_code=None,
                           credits_est=est, backend="atlas", profile=pn.PROFILE, task="atlasGenerate"))


def buy(folder, request, views, at, verdicts, cost_views=None):
    """An operation bought before the loop: its folder with the cameras, the journal and the verdict."""
    folder.mkdir(parents=True)
    pn.jdump(folder / "plan.json", dict(request=request, request_id=f"old{request}", plan="x", views=[dict(name=x, view=x) for x in views]))
    pn.jdump(folder / "request.json", dict(returnDepth=True, targetCameras=[camera(at[x]) for x in views] + [{}] * (cost_views or 0)))
    (folder / "journal.jsonl").write_text(line(f"old{request}", "succeeded", "op") + "\n", encoding="utf-8")
    pn.jdump(folder / "verdict.json", dict(views=[dict(name=x, view=x, verdict=v, use_for_context=v == "pass") for x, v in zip(views, verdicts)]))


class World:
    """What the commands do. ``send``: how the next sends end; ``verdict``: view -> its verdict."""

    def __init__(self, tmp):
        self.tmp, self.calls, self.send, self.verdict = tmp, [], ["ok"], lambda v: "pass"
        self.plan, self.show, self.posts, self.rehearse = "ok", 0, [], 0

    def call(self, loop, kind, argv, cwd, log):
        argv = [str(x) for x in argv]
        opt = lambda k: argv[argv.index(k) + 1] if k in argv else None  # noqa: E731
        self.calls.append(kind)
        assert len(self.calls) < 200, "the loop does not stop"
        pathlib.Path(log).write_text(f"{kind}\n", encoding="utf-8")
        # "running" is on disk before the command starts: a crash cannot leave it unknown
        assert '"state": "running"' in (loop.home / "state.json").read_text(encoding="utf-8")
        if kind == "plan":
            if self.plan == "elsewhere":
                return 0
            if self.plan != "ok":
                pathlib.Path(log).write_text(self.plan, encoding="utf-8")
                return 3
            n = len(loop.s["cycles"])
            write_plan(pathlib.Path(opt("--out")), 2 + n, ((f"P{n}a", f"P{n}b", f"P{n}c"), (f"Q{n}",)))
            return 0
        if kind == "show":
            return self.show
        if kind == "context":
            pn.jdump(pathlib.Path(opt("--out")), dict(operations=[dict(operation=int(opt("--operation") or 0) or k, context=["photo"], added=[],
                                                                       misses=[]) for k in range(1, 9)]))
            return 0
        if kind == "rehearse":
            return self.rehearse
        n, op, plan = int(opt("--request")), int(opt("--operation") or 0) or None, pathlib.Path(opt("--plan"))
        batch = pn.batch_of(n, plan)
        d, rid = pn.req_dir(n, op, batch), pn.req_id(n, op, batch)
        req = L.Loop.one_request(plan)
        views = req["operations"][op - 1]["views"] if op else req["views"]
        jp = d / "journal.jsonl"
        if kind == "build":
            d.mkdir(parents=True, exist_ok=True)
            tree = {v["id"]: v for v in pn.jload(plan / "tree.json")["views"]}
            pn.jdump(d / "plan.json", dict(request=n, request_id=rid, operation=op, batch=batch, plan=str(plan), ops_root=str(d.parent),
                                           order=pn.send_order(req["operations"]), quote=pn.quote(len(views)),
                                           views=[dict(name=x, view=x) for x in views]))
            pn.jdump(d / "request.json", dict(returnDepth=True, targetCameras=[
                p1.api_camera(p1.plan_to_rub(tree[x]["c2w"], np.eye(4)), {}) for x in views]))
            pn.jdump(d / "quote.json", pn.quote(len(views)))
        elif kind == "send":
            assert "--paid-send" in argv and "--no-after" in argv and float(opt("--budget")) == pn.jload(d / "quote.json")["cap"]
            how = self.send.pop(0) if len(self.send) > 1 else self.send[0]
            if how == "nothing":
                return 1
            est = pn.jload(d / "quote.json")["cap"]
            self.posts.append(rid)
            states = dict(ok=["submitting", "submitted", "succeeded"], crash=["submitting", "submitted", "succeeded"], cut=["submitting"],
                          rejected=["submitting", "failed"], waiting=["submitting", "submitted"], held=["submitting", "needs_check"])[how]
            with open(jp, "a", encoding="utf-8") as f:
                f.writelines(line(rid, s, "op" if s in ("submitted", "succeeded") else None, est) + "\n" for s in states)
            if how == "crash":
                raise Crash
            return 0 if how == "ok" else 1
        elif kind == "check":
            if p1.journal_lines(jp)[-1]["state"] == "submitted":          # the free GETs settle it
                with open(jp, "a", encoding="utf-8") as f:
                    f.write(line(rid, "succeeded", "op", pn.jload(d / "quote.json")["cap"]) + "\n")
            pn.jdump(d / "verdict.json", dict(views=[dict(name=x, view=x, verdict=self.verdict(x), checked_ok=self.verdict(x) == "pass",
                                                          use_for_context=self.verdict(x) == "pass") for x in views]))
        return 0


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = World(tmp_path)
    monkeypatch.setattr(pn, "PILOT", tmp_path / "pilot")
    monkeypatch.setattr(L.Loop, "call", lambda self, *a: world.call(self, *a))
    monkeypatch.setattr(L.Loop, "wait_ram", lambda self: 0.0)
    monkeypatch.setenv("GIGASPLAT_KEY_ENV", "NO_SUCH_KEY_IN_TESTS")
    world.home = tmp_path / "home"
    world.first = write_plan(tmp_path / "plans" / "plan_x")
    return world


def loop(w, cycles=1, **kw):
    return L.Loop(w.home, "x/plan.py", "x/show.py", w.first, cycles, **kw)


def approve(w, cap=1e5, **extra):
    pn.jdump(w.home / "approval.json", dict(dict(cap_total=cap, words="a test"), **extra))


# --------------------------------------------------------------------------------------------- money
def test_no_approval_no_send(w):
    assert loop(w).go() == "approval"
    assert w.posts == [] and "send" not in w.calls and w.calls == ["show", "rehearse", "build"]        # what is free is ready and shown
    s = pn.jload(w.home / "state.json")
    assert "cap_total" in s["stop"]["todo"] and "150 at worst" in s["stop"]["todo"]
    for bad in (dict(cap=0), dict(cap="9000"), dict(cap=True), dict(words=" "), dict(mock=True)):
        approve(w, **bad)
        assert loop(w).go() == "approval" and w.posts == [], bad
    (w.home / "approval.json").write_text("yes", encoding="utf-8")
    assert loop(w).go() == "approval" and w.posts == []
    approve(w)
    assert loop(w).go() == "done"
    assert len(w.posts) == 2 and w.calls.count("build") == 2 and w.calls.count("show") == 2      # nothing done twice


def test_approval_is_read_before_every_send(w):
    approve(w)
    w.send = ["crash", "ok"]
    with pytest.raises(Crash):
        loop(w).go()
    (w.home / "approval.json").unlink()                    # taken back between two operations
    assert loop(w).go() == "approval" and len(w.posts) == 1


def test_cap_counts_what_was_spent_before(w):
    approve(w, 1390 + WORST[3] - 0.5)
    assert loop(w).go() == "cap" and w.posts == []         # 1,390 before the loop, though this lane has no journal of it
    approve(w, 1390 + WORST[3])
    assert loop(w).go() == "cap" and len(w.posts) == 1     # the first operation fits, the second is over
    approve(w, 1390 + WORST[3] + WORST[1] - 0.5)
    assert loop(w).go() == "cap" and len(w.posts) == 1     # the first one counts at its worst case (87.5), not at 70
    approve(w, 1390 + WORST[3] + WORST[1])
    assert loop(w).go() == "done" and len(w.posts) == 2


def test_cap_reads_the_journals_of_the_lane(w):
    buy(pn.PILOT / "t2_p1" / "p1", 1, ["a"], dict(a=500.0), ["pass"], cost_views=199)      # 50 + 199 x 10 = 2,040
    (pn.PILOT / "t2_p2" / "p2").mkdir(parents=True)
    doubt = pn.PILOT / "t2_p2" / "p2" / "journal.jsonl"
    doubt.write_text(line("other", "submitting", est=300.0) + "\n", encoding="utf-8")      # maybe paid: at its booked worst
    approve(w, 2340 + WORST[3] - 0.5)
    assert loop(w).go() == "cap" and w.posts == []
    approve(w, 2340 + WORST[3])
    assert loop(w).go() == "cap" and len(w.posts) == 1


def test_no_key_name_no_send(w, monkeypatch):
    monkeypatch.delenv("GIGASPLAT_KEY_ENV")
    approve(w)
    assert loop(w).go() == "step" and w.posts == []


# --------------------------------------------------------------------------------------------- stops
def test_planner_finds_nothing(w):
    approve(w)
    w.plan = "no view above the limit\ngigasplat memguard: exit 3, limit 2.50 GB\n"
    assert loop(w, 0).go() == "nothing"
    s = pn.jload(w.home / "state.json")
    assert "no view above the limit" in s["stop"]["why"] and len(w.posts) == 2
    w.plan = "gigasplat memguard: x: only 0.5 GB of RAM free, need 1.5 GB\n"               # the guard's refusal is 3 as well
    assert loop(w, 0).go() == "step"
    w.plan = "ok"
    assert loop(w, 2).go() == "done" and len(w.posts) == 4


def test_a_plan_that_is_not_there_is_asked_for_again(w, monkeypatch):
    approve(w)
    w.plan = "elsewhere"
    assert loop(w, 2).go() == "step" and w.calls.count("plan") == 1
    w.plan = "ok"
    assert loop(w, 2).go() == "done" and w.calls.count("plan") == 2
    monkeypatch.chdir(w.tmp)
    assert L.Loop("home").home == (w.tmp / "home").resolve()           # the commands get whole paths


def test_two_bad_batches_in_a_row(w):
    approve(w)
    w.verdict = lambda v: "pass" if v in ("A1", "P2a") else "fail" if v[-1] in "a2" else "unchecked"
    assert loop(w, 0).go() == "bad"                        # 1 of 4 accepted twice, failed and unchecked count alike
    assert w.calls.count("plan") == 1 and len(w.posts) == 4
    assert loop(w, 0).go() == "bad" and w.calls.count("plan") == 1
    assert loop(w, 3).go(reviewed=True) == "done" and w.calls.count("plan") == 2


def test_half_or_one_bad_batch_goes_on(w):
    approve(w)
    w.verdict = lambda v: "pass" if v in ("A1", "A2", "P2a", "P2b") else "fail"
    assert loop(w, 3).go() == "done"                       # 2 of 4 twice (not more than half), then 0 of 4 once
    s = pn.jload(w.home / "state.json")
    assert [c["bad_share"] for c in s["cycles"]] == [0.5, 0.5, 1.0]


@pytest.mark.parametrize("how, code", [("rejected", "api"), ("cut", "unknown"), ("held", "unknown")])
def test_error_or_unknown_send_state_stops_for_good(w, how, code):
    approve(w)
    w.send = [how, "ok"]
    assert loop(w).go() == code and len(w.posts) == 1
    assert loop(w).go() == code and len(w.posts) == 1      # run again: not sent again
    assert w.calls.count("send") == 1 and "check" not in w.calls


def test_send_that_posted_nothing_goes_out_next_time(w):
    approve(w)
    w.send = ["nothing", "ok"]
    assert loop(w).go() == "api" and w.posts == []
    assert loop(w).go() == "done" and len(w.posts) == 2 and w.calls.count("build") == 3


def test_disk(w, monkeypatch):
    approve(w)
    monkeypatch.setattr(L, "free_gb", lambda p: 9.9)
    assert loop(w).go() == "disk" and w.calls == []
    monkeypatch.setattr(L, "free_gb", lambda p: 10.1)
    assert loop(w).go() == "done"


def test_failed_step_stops_and_continues(w, monkeypatch):
    approve(w)
    real = World.call
    monkeypatch.setattr(World, "call", lambda self, lp, kind, *a: real(self, lp, kind, *a) or (1 if kind == "check" else 0))
    assert loop(w).go() == "step" and len(w.posts) == 1
    monkeypatch.setattr(World, "call", real)
    assert loop(w).go() == "done" and len(w.posts) == 2


def test_failed_show_is_only_logged(w):
    approve(w)
    w.show = 1
    assert loop(w).go() == "done" and w.calls.count("show") == 2
    assert "show_plan: " in (log := (w.home / "log.txt").read_text(encoding="utf-8")) and "FAILED (exit 1)" in log


# --------------------------------------------------------------------------------------------- restarts
def test_crash_between_send_and_check(w):
    approve(w)
    w.send = ["crash", "ok"]
    with pytest.raises(Crash):
        loop(w).go()
    s = pn.jload(w.home / "state.json")
    assert s["cycles"][0]["operations"][0]["steps"]["send"]["state"] == "running" and s["bought"] == []
    assert loop(w).go() == "done"
    assert w.posts == ["t2-p3-request3-op1", "t2-p3-request3-op2"]                          # one POST each
    assert w.calls == ["show", "rehearse", "build", "send", "check", "context", "build", "send", "check", "show"]
    s = pn.jload(w.home / "state.json")
    assert s["bought"] == [str(pn.PILOT / "t2_p3" / f"p3_o{k}") for k in (1, 2)]
    assert all((pathlib.Path(d) / "verdict_v2.json").exists() for d in s["bought"])


def test_broken_wait_is_fetched_not_sent(w):
    approve(w)
    w.send = ["waiting", "ok"]
    assert loop(w).go() == "api" and len(w.posts) == 1
    assert loop(w).go() == "done" and len(w.posts) == 2


def test_one_loop_at_a_time(w):
    approve(w)
    lock = L.Lock(w.home / "loop.lock")
    assert loop(w).go() == "busy" and w.calls == []
    lock.free()
    assert loop(w).go() == "done"


@pytest.mark.skipif(sys.platform != "win32", reason="the check for a live command uses the file sharing rules of Windows")
def test_a_live_command_of_an_earlier_run_is_seen(tmp_path):
    log = tmp_path / "x.log"
    with open(log, "wb") as f:
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=f)
    try:
        assert L.in_use(log)
    finally:
        p.kill()
        p.wait()
    for _ in range(50):
        if not L.in_use(log):
            break
        time.sleep(0.1)
    assert not L.in_use(log) and log.exists()


# --------------------------------------------------------------------------------------------- the rules on directions
def test_direction_that_failed_twice_is_dropped(w):
    at = dict(old1=30.0, x=77.0, old2=30.02, once=31.0, B1=33.0)                            # the plan's A1 stands at 30, A2 at 31
    buy(pn.PILOT / "t2_p1" / "p1", 1, ["old1", "x"], at, ["fail", "pass"])
    buy(pn.PILOT / "t2_p2" / "p2", 2, ["old2", "once"], at, ["fail", "fail"])
    approve(w)
    assert loop(w).go() == "done"
    s = pn.jload(w.home / "state.json")
    assert [(x["view"], "failed twice" in x["why"]) for x in s["dropped"]] == [("A1", True)]
    c = s["cycles"][0]
    assert c["views"] == 3 and [o["views"] for o in c["operations"]] == [2, 1] and c["plan"] != str(w.first)
    sent = [v["view"] for d in s["bought"] for v in pn.jload(pathlib.Path(d) / "plan.json")["views"]]
    assert sent == ["A2", "A3", "B1"]
    assert "A1" in (w.first / "requests.json").read_text(encoding="utf-8")                  # the planner's folder stays as it is


def test_unchecked_view_needs_a_judge(w):
    at = dict(u1=30.0, u2=31.0, u3=32.0)
    buy(pn.PILOT / "t2_p1" / "p1", 1, ["u1", "u2", "u3"], at, ["unchecked"] * 3)
    r = pn.jload(w.first / "requests.json")
    r[0]["rebuy"] = ["A1", "A2"]                           # A3 is not asked for, A2 has no judge
    r[0]["operations"][0]["judges"]["A2"] = []
    pn.jdump(w.first / "requests.json", r)
    approve(w)
    assert loop(w).go() == "done"
    s = pn.jload(w.home / "state.json")
    assert [x["view"] for x in s["dropped"]] == ["A2", "A3"] and s["cycles"][0]["views"] == 2


def test_plan_with_nothing_left(w):
    at = {x: 30.0 + i for i, x in enumerate(("A1", "A2", "A3", "B1"))}
    for n in (1, 2):
        buy(pn.PILOT / f"t2_p{n}" / f"p{n}", n, list(at), at, ["fail"] * 4)
    approve(w)
    assert loop(w).go() == "nothing" and w.posts == []


# --------------------------------------------------------------------------------------------- a batch sent by hand
def files(d):
    return {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in d.rglob("*") if p.is_file()}


def sent_by_hand(w):
    """Both operations of the first plan went out before there was a loop; its journals say 2,040 + 70 + 50 by the rate card."""
    buy(pn.PILOT / "t2_p1" / "p1", 1, ["a"], dict(a=500.0), ["pass"], cost_views=199)
    approve(w)
    assert loop(w).go() == "done"
    w.home, w.calls, w.posts, w.first = w.home.parent / "home2", [], [], None
    w.home.mkdir()
    d = pn.PILOT / "t2_p3"
    for k in (1, 2):
        (d / f"p3_o{k}" / "verdict_v2.json").unlink()
    return d


def test_adopts_a_finished_batch_and_begins_with_the_plan(w):
    d = sent_by_hand(w)
    before = files(d)
    approve(w, 2160 + WORST[3] - 0.5)                      # the adopted ones count by the rate card, from their journals
    assert loop(w, adopt=d).go() == "cap" and w.posts == [] and w.calls[0] == "plan"
    approve(w, 2160 + WORST[3] + WORST[1])
    assert loop(w, adopt=d).go() == "done"
    s = pn.jload(w.home / "state.json")
    assert [c["n"] for c in s["cycles"]] == [1, 2] and s["cycles"][0]["adopted"] and w.calls.count("plan") == 1
    assert len(w.posts) == 2 and all("request4" in x for x in w.posts)
    assert [pathlib.Path(x).name for x in s["bought"]] == ["p3_o1", "p4_o1", "p4_o2"]      # t2_p3/p3_o2 is known by name (BASE)
    assert files(d) == before                              # nothing is written into the batch sent by hand


def test_an_adopted_batch_counts_as_the_first_bad_one(w):
    w.verdict = lambda v: "fail"
    d = sent_by_hand(w)
    approve(w)
    assert loop(w, 0, adopt=d).go() == "bad" and w.calls.count("plan") == 1
    w.home, w.calls = w.tmp / "home4", []
    w.home.mkdir()
    approve(w)                                             # the lead has seen it: the count begins with cycle 2
    assert loop(w, 0, adopt=d).go(reviewed=True) == "bad" and w.calls.count("plan") == 2
    assert pn.jload(w.home / "state.json")["reviewed"] == 1


def test_an_unfinished_batch_is_not_adopted(w):
    d = sent_by_hand(w)
    approve(w)
    (d / "p3_o2" / "verdict.json").unlink()
    for i, kw in enumerate((dict(adopt=d), {}, dict(adopt=w.tmp / "pilot" / "t2_p9"))):     # nor is a plan made over it
        w.home = w.tmp / f"other{i}"
        w.home.mkdir()
        assert loop(w, **kw).go() == "step" and w.calls == []


def test_first_operation_of_a_batch_is_rehearsed(w):
    approve(w)
    w.rehearse = 1
    assert loop(w).go() == "step" and w.posts == []
    w.rehearse = 0
    assert loop(w, 2).go() == "done" and w.calls.count("rehearse") == 3 and len(w.posts) == 4


# --------------------------------------------------------------------------------------------- a plan partly sent by hand
def by_hand(w):
    """Operation 1 of the first plan goes out and is checked, then the loop starts with no state of its own."""
    approve(w, 1390 + WORST[3])
    assert loop(w).go() == "cap" and len(w.posts) == 1
    w.home, w.calls = w.home.parent / "home2", []
    w.home.mkdir()
    approve(w)


def test_goes_on_with_a_plan_partly_sent_by_hand(w):
    by_hand(w)
    assert loop(w).go() == "done"
    assert w.posts == ["t2-p3-request3-op1", "t2-p3-request3-op2"] and w.calls.count("check") == 1
    s = pn.jload(w.home / "state.json")
    assert [pathlib.Path(d).name for d in s["bought"]] == ["p3_o1", "p3_o2"] and s["cycles"][0]["counts"]["views"] == 4


def test_rules_on_the_rest_of_a_plan_partly_sent(w):
    at = dict(b=33.0)                                      # the direction of B1, the only view that is left
    write_plan(w.tmp / "plans" / "plan_y", ops=(("A1", "A2", "A3"), ("B1",), ("D1",)))
    w.first = w.tmp / "plans" / "plan_y"
    by_hand(w)
    for n in (1, 2):
        buy(pn.PILOT / f"t2_p{n}" / f"p{n}", n, ["b"], at, ["fail"])
    assert loop(w).go() == "done"
    s = pn.jload(w.home / "state.json")
    c = s["cycles"][0]
    assert [x["view"] for x in s["dropped"]] == ["B1"] and c["views"] == 1 and c["plan"].endswith("plan_y_cut")
    assert w.posts == ["t2-p3-request3-op1", "t2-p3-request3-y-cut"]                        # nothing of operation 1 again
    assert [pathlib.Path(d).parent.name for d in s["bought"]] == ["t2_p3", "t2_p3_y-cut"]


# --------------------------------------------------------------------------------------------- the commands themselves
@pytest.mark.skipif(sys.platform != "win32", reason="starts the Python of the pilot computer")
def test_real_subprocess_and_the_planners_exit_3(tmp_path, monkeypatch):
    """The stand-in planner under the real memguard: its exit 3 and the guard's own 3 are told apart."""
    monkeypatch.setattr(pn, "PILOT", tmp_path / "pilot")
    kw = dict(plan_cmd=f"{L.STANDINS} plan --nothing", show_cmd=f"{L.STANDINS} show", ram_wait_s=0)
    assert L.Loop(tmp_path / "a", min_free_gb=0.1, **kw).go() == "nothing"
    assert L.Loop(tmp_path / "b", min_free_gb=900, **kw).go() == "step"


def test_mock_root_only_where_the_rehearsal_marked_it(tmp_path, monkeypatch):
    monkeypatch.setattr(pn, "PILOT", tmp_path / "pilot")
    (tmp_path / "pilot").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "pilot" / pn.MOCK_MARK).write_text("", encoding="utf-8")
    for d in ("pilot", "other"):
        with pytest.raises(SystemExit, match="is not the mock root"):
            pn.use_mock_root(tmp_path / d)
    (tmp_path / "other" / pn.MOCK_MARK).write_text("", encoding="utf-8")
    monkeypatch.setattr(pn, "real_client", lambda d: pytest.fail("a real client"))
    pn.use_mock_root(tmp_path / "other")
    assert pn.PILOT == (tmp_path / "other").resolve()
    with pytest.raises(SystemExit):                        # a run never continues a rehearsal's state, nor the other way round
        pn.jdump(tmp_path / "home" / "state.json", dict(mode="rehearse"))
        L.Loop(tmp_path / "home")


def test_context_command_knows_the_loops_batches(tmp_path):
    real, mock = tmp_path / "pilot", tmp_path / "mock"
    new = real / "t2_p4" / "p4_o1"
    new.mkdir(parents=True)
    pn.jdump(new / "plan.json", dict(plan=str(tmp_path / "plan_c02")))
    pn.jdump(tmp_path / "state.json", dict(bought=[str(real / "t2_p1" / "p1"), str(new)]))
    base = ((real / "t2_p1" / "p1", "tree1"),)
    assert C.bought_all(base, tmp_path / "state.json", real) == (*base, (new, tmp_path / "plan_c02" / "tree.json"))
    assert C.bought_all(base, None, real, mock) == ((mock / "t2_p1" / "p1", "tree1"),)
