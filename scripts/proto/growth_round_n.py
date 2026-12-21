"""S13d: round N (N >= 2) of the maze walk (walk 2): one atlasGenerate, its checks, the next plan and the Studio window.

Every accepted frame is context (World Labs rule): his 17 frames plus the kept views of rounds 1..N-1, each with its
image, camera, depth and confidence as World Labs returned it. Targets: the views planned after round N-1
(``work/growth/round<N-1>/real/round<N>_plan.json``). Same prompt and fields as his walk, seed 59.

Stages (from the worktree root, under the memory guard):
    plan      S13f: plan round N from the fusion after round N-1 (kept views only) with the known-fraction window
              (--window, default 0.6,0.8), then ``build``; ``plan-show`` draws r<N>_00_plan_top.png and opens the
              result scene with round N's planned cameras in the Studio window
    build     request.json (local file names, no asset ids, no key) and plan.json with the quote in work/growth/round<N>
    mock      the body through the mock backend: upload, journal, budget guard, one POST, wait, download, resume
    policy-mock  a 403 CONTENT_POLICY on an optional confidence map: dropped, noted in the journal, sent once more;
              on a required image: the run stops
    rehearse  THE WHOLE PAID COMMAND on the mock transport with a dummy key: the atlas path with the lane's real journal
              (so the cap counts round 1), one POST, a resume that does not POST, a cap that refuses, then the agreement
              check, the next plan, the pictures and round<N>_result.blend headless; the mock renders his walk points
    send      THE PAID STEP. Without --paid-send it only prints what it would send. With it: one POST through the
              lane's journal (work/growth/round1/journal.jsonl) and the cap --budget (default 2000: spent + estimate
              must stay under it), download, then ``after``
    after     on downloaded frames: free-space agreement (round 1's calibrated solid level and threshold), fuse the
              kept views, plan round N+1 (not sent), r<N>_01/_02/_04 pictures, round<N>_result.blend in the Studio window
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import growth_round1 as r1  # noqa: E402
from growth_round1 import (BASE, BUDGET, CASE, KEY_ENV, LOCAL, PRESET, PROFILE, SEED, SHOW, FREE, OCC, PRESETS,  # noqa: E402
                           S, Known, Plan, fx_of, gp, memguard, read_depth, yaw_pitch_R)

JOURNAL = BASE / "round1" / "journal.jsonl"  # the lane's one journal: round 1's line is in it, so the cap counts it
CAL = r1.round_dir(1) / "free_agreement.json"  # solid level and threshold calibrated on his frames in S13c


def rdir(n):
    return BASE / f"round{n}"


# --------------------------------------------------------------------------------------------- accepted frames
CHECK_CAL = BASE / "check" / "calibration.json"  # S13e: the agreement check (growth_check.py)


# S13f: the known-fraction window of the planned views. The walk's planner used 0.35-0.85; views planned at about
# 40 % known contradicted the walk in 5 of 8 cases, while his own steps were about 90 % known (median). From round 3 on
# the window is 0.6-0.8 (about 0.7 known): an experiment on the keep rate; if it rises, this stays the default.
WINDOW = (0.6, 0.8)
WINDOW_WALK = (0.35, 0.85)


def dropped_his():
    """Frames of his that the S13e calibration leaves out of the agreement evidence (frame 000: its stored pose is off by
    the walk's 36.6 degree turn). S13f: they stay context, since World Labs posed frame 000 itself and used it as context
    in all 16 of his steps; only the check (growth_check.judge) leaves them out."""
    if not CHECK_CAL.exists():
        return set()
    return set(json.loads(CHECK_CAL.read_text(encoding="utf-8")).get("dropped_his", []))


def his_frames():
    """His 17 frames, all of them context; ``evidence`` is False for the ones the agreement check leaves out."""
    out = []
    drop = dropped_his()
    for m in r1.manifest():
        n = int(pathlib.Path(m["imageAsset"]["localPath"]).stem)
        out.append(dict(id=f"{n:03d}", round=0, evidence=n not in drop, image=r1.WEB2 / m["imageAsset"]["localPath"],
                        depth=r1.WEB2 / m["depth"]["depthAsset"]["localPath"],
                        confidence=r1.WEB2 / m["depth"]["confidenceAsset"]["localPath"], camera=m["camera"],
                        c2w=np.load(CASE / "frames_np" / f"{n:03d}.npz")["c2w"], kept=True))
    return sorted(out, key=lambda f: f["id"])


def round_views(n, src=None):
    """Returned views of round n with their free-space verdicts."""
    src = pathlib.Path(src or r1.round_dir(n))
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    keep = r1.verdicts(n, src)
    return [dict(id=rec["name"], round=n, src=src, rec=rec, image=src / rec["image"],
                 depth=src / rec["depth"] if rec.get("depth") else None,
                 confidence=src / rec["confidence"] if rec.get("confidence") else None, camera=rec["camera"],
                 c2w=r1.returned_c2w(rec), kept=keep[rec["name"]]) for rec in meta["frames"]]


def all_views(upto, srcs):
    return [v for k in range(1, upto + 1) for v in round_views(k, srcs.get(k))]


def cam_of(f):
    return dict(P=f["c2w"][:3, 3], R=f["c2w"][:3, :3], fx=float(f["camera"]["intrinsics"]["fx"]), id=f["id"],
                dropped=not f["kept"])


def prev_srcs(n):
    return {k: r1.round_dir(k) for k in range(1, n)}


# --------------------------------------------------------------------------------------------- the request
def journal_spent(journal=None):
    """Credits the lane's journal has spent on the atlas backend (the budget guard's own count)."""
    from gigasplat.jobs.budget import spent_by

    last = {}
    for x in pathlib.Path(journal or JOURNAL).read_text(encoding="utf-8").splitlines():
        if x.strip():
            line = json.loads(x)
            last[line["idem_key"]] = line
    return spent_by(last.values(), "atlas", PROFILE)


def stage_build(n, budget=BUDGET):
    from gigasplat.api import convert
    from gigasplat.jobs.prices import quote

    src_plan = r1.round_dir(n - 1) / f"round{n}_plan.json"
    planned = json.loads(src_plan.read_text(encoding="utf-8"))
    acc = his_frames() + [v for v in all_views(n - 1, prev_srcs(n)) if v["kept"]]
    missing = [f["id"] for f in acc if f["depth"] is None or f["confidence"] is None]
    if missing:
        raise SystemExit(f"context frames without depth or confidence: {missing}")

    def asset(p):
        return {"assetId": LOCAL + pathlib.Path(p).resolve().as_posix(), "url": None}
    ctx = [{"imageAsset": asset(f["image"]), "maskAsset": None, "camera": f["camera"],
            "depth": {"confidenceAsset": asset(f["confidence"]), "depthAsset": asset(f["depth"])}} for f in acc]
    intr = dict(r1.manifest()[0]["camera"]["intrinsics"])
    prompt, enhance, depth, b64, mp = r1.walk_prompt()
    targets, tplan = [], []
    for i, v in enumerate(planned["views"]):
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = yaw_pitch_R(v["yaw"], v["pitch"]), v["P"]
        f = convert.c2w_to_frame(r1.blender_c2w_to_api(c2w))
        targets.append({"extrinsics": {"position": list(f.position), "quaternion": list(f.quaternion),
                                       "coordinateSystem": "rub"}, "intrinsics": intr})
        tplan.append(dict(name=f"R{n}-{i + 1}", order=i, P_blender=v["P"], yaw=v["yaw"], pitch=v["pitch"], k=v["k"],
                          gain=v["gain"], parent=v["parent"], c2w_blender=c2w.tolist()))
    body = {"webhookUrl": None, "purgeContentOnOperationCompletion": None, "base64Outputs": b64, "contextFrames": ctx,
            "targetCameras": targets, "prompt": prompt, "enhancePrompt": enhance, "returnDepth": depth,
            "modelParameters": dict(json.loads(mp), seed=SEED)}
    r1body = json.loads((r1.OUT / "request.json").read_text(encoding="utf-8"))
    same = {k: body[k] == r1body[k] for k in r1body if k not in ("contextFrames", "targetCameras")}
    if set(body) != set(r1body) or not all(same.values()):
        raise SystemExit(f"fields differ from round 1's request: {same}")
    slots = len(targets) + len(ctx)
    q = quote("atlasGenerate", backend="atlas", targets=len(targets), slots=slots, return_depth=True)
    if q.credits > budget:
        raise SystemExit(f"estimate {q.display()} over the cap {budget:g}")
    out = rdir(n)
    out.mkdir(parents=True, exist_ok=True)
    (out / "request.json").write_text(json.dumps(body, indent=1), encoding="utf-8")
    plan = dict(case="web2", preset=PRESET, round=n, seed=SEED, targets=tplan, context=[f["id"] for f in acc],
                slots=slots, quote=dict(credits=q.credits, known=q.known, display=q.display(), note=q.note),
                budget=budget, journal=str(JOURNAL), planned_from=str(src_plan),
                window=planned.get("window"), k=[v["k"] for v in planned["views"]])
    (out / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"round {n} request: {len(targets)} targets {[t['name'] for t in tplan]} + {len(ctx)} context "
          f"{plan['context']}, seed {SEED}, prompt and fields as round 1 {sorted(same)}; quote {q.display()} credits "
          f"(unknown-price rule, 40 per slot x {slots}), cap {budget:g}")


def stage_mock(n):
    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas

    dst = rdir(n) / "mock"
    if dst.exists():
        shutil.rmtree(dst)
    mock = MockAtlas()
    with AtlasClient.for_mock(mock, profile="mock") as client:
        a = r1.run_request(client, "mock", "mock", dst / "journal.jsonl", dst, req_dir=rdir(n), n=n)
        b = r1.run_request(client, "mock", "mock", dst / "journal.jsonl", dst, req_dir=rdir(n), n=n)
    posts = mock.posts_by_task["atlasGenerate"]
    body = mock.task_requests("atlasGenerate")[0]["body"]
    (rdir(n) / "mock_posted_body.json").write_text(json.dumps(body, indent=1), encoding="utf-8")
    print(f"mock: {posts} atlasGenerate POST(s) for two runs (want 1), {len(a)}/{len(b)} frames, "
          f"{len(body['contextFrames'])} context, {len(body['targetCameras'])} targets, seed "
          f"{body['modelParameters'].get('seed')}; the body passed the OpenAPI check")
    if posts != 1:
        raise SystemExit("mock: the resume posted again")


def stage_policy_mock(n):
    """S13e: a 403 CONTENT_POLICY naming an optional asset (a confidence map) drops it and sends once more; one naming
    a required asset (an image) stops the run. On copies of round n's request in rdir(n)/policy_mock; nothing paid."""
    from gigasplat.api.client import AtlasClient, RunStopped
    from gigasplat.api.mock import MockAtlas

    class PolicyMock(MockAtlas):
        def __init__(self, key, **kw):
            super().__init__(**kw)
            self.policy_key = key  # "confidenceAsset" or "imageAsset": which asset the first POST refuses

        def _task(self, task, key, body):
            if task == "atlasGenerate" and self.policy_key:
                ctx = body["contextFrames"][3]
                aid = (ctx["depth"] if self.policy_key == "confidenceAsset" else ctx)[self.policy_key]["assetId"]
                self.policy_key = None
                return 403, {"detail": f"asset {aid} is not available under the content policy",
                             "code": "CONTENT_POLICY"}, None
            return super()._task(task, key, body)

    base = rdir(n) / "policy_mock"
    if base.exists():
        shutil.rmtree(base)
    out = {}
    for case in ("confidenceAsset", "imageAsset"):
        req = base / case
        req.mkdir(parents=True)
        for f in ("request.json", "plan.json"):
            shutil.copy(rdir(n) / f, req / f)
        before = json.loads((req / "request.json").read_text(encoding="utf-8"))
        mock = PolicyMock(case)
        jp = req / "journal.jsonl"
        with AtlasClient.for_mock(mock, profile="mock") as client:
            try:
                a = r1.run_request(client, "mock", "mock", jp, req / "out", req_dir=req, n=n)
                b = r1.run_request(client, "mock", "mock", jp, req / "out", req_dir=req, n=n)
                res = f"{len(a)}/{len(b)} frames"
            except RunStopped as exc:
                res = f"stopped: {exc}"
        posts = mock.task_requests("atlasGenerate")
        lines = [json.loads(x) for x in jp.read_text(encoding="utf-8").splitlines()]
        after_ = json.loads((req / "request.json").read_text(encoding="utf-8"))
        ctx3 = before["contextFrames"][3]
        out[case] = dict(result=res, posts=len(posts), states=[ln["state"] for ln in lines],
                         notes=sorted({ln["note"] for ln in lines if ln.get("note")}),
                         second_body_has_conf3=(len(posts) > 1 and "confidenceAsset" in
                                                posts[1]["body"]["contextFrames"][3]["depth"]),
                         request_json_changed=after_ != before,
                         dropped_file=ctx3["depth"].get("confidenceAsset", {}).get("assetId")
                         if not after_["contextFrames"][3]["depth"].get("confidenceAsset") else None,
                         log=(req / "policy_drops.log").read_text(encoding="utf-8").strip()
                         if (req / "policy_drops.log").exists() else None)
        print(f"{case}: {json.dumps(out[case], indent=1)}")
    c, i = out["confidenceAsset"], out["imageAsset"]
    ok = (c["posts"] == 2 and c["states"] == ["submitting", "failed", "submitting", "submitted", "succeeded"]
          and c["notes"] and not c["second_body_has_conf3"] and c["request_json_changed"] and c["log"]
          and c["result"].endswith("frames") and i["posts"] == 1 and i["result"].startswith("stopped")
          and not i["request_json_changed"] and i["log"] is None)
    (base / "result.json").write_text(json.dumps(dict(out, passed=bool(ok)), indent=1), encoding="utf-8")
    print(f"policy mock: {'PASSED' if ok else 'FAILED'}: optional confidence dropped and sent once more (2 POSTs, a "
          f"resume posts nothing); a refused image stops the run after 1 POST")
    if not ok:
        raise SystemExit("policy mock failed")


def walk_splats():
    """His walk points as splats in the API frame, so the mock returns his own world at the new cameras."""
    from gigasplat.geometry.splats import Splats

    P, C, F, _ = r1.known_points()
    n = len(P)
    C0 = 0.28209479177387814
    return Splats(pos=(np.c_[P, np.ones(n)] @ r1.A4)[:, :3], log_scale=np.log(np.repeat(np.clip(0.8 * F, 0.03, 2.0)[:, None],
                                                                                         3, 1)),
                  quat=np.tile([1.0, 0, 0, 0], (n, 1)), logit_opacity=np.full(n, 3.0), f_dc=(C / 255.0 - 0.5) / C0,
                  f_rest=np.zeros((n, 0)))


def stage_rehearse(n, budget=BUDGET):
    """The paid command end to end, with only the transport (mock) and the key (dummy) replaced; ``budget`` is the cap
    the real command will get (--budget)."""
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas
    from gigasplat.jobs.budget import BudgetRefused
    from gigasplat.jobs.profiles import SecretKey

    root = rdir(n) / "rehearsal"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    shutil.copyfile(JOURNAL, root / "journal.jsonl")  # round 1's real line: the cap sees what round 1 spent
    shutil.copyfile(JOURNAL, root / "journal-cap.jsonl")
    plan = json.loads((rdir(n) / "plan.json").read_text(encoding="utf-8"))
    mock = MockAtlas(splats=walk_splats())
    with AtlasClient(SecretKey("dummy"), profile=PROFILE, backend="atlas", transport=mock.transport,
                     asset_cache=AssetCache(root / "assets.jsonl")) as client:
        r1.run_request(client, "atlas", PROFILE, root / "journal.jsonl", root / "real", req_dir=rdir(n), n=n,
                       budget=budget)
        r1.run_request(client, "atlas", PROFILE, root / "journal.jsonl", root / "real", req_dir=rdir(n), n=n,
                       budget=budget)
        posts_two_runs = mock.posts_by_task["atlasGenerate"]
        spent = journal_spent()
        low = spent + plan["quote"]["credits"] - 1
        try:
            r1.run_request(client, "atlas", PROFILE, root / "journal-cap.jsonl", root / "capcheck", req_dir=rdir(n),
                           n=n, budget=low)
            refused = False
        except (BudgetRefused, SystemExit) as e:
            refused = str(e)
    posts = mock.posts_by_task["atlasGenerate"]
    print(f"rehearsal: cap {budget:g} (spent {spent:g} + estimate {plan['quote']['credits']:g} = "
          f"{spent + plan['quote']['credits']:g}); {posts_two_runs} POST for two runs (want 1); cap {low:g} < spent "
          f"{spent:g} + estimate "
          f"{plan['quote']['credits']:g}: {'refused before any POST' if refused and posts == 1 else 'NOT REFUSED'} "
          f"({refused}); POSTs in all {posts}")
    if posts_two_runs != 1 or posts != 1 or not refused:
        raise SystemExit("rehearsal failed")
    after(n, root / "real", root / "show", root, open_window=False)
    print(f"rehearsal done: pictures in {root / 'show'}, blend {root / f'round{n}_result.blend'} (headless, no window)")


def send_command(n, cap="<cap>"):
    py = r"C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe"
    return (f"{py} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {py} -X utf8 scripts/proto/growth_round_n.py "
            f"send --round {n} --paid-send --budget {cap}")


def stage_send(n, paid, budget=BUDGET):
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient
    from gigasplat.jobs.profiles import get_profile

    plan = json.loads((rdir(n) / "plan.json").read_text(encoding="utf-8"))
    spent = journal_spent()
    need = spent + plan["quote"]["credits"]
    print(f"about to send round {n}: 1 atlasGenerate, {len(plan['targets'])} targets + {len(plan['context'])} context "
          f"frames, profile {PROFILE}, estimate {plan['quote']['display']} credits; journal {JOURNAL} has spent "
          f"{spent:g}, so the cap must be >= {need:g}; cap {budget:g}"
          + ("" if budget >= need else " -> the budget guard would refuse it before any POST"))
    if not paid:
        print("held: this is the paid step; run again with --paid-send once the maintainer's go is in the lead's chat:")
        print("  " + send_command(n, f"{need:g}" if budget < need else f"{budget:g}"))
        return
    r1.registry_key()
    prof = get_profile(PROFILE)
    if prof.key_env != KEY_ENV:
        raise SystemExit(f"profile {PROFILE} must read {KEY_ENV}")
    with AtlasClient(prof.api_key(), profile=PROFILE, backend="atlas",
                     asset_cache=AssetCache(rdir(n) / "assets.jsonl")) as client:
        r1.run_request(client, "atlas", PROFILE, JOURNAL, r1.round_dir(n), req_dir=rdir(n), n=n, budget=budget)
    after(n, r1.round_dir(n), SHOW, rdir(n), open_window=True)


# --------------------------------------------------------------------------------------------- after the answer
def known_grid(G, z, views):
    """His walk (world.npz) plus the kept views fused: valid rays only, stride 8, weight = confidence."""
    K = Known(G, z["L"], z["seen"], z["sky"])
    fused = []
    for v in views:
        if not v["kept"] or v["depth"] is None:
            continue
        O, d, rng, valid, (_, cf) = r1.view_rays(v["src"], v["rec"], v["c2w"], stride=8)
        K.fuse(O[valid], d[valid], rng[valid], np.ones(int(valid.sum()), bool), cf[valid], S["t_far"])
        fused.append(v["id"])
    return K, fused


def ref_depths(views):
    """His 17 depth maps and the kept views' depth maps, NaN where confidence < CONF_MIN."""
    ref = r1.his_depths()
    for v in views:
        if not v["kept"] or v["depth"] is None:
            continue
        dr = read_depth(v["depth"]).astype(np.float32)
        cf = gp.scalar_image(v["confidence"]) if v["confidence"] else np.ones(dr.shape)
        ref[v["id"]] = (np.where(cf >= gp.CONF_MIN, dr, np.nan), v["c2w"], v["camera"]["intrinsics"])
    return ref


def freecheck(n, src):
    cal = json.loads(CAL.read_text(encoding="utf-8"))
    ls, thr = cal["l_solid"], cal["threshold"]
    G, z = r1.load_world()
    prev = [v for v in all_views(n - 1, prev_srcs(n))]
    K, fused = known_grid(G, z, prev)
    ref = ref_depths(prev)
    real = r1.free_report(src, K, G, ls, ref, (), f"[round {n}] ", save=True)
    for s in real:
        s["verdict"] = "agrees" if s["contra_ratio"] <= thr else "disagrees"
        s["margin_to_threshold"] = thr - s["contra_ratio"] if np.isfinite(s["contra_ratio"]) else None
        s["checked_share_of_frame"] = s["valid_px"] * (s["agree"] + s["contradict"])
    res = dict(l_solid=ls, threshold=thr, seen_tol=r1.SEEN_TOL, calibration=str(CAL), known_frames=sorted(ref, key=str),
               fused_views=fused, real=real,
               rule="keep when contradict / (agree + contradict) <= threshold (round 1's calibration on his frames); "
                    "known = his 17 frames + the kept views of earlier rounds")
    (src / "free_agreement.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(f"round {n}: kept {[s['name'] for s in real if s['verdict'] == 'agrees']}, dropped "
          f"{[s['name'] for s in real if s['verdict'] != 'agrees']} (threshold {thr * 100:.0f} %, solid >= {ls:.2f})")
    return res


def plan_next(n, src, window=WINDOW):
    """Round n+1 planned from the fusion after round n (his walk + the kept views), with the known-fraction window."""
    G, z = r1.load_world()
    S.update(k_lo=float(window[0]), k_hi=float(window[1]))
    srcs = {**prev_srcs(n), n: src}
    views = all_views(n, srcs)
    K, fused = known_grid(G, z, views)
    pre = PRESETS[PRESET]
    p = Plan(G, K, z["trunk_P"], z["trunk_R"], pre)
    n_front = p.update()
    cands = gp.candidates(p, K, True)
    drop = sorted(f"{k:03d}" for k in dropped_his())
    cams = [dict(c, dropped=False) for c in r1.trunk_cams(z)] + [cam_of(v) for v in views]
    sky_used = sum(t["pitch"] > 30 for k in range(1, n + 1)
                   for t in json.loads((rdir(k) / "plan.json").read_text(encoding="utf-8"))["targets"])
    picks = gp.select(cands, cams, pre, sky_used)
    acc = [c for c in cams if not c.get("dropped")]
    for v in picks:
        X = G.centre(v["known_lin"][:400]) if len(v["known_lin"]) else v["P"][None] - v["R"][:, 2][None] * 5
        cnt = gp.project_count(acc, X)
        v["parent"], v["parent_P"], v["X"] = acc[int(np.argmax(cnt))]["id"], acc[int(np.argmax(cnt))]["P"], X
    reqs = gp.group(picks, acc) if picks else []
    ctx_all = len(acc)
    q = S["credits_per_slot"] * (len(picks) + ctx_all)
    nxt = dict(fused=fused, dropped=[c["id"] for c in cams if c.get("dropped")], context=[c["id"] for c in acc],
               evidence_out=drop, frontier_voxels=n_front,
               openings=p.openings, views=[dict(P=[round(float(x), 2) for x in v["P"]], yaw=round(v["yaw"], 1),
                                                pitch=round(v["pitch"], 1), k=round(v["k"], 3), gain=round(v["gain"], 3),
                                                parent=v["parent"], request=v["request"]) for v in picks],
               requests=reqs, accepted_frames=ctx_all, one_request_all_context_credits=q, sent=False,
               window=list(window), window_walk=list(WINDOW_WALK),
               candidates=dict(all=len(cands), in_window=int(sum(window[0] <= c["k"] <= window[1] for c in cands))))
    (src / f"round{n + 1}_plan.json").write_text(json.dumps(nxt, indent=1), encoding="utf-8")
    print(f"round {n + 1} (not sent): window {window[0]:.2f}-{window[1]:.2f} ({nxt['candidates']['in_window']} of "
          f"{len(cands)} candidates in it); {len(picks)} views k={[round(v['k'], 2) for v in picks]}; as one request with all "
          f"{ctx_all} accepted frames as context: {len(picks) + ctx_all} slots, >= {q} credits; fused {fused}")
    return dict(G=G, z=z, K=K, views=views, picks=picks, reqs=reqs, credits=q, acc=acc, fused=fused,
                window=list(window), evidence_out=drop)


def parent_of(v, acc):
    O, d, rng, valid, _ = r1.view_rays(v["src"], v["rec"], v["c2w"], stride=8)
    if not valid.any():
        return None
    X = (O[valid] + d[valid] * rng[valid, None])[:: max(1, int(valid.sum()) // 400)]
    cnt = gp.project_count(acc, X)
    return acc[int(np.argmax(cnt))]["id"]


def verdict_words(a, fa):
    """One caption line for a view's verdict (S13e check, or the S13c one for old files)."""
    if fa.get("check") != "S13e":
        return (f"совпало {a['agree'] * 100:.0f} %, противоречит {a['contradict'] * 100:.0f} %, новое "
                f"{a['new'] * 100:.0f} % (противоречий {a['contra_ratio'] * 100:.0f} % при пороге "
                f"{fa['threshold'] * 100:.0f} %)")
    edges = (f"края {'совпадают' if a['dE'] > fa['dE_min'] else 'не совпадают'} ({a['E']:+.2f})"
             if a.get("cover") and a["cover"] >= fa["c_min"] else "сравнить не с чем")
    if a["mode"] != "depth":
        return (f"по глубине проверено {a['checked_share_of_frame'] * 100:.0f} % кадра (< {fa['e_min'] * 100:.0f} %): "
                f"это новое; {edges}")
    lock = "встаёт на своё место" if a["dD"] > fa["dD_min"] else "не держит своё место"
    return (f"по глубине проверено {a['checked_share_of_frame'] * 100:.0f} % кадра; противоречий "
            f"{a['contra_ratio'] * 100:.0f} % (потолок {fa['threshold'] * 100:.0f} %), глубина {lock}; {edges}")


def top_map(nx, m, top, label):
    """The maze from above: walk-2 free space and surfaces after the fusion in ``nx``, his path, the returned views of
    the rounds (colour = sending order, crossed = dropped) and round ``m``'s planned cameras (``label(i, view)``)."""
    from growth_show import Frame, arrow, draw_trunk, font, marker, snap_rgb, text_halo

    G, z, K = nx["G"], nx["z"], nx["K"]
    res = json.loads((CASE / "growth.json").read_text(encoding="utf-8"))
    crop = res[PRESET]["crop"]
    fr = Frame(G, crop, z["trunk_P"], False, 1100)
    c0, c1 = np.array(crop["c0"]), np.array(crop["c1"])
    st = K.state.reshape(tuple(G.shape))[c0[0]:c1[0], c0[1]:c1[1], c0[2]:c1[2]]
    snap = np.stack([np.minimum((st == FREE).sum(2), 255), np.minimum((st == OCC).sum(2), 255)]).astype(np.uint8)
    img = Image.new("RGB", (30 + fr.W + 330, top + fr.H + 30), (255, 255, 255))
    img.paste(Image.fromarray(snap_rgb(snap)).resize((fr.W, fr.H)), (30, top))
    d2 = ImageDraw.Draw(img)
    views, picks = nx["views"], nx["picks"]
    for v in picks:
        (x, y), (x2, y2) = fr.px(v["P"], 30, top)[0], fr.px(v["parent_P"], 30, top)[0]
        d2.line([x, y, x2, y2], fill=(110, 110, 110), width=1)
    draw_trunk(d2, fr, z["trunk_P"], z["trunk_n"], 30, top)
    for v in views:
        x, y = fr.px(v["c2w"][:3, 3], 30, top)[0]
        fwd = -v["c2w"][:3, 2]
        col = r1.ROUND_RGB.get(v["round"], (90, 90, 90))
        arrow(d2, x, y, fwd[0], -fwd[1], 22, col, 3)
        marker(d2, x, y, 8, col, True, not v["kept"])
        text_halo(d2, (x + 11, y - 6), v["id"], (0, 0, 0), font(15, True))
    col = r1.ROUND_RGB.get(m, (90, 90, 90))
    for i, v in enumerate(picks):
        x, y = fr.px(v["P"], 30, top)[0]
        fwd = -v["R"][:, 2]
        arrow(d2, x, y, fwd[0], -fwd[1], 18, col, 3)
        marker(d2, x, y, 7, col, False)
        text_halo(d2, (x + 8, y - 20), label(i, v), (0, 0, 0), font(15, True))
    return img, d2


def plan_top(n, nx, show=SHOW):
    """S13f r<n>_00_plan_top.png: all rounds so far in their sending colours (crossed = dropped) and round n as planned,
    each planned camera with its known fraction."""
    from growth_show import cams_word, font

    show.mkdir(parents=True, exist_ok=True)
    picks, views = nx["picks"], nx["views"]
    img, d2 = top_map(nx, n, 164, lambda i, v: f"R{n}-{i + 1} · {v['k'] * 100:.0f} %")
    old_k = {k: [t["k"] for t in json.loads((rdir(k) / "plan.json").read_text(encoding="utf-8"))["targets"]]
             for k in range(1, n)}
    kept = [v["id"] for v in views if v["kept"]]
    his = [c for c in nx["acc"] if not str(c["id"]).startswith("R")]
    win = nx["window"]
    d2.text((30, 12), f"Раунд {n} по плану (не отправлен): ближе к известному, окно «известно» "
            f"{win[0] * 100:.0f}–{win[1] * 100:.0f} %", fill=(0, 0, 0), font=font(23, True))
    d2.text((30, 44), "Цвет — порядок отправки: синий — раунд 1, оранжевый — раунд 2, зелёный — раунд "
            f"{n} (план, квадраты); кружки стоят там, где World Labs вернул камеры, перечёркнутые отброшены",
            fill=(30, 30, 30), font=font(16))
    d2.text((30, 66), f"Раунд {n}: {cams_word(len(picks))}, известно "
            + ", ".join(f"{v['k'] * 100:.0f}" for v in picks) + " % (раунды "
            + ", ".join(f"{k}: " + ", ".join(f"{x * 100:.0f}" for x in ks) + " %" for k, ks in old_k.items())
            + ")", fill=(30, 30, 30), font=font(16))
    d2.text((30, 88), f"Одним запросом с {len(nx['acc'])} кадрами контекста (ваши {len(his)} и {', '.join(kept)}): "
            f"≥ {nx['credits']} кредитов", fill=(30, 30, 30), font=font(16))
    d2.text((30, 110), "Фон: зелёное — открытое пространство по вашим и принятым кадрам, серое — поверхности, белое — "
            "неизвестно", fill=(90, 90, 90), font=font(15))
    gone = nx.get("evidence_out") or []
    d2.text((30, 132), f"Опыт: сейчас принято {len(kept)} из {len(views)}; если при ~70 % известного принимают чаще, окно "
            "остаётся" + (f"; ваш кадр {', '.join(gone)} — в контексте, но не в проверке" if gone else ""),
            fill=(150, 30, 30), font=font(15, True))
    out = show / f"r{n}_00_plan_top.png"
    img.save(out)
    return out


def pictures(n, src, show, fa, nx):
    from growth_show import cams_word, font

    show.mkdir(parents=True, exist_ok=True)
    free = {s["name"]: s for s in fa["real"]}
    thr = fa["threshold"]
    tag = "" if src.resolve() == r1.round_dir(n).resolve() else " [репетиция на макете]"
    views = nx["views"]
    mine = [v for v in views if v["round"] == n]
    earlier = [v for v in views if v["round"] < n and v["kept"]]
    acc_frames = {f["id"]: f for f in his_frames() + earlier}
    acc_cams = [cam_of(f) for f in acc_frames.values()]
    plan = json.loads((rdir(n) / "plan.json").read_text(encoding="utf-8"))
    tk = {t["name"]: t for t in plan["targets"]}
    # ---- r<n>_01: new frame next to the accepted frame it shares most with
    sheet = Image.new("RGB", (40 + 2 * 620, 80 + len(mine) * 400), (255, 255, 255))
    dr = ImageDraw.Draw(sheet)
    dr.text((20, 12), f"Раунд {n} на лабиринте: новые кадры World Labs и принятые кадры рядом{tag}", fill=(0, 0, 0),
            font=font(24, True))
    dr.text((20, 46), "слева новый кадр, справа принятый кадр (ваш или принятый раньше), с которым у него больше всего "
            "общей видимой части", fill=(60, 60, 60), font=font(16))
    for i, v in enumerate(mine):
        y = 80 + i * 400
        a = free[v["id"]]
        ok = a["verdict"] == "agrees"
        par = parent_of(v, acc_cams) or tk[v["id"]]["parent"]
        dr.text((20, y + 4), f"{v['id']}: {'принят' if ok else 'отброшен'} — " + verdict_words(a, fa),
                fill=(20, 120, 40) if ok else (190, 30, 30), font=font(16, True))
        dr.text((20, y + 26), f"известно по плану {tk[v['id']]['k'] * 100:.0f} %; World Labs дал глубину на "
                f"{a['valid_px'] * 100:.0f} % кадра", fill=(60, 60, 60), font=font(15))
        dr.text((20 + 620, y + 26), f"принятый кадр {par}", fill=(0, 0, 0), font=font(15, True))
        sheet.paste(Image.open(v["image"]).convert("RGB").resize((608, 342)), (20, y + 48))
        pim = acc_frames[par]["image"] if par in acc_frames else None
        sheet.paste(Image.open(pim).convert("RGB").resize((608, 342)) if pim else Image.new("RGB", (608, 342), (40, 40, 40)),
                    (20 + 620, y + 48))
    sheet.save(show / f"r{n}_01_new_views.png")
    # ---- r<n>_02: top map after round n, rounds 1..n at their returned poses, round n+1 planned
    img, d2 = top_map(nx, n + 1, 142, lambda i, v: str(n + 1))
    picks = nx["picks"]
    kept_n = [v["id"] for v in mine if v["kept"]]
    d2.text((30, 12), f"Лабиринт после раунда {n}{tag}: что вернул World Labs и куда идти в раунде {n + 1}",
            fill=(0, 0, 0), font=font(23, True))
    d2.text((30, 44), f"Раунды 1–{n} (кружки; синий — раунд 1, оранжевый — раунд 2) стоят там, где World Labs вернул "
            "камеры; перечёркнутые отброшены", fill=(30, 30, 30), font=font(16))
    d2.text((30, 66), f"Раунд {n + 1} ({cams_word(len(picks))}, зелёные квадраты) — план, не отправлен; одним запросом "
            f"со всеми {len(nx['acc'])} принятыми кадрами ≥ {nx['credits']} кредитов", fill=(30, 30, 30), font=font(16))
    d2.text((30, 90), "Фон: зелёное — открытое пространство по вашим и принятым кадрам, серое — поверхности, белое — "
            "неизвестно", fill=(90, 90, 90), font=font(15))
    if fa.get("check") == "S13e":
        why = {a["name"]: ("новое, края совпадают" if a["mode"] != "depth" else "глубина и края на месте")
               for a in fa["real"]}
        how = "; ".join(f"{v} — {why.get(v, '')}" for v in kept_n) or "ничего не встало на место"
    else:
        how = "проверка пустого пространства"
    gone = sorted(f"{k:03d}" for k in fa.get("dropped_his", []))
    d2.text((30, 112), f"Раунд {n}: принято {len(kept_n)} из {len(mine)} ({how}; r{n}_04); отброшенные перечёркнуты"
            + (f"; ваш кадр {', '.join(gone)} — в контексте, но не в проверке: его поза расходится с остальными"
               if gone else ""),
            fill=(150, 30, 30), font=font(15, True))
    img.save(show / f"r{n}_02_top_real.png")
    # ---- r<n>_04: accepted points over each new frame and the free-space classes
    Pk, Ck, Fk, _ = r1.known_points()
    extra = []
    for v in earlier:
        O, d, rng, valid, _ = r1.view_rays(v["src"], v["rec"], v["c2w"], stride=4)
        im = np.asarray(Image.open(v["image"]).convert("RGB"))
        vv, uu = np.mgrid[2:im.shape[0]:4, 2:im.shape[1]:4]
        extra.append((O[valid] + d[valid] * rng[valid, None], im[vv, uu].reshape(-1, 3)[valid],
                      rng[valid] * 4 / float(v["camera"]["intrinsics"]["fx"])))
    if extra:
        Pk = np.vstack([Pk] + [e[0] for e in extra])
        Ck = np.vstack([Ck] + [e[1] for e in extra])
        Fk = np.concatenate([Fk] + [e[2] for e in extra])
    w, h = 480, 270
    ov_img = Image.new("RGB", (20 + 3 * (w + 10), 92 + len(mine) * (h + 52)), (255, 255, 255))
    d4 = ImageDraw.Draw(ov_img)
    d4.text((20, 10), f"Раунд {n}: ложатся ли новые кадры на принятые? Принятые точки поверх кадра World Labs{tag}",
            fill=(0, 0, 0), font=font(23, True))
    d4.text((20, 42), "слева кадр World Labs; в середине ваши точки и точки принятых кадров раньших раундов наполовину "
            "прозрачно поверх него; справа проверка по пустому пространству:", fill=(60, 60, 60), font=font(15))
    x0 = 20
    for c, txt in ((r1.FREE_COL[1], "совпало с принятой глубиной"), (r1.FREE_COL[2], "стоит там, где принятые кадры видели насквозь"),
                   (r1.FREE_COL[3], "луч прошёл сквозь известную поверхность"), (r1.FREE_COL[4], "новое"),
                   ((200, 200, 200), "World Labs не дал глубины")):
        d4.rectangle([x0, 68, x0 + 14, 82], fill=c)
        d4.text((x0 + 20, 66), txt, fill=(40, 40, 40), font=font(14))
        x0 += 30 + int(d4.textlength(txt, font=font(14)))
    for i, v in enumerate(mine):
        y = 92 + i * (h + 52)
        fx = float(v["camera"]["intrinsics"]["fx"])
        im = np.asarray(Image.open(v["image"]).convert("RGB").resize((w, h)), np.float64)
        dk, rgbk, _ = r1.zbuffer(Pk, v["c2w"][:3, :3], v["c2w"][:3, 3], fx, w, h, Ck, Fk)
        kn = np.isfinite(dk)
        ov = im.copy()
        ov[kn] = 0.5 * im[kn] + 0.5 * rgbk[kn]
        cls = np.load(src / f"{v['id']}-free.npy")
        tint = np.full(cls.shape + (3,), 200, np.uint8)
        for k, c in r1.FREE_COL.items():
            tint[cls == k] = c
        tint = np.asarray(Image.fromarray(tint).resize((w, h), Image.NEAREST), np.float64)
        fc = 0.45 * im.mean(2, keepdims=True).repeat(3, 2) + 0.55 * tint
        a = free[v["id"]]
        ok = a["verdict"] == "agrees"
        d4.text((20, y + 4), f"{v['id']}: {'принят' if ok else 'отброшен'} — " + verdict_words(a, fa) +
                f"; принятые точки покрывают {kn.mean() * 100:.0f} % кадра", fill=(20, 120, 40) if ok else (190, 30, 30),
                font=font(15, True))
        for j, arr in enumerate((im, ov, fc)):
            ov_img.paste(Image.fromarray(arr.clip(0, 255).astype(np.uint8)), (20 + j * (w + 10), y + 28))
    ov_img.save(show / f"r{n}_04_overlay.png")
    print(f"pictures: {[str(show / f'r{n}_{s}.png') for s in ('01_new_views', '02_top_real', '04_overlay')]}")


def after(n, src, show, out_dir, open_window):
    memguard.require_free(f"round {n} checks")
    src = pathlib.Path(src)
    import growth_check
    fa = growth_check.judge(n, src, all_views(n - 1, prev_srcs(n)))
    nx = plan_next(n, src)
    pictures(n, src, show, fa, nx)
    del nx
    r1.stage_result_blend(n, open_window=open_window, srcs={**prev_srcs(n), n: src}, out_dir=out_dir,
                          shot=show / f"r{n}_05_blender.png")


def stage_plan(n, window, budget):
    """S13f: round n planned from the fusion after round n-1 (kept views only) with ``window``, then its request."""
    memguard.require_free(f"round {n} plan")
    nx = plan_next(n - 1, r1.round_dir(n - 1), window)
    del nx
    stage_build(n, budget)


def planned_cams(n):
    """Round n's planned cameras from its plan.json, as the result scene draws them."""
    plan = json.loads((rdir(n) / "plan.json").read_text(encoding="utf-8"))
    return dict(n=n, views=[dict(name=t["name"], c2w=t["c2w_blender"], k=t["k"],
                                 marker_rgb=list(r1.ROUND_RGB.get(n, (90, 90, 90)))) for t in plan["targets"]])


def stage_plan_show(n, window, open_window):
    """S13f: r<n>_00_plan_top.png, and the result of rounds 1..n-1 with round n's planned cameras in their round colour
    (round<n>/round<n>_plan.blend) in the Studio window in place of the one before."""
    memguard.require_free(f"round {n} plan pictures")
    nx = plan_next(n - 1, r1.round_dir(n - 1), window)
    out = plan_top(n, nx)
    print(f"picture: {out}")
    del nx
    r1.stage_result_blend(n - 1, open_window=open_window, out_dir=rdir(n), name=f"round{n}_plan",
                          planned=planned_cams(n), shot=SHOW / f"r{n}_00_blender.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["plan", "plan-show", "build", "mock", "policy-mock", "rehearse", "send", "after"])
    ap.add_argument("--round", type=int, default=2)
    ap.add_argument("--paid-send", action="store_true", help="send: the paid POST (only on the maintainer's go)")
    ap.add_argument("--budget", type=float, default=BUDGET,
                    help=f"build, rehearse, send: the cap on spent + estimate in the lane's journal (default {BUDGET:g})")
    ap.add_argument("--window", default=",".join(f"{x:g}" for x in WINDOW),
                    help="plan, plan-show: the known-fraction window of the planned views (default %(default)s)")
    ap.add_argument("--no-window", action="store_true", help="after, plan-show: write the .blend headless, open nothing")
    a = ap.parse_args()
    if a.round < 2:
        raise SystemExit("round 1 is growth_round1.py")
    window = tuple(float(x) for x in a.window.split(","))
    if a.stage == "plan":
        stage_plan(a.round, window, a.budget)
    elif a.stage == "plan-show":
        stage_plan_show(a.round, window, not a.no_window)
    elif a.stage == "build":
        stage_build(a.round, a.budget)
    elif a.stage == "mock":
        stage_mock(a.round)
    elif a.stage == "policy-mock":
        stage_policy_mock(a.round)
    elif a.stage == "rehearse":
        stage_rehearse(a.round, a.budget)
    elif a.stage == "send":
        stage_send(a.round, a.paid_send, a.budget)
    elif a.stage == "after":
        after(a.round, r1.round_dir(a.round), SHOW, rdir(a.round), open_window=not a.no_window)


if __name__ == "__main__":
    main()
