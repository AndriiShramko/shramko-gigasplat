"""S13e: the agreement check, made for the jungle. Free work: local files only, no API calls.

Why: the S13c gate kept 3 of 8 views although the accepted points visibly sit on R2-2..R2-4. His own frames scored
34-58 % contradictions against a 68 % threshold, so the gate sat in the noise. Two weak spots: a voxel counted as solid
on hits alone (a canopy voxel hit from one side is see-through leaves from another, so "through" vetoes piled up in
foliage), and a view could be judged on a few per cent of its depth (R2-2: 9 %).

The check now:
1. Solidity evidence. Every accepted frame adds, per voxel, the rays that end in it (hits) and the rays that pass
   through it (passes; his NaN depth = far, as the walk was fused; a World Labs NaN is no information). A voxel is solid
   when hits / (hits + passes) >= s_solid. Only solid voxels veto a ray that crosses them ("through"); a surface point
   in a solid voxel agrees; a point that an accepted frame looks past (its depth map, within max(10 %, 1.4 m)) or that
   sits in a voxel passed >= 3 times and never hit contradicts, unless its voxel is solid.
2. Minimum evidence. Decide on depth only when agree + contradict covers at least e_min of the frame. Below it the view
   is new content, kept unless its known part disagrees with the accepted points reprojected into it (edge correlation
   of luminance, plus the colour difference, measured on the pixels the accepted points cover).
3. Calibration on all 17 of his frames, leave-one-out (counts are additive: frame i's own counts are subtracted, and
   its depth map is left out). All must pass; three controls of each frame must fail: depth x 1.15, the pose shifted
   1 m sideways, the pose yawed 10 degrees.

Stages: calibrate, judge (rounds 1..N with the calibrated check; writes check.json and <view>-check.npy per round).
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image, ImageFilter

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import growth_round1 as r1  # noqa: E402
from growth_round1 import BASE, CASE, S, gp, memguard, read_depth  # noqa: E402

OUT = BASE / "check"
STRIDE = 4  # rays of a judged frame: every 4th pixel (180 x 320)
SOLID_LEVELS = (0.15, 0.25, 0.35, 0.5, 0.65)
FREE_PASSES = 3
CW, CH = 320, 180  # colour / edge comparison size
RNG = np.random.default_rng(13)


# --------------------------------------------------------------------------------------------- evidence counts
def counts(G, O, D, t_end, hit):
    """Sparse per-voxel counts of one frame: rays ending in a voxel (hits) and rays passing through it (passes,
    each ray counted once per voxel)."""
    ts = np.arange(0.5 * G.vox, float(t_end.max()) if len(t_end) else 1.0, 0.5 * G.vox)
    acc = []
    for a in range(0, len(O), 1024):
        o, d, te = O[a:a + 1024], D[a:a + 1024], t_end[a:a + 1024]
        q = np.floor((o[:, None, :] + d[:, None, :] * ts[None, :, None] - G.lo) / G.vox).astype(np.int64)
        ok = np.all((q >= 0) & (q < G.shape), 2) & (ts[None, :] < te[:, None] - 0.5 * G.vox)
        lin = np.where(ok, (q[..., 0] * G.shape[1] + q[..., 1]) * G.shape[2] + q[..., 2], -1)
        new = np.ones(lin.shape, bool)
        new[:, 1:] = lin[:, 1:] != lin[:, :-1]
        acc.append(lin[ok & new])
    pl, pc = np.unique(np.concatenate(acc), return_counts=True) if acc else (np.zeros(0, np.int64),) * 2
    qh = G.ijk(O[hit] + D[hit] * t_end[hit, None])
    okh = G.inside(qh)
    hl, hc = np.unique(G.lin(qh[okh]), return_counts=True)
    return hl, hc, pl, pc


def max_along(G, val, O, d, t_stop):
    """Largest ``val`` of the voxels a ray crosses before ``t_stop`` (samples every half voxel)."""
    out = np.zeros(len(O), np.float32)
    if not len(O):
        return out
    ts = np.arange(0.5 * G.vox, max(float(t_stop.max()), G.vox), 0.5 * G.vox)
    for a in range(0, len(O), 1024):
        o, dd, te = O[a:a + 1024], d[a:a + 1024], t_stop[a:a + 1024]
        q = np.floor((o[:, None, :] + dd[:, None, :] * ts[None, :, None] - G.lo) / G.vox).astype(np.int64)
        ok = np.all((q >= 0) & (q < G.shape), 2) & (ts[None, :] < te[:, None])
        lin = np.where(ok, (q[..., 0] * G.shape[1] + q[..., 1]) * G.shape[2] + q[..., 2], 0)
        out[a:a + 1024] = np.where(ok, val[lin], 0).max(1)
    return out


def his_counts(G):
    """Per frame of his walk, the same rays as the fused world (stride 8; NaN depth = far, like the world)."""
    fn = OUT / "his_counts.npz"
    if fn.exists():
        z = np.load(fn)
        return {int(k[2:]): (z[f"hl{k[2:]}"], z[f"hc{k[2:]}"], z[f"pl{k[2:]}"], z[f"pc{k[2:]}"])
                for k in z.files if k.startswith("hl")}
    out = {}
    for c in gp.load_trunk("web2", CASE):
        O, Dr, rng, conf = gp.trunk_rays(c)
        far = ~np.isfinite(rng) | ~G.inside(G.ijk(O + Dr * np.nan_to_num(rng, nan=0)[:, None]))
        use = far | (conf >= gp.CONF_MIN)
        t_end = np.where(far, S["t_far"], np.nan_to_num(rng, nan=S["t_far"]))
        out[int(c["n"])] = counts(G, O[use], Dr[use], t_end[use], ~far[use])
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(fn, **{f"{k}{n:03d}": a for n, c in out.items() for k, a in zip(("hl", "hc", "pl", "pc"), c)})
    return out


def view_counts(G, v):
    """A kept World Labs view: only rays with depth and confidence count (its NaN carries no information)."""
    O, d, rng, valid, _ = r1.view_rays(v["src"], v["rec"], v["c2w"], stride=8)
    return counts(G, O[valid], d[valid], rng[valid], np.ones(int(valid.sum()), bool))


class Evidence:
    def __init__(self, G, parts):
        self.G = G
        self.parts = dict(parts)
        self.H = np.zeros(G.n, np.int32)
        self.P = np.zeros(G.n, np.int32)
        for c in self.parts.values():
            self._add(c, 1)

    def _add(self, c, sign):
        hl, hc, pl, pc = c
        self.H[hl] += sign * hc.astype(np.int32)
        self.P[pl] += sign * pc.astype(np.int32)

    def without(self, key):
        e = Evidence.__new__(Evidence)
        e.G, e.parts, e.H, e.P = self.G, {k: v for k, v in self.parts.items() if k != key}, self.H.copy(), self.P.copy()
        e._add(self.parts[key], -1)
        return e

    def ratio(self):
        """hits / (hits + passes); 0 where nothing ended in the voxel."""
        return np.where(self.H > 0, self.H / np.maximum(self.H + self.P, 1), 0).astype(np.float32)


# --------------------------------------------------------------------------------------------- one frame
def rays(depth, conf, c2w, intr, stride=STRIDE):
    H, W = depth.shape
    vv, uu = np.mgrid[stride // 2:H:stride, stride // 2:W:stride]
    d = np.stack([(uu + 0.5 - intr["cx"]) / intr["fx"], -(vv + 0.5 - intr["cy"]) / intr["fy"], -np.ones(uu.shape)],
                 -1).reshape(-1, 3)
    zd, cf = depth[vv, uu].reshape(-1), conf[vv, uu].reshape(-1)
    rng = zd * np.linalg.norm(d, axis=1)
    d = d / np.linalg.norm(d, axis=1, keepdims=True) @ c2w[:3, :3].T
    valid = np.isfinite(rng) & (rng > 0) & (cf >= gp.CONF_MIN)
    return np.repeat(c2w[None, :3, 3], len(d), 0), d, rng, valid, vv.shape


def seen(X, ref, exclude):
    """Per point: some reference depth map looks past it (thru) / sees that surface (same), max(10 %, 1.4 m)."""
    thru = np.zeros(len(X), bool)
    same = np.zeros(len(X), bool)
    for n, (dh, cw, intr) in ref.items():
        if n in exclude:
            continue
        u, v, z = r1.project(X, cw, intr)
        ins = np.isfinite(u) & (u >= 0) & (u < dh.shape[1]) & (v >= 0) & (v < dh.shape[0]) & (z > 0.5)
        zz = np.full(len(X), np.nan)
        zz[ins] = dh[v[ins].astype(int), u[ins].astype(int)]
        tol = np.maximum(r1.SEEN_TOL[0] * z, r1.SEEN_TOL[1])
        ok = np.isfinite(zz)
        thru |= ok & (zz > z + tol)
        same |= ok & (np.abs(zz - z) <= tol)
    return thru, same


class Judged:
    """The geometry of one frame against the accepted frames; classes per s_solid on demand."""

    def __init__(self, G, ev, O, d, rng, valid, shape, ref, exclude):
        self.G, self.ev, self.shape = G, ev, shape
        self.v = np.flatnonzero(valid)
        self.n_all = len(valid)
        self.O, self.d, self.rng = O[self.v], d[self.v], rng[self.v]
        X = self.O + self.d * self.rng[:, None]
        q = G.ijk(X)
        self.ins = G.inside(q)
        self.lin = np.where(self.ins, G.lin(np.where(self.ins[:, None], q, 0)), 0)
        self.thru, self.same = seen(X, ref, exclude)
        self.free_vox = self.ins & (ev.P[self.lin] >= FREE_PASSES) & (ev.H[self.lin] == 0)
        r = ev.ratio()
        self.end_ratio = np.where(self.ins, r[self.lin], 0)
        self.path_ratio = max_along(G, r, self.O, self.d, self.rng - 1.5 * G.vox)

    def classes(self, s_solid):
        """1 agree, 2 contradict (free), 3 contradict (through a solid voxel), 4 new, 0 no depth; grid shape."""
        cls = np.zeros(self.n_all, np.int8)
        if not len(self.v):
            return cls.reshape(self.shape)
        through = self.path_ratio >= s_solid
        sx = self.end_ratio >= s_solid
        c = np.where(through, 3, np.where((self.thru | self.free_vox) & ~sx, 2, np.where(self.same | sx, 1, 4)))
        cls[self.v] = c
        return cls.reshape(self.shape)


def shares(cls):
    n = cls.size
    k = [int((cls == i).sum()) for i in range(5)]
    val = max(n - k[0], 1)
    known = k[1] + k[2] + k[3]
    return dict(valid_px=(n - k[0]) / n, agree=k[1] / val, contra_free=k[2] / val, contra_through=k[3] / val,
                contradict=(k[2] + k[3]) / val, new=k[4] / val, checked_share=known / n,
                contra_ratio=(k[2] + k[3]) / known if known else float("nan"))


def lum(a):
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def ncc(a, b, m):
    if m.sum() < 50:
        return float("nan")
    x, y = a[m] - a[m].mean(), b[m] - b[m].mean()
    den = math.sqrt(float((x * x).sum() * (y * y).sum()))
    return float((x * y).sum() / den) if den > 0 else float("nan")


def colour(img, c2w, fx, pts):
    """The frame against the accepted points reprojected into it (z-buffer with footprints), on the covered pixels:
    edge correlation (gradient magnitude of the blurred luminance), luminance correlation, median colour difference."""
    P, C, F = pts
    dk, rgbk, _ = r1.zbuffer(P, c2w[:3, :3], c2w[:3, 3], fx, CW, CH, C, F)
    kn = np.isfinite(dk)
    im = np.asarray(img.resize((CW, CH), Image.BILINEAR), np.float64)
    blur = lambda a: np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(1)),
                                np.float64)
    ya, yb = blur(lum(im)), blur(lum(rgbk.astype(np.float64)))
    ga, gb = np.hypot(*np.gradient(ya)), np.hypot(*np.gradient(yb))
    pad = np.pad(kn, 2)
    ker = np.ones_like(kn)
    for dy in range(5):
        for dx in range(5):
            ker &= pad[dy:dy + CH, dx:dx + CW]
    return dict(edge_ncc=ncc(ga, gb, ker), lum_ncc=ncc(ya, yb, kn), known_px=float(kn.mean()),
                colour_diff=float(np.median(np.abs(im[kn] - rgbk[kn]).mean(1))) if kn.any() else float("nan"))


# --------------------------------------------------------------------------------------------- calibration
def yaw(c2w, deg):
    a = math.radians(deg)
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    m = c2w.copy()
    m[:3, :3] = Rz @ c2w[:3, :3]
    return m


def shift(c2w, metres):
    m = c2w.copy()
    m[:3, 3] = c2w[:3, 3] + metres * c2w[:3, 0]
    return m


CONTROLS = (("x1.15", lambda dp, cw: (dp * 1.15, cw)), ("shift 1 m", lambda dp, cw: (dp, shift(cw, 1.0))),
            ("yaw 10°", lambda dp, cw: (dp, yaw(cw, 10.0))))


# The probes are as far from the pose as the controls are from the truth: a frame is locked when moving it by a
# control's error (depth x 1.15, 1 m sideways, 10 degrees of yaw) makes it fit worse. It tolerates up to about half
# of each control; a control fails because one of its probes lands back on the truth. A first run with probes at
# x 1.08 / 0.5 m / 5 degrees (calibration-p08.json, check-p08.json) passed his 16 too but dropped R1-1, whose
# depth is ~8 % short of the accepted world while its edges line up.
PROBES = (("own", 1.0, 0.0, 0.0), ("d+", 1.15, 0.0, 0.0), ("d-", 1 / 1.15, 0.0, 0.0), ("s+", 1.0, 1.0, 0.0),
          ("s-", 1.0, -1.0, 0.0), ("y+", 1.0, 0.0, 10.0), ("y-", 1.0, 0.0, -10.0))
COLOUR_PROBES = ("own", "s+", "s-", "y+", "y-")


def measure(G, ev, ref, exclude, dp, cf, c2w, intr, img, pts):
    """A frame at its pose and at six probes around it (depth x 1.15^+-1, 1 m sideways, 10 degrees of yaw): the
    class grid per solid level and the colour / edge agreement with the accepted points."""
    out = {}
    for name, k, sh, yw in PROBES:
        c = yaw(shift(c2w, sh), yw)
        O, d, rng, valid, shp = rays(dp * k, cf, c, intr)
        j = Judged(G, ev, O, d, rng, valid, shp, ref, exclude)
        out[name] = dict(cls={ls: j.classes(ls) for ls in SOLID_LEVELS},
                         colour=colour(img, c, float(intr["fx"]), pts) if name in COLOUR_PROBES else None)
    return out


def features(m, ls, win=None):
    """Depth: contradiction ratio at the pose (D) and how much better it is than the best probe (dD > 0: the pose is
    the local minimum); colour: edge correlation at the pose (E) and its lead over the best shifted / yawed probe."""
    def ratio(cls):
        c = cls if win is None else cls[win]
        known = int(np.isin(c, (1, 2, 3)).sum())
        return (float(np.isin(c, (2, 3)).sum() / known) if known else float("nan")), known / cls.size
    D, share = ratio(m["own"]["cls"][ls])
    Dp = [ratio(m[p]["cls"][ls])[0] for p, *_ in PROBES[1:]]
    f = dict(D=D, checked_share=share, dD=float(np.nanmin(Dp) - D) if np.isfinite(Dp).any() else float("nan"),
             best_depth_probe=PROBES[1 + int(np.nanargmin(Dp))][0] if np.isfinite(Dp).any() else None,
             D_probes={p: d for (p, *_), d in zip(PROBES[1:], Dp)})
    if win is None and m["own"]["colour"] is not None:
        E = m["own"]["colour"]["edge_ncc"]
        Ep = [m[p]["colour"]["edge_ncc"] for p in COLOUR_PROBES[1:]]
        f.update(E=E, dE=float(E - np.nanmax(Ep)) if np.isfinite(Ep).any() else float("nan"),
                 L=m["own"]["colour"]["lum_ncc"], cover=m["own"]["colour"]["known_px"],
                 colour_diff=m["own"]["colour"]["colour_diff"])
    return f


def windows(shape, n=120, seed=13):
    """Random 16:9 sub-windows of the ray grid (3-60 % of the frame), the same for every frame."""
    rng = np.random.default_rng(seed)
    h, w = shape
    out = []
    for _ in range(n):
        a = rng.uniform(0.03, 0.6)
        ww, hh = max(4, int(w * math.sqrt(a))), max(3, int(h * math.sqrt(a)))
        x0, y0 = rng.integers(0, w - ww + 1), rng.integers(0, h - hh + 1)
        out.append((slice(y0, y0 + hh), slice(x0, x0 + ww)))
    return out


def raw_path(drop=()):
    return OUT / ("calibration_raw" + "".join(f"-no{n:03d}" for n in sorted(drop)) + ".pkl")


def stage_measure(drop=()):
    """Leave-one-out on all 17 of his frames: each frame against the other 16 (evidence counts, depth maps and points
    without it), at its pose and as three controls (depth x 1.15, 1 m sideways, 10 degrees of yaw), each with probes.
    ``drop``: frames of his left out of the evidence for every frame (a frame the check itself rejects)."""
    memguard.require_free("check calibration")
    G, z = r1.load_world()
    hc = his_counts(G)
    ev_all = Evidence(G, {k: v for k, v in hc.items() if k not in drop})
    ref = {k: v for k, v in r1.his_depths().items() if k not in drop}
    man = {int(pathlib.Path(m["imageAsset"]["localPath"]).stem): m for m in r1.manifest()}
    Pa, Ca, Fa, Na = r1.known_points(exclude=drop)
    meas = {}
    for n in sorted(man):
        m = man[n]
        dh = read_depth(r1.WEB2 / m["depth"]["depthAsset"]["localPath"]).astype(np.float64)
        cf = gp.scalar_image(r1.WEB2 / m["depth"]["confidenceAsset"]["localPath"])
        cw = np.load(CASE / "frames_np" / f"{n:03d}.npz")["c2w"]
        img = Image.open(r1.WEB2 / m["imageAsset"]["localPath"]).convert("RGB")
        ev = ev_all.without(n) if n in ev_all.parts else ev_all
        keep = Na != n
        for name, f in (("his", lambda dp, c: (dp, c)),) + CONTROLS:
            dp, c = f(dh, cw)
            meas[(n, name)] = measure(G, ev, ref, {n}, dp, cf, c, m["camera"]["intrinsics"], img,
                                      (Pa[keep], Ca[keep], Fa[keep]))
            ft = features(meas[(n, name)], 0.35)
            print(f"{n:03d} {name:9s} D {ft['D'] * 100:3.0f} % dD {ft['dD'] * 100:+4.0f}  E {ft['E']:+.2f} dE "
                  f"{ft['dE']:+.2f}  cover {ft['cover']:.2f} checked {ft['checked_share']:.2f}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    import pickle
    with open(raw_path(drop), "wb") as fh:
        pickle.dump(meas, fh)
    return meas


C_MIN = 0.05  # the accepted points must cover >= 5 % of a frame before its edges are compared
D_MARGIN = 0.10  # the absolute contradiction ceiling sits this far above the worst passing frame of his


def decide(f, cal):
    """Keep / drop from the features of one frame; returns (kept, reason)."""
    why = []
    ok = True
    if f["checked_share"] >= cal["e_min"] and np.isfinite(f["D"]):
        if f["dD"] <= cal["dD_min"]:
            ok = False
            why.append(f"depth not locked to the accepted world (dD {f['dD'] * 100:+.0f})")
        if f["D"] > cal["D_max"]:
            ok = False
            why.append(f"contradicts {f['D'] * 100:.0f} % > {cal['D_max'] * 100:.0f} %")
        mode = "depth"
    else:
        mode = "new content"
    if f.get("cover", 0) >= C_MIN and np.isfinite(f.get("dE", float("nan"))):
        if f["dE"] <= cal["dE_min"]:
            ok = False
            why.append(f"edges not locked (dE {f['dE']:+.2f})")
    elif mode == "new content":
        why.append("nothing accepted to compare")
    return ok, mode, "; ".join(why) or "locked"


def stage_fit(drop=()):
    """Choose the solid level, the lock thresholds and the minimum evidence share from the leave-one-out measurements
    (frames in ``drop`` are left out of the evidence and of the fit, and still judged); write calibration.json."""
    import pickle
    with open(raw_path(drop), "rb") as fh:
        meas = pickle.load(fh)
    frames = sorted({n for n, _ in meas})
    fit = [n for n in frames if n not in drop]
    ctl = [c for c, _ in CONTROLS]
    best = None
    for ls in SOLID_LEVELS:
        F = {k: features(m, ls) for k, m in meas.items()}
        g_dd = min(F[(n, "his")]["dD"] for n in fit)
        c_dd = max(F[(n, "x1.15")]["dD"] for n in fit)
        g_de = min(F[(n, "his")]["dE"] for n in fit)
        c_de = max(F[(n, c)]["dE"] for n in fit for c in ("shift 1 m", "yaw 10°"))
        print(f"solid >= {ls:.2f}: depth lock dD his worst {g_dd * 100:+.0f} vs x1.15 best {c_dd * 100:+.0f}; edge lock "
              f"dE his worst {g_de:+.2f} vs shift / yaw best {c_de:+.2f}")
        if best is None or g_dd - c_dd > best["gap"]:
            best = dict(s_solid=ls, F=F, g_dd=g_dd, c_dd=c_dd, g_de=g_de, c_de=c_de, gap=g_dd - c_dd)
    ls, F = best["s_solid"], best["F"]
    cal = dict(s_solid=ls, dD_min=(best["g_dd"] + best["c_dd"]) / 2, dE_min=(best["g_de"] + best["c_de"]) / 2,
               D_max=max(F[(n, "his")]["D"] for n in fit) + D_MARGIN, c_min=C_MIN, e_min=0.0, dropped_his=list(drop))
    # minimum evidence: the depth decision on sub-windows (3-60 % of the frame) of his frames and of the controls
    pairs = []
    for (n, case), m in meas.items():
        if n not in fit:
            continue
        for w in windows(m["own"]["cls"][ls].shape):
            f = features(m, ls, w)
            if not (np.isfinite(f["D"]) and np.isfinite(f["dD"])):
                continue
            ok = f["dD"] > cal["dD_min"] and f["D"] <= cal["D_max"]
            pairs.append((f["checked_share"], ok, ctl.index(case) + 1 if case in ctl else 0))
    pairs = np.array(pairs, float)
    bins = {}
    for lo in np.arange(0.0, 0.40, 0.05):
        sel = (pairs[:, 0] >= lo) & (pairs[:, 0] < (lo + 0.05 if lo < 0.35 else 1.0))
        his = sel & (pairs[:, 2] == 0)
        bins[round(float(lo), 2)] = dict(his_pass=float(pairs[his, 1].mean()) if his.any() else None,
                                         controls_fail={c: float(1 - pairs[sel & (pairs[:, 2] == k + 1), 1].mean())
                                                        for k, c in enumerate(ctl) if (sel & (pairs[:, 2] == k + 1)).any()},
                                         n=int(sel.sum()))
    def good(b):
        return b["his_pass"] is not None and b["his_pass"] >= 0.95 and min(b["controls_fail"].values()) >= 0.95
    e_min = next((lo for lo in sorted(bins) if all(good(bins[l2]) for l2 in bins if l2 >= lo)), 0.4)
    cal["e_min"] = e_min
    rows = []
    for (n, case), f in sorted(F.items()):
        kept, mode, why = decide(f, cal)
        rows.append(dict(frame=n, case=case, kept=kept, mode=mode, why=why,
                         **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in f.items()}))
    passed = {c: sum(r["kept"] for r in rows if r["case"] == c) for c in ["his"] + ctl}
    margins = dict(
        depth_lock=dict(threshold=cal["dD_min"], his_worst=best["g_dd"], x115_best=best["c_dd"],
                        margin=best["g_dd"] - cal["dD_min"]),
        edge_lock=dict(threshold=cal["dE_min"], his_worst=best["g_de"], shift_yaw_best=best["c_de"],
                       margin=best["g_de"] - cal["dE_min"]),
        ceiling=dict(D_max=cal["D_max"], his_worst=cal["D_max"] - D_MARGIN, margin=D_MARGIN),
        controls_failing_on=dict(
            {c: dict(depth=sum(1 for n in fit if F[(n, c)]["dD"] <= cal["dD_min"] or F[(n, c)]["D"] > cal["D_max"]),
                     edges=sum(1 for n in fit if F[(n, c)]["dE"] <= cal["dE_min"]), of=len(fit)) for c in ctl}))
    res = dict(cal, fit_frames=fit, passed=passed, margins=margins, evidence_bins=bins, probes=[p[0] for p in PROBES],
               rows=rows,
               rule="a frame is judged at its pose and at six probes (depth x 1.15^+-1, 1 m sideways, 10 degrees of "
                    "yaw: as far as the controls). Depth decides when agree + contradict covers >= e_min of the frame: the pose must be the "
                    "local minimum of contradictions (best probe minus pose > dD_min) and contradictions <= D_max. "
                    "Below e_min the frame is new content. Either way, when the accepted points cover >= c_min of it, "
                    "its edges must lock at the pose (edge correlation minus the best shifted / yawed probe > dE_min).")
    (OUT / "calibration.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    print(f"chosen solid >= {ls:.2f}; dD_min {cal['dD_min'] * 100:+.1f}, dE_min {cal['dE_min']:+.3f}, D_max "
          f"{cal['D_max'] * 100:.0f} %, e_min {e_min:.2f}")
    for lo, b in bins.items():
        print(f"  checked {lo:.2f}-{lo + 0.05:.2f}: his windows pass {b['his_pass']}, controls fail "
              f"{ {c: round(v, 2) for c, v in b['controls_fail'].items()} } (n {b['n']})")
    print(f"margins: {json.dumps(margins, default=lambda x: round(float(x), 3))}")
    print(f"passed: {passed} of {len(frames)} each (want his all, controls 0); fit on {fit}")
    for r in rows:
        if (r["case"] == "his") != r["kept"]:
            print(f"  wrong: {r['frame']:03d} {r['case']}: {r['why']}")
    return res


# --------------------------------------------------------------------------------------------- judging the rounds
def view_pts(v, stride=4):
    """A kept view's depth as coloured points with footprints (for the colour comparison and the overlay)."""
    O, d, rng, valid, _ = r1.view_rays(v["src"], v["rec"], v["c2w"], stride=stride)
    im = np.asarray(Image.open(v["image"]).convert("RGB"))
    vv, uu = np.mgrid[stride // 2:im.shape[0]:stride, stride // 2:im.shape[1]:stride]
    return (O[valid] + d[valid] * rng[valid, None], im[vv, uu].reshape(-1, 3)[valid],
            rng[valid] * stride / float(v["camera"]["intrinsics"]["fx"]))


def load_cal():
    return json.loads((OUT / "calibration.json").read_text(encoding="utf-8"))


def judge(n, src, views_before, cal=None):
    """Round n's returned views against his frames (minus the ones the calibration rejects) and the kept views of the
    earlier rounds. Writes <src>/free_agreement.json (the verdicts the round scripts read) and <view>-free.npy."""
    import growth_round_n as rn
    cal = cal or load_cal()
    ls = cal["s_solid"]
    drop = set(cal.get("dropped_his", []))
    G, z = r1.load_world()
    parts = {k: v for k, v in his_counts(G).items() if k not in drop}
    kept_before = [v for v in views_before if v["kept"] and v["depth"] is not None]
    for v in kept_before:
        parts[v["id"]] = view_counts(G, v)
    ev = Evidence(G, parts)
    ref = {k: v for k, v in rn.ref_depths(kept_before).items() if k not in drop}
    P, C, F, _ = r1.known_points(exclude=drop)
    extra = [view_pts(v) for v in kept_before]
    pts = (np.vstack([P] + [e[0] for e in extra]), np.vstack([C] + [e[1] for e in extra]),
           np.concatenate([F] + [e[2] for e in extra]))
    real = []
    meta = json.loads((src / "frames.json").read_text(encoding="utf-8"))
    for rec in meta["frames"]:
        c2w = r1.returned_c2w(rec)
        intr = rec["camera"]["intrinsics"]
        img = Image.open(src / rec["image"]).convert("RGB")
        H, W = int(intr["height"]), int(intr["width"])
        dp = read_depth(src / rec["depth"]).astype(np.float64) if rec.get("depth") else np.full((H, W), np.nan)
        cf = gp.scalar_image(src / rec["confidence"]) if rec.get("confidence") else np.ones(dp.shape)
        m = measure(G, ev, ref, (), dp, cf, c2w, intr, img, pts)
        f = features(m, ls)
        kept, mode, why = decide(f, cal)
        cls = m["own"]["cls"][ls]
        sh = shares(cls)
        np.save(src / f"{rec['name']}-free.npy", cls)
        real.append(dict(sh, name=rec["name"], verdict="agrees" if kept else "disagrees", mode=mode, why=why,
                         dD=f["dD"], best_depth_probe=f["best_depth_probe"], D_probes=f["D_probes"],
                         E=f.get("E"), dE=f.get("dE"), lum_ncc=f.get("L"), cover=f.get("cover"),
                         colour_diff=f.get("colour_diff"), checked_share_of_frame=f["checked_share"]))
        print(f"[round {n}] {rec['name']}: {'kept' if kept else 'DROPPED'} ({mode}): depth on {sh['valid_px'] * 100:.0f} % "
              f"of the frame, checked {f['checked_share'] * 100:.0f} % of the frame, contradictions "
              f"{sh['contra_ratio'] * 100:.0f} % (free {sh['contra_free'] * 100:.0f}, through "
              f"{sh['contra_through'] * 100:.0f} of the depth), dD {f['dD'] * 100:+.0f}; edges {f.get('E', float('nan')):+.2f} "
              f"(dE {f.get('dE', float('nan')):+.2f}) on {f.get('cover', 0) * 100:.0f} % covered; {why}", flush=True)
    res = dict(check="S13e", s_solid=ls, threshold=cal["D_max"], e_min=cal["e_min"], dD_min=cal["dD_min"],
               dE_min=cal["dE_min"], c_min=cal["c_min"], seen_tol=r1.SEEN_TOL, dropped_his=sorted(drop),
               known_frames=[str(k) for k in ref], fused_views=[v["id"] for v in kept_before], real=real,
               rule=cal["rule"], calibration=str(OUT / "calibration.json"))
    (src / "free_agreement.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    return res


def stage_judge(upto):
    """Re-judge rounds 1..upto in order (round k's accepted set uses the new verdicts of rounds < k). The S13c files are
    kept once as free_agreement_s13c.json and <view>-free_s13c.npy; check.json holds the old / new table."""
    import shutil
    import growth_round_n as rn
    memguard.require_free("re-judge")
    table = []
    for n in range(1, upto + 1):
        src = r1.round_dir(n)
        old_fa = src / "free_agreement_s13c.json"
        if not old_fa.exists():
            shutil.copy(src / "free_agreement.json", old_fa)
            for f in src.glob("*-free.npy"):
                shutil.copy(f, f.with_name(f.stem + "_s13c.npy"))
        old = {s["name"]: s for s in json.loads(old_fa.read_text(encoding="utf-8"))["real"]}
        before = rn.all_views(n - 1, rn.prev_srcs(n)) if n > 1 else []
        res = judge(n, src, before)
        for s in res["real"]:
            o = old[s["name"]]
            table.append(dict(view=s["name"], old=("kept" if o["verdict"] == "agrees" else "dropped"),
                              old_ratio=o["contra_ratio"], old_checked=o["valid_px"] * (o["agree"] + o["contradict"]),
                              new=("kept" if s["verdict"] == "agrees" else "dropped"), mode=s["mode"],
                              new_ratio=s["contra_ratio"], new_checked=s["checked_share_of_frame"], dD=s["dD"],
                              best_probe=s["best_depth_probe"], D_best_probe=(s["D_probes"] or {}).get(s["best_depth_probe"]),
                              lum=s["lum_ncc"],
                              E=s["E"], dE=s["dE"], cover=s["cover"], why=s["why"],
                              through=s["contra_through"], old_through=o["contra_through"]))
    (OUT / "check.json").write_text(json.dumps(table, indent=1, default=float), encoding="utf-8")
    print("| view | old verdict | old: contradictions, checked | new verdict | new: contradictions, checked | depth lock "
          "(best probe) | edges E (lead dE), luminance, covered | why |")
    print("|---|---|---|---|---|---|---|---|")
    for t in table:
        pr = (f"{t['dD'] * 100:+.0f} ({t['best_probe']} {t['D_best_probe'] * 100:.0f} %)"
              if t["best_probe"] and np.isfinite(t["dD"]) else "no depth to check")
        nr = f"{t['new_ratio'] * 100:.0f} %" if np.isfinite(t["new_ratio"]) else "-"
        print(f"| {t['view']} | {t['old']} | {t['old_ratio'] * 100:.0f} %, {t['old_checked'] * 100:.0f} % | **{t['new']}** "
              f"({t['mode']}) | {nr}, {t['new_checked'] * 100:.0f} % | {pr} | {t['E']:+.2f} ({t['dE']:+.2f}), "
              f"{t['lum']:+.2f}, {t['cover'] * 100:.0f} % | {t['why']} |")
    return table


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["measure", "fit", "judge"])
    ap.add_argument("--upto", type=int, default=2)
    ap.add_argument("--drop-his", type=int, nargs="*", default=[], help="frames of his left out of the evidence")
    a = ap.parse_args()
    if a.stage == "measure":
        stage_measure(tuple(a.drop_his))
    elif a.stage == "fit":
        stage_fit(tuple(a.drop_his))
    elif a.stage == "judge":
        stage_judge(a.upto)
