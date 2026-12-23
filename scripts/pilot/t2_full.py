"""The whole scene in ONE refined posedImages2Splats: up to 512 posed frames, 5,000 credits per successful run.

Everything bought stays on disk; this only chooses which frames go into the one request.
  1. the 11 frames of the walk, always;
  2. every view the votes trust (t2_votes.py), without the held-out ones (they judge the result, so they never go in);
  3. the free places: views the votes failed (outvoted <= --narrow), by what they add for somebody on the walk;
  4. more trusted views than places: the same measure decides, so the walk keeps its frames and repeats of the far field go.
The measure: each surface point has a weight by how large it looks from the walk (1 / distance). A frame shows it as sharply as
the walk would, or less; a second look from the same side (30 degrees) counts a quarter, every further look counts less.
``--masks DATA_DIR`` (a folder of local_train/export_t2.py + consist.py): every frame gets its mask, 0 where the other frames
outvote the pixel. The bought draft of 22.12.2026 showed that posedImages2Splats honours it; masks go on every frame or on none.

Usage (from pilot-run, blender-panel venv, under memguard):
  t2_full.py build    --out D --context D1 D2 ... [--masks DATA_DIR] [--places 512] [--narrow 0.3]    free
  t2_full.py rehearse --out D                                                                       free, mock transport
  t2_full.py send     --out D --paid-send                                                           PAID, only the lead
  t2_full.py after    --out D                                                                       free: download + PLY
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_p1 as p1  # noqa: E402
import t2_wide as wide  # noqa: E402

PRICE, PLACES, NARROW = 5000.0, 512, 0.30
SIDES, AGAIN = 12, 0.25


def rows_of(folders, held, narrow):
    """(walk rows, trusted rows, narrowly failed rows) of the bought folders, held-out views left out."""
    his = [dict(p1.his_record(k), folder="walk", outvoted=0.0) for k in range(len(p1.his_manifest()))]
    good, near = [], []
    for d in map(pathlib.Path, folders):
        votes = {v["name"]: v for v in p1.jload(d / "votes.json")["views"]}
        for r in p1.jload(d / "real" / "frames.json")["frames"]:
            v = votes.get(r["name"])
            if v is None or not r.get("depth") or f"{d.name}/{r['name']}" in held:
                continue
            row = dict(id=f"{d.name}/{r['name']}", folder=d.name, image=d / "real" / r["image"], depth=d / "real" / r["depth"],
                       confidence=d / "real" / r["confidence"], camera=r["camera"], outvoted=v["outvoted"])
            if v["trusted"]:
                good.append(row)
            elif v["outvoted"] <= narrow:
                near.append(row)
    return his, good, near


def masks_of(data):
    """{view id: (mask file, share of the picture kept)} and the held-out ids of an exported data folder; the walk's are his-NNN / photo."""
    from PIL import Image

    data, out = pathlib.Path(data), {}
    tf, split = p1.jload(data / "transforms.json")["frames"], p1.jload(data / "split.json")
    ids = [(f"walk/{int(f['n']):03d}" if f["state"] == "his" else f"{pathlib.Path(f['batch']).name}/{pathlib.Path(f['name']).name}") for f in tf]
    for i, f in zip(ids, tf):
        m = np.asarray(Image.open(data / f["mask_file_path"]).convert("L"))
        out[i] = (data / f["mask_file_path"], float((m >= 128).mean()))
    return out, {ids[i] for i in split["holdout"]}


def surface(F, n_walk, per=400, cell=0.25):
    """Surface points of all frames, one per ``cell``, and the weight of each: how large it looks from the nearest place of the walk."""
    rng, X = np.random.default_rng(0), []
    for f in F:
        v, u = np.nonzero(f.valid & np.isfinite(f.depth))
        k = rng.choice(len(v), min(per, len(v)), replace=False)
        z, u, v = f.depth[v[k], u[k]], u[k], v[k]
        X.append(np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1) @ f.R.T + f.p)
    X = np.concatenate(X)
    X = X[np.unique(np.floor(X / cell).astype(int), axis=0, return_index=True)[1]]
    P = np.stack([f.p for f in F[:n_walk]])
    P = np.concatenate([np.linspace(P[i], P[i + 1], 6)[:-1] for i in range(len(P) - 1)] + [P[-1:]])
    d = np.min([np.linalg.norm(X - p, axis=1) for p in P], axis=0)
    return X, np.maximum(d, 1.5)


def looks(F, X, d, tol=0.08):
    """For each frame: the points it shows, how sharply against the walk's own look (0..1), and from which of 12 sides."""
    out = []
    ref = F[0].k["fx"] / F[0].depth.shape[1]                       # the walk's own focal length, per picture width
    A = wide.LEVEL
    for f in F:
        q = (X - f.p) @ f.R
        z = np.maximum(-q[:, 2], 1e-6)
        a, b = f.k["fx"] * q[:, 0] / z + f.k["cx"], -f.k["fy"] * q[:, 1] / z + f.k["cy"]
        h, w = f.depth.shape
        ins = (q[:, 2] < -0.05) & (a >= 0) & (a < w) & (b >= 0) & (b < h)
        s = f.depth[np.clip(b, 0, h - 1).astype(int), np.clip(a, 0, w - 1).astype(int)]
        j = np.flatnonzero(ins & np.isfinite(s) & (np.abs(s - z) < tol * z))
        g = (f.p - X[j]) @ A.T
        side = ((np.degrees(np.arctan2(g[:, 0], g[:, 1])) % 360) // (360 / SIDES)).astype(int) % SIDES
        out.append((j, np.minimum(1.0, (f.k["fx"] / w / z[j]) / (ref / d[j])), side))
    return out


def order(L, n_points, w, first, places):
    """Greedy: ``first`` go in, then whoever adds most. -> indices in the order taken and what each added."""
    have, sides = np.zeros(n_points), np.zeros((n_points, SIDES), bool)

    def add(i):
        j, q, s = L[i]
        g = q * np.where(sides[j, s], AGAIN, 1.0)
        gain = (w[j] * (np.exp(-have[j] / 3) - np.exp(-(have[j] + g) / 3))).sum()
        return gain, g

    took, gains = [], []

    def take(i, gain, g):
        j, _, s = L[i]
        have[j] += g
        sides[j, s] = True
        took.append(i)
        gains.append(float(gain))

    for i in first:
        take(i, *add(i))
    left = {i: np.inf for i in range(len(L)) if i not in set(first)}
    while left and len(took) < places:                             # lazy greedy: a gain only ever falls
        i = max(left, key=left.get)
        gain, g = add(i)
        left[i] = gain
        if gain >= max(left.values()) - 1e-12:
            del left[i]
            take(i, gain, g)
    return took, gains, have


def build(d, a):
    from PIL import Image

    masks, held = masks_of(a.masks) if a.masks else ({}, set())
    his, good, near = rows_of(a.context, held, a.narrow)
    if a.trusted_only:
        near = []
    rows = his + good + near
    F = wide.draft_tools().load(rows, d, "all")
    for k, (f, row) in enumerate(zip(F, rows)):                    # a pixel the mask takes away shows nothing
        row["mask"], row["kept"] = masks.get(f"walk/{k:03d}" if k < len(his) else row["id"], (None, 1.0))
        if a.masks and row["mask"] is None:
            raise SystemExit(f"no mask for {row['id']}")
        if row["kept"] < 1:
            f.valid = f.valid & (np.asarray(Image.open(row["mask"]).convert("L").resize(f.valid.shape[::-1], Image.NEAREST)) >= 128)
    X, dist = surface(F, len(his))
    L, w = looks(F, X, dist), 1.0 / dist
    n_h, n_g = len(his), len(good)
    if n_h + n_g <= a.places:                                      # every trusted view has a place; the rest is for the best of the near
        took, gains, have = order(L, len(X), w, list(range(n_h + n_g)), a.places)
    else:
        took, gains, have = order(L[:n_h + n_g], len(X), w, list(range(n_h)), a.places)
    pos = np.stack([f.p for f in F])
    s_of = np.array([np.argmin(np.linalg.norm(pos[:n_h] - p, axis=1)) for p in pos])
    dw = np.array([np.linalg.norm(pos[:n_h] - p, axis=1).min() for p in pos])
    rest = sorted((i for i in took if i >= n_h), key=lambda i: (s_of[i], dw[i]))
    use = [rows[i] for i in list(range(n_h)) + rest]               # the walk first, the photo at the head; then along the walk
    body = {"posedFrames": [{"imageAsset": p1.asset(r["image"]), "camera": r["camera"], "depth": {
        "depthAsset": p1.asset(r["depth"]), "confidenceAsset": p1.asset(r["confidence"])}} for r in use], "refine": True}
    if a.masks:
        ones = d / p1.MASK_ONES
        Image.new("L", (wide.W, wide.H), 255).save(ones)
        for e, r in zip(body["posedFrames"], use):
            e["maskAsset"] = p1.asset(r["mask"] if r["kept"] < 1 else ones)
    f, _ = p1.walk_fields()
    if f.get("prompt"):
        body.update(prompt=f["prompt"], enhancePrompt=False)
    bad = check(body)
    if bad:
        raise SystemExit(f"full body: {bad[:5]}")
    q = dict(normal=PRICE, worst=PRICE, estimate=PRICE, cap=PRICE, known=True, rule="posedImages2Splats refined: 5,000 per successful run (published)")
    near_ids = {r["id"] for r in near}
    p1.jdump(d / "request.json", body)
    p1.jdump(d / "quote.json", q)
    p1.jdump(d / "plan.json", dict(request_id=request_id(d), task="posedImages2Splats", refine=True, quote=q, views=[],
                                   frames=[dict(id=r["id"], folder=r["folder"], outvoted=r["outvoted"], kept=round(r["kept"], 3), narrow=r["id"] in near_ids) for r in use],
                                   held_out=sorted(held), left_out=[rows[i]["id"] for i in range(len(rows)) if i not in set(took)],
                                   gains={rows[i]["id"]: round(g, 3) for i, g in zip(took, gains)}))
    band = {}
    for lo, hi in ((0, 3), (3, 8), (8, 16), (16, 30), (30, 999)):
        m = (dist >= lo) & (dist < hi)
        if m.any():
            band[f"{lo}-{hi}"] = [int(m.sum()), round(float(np.median(have[m])), 2), round(float((have[m] < 1).mean()), 3)]
    print(f"full: {len(use)} frames: walk {n_h}, trusted {sum(i >= n_h and i < n_h + n_g for i in took)} of {n_g}, narrow "
          f"{sum(i >= n_h + n_g for i in took)} of {len(near)}; held out {len(held)}\n  distance from the walk: [points, median of good looks, "
          f"share under one good look] {band}\n  last gains {[round(x, 2) for x in gains[-5:]]} against the median {np.median(gains):.2f}\n  -> {d}")


def request_id(d):
    return f"t2-full-{d.name}"


def use(d):
    p1.PAID["full"] = dict(task="posedImages2Splats", req_id=request_id(d), level=3, known=True, stage="send",
                           line=f"scripts/pilot/t2_full.py send --out {d} --paid-send")


def allowed(d):
    """The maintainer's yes to this one run: ``full: {profile: credits}`` in limit.json. Without it the limit of views and drafts counts."""
    yes = p1.jload(wide.LIMIT).get("full", {}).get(p1.PROFILE)
    if yes is None:
        return wide.room(PRICE)
    if PRICE > yes:
        raise SystemExit(f"this run costs {PRICE:g}, the yes for {p1.PROFILE} is {yes:g}")


def check(body):
    bad, fr = [], body["posedFrames"]
    if not 2 <= len(fr) <= PLACES:
        bad.append(f"{len(fr)} frames not in 2..{PLACES}")
    if len({(x["camera"]["intrinsics"]["width"], x["camera"]["intrinsics"]["height"]) for x in fr}) != 1:
        bad.append("frames of two sizes")
    if len({x["imageAsset"]["assetId"] for x in fr}) != len(fr):
        bad.append("one image twice")
    if sum(bool(x.get("maskAsset")) for x in fr) not in (0, len(fr)):
        bad.append("Atlas wants a mask on every frame or on none")
    if any(not x["depth"].get("depthAsset") for x in fr):
        bad.append("a frame without depth")
    if any(abs(np.linalg.norm(x["camera"]["extrinsics"]["quaternion"]) - 1) > 1e-4 for x in fr):
        bad.append("a quaternion that is no rotation")
    if any(not str(x).startswith(p1.LOCAL) for x in p1.asset_ids(body)):
        bad.append("asset ids other than local file names")
    if any(not pathlib.Path(str(x)[len(p1.LOCAL):]).exists() for x in p1.asset_ids(body)):
        bad.append("a file that is not there")
    return bad


def after(d, make_client=None):
    from gigasplat.geometry.spz import read_spz

    if not (d / "real" / "frames.json").exists():
        with (make_client or p1.real_client)(d) as client:
            p1.download("full", client, p1.fetch(client, d, "full"), d)
    for f in p1.jload(d / "real" / "frames.json")["spz"]:
        s = read_spz(d / "real" / f)
        print(f"after: {f}: {len(s.pos):,} splats")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "rehearse", "send", "after"])
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--context", nargs="*", default=[])
    ap.add_argument("--masks", type=pathlib.Path, help="exported data folder: its masks go along, its held-out views stay out")
    ap.add_argument("--places", type=int, default=PLACES)
    ap.add_argument("--narrow", type=float, default=NARROW)
    ap.add_argument("--trusted-only", action="store_true")
    ap.add_argument("--paid-send", action="store_true")
    ap.add_argument("--retry-failed", action="store_true")
    a = ap.parse_args(argv)
    d = a.out.resolve()
    use(d)
    if a.stage == "build":
        if p1.sent_line(d / "journal.jsonl", request_id(d)):
            raise SystemExit(f"{d} is sent already: build into another folder")
        d.mkdir(parents=True, exist_ok=True)
        build(d, a)
    elif a.stage == "rehearse":
        p1.rehearse_paid("full", d, d / "rehearse" / "w", p1.fusing_mock(), PRICE, d / "journal.jsonl")
    elif a.stage == "send":
        allowed(d)
        if a.paid_send and p1.sent_line(d / "journal.jsonl", request_id(d)) is None:
            import t2_fuse_draft

            t2_fuse_draft.preupload(d)                      # about 2,000 files, side by side; an upload costs nothing
        if p1.paid_stage("full", d, a.paid_send, PRICE, p1.real_client, a.retry_failed) == "sent":
            after(d)
    else:
        after(d)


if __name__ == "__main__":
    main()
