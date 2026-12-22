"""T2a (lane T, test bed): the PAID generation run of the six plan variants on World Labs Atlas.

One atlasGenerate per exported request (``work/t_bed/plans/t2_requests.json``), in the export's order inside each
variant, variants in the order A, E, C, D, D-wide, B; ``returnDepth: true``, 1280x720 targets, ``enhancePrompt:
false``, one seed, no prompt. Context of request k = the photo (its depth and camera from the scan render, as every
variant shares) + up to 10 generated views of earlier requests of the SAME variant, ranked by overlap with request
k's targets (their returned depth back-projected into the targets' frusta; views with no overlap are left out).

Frames: the export's cameras are rub c2w in the scan's z-up frame; Atlas's world is y-up (convert.py), so every
camera goes out as ``A4.T @ c2w`` (growth rounds 1-2 did the same) and the returned cameras are kept as returned,
plus ``c2w_grid = A4 @ c2w`` for the comparison stage.

Cost guard: Atlas has no free balance call (billing.md: balance and usage live only in the signed-in platform),
so the 6,200-credit ceiling is held against the unknown-price rule, 40 credits per slot (targets + context), the
same estimate the journal's budget guard uses. A request that would take that bound over the ceiling is not sent.

    plan                          free, no network: the bound per request and variant, where the ceiling stops
    rehearse                      the whole path on the mock transport with a dummy key (work/t_bed/t2_mock), twice
    send [--paid-send]            the paid run; resumes from state.json and the journal, never re-POSTs a done step
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from gigasplat.api import convert  # noqa: E402
from gigasplat.api import models as M  # noqa: E402
from gigasplat.api.assets import AssetCache, LocalAsset  # noqa: E402
from gigasplat.geometry.exr import read_depth, write_depth  # noqa: E402
from gigasplat.jobs import journal as J  # noqa: E402
from gigasplat.jobs.budget import BudgetGuard  # noqa: E402
from gigasplat.jobs.prices import api_data, quote  # noqa: E402

EXPORT = ROOT / "work" / "t_bed" / "plans" / "t2_requests.json"
PHOTO_DEPTH = ROOT / "work" / "t_bed" / "photo" / "photo_depth.npy"
OUT = ROOT / "work" / "t_bed" / "t2"
MOCK_OUT = ROOT / "work" / "t_bed" / "t2_mock"
ORDER = ("A", "E", "C", "D", "D-wide", "B")
CEILING = 6200.0
PROFILE, KEY_ENV = "maze2", os.environ.get("GIGASPLAT_KEY_ENV", "")  # name of the variable that holds the key; unset = no paid call
ACCOUNT = os.environ.get("GIGASPLAT_T2A_ACCOUNT", "")  # ownerId of round 2's operation; unset = send refuses
ROUND2_OP = "0e565a2ed5dc4e24b5230fdad55d655e"
SEED = 59
MAX_GEN = 10  # generated context views per request; + the photo = 11, the returnDepth context limit
ONE_POS_M = 1.0  # a request whose cameras all lie within this of each other is not sent (depth needs 2 centres)
A4 = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)  # p_grid (z up) = A4 @ p_api (y up)
BALANCE_NOTE = ("no free balance call: the OpenAPI has none and billing.md puts balance and usage in the signed-in "
                "platform only; the ceiling is held against the unknown-price bound (40 credits per slot)")
COUNTED = ("submitting", "submitted", "done", "failed")


def rel(p):
    return pathlib.Path(p).resolve().relative_to(ROOT).as_posix()


# ------------------------------------------------------------------------------------------------ cameras
def grid_to_api(cam):
    """An export camera (rub c2w in the scan's z-up frame) -> an Atlas pinhole dict in the y-up API world."""
    fr = convert.c2w_to_frame(A4.T @ convert.frame_to_c2w(cam["extrinsics"]))
    return {"extrinsics": fr.model_dump(mode="json"), "intrinsics": dict(cam["intrinsics"])}


def c2w_of(pin):
    return convert.frame_to_c2w(pin["extrinsics"])


def cloud(depth_path, pin):
    """World points (API frame) of a frame's depth, about 80 x 45 samples."""
    z = read_depth(ROOT / depth_path)
    h, w = z.shape
    it = pin["intrinsics"]
    step = max(1, h // 45)
    vs, us = np.mgrid[step // 2:h:step, step // 2:w:step]
    zz = z[vs, us]
    ok = np.isfinite(zz) & (zz > 0)
    u = (us[ok] + 0.5) * it["width"] / w
    v = (vs[ok] + 0.5) * it["height"] / h
    zz = zz[ok]
    pc = np.stack([(u - it["cx"]) / it["fx"] * zz, -(v - it["cy"]) / it["fy"] * zz, -zz], 1)
    c = c2w_of(pin)
    return pc @ c[:3, :3].T + c[:3, 3]


def seen_share(pts, pin):
    if not len(pts):
        return 0.0
    c, it = c2w_of(pin), pin["intrinsics"]
    pc = (pts - c[:3, 3]) @ c[:3, :3]
    z = -pc[:, 2]
    ok = z > 0.05
    u = it["cx"] + it["fx"] * pc[ok, 0] / z[ok]
    v = it["cy"] - it["fy"] * pc[ok, 1] / z[ok]
    return float(((u >= 0) & (u < it["width"]) & (v >= 0) & (v < it["height"])).sum() / len(pts))


_CLOUDS: dict = {}


def rank(frames, targets):
    """Earlier generated views ranked by overlap with the request's targets: the mean share of a view's depth
    points that fall inside each target's frustum (occlusion ignored)."""
    out = []
    for f in frames:
        if not f.get("depth"):
            continue
        if f["depth"] not in _CLOUDS:
            _CLOUDS[f["depth"]] = cloud(f["depth"], f["camera"])
        pts = _CLOUDS[f["depth"]]
        out.append((f, float(np.mean([seen_share(pts, t) for t in targets]))))
    return sorted(out, key=lambda x: -x[1])


def match(returned, sent):
    """Returned frame i -> sent target index (position + rotation); and whether Atlas kept the order."""
    def cost(a, b):
        ca, cb = c2w_of(a), c2w_of(b)
        ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(ca[:3, :3].T @ cb[:3, :3]) - 1) / 2))))
        return float(np.linalg.norm(ca[:3, 3] - cb[:3, 3])) + ang / 100.0
    C = np.array([[cost(r, s) for s in sent] for r in returned])
    if len(returned) == len(sent) and np.all(np.diag(C) < 0.02):
        return list(range(len(sent))), True, float(np.diag(C).max())
    idx, used = [], set()
    for i in range(len(returned)):
        j = min((j for j in range(len(sent)) if j not in used), key=lambda j: C[i, j])
        used.add(j)
        idx.append(j)
    return idx, False, float(max(C[i, j] for i, j in enumerate(idx)))


# ------------------------------------------------------------------------------------------------ state
class Run:
    def __init__(self, out):
        self.out = pathlib.Path(out)
        self.path = self.out / "state.json"
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.state = dict(ceiling=CEILING, profile=PROFILE, seed=SEED, account=ACCOUNT, balance=BALANCE_NOTE,
                              order=list(ORDER), variants={})

    def save(self):
        self.out.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def ent(self, V, k):
        return self.state["variants"].setdefault(V, {}).setdefault(str(k), {})

    def bound_spent(self):
        return sum(e.get("bound", 0.0) for v in self.state["variants"].values() for e in v.values()
                   if e.get("status") in COUNTED)

    def earlier(self, V, k):
        ents = sorted(self.state["variants"].get(V, {}).items(), key=lambda x: int(x[0]))
        return [f for kk, e in ents if int(kk) < k and e.get("status") == "done" for f in e["frames"]]


def photo_frame(run, export):
    exr = run.out / "photo" / "photo-depth.exr"
    if not exr.exists():
        write_depth(exr, np.load(PHOTO_DEPTH))
    return dict(name="photo", image=export["photo"]["image"], depth=rel(exr), confidence=None,
                camera=grid_to_api(export["photo"]["camera"]))


# ------------------------------------------------------------------------------------------------ one request
def ctx_entry(client, f):
    def aid(p):
        return {"assetId": client.upload(LocalAsset.from_path(ROOT / p))}
    depth = {"depthAsset": aid(f["depth"])}
    if f.get("confidence"):
        depth["confidenceAsset"] = aid(f["confidence"])
    return {"imageAsset": aid(f["image"]), "camera": f["camera"], "depth": depth}


def check_limits(body):
    lim = api_data()["limits"]
    n_t, n_c = len(body["targetCameras"]), len(body["contextFrames"])
    if n_t > lim["generate_depth_max_targets"] or n_c > lim["generate_depth_max_context"]:
        raise SystemExit(f"limits: {n_t} targets / {n_c} context over {lim['generate_depth_max_targets']} / "
                         f"{lim['generate_depth_max_context']}")
    bad = list(lim["generate_depth_forbidden_resolution"])
    if any([c["intrinsics"]["width"], c["intrinsics"]["height"]] == bad for c in body["targetCameras"]):
        raise SystemExit(f"limits: {bad} is rejected with returnDepth")


def build(run, client, V, r, photo):
    k = r["request"]
    tg = [grid_to_api(t["camera"]) for t in r["targets"]]
    ranked = rank(run.earlier(V, k), tg)
    chosen = [(f, s) for f, s in ranked if s > 0][:MAX_GEN]
    ctx = [photo] + [f for f, _ in chosen]
    P = np.array([f["camera"]["extrinsics"]["position"] for f in ctx] + [t["extrinsics"]["position"] for t in tg])
    spread = float(np.linalg.norm(P[:, None] - P[None], axis=2).max())
    slots = len(tg) + len(ctx)
    q = quote("atlasGenerate", backend="atlas", targets=len(tg), slots=slots, return_depth=True)
    meta = dict(variant=V, request=k, targets=[t["frame"] for t in r["targets"]],
                context_only=[bool(t["context_only"]) for t in r["targets"]], context=[f["name"] for f in ctx],
                overlap={f["name"]: round(s, 4) for f, s in ranked}, slots=slots, bound=q.credits,
                bound_display=q.display(), price_known=q.known, camera_spread_m=round(spread, 3), sent_cameras=tg)
    return meta, ctx, tg


def do_request(run, client, journal, guard, V, r, photo, real):
    from gigasplat.api.client import RunStopped

    k = r["request"]
    e = run.ent(V, k)
    d = run.out / V / f"req{k}"
    if e.get("status") == "done":
        return "done"
    if e.get("status") in ("failed", "rejected", "one_position", "stopped", "foreign_account"):
        print(f"{V} req{k}: {e['status']} earlier ({e.get('error')}); not resent")
        return e["status"]
    t0 = time.time()
    if e.get("status") in ("submitting", "submitted") and (d / "request_meta.json").exists():
        meta = json.loads((d / "request_meta.json").read_text(encoding="utf-8"))  # resume: same body, no new POST
        body = json.loads((d / "request.json").read_text(encoding="utf-8"))
    else:
        meta, ctx, tg = build(run, client, V, r, photo)
        common = dict(slots=meta["slots"], bound=meta["bound"], context=meta["context"], targets=meta["targets"])
        if meta["camera_spread_m"] < ONE_POS_M:
            e.update(status="one_position", **common)
            run.save()
            print(f"{V} req{k}: all cameras within {meta['camera_spread_m']} m: rejected for depth, NOT sent")
            return "one_position"
        if run.bound_spent() + meta["bound"] > CEILING:
            e.update(status="held_ceiling", **common)
            run.save()
            print(f"{V} req{k}: bound {run.bound_spent():g} + {meta['bound']:g} > ceiling {CEILING:g}: NOT sent")
            return "ceiling"
        body = M.body(M.AtlasGenerateRequest.model_validate(dict(
            contextFrames=[ctx_entry(client, f) for f in ctx], targetCameras=tg, enhancePrompt=False,
            returnDepth=True, modelParameters={"seed": SEED})))
        check_limits(body)
        meta["asset_hashes"] = {a: client.asset_hashes[a] for a in _asset_ids(body)}
        d.mkdir(parents=True, exist_ok=True)
        (d / "request.json").write_text(json.dumps(body, indent=1), encoding="utf-8")
        (d / "request_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        e.clear()
        e.update(status="submitting", op_id=None, **common)
        run.save()
    req = J.TaskRequest(project="gigasplat-testbed", scene="kitchen2-t2", level=k, request_id=f"t2-{V}-req{k}",
                        task="atlasGenerate", body=body, credits_est=meta["bound"], price_known=meta["price_known"],
                        profile=PROFILE, backend="atlas", asset_hashes=meta["asset_hashes"], step=f"t2/{V}/req{k}")
    orig = client.submit

    def submit(task, b, key):
        op = orig(task, b, key)
        e.update(status="submitted", op_id=op)
        run.save()
        return op
    client.submit = submit
    try:
        res = client.run_task(journal, req, guard)
    except RunStopped as exc:
        e.update(status="stopped", journal_state=exc.line.get("state"), error=exc.line.get("error_code"),
                 detail=(exc.line.get("error_detail") or "")[:300])
        run.save()
        print(f"{V} req{k}: run stopped ({e['error']}): {e['detail']}")
        return "stopped"
    finally:
        client.submit = orig
    line = res.line
    e.update(op_id=line.get("op_id") or e.get("op_id"), journal_state=line["state"])
    if not res.succeeded:
        e.update(status="failed" if line.get("op_id") else "rejected", error=line.get("error_code"),
                 detail=(line.get("error_detail") or "")[:300])
        run.save()
        print(f"{V} req{k}: {e['status']} {e['error']} {e['detail']}")
        return e["status"]
    raw = client._call("operations.get", operation=line["op_id"])  # free; the operation exactly as returned
    (d / "operation.json").write_text(json.dumps(raw, indent=1), encoding="utf-8")
    if real and raw.get("ownerId") != ACCOUNT:
        e.update(status="foreign_account", error=f"ownerId {raw.get('ownerId')}")
        run.save()
        print(f"{V} req{k}: charged to another account ({raw.get('ownerId')}); stop")
        return "foreign_account"
    resp = M.AtlasGenerateResponse.model_validate(raw["response"])
    rets = [fr.camera.model_dump(mode="json") for fr in resp.frames or []]
    idx, kept, worst = match(rets, meta["sent_cameras"])
    recs = []
    for fr, j, cam in zip(resp.frames or [], idx, rets):
        name = meta["targets"][j]
        img = client.download(fr.imageAsset, d / f"{name}.img")
        head = img.read_bytes()[:4]
        ext = ".png" if head.startswith(b"\x89PNG") else ".webp" if head == b"RIFF" else ".jpg"
        img = img.replace(img.with_suffix(ext))
        rec = dict(name=name, request=k, context_only=meta["context_only"][j], image=rel(img), depth=None,
                   confidence=None, camera=cam, sent=meta["sent_cameras"][j],
                   c2w_grid=(A4 @ c2w_of(cam)).tolist())
        if fr.depth is not None:
            rec["depth"] = rel(client.download(fr.depth.depthAsset, d / f"{name}-depth.exr"))
            if getattr(fr.depth, "confidenceAsset", None) is not None:
                rec["confidence"] = rel(client.download(fr.depth.confidenceAsset, d / f"{name}-confidence.png"))
        recs.append(rec)
    (d / "frames.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")
    e.update(status="done", frames=recs, order_kept=kept, pose_worst=round(worst, 4), n_frames=len(recs),
             n_depth=sum(1 for x in recs if x["depth"]), seconds=round(time.time() - t0, 1),
             files=sorted(p.name for p in d.iterdir()))
    run.save()
    print(f"{V} req{k}: done op {e['op_id'][:8]} {len(recs)}/{len(meta['targets'])} frames "
          f"({e['n_depth']} with depth), ctx {len(meta['context'])}, slots {meta['slots']}, bound {meta['bound']:g}, "
          f"spent bound {run.bound_spent():g}, order kept {kept}, {e['seconds']} s", flush=True)
    return "done"


def _asset_ids(body):
    out = []

    def walk(x):
        if isinstance(x, dict):
            if "assetId" in x and x["assetId"]:
                out.append(x["assetId"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(body)
    return list(dict.fromkeys(out))


def contact(run, V):
    recs = [f for _, e in sorted(run.state["variants"].get(V, {}).items(), key=lambda x: int(x[0]))
            if e.get("status") == "done" for f in e["frames"]]
    if not recs:
        return None
    cols, tw, th, lh = 4, 320, 180, 16
    sheet = Image.new("RGB", (cols * tw, math.ceil(len(recs) / cols) * (th + lh)), "white")
    dr = ImageDraw.Draw(sheet)
    for i, f in enumerate(recs):
        x, y = (i % cols) * tw, (i // cols) * (th + lh)
        sheet.paste(Image.open(ROOT / f["image"]).convert("RGB").resize((tw, th)), (x, y + lh))
        dr.text((x + 3, y + 2), f"req{f['request']} {f['name']}" + (" (ctx only)" if f["context_only"] else ""),
                fill="black")
    p = run.out / V / "contact.png"
    sheet.save(p)
    return p


def run_all(run, client, journal_path, variants, real):
    export = json.loads(EXPORT.read_text(encoding="utf-8"))
    photo = photo_frame(run, export)
    journal = J.Journal(journal_path)
    client.settle_submitted(journal)
    guard = BudgetGuard.for_backend("atlas", CEILING, profile=PROFILE)
    for V in variants:
        for r in export["variants"][V]["requests"]:
            st = do_request(run, client, journal, guard, V, r, photo, real)
            if st != "done":
                contact(run, V)
                print(f"stopped at {V} req{r['request']}: {st}; spent bound {run.bound_spent():g}")
                return st
        p = contact(run, V)
        print(f"variant {V} done: contact sheet {rel(p) if p else '-'}; spent bound {run.bound_spent():g}", flush=True)
    return "done"


# ------------------------------------------------------------------------------------------------ commands
def cmd_plan(_):
    export = json.loads(EXPORT.read_text(encoding="utf-8"))
    spent, stop = 0.0, None
    for V in ORDER:
        gen, vb = 0, 0.0
        for r in export["variants"][V]["requests"]:
            slots = r["n_targets"] + 1 + min(gen, MAX_GEN)
            b = quote("atlasGenerate", backend="atlas", targets=r["n_targets"], slots=slots, return_depth=True).credits
            if stop is None and spent + b > CEILING:
                stop = f"{V} req{r['request']}"
            if stop is None:
                spent += b
            vb += b
            gen += r["n_targets"]
        print(f"{V}: {len(export['variants'][V]['requests'])} requests, {gen} views, bound <= {vb:g} "
              f"(targets only {40 * gen})")
    print(f"ceiling {CEILING:g}: the bound stops before {stop}, after {spent:g}")


def cmd_rehearse(a):
    import shutil

    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas
    from gigasplat.jobs.profiles import SecretKey

    if MOCK_OUT.exists():
        shutil.rmtree(MOCK_OUT)
    mock = MockAtlas()
    posts = []
    for i in range(2):
        run = Run(MOCK_OUT)
        with AtlasClient(SecretKey("dummy"), profile=PROFILE, backend="atlas", transport=mock.transport,
                         asset_cache=AssetCache(MOCK_OUT / "assets.jsonl"), sleep=lambda s: None) as client:
            st = run_all(run, client, MOCK_OUT / "journal.jsonl", a.variants.split(","), real=False)
        posts.append(mock.posts_by_task["atlasGenerate"])
        print(f"rehearsal run {i + 1}: {st}, atlasGenerate POSTs so far {posts[-1]}")
    print(f"rehearsal: POSTs {posts} (the second run must add none)")


def cmd_send(a):
    from gigasplat.api.client import AtlasClient
    from gigasplat.jobs.profiles import get_profile

    print(f"T2a: variants {a.variants}, ceiling {CEILING:g} by the unknown-price bound; {BALANCE_NOTE}")
    if not a.paid_send:
        cmd_plan(a)
        print("held: run again with --paid-send")
        return
    prof = get_profile(PROFILE)
    if prof.key_env != KEY_ENV:
        raise SystemExit(f"profile {PROFILE} must read {KEY_ENV}")
    run = Run(OUT)
    with AtlasClient(prof.api_key(), profile=PROFILE, backend="atlas",
                     asset_cache=AssetCache(OUT / "assets.jsonl")) as client:
        r2 = client._call("operations.get", operation=ROUND2_OP)  # free: round 2's operation must be visible
        if r2.get("ownerId") != ACCOUNT:
            raise SystemExit(f"the key does not see round 2's account ({r2.get('ownerId')}); nothing sent")
        run.state["account_check"] = dict(round2_op=ROUND2_OP, ownerId=r2["ownerId"], at=time.strftime("%Y-%m-%d %H:%M"))
        run.save()
        print(f"account check: the key sees round 2's operation, owner {r2['ownerId']}")
        st = run_all(run, client, OUT / "journal.jsonl", a.variants.split(","), real=True)
    print(f"T2a send: {st}; spent bound {run.bound_spent():g} of {CEILING:g}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    p = sub.add_parser("rehearse")
    p.add_argument("--variants", default=",".join(ORDER))
    p = sub.add_parser("send")
    p.add_argument("--variants", default=",".join(ORDER))
    p.add_argument("--paid-send", action="store_true")
    a = ap.parse_args()
    {"plan": cmd_plan, "rehearse": cmd_rehearse, "send": cmd_send}[a.cmd](a)


if __name__ == "__main__":
    main()
