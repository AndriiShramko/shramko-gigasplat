"""Stand-ins for the plan and the show command of the loop (``t2_loop.py rehearse``), until the real ones are there and for tests.

  plan --out DIR [--max-views N] [--nothing]    the operations of plan_l again as the next request: a view that was accepted last time
       moves 0.12 m aside (a new direction), so does every other failed one, the rest of the failed stay (so they can fail twice), an
       unchecked one stays and is asked for again ("rebuy"; plan_l names its judges). --nothing: exit 3.
  show --plan DIR [--bought DIR ...] --shots DIR [--fail]    writes list.json with the counts
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import shutil
import sys

PLAN_L = pathlib.Path(os.environ.get("GS_T2_PLAN_L", "C:/dev/gigasplat-wt/walk-plan/work/t2/plan_l"))
MOVE_M = 0.12
load = lambda p: json.loads(pathlib.Path(p).read_text(encoding="utf-8"))  # noqa: E731


def base_id(x):
    return x.split("~", 1)[-1]


def verdict(d):
    f = pathlib.Path(d) / "verdict_v2.json"
    return load(f if f.exists() else f.with_name("verdict.json"))["views"]


def last_time(bought):
    """{plan_l's view id: (c2w it was bought with, "accepted" | "failed" | "unchecked")}, the newest purchase."""
    out = {}
    for d in map(pathlib.Path, bought):
        plan = load(d / "plan.json")
        trees = {v["id"]: v for v in load(pathlib.Path(plan["plan"]) / "tree.json")["views"]}
        for v in verdict(d):
            state = "accepted" if v["checked_ok"] else "unchecked" if v["verdict"] == "unchecked" else "failed"
            out[base_id(v["view"])] = (trees[v["view"]]["c2w"], state)
    return out


def plan(out, max_views, state_file):
    s = load(state_file)
    k, seen = len(s["cycles"]), last_time(s["bought"])
    req, tree = copy.deepcopy(load(PLAN_L / "requests.json")[0]), load(PLAN_L / "tree.json")
    name = {x: f"C{k}~{x}" for x in req["views"]}
    if len(name) > max_views:
        raise SystemExit(f"plan_l has {len(name)} views, more than {max_views}")
    views, rebuy, n_failed = [], [], 0
    for v in tree["views"]:
        if v["id"] not in name:
            continue
        c2w, state = seen.get(v["id"], (v["c2w"], "accepted"))
        c2w = copy.deepcopy(c2w)
        n_failed += state == "failed"
        if state == "accepted" or state == "failed" and n_failed % 2:
            c2w[0][3] += MOVE_M
        elif state == "unchecked":
            rebuy.append(name[v["id"]])
        views.append(dict(v, id=name[v["id"]], c2w=c2w))
    for r in (req, *req["operations"]):
        for key in ("views", "probes", "holdout"):
            if key in r:
                r[key] = [name[x] for x in r[key]]
        for key in ("judges", "probe_share"):
            if key in r:
                r[key] = {name[x]: y for x, y in r[key].items()}
    req.update(request=req["request"] + k - 1, rebuy=rebuy, supersedes=None)
    out.mkdir(parents=True)
    (out / "requests.json").write_text(json.dumps([req], indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "tree.json").write_text(json.dumps(dict(tree, views=views), indent=1, ensure_ascii=False), encoding="utf-8")
    for f in ("batch.json", "prediction.json"):
        shutil.copyfile(PLAN_L / f, out / f)
    print(f"stand-in plan {k}: request {req['request']}, {len(views)} views, {len(rebuy)} asked for again")


def show(a):
    if a.fail:
        raise SystemExit("the stand-in show fails as asked")
    got = [v["verdict"] for d in a.bought for v in verdict(d)]
    rec = dict(plan=a.plan, planned=len(load(pathlib.Path(a.plan) / "requests.json")[0]["views"]), bought=len(got),
               verdicts={x: got.count(x) for x in sorted(set(got))})
    pathlib.Path(a.shots).mkdir(parents=True, exist_ok=True)
    (pathlib.Path(a.shots) / "list.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(rec)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", type=pathlib.Path, required=True)
    p.add_argument("--max-views", type=int, default=27)
    p.add_argument("--nothing", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("--plan", required=True)
    s.add_argument("--bought", nargs="*", default=[])
    s.add_argument("--shots", required=True)
    s.add_argument("--fail", action="store_true")
    a = ap.parse_args(argv)
    if a.what == "show":
        return show(a)
    if a.nothing:
        print("nothing worth buying: asked for by --nothing")
        sys.exit(3)
    plan(a.out, a.max_views, os.environ["GIGASPLAT_T2_LOOP_STATE"])


if __name__ == "__main__":
    main()
