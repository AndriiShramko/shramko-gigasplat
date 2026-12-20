"""PROTOTYPE display data for the D26 review in Blender (docs/design/view-planning-v2.md). Not the planner.

scene: camera poses of one synthetic scene: the current plan as `gigasplat plan` wrote it (--old-work) and the v2
       prototype, re-selected with exactly the code and settings of vp2_proto.py (the r3 run), because the r3 JSON
       holds statistics only. Per v2 camera: family (1 lattice, 2 orbit, 3 viewer station, 4 drone grid) and, for
       the lattice, its tilt from the normal (0, 25, 45 deg). Checks the per-level counts against --r3.
l0:    the v2 L0 round-1 rig of §2.8 on the E1 corridor depth model (live-e1 work/e1: rig.json, relief.npz), with the
       known fraction k of every target (and of the old kept targets) against the input depth.

  python -X utf8 scripts/proto/vp2_show_data.py scene examples/egypt-canal/hero-boat.yaml \
      --old-work work/vp2/oldplan/egypt-canal/hero-boat --r3 work/vp2/r3/hero-boat.json --out work/show/data/hero-boat.npz
  python -X utf8 scripts/proto/vp2_show_data.py l0 --e1 ../live-e1/work/e1 --out work/show/data/l0_rigs.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vp2_proto as P  # noqa: E402  (puts the repository on sys.path)

from gigasplat import units  # noqa: E402
from gigasplat.plan import pipeline  # noqa: E402
from gigasplat.plan.estimate import plan_with_caps  # noqa: E402
from gigasplat.plan.gsd import distance_for_gsd  # noqa: E402
from gigasplat.plan.visibility import visibility_occupancy, visible_pairs  # noqa: E402
from gigasplat.scene import load_l0_splats, load_scene  # noqa: E402

WALL_TOP = 45.0  # e1_corridor.py WALL_TOP (not in rig.json)


def v2_level(prep, lr, vdir_all, occ):
    """The v2 selection of vp2_proto.main for one level -> dict of arrays."""
    rec = {}
    lat0, rej0 = P.lattice, P.reject_mask

    def lat(normal):
        rec["n1"] = len(normal)
        return lat0(normal)

    def rej(centres, params, occ_near):
        bad = rej0(centres, params, occ_near)
        rec["ok"] = ~bad
        return bad

    P.lattice, P.reject_mask = lat, rej
    try:
        params, proxy = prep.params, prep.proxy
        lp = lr.cover
        idx, g_l = lp.samples, lp.g_l_m
        pos, nrm = proxy.pos[idx], proxy.normal[idx]
        vdir = vdir_all[idx] if vdir_all is not None else None
        hv = np.isfinite(vdir[:, 0]) if vdir is not None else None
        c2w, fam = P.v2_candidates(prep, idx, g_l, lr.level)
    finally:
        P.lattice, P.reject_mask = lat0, rej0
    orig = np.nonzero(rec["ok"])[0]
    n1 = 13 * rec.get("n1", 0)
    k13 = np.where(orig < n1, orig % 13, -1)
    tilt = np.where(k13 == 0, 0, np.where((k13 >= 1) & (k13 <= 6), 25, np.where(k13 >= 7, 45, -1)))
    centres = c2w[:, :3, 3]
    dmax = float(distance_for_gsd(P.COUNT_FACTOR * g_l.max(), params.hfov_deg, params.width, params.factor))
    ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, occ, pos, nrm, max_dist=dmax)
    pci, psi, pu, pq = P.pair_table(centres, ci, si, pos, nrm, g_l, params)
    pa = P.viewer_align(pu, vdir[psi]) if vdir is not None else None
    gr = P.PairGreedy(pci, psi, pu, pq, len(c2w), len(idx), pa, hv)
    chosen, _, gains = gr.run(len(c2w))
    thr = P.STOP_REL * gains[0] if len(gains) else 0.0
    low = np.nonzero(gains < thr)[0]
    rows = np.sort(chosen[:int(low[0]) if len(low) else len(chosen)])
    d_med = float(np.median(distance_for_gsd(g_l, params.hfov_deg, params.width, params.factor)))
    return {"c2w": c2w[rows], "fam": fam[rows], "tilt": tilt[rows], "orbit_cand": centres[fam == 2],
            "d_med": d_med, "n_cand": len(c2w)}


def scene_main(a):
    spec = load_scene(a.scene)
    splats = load_l0_splats(spec)
    prep = pipeline.prepare(spec, splats)
    levels, _, _ = plan_with_caps(prep, spec.strategy)
    proxy, params = prep.proxy, prep.params
    occ = visibility_occupancy(proxy)
    vdir_all = P.viewer_dirs(prep, proxy.pos, proxy.normal, occ)
    r3 = json.loads(Path(a.r3).read_text(encoding="utf-8")) if a.r3 else None
    out = {"hfov_deg": np.float64(params.hfov_deg), "aspect": np.float64(params.height / params.width),
           "factor": np.float64(params.factor), "levels": np.array([lr.level for lr in levels])}
    report = []
    for lr in levels:
        lv = lr.level
        v = v2_level(prep, lr, vdir_all, occ)
        old = np.stack([c.c2w for c in lr.cover.cameras])
        if a.old_work:
            from gigasplat.workdir import level_cameras
            old_cli = np.stack([c.c2w for c in level_cameras(a.old_work, lv)])
            same = old_cli.shape == old.shape and np.allclose(old_cli, old, atol=1e-6)
            old = old_cli
        else:
            same = None
        want = next((L["v2"]["cameras"] for L in (r3 or {}).get("levels", []) if L["level"] == lv), None)
        fam_n = {int(k): int(np.sum(v["fam"] == k)) for k in (1, 2, 3, 4)}
        tilt_n = {int(t): int(np.sum((v["fam"] == 1) & (v["tilt"] == t))) for t in (0, 25, 45)}
        report.append(f"L{lv}: old {len(old)} (cli==in-script: {same}), v2 {len(v['c2w'])} (r3 {want}), "
                      f"families {fam_n}, lattice tilts {tilt_n}, candidates {v['n_cand']}, d_med {v['d_med']:.2f}")
        for k, x in (("old", old), ("v2_c2w", v["c2w"]), ("v2_fam", v["fam"]), ("v2_tilt", v["tilt"]),
                     ("orbit_cand", v["orbit_cand"]), ("d_med", np.float64(v["d_med"]))):
            out[f"L{lv}_{k}"] = x
    f = params.factor
    for p in spec.detail.primitives:
        if p.kind == "point":
            out[f"prim_point_{p.name}"] = np.asarray(p.at_m, float) / f
        elif p.kind == "path":
            out[f"prim_path_{p.name}"] = np.asarray(p.points_m, float) / f
        elif p.kind == "volume":
            out[f"prim_volume_{p.name}"] = np.stack([np.asarray(p.box_min_m, float), np.asarray(p.box_max_m, float)]) / f
    out["eye_height_world"] = np.float64(units.m_to_world(spec.viewer.eye_height_m, f))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(a.out, **out)
    print("\n".join(report))
    print("wrote", a.out)


# ------------------------------------------------------------------------------------------------ L0 rig (§2.8)

def corridor_hit(o, d, rel):
    """Distance along unit rays d from origin o to the E1 corridor relief (NaN = sky); e1_corridor.corridor_t with
    any origin."""
    best = np.full(len(d), np.inf)
    dx, dy, dz = d[:, 0], d[:, 1], d[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        def take(t, ok):
            ok = ok & (t > 1e-6) & np.isfinite(t)
            np.minimum(best, np.where(ok, t, np.inf), out=best)

        for y0, lo, hi in ((rel["water_y"], 0.0, rel["canal_half"]), (rel["platform_y"], rel["canal_half"],
                                                                         rel["wall_x"])):
            t = (y0 - o[1]) / dy
            ax = np.abs(o[0] + t * dx)
            take(t, (ax >= lo) & (ax <= hi))
        for x0, ylo, yhi in ((rel["canal_half"], rel["water_y"], rel["platform_y"]),
                             (rel["wall_x"], rel["platform_y"], WALL_TOP)):
            for s in (1.0, -1.0):
                t = (s * x0 - o[0]) / dx
                y = o[1] + t * dy
                take(t, (y >= ylo) & (y <= yhi))
        t = (rel["back_z"] - o[2]) / dz
        take(t, (np.abs(o[0] + t * dx) <= rel["wall_x"]) & (o[1] + t * dy <= rel["back_top"]))
    return np.where(np.isfinite(best), best, np.nan)


def inside_solid(c, rel):
    x, y, z = abs(c[0]), c[1], c[2]
    return bool(y < rel["water_y"] + 0.1 or (x > rel["canal_half"] and y < rel["platform_y"]) or x > rel["wall_x"]
                or (z < rel["back_z"] and y < rel["back_top"]))


def look_at(c, target):
    z = -(np.asarray(target, float) - c)
    z /= np.linalg.norm(z)
    x = np.cross([0.0, 1.0, 0.0], z)
    x /= np.linalg.norm(x)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, np.cross(z, x), z, c
    return m


def yawed(c2w, c, yaw_deg):
    a = math.radians(yaw_deg)
    ry = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    m = np.eye(4)
    m[:3, :3] = ry @ np.asarray(c2w)[:3, :3]
    m[:3, 3] = c
    return m


def known_fraction(c2w, inp, depth, hfov, rel, n=(128, 72)):
    """Share of the target's relief pixels that the input camera sees (its depth agrees within 2 % + 0.1 m), and the
    share of the target's frame with no relief (sky)."""
    w, h = n
    t = math.tan(math.radians(hfov) / 2)
    jj, ii = np.mgrid[0:h, 0:w]
    ray = np.stack([((ii + 0.5) / w * 2 - 1) * t, -((jj + 0.5) / h * 2 - 1) * t * h / w, -np.ones((h, w))], -1)
    ray = ray.reshape(-1, 3) @ np.asarray(c2w)[:3, :3].T
    ray /= np.linalg.norm(ray, axis=1, keepdims=True)
    o = np.asarray(c2w)[:3, 3]
    tt = corridor_hit(o, ray, rel)
    hit = np.isfinite(tt)
    p = o + ray[hit] * tt[hit, None]
    R, c0 = np.asarray(inp)[:3, :3], np.asarray(inp)[:3, 3]
    q = (p - c0) @ R
    z = -q[:, 2]
    dh, dw = depth.shape
    f = dw / (2 * t)
    u = np.floor(q[:, 0] / np.maximum(z, 1e-9) * f + dw / 2).astype(int)
    v = np.floor(-q[:, 1] / np.maximum(z, 1e-9) * f + dh / 2).astype(int)
    inn = (z > 0) & (u >= 0) & (u < dw) & (v >= 0) & (v < dh)
    zd = np.full(len(z), np.nan)
    zd[inn] = depth[v[inn], u[inn]]
    known = inn & np.isfinite(zd) & (np.abs(z - zd) <= 0.02 * z + 0.1)
    return (float(known.mean()) if hit.any() else 0.0), float(1 - hit.mean())


def l0_main(a):
    e1 = Path(a.e1)
    rig = json.loads((e1 / "rig.json").read_text(encoding="utf-8"))
    rz = np.load(e1 / "relief.npz")
    depth, hfov = rz["depth"].astype(float), float(rz["hfov_deg"])
    rel = rig["relief"]
    inp = np.asarray(rig["input"]["c2w"], float)
    c0, R = inp[:3, 3], inp[:3, :3]
    h, w = depth.shape
    f = w / (2 * math.tan(math.radians(hfov) / 2))
    jj, ii = np.mgrid[0:h, 0:w]
    ok = np.isfinite(depth)
    ray = np.stack([(ii + 0.5 - w / 2) / f, -(jj + 0.5 - h / 2) / f, -np.ones((h, w))], -1)
    world = (ray * np.where(ok, depth, 0)[..., None]).reshape(-1, 3) @ np.asarray(rz["c2w"])[:3, :3].T + c0
    Pc = world[ok.ravel()].mean(0)
    D = float(rig["depth_median_m"])
    r = float(np.linalg.norm(Pc - c0))
    right = R[:, 0]
    fwd = -R[:, 2]
    flat = np.array([fwd[0], 0.0, fwd[2]])
    flat /= np.linalg.norm(flat)
    Y = np.array([0.0, 1.0, 0.0])

    def orbit(deg):
        a_ = math.radians(deg)
        v = c0 - Pc
        rv = np.array([v[0] * math.cos(a_) + v[2] * math.sin(a_), v[1], -v[0] * math.sin(a_) + v[2] * math.cos(a_)])
        return Pc + rv

    sL, sR = c0 - D / 6 * right, c0 + D / 6 * right
    half = hfov / 2
    spec = [("strafe left D/6", sL, look_at(sL, Pc)), ("strafe right D/6", sR, look_at(sR, Pc)),
            ("orbit -15 deg", orbit(-15), look_at(orbit(-15), Pc)), ("orbit +15 deg", orbit(15), look_at(orbit(15), Pc)),
            ("dolly D/6", c0 + D / 6 * flat, None), ("dolly D/3", c0 + D / 3 * flat, None),
            ("rise D/6", c0 + D / 6 * Y, look_at(c0 + D / 6 * Y, Pc)),
            ("strafe left, yaw half hfov out", sL, yawed(inp, sL, +half)),
            ("strafe right, yaw half hfov out", sR, yawed(inp, sR, -half))]
    targets = []
    for n, (kind, c, m) in enumerate(spec, 1):
        if m is None:
            m = inp.copy()
            m[:3, 3] = c
        turn = math.degrees(math.acos(np.clip(np.dot(-m[:3, 2], fwd), -1, 1)))
        k, sky = known_fraction(m, inp, depth, hfov, rel)
        targets.append({"n": n, "kind": kind, "c2w": m.tolist(), "shift_m": round(float(np.linalg.norm(c - c0)), 2),
                        "turn_deg": round(turn, 1), "k": round(k, 3), "sky": round(sky, 3),
                        "rejected": inside_solid(c, rel), "context": ["L0-00000 input"]})
    old = []
    for cd in rig["candidates"]:
        if cd["kept"]:
            k, sky = known_fraction(cd["c2w"], inp, depth, hfov, rel)
            old.append({"id": cd["id"], "kind": cd["kind"], "c2w": cd["c2w"], "k": round(k, 3), "sky": round(sky, 3),
                        "shift_m": round(float(np.linalg.norm(np.asarray(cd["c2w"])[:3, 3] - c0)), 2)})
    cent = np.array([t["c2w"] for t in targets])[:, :3, 3]
    gaps = [float(np.linalg.norm(cent[i] - cent[j])) for i in range(9) for j in range(i + 1, 9)]
    res = {"D_m": D, "P": Pc.tolist(), "r_m": r, "hfov_deg": hfov, "input_c2w": inp.tolist(), "v2": targets,
           "old_kept": old, "old_distinct_centres": len({tuple(np.round(np.asarray(o["c2w"])[:3, 3], 4)) for o in old}),
           "v2_min_centre_gap_m": round(min(gaps), 2)}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"D {D:.2f} m, P {np.round(Pc, 2).tolist()}, r {r:.2f} m, min centre gap {res['v2_min_centre_gap_m']} m "
          f"(D/20 = {D / 20:.2f}), old kept {len(old)} with {res['old_distinct_centres']} distinct centres")
    for t in targets:
        print(f"  v2 {t['n']} {t['kind']:<32} shift {t['shift_m']:5.2f} (<= {D / 3:.2f}) turn {t['turn_deg']:4.1f} "
              f"(<= {half:.1f}) k {t['k']:.2f} sky {t['sky']:.2f} rejected {t['rejected']}")
    for o in old:
        print(f"  old {o['id']} {o['kind']:<9} shift {o['shift_m']:5.2f} k {o['k']:.2f} sky {o['sky']:.2f}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scene")
    s.add_argument("scene")
    s.add_argument("--old-work")
    s.add_argument("--r3")
    s.add_argument("--out", required=True)
    l0 = sub.add_parser("l0")
    l0.add_argument("--e1", required=True)
    l0.add_argument("--out", required=True)
    a = ap.parse_args()
    scene_main(a) if a.cmd == "scene" else l0_main(a)


if __name__ == "__main__":
    main()
