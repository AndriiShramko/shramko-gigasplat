"""The loop of «тест 2»: batches back to back without a model in between (contract of 22.12.2026, docs/wip/pilot-run.md "L1").

  run       plan -> show -> (context, build, send, check) per operation -> show -> the next cycle. --adopt DIR: a batch that was
            sent by hand and is finished (work/pilot/t2_p3_l) is cycle 1, the loop begins with the plan of cycle 2 and writes nothing
            into that folder; or --first-plan DIR: a plan that exists is cycle 1 and the loop sends it
  rehearse  the same loop on the mock: a copy of work/pilot in work/pilot/loop_rehearsal, 3 cycles, stand-ins for the plan and the
            show commands; nothing leaves the PC
  status    where the loop is, what it spent, how long each step takes (reads only)

Every step is a command that exists, run as a subprocess in its own worktree under ``gigasplat/memguard.py``:
  plan      walk-plan ``t2_plan_next.py --out DIR --max-views 27`` (--plan-cmd): exit 0 = a batch, 3 = nothing worth buying
  show      growth-tree-360-blend ``t2_show_batch.py --plan DIR [--bought DIR ...] --shots DIR`` (--show-cmd); a failure is logged only
  context   ``t2_loop_context.py`` (walk-plan's ``t2_ops_context.py`` with the batches of this loop), before every operation but the first
  rehearse  ``t2_pn.py rehearse`` (the paid command on the mock transport), the first operation of a batch only
  build, send, check   ``t2_pn.py build`` / ``send --paid-send --no-after`` / ``after``

Files (not in git) in ``work/pilot/loop/``: state.json (written after every step; "bought" = the checked operation folders of this loop,
read by the plan and context commands; its path is also in the variable GIGASPLAT_T2_LOOP_STATE of every command), log.txt, logs/,
plans/, contexts/, shots/, approval.json (``{"cap_total": N, "words": "..."}``, written by the lead after the maintainer's yes; this
script only reads it, before every send).

Money: cap_total is a total over the lane. Before every send: rate-card cost of everything the loop did not send itself, from the
journals (at least SPENT_BEFORE), + the worst case (quote x 1.25) of every operation the loop sent + that of the next one <= cap_total.

Never sent twice: the runner's journal gets its line before the POST. A send is made only when the journal has no line of that
operation; submitted or succeeded: only the check (free GETs) runs; anything in between stops the loop. ``run`` again continues
from state.json after a stop or a crash; steps that are done are not run again.

Rules: a direction that failed twice is taken out of the plan, an unchecked one too unless the plan asks for it and gives it a judge
(a cut copy of the plan goes out, the planner's own stays). Frames that are not accepted and holdouts are refused by the runner.

Stops (exit code): approval 4, cap 5, two bad batches in a row 6 (go on with --reviewed), API error 7, unknown send state 8, disk 9,
nothing worth buying 3, a step that failed 1, another loop is running 10. 0 = --max-cycles done.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_pn as pn  # noqa: E402  (the runner: folders, order, quotes, journals)

p1, jload = pn.p1, pn.jload
ROOT, PY = pn.ROOT, pn.PY
WT = pathlib.Path("C:/dev/gigasplat-wt")
WALK = WT / "walk-plan"
PLAN_CMD = str(WALK / "scripts" / "proto" / "t2_plan_next.py")
SHOW_CMD = str(WT / "growth-tree-360-blend" / "scripts" / "proto" / "t2_show_batch.py")
PLAN_L = WALK / "work" / "t2" / "plan_l"
LOOP, REHEARSAL = ROOT / "work" / "pilot" / "loop", ROOT / "work" / "pilot" / "loop_rehearsal"
RUNNER, STANDINS, CONTEXT = HERE / "t2_pn.py", HERE / "t2_loop_standins.py", HERE / "t2_loop_context.py"
STATE_ENV = "GIGASPLAT_T2_LOOP_STATE"
BASE = ("t2_p1/p1", "t2_p1/draft", "t2_p2/p2", "t2_p3/p3_o2")   # bought before the loop: the other commands know them by name
SPENT_BEFORE = 1390.0                      # credits by the rate card before the loop (22.12.2026): a floor when journals are missing
MIN_DISK_GB, MAX_VIEWS, BAD_SHARE, FAILED_MAX = 10, 27, 0.5, 2
GB = 1024 ** 3
EXIT = dict(done=0, step=1, nothing=3, approval=4, cap=5, bad=6, api=7, unknown=8, disk=9, busy=10)
TIMEOUT = dict(plan=1800, show=300, context=900, build=600, rehearse=900, send=3600, check=1800)


class Stop(Exception):
    def __init__(self, code, why, todo=""):
        super().__init__(why)
        self.code, self.why, self.todo = code, why, todo


# --------------------------------------------------------------------------------------------- small tools
def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def free_gb(path):
    return shutil.disk_usage(path).free / GB


def fresh(folder, name, suffix=""):
    """A path in ``folder`` that does not exist yet: name, name_2, name_3 .."""
    p, i = pathlib.Path(folder) / f"{name}{suffix}", 1
    while p.exists():
        i += 1
        p = pathlib.Path(folder) / f"{name}_{i}{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def text(log):
    return pathlib.Path(log).read_text(encoding="utf-8", errors="replace") if pathlib.Path(log).exists() else ""


def last_words(log, n=1):
    x = [s.strip() for s in text(log).splitlines() if s.strip() and "gigasplat memguard: exit" not in s]
    return " / ".join(x[-n:])[-400:] or "no output"


def in_use(log):
    """Some process still has the step's log open (its output goes there): the command of an earlier run is alive. Windows
    refuses to rename a file that is open; the whole process tree of the step holds it."""
    log = pathlib.Path(log)
    if not log.exists():
        return False
    try:
        os.replace(log, f"{log}.free")
        os.replace(f"{log}.free", log)
        return False
    except PermissionError:
        return True


def command(value):
    """A --plan-cmd / --show-cmd value (a script, or a script with arguments) -> (argv, the worktree it belongs to)."""
    argv = [value] if pathlib.Path(value).exists() else shlex.split(value.replace("\\", "/"))
    script = pathlib.Path(argv[0]).resolve()
    root = next((p for p in script.parents if (p / ".git").exists()), script.parent)
    return [PY, "-X", "utf8", str(script), *argv[1:]], root


class Lock:
    """One loop at a time; the system frees the lock when the process ends, however it ends."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, "a+b")  # noqa: SIM115
        self.f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise Stop("busy", f"another loop holds {path}") from None

    def free(self):
        self.f.close()


# --------------------------------------------------------------------------------------------- the loop
class Loop:
    def __init__(self, home, plan_cmd=PLAN_CMD, show_cmd=SHOW_CMD, first_plan=None, max_cycles=0, max_views=MAX_VIEWS,
                 mock_root=None, adopt=None, limit_gb=2.5, min_free_gb=1.5, ram_wait_s=900):
        self.home, self.mock_root = pathlib.Path(home).resolve(), mock_root      # the commands run in other folders
        self.plan_cmd, self.show_cmd = command(plan_cmd), command(show_cmd)
        self.first_plan, self.max_cycles, self.max_views, self.adopted = first_plan, max_cycles, max_views, adopt
        self.limit_gb, self.min_free_gb, self.ram_wait_s = limit_gb, min_free_gb, ram_wait_s
        self.state_file, mode = self.home / "state.json", "rehearse" if mock_root else "run"
        self.s = jload(self.state_file) if self.state_file.exists() else dict(
            version=1, mode=mode, started=now(), bought=[], dropped=[], reviewed=0, stop=None, stops=[], cycles=[])
        if self.s["mode"] != mode:
            raise SystemExit(f"{self.state_file} belongs to the mode {self.s['mode']}, not to {mode}")
        if mock_root:
            pn.use_mock_root(mock_root)

    def save(self):
        self.home.mkdir(parents=True, exist_ok=True)
        tmp = self.home / "state.json.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.s, f, indent=1, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        for i in range(50):                               # a reader may have the file open for a moment
            try:
                os.replace(tmp, self.state_file)
                return
            except PermissionError:
                if i == 49:
                    raise
                time.sleep(0.1)

    def say(self, line):
        print(line, flush=True)
        with open(self.home / "log.txt", "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{now()} {line}\n")

    # ------------------------------------------------------------------------------ one step = one command
    def call(self, kind, argv, cwd, log):
        """The command under memguard, its output in ``log``. -> exit code, None when it still runs after the time limit."""
        cmd = [PY, "-P", "-X", "utf8", str(ROOT / "gigasplat" / "memguard.py"), "--limit-gb", f"{self.limit_gb:g}", "--min-free-gb",
               f"{self.min_free_gb:g}", "--", *map(str, argv)]
        env = dict(os.environ, PYTHONUNBUFFERED="1", **{STATE_ENV: str(self.state_file)})
        if self.mock_root or kind not in ("send", "check"):
            env.pop("GIGASPLAT_KEY_ENV", None)            # only the commands that talk to World Labs learn where the key is
        with open(log, "wb") as f:                        # a file, not a pipe: a window that a command opens may outlive it
            p = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
        try:
            return p.wait(TIMEOUT[kind])
        except subprocess.TimeoutExpired:
            if kind != "send":                            # a send is never killed: its answer may be on the way
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
                p.kill()
            return None

    def disk(self):
        free = free_gb(self.home if self.home.exists() else ROOT)
        if free < MIN_DISK_GB:
            raise Stop("disk", f"{free:.1f} GB of disk free, the loop needs {MIN_DISK_GB}", "free some disk, then run again")

    def wait_ram(self):
        from gigasplat.memguard import memory_status

        t0, told = time.time(), False
        while (free := memory_status()["available"] / GB) < self.min_free_gb + 0.1 and time.time() - t0 < self.ram_wait_s:
            if not told and time.time() - t0 > 15:
                self.say(f"waiting for RAM: {free:.1f} GB free, a step needs {self.min_free_gb:g} (at most {self.ram_wait_s / 60:.0f} min)")
                told = True
            time.sleep(3)
        return round(time.time() - t0, 1)

    def step(self, rec, key, kind, name, argv, cwd, note=lambda st: ""):
        """Runs a command once and keeps its state: "running" is on disk before it starts, a done step is not run again."""
        st = rec["steps"].get(key)
        if st and st["state"] == "done":
            return st
        self.disk()
        waited = self.wait_ram()
        log = fresh(self.home / "logs", name, ".log")
        st = rec["steps"][key] = dict(state="running", log=str(log), started=now())
        self.save()
        t0 = time.perf_counter()
        code = self.call(kind, argv, cwd, log)
        st.update(state="done" if code == 0 else "failed", exit=code, s=round(time.perf_counter() - t0, 1))
        if waited > 2:
            st["waited_for_ram_s"] = waited
        self.save()
        more = note(st) if code == 0 else (f"FAILED (exit {code}{', time limit' if code is None else ''}): {last_words(log)}")
        self.say(f"{name}: {st['s']:g} s{f' (+ {waited:g} s waiting for RAM)' if waited > 2 else ''}{'; ' if more else ''}{more}")
        return st

    def must(self, st, name):
        if st["state"] != "done":
            raise Stop("step", f"{name} failed (exit {st['exit']}): {last_words(st['log'])}", f"see {st['log']}; run again continues here")

    # ------------------------------------------------------------------------------ plan and show
    def plan(self, c):
        if "operations" in c:
            return
        name = f"c{c['n']:02d}_plan"
        if c["n"] == 1 and self.first_plan:
            c["planned"], c["steps"]["plan"] = str(pathlib.Path(self.first_plan).resolve()), dict(state="done", s=0.0, given=True)
            self.say(f"{name}: given, {c['planned']}")
        elif c["steps"].get("plan", {}).get("state") != "done":
            c["planned"] = str(fresh(self.home / "plans", f"plan_c{c['n']:02d}"))
            argv, cwd = self.plan_cmd
            st = self.step(c, "plan", "plan", name, [*argv, "--out", c["planned"], "--max-views", self.max_views], cwd)
            # memguard refuses with 3 too (no RAM): only its line "exit 3" says that the planner itself ended with 3
            if st["exit"] == 3 and "gigasplat memguard: exit 3" in text(st["log"]):
                raise Stop("nothing", f"the planner found nothing worth buying: {last_words(st['log'], 3)}",
                           "run again asks the planner again")
            self.must(st, name)
        if not (pathlib.Path(c["planned"]) / "requests.json").exists():
            c["steps"].pop("plan", None)                  # the next run asks the planner again
            raise Stop("step", f"{c['planned']} has no requests.json")
        plan, gone = self.choose(pathlib.Path(c["planned"]))
        for v, why in gone.items():
            self.say(f"{name}: {v} taken out: {why}")
            self.s["dropped"].append(dict(cycle=c["n"], view=v, why=why))
        req = self.one_request(plan)
        n, ops = req["request"], pn.operations(req)
        batch = pn.batch_of(n, plan)
        rows = [dict(op=k, views=len(ops[k - 1]["views"]) if k else len(req["views"])) for k in (pn.send_order(ops) or [None])]
        if all(self.went_out(n, o["op"], batch) or gone.keys() >= set(ops[o["op"] - 1]["views"] if o["op"] else req["views"]) for o in rows):
            rows = [o for o in rows if self.went_out(n, o["op"], batch)]          # sent by hand, or nothing of the rest is left
        for o in rows:
            o.update(worst=pn.quote(o["views"])["worst"], folder=str(pn.req_dir(n, o["op"], batch)),
                     request_id=pn.req_id(n, o["op"], batch), steps={})
        # the plan is older than something that was bought (a part of it went out before the loop): its contexts are made new
        late = any((r["d"] / "journal.jsonl").stat().st_mtime > (pathlib.Path(c["planned"]) / "requests.json").stat().st_mtime
                   for r in self.bought_all() if r["line"] is not None)
        c.update(plan=str(plan), request=n, batch=batch, views=sum(o["views"] for o in rows), operations=rows, renew_first=late)
        self.save()
        self.say(f"{name}: request {n}{f' ({batch})' if batch else ''}, {c['views']} views in {len(rows)} operations "
                 f"{[o['views'] for o in rows]}, worst case {sum(o['worst'] for o in rows):g} credits")

    @staticmethod
    def one_request(plan):
        data = jload(plan / "requests.json")
        rows = data["requests"] if isinstance(data, dict) else data
        if len(rows) != 1:
            raise Stop("step", f"{plan / 'requests.json'} has {len(rows)} requests, a batch is one")
        return rows[0]

    @staticmethod
    def bought_all():
        """Every built request folder of the lane with its journal line and verdict (``pn.bought_requests``), oldest first."""
        last = max((int(p.name.split("_")[1][1:]) for p in pn.PILOT.glob("t2_p*") if p.name.split("_")[1][1:].isdigit()), default=0)
        return pn.bought_requests(last + 1)

    def sync_bought(self):
        """state.json "bought": also what was sent by hand and checked (only BASE is known to the other commands by name)."""
        base = {pn.norm(pn.PILOT / x) for x in BASE}
        for r in self.bought_all():
            if r["line"] is not None and r["line"]["state"] == "succeeded" and r["verdict"] is not None and pn.norm(r["d"]) not in base:
                self.add_bought(r["d"])                   # nothing is written into a folder the loop did not send

    def add_bought(self, d):
        if str(d) not in self.s["bought"]:
            self.s["bought"].append(str(d))

    def adopt(self, folder):
        """A finished batch that was sent by hand becomes cycle 1 (read only)."""
        base = pathlib.Path(folder).resolve()
        n = base.name.split("_")[1][1:] if base.name.startswith("t2_p") else ""
        built = pn.built_dirs(int(n), base) if n.isdigit() and pn.norm(base.parent) == pn.norm(pn.PILOT) else []
        if not built:
            raise Stop("step", f"{base} is not a batch of {pn.PILOT}: nothing to adopt")
        plan, rows, open_ = built[0][1], [], []
        by = {pl.get("operation"): (d, pl) for d, pl in built}
        for k in plan.get("order") or [None]:
            d, pl = by.get(k, (None, None))
            x = p1.sent_line(d / "journal.jsonl", pl["request_id"]) if d else None
            if x is None or x["state"] != "succeeded" or not p1.verdict_file(d).exists():
                open_.append(f"operation {k}: {'not built' if d is None else x['state'] + ', not checked' if x else 'not sent'}")
                continue
            rows.append(dict(op=k, views=len(pl["views"]), worst=pl["quote"]["worst"], folder=str(d), request_id=pl["request_id"], steps={},
                             counts=counts(d), api_s=api_seconds(d, pl["request_id"]), done=now()))
        if open_:
            raise Stop("step", f"{base.name} is not finished: {'; '.join(open_)}", "finish it by hand, then run again")
        c = dict(n=1, adopted=str(base), started=now(), steps={}, plan=plan["plan"], request=int(n), batch=plan.get("batch", ""),
                 views=sum(o["views"] for o in rows), operations=rows)
        self.s["cycles"].append(c)
        self.finish(c)

    @staticmethod
    def went_out(n, op, batch):
        return p1.sent_line(pn.req_dir(n, op, batch) / "journal.jsonl", pn.req_id(n, op, batch)) is not None

    def history(self):
        """[(view id, camera, state, request tag)] of every checked target, oldest first."""
        out = []
        for r in self.bought_all():
            rf = r["d"] / "request.json"
            cams = jload(rf).get("targetCameras", []) if rf.exists() else []
            cam = {t["view"]: cams[i] for i, t in enumerate(r["plan"]["views"]) if i < len(cams)}
            out += [(v["view"], cam.get(v["view"]), state_of(v), r["tag"]) for v in (r["verdict"] or {}).get("views", [])]
        return out

    def choose(self, plan):
        """The two rules on directions, for the operations that did not go out yet. -> (the plan folder that goes out: the
        planner's own, or a cut copy of what is left of it; {view: why it was taken out})."""
        req, tree = self.one_request(plan), jload(plan / "tree.json")
        n, batch = req["request"], pn.batch_of(req["request"], plan)
        out = [k for k in range(1, len(pn.operations(req)) + 1) if self.went_out(n, k, batch)]
        if self.went_out(n, None, batch):
            return plan, {}
        vs, hist, gone = {v["id"]: v for v in tree["views"]}, self.history(), {}
        if out:
            req["operations"] = [o for k, o in enumerate(req["operations"], 1) if k not in out]
            req["views"] = [x for o in req["operations"] for x in o["views"]]
        ops = req.get("operations") or []
        rebuy = {x for r in (req, *ops) for x in pn.flag_ids(r.get("rebuy"))}
        judged = {x for r in (req, *ops) for x, j in (r.get("judges") or {}).items() if j}
        for x in req["views"]:
            cam = p1.api_camera(p1.plan_to_rub(vs[x]["c2w"], tree["frame_fix"]), {})
            same = [h for h in hist if h[0] == x or pn.same_camera(cam, h[1])]
            failed = [h for h in same if h[2] == "failed"]
            if len(failed) >= FAILED_MAX:
                gone[x] = "this direction failed twice (" + ", ".join(f"{h[0]} in request {h[3]}" for h in failed) + ")"
            elif same and same[-1][2] == "unchecked" and not (x in rebuy and x in judged):
                gone[x] = f"it came back unchecked in request {same[-1][3]} and the plan gives it no judge"
        if not gone:
            return plan, gone
        if len(gone) == len(req["views"]) and out:
            return plan, gone                             # what went out is the whole batch
        if len(gone) == len(req["views"]):
            raise Stop("nothing", f"every view of {plan} was taken out: {gone}", "a new plan is needed")
        left = set(req["views"]) - set(gone)
        keep = lambda xs: [x for x in xs if (x if isinstance(x, str) else x.get("id") or x.get("view")) in left]  # noqa: E731
        for r in (req, *ops):
            for k in ("views", "probes", "holdout", "rebuy"):
                if isinstance(r.get(k), list):
                    r[k] = keep(r[k])
            for k in ("judges", "probe_share"):
                if isinstance(r.get(k), dict):
                    r[k] = {x: j for x, j in r[k].items() if x in left}
        if ops:
            req["operations"] = [dict(o, credits=pn.view_cost(len(o["views"]))) for o in ops if o["views"]]
            req.update(order=pn.send_order(req["operations"]), credits=sum(o["credits"] for o in req["operations"]))
            if len(req["operations"]) == 1:               # one operation left: the runner reads the request's own context
                one = req["operations"][0]
                req.update(context=one.get("context", req.get("context")),
                           rebuy=list(dict.fromkeys([*pn.flag_ids(req.get("rebuy")), *pn.flag_ids(one.get("rebuy"))])))
        out = fresh(self.home / "plans", plan.name + "_cut")  # a name of its own = a batch of its own for the runner
        out.mkdir(parents=True)
        for f in plan.iterdir():
            if f.is_file() and f.name != "requests.json":
                shutil.copyfile(f, out / f.name)
        pn.jdump(out / "requests.json", [req])
        return out, gone

    def show(self, c, key, bought=()):
        if c["steps"].get(key, {}).get("state") in ("done", "failed"):
            return
        name, (argv, cwd) = f"c{c['n']:02d}_{key}", self.show_cmd
        shots = self.home / "shots" / name
        shots.mkdir(parents=True, exist_ok=True)
        self.step(c, key, "show", name, [*argv, "--plan", c["plan"], *(["--bought", *bought] if bought else []), "--shots", shots],
                  cwd, lambda st: str(shots))

    # ------------------------------------------------------------------------------ money
    def approval(self):
        f = self.home / "approval.json"
        todo = (f"after the maintainer's yes the lead writes {f}: {{\"cap_total\": N, \"words\": \"his words\"}}; N counts everything, "
                f"the {self.spent():g} so far too; {self.ahead()}; then run again")
        if not f.exists():
            raise Stop("approval", "no approval.json: nothing is sent", todo)
        try:
            a = jload(f)
            cap, words = a["cap_total"], a["words"]
            ok = type(cap) in (int, float) and 0 < cap < 1e6 and isinstance(words, str) and words.strip()
        except (ValueError, KeyError, TypeError):
            a, ok = {}, False
        if not ok or (isinstance(a, dict) and a.get("mock") and not self.mock_root):
            raise Stop("approval", f"{f} is not an approval (cap_total a number, words his words): nothing is sent", todo)
        return float(cap)

    def spent(self):
        """Rate-card cost of what was bought outside the loop, at least SPENT_BEFORE, + the worst case of what the loop sent."""
        mine = {pn.norm(o["folder"]) for c in self.s["cycles"] for o in c.get("operations", []) if "send" in o["steps"]}
        before, loop, card = 0.0, 0.0, pn.rate_card()
        for jp in sorted(pn.PILOT.glob("t2_*/*/journal.jsonl")):
            last = {x["idem_key"]: x for x in p1.journal_lines(jp)}
            for x in last.values():
                if x.get("backend") != "atlas" or x.get("profile") != pn.PROFILE or x["state"] in ("planned", "refused") \
                        or (x["state"] == "failed" and not x.get("op_id")):
                    continue                              # nothing was charged
                if pn.norm(jp.parent) in mine:
                    loop += float(x["credits_est"])
                else:
                    before += pn.op_cost(x, jp.parent, card) if x["state"] == "succeeded" else float(x["credits_est"])
        return max(before, SPENT_BEFORE) + loop

    def ahead(self):
        left = [o["worst"] for o in self.s["cycles"][-1].get("operations", []) if not o.get("done")] if self.s["cycles"] else []
        return f"the rest of this batch is {sum(left):g} at worst (operations {left})"

    # ------------------------------------------------------------------------------ one operation
    def sent(self, o):
        """False: nothing of this operation went out. True: it did and its answer can be fetched for free. Else a stop."""
        st = o["steps"].get("send")
        if st and st["state"] == "running" and in_use(st["log"]):
            self.say(f"the send of the last run still works ({st['log']}): waiting for its end")
            t0 = time.time()
            while in_use(st["log"]):
                if time.time() - t0 > TIMEOUT["send"]:
                    raise Stop("unknown", f"the send of the last run does not end ({st['log']})", "look at that process")
                time.sleep(3)
        jp = pathlib.Path(o["folder"]) / "journal.jsonl"
        lines = [x for x in p1.journal_lines(jp) if x.get("request_id") == o["request_id"]]
        x = lines[-1] if lines else None
        if x is None or x["state"] in ("planned", "refused"):
            return False
        if x["state"] == "succeeded" or (x["state"] == "submitted" and x.get("op_id")):
            return True
        what = f"{o['request_id']}: the journal says {x['state']} (error {x.get('error_code')}, operation {x.get('op_id')}); {jp}"
        if x["state"] == "failed":
            raise Stop("api", what, "read the error; a new try is the lead's: t2_pn.py send .. --paid-send --retry-failed, then run again")
        raise Stop("unknown", what + ": it may be paid, so it is not sent again", "look it up in the account before anything else")

    def operate(self, c, o):
        name = f"c{c['n']:02d}" + (f"_o{o['op']}" if o["op"] else "")
        if not self.sent(o):
            self.context(c, o, name)
            if o is c["operations"][0]:                   # the paid command once per batch on the mock (30 s)
                self.must(self.step(o, "rehearse", "rehearse", f"{name}_rehearse", self.with_context("rehearse", c, o), ROOT,
                                    lambda st: "the paid command on the mock"), f"{name}_rehearse")
            self.build(c, o, name)
            self.send(c, o, name)
        elif o["steps"].get("send", {}).get("state") == "running":
            o["steps"]["send"]["state"] = "done"          # the loop ended while it ran; the journal has the answer
        self.check(c, o, name)

    def runner(self, stage, c, o):
        return [PY, "-X", "utf8", RUNNER, stage, "--request", c["request"], "--plan", c["plan"],
                *(["--operation", o["op"]] if o["op"] else []), *(["--mock-root", self.mock_root] if self.mock_root else [])]

    def context(self, c, o, name):
        if o["op"] is None or (o is c["operations"][0] and not c.get("renew_first")):
            return
        if o["steps"].get("context", {}).get("state") != "done":
            o["context_file"] = str(fresh(self.home / "contexts", name, ".json"))
        ops_dir = pathlib.Path(o["folder"]).parent
        self.must(self.step(o, "context", "context", f"{name}_context",
                            [PY, "-X", "utf8", CONTEXT, "--plan", c["plan"], "--request", c["request"], "--ops", ops_dir, "--out",
                             o["context_file"], *(["--pilot", self.mock_root] if self.mock_root else [])], WALK,
                            lambda st: context_note(o)), f"{name}_context")

    def build(self, c, o, name):
        self.must(self.step(o, "build", "build", f"{name}_build", self.with_context("build", c, o), ROOT,
                            lambda st: f"{o['views']} views, worst case {self.worst(o):g} credits"), f"{name}_build")

    def with_context(self, stage, c, o):
        return [*self.runner(stage, c, o), *(["--context-file", o["context_file"]] if o.get("context_file") else [])]

    @staticmethod
    def worst(o):
        return float(jload(pathlib.Path(o["folder"]) / "quote.json")["cap"])

    def send(self, c, o, name):
        self.disk()
        cap, spent, o["worst"] = self.approval(), self.spent(), self.worst(o)
        if spent + o["worst"] > cap:
            raise Stop("cap", f"{spent:g} spent + {o['worst']:g} at worst for {name} is over the cap of {cap:g} credits",
                       f"{self.ahead()}; a higher cap_total is the maintainer's word, then run again")
        if not self.mock_root and not os.environ.get("GIGASPLAT_KEY_ENV"):
            raise Stop("step", "GIGASPLAT_KEY_ENV does not name the variable that holds the key: nothing is sent", "set it, run again")
        st = self.step(o, "send", "send", f"{name}_send", [*self.runner("send", c, o), "--paid-send", "--no-after", "--budget",
                                                           f"{o['worst']:g}"], ROOT,
                       lambda st: f"spent {spent:g} -> {self.spent():g} of {cap:g} (loop at worst case)")
        if st["exit"] is None:
            raise Stop("unknown", f"{name}_send still runs after {TIMEOUT['send']} s", "run again: it waits for the answer")
        if not self.sent(o):                              # nothing in the journal = nothing was posted
            for k in ("context", "build"):
                o["steps"].pop(k, None)                   # the next run makes them new
            self.save()
            raise Stop("api", f"{name}_send stopped before anything was posted: {last_words(st['log'])}", f"see {st['log']}; run again")
        if st["exit"] != 0 and self.last_state(o) != "succeeded":
            raise Stop("api", f"{name} is submitted, the wait for it broke: {last_words(st['log'])}",
                       "run again: the check fetches the answer with free GETs")

    @staticmethod
    def last_state(o):
        return [x for x in p1.journal_lines(pathlib.Path(o["folder"]) / "journal.jsonl") if x["request_id"] == o["request_id"]][-1]["state"]

    def check(self, c, o, name):
        d = pathlib.Path(o["folder"])
        hand = not o["steps"] and p1.verdict_file(d).exists()
        if hand:
            self.say(f"{name}: sent and checked before the loop; {counts_line(counts(d))}")
        else:
            st = self.step(o, "check", "check", f"{name}_check", self.runner("after", c, o), ROOT, lambda st: counts_line(counts(d)))
            self.must(st, f"{name}_check")
            if not (d / "verdict_v2.json").exists():      # the contract's name of the verdicts that count; ``after`` keeps it
                shutil.copyfile(d / "verdict.json", d / "verdict_v2.json")
        self.add_bought(d)
        o.update(counts=counts(d), api_s=0.0 if hand else api_seconds(d, o["request_id"]), done=now())
        self.save()

    # ------------------------------------------------------------------------------ cycles
    def finish(self, c):
        c["counts"] = {k: sum(o["counts"][k] for o in c["operations"]) for k in ("views", "accepted", "failed", "unchecked")}
        c["bad_share"] = round((c["counts"]["failed"] + c["counts"]["unchecked"]) / c["counts"]["views"], 3)
        t = [st.get("s", 0.0) for r in (c, *c["operations"]) for st in r["steps"].values()]
        api = sum(o["api_s"] for o in c["operations"])
        c.update(steps_s=round(sum(t), 1), api_s=round(api, 1), done=now())
        self.save()
        self.say(f"cycle {c['n']}: " + (f"adopted, {c['adopted']}" if c.get("adopted") else f"{c['steps_s'] / 60:.1f} min (World Labs "
                 f"{api / 60:.1f}, ours {(c['steps_s'] - api) / 60:.1f})") + f"; {counts_line(c['counts'])}; spent {self.spent():g}")

    def streak(self):
        done = [c for c in self.s["cycles"] if c.get("done") and c["n"] > self.s["reviewed"]]
        if len(done) >= 2 and all(c["bad_share"] > BAD_SHARE for c in done[-2:]):
            raise Stop("bad", "more than half failed or unchecked in two batches in a row: "
                       + "; ".join(f"cycle {c['n']}: {counts_line(c['counts'])}" for c in done[-2:]),
                       "look at them; run --reviewed goes on")

    def nothing_open(self):
        """A paid operation without a verdict would be missing in the plan and in the checks: the loop does not plan over it."""
        gap = [r["tag"] for r in self.bought_all() if r["line"] is not None and (r["line"]["state"] != "succeeded" or r["verdict"] is None)]
        if gap:
            raise Stop("step", f"request {', '.join(gap)} is sent but not checked", "finish it (t2_pn.py after, free), then run again")

    def cycles(self, reviewed=False):
        if self.adopted and not self.s["cycles"]:
            self.adopt(self.adopted)
        if reviewed:
            self.s["reviewed"] = max([c["n"] for c in self.s["cycles"] if c.get("done")], default=0)
        while True:
            c = self.s["cycles"][-1] if self.s["cycles"] else None
            if c is None or c.get("done"):
                self.streak()
                if self.max_cycles and sum(not x.get("adopted") for x in self.s["cycles"]) >= self.max_cycles:
                    return
                self.nothing_open()
                c = dict(n=len(self.s["cycles"]) + 1, started=now(), steps={})
                self.s["cycles"].append(c)
                self.save()
            self.disk()
            self.plan(c)
            self.show(c, "show_plan")
            for o in c["operations"]:
                if not o.get("done"):
                    self.operate(c, o)
            self.show(c, "show_result", [o["folder"] for o in c["operations"]])
            self.finish(c)

    def go(self, reviewed=False):
        """-> the word of the end ("done" or the stop's code)."""
        try:
            lock = Lock(self.home / "loop.lock")
        except Stop as e:
            print(f"STOP {e.code}: {e.why}")
            return e.code
        try:
            self.s["stop"] = None
            self.sync_bought()
            self.save()
            try:
                self.cycles(reviewed)
            except Stop as e:
                stop = e
            except SystemExit as e:                       # a refusal of the runner's own functions
                stop = Stop("step", str(e))
            else:
                self.say(f"done: {len(self.s['cycles'])} cycles")
                return "done"
            self.s["stop"] = dict(code=stop.code, why=stop.why, todo=stop.todo, at=now())
            self.s["stops"].append(self.s["stop"])
            self.save()
            self.say(f"STOP {stop.code}: {stop.why}" + (f"\n  next: {stop.todo}" if stop.todo else ""))
            return stop.code
        finally:
            lock.free()


# --------------------------------------------------------------------------------------------- reading results
def state_of(v):
    ok = v.get("checked_ok", v.get("use_for_context"))
    return "accepted" if ok else "unchecked" if v["verdict"] == "unchecked" else "failed"


def counts(d):
    s = [state_of(v) for v in jload(p1.verdict_file(d))["views"]]
    return dict(views=len(s), **{k: s.count(k) for k in ("accepted", "failed", "unchecked")})


def counts_line(n):
    return f"{n['accepted']} of {n['views']} accepted, {n['failed']} failed, {n['unchecked']} unchecked"


def context_note(o):
    x = next(r for r in jload(o["context_file"])["operations"] if r["operation"] == o["op"])
    miss = [m["view"] for m in x["misses"]]
    return f"{len(x['added'])} of {len(x['context'])} frames are new" + (f"; the rule is not met for {miss}" if miss else "")


def api_seconds(d, rid):
    """From the POST to the answer, by the journal."""
    ts = [datetime.datetime.fromisoformat(x["ts"].replace("Z", "+00:00")) for x in p1.journal_lines(pathlib.Path(d) / "journal.jsonl")
          if x["request_id"] == rid and x["state"] in ("submitting", "submitted", "succeeded")]
    return round((ts[-1] - ts[0]).total_seconds(), 1) if ts else 0.0


def times(s):
    """[(kind of step, count, mean s, longest s)] over the finished steps."""
    got = {}
    for c in s["cycles"]:
        for r in (c, *c.get("operations", [])):
            for k, st in r["steps"].items():
                if "s" in st and not st.get("given"):
                    got.setdefault(k, []).append(st["s"])
    order = ["plan", "show_plan", "context", "rehearse", "build", "send", "check", "show_result"]
    return [(k, len(got[k]), sum(got[k]) / len(got[k]), max(got[k])) for k in order if k in got]


def status(home):
    f = pathlib.Path(home) / "state.json"
    if not f.exists():
        print(f"no loop yet ({f})")
        return
    s = jload(f)
    print(f"{s['mode']} since {s['started']}: {len(s['cycles'])} cycles, {len(s['bought'])} operations bought and checked, "
          f"{len(s['dropped'])} views taken out of plans")
    for c in s["cycles"]:
        ops = c.get("operations", [])
        run = [f"{k} {st['state']}" for r in (c, *ops) for k, st in r["steps"].items() if st["state"] == "running"]
        print(f"cycle {c['n']}: {sum(bool(o.get('done')) for o in ops)} of {len(ops)} operations, {c.get('views', '?')} views"
              + (f"; {counts_line(c['counts'])}; {c['steps_s'] / 60:.1f} min, World Labs {c['api_s'] / 60:.1f}" if c.get("done") else "")
              + (f"; now {run[-1]}" if run else ""))
    for k, n, mean, top in times(s):
        print(f"  {k}: {n} x {mean:.1f} s (longest {top:.1f})")
    if s["stop"]:
        print(f"STOP {s['stop']['code']} at {s['stop']['at']}: {s['stop']['why']}\n  next: {s['stop']['todo']}")


# --------------------------------------------------------------------------------------------- rehearsal
def copy_pilot(dst, more=()):
    """What was bought before the loop as a mock root (copies: a rehearsal cannot touch what was paid for)."""
    for x in (*BASE, *more):
        shutil.copytree(pn.PILOT / x, dst / x)
    (dst / pn.MOCK_MARK).write_text("a copy of work/pilot for the rehearsal of t2_loop.py; every send here goes to the mock\n", encoding="utf-8")


def prints(root):
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for x in BASE for p in (pathlib.Path(root) / x).rglob("*") if p.is_file()}


class Cut(Exception):
    """The made-up crash of the rehearsal."""


class CutLoop(Loop):
    def check(self, c, o, name):
        raise Cut(name)


def rehearse(a):
    home = pathlib.Path(a.home or REHEARSAL).resolve()
    if home.exists():
        if not (home / "pilot" / pn.MOCK_MARK).exists():
            raise SystemExit(f"{home} is not a folder of an earlier rehearsal: not removed")
        shutil.rmtree(home)
    real, mock, loop = pn.PILOT, home / "pilot", home / "loop"
    before = prints(real)                                 # BASE only: the lead may be sending in the lane meanwhile
    mock.mkdir(parents=True)
    taken = [pathlib.Path(a.adopt).resolve().name] if a.adopt else []
    copy_pilot(mock, [f"{x}/{d.name}" for x in taken for d in sorted((real / x).glob("p*")) if (d / "journal.jsonl").exists()])
    kw = dict(plan_cmd=a.plan_cmd or f"{STANDINS} plan", show_cmd=a.show_cmd or f"{STANDINS} show", first_plan=a.first_plan or (None if a.adopt else PLAN_L),
              adopt=mock / taken[0] if taken else None,
              max_cycles=a.max_cycles or 3, max_views=a.max_views, mock_root=mock, limit_gb=a.limit_gb, min_free_gb=a.min_free_gb)
    t0, ends = time.perf_counter(), []
    pn.PILOT = real
    ends.append(Loop(loop, **kw).go())                    # without approval.json: held before the first send
    posts0 = posts(mock, taken)
    pn.jdump(loop / "approval.json", dict(cap_total=9000, words="rehearsal on the mock, nothing is paid", mock=True))
    pn.PILOT = real
    try:
        CutLoop(loop, **kw).go()                          # cut between the first send and its check
    except Cut as e:
        ends.append(f"cut before the check of {e}")
    pn.PILOT = real
    ends.append(Loop(loop, **kw).go())
    while ends[-1] == "bad":                              # the mock shows his point world, not Atlas's pictures: most views fail
        pn.PILOT = real
        ends.append(Loop(loop, **kw).go(reviewed=True))
    s, same = jload(loop / "state.json"), prints(real) == before
    per = list(posts(mock, taken).values())
    own = [o for c in s["cycles"] if not c.get("adopted") for o in c.get("operations", [])]
    n_ops, want = len(own), sum(bool(o.get("done")) for o in own)
    ok = ends[0] == "approval" and not posts0 and ends[-1] == "done" and per == [1] * want and want == n_ops and same
    print(f"\nends: {ends}; POSTs without the approval {len(posts0)}; operations {n_ops}, POSTs per operation {sorted(set(per))}; the paid "
          f"folders unchanged: {same}; {time.perf_counter() - t0:.0f} s in all: {'PASSED' if ok else 'FAILED'}")
    status(loop)
    if not ok:
        raise SystemExit("rehearsal failed")


def posts(mock, taken=()):
    """{operation folder: lines "submitting"} of the operations the rehearsal sent (the copies were sent before)."""
    return {r: sum(x["state"] == "submitting" for x in p1.journal_lines(j)) for j in pathlib.Path(mock).glob("t2_*/*/journal.jsonl")
            for r in [j.parent.relative_to(mock).as_posix()] if r not in BASE and r.split("/")[0] not in taken}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["run", "rehearse", "status"])
    ap.add_argument("--adopt", help="a batch folder of work/pilot that was sent by hand and is finished: it is cycle 1, read only")
    ap.add_argument("--first-plan", help="an existing plan folder as cycle 1 (both only while there is no cycle 1 yet)")
    ap.add_argument("--plan-cmd", help=f"default {PLAN_CMD} (rehearse: a stand-in)")
    ap.add_argument("--show-cmd", help=f"default {SHOW_CMD} (rehearse: a stand-in)")
    ap.add_argument("--max-cycles", type=int, default=0, help="stop after this many cycles, an adopted one not counted (0 = until a stop; rehearse 3)")
    ap.add_argument("--max-views", type=int, default=MAX_VIEWS)
    ap.add_argument("--reviewed", action="store_true", help="the lead looked at the two bad batches: go on")
    ap.add_argument("--limit-gb", type=float, default=2.5, help="memory limit of every step")
    ap.add_argument("--min-free-gb", type=float, default=1.5, help="a step waits (up to 15 min) until so much RAM is free")
    ap.add_argument("--home", help="rehearse / status: another folder")
    a = ap.parse_args(argv)
    if a.stage == "status":
        return status(a.home or LOOP)
    if a.stage == "rehearse":
        return rehearse(a)
    if a.home:
        raise SystemExit("run works in work/pilot/loop only (one lane, one state)")
    plan_cmd = a.plan_cmd or PLAN_CMD
    if not pathlib.Path(command(plan_cmd)[0][3]).exists():
        print(f"note: {plan_cmd} is not there yet: the loop will stop when it needs the next plan")
    if a.first_plan and a.adopt:
        raise SystemExit("cycle 1 is either --adopt or --first-plan")
    if a.first_plan and not (pathlib.Path(a.first_plan) / "requests.json").exists():
        raise SystemExit(f"{a.first_plan} has no requests.json")
    end = Loop(LOOP, plan_cmd, a.show_cmd or SHOW_CMD, a.first_plan, a.max_cycles, a.max_views, None, a.adopt, a.limit_gb,
               a.min_free_gb).go(a.reviewed)
    sys.exit(EXIT[end])


if __name__ == "__main__":
    main()
