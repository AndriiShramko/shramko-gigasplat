"""SH-T2f: plan_j (P_full) requests 2-5 for the t2 window, without bpy: what to draw, the window check, captions.

    python -X utf8 scripts/proto/t2_window_j.py caption <png> <top|req2|start>   (Russian strip under a window shot)

``t2_plan_j_blend.py`` draws ``spec()`` in the window and writes ``window.json`` (``dump``); ``problems(dump)`` is
the check of the test: camera counts per request = the plan's, plan_i's view collections of requests 2-4 present and
hidden, request 1 of plan_i untouched, the 11 context frames of request 2 found on window cameras.
"""
import json
import sys
from pathlib import Path

ROOT = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend")
PLAN_J = Path(r"C:\dev\gigasplat-wt\walk-plan\work\t2\plan_j\P_full")
OUT = ROOT / "work" / "show" / "t2"
WINDOW_JSON = OUT / "plan_j" / "window.json"
PARENT = "план j · запросы 2–5"
RGB = {2: (1.0, 0.27, 0.0), 3: (0.62, 0.5, 0.86), 4: (0.62, 0.42, 0.24), 5: (0.42, 0.55, 0.66)}
NAME_RU = {2: "ярко-оранжевые", 3: "сиреневые", 4: "коричневые", 5: "серо-синие"}
THICK = {2: 0.04, 3: 0.018, 4: 0.018, 5: 0.018}     # line radius per frustum depth: request 2 bold
PROBE_RGB, HOLD_RGB, CTX_RGB = (0.0, 0.9, 1.0), (1.0, 1.0, 1.0), (1.0, 0.15, 0.7)
HIS_CAM = "Путь Андрея: 11 кадров {} камера"
PHOTO_CAM = "Фото Андрея (кадр 000) фото камера"
WORST_2 = 400   # the lead's rehearsal of request 2 on the mock (worst case of the quote)


def quote(n: int) -> int:
    """Rate card: 50 + 10 (n - 1) credits for a request of n views."""
    return 50 + 10 * (n - 1)


def coll_name(r: int, n: int) -> str:
    return f"план j · запрос {r} · {n} видов ({NAME_RU[r]})"


def context_name(n: int) -> str:
    return f"план j · контекст запроса 2 ({n}, розовые)"


def spec(plan: Path = PLAN_J) -> dict:
    """The plan's requests with every view's pose (the tree frame = the window frame), probes and holdout flags."""
    reqs = json.loads((plan / "requests.json").read_text(encoding="utf-8"))
    tree = json.loads((plan / "tree.json").read_text(encoding="utf-8"))
    ids = {}
    for v in tree["views"]:
        if v["id"] not in ids or not v.get("skipped"):
            ids[v["id"]] = v
    out = []
    for q in reqs:
        r = q["request"]
        probes, hold = set(q.get("probes", [])), set(q.get("holdout", []))
        views = [dict(id=vid, label=f"{r}·{k:02d}", c2w=ids[vid]["c2w"], fov_h=ids[vid]["fov_h_deg"], w=ids[vid]["w"],
                      h=ids[vid]["h"], probe=vid in probes, holdout=vid in hold) for k, vid in enumerate(q["views"], 1)]
        out.append(dict(request=r, views=views, context=list(q.get("context", [])), probes=len(probes),
                        holdout=len(hold), quote=quote(len(views))))
    bought = {v["id"]: v["c2w"] for v in tree["views"] if v.get("bought")}
    return dict(plan=str(plan), requests=out, bought=bought)


def context_target(cid: str):
    """A context frame of a request -> (kind, window camera name or the bought view id)."""
    if cid == "photo":
        return "photo", PHOTO_CAM
    if cid.startswith("his-"):
        return "his", HIS_CAM.format(cid[4:])
    return "bought", cid


def problems(dump: dict, sp: dict | None = None, plan_i: dict | None = None) -> list:
    """What in the window ``dump`` differs from the plan (empty = right). ``plan_i``: {request: views} of plan_i."""
    sp = sp or spec()
    bad = []
    for q in sp["requests"]:
        got = dump["requests"].get(str(q["request"]))
        want = dict(cameras=len(q["views"]), probes=q["probes"], holdout=q["holdout"],
                    ids=sorted(v["id"] for v in q["views"]))
        if got is None:
            bad.append(f"request {q['request']}: no collection")
            continue
        for k, w in want.items():
            if got.get(k) != w:
                bad.append(f"request {q['request']} {k}: {got.get(k) if k != 'ids' else len(got.get(k, []))} != "
                           f"{w if k != 'ids' else len(w)}")
    extra = set(dump["requests"]) - {str(q["request"]) for q in sp["requests"]}
    if extra:
        bad.append(f"extra requests {sorted(extra)}")
    for r, n in (plan_i or {}).items():
        got = dump["plan_i"].get(str(r), {})
        if got.get("present") != n:
            bad.append(f"plan_i request {r}: {got.get('present')} of {n} view collections present")
        want_hidden = n if int(r) in (2, 3, 4) else 0
        if got.get("hidden") != want_hidden:
            bad.append(f"plan_i request {r}: {got.get('hidden')} hidden, want {want_hidden}")
    c2 = next(q for q in sp["requests"] if q["request"] == 2)
    if dump["context2"].get("found") != len(c2["context"]) or dump["context2"].get("missing"):
        bad.append(f"context of request 2: {dump['context2']}")
    return bad


def caption_lines(kind: str, dump: dict) -> list:
    """[(text, rgb or None)] rows of the strip: a title, the colour legend (swatches), the counts and the quote."""
    rq = dump["requests"]
    n = {int(r): v["cameras"] for r, v in rq.items()}
    r2 = rq["2"]
    title = dict(
        top="План j (P_full) в окне t2, вид сверху на весь путь: купленный запрос 1, черновой сплав, запросы 2–5",
        req2=f"Запрос 2 крупно: {r2['cameras']} видов и его контекст ({dump['context2']['found']} кадров, "
             f"розовые рамки на фото, его кадрах и купленных видах)",
        start="Из-за его фото (кадр 000) вдоль пути: впереди запросы 2–5",
    )[kind]
    legend = [(f"запрос 2: {n[2]} видов, {r2['probes']} пробы, {r2['holdout']} контроль", RGB[2])]
    legend += [(f"запрос {r}: {n[r]}", RGB[r]) for r in (3, 4, 5)]
    legend2 = [("голубая рамка: проба", PROBE_RGB), ("белая рамка: контроль (holdout)", HOLD_RGB),
               (f"розовые: контекст запроса 2 ({dump['context2']['found']})", CTX_RGB),
               ("его путь 000–010", (1.0, 0.55, 0.1)), ("фото", (1.0, 1.0, 1.0))]
    legend3 = [("запрос 1 куплен: пройдено", (0.3, 0.85, 0.3)), ("предупреждение", (1.0, 0.85, 0.2)),
               ("не прошёл", (0.95, 0.2, 0.2)), ("точки: черновой сплав (купленный)", (0.35, 0.3, 0.25))]
    money = (f"запрос 2: {quote(n[2])} кредитов по прайсу (50 + 10 × {n[2] - 1}; худший случай {WORST_2}) · "
             f"запросы 3–5: {n[3]} / {n[4]} / {n[5]} видов, {quote(n[3])} / {quote(n[4])} / {quote(n[5])} кредитов")
    return [title, legend, legend2, legend3, money]


def caption(raw: Path, kind: str, dump: dict | None = None, rows: list | None = None) -> dict:
    """The window shot ``raw`` (…_raw.png) with the Russian strip under it -> the same name without «_raw».
    ``rows``: the strip's rows (default ``caption_lines``)."""
    from PIL import Image, ImageDraw, ImageFont

    dump = dump or json.loads(WINDOW_JSON.read_text(encoding="utf-8"))
    raw = Path(raw)
    png = raw.with_name(raw.name.replace("_raw.png", ".png"))
    im = Image.open(raw).convert("RGB")
    W = im.width
    fs = max(18, W // 80)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", fs)
    bold = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", fs + 2)
    rows = rows or caption_lines(kind, dump)
    row_h = int(fs * 1.6)
    strip = Image.new("RGB", (W, row_h * len(rows) + fs), (24, 24, 24))
    dr = ImageDraw.Draw(strip)
    y = fs // 2
    for i, row in enumerate(rows):
        x = fs
        if isinstance(row, str):
            dr.text((x, y), row, fill=(255, 255, 255), font=bold if i == 0 else font)
        else:
            for text, rgb in row:
                c = tuple(int(255 * v) for v in rgb)
                dr.rectangle([x, y + fs // 6, x + fs, y + fs + fs // 6], fill=c, outline=(255, 255, 255))
                x += int(fs * 1.4)
                dr.text((x, y), text, fill=(235, 235, 235), font=font)
                x += int(dr.textlength(text, font=font)) + 2 * fs
        y += row_h
    out = Image.new("RGB", (W, im.height + strip.height))
    out.paste(im, (0, 0))
    out.paste(strip, (0, im.height))
    out.save(png)
    widths = []
    for row in rows:
        if isinstance(row, str):
            widths.append(fs + int(ImageDraw.Draw(strip).textlength(row, font=bold)))
        else:
            widths.append(fs + sum(int(fs * 3.4) + int(ImageDraw.Draw(strip).textlength(t, font=font)) for t, _ in row))
    return dict(png=str(png), size=out.size, strip_h=strip.height, widest=max(widths), fits=max(widths) <= W)


if __name__ == "__main__":
    if sys.argv[1] == "caption":
        print(json.dumps(caption(Path(sys.argv[2]), sys.argv[3]), ensure_ascii=False))
