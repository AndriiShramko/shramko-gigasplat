"""Requests 2-4 of the paid pilot on «тест 2» (method: vault skill gigasplat/references/pilot.md): the runner of request n
of a walk plan (plan_i, later plan_j), built like request 1 (``t2_p1.py``, which stays as it is and lends its helpers).

The plan folder (``--plan``) holds requests.json (a list of dict(request, gens, views, context, ...); optional per
request ``probes`` and ``holdout``: lists of view ids, or of dicts with ``id`` / ``view``; a dict form
{"requests": [...], "probes": [...], "holdout": [...]} is read too) and tree.json (the view cameras in the planner frame
and frame_fix). Context ids map to real files: ``photo`` and ``his-NNN`` = his walk (web-import ``web_t2``), a view id
= the downloaded frame of the latest earlier request that bought it (``work/pilot/t2_p<k>/p<k>/real``). A context view
that failed its check (the request's verdict.json), is a holdout, is not bought (no earlier request sent it) or is
bought but not downloaded or checked yet is refused at build with the reason: the planner must not plan it; nothing is
dropped silently. A target that an earlier request bought and passed is refused too (no double purchase).

Prices: ``scripts/pilot/rate_card.json`` (World Labs developer rate card, 22.12.2026): a request with depth costs 50 for
the first target + 10 per further target (RGB 40 + 8); the journal books quote x 1.25 and the send cap is that worst
case (the API reports no charge). The lane spend line sums the rate-card cost of every succeeded operation in
``work/pilot/t2_*/*/journal.jsonl`` against the account's 10,000 and shows the booked caps apart as the worst case.

A request with several ``operations`` (plan_k) is sent operation by operation (``--operation k``, 1-based as the plan
lists them), the largest first: each has its own folder ``p<n>_o<k>``, journal, quote, cap and verdict. The operations do
not see each other, so an operation after the first one is built only with ``--context-file``: the contexts rebuilt from
the checked operations by ``scripts/proto/t2_ops_context.py`` (walk-plan). Refused: such a request without
``--operation``; an operation while an earlier one has no verdict; a context file made from other verdicts than those
on disk (older than a check). The checked operations count as bought requests for the contexts and the checks.

Verdict states (P5-R): an ``unchecked`` view (no full pair with any frame) is neither accepted nor failed: in no context, in no
fusion, counted on its own line. A request checked before that rule keeps its verdict.json; ``after`` writes verdict_v2.json
(and report_v2/) next to it and everything here reads that one from then on. A target with the camera or the id of an
unchecked view is refused unless the plan asks for it: ``"rebuy": [ids]`` in the request or in the operation.

A new plan for a request that is partly sent (request 3: plan_k's operation 2 went out, the rest was planned again) is a
batch of its own: ``--request 3 --plan .../plan_l`` numbers the operations from plan_l's own list and works in
``work/pilot/t2_p3_l/`` (the plan folder's name without "plan_"), with request ids of its own; what was sent from the other
plan counts as bought and can be neither sent again nor written over. With several batches every stage needs ``--plan``.

Stages (worktree root, venv python, under ``python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 --``), all with
``--request n`` (n >= 2; request 1 is ``t2_p1.py``); outputs ``work/pilot/t2_p<n>/`` (not in git):
  build     --plan DIR: p<n>/request.json (targets with depth, his prompt and fields, the next unused seed, no
            enhancePrompt; local file names), p<n>/plan.json (views with their probe / holdout flags, the context map),
            p<n>/quote.json. Refused once the journal shows the request sent.
  mock      the built body through the mock backend: upload, journal, budget guard, one POST, a resume without POST
  rehearse  --plan DIR: builds into rehearse/p<n> (the lane folder is not touched) and runs THE PAID COMMAND on the mock
            transport with a dummy key (profile t2acc3, backend atlas) on a copy of the lane journal: one POST, the same
            command again refuses, a journal resume without POST, a cap that refuses, no flag holds; then ``after``
  send      THE PAID STEP (the lead runs it): only with --paid-send, cap --budget (default the worst case);
            --retry-failed after a failure without an operation (as t2_p1); then ``after``
            rehearse --chain (operations only): the earlier operations are those of the rehearsal itself
            (``rehearse_ops/``), not the lane's: the whole order can be rehearsed before anything is sent
  after     download if needed (free GETs), cameras.json, scripts/qa/request_report.py with his frames and every
            accepted view of every earlier bought request as --earlier, p<n>/verdict.json (failed, unchecked and holdout
            views go neither to context nor to fusion); the failure rate per pair, by the place of the partner, next to
            the plan's prediction.json (``t2_pairs.py``)
The loop (``t2_loop.py``) sends with --no-after (the check is a step of its own) and rehearses with --mock-root DIR: the same
commands on a copy of work/pilot (marked by a file ``MOCK``) with the mock transport and a dummy key.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import re
import shutil
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_p1 as p1  # noqa: E402  (request 1's runner: his walk, the body helpers, journal reading, mocks)
import t2_pairs as tp  # noqa: E402  (failure rates per pair, the prediction)

ROOT = p1.ROOT
PILOT = ROOT / "work" / "pilot"
RATE_CARD = HERE / "rate_card.json"
PROFILE, KEY_ENV, ACCOUNT, PY = p1.PROFILE, p1.KEY_ENV, p1.ACCOUNT, p1.PY
TASK = "atlasGenerate"
CAP_FACTOR = 1.25                         # the journal books quote x 1.25: the hard stop (no charge is reported)
jload, jdump = p1.jload, p1.jdump


MOCK_MARK = "MOCK"                         # the file that marks a copy of work/pilot as a mock root
SAME_M, SAME_DEG = 0.05, 3.0               # two cameras this close are one direction, whatever their ids


def req_id(n, op=None, batch=""):
    return f"t2-p{n}-request{n}" + (f"-{batch}" if batch else "") + (f"-op{op}" if op else "")


def folder(n, op=None):
    return f"p{n}" + (f"_o{op}" if op else "")


def tag(n, op=None, batch=""):
    return f"{n}" + (f" ({batch})" if batch else "") + (f" operation {op}" if op else "")


def out_dir(n, batch=""):
    return PILOT / (f"t2_p{n}" + (f"_{batch}" if batch else ""))


def req_dir(n, op=None, batch=""):
    return out_dir(n, batch) / folder(n, op)


# --------------------------------------------------------------------------------------------- batches of one request
def norm(p):
    return os.path.normcase(str(pathlib.Path(p).resolve()))


def built_dirs(n, base):
    """The built folders of request n (p<n>, p<n>_o<k>) in one batch folder: [(folder, its plan.json)]."""
    return [(p, jload(p / "plan.json")) for p in sorted(pathlib.Path(base).glob(f"p{n}*"))
            if re.fullmatch(rf"p{n}(_o\d+)?", p.name) and (p / "plan.json").exists()]


def is_sent(d, plan=None):
    return p1.sent_line(d / "journal.jsonl", (plan or jload(d / "plan.json"))["request_id"]) is not None


def batches(n):
    """[(name, folder)] of request n: t2_p<n> (name ""), then t2_p<n>_<name> in the order of their first send."""
    more = []
    for p in PILOT.glob(f"t2_p{n}_*"):
        if p.is_dir():
            ts = [x["ts"] for d, _ in built_dirs(n, p) for x in p1.journal_lines(d / "journal.jsonl")[:1]]
            more.append((min(ts, default="9"), p.name.split("_", 2)[2], p))
    return [("", out_dir(n))] + [(b, p) for _, b, p in sorted(more)]


def batch_of(n, plan_dir):
    """The batch a plan folder stands for: "" while nothing of request n was sent from another plan, else a name of its own."""
    if plan_dir is None:
        named = [p.name for b, p in batches(n) if b and built_dirs(n, p)]
        if named:
            raise SystemExit(f"refused: request {n} has batches of several plans ({named} next to {out_dir(n).name}): name "
                             "the plan with --plan <dir>")
        return ""
    foreign = lambda base: [d.name for d, pl in built_dirs(n, base) if norm(pl.get("plan") or "") != norm(plan_dir)
                            and is_sent(d, pl)]  # noqa: E731
    if not foreign(out_dir(n)):
        return ""
    name = re.sub(r"[^a-z0-9]+", "-", pathlib.Path(plan_dir).resolve().name.lower().removeprefix("plan_")).strip("-")
    if foreign(out_dir(n, name)):
        raise SystemExit(f"refused: {out_dir(n, name)} holds what was sent from another plan folder with this name: give the "
                         "new plan's folder a name of its own")
    return name


def same_plan(d, plan_dir):
    """What goes out was built from this plan as it is now."""
    pl = jload(d / "plan.json")
    if norm(pl.get("plan") or "") != norm(plan_dir):
        raise SystemExit(f"refused: {d} was built from {pl.get('plan')}, not from {plan_dir}: build it again")
    if pl["plan_sha1"] != file_sha(pathlib.Path(plan_dir) / "requests.json"):
        raise SystemExit(f"refused: requests.json of {plan_dir} changed since {d} was built: build it again")


# --------------------------------------------------------------------------------------------- prices
def rate_card():
    return jload(RATE_CARD)


def view_cost(n_targets, depth=True, card=None):
    r = (card or rate_card())["viewGeneration"]["rgbd" if depth else "rgb"]
    return float(r["firstFrame"] + r["additionalFrame"] * (n_targets - 1)) if n_targets > 0 else 0.0


def quote(n_targets, depth=True):
    card = rate_card()
    normal = view_cost(n_targets, depth, card)
    worst = normal * CAP_FACTOR
    r = card["viewGeneration"]["rgbd" if depth else "rgb"]
    return dict(views=n_targets, depth=depth, normal=normal, worst=worst, estimate=worst, cap=worst, known=False,
                rate_card=f"{card['source']} ({card['date']})",
                rule=f"{'RGBD' if depth else 'RGB'} {r['firstFrame']} for the first target + {r['additionalFrame']} per "
                     f"further target; the journal books x {CAP_FACTOR} (no charge reported), the send cap is that")


def op_cost(line, d, card):
    """Rate-card cost of one succeeded operation of the journal in folder d (its request.json says what was asked)."""
    body = jload(d / "request.json") if (d / "request.json").exists() else {}
    if line.get("task") == "posedImages2Splats":
        return float(card["splats"]["refined" if body.get("refine", True) else "draft"])
    return view_cost(len(body.get("targetCameras", [])), bool(body.get("returnDepth", True)), card)


def lane_cost():
    """-> (rate-card cost of the succeeded operations, booked caps) over work/pilot/t2_*/journal.jsonl (a draft) and
    work/pilot/t2_*/*/journal.jsonl (atlas, profile t2acc3; old lines are read as they are); rehearsals lie deeper."""
    card, cost, booked = rate_card(), 0.0, 0.0
    for jp in sorted([*PILOT.glob("t2_*/journal.jsonl"), *PILOT.glob("t2_*/*/journal.jsonl")]):
        booked += p1.spent(jp)
        last = {}
        for x in p1.journal_lines(jp):
            last[x["idem_key"]] = x
        for x in last.values():
            if x.get("backend") == "atlas" and x.get("profile") == PROFILE and x["state"] == "succeeded":
                cost += op_cost(x, jp.parent, card)
    return cost, booked


def lane_line():
    cost, booked = lane_cost()
    return (f"the lane's succeeded operations cost {cost:g} credits by the rate card of the account's {ACCOUNT:,} "
            f"(worst case booked in the journals: {booked:g}; no balance API)")


# --------------------------------------------------------------------------------------------- the plan
def flag_ids(x):
    if isinstance(x, dict):
        x = list(x)
    return [e if isinstance(e, str) else (e.get("id") or e.get("view")) for e in (x or [])]


def request_row(plan_dir, n):
    data = jload(pathlib.Path(plan_dir) / "requests.json")
    rows = [r for r in (data["requests"] if isinstance(data, dict) else data) if r["request"] == n]
    if not rows:
        raise SystemExit(f"request {n} is not in {pathlib.Path(plan_dir) / 'requests.json'}")
    return rows[0], data


def operations(req):
    """The operations of a request that go one by one ([] for a plan without them or with only one)."""
    ops = req.get("operations") or []
    return ops if len(ops) > 1 else []


def send_order(ops):
    """Operation numbers (1-based) in the order they are sent: the largest first, equal ones as listed."""
    return sorted(range(1, len(ops) + 1), key=lambda k: (-len(ops[k - 1]["views"]), k))


def check_operation(n, op, plan_dir=None, batch=""):
    """Refuses a request of several operations without --operation, and --operation where there is none."""
    own = req_dir(n, None, batch) / "plan.json"
    built = sorted(p.name for p in out_dir(n, batch).glob(f"p{n}_o*") if (p / "plan.json").exists())
    ops = []
    if plan_dir is None and op is None and own.exists():
        f = pathlib.Path(jload(own).get("plan") or "") / "requests.json"
        data = jload(f) if f.is_file() else []
        ops = next((operations(r) for r in (data["requests"] if isinstance(data, dict) else data) if r["request"] == n), [])
    if plan_dir is not None:
        ops = operations(request_row(plan_dir, n)[0])
        if op is not None and not 1 <= op <= len(ops):
            raise SystemExit(f"request {n} has no operation {op}: " + (f"it has 1..{len(ops)}" if ops else
                             "it is one operation, run it without --operation"))
    if op is None and (ops or built):
        raise SystemExit(f"refused: request {n} goes out as {len(ops) or 'several'} operations"
                         f"{f' (built: {built})' if built else ''}: name one with --operation k" + (f" (order {send_order(ops)}, the largest first)" if ops else ""))
    if op is not None and p1.sent_line(req_dir(n, None, batch) / "journal.jsonl", req_id(n, None, batch)) is not None:
        raise SystemExit(f"refused: request {n} was already sent as one operation ({req_dir(n, None, batch) / 'journal.jsonl'})")


def plan_request(plan_dir, n):
    plan_dir = pathlib.Path(plan_dir)
    req, data = request_row(plan_dir, n)
    tree = jload(plan_dir / "tree.json")
    vs = {v["id"]: v for v in tree["views"]}
    missing = [k for k in req["views"] if k not in vs]
    if missing:
        raise SystemExit(f"request {n}: views not in tree.json: {missing}")
    flags = {}
    for key, one in (("probes", "probe"), ("holdout", "holdout")):
        ids = flag_ids(req.get(key)) + [k for k in req["views"] if vs[k].get(one)]
        if isinstance(data, dict):
            ids += [k for k in flag_ids(data.get(key)) if k in req["views"]]
        ids = list(dict.fromkeys(ids))
        stray = [k for k in ids if k not in req["views"]]
        if stray:
            raise SystemExit(f"request {n}: {key} {stray} are not among its views (the plan must list them in views)")
        flags[one] = set(ids)
    sha = hashlib.sha1((plan_dir / "requests.json").read_bytes()).hexdigest()[:12]
    return req, [vs[k] for k in req["views"]], tree, flags, sha


def units_of(k, batch, base):
    """The built folders of request k in one batch folder: [(k, operation or None, batch, folder)], operations in their order."""
    ds = built_dirs(k, base)
    ops = [(int(d.name.rsplit("_o", 1)[1]), d, pl) for d, pl in ds if d.name != folder(k)]
    return ([(k, None, batch, d) for d, _ in ds if d.name == folder(k)]
            + [(k, j, batch, d) for j, d, pl in sorted(ops, key=lambda x: x[2]["order"].index(x[0]))])


def bought_requests(before, o=None):
    """Earlier requests k < before that have a plan.json in work/pilot/t2_p<k>/p<k> (or, sent per operation, in
    p<k>_o<j>, in their order), then those of its later batches (t2_p<k>_<name>), in order. ``o`` (``op_state``: dict(op,
    order, base, batch)): then what is sent of request ``before`` in its other batches, and the operations of its own batch
    that go before o["op"], from the folder o["base"]."""
    dirs = [u for k in range(1, before) for b, base in batches(k) for u in units_of(k, b, base)]
    if o is not None:
        dirs += [u for b, base in batches(before) if b != o["batch"] for u in units_of(before, b, base) if is_sent(u[3])]
        dirs += [(before, j, o["batch"], o["base"] / folder(before, j)) for j in earlier_ops(o)]
    out = []
    for k, j, b, d in dirs:
        if not (d / "plan.json").exists():
            continue
        plan = jload(d / "plan.json")
        line = p1.sent_line(d / "journal.jsonl", plan["request_id"])
        fj, vj = d / "real" / "frames.json", p1.verdict_file(d)
        out.append(dict(k=k, op=j, batch=b, tag=tag(k, j, b), d=d, plan=plan, line=line,
                        meta=jload(fj) if fj.exists() else None, verdict=jload(vj) if vj.exists() else None))
    return out


# --------------------------------------------------------------------------------------------- operations of a request
def op_state(plan):
    """dict(op, order, base, batch) of a plan.json; a whole request has op None and no order."""
    b = plan.get("batch", "")
    if not plan.get("operation"):
        return whole(plan["request"], b)
    return dict(op=plan["operation"], order=plan["order"], base=pathlib.Path(plan["ops_root"]), batch=b)


def whole(n, batch=""):
    return dict(op=None, order=[], base=out_dir(n, batch), batch=batch)


def earlier_ops(o):
    return o["order"][:o["order"].index(o["op"])] if o["op"] else []


def file_sha(p):
    return hashlib.sha1(pathlib.Path(p).read_bytes()).hexdigest()[:12]


def verdict_hashes(n, o):
    """{request tag: hash of the verdicts that count} of everything checked before operation o["op"] of request n."""
    return {r["tag"]: file_sha(p1.verdict_file(r["d"])) for r in bought_requests(n, o) if r["verdict"] is not None}


def need_checked(n, o):
    """The operations that go before o["op"] must be bought and checked."""
    for j in earlier_ops(o):
        d = o["base"] / folder(n, j)
        line = p1.sent_line(d / "journal.jsonl", req_id(n, j, o["batch"]))
        state = line["state"] if line else "not sent"
        if state != "succeeded" or not p1.verdict_file(d).exists():
            raise SystemExit(f"refused: operation {j} of request {n} goes before operation {o['op']} (order {o['order']}) "
                             f"and has no verdict ({state}; {d}): send it and run its after first")


def rebuild_command(n, o):
    return (f"scripts/proto/t2_ops_context.py --plan <plan> --request {n} (walk-plan)" +
            (f" --ops {o['base']}" if o["base"] != out_dir(n) else ""))


def operation_context(plan_dir, n, o, context_file):
    """-> (context ids of the operation, what plan.json records about the context file or None)."""
    row = operations(request_row(plan_dir, n)[0])[o["op"] - 1]
    need_checked(n, o)
    if context_file is None:
        if earlier_ops(o):
            raise SystemExit(f"refused: operation {o['op']} of request {n} goes after {earlier_ops(o)}: it needs "
                             f"--context-file, the contexts rebuilt from their verdicts: {rebuild_command(n, o)}")
        return list(row["context"]), None
    f = jload(context_file)
    if f.get("request") != n or f.get("plan_sha1") != file_sha(pathlib.Path(plan_dir) / "requests.json"):
        raise SystemExit(f"refused: {context_file} was made for another request or another requests.json")
    new = [x for x in f["operations"] if x["operation"] == o["op"]]
    if not new or new[0]["views"] != row["views"]:
        raise SystemExit(f"refused: {context_file} has no context for operation {o['op']} with the plan's targets")
    # by folder: two batches of one request have the same operation numbers. The planner may have hashed the published
    # verdict.json of a folder that has a verdict_v2.json too: also good, every frame is held against v2 in map_view
    made = {norm(u["folder"]) if u.get("folder") else tag(u["request"], u.get("operation")): u["verdict_sha1"] for u in f["bought"]}
    old = [r["tag"] for r in bought_requests(n, o) if r["verdict"] is not None and made.get(norm(r["d"]), made.get(r["tag"]))
           not in {file_sha(x) for x in (r["d"] / "verdict.json", p1.verdict_file(r["d"])) if x.exists()}]
    if old:
        raise SystemExit(f"refused: {context_file} is older than the verdict of request {', '.join(old)}: rebuild it: "
                         + rebuild_command(n, o))
    new = new[0]
    return list(new["context"]), dict(path=str(pathlib.Path(context_file).resolve()), sha1=file_sha(context_file),
                                      after=f["after"], added=new["added"], removed=new["removed"], misses=new["misses"])


def send_gate(plan):
    """An operation is sent only as built: the earlier ones are checked, and no verdict nor its context file changed."""
    o, n = op_state(plan), plan["request"]
    if not o["op"]:
        return
    need_checked(n, o)
    now = verdict_hashes(n, o)
    old = [t for t in now if plan["verdicts"].get(t) != now[t]]
    if old:
        raise SystemExit(f"refused: the build of operation {o['op']} is older than the verdict of request {', '.join(old)}: "
                         "rebuild its context and build it again")
    f = plan.get("context_file")
    if f and pathlib.Path(f["path"]).exists() and file_sha(f["path"]) != f["sha1"]:
        raise SystemExit(f"refused: {f['path']} changed since the build of operation {o['op']}: build it again")


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def map_view(cid, n, bought):
    """A bought view id -> (record, None) or (None, the refusal)."""
    planned = [r for r in bought if cid in [v["view"] for v in r["plan"]["views"]]]
    if not planned:
        return None, f"{cid}: not bought (no earlier request 1..{n - 1} has it among its views)"
    sent = [r for r in planned if r["line"] is not None and r["line"]["state"] == "succeeded"]
    if not sent:
        return None, (f"{cid}: not bought yet (request {planned[-1]['tag']} plans it but its journal shows no succeeded "
                      "operation)")
    r = sent[-1]
    k = r["tag"]
    rec = [f for f in (r["meta"] or {}).get("frames", []) if f["view"] == cid]
    if r["meta"] is None or not rec or not rec[0].get("depth"):
        return None, f"{cid}: bought in request {k} but not downloaded with depth (run after for request {k})"
    if r["verdict"] is None:
        return None, f"{cid}: bought in request {k} but not checked yet (run after for request {k})"
    row = [v for v in r["verdict"]["views"] if v["view"] == cid]
    if not row:
        return None, f"{cid}: bought in request {k} but missing from its verdict.json"
    row = row[0]
    if row.get("holdout"):
        return None, f"{cid}: a holdout view of request {k} (kept out of context and fusion)"
    if row["verdict"] == "unchecked":
        return None, f"{cid}: came back unchecked in request {k} (no full pair with any frame): in no context and no fusion"
    if not row["use_for_context"]:
        return None, (f"{cid}: failed its check in request {k} (verdict {row['verdict']}: "
                      f"{'; '.join(map(str, row.get('reasons') or [])) or 'not for context'})")
    real, f = r["d"] / "real", rec[0]
    conf = f.get("confidence")
    if not conf:
        return None, f"{cid}: bought in request {k} without a confidence map (run after for request {k})"
    out = dict(id=cid, kind="view", request=r["k"], operation=r["op"], batch=r["batch"], name=f["name"], image=real / f["image"],
               depth=real / f["depth"], confidence=real / conf, camera=clean(f["camera"]))
    gone = [str(out[x]) for x in ("image", "depth", "confidence") if not pathlib.Path(out[x]).exists()]
    if gone:
        return None, f"{cid}: files of request {k} are missing: {gone}"
    return out, None


def map_context(ids, n, o=None):
    """Plan context ids -> records with real files; every refusal is collected and raised together."""
    bought = bought_requests(n, o)
    n_his = len(p1.his_manifest())
    recs, bad = [], []
    for cid in ids:
        if cid == "photo" or cid.startswith("his-"):
            k = 0 if cid == "photo" else int(cid.split("-")[1])
            if not 0 <= k < n_his:
                bad.append(f"{cid}: his walk has frames 000-{n_his - 1:03d}")
                continue
            recs.append(dict(p1.his_record(k), request=0, name=cid))
        else:
            rec, why = map_view(cid, n, bought)
            (bad.append(why) if why else recs.append(rec))
    if bad:
        raise SystemExit(f"request {n}: context refused (the planner must not plan these):\n  " + "\n  ".join(bad))
    return recs


def same_camera(a, b):
    """Two API cameras that stand and look the same within SAME_M and SAME_DEG."""
    from gigasplat.api import convert

    if not (a or {}).get("extrinsics") or not (b or {}).get("extrinsics"):
        return False
    if np.linalg.norm(p1.cam_pos(a) - p1.cam_pos(b)) > SAME_M:
        return False
    A, B = (np.asarray(convert.frame_to_c2w(x["extrinsics"]), float)[:3, :3] for x in (a, b))
    return float(np.degrees(np.arccos(np.clip((np.trace(A.T @ B) - 1) / 2, -1, 1)))) <= SAME_DEG


def target_refusals(views, targets, n, o=None, rebuy=()):
    """Targets an earlier request already bought: accepted ones always, unchecked ones unless the plan names them in ``rebuy``
    (a failed direction may be bought again). The same direction = the same id or the same camera. -> (refusals, the ids
    bought again because the plan says so)."""
    bad, again = [], []
    for r in bought_requests(n, o):
        rf, state = r["d"] / "request.json", {}
        cams = jload(rf).get("targetCameras", []) if rf.exists() else []
        for i, t in enumerate(r["plan"]["views"]):
            state[t["view"]] = [cams[i] if i < len(cams) else None, None]
        for v in (r["verdict"] or {}).get("views", []):
            state.setdefault(v["view"], [None, None])[1] = v
        for v, cam in zip(views, targets):
            for old, (c, row) in state.items():
                if row is None or not (old == v["id"] or same_camera(cam, c)):
                    continue
                who = v["id"] + ("" if old == v["id"] else f" (the camera of {old})")
                if row.get("use_for_context"):
                    bad.append(f"{who}: bought and passed in request {r['tag']}")
                elif row["verdict"] == "unchecked" and v["id"] in rebuy:
                    again.append(v["id"])
                elif row["verdict"] == "unchecked":
                    bad.append(f"{who}: came back unchecked in request {r['tag']}; to buy it again the plan must say so: "
                               f"\"rebuy\": [\"{v['id']}\"] in the request or operation")
    return bad, list(dict.fromkeys(again))


def next_seed(n, his_seeds, o=None):
    """The next seed after his walk and every other built request of the lane; a built request keeps its own."""
    o = o or whole(n)
    used, op = set(his_seeds), o["op"]
    for pj in [*PILOT.glob("t2_*/*/plan.json"), *o["base"].glob("*/plan.json")]:
        x = jload(pj)
        if x.get("request_id") != req_id(n, op, o["batch"]) and x.get("seed") is not None:
            used.add(int(x["seed"]))
    own = o["base"] / folder(n, op) / "plan.json"
    if own.exists():
        s = jload(own).get("seed")
        if s is not None and int(s) not in used:
            return int(s)
    return max(used) + 1


def build_body(plan_dir, n, o=None, context=None):
    """``o`` / ``context``: one operation of the request (its views, the context that stands for it)."""
    req, views, tree, flags, sha = plan_request(plan_dir, n)
    o, rebuy = o or whole(n, batch_of(n, plan_dir)), set(flag_ids(req.get("rebuy")))
    if o["op"]:
        own = operations(req)[o["op"] - 1]["views"]
        rebuy |= set(flag_ids(operations(req)[o["op"] - 1].get("rebuy")))
        if sorted(x for w in operations(req) for x in w["views"]) != sorted(req["views"]):
            raise SystemExit(f"request {n}: its operations do not add up to its views")
        by = {v["id"]: v for v in views}
        views = [by[x] for x in own]
    his_ff = jload(p1.WEB_T2 / "tree_his.json")["frame_fix"]
    if not np.allclose(tree["frame_fix"], his_ff):
        raise SystemExit("the plan's frame_fix differs from web_t2 tree_his.json: stop")
    intr = dict(p1.his_manifest()[1]["camera"]["intrinsics"])
    off = [v["id"] for v in views if abs(v["fov_h_deg"] - p1.hfov(intr)) > 0.05]
    if off:
        raise SystemExit(f"views with another field of view than his frames: {off}")
    rebuy |= {v["id"] for v in views if v.get("rebuy")}
    c2ws = [p1.plan_to_rub(v["c2w"], tree["frame_fix"]) for v in views]
    targets = [p1.api_camera(c, intr) for c in c2ws]
    twice, again = target_refusals(views, targets, n, o, rebuy)
    if twice:
        raise SystemExit(f"request {n}: targets refused (already bought):\n  " + "\n  ".join(twice))
    recs = map_context(list(context if o["op"] else req["context"]), n, o)
    ctx = [{"imageAsset": p1.asset(r["image"]), "maskAsset": None, "camera": r["camera"],
            "depth": {"confidenceAsset": p1.asset(r["confidence"]), "depthAsset": p1.asset(r["depth"])}} for r in recs]
    tplan = []
    for i, (v, c2w) in enumerate(zip(views, c2ws)):
        tplan.append(dict(name=f"{i + 1:02d}_{v['id']}", view=v["id"], order=v.get("order"),
                          position_rub=c2w[:3, 3].round(6).tolist(), yaw_deg=v.get("yaw_deg"),
                          pitch_deg=v.get("pitch_deg"), known=v.get("known"), depth_median_m=v.get("depth_median_m"),
                          probe=v["id"] in flags["probe"], holdout=v["id"] in flags["holdout"]))
    f, seeds = p1.walk_fields()
    if f["enhancePrompt"] or not f["returnDepth"]:
        raise SystemExit("his walk had enhancePrompt on or depth off: stop")
    seed = next_seed(n, seeds, o)
    body = {"webhookUrl": f["webhookUrl"], "purgeContentOnOperationCompletion": f["purgeContentOnOperationCompletion"],
            "base64Outputs": f["base64Outputs"], "contextFrames": ctx, "targetCameras": targets, "prompt": f["prompt"],
            "enhancePrompt": False, "returnDepth": True, "modelParameters": dict(f["mp"], seed=seed)}
    cmap = [dict(id=r["id"], request=r["request"], name=r["name"], image=str(r["image"]),
                 **{k: r[k] for k in ("operation", "batch") if r.get(k)}) for r in recs]
    return body, tplan, cmap, seed, seeds, dict(req=req, sha=sha, again=again)


def stage_build(plan_dir, n, d=None, op=None, context_file=None, base=None):
    """``op``: one operation of the request; ``base``: the folder of its sister operations (default the lane's)."""
    batch = batch_of(n, plan_dir)
    check_operation(n, op, plan_dir, batch)
    d, rid = pathlib.Path(d or req_dir(n, op, batch)), req_id(n, op, batch)
    line = p1.sent_line(d / "journal.jsonl", rid)
    if line is not None:
        raise SystemExit(f"refused: {d / 'journal.jsonl'} shows {rid} sent (state {line['state']}, op "
                         f"{line.get('op_id')}); not rebuilding a sent request")
    o, ctx, extra = whole(n, batch), None, dict(batch=batch) if batch else {}
    if op is not None:
        o = dict(op=op, order=send_order(operations(request_row(plan_dir, n)[0])), base=pathlib.Path(base or out_dir(n, batch)),
                 batch=batch)
        other = [x.name for x, pl in built_dirs(n, o["base"]) if is_sent(x, pl)
                 and pl.get("plan_sha1") != file_sha(pathlib.Path(plan_dir) / "requests.json")]
        if other:
            raise SystemExit(f"refused: {other} of this batch went out from another requests.json: the operation numbers may not "
                             "mean the same any more. Put the changed plan into a folder of its own")
        ctx, cfile = operation_context(plan_dir, n, o, context_file)
        extra.update(operation=op, order=o["order"], ops_root=str(o["base"]), verdicts=verdict_hashes(n, o), context_file=cfile)
    elif context_file is not None:
        raise SystemExit("--context-file is for one operation of a request: name it with --operation k")
    body, tplan, cmap, seed, seeds, info = build_body(plan_dir, n, o, ctx)
    bad = p1.check_p1_body(body, len(tplan))
    if bad:
        raise SystemExit(f"request {tag(n, op, batch)} body: {bad}")
    q = quote(len(tplan), body["returnDepth"])
    d.mkdir(parents=True, exist_ok=True)
    pred = pathlib.Path(plan_dir) / "prediction.json"           # as it stood before the send
    (d / "prediction.json").unlink(missing_ok=True)
    if pred.exists():
        shutil.copyfile(pred, d / "prediction.json")
        extra["prediction_sha1"] = file_sha(pred)
    if info["again"]:
        extra["rebuy"] = info["again"]
    jdump(d / "request.json", body)
    jdump(d / "quote.json", q)
    probes = [t["name"] for t in tplan if t["probe"]]
    held = [t["name"] for t in tplan if t["holdout"]]
    jdump(d / "plan.json", dict(request=n, request_id=rid, task=TASK, views=tplan, context=[c["id"] for c in cmap],
                                context_map=cmap, probes=probes, holdout=held, seed=seed, his_seeds=seeds, quote=q,
                                profile=PROFILE, key_env=KEY_ENV, journal=str(d / "journal.jsonl"),
                                plan=str(pathlib.Path(plan_dir)), plan_sha1=info["sha"], gens=info["req"].get("gens"),
                                web_t2=str(p1.WEB_T2), **extra))
    bought = sorted({c["request"] for c in cmap if c["request"]})
    print(f"request {tag(n, op, batch)}: {len(tplan)} targets with depth (probes {len(probes)}, holdout {len(held)}) + {len(cmap)} "
          f"context {[c['id'] for c in cmap]} (bought views from requests {bought or 'none'}); his prompt and fields, "
          f"seed {seed}, enhancePrompt false; quote {q['normal']:g} credits by the rate card, {q['worst']:g} worst "
          f"(x {CAP_FACTOR}) = the send cap -> {d / 'request.json'}")
    if info["again"]:
        print(f"bought again because the plan says so (they came back unchecked): {info['again']}")
    cf = extra.get("context_file")
    if cf:
        print(f"context file {cf['path']} (sha1 {cf['sha1']}, after operations {cf['after']}): {len(cf['added'])} of "
              f"{len(cmap)} frames are new")
        for m in cf["misses"]:
            print(f"  THE CONTEXT RULE IS NOT SATISFIED for {m['view']}: best {m['best']}, got {m['got']} (short "
                  f"{m['short']})")
    print("cost: " + lane_line())
    return d


# --------------------------------------------------------------------------------------------- paid path
def real_client(d):
    return p1.real_client(d)


def use_mock_root(root):
    """Everything from here on works in ``root`` instead of work/pilot, and every client is the mock one (dummy key). Only a
    folder that the rehearsal of the loop marked as its own is taken: a mock answer never gets into a paid journal."""
    global PILOT
    root = pathlib.Path(root).resolve()
    if norm(root) == norm(PILOT) or not (root / MOCK_MARK).is_file():
        raise SystemExit(f"refused: {root} is not the mock root of a rehearsal (no {MOCK_MARK} file in it)")
    PILOT = root

    def make(d):
        from gigasplat.api.mock import MockAtlas

        return p1.mock_factory(MockAtlas(splats=p1.t2_splats()))(d)
    return make


def run_paid(client, d, budget, backend="atlas", profile=PROFILE, retry_failed=False):
    """Upload (free), one atlasGenerate through the journal d/journal.jsonl and the budget guard, wait."""
    from gigasplat.api.assets import LocalAsset
    from gigasplat.jobs import journal as J
    from gigasplat.jobs.budget import BudgetGuard

    plan = jload(d / "plan.json")
    est, rid = float(plan["quote"]["estimate"]), plan["request_id"]
    if est > budget:
        raise SystemExit(f"cap {budget:g} < estimate {est:g}: refused before any upload or POST")
    body = jload(d / "request.json")
    ids = {k: client.upload(LocalAsset.from_path(p)) for k, p in p1.local_assets(body).items()}
    body = p1.substitute(body, ids)
    req = J.TaskRequest(project="gigasplat-pilot", scene="t2", level=1, request_id=rid, task=TASK, body=body,
                        credits_est=est, price_known=False, profile=profile, backend=backend,
                        asset_hashes={a: client.asset_hashes[a] for a in ids.values()},
                        step=plan.get("step") or
                        f"t2/p{plan['request']}{'_' + plan['batch'] if plan.get('batch') else ''}/" + (f"o{plan['operation']}/" if plan.get("operation") else "") + rid)
    guard = BudgetGuard.for_backend(backend, budget, profile=profile)
    res = client.run_task(J.Journal(d / "journal.jsonl"), req, guard, retry_failed=retry_failed)
    print(f"journal: state {res.line['state']}, op {res.line.get('op_id')}, booked {est:g}")
    if not res.succeeded:
        raise SystemExit(f"not succeeded: {res.line.get('state')} {res.line.get('error_code')}")
    return res


def fetch(client, d):
    from gigasplat.api.client import TaskResult
    from gigasplat.jobs import journal as J

    client.settle_submitted(J.Journal(d / "journal.jsonl"))
    line = p1.sent_line(d / "journal.jsonl", jload(d / "plan.json")["request_id"])
    if line is None or line["state"] != "succeeded":
        raise SystemExit(f"no succeeded operation in {d / 'journal.jsonl'}: {line and line['state']}")
    return TaskResult(line, client.get_operation(line["op_id"]))


def command(n, cap, op=None, plan_dir=None):
    """``plan_dir``: named when the request has batches of several plans."""
    return (f"{PY} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {PY} -X utf8 scripts/pilot/t2_pn.py send "
            f"--request {n}{f' --plan {plan_dir}' if plan_dir else ''}{f' --operation {op}' if op else ''} --paid-send "
            f"--budget {cap:g}")


def show_existing(d):
    if p1.verdict_file(d).exists():
        v = jload(p1.verdict_file(d))
        print(f"existing result: {len(v['passing'])} of {len(v['views'])} views pass, failed {v['failed']}, holdout "
              f"{v['held_out']}; {v['report']}")
        print("  " + p1.unchecked_line(v))
    elif (d / "real" / "frames.json").exists():
        print(f"existing result: downloads in {d / 'real'}; run after")
    else:
        print("existing result: nothing downloaded yet; after downloads it with free GETs")


def paid_stage(d, paid, budget, make_client, retry_failed=False):
    """THE PAID PATH of ``send``. -> "already-sent" | "held" | "sent"."""
    plan = jload(d / "plan.json")
    q, rid, n = plan["quote"], plan["request_id"], plan["request"]
    jp = d / "journal.jsonl"
    print(f"cost before: {TASK} {rid}: quote {q['normal']:g} credits by the rate card (worst {q['worst']:g}), cap "
          f"{budget:g}; this journal booked {p1.spent(jp):g}; " + lane_line())
    line = p1.sent_line(jp, rid)
    if line is not None:
        print(f"refused: {jp} already shows {rid} sent (state {line['state']}, op {line.get('op_id')}, "
              f"{line.get('ts')}); not sending again")
        show_existing(d)
        return "already-sent"
    send_gate(plan)
    if not paid:
        print("held: this is the paid step; only the lead runs it, with --paid-send:")
        print("  " + (plan.get("command") or command(n, budget, plan.get("operation"),
                                                          plan["plan"] if plan.get("batch") else None)))
        print("  (GIGASPLAT_KEY_ENV has to name the variable that holds the key; without it the run refuses)")
        return "held"
    if q["estimate"] > budget:
        raise SystemExit(f"cap {budget:g} < estimate {q['estimate']:g}: refused before any upload or POST")
    cost, booked = lane_cost()
    if cost + q["normal"] > ACCOUNT:
        raise SystemExit(f"the lane has cost {cost:g}; + {q['normal']:g} is over the account's {ACCOUNT:,}: refused")
    if retry_failed:
        fails = [x for x in p1.journal_lines(jp) if x.get("request_id") == rid and x["state"] == "failed"]
        if not fails or any(x.get("op_id") for x in fails):
            raise SystemExit("--retry-failed only after a failure that created no operation (e.g. 422 on the body)")
    with make_client(d) as client:
        res = run_paid(client, d, budget, retry_failed=retry_failed)
        found = p1.download("p1", client, res, d)
    print(f"cost after: this journal booked {p1.spent(jp):g}; charge fields in the operation: "
          f"{found or 'none reported'}; " + lane_line())
    return "sent"


# --------------------------------------------------------------------------------------------- after
def earlier_specs(n, o=None):
    """His walk and the accepted views of every earlier bought request (and operation), as gen_checks folder specs."""
    specs = [f"{p1.WEB_T2}@0-{len(p1.his_manifest()) - 1}"]
    for r in bought_requests(n, o):
        if r["line"] is None or r["line"]["state"] != "succeeded":
            continue
        if r["verdict"] is None or not (r["d"] / "real" / "cameras.json").exists():
            raise SystemExit(f"request {r['tag']} is bought but not checked: run its after first")
        ok = set(r["verdict"]["passing"])
        cams = jload(r["d"] / "real" / "cameras.json")["frames"]
        idx = [i for i, f in enumerate(cams) if pathlib.Path(f["imageAsset"]["localPath"]).stem in ok]
        if idx:
            specs.append(f"{r['d'] / 'real'}@{','.join(map(str, idx))}")
    return specs


def stage_after(d, make_client=None):
    d = pathlib.Path(d)
    real = d / "real"
    plan = jload(d / "plan.json")
    n = plan["request"]
    if not (real / "frames.json").exists():
        with (make_client or real_client)(d) as client:
            p1.download("p1", client, fetch(client, d), d)
    no_depth, placeholder = p1.write_cameras(real)
    o = op_state(plan)
    specs = earlier_specs(n, o)
    sys.path.insert(0, str(ROOT / "scripts" / "qa"))
    import request_report as rr

    photo = f"{p1.WEB_T2}@0"
    vfile, report = p1.after_files(d)
    rr.main([str(real), "--earlier", *specs, "--photo", photo, "--out", str(report)])
    rep = jload(report / "verdict.json")
    by = {r["frame"].split("/")[-1]: r for r in rep["frames"]}
    views = []
    for t in plan["views"]:
        r = by.get(t["name"])
        ok = r is not None and r["use_for_context"] and r["use_for_fusion"]
        use = bool(ok) and not t.get("holdout")
        views.append(dict(name=t["name"], view=t["view"], verdict=r["verdict"] if r else "missing", checked_ok=bool(ok),
                          probe=bool(t.get("probe")), holdout=bool(t.get("holdout")), use_for_context=use,
                          use_for_fusion=use, checked_pairs=r["checked_pairs"] if r else 0, reasons=(r["reasons"] if r else ["not returned or without depth"])
                          + (["holdout: kept out of context and fusion"] if t.get("holdout") else [])))
    rates = tp.pair_rates(jload(report / "gen_checks.json"), plan["context"])
    v = dict(request=plan["request_id"], n=n, check_rule=p1.CHECK_RULE, report=str(report / "report.html"), summary=rep["summary"],
             views=views, passing=[x["name"] for x in views if x["use_for_fusion"]], **p1.view_lists(views), pairs=rates,
             held_out=[x["name"] for x in views if x["holdout"]], probes=[x["name"] for x in views if x["probe"]],
             no_depth=no_depth, confidence_placeholder=placeholder, earlier=specs, photo=photo,
             rule="request_report: a failed or unchecked view goes neither to context nor to fusion; a holdout view neither",
             **(dict(operation=o["op"], order=o["order"]) if o["op"] else {}))
    jdump(vfile, v)
    print(f"after: {len(v['passing'])} of {len(views)} views pass or warn (holdout {len(v['held_out'])}), failed "
          f"{v['failed']}; {rep['summary']['verdict_counts']}; earlier {len(specs)} folders; confidence placeholders "
          f"{len(placeholder)}; {v['report']}")
    print(f"  {p1.unchecked_line(v)}\n  -> {vfile}")
    print("\n".join(tp.rate_lines(rates)))
    v["prediction"], lines = batch_rates(d, plan, o, rates)
    jdump(vfile, v)
    if (d / "verdict_v2.json").exists():                    # the loop's copy (or this file itself): never older than the check
        jdump(d / "verdict_v2.json", v)
    print("\n".join(lines))
    left = o["order"][o["order"].index(o["op"]) + 1:] if o["op"] else []
    if left:
        print(f"next: operation {left[0]} of request {n} (left {left}): first the contexts from this verdict: "
              + rebuild_command(n, o))
    return v


def batch_rates(d, plan, o, rates):
    """The pair rates of the whole batch so far next to the plan's prediction -> (the record, lines)."""
    n, got = plan["request"], {o["op"]: rates}
    for j in o["order"]:
        f = p1.verdict_file(o["base"] / folder(n, j))
        if j != o["op"] and f.exists() and jload(f).get("pairs"):
            got[j] = jload(f)["pairs"]
    done = [j for j in o["order"] if j in got] or [None]
    total, lines = tp.add([got[j] for j in done]), []
    if len(done) > 1:
        lines += tp.rate_lines(total, f"operations {done} of {o['order']} together")
    kept = d / "prediction.json"
    late = pathlib.Path(plan.get("plan") or d) / "prediction.json"
    if not kept.exists() and late.exists():
        kept = late
        lines.append("prediction.json was not there when this was built: its numbers were NOT fixed before the send")
    rec, more = tp.against(kept, total, [x for x in done if x], o["order"])
    return rec, lines + more


# --------------------------------------------------------------------------------------------- mock and rehearsal
def stage_mock(n, op=None, batch=""):
    from gigasplat.api.mock import MockAtlas

    src = req_dir(n, op, batch)
    if not (src / "request.json").exists():
        raise SystemExit(f"build request {tag(n, op, batch)} first")
    dst = out_dir(n, batch) / f"mock_{folder(n, op)}"
    p1.copy_request(src, dst)
    mock = MockAtlas(splats=p1.t2_splats(32))
    mk = p1.mock_factory(mock, "mock", "mock")
    with mk(dst) as c:
        run_paid(c, dst, 1e9, backend="mock", profile="mock")
        run_paid(c, dst, 1e9, backend="mock", profile="mock")
    posts = mock.posts_by_task[TASK]
    print(f"request {tag(n, op, batch)} mock: {posts} {TASK} POST(s) for two runs (want 1); the body passed the OpenAPI check")
    if posts != 1:
        raise SystemExit("mock: the resume posted again")


def rehearse_paid(root, mock, budget, real_journal):
    """The paid command four ways on the mock transport with the dummy key."""
    mk = p1.mock_factory(mock)
    a = paid_stage(root, True, budget, mk)                             # the paid run: one POST
    b = paid_stage(root, True, budget, mk)                             # the same command again: refused
    with mk(root) as c:                                                # the journal's own resume: no POST
        run_paid(c, root, budget)
    posts_send = mock.posts_by_task[TASK]
    est = float(jload(root / "plan.json")["quote"]["estimate"])
    cap = root.parent / f"{root.name}_cap"
    p1.copy_request(root, cap, real_journal)
    try:
        paid_stage(cap, True, est - 1, mk)
        refused = False
    except SystemExit as e:
        refused = str(e)
    noflag = root.parent / f"{root.name}_noflag"
    p1.copy_request(root, noflag, real_journal)
    held = paid_stage(noflag, False, budget, mk)
    posts = mock.posts_by_task[TASK]
    ok = (a, b, posts_send, posts, held) == ("sent", "already-sent", 1, 1, "held") and bool(refused)
    print(f"rehearsal: paid run {a}; again {b}; journal resume without POST; {posts_send} POST for the three (want 1); "
          f"cap {est - 1:g} < estimate {est:g}: {'refused before any POST' if refused else 'NOT REFUSED'}; no flag: "
          f"{held}; POSTs in all {posts} (want 1): {'PASSED' if ok else 'FAILED'}")
    if not ok:
        raise SystemExit("rehearsal failed")


def stage_rehearse(plan_dir, n, budget=None, op=None, context_file=None, chain=False):
    from gigasplat.api.mock import MockAtlas

    batch = batch_of(n, plan_dir)
    check_operation(n, op, plan_dir, batch)
    if chain and op is None:
        raise SystemExit("--chain rehearses the operations of one request in their order: name one with --operation k")
    base = out_dir(n, batch) / ("rehearse_ops" if chain else "rehearse")
    root = base / folder(n, op)
    old = [root]
    if chain:                                      # a new run of this operation: the later ones of the last run go
        order = send_order(operations(request_row(plan_dir, n)[0]))
        old = [base] if op == order[0] else [base / f"{folder(n, j)}{x}" for j in order[order.index(op):]
                                             for x in ("", "_cap", "_noflag")]
    for x in old:
        if x.exists():
            shutil.rmtree(x)
    lane_j = req_dir(n, op, batch) / "journal.jsonl"
    print(f"rehearse request {tag(n, op, batch)} of {plan_dir}: build into {root}; lane journal {lane_j} "
          f"({'copied' if lane_j.exists() else 'absent: empty'}), mock transport, dummy key, profile {PROFILE}, "
          "backend atlas")
    stage_build(plan_dir, n, root, op, context_file, base if chain else None)
    if lane_j.exists():
        shutil.copyfile(lane_j, root / "journal.jsonl")
    rehearse_paid(root, MockAtlas(splats=p1.t2_splats()), budget or jload(root / "quote.json")["cap"], lane_j)
    stage_after(root, make_client=lambda d: (_ for _ in ()).throw(SystemExit("after must not download here")))
    print(f"rehearse done: {root / 'verdict.json'}, {root / 'report' / 'report.html'}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "mock", "rehearse", "send", "after"])
    ap.add_argument("--request", type=int, required=True, help="request number n >= 2 (request 1 is t2_p1.py)")
    ap.add_argument("--plan", help="the plan folder (requests.json, tree.json): build and rehearse always, the other stages "
                    "when the request has batches of several plans")
    ap.add_argument("--paid-send", action="store_true", help="send: the paid POST (the lead only)")
    ap.add_argument("--retry-failed", action="store_true",
                    help="send: resend after a failure that created no operation (no charge), new key")
    ap.add_argument("--operation", type=int, help="the operation k (1-based, as the plan lists them) of a request of several")
    ap.add_argument("--context-file", help="build / rehearse an operation after the first: its context rebuilt from the "
                    "verdicts (walk-plan scripts/proto/t2_ops_context.py)")
    ap.add_argument("--chain", action="store_true",
                    help="rehearse an operation after the rehearsed (not the lane's) earlier ones")
    ap.add_argument("--budget", type=float, help="send / rehearse: cap (default the worst case of the quote)")
    ap.add_argument("--no-after", action="store_true", help="send: leave the check to a call of its own (the loop)")
    ap.add_argument("--mock-root", help="build / send / after in this copy of work/pilot on the mock transport (rehearsals)")
    a = ap.parse_args(argv)
    n, op = a.request, a.operation
    client = use_mock_root(a.mock_root) if a.mock_root else real_client
    if n < 2:
        raise SystemExit("request 1 runs with scripts/pilot/t2_p1.py")
    if a.stage in ("build", "rehearse") and not a.plan:
        raise SystemExit(f"{a.stage} needs --plan <folder with requests.json and tree.json>")
    batch = batch_of(n, a.plan)
    if a.stage in ("mock", "send", "after"):
        check_operation(n, op, a.plan if a.stage != "after" else None, batch)
        d = req_dir(n, op, batch)
        if not (d / "plan.json").exists():
            raise SystemExit(f"build request {tag(n, op, batch)} first ({d})")
        if a.plan and not is_sent(d):
            same_plan(d, a.plan)
    if a.stage == "build":
        stage_build(a.plan, n, None, op, a.context_file)
    elif a.stage == "mock":
        stage_mock(n, op, batch)
    elif a.stage == "rehearse":
        stage_rehearse(a.plan, n, a.budget, op, a.context_file, a.chain)
    elif a.stage == "send":
        cap = a.budget if a.budget is not None else jload(d / "quote.json")["cap"]
        if paid_stage(d, a.paid_send, cap, client, a.retry_failed) == "sent" and not a.no_after:
            stage_after(d, client)
    elif a.stage == "after":
        stage_after(d, client)


if __name__ == "__main__":
    main()
