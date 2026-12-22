"""Lane Show SH1-SH3: work/show/<scene>.blend for the maintainer's windows.

    python -X utf8 scripts/proto/show_sh1.py build|check|rebuild mexica|kitchen2|mexica_v2|kitchen2_v2

build: copies of the plans' tree.json under work/show/<scene>/<plan>/ (the live panel writes beside its tree; the
planner folders stay read-only), points.npz from the PLY in the tree frame (for the up gate), the up gate of every
plan (``growth_tree_show.up_gate``, as the builder), the splats decimated to at most 1.5 M (``scene_splats``), then
``show_sh1_blend.py`` in background Blender under the memory guard. check: background Blender opens the .blend,
counts and renders work/show/<scene>_top.png and _oblique.png (and one pair per plan in the scene's ``also``).
rebuild: build, then check (SH3: one command for kitchen2_v2 after every planner stage).

SH3 kitchen2_v2: the six test-bed variants (``VARIANTS``, test-bed commit e2ad9b4 and later): A the main plan with the
slider and the 12 keys, B, C, D, D-wide and E hidden with all views shown. Every view's ``request`` is its Atlas request
in the export (t2_requests.json, by frame id); D-wide's context-only skeleton frames are «опора»."""
from __future__ import annotations

import filecmp
import hashlib
import json
import os
import pathlib
import shutil
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_show as gts  # noqa: E402
from gigasplat.plan.tree_plan import UpAxisError  # noqa: E402
from gigasplat.studio import label_layout, tree_nav  # noqa: E402  (no bpy)

OUT = ROOT / "work" / "show"
GP = pathlib.Path("C:/dev/gigasplat-wt/growth-planner/work")
TB = pathlib.Path("C:/dev/gigasplat-wt/test-bed/work/t_bed")
MAX_SPLATS = 1_500_000
NPZ_POINTS = 300_000
VARIANTS = ("A", "B", "C", "D", "D-wide", "E")  # test-bed T1f; the first is the main plan
CONTEXT = "опора"  # D-wide's skeleton frames: context only (sources for the fill, not targets of their own)
Z14_LABEL = "Z14 32 · кадров с фото: {n} · {req}{copy}"  # S22b: the main plan's collection, in Russian
# SH-T2: his scene «тест 2» (web-import work/web_t2: depth points, no splat) and the walk planner's plan; the plan folder
# is a launch option (``--plan DIR`` or GIGASPLAT_T2_PLAN): the lead rebuilds the window from plan_f the same way
WEB_T2 = pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web_t2")
T2_PLAN = pathlib.Path(os.environ.get("GIGASPLAT_T2_PLAN") or "C:/dev/gigasplat-wt/walk-plan/work/t2/plan")
T2_LABEL = "План прогулки ({plan}) · кадров с фото: {n} · {req} · фото белое"
HIS_T2 = "Путь Андрея: 11 кадров"
HIS_RGB = (1.0, 0.55, 0.1)  # orange, as the path in his t2_light.blend; no request colour is orange


def set_plan(folder) -> pathlib.Path:
    """SH-T2: the t2 window's plan folder (tree.json + requests.json, the walk planner's format)."""
    global T2_PLAN
    T2_PLAN = pathlib.Path(folder).resolve()
    if not (T2_PLAN / "tree.json").is_file():
        raise FileNotFoundError(f"{T2_PLAN}: no tree.json")
    return T2_PLAN


def plan_requests(folder, tree) -> dict:
    """{view id: request} from the plan folder's requests.json (the walk planner's export), else the tree's own
    ``requests`` list (the same format). The tree's per-view ``request`` is not the export's (t2: all 1)."""
    p = pathlib.Path(folder) / "requests.json"
    reqs = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else tree.get("requests") or []
    return {v: int(q["request"]) for q in reqs for v in q["views"]}


def his_frames(path) -> list[dict]:
    """tree_his.json (web-import path_report: his cameras in the planner frame, Z up) -> [{name «000», c2w, fov_h, w,
    h}] by order; frame 000 is his photo."""
    vs = sorted(json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["views"], key=lambda v: v["order"])
    return [dict(name=f"{int(v['frame']):03d}", c2w=v["c2w"], fov_h=float(v["fov_h_deg"]), w=v["w"], h=v["h"])
            for v in vs]
KITCHEN2_PLY = str(pathlib.Path.home().joinpath("Downloads", "TUTOR", "LCC_PLY_USDZ", "PLY", "point_cloud",
                                                "iteration_100", "point_cloud_1.ply"))


def newest_s20_mexica():
    up = json.loads((GP / "s19/mexica_cache/tree.json").read_text(encoding="utf-8"))["up"]
    best = None
    for p in (GP / "s20").rglob("tree.json"):
        t = json.loads(p.read_text(encoding="utf-8"))
        if t.get("up") == up and (best is None or p.stat().st_mtime > best.stat().st_mtime):
            best = p
    return best


def scenes():
    s20 = newest_s20_mexica()
    return {
        "mexica": dict(
            ply=r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply",
            plans=[dict(label="S19 plan, 59 views", short="S19", tree=GP / "s19/mexica_cache/tree.json")]
            + ([dict(label="S20 newest ({rel}), {n} views", short="S20", tree=s20, rel=s20.parent.relative_to(GP / "s20")
                     .as_posix())] if s20 else []),
            cams=[dict(label="His 65", path=pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web/cameras.json"))],
            dome=True),  # World Labs closed sphere world: the oblique proof render stays inside
        # SH2: the S20d plan (57 views, coverage x1 0.8117 in s20-decisions.md, all rules on) is the main plan with the
        # slider and the 12 keys; S19 and His 65 hidden (His 65 frame proven, but his cameras fly over the decks:
        # docs/wip/show-sh1.md SH2 step 1).
        # S22b (Z14b): the Z14 default plan (cap 32, one request, known_lo 0; growth-planner 7a1923a, no --set) is the
        # main plan, coloured by request; S20d stays as a hidden comparison, S19 and His 65 hidden.
        "mexica_v2": dict(
            ply=r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply",
            plans=[dict(label=Z14_LABEL, short="Z14", tree=GP / "s22b/mexica_z14/tree.json", colour="request"),
                   dict(label="Сравнение S20d · кадров: {n}", short="S20d", tree=GP / "s20/s20d/mex/tree.json"),
                   dict(label="S19 plan, {n} views", short="S19", tree=GP / "s19/mexica_cache/tree.json")],
            cams=[dict(label="His 65", path=pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web/cameras.json"))],
            dome=True),
        "kitchen2": dict(
            ply=KITCHEN2_PLY,
            plans=[dict(label=f"Plan {k}, {{n}} views", short=k, tree=TB / f"plans/{k}/tree.json") for k in "ABC"],
            photo=True),
        # SH3: all six test-bed variants, the request numbers of the export; splats from kitchen2's cache
        # S22b: the new main variant «Z14 32» (the Z14 default plan of growth-planner); A..E hidden
        "kitchen2_v2": dict(
            ply=KITCHEN2_PLY,
            plans=[dict(label=Z14_LABEL, short="Z14", tree=GP / "s22b/kitchen2_z14/tree.json", colour="request")]
            + [dict(label=f"Plan {k}, {{n}} views{{ctx}}", short=k, tree=TB / f"plans/{k}/tree.json")
               for k in VARIANTS],
            requests=TB / "plans/t2_requests.json", photo=True, splats_from="kitchen2", also=["D-wide"], base="A"),
        # SH-T2: no splat; the depth points (points.npz, planner frame = the plan's frame) are the scene; his 11
        # cameras a layer; the plan the main layer coloured by request (requests.json of the plan folder)
        "t2": dict(
            points=WEB_T2 / "points.npz",
            plans=[dict(label=T2_LABEL, short="walk", tree=T2_PLAN / "tree.json", colour="request",
                        requests_dir=T2_PLAN, style="walk")],  # SH-T2b: frusta, arrows, labels for the whole path
            his=dict(label=HIS_T2, path=WEB_T2 / "tree_his.json", rgb=HIS_RGB),
            photo=True, photo_label="Фото Андрея (кадр 000)"),
    }


def export_requests(path) -> dict:
    """t2_requests.json -> {variant: {frame id: Atlas request number}} (the numbers the paid run will send)."""
    r = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return {k: {t["frame"]: int(q["request"]) for q in v["requests"] for t in q["targets"]}
            for k, v in r["variants"].items()}


def skeleton_to_v3(tree: dict, base: dict) -> dict:
    """test-bed skeleton plans (D, D-wide; ``kind`` «t_bed skeleton plan (T1d)») -> the builder's contract v3.
    They stand on the same kitchen2 grid and photo station as the base plan A (N0 at the same point), so the frame
    fields (``frame``, ``up``, ``frame_fix``, ``up_check``) come from A. A node looks where its first view looks; a
    station hangs on the photo view. The plan has no known share and no coverage per view: known 0 for the validator,
    ``known_na`` drops it from the card; its ``sky`` / ``near`` / ``depth_median`` are the S20 names."""
    t = {k: v for k, v in tree.items() if k not in ("nodes", "views")}
    for k in ("frame", "up", "frame_fix", "up_check"):
        if k in base:
            t[k] = base[k]
    views = [dict(v) for v in tree["views"]]
    nodes = [dict(n) for n in tree["nodes"]]
    first: dict = {}
    for v in sorted((v for v in views if not v["skipped"]), key=lambda v: v["order"]):
        first.setdefault(v["node"], v)
    photo = next(v["id"] for v in views if v.get("order") == 1)
    for n in nodes:
        if "forward" not in n:
            n["forward"] = (-np.asarray(first[n["id"]]["c2w"], float)[:3, 2]).round(6).tolist()
        n.setdefault("coverage", 0.0)
        n.setdefault("via_view", photo if n.get("parent") else None)
        n["level"] = n["depth"]  # contract v2: level is the depth (the skeleton writes level 0 under depth 1)
    level = {n["id"]: n["level"] for n in nodes}
    for v in views:
        v.setdefault("level", level[v["node"]])
        v.setdefault("covers", 0.0)
        v.setdefault("skip_reason", None)
        if not v["skipped"]:
            v.setdefault("image", f"views/{v['order']:03d}_{v['id']}.png")
        if "known" not in v:
            v["known"], v["known_na"] = 0.0, True
        v.setdefault("empty", 0.0)
        for a, b in (("sky", "sky_share"), ("near", "near_share"), ("depth_median", "depth_median_m")):
            if a in v:
                v.setdefault(b, v[a])
    t["nodes"], t["views"] = nodes, views
    t["n_generated"] = sum(not v["skipped"] for v in views)
    return t


def apply_requests(tree: dict, reqs: dict) -> None:
    """Every generated view's ``request`` = its request in the export (by frame id); a view no request makes (the
    source photo, #1) gets none. Refuses a generated view other than #1 missing from the export and an export target
    missing from the plan: the plan and the export must be the same run."""
    ids = set()
    missing = []
    for v in tree["views"]:
        if v["skipped"]:
            continue
        ids.add(v["id"])
        v["request"] = reqs.get(v["id"])
        if v["request"] is None and v["order"] != 1:
            missing.append(v["id"])
    extra = sorted(set(reqs) - ids)
    if missing or extra:
        raise ValueError(f"plan and export differ: views without a request {missing}, targets not in the plan {extra}")


def prepare(name: str) -> list[dict]:
    """The show copies of a scene's plans, in memory: [{label, short, tree, source, context}] (``context``: ids of the
    context-only views). Skeleton plans are lifted to v3 on the first plan's frame, the export's request numbers set."""
    sc = scenes()[name]
    reqs = export_requests(sc["requests"]) if sc.get("requests") else None
    out, base = [], None
    for p in sorted(sc["plans"], key=lambda p: p["short"] != sc.get("base", p["short"])):  # S22b: base plan first
        tree = json.loads(pathlib.Path(p["tree"]).read_text(encoding="utf-8"))
        if str(tree.get("kind", "")).startswith("t_bed skeleton"):
            tree = skeleton_to_v3(tree, base)
        base = base or tree
        if reqs is not None and p["short"] in reqs:  # S22b: the Z14 plan carries its own packed requests
            apply_requests(tree, reqs[p["short"]])
        if p.get("requests_dir"):  # SH-T2: the walk planner's requests.json
            apply_requests(tree, plan_requests(p["requests_dir"], tree))
        for v in tree["views"]:  # S22b: the Z14 kitchen2 plan has a yaw past 360 (N0-W324P0); show copy only
            y = v.get("yaw_deg")
            if isinstance(y, (int, float)) and abs(y) > 360:
                v["yaw_raw"], v["yaw_deg"] = y, (y + 180.0) % 360.0 - 180.0
        n_copy = copy_notes(tree)
        ctx = [v["id"] for v in tree["views"] if v.get("context_only") and not v["skipped"]]
        n = sum(not v["skipped"] for v in tree["views"])
        rq = sorted({v["request"] for v in tree["views"] if not v["skipped"] and v.get("request") is not None})
        label = p["label"].format(n=n, rel=p.get("rel", ""), ctx=f", {len(ctx)} {CONTEXT}" if ctx else "",
                                  req=tree_nav.request_legend(rq), plan=pathlib.Path(p["tree"]).parent.name,
                                  copy=f" · отброшено проверкой копий: {n_copy} (серые)" if n_copy else "")
        out.append(dict(label=label, short=p["short"], tree=tree, source=str(p["tree"]), context=ctx,
                        known_na=any(v.get("known_na") for v in tree["views"]), colour=p.get("colour"),
                        style=p.get("style")))
    order = [p["short"] for p in sc["plans"]]
    return sorted(out, key=lambda p: order.index(p["short"]))


def copy_notes(tree: dict) -> int:
    """S22b: a view dropped by the export copy check (``skip_reason`` "copy") gets ``copy_note``, its reason in
    Russian from ``viewer.export.copy_flags`` («копия фото 57 %», «тот же курс, что у N0-W0P0»); the builder puts it
    in the grey frustum's name and label. Returns how many."""
    flags = {c["view"]: c["flags"] for c in ((tree.get("viewer") or {}).get("export") or {}).get("copy_flags") or []}
    n = 0
    for v in tree["views"]:
        if v.get("skipped") and v.get("skip_reason") == "copy":
            notes = []
            for kind, frame, val in flags.get(v["id"], []):
                who = "фото" if frame == "photo" else str(frame)
                notes.append(f"копия {who} {round(100 * float(val))} %" if kind == "known1" else
                             f"тот же курс, что у {who}")
            v["copy_note"] = ", ".join(notes) or "копия"
            n += 1
    return n


def frustum_for(tree):
    """0.25 x the median distance from a station to its nearest other station (XY), 0.1-3 m: visible from above,
    no overlap; «Размер камер» scales it 0.05-2x in the window."""
    pos = np.array([nd["position"] for nd in tree["nodes"]], float)[:, :2]
    if len(pos) < 2:
        return 0.5
    dd = np.linalg.norm(pos[:, None] - pos[None], axis=2)
    np.fill_diagonal(dd, np.inf)
    return float(np.clip(0.25 * np.median(dd.min(1)), 0.1, 3.0))


def plan_frustum(tree, style=None):
    """SH-T2b: a walk plan (style «walk») strings its views along one path, stations ~0.5 m apart: the spacing rule
    gave 0.11 m frusta, invisible in the whole-path top view. There the depth is at least ``FRUSTUM_EXT_K`` x the XY
    extent (t2: 0.88 m); other plans keep ``frustum_for``."""
    d = frustum_for(tree)
    if style == "walk":
        pos = np.array([nd["position"] for nd in tree["nodes"]], float)[:, :2]
        d = max(d, float(np.clip(label_layout.FRUSTUM_EXT_K * np.ptp(pos, 0).max(), 0.1, 3.0)))
    return d


def points_npz(ply, Rt, out):
    from gigasplat.geometry.ply import read_ply

    if out.is_file():
        return
    s = read_ply(ply)
    pos = np.asarray(s.pos, np.float32)
    sel = np.sort(np.random.default_rng(0).choice(len(pos), min(NPZ_POINTS, len(pos)), replace=False))
    P = (pos[sel] @ Rt.T).astype(np.float32)
    C = np.full((len(sel), 3), 160, np.uint8)
    for a in ("sh0", "f_dc", "dc", "rgb", "colors", "color"):
        x = getattr(s, a, None)
        if x is not None:
            x = np.asarray(x, np.float32).reshape(len(pos), -1)[sel, :3]
            x = 0.5 + 0.2820948 * x if a in ("sh0", "f_dc", "dc") else (x / 255.0 if x.max() > 1.5 else x)
            C = (np.clip(x, 0, 1) * 255).astype(np.uint8)
            break
    np.savez_compressed(out, P=P, C=C)


def plain_cams(path):
    """web-import cameras.json (Atlas frames: rub, quaternion x y z w) -> [{R, p, fov_h, w, h}] in the raw frame."""
    frames = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["frames"]
    out = []
    for f in frames:
        e, k = f["camera"]["extrinsics"], f["camera"]["intrinsics"]
        assert e.get("coordinateSystem", "rub") == "rub", e.get("coordinateSystem")
        x, y, z, w = e["quaternion"]  # Atlas order x y z w (web-import convert.py); no scipy in the venv
        x, y, z, w = np.array([x, y, z, w]) / np.linalg.norm([x, y, z, w])
        R = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
             [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
             [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        out.append(dict(R=R, p=e["position"],
                        fov_h=float(np.degrees(2 * np.arctan(k["width"] / 2 / k["fx"]))), w=k["width"], h=k["height"]))
    return out


def sync_points(src, dst) -> bool:
    """T3-world: the scene's points.npz is a copy of its source (web-import work/web_t2/points.npz). Refresh it whenever
    the bytes differ: the old 'copy only when missing' kept the cloud of the first build, so after the frame-000 pose
    fix the window still drew the old cloud (frame 000's world turned 36 deg against his cameras). True = copied."""
    src, dst = pathlib.Path(src), pathlib.Path(dst)
    if dst.is_file() and filecmp.cmp(src, dst, shallow=False):
        return False
    shutil.copy2(src, dst)
    return True


def build(name):
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(gts.MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(gts.MIN_FREE_GB)
    sc = scenes()[name]
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    cache = OUT / sc.get("splats_from", name)  # SH3: kitchen2_v2 reuses kitchen2's decimated splats and points.npz
    if cache != out and (cache / "points.npz").is_file() and not (out / "points.npz").is_file():
        shutil.copy2(cache / "points.npz", out / "points.npz")
    plans, gates = [], {}
    for p in prepare(name):
        tree, label = p["tree"], p["label"]
        d = out / p["short"]
        d.mkdir(exist_ok=True)
        if sc.get("points"):  # SH-T2: depth points already in the plan's frame
            sync_points(sc["points"], out / "points.npz")
        else:
            Rt = gts.ply_frame(tree) @ gts.ply_to_tree_frame()
            points_npz(sc["ply"], Rt, out / "points.npz")
        tree["points"] = "../points.npz"
        tree["show_source"] = p["source"]
        tp = d / "tree.json"
        tp.write_text(json.dumps(tree), encoding="utf-8")
        gts.load_tree(tp, allow_missing_images=True)  # the builder's validator
        up, src = gts.resolve_up(tree, tp, None)
        R = gts.display_rotation(tree, False, up)
        try:  # the builder's gate on a splat sample (points.npz in the tree frame)
            rep = gts.up_gate(tree, tp, R, src)
            gates[label] = dict(builder_gate="ok", report=str(rep)[:300])
        except UpAxisError as e:
            # World Labs mexica is a closed sphere world: the raw-splat gate sees its dome. The planner checked the
            # same frame on its occupancy grid (tree["up_check"]); open only when that passed, and say both.
            uc = tree.get("up_check") or {}
            if not uc.get("ok"):
                raise
            gates[label] = dict(builder_gate="refused on raw splats", reason=str(e).split("): ")[-1][:400],
                                planner_up_check=uc)
        plans.append(dict(label=label, short=p["short"], tree=str(tp), frustum_m=plan_frustum(tree, p.get("style")),
                          context=p["context"], known_na=p["known_na"], colour=p.get("colour"), style=p.get("style")))
    ply = str(gts.scene_splats(sc["ply"], cache, MAX_SPLATS)) if sc.get("ply") else None
    args = dict(mode="build", blend=str(OUT / f"{name}.blend"), ply=ply, ply_frame=gts.ply_frame(tree).tolist(),
                plans=plans, cams=[dict(label=c["label"], frames=plain_cams(c["path"])) for c in sc.get("cams", [])],
                dome=bool(sc.get("dome")), visible=[])
    if sc.get("points"):  # SH-T2: no splat, the depth points as the builder's triangles
        args["points_npz"] = str(out / "points.npz")
        src_sha = hashlib.sha256(pathlib.Path(sc["points"]).read_bytes()).hexdigest()
    if sc.get("his"):  # SH-T2: his cameras in the plan's frame, one colour, numbers 000-010, path line; shown
        h = sc["his"]
        args["his"] = dict(label=h["label"], rgb=list(h["rgb"]), frames=his_frames(h["path"]))
        args["visible"].append(h["label"])
    if sc.get("photo"):
        a = json.loads(pathlib.Path(sc["plans"][0]["tree"]).read_text(encoding="utf-8"))["photo_pose"]
        lab = sc.get("photo_label", "Photo (source camera)")
        args["photo"] = dict(label=lab, c2w=a["c2w"], fov_h=a.get("hfov", 72.0))
        args["visible"].append(lab)
    r = run_script(HERE / "show_sh1_blend.py", args, out / "blender_logs", timeout_s=900, tag=f"show_{name}")
    r["up_gate"] = gates
    if sc.get("points"):  # T3-world: which source cloud the window draws
        r["points_source"] = dict(path=str(sc["points"]), sha256=src_sha)
    (out / "build.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    return r


def check(name):
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(gts.MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(gts.MIN_FREE_GB)
    b = json.loads((OUT / name / "build.json").read_text(encoding="utf-8"))
    a = b["active"]
    sc = scenes()[name]
    also = [lab for lab, info in b["plans"].items() if info.get("short") in sc.get("also", [])]
    args = dict(mode="check", blend=str(OUT / f"{name}.blend"), lo=a["lo"], hi=a["hi"], d=a["d"],
                png_prefix=str(OUT / name), dome=bool(sc.get("dome")), also=also)
    r = run_script(HERE / "show_sh1_blend.py", args, OUT / name / "blender_logs", timeout_s=900, tag=f"check_{name}")
    (OUT / name / "check.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    return r


if __name__ == "__main__":
    if "--plan" in sys.argv:  # SH-T2: rebuild t2 from another plan folder (the walk planner's plan_f)
        i = sys.argv.index("--plan")
        set_plan(sys.argv[i + 1])
        del sys.argv[i:i + 2]
    mode, name = sys.argv[1], sys.argv[2]
    if mode == "rebuild":
        build(name)
        res = check(name)
    else:
        res = build(name) if mode == "build" else check(name)
    print(json.dumps({k: v for k, v in res.items() if k not in ("log",)}, ensure_ascii=False, default=str)[:2500])
