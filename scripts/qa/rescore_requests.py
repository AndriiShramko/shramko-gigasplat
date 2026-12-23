"""The bought requests under the rule of P0e, next to their published verdicts (which stay on record; no file of theirs
is written).

``python -X utf8 scripts/qa/rescore_requests.py score --request p1|p2|p3 [--earlier published|new]``  (a minute each)
``python -X utf8 scripts/qa/rescore_requests.py table``

"published" judges a request against the earlier views its own check used; "new" against those the new rule accepts
(needs the earlier requests scored first). Output work/qa/rescore/<earlier>_<request>/ (request_report) and table.json.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "qa")]
from gigasplat.qa import gen_checks as g  # noqa: E402
import drift_study as ds  # noqa: E402
import request_report as rr  # noqa: E402

OUT = ROOT / "work" / "qa" / "rescore"
LV = ("pass", "warn", "unchecked", "fail")


def published(tag):
    """{view: published row}; "accepted" counts a holdout that passed its check as accepted."""
    d = ds.REQ[tag]
    rep = {r["frame"].rsplit("/", 1)[-1]: r for r in ds.jload(d / "report" / "verdict.json")["frames"]}
    return {f"{tag}/{x['name']}": {"verdict": x["verdict"], "holdout": bool(x.get("holdout")),
                                   "checked": rep.get(x["name"], {}).get("checked_pairs", 0)}
            for x in ds.jload(d / "verdict.json")["views"]}


def score(tag, how):
    fr = ds.load_all()
    mine, early = ds.request_sets(fr)[tag]
    if how == "new":
        early = [n for n in fr if n.startswith("web/")]
        for t in [t for t in ds.REQ if t < tag]:
            hold = {n for n, x in published(t).items() if x["holdout"]}
            early += [r["frame"] for r in ds.jload(OUT / f"new_{t}" / "verdict.json")["frames"]
                      if r["use_for_fusion"] and r["frame"] not in hold]
    out = OUT / f"{how}_{tag}"
    out.mkdir(parents=True, exist_ok=True)
    print(tag, how, len(mine), "views", len(early), "earlier")
    rr.build([fr[n] for n in mine], [fr[n] for n in early], fr[ds.PHOTO], out, pics=0)


def table():
    T = {}
    for how in ("published", "new"):
        for tag in ds.REQ:
            d = OUT / f"{how}_{tag}"
            if not (d / "verdict.json").exists():
                continue
            was, now = published(tag), {r["frame"]: r for r in ds.jload(d / "verdict.json")["frames"]}
            pairs = ds.jload(d / "gen_checks.json")["pairs"]
            c = {k: sum(r["verdict"] == k for r in now.values()) for k in LV}
            inside = [n for n, r in now.items() if r["verdict"] in g.ACCEPTED and not any(
                p["checked"] and n in (p["a"], p["b"])
                and not (p["a"].startswith(tag) and p["b"].startswith(tag)) for p in pairs)]
            change = []
            for n, r in now.items():
                w = was.get(n)
                if w is None or (w["verdict"] in g.ACCEPTED) == (r["verdict"] in g.ACCEPTED) and w["verdict"] != "fail":
                    continue
                if w["verdict"] == r["verdict"]:
                    continue
                why = [{"partner": p["b"] if p["a"] == n else p["a"], "turn": p["rot_deg"], "overlaps":
                        [p["overlap_ab"], p["overlap_ba"]], "own_first": p["a"] == n,
                        "detectors": [k for k, x in p["verdicts"].items() if x == "fail"],
                        "scores": p.get("geometry", p)["scores"]} for p in pairs if n in (p["a"], p["b"])
                       and p["verdict"] == "fail"]
                change.append({"view": n, "was": w["verdict"], "now": r["verdict"], "failing": why,
                               "reasons": r["reasons"]})
            zero = {n: {"now": now[n]["verdict"], "geometry_pairs": now[n]["geometry_pairs"],
                        "best_own_overlap": max([o for p in pairs if n in (p["a"], p["b"]) for o in
                                                 [p["overlap_ab"] if p["a"] == n else p["overlap_ba"]] if o] or [0])}
                    for n, w in was.items() if n in now and not w["checked"] and w["verdict"] != "fail"}
            T[f"{how}_{tag}"] = {
                "views": len(now), "published": {k: sum(w["verdict"] == k for w in was.values()) for k in LV},
                "now": c, "with_full_check": sum(r["checked_pairs"] > 0 for r in now.values()),
                "compared_only_inside_the_request": inside, "without_a_pair_before": zero, "change": change,
                "unchecked": [n for n, r in now.items() if r["verdict"] == "unchecked"],
                "geometry_pairs": sum("geometry" in p for p in pairs),
                "geometry_fails": sum("geometry" in p and p["verdict"] == "fail" for p in pairs)}
            x = T[f"{how}_{tag}"]
            print(f"{how} {tag}: {x['views']} views, was {x['published']} -> {c}; full {x['with_full_check']}; "
                  f"one-sided pairs {x['geometry_pairs']} fail {x['geometry_fails']}; accepted "
                  f"but compared only inside the request: {len(inside)}")
            if how == "published":            # the 13 of the brief
                for n, z in zero.items():
                    print(f"   no pair before: {n} {was[n]['verdict']} -> {z}")
            for ch in change:
                print(f"   {ch['view']} {ch['was']} -> {ch['now']} " + "; ".join(
                    f"{w['partner']} turn {w['turn']:.0f} ov {w['overlaps']} {w['detectors']} {w['scores']}"
                    for w in ch["failing"]))
    # published failures that rest only on the colour of pairs turned by 60 deg or more
    for tag in ds.REQ:
        P = ds.jload(ds.REQ[tag] / "report" / "gen_checks.json")["pairs"]
        for n in [n for n, w in published(tag).items() if w["verdict"] == "fail"]:
            f = [p for p in P if p["verdict"] == "fail" and n.split("/")[1] in (p["a"].split("/")[1], p["b"].split("/")[1])]
            only = [p for p in f if p["rot_deg"] >= 60 and [k for k, x in p["verdicts"].items() if x == "fail"] == ["colour"]]
            if f and len(only) == len(f):
                T.setdefault("published_fail_on_turned_colour_only", []).append(n)
                print("published fail on turned colour only:", n, [(p["a"], p["b"], p["rot_deg"], p["scores"]["colour_l1"],
                                                                  p["scores"]["ssim"]) for p in only])
    (OUT / "table.json").write_text(json.dumps(T, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["score", "table"])
    ap.add_argument("--request", choices=list(ds.REQ))
    ap.add_argument("--earlier", choices=["published", "new"], default="published")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    table() if a.stage == "table" else score(a.request, a.earlier)
    return 0


if __name__ == "__main__":
    sys.exit(main())
