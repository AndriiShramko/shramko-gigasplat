"""One page for the maintainer per generation request: verdicts per frame and pair, pictures of the worst pairs.

``python scripts/qa/request_report.py REQUEST [--earlier SPEC ...] [--photo SPEC] [--out DIR] [--pics 6]
[--notes FILE]``

REQUEST and the earlier / photo specs are folder specs of gigasplat.qa.gen_checks (``PATH`` or ``PATH@SEL``).
Writes ``DIR/report.html``, ``DIR/verdict.json``, ``DIR/gen_checks.json`` and ``DIR/pairs/*.png``. report.html is one
self-contained file (inline CSS, the pair pictures inlined as data URIs, no external URL): it opens from disk and can be
sent alone.

verdict.json, per frame: pass / warn / unchecked / fail, the reasons and ``use_for_context`` / ``use_for_fusion`` (True
only for pass and warn). ``unchecked``: the frame has no full pair (overlap >= 0.2 both ways) and no defect was found;
it is not a failure, but nothing speaks for it either (a one-sided pair can only fail a frame, see gen_checks), so it
goes neither into a context nor into the fusion and is counted apart. A frame fails on the pair detectors when it is blamed
for a failing pair: always against an earlier (accepted) frame, inside the request when it fails with at least the
share of its checked pairs its partner fails with; a frame only in pairs blamed on the partner gets warn. On top:

- L2 depth scale against the photo frame (``--photo``, default the first earlier frame, else the first frame of the
  request) in their shared visible area: scale s (both directions, occlusion-robust), median ratio and p95 |log ratio|
  of the frame -> photo direction; verdict on |log s|. Request level: the median scale and the copy share (share of
  request frames with a copy verdict);
- L1 multi-view agreement (MVSNet forward-backward check): per frame, the share of confident pixels supported by
  >= 2 other frames, at the 1 px / 1 % reference and at the calibrated loose setting; warn only (a frame that looks
  at new ground legitimately has little support).
``--notes FILE``: JSON {"<a>__<b>": "one phrase"} shown under the pictures of the worst pairs (the review).
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gigasplat.qa import gen_checks as g  # noqa: E402

# L2 scale verdict on |log s| (2026-12-22, provisional, t2 only): clean 001-010 against photo 000 |log s| <= 0.183
# (005, s 0.833); t2 005 with all depths x 1.5 / x 1.2 / x 0.7 against 004 reads s 1.339 / 1.132 / 0.781
# (|log s| 0.292 / 0.124 / 0.248). See docs/wip/pilot-checks.md "L1 / L2".
SCALE_TH = {"warn": 0.10, "fail": 0.22}
# L1: the loose setting calibrated on t2 / mexica and its warn level (clean frames >= 0.21 on both, a frame turned
# 30 deg 0.06)
MV_LOOSE = "16px_10pct"
MV_WARN = 0.15
LEVELS = ("pass", "warn", "unchecked", "fail")
PAIR_LEVELS = ("pass", "warn", "fail")


def _lvl(x):
    return g.RANK.get(x, -1)


def frame_reasons(name, pairs, th, fail_rate, geo=None):
    """Per detector at warn / fail: the partner and the metric value of the frame's worst pair for it."""
    out = []
    mine = [p for p in pairs if name in (p["a"], p["b"])]
    for det, ms in g.DETECTORS.items():
        lv = g.worst(p["verdicts"][det] for p in mine)
        if lv not in ("warn", "fail"):
            continue
        best = None
        for p in mine:
            if p["verdicts"][det] != lv:
                continue
            own = p.get("geometry") if det != "copy" else None       # a one-sided pair: its own scores and thresholds
            for m in [g.GEO_DETECTORS.get(det)] if own else ms:
                v = (own["scores"] if own else p["scores"]).get(m)
                t = geo["metrics"].get(m) if own else th[m]
                if v is None or t is None or g.level(v, t) != lv:
                    continue
                b = (1 - v) / max(1 - t["fail"], 1e-9) if t["bad"] == "low" else v / max(t["fail"], 1e-9)
                if best is None or b > best[0]:
                    best = (b, p, m, v, t, own)
        if best is None:
            continue
        _, p, m, v, t, own = best
        other = p["b"] if p["a"] == name else p["a"]
        cmp_ = "<" if t["bad"] == "low" else ">"
        fr = fail_rate.get(other)
        tail = f"; {other} fails with {fr[0]}/{fr[1]} of its checked pairs" if fr and fr[1] else ""
        tail += f"; one-sided pair, turn {p['rot_deg']:.0f} deg, geometry only" if own else ""
        out.append({"detector": det, "level": lv, "other": other, "metric": m, "value": v,
                    "text": f"{det} {lv} vs {other}: {m} {v} ({cmp_} {t[lv]}){tail}"})
    return out


def build(frames, earlier, photo, out, pics=6, thresholds=None, notes=None, log=print, geometry=True):
    """``geometry`` False: full checks only (the pairs of the rule before P0e)."""
    res = g.run(frames, earlier, out, pics, thresholds, log=log, geometry=geometry)
    th, pairs, geo = res["thresholds"], res["pairs"], res["geometry"]
    fail_rate, rate_all = {}, {}           # of the full checks; of the full and the geometry checks
    for p in pairs:
        for x in (p["a"], p["b"]):
            for d in [fail_rate] * p["checked"] + [rate_all] * (p["checked"] or "geometry" in p):
                k, n = d.get(x, (0, 0))
                d[x] = (k + (p["verdict"] == "fail"), n + 1)
    early = {e.name for e in earlier}
    rows = []
    for f, rf in zip(frames, res["frames"]):
        reasons = frame_reasons(f.name, pairs, th, fail_rate, geo)
        # blame: a failing pair does not say which frame is wrong. Against an earlier (accepted) frame the request
        # frame is blamed; inside the request the frame that fails with the larger share of its checked pairs (both
        # on a tie, and both for a copy outside the checked overlap). A failing geometry check goes by the shares over
        # full and geometry checks together; the full checks keep their own shares (their verdicts stay as before P0e)
        def rate(x, d):
            k, n = d.get(x, (0, 0))
            return k / n if n else 1.0

        def blame(p):
            o = p["b"] if p["a"] == f.name else p["a"]
            if o in early or p["verdicts"]["copy"] == "fail" and not p["checked"]:
                return True
            d = fail_rate if p["checked"] else rate_all
            return rate(f.name, d) >= rate(o, d)
        failing = [p for p in pairs if f.name in (p["a"], p["b"]) and p["verdict"] == "fail"]
        blamed = [p for p in failing if blame(p)]
        det_v = dict(rf["verdicts"])
        if failing and not blamed:
            det_v = {d: ("warn" if x == "fail" else x) for d, x in det_v.items()}
            for r in reasons:
                if r["level"] == "fail":
                    r["level"] = "warn"
                    r["text"] += " -> warn: the partner fails with a larger share of its pairs (blamed there)"
        # The photo's scale reading needs a real overlap (0.2 both ways, the rule of every pair): from metres away it shares a
        # sliver of distant ground with the view and read 0.78 where 5 to 8 full pairs agreed within 4 %. It is skipped only
        # for a view that a full pair ties to an earlier frame: views of one request could all be off by the same factor.
        both = max((min(p["overlap_ab"], p["overlap_ba"]) for p in pairs if {p["a"], p["b"]} == {f.name, photo.name}
                    and p.get("overlap_ab") is not None and p.get("overlap_ba") is not None), default=0.0)
        tied = any(p["checked"] and p["verdict"] != "fail" and f.name in (p["a"], p["b"])
                   and (p["b"] if p["a"] == f.name else p["a"]) in early for p in pairs)
        skip = f.name == photo.name or tied and both < g.PIX["verdict_overlap"]
        sc = None if skip else g.depth_scale(f, photo)
        lv_scale = "n/a"
        if sc and sc.get("scale"):
            ls = abs(math.log(sc["scale"]))
            lv_scale = "fail" if ls > SCALE_TH["fail"] else "warn" if ls > SCALE_TH["warn"] else "pass"
            if lv_scale != "pass":
                reasons.append({"detector": "scale", "level": lv_scale, "other": photo.name, "metric": "abs_log_scale",
                                "value": round(ls, 4), "text": f"scale {lv_scale} vs photo {photo.name}: s "
                                f"{sc['scale']} (|log s| {ls:.3f} > {SCALE_TH[lv_scale]})"})
        mv = rf.get("multiview", {})
        sup = mv.get(MV_LOOSE, {}).get(f"ge{g.MV_MIN_OTHERS}")
        lv_mv = "n/a" if sup is None or not mv.get("overlapping_frames") else "warn" if sup < MV_WARN else "pass"
        if lv_mv == "warn":
            reasons.append({"detector": "multiview", "level": "warn", "other": None, "metric": MV_LOOSE,
                            "value": sup, "text": f"multiview warn: {sup} of the pixels supported by >= "
                            f"{g.MV_MIN_OTHERS} other frames at {MV_LOOSE} (< {MV_WARN})"})
        v = dict(det_v, scale=lv_scale, multiview=lv_mv)
        verdict = g.frame_verdict(v.values(), rf["checked_pairs"])
        reasons.sort(key=lambda r: -_lvl(r["level"]))
        texts = [r["text"] for r in reasons]
        if verdict == "unchecked":
            texts.insert(0, f"unchecked: no pair with an overlap >= {g.PIX['verdict_overlap']} both ways"
                         + (f" ({rf['geometry_pairs']} one-sided without a conflict)" if rf["geometry_pairs"] else ""))
        ok = verdict in g.ACCEPTED
        rows.append({"frame": f.name, "verdict": verdict, "use_for_context": ok, "use_for_fusion": ok, "reasons": texts,
                     "detectors": v, "checked_pairs": rf["checked_pairs"], "geometry_pairs": rf["geometry_pairs"],
                     "overlapping_pairs": rf["overlapping_pairs"],
                     "fails_in_checked_pairs": list(fail_rate.get(f.name, (0, 0))),
                     "failing_pairs": len(failing), "blamed_in": len(blamed),
                     "depth_scale_vs_photo": sc, "multiview": mv, "regions": rf["regions"]})
    n = max(len(rows), 1)
    scales = [r["depth_scale_vs_photo"]["scale"] for r in rows
              if r["depth_scale_vs_photo"] and r["depth_scale_vs_photo"].get("scale")]
    p95s = [r["depth_scale_vs_photo"]["p95_abs_log"] for r in rows
            if r["depth_scale_vs_photo"] and r["depth_scale_vs_photo"].get("scale")]
    med = lambda xs: (sorted(xs)[len(xs) // 2] if xs else None)  # noqa: E731
    summary = {
        "frames": len(rows), "earlier": len(earlier), "photo": photo.name, "profile": res["profile"],
        "verdict_counts": {k: sum(r["verdict"] == k for r in rows) for k in LEVELS},
        "verdict": g.worst(r["verdict"] for r in rows),
        "copy_share": round(sum(r["detectors"]["copy"] == "fail" for r in rows) / n, 4),
        "copy_warn_or_fail_share": round(sum(r["detectors"]["copy"] in ("warn", "fail") for r in rows) / n, 4),
        "depth_scale": {"measured_frames": len(scales), "median_scale": med(scales),
                        "min_scale": min(scales, default=None), "max_scale": max(scales, default=None),
                        "median_p95_abs_log": med(p95s), "thresholds_abs_log_scale": SCALE_TH},
        "multiview": {"loose_setting": MV_LOOSE, "warn_below": MV_WARN, "min_others": g.MV_MIN_OTHERS,
                      "settings_px_full_res_and_rel": g.MV_SETTINGS,
                      "median_ge2": {k: med([r["multiview"][k][f"ge{g.MV_MIN_OTHERS}"] for r in rows
                                            if r["multiview"].get(k)]) for k in g.MV_SETTINGS}},
        "pairs": res["n_pairs"], "overlapping_pairs": res["n_overlapping"],
        "checked_pairs": sum(p["checked"] for p in pairs),
        "pair_verdict_counts": {k: sum(p["checked"] and p["verdict"] == k for p in pairs) for k in PAIR_LEVELS},
        "geometry_pairs": sum("geometry" in p for p in pairs),
        "geometry_verdict_counts": {k: sum("geometry" in p and p["verdict"] == k for p in pairs) for k in PAIR_LEVELS},
    }
    verdict = {"date": res["date"], "request": [f.name for f in frames], "summary": summary, "frames": rows,
               "thresholds": th}
    out = pathlib.Path(out)
    (out / "verdict.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    (out / "report.html").write_text(render(verdict, res, notes or {}, out), encoding="utf-8")
    log(f"request_report: {summary['verdict_counts']} -> {out / 'report.html'}")
    return verdict


def _c(level):
    return {"pass": "#cfc", "warn": "#fe9", "unchecked": "#bdf", "fail": "#f99"}.get(level, "#eee")


def _img_src(out, rel):
    """The picture as a data URI (the page is one self-contained file: opened from disk, sent as a file); the
    relative path when out is None or the file is missing."""
    p = pathlib.Path(out) / rel if out is not None else None
    if p is not None and p.is_file():
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
    return rel


def render(verdict, res, notes, out=None):
    """The HTML page. Self-contained: inline CSS, pictures inlined from ``out`` (no external URL, no absolute path)."""
    e = html.escape
    P = res.get("params", g.PIX)
    filt = (f"<p><b>Not tested</b> (noise filters): pixels more than {P.get('max_axis_deg')} deg from the optical "
            f"axis in either frame (the border of wide frames), every detector; free space, doubled and new objects "
            f"also skip pixels deeper than {P.get('far_k')} x the frame's median confident depth (the far / sky "
            f"layer, whose generated depth follows the camera). None = filter off.</p>")
    s = verdict["summary"]
    ds, mv = s["depth_scale"], s["multiview"]
    h = ["<!doctype html><meta charset='utf-8'><title>Request check</title><style>body{font:13px sans-serif;"
         "margin:16px}table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:2px 5px;vertical-align:top}"
         "img{max-width:100%}</style>",
         f"<h1>Request check: {e(verdict['request'][0])} .. {e(verdict['request'][-1])}</h1>",
         f"<p>{s['frames']} frames under test, {s['earlier']} earlier, photo {e(s['photo'])}, profile {s['profile']}, "
         f"date {verdict['date']}. Frames: <b>pass {s['verdict_counts']['pass']}, warn {s['verdict_counts']['warn']}, "
         f"unchecked {s['verdict_counts']['unchecked']}, fail {s['verdict_counts']['fail']}</b>. Only pass and warn go "
         f"to context or fusion; unchecked = no full pair to compare it with: not a failure, not accepted.</p>",
         f"<p>Pairs: {s['pairs']}, overlapping {s['overlapping_pairs']}, checked {s['checked_pairs']} "
         f"(pass {s['pair_verdict_counts']['pass']}, warn {s['pair_verdict_counts']['warn']}, "
         f"fail {s['pair_verdict_counts']['fail']}); one-sided pairs, geometry only (they can fail a frame, not accept it) {s['geometry_pairs']} "
         f"(fail {s['geometry_verdict_counts']['fail']}).</p>",
         f"<p><b>Depth scale vs the photo</b> (L2): measured on {ds['measured_frames']} frames, median s "
         f"{ds['median_scale']}, range {ds['min_scale']} .. {ds['max_scale']}, median p95 |log ratio| "
         f"{ds['median_p95_abs_log']}; |log s| warn {SCALE_TH['warn']} / fail {SCALE_TH['fail']}. "
         f"<b>Copy share</b>: {s['copy_share']} (warn or fail {s['copy_warn_or_fail_share']}).</p>",
         f"<p><b>Multi-view agreement</b> (L1, share of pixels supported by &gt;= {mv['min_others']} other frames), "
         f"median over frames: " + ", ".join(f"{k} {v}" for k, v in mv["median_ge2"].items())
         + f"; warn below {MV_WARN} at {MV_LOOSE}.</p>", filt, "<h2>Worst pairs</h2>"]
    for p in [p for p in res["pairs"] if p.get("picture")]:
        key = f"{p['a']}__{p['b']}"
        note = notes.get(key) or notes.get(f"{p['b']}__{p['a']}")
        h.append(f"<h3 style='background:{_c(p['verdict'])}'>{e(p['a'])} x {e(p['b'])}: {p['verdict']} "
                 f"(badness {p['badness']})</h3><p>" + ", ".join(f"{k} {v}" for k, v in p["verdicts"].items())
                 + "</p>" + (f"<p><b>Review:</b> {e(note)}</p>" if note else "")
                 + f"<img src='{e(_img_src(out, p['picture']))}' alt='{e(p['picture'])}' title='{e(p['picture'])}'>")
    h.append("<h2>Frames</h2><table><tr><th>frame</th><th>verdict</th><th>context / fusion</th>"
             + "".join(f"<th>{d}</th>" for d in list(g.DETECTORS) + ["scale", "multiview"])
             + "<th>s vs photo (shared, p95 |log|)</th><th>L1 ge2 ref / loose</th><th>checked pairs (fail), one-sided</th>"
             "<th>reasons</th></tr>")
    for r in verdict["frames"]:
        sc = r["depth_scale_vs_photo"] or {}
        m = r["multiview"]
        l1 = (f"{m.get('ref_1px_1pct', {}).get('ge2')} / {m.get(MV_LOOSE, {}).get('ge2')}" if m else "")
        h.append(f"<tr><td>{e(r['frame'])}</td><td style='background:{_c(r['verdict'])}'>{r['verdict']}</td>"
                 f"<td>{'yes' if r['use_for_context'] else 'NO'}</td>"
                 + "".join(f"<td style='background:{_c(v)}'>{v}</td>" for v in r["detectors"].values())
                 + f"<td>{sc.get('scale')} ({sc.get('shared')}, {sc.get('p95_abs_log')})</td><td>{l1}</td>"
                 f"<td>{r['checked_pairs']} ({r['fails_in_checked_pairs'][0]}), {r['geometry_pairs']}</td>"
                 f"<td>{'<br>'.join(e(x) for x in r['reasons'])}</td></tr>")
    h.append("</table>")
    bad = [p for p in res["pairs"] if (p["checked"] or "geometry" in p) and p["verdict"] != "pass"]
    h.append(f"<h2>Pairs with warn / fail ({len(bad)} of {s['checked_pairs']} checked and {s['geometry_pairs']} "
             "one-sided; first 80)</h2><table><tr>"
             "<th>a</th><th>b</th><th>verdict</th>" + "".join(f"<th>{d}</th>" for d in g.DETECTORS)
             + "<th>scores</th><th>regions</th></tr>")
    for p in bad[:80]:
        h.append(f"<tr><td>{e(p['a'])}</td><td>{e(p['b'])}</td><td style='background:{_c(p['verdict'])}'>"
                 f"{p['verdict']}</td>" + "".join(f"<td style='background:{_c(v)}'>{v}</td>"
                                                  for v in p["verdicts"].values())
                 + f"<td>{e(json.dumps(p.get('geometry', {}).get('scores', p['scores'])))}</td><td>"
                 + "<br>".join(f"{e(x['frame'])} {x['kind']} {x['share_of_frame']}" for x in p["regions"])
                 + "</td></tr>")
    h.append("</table>")
    return "\n".join(h)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("request", help="folder spec of the request frames (PATH or PATH@SEL)")
    ap.add_argument("--earlier", nargs="*", default=[])
    ap.add_argument("--photo", help="folder spec of the photo frame (default: first earlier, else first request frame)")
    ap.add_argument("--out", help="output folder (default work/qa/report_<folder name>)")
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--pics", type=int, default=6)
    ap.add_argument("--thresholds")
    ap.add_argument("--notes")
    a = ap.parse_args(argv)
    frames = g.load_frames(a.request, a.width)
    earlier = [f for s in a.earlier for f in g.load_frames(s, a.width, earlier=True)]
    photo = (g.load_frames(a.photo, a.width, earlier=True)[0] if a.photo else earlier[0] if earlier else frames[0])
    out = pathlib.Path(a.out or ROOT / "work" / "qa" / f"report_{pathlib.Path(a.request.rsplit('@', 1)[0]).name}")
    out.mkdir(parents=True, exist_ok=True)
    notes = json.loads(pathlib.Path(a.notes).read_text(encoding="utf-8")) if a.notes else None
    v = build(frames, earlier, photo, out, a.pics, a.thresholds, notes)
    return 0 if v["summary"]["verdict"] != "fail" else 1


if __name__ == "__main__":
    sys.exit(main())
