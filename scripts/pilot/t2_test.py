"""A paired test on «тест 2» (P4-R, docs/wip/pilot-run.md): does a generated view stop failing against an accepted frame
when that frame is in the request's context? Two operations with the same target cameras, prompt, parameters and seed;
only the context differs:
  arm A  the context the views had when they failed (their own requests' frames, cut to 11);
  arm B  the accepted frames that judge the views (mutual overlap >= 0.2, gen_checks' "checked" pair).

Why: P0d (lane pilot-checks) found that a pair with an earlier frame fails 7 / 104 when the frame was in the context and
16 / 63 when it was not. That is an association; the views were also picked because they failed, so some would pass on a
second roll with nothing changed: arm A measures that.

Stages (worktree root, venv python, under ``python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 --``); outputs
``work/pilot/t2_test1/`` (not in git):
  build     measures every failed view against every accepted frame (pairs.json), chooses the contexts, simulates the
            power, writes plan.json (the measure and what each result means, written BEFORE any send), table.md,
            cameras.json and A/ B/ (request.json, plan.json, quote.json). Refused once an arm is sent.
  mock      both bodies through the mock backend: one POST each, a resume without POST
  rehearse  builds into rehearse/ and runs THE PAID COMMAND on the mock transport with a dummy key: one POST per arm, the
            same command again posts nothing, a run cut after arm A posts B only, a cap that refuses, no flag holds; then after
  send      THE PAID STEP (the lead runs it, after the maintainer's yes): only with --paid-send, --budget = the cap of both
            arms together (default 1.25 x quote). A then B, one POST each; an arm already sent is never posted again
            (a wait that was cut is finished with free GETs); --retry-failed after a failure without an operation
  after     download if needed (free GETs), request_report per arm against the accepted frames fixed at build,
            A/verdict.json, B/verdict.json, result.json, result.md
The paid path itself is t2_pn.py's (``paid_stage``, ``run_paid``, journal, budget guard).
"""
from __future__ import annotations

import argparse
import itertools
import json
import pathlib
import shutil
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_pn as pn  # noqa: E402  (requests n >= 2: the bought frames, the bodies, the paid path)

p1 = pn.p1
ROOT, TASK, PY = pn.ROOT, pn.TASK, pn.PY
jload, jdump = pn.jload, pn.jdump
NAME = "t2_test1"
UPTO = 4                       # the accepted frames of requests 1 .. UPTO - 1 judge
ARMS = ("A", "B")
CTX = 11                       # context frames of one operation, the photo is one of them
MIN_M = 0.5                    # walk_plan.HIS_MIN_M: no context camera this close to a target (Atlas 422: a pure rotation)
# the views that go into the test, in the order they are sent, and why every other failed view stays out
TARGETS = ("N4-Y270P0", "N1-Y315P0", "N7-Y0P-45", "K27-Y0P0", "K45-Y270P-45", "K47-Y270P-45")
# views that had no full pair at all in their own check (coordinator, 22.12.2026): the verdict "unchecked" since P0e. They
# neither judge nor enter an arm, not even arm A, whose old context held one. K36-Y180P-45 stood here until its one-sided
# check failed it. Held against the verdicts that count (verdict_v2.json of the requests bought before P0e).
UNCHECKED = frozenset((
    "N0-S120P50", "N0-S180P25", "N0-S240P50", "N0-S270P25", "N0-S0P90", "N11-Y90P-45",         # request 1
    "N3-Y270P30", "N10-Y315P30", "N22-Y315P30",                                                # request 2
    "K32-Y315P30", "K38-Y270P30", "K46-Y315P30"))                                              # request 3, operation 2
NEED, LOW, HIGH = 3, 2, 4      # decide(): B better by >= NEED targets; "passes" <= LOW fails; "fails" >= HIGH fails (of 6)
SIM_N = 40000


def out_dir():
    return pn.PILOT / NAME


def arm_id(a):
    return f"t2-test1-{a}"


def command(cap):
    return (f"{PY} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {PY} -X utf8 scripts/pilot/t2_test.py send "
            f"--paid-send --budget {cap:g}")


# --------------------------------------------------------------------------------------------- what we have
def fid(name):
    """gen_checks frame name -> plan id: web_t2/000 -> photo, web_t2/003 -> his-003, real/04_N4-Y270P0 -> N4-Y270P0."""
    folder, stem = name.split("/")
    if folder == p1.WEB_T2.name:
        return "photo" if int(stem) == 0 else f"his-{int(stem):03d}"
    return stem.split("_", 1)[1]


def units():
    return [u for u in pn.bought_requests(UPTO) if u["line"] is not None and u["line"]["state"] == "succeeded"]


def hashes(us):
    return {u["tag"]: pn.file_sha(p1.verdict_file(u["d"])) for u in us}


def never_checked(us):
    """The unchecked views of the bought requests; a verdict older than the state: the accepted ones without a checked pair."""
    out = set()
    for u in us:
        ok = set(u["verdict"]["passing"])
        out |= {fid(r["frame"]) for r in jload(p1.report_dir(u["d"]) / "verdict.json")["frames"]
                if r["verdict"] == "unchecked" or r["frame"].split("/")[1] in ok and not r["checked_pairs"]}
    return out


def judge_specs():
    """His walk and the accepted views that were really checked, as gen_checks folder specs."""
    specs = []
    for s in pn.earlier_specs(UPTO):
        path, sel = s.rsplit("@", 1)
        if pathlib.Path(path) != p1.WEB_T2:
            cams = jload(pathlib.Path(path) / "cameras.json")["frames"]
            idx = [i for i in map(int, sel.split(","))
                   if pathlib.Path(cams[i]["imageAsset"]["localPath"]).stem.split("_", 1)[1] not in UNCHECKED]
            s = f"{path}@{','.join(map(str, idx))}"
        specs.append(s)
    return specs


def measure(cache=None):
    """Every failed view against every accepted frame, the unchecked ones too (arm A's choice needs what they see; they never
    judge, see ``checked``), by gen_checks.check_pair with unchanged thresholds, and the checked pairs
    of the bought requests with earlier frames (P0d's 7 / 104 and 16 / 63). Kept in ``cache`` while no verdict changed."""
    us = units()
    if never_checked(us) != UNCHECKED:
        raise SystemExit(f"the views without a checked pair are not the listed ones: {sorted(never_checked(us) ^ UNCHECKED)} "
                         "(requests checked before P0e: run their after again first)")
    key = hashes(us)
    if cache is not None and pathlib.Path(cache).exists() and jload(cache).get("verdicts") == key \
            and jload(cache).get("version") == 3:
        return jload(cache)
    from gigasplat.qa import gen_checks as g

    specs = pn.earlier_specs(UPTO)
    judges = [f for s in specs for f in g.load_frames(s, 320, earlier=True)]
    own = {t["view"]: u["tag"] for u in us for t in u["plan"]["views"]}
    th = g.load_thresholds(None, "narrow")
    views, rows = {}, []
    for u in us:
        ctx = list(u["plan"]["context"])
        cams = jload(u["d"] / "real" / "cameras.json")["frames"]
        stems = [pathlib.Path(f["imageAsset"]["localPath"]).stem for f in cams]
        idx = [i for i, s in enumerate(stems) if s in u["verdict"]["failed"]]
        for f in g.load_frames(f"{u['d'] / 'real'}@{','.join(map(str, idx))}", 320) if idx else []:
            ps = []
            for e in judges:
                if max(g.quick_overlap(e, f), g.quick_overlap(f, e)) < g.PIX["min_overlap"] * 0.5:
                    continue
                r, _ = g.check_pair(e, f)
                v = g.verdicts(r["scores"], th, r["checked"])
                ps.append(dict(judge=fid(e.name), same_request=own.get(fid(e.name)) == u["tag"], seen=r["overlap_ba"] or 0.0, shows=r["overlap_ab"] or 0.0,
                               ov=min(r["overlap_ab"] or 0.0, r["overlap_ba"] or 0.0), rot=r["rot_deg"], checked=r["checked"],
                               verdict=g.worst(v.values()), fails=[k for k, x in v.items() if x == "fail"],
                               dist=round(float(np.linalg.norm(e.p - f.p)), 3)))
            views[fid(f.name)] = dict(request=u["tag"], name=f.name.split("/")[1], old_context=ctx, pos=f.p.tolist(),
                                      pairs=sorted(ps, key=lambda r: -r["ov"]))
        rep = jload(p1.report_dir(u["d"]) / "gen_checks.json")
        early = set(rep["earlier"])
        for p in rep["pairs"]:
            if p["checked"] and (p["a"] in early) != (p["b"] in early):
                e, v = (p["a"], p["b"]) if p["a"] in early else (p["b"], p["a"])
                rows.append(dict(view=fid(v), request=u["tag"], judge=fid(e), inside=fid(e) in ctx, fail=p["verdict"] == "fail"))
    M = dict(version=3, verdicts=key, accepted=[fid(f.name) for f in judges], accepted_pos=[f.p.tolist() for f in judges],
             views=views, p0d=rows)
    if len(set(M["accepted"])) != len(M["accepted"]):
        raise SystemExit("two accepted frames share an id: stop")
    if cache is not None:
        pathlib.Path(cache).parent.mkdir(parents=True, exist_ok=True)
        jdump(cache, M)
    return M


# --------------------------------------------------------------------------------------------- the two contexts
def checked(M, t):
    """The judges of a view: the accepted frames it makes a checked pair with, without the ones never checked themselves."""
    return {p["judge"]: p for p in M["views"][t]["pairs"] if p["checked"] and p["judge"] not in UNCHECKED}


def his(j):
    return j == "photo" or j.startswith("his-")


def failing(M, t):
    return [j for j, p in checked(M, t).items() if p["verdict"] == "fail"]


def too_close(M, targets):
    """Accepted frames whose camera is within MIN_M of a target, whether or not they overlap: {frame: (target, metres)}."""
    P, out = np.asarray(M["accepted_pos"], float), {}
    for t in targets:
        d = np.linalg.norm(P - np.asarray(M["views"][t]["pos"], float), axis=1)
        out.update({M["accepted"][i]: (t, round(float(d[i]), 2)) for i in np.flatnonzero(d < MIN_M)})
    return out


def arm_a(M, targets, n=CTX):
    """The old contexts of the targets' requests without their unchecked frames, cut to ``n``: the frames all of them share,
    then the frames that see most of one of their OWN targets; in the order they had. -> (context, {dropped frame: the largest share of an own target})."""
    reqs = list(dict.fromkeys(M["views"][t]["request"] for t in targets))
    old = {r: next(M["views"][t]["old_context"] for t in targets if M["views"][t]["request"] == r) for r in reqs}
    order = [c for c in dict.fromkeys(c for r in reqs for c in old[r]) if c not in UNCHECKED]
    shared = [c for c in order if all(c in old[r] for r in reqs)]
    seen = {c: max([p["seen"] for t in targets if c in M["views"][t]["old_context"] for p in M["views"][t]["pairs"]
                    if p["judge"] == c] + [0.0]) for c in order}
    rest = sorted((c for c in order if c not in shared), key=lambda c: -seen[c])[:n - len(shared)]
    keep = [c for c in shared] + [c for c in order if c in rest]
    return keep, {c: round(seen[c], 3) for c in order if c not in keep}


def arm_b(M, targets, n=CTX):
    """The photo + the judges of the targets: his own frames first, then those a target failed against, then the largest
    overlap.
    -> (context, the judge pairs left out: [(target, judge, overlap, why)])."""
    close = too_close(M, targets)
    best = {}
    for t in targets:
        for j, p in checked(M, t).items():
            b = best.setdefault(j, [False, 0.0])
            b[0], b[1] = b[0] or p["verdict"] == "fail", max(b[1], p["ov"])
    best.pop("photo", None)
    pick = sorted((j for j in best if j not in close), key=lambda j: (not his(j), not best[j][0], -best[j][1]))[:n - 1]
    ctx = ["photo"] + sorted(pick, key=lambda j: (not his(j), -best[j][1]))
    out = [(t, j, p["ov"], f"its camera is {close[j][1]} m from {close[j][0]} (< {MIN_M} m)"
            if j in close else "no slot left") for t in targets for j, p in checked(M, t).items() if j not in ctx]
    return ctx, out


def served(M, n_max=8, top=1):
    """How many judge pairs the best context of 11 can hold for every number of targets (exhaustive over the views that
    failed against an earlier request's frame outside their old context)."""
    el = [t for t in M["views"] if any(j not in M["views"][t]["old_context"] and not checked(M, t)[j]["same_request"]
                                       for j in failing(M, t))]
    rows = {}
    for k in range(4, n_max + 1):
        got = []
        for T in itertools.combinations(el, k):
            ctx, _ = arm_b(M, T)
            bad = sum(j not in ctx for t in T for j in failing(M, t))
            tot = sum(len(checked(M, t)) for t in T)
            inn = sum(j in ctx for t in T for j in checked(M, t))
            got.append((bad, -inn / tot, inn, tot, T))
        got.sort(key=lambda x: x[:2])
        rows[k] = [dict(targets=list(x[4]), judge_pairs_inside=x[2], judge_pairs=x[3], failing_partners_outside=x[0])
                   for x in got[:top]]
    return rows


def pair_problems(bodies):
    """What makes the two bodies more than a change of context (empty = a fair pair)."""
    a, b = (bodies[x] for x in ARMS)
    bad = [f"the arms differ in {k}" for k in sorted(set(a) | set(b)) if k != "contextFrames" and a.get(k) != b.get(k)]
    if a["contextFrames"] == b["contextFrames"]:
        bad.append("the arms have the same context")
    if a["contextFrames"][0] != b["contextFrames"][0]:
        bad.append("the photo is not the first context frame of both arms")
    return bad


# --------------------------------------------------------------------------------------------- the measure
MEASURE = dict(
    primary="per target and arm: FAIL when the new view fails (unchanged thresholds: pair detectors, copy, depth scale "
            "against the photo) against at least one of the accepted frames of requests 1-3, the same frames for both "
            "arms (his 11 and ours that had a checked pair of their own); pass and warn are PASS. Only the "
            "frames that make a checked pair (overlap >= 0.2 both ways) with the new view in BOTH arms count, so both are "
            "judged by the same ones; a copy or a scale fail counts anyway. A target without such a frame was not checked: "
            "it is no pass, it is left out of both arms, like a target missing in one.",
    number="net = targets failed in A - targets failed in B",
    secondary=["failing / checked pairs of the targets with the accepted frames, by the place of the frame: in both "
               "contexts, in A only, in B only, in neither (does the conflict only move to a frame that is in neither?)",
               "the same for the weak pairs (overlap 0.1 .. 0.2, no verdict in the normal check), read as information",
               "pairs between the targets of one arm (made together) and the normal verdict of request_report",
               "the largest value / fail threshold of a target over its judges, A next to B"])
MEANING = dict(
    b_better=f"net >= {NEED}: the context is a cause and putting the judging frames in fixes it: the planner takes the rule",
    a_better=f"net <= -{NEED}: against the finding of P0d: no rule, look for what arm B lost (his frames near the target)",
    luck=f"at most {LOW} of 6 (a third) fail in both arms: the failures were luck of the roll: a failed view is simply rolled again",
    not_context=f"at least {HIGH} of 6 (two thirds) fail in both arms and |net| <= 1: the context is not it: look at the poses and depth",
    undecided="anything else (net = 2 is a hint, not a proof): no rule from this test alone; the same pair with a new seed; "
              "fewer than 5 checked targets decide only by net")
LIMITS = ("6 targets, one roll per arm: only a large effect can show (power below); one seed for both arms does not make the rolls "
          "equal (another context changes the picture); the targets were chosen because they failed, so arm A alone is not a "
          "fair failure rate; two of the 17 judge pairs are outside B's context; three targets were made with 27 and "
          "three with 20 other targets before, now with 5, the same in both arms")


def decide(n_a, n_b, n=6):
    """``n`` targets that count; the shares LOW and HIGH of 6 are kept for 5, with fewer only ``net`` can decide."""
    net = n_a - n_b
    if net >= NEED:
        return "b_better"
    if net <= -NEED:
        return "a_better"
    if n < 5:
        return "undecided"
    if 6 * max(n_a, n_b) <= LOW * n:
        return "luck"
    if 6 * min(n_a, n_b) >= HIGH * n and abs(net) <= 1:
        return "not_context"
    return "undecided"


def _sg(z):
    return 1 / (1 + np.exp(-z))


def power(M, targets, ctx, n=SIM_N, seed=1):
    """How often the test says "B better" when the effect of P0d is true. Model: a pair fails with logit a + b [frame not in
    the context] + s u, u ~ N(0, 1) per view (fitted to P0d's pairs by a grid, Gauss-Hermite over u). A new roll of a
    target: ``luck`` = a new u per arm (the old failure says nothing about the view), ``view`` = the u of the old roll
    given its old outcomes, the same in both arms (a hard view stays hard). ``cause`` = the best case: every pair that
    failed fails again with 0.9 while its frame is outside, 0.067 inside. ``none``: refitted without a context effect."""
    x, w = np.polynomial.hermite_e.hermegauss(31)
    w = w / w.sum()
    vs = sorted({(r["request"], r["view"]) for r in M["p0d"]})
    cnt = lambda f: np.array([[sum(f(r) for r in M["p0d"] if (r["request"], r["view"]) == v and r["inside"] == i)  # noqa: E731
                               for i in (True, False)] for v in vs])
    N, K = cnt(lambda r: 1), cnt(lambda r: r["fail"])

    def lik(nn, kk, a, b, s):
        pi, po = _sg(a + s * x), _sg(a + b + s * x)
        return pi ** kk[:, :1] * (1 - pi) ** (nn - kk)[:, :1] * po ** kk[:, 1:] * (1 - po) ** (nn - kk)[:, 1:]

    grid = lambda bs: max((float(np.log((lik(N, K, a, b, s) * w).sum(1)).sum()), float(a), float(b), float(s))  # noqa: E731
                          for a in np.arange(-6, -1.4, 0.2) for b in bs for s in np.arange(0, 3.7, 0.2))
    fit, fit0 = grid(np.arange(0, 4.1, 0.2)), grid([0.0])
    rng = np.random.default_rng(seed)
    js = {t: [(j, p["verdict"] == "fail") for j, p in checked(M, t).items()] for t in targets}
    out = {}
    for mode, (_, a, b, s) in (("luck", fit), ("view", fit), ("cause", fit), ("none_luck", fit0), ("none_view", fit0)):
        fails, pairs = np.zeros((n, 2, len(targets)), bool), np.zeros((n, 2), int)
        for i, t in enumerate(targets):
            old = M["views"][t]["old_context"]
            f = np.array([x_[1] for x_ in js[t]])
            was = np.array([j in old for j, _ in js[t]])
            post = lik(np.array([[was.sum(), (~was).sum()]]), np.array([[(f & was).sum(), (f & ~was).sum()]]), a, b, s)[0] * w
            u = x[rng.choice(len(x), n, p=post / post.sum())]
            for k, arm in enumerate(ARMS):
                ins = np.array([j in ctx[arm] for j, _ in js[t]])
                if mode == "cause":
                    p = np.broadcast_to(np.where(f & ~ins, 0.9, 0.067), (n, len(f)))
                else:
                    ui = u if mode.endswith("view") else x[rng.choice(len(x), n, p=w)]
                    p = _sg(a + b * ~ins + s * ui[:, None])
                hit = rng.random((n, len(f))) < p
                fails[:, k, i], pairs[:, k] = hit.any(1), pairs[:, k] + hit.sum(1)
        na, nb = fails[:, 0].sum(1), fails[:, 1].sum(1)
        words = np.array([decide(int(p_), int(q_), 6) for p_ in range(7) for q_ in range(7)]).reshape(7, 7)[na, nb] \
            if len(targets) == 6 else np.array(["undecided"] * n)
        out[mode] = dict(mean_failed_a=round(float(na.mean()), 2), mean_failed_b=round(float(nb.mean()), 2),
                         net_ge_2=round(float((na - nb >= 2).mean()), 3), net_ge_3=round(float((na - nb >= 3).mean()), 3),
                         says={k: round(float((words == k).mean()), 3) for k in MEANING},
                         mean_failing_pairs=[round(float(v), 2) for v in pairs.mean(0)])
    inn, ouh = [[sum(r["fail"] for r in M["p0d"] if r["inside"] == i), sum(r["inside"] == i for r in M["p0d"])] for i in (True, False)]
    return dict(p0d_inside=inn, p0d_outside=ouh, fit=dict(zip(("loglik", "a", "b", "s"), [round(v, 2) for v in fit])),
                fit_no_effect=dict(zip(("loglik", "a", "b", "s"), [round(v, 2) for v in fit0])), runs=n, scenarios=out)


# --------------------------------------------------------------------------------------------- build
def old_body(tag):
    return next(jload(u["d"] / "request.json") for u in units() if u["tag"] == tag)


def target_cameras(M, targets):
    """The cameras exactly as they were sent when the views failed."""
    cams = []
    for t in targets:
        u = next(u for u in units() if u["tag"] == M["views"][t]["request"])
        i = [v["view"] for v in u["plan"]["views"]].index(t)
        cams.append(jload(u["d"] / "request.json")["targetCameras"][i])
    return cams


def frame_entry(r):
    return {"imageAsset": p1.asset(r["image"]), "maskAsset": None, "camera": r["camera"],
            "depth": {"confidenceAsset": p1.asset(r["confidence"]), "depthAsset": p1.asset(r["depth"])}}


def next_seed(d):
    """The next seed no request of the lane has used, his walk included; the same in both arms, kept on a rebuild."""
    used = set(p1.walk_fields()[1])
    for pj in pn.PILOT.glob("t2_*/*/plan.json"):
        x = jload(pj)
        if x.get("request_id") not in map(arm_id, ARMS) and x.get("seed") is not None:
            used.add(int(x["seed"]))
    own = d / "plan.json"
    s = jload(own).get("seed") if own.exists() else None
    return int(s) if s is not None and int(s) not in used else max(used) + 1


def plan_axes():
    """Atlas rub world -> the planner frame the plans' tree.json and the Blender scene of «тест 2» use."""
    from gigasplat.plan.walk_plan import rub_to_plan

    return rub_to_plan(jload(p1.WEB_T2 / "tree_his.json")["frame_fix"])


def write_camera_list(path, targets, tcams, ctx, recs):
    """cameras.json for the Blender lane: every camera of both arms with its pose in both frames."""
    from gigasplat.api import convert

    Q, rows = plan_axes(), []
    for a in ARMS:
        for role, items in (("target", list(zip(targets, tcams))), ("context", [(c, recs[c]["camera"]) for c in ctx[a]])):
            for i, (k, cam) in enumerate(items):
                c2w = np.asarray(convert.frame_to_c2w(cam["extrinsics"]), float)
                P = np.eye(4)
                P[:3, :3], P[:3, 3] = Q @ c2w[:3, :3], Q @ c2w[:3, 3]
                rows.append(dict(id=f"{a}/{'' if role == 'target' else 'ctx/'}{i + 1:02d}_{k}", arm=a, role=role, view=k,
                                 fov_h_deg=round(p1.hfov(cam["intrinsics"]), 3), pose=P.round(6).tolist(), atlas_camera=cam))
    jdump(path, dict(test=NAME, frame="pose = c2w, planner frame (metres, z up), camera axes x right, y up, looking along -z; "
                                      "atlas_camera = the same camera as it is sent (rub world)",
                     note="the targets are the same cameras in both arms; only the context cameras differ", cameras=rows))
    return rows


def stage_build(d=None, cache=None, sim=SIM_N):
    d = pathlib.Path(d or out_dir())
    for a in ARMS:
        line = p1.sent_line(d / a / "journal.jsonl", arm_id(a))
        if line is not None:
            raise SystemExit(f"refused: arm {a} is sent (state {line['state']}, op {line.get('op_id')}): the test is not rebuilt")
    M = measure(cache or out_dir() / "pairs.json")
    targets = list(TARGETS)
    lost = [t for t in targets if t not in M["views"]]
    if lost:
        raise SystemExit(f"targets that are not failed views of requests 1-{UPTO - 1}: {lost}")
    ctx, (a_ctx, dropped), (b_ctx, left) = {}, arm_a(M, targets), arm_b(M, targets)
    ctx["A"], ctx["B"] = a_ctx, b_ctx
    old = {c for t in targets for c in M["views"][t]["old_context"]}
    if set(a_ctx + b_ctx) & UNCHECKED:
        raise SystemExit(f"an arm holds views that were never checked: {sorted(set(a_ctx + b_ctx) & UNCHECKED)}")
    close = too_close(M, targets)
    if any(c in close for a in ARMS for c in ctx[a]):
        raise SystemExit(f"a context camera is within {MIN_M} m of a target (Atlas 422): {close}")
    recs = {r["id"]: r for r in pn.map_context(list(dict.fromkeys(a_ctx + b_ctx)), UPTO)}   # refuses what is not accepted
    tcams = target_cameras(M, targets)
    olds = {M["views"][t]["request"]: old_body(M["views"][t]["request"]) for t in targets}
    base = [{k: v for k, v in o.items() if k not in ("contextFrames", "targetCameras")} for o in olds.values()]
    for b in base:
        b["modelParameters"] = {k: v for k, v in b["modelParameters"].items() if k != "seed"}
    if any(b != base[0] for b in base):
        raise SystemExit("the old requests differ in prompt or parameters: stop")
    known = [c for o in olds.values() for c in o["contextFrames"]]
    strange = [c for c in a_ctx if frame_entry(recs[c]) not in known]
    if strange:
        raise SystemExit(f"arm A: frames not as they were sent in the old contexts: {strange}")
    seed = next_seed(d)
    bodies = {a: dict(base[0], contextFrames=[frame_entry(recs[c]) for c in ctx[a]], targetCameras=tcams,
                      modelParameters=dict(base[0]["modelParameters"], seed=seed)) for a in ARMS}
    bad = pair_problems(bodies) + [x for a in ARMS for x in p1.check_p1_body(bodies[a], len(targets))]
    if bad:
        raise SystemExit(f"the pair is not fair or a body is wrong: {bad}")
    q = pn.quote(len(targets), True)
    total = dict(normal=2 * q["normal"], cap=2 * q["cap"])
    tplan = [dict(name=f"{i + 1:02d}_{t}", view=t, old=f"{M['views'][t]['request']} / {M['views'][t]['name']}")
             for i, t in enumerate(targets)]
    pw = power(M, targets, ctx, sim)
    judge_rows = {t: [dict(judge=j, overlap=p["ov"], old_verdict=p["verdict"], fails=p["fails"], in_a=j in ctx["A"],
                           in_b=j in ctx["B"]) for j, p in checked(M, t).items()] for t in targets}
    d.mkdir(parents=True, exist_ok=True)
    jdump(d / "plan.json", dict(
        test=NAME, question="does the judging frame in the context fix the failure?", targets=tplan, contexts=ctx,
        a_dropped=dropped, a_rule="the old contexts of requests 2 and 3 (operation 2): the 3 frames both had, then the frames "
        "that see most of one of their own targets; what is dropped sees at most the share given here of any own target; frames "
        "that came back unchecked are out",
        unchecked=sorted(UNCHECKED), a_unchecked=dict(in_the_old_contexts=sorted(old & UNCHECKED),
                                                      kept_in_a=sorted(set(a_ctx) & UNCHECKED)),
        b_rule=f"the photo, then every accepted and really checked frame with mutual overlap >= 0.2 with a target: his frames "
               f"first, then those a target failed against, then by overlap; {CTX} frames; no camera within {MIN_M} m of a target",
        b_left_out=[dict(target=t, judge=j, overlap=o, why=w_) for t, j, o, w_ in left], judges=judge_rows, seed=seed,
        served=served(M), measure=MEASURE, meaning=MEANING, limits=LIMITS, power=pw, quote_per_arm=q, quote=total,
        judge_specs=judge_specs(), judge_frames=len(set(M["accepted"]) - UNCHECKED),
        his_frames_see={t: {p["judge"]: p["seen"] for p in sorted(M["views"][t]["pairs"], key=lambda p: -p["seen"])
                            if his(p["judge"]) and p["seen"] >= 0.2} for t in targets}, photo=f"{p1.WEB_T2}@0", verdicts=M["verdicts"],
        body_sha1={}, command=command(total["cap"])))
    for i, a in enumerate(ARMS):
        (d / a).mkdir(exist_ok=True)
        jdump(d / a / "request.json", bodies[a])
        jdump(d / a / "quote.json", q)
        jdump(d / a / "plan.json", dict(request="test1", arm=a, request_id=arm_id(a), step=f"t2/test1/{a}", task=TASK,
                                        views=[dict(t, probe=False, holdout=False) for t in tplan], context=ctx[a], seed=seed,
                                        quote=q, profile=pn.PROFILE, key_env=pn.KEY_ENV, journal=str(d / a / "journal.jsonl"),
                                        command=command(total["cap"])))
    plan = jload(d / "plan.json")
    plan["body_sha1"] = {a: pn.file_sha(d / a / "request.json") for a in ARMS}
    jdump(d / "plan.json", plan)
    write_camera_list(d / "cameras.json", targets, tcams, ctx, recs)
    (d / "table.md").write_text(table(plan, M), encoding="utf-8")
    e = pw["scenarios"]
    print(f"{NAME}: {len(targets)} targets in both arms, seed {seed}; quote {q['normal']:g} per arm, {total['normal']:g} "
          f"together, cap {total['cap']:g}")
    print(f"  {len(set(M['accepted']) - UNCHECKED)} judges; views without a check of their own in the old contexts: {sorted(old & UNCHECKED)}, "
          f"kept in A: {sorted(set(a_ctx) & UNCHECKED)}, in B: none")
    print(f"  A {ctx['A']} (dropped {dropped})\n  B {ctx['B']}\n  judge pairs outside B: {left}")
    print(f"  power: P0d {pw['p0d_inside']} inside, {pw['p0d_outside']} outside; 'B better' when P0d's effect is true: luck "
          f"{e['luck']['net_ge_3']}, view {e['view']['net_ge_3']}, sole cause {e['cause']['net_ge_3']}; when there is none: "
          f"{e['none_luck']['net_ge_3']} / {e['none_view']['net_ge_3']}")
    print("cost: " + pn.lane_line())
    return d


# --------------------------------------------------------------------------------------------- the maintainer's table
DET_RU = dict(geometry="глубина", colour="цвет", free_space="сквозь предмет видно дальше", doubled="двойная поверхность",
              new_object="лишний или пропавший предмет", copy="копия", scale="масштаб")
WHY_RU = {
    "N4-Y270P0": "на этом месте другие стволы и корни, чем в трёх принятых кадрах; кадры её контекста это место почти не видели",
    "N1-Y315P0": "рядом с первой камерой и с теми же судьями: другое содержимое и другая глубина",
    "N7-Y0P-45": "корни и листья на воде у ствола не такие, как в принятом кадре, и цвет другой",
    "K27-Y0P0": "другое содержимое и глубина там же, где три принятых кадра запроса 2",
    "K45-Y270P-45": "форма сходится, не сходится только цвет деталей на земле (снято с другой стороны)",
    "K47-Y270P-45": "то же: только цвет земли, один судья"}
OUT_RU = {
    "N2-Y135P0": "почти весь контекст ушёл бы на неё одну; к тому же спор и с фото, а фото в контексте уже было",
    "N3-Y90P0": "мест на её судей нет; спор один, на границе порога",
    "K33-Y135P30": "мест на её судей нет; один из двух споров был с кадром, который в контексте уже стоял",
    "K37-Y135P30": "мест на её судей нет; один из двух споров был с кадром, который в контексте уже стоял",
    "K53-Y45P-45": "спор внутри своего запроса, а не с более ранним кадром",
    "K34-Y90P-45": "спор внутри своего запроса, с контрольным кадром, который в контекст не ставится",
    "N2-Y90P0": "кадр, с которым он спорит, в контексте уже был",
    "N17-Y180P30": "кадр, с которым он спорит, в контексте уже был",
    "K22-Y90P30": "кадр, с которым он спорит, в контексте уже был",
    "K20-Y135P30": "кадр, с которым он спорит, в контексте уже был",
    "K36-Y180P-45": "сверить его в обе стороны не с кем; не прошёл по глубине против одного кадра, который его видит"}


def look_ru(view):
    yaw, pitch = view.split("-Y")[1].split("P")
    p = int(pitch)
    return f"курс {yaw}°, " + ("прямо" if p == 0 else f"вниз {-p}°" if p < 0 else f"вверх {p}°")


def table(plan, M):
    pct = lambda v: f"{round(100 * v)} %"  # noqa: E731
    names = lambda xs: ", ".join("фото" if x == "photo" else x for x in xs) or "нет"  # noqa: E731
    L = ["# Парный тест: помогает ли положить в контекст тот кадр, который потом проверяет?", "",
         "Шесть камер, которые уже не прошли проверку, снимаем ещё раз дважды. Камеры, промпт, параметры и seed одинаковы, "
         "разный только контекст (до 11 кадров, которые модель видит перед собой).", "",
         "- **А, как было:** контекст, с которым эти кадры не прошли. Показывает, сколько прошло бы просто со второй попытки.",
         "- **Б, с судьями:** фото и принятые кадры, которые видят те же места и потом проверяют эти камеры.", "",
         f"Цена: {plan['quote_per_arm']['normal']:g} кредитов за каждую половину, вместе {plan['quote']['normal']:g}; "
         f"потолок {plan['quote']['cap']:g}. Пока ничего не отправлено.", "", "## Камеры", "",
         "| № | Камера | Почему не прошла | С какими кадрами спорит | Что видела в старом контексте | Что меняется в Б |",
         "|---|---|---|---|---|---|"]
    for i, t in enumerate(plan["targets"], 1):
        k, js = t["view"], plan["judges"][t["view"]]
        bad = [j for j in js if j["old_verdict"] == "fail"]
        dets = list(dict.fromkeys(DET_RU[x] for j in bad for x in j["fails"]))
        old = [j["judge"] for j in js if j["judge"] in M["views"][k]["old_context"]]
        off = [j for j in js if not j["in_b"]]
        L.append(f"| {i} | {k} (запрос {t['old'].split(' / ')[0].replace(' operation ', ', часть ')}), {look_ru(k)} | "
                 f"{WHY_RU[k]}. Проверка: {', '.join(dets)} | {names(j['judge'] for j in bad)} | "
                 f"{'из судей ' + names(old) if old else 'ни одного судьи'} | судей в контексте {sum(j['in_b'] for j in js)} из "
                 f"{len(js)}{'; без ' + ', '.join(j['judge'] + ' (' + pct(j['overlap']) + ')' for j in off) if off else ''} |")
    c = plan["contexts"]
    L += ["", "Судья: принятый кадр, у которого с камерой не меньше 20 % общего вида в обе стороны. "
          f"{len(plan['unchecked'])} кадров судьями не считаем и в контексты не ставим: их самих ни с чем не сверяли.", "", "## Контексты", "",
          f"- А: {names(c['A'])}.", f"- Б: {names(c['B'])}.", "",
          "Камеры взяты из двух запросов с разными контекстами, а мест 11. Поэтому А это общие для обоих кадры и те, что лучше "
          f"всего видели свои камеры. Выпали {len(plan['a_dropped'])} кадров, каждый видел не больше "
          f"{pct(max(plan['a_dropped'].values()))} любой своей камеры. "
          f"Из старых контекстов убраны кадры, которые сами ни с чем не сверены: {names(plan['a_unchecked']['in_the_old_contexts'])}.",
          "", "В Б не вошли: " + "; ".join(
              f"{x['judge']} для {x['target']} ({pct(x['overlap'])} общего вида: "
              f"{'его камера стоит слишком близко к другой камере теста, сервис может отказать' if 'm from' in x['why'] else 'не хватило места'})"
              for x in plan["b_left_out"]) + ".", "", "## Кто не вошёл в тест", ""]
    L += [f"- {k} (судей {len(checked(M, k))}): {OUT_RU[k]}." for k in M["views"] if k not in [t["view"] for t in plan["targets"]]]
    s = plan["power"]["scenarios"]
    lo, hi = sorted((s["luck"]["net_ge_3"], s["view"]["net_ge_3"]))
    n0 = max(s["none_luck"]["net_ge_3"], s["none_view"]["net_ge_3"])
    L += ["", "## Как читаем результат (записано до отправки)", "",
          f"Камера не прошла, если новый кадр спорит хотя бы с одним из {plan['judge_frames']} принятых кадров. Пороги прежние. "
          "Считаем только судей, с которыми новый кадр можно сверить в обеих половинах, чтобы А и Б проверяли одни и те же кадры. "
          "Если сверить не с кем, камера не считается ни прошедшей, ни провалившейся.", "",
          "| Итог | Что это значит |", "|---|---|",
          "| в Б не прошло на 3 или больше камер меньше, чем в А | контекст и есть причина, меняем правило планировщика |",
          "| в А и в Б не прошло не больше 2 | прошлые провалы были невезением, такие кадры просто переснимаем |",
          "| в А и в Б не прошло 4 или больше, разница не больше 1 | дело не в контексте, ищем в позах и глубине |",
          "| в А не прошло на 3 или больше меньше, чем в Б | правило не берём, смотрим, чего не хватило в Б |",
          "| иначе | решить нельзя; разница в 2 камеры это намёк, не доказательство |", "",
          "Отдельно смотрим, не переехал ли спор на кадры, которых нет ни в одном из двух контекстов.", "",
          "## Чего тест не покажет", "",
          f"Камер всего шесть. Если помощь от контекста такая, как в прошлых данных (не проходит 7 % пар вместо 25 %), тест "
          f"уверенно скажет «Б лучше» только в {round(100 * lo)}-{pct(hi)} случаев. Если отсутствие судьи и есть вся причина, то в "
          f"{pct(s['cause']['net_ge_3'])}. Ложное «Б лучше» без всякой помощи выпадает не чаще {pct(n0)}.", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------------------------- paid path
def gate(d):
    """An arm goes out only as built: both bodies unchanged and still a fair pair, no verdict of a judge changed."""
    plan = jload(d / "plan.json")
    moved = [a for a in ARMS if pn.file_sha(d / a / "request.json") != plan["body_sha1"].get(a)]
    if moved:
        raise SystemExit(f"refused: the body of arm {moved} changed since the build")
    bad = pair_problems({a: jload(d / a / "request.json") for a in ARMS})
    if bad:
        raise SystemExit(f"refused: not a fair pair: {bad}")
    now = hashes(units())
    old = [t for t, h in plan["verdicts"].items() if now.get(t) != h]
    if old:
        raise SystemExit(f"refused: the verdict of request {', '.join(old)} changed since the build: build the test again")
    return plan


def stage_send(d, paid, budget, make_client, retry_failed=False):
    """A, then B: one POST each. -> "held" | "sent" | "already-sent"."""
    plan = gate(d)
    state = {a: p1.sent_line(d / a / "journal.jsonl", arm_id(a)) for a in ARMS}
    left = [a for a in ARMS if state[a] is None]
    est = float(plan["quote_per_arm"]["estimate"])
    booked = sum(p1.spent(d / a / "journal.jsonl") for a in ARMS)
    print(f"{NAME}: to send {left or 'nothing'}; quote {plan['quote_per_arm']['normal']:g} per arm; booked {booked:g} + "
          f"{est * len(left):g} worst against the cap {budget:g}")
    if left and booked + est * len(left) > budget:
        raise SystemExit(f"cap {budget:g} < {booked + est * len(left):g} for arms {left}: refused before any upload or POST")
    for a in ARMS:
        if state[a] is None:
            if pn.paid_stage(d / a, paid, est, make_client, retry_failed) == "held":
                return "held"
        elif not (d / a / "real" / "frames.json").exists():
            print(f"arm {a}: sent before (state {state[a]['state']}, op {state[a].get('op_id')}): finishing with free GETs")
            download(d / a, make_client)
        else:
            print(f"arm {a}: already sent and downloaded, not sending again")
    return "sent" if left else "already-sent"


def download(d, make_client):
    with make_client(d) as c:
        p1.download("p1", c, pn.fetch(c, d), d)


def stage_mock(d=None):
    from gigasplat.api.mock import MockAtlas

    src = pathlib.Path(d or out_dir())
    splats = p1.t2_splats(32)
    for a in ARMS:
        dst = src / f"mock_{a}"
        p1.copy_request(src / a, dst)
        mock = MockAtlas(splats=splats)
        with p1.mock_factory(mock, "mock", "mock")(dst) as c:
            for _ in range(2):
                pn.run_paid(c, dst, 1e9, backend="mock", profile="mock")
        posts = mock.posts_by_task[TASK]
        print(f"arm {a} mock: {posts} {TASK} POST(s) for two runs (want 1); the body passed the OpenAPI check")
        if posts != 1:
            raise SystemExit("mock: the resume posted again")


def copy_test(src, dst, arms_with_state=()):
    """A copy of a built test; ``arms_with_state``: the arms copied with their journal and downloads."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    shutil.copyfile(src / "plan.json", dst / "plan.json")
    for a in ARMS:
        if a in arms_with_state:
            shutil.copytree(src / a, dst / a)
        else:
            p1.copy_request(src / a, dst / a)
    return dst


def rehearse_paid(d, mock, cap):
    """The paid command on the mock transport: whole, again, cut after A, under the cap, without the flag."""
    mk, posts = p1.mock_factory(mock), lambda: mock.posts_by_task[TASK]
    first = stage_send(d, True, cap, mk)
    n1 = posts()
    again = stage_send(d, True, cap, mk)
    n2 = posts()
    cut = copy_test(d, d.parent / f"{d.name}_cut", ("A",))
    shutil.rmtree(cut / "A" / "real")                            # A was posted, the download did not happen
    second = stage_send(cut, True, cap, mk)
    n3 = posts()
    low = copy_test(d, d.parent / f"{d.name}_cap")
    try:
        stage_send(low, True, cap - 1, mk)
        refused = False
    except SystemExit as e:
        refused = "refused before any upload" in str(e)
    held = stage_send(copy_test(d, d.parent / f"{d.name}_noflag"), False, cap, mk)
    ok = (first, n1, again, n2, second, n3 - n2, held, posts() - n3) == ("sent", 2, "already-sent", 2, "sent", 1, "held", 0)
    print(f"rehearsal: paid run {first}, {n1} POSTs (want 2, one per arm); again {again}, {n2 - n1} new; cut after A: "
          f"{n3 - n2} new (B only, A downloaded again: {(cut / 'A' / 'real' / 'frames.json').exists()}); cap {cap - 1:g} "
          f"{'refused before any POST' if refused else 'NOT REFUSED'}; no flag: {held}: {'PASSED' if ok and refused else 'FAILED'}")
    if not (ok and refused):
        raise SystemExit("rehearsal failed")


def stage_rehearse(budget=None):
    from gigasplat.api.mock import MockAtlas

    lane = out_dir()
    sent = [a for a in ARMS if p1.sent_line(lane / a / "journal.jsonl", arm_id(a)) is not None]
    if sent:
        raise SystemExit(f"arms {sent} are already sent: nothing to rehearse")
    d = lane / "rehearse" / "test"
    if d.parent.exists():
        shutil.rmtree(d.parent)
    stage_build(d, lane / "pairs.json")
    rehearse_paid(d, MockAtlas(splats=p1.t2_splats()), budget or jload(d / "plan.json")["quote"]["cap"])
    stage_after(d, lambda _: (_ for _ in ()).throw(SystemExit("after must not download here")))
    print("(the mock renders his point world: its verdicts say nothing about Atlas)")


# --------------------------------------------------------------------------------------------- after
def judge_arm(d, plan):
    """request_report of one arm against the accepted frames fixed at build. -> {view: the record of the measure}."""
    real = d / "real"
    no_depth, placeholder = p1.write_cameras(real)
    sys.path.insert(0, str(ROOT / "scripts" / "qa"))
    import request_report as rr

    rr.main([str(real), "--earlier", *plan["judge_specs"], "--photo", plan["photo"], "--out", str(d / "report")])
    return read_arm(d, plan, no_depth, placeholder)


def read_arm(d, plan, no_depth=(), placeholder=()):
    from gigasplat.qa import gen_checks as g

    rep, chk = jload(d / "report" / "verdict.json"), jload(d / "report" / "gen_checks.json")
    early, th = set(chk["earlier"]), chk["thresholds"]
    if len(early) != plan["judge_frames"]:
        raise SystemExit(f"{len(early)} judges read, {plan['judge_frames']} fixed at build: stop")
    ctx = plan["contexts"]
    place = lambda j: "both" if j in ctx["A"] and j in ctx["B"] else "A only" if j in ctx["A"] else \
        "B only" if j in ctx["B"] else "neither"  # noqa: E731
    by, out = {fid(r["frame"]): r for r in rep["frames"]}, {}
    for t in plan["targets"]:
        r = by.get(t["view"])
        if r is None:
            out[t["view"]] = dict(name=t["name"], missing=True)
            continue
        ps, inner = [], []
        for p in chk["pairs"]:
            if r["frame"] not in (p["a"], p["b"]):
                continue
            o = p["b"] if p["a"] == r["frame"] else p["a"]
            if o not in early:
                inner.append(dict(other=fid(o), checked=p["checked"], verdict=p["verdict"]))
                continue
            weak = p["overlapping"] and not p["checked"]
            v = g.verdicts(p["scores"], th, True) if weak else p["verdicts"]
            ps.append(dict(judge=fid(o), place=place(fid(o)), overlap=min(p["overlap_ab"] or 0.0, p["overlap_ba"] or 0.0),
                           checked=p["checked"], weak=weak, verdict=p["verdict"], would_be=g.worst(v.values()),
                           fails=[k for k, x in v.items() if x == "fail"], badness=p["badness"]))
        bad = [p for p in ps if p["verdict"] == "fail"]
        scale = r["detectors"].get("scale") == "fail"
        out[t["view"]] = dict(name=t["name"], missing=False, fail=bool(bad) or scale, scale_fail=scale,
                              failed_against=[dict(judge=p["judge"], place=p["place"], overlap=p["overlap"], fails=p["fails"])
                                              for p in bad],
                              checked=sum(p["checked"] for p in ps), worst=max([p["badness"] for p in ps] + [0.0]),
                              normal_verdict=r["verdict"], reasons=r["reasons"], pairs=[p for p in ps if p["checked"] or p["weak"]],
                              inside_request=inner)
    jdump(d / "verdict.json", dict(request=jload(d / "plan.json")["request_id"], report=str(d / "report" / "report.html"),
                                   views=out, passing=[x["name"] for x in out.values() if not x["missing"] and not x["fail"] and x["checked"]
                                                       and x["normal_verdict"] in p1.ACCEPTED],
                                   unchecked=[x["name"] for x in out.values() if not x["missing"] and x["normal_verdict"] == "unchecked"],
                                   no_depth=list(no_depth), confidence_placeholder=list(placeholder)))
    return out


def compare(plan, res):
    """The numbers fixed before the send. ``res``: {arm: read_arm(..)}."""
    here = [t["view"] for t in plan["targets"] if not any(res[a][t["view"]]["missing"] for a in ARMS)]
    met = {t: set.intersection(*({p["judge"] for p in res[a][t]["pairs"] if p["checked"]} for a in ARMS)) for t in here}
    use = [t for t in here if met[t]]
    bad = {a: {t: [p for p in res[a][t]["failed_against"] if p["judge"] in met[t] or "copy" in p["fails"]] for t in use} for a in ARMS}
    fail = {a: {t: bool(bad[a][t]) or res[a][t]["scale_fail"] for t in use} for a in ARMS}
    n = {a: sum(fail[a].values()) for a in ARMS}
    groups, weak = {}, {}
    for a in ARMS:
        for store, key, field in ((groups, "checked", "verdict"), (weak, "weak", "would_be")):
            for g_ in ("both", "A only", "B only", "neither"):
                ps = [p for t in use for p in res[a][t]["pairs"] if p[key] and p["place"] == g_]
                store.setdefault(g_, {})[a] = [sum(p[field] == "fail" for p in ps), len(ps)]
    inner = {a: [k // 2 for k in (sum(p["checked"] and p["verdict"] == "fail" for t in use for p in res[a][t]["inside_request"]),
                                  sum(p["checked"] for t in use for p in res[a][t]["inside_request"]))] for a in ARMS}
    own = {"A": ("both", "A only"), "B": ("both", "B only")}
    moved = {a: [t for t in use if bad[a][t] and not any(p["place"] in own[a] for p in bad[a][t])] for a in ARMS}
    word = decide(n["A"], n["B"], len(use))
    return dict(test=plan["test"], targets=use, missing=[t["view"] for t in plan["targets"] if t["view"] not in here],
                not_checked=[t for t in here if t not in use], judges_in_both_arms={t: sorted(met[t]) for t in here},
                failed=n, net=n["A"] - n["B"], says=word,
                meaning=MEANING[word], per_target={t: {a: dict(fail=fail[a][t], worst=res[a][t]["worst"],
                                                               failed_against=bad[a][t], fail_against_any=res[a][t]["fail"],
                                                               normal_verdict=res[a][t]["normal_verdict"]) for a in ARMS} for t in use},
                pairs_failed_of_checked=groups, weak_pairs_failed_of=weak, pairs_inside_the_arm=inner,
                fails_only_outside_own_context=moved)


SAYS_RU = dict(b_better="контекст с судьями помогает: правило планировщика меняем",
               a_better="старый контекст лучше: правило не берём, смотрим, чего не хватило в Б",
               luck="прошлые провалы были невезением: такие кадры просто переснимаем",
               not_context="дело не в контексте: ищем в позах и глубине",
               undecided="решить нельзя: разница меньше, чем договорились считать доказательством")


def result_md(c):
    ru = lambda x: "не прошла" if x["fail"] else "прошла"  # noqa: E731
    who = lambda x: ", ".join(p["judge"] for p in x["failed_against"]) or ("масштаб" if x["fail"] else "нет")  # noqa: E731
    L = ["# Парный тест: результат", "", f"Не прошло в А {c['failed']['A']} из {len(c['targets'])}, в Б {c['failed']['B']} из "
         f"{len(c['targets'])}. Вывод по правилу, записанному до отправки: {SAYS_RU[c['says']]}.", "",
         "| Камера | А, как было | спорит с | Б, с судьями | спорит с |", "|---|---|---|---|---|"]
    L += [f"| {t} | {ru(x['A'])} | {who(x['A'])} | {ru(x['B'])} | {who(x['B'])} |" for t, x in c["per_target"].items()]
    g_ = c["pairs_failed_of_checked"]["neither"]
    L += ["", f"Споры с кадрами, которых нет ни в одном контексте: А {g_['A'][0]} из {g_['A'][1]}, Б {g_['B'][0]} из {g_['B'][1]}.", ""]
    if c["missing"]:
        L += [f"Не вернулись и не считаются: {', '.join(c['missing'])}.", ""]
    if c["not_checked"]:
        L += [f"Сверить не с кем, не считаются ни прошедшими, ни провалившимися: {', '.join(c['not_checked'])}.", ""]
    return "\n".join(L)


def stage_after(d, make_client=None):
    d = pathlib.Path(d)
    plan, res = jload(d / "plan.json"), {}
    for a in ARMS:
        if not (d / a / "real" / "frames.json").exists():
            if p1.sent_line(d / a / "journal.jsonl", arm_id(a)) is None:
                print(f"arm {a} is not sent: no comparison yet")
                return None
            download(d / a, make_client or pn.real_client)
        res[a] = judge_arm(d / a, plan)
    c = compare(plan, res)
    jdump(d / "result.json", c)
    (d / "result.md").write_text(result_md(c), encoding="utf-8")
    print(f"after: failed A {c['failed']['A']}, B {c['failed']['B']} of {len(c['targets'])} (missing {c['missing']}, not checked "
          f"{c['not_checked']}); net "
          f"{c['net']} -> {c['says']}: {c['meaning']}")
    print("  unchecked views (neither accepted nor failed): "
          + ", ".join(f"{a} {len(u)} {u}" for a in ARMS for u in [jload(d / a / "verdict.json")["unchecked"]]))
    print(f"  pairs failed / checked by the place of the judge: {c['pairs_failed_of_checked']}; inside the arm "
          f"{c['pairs_inside_the_arm']}; -> {d / 'result.json'}")
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "mock", "rehearse", "send", "after"])
    ap.add_argument("--paid-send", action="store_true", help="send: the paid POSTs, one per arm (the lead only)")
    ap.add_argument("--retry-failed", action="store_true", help="send: resend an arm after a failure that created no operation")
    ap.add_argument("--budget", type=float, help="send / rehearse: the cap of both arms together (default 1.25 x quote)")
    a = ap.parse_args(argv)
    d = out_dir()
    if a.stage == "build":
        stage_build()
    elif a.stage == "rehearse":
        stage_rehearse(a.budget)
    else:
        if not (d / "plan.json").exists():
            raise SystemExit("build the test first")
        if a.stage == "mock":
            stage_mock()
        elif a.stage == "send":
            cap = a.budget if a.budget is not None else jload(d / "plan.json")["quote"]["cap"]
            if stage_send(d, a.paid_send, cap, pn.real_client, a.retry_failed) != "held":
                stage_after(d)
        elif a.stage == "after":
            stage_after(d)


if __name__ == "__main__":
    main()
