#!/usr/bin/env python3
"""Drives of a camera through a trained scene, as input for a model that cleans a whole drive at once (run_worldverse.py). Any scene: a room, a street, a wood.

  python scripts/scene/clean/plan_drives.py SCENE scene.ply --out PACKS                                          along the walk only
  python scripts/scene/clean/plan_drives.py SCENE scene.ply --out PACKS --way "-9.5,-19 -9.2,-42" --way "4,3 9,3 9,8"

The question is what a WALKER sees, not where the bought cameras stand. On the walk and on every --way stand walkers who look all around. A drive begins at a bought picture, because
the model takes its first frame from there, and then goes over to the walkers' own places. It is chosen for what they see and no drive shows yet, from the same side and near enough.
Each drive takes the bought pictures along that show most of its places: they are the pattern of the drawing.

--way "X,Y X,Y"  the corners of one more way of a visitor, on the map of scripts/scene/growth/walk_behind.py: behind the columns, a side aisle, a back room. **Name every way
                 people will go.** A place no drive has shown stays as it was
--drives N       how many (default 24); --frames N the longest one (default 24 frames)
--pitch 0 35     looks level and up by so many degrees: large statues and ceilings need the second ring (default both)
--have PACKS     drives that are planned already: what they show is not asked for again
--dry            only the table, no packs

It prints for every way how much of what a walker sees the bought pictures show (without a pattern the model has to invent) and how much the drives show after each one. Stop where the gain
gets small. A pack takes about 15 MB a frame. Needs an NVIDIA card with gsplat. Free: nothing is sent.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / d) for d in ("growth", ".")]
from step_aside import Scene, rasterization, torch  # noqa: E402  (says what is missing when there is no card)
from scene_scale import frames, io, measure, points  # noqa: E402
from walk_behind import EYE, floor_at, look  # noqa: E402

DEV = "cuda"
W, H, SMALL = 1280, 720, 8                                     # the size of a pack; visibility is asked at an eighth of it
ROUND = 8                                                      # a walker looks in so many directions
SIDE, COARSE, SAME = 0.766, 2.5, 0.06                          # shown: within 40 degrees, a pixel at most so many times as large, a depth that fits so well
TURN, MOVE, WIDEST = 6.0, 70.0, 100.0                          # between two frames: degrees and pixels at the most; degrees from place to place
MOST = 160_000                                                 # so many of the seen places are asked
FLIP = np.diag([1.0, -1, -1, 1])                               # camera (right, up, back) <-> camera (right, down, ahead)
PROMPT = "A walk through this place, sharp natural detail, the same light and colours as in the pictures."


def t32(x):
    return torch.tensor(np.asarray(x), dtype=torch.float32, device=DEV)


def draw(m, M, k, w, h):
    """Colour, depth and cover of the scene, (h, w, 5). M: camera (right, up, back) -> world."""
    K = [[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1]]
    with torch.no_grad():
        x, a, _ = rasterization(m.x, m.q, m.size, m.solid, m.sh, t32(np.linalg.inv(np.asarray(M, float) @ FLIP))[None], t32(K)[None], w, h, sh_degree=m.degree, near_plane=0.01,
                                far_plane=1e10, render_mode="RGB+ED", packed=True)
    return torch.cat([x[0, ..., :3].clamp(0, 1), x[0, ..., 3:].clamp(min=0), a[0].clamp(0, 1)], -1)


class Places:
    """What the walkers see: points X, the direction L they are seen in and the distance D; ``way`` is the number of the way."""

    def __init__(self, m, looks, way, k, far):
        v, u = torch.meshgrid(torch.arange(3, H // SMALL, 6, device=DEV) + 0.5, torch.arange(3, W // SMALL, 6, device=DEV) + 0.5, indexing="ij")
        X, C, n = [], [], []
        for M, i in zip(looks, way):
            z, c = draw(m, M, k, W // SMALL, H // SMALL)[..., 3][v.long(), u.long()], t32(M)
            p = torch.stack([(u - k[2]) / k[0] * z, -(v - k[3]) / k[1] * z, -z], -1).reshape(-1, 3) @ c[:3, :3].T + c[:3, 3]
            p = p[(z.reshape(-1) < far) & (z.reshape(-1) > 0)]
            X.append(p)
            C.append(c[:3, 3].expand(len(p), 3))
            n += [i] * len(p)
        X, C, n = torch.cat(X), torch.cat(C), torch.tensor(n, device=DEV)
        if len(X) > MOST:
            i = torch.randperm(len(X), generator=torch.Generator().manual_seed(1))[:MOST].to(DEV)
            X, C, n = X[i], C[i], n[i]
        self.X, self.way, self.f = X, n, k[0]
        self.D = (X - C).norm(dim=1)
        self.L = (X - C) / self.D[:, None].clamp(min=1e-9)

    def shown_by(self, M, k, z):
        """Which places a camera shows as a walker sees them. k and the depth z at the small size."""
        r = self.X - M[:3, 3]
        y = r @ M[:3, :3]
        q = -y[:, 2]
        e = q.clamp(min=1e-6)
        a, b = k[0] * y[:, 0] / e + k[2], -k[1] * y[:, 1] / e + k[3]
        h, w = z.shape
        ok = (q > 0) & (a > 2) & (a < w - 2) & (b > 0) & (b < h)
        ok &= (z[b.clamp(0, h - 1).long(), a.clamp(0, w - 1).long()] - q).abs() < SAME * e
        d = r.norm(dim=1).clamp(min=1e-9)
        return ok & ((r * self.L).sum(1) / d > SIDE) & (d / k[0] < COARSE * self.D / self.f)

    def table(self, cov, names):
        return ", ".join(f"{n} {float(cov[self.way == i].float().mean()):.0%}" for i, n in enumerate(names) if (self.way == i).any())


def walkers(m, ways, up, k, clear, every, pitch):
    """Cameras of people on the ways, all around; those that would stand in a thing are left out."""
    looks, way = [], []
    for i, p in enumerate(ways):
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))] if len(p) > 1 else np.zeros(1)
        at, free = np.linspace(0, s[-1], max(1, int(round(s[-1] / every)) + 1)), 0
        for t in at:
            q = np.array([np.interp(t, s, p[:, c]) for c in range(3)])
            V = []
            for e in np.radians(pitch):
                for o in np.arange(ROUND) * 2 * np.pi / ROUND:
                    V.append(look(q, q + np.array([np.cos(o) * np.cos(e), np.sin(o) * np.cos(e), np.sin(e)])))
            V = [up @ M for M in V]                            # level frame -> world
            if min(float(draw(m, M, k, W // SMALL, H // SMALL)[..., 3].quantile(0.03)) for M in V[:ROUND]) < clear:
                continue
            looks += V
            way += [i] * len(V)
            free += 1
        print(f"way {i}: {s[-1]:.3g} long, {free} of {len(at)} places are free")
    return looks, way


def steps(C, near, f, longest, X, clear):
    """Frames needed from camera to camera; inf where the turn is too wide, the way too long or something stands in it."""
    P, R = C[:, :3, 3], C[:, :3, :3]
    turn = torch.rad2deg(torch.arccos(((torch.einsum("aij,bij->ab", R, R) - 1) / 2).clamp(-1, 1)))
    n = torch.ceil(torch.maximum(turn / TURN, torch.cdist(P, P) * f * SMALL / torch.minimum(near[:, None], near[None]).clamp(min=1e-9) / MOVE)).clamp(min=1)
    n[(turn > WIDEST) | (n > longest - 2)] = torch.inf
    n.fill_diagonal_(torch.inf)
    sub = X[torch.randperm(len(X), device=DEV)[:100_000]]
    for c in torch.isfinite(n).nonzero().split(4096):
        s = torch.stack([P[c[:, 0]] * (1 - t) + P[c[:, 1]] * t for t in (0.2, 0.4, 0.6, 0.8)], 1).reshape(-1, 3)
        d = torch.cat([torch.cdist(q, sub).min(1).values for q in s.split(1024)]).reshape(-1, 4).min(1).values
        n[c[d < 0.7 * clear, 0], c[d < 0.7 * clear, 1]] = torch.inf
    return n


def best_drive(S, cov, n, bought, longest):
    """The drive that shows most new places for its frames: (gain, cameras, what is covered then, frames)."""
    start = [i for i in range(bought) if float(n[i, bought:].min()) <= longest / 2]
    if not start:
        io.die("no bought picture stands near the ways; is the way where you think? Look at the map of walk_behind.py")
    new = (S[bought:] & ~cov).sum(1).float()
    hope = [float((S[i] & ~cov).sum()) + 8 * float((new / (n[i, bought:] + 3)).max()) for i in start]
    best = None
    for s in [start[i] for i in np.argsort(hope)[::-1][:96]]:
        path, c, used = [s], cov | S[s], 1
        while True:
            k = n[path[-1]].clone()
            k[path] = torch.inf
            j = (k <= longest - used).nonzero()[:, 0]
            if not len(j):
                break
            g = (S[j] & ~c).sum(1).float() / (k[j] + 1)
            b = int(j[g.argmax()])
            if float(g.max()) <= 0:
                break
            used += int(k[b])
            path.append(b)
            c = c | S[b]
        w = int((c & ~cov).sum())
        if used >= 9 and (best is None or w / (used + 4) > best[0] / (best[3] + 4)):
            best = (w, path, c, used)
    return best


def between(A, B, ka, kb, n):
    """The cameras of a drive from A (left out) to B."""
    from scipy.spatial.transform import Rotation, Slerp
    turn = Slerp([0, 1], Rotation.from_matrix(np.array([A[:3, :3], B[:3, :3]])))
    out = []
    for t in np.arange(1, n + 1) / n:
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = turn(t).as_matrix(), A[:3, 3] * (1 - t) + B[:3, 3] * t
        out.append((M, np.asarray(ka) * (1 - t) + np.asarray(kb) * t))
    return out


def patterns(m, drive, C, K, Z, first, count):
    """The bought pictures that show most of what the drive sees, from as near and as straight; ``first`` is one of them already. And the share they show."""
    v, u = torch.meshgrid(torch.arange(3, H // 4, 8, device=DEV) + 0.5, torch.arange(3, W // 4, 8, device=DEV) + 0.5, indexing="ij")
    X, L, S = [], [], []
    for M, k in drive[::3]:
        k = np.asarray(k) / 4
        z, c = draw(m, M, k, W // 4, H // 4)[..., 3][v.long(), u.long()], t32(M)
        p = torch.stack([(u - k[2]) / k[0] * z, -(v - k[3]) / k[1] * z, -z], -1).reshape(-1, 3) @ c[:3, :3].T + c[:3, 3]
        X.append(p)
        L.append(torch.nn.functional.normalize(c[:3, 3] - p, dim=1))
        S.append((z / k[0]).reshape(-1))
    X, L, S, V = torch.cat(X), torch.cat(L), torch.cat(S), []
    for c, k, z in zip(C, K, Z):
        y = (X - c[:3, 3]) @ c[:3, :3]
        q = -y[:, 2]
        e = q.clamp(min=1e-6)
        a, b = k[0] * y[:, 0] / e + k[2], -k[1] * y[:, 1] / e + k[3]
        h, w = z.shape
        ok = (q > 0) & (a >= 0) & (a < w) & (b >= 0) & (b < h)
        ok &= (z[b.clamp(0, h - 1).long(), a.clamp(0, w - 1).long()] - q).abs() < SAME * e
        side = (torch.nn.functional.normalize(c[:3, 3] - X, dim=1) * L).sum(1).clamp(0, 1)
        V.append(torch.where(ok, side ** 2 * (S * k[0] * SMALL / 4 / e).clamp(max=1), 0.0))
    V, take = torch.stack(V), [first]
    a = V[first]
    while len(take) < min(count, len(V)):
        g = (torch.maximum(V, a[None]) - a[None]).sum(1) + 0.1 * V.sum(1)
        g[take] = -1
        take.append(int(g.argmax()))
        a = torch.maximum(a, V[take[-1]])
    return take, float((a > 0.3).float().mean())


def write_pack(folder, m, scene, F, drive, take, prompt):
    """The input of WorldVerse: drawn frames (colour, depth, cover), cameras, pictures as the pattern."""
    (folder / "reference").mkdir(parents=True, exist_ok=True)
    mat = lambda k: [[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1]]                                # noqa: E731
    own = [[F[i]["fl_x"] * W / F[i]["w"], F[i]["fl_y"] * H / F[i]["h"], F[i]["cx"] * W / F[i]["w"], F[i]["cy"] * H / F[i]["h"]] for i in take]
    for n, i in enumerate(take):
        Image.open(Path(scene) / F[i]["file_path"]).convert("RGB").resize((W, H), Image.LANCZOS).save(folder / f"reference/{n:03d}.png")
    np.save(folder / "rendering.npy", np.stack([draw(m, M, k, W, H).cpu().numpy() for M, k in drive]).astype(np.float32))
    np.savez(folder / "cameras.npz", reference_poses=np.array([F[i]["M"] @ FLIP for i in take], np.float32), reference_intrinsics=np.array([mat(k) for k in own], np.float32),
             target_poses=np.array([M @ FLIP for M, _ in drive], np.float32), target_intrinsics=np.array([mat(k) for _, k in drive], np.float32))
    io.write_json(folder / "meta.json", dict(prompt=prompt, units="arbitrary", first_frame="reference/000.png", width=W, height=H))


def run(scene, ply, out, ways=(), drives=24, longest=24, pitch=(0, 35), have=(), refs=6, eye=None, dry=False, prompt=PROMPT):
    F, D = frames(scene)
    if any(abs(f["w"] / f["h"] - W / H) > 0.02 for f in F):
        io.die("the pictures of a pack are 16:9; pictures of another shape are not supported yet")
    s = measure(F, D)
    A, r = s["A"], s["reach"]
    X = points(F, D) @ A
    under = [p[2] - z for p in s["path"] if (z := floor_at(X, p, 0.1 * r)) is not None]
    e = eye or min(float(np.median(under)) if under and np.median(under) > 0.02 * r else EYE * r, EYE * r)
    lines = [s["path"]]
    for w in ways:
        z = [floor_at(X, np.array(p), 0.1 * r) for p in w]
        known = [v for v in z if v is not None] or [float(np.median(s["path"][:, 2])) - e]
        lines.append(np.array([[*p, (known[0] if v is None else v) + e] for p, v in zip(w, z)]))
    up = np.eye(4)
    up[:3, :3] = A
    m = Scene(ply)
    small = lambda f: np.array([f["fl_x"] * W / f["w"], f["fl_y"] * H / f["h"], f["cx"] * W / f["w"], f["cy"] * H / f["h"]]) / SMALL            # noqa: E731
    k = np.array([np.median([small(f)[0] for f in F])] * 2 + [W / SMALL / 2, H / SMALL / 2])
    looks, way = walkers(m, lines, up, k, 0.25 * e, 1.2 * e, pitch)
    if not looks:
        io.die("every place of the ways stands in a thing; look at the map of walk_behind.py")
    names = ["the walk", *(f"way {i}" for i in range(1, len(lines)))]
    cams, K = [f["M"] for f in F] + looks, [small(f) for f in F] + [k] * len(looks)
    Z = [draw(m, M, q, W // SMALL, H // SMALL)[..., 3] for M, q in zip(cams, K)]
    seen = Places(m, looks, way, k, float(torch.cat([z.reshape(-1)[::11] for z in Z[len(F):]]).quantile(0.97)))
    C, n0 = t32(np.array(cams)), len(F)
    S = torch.stack([seen.shown_by(c, q, z) for c, q, z in zip(C, K, Z)])
    cov = torch.zeros(len(seen.X), dtype=torch.bool, device=DEV)
    for d in sorted(p for h in have for p in Path(h).iterdir() if (p / "cameras.npz").is_file()):
        c, R = np.load(d / "cameras.npz"), np.load(d / "rendering.npy", mmap_mode="r")
        for i, q in enumerate(c["target_intrinsics"]):
            cov |= seen.shown_by(t32(c["target_poses"][i] @ FLIP), [q[0, 0] / SMALL, q[1, 1] / SMALL, q[0, 2] / SMALL, q[1, 2] / SMALL], t32(R[i][SMALL // 2::SMALL, SMALL // 2::SMALL, 3]))
    print(f"{len(looks)} looks of walkers. The bought pictures show of what they see: {seen.table(S[:n0].any(0), names)}")
    if len(have):
        print(f"The drives that are there show: {seen.table(cov, names)}")
    near = torch.stack([z.reshape(-1)[::7].quantile(0.2) for z in Z])
    step, plan, out = steps(C, near, float(k[0]), longest, seen.X, 0.25 * e), [], Path(out)
    for n in range(drives):
        got = best_drive(S, cov, step, n0, longest)
        if got is None or got[0] < 0.002 * len(cov):
            print("nothing more to win")
            break
        gain, path, cov, used = got
        drive = [(cams[path[0]], K[path[0]] * SMALL)]
        for a, b in zip(path, path[1:]):
            drive += between(cams[a], cams[b], K[a] * SMALL, K[b] * SMALL, int(step[a, b]))
        take, share = patterns(m, drive, C[:n0], K[:n0], Z[:n0], path[0], refs)
        name = f"d{len(list(out.glob('d*'))) if not dry else n:03d}"
        plan.append(dict(name=name, frames=len(drive), patterns=[F[i]["file_path"] for i in take], patterns_show=round(share, 2), gain=round(gain / len(cov), 4)))
        print(f"{name}: {len(drive)} frames from {F[path[0]]['file_path']}, +{gain / len(cov):.1%}, patterns show {share:.0%} | {seen.table(cov, names)}", flush=True)
        if not dry:
            write_pack(out / name, m, scene, F, drive, take, prompt)
    print(f"{len(plan)} drives, {sum(p['frames'] for p in plan)} frames")
    if not dry:
        io.write_json(out / "plan.json", plan)
    return plan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("ply", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--way", action="append", default=[], type=lambda t: [tuple(float(v) for v in p.split(",")) for p in t.split()])
    ap.add_argument("--drives", type=int, default=24)
    ap.add_argument("--frames", type=int, default=24)
    ap.add_argument("--pitch", type=float, nargs="+", default=[0, 35])
    ap.add_argument("--have", type=Path, nargs="*", default=[])
    ap.add_argument("--patterns", type=int, default=6)
    ap.add_argument("--eye", type=float, help="height of the eyes over the floor (default: that of the walk)")
    ap.add_argument("--prompt", default=PROMPT, help="what the place is, in one sentence")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    run(a.scene, a.ply, a.out, a.way, a.drives, a.frames, a.pitch, a.have, a.patterns, a.eye, a.dry, a.prompt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
