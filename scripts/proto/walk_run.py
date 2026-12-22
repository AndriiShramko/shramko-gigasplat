"""Lane walk-plan (docs/wip/walk-plan.md): his mexica walk in the planner frame, walk plans, rows and maps.

  venv, under memguard, from the worktree root:
  python -X utf8 -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- <venv python> -X utf8 scripts/proto/walk_run.py frame
  ... walk_run.py plan foot|drone [--cap 33] [--set key=value ...]      -> work/walk/<variant>/tree.json, req.json, summary.json
  ... walk_run.py pics work/walk/foot work/walk/drone                   -> <dir>/show/walk_map.png (PIL, Russian labels)

Inputs (read-only): his cameras (web-import), the mexica planning grid and his web65 tree (s17-calib, via s18_run),
the coloured splat points in the tree frame (growth-tree-360-blend work/show/mexica/points.npz) for the map."""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

import s18_run as s18                                  # noqa: E402
from gigasplat.plan import photogrammetry as pg       # noqa: E402
from gigasplat.plan import tree_plan as tp            # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402
from gigasplat.plan import viewer_cover as vc         # noqa: E402
from gigasplat.plan import walk_plan as wp            # noqa: E402

WEB = Path("C:/dev/gigasplat-wt/web-import/work/web/cameras.json")
S22B = Path("C:/dev/gigasplat-wt/growth-planner/work/s22b/mexica_z14/tree.json")
POINTS = Path("C:/dev/gigasplat-wt/growth-tree-360-blend/work/show/mexica/points.npz")
OUT = ROOT / "work" / "walk"


def q3(a):
    a = np.asarray(a, np.float64)
    a = a[np.isfinite(a)]
    return [round(float(x), 2) for x in np.percentile(a, [10, 50, 90])] if len(a) else None


def place(grid, P, R, F):
    """Above ground, free space, looking at content: the numbers for cameras in the planner frame."""
    wk, gb = grid.walk_at(P), grid.ground_below(P)
    occ = np.asarray(grid.occupied(P), bool)
    clr = np.asarray(grid.clearance(P), np.float64)
    hit = (pg.cast_views(grid, list(P), list(R), list(F), 300.0)[0] >= 0).mean(1)
    fw = np.array([-r[:, 2] for r in R])
    return {"n": int(len(P)), "z_range": [round(float(P[:, 2].min()), 2), round(float(P[:, 2].max()), 2)],
            "over_walk_map_m_p10_50_90": q3(P[:, 2] - wk), "no_walk_map": int((~np.isfinite(wk)).sum()),
            "over_surface_below_m_p10_50_90": q3(P[:, 2] - gb), "no_surface_below": int((~np.isfinite(gb)).sum()),
            "within_1_5m_of_eye_height": int(np.sum(np.abs(P[:, 2] - gb - 1.6) < 1.5)),
            "inside_occupied_voxel": int(occ.sum()), "clearance_m_p10_50_90": q3(clr),
            "ray_hit_share_p10_50_90": q3(hit), "ray_hit_share_min": round(float(hit.min()), 3),
            "pitch_deg_p10_50_90": q3(np.degrees(np.arcsin(np.clip(fw[:, 2], -1, 1))))}


def frame():
    grid, his, pose = s18.mexica()
    fr = wp.load_atlas_walk(WEB, grid.meta.get("frame_fix", his["frame_fix"]))
    P = np.array([f["position"] for f in fr])
    R = [f["c2w"][:3, :3] for f in fr]
    F = [f["fov"] for f in fr]
    vs = sorted((v for v in his["views"] if v.get("order")), key=lambda v: v["order"])
    Q = np.array([np.asarray(v["c2w"])[:3, 3] for v in vs])
    c0 = np.asarray(pose["c2w"], np.float64)
    rep = {"frame_fix_grid_vs_his_tree": float(np.abs(np.asarray(grid.meta.get("frame_fix")) -
                                                      np.asarray(his["frame_fix"])).max()),
           "photo": {"dist_m": round(float(np.linalg.norm(P[0] - c0[:3, 3])), 5),
                     "fwd_angle_deg": round(math.degrees(math.acos(np.clip(-R[0][:, 2] @ -c0[:3, 2], -1, 1))), 4),
                     "hfov_his": round(F[0], 3), "hfov_plan": round(float(pose["hfov"]), 3)},
           "vs_calibration_tree_max_m": round(float(np.abs(P - Q).max()), 6),
           "lines": [len(x) for x in wp.walk_lines(P)],
           "his_65": place(grid, P, R, F)}
    if S22B.exists():                                  # control: the S22b default plan's stations, same tests
        t = json.loads(S22B.read_text(encoding="utf-8"))
        kept = [v for v in t["views"] if v.get("order")]
        C = [np.asarray(v["c2w"], np.float64) for v in kept]
        rep["s22b_default_views"] = place(grid, np.array([c[:3, 3] for c in C]), [c[:3, :3] for c in C],
                                          [float(v["fov_h_deg"]) for v in kept])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "frame.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False))


def plan(variant, cap, extra, out=None):
    t0 = time.perf_counter()
    grid, his, pose = s18.mexica()
    fr = wp.load_atlas_walk(WEB, grid.meta.get("frame_fix", his["frame_fix"]))
    S = {"max_views": cap, **wp.walk_settings(fr, variant=variant), **extra}
    out = Path(out) if out else OUT / (variant + ("_" + "_".join(f"{k}{v}" for k, v in extra.items()) if extra else ""))
    out.mkdir(parents=True, exist_ok=True)
    tree = tp.plan(grid, S, pose)
    tree["photo_pose"] = {k: (np.asarray(v).round(6).tolist() if isinstance(v, np.ndarray) else v)
                          for k, v in pose.items()}
    (out / "tree.json").write_text(json.dumps(tree, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    hr = vc.tree_measure(grid, his)[0]
    k = np.flatnonzero(np.asarray(hr["curve"]) >= tr.VIEWER_R5)
    ref = {"views_for_0.5": hr["views_for_0.5"] or 65, "views_for_R5": int(k[0]) + 1 if len(k) else 65}
    rep = tr.check_requirements(tree, grid, ref=ref)
    (out / "req.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
    st = s18.stats(tree, rep)
    st.update(scene="mexica", variant=variant, settings={k: v for k, v in S.items() if k not in ("walks", "walk_frames")},
              walk=tree["viewer"].get("walk"), his65_coverage=hr.get("coverage"), his65_pair_share=hr.get("pair_share"),
              total_s=round(time.perf_counter() - t0, 1))
    (out / "summary.json").write_text(json.dumps(st, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: st.get(k) for k in ("variant", "views", "stations", "coverage", "pair_share", "rows",
                                             "walk", "his65_coverage", "total_s")}, default=float)[:3000], flush=True)


# ---------------------------------------------------------------- the map (PIL, as web-import sheets.py 03)
TIER_COL = {0: (30, 90, 220), 1: (20, 150, 60), 2: (150, 60, 190), 3: (210, 40, 40)}
TIER_TXT = {0: "на уровне глаз", 1: "+3 м", 2: "+12 м", 3: "+48 м"}


def pics(dirs):
    from PIL import Image, ImageDraw, ImageFont

    def font(px, bold=False):
        try:
            return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", px)
        except OSError:
            return ImageFont.load_default()

    z = np.load(POINTS)
    BP, BC = z["P"].astype(np.float64), z["C"].astype(np.float32) / 255.0
    his = np.array([f["position"] for f in wp.load_atlas_walk(WEB, json.loads(Path(dirs[0], "tree.json").read_text(
        encoding="utf-8"))["frame_fix"])])
    lines = wp.walk_lines(his)
    for d in map(Path, dirs):
        t = json.loads((d / "tree.json").read_text(encoding="utf-8"))
        nodes = {n["id"]: n for n in t["nodes"]}
        kept = sorted((v for v in t["views"] if v.get("order")), key=lambda v: v["order"])
        cams = [(np.asarray(v["c2w"])[:3, 3], -np.asarray(v["c2w"])[:3, 2], v) for v in kept]
        allp = np.concatenate([his, np.array([c[0] for c in cams])])
        lo, hi = allp.min(0) - 12, allp.max(0) + 12
        MW, L = 1900, 0.03 * 1900
        walk = t["viewer"].get("walk") or {}

        def panel(ah, av, title):
            s = (MW - 80) / (hi[ah] - lo[ah])
            mh = int((hi[av] - lo[av]) * s) + 80
            img = np.full((mh, MW, 3), 250, np.float32)
            acc, cnt = np.zeros((mh, MW, 3), np.float32), np.zeros((mh, MW), np.float32)
            sel = np.all((BP >= lo) & (BP <= hi), 1)
            if av == 2:
                sel &= (BP[:, 1] >= allp[:, 1].min() - 8) & (BP[:, 1] <= allp[:, 1].max() + 8)
            qq = BP[sel]
            px = (40 + (qq[:, ah] - lo[ah]) * s).astype(int)
            py = (mh - 40 - (qq[:, av] - lo[av]) * s).astype(int)
            ok = (px >= 0) & (px < MW) & (py >= 0) & (py < mh)
            np.add.at(acc, (py[ok], px[ok]), BC[sel][ok])
            np.add.at(cnt, (py[ok], px[ok]), 1)
            m = cnt > 0
            a = np.clip(cnt / 4, 0, 1)[..., None] * 0.45
            img[m] = (img * (1 - a) + (acc / np.maximum(cnt, 1)[..., None]) * 255 * a)[m]
            im = Image.fromarray(img.astype(np.uint8))
            dr = ImageDraw.Draw(im)

            def px_(p):
                return 40 + (p[ah] - lo[ah]) * s, mh - 40 - (p[av] - lo[av]) * s

            for ln in lines:                          # W3: his lines as the plan uses them (branch -> own polyline)
                dr.line([px_(his[i]) for i in ln], fill=(240, 140, 20), width=3)
            for p in his:
                x, y = px_(p)
                dr.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(240, 140, 20))
            for p, f, v in cams:
                x, y = px_(p)
                ring, photo = bool(v.get("ring_goal")), v["order"] == 1
                col = (0, 0, 0) if ring or photo else TIER_COL.get(int(v.get("tier") or 0), (90, 90, 90))
                dh, dv = f[ah], -f[av]
                nr = math.hypot(dh, dv)
                if nr > 1e-6:
                    ex, ey = x + L * dh / nr, y + L * dv / nr
                    dr.line([(x, y), (ex, ey)], fill=col, width=2)
                    an = math.atan2(ey - y, ex - x)
                    dr.polygon([(ex, ey), (ex - 9 * math.cos(an - 0.45), ey - 9 * math.sin(an - 0.45)),
                                (ex - 9 * math.cos(an + 0.45), ey - 9 * math.sin(an + 0.45))], fill=col)
                r = 9 if photo else 5
                dr.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(20, 20, 20))
                dr.text((x + 7, y - 18), "фото" if photo else str(v["order"]), font=font(15, True), fill=col)
            dr.text((40, 8), title, font=font(28, True), fill=(40, 40, 40))
            return im

        top = panel(0, 1, "вид сверху")
        side = panel(0, 2, "вид сбоку (смотрим вдоль оси y; мир только в полосе камер)")
        head = 190
        mp_ = Image.new("RGB", (MW, head + top.height + side.height), (250, 250, 250))
        dr = ImageDraw.Draw(mp_)
        var = "пешком" if walk.get("variant") == "foot" else "дрон"
        sm = json.loads((d / "summary.json").read_text(encoding="utf-8")) if (d / "summary.json").exists() else {}
        y7 = {}
        if (d / "y7pics.log").exists():               # W3: the measured numbers of the table, not coverage_plan
            ln7 = [s for s in (d / "y7pics.log").read_text(encoding="utf-8").splitlines() if s.startswith("{")]
            y7 = json.loads(ln7[-1]) if ln7 else {}
        nreq = len(t.get("requests") or [])
        dr.text((40, 10), f"План по прогулке ({var}): {len(kept) - 1} видов + фото, охват x1 {sm.get('coverage', '?')}, "
                          f"пусто {y7.get('zone_share_farther_than_b', '?')}, запросов {nreq}, "
                          f"R9 {sm.get('pair_share', '?')}", font=font(36, True), fill=(20, 20, 20))
        x = 40
        tiers = sorted({int(v.get("tier") or 0) for _, _, v in cams})
        items = [(f"оранжевые линии = его 65 камер, {len(lines)} линий", (240, 140, 20))] + \
                [(f"● {TIER_TXT.get(k, k)}", TIER_COL.get(k)) for k in tiers] + [("● чёрный = фото и кольцо", (0, 0, 0))]
        for lbl, col in items:
            dr.text((x, 72), lbl, font=font(28, True), fill=col)
            x += dr.textlength(lbl, font=font(28, True)) + 40
        dr.text((40, 130), "стрелка = куда смотрит камера (длина одна для всех); номер = порядок вида; "
                           "фон = сплаты", font=font(24), fill=(70, 70, 70))
        mp_.paste(top, (0, head))
        mp_.paste(side, (0, head + top.height))
        (d / "show").mkdir(exist_ok=True)
        mp_.save(d / "show" / "walk_map.png")
        print("wrote", d / "show" / "walk_map.png", mp_.size)


def main():
    cmd = sys.argv[1]
    if cmd == "frame":
        frame()
    elif cmd == "plan":
        args = sys.argv[3:]
        cap = int(args[args.index("--cap") + 1]) if "--cap" in args else 33
        out = args[args.index("--out") + 1] if "--out" in args else None
        sets = args[args.index("--set") + 1:] if "--set" in args else []
        plan(sys.argv[2], cap, {k: s18._val(v) for k, v in (x.split("=", 1) for x in sets)}, out)
    elif cmd == "pics":
        pics(sys.argv[2:])
    elif cmd == "sweep":
        sweep_table(Path(sys.argv[2]))


# ---------------------------------------------------------------- N1c W4: the cap sweep table
def _row(d):
    s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    t = json.loads((d / "tree.json").read_text(encoding="utf-8"))
    y = d / "y7pics.json"
    y = json.loads(y.read_text(encoding="utf-8")) if y.exists() and y.stat().st_size else {}
    ex = t["viewer"].get("export") or {}
    pr = ex.get("per_request") or []
    co = ex.get("copy") or {}
    return {"coverage": s["coverage"], "empty": y.get("zone_share_farther_than_b"), "views": s["views"],
            "targets": s["views"] - 1, "requests": ex.get("requests"), "cross": ex.get("cross_pair_share"),
            "sky": (s.get("R13") or {}).get("sky_max"), "copy": ex.get("copy_flagged"), "dropped": co.get("dropped"),
            "pair": s["pair_share"], "R9": (s.get("rows") or {}).get("R9"), "fusion": (ex.get("fusion") or {}).get("frames"),
            "spread": [r["spread_m"] for r in pr], "shared": [r["shared_share"] for r in pr[1:]],
            "bordered": [f"{r['views_bordered']}/{r['targets']}" for r in pr[1:]], "cut": ex.get("cut"),
            "plan_s": s.get("plan_s")}


def sweep_table(root):
    """work/walk/sweep/<variant>_c<cap>[_plain] -> one markdown row per run and the elbow pick per variant."""
    from gigasplat.plan import cap_sweep as cs

    rows = {d.name: _row(d) for d in sorted(root.iterdir()) if (d / "summary.json").exists()}
    f = lambda x, n=4: "-" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))
    lines = ["| run | coverage x1 | empty share | views (targets) | requests | cross-request pairs | sky max | "
             "copy flags (dropped) | R9 pair share | fusion frames | spread m per request | shared share (req 2..) | "
             "views bordered (req 2..) |", "|" + "---|" * 13]
    for k, r in rows.items():
        lines.append(f"| {k} | {f(r['coverage'])} | {f(r['empty'], 3)} | {r['views']} ({r['targets']}) | {r['requests']} | "
                     f"{f(r['cross'])} | {f(r['sky'])} | {r['copy']} ({r['dropped']}) | {f(r['pair'])} "
                     f"{'pass' if r['R9'] else 'fail'} | {r['fusion']} | {r['spread']} | {r['shared']} | {r['bordered']} |")
    picks = {}
    for v in sorted({k.split("_c")[0] for k in rows}):
        cov = {int(k.split("_c")[1]): r["coverage"] for k, r in rows.items() if k.startswith(v + "_c") and
               not k.endswith("_plain")}
        if cov:
            picks[v] = cs.elbow_cap(cov)
            lines.append(f"\nelbow {v}: cap {picks[v][0]} ({picks[v][1]})")
    txt = "\n".join(lines)
    (root / "table.md").write_text(txt + "\n", encoding="utf-8")
    (root / "rows.json").write_text(json.dumps({"rows": rows, "picks": picks}, indent=1), encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
