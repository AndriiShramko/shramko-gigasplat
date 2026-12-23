"""One draft splat of the whole scene «тест 2» from frames that may go into the fusion: the frames of the walk and the accepted
views of the bought batches. 500 credits per run at 2..32 frames (a refined run takes up to 512); of more frames the 32 that
together show the most of the scene twice are taken. Unchecked and holdout views stay out. With
``--masked`` a failed view goes in without the pixels that an accepted frame contradicts (maskAsset; Atlas wants a mask on every
frame then, so the others get an all-255 one). Local training on the same holdouts: 20.8 dB with the masked views, 20.5 without.

Usage (from pilot-run, blender-panel venv, under memguard):
  t2_fuse_draft.py build    [--out D] [--state S | --only D1 D2 ...] [--masked] [--distrust BATCH/NAME ...]
                                                  request.json, plan.json, quote.json (free)
  t2_fuse_draft.py rehearse [--out D]                  the paid command on the mock transport with a dummy key (free)
  t2_fuse_draft.py send     [--out D] --paid-send      THE PAID STEP, only the lead runs it
  t2_fuse_draft.py after    [--out D]                  download again with free GETs, count the splats
``--state``: JSON {"bought": [folders]} with the batches after request 3 operation 2; the first three are built in.
The paid path is ``t2_p1.paid_stage`` (journal, budget guard, no second send); this file only builds another body.
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_p1 as p1  # noqa: E402

FIRST = ("t2_p1/p1", "t2_p2/p2", "t2_p3/p3_o2")
OUT = p1.ROOT / "work" / "pilot" / "t2_draft1"
FRAMES_MAX = 32                                   # posedImages2Splats with refine false: more is a 422
WORK_W = 320                                      # working width of the masks
FREE, SAME, COL, GROW = 0.15, 0.10, 0.20, 2       # see through; same depth; colour difference there; grown by working pixels
KEEP_MIN = 0.15                                   # a failed view with less of its picture left is not worth a frame


def folders(state=None):
    """The bought folders in order, each once."""
    out = [p1.ROOT / "work" / "pilot" / x for x in FIRST]
    for x in (p1.jload(state)["bought"] if state else []):
        if pathlib.Path(x).resolve() not in {o.resolve() for o in out}:
            out.append(pathlib.Path(x))
    return out


def pick(views, failed=False):
    """The names that may go into the fusion whole (``use_for_fusion``), or the failed ones; never a holdout."""
    if failed:
        return {x["name"] for x in views if x["verdict"] == "fail" and not x.get("holdout")}
    return {x["name"] for x in views if x["use_for_fusion"] and x["verdict"] in p1.ACCEPTED and not x.get("holdout")}


def accepted(d, failed=False):
    """The accepted (or the failed) views of one bought folder, by the verdict that counts."""
    ok = pick(p1.jload(p1.verdict_file(d))["views"], failed)
    real = d / "real"
    rows = [r for r in p1.jload(real / "frames.json")["frames"] if r["name"] in ok]
    for r in rows:
        if not r.get("depth") or not r.get("confidence"):
            raise SystemExit(f"{d}: {r['name']} has no depth or confidence")
    if len(rows) != len(ok):
        raise SystemExit(f"{d}: {len(ok)} views wanted, {len(rows)} of them downloaded")
    return [dict(id=f"{d.name}/{r['name']}", kind="masked" if failed else "view", image=real / r["image"], depth=real / r["depth"],
                 confidence=real / r["confidence"], camera=r["camera"]) for r in rows]


def contradicted(f, trusted):
    """The pixels of ``f`` that at least one trusted frame contradicts: its surface stands where that frame sees through, or it
    stands where that frame's surface is and has another colour, or it lies in a region gen_checks calls doubled or new."""
    g, bad = p1.g, np.zeros(f.depth.shape, bool)
    for t in trusted:
        if max(g.quick_overlap(f, t), g.quick_overlap(t, f)) < 0.5 * g.PIX["min_overlap"]:
            continue
        rec, maps = g.check_pair(f, t, keep_maps=True)
        m = maps["a"] if rec["overlapping"] and maps else None
        if m is None:
            continue
        rel, col = np.asarray(m["rel"], float), np.nan_to_num(np.asarray(m["col"], float))
        seen, rel = np.isfinite(rel), np.nan_to_num(rel)
        colour = col > COL if g.rot_deg(f.R, t.R) <= g.PIX["verdict_turn"] else np.zeros(col.shape, bool)
        bad |= seen & ((rel < -FREE) | ((np.abs(rel) < SAME) & colour))
        for k in ("dbl", "new"):
            if m.get(k) is not None:
                bad |= np.asarray(m[k], bool)
    im = Image.fromarray(bad.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(2 * GROW + 1))
    return np.asarray(im) > 0


def load(rows, d, name):
    """The rows as gen_checks frames (a cameras.json of whole paths in ``d``), in their order."""
    p1.jdump(d / name / "cameras.json", {"frames": [
        {"imageAsset": {"localPath": pathlib.Path(r["image"]).resolve().as_posix()}, "camera": r["camera"],
         "depth": {"depthAsset": {"localPath": pathlib.Path(r["depth"]).resolve().as_posix()},
                   "confidenceAsset": {"localPath": pathlib.Path(r["confidence"]).resolve().as_posix()}}} for r in rows]})
    return p1.g.load_frames(str(d / name), WORK_W)


def masked(failed, trusted, d, workers=3):
    """The failed rows worth a frame, each with its mask file and the share of the picture that stays."""
    T, F = load(trusted, d, "trusted"), load(failed, d, "failed")
    (d / "masks").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(workers) as ex:
        bad = list(ex.map(lambda f: contradicted(f, T), F))
    out = []
    for r, b in zip(failed, bad):
        r["kept"] = round(float(1 - b.mean()), 3)
        if r["kept"] < KEEP_MIN:
            continue
        r["mask"] = d / "masks" / (r["id"].replace("/", "_") + ".png")
        Image.fromarray((~b).astype(np.uint8) * 255).resize(Image.open(r["image"]).size, Image.NEAREST).save(r["mask"])
        out.append(r)
    return out


def choose(sees, n, twice=0.5):
    """``n`` rows of the bool matrix ``sees`` (frame x scene point), greedily: a point's first view counts 1, its second ``twice``."""
    left, out = np.asarray(sees, bool), []
    hits = np.zeros(left.shape[1], int)
    while len(out) < min(n, len(left)):
        gain = left @ np.where(hits == 0, 1.0, np.where(hits == 1, twice, 0.02))
        gain[out] = -1
        k = int(np.argmax(gain))
        out.append(k)
        hits += left[k]
    return sorted(out)


def seen(F, per=300, tol=0.08):
    """(frame x point) which of the surface points sampled from all frames each frame shows (its own depth agrees within ``tol``)."""
    rng, X = np.random.default_rng(0), []
    for f in F:
        v, u = np.nonzero(f.valid & np.isfinite(f.depth))
        k = rng.choice(len(v), min(per, len(v)), replace=False)
        z, u, v = f.depth[v[k], u[k]], u[k], v[k]
        X.append(np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1) @ f.R.T + f.p)
    X, S = np.concatenate(X), []
    for f in F:
        q = (X - f.p) @ f.R
        z = np.maximum(-q[:, 2], 1e-6)
        u, v = f.k["fx"] * q[:, 0] / z + f.k["cx"], -f.k["fy"] * q[:, 1] / z + f.k["cy"]
        h, w = f.depth.shape
        inside = (q[:, 2] < -0.05) & (u >= 0) & (u < w) & (v >= 0) & (v < h)
        i, j = np.clip(v.astype(int), 0, h - 1), np.clip(u.astype(int), 0, w - 1)
        d = f.depth[i, j]
        S.append(inside & f.valid[i, j] & np.isfinite(d) & (np.abs(d - z) < tol * z))
    return np.array(S)


def body_of(frames, ones=None):
    out = []
    for r in frames:
        e = {"imageAsset": p1.asset(r["image"]), "camera": r["camera"],
             "depth": {"depthAsset": p1.asset(r["depth"]), "confidenceAsset": p1.asset(r["confidence"])}}
        if ones is not None:
            if "mask" not in r:
                w, h = Image.open(r["image"]).size
                f = ones / f"ones_{w}x{h}{p1.MASK_ONES}"
                if not f.exists():
                    Image.new("L", (w, h), 255).save(f)
            e["maskAsset"] = p1.asset(r.get("mask") or f)
        out.append(e)
    return {"posedFrames": out, "refine": False}


def check(body, frames):
    bad = []
    if not 2 <= len(frames) <= FRAMES_MAX:
        bad.append(f"{len(frames)} frames not in 2..{FRAMES_MAX}")
    if body["refine"] is not False:
        bad.append("refine must be false: the refined run costs ten times more")
    if len({str(pathlib.Path(r["image"]).resolve()) for r in frames}) != len(frames):
        bad.append("a frame stands twice")
    bad += [f"missing {f}" for r in frames for f in (r["image"], r["depth"], r["confidence"]) if not pathlib.Path(f).is_file()]
    n = sum("maskAsset" in f for f in body["posedFrames"])
    if n not in (0, len(frames)):
        bad.append(f"mask on {n} of {len(frames)} frames: on every frame or on none")
    if any("mask" in r and (not n or f["maskAsset"] != p1.asset(r["mask"])) for r, f in zip(frames, body["posedFrames"])):
        bad.append("a failed view without its own mask")
    if any(not str(a).startswith(p1.LOCAL) for a in p1.asset_ids(body)):
        bad.append("asset ids other than local file names")
    return bad


def request_id(d):
    return f"t2-scene-{pathlib.Path(d).name}"


def use(d):
    """Point the paid path of ``t2_p1`` at this folder's request."""
    p1.PAID["draft"] = dict(task="posedImages2Splats", req_id=request_id(d), level=2, known=True, stage="send")
    p1.command = lambda kind, cap: f"{p1.PY} -X utf8 scripts/pilot/t2_fuse_draft.py send --out {d} --paid-send"


def build(d, state=None, with_masks=False, distrust=(), only=None):
    fs = [pathlib.Path(x).resolve() for x in only] if only else folders(state)
    frames = [p1.his_record(k) for k in range(len(p1.his_manifest()))]
    per = {}
    for f in fs:
        rows = accepted(f)
        per[f"{f.parent.name}/{f.name}"] = len(rows)
        frames += rows
    odd = [r for r in frames if r["id"] in distrust]
    if len(odd) != len(set(distrust)):
        raise SystemExit(f"--distrust: {sorted(set(distrust) - {r['id'] for r in odd})} are not among the accepted views")
    frames = [r for r in frames if r["id"] not in distrust]
    part = []
    if with_masks:
        part = [dict(r, kind="masked") for r in odd] + [r for f in fs for r in accepted(f, failed=True)]
        part = masked(part, frames, d)
    frames += part
    total = len(frames)
    if total > FRAMES_MAX:
        S = seen(load(frames, d, "all"))
        k = choose(S, FRAMES_MAX)
        print(f"{FRAMES_MAX} of {total} frames show {S[k].any(0).mean():.1%} of the scene's points, twice {(S[k].sum(0) > 1).mean():.1%}; "
              f"all {total} show {(S.sum(0) > 1).mean():.1%} twice")
        frames = [frames[i] for i in k]
    part = [r for r in frames if r["kind"] == "masked"]
    walk = sum(r["kind"] not in ("masked", "view") for r in frames)
    whole = len(frames) - walk - len(part)
    body = body_of(frames, d / "masks" if with_masks else None)
    bad = check(body, frames)
    if bad:
        raise SystemExit(f"draft body: {bad[:6]}")
    q = dict(normal=p1.DRAFT_PRICE, worst=p1.DRAFT_PRICE, estimate=p1.DRAFT_PRICE, cap=p1.DRAFT_CAP, known=True,
             rule="posedImages2Splats draft: 500 per run (published), 2..32 frames")
    p1.jdump(d / "request.json", body)
    p1.jdump(d / "quote.json", q)
    p1.jdump(d / "plan.json", dict(request_id=request_id(d), task="posedImages2Splats", refine=False, quote=q,
                                   frames=[dict(id=r["id"], kind=r["kind"], kept=r.get("kept", 1.0)) for r in frames], per_batch=per))
    size = sum(pathlib.Path(r[k]).stat().st_size for r in frames for k in ("image", "depth", "confidence"))
    print(f"draft: {len(frames)} frames = {walk} of the walk + {whole} accepted views {per} + "
          f"{len(part)} failed views with a mask (kept {np.median([r['kept'] for r in part]) if part else 0:.0%} of the picture in the "
          f"middle); "
          f"upload {size / 1e6:.0f} MB; quote {q['normal']:g} -> {d / 'request.json'}")
    return frames


def preupload(d, make_client=None, workers=4):
    """Upload the request's files (free) with ``workers`` at a time into the folder's asset cache; the paid step then finds every
    file there. One by one the 446 files of a 133-frame draft take a quarter of an hour. -> files uploaded now."""
    import threading

    from gigasplat.api.assets import LocalAsset

    files = sorted({str(f) for f in p1.local_assets(p1.jload(d / "request.json")).values()})
    with (make_client or p1.real_client)(d) as client:
        cache, lock = client.asset_cache, threading.Lock()
        put, n0 = cache.put, len(cache._map)

        def one_at_a_time(*a, **k):
            with lock:
                put(*a, **k)
        cache.put = one_at_a_time
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(lambda f: client.upload(LocalAsset.from_path(pathlib.Path(f))), files))
        new = len(cache._map) - n0
    print(f"uploaded {new} files now, {len(files)} in the request")
    return new


def after(d, make_client=None):
    from gigasplat.geometry.spz import read_spz

    f = d / "real" / "draft.spz"
    if not f.exists():
        with (make_client or p1.real_client)(d) as client:
            p1.download("draft", client, p1.fetch(client, d, "draft"), d)
    s = read_spz(f)
    print(f"draft-after: {len(s.pos):,} splats, {f.stat().st_size:,} bytes -> {f}")
    return len(s.pos)


def rehearse(d):
    from gigasplat.api.mock import MockAtlas

    p1.rehearse_paid("draft", d, d / "rehearse" / "draft", MockAtlas(splats=p1.t2_splats(32)), p1.DRAFT_CAP,
                     d / "journal.jsonl")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "rehearse", "send", "after"])
    ap.add_argument("--out", type=pathlib.Path, default=OUT)
    ap.add_argument("--state")
    ap.add_argument("--only", nargs="+", help="build: these request folders instead of the batches")
    ap.add_argument("--masked", action="store_true", help="build: the failed views too, without their contradicted pixels")
    ap.add_argument("--distrust", nargs="*", default=(), help="build: accepted views (folder/name) to treat like failed ones")
    ap.add_argument("--paid-send", action="store_true")
    ap.add_argument("--retry-failed", action="store_true")
    a = ap.parse_args(argv)
    d = a.out.resolve()
    use(d)
    if a.stage == "build":
        if (d / "journal.jsonl").exists():
            raise SystemExit(f"{d} already has a journal: build the next draft into another folder")
        build(d, a.state, a.masked, a.distrust, a.only)
    elif a.stage == "rehearse":
        rehearse(d)
    elif a.stage == "send":
        if a.paid_send and p1.sent_line(d / "journal.jsonl", request_id(d)) is None:
            preupload(d)
        if p1.paid_stage("draft", d, a.paid_send, p1.DRAFT_CAP, p1.real_client, a.retry_failed) == "sent":
            after(d)
    else:
        after(d)


if __name__ == "__main__":
    main()
