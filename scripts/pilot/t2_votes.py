"""Which bought views agree with the rest, by votes of all frames. Free, CPU, for requests of any size.

The pair check (request_report) fails a view for one bad pair. For a request of 96 wide views with cameras 8 to 25 apart that says
nothing: 74 failed, and their pixels agreed with the other views as well as those of the 22 that passed (7.6 % against 7.0 %
outvoted). Generated depth is right near the camera and drifts with the distance, so here every surface point of a view is looked at
by all other frames, a frame's word counts by how near it stands (1 / distance^2), and the view is judged by the share of its
surface that is outvoted:
  yes   the frame sees a surface there, within 10 %, in a like colour (mean difference to 0.20)
  no    it sees through the place by more than 15 %, or sees that surface in another colour
  -     it cannot see the place

Usage (from pilot-run, blender-panel venv):
  t2_votes.py D1 D2 ... [--max 0.12]      all folders are judged together; writes D/votes.json into each
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_p1 as p1  # noqa: E402

FREE, SAME, COL, WALK = 0.15, 0.10, 0.20, 4.0
MAX_OUT, MIN_YES = 0.12, 0.30             # a view goes into a context with at most / at least this share of its surface outvoted / confirmed


def spread(z):
    """The nearest and the farthest depth in the 3 x 3 pixels around (0: no depth)."""
    p = np.pad(z, 1, mode="edge")
    s = np.stack([p[i:i + z.shape[0], j:j + z.shape[1]] for i in range(3) for j in range(3)])
    return np.where(s > 0, s, np.inf).min(0), s.max(0)


class Views:
    def __init__(self, frames, walk, step=2):
        self.F, self.walk = frames, walk
        self.z = [np.where(f.valid & np.isfinite(f.depth), f.depth, 0.0).astype(np.float32) for f in frames]
        self.lim = [spread(z) for z in self.z]
        self.step = step

    def judge(self, i):
        """(outvoted, confirmed) shares of the surface of frame ``i``."""
        f, z, s = self.F[i], self.z[i], self.step
        v, u = (a[s // 2::s, s // 2::s] for a in np.mgrid[0:z.shape[0], 0:z.shape[1]])
        d = z[v, u]
        ok = d > 0
        if not ok.any():
            return 0.0, 0.0
        v, u, d = v[ok], u[ok], d[ok]
        X = np.stack([(u + .5 - f.k["cx"]) / f.k["fx"] * d, -(v + .5 - f.k["cy"]) / f.k["fy"] * d, -d], -1) @ f.R.T + f.p
        col = f.rgb[v, u]
        no, yes = np.zeros(len(X)), 1.0 / np.maximum(((X - f.p) ** 2).sum(1), 1.0) * (WALK if self.walk[i] else 1.0)
        for t, g in enumerate(self.F):
            if t == i:
                continue
            q = (X - g.p) @ g.R
            e = -q[:, 2]
            j = np.flatnonzero(e > 0.05)
            h, w = self.z[t].shape
            a, b = g.k["fx"] * q[j, 0] / e[j] + g.k["cx"], -g.k["fy"] * q[j, 1] / e[j] + g.k["cy"]
            k = (a >= 1) & (a < w - 1) & (b >= 1) & (b < h - 1)
            j, a, b = j[k], a[k].astype(int), b[k].astype(int)
            near, far = self.lim[t][0][b, a], self.lim[t][1][b, a]
            k = far > 0
            j, a, b, near, far = j[k], a[k], b[k], near[k], far[k]
            same = (near < e[j] * (1 + SAME)) & (far > e[j] * (1 - SAME))
            like = np.abs(g.rgb[b, a] - col[j]).mean(1) <= COL
            wt = (WALK if self.walk[t] else 1.0) / np.maximum(((X[j] - g.p) ** 2).sum(1), 1.0)
            no[j] += wt * ((near > e[j] * (1 + FREE)) | (same & ~like))
            yes[j] += wt * (same & like)
        alone = yes <= 1.0 / np.maximum(((X - f.p) ** 2).sum(1), 1.0) * (WALK if self.walk[i] else 1.0) + 1e-12
        return float((no > yes).mean()), float(((yes >= no) & ~alone).mean())


def judge(folders, workers=4, limit=MAX_OUT, width=160, only=None):
    """All frames of ``folders`` vote. ``only``: the folders whose views are judged (default: all of them)."""
    folders = [pathlib.Path(d).resolve() for d in folders]
    only = folders if only is None else [pathlib.Path(d).resolve() for d in only]
    F, own = p1.g.load_frames(str(p1.WEB_T2), width, True), []
    n = len(F)
    with ThreadPoolExecutor(workers) as ex:
        sets = list(ex.map(lambda d: p1.g.load_frames(str(d / "real"), width), folders))
    for d, G in zip(folders, sets):
        own += [(d, f.name.split("/")[-1]) for f in G]
        F += G
    V = Views(F, [i < n for i in range(len(F))], step=1)
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda i: V.judge(i) if own[i - n][0] in only else None, range(n, len(F))))
    out = {}
    for d in only:
        rows = [dict(name=x, outvoted=round(r[0], 3), confirmed=round(r[1], 3), trusted=bool(r[0] <= limit and r[1] >= MIN_YES))
                for (e, x), r in zip(own, res) if e == d]
        out[d] = rows
        p1.jdump(d / "votes.json", dict(rule=dict(free=FREE, same=SAME, colour=COL, walk=WALK, most_outvoted=limit, least_confirmed=MIN_YES),
                                        judged_with=[str(x) for x in folders], views=rows, trusted=[r["name"] for r in rows if r["trusted"]]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--max", type=float, default=MAX_OUT)
    ap.add_argument("--only", nargs="+", help="judge the views of these folders only; the others just vote")
    a = ap.parse_args(argv)
    for d, rows in judge(a.folders, limit=a.max, only=a.only).items():
        print(f"{d.name}: {sum(r['trusted'] for r in rows)} of {len(rows)} trusted, outvoted {np.mean([r['outvoted'] for r in rows]):.3f} "
              f"on average, {max(r['outvoted'] for r in rows):.3f} at most, confirmed {np.mean([r['confirmed'] for r in rows]):.2f}")


if __name__ == "__main__":
    main()
