"""Viewer-centric coverage on the planner grid (S17 lane, steps M1 and M2 of docs/wip/s17-calibration.md).

Port of view-planning-v2b §2.12 steps 1-3 (docs/design/view-planning-v2.md in the view-planning-v2b worktree, commit
b59bd65; code ``scripts/proto/vp2b_proto.py`` there): ``cube_dirs`` is copied; ``HoleTargets`` becomes
``viewer_targets``, ``surface_cover`` becomes ``cover_pairs``, ``sky_cover`` becomes ``sky_texels_covered`` and
``HoleTargets.metric`` becomes ``hole_metric``. What changed for ``tree_plan.Grid`` (+Z up, uint8 distance field,
occupied <=> dist 0):
- rays march with ``Grid.march``; a surface target is the occupied voxel a viewer ray hits first (hits merged per
  voxel, as v2b), at the mean hit point;
- a target's normal is the viewer-side distance-field normal (``Grid.view_normals``, mean over the target's hits)
  instead of the proxy normal; a zero (flat-field) normal passes the incidence test, as in ``tree_plan.build_reach``;
- "the ray from the view's centre reaches it" = the march from the view centre meets no occupied voxel earlier than
  HIT_TOL_VOX voxels before the target (v2b: the same rule with its own march).

Covered (v2b step 3): a surface target lies in a view's frustum (2 % border), at incidence <= 75 deg (Koch 2019) or
within 30 deg of the line along which the nearest viewer sees it (Overbeck 2018 §7.2, v2b), at view GSD <=
2^HOLE_OCTAVES x clamp(1000 alpha r, g_min, base) mm/px for that viewer distance r (two octaves, v2b), and the ray
reaches. A sky texel (a viewpoint ray that leaves the grid) is covered when it lies in a view's frustum and the view's
own ray in that direction leaves the grid. The need defaults are v2b's splats-1 scene (preset walkthrough: display
quest3, alpha 0.0007 rad/px; base 200 mm; path minimum 20 mm).

Viewer zone (M1, ours): walkable columns flood-filled from the trunk's own ground column (the top face of the first
occupied voxel under the trunk). A column joins when one of its occupied-run tops lies within ``step_m`` (0.5 m) of
the mean of its known neighbours within ``gap + 1`` columns (so a hole of ``gap`` columns is crossed) and the head band
over that top is free. Not the lowest large surface (``build_walk``): a viewer stands where the trunk stands.
Test viewpoints (v2b step 1): eye height over the zone, one per 5 m x 5 m bin (the zone column nearest the bin centre;
v2b: every 5 m of a path), plus ``tiers_up`` layers at cam_height x 2^k (k = 1 .. tiers_up); a viewpoint inside
geometry (> 25 % of its sphere hits within 0.5 m, v2b) is dropped.

Added for the S17 calibration (lead decision after G1-G3):
- pair share: covered targets with two covering views at a triangulation angle of 11.25-45 deg (Smith et al. 2018);
- tops: up-facing targets (normal . up > 0.7) covered by a camera above them: the camera-to-target ray descends
  >= 20 deg (S18 V3; S17 counted views pitched <= -20 deg, which missed level views from above).
S18: ``tree_measure`` (the R5 / R8 / R9 measure of a tree: zone from its trunk, need x 2, frames at the Atlas output
width 1,280 x 720) and ``cube_index`` (texel of a direction, the inverse of ``cube_dirs``).
Shares are weighted by the solid angle the test viewpoints see each target with (the v2b hole metric's weight).
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat.plan import tree_plan as tp

CUBE_N = 24
HOLE_OCTAVES = 2
HIT_TOL_VOX = 2.0
INC_DEG = 75.0
LOS_DEG = 30.0
BORDER = 0.02
ENCLOSED_M, ENCLOSED_SHARE = 0.5, 0.25
ALPHA, G_MIN_MM, BASE_MM = 0.0007, 20.0, 200.0
ZONE_STEP_M, ZONE_GAP, HEAD_M = 0.5, 1, 1.8
EYE_M, VP_STEP_M = 1.6, 5.0
PAIR_DEG = (11.25, 45.0)
PAIR_CAP = 48               # views per target tested for a pair (the first by view index)
TOP_COS, TOP_PITCH_DEG = 0.7, -20.0
TOP_RAY_DEG = 20.0          # S18 V3: a top counts when the camera-to-target ray descends >= this
ATLAS_W, ATLAS_H = 1280, 720
NEED_FACTOR = 1.0           # S19 Y6: need x 1, the display-limited need of v2b 2.12 (x 2 came from fitting his set)
NEED_FACTOR_REF = 2.0       # S19 Y6: reported alongside for reference
VPPD_MIN, VPPD_REF = 15.0, 24.0   # S19 Y6 amendment (lane Q): covered at detail = vppd >= 15 (blur <= 3 px); 24 reported
OFFAXIS_EXP = 0.6           # lane Q: measured off-axis pixel density f / cos^0.6 theta (not the pinhole cos^2)
GSD_FLOOR_M = 0.030         # S19 Y6 amendment (lane Q finding 2): no reward for GSD finer than 30 mm/px (sigma floor
                            # ~85 mm); vppd uses max(GSD, floor), so a viewer nearer than ~25.8 m never reaches vppd 15
EVAL_TIERS = 3              # the calibration's measure (his 65: 0.703 at tiers 3, need x 2)
TMAX_M = 1.0e4
MAXIT = 6000
UP = np.array([0.0, 0.0, 1.0])


# ------------------------------------------------------------------------------------------------ sphere directions
def _face_dirs(face, a, b):
    one = np.ones_like(a)
    return {0: (one, -b, -a), 1: (-one, -b, a), 2: (a, one, b), 3: (a, -one, -b), 4: (a, -b, one),
            5: (-a, -b, -one)}[face]


def cube_dirs(n=CUBE_N):
    """Unit directions of the texel centres of a cube map and their exact solid angles (sum 4 pi). Greene 1986 cube
    projection; texel solid angle from f(x, y) = atan2(xy, sqrt(x^2 + y^2 + 1)) at the texel corners. (v2b, copied.)"""
    e = np.linspace(-1.0, 1.0, n + 1)
    c = 0.5 * (e[:-1] + e[1:])
    A, B = np.meshgrid(c, c, indexing="ij")

    def f(x, y):
        return np.arctan2(x * y, np.sqrt(x * x + y * y + 1.0))

    x0, y0 = np.meshgrid(e[:-1], e[:-1], indexing="ij")
    x1, y1 = np.meshgrid(e[1:], e[1:], indexing="ij")
    w = (f(x0, y0) - f(x0, y1) - f(x1, y0) + f(x1, y1)).ravel()
    dirs, ws = [], []
    for face in range(6):
        d = np.stack([np.asarray(v, float).ravel() for v in _face_dirs(face, A, B)], 1)
        dirs.append(d / np.linalg.norm(d, axis=1, keepdims=True))
        ws.append(np.abs(w))
    return np.concatenate(dirs), np.concatenate(ws)


def cube_index(d, n=CUBE_N):
    """Texel index (as ``cube_dirs`` orders them) of unit directions ``d`` (N x 3)."""
    d = np.asarray(d, np.float64).reshape(-1, 3)
    x, y, z = d[:, 0], d[:, 1], d[:, 2]
    ax = np.abs(d)
    m = ax.argmax(1)
    s = np.maximum(ax[np.arange(len(d)), m], 1e-12)
    face = np.where(m == 0, np.where(x > 0, 0, 1), np.where(m == 1, np.where(y > 0, 2, 3), np.where(z > 0, 4, 5)))
    a = np.choose(face, [-z, z, x, x, x, -x]) / s
    b = np.choose(face, [-y, -y, z, -z, -y, -y]) / s
    ia = np.clip(np.floor((a + 1.0) * 0.5 * n), 0, n - 1).astype(np.int64)
    ib = np.clip(np.floor((b + 1.0) * 0.5 * n), 0, n - 1).astype(np.int64)
    return face * n * n + ia * n + ib


# ------------------------------------------------------------------------------------------------ M1 viewer zone
def _wsum(A, r):
    """Sum over the (2r+1)^2 - 1 neighbours of each entry of a 2D array (zero outside)."""
    P = np.pad(A, r)
    sx, sy = A.shape
    return sum(P[r + a:r + a + sx, r + b:r + b + sy] for a in range(-r, r + 1) for b in range(-r, r + 1) if a or b)


def _head_free(grid, i, j, z, head_m):
    x = grid.origin[0] + (i + 0.5) * grid.vox
    y = grid.origin[1] + (j + 0.5) * grid.vox
    ok = np.ones(len(i), bool)
    for h in np.unique(np.r_[np.arange(0.5 * grid.vox, head_m, grid.vox), head_m]):
        ok &= ~grid.occupied(np.c_[x, y, z + h])
    return ok


def viewer_zone(grid, trunk, step_m=ZONE_STEP_M, gap=ZONE_GAP, head_m=HEAD_M):
    """Walkable height map (sx x sy, NaN = not in the zone) flood-filled from the trunk's ground column, and stats."""
    sx, sy, sz = grid.shape
    vox, oz = grid.vox, grid.origin[2]
    t = np.asarray(trunk, np.float64).reshape(1, 3)
    z0 = float(grid.ground_below(t)[0])
    if not np.isfinite(z0):
        raise ValueError("no occupied voxel under the trunk")
    i0, j0 = (int(v) for v in grid.ijk(t)[0, :2])
    keys = tp._top_keys(grid)
    # N3: only the neighbours of the columns set in the last round can have more set neighbours than when they were tried,
    # so only they are looked at (same zone, same rounds; 75 s -> 1 s on «тест 2»). Flat arrays with a border of one.
    W = sy + 2
    val = np.zeros((sx + 2) * W)                      # the height of a set column (zone or gap), 0 elsewhere
    inz, gapc = np.zeros(len(val), bool), np.zeros(len(val), bool)     # gapc: no surface near the neighbours' height, free above
    inner = np.zeros((sx + 2, W), bool)
    inner[1:-1, 1:-1] = True
    inner = inner.ravel()
    tried = np.zeros(len(val), np.int32)
    off = [a * W + b for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
    new = np.array([(i0 + 1) * W + j0 + 1])
    val[new], inz[new] = z0, True
    it = 0
    while True:
        c = np.unique((new[:, None] + np.array(off)).ravel())
        c = c[inner[c] & ~inz[c] & ~gapc[c]]
        m = sum((inz[c + o] | gapc[c + o]).astype(np.int32) for o in off) if len(c) else c
        c, m = c[m > tried[c]], m[m > tried[c]]
        if not len(c):
            break
        ref = sum(val[c + o] for o in off) / m
        gi, gj = c // W - 1, c % W - 1
        k = tp._top_in_band(keys, sz, gi * sy + gj, np.ceil((ref - step_m - oz) / vox).astype(np.int64) - 1,
                            np.floor((ref + step_m - oz) / vox).astype(np.int64) - 1)
        z = oz + (k + 1) * vox
        ok = k >= 0
        if ok.any():
            ok[ok] = _head_free(grid, gi[ok], gj[ok], z[ok], head_m)
        new, nz = c[ok], z[ok]
        hole = np.zeros(0, np.int64)
        if gap:                         # a hole next to the zone is crossed (one column: gaps never chain)
            mz = sum(inz[c + o].astype(np.int32) for o in off)
            cand = ~ok & (mz > 0)
            if cand.any():
                refz = sum(np.where(inz[c + o], val[c + o], 0.0) for o in off)[cand] / mz[cand]
                free = _head_free(grid, gi[cand], gj[cand], refz - step_m, head_m + step_m)
                hole, hz = c[cand][free], refz[free]
        tried[c] = m
        val[new], inz[new] = nz, True
        if len(hole):
            val[hole], gapc[hole] = hz, True
            new = np.concatenate([new, hole])
        it += 1
    Z = np.where(inz, val, np.nan).reshape(sx + 2, W)[1:-1, 1:-1]
    n = int(np.isfinite(Z).sum())
    ii, jj = np.nonzero(np.isfinite(Z))
    xy = grid.origin[:2] + (np.c_[ii, jj] + 0.5) * vox
    st = {"trunk": t[0].round(3).tolist(), "trunk_ground_z": round(z0, 3), "trunk_height": round(float(t[0, 2] - z0), 3),
          "columns": n, "area_m2": round(n * vox * vox, 1), "iterations": it, "step_m": step_m, "gap_cols": int(gap),
          "head_m": head_m, "x_range": xy[:, 0].round(1)[[xy[:, 0].argmin(), xy[:, 0].argmax()]].tolist(),
          "y_range": xy[:, 1].round(1)[[xy[:, 1].argmin(), xy[:, 1].argmax()]].tolist(),
          "z_range": [round(float(np.nanmin(Z)), 2), round(float(np.nanmax(Z)), 2)],
          "z_median": round(float(np.nanmedian(Z)), 2)}
    return Z.astype(np.float32), st


def zone_viewpoints(grid, Z, eye_m=EYE_M, step_m=VP_STEP_M, tiers_up=0, cam_height=EYE_M):
    """Test viewpoints over the zone: per step_m bin the zone column nearest the bin centre, at eye_m and at the tier
    heights cam_height x 2^k (k = 1 .. tiers_up). -> (points V x 3, tier per point); occupied points are dropped."""
    ii, jj = np.nonzero(np.isfinite(Z))
    x = grid.origin[0] + (ii + 0.5) * grid.vox
    y = grid.origin[1] + (jj + 0.5) * grid.vox
    bx = np.floor((x - grid.origin[0]) / step_m).astype(np.int64)
    by = np.floor((y - grid.origin[1]) / step_m).astype(np.int64)
    d2 = (x - grid.origin[0] - (bx + 0.5) * step_m) ** 2 + (y - grid.origin[1] - (by + 0.5) * step_m) ** 2
    o = np.lexsort((d2, by, bx))
    key = bx[o] * (1 << 32) + by[o]
    sel = o[np.r_[True, key[1:] != key[:-1]]]
    base = np.c_[x[sel], y[sel], Z[ii[sel], jj[sel]].astype(np.float64)]
    hs = [eye_m] + [cam_height * 2 ** k for k in range(1, int(tiers_up) + 1)]
    pts = np.concatenate([base + [0.0, 0.0, h] for h in hs])
    tier = np.repeat(np.arange(len(hs)), len(base))
    ok = ~grid.occupied(pts)
    return pts[ok], tier[ok]


# ------------------------------------------------------------------------------------------------ M2 targets
class Targets:
    """What a viewer sees from the test viewpoints (v2b ``HoleTargets`` on the planner grid)."""

    def __init__(self, grid, vps, tier=None, n=CUBE_N, alpha=ALPHA, g_min_mm=G_MIN_MM, base_mm=BASE_MM,
                 octaves=HOLE_OCTAVES, chunk=96, workers=1):
        dirs, w = cube_dirs(n)
        vps = np.asarray(vps, np.float64).reshape(-1, 3)
        V, D = len(vps), len(dirs)
        hitf = np.empty((V, D), np.int64)
        dist = np.empty((V, D))
        nrm = np.zeros((V, D, 3), np.float32)

        def one(s):
            k = min(chunk, V - s)
            o = np.repeat(vps[s:s + k], D, 0)
            d = np.tile(dirs, (k, 1))
            h, t = grid.march(o, d, tmax=TMAX_M, maxit=MAXIT)
            hitf[s:s + k] = h.reshape(k, D)
            dist[s:s + k] = np.where(h >= 0, t, np.inf).reshape(k, D)
            hh = np.flatnonzero(h >= 0)
            nn = np.zeros((len(o), 3), np.float32)
            if len(hh):
                nn[hh] = grid.view_normals(o[hh], d[hh], t[hh])
            nrm[s:s + k] = nn.reshape(k, D, 3)
        if workers > 1:                                   # N3: chunks write rows of their own: same numbers in any order
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(workers) as ex:
                list(ex.map(one, range(0, V, chunk)))
        else:
            for s in range(0, V, chunk):
                one(s)
        near = (dist < ENCLOSED_M).astype(float) @ w / w.sum()
        keep = near <= ENCLOSED_SHARE
        self.dropped_enclosed = int((~keep).sum())
        vps, hitf, dist, nrm = vps[keep], hitf[keep], dist[keep], nrm[keep]
        self.tier = (np.zeros(V, np.int64) if tier is None else np.asarray(tier))[keep]
        V = len(vps)
        self.vps, self.dirs, self.w = vps, dirs, w
        hit = hitf >= 0
        hv, hd = np.nonzero(hit)
        hp = vps[hv] + dirs[hd] * dist[hv, hd][:, None]
        keys, inv = np.unique(hitf[hv, hd], return_inverse=True)
        inv = inv.reshape(-1)
        T = len(keys)
        cnt = np.bincount(inv, minlength=T)
        self.voxel = keys
        self.pos = np.zeros((T, 3))
        np.add.at(self.pos, inv, hp)
        self.pos /= cnt[:, None]
        ns = np.zeros((T, 3))
        np.add.at(ns, inv, nrm[hv, hd].astype(np.float64))
        ln = np.linalg.norm(ns, axis=1)
        self.normal = np.where((ln > 1e-6)[:, None], ns / np.maximum(ln, 1e-12)[:, None], 0.0)
        r = dist[hv, hd]
        need = np.clip(1000.0 * alpha * r, g_min_mm, base_mm) / 1000.0 * (2 ** octaves)   # m per px
        self.need = np.full(T, np.inf)
        np.minimum.at(self.need, inv, need)
        o = np.argsort(need, kind="stable")
        _, first = np.unique(inv[o], return_index=True)
        self.view_dir = dirs[hd[o[first]]]
        self.view_dist = r[o[first]]
        self.weight = np.bincount(inv, weights=w[hd], minlength=T)
        sid = np.full((V, D), -1, np.int64)
        sid[hv, hd] = inv
        self.sid = sid
        self.sky = np.unique(np.nonzero(~hit)[1])
        self.rays = V * D

    def __len__(self):
        return len(self.pos)


def view_list(tree):
    """Generated views of a tree.json in order: dicts c (centre), R (rub axes as columns), hfov, w, h, pitch."""
    gen = sorted((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    out = []
    for v in gen:
        m = np.asarray(v["c2w"], np.float64)
        R = m[:3, :3]
        out.append({"id": v.get("id"), "c": m[:3, 3], "R": R, "hfov": float(v["fov_h_deg"]),
                    "w": int(v.get("w") or 16), "h": int(v.get("h") or 9),
                    "pitch": math.degrees(math.asin(float(np.clip(-R[2, 2], -1.0, 1.0))))})
    return out


def _frustum(v, pos, border=BORDER):
    th = math.tan(math.radians(v["hfov"]) / 2) * (1 - border)
    tv = th * v["h"] / v["w"]
    rel = pos - v["c"]
    loc = rel @ v["R"]
    z = -loc[:, 2]
    return rel, (z > 1e-6) & (np.abs(loc[:, 0]) <= th * z) & (np.abs(loc[:, 1]) <= tv * z)


def cover_pairs(grid, tg, views, targets=None, batch=1_500_000, tol_vox=HIT_TOL_VOX):
    """Covering (view, target) pairs (v2b ``surface_cover``) over ``targets`` (default all). -> (view ids, target ids)."""
    idx = np.arange(len(tg)) if targets is None else np.asarray(targets, np.int64)
    pos, nrm, nd, vd = tg.pos[idx], tg.normal[idx], tg.need[idx], tg.view_dir[idx]
    flat = np.linalg.norm(nrm, axis=1) < 1e-6
    cos_inc, cos_los = math.cos(math.radians(INC_DEG)), math.cos(math.radians(LOS_DEG))
    out_c, out_s, buf_c, buf_s, buf_d, nbuf = [], [], [], [], [], 0

    def flush():
        if not buf_c:
            return
        ci, si, dd = np.concatenate(buf_c), np.concatenate(buf_s), np.concatenate(buf_d)
        buf_c.clear(), buf_s.clear(), buf_d.clear()
        if not len(ci):
            return
        C = np.array([views[k]["c"] for k in range(len(views))])
        o = C[ci]
        d = (pos[si] - o) / np.maximum(dd, 1e-12)[:, None]
        h, t = grid.march(o, d, tmax=float(dd.max()) + 1.0, maxit=MAXIT)
        ok = (h < 0) | (t >= dd - tol_vox * grid.vox)
        out_c.append(ci[ok])
        out_s.append(idx[si[ok]])
        buf_c.clear(), buf_s.clear(), buf_d.clear()

    for k, v in enumerate(views):
        rel, ok = _frustum(v, pos)
        d = np.linalg.norm(rel, axis=1)
        gpx = 2 * math.tan(math.radians(v["hfov"]) / 2) / v["w"]
        ok &= gpx * d <= nd
        ok &= flat | (-np.einsum("ij,ij->i", rel, nrm) >= cos_inc * d) | (np.einsum("ij,ij->i", rel, vd) >= cos_los * d)
        i = np.flatnonzero(ok)
        buf_c.append(np.full(len(i), k, np.int64))
        buf_s.append(i)
        buf_d.append(d[i])
        nbuf += len(i)
        if nbuf >= batch:
            flush()
            nbuf = 0
    flush()
    if not out_c:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(out_c), np.concatenate(out_s)


def sky_texels_covered(grid, tg, views):
    """Bool per cube texel: a sky texel lies in a view's frustum (2 % border) and the view's own ray leaves the grid."""
    ok = np.zeros(len(tg.dirs), bool)
    D = tg.dirs[tg.sky]
    for v in views:
        _, inside = _frustum(v, v["c"] + D)
        k = np.flatnonzero(inside & ~ok[tg.sky])
        if len(k):
            h, _ = grid.march(np.repeat(v["c"][None], len(k), 0), D[k], tmax=TMAX_M, maxit=MAXIT)
            ok[tg.sky[k[h < 0]]] = True
    return ok


def hole_metric(tg, s_ok, sky_ok):
    """v2b ``HoleTargets.metric``: per viewpoint the uncovered solid angle / 4 pi; mean, max, sky and surface parts."""
    hit = tg.sid >= 0
    cov = np.where(hit, s_ok[np.maximum(tg.sid, 0)], sky_ok[None, :].repeat(len(tg.vps), 0))
    W = tg.w[None, :]
    tot = tg.w.sum()
    hole = ((~cov) * W).sum(1) / tot
    hole_sky = ((~cov & ~hit) * W).sum(1) / tot
    return {"hole_mean": round(float(hole.mean()), 4), "hole_max": round(float(hole.max()), 4),
            "hole_sky_mean": round(float(hole_sky.mean()), 4),
            "hole_surface_mean": round(float((hole - hole_sky).mean()), 4),
            "sky_share_mean": round(float(((~hit) * W).sum(1).mean() / tot), 4),
            "viewpoints_with_hole_le_1pct": round(float(np.mean(hole <= 0.01)), 4)}


def pair_mask(tg, views, ci, si, deg=PAIR_DEG, cap=PAIR_CAP):
    """Bool per target: two covering views at a triangulation angle within ``deg`` (first ``cap`` views per target)."""
    has = np.zeros(len(tg), bool)
    if not len(ci):
        return has
    C = np.array([v["c"] for v in views])
    o = np.lexsort((ci, si))
    ci, si = ci[o], si[o]
    st = np.flatnonzero(np.r_[True, si[1:] != si[:-1]])
    en = np.r_[st[1:], len(si)]
    lo, hi = math.cos(math.radians(deg[1])), math.cos(math.radians(deg[0]))
    big = (en - st) >= 2
    for a, b in zip(st[big], en[big]):
        cc = np.unique(ci[a:b])[:cap]
        if len(cc) < 2:
            continue
        u = C[cc] - tg.pos[si[a]]
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-12)
        G = u @ u.T
        if np.any((G >= lo) & (G <= hi)):
            has[si[a]] = True
    return has


STAGES = ("in no view's frustum", "in a frustum, GSD coarser than the need", "GSD met, incidence and line of sight fail",
          "all geometric tests pass, the ray is blocked")


def diagnose(tg, views, cov, targets=None):
    """Why uncovered targets are uncovered: per target the furthest test any view passes (STAGES), weighted."""
    idx = np.flatnonzero(~cov) if targets is None else np.asarray(targets)[~cov[np.asarray(targets)]]
    base = tg.weight.sum() if targets is None else tg.weight[np.asarray(targets)].sum()
    pos, nrm, nd, vd = tg.pos[idx], tg.normal[idx], tg.need[idx], tg.view_dir[idx]
    flat = np.linalg.norm(nrm, axis=1) < 1e-6
    cos_inc, cos_los = math.cos(math.radians(INC_DEG)), math.cos(math.radians(LOS_DEG))
    stage = np.zeros(len(idx), np.int8)
    for v in views:
        rel, f = _frustum(v, pos)
        d = np.linalg.norm(rel, axis=1)
        g = f & (2 * math.tan(math.radians(v["hfov"]) / 2) / v["w"] * d <= nd)
        ang = g & (flat | (-np.einsum("ij,ij->i", rel, nrm) >= cos_inc * d) | (np.einsum("ij,ij->i", rel, vd) >= cos_los * d))
        stage = np.maximum(stage, np.where(ang, 3, np.where(g, 2, np.where(f, 1, 0))).astype(np.int8))
    W = tg.weight[idx]
    r = tg.view_dist[idx]
    o = np.argsort(r)
    cw = np.cumsum(W[o])
    return {"uncovered_share": round(float(W.sum() / base), 4),
            "by_stage_share_of_uncovered": {STAGES[k]: round(float(W[stage == k].sum() / max(W.sum(), 1e-12)), 4)
                                            for k in range(4)},
            "uncovered_viewer_dist_m_weighted_median": round(float(r[o][np.searchsorted(cw, cw[-1] / 2)]), 2)
            if len(o) else None}


def evaluate(grid, tg, views, targets=None, gsd_floor_m=0.0):
    """Coverage report of a view list in its order: weighted shares, pair and tops shares, the curve, v2b hole metric.
    S20 Z6: vppd floors the GSD at ``gsd_floor_m`` (the scene's ``gsd_floor_mm``, 0 = off); the ``_floor30`` keys
    repeat it at GSD_FLOOR_M (mexica's measured 30 mm/px) for comparison."""
    ci, si = cover_pairs(grid, tg, views, targets)
    W = tg.weight.copy()
    if targets is not None:            # a target sample: shares over the sample, same weights
        m = np.zeros(len(tg), bool)
        m[np.asarray(targets)] = True
        W = np.where(m, W, 0.0)
    tot = W.sum()
    cov = np.zeros(len(tg), bool)
    cov[si] = True
    first = np.full(len(tg), len(views), np.int64)
    np.minimum.at(first, si, ci)
    curve = np.cumsum(np.bincount(first, weights=W, minlength=len(views) + 1)[:len(views)]) / tot
    pair = pair_mask(tg, views, ci, si)
    pitch = np.array([v["pitch"] for v in views])
    top_ok = np.zeros(len(tg), bool)
    if len(ci):                        # V3: the camera stands above the target (the ray descends >= TOP_RAY_DEG)
        rel = np.array([v["c"] for v in views])[ci] - tg.pos[si]
        top_ok[si[rel[:, 2] >= math.sin(math.radians(TOP_RAY_DEG)) * np.linalg.norm(rel, axis=1)]] = True
    up = tg.normal @ UP > TOP_COS
    best = np.zeros(len(tg))           # S19 Y6: vppd, the best view's frame px per degree of the viewer's eye
    best30 = np.zeros(len(tg))         # S20 Z6: the same with the mexica floor GSD_FLOOR_M, for the reports
    if len(ci):
        ax = np.array([np.asarray(v["R"], np.float64)[:, 2] for v in views])
        fpx = np.array([v["w"] / 2.0 / math.tan(math.radians(v["hfov"]) / 2.0) for v in views])
        dc = np.maximum(np.linalg.norm(rel, axis=1), 1e-12)
        cos = np.clip(np.einsum("nd,nd->n", rel, ax[ci]) / dc, 1e-6, 1.0)
        gsd = dc * cos ** OFFAXIS_EXP / fpx[ci]                                # m per frame px at the target
        np.maximum.at(best, si, (math.pi / 180.0) * tg.view_dist[si] / np.maximum(gsd, max(gsd_floor_m, 1e-9)))
        np.maximum.at(best30, si, (math.pi / 180.0) * tg.view_dist[si] / np.maximum(gsd, GSD_FLOOR_M))
    sky_ok = sky_texels_covered(grid, tg, views)

    def first_k(q):
        k = np.flatnonzero(curve >= q)
        return int(k[0]) + 1 if len(k) else None

    Wup = W[up].sum()
    rep = {"views": len(views), "targets": int((W > 0).sum()), "pairs_covering": int(len(ci)),
           "coverage": round(float(W[cov].sum() / tot), 4),
           "coverage_count": round(float(cov[W > 0].mean()), 4),
           "pair_share": round(float(W[pair].sum() / tot), 4),
           "vppd_min": VPPD_MIN, "coverage_at_detail": round(float(W[cov & (best >= VPPD_MIN)].sum() / tot), 4),
           "vppd15_share_of_covered": round(float(W[cov & (best >= VPPD_MIN)].sum() / max(W[cov].sum(), 1e-12)), 4),
           "vppd24_share_of_covered": round(float(W[cov & (best >= VPPD_REF)].sum() / max(W[cov].sum(), 1e-12)), 4),
           "gsd_floor_mm": round(1000.0 * float(gsd_floor_m), 3),
           "vppd15_share_of_covered_floor30": round(float(W[cov & (best30 >= VPPD_MIN)].sum()
                                                          / max(W[cov].sum(), 1e-12)), 4),
           "coverage_at_detail_floor30": round(float(W[cov & (best30 >= VPPD_MIN)].sum() / tot), 4),
           "pair_share_of_covered": round(float(W[pair].sum() / max(W[cov].sum(), 1e-12)), 4),
           "tops_share": round(float(W[up & top_ok].sum() / Wup), 4) if Wup > 0 else None,
           "up_facing_share": round(float(Wup / tot), 4),
           "views_down_le_-20": int((pitch <= TOP_PITCH_DEG).sum()),
           "views_for_0.5": first_k(0.5), "views_for_0.6": first_k(0.6), "views_for_0.8": first_k(0.8),
           "sky_texels": int(len(tg.sky)), "sky_texels_covered": int(sky_ok[tg.sky].sum()),
           "hole": hole_metric(tg, cov, sky_ok) if targets is None else None,
           "curve": np.round(curve, 4).tolist()}
    return rep, cov, pair


def tree_measure(grid, tree, tiers_up=EVAL_TIERS, need_factor=NEED_FACTOR, max_targets=100_000, seed=0,
                 cam_height=EYE_M, gsd_floor_m=None):
    """S18 V3: the viewer measure of a tree.json: zone from its trunk (the first generated view's node), test
    viewpoints with ``tiers_up`` layers, need x ``need_factor``, every frame at ATLAS_W x ATLAS_H; at most
    ``max_targets`` targets (uniform sample, seed 0). -> (report, Targets, sample, covered, pair)."""
    import time
    t0 = time.perf_counter()
    views = [dict(v, w=ATLAS_W, h=ATLAS_H) for v in view_list(tree)]
    v0 = min((v for v in tree["views"] if v.get("order")), key=lambda v: v["order"])
    trunk = next(np.asarray(n["position"], np.float64) for n in tree["nodes"] if n["id"] == v0["node"])
    Z, zst = viewer_zone(grid, trunk)
    vps, tier = zone_viewpoints(grid, Z, tiers_up=tiers_up, cam_height=cam_height)
    tg = Targets(grid, vps, tier)
    if gsd_floor_m is None:            # S20 Z6: the tree's per-scene setting (0 = off)
        gsd_floor_m = float((tree.get("settings") or {}).get("gsd_floor_mm") or 0.0) / 1000.0
    tg.need = np.maximum(tg.need * need_factor, gsd_floor_m)
    sample = None
    if max_targets and len(tg) > max_targets:
        sample = np.sort(np.random.default_rng(seed).choice(len(tg), max_targets, replace=False))
    t1 = time.perf_counter()
    rep, cov, pair = evaluate(grid, tg, views, sample, gsd_floor_m=gsd_floor_m)
    rep.update(zone_m2=zst["area_m2"], viewpoints=int(len(tg.vps)), targets_all=int(len(tg)),
               sampled=None if sample is None else int(len(sample)), tiers_up=int(tiers_up), need_factor=need_factor,
               frame=[ATLAS_W, ATLAS_H], seconds={"targets": round(t1 - t0, 1), "cover": round(time.perf_counter() - t1, 1)})
    return rep, tg, sample, cov, pair
