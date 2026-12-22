"""Will a planned view of plan_k get a full check (gen_checks: overlap >= 0.2 both ways with one frame)?

``python -X utf8 scripts/qa/plan_checkable.py [--now]``  -> work/qa/turn/plan_k[_now].json. Reads the lanes walk-plan (its own
overlap code and plan) and pilot-run (the bought requests); writes nothing there. The predicted overlap of a planned
view with an accepted frame uses the real depth of the accepted frames (walk_context.splat_frame). Without ``--now``:
the state the plan was made in (requests 1 and 2), so its bought views test the prediction; with it: also request 3
operation 2. Frames without a full pair (verdict unchecked) are no partners. "with earlier requests" adds the planned
views of earlier requests, whose surfaces are guesses.
"""
import json
import pathlib
import sys
from types import SimpleNamespace

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
W = ROOT.parent / "walk-plan"
sys.path[:0] = [str(W), str(W / "scripts" / "proto")]
import t2_plan_k as pk  # noqa: E402
import t2_run  # noqa: E402
from gigasplat.plan import walk_context as wc  # noqa: E402

PILOT = ROOT.parent / "pilot-run" / "work" / "pilot"
LEVELS = (0.2, 0.25, 0.3)


def checks(d):
    return {x["frame"].rsplit("/", 1)[-1].split("_", 1)[1]: x for x in
            json.loads((d / "report" / "verdict.json").read_text(encoding="utf-8"))["frames"]}


def turn(a, b):
    return float(np.degrees(np.arccos(np.clip((np.trace(a.R.T @ b.R) - 1) / 2, -1, 1))))


def best(t, frames, limit=181.0):
    c = [(min(wc.overlap(t, f), wc.overlap(f, t)), f.id, round(turn(t, f))) for f in frames if turn(t, f) <= limit]
    return max(c, default=(0.0, "", 0))


def main(now):
    bought = [PILOT / "t2_p1" / "p1", PILOT / "t2_p2" / "p2", PILOT / "t2_p3" / "p3_o2"]
    rows = [checks(d) for d in bought]
    no_pair = {k for r in rows for k, x in r.items() if not x["checked_pairs"]}
    use = t2_run.BOUGHT_ALL if now else t2_run.BOUGHT
    grid, his, _, fr = t2_run.load()
    acc, ref, _ = t2_run.load_bought_n(grid, his, bought=use)
    real, _ = pk.load_frames(SimpleNamespace(grid=grid, fr=fr, acc=acc, ref=ref), use)
    judges = [f for f in real if f.id not in no_pair]
    V = {v["id"]: v for v in json.loads((W / "work/t2/plan_k/tree.json").read_text(encoding="utf-8"))["views"]}
    res, solid = [], []
    for q in json.loads((W / "work/t2/plan_k/requests.json").read_text(encoding="utf-8")):
        mine = []
        for x in q["views"]:
            if now and x in rows[2]:
                continue
            p = wc.predicted_frame(grid, grid.known_occ, x, pk._c2w(V[x]), V[x]["fov_h_deg"])
            s, t = wc.splat_frame(p, real), wc.solid_frame(p)
            a, b = best(s, judges), best(t, solid)
            res.append({"request": q["request"], "view": x, "accepted": a, "accepted_60": best(s, judges, 60.0),
                        "with_earlier": max(a, b), "with_earlier_60": max(best(s, judges, 60.0), best(t, solid, 60.0)),
                        "real": rows[2].get(x, {}).get("checked_pairs")})
            mine.append(t)
        solid += mine
    out = ROOT / "work" / "qa" / "turn" / f"plan_k{'_now' if now else ''}.json"
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("accepted frames", len(real), "of them with a full pair", len(judges))
    for n in sorted({r["request"] for r in res}):
        q = [r for r in res if r["request"] == n]
        print(f"request {n}: {len(q)} views; below the level: " + "; ".join(
            f"{k} " + " / ".join(f"{sum(r[k][0] < v for r in q)}" for v in LEVELS)
            for k in ("accepted", "accepted_60", "with_earlier", "with_earlier_60")))
    print("without a partner now, 0.2:", [r["view"] for r in res if r["accepted"][0] < 0.2 and r["request"] == 3])


if __name__ == "__main__":
    main("--now" in sys.argv)
