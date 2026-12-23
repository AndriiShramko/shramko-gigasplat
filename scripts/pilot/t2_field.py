"""«тест 2»: cameras of a whole field around the walk, not only of the walk's own lane. Free, no request is sent.

The bought views stood in a band 8 wide (4 to each side). This lays out places in lanes further out and in storeys above it,
turned so that the views of a place and of its neighbours overlap, and moves a place that is no free air to the nearest free one.
What is free air is measured: the depth of the walk's frames and of the accepted views looks through it. Where no view has been
yet, a place is "unknown"; it may be used, and is reported.

Usage (from pilot-run, blender-panel venv):
  t2_field.py map  --context D1 D2 ... --out DIR           the free / unknown / solid map, map.npz and a picture
  t2_field.py plan --map DIR --request ground|storeys --out FILE   views.json for t2_wide.py build --views FILE
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_wide as w  # noqa: E402

p1 = w.p1
CELL = 1.0
ALONG, SIDE, UP = (-14.0, 60.0), (-34.0, 34.0), (-1.0, 26.0)      # the box of the map: along the walk, to its right, over the ground
MARGIN = 0.4                                                      # a view looks through a cell when it sees this much further
FREE, UNKNOWN, SOLID = 2, 1, 0
BAND = 8.0                                                        # the width of the band the bought cameras stand in
ROOM = 1.5                                                        # no surface nearer than this to a new place
APART = 5.0                                                       # two places of one storey are at least this far from each other
REACH = 6.0                                                       # how far a place may be moved to find free air
BACK = 3.0                                                        # a camera stands this far behind the middle of its place and looks
#                                                                   through it: the views of a place cross and give depth

# One row: lanes (in bands to the right of the walk), storey (in bands over the walk's own height), places along each lane, views
# around a place, their angle, the pitches they take in turn.
REQUESTS = {
    # three bands to the right and three to the left, everything a person there can turn to
    "ground": [dict(id="G", lanes=(-1, 1, -2, 2, -3, 3), storey=0, places=4, per=4, fov=110.0, pitch=(4.0, -14.0))],
    # one and two bands higher, looking down into the field: roofs, tops of the trees, the ground between the lanes
    "storeys": [dict(id="U", lanes=(0, -1.5, 1.5, -3, 3), storey=1, places=4, per=3, fov=100.0, pitch=(-22.0, -32.0)),
                dict(id="V", lanes=(0, -2, 2), storey=2, places=4, per=3, fov=100.0, pitch=(-30.0, -42.0))],
}


class Walk:
    """The walk's own axes: along, to the right, and the height over the ground."""

    def __init__(self, P):
        d = P[-1] - P[0]
        self.p0, self.d = P[0].copy(), np.array([d[0], d[1], 0.0]) / np.hypot(d[0], d[1])
        self.r = np.array([self.d[1], -self.d[0], 0.0])
        self.yaw = math.degrees(math.atan2(-d[0], d[1]))
        self.s, self.z = (P - self.p0) @ self.d, P[:, 2]

    def world(self, a, s, h):
        """h: over the ground."""
        a, s, h = np.broadcast_arrays(np.asarray(a, float), np.asarray(s, float), np.asarray(h, float))
        out = self.p0 + a[..., None] * self.d + s[..., None] * self.r
        out[..., 2] = w.GROUND + h
        return out

    def eye(self, a):
        """The height of the walk over the ground at the distance ``a``."""
        return float(np.interp(a, self.s, self.z)) - w.GROUND

    def local(self, X):
        q = X - self.p0
        return np.stack([q @ self.d, q @ self.r, X[..., 2] - w.GROUND], -1)


def frames(folders):
    """(centre, rotation in the planner frame, intrinsics, depth) of the walk's frames and the accepted views."""
    out = []
    for d, ok in [(p1.WEB_T2, None)] + [(pathlib.Path(f) / "real", set(p1.jload(pathlib.Path(f) / "verdict.json")["passing"])) for f in folders]:
        names = None if ok is None else [r["name"] for r in p1.jload(d / "frames.json")["frames"]]
        for k, f in enumerate(p1.g.load_frames(str(d), 320)):
            if ok is None or names[k] in ok:
                z = np.where(f.valid & np.isfinite(f.depth), f.depth, 0.0).astype(np.float32)
                out.append((w.LEVEL @ f.p, w.LEVEL @ f.R, f.k, z))
    return out


def look_through(F, X):
    """For every point: in how many views it is free air, and in how many it lies on or just behind the surface."""
    free, solid = np.zeros(len(X), np.int16), np.zeros(len(X), np.int16)
    for c, R, k, z in F:
        q = (X - c) @ R
        d = np.maximum(-q[:, 2], 1e-6)
        h, W = z.shape
        u, v = k["fx"] * q[:, 0] / d + k["cx"], -k["fy"] * q[:, 1] / d + k["cy"]
        ins = (q[:, 2] < -0.3) & (u >= 0) & (u < W) & (v >= 0) & (v < h)
        s = z[np.clip(v, 0, h - 1).astype(int), np.clip(u, 0, W - 1).astype(int)]
        ins &= s > 0
        free += ins & (s > d + MARGIN)
        solid += ins & (np.abs(s - d) <= MARGIN)
    return free, solid


def build_map(folders, out):
    P, _ = w.walk_points()
    W, F = Walk(P), frames(folders)
    a, s, h = (np.arange(lo + CELL / 2, hi, CELL) for lo, hi in (ALONG, SIDE, UP))
    A, S, Z = np.meshgrid(a, s, h, indexing="ij")
    free, solid = look_through(F, W.world(A, S, Z).reshape(-1, 3))
    kind = np.where(solid > free, SOLID, np.where(free >= 1, FREE, UNKNOWN)).astype(np.uint8).reshape(A.shape)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "map.npz", kind=kind, free=free.reshape(A.shape), solid=solid.reshape(A.shape), a=a, s=s, h=h, walk=P)
    for lo, hi in ((0, 4), (4, 8), (8, 16), (16, 24)):
        k = kind[:, :, (h >= lo) & (h < hi)]
        print(f"height {lo}..{hi}: free {np.mean(k == FREE):.0%}, unknown {np.mean(k == UNKNOWN):.0%}, solid {np.mean(k == SOLID):.0%}")
    print(f"{len(F)} views -> {out}")


def settle(m, want, taken, reach=REACH, apart=APART):
    """The free cell nearest to ``want`` (along, side, height) with ROOM around it and ``apart`` from the ``taken`` places; a cell no
    view has seen only when there is no free one in ``reach``. -> (place, "free" | "unknown") or None."""
    C = np.stack(np.meshgrid(m["a"], m["s"], m["h"], indexing="ij"), -1).reshape(-1, 3)
    kind, d = m["kind"].reshape(-1), np.linalg.norm((C - want) * (1, 1, 1.5), axis=1)        # up and down is the dearer move
    near = np.flatnonzero(d < reach)
    solid = C[(kind == SOLID) & (np.linalg.norm(C - want, axis=1) < reach + ROOM + 1)]
    for name, k in (("free", FREE), ("unknown", UNKNOWN)):
        i = near[(kind[near] == k) & (C[near, 2] > 0.6)]
        if len(solid) and len(i):
            i = i[np.linalg.norm(C[i, None] - solid[None], axis=2).min(1) > ROOM]
        if len(taken) and len(i):
            i = i[np.linalg.norm(C[i, None] - np.array(taken)[None], axis=2).min(1) > apart]
        if len(i):
            return C[i[np.argmin(d[i])]], name
    return None


def layout(m, rows, ends=(-1.0, 47.0), back=BACK):
    """The views of one request. Places of neighbouring lanes stand half a step apart along the walk, and the first view of a
    place is turned half a view against its neighbour's: what one looks at along its edge the other has in the middle."""
    W, out, report = Walk(m["walk"]), [], []
    for r in rows:
        taken, stands = [], []
        step = (ends[1] - ends[0]) / r["places"]
        for j, lane in enumerate(r["lanes"]):
            rank = int(round(abs(lane) * 2)) + (lane > 0)
            for i in range(r["places"]):
                a = ends[0] + step * (i + (0.25 if rank % 2 else 0.75))
                got = settle(m, np.array([a, lane * BAND, W.eye(a) + r["storey"] * BAND]), taken)
                if got is None:
                    report.append(dict(lane=lane, along=round(a, 1), place=None))
                    continue
                q, kind = got
                taken.append(q)
                report.append(dict(lane=lane, along=round(a, 1), place=q.round(1).tolist(), kind=kind))
                for k in range(r["per"]):
                    yaw = 360 / r["per"] * (k + 0.5 * ((i + rank) % 2))
                    M = w.look(W.world(*q), W.yaw + yaw, r["pitch"][(k + i + j) % len(r["pitch"])])
                    behind = W.local(M[:3, 3] + back * np.array([M[0, 2], M[1, 2], 0.0]) / np.hypot(M[0, 2], M[1, 2]))
                    stand = settle(m, behind, stands, reach=2.5, apart=1.5) or (q, kind)
                    stands.append(stand[0])
                    M[:3, 3] = W.world(*stand[0])
                    out.append(dict(id=f"{r['id']}{'LR'[lane > 0] if lane else 'M'}{abs(lane):g}-{i}-Y{round(yaw):03d}".replace(".", "h"),
                                    c2w=M.round(6).tolist(), fov_h_deg=r["fov"], free=ROOM, air=stand[1]))
    return out, report


def plan(d, name, out):
    m = dict(np.load(d / "map.npz"))
    views, rep = layout(m, REQUESTS[name])
    out.parent.mkdir(parents=True, exist_ok=True)
    p1.jdump(out, views)
    p1.jdump(out.with_name(out.stem + "_places.json"), rep)
    lost = [r for r in rep if r["place"] is None]
    moved = [float(np.hypot(r["place"][0] - r["along"], r["place"][1] - r["lane"] * BAND)) for r in rep if r["place"]]
    print(f"{name}: {len(views)} views at {len(moved)} places, {sum(v['air'] == 'unknown' for v in views)} in air no view has seen, "
          f"{len(lost)} without a place; moved by {np.mean(moved):.1f} on average, {max(moved):.1f} at most -> {out}")
    return views


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["map", "plan"])
    ap.add_argument("--context", nargs="*", default=[])
    ap.add_argument("--map", type=pathlib.Path)
    ap.add_argument("--request", choices=list(REQUESTS))
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args(argv)
    if a.stage == "map":
        build_map(a.context, a.out)
    else:
        plan(a.map, a.request, a.out)


if __name__ == "__main__":
    main()
