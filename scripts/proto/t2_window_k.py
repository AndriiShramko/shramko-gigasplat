"""SH-T2h: plan_k requests 3-5 (each in several operations) for the t2 window, without bpy: what to draw, the window
check, the camera heights, the captions.

    python -X utf8 scripts/proto/t2_window_k.py clearance                 (heights of request 3 above the ground points)
    python -X utf8 scripts/proto/t2_window_k.py caption <raw png> <top|req3>   (Russian strip under a window shot)

``t2_plan_k_blend.py`` draws ``spec()`` in the window and writes ``window.json`` (``dump``); ``problems(dump)`` is the
check of the test. Parts of request 3: A = its largest operation (21 views, sent first), B and C = the two small ones
in the order of requests.json. Requests 4 and 5 are provisional: dim, one colour each, their parts in file order.
"""
import json
import sys
from pathlib import Path

import t2_window_j as pj
import t2_req2 as r2

ROOT = pj.ROOT
PLAN_K = Path(r"C:\dev\gigasplat-wt\walk-plan\work\t2\plan_k")
OUT = pj.OUT
WINDOW_JSON = OUT / "plan_k" / "window.json"
PARENT = "план k · запросы 3–5"
MAIN = 3
RGB = {"A": (1.0, 0.27, 0.0), "B": (0.0, 0.3, 1.0), "C": (0.6, 0.0, 1.0), 4: (0.62, 0.42, 0.24), 5: (0.42, 0.55, 0.66)}
NAME_RU = {"A": "красно-оранжевые", "B": "синие", "C": "фиолетовые", 4: "коричневые", 5: "серо-синие"}
THICK = {"A": 0.045, "B": 0.045, "C": 0.045, 4: 0.012, 5: 0.012}     # line radius per frustum depth
BOUGHT = ("запрос 1 · виды", "запрос 2 · виды")
SPENT, BUDGET = 1140, 10000       # the lead's numbers (brief SH-T2h)
WORST = 1.25                      # worst case of the quote over the rate card (430 -> 537.5)


def colour_key(request: int, part: str):
    return part if request == MAIN else request


def parts_of(q: dict) -> list:
    """[(part letter, operation)] of a request; for request 3 A is the largest operation, else the file order."""
    ops = list(q["operations"])
    if q["request"] == MAIN:
        ops.sort(key=lambda o: -len(o["views"]))        # stable: B and C keep the file order
    return list(zip("ABCDEFGH", ops))


def spec(plan: Path = PLAN_K) -> dict:
    """The plan's requests by operation with every view's pose (the tree frame = the window frame) and flags."""
    reqs = json.loads((plan / "requests.json").read_text(encoding="utf-8"))
    tree = json.loads((plan / "tree.json").read_text(encoding="utf-8"))
    ids = {v["id"]: v for v in tree["views"]}
    out = []
    for q in reqs:
        r = q["request"]
        probes, hold = set(q["probes"]), set(q["holdout"])
        parts = []
        for part, op in parts_of(q):
            views = [dict(id=i, label=f"{r}{part}·{k:02d}", c2w=ids[i]["c2w"], fov_h=ids[i]["fov_h_deg"], w=ids[i]["w"],
                          h=ids[i]["h"], probe=i in probes, holdout=i in hold) for k, i in enumerate(op["views"], 1)]
            parts.append(dict(part=part, views=views, context=op["context"], credits=op["credits"]))
        out.append(dict(request=r, parts=parts, credits=q["credits"], provisional=q["provisional"],
                        views=sum(len(p["views"]) for p in parts), probes=len(probes), holdout=len(hold)))
    return dict(plan=str(plan), requests=out, bought={v["id"]: v["c2w"] for v in tree["views"] if v.get("bought")})


def coll_name(q: dict) -> str:
    tail = "ярко, 3 части" if q["request"] == MAIN else f"предварительный, {NAME_RU[q['request']]}"
    return f"план k · запрос {q['request']} · {q['views']} видов ({tail})"


def part_name(q: dict, p: dict) -> str:
    n = len(p["views"])
    if q["request"] != MAIN:
        return f"план k · запрос {q['request']} · часть {p['part']} ({n})"
    first = ", идёт первой" if p["part"] == "A" else ""
    return f"план k · запрос {q['request']} · часть {p['part']} ({n}, {NAME_RU[p['part']]}{first})"


def context_name(n: int) -> str:
    return f"план k · контекст части A ({n}, розовые)"


def problems(dump: dict, sp: dict | None = None) -> list:
    """What in the window ``dump`` (t2_plan_k_blend.py) differs from the plan (empty = right)."""
    sp = sp or spec()
    bad = []
    want = {f"{q['request']}{p['part']}": (q, p) for q in sp["requests"] for p in q["parts"]}
    for key, (q, p) in want.items():
        got = dump["parts"].get(key)
        if got is None:
            bad.append(f"{key}: no collection")
            continue
        w = dict(cameras=len(p["views"]), ids=sorted(v["id"] for v in p["views"]),
                 probes=sorted(v["id"] for v in p["views"] if v["probe"]),
                 holdout=sorted(v["id"] for v in p["views"] if v["holdout"]), frames=len(p["views"]),
                 outlines=sum(v["probe"] + v["holdout"] for v in p["views"]), colour_ok=True,
                 shown=not got.get("sent"))      # a part that was sent is hidden here: SH-T2i draws it by verdict
        for k, x in w.items():
            if got.get(k) != x:
                bad.append(f"{key} {k}: {got.get(k)} != {x}" if not isinstance(x, list) else
                           f"{key} {k}: {len(got.get(k, []))} != {len(x)} or other ids")
        if got["pose_diff_m"] > 1e-3:
            bad.append(f"{key}: cameras {got['pose_diff_m']} m off the plan")
    if [k for k, v in dump["parts"].items() if v.get("sent") and k != "3A"]:
        bad.append("a part other than 3A is marked as sent")
    if set(dump["parts"]) - set(want):
        bad.append(f"extra parts {sorted(set(dump['parts']) - set(want))}")
    ctx = next(p for q in sp["requests"] if q["request"] == MAIN for p in q["parts"] if p["part"] == "A")["context"]
    if sorted(dump["context_a"]) != sorted(ctx):
        bad.append(f"context of part A: {len(dump['context_a'])} of {len(ctx)} frames")
    if dump["plan_j"] != dict(present=True, hidden=True, cameras={"2": 28, "3": 25, "4": 26, "5": 26}, context=11):
        bad.append(f"plan j (kept, hidden): {dump['plan_j']}")
    b = dump["bought"]
    if (b["1"], b["2"], b["shown"]) != (28, 28, True):
        bad.append(f"bought cameras {b}")
    if b["max_radius_m"] >= 0.5 * dump["min_radius_3_m"]:
        bad.append(f"bought frames are not thinner than request 3: {b['max_radius_m']} vs {dump['min_radius_3_m']} m")
    return bad


def clearance(sp: dict | None = None, request: int = MAIN) -> dict:
    """Height of every camera of ``request`` above the ground points under it (t2_req2.clearance, SH-T2g's measure)."""
    sp = sp or spec()
    vs = [v for q in sp["requests"] if q["request"] == request for p in q["parts"] for v in p["views"]]
    h = r2.clearance([dict(name=f"{k:02d}", c2w=v["c2w"]) for k, v in enumerate(vs)])
    return {v["label"]: h[f"{k:02d}"] for k, v in enumerate(vs)}


def caption_rows(kind: str, dump: dict, sp: dict | None = None) -> list:
    sp = sp or spec()
    q = {x["request"]: x for x in sp["requests"]}
    n = {k: v["cameras"] for k, v in dump["parts"].items()}
    tot = {r: sum(c for k, c in n.items() if k[0] == str(r)) for r in (3, 4, 5)}
    probes, hold = (sum(len(v[k]) for key, v in dump["parts"].items() if key[0] == "3") for k in ("probes", "holdout"))
    title = dict(top="План k в окне t2, вид сверху на весь путь: куплены запросы 1 и 2, следующий запрос 3",
                 req3=f"Запрос 3 крупно, сбоку: {tot[3]} вид в трёх частях; контекст и купленные виды уходят влево за край")[kind]
    legend = [(f"часть A: {n['3A']} вид, идёт первой", RGB["A"]), (f"часть B: {n['3B']} видов", RGB["B"]),
              (f"часть C: {n['3C']} видов", RGB["C"]),
              (f"розовые: контекст части A ({len(dump['context_a'])})", pj.CTX_RGB)]
    legend2 = [(f"голубая рамка: проба ({probes} в запросе 3)", pj.PROBE_RGB), (f"белая рамка: контроль ({hold} в запросе 3)", pj.HOLD_RGB),
               ("его путь 000–010", (1.0, 0.55, 0.1))]
    v = dump["bought"]["verdicts"]
    legend3 = [(f"тонкие, куплено {dump['bought']['1'] + dump['bought']['2']}: пройдено {v['pass']}", (0.3, 0.85, 0.3)),
               (f"предупреждение {v['warn']}", (1.0, 0.85, 0.2)), (f"не прошёл {v['fail']}", (0.95, 0.2, 0.2))]
    credits = q[3]["credits"]
    spent, budget = (f"{x:,}".replace(",", " ") for x in (SPENT, BUDGET))
    money = f"запрос 3: {credits} кредитов по прайсу, худший случай {credits * WORST:.0f}; потрачено {spent} из {budget}"
    prov = [(f"запрос 4: {tot[4]} вида", RGB[4]),
            (f"запрос 5: {tot[5]} видов; запросы 4 и 5 предварительные, пересчитаем их после запроса 3", RGB[5])]
    return [title, legend, legend2, legend3, prov, money]


if __name__ == "__main__":
    if sys.argv[1] == "clearance":
        h = clearance()
        known = {k: x for k, x in h.items() if x is not None}
        low = min(known, key=known.get)
        print(json.dumps(dict(lowest=[low, known[low]], median=sorted(known.values())[len(known) // 2],
                              no_ground=[k for k, x in h.items() if x is None], all=h), ensure_ascii=False))
    elif sys.argv[1] == "caption":
        d = json.loads(WINDOW_JSON.read_text(encoding="utf-8"))
        print(json.dumps(pj.caption(Path(sys.argv[2]), sys.argv[3], d, caption_rows(sys.argv[3], d)),
                         ensure_ascii=False))
