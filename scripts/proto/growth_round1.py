"""S13b: round 1 of the maze walk (walk 2) as one real atlasGenerate request, and what follows from its answer.

Stages (run from the worktree root, numpy under the memory guard):
    build     request from the normal preset's round 1 (4 targets, the context frames the plan chose), mirroring the web
              app's own walk-2 bodies; saves work/growth/round1/request.json (local file names, no asset ids, no key)
    mock      the same body through the mock backend: upload, journal, budget guard, one POST, wait, download
    rehearse  the send path itself (backend atlas, profile maze2, cap 2000) on the mock transport with a dummy key
    blend     light .blend (walk points, path, cameras R1-1..R1-4) for the Studio window
    send      THE PAID STEP: one POST through AtlasClient.run_task (journal, profile maze2, budget 2000); refuses to run
              without --paid-send; a second run reuses the journal line (same idempotency key), it does not POST again
    agree     depth agreement of each returned view with the fused walk depth; --src picks the folder
    plan2     fuse the agreeing views, plan round 2 (normal preset, not sent), draw r1_01..r1_03
    selftest  fake returned frames ray-cast from the walk's own occupancy, then agree + plan2 on them (checks the maths)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import shutil
import sys
import warnings

import numpy as np
from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import growth_proto as gp  # noqa: E402
from growth_proto import FREE, OCC, UNK, PRESETS, S, Grid, Known, Plan, cam_dirs, fx_of, yaw_pitch_R  # noqa: E402
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.exr import read_depth, write_depth  # noqa: E402

WEB2 = pathlib.Path(gp.CASES["web2"]["web"])
BASE = pathlib.Path("work/growth")
CASE = BASE / "web2"
OUT = BASE / "round1"
SHOW = BASE / "show"
A4 = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)  # p_blender = A4 @ p_api
SEED, BUDGET, PROFILE = 59, 2000.0, "maze2"
KEY_ENV = os.environ.get("GIGASPLAT_KEY_ENV", "")  # name of the variable that holds the key; unset = no paid call
PRESET = "normal"
AGREE_PASS = 0.5  # design §3.6 gate: kept when >= 50 % of shared pixels have |z - z_known| <= max(1 % z, 2 voxels)
LOCAL = "local:"


def load_world():
    z = np.load(CASE / "world.npz")
    wj = json.loads((CASE / "world.json").read_text(encoding="utf-8"))
    S.update(wj["S"])
    PRESETS.clear()
    PRESETS.update(wj["presets"])
    G = Grid(z["lo"], z["shape"], float(z["vox"]))
    return G, z


def manifest():
    return json.loads((WEB2 / "cameras.json").read_text(encoding="utf-8"))["frames"]


def trunk_cams(z):
    return [dict(P=z["trunk_P"][i], R=z["trunk_R"][i], fx=float(z["trunk_fx"][i]), id=f"{int(z['trunk_n'][i]):03d}")
            for i in range(len(z["trunk_P"]))]


def api_c2w_to_blender(c2w_api):
    return A4 @ np.asarray(c2w_api, float)


def blender_c2w_to_api(c2w_bl):
    return A4.T @ np.asarray(c2w_bl, float)


def walk_prompt():
    """The walk's prompt from the web app's own atlasGenerate bodies (all 17 must agree)."""
    prompts = set()
    for f in sorted((WEB2 / "ops").glob("*.trace.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d["taskName"] == "atlasGenerate":
            r = d["request"]
            prompts.add((r["prompt"], r["enhancePrompt"], r["returnDepth"], r["base64Outputs"],
                         json.dumps(sorted((k, v) for k, v in r["modelParameters"].items() if k != "seed"))))
    if len(prompts) != 1:
        raise SystemExit(f"walk-2 bodies differ in prompt/fields ({len(prompts)} variants); stop")
    return prompts.pop()


# ---------------------------------------------------------------------------------------------------------------
def stage_build():
    from gigasplat.api import convert
    from gigasplat.jobs.prices import quote

    G, z = load_world()
    res = json.loads((CASE / "growth.json").read_text(encoding="utf-8"))
    r1 = res[PRESET]["rounds"][1]
    views = sorted(r1["views"], key=lambda v: v["order"])
    if len(r1["requests"]) != 1:
        raise SystemExit(f"round 1 has {len(r1['requests'])} requests; the approval covers exactly one")
    K = Known(G, z["L"], z["seen"], z["sky"])
    fxg = fx_of(S["hfov"])
    Xs = []
    for v in views:
        R = yaw_pitch_R(v["yaw"], v["pitch"])
        d = cam_dirs(R, fxg, *S["cand_rays"])
        cls, _, _, lin = K.classify(np.repeat(np.array(v["P"])[None], len(d), 0), d, S["t_cand"], PRESETS[PRESET]["side"])
        Xs.append(G.centre(lin[cls == 1][:400]))
    acc = trunk_cams(z)
    X = np.vstack(Xs)
    cnt = gp.project_count(acc, X)
    ranked = [i for i in np.argsort(-cnt, kind="stable") if cnt[i] >= 0.1 * len(X)][:S["ctx_cap"]]
    ctx_n = sorted(int(acc[i]["id"]) for i in ranked)
    planned_ctx = r1["requests"][0]["context"]
    print(f"context frames {ctx_n} ({len(ctx_n)}; plan said {planned_ctx}); overlap counts "
          f"{ {acc[i]['id']: int(cnt[i]) for i in ranked} }")
    man = manifest()
    by_n = {int(pathlib.Path(m["imageAsset"]["localPath"]).stem): m for m in man}
    intr = dict(man[0]["camera"]["intrinsics"])
    # pose conversion check on his own frames: Blender c2w back to the API pose must give his pose
    worst = 0.0
    for m in man:
        c2w_bl = gp.c2w_blender(m["camera"])
        f = convert.c2w_to_frame(blender_c2w_to_api(c2w_bl))
        q0 = np.array(m["camera"]["extrinsics"]["quaternion"], float)
        q0 /= np.linalg.norm(q0)
        worst = max(worst, 1 - abs(float(np.dot(q0, f.quaternion))),
                    float(np.abs(np.array(f.position) - m["camera"]["extrinsics"]["position"]).max()))
    if worst > 1e-6:
        raise SystemExit(f"pose round trip off by {worst:g}")
    prompt, enhance, depth, b64, mp = walk_prompt()
    ctx_frames = []
    for n in ctx_n:
        m = by_n[n]
        ctx_frames.append({"imageAsset": {"assetId": LOCAL + m["imageAsset"]["localPath"], "url": None},
                           "maskAsset": None, "camera": m["camera"],
                           "depth": {"confidenceAsset": {"assetId": LOCAL + m["depth"]["confidenceAsset"]["localPath"],
                                                         "url": None},
                                     "depthAsset": {"assetId": LOCAL + m["depth"]["depthAsset"]["localPath"],
                                                    "url": None}}})
    targets, tplan = [], []
    for v in views:
        c2w_bl = np.eye(4)
        c2w_bl[:3, :3], c2w_bl[:3, 3] = yaw_pitch_R(v["yaw"], v["pitch"]), v["P"]
        f = convert.c2w_to_frame(blender_c2w_to_api(c2w_bl))
        targets.append({"extrinsics": {"position": list(f.position), "quaternion": list(f.quaternion),
                                       "coordinateSystem": "rub"}, "intrinsics": intr})
        tplan.append(dict(name=f"R1-{v['order'] + 1}", order=v["order"], P_blender=v["P"], yaw=v["yaw"],
                          pitch=v["pitch"], k=v["k"], gain=v["gain"], parent=v["parent"], c2w_blender=c2w_bl.tolist()))
    body = {"webhookUrl": None, "purgeContentOnOperationCompletion": None, "base64Outputs": b64,
            "contextFrames": ctx_frames, "targetCameras": targets, "prompt": prompt, "enhancePrompt": enhance,
            "returnDepth": depth, "modelParameters": dict(json.loads(mp), seed=SEED)}
    slots = len(targets) + len(ctx_frames)
    q = quote("atlasGenerate", backend="atlas", targets=len(targets), slots=slots, return_depth=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "request.json").write_text(json.dumps(body, indent=1), encoding="utf-8")
    plan = dict(case="web2", preset=PRESET, seed=SEED, targets=tplan, context=ctx_n, slots=slots,
                quote=dict(credits=q.credits, known=q.known, display=q.display(), note=q.note), budget=BUDGET,
                forecast_round1=dict(targets=len(targets), context=planned_ctx,
                                     credits_ge=S["credits_per_slot"] * (len(targets) + planned_ctx)))
    (OUT / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"request: {len(targets)} targets + {len(ctx_frames)} context, seed {SEED}, price {q.display()} credits "
          f"(unknown-price rule, 40 per slot), cap {BUDGET:g}; pose round trip {worst:.1e}")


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
            out[x] = WEB2 / x[len(LOCAL):]
    walk(body)
    return out


def substitute(body, ids):
    if isinstance(body, dict):
        return {k: substitute(v, ids) for k, v in body.items()}
    if isinstance(body, list):
        return [substitute(v, ids) for v in body]
    return ids.get(body, body) if isinstance(body, str) else body


OPTIONAL_ASSETS = ("confidenceAsset", "maskAsset")  # a frame stays a frame without these


def local_assets_remote(body, ids):
    """The uploaded asset ids still in ``body``."""
    want = set(ids.values())
    out = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and x in want:
            out.append(x)
    walk(body)
    return list(dict.fromkeys(out))


def policy_drop(line, body, ids):
    """After a 403 whose detail says CONTENT_POLICY and names an asset that the body holds only under an optional key
    (a confidence or mask map): -> (body without that key, journal note). None for anything else (the run stops)."""
    det = line.get("error_detail") or ""
    if line.get("state") != "failed" or str(line.get("error_code")) != "403" or "CONTENT_POLICY" not in det:
        return None
    named = [a for a in ids.values() if a in det]
    if len(named) != 1:
        return None
    aid = named[0]
    where, required = [], []

    def walk(x, path):
        if isinstance(x, dict):
            out = {}
            for k, v in x.items():
                if isinstance(v, dict) and v.get("assetId") == aid:
                    (where if (k in OPTIONAL_ASSETS or "mask" in k.lower()) else required).append(f"{path}.{k}")
                    if k in OPTIONAL_ASSETS or "mask" in k.lower():
                        continue
                out[k] = walk(v, f"{path}.{k}")
            return out
        if isinstance(x, list):
            return [walk(v, f"{path}[{i}]") for i, v in enumerate(x)]
        return x
    new = walk(body, "body")
    if required or not where:
        return None
    local = {v: k for k, v in ids.items()}[aid]
    name = pathlib.PurePosixPath(local[len(LOCAL):]).name
    return new, (f"403 CONTENT_POLICY on optional {name} ({aid}) at {', '.join(where)}: dropped from the body, "
                 f"sent once more")


def run_request(client, backend, profile, journal_path, dst, req_dir=None, n=1, budget=BUDGET):
    """Upload (free), one task through the journal and the budget guard, wait, download the frames. ``req_dir``
    holds request.json and plan.json of round ``n`` (default round 1's folder); ``budget`` caps spent + estimate."""
    from gigasplat.api.assets import LocalAsset
    from gigasplat.jobs import journal as J
    from gigasplat.jobs.budget import BudgetGuard
    from gigasplat.jobs.prices import quote

    req_dir = pathlib.Path(req_dir or OUT)
    body = json.loads((req_dir / "request.json").read_text(encoding="utf-8"))
    plan = json.loads((req_dir / "plan.json").read_text(encoding="utf-8"))
    ids = {k: client.upload(LocalAsset.from_path(p)) for k, p in local_assets(body).items()}
    body = substitute(body, ids)
    q = quote("atlasGenerate", backend=backend, targets=len(body["targetCameras"]), slots=plan["slots"],
              return_depth=True)
    if q.credits > budget:
        raise SystemExit(f"estimate {q.display()} over the cap {budget:g}: not sent")
    req = J.TaskRequest(project="gigasplat-growth", scene="maze2", level=n, request_id=f"round{n}",
                        task="atlasGenerate", body=body, credits_est=q.credits, price_known=q.known, profile=profile,
                        backend=backend, asset_hashes={a: client.asset_hashes[a] for a in ids.values()},
                        step=f"maze2/round{n}")
    guard = BudgetGuard.for_backend(backend, budget, profile=profile)
    journal = J.Journal(journal_path)
    from gigasplat.api.client import RunStopped
    try:
        res = client.run_task(journal, req, guard, retry_failed=os.environ.get("GS_RETRY_FAILED") == "1")
    except RunStopped as exc:  # S13e: a 403 CONTENT_POLICY on an optional asset: drop it, send once more
        drop = policy_drop(exc.line, body, ids)
        if drop is None:
            raise
        body, note = drop
        print(f"journal note: {note}")
        with open(req_dir / "policy_drops.log", "a", encoding="utf-8") as f:
            f.write(f"{exc.line.get('ts')} {note}\n")
        plain = json.loads((req_dir / "request.json").read_text(encoding="utf-8"))
        local = {v: k for k, v in ids.items()}
        (req_dir / "request.json").write_text(json.dumps(substitute(body, local), indent=1), encoding="utf-8")
        assert sum(1 for _ in local_assets(plain)) == len(local_assets(substitute(body, local))) + 1
        req = J.TaskRequest(project=req.project, scene=req.scene, level=n, request_id=req.request_id, task=req.task,
                            body=body, credits_est=q.credits, price_known=q.known, profile=profile, backend=backend,
                            asset_hashes={a: client.asset_hashes[a] for a in local_assets_remote(body, ids)},
                            step=req.step, note=note)
        guard = BudgetGuard.for_backend(backend, budget, profile=profile)
        res = client.run_task(journal, req, guard, retry_failed=True)
    line = res.line
    print(f"journal: state {line['state']}, op {line.get('op_id')}, estimate {q.display()}")
    if not res.succeeded:
        raise SystemExit(f"not succeeded: {line.get('state')} {line.get('error_code')}")
    op = res.operation
    opj = op.model_dump(mode="json") if op is not None else {}
    dst.mkdir(parents=True, exist_ok=True)
    resp = res.response()
    frames = []
    for t, fr in zip(plan["targets"], resp.frames or []):
        rec = dict(name=t["name"], camera=fr.camera.model_dump(mode="json"))
        rec["image"] = client.download(fr.imageAsset, dst / f"{t['name']}.jpg").name
        if fr.depth is not None:
            rec["depth"] = client.download(fr.depth.depthAsset, dst / f"{t['name']}-depth.exr").name
            if getattr(fr.depth, "confidenceAsset", None) is not None:
                rec["confidence"] = client.download(fr.depth.confidenceAsset, dst / f"{t['name']}-confidence.png").name
        frames.append(rec)

    def strip(x):
        if isinstance(x, dict):
            return {k: ("<base64 omitted>" if k == "base64" and v else strip(v)) for k, v in x.items()}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    opj = strip(opj)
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
    (dst / "operation.json").write_text(json.dumps(opj, indent=1), encoding="utf-8")
    (dst / "frames.json").write_text(json.dumps(dict(op_id=line.get("op_id"), frames=frames, estimate=q.display(),
                                                     charge_fields=found), indent=1), encoding="utf-8")
    print(f"downloaded {len(frames)} frames to {dst}; charge fields in the operation: {found or 'none reported'}")
    return frames


def stage_mock():
    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas

    dst = OUT / "mock"
    if dst.exists():
        shutil.rmtree(dst)
    mock = MockAtlas()
    with AtlasClient.for_mock(mock, profile="mock") as client:
        frames = run_request(client, "mock", "mock", dst / "journal.jsonl", dst)
        again = run_request(client, "mock", "mock", dst / "journal.jsonl", dst)  # resume: must not POST again
    posts = mock.posts_by_task["atlasGenerate"]
    body = mock.task_requests("atlasGenerate")[0]["body"]
    print(f"mock: {posts} atlasGenerate POST(s) for two runs (want 1), {len(frames)}/{len(again)} frames, "
          f"{len(body['contextFrames'])} context, {len(body['targetCameras'])} targets; body passed the OpenAPI check")
    if posts != 1:
        raise SystemExit("mock: the resume posted again")


def stage_rehearse():
    """The send path exactly as ``send --paid-send`` runs it (backend atlas: atlas quote, atlas budget guard 2000,
    profile maze2, asset cache, journal), only the transport is the mock and the key a dummy: nothing leaves the PC."""
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas
    from gigasplat.jobs.profiles import SecretKey

    dst = OUT / "rehearsal"
    if dst.exists():
        shutil.rmtree(dst)
    mock = MockAtlas()
    with AtlasClient(SecretKey("dummy"), profile=PROFILE, backend="atlas", transport=mock.transport,
                     asset_cache=AssetCache(dst / "assets.jsonl")) as client:
        run_request(client, "atlas", PROFILE, dst / "journal.jsonl", dst)
        run_request(client, "atlas", PROFILE, dst / "journal.jsonl", dst)
    posts = mock.posts_by_task["atlasGenerate"]
    print(f"rehearsal (atlas path, mock transport): {posts} atlasGenerate POST(s) for two runs (want 1)")
    if posts != 1:
        raise SystemExit("rehearsal: the resume posted again")


def registry_key():
    """The key from HKCU\\Environment into this process only; the value is never printed or written."""
    if not KEY_ENV:
        raise SystemExit("set GIGASPLAT_KEY_ENV to the name of the variable that holds the World Labs key")
    if os.environ.get(KEY_ENV):
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
        value, _ = winreg.QueryValueEx(k, KEY_ENV)
    if not value:
        raise SystemExit(f"{KEY_ENV} is empty in HKCU\\Environment")
    os.environ[KEY_ENV] = value


def stage_send(paid):
    from gigasplat.api.assets import AssetCache
    from gigasplat.api.client import AtlasClient
    from gigasplat.jobs.profiles import get_profile

    plan = json.loads((OUT / "plan.json").read_text(encoding="utf-8"))
    print(f"about to send: 1 atlasGenerate, {len(plan['targets'])} targets + {len(plan['context'])} context frames, "
          f"profile {PROFILE}, estimate {plan['quote']['display']} credits, cap {BUDGET:g}")
    if not paid:
        print("held: this is the paid step; run again with --paid-send once the maintainer's go is in the lead's chat")
        return
    registry_key()
    prof = get_profile(PROFILE)
    if prof.key_env != KEY_ENV:
        raise SystemExit(f"profile {PROFILE} must read {KEY_ENV}")
    with AtlasClient(prof.api_key(), profile=PROFILE, backend="atlas",
                     asset_cache=AssetCache(OUT / "assets.jsonl")) as client:
        run_request(client, "atlas", PROFILE, OUT / "journal.jsonl", OUT / "real")


# ---------------------------------------------------------------------------------------------------------------
def known_points(exclude=()):
    """Fused walk depth as points (confidence >= CONF_MIN) with colour and footprint: the spacing of the stride-4
    samples in metres (stride x depth / fx), so each point can be drawn as a disc in another view."""
    P, C, F, N = [], [], [], []
    for fn in sorted((CASE / "frames_np").glob("*.npz")):
        if int(fn.stem) in exclude:
            continue
        f = np.load(fn)
        ok = np.isfinite(f["pts"]).all(1) & (f["conf"].reshape(-1) >= gp.CONF_MIN)
        P.append(f["pts"][ok].astype(np.float64))
        C.append(f["rgb"].reshape(-1, 3)[ok])
        F.append(f["depth"].reshape(-1)[ok].astype(np.float64) * float(f["stride"]) / float(f["fx"]))
        N.append(np.full(int(ok.sum()), int(fn.stem)))
    return np.concatenate(P), np.concatenate(C), np.concatenate(F), np.concatenate(N)


def zbuffer(P, R, C, fx, w, h, col=None, foot=None):
    """Nearest depth per pixel at w x h (fx given at the 1280-px frame). With ``foot`` each point is a disc of its
    projected footprint (radius 0.5-4 px), so far points do not show through the gaps between near samples."""
    loc = (P - C) @ R
    z = -loc[:, 2]
    m = z > 0.3
    s = w / gp.W_IMG
    u, v, zz = w / 2 + fx * s * loc[m, 0] / z[m], h / 2 - fx * s * loc[m, 1] / z[m], z[m]
    idx = np.flatnonzero(m)
    rad = np.zeros(len(zz)) if foot is None else np.clip(0.6 * foot[m] * fx * s / zz, 0.5, 4.0)
    depth = np.full(w * h, np.inf)
    owner = np.full(w * h, -1)
    for pass_ in (0, 1):
        for r in np.unique(np.ceil(rad).astype(int)):
            sel = np.flatnonzero(np.ceil(rad).astype(int) == r)
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if r and dx * dx + dy * dy > r * r:
                        continue
                    uu, vv = np.floor(u[sel] + dx).astype(int), np.floor(v[sel] + dy).astype(int)
                    ins = (uu >= 0) & (uu < w) & (vv >= 0) & (vv < h)
                    pix, zs = vv[ins] * w + uu[ins], zz[sel][ins]
                    if pass_ == 0:
                        np.minimum.at(depth, pix, zs)
                    else:
                        win = zs <= depth[pix]
                        owner[pix[win]] = idx[sel[ins][win]]
    depth = np.where(np.isfinite(depth), depth, np.nan).reshape(h, w)
    rgb = None
    if col is not None:
        rgb = np.zeros((w * h, 3), np.uint8)
        rgb[owner >= 0] = col[owner[owner >= 0]]
        rgb = rgb.reshape(h, w, 3)
    return depth, rgb, owner.reshape(h, w)


def returned_c2w(rec):
    from gigasplat.api import convert

    return api_c2w_to_blender(convert.frame_to_c2w(rec["camera"]["extrinsics"]))


def stage_agree(src):
    memguard.require_free("round-1 agreement")
    G, z = load_world()
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    plan = json.loads((OUT / "plan.json").read_text(encoding="utf-8"))
    Pk, Ck, Fk, Nk = known_points(meta.get("exclude", ()))
    w, h, blk = 320, 180, 4
    out = []
    for rec, t in zip(meta["frames"], plan["targets"]):
        c2w = returned_c2w(rec)
        fx = float(rec["camera"]["intrinsics"]["fx"])
        dk, rgbk, own = zbuffer(Pk, c2w[:3, :3], c2w[:3, 3], fx, w, h, Ck, Fk)
        dr = read_depth(src / rec["depth"]).astype(np.float64)
        dr = np.where(np.isfinite(dr) & (dr > 0), dr, np.nan)
        H, W = dr.shape
        if (H, W) == (h * blk, w * blk):
            with np.errstate(all="ignore"), warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                drs = np.nanmedian(dr.reshape(h, blk, w, blk).transpose(0, 2, 1, 3).reshape(h, w, -1), axis=2)
        else:
            drs = np.asarray(Image.fromarray(dr.astype(np.float32)).resize((w, h), Image.NEAREST), np.float64)
        both = np.isfinite(dk) & np.isfinite(drs)
        rel = np.abs(drs - dk) / dk
        within5 = float(np.mean(rel[both] <= 0.05)) if both.any() else float("nan")
        tol = np.maximum(S["agree_rel"] * dk, S["agree_vox"] * G.vox)
        gate = float(np.mean(np.abs(drs - dk)[both] <= tol[both])) if both.any() else float("nan")
        med = float(np.median(rel[both])) if both.any() else float("nan")
        img = np.asarray(Image.open(src / rec["image"]).convert("RGB").resize((w, h), Image.BILINEAR), np.float64)
        cdiff = float(np.median(np.abs(img[both] - rgbk[both].astype(np.float64)).mean(1))) if both.any() else float("nan")
        frm = Nk[own[both & (own >= 0)]]
        parent = f"{int(np.bincount(frm).argmax()):03d}" if len(frm) else t["parent"]
        pose = float(np.linalg.norm(c2w[:3, 3] - np.array(t["P_blender"]))) if "his_frame" not in rec else 0.0
        verdict = "agrees" if both.sum() >= 200 and gate >= AGREE_PASS else (
            "too little overlap" if both.sum() < 200 else "disagrees")
        out.append(dict(name=t["name"], parent=parent, parent_planned=t["parent"], k_planned=t["k"], overlap_px=int(both.sum()),
                        overlap_share=float(both.mean()), median_rel_err=med, within_5pct=within5, gate_share=gate,
                        median_rgb_diff=cdiff, pose_offset_m=pose, verdict=verdict))
        np.savez_compressed(src / f"{t['name']}-agree.npz", rel=np.where(both, rel, np.nan), known=dk, ret=drs)
        print(f"{t['name']}: overlap {both.mean() * 100:.0f} % of pixels, median rel err {med * 100:.1f} %, "
              f"within 5 % {within5 * 100:.0f} %, gate {gate * 100:.0f} %, colour diff {cdiff:.0f}/255 vs the walk, "
              f"parent {parent}, pose offset {pose:.2f} m -> {verdict}")
    (src / "agreement.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def fuse_walk(G, exclude=()):
    """The walk's occupancy exactly as stage_world fuses it (stride 8 rays, NaN depth = far), without ``exclude``."""
    K = Known(G)
    for c in gp.load_trunk("web2", CASE):
        if c["n"] in exclude:
            continue
        O, Dr, rng, conf = gp.trunk_rays(c)
        far = ~np.isfinite(rng) | ~G.inside(G.ijk(O + Dr * np.nan_to_num(rng, nan=0)[:, None]))
        use = far | (conf >= gp.CONF_MIN)
        K.fuse(O[use], Dr[use], np.nan_to_num(rng[use], nan=S["t_far"]), ~far[use], conf[use], S["t_far"])
    return K


def view_rays(src, rec, c2w, stride=4):
    """Rays of a returned view: origin, unit direction, range along the ray, valid (finite depth, conf >= CONF_MIN).
    World Labs marks missing depth as NaN with confidence 0: such pixels carry no information (not free, not far)."""
    intr = rec["camera"]["intrinsics"]
    if rec.get("depth"):
        dr = read_depth(src / rec["depth"]).astype(np.float64)
    else:  # a frame returned without depth: no ray carries information, the check drops it
        dr = np.full((int(intr["height"]), int(intr["width"])), np.nan)
    H, W = dr.shape
    conf = gp.scalar_image(src / rec["confidence"]) if rec.get("confidence") else np.ones((H, W))
    vv, uu = np.mgrid[stride // 2:H:stride, stride // 2:W:stride]
    d = np.stack([(uu + 0.5 - intr["cx"]) / intr["fx"], -(vv + 0.5 - intr["cy"]) / intr["fy"], -np.ones(uu.shape)],
                 -1).reshape(-1, 3)
    zd, cf = dr[vv, uu].reshape(-1), conf[vv, uu].reshape(-1)
    rng = zd * np.linalg.norm(d, axis=1)
    d = d / np.linalg.norm(d, axis=1, keepdims=True) @ c2w[:3, :3].T
    valid = np.isfinite(rng) & (rng > 0) & (cf >= gp.CONF_MIN)
    return np.repeat(c2w[None, :3, 3], len(d), 0), d, rng, valid, (vv.shape, cf)


def dilate26(flat, shape):
    """Within one voxel (26-neighbourhood) of a flagged voxel."""
    a = np.pad(flat.reshape(shape), 1)
    out = np.zeros(shape, bool)
    X, Y, Z = shape
    for dx in (0, 1, 2):
        for dy in (0, 1, 2):
            for dz in (0, 1, 2):
                out |= a[dx:dx + X, dy:dy + Y, dz:dz + Z]
    return out.reshape(-1)


def his_depths():
    """His 17 depth maps at full resolution (NaN where confidence < CONF_MIN) with Blender c2w and intrinsics."""
    out = {}
    for m in manifest():
        n = int(pathlib.Path(m["imageAsset"]["localPath"]).stem)
        dh = read_depth(WEB2 / m["depth"]["depthAsset"]["localPath"]).astype(np.float32)
        cf = gp.scalar_image(WEB2 / m["depth"]["confidenceAsset"]["localPath"])
        out[n] = (np.where(cf >= gp.CONF_MIN, dh, np.nan), np.load(CASE / "frames_np" / f"{n:03d}.npz")["c2w"],
                  m["camera"]["intrinsics"])
    return out


SEEN_TOL = (0.10, 1.4)  # a surface point matches his depth within max(10 %, 2 voxels)


def free_classify(G, K, O, d, rng, valid, l_solid, his, exclude=()):
    """Per ray of a returned view: 1 agree, 2 contradict-free, 3 contradict-through, 4 new, 0 no depth.
    Voxel classes (``vox``): agree = surface within 1 voxel of a known-occupied voxel; free = surface in a known-free
    voxel; through = the ray crosses a solid voxel (log-odds >= l_solid) more than 1.5 voxels before its surface;
    new = unknown. The 0.7 m grid is generous with 'agree' in clutter (R1-4's big mushroom sits within a voxel of
    weak hits, yet his frames 005-008 look 24 m past it), so the final classes add his full-resolution depth maps:
    a point that one of his frames looks past by more than max(10 %, 1.4 m) is contradict-free; agree needs one of
    his frames to see that surface within the same tolerance; the rest is new."""
    occ = K.state == OCC
    near = dilate26(occ, tuple(G.shape))
    cls = np.zeros(len(O), np.int8)
    vox = np.zeros(len(O), np.int8)
    v = np.flatnonzero(valid)
    if not len(v):
        return cls, vox
    X = O[v] + d[v] * rng[v, None]
    q = G.ijk(X)
    ins = G.inside(q)
    lin = np.where(ins, G.lin(np.where(ins[:, None], q, 0)), 0)
    st = np.where(ins, K.state[lin], UNK)
    end = np.where(ins & near[lin], 1, np.where(st == FREE, 2, 4))
    tt, _, _, kind = gp.march(G, occ & (K.L >= l_solid), O[v], d[v], float(rng[v].max()))
    through = (kind == 1) & (tt < rng[v] - 1.5 * G.vox)
    vox[v] = np.where(through, 3, end)
    seen_thru = np.zeros(len(v), bool)
    seen_same = np.zeros(len(v), bool)
    for n, (dh, cw, intr) in his.items():
        if n in exclude:
            continue
        u, vv, z = project(X, cw, intr)
        inside = np.isfinite(u) & (u >= 0) & (u < dh.shape[1]) & (vv >= 0) & (vv < dh.shape[0]) & (z > 0.5)
        zz = np.full(len(v), np.nan)
        zz[inside] = dh[vv[inside].astype(int), u[inside].astype(int)]
        tol = np.maximum(SEEN_TOL[0] * z, SEEN_TOL[1])
        ok = np.isfinite(zz)
        seen_thru |= ok & (zz > z + tol)
        seen_same |= ok & (np.abs(zz - z) <= tol)
    c = np.where(through, 3, np.where(seen_thru | (end == 2), 2, np.where(seen_same, 1, 4)))
    cls[v] = c
    return cls, vox


def shares(cls):
    n = max(int((cls > 0).sum()), 1)
    a, cf, ct, nw = ((cls == k).sum() / n for k in (1, 2, 3, 4))
    known = a + cf + ct
    return dict(valid_px=float((cls > 0).mean()), agree=float(a), contra_free=float(cf), contra_through=float(ct),
                contradict=float(cf + ct), new=float(nw), contra_ratio=float((cf + ct) / known) if known else float("nan"))


def free_report(src, K, G, l_solid, his, exclude=(), tag="", save=False, quiet=False):
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    out = []
    for rec in meta["frames"]:
        c2w = returned_c2w(rec)
        O, d, rng, valid, (shp, _) = view_rays(src, rec, c2w)
        cls, vox = free_classify(G, K, O, d, rng, valid, l_solid, his, exclude)
        s = shares(cls)
        s["voxel_only"] = shares(vox)
        s["name"] = rec["name"]
        out.append(s)
        if save:
            np.save(src / f"{rec['name']}-free.npy", cls.reshape(shp))
        if not quiet:
            print(f"{tag}{rec['name']}: depth on {s['valid_px'] * 100:.0f} % of the frame; of that agree "
                  f"{s['agree'] * 100:.0f} %, contradict {s['contradict'] * 100:.0f} % (free {s['contra_free'] * 100:.0f}, "
                  f"through {s['contra_through'] * 100:.0f}), new {s['new'] * 100:.0f} %; contradict / (agree + "
                  f"contradict) {s['contra_ratio'] * 100:.0f} % (voxels only {s['voxel_only']['contra_ratio'] * 100:.0f} %)")
    return out


LEVELS = (0.0, 0.5, float(gp.L_HIT), 1.2, 1.6)  # solid = log-odds >= level; L_HIT 0.85 = one full-confidence hit


def stage_freecheck():
    """S13c steps 1-2: free-space agreement; the solid level and the threshold from his own frames (leave-one-out:
    frames 004, 008, 012, 016 against the other 13 must pass, the same with depth x 1.15 must fail)."""
    memguard.require_free("free-space agreement")
    G, z = load_world()
    held = [4, 8, 12, 16]
    K13 = fuse_walk(G, exclude=held)
    Kall = fuse_walk(G)
    his = his_depths()
    same = float(np.abs(Kall.L - z["L"]).max())
    print(f"re-fused 17 frames vs world.npz: max |dL| {same:.2e}; 13-frame grid: occupied {int((K13.state == OCC).sum())}")
    sweep = []
    for ls in LEVELS:
        rg = free_report(OUT / "selftest_good", K13, G, ls, his, held, quiet=True)
        rb = free_report(OUT / "selftest_bad", K13, G, ls, his, held, quiet=True)
        rr = free_report(OUT / "real", Kall, G, ls, his, quiet=True)
        g, b, r = ([s["contra_ratio"] for s in x] for x in (rg, rb, rr))
        gv, bv, rv = ([s["voxel_only"]["contra_ratio"] for s in x] for x in (rg, rb, rr))
        sweep.append(dict(l_solid=ls, good=g, bad=b, real=r, margin=min(b) - max(g), threshold=(min(b) + max(g)) / 2,
                          voxel_only=dict(good=gv, bad=bv, real=rv, margin=min(bv) - max(gv),
                                          threshold=(min(bv) + max(gv)) / 2)))
        print(f"solid >= {ls:.2f}: his frames {[round(x * 100) for x in g]} %, x 1.15 {[round(x * 100) for x in b]} %, "
              f"margin {(min(b) - max(g)) * 100:+.0f} | real {[round(x * 100) for x in r]} % || voxels only: "
              f"{[round(x * 100) for x in gv]} / {[round(x * 100) for x in bv]}, margin {(min(bv) - max(gv)) * 100:+.0f}, "
              f"real {[round(x * 100) for x in rv]}")
    best = max(sweep, key=lambda s: s["margin"])
    if best["margin"] <= 0:
        raise SystemExit("no level separates his frames from the scaled ones")
    ls, thr = best["l_solid"], round(best["threshold"], 3)
    bv = max(sweep, key=lambda s: s["voxel_only"]["margin"])
    print(f"chosen: solid >= {ls:.2f} (widest margin), keep when contradict / (agree + contradict) <= {thr * 100:.0f} %")
    cal = {n: free_report(OUT / n, K13, G, ls, his, held, f"[{n}] ", save=True) for n in ("selftest_good", "selftest_bad")}
    real = free_report(OUT / "real", Kall, G, ls, his, (), "[real] ", save=True)
    for s, rv in zip(real, bv["voxel_only"]["real"]):
        s["verdict"] = "agrees" if s["contra_ratio"] <= thr else "disagrees"
        s["margin_to_threshold"] = thr - s["contra_ratio"]
        s["voxel_only_verdict"] = "agrees" if rv <= bv["voxel_only"]["threshold"] else "disagrees"
        s["checked_share_of_frame"] = s["valid_px"] * (s["agree"] + s["contradict"])
    res = dict(l_solid=ls, threshold=thr, seen_tol=SEEN_TOL, sweep=sweep, calibration=cal, real=real,
               voxel_only=dict(l_solid=bv["l_solid"], threshold=bv["voxel_only"]["threshold"]),
               refuse_check_max_dL=same,
               rule="keep when contradict / (agree + contradict) <= threshold; solid level and threshold = widest "
                    "margin between his held-out frames and the same frames with depth x 1.15")
    (OUT / "real" / "free_agreement.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("kept:", [s["name"] for s in real if s["verdict"] == "agrees"],
          "dropped:", [s["name"] for s in real if s["verdict"] != "agrees"],
          "| voxels only would keep:", [s["name"] for s in real if s["voxel_only_verdict"] == "agrees"],
          "| checked share of frame:", {s["name"]: round(s["checked_share_of_frame"] * 100) for s in real})


def stage_kcheck():
    """S13c step 3: planned k against what the returned frame shows, measure by measure."""
    memguard.require_free("k check")
    G, z = load_world()
    K = Known(G, z["L"], z["seen"], z["sky"])
    src = OUT / "real"
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    plan = json.loads((OUT / "plan.json").read_text(encoding="utf-8"))
    free = {s["name"]: s for s in json.loads((src / "free_agreement.json").read_text(encoding="utf-8"))["real"]}
    out = []
    for rec, t in zip(meta["frames"], plan["targets"]):
        c2w = returned_c2w(rec)
        a = np.load(src / f"{t['name']}-agree.npz")
        cover, ret = np.isfinite(a["known"]), np.isfinite(a["ret"])
        h, w = cover.shape
        d = cam_dirs(c2w[:3, :3], float(rec["camera"]["intrinsics"]["fx"]), w, h)  # fx in full-image pixels
        cls, _, _, _ = K.classify(np.repeat(c2w[None, :3, 3], len(d), 0), d, S["t_cand"], PRESETS[PRESET]["side"])
        kv = np.isin(cls, (1, 2)).reshape(h, w)
        row = dict(name=t["name"], k_planned=t["k"], k_voxels_returned_pose=float(kv.mean()),
                   cover_behind_unknown=float((cover & ~kv).sum() / max(cover.sum(), 1)),
                   points_cover=float(cover.mean()), wl_depth=float(ret.mean()), both=float((cover & ret).mean()),
                   wl_depth_missing_on_covered=float((cover & ~ret).sum() / max(cover.sum(), 1)),
                   agree_of_depth=free[t["name"]]["agree"], new_of_depth=free[t["name"]]["new"])
        out.append(row)
        print(f"{t['name']}: k planned {row['k_planned'] * 100:.0f} %, voxels at the returned pose "
              f"{row['k_voxels_returned_pose'] * 100:.0f} %, his points cover {row['points_cover'] * 100:.0f} %, "
              f"World Labs depth on {row['wl_depth'] * 100:.0f} %, both {row['both'] * 100:.0f} % (the old 'overlap'); "
              f"depth missing on {row['wl_depth_missing_on_covered'] * 100:.0f} % of the covered pixels; "
              f"{row['cover_behind_unknown'] * 100:.0f} % of the covered pixels lie behind unknown voxels; of the rays "
              f"with depth: agree {row['agree_of_depth'] * 100:.0f} %, new {row['new_of_depth'] * 100:.0f} %")
    (src / "k_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def project(Pw, c2w, intr):
    """World points -> pixel u, v (full frame) and z-depth for a Blender c2w (camera looks along -Z)."""
    loc = (Pw - c2w[:3, 3]) @ c2w[:3, :3]
    z = -loc[:, 2]
    zs = np.where(z > 0.1, z, np.nan)
    return intr["cx"] + intr["fx"] * loc[:, 0] / zs, intr["cy"] - intr["fx"] * loc[:, 1] / zs, z


FREE_COL = {1: (40, 170, 60), 2: (210, 40, 30), 3: (240, 140, 30), 4: (60, 110, 230)}


def stage_overlay(show):
    """S13c step 4: his walk points half-transparent over each new frame, the free-space classes, and the mushroom
    check: is R1-4's big near mushroom the known teal mushroom of frame 001?"""
    from growth_show import font

    memguard.require_free("overlay")
    src = OUT / "real"
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    free = {s["name"]: s for s in json.loads((src / "free_agreement.json").read_text(encoding="utf-8"))["real"]}
    thr = json.loads((src / "free_agreement.json").read_text(encoding="utf-8"))["threshold"]
    Pk, Ck, Fk, Nk = known_points()
    w, h = 480, 270
    s = w / 1280
    man = {int(pathlib.Path(m["imageAsset"]["localPath"]).stem): m for m in manifest()}
    # --- mushroom check, in 3D ---
    f1 = np.load(CASE / "frames_np" / "001.npz")
    rgb1 = f1["rgb"].astype(int)
    p1 = f1["pts"].reshape(rgb1.shape[0], rgb1.shape[1], 3)
    vv1, uu1 = np.mgrid[0:rgb1.shape[0], 0:rgb1.shape[1]]
    box1 = (uu1 * 4 >= 700) & (uu1 * 4 < 990) & (vv1 * 4 >= 80) & (vv1 * 4 < 200)  # his big teal cap, frame 001
    teal = box1 & (rgb1[..., 2] > rgb1[..., 0] + 25) & (rgb1[..., 1] > rgb1[..., 0] + 15) & (rgb1.sum(-1) > 200) & \
        (f1["conf"] >= gp.CONF_MIN) & np.isfinite(p1).all(-1)
    cap001 = p1[teal]
    rec4 = next(r for r in meta["frames"] if r["name"] == "R1-4")
    c2w4 = returned_c2w(rec4)
    O, d, rng, valid, (shp, _) = view_rays(src, rec4, c2w4, stride=4)
    H4, W4 = shp
    v4, u4 = np.mgrid[0:H4, 0:W4]
    r4 = rng.reshape(H4, W4)
    box4 = valid.reshape(H4, W4) & (u4 * 4 + 2 < 620) & (v4 * 4 + 2 >= 220) & (v4 * 4 + 2 < 560)  # R1-4 big cap
    cap4m = box4 & (r4 < np.percentile(r4[box4], 60))
    cap4 = (O + d * np.nan_to_num(rng)[:, None]).reshape(H4, W4, 3)[cap4m]
    dist = float(np.linalg.norm(cap4.mean(0) - cap001.mean(0)))
    u1, v1, z1 = project(cap001, c2w4, rec4["camera"]["intrinsics"])
    dr4 = read_depth(src / rec4["depth"])
    ins = np.isfinite(u1) & (u1 >= 0) & (u1 < 1280) & (v1 >= 0) & (v1 < 720)
    z4 = dr4[v1[ins].astype(int), u1[ins].astype(int)]
    near_his = np.linalg.norm(Pk - cap4.mean(0), axis=1) < 4
    fr_his, cnt_his = np.unique(Nk[near_his], return_counts=True)
    his_n = int(fr_his[np.argmax(cnt_his)]) if len(fr_his) else 1
    cls4 = np.load(src / "R1-4-free.npy")[cap4m]
    past = []
    for n in (5, 6, 7, 8):  # his frames that look at the place where the big cap stands
        fh = np.load(CASE / "frames_np" / f"{n:03d}.npz")
        uh, vh, zh = project(cap4, fh["c2w"], man[n]["camera"]["intrinsics"])
        okh = np.isfinite(uh) & (uh >= 0) & (uh < 1280) & (vh >= 0) & (vh < 720)
        dh = read_depth(WEB2 / man[n]["depth"]["depthAsset"]["localPath"])
        past.append(dh[vh[okh].astype(int), uh[okh].astype(int)] - zh[okh])
    past = np.concatenate(past)
    mush = dict(cap001_centre=cap001.mean(0).round(2).tolist(), cap001_points=int(len(cap001)),
                r1_4_cap_centre=cap4.mean(0).round(2).tolist(), r1_4_cap_range_m=float(np.median(r4[cap4m])),
                centre_distance_m=round(dist, 2),
                cap001_in_r1_4_px=[float(np.nanpercentile(u1[ins], 5)), float(np.nanpercentile(u1[ins], 95)),
                                   float(np.nanpercentile(v1[ins], 5)), float(np.nanpercentile(v1[ins], 95))],
                cap001_z_in_r1_4=float(np.nanmedian(z1[ins])), r1_4_depth_there=float(np.nanmedian(z4)),
                his_frames_look_past_cap_by_m=float(np.nanmedian(past)),
                r1_4_cap_classes=dict(agree=float((cls4 == 1).mean()), contra_free=float((cls4 == 2).mean()),
                                      contra_through=float((cls4 == 3).mean()), new=float((cls4 == 4).mean())),
                his_frames_within_4m=dict(zip(map(int, fr_his), map(int, cnt_his))), his_frame_shown=his_n)
    (src / "mushroom_check.json").write_text(json.dumps(mush, indent=1), encoding="utf-8")
    print(f"mushroom: R1-4 big cap at {mush['r1_4_cap_range_m']:.1f} m from its camera, centre "
          f"{mush['r1_4_cap_centre']}; frame 001's teal cap centre {mush['cap001_centre']} -> {dist:.1f} m apart. "
          f"001's cap projects into R1-4 at u {mush['cap001_in_r1_4_px'][0]:.0f}-{mush['cap001_in_r1_4_px'][1]:.0f}, "
          f"v {mush['cap001_in_r1_4_px'][2]:.0f}-{mush['cap001_in_r1_4_px'][3]:.0f}, z {mush['cap001_z_in_r1_4']:.1f} m; "
          f"R1-4 depth there {mush['r1_4_depth_there']:.1f} m. His frames 005-008 look past the big cap by "
          f"{mush['his_frames_look_past_cap_by_m']:.1f} m (median). R1-4 cap rays: agree {(cls4 == 1).mean() * 100:.0f} %, "
          f"seen through {(cls4 == 2).mean() * 100:.0f} %, through {(cls4 == 3).mean() * 100:.0f} %, new "
          f"{(cls4 == 4).mean() * 100:.0f} %")
    # --- picture ---
    rows = len(meta["frames"]) + 1
    img = Image.new("RGB", (20 + 3 * (w + 10), 92 + rows * (h + 52) + 22), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    dr.text((20, 10), "Раунд 1: ложатся ли новые кадры на ваши? Ваши точки поверх кадра World Labs", fill=(0, 0, 0),
            font=font(23, True))
    dr.text((20, 42), "слева кадр World Labs; в середине ваши точки (цвет ваших кадров) наполовину прозрачно поверх него, "
            "двоение = не совпало; справа проверка по пустому пространству:", fill=(60, 60, 60), font=font(15))
    x0 = 20
    for col, txt in ((FREE_COL[1], "совпало с вашей глубиной"), (FREE_COL[2], "стоит там, где ваши кадры видели насквозь"),
                     (FREE_COL[3], "луч прошёл сквозь вашу поверхность"), (FREE_COL[4], "новое: ваши кадры туда не смотрели"),
                     ((200, 200, 200), "World Labs не дал глубины")):
        dr.rectangle([x0, 68, x0 + 14, 82], fill=col)
        dr.text((x0 + 20, 66), txt, fill=(40, 40, 40), font=font(14))
        x0 += 30 + int(dr.textlength(txt, font=font(14)))
    for i, rec in enumerate(meta["frames"]):
        y = 92 + i * (h + 52)
        c2w = returned_c2w(rec)
        fx = float(rec["camera"]["intrinsics"]["fx"])
        im = np.asarray(Image.open(src / rec["image"]).convert("RGB").resize((w, h)), np.float64)
        dk, rgbk, _ = zbuffer(Pk, c2w[:3, :3], c2w[:3, 3], fx, w, h, Ck, Fk)
        kn = np.isfinite(dk)
        ov = im.copy()
        ov[kn] = 0.5 * im[kn] + 0.5 * rgbk[kn]
        cls = np.load(src / f"{rec['name']}-free.npy")
        tint = np.full(cls.shape + (3,), 200, np.uint8)
        for k, col in FREE_COL.items():
            tint[cls == k] = col
        tint = np.asarray(Image.fromarray(tint).resize((w, h), Image.NEAREST), np.float64)
        grey = im.mean(2, keepdims=True).repeat(3, 2)
        fc = 0.45 * grey + 0.55 * tint
        a = free[rec["name"]]
        ok = a["verdict"] == "agrees"
        dr.text((20, y + 4), f"{rec['name']}: {'принят' if ok else 'отброшен'} — из точек с глубиной совпало "
                f"{a['agree'] * 100:.0f} %, противоречит {a['contradict'] * 100:.0f} %, новое {a['new'] * 100:.0f} %; "
                f"противоречий {a['contra_ratio'] * 100:.0f} % от проверяемого (порог {thr * 100:.0f} %, подобран на ваших "
                f"кадрах); ваши точки покрывают {kn.mean() * 100:.0f} % кадра", fill=(20, 120, 40) if ok else (190, 30, 30),
                font=font(15, True))
        for j, arr in enumerate((im, ov, fc)):
            tile = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
            if rec["name"] == "R1-4" and j == 1:
                td = ImageDraw.Draw(tile)
                for uu, vv_ in zip(u1[ins][::3] * s, v1[ins][::3] * s):
                    td.point((float(uu), float(vv_)), fill=(255, 230, 0))
            img.paste(tile, (20 + j * (w + 10), y + 28))
    # mushroom row
    y = 92 + len(meta["frames"]) * (h + 52)
    dr.text((20, y + 4), f"Гриб R1-4: большой гриб в {mush['r1_4_cap_range_m']:.0f} м от камеры — не ваш бирюзовый гриб "
            f"кадра 001 (центры шляпок в {dist:.0f} м; ваш гриб — бирюзовая шляпка за ним, жёлтые точки).",
            fill=(0, 0, 0), font=font(15, True))
    dr.text((20, y + 24), f"Ваши кадры 005–008 смотрят сквозь место большого гриба и видят поверхность на "
            f"{mush['his_frames_look_past_cap_by_m']:.0f} м дальше: гриб стоит в пустоте, которую вы видели — R1-4 "
            f"отброшен по делу", fill=(0, 0, 0), font=font(15, True))
    y += 22
    t4 = Image.open(src / rec4["image"]).convert("RGB").resize((w, h))
    d4 = ImageDraw.Draw(t4)
    for uu, vv_ in zip(u1[ins] * s, v1[ins] * s):
        d4.point((float(uu), float(vv_)), fill=(255, 230, 0))
    ys, xs = np.nonzero(cap4m)
    d4.rectangle([xs.min() * 4 * s, ys.min() * 4 * s, xs.max() * 4 * s + 2, ys.max() * 4 * s + 2], outline=(255, 0, 200),
                 width=2)
    t1 = Image.open(WEB2 / man[1]["imageAsset"]["localPath"]).convert("RGB").resize((w, h))
    d1 = ImageDraw.Draw(t1)
    ys, xs = np.nonzero(teal)
    for xx, yy in zip(xs, ys):
        d1.point((xx * 4 * s, yy * 4 * s), fill=(255, 230, 0))
    th = Image.open(WEB2 / man[his_n]["imageAsset"]["localPath"]).convert("RGB").resize((w, h))
    dh = ImageDraw.Draw(th)
    fh = np.load(CASE / "frames_np" / f"{his_n:03d}.npz")
    uh, vh, zh = project(cap4, fh["c2w"], man[his_n]["camera"]["intrinsics"])
    for uu, vv_ in zip(uh * s, vh * s):
        if np.isfinite(uu):
            dh.point((float(uu), float(vv_)), fill=(255, 0, 200))
    for j, (tile, cap) in enumerate(((t4, "R1-4: жёлтые точки — ваш гриб 001, рамка — большой гриб"),
                                     (t1, "ваш кадр 001: жёлтое — шляпка бирюзового гриба"),
                                     (th, f"ваш кадр {his_n:03d}: где стоит большой гриб R1-4 (розовое)"))):
        img.paste(tile, (20 + j * (w + 10), y + 48))
        dr.text((20 + j * (w + 10), y + 26), cap, fill=(60, 60, 60), font=font(14))
    out = show / "r1_04_overlay.png"
    img.save(out)
    print(f"picture: {out}")


def stage_plan2(src, show, drop=()):
    from growth_show import Frame, arrow, cams_word, draw_trunk, font, marker, order_colour, snap_rgb, text_halo

    memguard.require_free("round-2 plan")
    G, z = load_world()
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    agr = {a["name"]: a for a in json.loads((src / "agreement.json").read_text(encoding="utf-8"))}
    fa = src / "free_agreement.json"
    free = json.loads(fa.read_text(encoding="utf-8")) if fa.exists() else None
    if free:  # S13c: the free-space verdict replaces the z-buffer one
        for s in free["real"]:
            agr[s["name"]] = {**agr[s["name"]], **{k: s[k] for k in ("agree", "contradict", "new", "contra_ratio",
                                                                     "valid_px", "verdict")}}
    plan = json.loads((OUT / "plan.json").read_text(encoding="utf-8"))
    res = json.loads((CASE / "growth.json").read_text(encoding="utf-8"))
    pre = PRESETS[PRESET]
    K = Known(G, z["L"], z["seen"], z["sky"])
    cams = trunk_cams(z)
    fused = []
    for rec, t in zip(meta["frames"], plan["targets"]):
        c2w = returned_c2w(rec)
        keep = agr[t["name"]]["verdict"] == "agrees" and t["name"] not in drop
        cams.append(dict(P=c2w[:3, 3], R=c2w[:3, :3], fx=float(rec["camera"]["intrinsics"]["fx"]), id=t["name"],
                         dropped=not keep))
        if not keep:
            continue
        # only rays with depth and confidence: World Labs leaves NaN (confidence 0) on surfaces it did not
        # estimate (R1-2's near rock); fusing those as misses to t_far would carve free space through the rock
        O, d, rng, valid, (_, cf) = view_rays(src, rec, c2w, stride=8)
        K.fuse(O[valid], d[valid], rng[valid], np.ones(int(valid.sum()), bool), cf[valid], S["t_far"])
        fused.append(t["name"])
    p = Plan(G, K, z["trunk_P"], z["trunk_R"], pre)
    n_front = p.update()
    cands = gp.candidates(p, K, True)
    picks = gp.select(cands, cams, pre, 0)
    acc = [c for c in cams if not c.get("dropped")]
    fxg = fx_of(S["hfov"])
    for v in picks:
        X = G.centre(v["known_lin"][:400]) if len(v["known_lin"]) else v["P"][None] - v["R"][:, 2][None] * 5
        cnt = gp.project_count(acc, X)
        v["parent"], v["parent_P"], v["X"] = acc[int(np.argmax(cnt))]["id"], acc[int(np.argmax(cnt))]["P"], X
    reqs = gp.group(picks, acc) if picks else []
    lo = sum(S["credits_per_slot"] * q["targets"] for q in reqs)
    hi = sum(S["credits_per_slot"] * (q["targets"] + q["context"]) for q in reqs)
    r2 = dict(fused=fused, dropped=[c["id"] for c in cams if c.get("dropped")], frontier_voxels=n_front,
              openings=p.openings, views=[dict(P=[round(float(x), 2) for x in v["P"]], yaw=round(v["yaw"], 1),
                                               pitch=round(v["pitch"], 1), k=round(v["k"], 3), gain=round(v["gain"], 3),
                                               parent=v["parent"], request=v["request"]) for v in picks],
              requests=reqs, credits_ge=[lo, hi], sent=False)
    if drop:
        (src / f"round2_plan-without-{'-'.join(drop)}.json").write_text(json.dumps(r2, indent=1), encoding="utf-8")
        print(f"alternative without {list(drop)}: {len(picks)} views, requests "
              f"{[(q['targets'], q['context']) for q in reqs]}, >= {lo}-{hi} credits")
        return
    (src / "round2_plan.json").write_text(json.dumps(r2, indent=1), encoding="utf-8")
    print(f"round 2 (not sent): {len(picks)} views k={[round(v['k'], 2) for v in picks]}, requests "
          f"{[(q['targets'], q['context']) for q in reqs]}, ≥ {lo}–{hi} credits; fused {fused}, frontier {n_front}")
    # ---- pictures ----
    show.mkdir(parents=True, exist_ok=True)
    tag = "" if src.name == "real" else f" [{src.name}]"
    by_n = {pathlib.Path(m["imageAsset"]["localPath"]).stem: m for m in manifest()}
    rows = []
    for rec, t in zip(meta["frames"], plan["targets"]):
        a = agr[t["name"]]
        new = Image.open(src / rec["image"]).convert("RGB").resize((608, 342))
        par = WEB2 / by_n[a["parent"]]["imageAsset"]["localPath"] if a["parent"] in by_n else None
        old = Image.open(par).convert("RGB").resize((608, 342)) if par else Image.new("RGB", (608, 342), (40, 40, 40))
        rows.append((t, a, new, old))
    sheet = Image.new("RGB", (40 + 2 * 620, 80 + len(rows) * 400), (255, 255, 255))
    dr_ = ImageDraw.Draw(sheet)
    dr_.text((20, 12), f"Раунд 1 на лабиринте: новые кадры World Labs и ваши кадры рядом{tag}", fill=(0, 0, 0),
             font=font(24, True))
    dr_.text((20, 46), "слева новый кадр, справа ваш кадр, с которым у него больше всего общей видимой части",
             fill=(60, 60, 60), font=font(16))
    for i, (t, a, new, old) in enumerate(rows):
        y = 80 + i * 400
        ok = a["verdict"] == "agrees"
        col = (20, 120, 40) if ok else (190, 30, 30)
        if free:
            dr_.text((20, y + 4), f"{t['name']}: {'принят' if ok else 'отброшен'} — из точек с глубиной совпало "
                     f"{a['agree'] * 100:.0f} %, противоречит {a['contradict'] * 100:.0f} %, новое {a['new'] * 100:.0f} % "
                     f"(противоречий {a['contra_ratio'] * 100:.0f} % при пороге {free['threshold'] * 100:.0f} %)", fill=col,
                     font=font(16, True))
            dr_.text((20, y + 26), f"известно по плану {t['k'] * 100:.0f} %; World Labs дал глубину на "
                     f"{a['valid_px'] * 100:.0f} % кадра", fill=(60, 60, 60), font=font(15))
        else:
            dr_.text((20, y + 4), f"{t['name']}: {'принят' if ok else 'отброшен'} — глубина совпала у "
                     f"{a['gate_share'] * 100:.0f} % общих точек (порог 50 %), в пределах 5 % у "
                     f"{a['within_5pct'] * 100:.0f} %, медиана расхождения {a['median_rel_err'] * 100:.1f} %", fill=col,
                     font=font(16, True))
            dr_.text((20, y + 26), f"известно по плану {t['k'] * 100:.0f} %, общая часть с вашими кадрами "
                     f"{a['overlap_share'] * 100:.0f} % кадра", fill=(60, 60, 60), font=font(15))
        dr_.text((20 + 620, y + 26), f"ваш кадр {a['parent']}", fill=(0, 0, 0), font=font(15, True))
        sheet.paste(new, (20, y + 48))
        sheet.paste(old, (20 + 620, y + 48))
    sheet.save(show / "r1_01_new_views.png")
    # top map: real state after round 1, round 1 in colour at its returned poses, round 2 as planned
    crop = res[PRESET]["crop"]
    fr = Frame(G, crop, z["trunk_P"], False, 1100)
    c0, c1 = np.array(crop["c0"]), np.array(crop["c1"])
    st = K.state.reshape(tuple(G.shape))[c0[0]:c1[0], c0[1]:c1[1], c0[2]:c1[2]]
    snap = np.stack([np.minimum((st == FREE).sum(2), 255), np.minimum((st == OCC).sum(2), 255)]).astype(np.uint8)
    img = Image.new("RGB", (30 + fr.W + 330, 120 + fr.H + 30), (255, 255, 255))
    img.paste(Image.fromarray(snap_rgb(snap)).resize((fr.W, fr.H)), (30, 120))
    d2 = ImageDraw.Draw(img)
    n_tot = len(meta["frames"]) + len(picks)
    for v in picks:
        (x, y), (x2, y2) = fr.px(v["P"], 30, 120)[0], fr.px(v["parent_P"], 30, 120)[0]
        d2.line([x, y, x2, y2], fill=(110, 110, 110), width=1)
    draw_trunk(d2, fr, z["trunk_P"], z["trunk_n"], 30, 120)
    for i, c in enumerate(cams[len(z["trunk_P"]):]):
        x, y = fr.px(c["P"], 30, 120)[0]
        fwd = -c["R"][:, 2]
        arrow(d2, x, y, fwd[0], -fwd[1], 22, order_colour(i, n_tot), 3)
        marker(d2, x, y, 8, order_colour(i, n_tot), True, c.get("dropped"))
        text_halo(d2, (x + 11, y - 6), c["id"], (0, 0, 0), font(15, True))
    for j, v in enumerate(picks):
        x, y = fr.px(v["P"], 30, 120)[0]
        col = order_colour(len(meta["frames"]) + j, n_tot)
        fwd = -v["R"][:, 2]
        arrow(d2, x, y, fwd[0], -fwd[1], 18, col, 3)
        marker(d2, x, y, 7, col, False)
        text_halo(d2, (x + 8, y - 20), "2", (0, 0, 0), font(15, True))
    d2.text((30, 12), f"Лабиринт после раунда 1{tag}: что вернул World Labs и куда идти в раунде 2", fill=(0, 0, 0),
            font=font(23, True))
    d2.text((30, 44), f"Раунд 1 ({cams_word(len(meta['frames']))}, кружки) стоит там, где World Labs вернул камеры; "
            f"раунд 2 ({cams_word(len(picks))}, квадраты) — план, не отправлен; ≥ {lo}–{hi} кредитов", fill=(30, 30, 30),
            font=font(16))
    d2.text((30, 68), "Фон: зелёное — открытое пространство по вашим кадрам и принятым кадрам раунда 1, серое — "
            "поверхности, белое — неизвестно", fill=(90, 90, 90), font=font(15))
    d2.text((30, 90), f"Принято {len(fused)} из {len(meta['frames'])} по проверке пустого пространства (r1_04); отброшенные перечёркнуты", fill=(150, 30, 30),
            font=font(15, True))
    yy = 130
    for q in reqs:
        d2.text((30 + fr.W + 20, yy), f"запрос раунда 2: {q['targets']} цели + {q['context']} контекст", fill=(0, 0, 0),
                font=font(15))
        yy += 22
    img.save(show / "r1_02_top_real.png")
    # depth agreement maps
    tiles = []
    for t in plan["targets"]:
        a = np.load(src / f"{t['name']}-agree.npz")["rel"]
        rgb = np.full(a.shape + (3,), 225, np.uint8)
        ok = np.isfinite(a)
        rgb[ok & (a <= 0.05)] = (40, 170, 60)
        rgb[ok & (a > 0.05) & (a <= 0.2)] = (245, 200, 40)
        rgb[ok & (a > 0.2)] = (210, 40, 30)
        tiles.append((t, Image.fromarray(rgb).resize((560, 315), Image.NEAREST)))
    am = Image.new("RGB", (40 + 2 * 580, 110 + 2 * 360), (255, 255, 255))
    d3 = ImageDraw.Draw(am)
    d3.text((20, 12), (f"Старая проверка по глубине{tag}: решение теперь по пустому пространству, см. r1_04" if free else
                       f"Совпадение глубины: кадр World Labs против глубины ваших кадров{tag}"), fill=(0, 0, 0),
            font=font(22, True))
    d3.text((20, 44), "зелёное — расхождение до 5 %, жёлтое — 5–20 %, красное — больше 20 %, серое — ваши кадры этого "
            "места не видели", fill=(60, 60, 60), font=font(15))
    for i, (t, tile) in enumerate(tiles):
        x, y = 20 + (i % 2) * 580, 80 + (i // 2) * 360
        a = agr[t["name"]]
        am.paste(tile, (x, y + 26))
        d3.text((x, y + 2), f"{t['name']}: в пределах 5 % {a['within_5pct'] * 100:.0f} %, общая часть "
                f"{a['overlap_share'] * 100:.0f} % кадра — {'принят' if a['verdict'] == 'agrees' else 'отброшен'}",
                fill=(0, 0, 0), font=font(15, True))
    am.save(show / "r1_03_agreement.png")
    print(f"pictures: {show / 'r1_01_new_views.png'}, {show / 'r1_02_top_real.png'}, {show / 'r1_03_agreement.png'}")


def stage_selftest():
    """Checks the agreement maths on real World Labs output: four of his own frames (their image, depth and pose as
    the web app got them) play the returned views, each compared with the fused depth of the other 13 frames.
    ``selftest_good`` should agree; ``selftest_bad`` (same frames, depth x 1.15) must not. Then plan2 on the good set."""
    man = manifest()
    by_n = {int(pathlib.Path(m["imageAsset"]["localPath"]).stem): m for m in man}
    picks = [4, 8, 12, 16]
    for name, scale in (("selftest_good", 1.0), ("selftest_bad", 1.15)):
        dst = OUT / name
        dst.mkdir(parents=True, exist_ok=True)
        frames = []
        for i, n in enumerate(picks):
            m = by_n[n]
            nm = f"R1-{i + 1}"
            shutil.copyfile(WEB2 / m["imageAsset"]["localPath"], dst / f"{nm}.jpg")
            d = read_depth(WEB2 / m["depth"]["depthAsset"]["localPath"]).astype(np.float32) * scale
            write_depth(dst / f"{nm}-depth.exr", d)
            shutil.copyfile(WEB2 / m["depth"]["confidenceAsset"]["localPath"], dst / f"{nm}-confidence.png")
            frames.append(dict(name=nm, camera=m["camera"], image=f"{nm}.jpg", depth=f"{nm}-depth.exr",
                               confidence=f"{nm}-confidence.png", his_frame=n))
        (dst / "frames.json").write_text(json.dumps(dict(op_id=name, frames=frames, exclude=picks), indent=1),
                                         encoding="utf-8")
        print(f"--- {name}: his frames {picks} as returned views, depth x {scale}")
        stage_agree(dst)
    stage_plan2(OUT / "selftest_good", OUT / "selftest_good" / "show")


# ---------------------------------------------------------------------------------------------------------------
def stage_blend():
    from gigasplat.blender.run import run_script
    from growth_show import order_colour

    G, z = load_world()
    plan = json.loads((OUT / "plan.json").read_text(encoding="utf-8"))
    res = json.loads((CASE / "growth.json").read_text(encoding="utf-8"))
    n_views = res[PRESET]["totals"]["views"]
    Pk, Ck, _, _ = known_points()
    rng = np.random.default_rng(0)
    keep = rng.choice(len(Pk), size=min(len(Pk), 100_000), replace=False)
    cams = [dict(name=t["name"], c2w=t["c2w_blender"], rgb=[c / 255 for c in order_colour(t["order"], n_views)])
            for t in plan["targets"]]
    trunk = [dict(name=f"{int(n):03d}", c2w=np.vstack([np.hstack([R, P[:, None]]), [0, 0, 0, 1]]).tolist())
             for n, P, R in zip(z["trunk_n"], z["trunk_P"], z["trunk_R"])]
    np.savez(OUT / "blend_points.npz", pos=Pk[keep].astype(np.float32), rgb=Ck[keep].astype(np.uint8))
    args = dict(points=str((OUT / "blend_points.npz").resolve()), path=z["trunk_P"].tolist(), cams=cams, trunk=trunk,
                lens_mm=float(fx_of(S["hfov"])) * 36.0 / gp.W_IMG, blend=str((OUT / "round1_view.blend").resolve()))
    r = run_script(HERE / "round1_blend.py", args, OUT / "blender_logs", timeout_s=600)
    print(f"blend: {r.get('blend')} ({r.get('points')} points, {r.get('cameras')} cameras, {r.get('seconds')} s)")



# ---------------------------------------------------------------------------------------------------------------
# S13d: every round's result in the Studio window
STUDIO_WORK = BASE / "studio"  # the one Studio window this lane keeps open (bridge pointer in STUDIO_WORK/bridge)
ROUND_RGB = {1: (40, 120, 235), 2: (245, 150, 20), 3: (40, 170, 80), 4: (150, 60, 200)}
DROP_RGB = np.array([230, 40, 40], float)
MAX_POINTS = 2_000_000  # the brief's cap for one scene
# The Studio window runs under a 3 GB memory guard. Round 1's window (1,053,020 points as triangles) peaked at 2.83 GB
# while loading (about 2.4 KB a point), so a scene keeps to 0.9 M points (about 2.5 GB): the walk is thinned at random
# (fixed seed) to make room for the views.
STUDIO_POINTS = 900_000
VIEW_STRIDE = 4  # returned depth every 4th pixel: <= 57,600 points per view


def round_dir(n):
    return BASE / f"round{n}" / "real"


def facing_tris(X, right, up, r):
    """One triangle per point, facing its source camera (corners at 90, 210, 330 degrees, circumradius r)."""
    ang = np.radians([90.0, 210.0, 330.0])
    offs = np.cos(ang)[None, :, None] * right[:, None, :] + np.sin(ang)[None, :, None] * up[:, None, :]
    return (X[:, None, :] + r[:, None, None] * offs).astype(np.float32)


def view_points(src, rec, c2w, kept, stride=VIEW_STRIDE):
    """Returned depth (finite, confidence >= CONF_MIN) as camera-facing triangles in the image colours."""
    O, d, rng, valid, (shp, _) = view_rays(src, rec, c2w, stride=stride)
    im = np.asarray(Image.open(src / rec["image"]).convert("RGB"))
    vv, uu = np.mgrid[stride // 2:im.shape[0]:stride, stride // 2:im.shape[1]:stride]
    rgb = im[vv, uu].reshape(-1, 3)[valid].astype(float)
    if not kept:
        rgb = 0.45 * rgb + 0.55 * DROP_RGB
    X = O[valid] + d[valid] * rng[valid, None]
    r = np.clip(0.8 * rng[valid] * stride / float(rec["camera"]["intrinsics"]["fx"]), 0.03, 2.0)
    n = len(X)
    return facing_tris(X, np.broadcast_to(c2w[:3, 0], (n, 3)), np.broadcast_to(c2w[:3, 1], (n, 3)), r), \
        rgb.round().astype(np.uint8)


def verdicts(n, src=None):
    fa = (src or round_dir(n)) / "free_agreement.json"
    if not fa.exists():
        raise SystemExit(f"round {n}: no free_agreement.json in {fa.parent}; run the agreement check first")
    return {s["name"]: s["verdict"] == "agrees" for s in json.loads(fa.read_text(encoding="utf-8"))["real"]}


def stage_result_blend(upto, open_window=True, srcs=None, out_dir=None, shot=None, name=None, planned=None):
    """Write <out_dir>/round<upto>_result.blend (walk, rounds 1..upto kept and dropped; default out_dir
    work/growth/round<upto>) headless, then open it in the Studio window in place of the one before. ``srcs`` maps a
    round to the folder of its returned frames (default work/growth/round<n>/real; the rehearsal passes its mock folder).
    ``planned`` (S13f): dict(n, views=[dict(name, c2w, marker_rgb)]) of the next round's planned cameras, drawn in
    their own collection before the send; ``name`` replaces the file's stem."""
    from gigasplat.blender.run import run_script

    memguard.require_free("round result points")
    srcs = {n: (srcs or {}).get(n, round_dir(n)) for n in range(1, upto + 1)}
    out_dir = pathlib.Path(out_dir or BASE / f"round{upto}")
    G, z = load_world()
    tmp = out_dir / "blend_points"
    tmp.mkdir(parents=True, exist_ok=True)
    total = 0
    rounds, cam_P = [], [z["trunk_P"]]
    for n in range(1, upto + 1):
        src = srcs[n]
        keep = verdicts(n, src)
        meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
        views = []
        for rec in meta["frames"]:
            c2w = returned_c2w(rec)
            k = keep[rec["name"]]
            tri, rgb = view_points(src, rec, c2w, k)
            fn = tmp / f"{rec['name']}.npz"
            np.savez(fn, tri=tri, rgb=rgb)
            total += len(rgb)
            views.append(dict(name=rec["name"], c2w=c2w.tolist(), kept=k, points=str(fn.resolve()),
                              marker_rgb=list(ROUND_RGB.get(n, (90, 90, 90)) if k else (220, 30, 30))))
            cam_P.append(c2w[None, :3, 3])
        rounds.append(dict(n=n, views=views))
    P, C, F, N = known_points()
    n_all = len(P)
    walk_n = min(len(P), STUDIO_POINTS - total)
    if walk_n < 0.25 * len(P):
        raise SystemExit(f"the views alone take {total} points; no room for the walk under {STUDIO_POINTS}")
    sel = np.sort(np.random.default_rng(0).choice(len(P), walk_n, replace=False)) if walk_n < len(P) else slice(None)
    P, C, F, N = P[sel], C[sel], F[sel], N[sel]
    Rs = {int(fn.stem): np.load(fn)["c2w"][:3, :3] for fn in (CASE / "frames_np").glob("*.npz")}
    right = np.stack([Rs[int(k)][:, 0] for k in N])
    up = np.stack([Rs[int(k)][:, 1] for k in N])
    np.savez(tmp / "walk.npz", tri=facing_tris(P, right, up, np.clip(0.8 * F, 0.03, 2.0)), rgb=C.astype(np.uint8))
    del right, up
    total += len(P)
    print(f"scene: walk {len(P)} of {n_all} points, views {total - len(P)}, total {total} (Studio budget "
          f"{STUDIO_POINTS}, cap {MAX_POINTS})")
    if total > min(MAX_POINTS, STUDIO_POINTS):
        raise SystemExit(f"{total} points > {min(MAX_POINTS, STUDIO_POINTS)}")
    if planned:
        cam_P += [np.asarray(v["c2w"])[None, :3, 3] for v in planned["views"]]
    cp = np.concatenate(cam_P)
    lo, hi = cp.min(0), cp.max(0)
    view = dict(centre=((lo + hi) / 2).tolist(), distance=float(max(hi[:2] - lo[:2]) / 2 * 2.6 + 25),
                euler=[0.85, 0.0, 0.35])
    trunk = [dict(name=f"{int(n):03d}", c2w=np.vstack([np.hstack([R, P_[:, None]]), [0, 0, 0, 1]]).tolist())
             for n, P_, R in zip(z["trunk_n"], z["trunk_P"], z["trunk_R"])]
    blend = (out_dir / f"{name or f'round{upto}_result'}.blend").resolve()
    args = dict(walk=str((tmp / "walk.npz").resolve()), path=z["trunk_P"].tolist(), trunk=trunk, rounds=rounds,
                planned=planned,
                lens_mm=float(fx_of(S["hfov"])) * 36.0 / gp.W_IMG, blend=str(blend), view=view)
    (out_dir / "result_view.json").write_text(json.dumps(view), encoding="utf-8")
    r = run_script(HERE / "round_result_blend.py", args, out_dir / "blender_logs", timeout_s=900,
                   tag=name or f"round{upto}_result")
    print(f"blend: {r.get('blend')} ({r.get('points')} points, {r.get('cameras')} cameras, {r.get('seconds')} s)")
    if open_window:
        studio_open(blend, view, shot or SHOW / f"r{upto}_05_blender.png")
    return blend


def _alive(pid):
    import subprocess

    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    return "blender" in out.stdout.lower()


def _bridge(work, *args, stdin=None, timeout=120):
    import subprocess

    return subprocess.run([sys.executable, "-m", "gigasplat", "blender", *args, "--work", str(work)], input=stdin,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          cwd=str(ROOT))


def close_window(work):
    """Quit the Studio window whose bridge lives in ``work`` (only our own windows: their pointer is in our work)."""
    import time

    cur = pathlib.Path(work) / "bridge" / "current.json"
    if not cur.exists():
        return None
    pid = json.loads(cur.read_text(encoding="utf-8"))["pid"]
    if not _alive(pid):
        return None
    try:
        _bridge(work, "exec", "-", stdin="import bpy\nbpy.ops.wm.quit_blender()\n", timeout=30)
    except Exception:  # noqa: BLE001 - the window goes away while the call waits
        pass
    for _ in range(60):
        if not _alive(pid):
            print(f"closed the Studio window pid {pid} ({work})")
            return pid
        time.sleep(0.5)
    raise SystemExit(f"Studio window pid {pid} did not close")


VIEW_EXEC = """import mathutils
space.shading.type = "SOLID"
space.shading.color_type = "VERTEX"
space.shading.light = "FLAT"
space.clip_start, space.clip_end = 0.1, 5000.0
space.overlay.show_floor = False
rv3d.view_perspective = "PERSP"
rv3d.view_location = {centre}
rv3d.view_distance = {distance}
rv3d.view_rotation = mathutils.Euler({euler}, "XYZ").to_quaternion()
print(len(bpy.data.objects), "objects")
"""


def studio_open(blend, view, shot):
    """Close our Studio windows, open ``blend`` in a new one (memory guard 3 GB), frame it, take a full-window shot."""
    import re
    import subprocess
    import time

    for w in (STUDIO_WORK, OUT / "studio"):
        close_window(w)
    memguard.require_free("Studio window")
    # no tight hard limit for a window (it crashed Blender in the graphics driver): backstop + watchdog in launch.py
    r = subprocess.run([sys.executable, "-m", "gigasplat", "studio", "--blend", str(blend), "--work", str(STUDIO_WORK)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=str(ROOT), timeout=120)
    m = re.search(r"pid (\d+)", r.stdout)
    if not m:
        raise SystemExit(f"Studio did not start: {r.stdout} {r.stderr}")
    pid = int(m.group(1))
    cur = STUDIO_WORK / "bridge" / "current.json"
    for _ in range(240):
        time.sleep(0.5)
        if not _alive(pid):
            raise SystemExit(f"Studio window pid {pid} exited; see {STUDIO_WORK / 'studio.log'}")
        if cur.exists() and json.loads(cur.read_text(encoding="utf-8")).get("pid") == pid:
            break
    else:
        raise SystemExit("the Studio bridge did not come up in 120 s")
    res = _bridge(STUDIO_WORK, "exec", "-", stdin=VIEW_EXEC.format(**view))
    time.sleep(1.0)
    _bridge(STUDIO_WORK, "shot", str(pathlib.Path(shot).resolve()))
    print(f"Studio window pid {pid}: {blend.name}; view set ({res.stdout.strip()[-60:]}); shot {shot}")
    return pid

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["build", "mock", "rehearse", "blend", "send", "agree", "plan2", "selftest", "freecheck", "kcheck", "overlay", "result-blend"])
    ap.add_argument("--src", default="real", help="folder under work/growth/round1 with the returned frames")
    ap.add_argument("--paid-send", action="store_true", help="send: actually POST (the one approved paid request)")
    ap.add_argument("--upto", type=int, default=1, help="result-blend: rounds 1..upto")
    ap.add_argument("--no-window", action="store_true", help="result-blend: write the .blend headless, open nothing")
    ap.add_argument("--drop", nargs="*", default=[], help="plan2: also drop these kept views (alternative forecast, no pictures)")
    a = ap.parse_args()
    if a.stage == "build":
        stage_build()
    elif a.stage == "mock":
        stage_mock()
    elif a.stage == "rehearse":
        stage_rehearse()
    elif a.stage == "blend":
        stage_blend()
    elif a.stage == "send":
        stage_send(a.paid_send)
        if a.paid_send:
            stage_agree(OUT / "real")
            stage_plan2(OUT / "real", SHOW)
    elif a.stage == "agree":
        stage_agree(OUT / a.src)
    elif a.stage == "plan2":
        stage_plan2(OUT / a.src, SHOW if a.src == "real" else OUT / a.src / "show", tuple(a.drop))
    elif a.stage == "selftest":
        stage_selftest()
    elif a.stage == "freecheck":
        stage_freecheck()
    elif a.stage == "kcheck":
        stage_kcheck()
    elif a.stage == "overlay":
        stage_overlay(SHOW)
    elif a.stage == "result-blend":
        stage_result_blend(a.upto, not a.no_window)
