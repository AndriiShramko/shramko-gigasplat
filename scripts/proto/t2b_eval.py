"""T2b: score the paid T2a views (A 1-3, E 1, C 1-12) against the scan, and predict the error from planner features.

Steps (outputs in work/t_bed/t2b/, gitignored; no World Labs call anywhere):
  gt    (.venv-gpu, memguard 7.5 GB as T1b) scan RGB + z-depth at every returned frame's pose and intrinsics
        -> gt/<V>/<name>.npz; the photo pose again -> gt/photo.npz (renderer check)
  feat  (blender-panel venv) Atlas depth EXR -> atlas/<V>/<name>.npy; planner features per view -> features.json
  err   (system Python) depth / invented / colour error per view, cross-view consistency per variant -> errors.json
  pred  (system Python) rank correlations, <= 3-feature models trained on A / tested on E + C and back,
        the owner's questions -> predict.json (and a short print)
  pics  (system Python) alignment overlays, 4 best and 4 worst views, invented share against the top feature -> show/

Depth convention: Atlas returns linear z-depth (spec-v02 §3, verified in research 04); the scan's depth is gsplat's
expected camera z where the accumulated alpha is >= 0.5 (gpu_render). Pixel centres at +0.5 (t_bed.unproject).
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

TB = ROOT / "work" / "t_bed"
T2 = TB / "t2"
OUT = TB / "t2b"
VARS = ("A", "E", "C")
REL_OK, REL_BAD = 0.10, 0.25          # depth within 10 %; "invented" = more than 25 % off the scan surface
STRIDE = 4                             # 320 x 180 for colour and consistency
COPIES_T2A = {3: "N1-Y3P0", 9: "N3-Y0P0", 10: "N6-Y225P0"}   # C near-copies found in T2a (request: copied view)
FEATS = ["known", "known1", "tree_known", "step", "move_ratio", "turn_ratio", "trans_m", "rot_deg", "sky", "near",
         "dmed", "wall_p05", "fov", "pitch_abs", "req", "req_size", "n_ctx", "dist_photo"]


def jdump(obj, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)),
                    encoding="utf-8")


def frames():
    """Every generated (target) frame of the done requests, in variant / request / target order."""
    st = json.load(open(T2 / "state.json", encoding="utf-8"))
    out = []
    for V in VARS:
        reqs = st["variants"].get(V, {})
        for k in sorted(reqs, key=int):
            r = reqs[k]
            if r["status"] != "done":
                continue
            for fr in r["frames"]:
                if fr.get("context_only"):
                    continue
                out.append(dict(V=V, req=int(k), name=fr["name"], key=f"{V}/{fr['name']}", image=str(ROOT / fr["image"]),
                                depth=str(ROOT / fr["depth"]), intr=fr["camera"]["intrinsics"], c2w=fr["c2w_grid"],
                                n_tgt=len(r["targets"]), context=list(r["context"])))
    return out


def cam_of(f):
    it = f["intr"]
    return SimpleNamespace(width=int(it["width"]), height=int(it["height"]), fx=float(it["fx"]), fy=float(it["fy"]),
                           cx=float(it["cx"]), cy=float(it["cy"]), c2w=np.asarray(f["c2w"], np.float64))


def gt_path(f):
    return OUT / "gt" / f["V"] / f"{f['name']}.npz"


def atlas_depth_path(f):
    return OUT / "atlas" / f["V"] / f"{f['name']}.npy"


# ------------------------------------------------------------------------------------------------ 1 ground truth
def cmd_gt(a):
    import time
    import t_bed as tb
    tb.use_backend(sh=a.sh)
    fs = [f for f in frames() if a.redo or not gt_path(f).exists()]
    print(f"gt: {len(fs)} views to render", flush=True)
    t0 = time.perf_counter()
    sc = tb.load_scene("kitchen2_l1")
    print(f"gt: scene loaded in {time.perf_counter() - t0:.1f} s", flush=True)
    for f in fs:
        img, dep = tb.render(sc, cam_of(f))
        p = gt_path(f)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(p, rgb=(np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), depth=dep.astype(np.float32))
    pcam, _ = tb.load_photo()
    img, dep = tb.render(sc, pcam)
    np.savez_compressed(OUT / "gt" / "photo.npz", rgb=(np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8),
                        depth=dep.astype(np.float32))
    t, clk = tb.GPU.gpu_temp() if tb.GPU else (None, None)
    print(f"gt: done in {time.perf_counter() - t0:.1f} s, GPU {t} C {clk} MHz", flush=True)


# ------------------------------------------------------------------------------------------------ 3 planner features
def cmd_feat(a):
    from gigasplat.api import convert
    from gigasplat.geometry import exr
    from gigasplat.plan import photogrammetry as pg
    from gigasplat.plan import tree_plan as tp
    from gigasplat.plan import tree_requirements as tr
    from gigasplat.plan import viewer_plan as vp
    fs = frames()
    for f in fs:                                     # Atlas depth EXR -> npy (the other venvs have no OpenEXR)
        p = atlas_depth_path(f)
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            np.save(p, exr.read_depth(f["depth"]))
    grid = tp.load_grid(str(TB / "grid_kitchen2_l1.npz"))
    S = json.load(open(TB / "plans" / "A" / "tree.json", encoding="utf-8"))["settings"]
    pfr = json.load(open(TB / "photo" / "cameras.json", encoding="utf-8"))["frames"][0]["camera"]
    pose = {"photo": (convert.frame_to_c2w(pfr["extrinsics"]), 72.0)}
    for f in fs:
        c = np.asarray(f["c2w"], np.float64)
        pose[f["key"]] = (c, 2 * math.degrees(math.atan(f["intr"]["width"] / 2 / f["intr"]["fx"])))
    keys = list(pose)
    O = [pose[k][0][:3, 3] for k in keys]
    R = [pose[k][0][:3, :3] for k in keys]
    FOV = [pose[k][1] for k in keys]
    cell, _valid, _cosv, _dirs = pg.cast_views(grid, O, R, FOV, S["max_dist"], S["max_incidence"])   # R4's cast
    cells = dict(zip(keys, cell))
    # S20 Z4 / Z5 shares on the full cast to SHARE_TMAX (tr.view_shares' rays), plus the nearest-wall percentile
    w, h = tp.RAYS_W, tp.RAYS_H
    d = np.concatenate([tp._base_rays(float(fv), w, h) @ r.T for r, fv in zip(R, FOV)])
    o = np.repeat(np.asarray(O, np.float64), w * h, 0)
    hit, t = grid.march(o, d, tmax=tr.SHARE_TMAX, maxit=tp.MARCH_MAXIT)
    n = len(keys)
    hit, t = (hit >= 0).reshape(n, -1), np.asarray(t, np.float64).reshape(n, -1)
    sky, near, med = tr.ray_shares(hit, t, d[:, 2].reshape(n, -1))
    p05 = [float(np.percentile(tt[m], 5)) if m.any() else math.inf for tt, m in zip(t, hit)]
    sh = {k: (float(sky[i]), float(near[i]), float(med[i]), p05[i]) for i, k in enumerate(keys)}
    trees = {V: {v["id"]: v for v in json.load(open(TB / "plans" / V / "tree.json", encoding="utf-8"))["views"]}
             for V in VARS}
    ncell = len(grid.reach)
    known_of = (lambda c, prev: float(vp.ViewerMould.r4_known(None, c[None], prev)[0]))
    p_photo = pose["photo"][0][:3, 3]
    out = {}
    for f in fs:
        k = f["key"]
        c2w, fov = pose[k]
        ctx = ["photo" if c == "photo" else f"{f['V']}/{c}" for c in f["context"]]
        prev = np.zeros(ncell, bool)
        k1 = []
        for c in ctx:
            m = np.zeros(ncell, bool)
            m[cells[c][cells[c] >= 0]] = True
            prev |= m
            k1.append(known_of(cells[k], m))
        s_, n_, dm, wall = sh[k]
        D = dm if math.isfinite(dm) else S["max_dist"]
        fw = -c2w[:3, 2]
        best = None
        for c in ctx:
            cc = pose[c][0]
            tr_m = float(np.linalg.norm(cc[:3, 3] - c2w[:3, 3]))
            ang = math.degrees(math.acos(float(np.clip(np.dot(-cc[:3, 2], fw), -1, 1))))
            mv, tu = tr_m / (D / 3), ang / (fov / 2)
            if best is None or max(mv, tu) < best[0]:
                best = (max(mv, tu), mv, tu, tr_m, ang, c)
        tv = trees[f["V"]].get(f["name"], {})
        out[k] = dict(V=f["V"], name=f["name"], req=f["req"], req_size=f["n_tgt"], n_ctx=len(ctx),
                      known=known_of(cells[k], prev), known1=max(k1), known1_of=ctx[int(np.argmax(k1))],
                      tree_known=tv.get("known"), step=best[0], move_ratio=best[1], turn_ratio=best[2],
                      trans_m=best[3], rot_deg=best[4], nearest_ctx=best[5], sky=s_, near=n_, dmed=dm,
                      wall_p05=wall, fov=fov, pitch_abs=abs(math.degrees(math.asin(float(np.clip(fw[2], -1, 1))))),
                      dist_photo=float(np.linalg.norm(c2w[:3, 3] - p_photo)))
    jdump(out, OUT / "features.json")
    print(f"feat: {len(out)} views -> {OUT / 'features.json'}")


# ------------------------------------------------------------------------------------------------ 2 error per view
def grey(x):
    return x[..., 0] * 0.299 + x[..., 1] * 0.587 + x[..., 2] * 0.114


def down(x, s=STRIDE):
    h, w = x.shape[0] // s * s, x.shape[1] // s * s
    x = x[:h, :w]
    return x.reshape(h // s, s, w // s, s, *x.shape[2:]).mean((1, 3))


def ssim_map(x, y, sig=1.5):
    from scipy.ndimage import gaussian_filter as gf
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    mx, my = gf(x, sig), gf(y, sig)
    sxx, syy, sxy = gf(x * x, sig) - mx * mx, gf(y * y, sig) - my * my, gf(x * y, sig) - mx * my
    return ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))


def unproj(cam, dep, s=STRIDE):
    v, u = np.mgrid[s // 2:cam.height:s, s // 2:cam.width:s]
    z = dep[v, u].astype(np.float64)
    ok = np.isfinite(z) & (z > 0)
    u, v, z = u[ok], v[ok], z[ok]
    loc = np.c_[(u + 0.5 - cam.cx) / cam.fx * z, -(v + 0.5 - cam.cy) / cam.fy * z, -z]
    return loc @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]


def project(cam, X):
    pc = (X - cam.c2w[:3, 3]) @ cam.c2w[:3, :3]
    z = -pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = cam.cx + cam.fx * pc[:, 0] / z
        v = cam.cy - cam.fy * pc[:, 1] / z
    return u, v, z


def pair_counts(ci, di, cj, dj):
    """Points of view i (its Atlas depth) seen by view j: (agree within REL_OK of j's depth, conflict = in front of
    j's surface by more than REL_OK, i.e. in the free space j shows); points behind j's surface are occluded there."""
    X = unproj(ci, di)
    u, v, z = project(cj, X)
    ok = (z > 0.3) & (u >= 0) & (u < cj.width) & (v >= 0) & (v < cj.height)
    if not ok.any():
        return 0, 0, len(X)
    dd = dj[v[ok].astype(np.int64), u[ok].astype(np.int64)].astype(np.float64)
    zz = z[ok]
    fin = np.isfinite(dd)
    rel = np.abs(zz - dd) / np.where(fin, dd, 1)
    agree = int((fin & (rel <= REL_OK)).sum())
    conflict = int((fin & (zz < dd * (1 - REL_OK))).sum() + (~fin).sum())   # j shows sky where i has a surface
    return agree, conflict, len(X)


def cmd_err(a):
    from PIL import Image
    import t_bed as tb
    fs = frames()
    pcam, pdep = tb.load_photo()
    rat = {V: [] for V in VARS}
    adep = {}                                         # Atlas depth only (float32) stays in memory, for consistency

    def load(f):
        g = np.load(gt_path(f))
        g = dict(rgb=g["rgb"], depth=g["depth"])
        ad = adep[f["key"]].astype(np.float64)
        im = np.asarray(Image.open(f["image"]).convert("RGB"), np.float64) / 255
        gd = g["depth"].astype(np.float64)
        assert ad.shape == gd.shape == im.shape[:2], (f["key"], ad.shape, gd.shape, im.shape)
        return g, ad, im, np.isfinite(gd) & np.isfinite(ad) & (ad > 0)

    for f in fs:
        adep[f["key"]] = np.load(atlas_depth_path(f)).astype(np.float32)
        g, ad, _im, m = load(f)
        if m.any():
            rat[f["V"]].append((g["depth"][m] / ad[m])[::7])
    scale = {V: float(np.median(np.concatenate(rat[V]))) for V in VARS if rat[V]}
    s_all = float(np.median(np.concatenate([np.concatenate(r) for r in rat.values() if r])))
    print(f"err: median scan/atlas depth ratio per variant {scale}, all {s_all:.3f}")
    # Atlas depth is not metric and its scale differs per view (0.43-8.1 over A, E, C), so the shape error ("invented") is
    # taken after a per-view median scale (scale-invariant, the oracle scale from the scan); the raw (as returned)
    # numbers are kept as *_raw, and the per-view scale as `scale` / `scale_err` = |log2 scale|.
    rows, sv = {}, {}
    for f in fs:
        g, ad, im, m = load(f)
        gd = g["depth"].astype(np.float64)
        cam = cam_of(f)
        s_v = float(np.median(gd[m] / ad[m])) if m.sum() >= 100 else 1.0
        sv[f["key"]] = s_v
        rel = np.where(m, np.abs(ad * s_v - gd) / np.where(m, gd, 1), np.nan)
        relr = np.where(m, np.abs(ad - gd) / np.where(m, gd, 1), np.nan)
        seen = tb.seen_mask(cam, g["depth"], pcam, pdep) & m
        r = dict(V=f["V"], name=f["name"], req=f["req"], mask=float(m.mean()),
                 atlas_sky=float((~np.isfinite(ad)).mean()), scan_empty=float((~np.isfinite(gd)).mean()),
                 seen=float(seen.mean()), scale=s_v, scale_err=abs(math.log2(s_v)))
        if m.sum() >= 100:
            rr = rel[m]
            r.update(absrel=float(rr.mean()), absrel_raw=float(relr[m].mean()), d10_raw=float((relr[m] < REL_OK).mean()),
                     invented_raw=float((relr[m] > REL_BAD).mean()),
                     d10=float((rr < REL_OK).mean()), invented=float((rr > REL_BAD).mean()),
                     invented_seen=float((rel[seen] > REL_BAD).mean()) if seen.sum() >= 100 else None,
                     invented_unseen=float((rel[m & ~seen] > REL_BAD).mean()) if (m & ~seen).sum() >= 100 else None)
            # colour at 320 px on the masked area
            m4 = down(m.astype(np.float64)) >= 0.5
            x, y = down(im), down(g["rgb"].astype(np.float64) / 255)
            if m4.sum() >= 50:
                mse = float(((x - y) ** 2)[m4].mean())
                r.update(psnr=float(10 * math.log10(1 / max(mse, 1e-10))),
                         ssim=float(ssim_map(grey(x), grey(y))[m4].mean()))
        rows[f["key"]] = r
    # cross-view consistency inside a variant (Atlas depth and the returned poses), 320 x 180 points
    # cons: each view at its per-view scale (shape agreement once the scale is right); cons_raw: depth as returned
    pairs = {}
    for mode, sc_ in (("cons", sv), ("cons_raw", {k: 1.0 for k in sv})):
        for V in VARS:
            ks = [f for f in fs if f["V"] == V]
            agg = {f["key"]: [0, 0] for f in ks}
            for fi, fj in itertools.permutations(ks, 2):
                ag, cf, n = pair_counts(cam_of(fi), adep[fi["key"]] * sc_[fi["key"]], cam_of(fj),
                                        adep[fj["key"]] * sc_[fj["key"]])
                if ag + cf < max(200, 0.005 * n):
                    continue
                pairs[f"{mode}:{fi['key']}>{fj['key']}"] = [ag, cf, n]
                for k_ in (fi["key"], fj["key"]):
                    agg[k_][0] += ag
                    agg[k_][1] += cf
            for k_, (ag, cf) in agg.items():
                rows[k_][mode] = ag / (ag + cf) if ag + cf else None
                rows[k_][mode + "_pts"] = ag + cf
    jdump(dict(scale_per_variant=scale, scale_all=s_all, scale="per view (median scan / Atlas)", rel_ok=REL_OK,
               rel_bad=REL_BAD, views=rows, pairs=pairs), OUT / "errors.json")
    print(f"err: {len(rows)} views, {len(pairs)} overlapping pairs -> {OUT / 'errors.json'}")


# ------------------------------------------------------------------------------------------------ 4, 5 predictor
def spear(x, y):
    from scipy.stats import spearmanr
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 5 or np.ptp(x[ok]) == 0 or np.ptp(y[ok]) == 0:
        return None
    return float(spearmanr(x[ok], y[ok])[0])


def auc(score, bad):
    score, bad = np.asarray(score, float), np.asarray(bad, bool)
    if bad.all() or not bad.any():
        return None
    from scipy.stats import rankdata
    r = rankdata(score)
    nb, ng = bad.sum(), (~bad).sum()
    return float((r[bad].sum() - nb * (nb + 1) / 2) / (nb * ng))


def table(views):
    keys = sorted(views)
    X = {f: np.array([views[k].get(f) if views[k].get(f) is not None else np.nan for k in keys], float) for f in FEATS}
    return keys, X


def fit_pred(Xtr, ytr, Xte):
    mu, sd = Xtr.mean(0), Xtr.std(0)
    A = np.c_[np.ones(len(Xtr)), (Xtr - mu) / sd]
    w = np.linalg.lstsq(A, ytr, rcond=None)[0]
    return np.c_[np.ones(len(Xte)), (Xte - mu) / sd] @ w, w


def loo(Xtr, ytr):
    p = np.empty(len(ytr))
    for i in range(len(ytr)):
        m = np.arange(len(ytr)) != i
        p[i] = fit_pred(Xtr[m], ytr[m], Xtr[i:i + 1])[0][0]
    return spear(p, ytr)


def holdout(views, target, train, test, feats=FEATS):
    keys, X = table(views)
    y = np.array([views[k].get(target) if views[k].get(target) is not None else np.nan for k in keys], float)
    V = np.array([views[k]["V"] for k in keys])
    tr_m, te_m = np.isin(V, train) & np.isfinite(y), np.isin(V, test) & np.isfinite(y)
    usable = [f for f in feats if np.isfinite(X[f][tr_m | te_m]).all() and np.ptp(X[f][tr_m]) > 0]
    singles = {f: spear(X[f][tr_m], y[tr_m]) for f in usable}
    best1 = max(singles, key=lambda f: abs(singles[f] or 0))
    sign = np.sign(singles[best1])
    res = dict(train=train, test=test, n_train=int(tr_m.sum()), n_test=int(te_m.sum()),
               best_single=best1, best_single_train=singles[best1],
               best_single_test=spear(sign * X[best1][te_m], y[te_m]))
    best = None
    for r in (1, 2, 3):
        for c in itertools.combinations(usable, r):
            Xtr = np.c_[tuple(X[f][tr_m] for f in c)]
            s = loo(Xtr, y[tr_m])
            if s is not None and (best is None or s > best[0]):
                best = (s, c)
    c = best[1]
    pred, w = fit_pred(np.c_[tuple(X[f][tr_m] for f in c)], y[tr_m], np.c_[tuple(X[f][te_m] for f in c)])
    yt = y[te_m]
    k = max(1, round(len(yt) / 3))
    bad = np.zeros(len(yt), bool)
    bad[np.argsort(-yt)[:k]] = True
    top = np.argsort(-pred)[:k]
    res.update(model=list(c), weights=np.round(w, 4).tolist(), train_loo=best[0], test_spearman=spear(pred, yt),
               worst_third_k=k, worst_third_hit=int(bad[top].sum()), auc_worst_third=auc(pred, bad),
               single_auc_worst_third=auc(sign * X[best1][te_m], bad))
    return res


def med(v):
    v = [x for x in v if x is not None and np.isfinite(x)]
    return round(float(np.median(v)), 3) if v else None


def cmd_pred(a):
    F = json.load(open(OUT / "features.json", encoding="utf-8"))
    E = json.load(open(OUT / "errors.json", encoding="utf-8"))
    views = {k: {**F[k], **E["views"][k]} for k in F}
    keys, X = table(views)
    inv = [views[k].get("invented") for k in keys]
    cons = [views[k].get("cons") for k in keys]
    col = (lambda name: [views[k].get(name) for k in keys])
    corr = {f: dict(invented=spear(X[f], inv), cons=spear(X[f], cons), scale_err=spear(X[f], col("scale_err")),
                    cons_raw=spear(X[f], col("cons_raw")), ssim=spear(X[f], col("ssim")),
                    invented_A=spear(X[f][[views[k]["V"] == "A" for k in keys]],
                                     [views[k].get("invented") for k in keys if views[k]["V"] == "A"]))
            for f in FEATS}
    corr["cons_vs_invented"] = dict(invented=spear(cons, inv))
    models = [holdout(views, "invented", ["A"], ["E", "C"]), holdout(views, "invented", ["E", "C"], ["A"]),
              holdout(views, "cons_raw", ["A"], ["E", "C"]), holdout(views, "cons_raw", ["E", "C"], ["A"])]
    # A against E (same 24 targets), near and far from the photo
    nm = a.near_m
    ae = {}
    for V in ("A", "E"):
        for part, sel in (("near", lambda d: d <= nm), ("far", lambda d: d > nm), ("all", lambda d: True)):
            vs = [v for v in views.values() if v["V"] == V and sel(v["dist_photo"])]
            ae[f"{V}_{part}"] = dict(n=len(vs), invented=med([v.get("invented") for v in vs]),
                                     d10=med([v.get("d10") for v in vs]), cons=med([v.get("cons") for v in vs]),
                                     cons_raw=med([v.get("cons_raw") for v in vs]),
                                     scale=med([v.get("scale") for v in vs]), d10_raw=med([v.get("d10_raw") for v in vs]),
                                     absrel=med([v.get("absrel") for v in vs]), ssim=med([v.get("ssim") for v in vs]),
                                     psnr=med([v.get("psnr") for v in vs]),
                                     invented_seen=med([v.get("invented_seen") for v in vs]),
                                     invented_unseen=med([v.get("invented_unseen") for v in vs]))
    paired = [(views[f"A/{n}"], views[f"E/{n}"]) for n in {v["name"] for v in views.values() if v["V"] == "E"}
              if f"A/{n}" in views]
    e_better = sum(1 for x, y in paired if (y.get("invented") or 1) < (x.get("invented") or 1))
    # C: chain drift and the near-copies
    from PIL import Image
    fs = {f["key"]: f for f in frames()}
    g320 = (lambda p: down(np.asarray(Image.open(p).convert("L"), np.float64), 4))
    crow = []
    for v in sorted((v for v in views.values() if v["V"] == "C"), key=lambda v: v["req"]):
        f = fs[f"C/{v['name']}"]
        me = g320(f["image"])
        diffs = {c: float(np.abs(me - g320(fs[f"C/{c}"]["image"])).mean()) for c in f["context"] if c != "photo"}
        cmin = min(diffs, key=diffs.get) if diffs else None
        crow.append(dict(req=v["req"], name=v["name"], n_ctx=v["n_ctx"], dist_photo=round(v["dist_photo"], 2),
                         known=round(v["known"], 3), known1=round(v["known1"], 3), known1_of=v["known1_of"],
                         step=round(v["step"], 2), move_ratio=round(v["move_ratio"], 2),
                         turn_ratio=round(v["turn_ratio"], 2), sky=round(v["sky"], 3),
                         invented=v.get("invented"), d10=v.get("d10"), cons=v.get("cons"), ssim=v.get("ssim"),
                         scale=round(v["scale"], 2), cons_raw=v.get("cons_raw"),
                         copy_of=cmin, copy_diff=round(diffs[cmin], 2) if cmin else None,
                         copy_t2a=COPIES_T2A.get(v["req"])))
    cdrift = dict(req_vs_invented=spear([r["req"] for r in crow], [r["invented"] for r in crow]),
                  req_vs_cons=spear([r["req"] for r in crow], [r["cons"] for r in crow]),
                  dist_vs_invented=spear([r["dist_photo"] for r in crow], [r["invented"] for r in crow]))
    is_copy = np.array([r["req"] in COPIES_T2A for r in crow])
    copy_flag = {f: dict(auc_high=auc([r[f] for r in crow], is_copy),
                         copies=[r[f] for r in crow if r["req"] in COPIES_T2A],
                         others_range=[min(r[f] for r in crow if r["req"] not in COPIES_T2A),
                                       max(r[f] for r in crow if r["req"] not in COPIES_T2A)])
                 for f in ("known", "known1", "step", "move_ratio", "turn_ratio", "dist_photo", "n_ctx")}
    # which planner rule separates good views from invented ones (all views; bad = worst third by invented share)
    allv = [v for v in views.values() if v.get("invented") is not None]
    y = np.array([v["invented"] for v in allv])
    bad = y >= np.sort(y)[-max(1, round(len(y) / 3))]
    rules = {}
    for name, fn, feat, sgn in (("step <= 1 (move <= D/3 and turn <= FOV/2)", lambda v: v["step"] <= 1, "step", 1),
                                ("known in [0.30, 0.85]", lambda v: 0.30 <= v["known"] <= 0.85, "known", -1),
                                (f"within {nm} m of the photo", lambda v: v["dist_photo"] <= nm, "dist_photo", 1),
                                ("sky <= 0.25 (Z4)", lambda v: v["sky"] <= 0.25, "sky", 1),
                                ("known1 >= 0.5 (one context frame shows half)", lambda v: v["known1"] >= 0.5,
                                 "known1", -1)):
        p = np.array([bool(fn(v)) for v in allv])
        rules[name] = dict(n_pass=int(p.sum()), n_fail=int((~p).sum()),
                           invented_pass=med(y[p].tolist()), invented_fail=med(y[~p].tolist()),
                           bad_caught=int((~p & bad).sum()), bad_total=int(bad.sum()), good_refused=int((~p & ~bad).sum()),
                           auc_feature=auc([sgn * v[feat] for v in allv], bad))
    out = dict(near_m=nm, corr=corr, models=models, a_vs_e=ae, a_vs_e_paired=dict(n=len(paired), e_less_invented=e_better),
               c_rows=crow, c_drift=cdrift, c_copy_flag=copy_flag, rules=rules,
               dist_photo_A=sorted(round(v["dist_photo"], 2) for v in views.values() if v["V"] == "A"))
    jdump(out, OUT / "predict.json")
    if not a.quiet:
        print(json.dumps(dict(corr={f: c for f, c in corr.items()}, models=models, a_vs_e=ae,
                              paired=out["a_vs_e_paired"], c_drift=cdrift, copy_flag=copy_flag, rules=rules,
                              dist_photo_A=out["dist_photo_A"]), default=float))


# ------------------------------------------------------------------------------------------------ 6 pictures
def err_rgb(ad, gd):
    """green within 10 %, yellow 10-25 %, red over 25 % off the scan; dark grey: scan empty; blue: Atlas sky."""
    o = np.full(gd.shape + (3,), 40, np.uint8)
    m = np.isfinite(gd) & np.isfinite(ad) & (ad > 0)
    rel = np.where(m, np.abs(ad - gd) / np.where(m, gd, 1), 0)
    o[m & (rel < REL_OK)] = (40, 170, 60)
    o[m & (rel >= REL_OK) & (rel <= REL_BAD)] = (230, 200, 40)
    o[m & (rel > REL_BAD)] = (210, 40, 40)
    o[np.isfinite(gd) & ~(np.isfinite(ad) & (ad > 0))] = (40, 80, 200)
    return o


def panel_rows(rows, path, title):
    from PIL import Image, ImageDraw
    W3, H3 = 426, 240
    canvas = Image.new("RGB", (3 * W3, len(rows) * (H3 + 22) + 24), (255, 255, 255))
    dr = ImageDraw.Draw(canvas)
    dr.text((6, 6), title, fill=(0, 0, 0))
    for i, (cap, ims) in enumerate(rows):
        y0 = 24 + i * (H3 + 22)
        dr.text((6, y0 + 2), cap, fill=(0, 0, 0))
        for j, im in enumerate(ims):
            canvas.paste(Image.fromarray(im).resize((W3, H3)), (j * W3, y0 + 20))
    canvas.save(path)


def cmd_pics(a):
    from PIL import Image
    E = json.load(open(OUT / "errors.json", encoding="utf-8"))
    F = json.load(open(OUT / "features.json", encoding="utf-8"))
    P = json.load(open(OUT / "predict.json", encoding="utf-8"))
    fs = {f["key"]: f for f in frames()}
    sd = OUT / "show"
    sd.mkdir(parents=True, exist_ok=True)

    def load(k):
        f = fs[k]
        g = np.load(gt_path(f))
        return (np.asarray(Image.open(f["image"]).convert("RGB")), g["rgb"],
                np.load(atlas_depth_path(f)) * E["views"][k]["scale"],
                g["depth"])

    # alignment: the photo re-rendered vs photo.png / photo_depth.npy; overlays of scan depth edges on Atlas images
    ph = np.load(OUT / "gt" / "photo.npz")
    p_png = np.asarray(Image.open(TB / "photo" / "photo.png").convert("RGB"), np.int16)
    p_dep = np.load(TB / "photo" / "photo_depth.npy")
    both = np.isfinite(p_dep) & np.isfinite(ph["depth"])
    chk = dict(rgb_max_abs=int(np.abs(ph["rgb"].astype(np.int16) - p_png).max()),
               rgb_mean_abs=float(np.abs(ph["rgb"].astype(np.int16) - p_png).mean()),
               depth_max_abs_m=float(np.abs(ph["depth"][both] - p_dep[both]).max()),
               nan_mismatch=int((np.isfinite(p_dep) != np.isfinite(ph["depth"])).sum()))

    def edges(d):
        ld = np.log(np.where(np.isfinite(d), d, 300.0))
        gy, gx = np.gradient(ld)
        return np.hypot(gx, gy) > 0.08

    al = []
    for k in a.align:
        im, gr, ad, gd = load(k)
        ov = (0.5 * im + 0.5 * gr).astype(np.uint8)
        e = edges(gd)
        ov2 = im.copy()
        ov2[e] = (255, 0, 255)
        al.append((f"{k}: Atlas | scan | 50/50 blend | scan depth edges (magenta) on Atlas", [im, gr, ov, ov2]))
    from PIL import Image as _I, ImageDraw
    W4, H4 = 400, 225
    cv = _I.new("RGB", (4 * W4, len(al) * (H4 + 22)), (255, 255, 255))
    dr = ImageDraw.Draw(cv)
    for i, (cap, ims) in enumerate(al):
        dr.text((6, i * (H4 + 22) + 4), cap, fill=(0, 0, 0))
        for j, x in enumerate(ims):
            cv.paste(_I.fromarray(x).resize((W4, H4)), (j * W4, i * (H4 + 22) + 22))
    cv.save(sd / "align.png")
    jdump(chk, sd / "align_photo_check.json")
    print("align photo check:", chk)

    vs = [(k, v) for k, v in E["views"].items() if v.get("invented") is not None and v["mask"] >= 0.2]
    vs.sort(key=lambda kv: kv[1]["invented"])
    for tag, sel in (("best4", vs[:4]), ("worst4", vs[::-1][:4])):
        rows = []
        for k, v in sel:
            im, gr, ad, gd = load(k)
            f = F[k]
            cap = (f"{k} req {v['req']}: invented {v['invented']:.2f}, within 10 % {v['d10']:.2f}, cons "
                   f"{(v.get('cons') or float('nan')):.2f}, SSIM {(v.get('ssim') or float('nan')):.2f}, mask "
                   f"{v['mask']:.2f}; {f['dist_photo']:.1f} m from photo, known {f['known']:.2f}, step {f['step']:.1f}")
            rows.append((cap, [im, gr, err_rgb(ad, gd)]))
        panel_rows(rows, sd / f"{tag}.png", f"{tag}: Atlas | scan render | depth error (green <10 %, yellow 10-25 %,"
                   " red >25 %, blue Atlas sky over scan surface, grey scan empty)")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    top = a.feature or max((f for f in FEATS if P["corr"][f]["invented"] is not None),
                           key=lambda f: abs(P["corr"][f]["invented"]))
    fig, ax = plt.subplots(figsize=(7, 4.5), dpi=110)
    for V, col in (("A", "tab:blue"), ("E", "tab:orange"), ("C", "tab:green")):
        xs = [F[k][top] for k, v in E["views"].items() if v["V"] == V and v.get("invented") is not None]
        ys = [v["invented"] for k, v in E["views"].items() if v["V"] == V and v.get("invented") is not None]
        ax.scatter(xs, ys, c=col, label=V, s=28, alpha=0.8)
    ax.set_xlabel(top)
    ax.set_ylabel(f"invented share (depth > {int(REL_BAD * 100)} % off the scan)")
    ax.set_title(f"invented share vs {top} (Spearman {P['corr'][top]['invented']:.2f}, all {len(vs)} views)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(sd / "invented_vs_feature.png")
    print("pics:", sd)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("gt")
    p.add_argument("--sh", choices=["dc", "ply"], default="ply")
    p.add_argument("--redo", action="store_true")
    sub.add_parser("feat")
    sub.add_parser("err")
    p = sub.add_parser("pred")
    p.add_argument("--near-m", type=float, default=3.0)
    p.add_argument("--quiet", action="store_true")
    p = sub.add_parser("pics")
    p.add_argument("--align", nargs="+", default=["A/N0-W36P0", "A/N33-Y225P0"])
    p.add_argument("--feature", default=None)
    a = ap.parse_args()
    {"gt": cmd_gt, "feat": cmd_feat, "err": cmd_err, "pred": cmd_pred, "pics": cmd_pics}[a.cmd](a)


if __name__ == "__main__":
    main()
