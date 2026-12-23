"""SH-T2g: the bought request 2 of «тест 2» for the t2 window, without bpy: cameras, real points, alignment, captions.

    python -X utf8 scripts/proto/t2_req2.py prep       # work/show/t2/req2/{points_window.npz, views.json, prep.json}
    python -X utf8 scripts/proto/t2_req2.py ncc        # the points in his frame 004 (0 / +4 / -4 deg) -> ncc.json
    python -X utf8 scripts/proto/t2_req2.py caption <raw.png> <top|start>

The 28 views (``real/frames.json``) are in the Atlas "rub" world like request 1 and land in the window through the same
3 x 3 (``t2_draft.rub_to_window``). The points are the views' own z-depth (EXR) lifted at pixel centres with the
picture's colour, confidence >= CONF (the pilot's gen_checks ``conf_min``), ONLY from views whose verdict is not
«fail»; a uniform random sample of N_POINTS over all those pixels. ``problems(dump)`` is the check of the test: the
window's cameras per verdict = verdict.json, no point from a failed view, the planned request 2 of plan_j kept, hidden.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import t2_draft as td  # noqa: E402
import t2_window_j as pj  # noqa: E402

P2 = pathlib.Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p2/p2")
OUT = ROOT / "work" / "show" / "t2"
REQ = OUT / "req2"
NPZ, VIEWS_JSON, WINDOW_JSON = REQ / "points_window.npz", REQ / "views.json", REQ / "window.json"
VIEWS, POINTS, POINTS_OBJ = "запрос 2 · виды", "запрос 2 · точки", "Запрос 2 точки"
CONF = 0.3
N_POINTS = 300_000
HFOV = 68.014
SPENT = "потрачено 1 140 из 10 000 по прайсу"


def verdicts(folder=P2) -> dict:
    """{view name: pass | warn | fail} of a bought request (default: request 2), straight from verdict.json."""
    return {v["name"]: v["verdict"] for v in td.jload(folder / "verdict.json")["views"]}


def bought_views(M=None, folder=P2, tag="2", ver=None) -> list[dict]:
    M = td.rub_to_window() if M is None else M
    ver = verdicts(folder) if ver is None else ver
    out = []
    for f in td.jload(folder / "real" / "frames.json")["frames"]:
        cam = f["camera"]
        out.append(dict(name=f["name"], view=f["view"], label=f"{tag}·{f['name'][:2]}",
                        c2w=td.rub_c2w(cam["extrinsics"], M).tolist(), intr=cam["intrinsics"], verdict=ver[f["name"]],
                        image=str(folder / "real" / f["image"]), depth=str(folder / "real" / f["depth"]),
                        confidence=str(folder / "real" / f["confidence"])))
    return out


def confident_depth(v) -> tuple[np.ndarray, np.ndarray]:
    """z-depth of a view and the mask of its usable pixels."""
    from PIL import Image

    from gigasplat.geometry.exr import read_depth

    z = read_depth(v["depth"])
    c = np.asarray(Image.open(v["confidence"]).convert("L"), np.float32) / 255.0
    return z, np.isfinite(z) & (z > 0) & (c >= CONF)


def lift(v, r, c, z) -> np.ndarray:
    """Pixels (row, column) with z-depth ``z`` of the rub camera ``v`` -> window points."""
    i, M = v["intr"], np.asarray(v["c2w"], np.float64)
    q = np.stack([(c + 0.5 - i["cx"]) / i["fx"] * z, -(r + 0.5 - i["cy"]) / i["fy"] * z, -z], 1)
    return q @ M[:3, :3].T + M[:3, 3]


def make_points(views, skip=("fail",), n=N_POINTS, seed=0) -> dict:
    """P, C (uint8), V (index into ``views``), S (radius: 0.6 of the sample spacing at that depth), per-view counts."""
    from PIL import Image

    maps = {k: confident_depth(v) for k, v in enumerate(views) if v.get("fusion", v["verdict"] not in skip)}
    total = sum(int(m.sum()) for _, m in maps.values())
    rate = min(1.0, n / total)
    stride = 1.0 / math.sqrt(rate)
    rng = np.random.default_rng(seed)
    P, C, V, S = [], [], [], []
    for k, (z, m) in maps.items():
        r, c = np.nonzero(m)
        s = np.sort(rng.choice(len(r), int(round(rate * len(r))), replace=False))
        r, c = r[s], c[s]
        d = z[r, c].astype(np.float64)
        P.append(lift(views[k], r, c, d))
        C.append(np.asarray(Image.open(views[k]["image"]).convert("RGB"))[r, c])
        V.append(np.full(len(r), k, np.int32))
        S.append(0.6 * d * stride / views[k]["intr"]["fx"])
    P = np.concatenate(P).astype(np.float32)
    V = np.concatenate(V)
    return dict(P=P, C=np.concatenate(C).astype(np.uint8), V=V, S=np.concatenate(S).astype(np.float32),
                confident_pixels=total, per_view={views[k]["name"]: int((V == k).sum()) for k in maps})


def plan_diff(views) -> dict:
    """Bought cameras against plan_j's request 2 (the window's planned cameras)."""
    q2 = next(q for q in pj.spec()["requests"] if q["request"] == 2)
    want = {v["id"]: np.asarray(v["c2w"], float) for v in q2["views"]}
    d = [np.asarray(v["c2w"]) - want[v["view"]] for v in views]
    return dict(matched=len(d), max_position_m=round(max(float(np.linalg.norm(x[:3, 3])) for x in d), 5),
                max_rotation_entry=round(max(float(np.abs(x[:3, :3]).max()) for x in d), 6))


def clearance(views, radius=1.0) -> dict:
    """Height of each camera above the ground under it: the 10 % quantile of z of his points and the request's points
    below the camera within ``radius`` metres of its vertical (None when fewer than 20 such points)."""
    his = np.load(OUT / "points.npz")["P"]
    W = np.vstack([his, np.load(NPZ)["P"], np.load(OUT / "draft" / "draft_window.npz")["P"]]).astype(np.float64)
    out = {}
    for v in views:
        c = np.asarray(v["c2w"])[:3, 3]
        near = W[np.hypot(W[:, 0] - c[0], W[:, 1] - c[1]) <= radius]
        out[v["name"][:2]] = round(float(c[2] - np.quantile(near[:, 2], 0.1)), 2) if len(near) >= 20 else None
    return out


def prep() -> dict:
    REQ.mkdir(parents=True, exist_ok=True)
    views = bought_views()
    pts = make_points(views)
    np.savez_compressed(NPZ, P=pts["P"], C=pts["C"], V=pts["V"], S=pts["S"])
    VIEWS_JSON.write_text(json.dumps(dict(views=views, verdict_rgb=td.VERDICT_RGB, verdict_ru=td.VERDICT_RU),
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    info = dict(verdicts={k: sum(v["verdict"] == k for v in views) for k in td.VERDICT_RGB}, points=len(pts["P"]),
                confident_pixels=pts["confident_pixels"], conf_min=CONF, per_view=pts["per_view"],
                plan_j=plan_diff(views), camera_above_ground_m=clearance(views),
                pos_p5_p50_p95=np.quantile(pts["P"], [0.05, 0.5, 0.95], axis=0).round(2).tolist())
    (REQ / "prep.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def gaussians(P, C, S) -> dict:
    n = len(P)
    return dict(pos=np.asarray(P, np.float64), rot=np.tile(np.eye(3), (n, 1, 1)),
                scale=np.repeat(np.asarray(S, np.float64)[:, None], 3, 1), rgb=np.asarray(C, np.float64) / 255.0,
                opacity=np.full(n, 0.95))


def turned(P, centre, deg):
    """The points turned about the vertical through ``centre``."""
    a = math.radians(deg)
    R = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    return (np.asarray(P, np.float64) - centre) @ R.T + centre


def ncc(frame="004", k=4, turns=(0.0, 4.0, -4.0), out=REQ, npz=NPZ) -> dict:
    """SH-T2e's measure (gradient NCC at shift 0 px, ``t2_world_check.overlay``) of the window's points rendered from
    his camera ``frame`` against his picture, as they are and turned about the vertical through that camera."""
    from PIL import Image

    from t2_world_check import overlay

    cam = next(c for c in td.his_cameras() if c["name"] == frame)
    centre = np.asarray(cam["c2w"])[:3, 3]
    with np.load(npz) as z:
        P, C, S = z["P"], z["C"], z["S"]
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    for t in turns:
        rgb, _, _ = td.ewa_render(gaussians(turned(P, centre, t), C, S), cam["c2w"], td.scaled(cam["intr"], k))
        tag = f"from{frame}_{t:+.0f}deg"
        Image.fromarray(td.to_u8(rgb)).save(out / f"{tag}_render.png")
        o = overlay(out / f"{tag}_render.png", cam["image"], out / f"{tag}_overlay.png", HFOV)
        res[f"{t:+.0f}"] = {q: o[q] for q in ("grad_ncc_at_0", "shift_px", "covered")}
    return res


def problems(dump: dict, ver: dict | None = None) -> list:
    """What in the window ``dump`` (t2_req2_blend.py) is wrong (empty = right)."""
    ver = verdicts() if ver is None else ver
    bad = []
    for k in td.VERDICT_RGB:
        want = sorted(n for n, v in ver.items() if v == k)
        got = sorted(dump["views"].get(k, []))
        if got != want:
            bad.append(f"verdict {k}: {len(got)} cameras {got[:3]}, verdict.json has {len(want)}")
    failed = {n: c for n, c in dump["points_per_view"].items() if ver.get(n) == "fail" and c}
    if failed:
        bad.append(f"points from failed views: {failed}")
    none = sorted(n for n, v in ver.items() if v != "fail" and not dump["points_per_view"].get(n))
    if none:
        bad.append(f"accepted views without points: {none}")
    if sum(dump["points_per_view"].values()) != dump["points"]:
        bad.append(f"{dump['points']} points in the mesh, {sum(dump['points_per_view'].values())} with a view")
    if not dump["points_shown"] or not dump["views_shown"]:
        bad.append("request 2 is not visible")
    if dump["backgrounds"] != dict(right=len(ver), shown=0):
        bad.append(f"camera backgrounds {dump['backgrounds']}")
    if dump["planned_request_2"] != dict(cameras=28, hidden=True):
        bad.append(f"planned request 2: {dump['planned_request_2']}")
    if dump["stale_hidden"] != [True, True]:
        bad.append(f"plan_i and its copy drops (kept, hidden): {dump['stale_hidden']}")
    return bad


def caption_rows(kind: str, dump: dict) -> list:
    n1 = {k: dump["request_1"].get(k, 0) for k in td.VERDICT_RGB}
    n2 = {k: len(dump["views"][k]) for k in td.VERDICT_RGB}
    title = dict(top="Куплены запросы 1 и 2, вид сверху: камеры по вердикту и настоящие точки запроса 2",
                 start="Куплены запросы 1 и 2, вид из-за его фото (кадр 000) вдоль пути")[kind]
    legend = [(f"пройдено: {n1['pass']} + {n2['pass']}", td.VERDICT_RGB["pass"]),
              (f"предупреждение: {n1['warn']} + {n2['warn']}", td.VERDICT_RGB["warn"]),
              (f"не прошёл: {n1['fail']} + {n2['fail']}, точек не даёт", td.VERDICT_RGB["fail"]),
              ("его путь 000–010", (1.0, 0.55, 0.1)), ("его фото", (1.0, 1.0, 1.0))]
    accepted = n2["pass"] + n2["warn"]
    total = f"{dump['points']:,}".replace(",", " ")
    a, b = ("номера 01–28: запрос 1", "номера 2·01–2·28: запрос 2") if kind == "top" else ("запрос 1", "запрос 2")
    pts = (f"{a} ({sum(n1.values())} видов) · {b} ({sum(n2.values())} видов) · "
           f"точки: глубина {accepted} принятых видов запроса 2, {total}")
    return [title, legend, pts, f"в легенде: запрос 1 + запрос 2 · {SPENT}"]


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "prep":
        print(json.dumps(prep(), ensure_ascii=False))
    elif cmd == "ncc":
        res = ncc()
        (REQ / "ncc.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res))
    elif cmd == "caption":
        d = json.loads(WINDOW_JSON.read_text(encoding="utf-8"))
        print(json.dumps(pj.caption(pathlib.Path(sys.argv[2]), sys.argv[3], d, caption_rows(sys.argv[3], d)),
                         ensure_ascii=False))
