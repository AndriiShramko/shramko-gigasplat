"""Lane Show SH1: work/show/mexica.blend and work/show/kitchen2.blend for the maintainer's windows.

    python -X utf8 scripts/proto/show_sh1.py build|check mexica|kitchen2

build: copies of the plans' tree.json under work/show/<scene>/<plan>/ (the live panel writes beside its tree; the
planner folders stay read-only), points.npz from the PLY in the tree frame (for the up gate), the up gate of every
plan (``growth_tree_show.up_gate``, as the builder), the splats decimated to at most 1.5 M (``scene_splats``), then
``show_sh1_blend.py`` in background Blender under the memory guard. check: background Blender opens the .blend,
counts and renders work/show/<scene>_top.png and _oblique.png."""
from __future__ import annotations

import json
import os
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_show as gts  # noqa: E402
from gigasplat.plan.tree_plan import UpAxisError  # noqa: E402

OUT = ROOT / "work" / "show"
GP = pathlib.Path("C:/dev/gigasplat-wt/growth-planner/work")
TB = pathlib.Path("C:/dev/gigasplat-wt/test-bed/work/t_bed")
MAX_SPLATS = 1_500_000
NPZ_POINTS = 300_000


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
        "mexica_v2": dict(
            ply=r"C:\!AndriiShramko\work\!scans\!Worldlabs-worlds\v02\best\mexica-splats-1 (2).ply",
            plans=[dict(label="S20d plan, {n} views", short="S20d", tree=GP / "s20/s20d/mex/tree.json"),
                   dict(label="S19 plan, {n} views", short="S19", tree=GP / "s19/mexica_cache/tree.json")],
            cams=[dict(label="His 65", path=pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web/cameras.json"))],
            dome=True),
        "kitchen2": dict(
            ply=r"C:\Users\andri\Downloads\TUTOR\LCC_PLY_USDZ\PLY\point_cloud\iteration_100\point_cloud_1.ply",
            plans=[dict(label=f"Plan {k}, {{n}} views", short=k, tree=TB / f"plans/{k}/tree.json") for k in "ABC"],
            photo=True),
    }


def frustum_for(tree):
    """0.25 x the median distance from a station to its nearest other station (XY), 0.1-3 m: visible from above,
    no overlap; «Размер камер» scales it 0.05-2x in the window."""
    pos = np.array([nd["position"] for nd in tree["nodes"]], float)[:, :2]
    if len(pos) < 2:
        return 0.5
    dd = np.linalg.norm(pos[:, None] - pos[None], axis=2)
    np.fill_diagonal(dd, np.inf)
    return float(np.clip(0.25 * np.median(dd.min(1)), 0.1, 3.0))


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


def build(name):
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(gts.MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(gts.MIN_FREE_GB)
    sc = scenes()[name]
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    plans, gates = [], {}
    Rt = None
    for p in sc["plans"]:
        tree = json.loads(pathlib.Path(p["tree"]).read_text(encoding="utf-8"))
        n = sum(not v["skipped"] for v in tree["views"])
        label = p["label"].format(n=n, rel=p.get("rel", ""))
        d = out / p["short"]
        d.mkdir(exist_ok=True)
        Rt = gts.ply_frame(tree) @ gts.ply_to_tree_frame()
        points_npz(sc["ply"], Rt, out / "points.npz")
        tree["points"] = "../points.npz"
        tree["show_source"] = str(p["tree"])
        for v in tree["views"]:  # test-bed plans write unwrapped yaws of skipped views (kitchen2 A: 399, 363)
            if isinstance(v.get("yaw_deg"), (int, float)) and abs(v["yaw_deg"]) > 360:
                v["yaw_deg"] = round(float(np.remainder(v["yaw_deg"] + 180.0, 360.0) - 180.0), 3)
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
        plans.append(dict(label=label, short=p["short"], tree=str(tp), frustum_m=frustum_for(tree)))
    ply = str(gts.scene_splats(sc["ply"], out, MAX_SPLATS))
    args = dict(mode="build", blend=str(OUT / f"{name}.blend"), ply=ply, ply_frame=gts.ply_frame(tree).tolist(),
                plans=plans, cams=[dict(label=c["label"], frames=plain_cams(c["path"])) for c in sc.get("cams", [])],
                dome=bool(sc.get("dome")))
    if sc.get("photo"):
        a = json.loads(pathlib.Path(sc["plans"][0]["tree"]).read_text(encoding="utf-8"))["photo_pose"]
        args["photo"] = dict(label="Photo (source camera)", c2w=a["c2w"], fov_h=a.get("hfov", 72.0))
        args["visible"] = ["Photo (source camera)"]
    r = run_script(HERE / "show_sh1_blend.py", args, out / "blender_logs", timeout_s=900, tag=f"show_{name}")
    r["up_gate"] = gates
    (out / "build.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    return r


def check(name):
    from gigasplat.blender.run import run_script

    os.environ["GIGASPLAT_MEM_LIMIT_GB"] = str(gts.MEM_LIMIT_GB)
    os.environ["GIGASPLAT_MIN_FREE_GB"] = str(gts.MIN_FREE_GB)
    b = json.loads((OUT / name / "build.json").read_text(encoding="utf-8"))
    a = b["active"]
    args = dict(mode="check", blend=str(OUT / f"{name}.blend"), lo=a["lo"], hi=a["hi"], d=a["d"],
                png_prefix=str(OUT / name), dome=bool(scenes()[name].get("dome")))
    r = run_script(HERE / "show_sh1_blend.py", args, OUT / name / "blender_logs", timeout_s=900, tag=f"check_{name}")
    (OUT / name / "check.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    return r


if __name__ == "__main__":
    mode, name = sys.argv[1], sys.argv[2]
    res = build(name) if mode == "build" else check(name)
    print(json.dumps({k: v for k, v in res.items() if k not in ("log",)}, ensure_ascii=False, default=str)[:2500])
