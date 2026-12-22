"""Why do generations fail more with every request? Diagnosis on frames we already own (no network, CPU only).

``python -X utf8 scripts/qa/drift_study.py --stage solve|cf|plants|mexica|tables|page [--out work/qa/drift]``

Frames: his 11 web frames (``web/000`` = the photo .. ``web/010``) and the three bought requests (``p1/..``, ``p2/..``,
``p3/..``), read from the web-import and pilot-run worktrees (never written). Stages cache their numbers as JSON in
--out; ``tables`` joins them into drift.json and ``page`` writes drift.html and fixes.jpg.

- solve:  joint colour gain and depth scale per view (gigasplat.qa.drift), bootstrap over pairs, distance covariate,
          drift per generation step (target against its own context frames), planted control on three views;
- cf:     the request checks re-run (request_report.build, thresholds unchanged) raw / colour / depth / both and with
          the corrections shuffled between the views; the failing pairs again with a correction estimated WITHOUT them;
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
    cand = sorted((n for n in names if n[:2] in ("p1", "p2", "p3")), key=lambda n: est[n]["pairs_colour"])
    pick = {cand[len(cand) // 10]: (1.2, 1.1), cand[len(cand) // 2]: (0.85, 0.92), cand[-3]: (1.35, 1.06)}
    pl = {n: (drift.apply(f, {"gain_rgb": [1 / pick[n][0]] * 3, "scale": 1 / pick[n][1]}) if n in pick else f)
          for n, f in fr.items()}
    e2, _, _ = drift.estimate(list(pl.values()), [PHOTO])
    ctrl = [{"view": n, "pairs": est[n]["pairs_colour"], "planted_gain": gs[0], "planted_scale": gs[1],
             "got_gain": round(e2[n]["gain"] / est[n]["gain"], 4),
             "got_scale": round(e2[n]["scale"] / est[n]["scale"], 4)} for n, gs in pick.items()]
    leak = max(max(abs(math.log(e2[n]["gain"] / est[n]["gain"])), abs(math.log(e2[n]["scale"] / est[n]["scale"])))
               for n in names if n not in pick)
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
    v = rr.build(frames, earlier, photo, out, pics=0, log=lambda *a: None)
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", nargs="+", default=["solve", "cf", "plants", "tables", "page"])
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
