"""SH-T2i: request 3 part 1 (bought, 21 views) by verdict for the t2 window, without bpy: cameras, points, the lines to
the earlier frames the failed views disagree with, the window check, the alignment check, the captions.

    python -X utf8 scripts/proto/t2_req3.py prep      # work/show/t2/req3/{points_window.npz, views.json, prep.json}
    python -X utf8 scripts/proto/t2_req3.py align     # the WINDOW's cameras against their pictures, and turned -> align.json
    python -X utf8 scripts/proto/t2_req3.py caption <raw.png> <top|start|red>

Part 1 = plan_k's part A of request 3 (operation 2 of its file). Points only from the views verdict.json gives to
fusion (not failed, not the holdout). ``disagreements()``: per failed view the first failing pair (verdict.json's
reasons, in their order) with a frame of an EARLIER request or his video; its colour says whether that frame was in this
request's context (plan.json). A failed view whose failing pairs are all inside this request has no earlier frame: its
line goes to the first such partner in a third colour («own»), so it is counted neither as orange nor as grey.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

import t2_draft as td
import t2_window_j as pj
import t2_window_k as pk
import t2_req2 as r2

ROOT = td.ROOT if hasattr(td, "ROOT") else r2.ROOT
P3 = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p3/p3_o2")
OUT = r2.OUT
REQ = OUT / "req3"
NPZ, VIEWS_JSON, WINDOW_JSON = REQ / "points_window.npz", REQ / "views.json", REQ / "window.json"
PARENT = "запрос 3 · часть 1"
VIEWS, POINTS, LINES, LEGEND = (f"{PARENT} · {x}" for x in ("виды", "точки", "споры", "легенда"))
N_POINTS = 150_000            # request 2 gave 300,000 for 22 views: the same density per view, half the memory
MAX_WINDOW_POINTS = 2_000_000
KIND_RGB = {"orange": (1.0, 0.42, 0.0), "grey": (0.45, 0.45, 0.47), "own": (0.0, 0.5, 0.45)}
KIND_RU = {"orange": "спор с кадром, которого НЕ было в контексте", "grey": "спор с кадром из контекста",
           "own": "спор внутри запроса 3 (прежних нет)"}
NOT_SENT = " · не отправлено"
FAILS = re.compile(r"^(\w+) fail vs (\S+?):")


def views() -> list[dict]:
    """The 21 cameras in the window frame with verdict, holdout and ``fusion`` (gives points)."""
    flags = {v["name"]: v for v in td.jload(P3 / "verdict.json")["views"]}
    out = r2.bought_views(folder=P3, tag="3")
    for v in out:
        v["holdout"], v["fusion"] = bool(flags[v["name"]]["holdout"]), bool(flags[v["name"]]["use_for_fusion"])
    return out


def earlier_frames() -> dict:
    """{frame name of the report: (context id, short label, c2w in the window)} of his video and requests 1 and 2."""
    out = {f"web_t2/{c['name']}": ("photo" if c["name"] == "000" else f"his-{c['name']}", c["name"], np.asarray(c["c2w"]))
           for c in td.his_cameras()}
    for tag, folder in (("1", td.P1), ("2", r2.P2)):
        for v in r2.bought_views(folder=folder, tag=tag):
            out[f"real/{v['name']}"] = (v["view"], v["label"], np.asarray(v["c2w"]))
    return out


def disagreements() -> list[dict]:
    ver = td.jload(P3 / "verdict.json")["views"]
    pairs = td.jload(P3 / "report" / "gen_checks.json")["pairs"]
    context = set(td.jload(P3 / "plan.json")["context"])
    own = {f"real/{v['name']}": v for v in views()}
    early = earlier_frames()
    assert not set(own) & set(early)
    out = []
    for v in ver:
        if v["verdict"] != "fail":
            continue
        me = f"real/{v['name']}"
        reasons = [m.groups() for m in map(FAILS.match, v["reasons"]) if m]
        # every failing pair of the report with an earlier frame (the reasons keep only the worst pair per criterion)
        failing = [p["a"] if p["b"] == me else p["b"] for p in pairs
                   if me in (p["a"], p["b"]) and p.get("checked") and p["verdict"] == "fail"]
        failing = [f for f in failing if f in early]
        first = next((x for x in reasons if x[1] in early), None)
        if first is None and failing:
            raise ValueError(f"{me}: a failing pair with an earlier frame that is not in the reasons: {failing}")
        crit, partner = first or reasons[0]
        cid, label, c2w = early[partner] if first else (None, own[partner]["label"], np.asarray(own[partner]["c2w"]))
        out.append(dict(view=v["name"], label=own[me]["label"], criterion=crit, partner=partner, partner_label=label,
                        partner_id=cid, kind="own" if first is None else "grey" if cid in context else "orange",
                        start=np.asarray(own[me]["c2w"])[:3, 3].tolist(), end=c2w[:3, 3].tolist(),
                        failing_earlier=len(failing), failing_in_context=sum(early[f][0] in context for f in failing)))
    return out


def prep() -> dict:
    REQ.mkdir(parents=True, exist_ok=True)
    vs, lines = views(), disagreements()
    use = [v for v in vs if v["fusion"]]
    pts = r2.make_points(use, n=N_POINTS)
    np.savez_compressed(NPZ, P=pts["P"], C=pts["C"], V=pts["V"], S=pts["S"], names=np.array([v["name"] for v in use]))
    VIEWS_JSON.write_text(json.dumps(dict(views=vs, lines=lines, verdict_rgb=td.VERDICT_RGB, verdict_ru=td.VERDICT_RU),
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    plan = {v["id"]: np.asarray(v["c2w"]) for v in part_a()["views"]}
    info = dict(verdicts={k: sum(v["verdict"] == k for v in vs) for k in td.VERDICT_RGB}, accepted=len(use),
                holdout=[v["name"] for v in vs if v["holdout"]], points=len(pts["P"]),
                confident_pixels=pts["confident_pixels"], per_view=pts["per_view"],
                same_views_as_plan_k_3a=sorted(plan) == sorted(v["view"] for v in vs),
                off_plan_k_m=round(max(float(np.linalg.norm(np.asarray(v["c2w"])[:3, 3] - plan[v["view"]][:3, 3]))
                                       for v in vs), 6),
                lines={k: [f"{x['label']} -> {x['partner_label']} ({x['criterion']}; fails with {x['failing_earlier']} "
                           f"earlier, {x['failing_in_context']} of them context)" for x in lines if x["kind"] == k]
                       for k in KIND_RGB})
    (REQ / "prep.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def part_a() -> dict:
    return next(p for q in pk.spec()["requests"] if q["request"] == pk.MAIN for p in q["parts"] if p["part"] == "A")


def problems(dump: dict, info: dict | None = None) -> list:
    """What in the window ``dump`` (t2_req3_blend.py) differs from the bought files (empty = right). ``info``: the prep's
    views.json (Blender's Python cannot read the poses itself: no pydantic); without it everything is read afresh."""
    info = info or dict(views=views(), lines=disagreements())
    vs, bad = {v["name"]: v for v in info["views"]}, []
    for k in td.VERDICT_RGB:
        want, got = sorted(n for n, v in vs.items() if v["verdict"] == k), sorted(dump["views"].get(k, []))
        if got != want:
            bad.append(f"verdict {k}: {len(got)} cameras, verdict.json has {len(want)}")
    if dump["holdout"] != sorted(n for n, v in vs.items() if v["holdout"]):
        bad.append(f"holdout outlines {dump['holdout']}")
    for n, c in dump["cameras"].items():
        off = float(np.abs(np.asarray(c["c2w"]) - np.asarray(vs[n]["c2w"])).max()) if n in vs else 9.0
        i = vs[n]["intr"] if n in vs else dict(width=1, fx=1)
        if off > 1e-4 or abs(c["fov_h"] - 2 * np.degrees(np.arctan(i["width"] / 2 / i["fx"]))) > 0.01:
            bad.append(f"camera {n}: {off:.4f} off its pose, or another lens")
    fusion = {n for n, v in vs.items() if v["fusion"]}
    got = {n for n, c in dump["points_per_view"].items() if c}
    if got != fusion:
        bad.append(f"points from views that give none: {sorted(got - fusion)}; accepted without points: {sorted(fusion - got)}")
    if sum(dump["points_per_view"].values()) != dump["points"] or dump["window_points"] >= MAX_WINDOW_POINTS:
        bad.append(f"{dump['points']} points here, {dump['window_points']} in the window")
    want = {x["view"]: x for x in info["lines"]}
    if sorted(x["view"] for x in dump["lines"]) != sorted(want):
        bad.append(f"lines from {len(dump['lines'])} failed views, not {len(want)}")
    for x in dump["lines"]:
        w = want.get(x["view"])
        if w and (x["kind"] != w["kind"] or max(np.linalg.norm(np.subtract(x[e], w[e])) for e in ("start", "end")) > 0.01):
            bad.append(f"line {x['view']}: {x['kind']} to {np.round(x['end'], 2).tolist()}, "
                       f"not {w['kind']} to {w['partner_label']}")
    if dump["backgrounds"] != dict(right=len(vs), shown=0):
        bad.append(f"camera backgrounds {dump['backgrounds']}")
    if not all(dump["shown"].values()) or len(dump["shown"]) != 4:
        bad.append(f"shown: {dump['shown']}")
    if dump["legend_rows"] < 8:
        bad.append(f"legend of {dump['legend_rows']} rows")
    if dump["plan_k"] != {"3A": [False, False], "3B": [True, True], "3C": [True, True]}:
        bad.append(f"plan k parts (shown, marked as not sent): {dump['plan_k']}")
    if dump["leftovers"]:
        bad.append(f"leftovers of an earlier build: {dump['leftovers'][:4]}")
    return bad


def align(k=4) -> dict:
    """SH-T2e's measure (gradient NCC at shift 0) for the cameras AS THEY STAND IN THE WINDOW (window.json): the
    accepted points, without the view's own, drawn from the camera against its picture; then the same camera turned
    +4 / -4 deg about the vertical (negative control: the measure must drop and the best shift must move)."""
    from PIL import Image

    from t2_world_check import overlay

    dump = json.loads(WINDOW_JSON.read_text(encoding="utf-8"))
    vs = {v["name"]: v for v in views()}
    his = {c["name"]: c for c in td.his_cameras()}
    with np.load(NPZ) as z:
        P, C, S, V, names = z["P"], z["C"], z["S"], z["V"], [str(n) for n in z["names"]]
    out = REQ / "align"
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    todo = [(f"his {n}", dump["his"][n], his[n]) for n in ("005", "006", "007")]
    todo += [(n, dump["cameras"][n], vs[n]) for n in ("06_K26-Y90P0", "10_K35-Y45P0", "16_K44-Y45P30", "21_K23-Y90P0")]
    for name, cam, src in todo:
        keep = V != names.index(name) if name in names else np.ones(len(P), bool)
        c2w = np.asarray(cam["c2w"])
        res[name] = {}
        for t in (0.0, 4.0, -4.0):
            G = r2.gaussians(r2.turned(P[keep], c2w[:3, 3], t), C[keep], S[keep])
            rgb, _, _ = td.ewa_render(G, c2w, td.scaled(src["intr"], k))
            tag = f"{name.replace(' ', '')}_{t:+.0f}"
            Image.fromarray(td.to_u8(rgb)).save(out / f"{tag}_render.png")
            o = overlay(out / f"{tag}_render.png", src["image"], out / f"{tag}_overlay.png", cam["fov_h"])
            res[name][f"{t:+.0f}"] = [o["grad_ncc_at_0"], o["shift_px"], o["covered"]]
        if name.startswith("his "):                 # the control of the measure itself: his own points from his frame
            Q, qc = (np.load(OUT / "points.npz")[q] for q in "PC")
            d = np.linalg.norm(Q - c2w[:3, 3], axis=1)
            rgb, _, _ = td.ewa_render(r2.gaussians(Q, qc, np.maximum(0.004 * d, 0.01)), c2w, td.scaled(src["intr"], k))
            f = out / f"{name.replace(' ', '')}_own_render.png"
            Image.fromarray(td.to_u8(rgb)).save(f)
            o = overlay(f, src["image"], f.with_name(f.name.replace("render", "overlay")), cam["fov_h"])
            res[name]["his own points"] = [o["grad_ncc_at_0"], o["shift_px"], o["covered"]]
            res[name]["in front"] = in_front(Q, P, V, names, c2w, src["intr"])
    (REQ / "align.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def in_front(own, P, V, names, c2w, intr, cells=64, nearer=0.7) -> dict:
    """{view: [its points nearer than ``nearer`` x his nearest surface in the same cell of his frame, in his frame]}:
    accepted points that stand where his frame looks through. ``cells`` columns across the frame."""
    k = intr["width"] / cells

    def proj(Q):
        q = (np.asarray(Q, float) - c2w[:3, 3]) @ c2w[:3, :3]
        d = np.where(-q[:, 2] > 0.1, -q[:, 2], np.nan)
        u, v = q[:, 0] / d * intr["fx"] + intr["cx"], -q[:, 1] / d * intr["fy"] + intr["cy"]
        ok = (u >= 0) & (u < intr["width"]) & (v >= 0) & (v < intr["height"])
        return (u[ok] // k).astype(int), (v[ok] // k).astype(int), d[ok], np.nonzero(ok)[0]

    near = np.full((int(intr["height"] // k) + 1, cells + 1), np.nan)
    u, v, d, _ = proj(own)
    order = np.argsort(-d)                                       # the nearest is written last
    near[v[order], u[order]] = d[order]
    u, v, d, idx = proj(P)
    front = d < nearer * near[v, u]
    return {names[j]: [int((front & (V[idx] == j)).sum()), int((V[idx] == j).sum())] for j in range(len(names))
            if (V[idx] == j).any()}


def legend_rows(vs, lines) -> list:
    """[(text, rgb)] of the legend in the window; the captions use the same words."""
    n = {k: sum(v["verdict"] == k for v in vs) for k in td.VERDICT_RGB}
    m = {k: sum(x["kind"] == k for x in lines) for k in KIND_RGB}
    return ([(f"{td.VERDICT_RU[k]}: {n[k]}", td.VERDICT_RGB[k]) for k in n]
            + [("белая рамка: контроль " + ", ".join(v["label"] for v in vs if v["holdout"]) + ", точек не даёт", pj.HOLD_RGB)]
            + [(f"{KIND_RU[k]}: {m[k]}", KIND_RGB[k]) for k in m]
            + [("синие и фиолетовые: части 2 и 3, не отправлено", pk.RGB["B"])])


def caption_rows(kind: str, dump: dict) -> list:
    info = json.loads(VIEWS_JSON.read_text(encoding="utf-8"))
    rows = legend_rows(info["views"], info["lines"])
    n_ok = sum(1 for c in dump["points_per_view"].values() if c)
    here, before = (f"{x:,}".replace(",", " ") for x in (dump["points"], dump["clouds"][r2.POINTS_OBJ]))
    pts = f"точки: {here} из глубины {n_ok} принятых видов части 1 и {before} запроса 2"
    title = dict(top="Запрос 3, часть 1 (21 вид) по вердикту, вид сверху: путь 000–008 и споры непрошедших видов",
                 start="Запрос 3, часть 1, вид от начала пути (от кадра 000, слева и сверху) вперёд",
                 red="Два красных вида 3·09 и 3·13 и их линии к его кадру 006 (остальные камеры в этом снимке скрыты)")[kind]
    if kind == "red":
        return [title, [("не прошёл: 3·09 (K33-Y135P30) и 3·13 (K37-Y135P30)", td.VERDICT_RGB["fail"]),
                        ("его кадр 006", (1.0, 0.55, 0.1))],
                [("оба спорят с кадром 006, которого не было в контексте части 1", KIND_RGB["orange"])],
                f"{pts}; сами 3·09 и 3·13 точек не дают"]
    return [title, rows[:4], rows[4:6], rows[6:7] + [("часть 2: не отправлено", pk.RGB["B"]),
                                                     ("часть 3: не отправлено", pk.RGB["C"]),
                                                     ("его путь", (1.0, 0.55, 0.1))],
            "линия идёт от непрошедшего вида к кадру, с которым он спорит (шарик); 3·NN: вид части 1, 1·NN и 2·NN: запросы 1 и 2",
            pts]


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "caption":
        d = json.loads(WINDOW_JSON.read_text(encoding="utf-8"))
        print(json.dumps(pj.caption(Path(sys.argv[2]), sys.argv[3], d, caption_rows(sys.argv[3], d)), ensure_ascii=False))
    else:
        print(json.dumps(dict(prep=prep, align=align)[cmd](), ensure_ascii=False))
