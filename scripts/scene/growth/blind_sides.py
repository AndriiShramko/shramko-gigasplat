#!/usr/bin/env python3
"""From which places does a visitor see a surface from a side that no picture has shown? "Covered" and "sharp enough" do not tell this. Any scene.

  python scripts/scene/growth/blind_sides.py SCENE --model scene.ply --out growth [--reach R]

SCENE is the folder of atlas_to_scene.py and vote.py, scene.ply the splats trained from it, in the same coordinates. Visitors stand round the walk
wherever one can really get from it (walls and trunks stop them), at the height of the eye and on levels below and above it, and look all round. From
one height the top of a table, the underside of a shelf and the ground behind a root stay hidden; --flat measures the height of the eye only. Every
surface near them gets the smallest angle between the visitor's look and the look of a known picture that really shows this surface. Under 15 degrees
the picture is right; over 30 that side was never shown, and the splats smear there. All lengths come from the scene itself: scene_scale.py.
A trained scene also holds haze: a veil over water, blobs in the air. A picture that looks through such a place from that side answers for it, nothing is
there. A plan that waits for a picture of the haze sends camera after camera to one place.
Writes blind.jpg (map from above: green shown, red blind), blind.json (the shares and the scale), and blind.npz and air.npz for plan_growth.py.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scene_scale import frames, measure
from splat_depth import depth, load, torch

N = 48                                                         # pixels of a cube face
LEVELS = (-5, -4, -3, -2, -1, 1, 2, 3, 4, 5)                    # steps of the grid below and above the eye; floor, ceiling and crowns end them by themselves
LOOKS = 1_500_000                                              # at most so many looks are judged
FONT = ImageFont.load_default(22)


def shown(X, F, D, tol, through=False):
    """For every picture that shows some of the points X: its place, which points it really shows, and how far it stands from them. ``through``: a picture
    that sees nothing at a point and looks on behind it counts too; only something nearer hides the point."""
    M = torch.tensor(np.array([f["M"] for f in F]), dtype=torch.float32, device="cuda")
    k = torch.tensor(np.array([f["k"] for f in F]), dtype=torch.float32, device="cuda")
    D = torch.tensor(D, device="cuda")
    h, w = D.shape[1:]
    for i in range(len(F)):
        q = (X - M[i, :3, 3]) @ M[i, :3, :3]
        z = -q[:, 2]
        u, v = k[i, 0] * q[:, 0] / z + k[i, 2], -k[i, 1] * q[:, 1] / z + k[i, 3]
        j = ((z > 0) & (u >= 0) & (u < w) & (v >= 0) & (v < h)).nonzero()[:, 0]
        t = D[i, v[j].long(), u[j].long()]
        near, far = t < 0.92 * z[j] - tol, t > 1.08 * z[j] + tol
        j = j[(t <= 0) | ~near] if through else j[(t > 0) & ~near & ~far]
        if len(j):
            yield i, M[i, :3, 3], j, q[j].norm(dim=1)


def angle(at, X, look):
    """Degrees between ``look`` and the direction in which the points X are seen from ``at``."""
    return torch.rad2deg(torch.arccos((torch.nn.functional.normalize(X - at, dim=-1) * look).sum(-1).clamp(-1, 1)))


def nearest_look(X, look, dist, F, D, s):
    """Smallest angle between ``look`` at the points and the look of a picture that shows them or looks through them, not from more than twice as far; 180 = nobody does."""
    best = torch.full((len(X),), 180.0, device="cuda")
    for _, at, j, e in shown(X, F, D, s["tol"], through=True):
        j = j[e < 2 * dist[j].clamp(min=s["close"])]
        best[j] = torch.minimum(best[j], angle(at, X[j], look[j]))
    return best


def faces(A):
    """Six looks of 90 degrees in the level frame (right, on, up): rotations camera -> world, the unit rays of their pixels in the world, and their slant."""
    F = []
    for f, u in (((0, 1, 0), (0, 0, 1)), ((1, 0, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1)), ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, 1, 0))):
        f, u = np.array(f, float), np.array(u, float)
        F.append(A @ np.stack([np.cross(f, u), u, -f], 1))
    R = torch.tensor(np.array(F), dtype=torch.float32, device="cuda")
    c = (torch.arange(N, device="cuda") + 0.5) / N * 2 - 1
    v, u = torch.meshgrid(c, c, indexing="ij")
    ray = torch.stack([u, -v, -torch.ones_like(u)], -1)
    return R, torch.nn.functional.normalize(torch.einsum("fij,hwj->fhwi", R, ray), dim=-1), ray.norm(dim=-1)


def thin(m, path, r):
    """Only the splats that can stand in the way near the walk: solid enough and not farther than r from it."""
    near = torch.zeros(len(m["means"]), dtype=torch.bool, device="cuda")
    for p in torch.tensor(path, dtype=torch.float32, device="cuda"):
        near |= (m["means"] - p).norm(dim=1) < r
    near &= m["solid"] > 0.1
    return {k: v[near] for k, v in m.items()}


def cubes(m, p, R, near):
    """Depth of the first surface in every pixel of the six faces from each of the places p: (n, 6, N, N)."""
    M = torch.eye(4, device="cuda").repeat(6 * len(p), 1, 1)
    M[:, :3, :3], M[:, :3, 3] = R.repeat(len(p), 1, 1), p.repeat_interleave(6, 0)
    return depth(m, M, (N / 2, N / 2, N / 2, N / 2), N, N, near).view(len(p), 6, N, N)


def toward(d, R, p, q, which=None):
    """Free way from p towards the points q: the distance the cube of p has in their direction. ``which`` picks a cube of d and a place of p for every q."""
    x = torch.einsum("fji,nj->nfi", R, q - (p if which is None else p[which]))                  # (n, face, xyz) in the camera of every face
    z = -x[..., 2]
    z = torch.where(torch.maximum(x[..., 0].abs(), x[..., 1].abs()) <= z * 1.0001, z, torch.zeros_like(z))
    f, row = z.argmax(1), torch.arange(len(q), device="cuda")
    x, z = x[row, f], z.amax(1).clamp(min=1e-9)
    u = ((x[:, 0] / z + 1) / 2 * N).clamp(0, N - 1).long()
    v = ((1 - x[:, 1] / z) / 2 * N).clamp(0, N - 1).long()
    return (d[f, v, u] if which is None else d[which, f, v, u]) * x.norm(dim=1) / z             # depth of the face -> distance along the ray


def places(m, s, R, levels=LEVELS):
    """The places round the walk that a visitor can reach: (n, 3) in the world, how far aside of the walk, cubes, size of the grid, level of each.
    The height of the eye has the full grid, every other level every second place of it, shifted from level to level."""
    P, st = s["path"], s["step"]
    lo, hi = P[:, :2].min(0) - s["reach"], P[:, :2].max(0) + s["reach"]
    ij = np.stack(np.meshgrid(*(np.arange(int(np.ceil((hi[a] + st - lo[a]) / st))) for a in (0, 1)), indexing="ij"), -1).reshape(-1, 2)
    g = lo + ij * st
    a, b = (P[:-1], P[1:]) if len(P) > 1 else (P, P)           # the nearest point of the walk gives the height of the eye and the distance aside
    ab = (b - a)[:, :2]
    t = np.clip(((g[:, None] - a[None, :, :2]) * ab).sum(2) / np.maximum((ab ** 2).sum(1), 1e-12), 0, 1)
    c = a[None] + t[..., None] * (b - a)[None]
    d = np.linalg.norm(c[..., :2] - g[:, None], axis=2)
    i = d.argmin(1)
    aside, z = d[np.arange(len(g)), i], c[np.arange(len(g)), i, 2]
    keep = aside <= s["reach"] * 1.001                         # the outermost row lies exactly there; rounding must not decide about it
    rows = [np.concatenate([P, np.zeros((len(P), 2))], 1)]
    for l in (0, *levels):
        k = keep & ((ij[:, 0] % 2 == l % 2) & (ij[:, 1] % 2 == l // 2 % 2) if l else True)
        rows.append(np.stack([g[k, 0], g[k, 1], z[k] + l * st, aside[k], np.full(k.sum(), l)], 1))
    G = np.concatenate(rows)
    aside, level = G[:, 3], G[:, 4].astype(int)
    X, eye = torch.tensor(G[:, :3] @ s["A"].T, dtype=torch.float32, device="cuda"), torch.tensor(level == 0, device="cuda")
    todo = torch.ones(len(G), dtype=torch.bool, device="cuda")
    todo[:len(P)] = False
    front, got = list(range(len(P))), {}
    many = int(np.clip(6e6 / max(len(m["means"]), 1), 1, 32))
    while front:                                               # from the walk outwards, only where the way is free; a handful of places at a time
        now, front = front[:many], front[many:]
        C = cubes(m, X[now], R, 0.02 * s["reach"])
        near = C.flatten(1).kthvalue(int(0.02 * 6 * N * N), dim=1).values
        go = (near >= s["clear"]) | (torch.tensor(now, device="cuda") < len(P))                 # else it stands in a thing: no place, no way through
        for i in go.nonzero()[:, 0].tolist():
            got[now[i]] = C[i].cpu()
        near = torch.where(eye[now][:, None] & eye, 1.6 * st, 2.3 * st)                       # neighbours on the full grid, and across levels
        w, x = ((torch.cdist(X[now], X) < near) & todo & go[:, None]).nonzero(as_tuple=True)
        if len(x):
            free = toward(C, R, X[now], X[x], w) > (X[x] - X[now][w]).norm(dim=1) + 0.5 * s["clear"]
            new = x[free].unique()
            todo[new] = False
            front += new.tolist()
    n = sorted(x for x in got if x >= len(P)) or sorted(got)
    return X[n], aside[n], torch.stack([got[x] for x in n]), len(G) - len(P), level[n]


def shares(ang):
    return dict(over_15=float((ang > 15).mean()), over_30=float((ang > 30).mean()), over_45=float((ang > 45).mean()), never=float((ang > 179).mean()))


def run(scene, model, out, reach=None, levels=LEVELS):
    t, out = time.time(), Path(out)
    F, D = frames(scene)
    s = measure(F, D, reach)
    A, P = s["A"], s["path"]
    print(f"{s['pictures']} known pictures, {s['walk']} of them the walk; up from {s['up_from']}; reach {s['reach']:.4g} ({s['reach_from']})")
    m = thin(load(model), P @ A.T, s["reach"] + 2 * s["far"])
    R, ray, slant = faces(A)
    print(f"{len(m['means'])} splats near the walk, {time.time() - t:.0f} s", flush=True)
    at, aside, C, grid, level = places(m, s, R, levels)
    dist = C.cuda() * slant                                    # (place, face, h, w)
    n = ((dist < s["far"]) & ((ray @ torch.tensor(A[:, 2], dtype=torch.float32, device="cuda")).abs() < 0.8)).nonzero()      # not straight up or down
    if not len(n):
        from scene_io import die
        die("no surface of the model lies near the walk; is scene.ply in the coordinates of this scene folder?")
    if len(n) > LOOKS:
        n = n[torch.randperm(len(n), generator=torch.Generator("cuda").manual_seed(0), device="cuda")[:LOOKS]]
    look, e = ray[n[:, 1], n[:, 2], n[:, 3]], dist[n[:, 0], n[:, 1], n[:, 2], n[:, 3]]
    X = at[n[:, 0]] + look * e[:, None]
    print(f"{len(at)} of {grid} places can be reached; {len(X)} looks at surfaces; {time.time() - t:.0f} s", flush=True)
    ang = nearest_look(X, look, e, F, D, s)
    X, look, e, ang, n = (x.cpu().numpy() for x in (X, look, e, ang, n[:, 0]))
    side, lev = aside[n].astype(np.float32), level[n]
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out / "blind.npz", X=X, look=look, dist=e, ang=ang, aside=side, level=lev)
    np.savez(out / "air.npz", at=at.cpu().numpy(), aside=aside, C=C.numpy(), level=level)
    rows, high = [], []
    print("near surfaces seen from a side nobody has shown:  over 15 / 30 / 45 degrees / never seen")
    for lo, hi in ((0, .15), (.15, .4), (.4, .7), (.7, 1.01)):
        g = ang[(side >= lo * s["reach"]) & (side < hi * s["reach"]) & (lev == 0)]
        if len(g):
            rows.append(dict(aside=[lo * s["reach"], hi * s["reach"]], **shares(g)))
            print(f"  {lo * s['reach']:.2g}-{hi * s['reach']:.2g} aside: " + " / ".join(f"{100 * x:.0f} %" for x in shares(g).values()))
    if levels:
        print("the same by height of the visitor against the eye:")
        for l in sorted(set(lev.tolist())):
            high.append(dict(level=l, above=l * s["step"], places=int((level == l).sum()), **shares(ang[lev == l])))
            print(f"  {l * s['step']:+.2g} ({high[-1]['places']} places): " + " / ".join(f"{100 * x:.0f} %" for x in shares(ang[lev == l]).values()))
    rep = dict(places=len(at), looks=len(X), rows=rows, levels=high, scale={k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in s.items()})
    (out / "blind.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    chart(out / "blind.jpg", s, X @ A, ang)
    print(f"done {time.time() - t:.0f} s; look at {out / 'blind.jpg'}; next: python scripts/scene/growth/plan_growth.py {out}")
    return rep


def frame_of_map(s):
    """Low corner, high corner and pixels per scene unit of the map from above."""
    lo = s["path"][:, :2].min(0) - s["reach"] - s["far"]
    hi = s["path"][:, :2].max(0) + s["reach"] + s["far"]
    return lo, hi, 1000 / (hi - lo).max()


def chart(path, s, X, ang):
    lo, hi, k = frame_of_map(s)
    W, H = (((hi - lo) * k).astype(int) + 1).tolist()
    low = np.percentile(X[:, 2], 25)                           # the floor would hide the things
    g = X[:, 2] > min(low, s["path"][:, 2].min() - 0.05 * s["reach"])
    x, y = ((X[g, 0] - lo[0]) * k).astype(int).clip(0, W - 1), ((hi[1] - X[g, 1]) * k).astype(int).clip(0, H - 1)
    n, b = np.zeros((H, W)), np.zeros((H, W))
    np.add.at(n, (y, x), 1)
    np.add.at(b, (y, x), ang[g] > 30)
    q = b / np.maximum(n, 1)
    im = Image.fromarray((np.stack([40 + 215 * q, 200 - 160 * q, 60 + 0 * q], -1) * np.minimum(n / 4, 1)[..., None]).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    P = [((p[0] - lo[0]) * k, (hi[1] - p[1]) * k) for p in s["path"]]
    dr.line(P, fill=(255, 200, 60), width=2)
    for i, p in enumerate(P):
        dr.text(p, str(i + 1), fill=(255, 255, 255), font=FONT)
    im.save(path, quality=90)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--model", type=Path, required=True, help="the trained splats of this scene, .ply")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--reach", type=float, help="how far a visitor may leave the walk, in scene units (default: measured, see scene_scale.py)")
    ap.add_argument("--flat", action="store_true", help="visitors at the height of the eye only")
    a = ap.parse_args(argv)
    run(a.scene, a.model, a.out, a.reach, () if a.flat else LEVELS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
