"""L2: one batch of «тест 2» in the open t2 window with one command, before it is sent and after it was checked.

    python -X utf8 scripts/proto/t2_show_batch.py --plan <plan folder> --shots <folder>
    python -X utf8 scripts/proto/t2_show_batch.py --plan <plan folder> --bought <operation folder> [...] --shots <folder>

Writes ``<prefix>top.png`` (his whole path from above), ``<prefix>start.png`` (from behind his first frame) and
``<prefix>list.json`` into ``--shots`` and leaves the window (its file is saved) with this batch only.

Without ``--bought``: the planned cameras coloured by operation in sending order (solid pyramids, one label per
operation), every accepted view of the bought batches small and grey, his path orange, the points of the accepted views.
With ``--bought``: the views of these folders by ``verdict_v2.json`` (accepted green, failed red, unchecked grey-blue),
the accepted ones add their points; operations of the plan that are not bought yet stay in their colour.
Accepted = pass or warn of verdict_v2.json. Provisional requests of a plan are counted in the caption, not drawn.

The bridge of the running window is used; a window that is not open is started on the same file, and one that leaves the
machine too little memory is saved and opened again (its watchdog closes it below 1 GB available). World Labs is never
called. Exit 0 = pictures written and the window holds exactly the plan and the verdicts; 1 = it does not (the
differences are printed); 2 = bad input, no window, or the drawing failed. ``t2_show_batch_blend.py`` is the part that runs in Blender.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PILOT = Path("C:/dev/gigasplat-wt/pilot-run")
FIRST_BOUGHT = tuple(PILOT / "work" / "pilot" / x for x in ("t2_p1/p1", "t2_p2/p2", "t2_p3/p3_o2"))
STATE = PILOT / "work" / "pilot" / "loop" / "state.json"
BLEND = ROOT / "work" / "show" / "t2.blend"
WORK = ROOT / "work" / "studio_show_t2"
OUT = ROOT / "work" / "show" / "t2" / "batch"
SCRIPT = HERE / "t2_show_batch_blend.py"

ACCEPTED = ("pass", "warn")
STATE_OF = {"pass": "accepted", "warn": "accepted", "fail": "failed", "unchecked": "unchecked"}
STATE_RGB = {"accepted": (0.1, 0.75, 0.15), "failed": (1.0, 0.1, 0.08), "unchecked": (0.42, 0.55, 0.72)}
STATE_RU = {"accepted": "принято", "failed": "не прошло", "unchecked": "без проверки"}
OLD_RGB = (0.36, 0.36, 0.38)                    # accepted views of the earlier batches
HIS_RGB = (1.0, 0.55, 0.1)
OP_RGB = ((0.95, 0.0, 0.55), (0.0, 0.3, 1.0), (1.0, 0.85, 0.0), (0.55, 0.0, 0.95), (0.0, 0.8, 0.9), (0.45, 0.25, 0.1),
          (0.05, 0.05, 0.05), (1.0, 0.65, 0.85), (0.0, 0.42, 0.4))      # by place in the sending order
PER_VIEW = 6500                                 # points per accepted view (before the cap)
MAX_POINTS = 500_000
LOW_GB, BIG_GB = 1.5, 2.0                       # open the window again: less available than LOW and it holds more than BIG


class BadInput(ValueError):
    pass


def jload(p) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def same(a, b) -> bool:
    return str(Path(a).resolve()).lower() == str(Path(b).resolve()).lower()


def plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    return f"{n} {few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many}"


def n_views(n):
    return plural(n, "вид", "вида", "видов")


# ------------------------------------------------------------------------------------------------ what to draw
def bought_folders(state=STATE) -> list[Path]:
    """The three batches bought before the loop, then everything the loop lists in ``state.json``."""
    out = list(FIRST_BOUGHT)
    if Path(state).is_file():
        for x in jload(state).get("bought", []):
            p = Path(x) if Path(x).is_absolute() else PILOT / x
            if not any(same(p, q) for q in out):
                out.append(p)
    return out


def verdict_file(folder):
    """verdict_v2.json, or verdict.json when it was written under the v2 rule from the start (it lists ``unchecked``)."""
    f, first = Path(folder) / "verdict_v2.json", Path(folder) / "verdict.json"
    if f.is_file():
        return f
    return first if first.is_file() and "unchecked" in jload(first) else None


def verdicts(folder) -> dict:
    """{view name: accepted | failed | unchecked} by the v2 rule (``verdict_file``)."""
    f = verdict_file(folder)
    if f is None:
        raise BadInput(f"no verdict_v2.json in {folder}: the batch is not checked by the v2 rule yet")
    return {v["name"]: STATE_OF[v["verdict"]] for v in jload(f)["views"]}


def batch(folder, tag: str, M=None) -> dict:
    """One bought operation: its views in the window frame with their state, and what it was bought from."""
    import t2_req2 as r2

    folder = Path(folder)
    ver, p = verdicts(folder), jload(folder / "plan.json")
    views = [dict(v, state=v["verdict"]) for v in r2.bought_views(M, folder=folder, tag=tag, ver=ver)]
    if len(views) != len(ver):
        raise BadInput(f"{folder}: {len(views)} frames, {len(ver)} verdicts")
    return dict(folder=str(folder), views=views, request=p.get("request"), operation=p.get("operation"),
                order=p.get("order"))


def bought_from(folder, plan) -> bool:
    """Was this operation sent from ``plan`` as it is now (path and sha1 of requests.json)?"""
    p = jload(Path(folder) / "plan.json")
    sha = hashlib.sha1((Path(plan) / "requests.json").read_bytes()).hexdigest()[:12]
    return bool(p.get("plan")) and same(p["plan"], plan) and p.get("plan_sha1", sha) == sha


def spec(plan, bought=(), known=None) -> dict:
    """Everything the window and the caption need. ``bought``: the operation folders of THIS plan to show by verdict;
    ``known``: all bought batches (default ``bought_folders()``)."""
    import t2_draft as td

    plan = Path(plan)
    if not (plan / "requests.json").is_file() or not (plan / "tree.json").is_file():
        raise BadInput(f"{plan}: no requests.json or tree.json")
    M = td.rub_to_window()
    for f in bought:
        if not (Path(f) / "plan.json").is_file() or not bought_from(f, plan):
            raise BadInput(f"{f} was not bought from {plan} as it is now")
    rest = [f for f in (known if known is not None else bought_folders()) if not any(same(f, g) for g in bought)]
    # a batch of ANOTHER plan that has no v2 verdict yet gives nothing; one of this plan is an error (``verdicts``)
    waiting = [f for f in rest if verdict_file(f) is None and not bought_from(f, plan)]
    new = [batch(f, f"n{k}", M) for k, f in enumerate(bought, 1)]
    old = [batch(f, f"b{k}", M) for k, f in enumerate(rest, 1) if f not in waiting]
    reqs = jload(plan / "requests.json")
    pose = {v["id"]: v for v in jload(plan / "tree.json")["views"]}
    firm = [q for q in reqs if not q.get("provisional")] or reqs
    of_plan = [b for b in old + new if bought_from(b["folder"], plan)]
    ops = []
    for q in firm:
        mine = [b for b in of_plan if b["request"] in (None, q["request"])]
        n = len(q["operations"])
        order = q.get("order") or next((b["order"] for b in mine if b["order"]), None) or list(range(1, n + 1))
        if sorted(order) != list(range(1, n + 1)):
            raise BadInput(f"request {q['request']}: order {order} of {n} operations")
        for i in order:
            op = q["operations"][i - 1]
            got = {v["view"]: v for b in mine if b["operation"] in (None, i) for v in b["views"]}
            shown = {v["view"] for b in new for v in b["views"]}
            views = []
            for x in op["views"]:
                c2w, v = np.asarray(pose[x]["c2w"], float), got.get(x)
                if v is not None and np.linalg.norm(np.asarray(v["c2w"])[:3, 3] - c2w[:3, 3]) > 0.01:
                    raise BadInput(f"{x}: the bought camera stands {np.linalg.norm(np.asarray(v['c2w'])[:3, 3] - c2w[:3, 3]):.2f} m off the plan")
                views.append(dict(id=x, c2w=c2w.tolist(), fov_h=pose[x]["fov_h_deg"], w=pose[x]["w"], h=pose[x]["h"],
                                  state="planned" if v is None else v["state"], shown_result=x in shown,
                                  image=v["image"] if v else None, name=v["name"] if v else None))
            k = len(ops) + 1
            ops.append(dict(send=k, request=q["request"], operation=i, credits=op["credits"], views=views,
                            rgb=OP_RGB[(k - 1) % len(OP_RGB)]))
    for o in ops:
        states = {v["state"] for v in o["views"]}
        if "planned" in states and len(states) > 1:
            raise BadInput(f"operation {o['operation']} of request {o['request']}: only a part of its views is bought")
        o["bought"], o["shown_result"] = "planned" not in states, any(v["shown_result"] for v in o["views"])
    s = dict(plan=str(plan), mode="result" if new else "plan", operations=ops,
             old=[dict(name=f"{Path(b['folder']).parent.name}/{v['name']}", c2w=v["c2w"], fov_h=_fov(v),
                       w=v["intr"]["width"], h=v["intr"]["height"])
                  for b in old for v in b["views"] if v["state"] == "accepted"],
             bought_folders=[b["folder"] for b in old + new], result_folders=[b["folder"] for b in new],
             not_checked_folders=[str(f) for f in waiting],
             provisional_views=sum(len(o["views"]) for q in reqs if q not in firm for o in q["operations"]))
    s["counts"] = counts(s)
    s["_batches"] = old + new
    return s


def _fov(v) -> float:
    return float(2 * np.degrees(np.arctan(v["intr"]["width"] / 2 / v["intr"]["fx"])))


def counts(s: dict) -> dict:
    """The numbers of the caption."""
    todo = [o for o in s["operations"] if not o["bought"]]
    done = [o for o in s["operations"] if o["shown_result"]]
    st = [v["state"] for o in done for v in o["views"]]
    return dict(to_send=dict(views=sum(len(o["views"]) for o in todo), operations=len(todo),
                             credits=sum(o["credits"] for o in todo),
                             by_operation=[[o["send"], len(o["views"]), o["credits"]] for o in todo]),
                result=dict(views=len(st), operations=len(done), credits=sum(o["credits"] for o in done),
                            **{k: st.count(k) for k in STATE_RU}),
                accepted_before=len(s["old"]), accepted_all=len(s["old"]) + st.count("accepted"),
                provisional_views=s["provisional_views"])


def caption_rows(s: dict, kind: str) -> list:
    """The strip under the picture: rows of text, or of [(text, colour)] swatches. The first one is the title."""
    c = s["counts"]
    t, r = c["to_send"], c["result"]
    view = dict(top="вид сверху, слева его первый кадр, справа последний", start="вид из-за его первого кадра (внизу) вперёд по пути")[kind]
    ops = [(f"{k}-я: {n_views(n)}, {cr}", next(o["rgb"] for o in s["operations"] if o["send"] == k))
           for k, n, cr in t["by_operation"]]
    price = plural(t["credits"], "кредит", "кредита", "кредитов")
    sends = plural(t["operations"], "отправка", "отправки", "отправок")
    rows = []
    if s["mode"] == "plan":
        rows.append(f"Следующая партия: {n_views(t['views'])}, {sends}, {price} по прайсу. Ещё не отправлено")
        rows += _wrap("По порядку, с ценой:", ops)
    else:
        rows.append(f"Результат: снято {n_views(r['views'])}, принято {r['accepted']}, не прошло {r['failed']}, "
                    f"без проверки {r['unchecked']}")
        rows.append([(f"{STATE_RU[k]}: {r[k]}", STATE_RGB[k]) for k in STATE_RU])
        if t["views"]:
            rows += _wrap(f"Ещё не отправлено: {n_views(t['views'])}, {price}:", ops)
    rows.append([(f"принято раньше: {c['accepted_before']}", OLD_RGB), ("его путь", HIS_RGB)])
    rows.append(f"Точки только из {plural(c['accepted_all'], 'принятого вида', 'принятых видов', 'принятых видов')}; {view}")
    if c["provisional_views"]:
        rows.append(f"Ещё {n_views(c['provisional_views'])} в черновых запросах плана, здесь не показаны")
    return rows


def _wrap(head: str, ops: list, per_row: int = 5) -> list:
    return [[(head, None)] + ops[:per_row]] + [ops[k:k + per_row] for k in range(per_row, len(ops), per_row)]


def caption(raw, png, rows: list) -> dict:
    """``raw`` with the strip under it -> ``png``; a row wider than the picture gets a smaller font."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(raw).convert("RGB")
    W, pad = im.width, im.width // 60
    dr = ImageDraw.Draw(im)

    def cells(row):
        return [(row, None)] if isinstance(row, str) else row

    def width(row, f, fs):
        return sum(int(dr.textlength(t, font=f)) + (int(1.35 * fs) if rgb is not None else 0) + int(1.1 * fs)
                   for t, rgb in cells(row))

    laid = []
    for i, row in enumerate(rows):
        fs = W // (44 if i == 0 else 56)
        while True:
            f = ImageFont.truetype("C:/Windows/Fonts/" + ("arialbd.ttf" if i == 0 else "arial.ttf"), fs)
            if width(row, f, fs) <= W - 2 * pad or fs <= 14:
                break
            fs -= 1
        laid.append((row, f, fs))
    H = pad + sum(int(1.5 * fs) for _, _, fs in laid)
    strip = Image.new("RGB", (W, H), (24, 24, 24))
    ds, y = ImageDraw.Draw(strip), pad // 2
    for row, f, fs in laid:
        x = pad
        for t, rgb in cells(row):
            if rgb is not None:
                ds.rectangle([x, y + fs // 8, x + fs, y + fs + fs // 8], fill=tuple(int(255 * v) for v in rgb),
                             outline=(255, 255, 255), width=2)
                x += int(1.35 * fs)
            ds.text((x, y), t, fill=(245, 245, 245), font=f)
            x += int(ds.textlength(t, font=f)) + int(1.1 * fs)
        y += int(1.5 * fs)
    out = Image.new("RGB", (W, im.height + H))
    out.paste(im, (0, 0))
    out.paste(strip, (0, im.height))
    out.save(png)
    return dict(png=str(png), size=list(out.size), smallest_font=min(fs for _, _, fs in laid))


# ------------------------------------------------------------------------------------------------ points
def folder_points(b: dict, cache: Path) -> dict:
    """The points of the accepted views of one batch (the views' own depth), cached by its verdicts."""
    import t2_req2 as r2

    key = hashlib.sha1((Path(b["folder"]).resolve().as_posix().lower() + f"|{PER_VIEW}|").encode()
                       + verdict_file(b["folder"]).read_bytes()).hexdigest()[:12]
    f = cache / f"{Path(b['folder']).name}_{key}.npz"
    if not f.is_file():
        use = [dict(v, fusion=True) for v in b["views"] if v["state"] == "accepted"]
        cache.mkdir(parents=True, exist_ok=True)
        if use:
            p = r2.make_points(use, n=PER_VIEW * len(use))
        else:
            p = dict(P=np.zeros((0, 3), np.float32), C=np.zeros((0, 3), np.uint8), V=np.zeros(0, np.int32))
        np.savez(f, P=p["P"], C=p["C"], V=p["V"],
                 names=np.array([f"{Path(b['folder']).parent.name}/{v['name']}" for v in use], dtype=str))
    with np.load(f) as z:
        return {k: z[k] for k in ("P", "C", "V", "names")}


def points(s: dict, out: Path, cap: int = MAX_POINTS) -> dict:
    """All accepted views -> ``out`` (P, C, V = index into ``names``); returns {view: points}."""
    P, C, V, names = [], [], [], []
    for b in s["_batches"]:
        q = folder_points(b, OUT / "cache")
        P.append(q["P"]), C.append(q["C"]), V.append(q["V"] + len(names))
        names += [str(n) for n in q["names"]]
    P, C, V = np.concatenate(P), np.concatenate(C), np.concatenate(V).astype(np.int32)
    if len(P) > cap:
        k = np.sort(np.random.default_rng(0).choice(len(P), cap, replace=False))
        P, C, V = P[k], C[k], V[k]
    np.savez(out, P=P, C=C, V=V, names=np.array(names, dtype=str))
    return {names[k]: int(n) for k, n in zip(*np.unique(V, return_counts=True))}


# ------------------------------------------------------------------------------------------------ the check
def problems(dump: dict, s: dict) -> list:
    """What the window (``dump`` of t2_show_batch_blend.py) shows differently from ``s`` (empty = right)."""
    bad, want = [], {(o["send"], v["id"]): (o, v) for o in s["operations"] for v in o["views"]
                     if v["state"] == "planned" or v["shown_result"]}
    got = {(c["send"], c["id"]): c for c in dump["cameras"]}
    if set(got) != set(want) or len(dump["cameras"]) != len(want):
        bad.append(f"{len(dump['cameras'])} cameras of the batch in the window, not {len(want)}")
    for k in sorted(set(got) & set(want)):
        o, v = want[k]
        rgb = o["rgb"] if v["state"] == "planned" else STATE_RGB[v["state"]]
        if np.abs(np.subtract(got[k]["rgb"], rgb)).max() > 0.01:
            bad.append(f"{v['id']}: another colour than {v['state']}")
        if np.abs(np.subtract(got[k]["c2w"], v["c2w"])).max() > 1e-3 or abs(got[k]["fov_h"] - v["fov_h"]) > 0.05:
            bad.append(f"{v['id']}: not on its planned pose")
    if sorted(dump["old"]) != sorted(v["name"] for v in s["old"]):
        bad.append(f"{len(dump['old'])} earlier accepted views in the window, not {len(s['old'])}")
    names = {v["name"] for v in s["old"]}
    names |= {f"{Path(b['folder']).parent.name}/{v['name']}" for b in s["_batches"] for v in b["views"]
              if v["state"] == "accepted"}
    if set(dump["points_per_view"]) != names:
        bad.append(f"points of {len(dump['points_per_view'])} views, accepted are {len(names)}")
    if dump["labels"] != [o["send"] for o in s["operations"] if o["shown_result"] or not o["bought"]]:
        bad.append(f"labels of operations {dump['labels']}")
    if sorted(dump["shown"]) != sorted([dump["parent"], dump["his"]]):
        bad.append(f"shown in the window: {dump['shown']}")
    return bad


# ------------------------------------------------------------------------------------------------ the window
def alive(pid: int) -> bool:
    import subprocess

    r = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       errors="replace")
    return "blender" in r.stdout.lower()


def window(work=WORK, blend=BLEND, wait_s: float = 90.0) -> tuple[dict, bool]:
    """(bridge session of the t2 window, started now?). A window that is busy gets ``wait_s``; a second one on the same
    work folder is never started while the first process lives."""
    from gigasplat.studio import client, launch

    ptr, started = client.bridge_root(work) / client.POINTER, False
    old = jload(ptr)["pid"] if ptr.is_file() else None
    t0 = time.monotonic()
    while True:
        try:
            s = client.find_session(work)
            if not started or s["pid"] != old:
                return s, started
        except client.BridgeError as e:
            if not started and (old is None or not alive(old)):
                cmd, env = launch.studio_command(None, work, blend=blend)
                launch.launch(cmd, env, work, blend=blend)
                started = True
            elif time.monotonic() - t0 > wait_s:
                raise BadInput(f"the window does not answer: {e}") from e
        if time.monotonic() - t0 > wait_s:
            raise BadInput(f"no window after {wait_s:.0f} s (log {Path(work) / 'studio.log'})")
        time.sleep(0.5)


def memory(pid: int) -> dict:
    from gigasplat import memguard

    return dict(available_gb=round(memguard.memory_status()["available"] / memguard.GB, 2),
                window_gb=round((memguard.process_private_bytes(pid) or 0) / memguard.GB, 2))


def roomy_window(work=WORK, blend=BLEND) -> tuple[dict, bool, dict]:
    """``window``, opened again when it holds much of a nearly full memory: the build would meet its watchdog."""
    from gigasplat.studio import client

    s, started = window(work, blend)
    m = memory(s["pid"])
    if not started and m["available_gb"] < LOW_GB and m["window_gb"] > BIG_GB:
        client.exec_code("bpy.ops.wm.save_mainfile()\nbpy.app.timers.register(lambda: bpy.ops.wm.quit_blender() and None, "
                         "first_interval=0.5)\n", work, 60.0)
        t0 = time.monotonic()
        while alive(s["pid"]):
            if time.monotonic() - t0 > 30.0:
                raise BadInput(f"window {s['pid']} did not close for its restart ({m})")
            time.sleep(0.3)
        s, started = window(work, blend)
        m = dict(memory(s["pid"]), before_restart=m)
    return s, started, m


def in_window(work, limit_s: float = 100.0, **g) -> None:
    """Run the Blender half in the window with ``g`` as its globals."""
    from gigasplat.studio import client

    head = "".join(f"{k} = {v!r}\n" for k, v in g.items())
    r = client.exec_code(head + SCRIPT.read_text(encoding="utf-8"), work, limit_s)
    if r["status"] != "ok":
        raise RuntimeError(f"the window: {r['status']} after {r['seconds']} s\n{r['output'][-1800:]}")


def draw(session, started, work, blend, **g) -> tuple[dict, bool]:
    """``in_window``; a window that went away meanwhile (its memory watchdog) is opened again, once."""
    from gigasplat.studio import client

    try:
        in_window(work, **g)
    except client.BridgeError as e:
        if alive(session["pid"]):
            raise BadInput(f"the window did not finish: {e}") from e
        session, started = window(work, blend)
        in_window(work, **g)
    return session, started


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--bought", type=Path, nargs="+", action="extend", default=[])
    ap.add_argument("--shots", type=Path, required=True)
    ap.add_argument("--prefix", default="", help="put before top.png, start.png and list.json")
    ap.add_argument("--work", type=Path, default=WORK)
    ap.add_argument("--blend", type=Path, default=BLEND)
    ap.add_argument("--state", type=Path, default=Path(os.environ.get("GIGASPLAT_T2_LOOP_STATE") or STATE),
                    help='the list of bought batches ({"bought": [folder, ...]}); default: the loop\'s state.json')
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    lap = {}
    try:
        if a.state != STATE and not a.state.is_file():
            raise BadInput(f"no {a.state}")
        s = spec(a.plan, a.bought, bought_folders(a.state))
        OUT.mkdir(parents=True, exist_ok=True)
        a.shots.mkdir(parents=True, exist_ok=True)
        s["points_per_view"] = points(s, OUT / "points.npz")
        lap["prep"] = round(time.monotonic() - t0, 1)
        light = {k: v for k, v in s.items() if k != "_batches"}
        light.update(state_rgb=STATE_RGB, old_rgb=OLD_RGB, npz=str(OUT / "points.npz"))
        (OUT / "spec.json").write_text(json.dumps(light, ensure_ascii=False), encoding="utf-8")
        session, started, mem = roomy_window(a.work, a.blend)
        lap["window"] = round(time.monotonic() - t0, 1)
    except (BadInput, OSError) as e:
        print(f"t2_show_batch: {e}", file=sys.stderr)
        return 2
    raw = {k: OUT / f"{k}_raw.png" for k in ("top", "start")}
    dump_json = OUT / "window.json"
    for f in (*raw.values(), dump_json):
        f.unlink(missing_ok=True)
    try:
        session, started = draw(session, started, a.work, a.blend, SPEC=str(OUT / "spec.json"), OUT_JSON=str(dump_json),
                                BLEND=str(a.blend.resolve()), SHOTS={k: str(v) for k, v in raw.items()})
    except (RuntimeError, BadInput, OSError) as e:                  # BridgeError is a RuntimeError
        print(f"t2_show_batch: {e}", file=sys.stderr)
        return 2
    lap["blender"] = round(time.monotonic() - t0, 1)
    mem = dict(before=mem, after=memory(session["pid"]))
    bad = problems(jload(dump_json), s)
    shots = {k: caption(raw[k], a.shots / f"{a.prefix}{k}.png", caption_rows(s, k)) for k in raw}
    lap["total"] = round(time.monotonic() - t0, 1)
    res = dict(plan=s["plan"], mode=s["mode"], counts=s["counts"], caption=caption_rows(s, "top"), problems=bad,
               operations=[dict(send=o["send"], request=o["request"], operation=o["operation"], credits=o["credits"],
                                views=[dict(id=v["id"], state=v["state"]) for v in o["views"]]) for o in s["operations"]],
               points=sum(s["points_per_view"].values()), bought_folders=s["bought_folders"], not_checked_folders=s["not_checked_folders"],
               shots=shots, window=dict(pid=session["pid"], started=started, blend=str(a.blend), memory=mem), seconds=lap)
    (a.shots / f"{a.prefix}list.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("mode", "counts", "points", "problems", "window", "seconds")}
                     | dict(shots=[x["png"] for x in shots.values()]), ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
