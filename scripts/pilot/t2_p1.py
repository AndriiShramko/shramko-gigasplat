"""P1 of the paid pilot on «тест 2» (method: vault skill gigasplat/references/pilot.md, P1): request 1 of plan_i (28 views:
the sphere at the photo and the first metres) and the draft fusion after it, with the planted mask test.

Inputs, read only: plan_i of the walk-plan lane (requests.json request 1 = views and context, tree.json = the view
cameras in the planner frame and frame_fix) and his walk (web-import ``web_t2``: frames 000-010, frame 000 = the photo,
cameras.json, depth, confidence, and his 10 atlasGenerate bodies for the prompt, the fields and the seeds 42-51).
Outputs: ``work/pilot/t2_p1`` (not in git). Account: profile ``t2acc3`` bound to the variable named in GIGASPLAT_KEY_ENV (10,000 credits, no
balance API); the key is read into this process only by the paid stages (and ``after`` when it must download), never
printed or written.

Stages (worktree root, venv python, under ``python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 --``):
  build          p1/request.json (targets with depth, context per plan_i, his prompt and fields, seed 52 = the next
                 after his 42-51, no enhancePrompt; local file names, no asset ids, no key), p1/plan.json, p1/quote.json
                 (views x 40, worst case with depth +25 %; the cap of ``send`` is the worst case)
  mock           the body through the mock backend: upload, journal, budget guard, one POST, a journal resume that does
                 not POST
  rehearse       THE PAID COMMAND on the mock transport with a dummy key (profile t2acc3, backend atlas) on a copy of the
                 lane journal p1/journal.jsonl: one POST, the same command again refuses (already sent) and prints the
                 result, a journal resume without POST, a cap that refuses, no flag holds; then ``after`` on the mock views
  send           THE PAID STEP (the lead runs it): only with --paid-send, cap --budget (default the worst-case quote);
                 then ``after``
  after          download if the journal has the operation and the files are missing (free GETs), cameras.json,
                 scripts/qa/request_report.py with his frames 000-010 as earlier and the photo, p1/verdict.json (a failed
                 or unchecked view goes neither to context nor to fusion); a verdict of an older rule stays, the new one
                 is verdict_v2.json with report_v2/, and it is the one that counts from then on
  draft-build    draft/request.json: posedImages2Splats, refine false, <= 32 frames (passing views of request 1 + the
                 photo + his nearest frames); view A gets a vivid red disc (colour only), view B a vivid blue disc with
                 maskAsset 0 over the disc (1 elsewhere); draft/plan.json says which views and where
  draft-mock, draft-rehearse (as mock / rehearse; the rehearsal fuses on a mock that back-projects the posed frames and
                 honours the mask), draft-send (PAID, only --paid-send, cap 500), draft-after (the SPZ, splat count,
                 sizes; renders from A's and B's cameras, the disc crops, the colour test: do red and blue appear)

Every paid stage prints the cost line before and after, refuses if its journal already shows the request sent (and
prints the existing result instead), and holds without --paid-send.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import pathlib
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gigasplat.qa import gen_checks as g  # noqa: E402

PLAN_I = pathlib.Path(os.environ.get("GS_T2_PLAN_I", "C:/dev/gigasplat-wt/walk-plan/work/t2/plan_i"))
WEB_T2 = pathlib.Path(os.environ.get("GS_T2_WEB", "C:/dev/gigasplat-wt/web-import/work/web_t2"))
OUT = ROOT / "work" / "pilot" / "t2_p1"
P1, DRAFT, REH = OUT / "p1", OUT / "draft", OUT / "rehearse"
PROFILE, KEY_ENV = "t2acc3", os.environ.get("GIGASPLAT_KEY_ENV", "")  # name of the variable that holds the key; unset = no paid call
ACCOUNT = 10_000
PRICE_VIEW, DEPTH_WORST = 40.0, 1.25     # walk-plan: credits = new views x 40; returnDepth price unpublished: +25 %
DRAFT_PRICE, DRAFT_CAP, DRAFT_MAX = 500.0, 500.0, 32
CONTEXT_MAX = 11                          # plan_i: the photo + up to 10 frames per request
SEED = 52                                 # his walk used 42..51, one per step; the next one (growth rounds did the same)
REQ_ID, DRAFT_ID = "t2-p1-request1", "t2-p1-draft"
LOCAL = "local:"
MASK_ONES = "_mask_ones.png"              # an all-255 mask: keep every pixel (Atlas: masks on every frame or none)
PY = r"C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe"
DISC_FRAC = 0.06                          # disc radius as a share of the image width (77 px at 1280)
COLOURS = {"red": (255, 0, 0), "blue": (0, 0, 255)}
C0 = 0.28209479177387814

PAID = {"p1": dict(task="atlasGenerate", req_id=REQ_ID, level=1, known=False, stage="send"),
        "draft": dict(task="posedImages2Splats", req_id=DRAFT_ID, level=2, known=True, stage="draft-send")}


# --------------------------------------------------------------------------------------------- small helpers
def _plain(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, pathlib.Path):
        return str(o)
    raise TypeError(type(o))


def jload(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def jdump(p, x):
    p = pathlib.Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, indent=1, default=_plain), encoding="utf-8")


def asset(p):
    return {"assetId": LOCAL + pathlib.Path(p).resolve().as_posix(), "url": None}


def local_assets(body):
    out = {}

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and x.startswith(LOCAL):
            out[x] = pathlib.Path(x[len(LOCAL):])
    walk(body)
    return out


def substitute(body, ids):
    if isinstance(body, dict):
        return {k: substitute(v, ids) for k, v in body.items()}
    if isinstance(body, list):
        return [substitute(v, ids) for v in body]
    return ids.get(body, body) if isinstance(body, str) else body


def asset_ids(body):
    out = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "assetId":
                    out.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(body)
    return out


def hfov(intr):
    return math.degrees(2 * math.atan(intr["width"] / 2 / intr["fx"]))


def cam_pos(camera):
    return np.asarray(camera["extrinsics"]["position"], float)


# --------------------------------------------------------------------------------------------- his walk
def his_manifest():
    return jload(WEB_T2 / "cameras.json")["frames"]


def his_record(n):
    m = his_manifest()[n]
    return dict(id="photo" if n == 0 else f"his-{n:03d}", kind="photo" if n == 0 else "his",
                image=WEB_T2 / m["imageAsset"]["localPath"], depth=WEB_T2 / m["depth"]["depthAsset"]["localPath"],
                confidence=WEB_T2 / m["depth"]["confidenceAsset"]["localPath"], camera=m["camera"])


def walk_fields():
    """His 10 atlasGenerate bodies: the shared prompt and fields (they must agree) and the seeds."""
    rows, seeds = set(), []
    for f in sorted((WEB_T2 / "ops").glob("*.trace.json")):
        d = jload(f)
        if d["taskName"] != "atlasGenerate":
            continue
        r = d["request"]
        seeds.append(r["modelParameters"].get("seed"))
        rows.add(json.dumps({k: r[k] for k in ("webhookUrl", "purgeContentOnOperationCompletion", "base64Outputs",
                                                "prompt", "enhancePrompt", "returnDepth")}
                            | {"mp": {k: v for k, v in r["modelParameters"].items() if k != "seed"}}, sort_keys=True))
    if len(rows) != 1:
        raise SystemExit(f"his atlasGenerate bodies differ in prompt / fields ({len(rows)} variants): stop")
    return json.loads(rows.pop()), sorted(seeds)


# --------------------------------------------------------------------------------------------- request 1
def plan_request(n=1):
    req = [r for r in jload(PLAN_I / "requests.json") if r["request"] == n][0]
    tree = jload(PLAN_I / "tree.json")
    vs = {v["id"]: v for v in tree["views"]}
    return req, [vs[k] for k in req["views"]], tree


def plan_to_rub(c2w_plan, frame_fix):
    """Planner c2w (corrected frame, rub camera columns) -> Atlas rub world: the inverse of walk_plan.rub_to_plan."""
    from gigasplat.plan.walk_plan import rub_to_plan

    Minv = np.linalg.inv(rub_to_plan(frame_fix))
    c2w = np.asarray(c2w_plan, float)
    U, _, Vt = np.linalg.svd(Minv @ c2w[:3, :3])
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = U @ Vt, Minv @ c2w[:3, 3]
    return out


def api_camera(c2w_rub, intr):
    from gigasplat.api import convert

    f = convert.c2w_to_frame(c2w_rub)
    return {"extrinsics": {"position": [float(x) for x in f.position], "quaternion": [float(x) for x in f.quaternion],
                           "coordinateSystem": "rub"}, "intrinsics": dict(intr)}


def build_body(n=1, seed=SEED):
    req, views, tree = plan_request(n)
    his_ff = jload(WEB_T2 / "tree_his.json")["frame_fix"]
    if not np.allclose(tree["frame_fix"], his_ff):
        raise SystemExit("plan_i frame_fix differs from web_t2 tree_his.json: stop")
    man = his_manifest()
    intr = dict(man[1]["camera"]["intrinsics"])
    off = [v["id"] for v in views if abs(v["fov_h_deg"] - hfov(intr)) > 0.05]
    if off:
        raise SystemExit(f"views with another field of view than his frames: {off}")
    ctx = []
    for cid in req["context"]:
        rec = his_record(0 if cid == "photo" else int(cid.split("-")[1]))
        ctx.append({"imageAsset": asset(rec["image"]), "maskAsset": None, "camera": rec["camera"],
                    "depth": {"confidenceAsset": asset(rec["confidence"]), "depthAsset": asset(rec["depth"])}})
    targets, tplan = [], []
    for i, v in enumerate(views):
        c2w = plan_to_rub(v["c2w"], tree["frame_fix"])
        targets.append(api_camera(c2w, intr))
        tplan.append(dict(name=f"{i + 1:02d}_{v['id']}", view=v["id"], order=v.get("order"),
                          position_rub=c2w[:3, 3].round(6).tolist(), yaw_deg=v.get("yaw_deg"),
                          pitch_deg=v.get("pitch_deg"), known=v.get("known"), depth_median_m=v.get("depth_median_m")))
    f, seeds = walk_fields()
    if f["enhancePrompt"] or not f["returnDepth"]:
        raise SystemExit("his walk had enhancePrompt on or depth off: stop")
    body = {"webhookUrl": f["webhookUrl"], "purgeContentOnOperationCompletion": f["purgeContentOnOperationCompletion"],
            "base64Outputs": f["base64Outputs"], "contextFrames": ctx, "targetCameras": targets, "prompt": f["prompt"],
            "enhancePrompt": False, "returnDepth": True, "modelParameters": dict(f["mp"], seed=seed)}
    return body, tplan, list(req["context"]), seeds


def p1_quote(n_views):
    normal = n_views * PRICE_VIEW
    worst = normal * DEPTH_WORST
    return dict(views=n_views, credits_per_view=PRICE_VIEW, normal=normal, worst=worst, estimate=worst, cap=worst,
                known=False, rule="views x 40 (walk-plan: new views x 40); returnDepth price unpublished, worst case "
                                  "+25 %; the journal books the worst case, the send cap is the worst case")


def check_p1_body(body, n_targets):
    """Problems of the request-1 body (empty = fine)."""
    bad = []
    if len(body["targetCameras"]) != n_targets:
        bad.append(f"targets {len(body['targetCameras'])} != {n_targets}")
    ctx = body["contextFrames"]
    if not 1 <= len(ctx) <= CONTEXT_MAX:
        bad.append(f"context {len(ctx)} not in 1..{CONTEXT_MAX}")
    for i, c in enumerate(ctx):
        if not (c.get("depth") or {}).get("depthAsset") or not c["depth"].get("confidenceAsset"):
            bad.append(f"context {i} without depth or confidence")
        if c.get("maskAsset"):
            bad.append(f"context {i} has a mask")
    if body.get("enhancePrompt") is not False or body.get("returnDepth") is not True:
        bad.append("enhancePrompt must be false and returnDepth true")
    if not body.get("prompt"):
        bad.append("no prompt")
    ids = asset_ids(body)
    if any(not str(a).startswith(LOCAL) for a in ids):
        bad.append("asset ids other than local file names")
    for t in body["targetCameras"]:
        if t["extrinsics"]["coordinateSystem"] != "rub" or t["intrinsics"]["width"] != 1280:
            bad.append("target camera not rub 1280 x 720")
            break
    return bad


def stage_build(d=P1):
    body, tplan, ctx_ids, seeds = build_body()
    bad = check_p1_body(body, len(tplan))
    if bad:
        raise SystemExit(f"request 1 body: {bad}")
    q = p1_quote(len(tplan))
    d.mkdir(parents=True, exist_ok=True)
    jdump(d / "request.json", body)
    jdump(d / "quote.json", q)
    jdump(d / "plan.json", dict(request=1, request_id=REQ_ID, task="atlasGenerate", views=tplan, context=ctx_ids,
                                seed=SEED, his_seeds=seeds, quote=q, profile=PROFILE, key_env=KEY_ENV,
                                journal=str(d / "journal.jsonl"), plan_i=str(PLAN_I), web_t2=str(WEB_T2)))
    print(f"request 1: {len(tplan)} targets with depth + {len(ctx_ids)} context {ctx_ids}; his prompt and fields, "
          f"seed {SEED} (his {seeds[0]}-{seeds[-1]}), enhancePrompt false; quote {q['normal']:g} credits normal, "
          f"{q['worst']:g} worst (+25 % for depth) = the send cap -> {d / 'request.json'}")


# --------------------------------------------------------------------------------------------- journal and paid path
def journal_lines(jp):
    jp = pathlib.Path(jp)
    if not jp.exists():
        return []
    return [json.loads(x) for x in jp.read_text(encoding="utf-8").splitlines() if x.strip()]


def spent(jp, backend="atlas", profile=PROFILE):
    from gigasplat.jobs.budget import spent_by

    last = {}
    for line in journal_lines(jp):
        last[line["idem_key"]] = line
    return spent_by(last.values(), backend, profile)


def sent_line(jp, req_id):
    """The journal's last line of ``req_id`` when it shows the request sent (or maybe sent), else None."""
    lines = [x for x in journal_lines(jp) if x.get("request_id") == req_id]
    if not lines:
        return None
    last = lines[-1]
    if last.get("op_id") or last["state"] in ("submitting", "submitted", "succeeded", "needs_check"):
        return last
    return None


def lane_spent(base=OUT):
    return sum(spent(base / k / "journal.jsonl") for k in ("p1", "draft"))


def account_key():
    """The key from the environment or HKCU\\Environment into this process only; never printed."""
    from gigasplat.jobs.profiles import ProfileError, SecretKey, get_profile

    if not KEY_ENV:
        raise SystemExit("set GIGASPLAT_KEY_ENV to the name of the variable that holds the World Labs key")
    try:
        prof = get_profile(PROFILE)
        if prof.key_env != KEY_ENV:
            raise SystemExit(f"profile {PROFILE} must read {KEY_ENV}")
    except ProfileError:
        pass  # no profiles.toml entry: the profile is this name bound to KEY_ENV here
    value = os.environ.get(KEY_ENV)
    if not value:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            value, _ = winreg.QueryValueEx(k, KEY_ENV)
    if not value:
        raise SystemExit(f"{KEY_ENV} is not set")
    return SecretKey(value)


def real_client(d):
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient

    return AtlasClient(account_key(), profile=PROFILE, backend="atlas", asset_cache=AssetCache(d / "assets.jsonl"))


def run_paid(client, d, kind, budget, backend="atlas", profile=PROFILE, retry_failed=False):
    """Upload (free), one task through the journal d/journal.jsonl and the budget guard, wait. -> TaskResult."""
    from gigasplat.api.assets import LocalAsset
    from gigasplat.jobs import journal as J
    from gigasplat.jobs.budget import BudgetGuard

    spec = PAID[kind]
    est = float(jload(d / "plan.json")["quote"]["estimate"])
    if est > budget:
        raise SystemExit(f"cap {budget:g} < estimate {est:g}: refused before any upload or POST")
    body = jload(d / "request.json")
    ids = {k: client.upload(LocalAsset.from_path(p)) for k, p in local_assets(body).items()}
    body = substitute(body, ids)
    req = J.TaskRequest(project="gigasplat-pilot", scene="t2", level=spec["level"], request_id=spec["req_id"],
                        task=spec["task"], body=body, credits_est=est, price_known=spec["known"], profile=profile,
                        backend=backend, asset_hashes={a: client.asset_hashes[a] for a in ids.values()},
                        step=f"t2/p1/{spec['req_id']}")
    guard = BudgetGuard.for_backend(backend, budget, profile=profile)
    res = client.run_task(J.Journal(d / "journal.jsonl"), req, guard, retry_failed=retry_failed)
    print(f"journal: state {res.line['state']}, op {res.line.get('op_id')}, estimate {est:g}")
    if not res.succeeded:
        raise SystemExit(f"not succeeded: {res.line.get('state')} {res.line.get('error_code')}")
    return res


def charge_fields(opj):
    found = {}

    def hunt(x, path=""):
        if isinstance(x, dict):
            for k, v in x.items():
                if any(w in k.lower() for w in ("credit", "cost", "charge", "price", "usage", "billing")):
                    found[path + k] = v
                hunt(v, path + k + ".")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                hunt(v, f"{path}{i}.")
    hunt(opj)
    return found


def strip_b64(x):
    if isinstance(x, dict):
        return {k: ("<base64 omitted>" if k == "base64" and v else strip_b64(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [strip_b64(v) for v in x]
    return x


def fetch(client, d, kind):
    """The journal's operation (free GETs: settle a submitted one, then read it) -> TaskResult."""
    from gigasplat.api.client import TaskResult
    from gigasplat.jobs import journal as J

    client.settle_submitted(J.Journal(d / "journal.jsonl"))
    line = sent_line(d / "journal.jsonl", PAID[kind]["req_id"])
    if line is None or line["state"] != "succeeded":
        raise SystemExit(f"no succeeded operation in {d / 'journal.jsonl'}: {line and line['state']}")
    return TaskResult(line, client.get_operation(line["op_id"]))


def save_operation(res, real):
    opj = strip_b64(res.operation.model_dump(mode="json")) if res.operation is not None else {}
    found = charge_fields(opj)
    jdump(real / "operation.json", opj)
    return found


def download(kind, client, res, d):
    real = d / "real"
    real.mkdir(parents=True, exist_ok=True)
    found = save_operation(res, real)
    resp = res.response()
    if kind == "draft":
        path = client.download(resp.draftSplat, real / "draft.spz")
        jdump(real / "frames.json", dict(op_id=res.line.get("op_id"), spz=path.name, charge_fields=found))
        print(f"downloaded the draft splat {path} ({path.stat().st_size:,} bytes)")
        return found
    if kind == "full":
        files = [client.download(a, real / f"refined_{n}.spz").name for n, a in resp.refinedSplats.items()]
        jdump(real / "frames.json", dict(op_id=res.line.get("op_id"), spz=files, charge_fields=found))
        print(f"downloaded the refined splats {files}")
        return found
    plan = jload(d / "plan.json")
    frames = []
    for t, fr in zip(plan["views"], resp.frames or []):
        rec = dict(name=t["name"], view=t["view"], camera=fr.camera.model_dump(mode="json"))
        rec["image"] = client.download(fr.imageAsset, real / f"{t['name']}.jpg").name
        if fr.depth is not None:
            rec["depth"] = client.download(fr.depth.depthAsset, real / f"{t['name']}-depth.exr").name
            if getattr(fr.depth, "confidenceAsset", None) is not None:
                rec["confidence"] = client.download(fr.depth.confidenceAsset, real / f"{t['name']}-confidence.png").name
        frames.append(rec)
    jdump(real / "frames.json", dict(op_id=res.line.get("op_id"), frames=frames, charge_fields=found,
                                     planned=len(plan["views"])))
    print(f"downloaded {len(frames)} of {len(plan['views'])} views to {real}")
    return found


def command(kind, cap):
    st = PAID[kind]["stage"]
    if PAID[kind].get("line"):
        return f"{PY} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {PY} -X utf8 {PAID[kind]['line']}"
    return (f"{PY} -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- {PY} -X utf8 scripts/pilot/t2_p1.py {st} "
            f"--paid-send --budget {cap:g}")


# --- the verdicts of a bought folder (P5-R). Since P0e a view has a fourth state, "unchecked": no full pair with any frame,
# so nothing speaks for it. It goes neither into a context nor into the fusion, and it is not a failure: counted apart.
CHECK_RULE = "P0e"
ACCEPTED = ("pass", "warn")


def verdict_file(d):
    """The verdicts that count: verdict_v2.json (a request bought before P0e, checked again under its rule) when it is
    there, else verdict.json. Contexts, fusions and hashes read this one."""
    v2 = pathlib.Path(d) / "verdict_v2.json"
    return v2 if v2.exists() else pathlib.Path(d) / "verdict.json"


def report_dir(d):
    return pathlib.Path(d) / ("report_v2" if verdict_file(d).name == "verdict_v2.json" else "report")


def after_files(d):
    """-> (verdict file, report folder) that ``after`` writes: published verdicts of an older rule are never written over,
    the new ones go next to them."""
    d = pathlib.Path(d)
    v1 = d / "verdict.json"
    if v1.exists() and jload(v1).get("check_rule") != CHECK_RULE:
        return d / "verdict_v2.json", d / "report_v2"
    return v1, d / "report"


def view_lists(views):
    """The names of the failed and of the unchecked views ("missing" = not returned counts as failed)."""
    return dict(failed=[x["name"] for x in views if x["verdict"] not in (*ACCEPTED, "unchecked")],
                unchecked=[x["name"] for x in views if x["verdict"] == "unchecked"])


def unchecked_line(v):
    u = v.get("unchecked")
    if u is None:
        return "unchecked: this verdict was made before the state existed (run after to check it again)"
    return f"unchecked: {len(u)} (no full pair to compare with; not a failure, in no context and in no fusion) {u}"


def show_existing(kind, d):
    if kind == "p1" and verdict_file(d).exists():
        v = jload(verdict_file(d))
        print(f"existing result: {len(v['passing'])} of {len(v['views'])} views pass, failed {v['failed']}; "
              f"{v['report']}")
        print("  " + unchecked_line(v))
    elif kind == "draft" and (d / "report.json").exists():
        r = jload(d / "report.json")
        print(f"existing result: {r['splats']:,} splats, {r['bytes']:,} bytes; red appears {r['red']['appears']}, "
              f"blue appears {r['blue']['appears']}: {r['reading']}")
    elif (d / "real" / "frames.json").exists():
        print(f"existing result: downloads in {d / 'real'}; run {'after' if kind == 'p1' else 'draft-after'}")
    else:
        print(f"existing result: nothing downloaded yet; {'after' if kind == 'p1' else 'draft-after'} downloads it "
              "with free GETs")


def paid_stage(kind, d, paid, budget, make_client, retry_failed=False):
    """THE PAID PATH of ``send`` / ``draft-send``. -> "already-sent" | "held" | "sent"."""
    spec = PAID[kind]
    q = jload(d / "plan.json")["quote"]
    jp = d / "journal.jsonl"
    s0 = spent(jp)
    print(f"cost before: {spec['task']} {spec['req_id']}: estimate {q['normal']:g} credits (worst {q['worst']:g}), "
          f"cap {budget:g}; this journal has spent {s0:g}; the journals p1 and draft beside it {lane_spent(d.parent):g} (not the whole account: t2_pn.py counts that) of the "
          f"account's {ACCOUNT:,} (no balance API)")
    line = sent_line(jp, spec["req_id"])
    if line is not None:
        print(f"refused: {jp} already shows {spec['req_id']} sent (state {line['state']}, op {line.get('op_id')}, "
              f"{line.get('ts')}); not sending again")
        show_existing(kind, d)
        return "already-sent"
    if not paid:
        print("held: this is the paid step; only the lead runs it, with --paid-send:")
        print("  " + command(kind, budget))
        return "held"
    if q["estimate"] > budget:
        raise SystemExit(f"cap {budget:g} < estimate {q['estimate']:g}: refused before any upload or POST")
    if retry_failed:
        fails = [x for x in journal_lines(jp) if x.get("request_id") == spec["req_id"] and x["state"] == "failed"]
        if not fails or any(x.get("op_id") for x in fails):
            raise SystemExit("--retry-failed only after a failure that created no operation (e.g. 422 on the body)")
    with make_client(d) as client:
        res = run_paid(client, d, kind, budget, retry_failed=retry_failed)
        found = download(kind, client, res, d)
    s1 = spent(jp)
    print(f"cost after: this journal has spent {s1:g} (+{s1 - s0:g} by the estimate); charge fields in the "
          f"operation: {found or 'none reported'}; the journals p1 and draft beside it {lane_spent(d.parent):g} (not the whole account: t2_pn.py counts that) of {ACCOUNT:,}")
    return "sent"


# --------------------------------------------------------------------------------------------- after request 1
def write_cameras(real):
    """real/cameras.json in web-import format for gen_checks; a missing confidence map (the mock returns none) gets
    an all-ones placeholder, listed in the verdict."""
    meta = jload(real / "frames.json")
    out, placeholder = [], []
    for r in meta["frames"]:
        if not r.get("depth"):
            continue
        if not r.get("confidence"):
            w, h = Image.open(real / r["image"]).size
            name = f"{r['name']}-confidence-ones.png"
            Image.new("L", (w, h), 255).save(real / name)
            r["confidence"] = name
            placeholder.append(r["name"])
        out.append({"imageAsset": {"localPath": r["image"]}, "camera": r["camera"],
                    "depth": {"depthAsset": {"localPath": r["depth"]}, "confidenceAsset": {"localPath": r["confidence"]}}})
    jdump(real / "frames.json", meta)
    jdump(real / "cameras.json", {"frames": out})
    return [r["name"] for r in meta["frames"] if not r.get("depth")], placeholder


def stage_after(d=P1, make_client=None):
    real = d / "real"
    plan = jload(d / "plan.json")
    if not (real / "frames.json").exists():
        with (make_client or real_client)(d) as client:
            download("p1", client, fetch(client, d, "p1"), d)
    no_depth, placeholder = write_cameras(real)
    sys.path.insert(0, str(ROOT / "scripts" / "qa"))
    import request_report as rr

    vfile, report = after_files(d)
    rr.main([str(real), "--earlier", f"{WEB_T2}@0-10", "--photo", f"{WEB_T2}@0", "--out", str(report)])
    rep = jload(report / "verdict.json")
    by = {r["frame"].split("/")[-1]: r for r in rep["frames"]}
    views = []
    for t in plan["views"]:
        r = by.get(t["name"])
        ok = r is not None and r["use_for_context"] and r["use_for_fusion"]
        views.append(dict(name=t["name"], view=t["view"], verdict=r["verdict"] if r else "missing",
                          use_for_context=bool(ok), use_for_fusion=bool(ok), checked_pairs=r["checked_pairs"] if r else 0,
                          reasons=r["reasons"] if r else ["not returned or without depth"]))
    v = dict(request=REQ_ID, check_rule=CHECK_RULE, report=str(report / "report.html"), summary=rep["summary"], views=views,
             passing=[x["name"] for x in views if x["use_for_fusion"]], **view_lists(views), no_depth=no_depth,
             confidence_placeholder=placeholder, earlier=f"{WEB_T2}@0-10", photo=f"{WEB_T2}@0",
             rule="request_report: a failed or unchecked view goes neither to context nor to fusion")
    jdump(vfile, v)
    print(f"after: {len(v['passing'])} of {len(views)} views pass or warn, failed {v['failed']}; "
          f"{rep['summary']['verdict_counts']}; confidence placeholders {len(placeholder)}; {v['report']}")
    print(f"  {unchecked_line(v)}\n  -> {vfile}")
    return v


# --------------------------------------------------------------------------------------------- draft fusion
def draft_candidates(p1d):
    verdict = jload(verdict_file(p1d))
    meta = jload(p1d / "real" / "frames.json")
    ok = set(verdict["passing"])
    real = p1d / "real"
    views = [dict(id=r["name"], kind="view", image=real / r["image"], depth=real / r["depth"],
                  confidence=real / r["confidence"] if r.get("confidence") else None, camera=r["camera"])
             for r in meta["frames"] if r["name"] in ok and r.get("depth")]
    return views, his_record(0), [his_record(k) for k in range(1, len(his_manifest()))]


def select_frames(views, photo, his, max_frames=DRAFT_MAX):
    """Passing views of request 1 (plan order), the photo, then his frames nearest to the views, up to max_frames."""
    out = list(views)[:max_frames - 1] + [photo]
    seen = {pathlib.Path(r["image"]).resolve() for r in out}
    c = np.mean([cam_pos(r["camera"]) for r in views], 0) if views else cam_pos(photo["camera"])
    rest = sorted((r for r in his if pathlib.Path(r["image"]).resolve() not in seen),
                  key=lambda r: (float(np.linalg.norm(cam_pos(r["camera"]) - c)), r["id"]))
    return out + rest[:max(0, max_frames - len(out))]


def colour_mask(rgb01, colour):
    r, gch, b = rgb01[..., 0], rgb01[..., 1], rgb01[..., 2]
    if colour == "red":
        return (r >= 0.5) & (r - np.maximum(gch, b) >= 0.35)
    return (b >= 0.5) & (b - np.maximum(r, gch) >= 0.35)


def disc(shape, cx, cy, r):
    ys, xs = np.mgrid[:shape[0], :shape[1]]
    return (xs + 0.5 - cx) ** 2 + (ys + 0.5 - cy) ** 2 <= r * r


def colour_share(rgb01, cx, cy, r, colour, drawn=None):
    """Share of the drawn pixels inside the disc that show the planted colour (drawn: finite render, default all)."""
    m = disc(rgb01.shape[:2], cx, cy, r)
    if drawn is not None:
        m &= drawn
    n = int(m.sum())
    return (float(colour_mask(rgb01[m], colour).mean()) if n else float("nan")), n


def appears(share, baseline):
    return bool(np.isfinite(share) and share >= max(0.15, baseline + 0.10))


def seen_share(X, o):
    u, v, z = g._project(X, o)
    h, w = o.depth.shape
    iu, iv = np.rint(u).astype(int), np.rint(v).astype(int)
    inside = (z > 0) & (iu >= 0) & (iu < w) & (iv >= 0) & (iv < h)
    ok = np.zeros(len(X), bool)
    j = np.nonzero(inside)[0]
    dz = o.depth[iv[j], iu[j]]
    ok[j] = o.valid[iv[j], iu[j]] & (np.abs(dz - z[j]) <= 0.1 * z[j])
    return float(ok.mean())


def choose_discs(F_views, F_all, frac=DISC_FRAC):
    """Disc spots: fully valid depth, not the far layer, no red / blue there already; support = other draft frames
    that see >= 50 % of the disc's surface. A = the best supported spot, B = another view's spot >= 2 disc radii away
    in 3D with the support closest to A's."""
    cands = []
    for F in F_views:
        h, w = F.depth.shape
        r = max(4, int(round(frac * w)))
        others = [o for o in F_all if o.name != F.name]
        for cy in range(r + 2, h - r - 2, r):
            for cx in range(r + 2, w - r - 2, r):
                m = disc((h, w), cx, cy, r)
                if F.valid[m].mean() < 0.9:
                    continue
                zmed = float(np.median(F.depth[m & F.valid]))
                if zmed > 2 * F.med_depth:
                    continue
                base = {c: float(colour_mask(F.rgb[m], c).mean()) for c in COLOURS}
                if max(base.values()) > 0.02:
                    continue
                ys, xs = np.nonzero(m & F.valid)
                dz = F.depth[ys, xs]
                k = F.k
                loc = np.stack(((xs + 0.5 - k["cx"]) / k["fx"] * dz, -(ys + 0.5 - k["cy"]) / k["fy"] * dz, -dz), 1)
                X = loc @ F.R.T + F.p
                sup = [o.name for o in others if seen_share(X, o) >= 0.5]
                cands.append(dict(frame=F.name, cx=cx + 0.0, cy=cy + 0.0, r=r, s=F.px_scale, zmed=zmed,
                                  r_world=r * zmed / k["fx"], X=X.mean(0), support=len(sup), seen_by=sup,
                                  baseline=base, off_centre=math.hypot(cx - w / 2, cy - h / 2)))
    if not cands:
        raise SystemExit("no disc spot in the passing views")
    A = max(cands, key=lambda c: (c["support"], -c["off_centre"]))
    rest = [c for c in cands if c["frame"] != A["frame"]
            and np.linalg.norm(c["X"] - A["X"]) > 2 * (c["r_world"] + A["r_world"])]
    if not rest:
        raise SystemExit("no second disc spot in another view")
    B = max(rest, key=lambda c: (min(c["support"], A["support"]), -abs(c["support"] - A["support"]),
                                 -c["off_centre"]))
    return A, B, len(cands)


def plant(src, out, cx, cy, r, colour, mask_out=None):
    im = Image.open(src).convert("RGB")
    ImageDraw.Draw(im).ellipse([cx - r, cy - r, cx + r, cy + r], fill=COLOURS[colour])
    im.save(out, quality=95, subsampling=0)
    if mask_out is not None:
        m = Image.new("L", im.size, 255)
        ImageDraw.Draw(m).ellipse([cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2], fill=0)
        m.save(mask_out)


def check_draft_body(body, mask_frames=1):
    bad = []
    fr = body.get("posedFrames", [])
    if not 2 <= len(fr) <= DRAFT_MAX:
        bad.append(f"{len(fr)} frames not in 2..{DRAFT_MAX}")
    if body.get("refine") is not False:
        bad.append("refine must be false (draft)")
    with_mask = [i for i, f in enumerate(fr) if f.get("maskAsset")]
    if with_mask and len(with_mask) != len(fr):
        # Atlas 422 (22.12.2026): "maskAsset must be present on every posedFrame or on none"
        bad.append(f"mask on {len(with_mask)} of {len(fr)} frames: Atlas wants a mask on every frame or on none")
    masks = [i for i in with_mask if not fr[i]["maskAsset"]["assetId"].endswith(MASK_ONES)]
    if len(masks) != mask_frames:
        bad.append(f"cutting masks on {len(masks)} frames, want {mask_frames}")
    for i in masks:
        if "planted_blue" not in fr[i]["imageAsset"]["assetId"]:
            bad.append(f"mask on frame {i}, which is not the planted blue view")
    for i, f in enumerate(fr):
        if not (f.get("depth") or {}).get("depthAsset"):
            bad.append(f"frame {i} without depth")
    if any(not str(a).startswith(LOCAL) for a in asset_ids(body)):
        bad.append("asset ids other than local file names")
    return bad


def stage_draft_build(p1d=P1, d=DRAFT):
    views, photo, his = draft_candidates(p1d)
    frames = select_frames(views, photo, his)
    d.mkdir(parents=True, exist_ok=True)
    (d / "frames").mkdir(exist_ok=True)
    man = []
    for r in frames:
        conf = r["confidence"]
        if conf is None:
            w, h = Image.open(r["image"]).size
            conf = d / "frames" / f"{pathlib.Path(r['image']).stem}-confidence-ones.png"
            Image.new("L", (w, h), 255).save(conf)
            r["confidence"] = conf
        man.append({"imageAsset": {"localPath": pathlib.Path(r["image"]).resolve().as_posix()}, "camera": r["camera"],
                    "depth": {"depthAsset": {"localPath": pathlib.Path(r["depth"]).resolve().as_posix()},
                              "confidenceAsset": {"localPath": pathlib.Path(conf).resolve().as_posix()}}})
    jdump(d / "cameras.json", {"frames": man})
    F_all = g.load_frames(str(d), 320)
    stem = {pathlib.Path(r["image"]).stem: r for r in frames}
    F_views = [F for F in F_all if stem[F.name.split("/")[-1]]["kind"] == "view"]
    A, B, n_cands = choose_discs(F_views, F_all)
    planted = {}
    for colour, c in (("red", A), ("blue", B)):
        rec = stem[c["frame"].split("/")[-1]]
        cx, cy, r = c["cx"] * c["s"], c["cy"] * c["s"], c["r"] * c["s"]  # disc() centres are pixel-edge coordinates
        img = d / "frames" / f"{rec['id']}_planted_{colour}.jpg"
        mask = d / "frames" / f"{rec['id']}_mask.png" if colour == "blue" else None
        plant(rec["image"], img, cx, cy, r, colour, mask)
        rec["planted"] = colour
        planted[colour] = dict(view=rec["id"], image=str(img), original=str(rec["image"]), mask=str(mask) if mask else None,
                               masked=colour == "blue", centre_px=[cx, cy], radius_px=r, camera=rec["camera"],
                               depth_median=c["zmed"], radius_world=c["r_world"], centre_world=c["X"].tolist(),
                               support=c["support"], seen_by=[s.split("/")[-1] for s in c["seen_by"]],
                               baseline_red_blue=c["baseline"])
    body_frames = []
    for r in frames:
        col = r.get("planted")
        e = {"imageAsset": asset(planted[col]["image"] if col else r["image"]), "camera": r["camera"],
             "depth": {"depthAsset": asset(r["depth"]), "confidenceAsset": asset(r["confidence"])}}
        if col == "blue":
            e["maskAsset"] = asset(planted["blue"]["mask"])
        else:  # Atlas wants a mask on every frame or on none: the rest keep everything (all 255)
            ones = d / "frames" / f"{pathlib.Path(r['image']).stem}{MASK_ONES}"
            Image.new("L", Image.open(r["image"]).size, 255).save(ones)
            e["maskAsset"] = asset(ones)
        body_frames.append(e)
    body = {"posedFrames": body_frames, "refine": False}
    bad = check_draft_body(body)
    if bad:
        raise SystemExit(f"draft body: {bad}")
    q = dict(normal=DRAFT_PRICE, worst=DRAFT_PRICE, estimate=DRAFT_PRICE, cap=DRAFT_CAP, known=True,
             rule="posedImages2Splats draft: 500 per run (published), 2..512 frames; this draft <= 32 frames")
    jdump(d / "request.json", body)
    jdump(d / "quote.json", q)
    jdump(d / "plan.json", dict(request_id=DRAFT_ID, task="posedImages2Splats", refine=False, quote=q,
                                frames=[dict(id=r["id"], kind=r["kind"], planted=r.get("planted")) for r in frames],
                                counts={k: sum(r["kind"] == k for r in frames) for k in ("view", "photo", "his")},
                                planted=planted, disc_spots=n_cands, p1=str(p1d), journal=str(d / "journal.jsonl")))
    print(f"draft: {len(frames)} frames ({sum(r['kind'] == 'view' for r in frames)} views + photo + "
          f"{sum(r['kind'] == 'his' for r in frames)} of his), refine false; red disc in {planted['red']['view']} at "
          f"({A['cx'] * A['s']:.0f}, {A['cy'] * A['s']:.0f}) r {planted['red']['radius_px']:.0f} px, support "
          f"{A['support']}; blue disc + mask in {planted['blue']['view']} at "
          f"({B['cx'] * B['s']:.0f}, {B['cy'] * B['s']:.0f}), support {B['support']}; quote {DRAFT_PRICE:g}, cap "
          f"{DRAFT_CAP:g} -> {d / 'request.json'}")
    return planted


def render_crop(s, camera, centre, r, k=4):
    """The draft splat from the planted view's camera, in a window of +-2 disc radii (numpy oracle, nearest disc)."""
    from gigasplat.api import convert
    from gigasplat.geometry.camera import Camera
    from gigasplat.geometry.render import render_scaled

    cam = convert.pinhole_to_camera(camera)
    x0, y0 = max(0, int(centre[0] - 2 * r)), max(0, int(centre[1] - 2 * r))
    x1, y1 = min(cam.width, int(centre[0] + 2 * r) + 1), min(cam.height, int(centre[1] + 2 * r) + 1)
    sub = Camera(cam.id, cam.level, cam.c2w, cam.fx, cam.fy, cam.cx - x0, cam.cy - y0, x1 - x0, y1 - y0)
    rgb, depth = render_scaled(s, sub, k)
    return np.asarray(rgb, float)[:y1 - y0, :x1 - x0], np.isfinite(depth)[:y1 - y0, :x1 - x0], (x0, y0, x1, y1)


def stage_draft_after(d=DRAFT, make_client=None):
    from gigasplat.geometry.spz import read_spz

    real = d / "real"
    spz_path = real / "draft.spz"
    if not spz_path.exists():
        with (make_client or real_client)(d) as client:
            download("draft", client, fetch(client, d, "draft"), d)
    s = read_spz(spz_path)
    plan = jload(d / "plan.json")
    res = {}
    (d / "show").mkdir(parents=True, exist_ok=True)
    for colour in ("red", "blue"):
        p = plan["planted"][colour]
        cx, cy = p["centre_px"]
        r = p["radius_px"]
        rgb, drawn, (x0, y0, x1, y1) = render_crop(s, p["camera"], (cx, cy), r)
        share, n = colour_share(rgb, cx - x0, cy - y0, r, colour, drawn)
        orig = np.asarray(Image.open(p["original"]).convert("RGB"), float)[y0:y1, x0:x1] / 255
        planted = np.asarray(Image.open(p["image"]).convert("RGB"), float)[y0:y1, x0:x1] / 255
        base, _ = colour_share(orig, cx - x0, cy - y0, r, colour)
        pl, _ = colour_share(planted, cx - x0, cy - y0, r, colour)
        cover = n / max(1, int(disc(rgb.shape[:2], cx - x0, cy - y0, r).sum()))
        res[colour] = dict(view=p["view"], masked=p["masked"], share=round(share, 4), baseline=round(base, 4),
                           planted_share=round(pl, 4), drawn_share=round(cover, 3), support=p["support"],
                           appears=appears(share, base) if cover >= 0.3 else None)
        sheet = Image.new("RGB", (3 * (x1 - x0) + 40, (y1 - y0) + 40), (255, 255, 255))
        for i, a in enumerate((orig, planted, rgb)):
            sheet.paste(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)), (10 + i * (x1 - x0 + 10), 30))
        ImageDraw.Draw(sheet).text((10, 8), f"{colour} {'masked' if p['masked'] else 'unmasked'} in {p['view']}: "
                                   f"original | planted | draft render; share {share:.2f} (baseline {base:.2f})",
                                   fill=(0, 0, 0))
        sheet.save(d / "show" / f"disc_{colour}.png")
    red, blue = res["red"]["appears"], res["blue"]["appears"]
    if red is None or blue is None:
        reading = "inconclusive: the draft draws too little of a disc area (see drawn_share)"
    elif red and not blue:
        reading = ("mask works: the masked blue disc is gone, the unmasked red one stays (the fusion does not clean "
                   "a colour only one view shows by itself)")
    elif red and blue:
        reading = "mask ignored: both discs are in the draft"
    elif not red and not blue:
        reading = "the fusion cleaned both discs by itself: the mask test is inconclusive (red gone without a mask)"
    else:
        reading = "unexpected: blue without red; check show/disc_*.png"
    rep = dict(spz=str(spz_path), bytes=spz_path.stat().st_size, splats=int(len(s.pos)), red=res["red"],
               blue=res["blue"], reading=reading, frames=len(plan["frames"]),
               render="numpy oracle (nearest disc, no alpha blend) at 1/4 in a +-2 radius window; SPZ read as the "
                      "rub world of the posed frames",
               rule="appears: planted-colour share of the drawn disc pixels >= max(0.15, baseline + 0.10)")
    jdump(d / "report.json", rep)
    print(f"draft-after: {rep['splats']:,} splats, {rep['bytes']:,} bytes; red (unmasked) share {res['red']['share']} "
          f"appears {red}; blue (masked) share {res['blue']['share']} appears {blue}: {reading}")
    return rep


# --------------------------------------------------------------------------------------------- mocks
def lift_splats(rgb, depth, keep, cam, stride=4):
    from gigasplat.geometry.splats import Splats

    h, w = depth.shape
    if rgb.shape[:2] != (h, w):
        rgb = np.asarray(Image.fromarray(rgb).resize((w, h)))
    v, u = np.mgrid[stride // 2:h:stride, stride // 2:w:stride]
    v, u = v.ravel(), u.ravel()
    z = depth[v, u].astype(np.float64)
    ok = np.isfinite(z) & (z > 0) & keep[v, u]
    v, u, z = v[ok], u[ok], z[ok]
    loc = np.stack([(u + 0.5 - cam.cx) / cam.fx * z, -(v + 0.5 - cam.cy) / cam.fy * z, -z], 1)
    P = loc @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]
    n = len(P)
    return Splats(pos=P, log_scale=np.log(np.repeat((0.6 * z * stride / cam.fx)[:, None], 3, 1)),
                  quat=np.tile([1.0, 0, 0, 0], (n, 1)), logit_opacity=np.full(n, 3.0),
                  f_dc=(rgb[v, u].astype(np.float64) / 255.0 - 0.5) / C0, f_rest=np.zeros((n, 0)))


def join_splats(parts):
    from gigasplat.geometry.splats import Splats

    return Splats(*(np.concatenate([getattr(p, k) for p in parts]) for k in
                    ("pos", "log_scale", "quat", "logit_opacity", "f_dc", "f_rest")))


def t2_splats(stride=8):
    """His 11 frames' confident depth as small splats in the rub world: the mock answers with his own world."""
    from gigasplat.api import convert
    from gigasplat.geometry.exr import read_depth

    parts = []
    for m in his_manifest():
        rgb = np.asarray(Image.open(WEB_T2 / m["imageAsset"]["localPath"]).convert("RGB"))
        depth = read_depth(WEB_T2 / m["depth"]["depthAsset"]["localPath"]).astype(np.float32)
        conf = g._scalar_image(WEB_T2 / m["depth"]["confidenceAsset"]["localPath"])
        parts.append(lift_splats(rgb, depth, conf >= g.PIX["conf_min"], convert.pinhole_to_camera(m["camera"]), stride))
    return join_splats(parts)


def fusing_mock(**kw):
    """MockAtlas whose posedImages2Splats back-projects the posed frames (stride 4) and drops mask-0 pixels."""
    from gigasplat.api import convert
    from gigasplat.api.mock import MockAtlas
    from gigasplat.geometry import spz
    from gigasplat.geometry.exr import read_depth

    class FusingMock(MockAtlas):
        honour_mask = True

        def _bytes(self, node):
            return self.assets[node["assetId"]]["data"]

        def _do_posedImages2Splats(self, body):
            parts = []
            for f in body["posedFrames"]:
                rgb = np.asarray(Image.open(io.BytesIO(self._bytes(f["imageAsset"]))).convert("RGB"))
                with tempfile.TemporaryDirectory() as t:
                    p = pathlib.Path(t) / "d.exr"
                    p.write_bytes(self._bytes(f["depth"]["depthAsset"]))
                    depth = read_depth(p).astype(np.float32)
                keep = np.ones(depth.shape, bool)
                if self.honour_mask and f.get("maskAsset"):
                    m = Image.open(io.BytesIO(self._bytes(f["maskAsset"]))).convert("L").resize(depth.shape[::-1])
                    keep = np.asarray(m) >= 128
                parts.append(lift_splats(rgb, depth, keep, convert.pinhole_to_camera(f["camera"])))
            s = join_splats(parts)
            aid = self.add_asset(spz.encode(s), "application/octet-stream", "splats.spz")
            if body.get("refine", True):
                return {"refinedSplats": {str(len(s.pos)): {"assetId": aid}}}
            return {"draftSplat": {"assetId": aid}}

    return FusingMock(**kw)


def mock_factory(mock, backend="atlas", profile=PROFILE):
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient
    from gigasplat.jobs.profiles import SecretKey

    return lambda d: AtlasClient(SecretKey("dummy"), profile=profile, backend=backend, transport=mock.transport,
                                 asset_cache=AssetCache(d / "assets.jsonl"))


def copy_request(src, dst, journal=None):
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for f in ("request.json", "plan.json", "quote.json"):
        shutil.copyfile(src / f, dst / f)
    if journal is not None and pathlib.Path(journal).exists():
        shutil.copyfile(journal, dst / "journal.jsonl")


def stage_mock(kind="p1"):
    """The body through the mock backend (backend mock, profile mock): one POST for two journal runs."""
    from gigasplat.api.mock import MockAtlas

    src = (P1 if kind == "p1" else DRAFT if (DRAFT / "request.json").exists() else REH / "draft")
    dst = OUT / f"mock_{kind}"
    copy_request(src, dst)
    mock = MockAtlas(splats=t2_splats(32)) if kind == "p1" else fusing_mock()
    mk = mock_factory(mock, "mock", "mock")
    with mk(dst) as c:
        run_paid(c, dst, kind, 1e9, backend="mock", profile="mock")
        run_paid(c, dst, kind, 1e9, backend="mock", profile="mock")
    task = PAID[kind]["task"]
    posts = mock.posts_by_task[task]
    print(f"{kind} mock: {posts} {task} POST(s) for two runs (want 1); the body passed the OpenAPI check "
          f"(source {src})")
    if posts != 1:
        raise SystemExit("mock: the resume posted again")


def rehearse_paid(kind, src, root, mock, budget, real_journal):
    """The paid command four ways on the mock transport with the dummy key; -> (POST count, results)."""
    mk = mock_factory(mock)
    task = PAID[kind]["task"]
    if root != src:
        copy_request(src, root, real_journal)
    a = paid_stage(kind, root, True, budget, mk)                       # the paid run: one POST
    b = paid_stage(kind, root, True, budget, mk)                       # the same command again: refused
    with mk(root) as c:                                                # the journal's own resume: no POST
        run_paid(c, root, kind, budget)
    posts_send = mock.posts_by_task[task]
    est = float(jload(root / "plan.json")["quote"]["estimate"])
    cap = root.parent / f"{root.name}_cap"
    copy_request(root, cap, real_journal)
    try:
        paid_stage(kind, cap, True, est - 1, mk)
        refused = False
    except SystemExit as e:
        refused = str(e)
    noflag = root.parent / f"{root.name}_noflag"
    copy_request(root, noflag, real_journal)
    held = paid_stage(kind, noflag, False, budget, mk)
    posts = mock.posts_by_task[task]
    ok = (a, b, posts_send, posts, held) == ("sent", "already-sent", 1, 1, "held") and bool(refused)
    print(f"rehearsal {kind}: paid run {a}; again {b}; journal resume without POST; {posts_send} POST for the three "
          f"(want 1); cap {est - 1:g} < estimate {est:g}: {'refused before any POST' if refused else 'NOT REFUSED'}; "
          f"no flag: {held}; POSTs in all {posts} (want 1): {'PASSED' if ok else 'FAILED'}")
    if not ok:
        raise SystemExit(f"rehearsal {kind} failed")


def stage_rehearse(budget=None):
    from gigasplat.api.mock import MockAtlas

    if not (P1 / "request.json").exists():
        stage_build()
    budget = budget or jload(P1 / "quote.json")["cap"]
    root = REH / "p1"
    print(f"rehearse: lane journal {P1 / 'journal.jsonl'} "
          f"({'copied' if (P1 / 'journal.jsonl').exists() else 'absent: empty'}), mock transport, dummy key, profile "
          f"{PROFILE}, backend atlas")
    rehearse_paid("p1", P1, root, MockAtlas(splats=t2_splats()), budget, P1 / "journal.jsonl")
    stage_after(root, make_client=lambda d: (_ for _ in ()).throw(SystemExit("after must not download here")))
    print(f"rehearse done: {root / 'verdict.json'}, {root / 'report' / 'report.html'}")


def stage_draft_rehearse():
    p1r = REH / "p1"
    if not (p1r / "verdict.json").exists():
        raise SystemExit("run rehearse first (the draft rehearsal builds on its mock views)")
    root = REH / "draft"
    if root.exists():
        shutil.rmtree(root)
    stage_draft_build(p1r, root)
    if (DRAFT / "journal.jsonl").exists():
        shutil.copyfile(DRAFT / "journal.jsonl", root / "journal.jsonl")
    print(f"draft-rehearse: lane journal {DRAFT / 'journal.jsonl'} "
          f"({'copied' if (DRAFT / 'journal.jsonl').exists() else 'absent: empty'}), fusing mock, dummy key")
    rehearse_paid("draft", root, root, fusing_mock(), DRAFT_CAP, DRAFT / "journal.jsonl")
    rep = stage_draft_after(root, make_client=lambda d: (_ for _ in ()).throw(SystemExit("no download here")))
    want = rep["red"]["appears"] is True and rep["blue"]["appears"] is False
    print(f"draft-rehearse done: the mask-honouring mock gives red {rep['red']['appears']}, blue "
          f"{rep['blue']['appears']} ({'as expected' if want else 'NOT as expected'}); {root / 'report.json'}")
    if not want:
        raise SystemExit("draft rehearsal: the disc test did not read the mock right")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "mock", "rehearse", "send", "after", "draft-build", "draft-mock",
                                      "draft-rehearse", "draft-send", "draft-after"])
    ap.add_argument("--paid-send", action="store_true", help="send / draft-send: the paid POST (the lead only)")
    ap.add_argument("--retry-failed", action="store_true",
                    help="send / draft-send: resend after a failure that created no operation (no charge), new key")
    ap.add_argument("--budget", type=float, help="send: cap (default the worst-case quote); draft-send: cap (500)")
    a = ap.parse_args(argv)
    if a.stage == "build":
        stage_build()
    elif a.stage == "mock":
        stage_mock("p1")
    elif a.stage == "rehearse":
        stage_rehearse(a.budget)
    elif a.stage == "send":
        cap = a.budget if a.budget is not None else jload(P1 / "quote.json")["cap"]
        if paid_stage("p1", P1, a.paid_send, cap, real_client, a.retry_failed) == "sent":
            stage_after(P1)
    elif a.stage == "after":
        stage_after(P1)
    elif a.stage == "draft-build":
        stage_draft_build()
    elif a.stage == "draft-mock":
        stage_mock("draft")
    elif a.stage == "draft-rehearse":
        stage_draft_rehearse()
    elif a.stage == "draft-send":
        cap = a.budget if a.budget is not None else DRAFT_CAP
        if cap > DRAFT_CAP:
            raise SystemExit(f"draft cap {cap:g} over {DRAFT_CAP:g}")
        if paid_stage("draft", DRAFT, a.paid_send, cap, real_client, a.retry_failed) == "sent":
            stage_draft_after(DRAFT)
    elif a.stage == "draft-after":
        stage_draft_after(DRAFT)


if __name__ == "__main__":
    main()
