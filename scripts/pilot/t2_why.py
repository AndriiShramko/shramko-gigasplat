"""Why a bought view disagrees: for every view of a request the share of its pixels that its CONTEXT contradicts, the share its
SIBLINGS of the same request contradict, the share the context had shown before, and where the camera stood. Free, no request.

  t2_why.py --out FILE.json D [D ...]      (request folders with plan.json and real/)
"""
from __future__ import annotations

import argparse
import math
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_fuse_draft as fd  # noqa: E402
import t2_wide as w  # noqa: E402

p1 = w.p1


def shown_before(f, ctx, tol=0.12):
    """The share of the view's surface that at least one context frame shows (its depth agrees)."""
    z = np.where(f.valid & np.isfinite(f.depth), f.depth, 0.0)[4::8, 4::8]
    v, u = np.mgrid[4:f.depth.shape[0]:8, 4:f.depth.shape[1]:8][:, :z.shape[0], :z.shape[1]]
    ok = z > 0
    X = np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1)[ok] @ f.R.T + f.p
    hit = np.zeros(len(X), bool)
    for t in ctx:
        q = (X - t.p) @ t.R
        d = np.maximum(-q[:, 2], 1e-6)
        h, W = t.depth.shape
        a, b = t.k["fx"] * q[:, 0] / d + t.k["cx"], -t.k["fy"] * q[:, 1] / d + t.k["cy"]
        ins = (q[:, 2] < -0.05) & (a >= 0) & (a < W) & (b >= 0) & (b < h)
        s = t.depth[np.clip(b, 0, h - 1).astype(int), np.clip(a, 0, W - 1).astype(int)]
        hit |= ins & np.isfinite(s) & (np.abs(s - d) < tol * d)
    return float(hit.mean()) if len(hit) else 0.0


def rows(d, workers=3):
    d = pathlib.Path(d).resolve()
    plan, verdict = p1.jload(d / "plan.json"), p1.jload(d / "verdict.json")
    pose = {n["name"]: v for n, v in zip(plan["views"], plan["planned"])}
    ok = set(verdict["passing"])
    F = p1.g.load_frames(str(d / "real"), 320)
    want = set(plan["context"])
    ctx = [r for r in w.context(sorted({str(d.parent / c.split("/")[0]) for c in plan["context"] if "/" in c})) if r["id"] in want or "/" not in str(r["id"])]
    C = fd.load(ctx, d, "why")
    P, _ = w.walk_points()

    def one(i):
        f = F[i]
        name = f.name.split("/")[-1]
        v = pose[name]
        M = np.asarray(v["c2w"])
        near = np.where(f.valid & np.isfinite(f.depth), f.depth, np.nan)
        return dict(request=d.name, name=name, order=i, accepted=name in ok, fov=v["fov_h_deg"], pitch=round(math.degrees(math.asin(-M[2, 2])), 1),
                    from_walk=round(float(np.linalg.norm(P - M[:3, 3], axis=1).min()), 2), known=round(shown_before(f, C), 3),
                    by_context=round(float(fd.contradicted(f, C).mean()), 3),
                    by_siblings=round(float(fd.contradicted(f, F[:i] + F[i + 1:]).mean()), 3),
                    near10=round(float(np.nanpercentile(near, 10)), 2) if np.isfinite(near).any() else None)

    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, range(len(F))))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args(argv)
    out = [r for d in a.folders for r in rows(d)]
    p1.jdump(a.out, out)
    for d in dict.fromkeys(r["request"] for r in out):
        m = [r for r in out if r["request"] == d]
        print(d, len(m), *(f"{k} {np.mean([r[k] for r in m]):.2f}" for k in ("accepted", "known", "by_context", "by_siblings")))


if __name__ == "__main__":
    main()
