"""Calibrate gen_checks thresholds on World Labs walks we already own (no network).

``python -X utf8 scripts/qa/calibrate_gen_checks.py --scene t2=DIR --scene mexica=DIR [--exclude mexica:000]
[--out work/qa/calibration] [--write gigasplat/qa/gen_thresholds.json] [--plants 12]``

1. gen_checks on every scene (all pairs; scores do not depend on thresholds) -> per-pair scores. A scene's profile
   is gen_checks.profile_of (median HFOV > 100 deg = "wide", else "narrow"); thresholds are set per profile.
2. Planted defects on up to ``--plants`` pairs per scene with mutual overlap >= 0.3, on the pair's second frame:
   paste an object at 0.5 x the local depth in the frame centre (new_share), push the centre surface x1.5 farther
   (doubled_share), copy the first frame's content into the second pose (copy_score), turn the second camera 30 deg
   (geometry and colour metrics).
3. Per metric from the clean checked pairs of the profile (pairs touching an excluded frame are known defects, left
   out): warn = clean p95; fail = geometric midpoint of clean p99 and planted p10 when the planted defects sit above
   clean p99 (mirrored for ssim, low is bad), else clean p99. Clean always 0 (copies): fail = planted p10 / 2,
   warn = fail / 2.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gigasplat.qa import gen_checks as g, plant  # noqa: E402

METRICS = list(g.DEFAULT_THRESHOLDS)
PLANT_METRICS = {"depth_med_rel": "turn30", "depth_share10": "turn30", "colour_l1": "turn30", "ssim": "turn30",
                 "freespace_share": "push", "doubled_share": "push", "new_share": "paste", "copy_score": "copy"}
PASTE_BOX, PASTE_DEPTH = (0.42, 0.35, 0.58, 0.6), 0.5
PUSH_BOX, PUSH_FACTOR = (0.3, 0.3, 0.7, 0.7), 1.5


def arg_list(argv, name):
    return [argv[i + 1] for i, a in enumerate(argv) if a == name]


def pct(v, q):
    return float(np.percentile(v, q)) if len(v) else None


def stats(v):
    v = [x for x in v if x is not None]
    return {"n": len(v), **{f"p{q}": (round(pct(v, q), 4) if v else None) for q in (1, 5, 10, 50, 90, 95, 99)},
            "min": round(min(v), 4) if v else None, "max": round(max(v), 4) if v else None}


def plant_all(a, b):
    """Scores of the four planted defects on (a, b's clone)."""
    row = {"a": a.name, "b": b.name}
    x = b.clone(); plant.paste_object(x, PASTE_BOX, depth_factor=PASTE_DEPTH); row["paste"] = g.check_pair(a, x)[0]
    x = b.clone(); plant.push_depth(x, PUSH_BOX, PUSH_FACTOR); row["push"] = g.check_pair(a, x)[0]
    x = b.clone(); plant.copy_content(x, a); row["copy"] = g.check_pair(a, x)[0]
    x = b.clone(); plant.turn(x, 30.0); row["turn30"] = g.check_pair(a, x)[0]
    for k in ("paste", "push", "copy", "turn30"):
        r = row[k]
        row[k] = {"scores": r["scores"], "checked": r["checked"],
                  "regions": [{kk: vv for kk, vv in q.items() if kk != "_idx"} for q in r["regions"]]}
    return row


def plants_for(frames, pairs, n, excluded):
    by = {f.name: f for f in frames}
    ok = [p for p in pairs if p["checked"] and min(p["overlap_ab"], p["overlap_ba"]) >= 0.3
          and p["a"] not in excluded and p["b"] not in excluded]
    ok.sort(key=lambda p: (p["a"], p["b"]))
    pick = [ok[int(i * len(ok) / n)] for i in range(min(n, len(ok)))] if ok else []
    return [plant_all(by[p["a"]], by[p["b"]]) for p in pick]


def rule(clean, planted, bad):
    c = [x for x in clean if x is not None]
    pl = [x for x in planted if x is not None]
    if bad == "high":
        warn, c99 = pct(c, 95), pct(c, 99)
        p10 = pct(pl, 10) if pl else None
        if c99 <= 1e-6 and p10:
            fail, how = p10 / 2, "clean all 0: planted p10 / 2"
            warn = fail / 2
        elif p10 is not None and p10 > c99:
            fail, how = math.sqrt(c99 * p10), "midpoint(clean p99, planted p10)"
        else:
            fail, how = c99, "clean p99 (planted p10 not above it)"
        fail = max(fail, warn * 1.05 + 1e-4)
    else:
        warn, c1 = pct(c, 5), pct(c, 1)
        p90 = pct(pl, 90) if pl else None
        if p90 is not None and p90 < c1:
            fail, how = math.sqrt(c1 * max(p90, 1e-4)), "midpoint(clean p1, planted p90)"
        else:
            fail, how = c1, "clean p1 (planted p90 not below it)"
        fail = min(fail, warn * 0.95)
    return round(warn, 4), round(fail, 4), how


def rate(vals, fail, bad):
    v = [x for x in vals if x is not None]
    return round(float(np.mean([(x > fail) if bad == "high" else (x < fail) for x in v])), 3) if v else None


def main(argv):
    scenes = dict(s.split("=", 1) for s in arg_list(argv, "--scene"))
    excluded = {}
    for e in arg_list(argv, "--exclude"):
        sc, fr = e.split(":", 1)
        excluded.setdefault(sc, set()).update(fr.split(","))
    out = ROOT / (arg_list(argv, "--out") or ["work/qa/calibration"])[0]
    write = arg_list(argv, "--write")
    nplants = int((arg_list(argv, "--plants") or ["12"])[0])
    out.mkdir(parents=True, exist_ok=True)
    report = {"date": time.strftime("%Y-%m-%d"), "scenes": {}, "params": g.PIX,
              "plants": {"paste": [PASTE_BOX, PASTE_DEPTH], "push": [PUSH_BOX, PUSH_FACTOR], "turn_deg": 30}}
    per_profile = {}
    for tag, path in scenes.items():
        t0 = time.perf_counter()
        frames = g.load_frames(path, 320)
        res = g.run(frames, (), out / tag, pics=0, thresholds=g.DEFAULT_THRESHOLDS)
        excl = {f.name for f in frames if f.name.rsplit("/", 1)[-1] in excluded.get(tag, set())}
        chk = [p for p in res["pairs"] if p["checked"]]
        cl = [p for p in chk if p["a"] not in excl and p["b"] not in excl]
        known = [p for p in chk if p["a"] in excl or p["b"] in excl]
        pl = plants_for(frames, res["pairs"], nplants, excl)
        (out / f"{tag}_plants.json").write_text(json.dumps(pl, indent=1), encoding="utf-8")
        prof = per_profile.setdefault(res["profile"], {"scenes": [], "clean": {m: [] for m in METRICS},
                                                       "planted": {m: [] for m in METRICS}, "known": []})
        prof["scenes"].append(tag)
        prof["known"] += [(tag, p) for p in known]
        for m in METRICS:
            prof["clean"][m] += [p["scores"].get(m) for p in cl]
            prof["planted"][m] += [r[PLANT_METRICS[m]]["scores"].get(m) for r in pl]
        report["scenes"][tag] = {
            "source": str(path), "profile": res["profile"], "frames": len(frames), "pairs": res["n_pairs"],
            "overlapping": res["n_overlapping"], "checked": len(chk), "clean_checked": len(cl),
            "excluded_frames": sorted(excl), "known_defect_pairs": len(known),
            "clean": {m: stats([p["scores"].get(m) for p in cl]) for m in METRICS},
            "known_defect": {m: stats([p["scores"].get(m) for p in known]) for m in METRICS} if known else None,
            "planted": {m: stats([r[PLANT_METRICS[m]]["scores"].get(m) for r in pl]) for m in METRICS},
            "plant_pairs": len(pl), "seconds": round(time.perf_counter() - t0, 1)}
        print(f"{tag} ({res['profile']}): {len(frames)} frames, {res['n_pairs']} pairs, {res['n_overlapping']} "
              f"overlapping, {len(chk)} checked, {len(cl)} clean, {len(known)} known-defect, {len(pl)} planted pairs, "
              f"{report['scenes'][tag]['seconds']} s")
    profiles = {}
    for name, prof in per_profile.items():
        th = {}
        print(f"profile {name} ({', '.join(prof['scenes'])}):")
        for m in METRICS:
            bad = g.DEFAULT_THRESHOLDS[m]["bad"]
            warn, fail, how = rule(prof["clean"][m], prof["planted"][m], bad)
            th[m] = {"warn": warn, "fail": fail, "bad": bad, "rule": how, "planted_defect": PLANT_METRICS[m],
                     "planted_fail_rate": rate(prof["planted"][m], fail, bad),
                     "clean_fail_rate": rate(prof["clean"][m], fail, bad),
                     "clean": stats(prof["clean"][m]), "planted": stats(prof["planted"][m])}
            c, p = th[m]["clean"], th[m]["planted"]
            print(f"  {m:14s} warn {warn:<7} fail {fail:<7} clean p50/p95/p99/max {c['p50']}/{c['p95']}/{c['p99']}/"
                  f"{c['max']} planted p10/p50 {p['p10']}/{p['p50']} -> planted fail {th[m]['planted_fail_rate']}, "
                  f"clean fail {th[m]['clean_fail_rate']} ({how})")
        if prof["known"]:
            v = [g.worst(g.verdicts(p["scores"], th, True).values()) for _, p in prof["known"]]
            kv = {k: v.count(k) for k in ("pass", "warn", "fail")}
            for tag in {t for t, _ in prof["known"]}:
                report["scenes"][tag]["known_defect_verdicts"] = kv
            print(f"  known-defect pairs verdicts: {kv}")
        profiles[name] = {"scenes": prof["scenes"], "metrics": th}
    report["profiles"] = profiles
    (out / "calibration.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    if write:
        doc = {"date": report["date"], "source": {t: s["source"] for t, s in report["scenes"].items()},
               "method": "scripts/qa/calibrate_gen_checks.py: per profile, warn = clean p95; fail = geometric "
                         "midpoint of clean p99 and planted p10 when separable (ssim mirrored), else clean p99",
               "excluded_known_defects": {t: s["excluded_frames"] for t, s in report["scenes"].items()},
               "plants": report["plants"], "params": g.PIX,
               "profiles": {n: {"scenes": p["scenes"], "metrics": {m: {k: v for k, v in t.items()
                                                                      if k not in ("clean", "planted")}
                                                                  for m, t in p["metrics"].items()}}
                            for n, p in profiles.items()}}
        pathlib.Path(write[0]).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        print("written", write[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
