"""Why do generations fail more with every request? Diagnosis on frames we already own (no network, CPU only).

``python -X utf8 scripts/qa/drift_study.py --stage solve|cf|tied|plants|mexica|tables|page [--out work/qa/drift]``

Frames: his 11 web frames (``web/000`` = the photo .. ``web/010``) and the three bought requests (``p1/..``, ``p2/..``,
``p3/..``), read from the web-import and pilot-run worktrees (never written). Stages cache their numbers as JSON in
--out; ``tables`` joins them into drift.json and ``page`` writes drift.html and fixes.jpg.

- solve:  joint colour gain and depth scale per view (gigasplat.qa.drift), bootstrap over pairs, distance covariate,
          drift per generation step (target against its own context frames), planted control on three views;
- cf:     the request checks re-run (request_report.build, thresholds unchanged) raw / colour / depth / both and with
          the corrections shuffled between the views; the failing pairs again with a correction estimated WITHOUT them;
- tied:   the same with only the corrections of views that share enough surfaces with the rest;
- plants: the P0c calibration plants (t2) and the same four defects planted on bought views, raw against corrected
          (the planted view's correction is estimated from the planted view itself);
- mexica: the same for the wide scene's plant pairs;
- tables: pair fail rates by distance / rotation / partner, his frames among themselves, context against failure.
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import math
import pathlib
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "qa")]
import calibrate_gen_checks as cal  # noqa: E402
import request_report as rr  # noqa: E402
from gigasplat.qa import drift, gen_checks as g  # noqa: E402

WEB = ROOT.parent / "web-import" / "work" / "web_t2"
MEXICA = ROOT.parent / "web-import" / "work" / "web"
PILOT = ROOT.parent / "pilot-run" / "work" / "pilot"
REQ = {"p1": PILOT / "t2_p1" / "p1", "p2": PILOT / "t2_p2" / "p2", "p3": PILOT / "t2_p3" / "p3_o2"}
PHOTO = "web/000"
RNG = 20261222


def jload(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def jsave(p, d):
    pathlib.Path(p).write_text(json.dumps(d, indent=1), encoding="utf-8")


def load_all():
    """{name: Frame} for the 88 frames, names web/NNN and pN/NN_VIEW."""
    out = {}
    for tag, spec in [("web", WEB)] + [(k, v / "real") for k, v in REQ.items()]:
        for f in g.load_frames(spec, 320):
            f.name = f"{tag}/{f.name.rsplit('/', 1)[-1]}"
            out[f.name] = f
    return out


def contexts():
    """{generated view: [context frame names]}: his web frames from frames.json, ours from request.json."""
    fr = jload(WEB / "frames.json")
    fr = fr if isinstance(fr, list) else fr["frames"]
    ctx = {f"web/{x['n']:03d}": [f"web/{c:03d}" for c in x["ctx"]] for x in fr if x.get("ctx")}
    for tag, d in REQ.items():
        names = []
        for c in jload(d / "request.json")["contextFrames"]:
            p = pathlib.PurePosixPath(c["imageAsset"]["assetId"].replace("local:", "").replace("\\", "/"))
            src = "web" if "web_t2" in p.parts else next(k for k, v in REQ.items() if v.name in p.parts)
            names.append(f"{src}/{p.stem}")
        for v in jload(d / "verdict.json")["views"]:
            ctx[f"{tag}/{v['name']}"] = names
    return ctx


def request_sets(fr):
    """{request: (frames, earlier frames)} exactly as each request was judged (failed and held-out views left out)."""
    out, passed = {}, [n for n in fr if n.startswith("web/")]
    for tag, d in REQ.items():
        mine = [n for n in fr if n.startswith(tag + "/")]
        out[tag] = (mine, list(passed))
        v = {f"{tag}/{x['name']}": x for x in jload(d / "verdict.json")["views"]}
        passed += [n for n in mine if v[n]["use_for_context"] and not v[n].get("holdout")]
    return out


def corrected(fr, est, colour=True, depth=True):
    return {n: f if n == PHOTO else drift.apply(f, {**({"gain_rgb": est[n]["gain_rgb"]} if colour else {}),
                                                    **({"scale": est[n]["scale"]} if depth else {})})
            for n, f in fr.items()}


def wmed(v, w):
    o = np.argsort(v)
    c = np.cumsum(np.asarray(w, float)[o])
    return float(np.asarray(v)[o][np.searchsorted(c, c[-1] / 2)])


def boot_ci(v, n=2000, stat=np.median):
    v = np.asarray(v, float)
    if len(v) < 3:
        return None
    r = np.random.default_rng(RNG)
    s = stat(v[r.integers(0, len(v), (n, len(v)))], axis=1)
    return [round(float(np.percentile(s, 2.5)), 4), round(float(np.percentile(s, 97.5)), 4)]


# --- stage solve ----------------------------------------------------------------------------------------------------
def solve_with_distance(obs, names):
    """Colour gains with the covariate beta x log(distance ratio): a surface seen from nearer may look different
    without any drift. Alternates the robust view solution and a robust slope of the residuals."""
    beta, x = 0.0, None
    rows = [o for o in obs if o.get("n_col")]
    d = np.array([o["dlogd"] for o in rows])
    w = np.array([o["n_col"] / (o["n_col"] + 1000.0) for o in rows])
    for _ in range(30):
        x, sig, _ = drift.solve([dict(o, lum=o["lum"] - beta * o["dlogd"]) for o in rows], names, [PHOTO], "lum")
        y = np.array([o["lum"] - (x[o["b"]] - x[o["a"]]) for o in rows])
        b = beta
        for _ in range(20):
            rob = w / (1 + ((y - b * d) / (2.385 * sig)) ** 2)
            b = float((rob * d * y).sum() / (rob * d * d).sum())
        if abs(b - beta) < 1e-4:
            break
        beta = b
    return x, beta, sig


def step_drift(ctx, obs, est, key):
    """Per target: direct weighted median log ratio target / context over the same surface (both directions of every
    target x context pair), and the same from the joint solution."""
    by = {}
    for o in obs:
        by.setdefault((o["a"], o["b"]), o)
    val = {n: math.log(e["gain" if key == "lum" else "scale"]) for n, e in est.items()}
    out = {}
    for t, cs in ctx.items():
        v, w, joint = [], [], []
        for c in cs:
            for a, b, s in ((c, t, 1.0), (t, c, -1.0)):
                o = by.get((a, b))
                if o is None or (key == "lum" and not o.get("n_col")):
                    continue
                n = o["n_col"] if key == "lum" else o["n"]
                # depth obs are on the corrected geometry: the raw step is the residual plus the applied scales
                r = s * o["lum"] if key == "lum" else val[t] - val[c] - s * o["scale"]
                v.append(r); w.append(n); joint.append(val[t] - val[c])
        if v:
            out[t] = {"direct": round(wmed(v, w), 4), "joint": round(wmed(joint, w), 4), "px": int(sum(w)),
                      "context_frames_seen": len({c for c in cs if (c, t) in by or (t, c) in by})}
    return out


def stage_solve(out):
    fr = load_all()
    frames, names = list(fr.values()), list(fr)
    t0 = time.perf_counter()
    est, obs, info = drift.estimate(frames, [PHOTO])
    print(f"estimate: {len(names)} views, {len(obs)} directed obs, {time.perf_counter() - t0:.0f} s, {info}")
    # bootstrap over undirected pairs
    r = np.random.default_rng(RNG)
    keys = sorted({tuple(sorted((o["a"], o["b"]))) for o in obs})
    ki = {k: i for i, k in enumerate(keys)}
    oi = np.array([ki[tuple(sorted((o["a"], o["b"])))] for o in obs])
    logs = {n: math.log(est[n]["scale"]) for n in names}
    bg, bs = [], []
    for _ in range(100):
        cnt = np.bincount(r.integers(0, len(keys), len(keys)), minlength=len(keys)).astype(float)[oi]
        bg.append([v for v in drift.solve(obs, names, [PHOTO], "lum", weights=cnt)[0].values()])
        bs.append([v for v in drift.solve(obs, names, [PHOTO], "scale", start=logs, weights=cnt)[0].values()])
    sg, ss = np.std(bg, axis=0), np.std(bs, axis=0)
    xd, beta, sigd = solve_with_distance(obs, names)
    for i, n in enumerate(names):
        est[n].update(sd_log_gain=round(float(sg[i]), 4), sd_log_scale=round(float(ss[i]), 4),
                      gain_distance_corrected=round(math.exp(xd[n]), 4))
    # planted control: three views at once, estimated again from scratch
    cand = sorted((n for n in names if n[:2] in ("p1", "p2", "p3") and est[n]["pairs_colour"] >= 4), key=lambda n: est[n]["pairs_colour"])
    pick = {cand[len(cand) // 10]: (1.2, 1.1), cand[len(cand) // 2]: (0.85, 0.92), cand[-3]: (1.35, 1.06)}
    pl = {n: (drift.apply(f, {"gain_rgb": [1 / pick[n][0]] * 3, "scale": 1 / pick[n][1]}) if n in pick else f)
          for n, f in fr.items()}
    e2, _, _ = drift.estimate(list(pl.values()), [PHOTO])
    ctrl = [{"view": n, "pairs": est[n]["pairs_colour"], "planted_gain": gs[0], "planted_scale": gs[1],
             "got_gain": round(e2[n]["gain"] / est[n]["gain"], 4),
             "got_scale": round(e2[n]["scale"] / est[n]["scale"], 4)} for n, gs in pick.items()]
    leak = max(max(abs(math.log(e2[n]["gain"] / est[n]["gain"])), abs(math.log(e2[n]["scale"] / est[n]["scale"])))
               for n in names if n not in pick and est[n]["pairs_colour"] >= 4)
    print("control:", ctrl, "largest change on an untouched view (log)", round(leak, 4))
    ctx = contexts()
    jsave(out / "solve.json", {
        "est": est, "info": info, "beta_distance": beta, "sigma_distance": sigd, "control": ctrl,
        "control_max_leak_log": round(leak, 4), "ctx": ctx, "step_gain": step_drift(ctx, obs, est, "lum"),
        "step_scale": step_drift(ctx, obs, est, "scale"), "seconds": round(time.perf_counter() - t0, 1)})
    jsave(out / "obs.json", obs)


# --- stage cf -------------------------------------------------------------------------------------------------------
def judge(frames, earlier, photo, out):
    """request_report's verdict per view with the pairs it is blamed for."""
    out.mkdir(parents=True, exist_ok=True)
    # the study reproduces the bought verdicts: full checks only (its rows read "unchecked" where the bought ones passed)
    v = rr.build(frames, earlier, photo, out, pics=0, log=lambda *a: None, geometry=False)
    pairs = jload(out / "gen_checks.json")["pairs"]
    early = {f.name for f in earlier}
    fr = {}
    for p in pairs:
        if p["checked"]:
            for x in (p["a"], p["b"]):
                k, n = fr.get(x, (0, 0))
                fr[x] = (k + (p["verdict"] == "fail"), n + 1)
    rate = lambda x: fr[x][0] / fr[x][1] if fr.get(x, (0, 0))[1] else 1.0  # noqa: E731
    views = {}
    for row in v["frames"]:
        n, blamed = row["frame"], []
        for p in pairs:
            if p["verdict"] != "fail" or n not in (p["a"], p["b"]):
                continue
            o = p["b"] if p["a"] == n else p["a"]
            if o in early or rate(n) >= rate(o):
                blamed.append({"other": o, "checked": p["checked"], "scores": p["scores"], "a": p["a"], "b": p["b"],
                               "overlap": min(p["overlap_ab"], p["overlap_ba"] or 0), "rot_deg": p["rot_deg"],
                               "detectors": [d for d, x in p["verdicts"].items() if x == "fail"]})
        views[n] = {"verdict": row["verdict"], "scale_verdict": row["detectors"]["scale"],
                    "scale_vs_photo": (row["depth_scale_vs_photo"] or {}).get("scale"),
                    "checked_pairs": row["checked_pairs"], "blamed": blamed}
    slim = [{k: p.get(k) for k in ("a", "b", "checked", "verdict", "scores", "rot_deg", "dist", "overlap_ab",
                                   "overlap_ba", "verdicts")} for p in pairs if p["checked"]]
    return views, slim


def stage_cf(out):
    fr, S = load_all(), jload(out / "solve.json")
    est, obs = S["est"], jload(out / "obs.json")
    sets = request_sets(fr)
    variants = {"raw": fr, "colour": corrected(fr, est, True, False), "depth": corrected(fr, est, False, True),
                "both": corrected(fr, est)}
    for k in range(3):                       # the same corrections on the wrong views (shuffled inside each group)
        r, sh = np.random.default_rng(RNG + k), {}
        for tag in ("web", "p1", "p2", "p3"):
            ns = [n for n in fr if n.startswith(tag) and n != PHOTO]
            sh.update({n: est[m] for n, m in zip(ns, r.permutation(ns))})
        variants[f"shuffled{k}"] = corrected(fr, dict(sh, **{PHOTO: est[PHOTO]}))
    res = {}
    for name, F in variants.items():
        res[name] = {}
        for tag, (mine, early) in sets.items():
            v, pairs = judge([F[n] for n in mine], [F[n] for n in early], F[PHOTO], out / "cf" / name / tag)
            res[name][tag] = {"views": v, "pairs": pairs}
        c = {t: sum(x["verdict"] == "fail" for x in r_["views"].values()) for t, r_ in res[name].items()}
        pc = {t: f"{sum(p['verdict'] == 'fail' for p in r_['pairs'])}/{len(r_['pairs'])}" for t, r_ in res[name].items()}
        print(name, "failed views", c, sum(c.values()), "failing pairs", pc)
    # the bought verdicts must come out again
    was = {t: sorted(f"{t}/{x['name']}" for x in jload(d / "verdict.json")["views"] if x["verdict"] == "fail")
           for t, d in REQ.items()}
    now = {t: sorted(n for n, x in res["raw"][t]["views"].items() if x["verdict"] == "fail") for t in REQ}
    print("raw run reproduces the bought verdicts:", was == now)
    # circularity: the correction of a view estimated without the pair it is judged on
    th = g.load_thresholds(None, "narrow")
    names = list(fr)
    lop = []
    for tag in REQ:
        for n, x in res["raw"][tag]["views"].items():
            for p in x["blamed"] if x["verdict"] == "fail" else []:
                sub = [o for o in obs if {o["a"], o["b"]} != {p["a"], p["b"]}]
                e = {m: dict(est[m]) for m in (p["a"], p["b"])}
                for key, ch in (("red", 0), ("green", 1), ("blue", 2)):
                    s = drift.solve(sub, names, [PHOTO], key)[0]
                    for m in e:
                        e[m].setdefault("rgb", [1, 1, 1])[ch] = math.exp(s[m])
                s = drift.solve(sub, names, [PHOTO], "scale", start={m: math.log(est[m]["scale"]) for m in names})[0]
                row = {"view": n, "other": p["other"], "raw": p["detectors"]}
                for var, (c, d) in {"colour": (1, 0), "depth": (0, 1), "both": (1, 1)}.items():
                    F = [fr[m] if m == PHOTO else drift.apply(fr[m], {
                        **({"gain_rgb": e[m]["rgb"]} if c else {}),
                        **({"scale": est[m]["scale"] * math.exp(s[m])} if d else {})}) for m in (p["a"], p["b"])]
                    rec, _ = g.check_pair(*F)
                    vd = g.verdicts(rec["scores"], th, rec["checked"])
                    row[var] = [k for k, q in vd.items() if q == "fail"] if rec["checked"] else ["not checked"]
                lop.append(row)
    jsave(out / "cf.json", {"reproduces": was == now, "variants": res, "leave_pair_out": lop})


def stage_tied(out):
    """Three more variants for cf.json: only the corrections of well-tied views (drift.tied) are applied."""
    fr, C = load_all(), jload(out / "cf.json")
    est = drift.tied(jload(out / "solve.json")["est"])
    print("views corrected: colour", sum(e["gain"] != 1 for e in est.values()), "depth", sum(e["scale"] != 1 for e in est.values()))
    sets = request_sets(fr)
    for name, (c, d) in {"colour_tied": (True, False), "depth_tied": (False, True), "both_tied": (True, True)}.items():
        F = corrected(fr, est, c, d)
        C["variants"][name] = {}
        for tag, (mine, early) in sets.items():
            v, pairs = judge([F[n] for n in mine], [F[n] for n in early], F[PHOTO], out / "cf" / name / tag)
            C["variants"][name][tag] = {"views": v, "pairs": pairs}
        r_ = C["variants"][name]
        print(name, {t: sum(x["verdict"] == "fail" for x in r_[t]["views"].values()) for t in REQ},
              {t: f"{sum(p['verdict'] == 'fail' for p in r_[t]['pairs'])}/{len(r_[t]['pairs'])}" for t in REQ})
    jsave(out / "cf.json", C)


# --- stage plants ---------------------------------------------------------------------------------------------------
def planted(fr, pairs, est, fixed_names):
    """Raw and corrected scores of cal.plant_all's defects. Corrected: the rest is corrected by ``est`` and held
    fixed; the planted view's own correction is estimated from the planted view."""
    from gigasplat.qa import plant
    good = corrected(fr, est) if PHOTO in fr else {n: drift.apply(f, est[n]) for n, f in fr.items()}
    make = {"paste": lambda x, a: plant.paste_object(x, cal.PASTE_BOX, depth_factor=cal.PASTE_DEPTH),
            "push": lambda x, a: plant.push_depth(x, cal.PUSH_BOX, cal.PUSH_FACTOR),
            "copy": lambda x, a: plant.copy_content(x, a), "turn30": lambda x, a: plant.turn(x, 30.0)}
    rows = []
    for a, b in pairs:
        row = {"a": a, "b": b}
        rest = [good[n] for n in fixed_names if n != b]
        for k, fn in make.items():
            x = fr[b].clone()
            fn(x, fr[a])
            x.derive()
            e, _, _ = drift.estimate(rest + [x], [f.name for f in rest])
            y = drift.apply(x, e[b])
            row[k] = {}
            for var, (p, q) in {"raw": (fr[a], x), "both": (good[a], y)}.items():
                rec = g.check_pair(p, q)[0]
                row[k][var] = {"scores": rec["scores"], "checked": rec["checked"]}
            row[k]["est"] = [round(e[b]["gain"], 3), round(e[b]["scale"], 3)]
        rows.append(row)
    return rows


def caught(rows, var, th):
    out = {}
    for kind, dets in cal.PLANT_DETECTORS.items():
        anyd = 0
        for d in dets:
            k = sum(g.verdicts(r[kind][var]["scores"], th, r[kind][var]["checked"])[d] == "fail" for r in rows)
            out[f"{kind}->{d}"] = k
        for r in rows:
            v = g.verdicts(r[kind][var]["scores"], th, r[kind][var]["checked"])
            anyd += g.worst(v.values()) == "fail"
        out[f"{kind}: any detector"] = anyd
    return dict(out, pairs=len(rows))


def stage_plants(out):
    fr, S = load_all(), jload(out / "solve.json")
    est, th = S["est"], g.load_thresholds(None, "narrow")
    web = [n for n in fr if n.startswith("web/")]
    fixed = [tuple("web/" + r[k].rsplit("/", 1)[-1] for k in "ab")
             for r in jload(ROOT / "work/qa/calibration_p0c/t2_plants.json")]
    # the calibration scene exactly as it was: his 11 frames only, corrected by their own joint solution
    wf = {n: fr[n] for n in web}
    we, _, _ = drift.estimate(list(wf.values()), [PHOTO])
    rows = planted(wf, fixed, we, web)
    good = corrected(wf, we)
    clean = {}
    for var, F in (("raw", wf), ("both", good)):
        recs = [g.check_pair(F[a], F[b])[0] for i, a in enumerate(web) for b in web[i + 1:]]
        recs = [r for r in recs if r["checked"]]
        bad = [f"{r['a']} x {r['b']}" for r in recs if g.worst(g.verdicts(r["scores"], th).values()) == "fail"]
        clean[var] = {"checked": len(recs), "fail": len(bad), "pairs": bad}
    t2 = {"raw": caught(rows, "raw", th), "both": caught(rows, "both", th), "clean": clean}
    print("t2 plants", json.dumps(t2))
    # the same defects on bought views: accepted partner a, passing view b, mutual overlap >= 0.3, clean before
    cf = jload(out / "cf.json")["variants"]["raw"]
    ok = [(p["a"], p["b"]) if p["b"][0] == "p" else (p["b"], p["a"]) for t in ("p2", "p3") for p in cf[t]["pairs"]
          if min(p["overlap_ab"], p["overlap_ba"]) >= 0.3 and p["verdict"] != "fail"]
    ok = sorted(set(ok))
    pick = [ok[int(i * len(ok) / 16)] for i in range(min(16, len(ok)))]
    names = list(fr)
    rows2 = planted(fr, pick, est, names)
    far = {"raw": caught(rows2, "raw", th), "both": caught(rows2, "both", th), "of_pairs": len(ok)}
    print("bought plants", json.dumps(far))
    jsave(out / "plants.json", {"t2": t2, "t2_rows": rows, "bought": far, "bought_rows": rows2})


def stage_mexica(out):
    fr = {f.name: f for f in g.load_frames(MEXICA, 320)}
    names, th = list(fr), g.load_thresholds(None, "wide")
    t0 = time.perf_counter()
    est, _, info = drift.estimate(list(fr.values()), [names[1]], rounds=2)      # 000's pose is known to be wrong
    print(f"mexica estimate {time.perf_counter() - t0:.0f} s {info}")
    pairs = [(r["a"], r["b"]) for r in jload(ROOT / "work/qa/calibration_p0c/mexica_plants.json")]
    rows = planted(fr, pairs, est, names[1:])
    res = {"raw": caught(rows, "raw", th), "both": caught(rows, "both", th),
           "gain_range": [round(min(e["gain"] for e in est.values()), 3), round(max(e["gain"] for e in est.values()), 3)],
           "scale_range": [round(min(e["scale"] for e in est.values()), 3),
                           round(max(e["scale"] for e in est.values()), 3)]}
    print("mexica plants", json.dumps(res), f"{time.perf_counter() - t0:.0f} s")
    jsave(out / "mexica.json", dict(res, rows=rows))


# --- stage tables ---------------------------------------------------------------------------------------------------
def auc(x, y):
    """P(x of a failed view > x of a passed view), ties half."""
    x, y = np.asarray(x, float), np.asarray(y, bool)
    a, b = x[y], x[~y]
    return float(((a[:, None] > b).sum() + 0.5 * (a[:, None] == b).sum()) / max(len(a) * len(b), 1))


def perm_p(x, y, strata, n=5000):
    """Two-sided permutation p of the AUC, failures shuffled inside each stratum (request)."""
    x, y, strata = np.asarray(x, float), np.asarray(y, bool), np.asarray(strata)
    r, idx = np.random.default_rng(RNG), [np.flatnonzero(strata == s) for s in sorted(set(strata))]
    null = np.empty(n)
    for k in range(n):
        z = y.copy()
        for i in idx:
            z[i] = r.permutation(y[i])
        null[k] = auc(x, z)
    c, o = null.mean(), auc(x, y)
    return round((1 + (np.abs(null - c) >= abs(o - c) - 1e-12).sum()) / (n + 1), 4)


def fisher(a, b, c, d):
    """Two-sided Fisher exact p of [[a, b], [c, d]]."""
    r1, c1, n = a + b, a + c, a + b + c + d
    pr = lambda k: math.comb(c1, k) * math.comb(n - c1, r1 - k) / math.comb(n, r1)  # noqa: E731
    ks = range(max(0, r1 + c1 - n), min(r1, c1) + 1)
    return round(sum(pr(k) for k in ks if pr(k) <= pr(a) * (1 + 1e-9)), 4)


def spearman(x, y):
    rk = lambda v: np.argsort(np.argsort(v)).astype(float)  # noqa: E731
    return round(float(np.corrcoef(rk(np.asarray(x)), rk(np.asarray(y)))[0, 1]), 3)


def q(v, d=3):
    return [round(float(x), d) for x in np.percentile(v, [0, 25, 50, 75, 100])] if len(v) else None


def pitch_deg(f):
    return math.degrees(math.asin(max(-1.0, min(1.0, float((f.R @ np.array([0, 0, -1.0]))[1])))))


def equal_partners(raw, sets, n=2000):
    """Is the rising failure rate made by the check (a view fails on its worst pair, later requests have more earlier
    frames)? Thresholds unchanged. ``subset_11``: every request judged against 11 random earlier frames (request 1 had
    11), the blame rule applied anew on the pairs that are left. ``partners_m``: every view judged on m of its checked
    pairs drawn at random (views with fewer than m left out; a failing pair counts when the full run blames the view)."""
    r, out = np.random.default_rng(RNG), {}
    for t, (mine, early) in sets.items():
        P, V = raw[t]["pairs"], raw[t]["views"]
        A = np.array([[mine.index(p["a"]) if p["a"] in mine else -1, mine.index(p["b"]) if p["b"] in mine else -1] for p in P])
        E = np.array([next((early.index(x) for x in (p["a"], p["b"]) if x in early), -1) for p in P])
        bad = np.array([p["verdict"] == "fail" for p in P])

        def failed(keep):
            """Failed views and failing / kept pairs on the kept earlier frames (bool per earlier frame)."""
            on = (E < 0) | keep[E]
            k, m = np.zeros(len(mine)), np.zeros(len(mine))
            for s in (0, 1):
                i = on & (A[:, s] >= 0)
                np.add.at(m, A[i, s], 1); np.add.at(k, A[i, s], bad[i])
            rate, f = k / np.maximum(m, 1), np.zeros(len(mine), bool)
            for j in np.flatnonzero(on & bad):
                a, b = A[j]
                if E[j] >= 0:
                    f[max(a, b)] = True
                else:
                    f[a] |= rate[a] >= rate[b]; f[b] |= rate[b] >= rate[a]
            return int(f.sum()), int((bad & on).sum()), int(on.sum())
        full = failed(np.ones(len(early), bool))
        sub = []
        for _ in range(n):
            keep = np.zeros(len(early), bool)
            keep[r.choice(len(early), 11, replace=False)] = True
            sub.append(failed(keep))
        sub = np.array(sub)
        web = failed(np.array([e.startswith("web/") for e in early]))
        nv, row = len(mine), {"views": len(mine), "earlier_frames": len(early)}
        ck = [x["checked_pairs"] for x in V.values()]
        row.update(checked_pairs_per_view={"mean": round(float(np.mean(ck)), 2), "median": float(np.median(ck)), "max": max(ck),
                                           "views_with_none": sum(c == 0 for c in ck)},
                   pair_fail=[int(bad.sum()), len(P), round(float(bad.mean()), 4)],
                   pair_fail_against_earlier=[int(bad[E >= 0].sum()), int((E >= 0).sum())],
                   pair_fail_inside_request=[int(bad[E < 0].sum()), int((E < 0).sum())],
                   failed_views=full[0], view_rate=round(full[0] / nv, 3),
                   subset_11={"failed_mean": round(float(sub[:, 0].mean()), 2), "rate": round(float(sub[:, 0].mean() / nv), 3),
                              "p2.5_p97.5": [float(x) for x in np.percentile(sub[:, 0], [2.5, 97.5])],
                              "pairs_mean": round(float(sub[:, 2].mean()), 1)},
                   his_11_frames_only={"failed": web[0], "pairs": [web[1], web[2]]})
        # m checked partners per view; bootstrap over the views for the interval
        for m in (1, 2, 4):
            pv = []
            for v in V.values():
                c, b = v["checked_pairs"], sum(x["checked"] for x in v["blamed"])
                if c >= m:
                    pv.append(1 - math.comb(c - b, m) / math.comb(c, m))
            row[f"partners_{m}"] = {"views": len(pv), "rate": round(float(np.mean(pv)), 3) if pv else None,
                                    "ci95": boot_ci(pv, stat=np.mean)}
        out[t] = row
    return out


def stage_tables(out):
    fr, S, C = load_all(), jload(out / "solve.json"), jload(out / "cf.json")
    est, obs, ctx, th = S["est"], jload(out / "obs.json"), S["ctx"], g.load_thresholds(None, "narrow")
    raw = C["variants"]["raw"]
    dist = {n: float(np.linalg.norm(f.p - fr[PHOTO].p)) for n, f in fr.items()}
    ours = [n for n in fr if n[0] == "p"]
    failed = [n for t in REQ for n, x in raw[t]["views"].items() if x["verdict"] == "fail"]
    solid = lambda n, k: n != PHOTO and est[n]["pairs_colour" if k == "gain" else "pairs"] >= 4 and \
        est[n][f"sd_log_{k}"] <= 0.1  # noqa: E731
    T = {"views": {}, "q1": {}, "q2": {}, "q3": {}, "q4": {}, "q5": {}}
    # Q1 / Q2: level per group, per step, along his path
    for k, Q in (("gain", "q1"), ("scale", "q2")):
        for t in ("web", "p1", "p2", "p3"):
            ns = [n for n in fr if n.startswith(t) and solid(n, k)]
            v = [math.log(est[n][k]) for n in ns]
            st = [S[f"step_{k}"][n]["direct"] for n in ns if n in S[f"step_{k}"]]
            T[Q][t] = {"views": len(ns), "of": sum(n.startswith(t) and n != PHOTO for n in fr),
                       k + "_min_q1_med_q3_max": q(np.exp(v)), "median_log": round(float(np.median(v)), 4),
                       "median_log_ci95": boot_ci(v), "step_n": len(st), "step_log_median": round(float(np.median(st)), 4),
                       "step_log_ci95": boot_ci(st), "step_log_q": q(st), "step_share_up": round(float(np.mean(np.array(st) > 0)), 2),
                       "abs_log_median": round(float(np.median(np.abs(v))), 4)}
            if k == "gain":
                T[Q][t]["rgb_over_lum_median"] = [round(float(np.median([est[n]["gain_rgb"][c] / est[n]["gain"] for n in ns])), 3)
                                                  for c in range(3)]
        web = [f"web/{i:03d}" for i in range(1, 11)]
        T[Q]["his_path"] = {"value": [round(est[n][k], 3) for n in web], "sd_log": [est[n][f"sd_log_{k}"] for n in web],
                            "spearman_with_index": spearman(range(10), [est[n][k] for n in web])}
        ns = [n for n in ours if solid(n, k)]
        T[Q]["ours_vs_distance_spearman"] = spearman([dist[n] for n in ns], [est[n][k] for n in ns])
        T[Q]["ours_by_pitch"] = {lab: {"n": len(v), "median": round(float(np.median(v)), 3) if v else None}
                                 for lab, v in (("down", [est[n][k] for n in ns if pitch_deg(fr[n]) < -15]),
                                                ("level", [est[n][k] for n in ns if abs(pitch_deg(fr[n])) <= 15]),
                                                ("up", [est[n][k] for n in ns if pitch_deg(fr[n]) > 15]))}
    # gain or black level? the dark and the bright half of every pair against the joint solution's prediction
    lg = {n: math.log(e["gain"]) for n, e in est.items()}
    co = [o for o in obs if o.get("n_col", 0) >= 500]
    T["q1"]["raw_pair_abs_log"] = q([abs(o["lum"]) for o in co])
    T["q1"]["residual_pair_abs_log"] = q([abs(o["lum"] - lg[o["b"]] + lg[o["a"]]) for o in co])
    T["q1"]["dark_minus_bright_half_abs"] = q([abs(o["lum_dark"] - o["lum_bright"]) for o in co])
    T["q1"]["beta_distance"] = round(S["beta_distance"], 4)
    # warmth: red / blue against the photo, with and without the distance covariate (blue haze between camera and surface)
    rb = [dict(o, lum=o["red"] - o["blue"]) for o in obs if o.get("n_col")]
    x0 = drift.solve(rb, list(fr), [PHOTO], "lum")[0]
    x1, brb, _ = solve_with_distance(rb, list(fr))
    T["q1"]["red_over_blue"] = {"beta_distance": round(brb, 3), **{t: {
        "median": round(float(np.exp(np.median([x0[n] for n in fr if n.startswith(t) and solid(n, "gain")]))), 3),
        "median_distance_removed": round(float(np.exp(np.median([x1[n] for n in fr if n.startswith(t) and solid(n, "gain")]))), 3)}
        for t in ("web", *REQ)}}
    # Q3
    V = {k: {n: x for t in REQ for n, x in C["variants"][k][t]["views"].items()} for k in C["variants"]}
    lop = {}
    for r in C["leave_pair_out"]:
        lop.setdefault(r["view"], []).append(r)
    T["q3"]["failed_views"] = {k: {t: sum(n.startswith(t) and x["verdict"] == "fail" for n, x in v.items()) for t in REQ}
                               for k, v in V.items()}
    T["q3"]["failing_pairs"] = {k: {t: [sum(p["verdict"] == "fail" for p in C["variants"][k][t]["pairs"]),
                                        len(C["variants"][k][t]["pairs"])] for t in REQ} for k in V}
    T["q3"]["metric_medians"] = {k: {m: {t: round(float(np.median([p["scores"][m] for p in C["variants"][k][t]["pairs"]
                                                                   if p["scores"].get(m) is not None])), 4) for t in REQ}
                                     for m in ("depth_med_rel", "colour_l1", "ssim", "freespace_share")} for k in V}
    T["q3"]["new_failures"] = {k: sorted(n for n, x in v.items() if x["verdict"] == "fail" and n not in failed)
                               for k, v in V.items() if k != "raw"}
    T["q3"]["per_view"] = {n: {
        "raw": [[b["other"], b["detectors"], b["overlap"], b["rot_deg"]] for b in V["raw"][n]["blamed"]],
        **{k: V[k][n]["verdict"] for k in V if k != "raw"},
        "both_blamed": [[b["other"], b["detectors"]] for b in V["both"][n]["blamed"]],
        "without_the_pair": {k: all(not r[k] or r[k] == ["not checked"] for r in lop.get(n, [])) for k in ("colour", "depth", "both")},
        "gain": round(est[n]["gain"], 3), "scale": round(est[n]["scale"], 3)} for n in failed}
    # Q4: pairs. His frames among themselves + every request pair, with where they stand
    web = [n for n in fr if n.startswith("web/")]
    P = []
    for i, a in enumerate(web):
        for b in web[i + 1:]:
            r, _ = g.check_pair(fr[a], fr[b])
            if r["checked"]:
                P.append(dict({k: r[k] for k in ("a", "b", "scores", "rot_deg", "dist", "overlap_ab", "overlap_ba")}, req="web",
                              verdict=g.worst(g.verdicts(r["scores"], th).values())))
    P += [dict(p, req=t) for t in REQ for p in raw[t]["pairs"]]
    for p in P:
        p["fail"], p["from_photo"] = p["verdict"] == "fail", max(dist[p["a"]], dist[p["b"]])
        p["ov"] = min(p["overlap_ab"], p["overlap_ba"])
        dz = [np.median(fr[x].depth[fr[x].valid]) for x in (p["a"], p["b"])]
        p["base"] = p["dist"] / float(np.mean(dz))
        kinds = sorted(x[:3].rstrip("/") for x in (p["a"], p["b"]))
        p["kind"] = " x ".join("web" if k == "web" else k for k in kinds)
    tab = lambda key, edges: [{"range": [lo, hi], "fail": sum(p["fail"] for p in P if lo <= p[key] < hi),  # noqa: E731
                               "pairs": sum(lo <= p[key] < hi for p in P)} for lo, hi in zip(edges, edges[1:])]
    T["q4"]["pairs_by_request"] = {t: [sum(p["fail"] for p in P if p["req"] == t), sum(p["req"] == t for p in P)] for t in ("web", *REQ)}
    kinds = sorted({p["kind"] for p in P})
    T["q4"]["pairs_by_kind"] = {k: [sum(p["fail"] for p in P if p["kind"] == k), sum(p["kind"] == k for p in P)] for k in kinds}
    T["q4"]["by_distance_from_photo"] = tab("from_photo", [0, 4, 8, 12, 16, 20, 99])
    T["q4"]["by_rotation"] = tab("rot_deg", [0, 15, 30, 45, 60, 181])
    T["q4"]["by_overlap"] = tab("ov", [0.2, 0.3, 0.4, 0.5, 1.01])
    T["q4"]["by_baseline_over_depth"] = tab("base", [0, 0.1, 0.25, 0.5, 1.0, 99])
    O = [p for p in P if p["req"] != "web"]
    T["q4"]["pair_level"] = {k: {"auc_fail": round(auc([p[k] for p in O], [p["fail"] for p in O]), 3),
                                 "perm_p_within_request": perm_p([p[k] for p in O], [p["fail"] for p in O], [p["req"] for p in O]),
                                 "median_by_request": {t: round(float(np.median([p[k] for p in O if p["req"] == t])), 3) for t in REQ}}
                             for k in ("from_photo", "rot_deg", "ov", "base")}
    T["q4"]["metric_medians"] = {m: {t: round(float(np.median([p["scores"][m] for p in P if p["req"] == t and p["scores"].get(m) is not None])), 4)
                                     for t in ("web", *REQ)} for m in th}
    T["q4"]["metric_over_fail"] = {m: {t: sum(g.level(p["scores"].get(m), th[m]) == "fail" for p in P if p["req"] == t)
                                       for t in ("web", *REQ)} for m in th}
    # partner accuracy: does the earlier partner fail elsewhere (this pair left out)?
    hub = {}
    for p in P:
        for x in (p["a"], p["b"]):
            hub.setdefault(x, []).append(p)
    rows = []
    for p in O:
        for v, e in ((p["a"], p["b"]), (p["b"], p["a"])):
            if v.startswith(p["req"]) and not e.startswith(p["req"]):
                rest = [z for z in hub[e] if z is not p and v not in (z["a"], z["b"])]
                rows.append((p["fail"], sum(z["fail"] for z in rest), len(rest)))
    a = sum(f for f, k, n in rows if k); b = sum(not f for f, k, n in rows if k)
    c = sum(f for f, k, n in rows if not k); d = sum(not f for f, k, n in rows if not k)
    T["q4"]["partner"] = {"partner_fails_elsewhere": [a, a + b], "partner_never_fails_elsewhere": [c, c + d], "fisher_p": fisher(a, b, c, d)}
    T["q4"]["partners_most_failing"] = sorted(([e, sum(z["fail"] for z in ps), len(ps)] for e, ps in hub.items()
                                               if sum(z["fail"] for z in ps) >= 2), key=lambda x: -x[1])
    # was the partner among the frames the request was made from? (its content was given / it was invented apart)
    kind = {}
    for p in O:
        x, e = (p["a"], p["b"]) if p["a"].startswith(p["req"]) else (p["b"], p["a"])
        p["partner"] = "same request" if e.startswith(p["req"]) else "in the context" if e in ctx[x] else "not in the context"
        for key in (p["partner"], f"{p['req']}: {p['partner']}", f"overlap {'>=' if p['ov'] >= 0.3 else '<'} 0.3: {p['partner']}",
                    f"rotation {'<' if p['rot_deg'] < 45 else '>='} 45: {p['partner']}"):
            k, n = kind.get(key, (0, 0))
            kind[key] = (k + p["fail"], n + 1)
    (a, m), (c, o_) = kind["in the context"], kind["not in the context"]
    T["q5"]["partner_context"] = {**{k: list(v) for k, v in sorted(kind.items())}, "fisher_p_in_vs_not": fisher(a, m - a, c, o_ - c)}
    # the same difference with whole views resampled (the pairs of one view are not independent)
    vs = {}
    for p in O:
        if p["partner"] != "same request":
            x = p["a"] if p["a"].startswith(p["req"]) else p["b"]
            cell = vs.setdefault(x, [0, 0, 0, 0])
            i = 0 if p["partner"] == "in the context" else 2
            cell[i] += p["fail"]; cell[i + 1] += 1
    W, r = np.array(list(vs.values()), float), np.random.default_rng(RNG)
    s = W[r.integers(0, len(W), (4000, len(W)))].sum(axis=1)
    d_ = s[:, 2] / np.maximum(s[:, 3], 1) - s[:, 0] / np.maximum(s[:, 1], 1)
    T["q5"]["not_in_minus_in_context_rate"] = {"value": round((c / o_) - (a / m), 3), "views": len(W),
                                               "ci95_views_resampled": [round(float(x), 3) for x in np.percentile(d_, [2.5, 97.5])]}
    # views that would fail if only the context frames (and the request itself) judged them
    T["q5"]["failed_views_judged_by_context_and_request_only"] = {
        t: sum(any(b["other"] in ctx[n] or b["other"].startswith(t) for b in x["blamed"]) for n, x in raw[t]["views"].items()
               if x["verdict"] == "fail") for t in REQ}
    # how far over the limit: the failing pairs' worst value / fail level
    T["q5"]["badness_of_failing_pairs"] = {s: sorted(round(g.badness(p["scores"], th), 2) for p in O if p["fail"] and p["partner"] == s)
                                           for s in ("in the context", "not in the context", "same request")}
    # colour_l1 is an absolute difference (0..1): it grows with the brightness of what is looked at
    lum = {n: float(f.grey[f.valid].mean()) for n, f in fr.items()}
    for p in P:
        p["lum"] = 0.5 * (lum[p["a"]] + lum[p["b"]])
    base_l = float(np.median([p["lum"] for p in P if p["req"] == "web"]))
    T["q4"]["colour_l1_and_brightness"] = {
        "pair_luminance_median": {t: round(float(np.median([p["lum"] for p in P if p["req"] == t])), 3) for t in ("web", *REQ)},
        "spearman_l1_luminance": spearman([p["lum"] for p in O], [p["scores"]["colour_l1"] for p in O]),
        "l1_fails": {t: sum(p["scores"]["colour_l1"] > th["colour_l1"]["fail"] for p in P if p["req"] == t) for t in ("web", *REQ)},
        "l1_fails_at_calibration_brightness": {t: sum(p["scores"]["colour_l1"] * base_l / p["lum"] > th["colour_l1"]["fail"]
                                                      for p in P if p["req"] == t) for t in ("web", *REQ)}}
    # view level: how many failed views a constant pair rate would give, and views that cannot fail (nothing checked)
    pool = sum(p["fail"] for p in O) / len(O)
    T["q4"]["views"] = {t: {"views": len(raw[t]["views"]), "checkable": sum(x["checked_pairs"] > 0 for x in raw[t]["views"].values()),
                            "failed": sum(x["verdict"] == "fail" for x in raw[t]["views"].values()),
                            "checked_pairs_per_view_median": float(np.median([x["checked_pairs"] for x in raw[t]["views"].values()])),
                            "expected_failed_at_pooled_pair_rate": round(sum(1 - (1 - pool) ** x["checked_pairs"] for x in raw[t]["views"].values()), 1)}
                        for t in REQ}
    T["q4"]["pooled_pair_rate"] = round(pool, 4)
    T["q4"]["equal_partners"] = equal_partners(raw, request_sets(fr))
    T["q4"]["failing_of_checked"] = {n: [len(raw[n[:2]]["views"][n]["blamed"]), raw[n[:2]]["views"][n]["checked_pairs"]] for n in failed}
    # Q5
    F, y, st = {}, [], []
    for n in ours:
        x = raw[n[:2]]["views"][n]
        ov = {c: max(g.quick_overlap(fr[n], fr[c]), 0.0) for c in ctx[n]}
        best = max(ov, key=ov.get)
        w = np.array([ov[c] + 1e-6 for c in ctx[n]])
        near = [c for c in ctx[n] if ov[c] > 0.1]
        F[n] = {"best_context_overlap": ov[best], "context_frames_over_0.1": len(near),
                "context_abs_log_gain": float((w * [abs(lg[c]) for c in ctx[n]]).sum() / w.sum()),
                "context_log_gain": float((w * [lg[c] for c in ctx[n]]).sum() / w.sum()),
                "context_abs_log_scale": float((w * [abs(math.log(est[c]["scale"])) for c in ctx[n]]).sum() / w.sum()),
                "context_gain_spread": float(np.ptp([lg[c] for c in near])) if len(near) > 1 else 0.0,
                "own_abs_log_gain": abs(lg[n]), "own_abs_log_scale": abs(math.log(est[n]["scale"])),
                "checked_pairs": x["checked_pairs"], "distance_from_photo": dist[n], "looks_down": float(pitch_deg(fr[n]) < -15),
                "best_context": best, "best_is_ours": float(best[0] == "p"), "rot_to_best": g.rot_deg(fr[n].R, fr[best].R)}
        T["views"][n] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in F[n].items()}
        T["views"][n]["verdict"] = x["verdict"]
        y.append(n in failed); st.append(n[:2])
    can = [i for i, n in enumerate(ours) if F[n]["checked_pairs"] > 0]
    for k in next(iter(F.values())):
        if k == "best_context":
            continue
        v = [F[ours[i]][k] for i in can]
        yy, ss = [y[i] for i in can], [st[i] for i in can]
        T["q5"][k] = {"median_failed": round(float(np.median([a for a, b in zip(v, yy) if b])), 3),
                      "median_not_failed": round(float(np.median([a for a, b in zip(v, yy) if not b])), 3),
                      "auc": round(auc(v, yy), 3), "p_within_request": perm_p(v, yy, ss), "p_pooled": perm_p(v, yy, [0] * len(yy))}
    src = {}
    for i in can:
        b = F[ours[i]]["best_context"]
        kind = "photo" if b == PHOTO else "his later frame" if b[0] == "w" else "our generation"
        k, n = src.get((st[i], kind), (0, 0))
        src[(st[i], kind)] = (k + y[i], n + 1)
    T["q5"]["best_context_source"] = {f"{a}: {b}": list(v) for (a, b), v in sorted(src.items())}
    tot = lambda own: [sum(v[j] for (a, b), v in src.items() if (b == "our generation") == own and a != "p1") for j in (0, 1)]  # noqa: E731
    (a, m), (c, o) = tot(True), tot(False)
    T["q5"]["ours_vs_his_p2_p3"] = {"our_generation": [a, m], "his_or_photo": [c, o], "fisher_p": fisher(a, m - a, c, o - c)}
    T["q5"]["n"] = [sum(y[i] for i in can), len(can)]
    for f in ("plants", "mexica"):
        if (out / f"{f}.json").exists():
            T[f] = {k: v for k, v in jload(out / f"{f}.json").items() if not k.endswith("rows")}
    T["control"], T["control_max_leak_log"], T["reproduces"] = S["control"], S["control_max_leak_log"], C["reproduces"]
    T["est"] = est
    jsave(out / "drift.json", T)
    print("tables ->", out / "drift.json")


# --- stage page -----------------------------------------------------------------------------------------------------
def _font(size):
    for f in ("C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _full(name):
    tag, stem = name.split("/")
    p = WEB / "frames" / f"{stem}.jpg" if tag == "web" else REQ[tag] / "real" / f"{stem}.jpg"
    return np.asarray(Image.open(p).convert("RGB").resize((640, 360), Image.LANCZOS), np.float32) / 255.0


def fixes_picture(T, path, findings):
    """Rows «кадр как есть | после поправки цвета | кадр того же места»: views a correction rescues, then two it does
    not (the largest colour gain among them)."""
    pv, est = T["q3"]["per_view"], T["est"]
    ok = [n for n, x in pv.items() if any(x[k] != "fail" for k in x if k.split("_")[0] in ("colour", "depth", "both") and k != "both_blamed")]
    no = sorted((n for n in pv if n not in ok), key=lambda n: -abs(math.log(est[n]["gain"])))[:2]
    pick = findings.get("rows") or no
    rows = [(n, True) for n in ok[:4]] + [(n, False) for n in pick if n not in ok][:6 - min(len(ok), 4)]
    lab, W, H = 44, 640, 360
    find_ru = findings.get("rows_ru", {})
    im = Image.new("RGB", (3 * W + 20, 40 + len(rows) * (H + lab)), (18, 18, 20))
    dr, f1, f2 = ImageDraw.Draw(im), _font(22), _font(17)
    for j, s in enumerate(("кадр как есть", "после поправки цвета", "кадр того же места")):
        dr.text((j * (W + 10) + 8, 6), s, font=f1, fill=(255, 255, 255))
    for i, (n, good) in enumerate(rows):
        y, x, e = 40 + i * (H + lab), pv[n], est[n]
        a, other = _full(n), x["raw"][0][0]
        fixed = np.clip(a / np.array(e["gain_rgb"], np.float32), 0, 1)
        by = [r for r, k in (("цвета", "colour"), ("глубины", "depth"), ("обеих", "both")) if x[k] != "fail"]
        txt = (f"{n}: проверка проходит после поправки " + " / ".join(by)) if good else f"{n}: поправка не помогает" + (f" ({find_ru[n]})" if n in find_ru else "")
        txt += (f". Яркость ×{e['gain']:.2f}, глубина ×{e['scale']:.3f}. Не сошлось с {other}: "
                + ", ".join({"colour": "цвет", "doubled": "двойная поверхность", "new_object": "новый предмет",
                             "free_space": "пустое место занято", "geometry": "глубина"}.get(d, d) for d in x["raw"][0][1]))
        dr.text((8, y + 10), txt, font=f2, fill=(150, 235, 160) if good else (255, 170, 150))
        for j, img in enumerate((a, fixed, _full(other))):
            im.paste(Image.fromarray((img * 255).astype(np.uint8)), (j * (W + 10), y + lab))
    im.save(path, quality=88)
    return [n for n, _ in rows]


def _svg(series, xlab, ylab, w=560, h=250, ref=1.0):
    """Scatter: series = [(label, colour, [(x, y, tip)])]; a dashed line at ``ref``."""
    pts = [p for _, _, ps in series for p in ps]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min([ref] + [p[1] for p in pts]), max([ref] + [p[1] for p in pts])
    sx = lambda x: 46 + (x - x0) / max(x1 - x0, 1e-9) * (w - 66)  # noqa: E731
    sy = lambda y: h - 34 - (y - y0) / max(y1 - y0, 1e-9) * (h - 60)  # noqa: E731
    s = [f"<svg width='{w}' height='{h}' style='background:#fafafa;border:1px solid #ccc'>",
         f"<line x1='46' x2='{w - 20}' y1='{sy(ref):.1f}' y2='{sy(ref):.1f}' stroke='#888' stroke-dasharray='4 3'/>"]
    for v in (y0, ref, y1):
        s.append(f"<text x='4' y='{sy(v) + 4:.1f}' font-size='11'>{v:.2f}</text>")
    for v in (x0, x1):
        s.append(f"<text x='{sx(v) - 8:.1f}' y='{h - 18}' font-size='11'>{v:.1f}</text>")
    s.append(f"<text x='{w / 2 - 60}' y='{h - 5}' font-size='12'>{html.escape(xlab)}</text>"
             f"<text x='50' y='14' font-size='12'>{html.escape(ylab)}</text>")
    for i, (lab, col, ps) in enumerate(series):
        s.append(f"<text x='{w - 90}' y='{14 + 13 * i}' font-size='11' fill='{col}'>{html.escape(lab)}</text>")
        s += [f"<circle cx='{sx(x):.1f}' cy='{sy(y):.1f}' r='3.4' fill='{col}' fill-opacity='.75'><title>{html.escape(t)}"
              f"</title></circle>" for x, y, t in ps]
    return "".join(s) + "</svg>"


def _table(head, rows):
    e = lambda x: html.escape(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))  # noqa: E731
    return ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>")


def stage_page(out):
    T = jload(out / "drift.json")
    find = jload(out / "findings.json") if (out / "findings.json").exists() else {}     # the review: notes, causes, rows
    rows = fixes_picture(T, out / "fixes.jpg", find)
    est, V, q3, q4, q5 = T["est"], T["views"], T["q3"], T["q4"], T["q5"]
    colr = {"web": "#444", "p1": "#2a7", "p2": "#27c", "p3": "#c33"}
    ser = lambda k: [(t, colr[t], [(V[n]["distance_from_photo"], est[n][k], f"{n} {est[n][k]:.3f}") for n in V  # noqa: E731
                                   if n.startswith(t) and est[n]["pairs_colour"] >= 4]) for t in REQ]
    path = [("web", colr["web"], [(i, est[f"web/{i:03d}"]["gain"], f"web/{i:03d}") for i in range(11)])]
    img = lambda p: "data:image/jpeg;base64," + base64.b64encode((out / p).read_bytes()).decode()  # noqa: E731
    notes, cause = find.get("notes", []), find.get("causes", {})
    ep = q4["equal_partners"]
    h = ["<!doctype html><meta charset='utf-8'><title>Drift study</title><style>body{font:14px sans-serif;margin:18px;"
         "max-width:1240px}table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #bbb;padding:2px 6px;"
         "vertical-align:top;font-size:12px}img{max-width:100%}</style><h1>Why do generations fail more with every request?</h1>",
         f"<p>88 frames («тест 2»): the photo, 10 web frames, 28 + 28 + 21 bought views. Raw re-run reproduces the bought "
         f"verdicts: {T['reproduces']}.</p><ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in notes) + "</ul>",
         "<h2>Is it the check? Pairs, not views</h2>",
         _table(["request", "failed views", "checked pairs per view (mean / median)", "failing pairs", "11 random earlier frames: failed views",
                 "his 11 frames only", "1 partner per view", "2 partners", "4 partners"],
                [[t, f"{x['failed_views']} / {x['views']}", f"{x['checked_pairs_per_view']['mean']} / {x['checked_pairs_per_view']['median']}",
                  f"{x['pair_fail'][0]} / {x['pair_fail'][1]} = {x['pair_fail'][2]:.1%}", x["subset_11"], x["his_11_frames_only"],
                  x["partners_1"], x["partners_2"], x["partners_4"]] for t, x in ep.items()]),
         "<h2>Partner in the request's context or not</h2>", _table(["pairs", "fail, all"], q5["partner_context"].items()),
         "<h2>1. Colour gain on the same surfaces (photo = 1)</h2>", _svg(path, "his path, frame", "gain"),
         _svg(ser("gain"), "distance from the photo", "gain"),
         _table(["group", "numbers"], [(k, v) for k, v in T["q1"].items()]),
         "<h2>2. Depth scale (photo = 1)</h2>", _svg(ser("scale"), "distance from the photo", "scale"),
         _table(["group", "numbers"], [(k, v) for k, v in T["q2"].items()]),
         "<h2>Control: planted on three views</h2>", _table(list(T["control"][0]), [list(c.values()) for c in T["control"]]),
         "<h2>3. Counterfactual, thresholds unchanged</h2>",
         _table(["variant", "failed views", "failing pairs", "newly failing views"],
                [[k, v, q3["failing_pairs"][k], q3["new_failures"].get(k, [])] for k, v in q3["failed_views"].items()]),
         _table(["failed view", "cause (reviewed by eye)", "gain", "scale", "failing / checked pairs", "fails against (detectors, overlap, rotation)", "colour", "depth",
                 "both", "still blamed after both", "passes with a correction made without the pair"],
                [[n, cause.get(n, ""), x["gain"], x["scale"], q4["failing_of_checked"][n], x["raw"], x["colour"], x["depth"], x["both"], x["both_blamed"],
                  x["without_the_pair"]] for n, x in q3["per_view"].items()]),
         "<h3>fixes.jpg</h3>", f"<img src='{img('fixes.jpg')}' alt='fixes'>",
         "<h2>Planted defects still caught</h2>",
         _table(["set", "raw", "after both corrections"], [[k, T[k]["t2"]["raw"] if k == "plants" else T[k]["raw"],
                                                            T[k]["t2"]["both"] if k == "plants" else T[k]["both"]]
                                                           for k in ("plants", "mexica") if k in T]
                + ([["bought views", T["plants"]["bought"]["raw"], T["plants"]["bought"]["both"]]] if "plants" in T else [])),
         "<h2>4. Thresholds with distance and partner</h2>", _table(["table", "numbers"], [(k, v) for k, v in q4.items()]),
         "<h2>5. Context and failure</h2>", _table(["feature", "failed against passed"], [(k, v) for k, v in q5.items()])]
    (out / "drift.html").write_text("\n".join(h), encoding="utf-8")
    print("page:", out / "drift.html", (out / "drift.html").stat().st_size, "bytes; rows", rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", nargs="+", default=["solve", "cf", "tied", "plants", "tables", "page"])
    ap.add_argument("--out", default="work/qa/drift")
    a = ap.parse_args(argv)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    for s in a.stage:
        t0 = time.perf_counter()
        globals()[f"stage_{s}"](out)
        print(f"[{s}] {time.perf_counter() - t0:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
