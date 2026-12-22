"""Calibrate the geometry-only check of pairs the full check leaves out (P0e): one-sided overlap, large turns.

The full check needs a mutual overlap >= PIX["verdict_overlap"] (0.2 both ways); it never had a limit on the turn
(max_axis_deg is a pixel's angle off the optical axis). Pairs with only one side above 0.2 got no verdict, however bad
their geometry. Here every DIRECTION (src -> ref) of a pair is a test of its own: src's points against what ref sees
along its rays. A surface of src that is too near or extra shows there, and so does one of ref that is too far.

What came out (22.12.2026): such a pair is a veto, not an acceptance. It fails a frame whose surface the partner's points
stand in front of, but it misses most defects planted in the frame it would accept (stage ``own``).

Stages (each about a minute; results in ``--out``, default work/qa/turn):

- ``pairs --scene NAME=SPEC``   both directions of every pair with quick overlap >= 0.05 -> pairs_NAME.json
- ``plants --scene NAME=SPEC``  P0c's defects (object at 0.5 x the depth, surface x1.5 farther, both also at P0c's
  place in the frame centre) in pairs of each turn bin, put where the partner looks -> plants_NAME.json
- ``own --scene NAME=SPEC``     defects in the frame that a one-sided pair would accept -> own_NAME.json (after fit)
- ``bought``                    the pairs of the bought requests (drift_study's sets) -> pairs_bought.json; a pair is
  "verified" when both views were accepted with at least one full check (held-out clean set, not used for thresholds)
- ``fit [--write FILE]``        thresholds from the clean one-sided directions (calibrate_gen_checks.rule), false alarm
  and catch rates per detector and turn bin, the turn limit per detector: the largest bin edge up to which every scene
  with >= 10 clean directions in the bin keeps false alarms <= 5 % and the planted defects a partner can see are caught
  in >= 50 % -> fit.json, and FILE (gigasplat/qa/gen_thresholds_geometry.json)

SPEC is a gen_checks folder spec, or ``scan:DIR`` = renders of a scan (cameras.json with image_file, vNN.npz depth).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gigasplat.qa import gen_checks as g, plant  # noqa: E402

BINS = ((0, 30), (30, 60), (60, 90), (90, 120), (120, 181))
KEEP = ("overlap", "overlap_all", "hidden", "n", "depth_med_rel", "depth_share10", "colour_l1", "ssim",
        "freespace_share", "doubled_share", "new_share", "front_thr", "far_skipped")
PASTE_WH, PASTE_DEPTH = (0.16, 0.25), 0.5          # calibrate_gen_checks' sizes
PUSH_WH, PUSH_FACTOR = (0.4, 0.4), 1.5


def turn_bin(deg):
    return next(f"{a}-{min(b, 180)}" for a, b in BINS if a <= deg < b)


def load(spec):
    if not spec.startswith("scan:"):
        return g.load_frames(spec, 320)
    d = pathlib.Path(spec[5:])
    out = []
    for it in json.loads((d / "cameras.json").read_text(encoding="utf-8"))["frames"]:
        k0, e = it["camera"]["intrinsics"], it["camera"]["extrinsics"]
        s = k0["width"] // 320
        stem = pathlib.Path(it["image_file"]).stem
        rgb = np.asarray(Image.open(d / it["image_file"]).convert("RGB"), np.float32) / 255.0
        h, w = rgb.shape[0] // s, rgb.shape[1] // s
        rgb = rgb[:h * s, :w * s].reshape(h, s, w, s, 3).mean(axis=(1, 3))
        dep = np.load(d / f"{stem}.npz")["depth"][s // 2::s, s // 2::s][:h, :w].copy()
        k = {**{x: k0[x] / s for x in ("fx", "fy", "cx", "cy")}, "width": w, "height": h}
        out.append(g.Frame(f"scan/{stem}", rgb.astype(np.float32), dep, np.isfinite(dep).astype(np.float32), k,
                           g.quat_xyzw(e["quaternion"]), e["position"], False, s))
    return out


def ray_deg(a, b, step=4):
    """Median angle between the two frames' rays to a's points that b sees (the parallax; the turn of a camera on the
    spot leaves it 0)."""
    _, _, X = g._lift(a, step)
    u, v, z = g._project(X, b)
    h, w = b.depth.shape
    m = (z > 1e-6) & (u > -0.5) & (v > -0.5) & (u < w - 0.5) & (v < h - 0.5)
    if m.sum() < 10:
        return None
    p, q = X[m] - a.p, X[m] - b.p
    c = (p * q).sum(1) / np.maximum(np.linalg.norm(p, axis=1) * np.linalg.norm(q, axis=1), 1e-9)
    return round(float(np.degrees(np.median(np.arccos(np.clip(c, -1, 1))))), 1)


def slim(res):
    return {k: (round(float(res[k]), 4) if res.get(k) is not None else None) for k in KEEP if k in res}


def pair_row(a, b):
    if max(g.quick_overlap(a, b), g.quick_overlap(b, a)) < 0.05:
        return []
    return [{"a": a.name, "b": b.name, "turn": round(g.rot_deg(a.R, b.R), 2), "ray": ray_deg(a, b),
             "dist": round(float(np.linalg.norm(a.p - b.p)), 3), "ab": slim(g.check_direction(a, b)[0]),
             "ba": slim(g.check_direction(b, a)[0])}]


def stage_bought(out):
    import drift_study as ds
    fr, t0 = ds.load_all(), time.perf_counter()
    good = {n for n in fr if n.startswith("web/")}
    for tag, d in ds.REQ.items():
        use = {x["name"]: x["use_for_fusion"] or bool(x.get("holdout")) for x in ds.jload(d / "verdict.json")["views"]}
        for x in ds.jload(d / "report" / "verdict.json")["frames"]:
            n = x["frame"].rsplit("/", 1)[-1]
            if x["verdict"] != "fail" and x["checked_pairs"] and use.get(n):
                good.add(f"{tag}/{n}")
    rows = [dict(r, request=tag, verified=r["a"] in good and r["b"] in good)
            for tag, (mine, early) in ds.request_sets(fr).items() for i, a in enumerate(mine)
            for b in mine[i + 1:] + early for r in pair_row(fr[a], fr[b])]
    (out / "pairs_bought.json").write_text(json.dumps({"scene": "bought", "profile": "narrow", "pairs": rows}),
                                           encoding="utf-8")
    print("bought", len(rows), "pairs", sum(r["verified"] for r in rows), "verified", len(good), "good views",
          round(time.perf_counter() - t0, 1), "s")


def stage_pairs(name, spec, out):
    fr, t0 = load(spec), time.perf_counter()
    rows = [r for i, a in enumerate(fr) for b in fr[i + 1:] for r in pair_row(a, b)]
    doc = {"scene": name, "spec": spec, "profile": g.profile_of(fr), "frames": len(fr), "params": g.PIX, "pairs": rows}
    (out / f"pairs_{name}.json").write_text(json.dumps(doc), encoding="utf-8")
    print(name, doc["profile"], len(fr), "frames", len(rows), "pairs", round(time.perf_counter() - t0, 1), "s")


# --- plants -----------------------------------------------------------------------------------------------------------
def _boxes(wh):
    w, h = wh
    return [(x, y, x + w, y + h) for y in np.linspace(0.02, 0.98 - h, 4) for x in np.linspace(0.02, 0.98 - w, 6)]


def _paste_seen(x, a, box):
    """Share of the pasted object's pixels that a looks through: in a's image, in front of a's surface."""
    m = plant._ellipse(x, box)
    loc = x.depth[m & x.valid]
    if loc.size < 0.5 * m.sum():
        return 0.0
    y = x.clone()
    y.depth = np.where(m, float(np.median(loc)) * PASTE_DEPTH, np.nan)
    y.conf = m.astype(np.float32)
    y.derive()
    _, _, X = g._lift(y)
    u, v, z = g._project(X, a)
    h, w = a.depth.shape
    ui, vi = np.rint(u), np.rint(v)
    ins = (z > 1e-6) & (ui >= 0) & (vi >= 0) & (ui < w) & (vi < h)
    ui, vi = np.where(ins, ui, 0).astype(int), np.where(ins, vi, 0).astype(int)
    ins &= a.valid[vi, ui] & g.in_cone(a, u, v) & (z < 0.9 * a.depth[vi, ui])
    ys, xs = np.nonzero(m)
    return float((ins & g.in_cone(x, xs, ys)).sum() / max(m.sum(), 1)) if len(ins) == len(ys) else 0.0


def _push_hits(x, a):
    """Map on x's grid: a's points that lie on x's surface there (within 20 %)."""
    ys, xs, X = g._lift(a)
    u, v, z = g._project(X, x)
    h, w = x.depth.shape
    ui, vi = np.rint(u), np.rint(v)
    ins = (z > 1e-6) & (ui >= 0) & (vi >= 0) & (ui < w) & (vi < h)
    ui, vi = np.where(ins, ui, 0).astype(int), np.where(ins, vi, 0).astype(int)
    with np.errstate(invalid="ignore", divide="ignore"):
        ins &= x.valid[vi, ui] & (np.abs(z / x.depth[vi, ui] - 1) < 0.2)
    ins &= g.in_cone(a, xs, ys) & g.in_cone(x, u, v) & (a.depth[ys, xs] <= g.far_limit(a))
    m = np.zeros((h, w), np.int32)
    np.add.at(m, (vi[ins], ui[ins]), 1)
    return m, max(int(g.in_cone(a, xs, ys).sum()), 1)


def plant_pair(a, b):
    """P0c's object and pushed surface in b: where a looks best, and at P0c's place (the frame centre)."""
    row = {"a": a.name, "b": b.name, "turn": round(g.rot_deg(a.R, b.R), 2)}
    centre = lambda wh: (0.5 - wh[0] / 2, 0.475 - wh[1] / 2, 0.5 + wh[0] / 2, 0.475 + wh[1] / 2)  # noqa: E731
    seen = [(_paste_seen(b, a, bx), bx) for bx in _boxes(PASTE_WH)]
    hits, n_a = _push_hits(b, a)
    push = [(float(hits[plant._ellipse(b, bx)].sum() / n_a), bx) for bx in _boxes(PUSH_WH)]
    for kind, (s, bx) in {"paste": max(seen), "push": max(push),
                          "paste_c": (_paste_seen(b, a, centre(PASTE_WH)), centre(PASTE_WH)),
                          "push_c": (float(hits[plant._ellipse(b, centre(PUSH_WH))].sum() / n_a),
                                     centre(PUSH_WH))}.items():
        x = b.clone()
        if kind.startswith("paste"):
            plant.paste_object(x, bx, depth_factor=PASTE_DEPTH)
        else:
            plant.push_depth(x, bx, PUSH_FACTOR)
        row[kind] = {"seen": round(s, 4), "ab": slim(g.check_direction(a, x)[0]), "ba": slim(g.check_direction(x, a)[0])}
    return row


def stage_plants(name, spec, out, per_bin, min_ov):
    doc = json.loads((out / f"pairs_{name}.json").read_text(encoding="utf-8"))
    by, rows, t0 = {f.name: f for f in load(spec)}, [], time.perf_counter()
    for lo, hi in BINS:
        for one_sided in (False, True):
            c = [(p, w) for p in doc["pairs"] for w in ("ab", "ba") if lo <= p["turn"] < hi and not skip(p)
                 and p[w]["overlap"] >= min_ov and "n" in p[w]
                 and (min(p["ab"]["overlap"], p["ba"]["overlap"]) < g.PIX["verdict_overlap"]) == one_sided]
            pick = [c[int(i * len(c) / per_bin)] for i in range(per_bin)] if len(c) > per_bin else c
            for p, w in pick:
                # the covered direction runs once from the planted frame (object) and once to it (pushed surface)
                src, ref = (p["a"], p["b"]) if w == "ab" else (p["b"], p["a"])
                r1, r2 = plant_pair(by[ref], by[src]), plant_pair(by[src], by[ref])
                rows.append({"turn": p["turn"], "one_sided": one_sided, "src": src, "ref": ref, "clean": p[w],
                             **{k: {"seen": r1[k]["seen"], **r1[k]["ba"]} for k in ("paste", "paste_c")},
                             **{k: {"seen": r2[k]["seen"], **r2[k]["ab"]} for k in ("push", "push_c")}})
    (out / f"plants_{name}.json").write_text(json.dumps({"scene": name, "profile": doc["profile"], "rows": rows}),
                                             encoding="utf-8")
    print(name, len(rows), "planted directions", round(time.perf_counter() - t0, 1), "s")


def own_defects(x0, ref):
    """Defects in the frame a one-sided pair would ACCEPT (x0: its pixels lie in ref, few of ref's in it), where ref
    looks: an object at half depth, the surface x0.67 (too near) and x1.5 (too far), and the whole frame's depth x0.67
    and x1.5. Scores of the only tested direction."""
    row = {"clean": slim(g.check_direction(x0, ref)[0])}
    ys, xs, X = g._lift(x0)
    u, v, z = g._project(X, ref)
    h, w = ref.depth.shape
    ins = (z > 1e-6) & (u > -0.5) & (v > -0.5) & (u < w - 0.5) & (v < h - 0.5)
    m = np.zeros(x0.depth.shape, bool)
    m[ys[ins], xs[ins]] = True
    push = max((float(m[plant._ellipse(x0, bx)].mean()), bx) for bx in _boxes(PUSH_WH))
    seen = max((_paste_seen(x0, ref, bx), bx) for bx in _boxes(PASTE_WH))
    for kind, (s, bx) in {"object": seen, "near": push, "far": push, "all_near": (1.0, None), "all_far": (1.0, None)}.items():
        x = x0.clone()
        if kind == "object":
            plant.paste_object(x, bx, depth_factor=PASTE_DEPTH)
        elif bx:
            plant.push_depth(x, bx, PUSH_FACTOR if kind == "far" else 1 / PUSH_FACTOR)
        else:
            x.depth = x.depth * (PUSH_FACTOR if kind == "all_far" else 1 / PUSH_FACTOR)
            x.derive()
        row[kind] = {"seen": round(s, 4), **slim(g.check_direction(x, ref)[0])}
    return row


def stage_own(name, spec, out, per_bin, min_ov):
    doc = json.loads((out / f"pairs_{name}.json").read_text(encoding="utf-8"))
    by, rows, t0 = {f.name: f for f in load(spec)}, [], time.perf_counter()
    for lo, hi in BINS:
        c = [(p, w) for p in doc["pairs"] for w in ("ab", "ba") if lo <= p["turn"] < hi and not skip(p) and "n" in p[w]
             and p[w]["overlap"] >= min_ov and min(p["ab"]["overlap"], p["ba"]["overlap"]) < g.PIX["verdict_overlap"]]
        for p, w in [c[int(i * len(c) / per_bin)] for i in range(per_bin)] if len(c) > per_bin else c:
            x, ref = (p["a"], p["b"]) if w == "ab" else (p["b"], p["a"])
            rows.append({"turn": p["turn"], "frame": x, "ref": ref, **own_defects(by[x], by[ref])})
    (out / f"own_{name}.json").write_text(json.dumps({"scene": name, "profile": doc["profile"], "rows": rows}),
                                          encoding="utf-8")
    geo = g.load_geometry(doc["profile"])["metrics"]
    bad = lambda r: ("freespace_share" in r and (r["freespace_share"] > geo["freespace_share"]["fail"]  # noqa: E731
                     or r["doubled_share"] + r["new_share"] > geo["front_share"]["fail"]))
    print(name, doc["profile"], len(rows), "frames that a one-sided pair would accept,", round(time.perf_counter() - t0, 1),
          "s; share failed, by defect in the frame itself:")
    for lo, hi in ((0, 60), (60, 120), (120, 181), (0, 181)):
        r = [q for q in rows if lo <= q["turn"] < hi]
        if r:
            print(f"   turn {lo}-{min(hi, 180)} n {len(r)}: " + ", ".join(f"{k} {np.mean([bad(q[k]) for q in r]):.2f}" for k in
                  ("clean", "object", "near", "far", "all_near", "all_far")))


def skip(p):
    """Mexica's frame 000 carries a known 36.87 deg pose defect (excluded in P0 and P0c too)."""
    return any(x in ("web/000",) for x in (p["a"], p["b"]))


# --- fit --------------------------------------------------------------------------------------------------------------
# front_region = doubled + new object together: the split between them is a colour test, and colour is what a turn breaks
GEO = {"free_space": ("freespace_share", "push"), "doubled": ("doubled_share", "push"), "new_object": ("new_share", "paste"),
       "front_region": ("front_share", "push")}
SEEN = {"paste": 0.5, "push": 0.05}                # a plant counts when the partner can see it: half of the object's
#                                                    pixels, or 5 % of the partner's pixels on the pushed surface
FA_MAX, CATCH_MIN, N_MIN = 0.05, 0.5, 10


def directions(doc, min_ov, one_sided=True):
    """Clean tested directions [(turn, row)] of a pairs file."""
    out = []
    for p in doc["pairs"]:
        if skip(p) or p.get("verified") is False:
            continue
        mutual = min(p["ab"]["overlap"], p["ba"]["overlap"]) >= g.PIX["verdict_overlap"]
        out += [(p["turn"], p[w]) for w in ("ab", "ba") if "n" in p[w] and p[w]["overlap"] >= min_ov
                and mutual != one_sided]
    return out


def with_front(r):
    if r.get("doubled_share") is not None:
        r["front_share"] = round(r["doubled_share"] + r["new_share"], 4)
    return r


def share(v, thr):
    return round(float(np.mean([x > thr for x in v])), 3) if v else None


def stage_fit(out, min_ov, write):
    from calibrate_gen_checks import rule
    pairs = {p.stem[6:]: json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("pairs_*.json"))}
    plants = {p.stem[7:]: json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("plants_*.json"))}
    for d in pairs.values():
        for q in d["pairs"]:
            with_front(q["ab"]), with_front(q["ba"])
    for d in plants.values():
        for q in d["rows"]:
            [with_front(q[k]) for k in ("paste", "push", "paste_c", "push_c")]
    res = {"date": time.strftime("%Y-%m-%d"), "min_overlap": min_ov, "rule": [FA_MAX, CATCH_MIN, N_MIN], "profiles": {}}
    names = [turn_bin(lo) for lo, _ in BINS]
    for prof in ("narrow", "wide"):
        sc = [s for s in plants if pairs[s]["profile"] == prof]
        clean = {s: directions(pairs[s], min_ov) for s in sc}
        held = {s: directions(pairs[s], min_ov) for s in pairs if s not in plants and pairs[s]["profile"] == prof}
        rows = {s: [r for r in plants[s]["rows"] if r["one_sided"]] for s in sc}
        P = res["profiles"][prof] = {"scenes": {s: len(clean[s]) for s in sc}, "metrics": {}}
        old = g.load_thresholds(None, prof)
        for det, (m, kind) in GEO.items():
            seen = [r for s in sc for r in rows[s] if r[kind]["seen"] >= SEEN[kind]]
            warn, fail, how = rule([r[m] for s in sc for _, r in clean[s]], [r[kind].get(m) or 0.0 for r in seen], "high")
            tab, limit, go = {}, 0, True
            for (lo, hi), b in zip(BINS, names):
                fa = {s: (share([r[m] for t, r in x if lo <= t < hi], fail), sum(lo <= t < hi for t, _ in x))
                      for s, x in {**clean, **held}.items()}
                hit = {s: [r[kind].get(m) or 0.0 for r in rows[s] if lo <= r["turn"] < hi
                           and r[kind]["seen"] >= SEEN[kind]] for s in sc}
                every = [x for v in hit.values() for x in v]
                tab[b] = {"false_alarm": fa, "catch": [share(every, fail), len(every)],
                          "catch_by_scene": {s: [share(v, fail), len(v)] for s, v in hit.items()}}
                big = [f for s, (f, n) in fa.items() if n >= N_MIN and s in clean]
                go = go and bool(big) and max(big) <= FA_MAX and (share(every, fail) or 0) >= CATCH_MIN
                limit = min(hi, 180) if go else limit
            P["metrics"][m] = {"detector": det, "warn": warn, "fail": fail, "bad": "high", "rule": how,
                               "max_turn_deg": limit, "old_fail": old.get(m, {}).get("fail"), "bins": tab}
            print(f"{prof} {det}: warn {warn} fail {fail} (old {old.get(m, {}).get('fail')}; {how}) turn limit {limit}")
            for b, x in tab.items():
                print(f"   {b:8s} false alarm " + ", ".join(f"{s} {f} of {n}" for s, (f, n) in x["false_alarm"].items())
                      + f" | catch {x['catch'][0]} of {x['catch'][1]} {x['catch_by_scene']}")
        # the unsplit region share takes the place of its two parts when it holds at least as far as the doubled one
        M = P["metrics"]
        if M["front_share"]["max_turn_deg"] >= M["doubled_share"]["max_turn_deg"] > 0:
            for m in ("doubled_share", "new_share"):
                M[m]["replaced_by"] = "front_share"
        # any used detector, and the colour of the same directions under the old thresholds
        for b, (lo, hi) in zip(names, BINS):
            use = {m: v["fail"] for m, v in M.items()
                   if min(hi, 180) <= v["max_turn_deg"] and "replaced_by" not in v}
            bad = lambda r, u=use: any((r.get(m) or 0.0) > t for m, t in u.items())  # noqa: E731
            col = lambda r: (r["colour_l1"] > old["colour_l1"]["fail"]  # noqa: E731
                             or (r["ssim"] is not None and r["ssim"] < old["ssim"]["fail"]))
            r_ = {"any_false_alarm": {}, "any_catch": {}, "colour_old_one_sided": {}, "colour_old_mutual": {}}
            for s in list(clean) + list(held):
                x = [r for t, r in {**clean, **held}[s] if lo <= t < hi]
                y = [r for t, r in directions(pairs[s], min_ov, False) if lo <= t < hi]
                r_["any_false_alarm"][s] = [round(float(np.mean([bad(r) for r in x])), 3), len(x)] if x else None
                r_["colour_old_one_sided"][s] = [round(float(np.mean([col(r) for r in x])), 3), len(x)] if x else None
                r_["colour_old_mutual"][s] = [round(float(np.mean([col(r) for r in y])), 3), len(y)] if y else None
            for kind in ("paste", "push", "paste_c", "push_c"):
                v = [r for s in sc for r in rows[s] if lo <= r["turn"] < hi and r[kind]["seen"] >= SEEN[kind.split("_")[0]]]
                r_["any_catch"][kind] = [round(float(np.mean([bad(r[kind]) for r in v])), 3), len(v)] if v else None
            P.setdefault("any", {})[b] = r_
            print(f"{prof} any {b}: {json.dumps(r_)}")
    (out / "fit.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    if write:
        doc = {"date": res["date"], "method": "scripts/qa/calibrate_turn.py fit: clean one-sided directions (own overlap "
               ">= min_overlap, mutual below verdict_overlap); warn = clean p95, fail = midpoint(clean p99, planted p10) "
               "or clean p99; max_turn_deg = last turn bin with false alarms <= 5 % and catch >= 50 %",
               "min_overlap": min_ov, "profiles": {n: {"scenes": p["scenes"], "metrics": {
                   m: {k: v for k, v in t.items() if k not in ("bins", "old_fail")} for m, t in p["metrics"].items()
                   if "replaced_by" not in t}}
                   for n, p in res["profiles"].items()}}
        pathlib.Path(write).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        print("written", write)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["pairs", "plants", "own", "bought", "fit"])
    ap.add_argument("--scene", action="append", default=[], help="NAME=SPEC")
    ap.add_argument("--out", default=str(ROOT / "work" / "qa" / "turn"))
    ap.add_argument("--per-bin", type=int, default=12)
    ap.add_argument("--min-overlap", type=float, default=0.2)
    ap.add_argument("--write")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.stage == "bought":
        stage_bought(out)
    if a.stage == "fit":
        stage_fit(out, a.min_overlap, a.write)
    for s in a.scene:
        name, spec = s.split("=", 1)
        if a.stage == "pairs":
            stage_pairs(name, spec, out)
        else:
            (stage_own if a.stage == "own" else stage_plants)(name, spec, out, a.per_bin, a.min_overlap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
