"""S13 growth planner prototype: grow the scene out of the walked path, round by round, offline. No API calls.

Usage (from the worktree root, under the memory guard):
    python -m gigasplat.memguard --limit-gb 1.5 -- python -X utf8 scripts/proto/growth_proto.py \
        --web C:/dev/gigasplat-wt/web-import/work/web --out work/growth --stage all

Stages: world (occupancy from his 65 frames, stand-in world from the splats, self-checks) -> grow (rounds per reach
preset, simulated against the stand-in) -> show (PIL pictures with Russian captions). Design: docs/design/growth-planner.md.
Reads analysis_np/*.npz (light_prep.py: per-frame c2w in Blender axes, Z up, depth/conf/points at stride 4) and
splats/display_500k.spz. Writes work/growth/{world.npz, growth.json, views.npz, show/*.png}. Numpy and PIL only.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gigasplat import memguard  # noqa: E402
from gigasplat.geometry.spz import read_spz  # noqa: E402

UNK, FREE, OCC = 0, 1, 2
L_HIT, L_MISS = math.log(0.7 / 0.3), math.log(0.4 / 0.6)  # OctoMap defaults: p_hit 0.7, p_miss 0.4
L_MIN, L_MAX = math.log(0.1192 / 0.8808), math.log(0.971 / 0.029)  # OctoMap clamping 0.1192 / 0.971
CONF_MIN = 0.3
W_IMG, H_IMG = 1280, 720
PRESETS = {"tight": dict(side=15.0, up=5.0, down=5.0, sky=0),
           "normal": dict(side=30.0, up=10.0, down=10.0, sky=2),
           "wide": dict(side=60.0, up=20.0, down=20.0, sky=4)}
S = dict(vox=1.0, round_size=4, k_lo=0.35, k_hi=0.75, min_step=4.0, clearance=2.0, hfov=144.0, ctx_cap=11,
         min_gain=0.10, max_rounds=40, cand_rays=(32, 18), sim_rays=(96, 54), class_rays=(128, 72),
         agree_rel=0.01, agree_vox=2.0, agree_pass=0.5, sky_pitch=45.0, r_far=60.0, seeds=160,
         t_cand=120.0, t_far=400.0, credits_per_slot=40, refined=5000, refined_frames=512)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------------------------------------------------------
class Grid:
    def __init__(self, lo, shape, vox):
        self.lo, self.shape, self.vox = np.asarray(lo, float), np.asarray(shape, int), float(vox)
        self.n = int(np.prod(self.shape))

    def ijk(self, p):
        return np.floor((p - self.lo) / self.vox).astype(np.int64)

    def inside(self, q):
        return np.all((q >= 0) & (q < self.shape), -1)

    def lin(self, q):
        return (q[..., 0] * self.shape[1] + q[..., 1]) * self.shape[2] + q[..., 2]

    def centre(self, lin):
        q = np.stack(np.unravel_index(lin, tuple(self.shape)), -1)
        return self.lo + (q + 0.5) * self.vox


def march(G, stop_flat, O, D, t_max, chunk=2048):
    """First sample on each ray whose voxel is flagged. kind: 1 stop voxel, 2 left the grid, 0 nothing within t_max.
    Returns t, lin of the stop voxel (-1), lin of the sample before it (-1), kind."""
    ts = np.arange(0.5 * G.vox, t_max, G.vox)
    n = len(O)
    t_o, l_o, p_o, k_o = np.full(n, np.inf), np.full(n, -1), np.full(n, -1), np.zeros(n, np.int8)
    for a in range(0, n, chunk):
        o, d = O[a:a + chunk], D[a:a + chunk]
        q = np.floor((o[:, None, :] + d[:, None, :] * ts[None, :, None] - G.lo) / G.vox).astype(np.int64)
        ins = np.all((q >= 0) & (q < G.shape), 2)
        lin = np.where(ins, G.lin(q), -1)
        hit = np.zeros(ins.shape, bool)
        hit[ins] = stop_flat[lin[ins]]
        ev = hit | ~ins
        has = ev.any(1)
        f = ev.argmax(1)
        r = np.arange(len(o))
        is_hit = has & hit[r, f]
        t_o[a:a + chunk] = np.where(has, ts[f], np.inf)
        l_o[a:a + chunk] = np.where(is_hit, lin[r, f], -1)
        p_o[a:a + chunk] = np.where(has, np.where(f > 0, lin[r, np.maximum(f - 1, 0)], -1), lin[r, -1])
        k_o[a:a + chunk] = np.where(is_hit, 1, np.where(has, 2, 0))
    return t_o, l_o, p_o, k_o


def look_R(fwd):
    f = fwd / np.linalg.norm(fwd)
    right = np.cross(f, [0.0, 0.0, 1.0])
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, f)
    return np.stack([right, up, -f], 1)  # c2w rotation, camera looks along -Z, Blender convention


def yaw_pitch_R(yaw_deg, pitch_deg):
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    return look_R(np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)]))


def fx_of(hfov_deg):
    return (W_IMG / 2) / math.tan(math.radians(hfov_deg) / 2)


def cam_dirs(R, fx, nx, ny):
    u = (np.arange(nx) + 0.5) * W_IMG / nx
    v = (np.arange(ny) + 0.5) * H_IMG / ny
    uu, vv = np.meshgrid(u, v)
    d = np.stack([(uu - W_IMG / 2) / fx, -(vv - H_IMG / 2) / fx, -np.ones_like(uu)], -1).reshape(-1, 3)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d @ R.T


def sky_bins(D):
    az = (np.degrees(np.arctan2(D[:, 1], D[:, 0])) + 180.0) // 2
    el = (np.degrees(np.arcsin(np.clip(D[:, 2], -1, 1))) + 90.0) // 2
    return np.clip(az.astype(int), 0, 179), np.clip(el.astype(int), 0, 89)


# ---------------------------------------------------------------------------------------------------------------
class Known:
    """The planner's knowledge: OctoMap-style log-odds per voxel plus the sky map (directions seen as far)."""

    def __init__(self, G, L=None, seen=None, sky=None):
        self.G = G
        self.L = np.zeros(G.n, np.float32) if L is None else L.copy()
        self.seen = np.zeros(G.n, bool) if seen is None else seen.copy()
        self.sky = np.zeros((180, 90), bool) if sky is None else sky.copy()
        self.refresh()

    def refresh(self):
        st = np.full(self.G.n, UNK, np.int8)
        st[self.seen & (self.L <= 0)] = FREE
        st[self.seen & (self.L > 0)] = OCC
        self.state = st
        self.stop = st != FREE

    def fuse(self, O, D, t_end, is_hit, w, t_far):
        """One scan: misses along each ray up to its end (or the grid edge), hits at the end, each voxel once."""
        G = self.G
        t_end = np.where(is_hit, t_end, t_far)
        ts = np.arange(0.5 * G.vox, float(t_end.max()) if len(t_end) else 1.0, G.vox)
        miss = []
        for a in range(0, len(O), 1024):
            o, d, te = O[a:a + 1024], D[a:a + 1024], t_end[a:a + 1024]
            q = np.floor((o[:, None, :] + d[:, None, :] * ts[None, :, None] - G.lo) / G.vox).astype(np.int64)
            ok = np.all((q >= 0) & (q < G.shape), 2) & (ts[None, :] < te[:, None] - 0.5 * G.vox)
            miss.append(np.unique(G.lin(q[ok])))
        miss = np.unique(np.concatenate(miss)) if miss else np.zeros(0, np.int64)
        qh = G.ijk(O[is_hit] + D[is_hit] * t_end[is_hit, None])
        okh = G.inside(qh)
        hit_u, inv = np.unique(G.lin(qh[okh]), return_inverse=True)
        wh = np.bincount(inv, w[is_hit][okh]) / np.maximum(np.bincount(inv), 1)
        miss = np.setdiff1d(miss, hit_u, assume_unique=True)
        self.L[miss] += L_MISS
        self.L[hit_u] += (L_HIT * wh).astype(np.float32)
        np.clip(self.L, L_MIN, L_MAX, out=self.L)
        self.seen[miss] = True
        self.seen[hit_u] = True
        az, el = sky_bins(D[~is_hit])
        self.sky[az, el] = True
        self.refresh()

    def classify(self, O, D, t_max, r_bg, front_flat=None):
        """Per ray: 1 known surface, 2 known far/sky, 3 new inside reach (gain), 4 new sky, 0 unknown elsewhere."""
        t, lin, prev, kind = march(self.G, self.stop, O, D, t_max)
        st = np.where(lin >= 0, self.state[np.maximum(lin, 0)], -1)
        az, el = sky_bins(D)
        skyk = self.sky[az, el]
        unk = (kind == 1) & (st == UNK)
        far = (kind != 1) | (unk & (t > r_bg))
        cls = np.zeros(len(O), np.int8)
        cls[(kind == 1) & (st == OCC)] = 1
        cls[far & skyk] = 2
        gainvox = np.full(len(O), -1, np.int64)
        if front_flat is not None:
            g = unk & (prev >= 0)
            g[g] = front_flat[prev[g]]
            g &= cls == 0
            gainvox[g] = prev[g]
            cls[g] = 3
        cls[(cls == 0) & far & ~skyk & (D[:, 2] > math.sin(math.radians(30)))] = 4
        return cls, gainvox, t, lin


# ---------------------------------------------------------------------------------------------------------------
def load_trunk(web):
    meta = json.loads((web / "frames.json").read_text(encoding="utf-8"))["frames"]
    cams = []
    for f in meta:
        z = np.load(web / "analysis_np" / f"{f['n']:03d}.npz")
        cams.append({k: z[k] for k in ("pts", "depth", "conf", "c2w", "fx", "stride")})
        cams[-1]["n"] = int(f["n"])
    return cams


def trunk_rays(c, sub=2):
    """Rays of one frame at stride 4*sub: origins, directions, range (nan = far), confidence."""
    s = int(c["stride"])
    gh, gw = c["depth"].shape
    ii, jj = np.meshgrid(np.arange(0, gh, sub), np.arange(0, gw, sub), indexing="ij")
    u, v = jj * s + 0.5, ii * s + 0.5
    fx = float(c["fx"])
    R, C = c["c2w"][:3, :3], c["c2w"][:3, 3]
    d = np.stack([(u - W_IMG / 2) / fx, -(v - H_IMG / 2) / fx, -np.ones_like(u, float)], -1).reshape(-1, 3)
    d = d / np.linalg.norm(d, axis=1, keepdims=True) @ R.T
    pts = c["pts"].reshape(gh, gw, 3)[ii, jj].reshape(-1, 3).astype(np.float64)
    conf = c["conf"][ii, jj].reshape(-1).astype(np.float64)
    fin = np.isfinite(pts).all(1)
    rng = np.full(len(d), np.nan)
    rng[fin] = np.linalg.norm(pts[fin] - C, axis=1)
    d[fin] = (pts[fin] - C) / np.maximum(rng[fin, None], 1e-9)
    return np.repeat(C[None], len(d), 0), d, rng, conf


def stage_world(web, out):
    memguard.require_free("growth world")
    cams = load_trunk(web)
    P = np.array([c["c2w"][:3, 3] for c in cams])
    med_depth = float(np.median([np.nanmedian(c["depth"]) for c in cams]))
    s = read_spz(web / "splats" / "display_500k.spz")
    alpha = 1 / (1 + np.exp(-s.logit_opacity.astype(np.float64)))
    sp = np.stack([s.pos[:, 0], -s.pos[:, 2], s.pos[:, 1]], 1).astype(np.float64)  # RUB -> Blender (analyze.py)
    sp = sp[alpha >= 0.5]
    del s
    mxy = max(p["side"] for p in PRESETS.values()) + 8 * S["vox"]
    mz = max(max(p["up"], p["down"]) for p in PRESETS.values()) + 8 * S["vox"]
    margin = np.array([mxy, mxy, mz])
    lo = np.minimum(np.percentile(sp, 0.5, 0), P.min(0) - margin) - 2 * S["vox"]
    hi = np.maximum(np.percentile(sp, 99.5, 0), P.max(0) + margin) + 2 * S["vox"]
    G = Grid(lo, np.ceil((hi - lo) / S["vox"]).astype(int), S["vox"])
    log(f"grid {G.shape.tolist()} = {G.n / 1e6:.1f} M voxels of {G.vox} m; median frame depth {med_depth:.1f} m; "
        f"splats alpha>=0.5: {len(sp)}")
    K = Known(G)
    k_steps, cls_steps = [], []
    for i, c in enumerate(cams):
        O, D, rng, conf = trunk_rays(c)
        if i > 0:  # how much of his step was already known when he generated it (measured calibration of W2)
            R = c["c2w"][:3, :3]
            d = cam_dirs(R, float(c["fx"]), *S["cand_rays"])
            cl, _, _, _ = K.classify(np.repeat(c["c2w"][None, :3, 3], len(d), 0), d, S["t_cand"], S["r_far"])
            k_steps.append(float(np.isin(cl, (1, 2)).mean()))
        far = ~np.isfinite(rng)
        q_end = G.ijk(O + D * np.nan_to_num(rng, nan=0)[:, None])
        far |= ~G.inside(q_end)
        use = far | (conf >= CONF_MIN)
        K.fuse(O[use], D[use], np.nan_to_num(rng[use], nan=S["t_far"]), ~far[use], conf[use], S["t_far"])
    log(f"trunk fused: free {int((K.state == FREE).sum())}, occupied {int((K.state == OCC).sum())}, "
        f"sky bins {int(K.sky.sum())}; k of his steps p10/50/90 {np.percentile(k_steps, [10, 50, 90]).round(2).tolist()}")
    # stand-in world: splat voxels, variants chosen by the self-check against his own depths
    q = G.ijk(sp)
    ok = G.inside(q)
    u, cnt = np.unique(G.lin(q[ok]), return_counts=True)
    variants = {}
    for name, need in (("splat>=1", 1), ("splat>=2", 2)):
        T = np.zeros(G.n, bool)
        T[u[cnt >= need]] = True
        variants[name] = T
    Tc = variants["splat>=2"].copy()
    Tc[K.seen & (K.L <= 3 * L_MISS)] = False  # carved: missed by >= 3 more scans than hit (floaters in free air)
    variants["splat>=2 carved"] = Tc
    iz = int(G.ijk(np.percentile(sp, 0.5, 0))[2])
    checks = {}
    for name, T in variants.items():
        T3 = T.reshape(tuple(G.shape))
        T3[:, :, iz] = True  # floor closure at the bottom of the splats
        own, got = [], []
        for c in cams[::8]:
            O, D, rng, conf = trunk_rays(c, sub=4)
            m = np.isfinite(rng) & (conf >= CONF_MIN)
            t, _, _, kind = march(G, T, O[m], D[m], S["t_far"])
            own.append(rng[m])
            got.append(np.where(kind == 1, t, np.nan))
        own, got = np.concatenate(own), np.concatenate(got)
        r = own / got
        checks[name] = dict(median_own_over_standin=float(np.nanmedian(r)),
                            within_20pct=float(np.mean(np.abs(got - own) <= 0.2 * own)),
                            no_hit=float(np.isnan(got).mean()), voxels=int(T.sum()))
        log("stand-in", name, {k: round(v, 3) for k, v in checks[name].items()})
    best = max(checks, key=lambda k: checks[k]["within_20pct"])
    log("stand-in chosen:", best)
    np.savez_compressed(out / "world.npz", lo=G.lo, shape=G.shape, vox=G.vox, L=K.L, seen=K.seen, sky=K.sky,
                        T=np.packbits(variants[best]), iz_floor=iz, med_depth=med_depth, k_steps=np.array(k_steps),
                        trunk_P=P, trunk_R=np.array([c["c2w"][:3, :3] for c in cams]),
                        trunk_fx=np.array([float(c["fx"]) for c in cams]), trunk_n=np.array([c["n"] for c in cams]))
    (out / "world.json").write_text(json.dumps(dict(grid=G.shape.tolist(), vox=G.vox, med_depth=med_depth,
                                                    k_steps=k_steps, standin=checks, standin_chosen=best,
                                                    floor_z=float(G.lo[2] + (iz + 0.5) * G.vox)), indent=1))


# ---------------------------------------------------------------------------------------------------------------
def shifted(a, ax, s, fill):
    out = np.full_like(a, fill)
    src = [slice(None)] * a.ndim
    dst = [slice(None)] * a.ndim
    if s > 0:
        src[ax], dst[ax] = slice(0, -s), slice(s, None)
    else:
        src[ax], dst[ax] = slice(-s, None), slice(0, s)
    out[tuple(dst)] = a[tuple(src)]
    return out


def wave(free, src, sid0, n_steps):
    """Breadth-first wave through free voxels, alternating 6- and 26-neighbour steps (octagonal metric, close to
    Euclidean); walls and unknown space block it. Returns steps (-1 unreached) and the source index per voxel."""
    reached = np.zeros(free.shape, bool)
    sid = np.full(free.shape, -1, np.int16)
    g = np.full(free.shape, -1, np.int16)
    reached[tuple(src.T)] = True
    sid[tuple(src.T)] = sid0
    g[tuple(src.T)] = 0
    for step in range(1, n_steps + 1):
        cur = reached.copy()
        for ax in range(3):
            base = reached if step % 2 else cur.copy()
            for sgn in (1, -1):
                m = shifted(base, ax, sgn, False) & free & ~cur
                sid[m] = shifted(sid, ax, sgn, -1)[m]
                cur |= m
        new = cur & ~reached
        if not new.any():
            break
        g[new] = step
        reached = cur
    return g, sid


def erode(mask, r):
    out = mask.copy()
    for ax in range(3):
        base = out.copy()
        for k in range(1, r + 1):
            out &= shifted(base, ax, k, False) & shifted(base, ax, -k, False)
    return out


class Plan:
    """Reach envelope, frontier and clearance for one preset, on a crop around the trunk."""

    def __init__(self, G, K, trunk_P, trunk_R, preset):
        self.G, self.K, self.p = G, K, preset
        m = preset["side"] + 4 * G.vox
        lo = np.array([trunk_P[:, 0].min() - m, trunk_P[:, 1].min() - m, trunk_P[:, 2].min() - preset["down"] - 4])
        hi = np.array([trunk_P[:, 0].max() + m, trunk_P[:, 1].max() + m, trunk_P[:, 2].max() + preset["up"] + 4])
        self.c0 = np.maximum(G.ijk(lo), 0)
        self.c1 = np.minimum(G.ijk(hi) + 1, G.shape)
        self.trunk_P, self.trunk_R = trunk_P, trunk_R
        self.src = G.ijk(trunk_P) - self.c0

    def crop(self, flat):
        a = flat.reshape(tuple(self.G.shape))
        return a[self.c0[0]:self.c1[0], self.c0[1]:self.c1[1], self.c0[2]:self.c1[2]]

    def update(self):
        G, p = self.G, self.p
        st = self.crop(self.K.state)
        free = st == FREE
        free[tuple(self.src.T)] = True
        g, sid = wave(free, self.src, np.arange(len(self.src), dtype=np.int16), int(p["side"] / G.vox))
        zc = (np.arange(self.c0[2], self.c1[2]) + 0.5) * G.vox + G.lo[2]
        dz = zc[None, None, :] - self.trunk_P[np.maximum(sid, 0), 2]
        env = (g >= 0) & (dz <= p["up"]) & (dz >= -p["down"])
        unk = st == UNK
        nb = np.zeros_like(unk)
        for ax in range(3):
            for sgn in (1, -1):
                nb |= shifted(unk, ax, sgn, False)
        front = env & nb & free
        self.g, self.sid, self.env, self.unk = g, sid, env, unk
        self.front_c = front
        self.clear = erode(free, int(math.ceil(S["clearance"] / G.vox))) & env
        ff = np.zeros(tuple(G.shape), bool)
        ff[self.c0[0]:self.c1[0], self.c0[1]:self.c1[1], self.c0[2]:self.c1[2]] = front
        self.front = ff.reshape(-1)
        return int(front.sum())

    def at(self, P):
        """Crop index of points, and whether they are valid camera spots (reach, clearance)."""
        q = self.G.ijk(P) - self.c0
        ok = np.all((q >= 0) & (q < (self.c1 - self.c0)), 1)
        good = np.zeros(len(P), bool)
        good[ok] = self.clear[tuple(q[ok].T)]
        return q, good


def project_count(cams, X):
    """For each accepted camera, how many of the points X fall inside its image (no occlusion test)."""
    out = np.zeros(len(cams), int)
    for i, c in enumerate(cams):
        loc = (X - c["P"]) @ c["R"]
        z = -loc[:, 2]
        zs = np.where(z > 0.3, z, np.nan)
        u = W_IMG / 2 + c["fx"] * loc[:, 0] / zs
        v = H_IMG / 2 - c["fx"] * loc[:, 1] / zs
        out[i] = int(np.sum((u >= 0) & (u < W_IMG) & (v >= 0) & (v < H_IMG)))
    return out


def stage_grow(web, out, presets):
    memguard.require_free("growth simulation")
    z = np.load(out / "world.npz")
    G = Grid(z["lo"], z["shape"], float(z["vox"]))
    T = np.unpackbits(z["T"])[:G.n].astype(bool)
    # Hybrid stand-in: where his frames looked, their own fused surfaces (splat centres there sit in front of the
    # frames' depth, world.json "standin"); where no frame looked, the splat voxels; a floor as closure.
    T = (z["seen"] & (z["L"] > 0)) | (T & ~z["seen"])
    T.reshape(tuple(G.shape))[:, :, int(z["iz_floor"])] = True
    D_med = float(z["med_depth"])
    tP, tR, tfx = z["trunk_P"], z["trunk_R"], z["trunk_fx"]
    eyes_D = fib(600)
    res = json.loads((out / "growth.json").read_text(encoding="utf-8")) if (out / "growth.json").exists() else {}
    res["settings"], res["presets_def"] = S, PRESETS
    views_img = dict(np.load(out / "views.npz")) if (out / "views.npz").exists() else {}
    fxg = fx_of(S["hfov"])
    for name in presets:
        pre = PRESETS[name]
        t0 = time.time()
        K = Known(G, z["L"], z["seen"], z["sky"])
        plan = Plan(G, K, tP, tR, pre)
        cams = [dict(P=tP[i], R=tR[i], fx=float(tfx[i]), id=f"t{int(z['trunk_n'][i]):03d}") for i in range(len(tP))]
        n_front = plan.update()

        def holes():
            O = np.repeat(tP, len(eyes_D), 0)
            D = np.tile(eyes_D, (len(tP), 1))
            cls, gv, _, _ = K.classify(O, D, 200.0, S["r_far"], plan.front)
            hole = ~np.isin(cls, (1, 2))
            el = np.degrees(np.arcsin(D[:, 2]))
            return dict(sky=float(hole[el > 45].mean()), horizon=float(hole[np.abs(el) <= 45].mean()),
                        ground=float(hole[el < -45].mean()), all=float(hole.mean()),
                        in_reach=float((gv >= 0).mean()), frontier_voxels_in_reach=n_front)

        rounds = [dict(round=0, views=[], requests=[], holes=holes())]
        log(f"[{name}] round 0: frontier in reach {n_front}, holes {rounds[0]['holes']}")
        sky_used, stop = 0, "max_rounds"
        for rnd in range(1, S["max_rounds"] + 1):
            cands = candidates(plan, K, D_med, sky_used < pre["sky"])
            if cands:
                kk = np.array([c["k"] for c in cands])
                gg = np.array([float(np.mean(c["gainvox"] >= 0)) for c in cands])
                inw = (kk >= S["k_lo"]) & (kk <= S["k_hi"])
                log(f"[{name}] r{rnd} candidates {len(cands)}: k p10/50/90 {np.percentile(kk, [10, 50, 90]).round(2).tolist()}, "
                    f"gain p50/90 {np.percentile(gg, [50, 90]).round(2).tolist()}, in window {int(inw.sum())}, "
                    f"in window with gain {int((inw & (gg >= S['min_gain'])).sum())}")
            picks = select(cands, cams, pre, sky_used)
            if not picks:
                stop = "no valid candidate inside reach"
                break
            # class images (what the camera sees of the known points) and parents before the round is fused
            for v in picks:
                d = cam_dirs(v["R"], fxg, *S["class_rays"])
                cl, _, _, _ = K.classify(np.repeat(v["P"][None], len(d), 0), d, S["t_cand"], pre["side"], plan.front)
                v["img_key"] = f"{name}_r{rnd:02d}_{len(views_img):03d}"
                views_img[v["img_key"]] = cl.reshape(S["class_rays"][1], S["class_rays"][0])
                X = G.centre(v["known_lin"][:400]) if len(v["known_lin"]) else v["P"][None] + v["R"][:, 2][None] * -10
                acc = [c for c in cams if not c.get("dropped")]
                cnt = project_count(acc, X)
                v["parent"] = acc[int(np.argmax(cnt))]["id"]
                v["parent_P"] = acc[int(np.argmax(cnt))]["P"]
                v["X"] = X
            reqs = group(picks, D_med, cams)
            # simulate generation against the stand-in, agreement gate against what was known before the round
            sims = []
            for v in picks:
                d = cam_dirs(v["R"], fxg, *S["sim_rays"])
                O = np.repeat(v["P"][None], len(d), 0)
                t, _, _, kind = march(G, T, O, d, S["t_far"])
                clk, _, tk, _ = K.classify(O, d, S["t_far"], 1e9)
                kn = clk == 1
                both = kn & (kind == 1)
                ok = np.abs(t[both] - tk[both]) <= np.maximum(S["agree_rel"] * tk[both], S["agree_vox"] * G.vox)
                v["agree"] = float(ok.mean()) if both.sum() >= 20 else 1.0
                v["dropped"] = v["agree"] < S["agree_pass"]
                sims.append((O, d, t, kind == 1))
            for v, (O, d, t, h) in zip(picks, sims):
                if not v["dropped"]:
                    K.fuse(O, d, np.where(h, t, S["t_far"]), h, np.ones(len(d)), S["t_far"])
                cams.append(dict(P=v["P"], R=v["R"], fx=fxg, id=f"r{rnd}v{v['i']}", dropped=v["dropped"]))
                sky_used += int(v["pitch"] > 30)
            n_front = plan.update()
            hr = holes()
            rounds.append(dict(round=rnd, views=[view_json(v) for v in picks], requests=reqs, holes=hr))
            log(f"[{name}] round {rnd}: {len(picks)} views k={[round(v['k'], 2) for v in picks]} "
                f"agree={[round(v['agree'], 2) for v in picks]} requests={[(r['targets'], r['context']) for r in reqs]} "
                f"frontier {n_front}, holes all {hr['all']:.3f} in reach {hr['in_reach']:.3f} ({time.time() - t0:.0f} s)")
        res[name] = summarize(rounds, stop, len(tP))
        log(f"[{name}] done: {res[name]['totals']}")
        (out / "growth.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
        np.savez_compressed(out / "views.npz", **views_img)


def fib(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = math.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


def candidates(plan, K, D_med, allow_sky):
    """Frontier voxels nearest first (one per 4 m cell), stand back along the normal, a few headings each."""
    G = plan.G
    fq = np.argwhere(plan.front_c)
    if len(fq) == 0:
        return []
    gv = plan.g[tuple(fq.T)]
    order = np.argsort(gv, kind="stable")
    fq, gv = fq[order], gv[order]
    _, first = np.unique(fq // 4 @ np.array([1 << 20, 1 << 10, 1]), return_index=True)
    first = np.sort(first)[:S["seeds"]]
    fq, gv = fq[first], gv[first]
    shp = np.array(plan.unk.shape)
    out = []
    for q, g in zip(fq, gv):
        n = np.zeros(3)
        for ax in range(3):
            for sgn in (1, -1):
                qq = q.copy()
                qq[ax] += sgn
                if np.all((qq >= 0) & (qq < shp)) and plan.unk[tuple(qq)]:
                    n[ax] += sgn
        if not n.any():
            continue
        n /= np.linalg.norm(n)
        fc = G.lo + (q + plan.c0 + 0.5) * G.vox
        src = int(plan.sid[tuple(q)])
        if abs(n[2]) > 0.9:
            fw = -plan.trunk_R[max(src, 0)][:, 2]
            yaw = math.degrees(math.atan2(fw[1], fw[0]))
        else:
            yaw = math.degrees(math.atan2(n[1], n[0]))
        pitch = float(np.clip(math.degrees(math.asin(n[2])), -60, 30))
        for s in (0.25 * D_med, 0.5 * D_med):
            P = fc - n * s
            _, good = plan.at(P[None])
            if not good[0]:
                P = fc - n * s / 2
                _, good = plan.at(P[None])
                if not good[0]:
                    continue
            qe = G.ijk(P) - plan.c0
            heads = [(yaw, pitch), (yaw + 35, pitch), (yaw - 35, pitch)]
            if allow_sky and s < 0.3 * D_med:
                heads.append((yaw, S["sky_pitch"]))
            for yw, pt in heads:
                out.append(dict(P=P, yaw=yw, pitch=pt, g=float(plan.g[tuple(qe)]) * G.vox,
                                src=int(plan.sid[tuple(qe)]), R=yaw_pitch_R(yw, pt)))
    if not out:
        return []
    nx, ny = S["cand_rays"]
    fxg = fx_of(S["hfov"])
    dirs = [cam_dirs(c["R"], fxg, nx, ny) for c in out]
    O = np.concatenate([np.repeat(c["P"][None], nx * ny, 0) for c in out])
    cls, gvx, _, lin = K.classify(O, np.concatenate(dirs), S["t_cand"], plan.p["side"], plan.front)
    for i, c in enumerate(out):
        sl = slice(i * nx * ny, (i + 1) * nx * ny)
        c["k"] = float(np.isin(cls[sl], (1, 2)).mean())
        c["gainvox"] = gvx[sl]
        c["skynew"] = float((cls[sl] == 4).mean())
        c["known_lin"] = lin[sl][cls[sl] == 1]
    return out


def select(cands, cams, pre, sky_used):
    picks, claimed = [], np.zeros(0, np.int64)
    band_w = pre["side"] / 3
    allP = np.array([c["P"] for c in cams])
    for _ in range(S["round_size"]):
        best, best_key = None, None
        for i, c in enumerate(cands):
            if c.get("taken") or not (S["k_lo"] <= c["k"] <= S["k_hi"]):
                continue
            sky = c["pitch"] > 30
            if sky and sky_used + sum(p["pitch"] > 30 for p in picks) >= pre["sky"]:
                continue
            step = S["min_step"] * (1 + c["g"] / (pre["side"] / 2))
            ref = np.vstack([allP] + [p["P"][None] for p in picks])
            if np.min(np.linalg.norm(ref - c["P"], axis=1)) < step:
                continue
            gv = c["gainvox"]
            gain = float(np.mean((gv >= 0) & ~np.isin(gv, claimed))) + (c["skynew"] if sky else 0.0)
            if gain < S["min_gain"]:
                continue
            fw = -cams[max(c["src"], 0)]["R"][:, 2]
            turn = float(np.dot(fw[:2], c["R"][:2, 2] * -1) / max(np.linalg.norm(fw[:2]) * np.linalg.norm(c["R"][:2, 2]), 1e-9))
            key = (-int(c["g"] // band_w), gain + 0.02 * turn)
            if best_key is None or key > best_key:
                best, best_key = i, key
        if best is None:
            break
        c = cands[best]
        c["taken"] = True
        c["i"] = len(picks)
        c["gain"] = best_key[1]
        c["gain_lin"] = np.unique(c["gainvox"][c["gainvox"] >= 0])
        claimed = np.union1d(claimed, c["gain_lin"])
        picks.append(c)
    return picks


def group(picks, D_med, cams):
    """Views revealing the same unknown voxels share a request; far-apart independent groups get their own."""
    n = len(picks)
    par = list(range(n))

    def root(a):
        while par[a] != a:
            a = par[a]
        return a
    for a in range(n):
        for b in range(a + 1, n):
            share = np.intersect1d(picks[a]["gain_lin"], picks[b]["gain_lin"]).size > 0
            near = np.linalg.norm(picks[a]["P"] - picks[b]["P"]) <= 2 * D_med
            if share or near:
                par[root(b)] = root(a)
    groups = {}
    for a in range(n):
        groups.setdefault(root(a), []).append(a)
    reqs = []
    for rid, members in enumerate(groups.values()):
        X = np.vstack([picks[m]["X"] for m in members])
        cnt = project_count([c for c in cams if not c.get("dropped")], X)
        overlap = int(np.sum(cnt >= 0.1 * len(X)))
        for m in members:
            picks[m]["request"] = rid
        reqs.append(dict(targets=len(members), overlap_frames=overlap, context=max(1, min(S["ctx_cap"], overlap)),
                         centres=len(members)))
    return reqs


def view_json(v):
    return dict(i=v["i"], P=[round(float(x), 2) for x in v["P"]], yaw=round(v["yaw"], 1), pitch=round(v["pitch"], 1),
                k=round(v["k"], 3), gain=round(v["gain"], 3), g=round(v["g"], 1), parent=v["parent"],
                parent_P=[round(float(x), 2) for x in v["parent_P"]], request=v["request"], agree=round(v["agree"], 3),
                dropped=bool(v["dropped"]), img=v["img_key"])


def summarize(rounds, stop, n_trunk):
    views = sum(len(r["views"]) for r in rounds)
    kept = sum(1 for r in rounds for v in r["views"] if not v["dropped"])
    reqs = [q for r in rounds for q in r["requests"]]
    hi = sum(S["credits_per_slot"] * (q["targets"] + q["context"]) for q in reqs)
    lo = sum(S["credits_per_slot"] * q["targets"] for q in reqs)
    recon = S["refined"] * math.ceil((n_trunk + kept) / S["refined_frames"])
    return dict(rounds=rounds, stop=stop, totals=dict(
        rounds=len(rounds) - 1, views=views, kept=kept, dropped=views - kept, requests=len(reqs),
        generation_credits_ge=hi, generation_credits_context_free=lo, recon_credits=recon,
        cost_range=[lo + recon, hi + recon], holes_before=rounds[0]["holes"], holes_after=rounds[-1]["holes"]))


# ---------------------------------------------------------------------------------------------------------------
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="C:/dev/gigasplat-wt/web-import/work/web")
    ap.add_argument("--out", default="work/growth")
    ap.add_argument("--stage", default="all", choices=["world", "grow", "show", "all"])
    ap.add_argument("--presets", default="tight,normal,wide")
    a = ap.parse_args()
    web, out = pathlib.Path(a.web), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.stage in ("world", "all"):
        stage_world(web, out)
    if a.stage in ("grow", "all"):
        stage_grow(web, out, a.presets.split(","))
    if a.stage in ("show", "all"):
        from growth_show import stage_show  # noqa: E402  (pictures live in their own file)
        stage_show(web, out)
