"""PROTOTYPE for docs/design/view-planning-v2.md §2.8 (v2b): the L0 round-1 rig that checks its own rules and adapts
to the depth model. Not the planner.

The v2 rig of §2.8 broke three of its own rules on the E1 corridor depth model (work/show/data/l0_rigs.json): targets
8-9 reused the strafe centres (7 distinct centres, not 9), the orbit chord was 10.1 m > D/3 = 9.8 m, and targets 8-9
knew 27 % < 50 %. Here every target has a magnitude that shrinks until all rules hold; a target that still fails is
replaced from a fallback list. Rules (build-a-scene.md: half-FOV turn, 1/3-depth move; scene.md: about half filled
with known points; ours: distinct centres D/20 apart):
  shift from the input centre <= D/3, turn <= hfov/2, known fraction k >= 0.5, not inside a solid,
  every centre >= D/20 from the input centre and from every other target centre.
k counts sky too: a target pixel with no relief is known when its direction lies in the input frustum and the input
saw sky there (no depth) - a sky the input shows is known, a sky behind the input is invented.

  python -X utf8 scripts/proto/vp2b_l0.py --e1 ../live-e1/work/e1 --out work/vp2b/l0_rig.json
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
from vp2_show_data import corridor_hit, inside_solid, look_at, yawed  # noqa: E402

K_MIN = 0.5
SHRINK = (1.0, 0.75, 0.5, 0.35, 0.25)


def frame_rays(c2w, hfov, n=(128, 72)):
    w, h = n
    t = math.tan(math.radians(hfov) / 2)
    jj, ii = np.mgrid[0:h, 0:w]
    ray = np.stack([((ii + 0.5) / w * 2 - 1) * t, -((jj + 0.5) / h * 2 - 1) * t * h / w, -np.ones((h, w))], -1)
    ray = ray.reshape(-1, 3) @ np.asarray(c2w)[:3, :3].T
    return ray / np.linalg.norm(ray, axis=1, keepdims=True)


def project(inp, depth, hfov, pts_or_dirs, is_dir):
    """Pixel (u, v) in the input of world points (or of directions at infinity), with the in-frame mask."""
    R, c0 = np.asarray(inp)[:3, :3], np.asarray(inp)[:3, 3]
    q = (pts_or_dirs if is_dir else pts_or_dirs - c0) @ R
    z = -q[:, 2]
    dh, dw = depth.shape
    f = dw / (2 * math.tan(math.radians(hfov) / 2))
    u = np.floor(q[:, 0] / np.maximum(z, 1e-9) * f + dw / 2).astype(int)
    v = np.floor(-q[:, 1] / np.maximum(z, 1e-9) * f + dh / 2).astype(int)
    inn = (z > 0) & (u >= 0) & (u < dw) & (v >= 0) & (v < dh)
    return u, v, z, inn


def known(c2w, inp, depth, hfov, rel):
    """-> (k over all pixels with sky, k over relief pixels only, sky share)."""
    ray = frame_rays(c2w, hfov)
    o = np.asarray(c2w)[:3, 3]
    tt = corridor_hit(o, ray, rel)
    hit = np.isfinite(tt)
    kn = np.zeros(len(ray), bool)
    p = o + ray[hit] * tt[hit, None]
    u, v, z, inn = project(inp, depth, hfov, p, False)
    zd = np.full(len(z), np.nan)
    zd[inn] = depth[v[inn], u[inn]]
    kn[np.nonzero(hit)[0]] = inn & np.isfinite(zd) & (np.abs(z - zd) <= 0.02 * z + 0.1)
    u, v, z, inn = project(inp, depth, hfov, ray[~hit], True)
    sky_seen = np.zeros(len(u), bool)
    sky_seen[inn] = ~np.isfinite(depth[v[inn], u[inn]])
    kn[np.nonzero(~hit)[0]] = sky_seen
    return float(kn.mean()), (float(kn[hit].mean()) if hit.any() else 0.0), float(1 - hit.mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--e1", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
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
    right, fwd = R[:, 0], -R[:, 2]
    flat = np.array([fwd[0], 0.0, fwd[2]])
    flat /= np.linalg.norm(flat)
    Y = np.array([0.0, 1.0, 0.0])
    half = hfov / 2
    rh = float(np.hypot(*(c0 - Pc)[[0, 2]]))
    phi_max = math.degrees(2 * math.asin(min(1.0, D / (6 * rh))))  # orbit chord 2 rh sin(phi/2) <= D/3

    def orbit(deg):
        a_ = math.radians(deg)
        v = c0 - Pc
        return Pc + np.array([v[0] * math.cos(a_) + v[2] * math.sin(a_), v[1], -v[0] * math.sin(a_) + v[2] * math.cos(a_)])

    def dolly_pose(c):
        m = inp.copy()
        m[:3, 3] = c
        return m

    # kind -> pose at magnitude s in (0, 1]; s scales the move (and the yaw of the outward targets)
    def strafe(sign):
        return lambda s: (lambda c: look_at(c, Pc))(c0 + sign * s * D / 6 * right)

    def orb(sign):
        return lambda s: (lambda c: look_at(c, Pc))(orbit(sign * s * phi_max))

    def dolly(frac):
        return lambda s: dolly_pose(c0 + s * frac * D * flat)

    def rise(s):
        c = c0 + s * D / 6 * Y
        return look_at(c, Pc)

    def yaw_out(sign):
        # own centre: diagonal dolly D/6 + strafe D/6 (shift 0.236 D); yaw outward, bisected from hfov/2 by s
        def make(s, yaw_s):
            c = c0 + s * D / 6 * flat + sign * s * D / 6 * right
            return yawed(inp, c, -sign * yaw_s * half)
        return make

    spec = [("strafe left D/6", strafe(-1)), ("strafe right D/6", strafe(1)),
            (f"orbit -phi (phi_max {phi_max:.1f} deg)", orb(-1)), (f"orbit +phi", orb(1)),
            ("dolly D/6", dolly(1 / 6)), ("dolly D/3", dolly(1 / 3)), ("rise D/6", rise),
            ("dolly+strafe left, yaw out", yaw_out(-1)), ("dolly+strafe right, yaw out", yaw_out(1))]
    fallback = [("rise D/6 + strafe left D/6", lambda s: look_at(c0 + s * D / 6 * (Y - right), Pc)),
                ("rise D/6 + strafe right D/6", lambda s: look_at(c0 + s * D / 6 * (Y + right), Pc)),
                ("dolly D/6 + rise D/12", lambda s: dolly_pose(c0 + s * D * (flat / 6 + Y / 12))),
                ("dolly D/4", dolly(1 / 4))]

    def rules(m, centres):
        c = m[:3, 3]
        shift = float(np.linalg.norm(c - c0))
        turn = math.degrees(math.acos(np.clip(np.dot(-m[:3, 2], fwd), -1, 1)))
        k_all, k_rel, sky = known(m, inp, depth, hfov, rel)
        gap = min([float(np.linalg.norm(c - x)) for x in centres] + [shift])
        checks = {"shift<=D/3": shift <= D / 3 + 1e-6, "turn<=hfov/2": turn <= half + 1e-6, "k>=0.5": k_all >= K_MIN,
                  "not in solid": not inside_solid(c, rel), "gap>=D/20": gap >= D / 20}
        return checks, {"shift_m": round(shift, 2), "turn_deg": round(turn, 1), "k": round(k_all, 3),
                        "k_relief_only": round(k_rel, 3), "sky": round(sky, 3), "min_gap_m": round(gap, 2)}

    targets, centres, log = [], [], []
    queue = list(spec)
    fb = list(fallback)
    while queue and len(targets) < 9:
        kind, make = queue.pop(0)
        done = False
        for s in SHRINK:
            yaws = (1.0, 0.75, 0.5, 0.25, 0.0) if "yaw out" in kind else (None,)
            for ys in yaws:
                m = make(s) if ys is None else make(s, ys)
                checks, num = rules(m, centres)
                if all(checks.values()):
                    targets.append({"n": len(targets) + 1, "kind": kind, "magnitude": s, "yaw_fraction": ys,
                                    "c2w": m.tolist(), **num})
                    centres.append(m[:3, 3])
                    done = True
                    break
                log.append({"kind": kind, "magnitude": s, "yaw_fraction": ys, "failed": [k for k, v in checks.items()
                                                                                       if not v], **num})
            if done:
                break
        if not done and fb:
            queue.append(fb.pop(0))
    # validator: assert every rule on the final rig
    cen = np.array([t["c2w"] for t in targets])[:, :3, 3]
    gaps = [float(np.linalg.norm(cen[i] - cen[j])) for i in range(len(cen)) for j in range(i + 1, len(cen))]
    valid = {"targets": len(targets), "distinct_centres": len({tuple(np.round(c, 3)) for c in cen}),
             "min_pair_gap_m": round(min(gaps), 2), "min_gap_to_input_m": round(float(np.linalg.norm(cen - c0, axis=1).min()), 2),
             "max_shift_m": max(t["shift_m"] for t in targets), "D/3": round(D / 3, 2),
             "max_turn_deg": max(t["turn_deg"] for t in targets), "hfov/2": half,
             "min_k": min(t["k"] for t in targets), "D/20": round(D / 20, 2)}
    valid["all_rules_hold"] = bool(valid["targets"] == 9 and valid["distinct_centres"] == 9
                                   and valid["min_pair_gap_m"] >= D / 20 and valid["min_gap_to_input_m"] >= D / 20
                                   and float(np.linalg.norm(cen - c0, axis=1).max()) <= D / 3 + 1e-6
                                   and valid["max_turn_deg"] <= half + 1e-6
                                   and valid["min_k"] >= K_MIN)
    res = {"D_m": D, "P": Pc.tolist(), "r_horizontal_m": round(rh, 2), "phi_max_deg": round(phi_max, 2),
           "hfov_deg": hfov, "input_c2w": inp.tolist(), "v2b": targets, "validator": valid, "rejected_tries": log,
           "context": "all accepted depth frames (the input here), <= 128 views per request (Atlas Blender extension "
                      "0.1.4 cameras.py validate_generation)"}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(valid))
    for t in targets:
        print(f"  {t['n']} {t['kind']:<34} s {t['magnitude']:.2f} yaw {t['yaw_fraction']} shift {t['shift_m']:5.2f} "
              f"turn {t['turn_deg']:4.1f} k {t['k']:.2f} (relief {t['k_relief_only']:.2f}) sky {t['sky']:.2f} "
              f"gap {t['min_gap_m']:.2f}")


if __name__ == "__main__":
    main()
