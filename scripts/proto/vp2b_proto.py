"""PROTOTYPE for docs/design/view-planning-v2.md §2.12-2.15 (v2b: no holes). Not the planner: numbers for the design.

On one scene:
1. Test viewpoints: viewer-zone probes (path, point), the flight volume grid, the input camera, a viewing ring around a
   hero point that is not a zone. From each, the full sphere of directions as a cube map (6 x N x N texels, straight
   up included) is ray-cast in the occupancy: a texel hits a surface sample or is sky/far (leaves the modelled world).
2. Hole metric: share of the sphere (solid angle) from a test viewpoint whose target no planned view covers at
   sufficient resolution. Surface: a view sees the sample (visibility of spec §4.4), incidence <= 75 deg (Koch 2019
   zero), view GSD <= 2^HOLE_OCTAVES x the display-limited GSD from that viewpoint. Sky/far: a view's frustum holds
   the direction and its own ray along it leaves the world unblocked (dome at infinity, Street Gaussians / PVG cube
   map).
3. Plans: "v2" = the v2 design (vp2_proto selection); "v2b" = v2 with the azimuth-quadrant term (Roberts 2017
   direction coverage, coarse) plus the coverage pass: greedy weighted set cover (Chvatal 1979) over the uncovered
   targets with sphere rigs at the test viewpoints (rows by panorama practice, zenith and nadir) and a lattice fallback.
   "v2b budget" = v2b with only level 1 of detail, coverage pass again: lower detail, still no holes.
4. Prints one JSON object (and writes it with --out); --cameras writes the camera list for the display.

Run: python -X utf8 scripts/proto/vp2b_proto.py examples/egypt-canal/hero-boat.yaml --out work/vp2b/hero-boat.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vp2_proto as P  # noqa: E402  (puts the repository on sys.path)

from gigasplat import units  # noqa: E402
from gigasplat.detail.viewer import probe_points  # noqa: E402
from gigasplat.plan import pipeline  # noqa: E402
from gigasplat.plan.batching import Request, price_request  # noqa: E402
from gigasplat.plan.candidates import look_at_many, tangent_frame, thin  # noqa: E402
from gigasplat.plan.estimate import plan_with_caps  # noqa: E402
from gigasplat.plan.gsd import distance_for_gsd, pair_gsd_m  # noqa: E402
from gigasplat.plan.visibility import (  # noqa: E402
    Occupancy,
    first_hit,
    pack_keys,
    segment_blocked,
    visibility_occupancy,
    visible_pairs,
)
from gigasplat.scene import load_l0_splats, load_scene  # noqa: E402

CUBE_N = 24  # texels per cube-face edge: 3,456 directions, 3.75 deg texels (ours; finer changes the share < 1 pt)
HOLE_OCTAVES = 2  # sufficient = view GSD <= 4 x the display-limited GSD from the viewpoint (ours; budget room)
HIT_TOL_VOX = 2.0  # a camera ray "reaches" a target when its first hit is at most 2 voxels before it (dilated shell)
INC_HOLE = 75.0  # Koch et al. 2019: incidence reward 0 above 75 deg
RIG_RADIUS_M = 0.35  # F6 rig views stand this far from the viewpoint, each at its own position (ours: a head box)
LOS_DEG = 30.0  # a view within this angle of the viewer's line of sight covers a target at any incidence (ours; the
# same 30 deg as the viewer alignment of test 5)
PANO_OVERLAP = 0.2  # PTGui gigapixel default overlap between neighbouring shots
QUAD_BAND = (30.0, 75.0)  # azimuth quadrants count for views 30-75 deg from the normal (45 deg obliques, ours)
HOLE_GRID_MAX = 64_000_000  # cells of the dense hole grid (64 MB bool + its distance field; laptop budget)
DENSE_HOLE_V_M = 0.25  # voxel for helpers that build their own hole grid (vp2b_order.py)
MAX_SPLATS_LAPTOP = 600_000  # above this, run on a decimated copy (vp2b_decimate.py) unless --allow-full
MIN_FREE_GB = 1.5  # refuse to start below this much available memory (16 GB laptop, 2026-12-20 freeze)
Y = np.array([0.0, 1.0, 0.0])


# ------------------------------------------------------------------------------------------------ sphere directions

def _face_dirs(face, a, b):
    one = np.ones_like(a)
    return {0: (one, -b, -a), 1: (-one, -b, a), 2: (a, one, b), 3: (a, -one, -b), 4: (a, -b, one),
            5: (-a, -b, -one)}[face]


def cube_dirs(n=CUBE_N):
    """Unit directions of the texel centres of a cube map and their exact solid angles (sum 4 pi). Greene 1986 cube
    projection; texel solid angle from f(x, y) = atan2(xy, sqrt(x^2 + y^2 + 1)) at the texel corners."""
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


def pano_rows(hfov_deg, vfov_deg, overlap=PANO_OVERLAP):
    """Forward directions of a full-sphere rig: rows every (1 - overlap) x vfov from the horizon, per row a yaw step of
    (1 - overlap) x the row's narrowest azimuth span, zenith and nadir shots (PTGui FAQ: extra shots up and down)."""
    step = (1.0 - overlap) * vfov_deg
    rows = [0.0]
    k = 1
    while k * step + vfov_deg / 2 < 90.0 - 1e-9:
        rows += [k * step, -k * step]
        k += 1
    out = []
    for p in rows:
        e_min = max(0.0, abs(p) - vfov_deg / 2)
        span = min(360.0, hfov_deg / max(math.cos(math.radians(e_min)), 1e-6))
        n = max(1, math.ceil(360.0 / ((1.0 - overlap) * span) - 1e-9))
        out += [(360.0 * i / n, p) for i in range(n)]
    out += [(0.0, 90.0), (0.0, -90.0)]
    return out


def memory_guard(n_splats, allow_full=False):
    """Machine budget (16 GB RAM laptop, other agents running): refuse a full multi-million-splat world and refuse to
    start with less than MIN_FREE_GB available. -> available GB."""
    import psutil
    avail = psutil.virtual_memory().available / 2 ** 30
    if avail < MIN_FREE_GB:
        raise SystemExit(f"only {avail:.1f} GB available (< {MIN_FREE_GB}); stop other jobs first")
    if n_splats > MAX_SPLATS_LAPTOP and not allow_full:
        raise SystemExit(f"{n_splats} splats > {MAX_SPLATS_LAPTOP}: run on a decimated copy (vp2b_decimate.py)")
    return round(avail, 1)


def peak_rss_gb():
    import psutil
    mi = psutil.Process().memory_info()
    return round(getattr(mi, "peak_wset", mi.rss) / 2 ** 30, 2)


def yp_to_dir(yaw, pitch):
    a, b = np.radians(yaw), np.radians(pitch)
    return np.stack([np.cos(b) * np.cos(a), np.sin(b), np.cos(b) * np.sin(a)], -1)


# ------------------------------------------------------------------------------------------------ viewpoints, rays

def dense_occupancy(pos, v0, pct=0.5, pad=2.0, max_cells=HOLE_GRID_MAX):
    """Dense occupancy (dilated one ring) of points: voxel v0, grown x1.25 until the box fits ``max_cells``; the box is
    the [pct, 100 - pct] percentile box of the points padded by ``pad`` (outliers and a far sky shell of splats lie
    outside it, and rays toward them leave the world, i.e. read as sky/far). -> (Occupancy, voxel, box lo, box hi)."""
    lo = np.percentile(pos, pct, axis=0) - pad
    hi = np.percentile(pos, 100 - pct, axis=0) + pad
    v = float(v0)
    while np.prod(np.ceil((hi - lo) / v) + 3) > max_cells:
        v *= 1.25
    p = pos[np.all((pos >= lo) & (pos <= hi), axis=1)]
    ijk = np.floor((p - lo) / v).astype(np.int64)
    return Occupancy(np.unique(pack_keys(ijk)), v, lo, dilate=1), v, lo, hi


def hole_occupancy(prep, splats):
    """The occupancy hole rays march on: the planner's visibility grid when it is dense; else a dense grid at the
    planner's visibility voxel (or the next size that fits HOLE_GRID_MAX cells) over the robust box of the opaque splat
    centres (opacity >= 0.1, as the proxy), dilated one ring. (A 0.5 m grid dilated one ring reaches 1-1.5 m above the
    ground, so rays from eye height graze it a few metres out: measured on splats-1, median first hit 3.5 m.)"""
    occ = visibility_occupancy(prep.proxy)
    if occ.grid is not None:
        return occ
    v0 = prep.proxy.vis_v or prep.proxy.v
    op = splats.opacity_lin() if callable(splats.opacity_lin) else splats.opacity_lin
    occ, v, lo, hi = dense_occupancy(np.asarray(splats.pos, np.float64)[op >= 0.1], v0)
    return occ


def test_viewpoints(prep, occ, drone_step_m=20.0):
    """-> (points V x 3, kinds list)."""
    sc, params = prep.scene, prep.params
    f = params.factor
    pts, kinds = [], []
    z = probe_points(sc.detail.primitives, sc.viewer.eye_height_m, f)
    pts += list(z)
    kinds += ["zone"] * len(z)
    for p in sc.detail.primitives:
        if p.kind == "volume":
            lo, hi = np.asarray(p.box_min_m, float) / f, np.asarray(p.box_max_m, float) / f
            st = units.m_to_world(drone_step_m, f)
            xs, zs = np.arange(lo[0], hi[0] + 1e-9, st), np.arange(lo[2], hi[2] + 1e-9, st)
            ys = [lo[1] + units.m_to_world(2.0, f), 0.5 * (lo[1] + hi[1]), hi[1]]
            g = np.stack(np.meshgrid(xs, ys, zs, indexing="ij"), -1).reshape(-1, 3)
            pts += list(g)
            kinds += ["volume"] * len(g)
        if p.kind == "point" and not p.is_viewer_zone:  # viewing ring: where a person reads the object from (ours)
            P0 = np.asarray(p.at_m, float) / f
            g_mm = float(prep.field.g_min_mm)
            r = 2.0 * float(distance_for_gsd(units.mm_to_m(g_mm) / f, params.hfov_deg, params.width, f))
            for el in (0.0, 22.5):
                for az in range(0, 360, 30):
                    pts.append(P0 + r * yp_to_dir(az, el))
                    kinds.append("ring")
    if prep.l0_cameras:
        pts.append(np.asarray(prep.l0_cameras[0].centre, float))
        kinds.append("input")
    pts = np.asarray(pts, float).reshape(-1, 3)
    ok = ~occ.at(pts)
    if params.water_y is not None:
        ok &= pts[:, 1] > params.water_y + units.m_to_world(0.1, f)
    ok &= ~prep.occ_near.at(pts)
    return pts[ok], [k for k, o in zip(kinds, ok) if o]


def ray_range(occ):
    lo = occ.origin + occ.lo * occ.v
    hi = occ.origin + (occ.hi + 1) * occ.v
    return float(np.linalg.norm(hi - lo)) + 2 * occ.v


def cast(occ, origins, dirs):
    """Distance to the first occupied cell along each ray (inf = leaves the world). origins R x 3, dirs R x 3."""
    step = occ.v / 2.0
    n = int(ray_range(occ) / step) + 1
    k = first_hit(occ, origins, dirs, n, step)
    return np.where(k >= 0, k * step, np.inf)


# ------------------------------------------------------------------------------------------------ coverage tests

class HoleTargets:
    """What a viewer sees from the test viewpoints. Per viewpoint and cube texel: the first hit (a surface target) or
    sky/far. Surface targets = hit points merged per occupancy voxel; normal = the proxy normal of the nearest sample,
    turned to the side the rays arrive from (proxy normals face the input camera, so a far side carries a flipped
    normal); need = the coarsest acceptable view GSD (2^HOLE_OCTAVES x the display-limited GSD from the viewpoint,
    the finest over the viewpoints that see the target).
    Viewpoints that are not a free head position are dropped: more than ENCLOSED_SHARE of the sphere hits a surface
    closer than ENCLOSED_M (inside a hull or wedged against a solid; ours)."""

    ENCLOSED_M, ENCLOSED_SHARE = 0.5, 0.25

    def __init__(self, prep, occ, vps, dirs, w, kinds=None):
        params = prep.params
        f = params.factor
        V, D = len(vps), len(dirs)
        org = np.repeat(vps, D, 0)
        dd = np.tile(dirs, (V, 1))
        t0 = time.perf_counter()
        dist = cast(occ, org, dd).reshape(V, D)
        self.cast_s = time.perf_counter() - t0
        self.rays = V * D
        near = (dist < units.m_to_world(self.ENCLOSED_M, f)).astype(float) @ w / w.sum()
        keep = (near <= self.ENCLOSED_SHARE) | (np.array(kinds or [""] * V) == "input")
        self.keep = keep
        vps, dist, V = vps[keep], dist[keep], int(keep.sum())
        org = np.repeat(vps, D, 0)
        dd = np.tile(dirs, (V, 1))
        self.vps, self.dirs, self.w, self.dist = vps, dirs, w, dist
        hit = np.isfinite(dist)
        hp = org[hit.reshape(-1)] + dd[hit.reshape(-1)] * dist[hit][:, None]
        key = np.floor((hp - occ.origin) / occ.v).astype(np.int64)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        T = len(first)
        cnt = np.bincount(inv, minlength=T)
        pos = np.zeros((T, 3))
        np.add.at(pos, inv, hp)
        self.pos = pos / cnt[:, None]
        _, self.near_sample = cKDTree(prep.proxy.pos).query(self.pos)
        n0 = prep.proxy.normal[self.near_sample]
        side = np.zeros(T)
        np.add.at(side, inv, -np.einsum("ij,ij->i", dd[hit.reshape(-1)], n0[inv]))
        nrm = np.where((side < 0)[:, None], -n0, n0)
        self.flipped = int(np.sum(side < 0))
        # a normal that points into the solid (the nearest sample belongs to another face, e.g. at a corner): use the
        # free-space normal of the occupancy, mean of the free directions among the 26 neighbours at 2 voxels
        nb = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)],
                      float)
        nb /= np.linalg.norm(nb, axis=1, keepdims=True)
        into = occ.at(self.pos + 2 * occ.v * nrm)
        if into.any():
            q = self.pos[into][:, None, :] + 2 * occ.v * nb[None]
            free = ~occ.at(q.reshape(-1, 3)).reshape(-1, len(nb))
            fn = free.astype(float) @ nb
            ln = np.linalg.norm(fn, axis=1)
            fn = np.where((ln > 1e-9)[:, None], fn / np.maximum(ln, 1e-12)[:, None], nrm[into])
            nrm[into] = fn
        self.normal = nrm
        self.normal_into_solid = int(into.sum())
        sid = np.full((V, D), -1, np.int64)
        sid[hit] = inv
        self.sid = sid
        fld = prep.field
        r_m = units.world_to_m(np.where(hit, dist, 0.0), f)
        g_disp_mm = np.clip(1000.0 * fld.alpha * r_m, fld.g_min_mm, fld.base_gsd_mm)
        self.need = units.m_to_world(units.mm_to_m(g_disp_mm), f) * (2 ** HOLE_OCTAVES)  # world units per px
        need_s = np.full(T, np.inf)
        np.minimum.at(need_s, inv, self.need[hit])
        self.need_s = need_s
        # the viewer's line of sight to each target: the ray of the hit with the finest need (the nearest viewer)
        o = np.argsort(self.need[hit], kind="stable")
        _, first_o = np.unique(inv[o], return_index=True)
        self.view_dir = dd[hit.reshape(-1)][o[first_o]]
        self.samples = np.arange(T)
        self.sky = np.unique(np.nonzero(~hit)[1])

    def metric(self, s_ok, sky_ok):
        """s_ok: bool per surface target; sky_ok: bool per texel. -> dict of shares."""
        hit = self.sid >= 0
        cov = np.where(hit, s_ok[np.maximum(self.sid, 0)], sky_ok[None, :].repeat(len(self.vps), 0))
        W = self.w[None, :]
        tot = self.w.sum()
        hole = ((~cov) * W).sum(1) / tot
        hole_sky = ((~cov & ~hit) * W).sum(1) / tot
        up = self.dirs[:, 1] > math.sin(math.radians(30))
        hole_over = ((~cov & hit & up[None]) * W).sum(1) / tot
        return {"hole_mean": float(hole.mean()), "hole_max": float(hole.max()), "hole_sky_mean": float(hole_sky.mean()),
                "hole_surface_mean": float((hole - hole_sky).mean()), "hole_overhead_surface_mean": float(hole_over.mean()),
                "sky_share_mean": float(((~hit) * W).sum(1).mean() / tot),
                "viewpoints_with_hole_le_1pct": float(np.mean(hole <= 0.01)), "per_viewpoint": hole.tolist()}


def surface_cover(prep, occ, c2w, ht, targets, cam_chunk=32):
    """Best (smallest) view GSD per surface target over the views that see it. A view sees a target when the target
    lies in its frustum (2 % border), at incidence <= 75 deg and GSD <= its need, and the ray from the view's centre
    reaches it: first hit no earlier than HIT_TOL_VOX voxels before the target, the same march that defines the
    targets. (v2b: spec §4.4 `visible_pairs` starts its march 2.5 voxels out along the sample normal, so on a
    generated world with noisy normals the start lands in nearby geometry and a seen target reads as hidden.)
    Incidence: <= 75 deg to the target normal, OR the view looks along the viewer's own line of sight (within LOS_DEG):
    such a frame shows the target as the viewer sees it (a light field records the rays a viewer needs, Overbeck et
    al. 2018 §7.2), whatever a noisy generated normal says (PCA normals are 42 deg off the fused surface, §2.13).
    -> (best GSD per target of `targets`, view ids, target positions in `targets`)."""
    params = prep.params
    pos, nrm, nd, vd = ht.pos[targets], ht.normal[targets], ht.need_s[targets], ht.view_dir[targets]
    cos_los = math.cos(math.radians(LOS_DEG))
    th = math.tan(math.radians(params.hfov_deg) / 2) * (1 - 0.02)
    tv = th * params.height / params.width
    gpx = 2 * math.tan(math.radians(params.hfov_deg) / 2) / params.width  # GSD per unit distance (world/px)
    cos_inc = math.cos(math.radians(INC_HOLE))
    pc, ps, pd = [], [], []
    for v in range(len(c2w)):
        R, c = c2w[v, :3, :3], c2w[v, :3, 3]
        rel = pos - c
        loc = rel @ R
        z = -loc[:, 2]
        d = np.linalg.norm(rel, axis=1)
        ok = (z > 1e-6) & (np.abs(loc[:, 0]) <= th * z) & (np.abs(loc[:, 1]) <= tv * z) & (gpx * d <= nd)
        ok &= (-np.einsum("ij,ij->i", rel, nrm) >= cos_inc * d) | (np.einsum("ij,ij->i", rel, vd) >= cos_los * d)
        i = np.nonzero(ok)[0]
        pc.append(np.full(len(i), v))
        ps.append(i)
        pd.append(d[i])
    ci, si, dd = np.concatenate(pc).astype(np.int64), np.concatenate(ps).astype(np.int64), np.concatenate(pd)
    best = np.full(len(targets), np.inf)
    if not len(ci):
        return best, ci, si
    step = occ.v / 2.0
    tol = HIT_TOL_VOX * occ.v
    n = np.maximum(((dd - tol) / step).astype(np.int64), 0)
    dirs = (pos[si] - c2w[ci, :3, 3]) / np.maximum(dd, 1e-12)[:, None]
    k = first_hit(occ, c2w[ci, :3, 3], dirs, n, step)
    vis = k < 0
    ci, si, g = ci[vis], si[vis], gpx * dd[vis]
    np.minimum.at(best, si, g)
    return best, ci, si


def sky_cover(prep, occ, c2w, dirs, texels):
    """Pairs (view, texel index into `texels`) where the view's frustum (2 % border) holds the texel direction and its
    own ray along it leaves the world."""
    params = prep.params
    t = math.tan(math.radians(params.hfov_deg) / 2)
    tv = t * params.height / params.width
    D = dirs[texels]
    out_c, out_t = [], []
    for v in range(len(c2w)):
        R = c2w[v, :3, :3]
        loc = D @ R  # camera coords (rub: looks -Z)
        z = -loc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            x, y = loc[:, 0] / z, loc[:, 1] / z
        inside = (z > 0) & (np.abs(x) <= 0.96 * t) & (np.abs(y) <= 0.96 * tv)
        k = np.nonzero(inside)[0]
        if len(k):
            out_c.append(np.full(len(k), v))
            out_t.append(k)
    if not out_c:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    ci, ti = np.concatenate(out_c), np.concatenate(out_t)
    free = ~np.isfinite(cast(occ, c2w[ci, :3, 3], D[ti]))
    return ci[free], ti[free]


def evaluate(prep, occ, ht, c2w):
    best, _, _ = surface_cover(prep, occ, c2w, ht, ht.samples)
    s_ok = np.isfinite(best)
    ci, ti = sky_cover(prep, occ, c2w, ht.dirs, ht.sky)
    sky_ok = np.zeros(len(ht.dirs), bool)
    sky_ok[ht.sky[ti]] = True
    return ht.metric(s_ok, sky_ok), s_ok, sky_ok


# ------------------------------------------------------------------------------------------------ coverage pass

def rig_candidates(prep, vps, offsets_m=(0.0,)):
    params = prep.params
    vfov = math.degrees(2 * math.atan(math.tan(math.radians(params.hfov_deg) / 2) * params.height / params.width))
    yp = pano_rows(params.hfov_deg, vfov)
    d = yp_to_dir(np.array([a for a, _ in yp]), np.array([b for _, b in yp]))
    # D29 / Atlas scene.md: "each has its own position" (views that only turn in place add little, and a request of one
    # centre returns no depth): every rig view stands RIG_RADIUS_M behind the viewpoint along its own look direction
    # (an outward-facing rig around the head, as light-field rigs record a head-sized viewing volume, Overbeck et al.
    # 2018); in front of it where that is solid, at the viewpoint only where both are
    C, T = [], []
    r = units.m_to_world(RIG_RADIUS_M, params.factor)
    for off in offsets_m:
        c = vps + units.m_to_world(off, params.factor) * Y
        cc, dd = np.repeat(c, len(d), 0), np.tile(d, (len(c), 1))
        pick = cc.copy()
        for s in (+1.0, -1.0):
            cand = cc - s * r * dd
            free = ~P.reject_mask(cand, params, prep.occ_near)
            todo = np.all(pick == cc, axis=1) & free
            pick[todo] = cand[todo]
        C.append(pick)
        T.append(pick + dd)
    C, T = np.concatenate(C), np.concatenate(T)
    ok = ~P.reject_mask(C, params, prep.occ_near)
    return look_at_many(C[ok], T[ok]), len(yp)


def lattice_candidates(prep, ht, samples):
    """F1 lattice (13 directions, vp2_proto.lattice) at the uncovered surface targets, at the distance of 0.8 x their
    need (capped at 30 m), thinned to one per footprint."""
    params = prep.params
    f = params.factor
    g = ht.need_s[samples] / 1.25
    keep = thin(ht.pos[samples], np.arange(len(samples)), (1.0 - params.overlap) * g * params.width, f)
    rows, g = samples[keep], g[keep]
    d1 = np.minimum(distance_for_gsd(g, params.hfov_deg, params.width, f), units.m_to_world(30.0, f))
    dirs = P.lattice(ht.normal[rows])
    cen, tgt = [], []
    for d in (d1, d1 / 3):  # the far distance of the need, and a third of it where the far one is blocked (ours)
        cen.append((ht.pos[rows][:, None] + d[:, None, None] * dirs).reshape(-1, 3))
        tgt.append(np.repeat(ht.pos[rows], dirs.shape[1], 0))
    cen, tgt = np.concatenate(cen), np.concatenate(tgt)
    ok = ~P.reject_mask(cen, params, prep.occ_near)
    return look_at_many(cen[ok], tgt[ok])


def ray_candidates(prep, ht, samples):
    """One view per uncovered surface target on the free ray along which a test viewpoint sees it (the texel with the
    smallest incidence), looking at the target, at the distance that meets its need or at the viewpoint when that is
    nearer. The ray is free by construction, so visibility holds; incidence is the viewer's own (ours: holes are
    closed from where they are seen, as Text2Room's completion poses and ViewCrafter's hole-ratio poses)."""
    params = prep.params
    f = params.factor
    vv, dd = np.nonzero(ht.sid >= 0)
    tt = ht.sid[vv, dd]
    m = np.isin(tt, samples)
    vv, dd, tt = vv[m], dd[m], tt[m]
    if not len(tt):
        return np.zeros((0, 4, 4))
    cosi = np.einsum("ij,ij->i", -ht.dirs[dd], ht.normal[tt])
    order = np.lexsort((-cosi, tt))
    sel = order[np.unique(tt[order], return_index=True)[1]]
    vv, dd, tt = vv[sel], dd[sel], tt[sel]
    dist = ht.dist[vv, dd]
    dneed = distance_for_gsd(ht.need_s[tt] / 1.25, params.hfov_deg, params.width, f)
    back = np.minimum(dneed, 0.95 * dist)
    cen = ht.vps[vv] + ht.dirs[dd] * (dist - back)[:, None]
    ok = ~P.reject_mask(cen, params, prep.occ_near)
    return look_at_many(cen[ok], ht.pos[tt][ok])


def pca_normals(splats, pts, occ, proxy_normal, k=32, chunk=100_000):
    """Point-cloud normals for a draft world without cameras: PCA of the k nearest opaque splat centres (Hoppe et al.
    1992), signed toward free space on ``occ`` (mean free direction among the 26 neighbours at 2 voxels); where the
    neighbourhood is all free or all solid, the proxy's sign. Chunks of ``chunk`` points (laptop budget)."""
    op = splats.opacity_lin() >= 0.1
    cp = np.asarray(splats.pos[op], np.float64)
    tree = cKDTree(cp)
    nb26 = np.array([(i, j, l) for i in (-1, 0, 1) for j in (-1, 0, 1) for l in (-1, 0, 1) if (i, j, l) != (0, 0, 0)],
                    float)
    nb26 /= np.linalg.norm(nb26, axis=1, keepdims=True)
    out = np.empty((len(pts), 3))
    for c0 in range(0, len(pts), chunk):
        p = pts[c0:c0 + chunk]
        _, nb = tree.query(p, k=k)
        q = cp[nb] - cp[nb].mean(1, keepdims=True)
        _, evec = np.linalg.eigh(np.einsum("nki,nkj->nij", q, q))
        n = evec[:, :, 0]
        free = ~occ.at((p[:, None, :] + 2 * occ.v * nb26[None]).reshape(-1, 3)).reshape(-1, len(nb26))
        fn = free.astype(float) @ nb26
        ref = np.where((np.linalg.norm(fn, axis=1) > 1e-9)[:, None], fn, proxy_normal[c0:c0 + chunk])
        out[c0:c0 + chunk] = np.where((np.einsum("ij,ij->i", n, ref) < 0)[:, None], -n, n)
    return out


def set_cover(n_cand, pairs_c, pairs_t, weight):
    """Greedy weighted set cover (Chvatal 1979, ln n + 1 of optimal): pick the candidate covering the most uncovered
    weight until nothing gains. pairs_*: candidate and target ids of 'covers'. -> chosen candidate ids in pick order."""
    order = np.argsort(pairs_c, kind="stable")
    pc, pt = pairs_c[order], pairs_t[order]
    ptr = np.searchsorted(pc, np.arange(n_cand + 1))
    covered = np.zeros(len(weight), bool)
    gain = np.array([weight[pt[ptr[c]:ptr[c + 1]]].sum() for c in range(n_cand)])
    chosen = []
    import heapq
    heap = [(-g, c) for c, g in enumerate(gain) if g > 0]
    heapq.heapify(heap)
    while heap:
        g, c = heapq.heappop(heap)
        t = pt[ptr[c]:ptr[c + 1]]
        real = float(weight[t][~covered[t]].sum())
        if real <= 1e-12:
            continue
        if heap and real < -heap[0][0] - 1e-12:
            heapq.heappush(heap, (-real, c))
            continue
        chosen.append(c)
        covered[t] = True
    return chosen, covered


def coverage_pass(prep, occ, ht, base_c2w, s_ok, sky_ok, vps):
    """Uncovered targets of the base plan -> extra cameras (rig at the viewpoints, then lattice for what is left)."""
    hit = ht.sid >= 0
    W = np.broadcast_to(ht.w[None, :], ht.sid.shape)
    unc_s = np.unique(ht.sid[hit & ~s_ok[np.maximum(ht.sid, 0)]])
    unc_t = ht.sky[~sky_ok[ht.sky]]
    wt_s = np.zeros(len(ht.pos))
    m = hit & ~s_ok[np.maximum(ht.sid, 0)]
    np.add.at(wt_s, ht.sid[m], W[m])
    wt_t = np.zeros(len(ht.dirs))
    m2 = ~hit & ~sky_ok[None, :]
    np.add.at(wt_t, np.nonzero(m2)[1], W[m2])
    out = []
    fam = []
    for stage in ("rig", "near", "near"):  # the second "near" round re-thins among what is still open
        if not len(unc_s) and not len(unc_t):
            break
        if stage == "rig":
            cand, n_rig = rig_candidates(prep, vps)
            cfam = np.full(len(cand), 6)
        else:
            if not len(unc_s):
                break
            lat, ray = lattice_candidates(prep, ht, unc_s), ray_candidates(prep, ht, unc_s)
            cand = np.concatenate([lat, ray])
            cfam = np.concatenate([np.full(len(lat), 1), np.full(len(ray), 8)])
            unc_t = np.zeros(0, np.int64)
        if not len(cand):
            continue
        _, sc_c, sc_s = surface_cover(prep, occ, cand, ht, unc_s) if len(unc_s) else (None, np.zeros(0, int), np.zeros(0, int))
        tc, tt = sky_cover(prep, occ, cand, ht.dirs, unc_t) if len(unc_t) else (np.zeros(0, int), np.zeros(0, int))
        n_s = len(unc_s)
        pc = np.concatenate([sc_c, tc]).astype(np.int64)
        ptg = np.concatenate([sc_s, n_s + tt]).astype(np.int64)
        weight = np.concatenate([wt_s[unc_s], wt_t[unc_t]])
        chosen, covered = set_cover(len(cand), pc, ptg, weight)
        out.append(cand[chosen])
        fam += list(cfam[chosen])
        unc_s = unc_s[~covered[:n_s]]
        unc_t = unc_t[~covered[n_s:]]
    c2w = np.concatenate(out) if out else np.zeros((0, 4, 4))
    left = {"left_surface_targets": int(len(unc_s)), "left_sky_texels": int(len(unc_t))}
    if len(unc_s):  # why they are left: incidence from the best viewpoint, distance, need
        vv, dd = np.nonzero(np.isin(ht.sid, unc_s))
        tt = ht.sid[vv, dd]
        inc = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", -ht.dirs[dd], ht.normal[tt]), -1, 1)))
        best = np.full(len(ht.pos), 180.0)
        np.minimum.at(best, tt, inc)
        b = best[unc_s]
        f = prep.params.factor
        left["left_best_viewer_incidence_deg_p10_p50_p90"] = [round(float(x), 1) for x in np.percentile(b, [10, 50, 90])]
        left["left_share_seen_only_beyond_75deg"] = round(float(np.mean(b > INC_HOLE)), 3)
        left["left_solid_angle_share"] = round(float(wt_s[unc_s].sum() / (len(ht.vps) * ht.w.sum())), 4)
        left["left_dist_m_p50"] = round(float(np.median(units.world_to_m(ht.dist[vv, dd], f))), 1)
    return c2w, np.asarray(fam, np.int64), left


# ------------------------------------------------------------------------------------------------ detail (levels)

class PairGreedyB(P.PairGreedy):
    """v2 objective plus an azimuth-quadrant term: per sample, views 30-75 deg from the normal put a bit for their
    azimuth quadrant in the sample's tangent frame; term = min(quadrants, 2)/2 (Roberts et al. 2017 direction
    coverage of the sample hemisphere, coarse cells). Weights (ours): 0.35/0.35/0.3 (q, R, A) without a viewer
    direction, 0.3/0.3/0.2/0.2 (q, R, V, A) with one."""

    POP = np.array([bin(i).count("1") for i in range(16)])

    def __init__(self, ci, si, u, q, n_cand, n_samp, a, has_viewer, normal):
        super().__init__(ci, si, u, q, n_cand, n_samp, a, has_viewer)
        hv = has_viewer if has_viewer is not None else np.zeros(n_samp, bool)
        self.wq = np.where(hv, 0.3, 0.35)
        self.wr = np.where(hv, 0.3, 0.35)
        self.wv = np.where(hv, 0.2, 0.0)
        self.wa = np.where(hv, 0.2, 0.3)
        n = normal[self.si]
        t0, t1 = tangent_frame(normal)
        el = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", self.u, n), -1, 1)))
        az = np.degrees(np.arctan2(np.einsum("ij,ij->i", self.u, t1[self.si]), np.einsum("ij,ij->i", self.u, t0[self.si])))
        quad = (np.floor(((az + 45.0) % 360.0) / 90.0)).astype(np.int64) % 4
        self.bit = np.where((el >= QUAD_BAND[0]) & (el <= QUAD_BAND[1]), 1 << quad, 0).astype(np.int64)
        self.M = np.zeros(n_samp, np.int64)

    def _quad_gain(self, c):
        a, b = self.ptr[c], self.ptr[c + 1]
        s, bit = self.si[a:b], self.bit[a:b]
        new = np.minimum(self.POP[self.M[s] | bit], 2) - np.minimum(self.POP[self.M[s]], 2)
        return s, new / 2.0

    def gain(self, c):
        s, ga = self._quad_gain(c)
        return super().gain(c) + float(np.sum(self.wa[s] * ga))

    def add(self, c):
        super().add(c)
        a, b = self.ptr[c], self.ptr[c + 1]
        np.bitwise_or.at(self.M, self.si[a:b], self.bit[a:b])

    def score(self):
        return super().score() + float(np.sum(self.wa * np.minimum(self.POP[self.M], 2) / 2.0))


def opposite_pair_share(c2w):
    """Share of oblique cameras (pitch > -60) in the busiest pair of opposite 45-deg heading sectors."""
    pitch, head = P.cam_pitch_heading(c2w)
    h = head[pitch > -60]
    if not len(h):
        return None
    sec = (np.floor(((h + 22.5) % 360) / 45.0)).astype(int) % 8
    cnt = np.bincount(sec, minlength=8)
    return round(float(max(cnt[i] + cnt[(i + 4) % 8] for i in range(4)) / len(h)), 3)


def detail_levels(prep, levels, occ, vdir_all, accepted0, only_levels=None):
    """v2 and v2b selection per level on the same candidates. -> dict plan -> per-level records."""
    proxy, params = prep.proxy, prep.params
    out = {"v2": [], "v2b": []}
    acc = {"v2": accepted0.copy(), "v2b": accepted0.copy()}
    for lr in levels:
        if only_levels is not None and lr.level not in only_levels:
            continue
        lp = lr.cover
        idx, g_l = lp.samples, lp.g_l_m
        pos, nrm = proxy.pos[idx], proxy.normal[idx]
        vdir = vdir_all[idx] if vdir_all is not None else None
        hv = np.isfinite(vdir[:, 0]) if vdir is not None else None
        c2w, fam = P.v2_candidates(prep, idx, g_l, lr.level)
        centres = c2w[:, :3, 3]
        dmax = float(distance_for_gsd(P.COUNT_FACTOR * g_l.max(), params.hfov_deg, params.width, params.factor))
        ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, occ, pos, nrm, max_dist=dmax)
        pci, psi, pu, pq = P.pair_table(centres, ci, si, pos, nrm, g_l, params)
        pa = P.viewer_align(pu, vdir[psi]) if vdir is not None else None
        for name in ("v2", "v2b"):
            t1 = time.perf_counter()
            gr = (P.PairGreedy(pci, psi, pu, pq, len(c2w), len(idx), pa, hv) if name == "v2" else
                  PairGreedyB(pci, psi, pu, pq, len(c2w), len(idx), pa, hv, nrm))
            chosen, curve, gains = gr.run(len(c2w))
            thr = P.STOP_REL * gains[0] if len(gains) else 0.0
            low = np.nonzero(gains < thr)[0]
            rows = np.sort(chosen[:int(low[0]) if len(low) else len(chosen)])
            m = np.isin(pci, rows)
            d, R = P.describe(c2w[rows], np.searchsorted(rows, pci[m]), psi[m], pu[m], pq[m], nrm, len(idx), vdir)
            vm = np.isin(ci, rows)
            vci = np.searchsorted(rows, ci[vm])
            bt, forced = P.batches_v2(vci, si[vm], len(rows), acc[name][idx], centres[rows])
            reqs = P.price_batches(lr.level, bt)
            n_ch, rc = P.chunks_for(prep, lr.level, idx, g_l, vci, si[vm], centres[rows], prep.scene.recon.quality)
            rec = {"level": lr.level, "cameras": len(rows), "share_R_ge2": d["share_R_ge2"],
                   "share_band_pairs_ge2": d["share_band_pairs_ge2"], "pitch_hist": d["pitch_hist"],
                   "opposite_pair_share": opposite_pair_share(c2w[rows]),
                   "family_chosen": {str(k): int(np.sum(fam[rows] == k)) for k in (1, 2, 3, 4)},
                   "requests": len(reqs), "gen_credits": round(sum(r.credits_est for r in reqs)), "chunks": n_ch,
                   "recon_credits": round(rc), "seconds": round(time.perf_counter() - t1, 1),
                   "samples": int(len(idx)), "_c2w": c2w[rows], "_fam": fam[rows], "_batches": bt}
            if "share_viewer_view_within_30deg" in d:
                rec["share_viewer_view_within_30deg"] = d["share_viewer_view_within_30deg"]
            out[name].append(rec)
            _, s_acc = visible_pairs(c2w[rows], params.hfov_deg, params.width, params.height, occ, proxy.pos,
                                     proxy.normal, max_dist=dmax)
            acc[name][s_acc] = True
    return out


def coverage_requests(prep, occ, ht, cov_c2w, known_s, known_t):
    """Wave order for the coverage cameras over combined targets (samples + sky texels); price as L0 rounds."""
    if not len(cov_c2w):
        return [], 0, 0, []
    best, sc_c, sc_s = surface_cover(prep, occ, cov_c2w, ht, ht.samples)
    tc, tt = sky_cover(prep, occ, cov_c2w, ht.dirs, ht.sky)
    n_s = len(ht.samples)
    ci = np.concatenate([sc_c, tc]).astype(np.int64)
    si = np.concatenate([sc_s, n_s + tt]).astype(np.int64)
    known = np.concatenate([known_s[ht.near_sample], known_t[ht.sky]])
    bt, forced = P.batches_v2(ci, si, len(cov_c2w), known, cov_c2w[:, :3, 3])
    reqs = P.price_batches(0, bt)
    n = len(cov_c2w)
    recon = sum(price_request(Request(f"C{k}", "posedImages2Splats", 0, targets=[{"camera_id": str(i)} for i in
                                                                                 range(min(32, n - 32 * k))]),
                              refine=False).credits_est for k in range(math.ceil(n / 32)))
    return reqs, forced, recon, bt


def plan_totals(levels):
    return {"cameras": sum(r["cameras"] for r in levels), "requests": sum(r["requests"] for r in levels),
            "gen_credits": sum(r["gen_credits"] for r in levels), "chunks": sum(r["chunks"] for r in levels),
            "recon_credits": sum(r["recon_credits"] for r in levels)}


def c2w_to_quat_xyzw(m):
    R = np.asarray(m)[:3, :3]
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        w, x, y, z = 0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w, x, y, z = (R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w, x, y, z = (R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w, x, y, z = (R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s
    return [round(float(v), 6) for v in (x, y, z, w)]


FAM_NAME = {0: "input", 1: "F1 lattice", 2: "F2 orbit", 3: "F3 viewer station", 4: "F4 drone grid",
            5: "L0 rig", 6: "F6 sphere rig (coverage)", 7: "F1 lattice (coverage)", 8: "viewer ray (coverage)"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--out")
    ap.add_argument("--cameras")
    ap.add_argument("--allow-full", action="store_true", help="allow a draft world above MAX_SPLATS_LAPTOP")
    ap.add_argument("--normals", choices=("auto", "proxy", "pca"), default="auto",
                    help="auto = PCA for a ply draft world without cameras (its proxy normals point up), else proxy")
    ap.add_argument("--known-origin", action="store_true", help="targets seen from (0,0,0) count as known (a "
                    "World Labs world generated from a panorama at its origin)")
    a = ap.parse_args()
    t0 = time.perf_counter()
    spec = load_scene(a.scene)
    splats = load_l0_splats(spec)
    avail = memory_guard(len(splats.pos) if splats is not None else 0, a.allow_full)
    prep = pipeline.prepare(spec, splats)
    proxy, params = prep.proxy, prep.params
    occ_h = hole_occupancy(prep, splats)
    if visibility_occupancy(proxy).grid is None:  # sparse grid: plan on the dense hole grid too (prototype speed)
        proxy.__dict__["_vis_occupancy"] = occ_h
    occ = visibility_occupancy(proxy)
    use_pca = a.normals == "pca" or (a.normals == "auto" and spec.l0.source == "ply" and not prep.l0_cameras)
    t_n = time.perf_counter()
    if use_pca:
        proxy.normal = pca_normals(splats, proxy.pos, occ_h, proxy.normal)
    t_n = time.perf_counter() - t_n
    levels, _, _ = plan_with_caps(prep, spec.strategy)
    t_prep = time.perf_counter() - t0
    vdir_all = P.viewer_dirs(prep, proxy.pos, proxy.normal, occ)
    vps, kinds = test_viewpoints(prep, occ)
    dirs, w = cube_dirs()
    ht = HoleTargets(prep, occ, vps, dirs, w, kinds)
    kinds = [k for k, o in zip(kinds, ht.keep) if o]
    vps = ht.vps
    res = {"scene": spec.name, "hfov_deg": params.hfov_deg, "test_viewpoints": len(vps),
           "test_viewpoints_dropped_enclosed": int((~ht.keep).sum()), "hole_rays": ht.rays,
           "viewpoint_kinds": {k: kinds.count(k) for k in sorted(set(kinds))}, "cube_texels": len(dirs),
           "hole_cast_s": round(ht.cast_s, 1), "hole_targets_flipped_side": ht.flipped,
           "hole_targets_normal_into_solid": ht.normal_into_solid, "hole_targets": {"surface": int(len(ht.samples)), "sky_texels": int(len(ht.sky))},
           "proxy_samples": int(len(proxy.pos)), "normals": "pca" if use_pca else "proxy",
           "normals_s": round(t_n, 1), "occupancy_voxel_m": round(units.world_to_m(occ.v, params.factor)
                                                                           if hasattr(units, "world_to_m") else occ.v * params.factor, 3)}
    l0_c2w = np.stack([c.c2w for c in prep.l0_cameras]) if prep.l0_cameras else np.zeros((0, 4, 4))
    accepted0 = np.zeros(len(proxy.pos), bool)
    if len(l0_c2w):
        _, s0 = visible_pairs(l0_c2w, params.hfov_deg, params.width, params.height, occ, proxy.pos, proxy.normal)
        accepted0[s0] = True
    t1 = time.perf_counter()
    det = detail_levels(prep, levels, occ, vdir_all, accepted0)
    res["detail_s"] = round(time.perf_counter() - t1, 1)
    plans = {}
    for name in ("v2", "v2b"):
        lv = det[name]
        c2w = np.concatenate([l0_c2w] + [r["_c2w"] for r in lv]) if (len(l0_c2w) or lv) else np.zeros((0, 4, 4))
        plans[name] = (c2w, lv)
    # budget variant: v2b detail of level 1 only
    lv1 = [r for r in det["v2b"] if r["level"] == min(x["level"] for x in det["v2b"])] if det["v2b"] else []
    plans["v2b budget (level 1 only)"] = (np.concatenate([l0_c2w] + [r["_c2w"] for r in lv1]), lv1)
    known_s = accepted0.copy()
    known_t = np.zeros(len(dirs), bool)
    if spec.l0.source == "ply":  # request batching only; the generation order (D29) is vp2b_order.py, from the source
        known_s[:] = True
        known_t[:] = True
    if a.known_origin:
        ho = HoleTargets(prep, occ, np.zeros((1, 3)), dirs, w, ["input"])
        known_s[ho.near_sample] = True
        known_t[np.nonzero(ho.sid[0] < 0)[0]] = True
    if len(l0_c2w):
        _, tt = sky_cover(prep, occ, l0_c2w, dirs, np.arange(len(dirs)))
        known_t[tt] = True
    out_plans = {}
    for name, (c2w, lv) in plans.items():
        t1 = time.perf_counter()
        m0, s_ok, sky_ok = evaluate(prep, occ, ht, c2w)
        rec = {"detail": plan_totals(lv), "levels": [{k: v for k, v in r.items() if not k.startswith("_")} for r in lv],
               "hole_before_coverage": {k: v for k, v in m0.items() if k != "per_viewpoint"}}
        per_vp_before = m0["per_viewpoint"]
        if name != "v2":
            cov, cfam, left = coverage_pass(prep, occ, ht, c2w, s_ok, sky_ok, vps)
            m1, _, _ = evaluate(prep, occ, ht, np.concatenate([c2w, cov]) if len(cov) else c2w)
            reqs, forced, recon, bt = coverage_requests(prep, occ, ht, cov, known_s, known_t)
            rec["coverage"] = {"cameras": len(cov), "families": {"F6 rig": int(np.sum(cfam == 6)),
                                                                 "F1 lattice": int(np.sum(cfam == 1)),
                                                                 "viewer ray": int(np.sum(cfam == 8))},
                               "pitch_hist": dict(zip(P.PITCH_LABELS, P.hist(P.cam_pitch_heading(cov)[0], P.PITCH_EDGES)))
                               if len(cov) else {},
                               "requests": len(reqs), "gen_credits": round(sum(r.credits_est for r in reqs)),
                               "recon_credits_draft": round(recon), "seeds_below_half_known": forced, **left}
            rec["hole_after_coverage"] = {k: v for k, v in m1.items() if k != "per_viewpoint"}
            per_vp_after = m1["per_viewpoint"]
            rec["_cov"], rec["_cfam"], rec["_cov_batches"] = cov, cfam, bt
            rec["_per_vp"] = (per_vp_before, per_vp_after)
        else:
            rec["_per_vp"] = (per_vp_before, per_vp_before)
        rec["_lv"] = lv
        tot = rec["detail"].copy()
        if "coverage" in rec:
            tot["cameras"] += rec["coverage"]["cameras"]
            tot["requests"] += rec["coverage"]["requests"]
            tot["gen_credits"] += rec["coverage"]["gen_credits"]
            tot["recon_credits"] += rec["coverage"]["recon_credits_draft"]
        tot["credits_total"] = tot["gen_credits"] + tot["recon_credits"]
        rec["totals_levels_plus_coverage"] = tot
        rec["seconds"] = round(time.perf_counter() - t1, 1)
        out_plans[name] = rec
    res["l0_targets"] = max(0, len(l0_c2w) - 1)
    res["plans"] = {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in out_plans.items()}
    res["planning_s"] = round(time.perf_counter() - t0, 1)
    res["prepare_s"] = round(t_prep, 1)
    res["memory"] = {"available_at_start_gb": avail, "peak_rss_gb": peak_rss_gb(),
                     "splats": int(len(splats.pos)) if splats is not None else 0}
    txt = json.dumps(res, indent=1)
    print(txt)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(txt, encoding="utf-8")
    if a.cameras:
        write_cameras(a.cameras, spec, prep, vps, kinds, out_plans, l0_c2w)


def write_cameras(path, spec, prep, vps, kinds, plans, l0_c2w):
    params = prep.params
    v2b = plans["v2b"]
    cams, order = [], 0

    def add(m, fam, level, req):
        nonlocal order
        fwd = -np.asarray(m)[:3, 2]
        up = np.asarray(m)[:3, 1]
        cams.append({"id": f"c{order:05d}", "family": FAM_NAME[fam], "level": level, "order": order, "request": req,
                     "position": [round(float(x), 4) for x in np.asarray(m)[:3, 3]],
                     "forward": [round(float(x), 5) for x in fwd], "up": [round(float(x), 5) for x in up],
                     "quaternion_xyzw_rub": c2w_to_quat_xyzw(m), "hfov_deg": params.hfov_deg})
        order += 1

    req = 0
    for i, m in enumerate(l0_c2w):
        add(m, 0 if i == 0 else 5, "L0", 0)
    if len(l0_c2w):
        req += 1
    cov, cfam, bt = v2b.get("_cov", np.zeros((0, 4, 4))), v2b.get("_cfam", np.zeros(0, int)), v2b.get("_cov_batches", [])
    for b in bt:
        for i in b:
            add(cov[i], {6: 6, 1: 7, 8: 8}[int(cfam[i])], "C (coverage, L0 rounds)", req)
        req += 1
    before, after = v2b["_per_vp"]
    doc = {"scene": spec.name, "frame": "world = Atlas/World Labs world as stored, right-handed, Y up; camera c2w rub "
                                       "(looks -Z, up +Y); quaternion [x, y, z, w] of the rub camera axes; metres = world "
                                       f"x {params.factor}",
           "width": params.width, "height": params.height, "hfov_deg": params.hfov_deg,
           "prototype": "scripts/proto/vp2b_proto.py, not the planner",
           "test_viewpoints": [{"id": f"vp{i:03d}", "kind": k, "position": [round(float(x), 3) for x in p],
                                "hole_share_v2b_detail_only": round(float(bf), 4), "hole_share_v2b_with_coverage":
                                    round(float(af), 4)} for i, (p, k, bf, af) in enumerate(zip(vps, kinds, before, after))],
           "cameras": cams}
    for r in v2b["_lv"]:
        seen = set()
        for b in r["_batches"]:
            for i in b:
                add(r["_c2w"][i], int(r["_fam"][i]), f"L{r['level']}", req)
                seen.add(int(i))
            req += 1
        rest = [i for i in range(len(r["_c2w"])) if i not in seen]  # a camera no batch took (none expected)
        for i in rest:
            add(r["_c2w"][i], int(r["_fam"][i]), f"L{r['level']}", req)
        req += bool(rest)
    n_cov = sum(len(b) for b in bt)
    assert n_cov == len(cov), (n_cov, len(cov))
    doc["cameras"] = cams
    doc["requests"] = req
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print("wrote", path, len(cams), "cameras")


if __name__ == "__main__":
    main()
