"""T1c (docs/wip/test-bed.md, Stage T1 step 6): plans A, B and C on the test bed, their stats, and the T2 export.

  blender-panel venv, PYTHONPATH = this worktree, under memguard 3 GB:
  python -X utf8 scripts/proto/t_plans.py plan [A B C] [--budget 24] [--set key=value ...]
  python -X utf8 scripts/proto/t_plans.py export      (no World Labs call: writes work/t_bed/plans/t2_requests.json)
  python -X utf8 scripts/proto/t_plans.py remake --budget 18   (plan A B C + export + top views, one command)
  system python (pictures): python scripts/proto/s18_show.py work/t_bed/plans/<V> work/t_bed/grid_kitchen2_l1.npz

Variants (all from the source photo's camera, work/t_bed/photo/cameras.json, grid frame = raw PLY frame, z up):
- A: the S19 default (fov_deg 0 = the photo's 72 deg, one view per station, known 0.30-0.85, rounds of <= 12 outward);
- B: the same at 120 deg with ``trunk_widen`` (the first view replaces the photo in place);
- C: the maintainer's manual style: 144 deg, level (no tiers, pitch 0 only), one target per request
  (``round_views_max`` 1), so every request chains from all earlier frames.
"Budget" is the number of generated target views (the photo is not a target); max_views counts the photo when it
stays in the plan, so A and C get budget + 1. Writes work/t_bed/plans/<V>/tree.json, req.json, summary.json."""
import argparse
import inspect
import json
import math
import sys
import textwrap
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

from gigasplat.api.convert import matrix_to_xyzw, xyzw_to_matrix  # noqa: E402
from gigasplat.plan import tree_plan as tp            # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402
from gigasplat.plan import viewer_cover as vc         # noqa: E402

TB = ROOT / "work" / "t_bed"
GRID = TB / "grid_kitchen2_l1.npz"
PHOTO = TB / "photo" / "cameras.json"
OUT = TB / "plans"
ATLAS_W, ATLAS_H = 1280, 720
CREDITS_PER_VIEW = 40
VARIANTS = {
    "A": {},
    "B": {"fov_deg": 120.0, "trunk_widen": True},
    "C": {"fov_deg": 144.0, "tiers_up": 0, "tiers_down": 0, "round_views_max": 1, "round_anchors": 1},
}
LEVEL = {"C"}


def _val(s):
    try:
        return json.loads(s)
    except ValueError:
        return s


def level_only():
    """C is level. The planner has no setting for it, so patch it in memory for this process only (the planner is
    the lead's, S20): every layer offers pitch 0 only, the trunk steps drop their -45 layer, the look-back view is
    held level. Fails loudly when the planner's source no longer matches."""
    from gigasplat.plan import mould_plan as mp
    from gigasplat.plan import viewer_plan as vp
    mp.PITCH = {0: (0.0,), 1: (0.0,), -1: (0.0,)}
    for mod, cls, name, old, new in (
            (mp, mp.MouldPlanner, "grow_steps", "{round(float(pitch), 3), -45.0}", "{round(float(pitch), 3)}"),
            (vp, vp.ViewerMould, "look_back", "-45.0, 30.0)", "0.0, 0.0)")):
        src = textwrap.dedent(inspect.getsource(getattr(cls, name)))
        if src.count(old) != 1:
            raise SystemExit(f"level patch: {cls.__name__}.{name} changed, re-check t_plans.level_only")
        ns = dict(vars(mod))
        exec(compile(src.replace(old, new), f"<t_plans level {name}>", "exec"), ns)
        setattr(cls, name, ns[name])


def photo_pose():
    fr = json.loads(PHOTO.read_text(encoding="utf-8"))["frames"][0]
    e, k = fr["camera"]["extrinsics"], fr["camera"]["intrinsics"]
    assert e["coordinateSystem"] == "rub"
    c2w = np.eye(4)
    c2w[:3, :3] = xyzw_to_matrix(e["quaternion"])
    c2w[:3, 3] = e["position"]
    f = -c2w[:3, 2]
    hfov = math.degrees(2 * math.atan(k["width"] / 2 / k["fx"]))
    return {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))), "hfov": hfov}, fr


def gen_views(tree):
    return sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])


def is_photo(v, pose):
    return (v["dir"] == "F" and abs(float(v["fov_h_deg"]) - pose["hfov"]) < 1e-3
            and np.allclose(np.asarray(v["c2w"])[:3, 3], pose["position"], atol=1e-3))


def requests_of(tree, pose):
    """[(generation, [target views])] in plan order, from the planner's own ``generations[*].requests`` (S19 Y4: one
    request per generation, known against the earlier generations only); the photo is a source, never a target."""
    by_id = {v["id"]: v for v in gen_views(tree)}
    out = []
    for g in tree["generations"]:
        for ids in g["requests"]:
            T = [by_id[i] for i in ids if i in by_id and not is_photo(by_id[i], pose)]
            if T:
                out.append((int(g["gen"]), T))
    n = sum(len(T) for _, T in out)
    assert n == sum(not is_photo(v, pose) for v in by_id.values()), "a planned view is in no request"
    return out


def cmd_plan(a):
    import s18_run
    grid = tp.load_grid(str(GRID))
    pose, _ = photo_pose()
    for V in sorted(a.variants, key=lambda v: v in LEVEL):     # the level patch is process-wide: level ones last
        S = dict(VARIANTS[V])
        S.update({k: _val(v) for k, v in (x.split("=", 1) for x in a.set)})
        S.setdefault("max_views", a.budget + (0 if S.get("trunk_widen") else 1))
        if V in LEVEL:
            level_only()
        out = OUT / V
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        tree = tp.plan(grid, S, pose)
        tree["photo_pose"] = {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v)
                              for k, v in pose.items()}
        tree["t_bed_variant"] = {"variant": V, "settings": S, "level_patch": V in LEVEL}
        (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
        rep = tr.check_requirements(tree, grid, ref=None)
        (out / "req.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
        st = s18_run.stats(tree, rep)
        reqs = requests_of(tree, pose)
        st["targets"] = sum(len(t) for _, t in reqs)
        st["requests"] = len(reqs)
        st["views_per_request"] = [len(t) for _, t in reqs]
        st["photo_in_plan"] = any(is_photo(v, pose) for v in gen_views(tree))
        x2 = vc.tree_measure(grid, tree, need_factor=vc.NEED_FACTOR_REF)[0]
        st["need_x2"] = {k: x2.get(k) for k in ("coverage", "views_for_0.5", "vppd15_share_of_covered")}
        st.update(variant=V, settings=S, total_s=round(time.perf_counter() - t0, 1))
        (out / "summary.json").write_text(json.dumps(st, indent=1, default=float), encoding="utf-8")
        print(json.dumps({k: st.get(k) for k in ("variant", "views", "targets", "stations", "generations", "requests",
                                                  "views_per_request", "fov_mix", "pitch_mix", "coverage",
                                                  "vppd15_share_of_covered", "rows", "stop", "total_s")},
                         default=float), flush=True)


def atlas_cam(c2w, fov_h):
    fx = ATLAS_W / 2 / math.tan(math.radians(fov_h) / 2)
    c2w = np.asarray(c2w, np.float64)
    return {"extrinsics": {"coordinateSystem": "rub", "position": [round(float(x), 6) for x in c2w[:3, 3]],
                           "quaternion": [round(float(x), 8) for x in matrix_to_xyzw(c2w[:3, :3])]},
            "intrinsics": {"fx": round(fx, 4), "fy": round(fx, 4), "cx": ATLAS_W / 2, "cy": ATLAS_H / 2,
                           "width": ATLAS_W, "height": ATLAS_H}}


def cmd_export(a):
    """Per variant the exact requests T2 would send: sources = the photo (unless trunk_widen dropped it after the
    first request) plus every frame of the earlier requests (Y4: known against the earlier rounds); targets = the
    request's views at 1280 x 720. Nothing is sent."""
    pose, fr = photo_pose()
    doc = {"note": "T1c export for T2; no World Labs call was made. Frames: grid = raw PLY frame, z up, rub c2w.",
           "credits_per_view": CREDITS_PER_VIEW, "target_size": [ATLAS_W, ATLAS_H],
           "photo": {"image": "work/t_bed/photo/photo.png", "camera": fr["camera"], "hfov": pose["hfov"]},
           "variants": {}}
    rows = []
    for V in a.variants:
        tree = json.loads((OUT / V / "tree.json").read_text(encoding="utf-8"))
        widen = bool(tree["settings"].get("trunk_widen"))
        reqs, done, out = requests_of(tree, pose), [], []
        for n, (rq, T) in enumerate(reqs, 1):
            src = ([] if (widen and n > 1) else [{"frame": "photo", "image": "work/t_bed/photo/photo.png"}])
            src += [{"frame": d, "from_request": k} for k, d in done]
            out.append({"request": n, "plan_request": rq, "sources": src, "n_sources": len(src),
                        "targets": [{"frame": v["id"], "order": v["order"], "fov_h_deg": float(v["fov_h_deg"]),
                                     "pitch_deg": float(v.get("pitch_deg", 0.0)), "camera": atlas_cam(v["c2w"],
                                                                                                     v["fov_h_deg"])}
                                    for v in T],
                        "n_targets": len(T), "credits": CREDITS_PER_VIEW * len(T),
                        "needs_earlier_frames": any("from_request" in s for s in src)})
            done += [(n, v["id"]) for v in T]
        if any(len(r["sources"]) + r["n_targets"] > 128 for r in out):
            raise SystemExit(f"{V}: a request exceeds the Atlas limit of 128 context + targets")
        views = sum(r["n_targets"] for r in out)
        seq = any(r["needs_earlier_frames"] for r in out)
        doc["variants"][V] = {"fov_deg": tree["settings"].get("fov_deg"), "trunk_widen": widen,
                              "requests": out, "n_requests": len(out), "views": views,
                              "credits": CREDITS_PER_VIEW * views, "sequential": seq}
        rows.append((V, len(out), views, CREDITS_PER_VIEW * views, "yes" if seq else "no",
                     max(r["n_sources"] for r in out)))
    p = OUT / "t2_requests.json"
    p.write_text(json.dumps(doc, indent=1, default=float), encoding="utf-8")
    print("| variant | requests | views | credits | sequential | max sources |")
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")
    print(f"wrote {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("plan", "export", "remake"))
    ap.add_argument("--show-python", default="python", help="remake: the system Python with matplotlib")
    ap.add_argument("variants", nargs="*", default=["A", "B", "C"])
    ap.add_argument("--budget", type=int, default=24, help="generated target views per variant")
    ap.add_argument("--set", nargs="*", default=[], help="extra settings key=value (JSON values), all variants")
    a = ap.parse_args()
    a.variants = a.variants or ["A", "B", "C"]
    if a.cmd in ("plan", "remake"):
        cmd_plan(a)
    if a.cmd in ("export", "remake"):
        cmd_export(a)
    if a.cmd == "remake":                     # the top views need matplotlib: the system Python
        import os
        import subprocess
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        for V in a.variants:
            r = subprocess.run([a.show_python, "-X", "utf8", str(ROOT / "scripts" / "proto" / "s18_show.py"),
                                str(OUT / V), str(GRID)], env=env, capture_output=True, text=True)
            print(f"{V} show: " + ((r.stdout.strip().splitlines() or [""])[-1] if r.returncode == 0
                                   else f"FAILED {r.returncode}: {r.stderr.strip()[-300:]}"), flush=True)


if __name__ == "__main__":
    main()
