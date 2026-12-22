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
  after     download if needed (free GETs), cameras.json, scripts/qa/request_report.py with his frames and every
            accepted view of every earlier bought request as --earlier, p<n>/verdict.json (failed and holdout views go
            neither to context nor to fusion)
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import shutil
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_p1 as p1  # noqa: E402  (request 1's runner: his walk, the body helpers, journal reading, mocks)

ROOT = p1.ROOT
PILOT = ROOT / "work" / "pilot"
RATE_CARD = HERE / "rate_card.json"
PROFILE, KEY_ENV, ACCOUNT, PY = p1.PROFILE, p1.KEY_ENV, p1.ACCOUNT, p1.PY
TASK = "atlasGenerate"
CAP_FACTOR = 1.25                         # the journal books quote x 1.25: the hard stop (no charge is reported)
jload, jdump = p1.jload, p1.jdump


def req_id(n):
    return f"t2-p{n}-request{n}"


def out_dir(n):
    return PILOT / f"t2_p{n}"


def req_dir(n):
    return out_dir(n) / f"p{n}"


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
    """-> (rate-card cost of the succeeded operations, booked caps) over work/pilot/t2_*/*/journal.jsonl (atlas,
    profile t2acc3; old lines are read as they are)."""
    card, cost, booked = rate_card(), 0.0, 0.0
    for jp in sorted(PILOT.glob("t2_*/*/journal.jsonl")):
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


def plan_request(plan_dir, n):
    plan_dir = pathlib.Path(plan_dir)
    data = jload(plan_dir / "requests.json")
    reqs = data["requests"] if isinstance(data, dict) else data
    rows = [r for r in reqs if r["request"] == n]
    if not rows:
        raise SystemExit(f"request {n} is not in {plan_dir / 'requests.json'}")
    req, tree = rows[0], jload(plan_dir / "tree.json")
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


def bought_requests(before):
    """Earlier requests k < before that have a plan.json in work/pilot/t2_p<k>/p<k>, in order."""
    out = []
    for k in range(1, before):
        d = req_dir(k)
        if not (d / "plan.json").exists():
            continue
        plan = jload(d / "plan.json")
        line = p1.sent_line(d / "journal.jsonl", plan["request_id"])
        fj, vj = d / "real" / "frames.json", d / "verdict.json"
        out.append(dict(k=k, d=d, plan=plan, line=line, meta=jload(fj) if fj.exists() else None,
                        verdict=jload(vj) if vj.exists() else None))
    return out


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
        return None, (f"{cid}: not bought yet (request {planned[-1]['k']} plans it but its journal shows no succeeded "
                      "operation)")
    r = sent[-1]
    k = r["k"]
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
    if not row["use_for_context"]:
        return None, (f"{cid}: failed its check in request {k} (verdict {row['verdict']}: "
                      f"{'; '.join(map(str, row.get('reasons') or [])) or 'not for context'})")
    real, f = r["d"] / "real", rec[0]
    conf = f.get("confidence")
    if not conf:
        return None, f"{cid}: bought in request {k} without a confidence map (run after for request {k})"
    out = dict(id=cid, kind="view", request=k, name=f["name"], image=real / f["image"], depth=real / f["depth"],
               confidence=real / conf, camera=clean(f["camera"]))
    gone = [str(out[x]) for x in ("image", "depth", "confidence") if not pathlib.Path(out[x]).exists()]
    if gone:
        return None, f"{cid}: files of request {k} are missing: {gone}"
    return out, None


def map_context(ids, n):
    """Plan context ids -> records with real files; every refusal is collected and raised together."""
    bought = bought_requests(n)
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


def target_refusals(views, n):
    """Targets an earlier request already bought and passed (a second purchase of the same view)."""
    bad = []
    for r in bought_requests(n):
        ok = {v["view"] for v in (r["verdict"] or {}).get("views", []) if v.get("use_for_context")}
        bad += [f"{v['id']}: bought and passed in request {r['k']}" for v in views if v["id"] in ok]
    return bad


def next_seed(n, his_seeds):
    """The next seed after his walk and every other built request of the lane; a built request keeps its own."""
    used = set(his_seeds)
    for pj in PILOT.glob("t2_*/*/plan.json"):
        x = jload(pj)
        if x.get("request_id") != req_id(n) and x.get("seed") is not None:
            used.add(int(x["seed"]))
    own = req_dir(n) / "plan.json"
    if own.exists():
        s = jload(own).get("seed")
        if s is not None and int(s) not in used:
            return int(s)
    return max(used) + 1


def build_body(plan_dir, n):
    req, views, tree, flags, sha = plan_request(plan_dir, n)
    his_ff = jload(p1.WEB_T2 / "tree_his.json")["frame_fix"]
    if not np.allclose(tree["frame_fix"], his_ff):
        raise SystemExit("the plan's frame_fix differs from web_t2 tree_his.json: stop")
    intr = dict(p1.his_manifest()[1]["camera"]["intrinsics"])
    off = [v["id"] for v in views if abs(v["fov_h_deg"] - p1.hfov(intr)) > 0.05]
    if off:
        raise SystemExit(f"views with another field of view than his frames: {off}")
    twice = target_refusals(views, n)
    if twice:
        raise SystemExit(f"request {n}: targets refused (already bought):\n  " + "\n  ".join(twice))
    recs = map_context(list(req["context"]), n)
    ctx = [{"imageAsset": p1.asset(r["image"]), "maskAsset": None, "camera": r["camera"],
            "depth": {"confidenceAsset": p1.asset(r["confidence"]), "depthAsset": p1.asset(r["depth"])}} for r in recs]
    targets, tplan = [], []
    for i, v in enumerate(views):
        c2w = p1.plan_to_rub(v["c2w"], tree["frame_fix"])
        targets.append(p1.api_camera(c2w, intr))
        tplan.append(dict(name=f"{i + 1:02d}_{v['id']}", view=v["id"], order=v.get("order"),
                          position_rub=c2w[:3, 3].round(6).tolist(), yaw_deg=v.get("yaw_deg"),
                          pitch_deg=v.get("pitch_deg"), known=v.get("known"), depth_median_m=v.get("depth_median_m"),
                          probe=v["id"] in flags["probe"], holdout=v["id"] in flags["holdout"]))
    f, seeds = p1.walk_fields()
    if f["enhancePrompt"] or not f["returnDepth"]:
        raise SystemExit("his walk had enhancePrompt on or depth off: stop")
    seed = next_seed(n, seeds)
    body = {"webhookUrl": f["webhookUrl"], "purgeContentOnOperationCompletion": f["purgeContentOnOperationCompletion"],
            "base64Outputs": f["base64Outputs"], "contextFrames": ctx, "targetCameras": targets, "prompt": f["prompt"],
            "enhancePrompt": False, "returnDepth": True, "modelParameters": dict(f["mp"], seed=seed)}
    cmap = [dict(id=r["id"], request=r["request"], name=r["name"], image=str(r["image"])) for r in recs]
    return body, tplan, cmap, seed, seeds, dict(req=req, sha=sha)


def stage_build(plan_dir, n, d=None):
    d = pathlib.Path(d or req_dir(n))
    line = p1.sent_line(d / "journal.jsonl", req_id(n))
    if line is not None:
        raise SystemExit(f"refused: {d / 'journal.jsonl'} shows {req_id(n)} sent (state {line['state']}, op "
                         f"{line.get('op_id')}); not rebuilding a sent request")
    body, tplan, cmap, seed, seeds, info = build_body(plan_dir, n)
    bad = p1.check_p1_body(body, len(tplan))
    if bad:
        raise SystemExit(f"request {n} body: {bad}")
    q = quote(len(tplan), body["returnDepth"])
    d.mkdir(parents=True, exist_ok=True)
    jdump(d / "request.json", body)
    jdump(d / "quote.json", q)
    probes = [t["name"] for t in tplan if t["probe"]]
    held = [t["name"] for t in tplan if t["holdout"]]
    jdump(d / "plan.json", dict(request=n, request_id=req_id(n), task=TASK, views=tplan, context=[c["id"] for c in cmap],
                                context_map=cmap, probes=probes, holdout=held, seed=seed, his_seeds=seeds, quote=q,
                                profile=PROFILE, key_env=KEY_ENV, journal=str(d / "journal.jsonl"),
                                plan=str(pathlib.Path(plan_dir)), plan_sha1=info["sha"], gens=info["req"].get("gens"),
                                web_t2=str(p1.WEB_T2)))
    bought = sorted({c["request"] for c in cmap if c["request"]})
    print(f"request {n}: {len(tplan)} targets with depth (probes {len(probes)}, holdout {len(held)}) + {len(cmap)} "
          f"context {[c['id'] for c in cmap]} (bought views from requests {bought or 'none'}); his prompt and fields, "
          f"seed {seed}, enhancePrompt false; quote {q['normal']:g} credits by the rate card, {q['worst']:g} worst "
          f"(x {CAP_FACTOR}) = the send cap -> {d / 'request.json'}")
    print("cost: " + lane_line())
    return d


# --------------------------------------------------------------------------------------------- paid path
def real_client(d):
    return p1.real_client(d)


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
                        step=f"t2/p{plan['request']}/{rid}")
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


def command(n, cap):
    return (f"{PY} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {PY} -X utf8 scripts/pilot/t2_pn.py send "
            f"--request {n} --paid-send --budget {cap:g}")


def show_existing(d):
    if (d / "verdict.json").exists():
        v = jload(d / "verdict.json")
        print(f"existing result: {len(v['passing'])} of {len(v['views'])} views pass, failed {v['failed']}, holdout "
              f"{v['held_out']}; {v['report']}")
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
    if not paid:
        print("held: this is the paid step; only the lead runs it, with --paid-send:")
        print("  " + command(n, budget))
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
def earlier_specs(n):
    """His walk and the accepted views of every earlier bought request, as gen_checks folder specs."""
    specs = [f"{p1.WEB_T2}@0-{len(p1.his_manifest()) - 1}"]
    for r in bought_requests(n):
        if r["line"] is None or r["line"]["state"] != "succeeded":
            continue
        if r["verdict"] is None or not (r["d"] / "real" / "cameras.json").exists():
            raise SystemExit(f"request {r['k']} is bought but not checked: run its after first")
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
    specs = earlier_specs(n)
    sys.path.insert(0, str(ROOT / "scripts" / "qa"))
    import request_report as rr

    photo = f"{p1.WEB_T2}@0"
    rr.main([str(real), "--earlier", *specs, "--photo", photo, "--out", str(d / "report")])
    rep = jload(d / "report" / "verdict.json")
    by = {r["frame"].split("/")[-1]: r for r in rep["frames"]}
    views = []
    for t in plan["views"]:
        r = by.get(t["name"])
        ok = r is not None and r["use_for_context"] and r["use_for_fusion"]
        use = bool(ok) and not t.get("holdout")
        views.append(dict(name=t["name"], view=t["view"], verdict=r["verdict"] if r else "missing", checked_ok=bool(ok),
                          probe=bool(t.get("probe")), holdout=bool(t.get("holdout")), use_for_context=use,
                          use_for_fusion=use, reasons=(r["reasons"] if r else ["not returned or without depth"])
                          + (["holdout: kept out of context and fusion"] if t.get("holdout") else [])))
    v = dict(request=plan["request_id"], n=n, report=str(d / "report" / "report.html"), summary=rep["summary"],
             views=views, passing=[x["name"] for x in views if x["use_for_fusion"]],
             failed=[x["name"] for x in views if not x["checked_ok"]],
             held_out=[x["name"] for x in views if x["holdout"]], probes=[x["name"] for x in views if x["probe"]],
             no_depth=no_depth, confidence_placeholder=placeholder, earlier=specs, photo=photo,
             rule="request_report: a failed view goes neither to context nor to fusion; a holdout view neither")
    jdump(d / "verdict.json", v)
    print(f"after: {len(v['passing'])} of {len(views)} views pass or warn (holdout {len(v['held_out'])}), failed "
          f"{v['failed']}; {rep['summary']['verdict_counts']}; earlier {len(specs)} folders; confidence placeholders "
          f"{len(placeholder)}; {v['report']}")
    return v


# --------------------------------------------------------------------------------------------- mock and rehearsal
def stage_mock(n):
    from gigasplat.api.mock import MockAtlas

    src = req_dir(n)
    if not (src / "request.json").exists():
        raise SystemExit(f"build request {n} first")
    dst = out_dir(n) / f"mock_p{n}"
    p1.copy_request(src, dst)
    mock = MockAtlas(splats=p1.t2_splats(32))
    mk = p1.mock_factory(mock, "mock", "mock")
    with mk(dst) as c:
        run_paid(c, dst, 1e9, backend="mock", profile="mock")
        run_paid(c, dst, 1e9, backend="mock", profile="mock")
    posts = mock.posts_by_task[TASK]
    print(f"request {n} mock: {posts} {TASK} POST(s) for two runs (want 1); the body passed the OpenAPI check")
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


def stage_rehearse(plan_dir, n, budget=None):
    from gigasplat.api.mock import MockAtlas

    root = out_dir(n) / "rehearse" / f"p{n}"
    if root.exists():
        shutil.rmtree(root)
    lane_j = req_dir(n) / "journal.jsonl"
    print(f"rehearse request {n} of {plan_dir}: build into {root}; lane journal {lane_j} "
          f"({'copied' if lane_j.exists() else 'absent: empty'}), mock transport, dummy key, profile {PROFILE}, "
          "backend atlas")
    stage_build(plan_dir, n, root)
    if lane_j.exists():
        shutil.copyfile(lane_j, root / "journal.jsonl")
    rehearse_paid(root, MockAtlas(splats=p1.t2_splats()), budget or jload(root / "quote.json")["cap"], lane_j)
    stage_after(root, make_client=lambda d: (_ for _ in ()).throw(SystemExit("after must not download here")))
    print(f"rehearse done: {root / 'verdict.json'}, {root / 'report' / 'report.html'}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "mock", "rehearse", "send", "after"])
    ap.add_argument("--request", type=int, required=True, help="request number n >= 2 (request 1 is t2_p1.py)")
    ap.add_argument("--plan", help="build / rehearse: the plan folder (requests.json, tree.json)")
    ap.add_argument("--paid-send", action="store_true", help="send: the paid POST (the lead only)")
    ap.add_argument("--retry-failed", action="store_true",
                    help="send: resend after a failure that created no operation (no charge), new key")
    ap.add_argument("--budget", type=float, help="send / rehearse: cap (default the worst case of the quote)")
    a = ap.parse_args(argv)
    n = a.request
    if n < 2:
        raise SystemExit("request 1 runs with scripts/pilot/t2_p1.py")
    if a.stage in ("build", "rehearse") and not a.plan:
        raise SystemExit(f"{a.stage} needs --plan <folder with requests.json and tree.json>")
    if a.stage == "build":
        stage_build(a.plan, n)
    elif a.stage == "mock":
        stage_mock(n)
    elif a.stage == "rehearse":
        stage_rehearse(a.plan, n, a.budget)
    elif a.stage == "send":
        d = req_dir(n)
        if not (d / "plan.json").exists():
            raise SystemExit(f"build request {n} first")
        cap = a.budget if a.budget is not None else jload(d / "quote.json")["cap"]
        if paid_stage(d, a.paid_send, cap, real_client, a.retry_failed) == "sent":
            stage_after(d)
    elif a.stage == "after":
        stage_after(req_dir(n))


if __name__ == "__main__":
    main()
