"""S18 runs (docs/wip/growth-tree-s16.md, "Decisions S18", V5): plan on the viewer measure, R-table, stats.

  venv, PYTHONPATH = this worktree:
  python -X utf8 scripts/proto/s18_run.py mexica  --out work/s18/mexica_b65 [--set max_views=65 tiers_up=2 ...]
  python -X utf8 scripts/proto/s18_run.py splats1 --out work/tree_s18_b120 [--set max_views=120 ...]
  python -X utf8 scripts/proto/s18_run.py his     --out work/s18/his65      (his 65 web views under the same measure)

mexica: the calibration grid (lane s17-calib, read-only) and his frame 0 (the first view of the calibration's
tree.json) as the photo pose; R6 against his 46 views to 0.5 and 65 to R5. splats-1: the S16 grid and pose.json as
``growth_tree_s16.py plan`` does. Writes <out>/tree.json, <out>/req.json and prints one summary line (JSON)."""
import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

from gigasplat.plan import tree_plan as tp            # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402
from gigasplat.plan import viewer_cover as vc         # noqa: E402

CALIB = Path(r"C:\dev\gigasplat-wt\s17-calib\work\s17_calib")
MEXICA_GRID = CALIB / "grid" / "grid_4062001b4651.npz"
HIS_TREE = CALIB / "web65" / "tree.json"
HIS_REF = {"views_for_0.5": 46, "views_for_R5": 65}


def _val(s):
    try:
        return json.loads(s)
    except ValueError:
        return s


def stats(tree, rep):
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    per = Counter(v["node"] for v in gen)
    pitch = [float(v.get("pitch_deg", 0.0)) for v in gen]
    m = rep["measures"] if rep else {}
    vw = m.get("viewer") or {}
    return {"views": len(gen), "stations": len(per), "views_per_station": dict(sorted(Counter(per.values()).items())),
            "fov_mix": dict(sorted(Counter(int(round(float(v["fov_h_deg"]))) for v in gen).items())),
            "pitch_mix": dict(sorted(Counter(int(round(p)) for p in pitch).items())),
            "generations": len(tree.get("generations") or []),
            "coverage": vw.get("coverage"), "pair_share": vw.get("pair_share"), "tops_share": vw.get("tops_share"),
            "views_for_0.5": vw.get("views_for_0.5"), "views_for_0.6": vw.get("views_for_0.6"),
            "coverage_at_detail": vw.get("coverage_at_detail"), "vppd15_share_of_covered": vw.get("vppd15_share_of_covered"),
            "vppd24_share_of_covered": vw.get("vppd24_share_of_covered"),
            "vppd15_share_of_covered_floor30": vw.get("vppd15_share_of_covered_floor30"),
            "coverage_at_detail_floor30": vw.get("coverage_at_detail_floor30"), "gsd_floor_mm": vw.get("gsd_floor_mm"),
            "R13": next((r["value"] for r in rep["rows"] if r["R"] == "R13"), None) if rep else None,
            "R14": next((r["value"] for r in rep["rows"] if r["R"] == "R14"), None) if rep else None,
            "round_sizes": (tree.get("viewer") or {}).get("round_sizes"),
            "look_back": (tree.get("viewer") or {}).get("look_back"), "fov_deg": (tree.get("viewer") or {}).get("fov_deg"),
            "plan_s": (tree.get("summary") or {}).get("plan_s"), "check_s": rep.get("check_s") if rep else None,
            "stop": str(tree.get("stop_reason"))[:160], "prune": (tree.get("wave") or {}).get("prune"),
            "viewer_plan": {k: v for k, v in (tree.get("viewer") or {}).items() if k != "zone"},
            "rows": {r["R"]: r["pass"] for r in rep["rows"]} if rep else None}


TESTBED = Path("C:/dev/gigasplat-wt/test-bed/work/t_bed")    # S20: lane T's kitchen2 (read-only)


def kitchen2():
    """S20: test-bed's kitchen2 grid and photo camera (as its t_plans.photo_pose; raw PLY frame, z up)."""
    import math
    from gigasplat.api.convert import xyzw_to_matrix
    fr = json.loads((TESTBED / "photo" / "cameras.json").read_text(encoding="utf-8"))["frames"][0]
    e, k = fr["camera"]["extrinsics"], fr["camera"]["intrinsics"]
    c2w = np.eye(4)
    c2w[:3, :3] = xyzw_to_matrix(e["quaternion"])
    c2w[:3, 3] = e["position"]
    f = -c2w[:3, 2]
    pose = {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))),
            "hfov": math.degrees(2 * math.atan(k["width"] / 2 / k["fx"]))}
    return tp.load_grid(str(TESTBED / "grid_kitchen2_l1.npz")), pose


def mexica():
    """-> (grid, his tree.json, photo pose = his frame 0)."""
    grid = tp.load_grid(str(MEXICA_GRID))
    his = json.loads(HIS_TREE.read_text(encoding="utf-8"))
    his.pop("_field", None)
    v0 = min((v for v in his["views"] if v.get("order")), key=lambda v: v["order"])
    c2w = np.asarray(v0["c2w"], np.float64)
    f = -c2w[:3, 2]
    pose = {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))), "hfov": float(v0["fov_h_deg"])}
    # his scene is a bridge over a valley: no dominant ground plane, so the S16 up gate fails (lane s17-calib G1).
    # The frame is confirmed by calibration C1 (his Atlas cameras map into it level: 64 of 65 within 15 deg), so
    # the gate's problems are recorded and overridden for this grid only.
    gate = tp.check_up(grid)
    grid.meta["up_check"] = dict(gate, ok=True, problems=[], overridden=list(gate["problems"]),
                                 override="frame confirmed by calibration C1 (his cameras level in it)")
    return grid, his, pose


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", choices=("mexica", "splats1", "his", "kitchen2"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", nargs="*", default=[], help="settings key=value (JSON values)")
    ap.add_argument("--check-only", action="store_true", help="check <out>/tree.json without planning")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    S = {k: _val(v) for k, v in (x.split("=", 1) for x in a.set)}
    ref = None
    t0 = time.perf_counter()
    if a.scene in ("mexica", "his"):
        grid, his, pose = mexica()
        ref = HIS_REF
    elif a.scene == "kitchen2":
        grid, pose = kitchen2()
    else:
        import growth_tree_s16 as gs
        grid = gs.load_plan_grid(None)
        pj = json.loads((gs.OUT / "pose.json").read_text(encoding="utf-8"))
        pose, _ = gs.photo_pose_corrected(pj, grid.meta.get("frame_fix", np.eye(4).tolist()))
    t_load = time.perf_counter() - t0
    if a.scene == "his":
        tree = his
        tree.pop("_field", None)
    elif a.check_only:                                # S18d: the R check of a finished <out>/tree.json, no re-plan
        tree = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    else:
        tree = tp.plan(grid, S, pose)
        tree["photo_pose"] = {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v)
                              for k, v in pose.items()}
        (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    if ref is not None and a.scene != "his":         # S19 Y6: R6 against his 65 on the same measure (need x 1)
        hr = vc.tree_measure(grid, his)[0]
        k = np.flatnonzero(np.asarray(hr["curve"]) >= tr.VIEWER_R5)
        ref = {"views_for_0.5": hr["views_for_0.5"] or 65, "views_for_R5": int(k[0]) + 1 if len(k) else 65}
    rep = tr.check_requirements(tree, grid, ref=ref) if a.scene != "his" else None
    if rep is None:                                   # his set: the viewer rows only (no stations / generations of ours)
        vr = vc.tree_measure(grid, tree)[0]
        rep = {"rows": [], "measures": {"viewer": {k: v for k, v in vr.items() if k != "curve"}},
               "check_s": vr["seconds"]}
    (out / "req.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
    st = stats(tree, rep)
    x2 = vc.tree_measure(grid, tree, need_factor=vc.NEED_FACTOR_REF)[0]     # S19 Y6: x 2 for reference
    st["need_x2"] = {k: x2.get(k) for k in ("coverage", "pair_share", "views_for_0.5", "views_for_0.6",
                                            "coverage_at_detail", "vppd15_share_of_covered")}
    st["ref_R6"] = ref
    st.update(scene=a.scene, settings=S, load_s=round(t_load, 1), total_s=round(time.perf_counter() - t0, 1))
    (out / "summary.json").write_text(json.dumps(st, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in st.items() if k not in ("prune", "viewer_plan")}, default=float), flush=True)


if __name__ == "__main__":
    main()
