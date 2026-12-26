#!/usr/bin/env python3
"""One light for all pictures of a scene, held by the person's own photos.

  python scripts/scene/even/one_light.py SCENE --out light.json [--apply NEW_SCENE]

Every request of a generator paints the same place a little lighter, paler or with more haze. Averaged by the training this gives a visible frame round
the first photo. Here every added picture gets one gain and one shift per colour, solved for all pictures together from the points they share (the depth
says what is the same point). The person's own photos are never touched and hold the solution. Pairs are compared by mean and spread, both ways alike,
so pictures that disagree in fine drawing do not lose contrast. Only looks from a like distance are compared: in fog, dust or water a wall is paler from
far away, and that is the air, not the light.

--apply NEW_SCENE   a copy of the scene with the added pictures in the new light (carry_drawing.py takes light.json by itself)
--low, --high       a dark place (0.1 of white, or the darkest twentieth of a paler picture) stays above --low and below --high after the correction. Far from the
                    photos a solved shift goes on growing; without this limit crowns and trunks turn black.
--own ...           names of the person's own pictures, when views.json does not say it
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

sys.path.insert(0, str(Path(__file__).resolve().parent))
import even_io as even  # noqa: E402
from even_io import io  # noqa: E402

Q = 8                                                           # pictures are compared this many times smaller
POINTS, PULLS = 26_000, (0, 0.01, 0.04)                         # places looked at; pulls to the middle that are tried
SHARED = 120                                                    # two pictures are a pair when they share so many places
LIKE = 1.5                                                      # looks at one place are compared when their distances differ by less than so many times


def no_black(G, B, at=0.1, low=0.055, high=0.16):
    """Takes only that part of a correction (gains G, shifts B, one row a picture) which leaves a dark place between ``low`` and ``high``.
    ``at``: how light the dark place is before, one number or one for each picture; a place lighter than 0.1 may end as much lighter as 0.1 may."""
    at = np.maximum(np.broadcast_to(np.asarray(at, float), len(G)), 0.1)
    high = high * at / 0.1
    y = (at[:, None] * (G - 1) + B).mean(1)
    k = np.where(y < 0, np.minimum(1, (low - at) / np.minimum(y, -1e-6)), np.minimum(1, (high - at) / np.maximum(y, 1e-6)))[:, None]
    return 1 + k * (G - 1), k * B


def low_picture(scene, f):
    a = np.asarray(Image.open(Path(scene) / f["file_path"]).convert("RGB").resize((f["w"] // Q, f["h"] // Q), Image.BOX), np.float32) / 255
    return uniform_filter(a, (3, 3, 0), mode="nearest")


def small_depth(scene, f):
    d = even.raw_depth(scene, f)
    h, w = f["h"] // Q, f["w"] // Q
    return np.asarray(io.pick(d, w, h), np.float32)


def shared_points(F, L, Z, own, seed, device):
    """Places drawn from the depth of every picture and, for each picture, which of them it sees: V (seen), C (colour), far (depth)."""
    import torch
    rng = np.random.default_rng(seed)
    per = np.where(own, POINTS // 3 // max(own.sum(), 1), POINTS * 2 // 3 // max((~own).sum(), 1))
    P = []
    for i, f in enumerate(F):
        z = Z[i]
        v, u = np.nonzero(np.isfinite(z) & (z > 0) & (z <= np.nanquantile(z, 0.97)))
        if not len(v):
            continue
        k = rng.integers(0, len(v), per[i])
        v, u = v[k], u[k]
        z = z[v, u]
        p = np.stack([((u + 0.5) * Q - f["cx"]) / f["fl_x"] * z, -((v + 0.5) * Q - f["cy"]) / f["fl_y"] * z, -z], -1)
        M = f["M"].astype(np.float32)
        P.append(p @ M[:3, :3].T + M[:3, 3])
    if not P:
        io.die("no depth is known in any picture")
    P = np.concatenate(P)
    n = len(F)
    V, C, far = np.zeros((n, len(P)), bool), np.zeros((n, len(P), 3), np.float32), np.zeros((n, len(P)), np.float32)
    for i, f in enumerate(F):
        M = f["M"].astype(np.float32)
        r = (P - M[:3, 3]) @ M[:3, :3]
        z = -r[:, 2]
        g = z > 1e-3
        zz = np.where(g, z, 1)
        u = np.where(g, (r[:, 0] / zz * f["fl_x"] + f["cx"]) / Q, -9)
        v = np.where(g, (-r[:, 1] / zz * f["fl_y"] + f["cy"]) / Q, -9)
        h, w = Z[i].shape
        j = np.nonzero((u > 1) & (u < w - 1) & (v > 1) & (v < h - 1))[0]
        a, b = v[j].astype(int), u[j].astype(int)
        k = np.abs(Z[i][a, b] - z[j]) < 0.04 * z[j]
        j = j[k]
        V[i, j] = True
        C[i, j] = L[i][a[k], b[k]]
        far[i, j] = z[j]
    return V, C, far


def by_distance(V, far):
    """V cut into steps of distance, twice, half a step apart: two pictures that see a place in the same step see it through about as much air."""
    out = []
    for half in (0, 0.5):
        step = np.where(V, np.floor(np.log(np.maximum(far, 1e-6)) / np.log(LIKE) + half), np.inf)
        out += [step == s for s in np.unique(step[V])]
    return out


def solve(F, L, Z, own, seed=0, device="cpu"):
    """Gains and shifts for every pull of PULLS, and what was seen: (out, V, C, far), out = [(pull, G, B)]."""
    import torch
    n = len(F)
    V, C, far = shared_points(F, L, Z, own, seed, device)
    steps = by_distance(V, far)

    def together(x):
        s = 0
        for k in steps:
            v = torch.tensor(k, device=device, dtype=torch.float32)
            s = s + (v if x is None else v * torch.tensor(x, device=device, dtype=torch.float32)) @ v.T
        return s.cpu().numpy() / 2
    N = together(None)
    G, B = np.zeros((n, 3)), np.zeros((n, 3))
    I, J = np.nonzero(np.triu(N, 1) >= SHARED)
    keep = ~(own[I] & own[J])
    I, J = I[keep], J[keep]
    if not len(I):
        io.die("no two pictures share enough of the scene to compare their light")
    if alone := int((~own & ~np.isin(np.arange(n), np.r_[I, J])).sum()):
        print(f"{alone} added pictures share too little from a like distance with any other; they keep about the light of the middle")

    def sums(x):
        return together(x) / np.maximum(N, 1)
    free, m = np.cumsum(~own) - 1, int((~own).sum())

    def fit(pull, weight, t, hold):
        """t = x_i - x_j for the unknown x of added pictures; own photos have x = hold."""
        # A picture many steps away from the own photos would drift, so each one is also held (pull of its own weight) by the pictures that touch the own
        # photos. That middle is measured once without the pull: measured again and again it runs away by itself.
        ones = np.ones(len(I))
        mid, near, w = 0.0, np.unique(np.r_[J[own[I] & ~own[J]], I[own[J] & ~own[I]]]), weight
        for it in range(8):
            a, b, e = ~own[I], ~own[J], np.arange(len(I))
            rhs = t - np.where(a, 0, ones * hold) + np.where(b, 0, ones * hold)
            M = coo_matrix((np.r_[ones[a], -ones[b]] * np.r_[(w ** 0.5)[a], (w ** 0.5)[b]], (np.r_[e[a], e[b]], np.r_[free[I[a]], free[J[b]]])),
                           shape=(len(I), m)).tocsr()
            N2 = M.T @ M
            dg = N2.diagonal() * (pull if it > 1 else 0) + 1e-6
            x = spsolve((N2 + coo_matrix((dg, (range(m), range(m))), shape=(m, m))).tocsc(), M.T @ (rhs * w ** 0.5) + dg * mid)
            full = np.full(n, float(hold))
            full[~own] = x
            if it <= 1 and len(near):
                mid = float(np.median(full[near]))
            res = np.abs(ones * full[I] - ones * full[J] - t)
            s = max(np.median(res) * 1.5, 1e-4)
            w = weight / (1 + (res / s) ** 2)
        return full
    moments = [(sums(C[..., c]), sums(C[..., c] ** 2)) for c in range(3)]
    out = []
    for pull in PULLS:
        for c in range(3):
            m1, m2 = moments[c]
            sd = np.sqrt(np.maximum(m2 - m1 ** 2, 1e-6))
            w0 = np.sqrt(N[I, J]) * np.where(own[I] | own[J], 6, 1.0)
            G[:, c] = np.exp(fit(pull, w0, np.log(sd[J, I] / sd[I, J]), 0.0))
            B[:, c] = fit(pull, w0, G[J, c] * m1[J, I] - G[I, c] * m1[I, J], 0.0)
        out.append((pull, G.copy(), B.copy()))
    return out, V, C, far


def report(own, G, B, V, C, far, first=True):
    """Prints how the added pictures differ from the own photos at the same places; returns one number for how much is left."""
    D = C * G[:, None].astype(np.float32) + B[:, None].astype(np.float32)
    D[~V] = 0
    steps = by_distance(V, far)
    light = [(C[own] @ even.LIGHT * k[own]).sum(0) / np.maximum(k[own].sum(0), 1) for k in steps]                      # what the own photos show from that distance
    for nm, X in ((("before", C), ("after", D)) if first else (("after", D),)):
        r, dark, bright, near, away, contrast = [], [], [], [], [], []
        for i in np.nonzero(~own)[0]:
            both = [(np.nonzero(k[i] & k[own].any(0))[0], w) for k, w in zip(steps, light)]
            j, W = np.concatenate([a for a, _ in both]), np.concatenate([w[a] for a, w in both])
            if len(j) < SHARED:
                continue
            x = X[i, j] @ even.LIGHT
            e = (x - W) * 255
            r.append(np.median(e))
            dark.append(np.median(e[W <= np.quantile(W, 0.3)]))
            bright.append(np.median(e[W >= np.quantile(W, 0.9)]))
            q = np.quantile(far[i, j], [0.3, 0.7])
            near.append(np.median(e[far[i, j] <= q[0]]))
            away.append(np.median(e[far[i, j] >= q[1]]))
            contrast.append(x.std() / W.std())
        if not r:
            return 0.0
        print(f"{nm:6s}: {len(r)} pictures against the own photos: lighter by {np.median(r):5.1f} (middle 80 %: {np.quantile(r, .1):.1f} .. {np.quantile(r, .9):.1f}), "
              f"dark {np.median(dark):5.1f}, bright {np.median(bright):5.1f}, near {np.median(near):5.1f}, far {np.median(away):5.1f}, contrast {np.median(contrast):.2f}", flush=True)
        s = [X[V[:, p] & ~own, p] @ even.LIGHT * 255 for p in range(0, V.shape[1], 7) if (V[:, p] & ~own).sum() > 5]
        spread = float(np.median([a.std() for a in s])) if s else 0.0
        print(f"        spread of the light of one point between added pictures: {spread:.1f}", flush=True)
        left = abs(np.median(r)) + abs(np.median(dark)) / 2 + abs(np.median(bright)) / 2 + (np.quantile(r, .9) - np.quantile(r, .1)) / 4 + spread + 20 * abs(np.median(contrast) - 1)
    return float(left)


def fit_light(scene, own_names=(), low=0.055, high=0.16, device=None):
    """(frames, light): light[file_path] = {"gain": [3], "shift": [3]} for every entry of the scene; own photos get gain 1, shift 0."""
    if device is None:
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            io.die("this script needs torch")
    _, F = even.pictures(scene, own_names)
    even.need_own(F)
    own = np.array([f["walk"] for f in F])
    if own.all():
        io.die("this scene has only own pictures, there is nothing to bring into their light")
    L = [low_picture(scene, f) for f in F]
    dark = np.array([np.percentile(x.mean(-1), 5) for x in L])      # in a pale picture the darkest places are lighter than 0.1: judge those it has
    out, V, C, far = solve(F, L, [small_depth(scene, f) for f in F], own, device=device)
    best = None
    for pull, G, B in out:
        s = report(own, G, B, V, C, far, first=best is None)
        g = G[~own].mean(1)
        print(f"  pull {pull:.2f}: gain median {np.median(g):.2f} ({np.quantile(g, .02):.2f} .. {np.quantile(g, .98):.2f}), shift median {np.median(B[~own]) * 255:.1f} "
              f"({np.quantile(B[~own].mean(1) * 255, .02):.1f} .. {np.quantile(B[~own].mean(1) * 255, .98):.1f}), error {s:.1f}", flush=True)
        if best is None or s < best[0]:
            best = (s, pull, G, B)
    print(f"taken: pull {best[1]}; a dark place stays between {low:.3f} and {high:.3f}")
    G, B = no_black(best[2].clip(0.6, 1.7), best[3].clip(-0.3, 0.15), dark, low, high)
    G[own], B[own] = 1, 0
    return F, {n: {"gain": G[i].round(4).tolist(), "shift": B[i].round(4).tolist()} for i, f in enumerate(F) for n in f["names"]}


def apply_to_scene(scene, out, F, light):
    scene, out = Path(scene), Path(out)
    if out.resolve() == scene.resolve():
        io.die("--apply must be a new folder: the scene itself stays as it is")
    (out / "images_lit").mkdir(parents=True, exist_ok=True)
    new = {n: f"images_lit/{Path(n).stem}.jpg" for f in F if not f["walk"] for n in f["names"]}

    def write(f):
        x = np.asarray(Image.open(scene / f["file_path"]).convert("RGB"), np.float32) / 255
        y = Image.fromarray((even.apply_light(x, light[f["file_path"]]) * 255 + 0.5).astype(np.uint8))
        for n in f["names"]:
            y.save(out / new[n], quality=95, subsampling=0)

    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        list(pool.map(write, [f for f in F if not f["walk"]]))
    even.write_scene(scene, out, new)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="light.json: gain and shift of every picture")
    ap.add_argument("--apply", type=Path, help="also write a copy of the scene in the new light")
    ap.add_argument("--own", nargs="*", default=[])
    ap.add_argument("--low", type=float, default=0.055)
    ap.add_argument("--high", type=float, default=0.16)
    a = ap.parse_args(argv)
    F, light = fit_light(a.scene, a.own, a.low, a.high)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(light), encoding="utf-8")
    print(f"written: {a.out}")
    if a.apply:
        apply_to_scene(a.scene, a.apply, F, light)
        print(f"written: {a.apply}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
