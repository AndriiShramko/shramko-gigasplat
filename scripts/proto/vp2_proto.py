"""PROTOTYPE for docs/design/view-planning-v2.md. Not the planner: numbers for the design only.

1. Diagnoses the current plan (spec §4.4) of a scene: camera pitch and heading histograms, view elevation from the
   surface normal, view pairs per sample (parallax band 10-30 deg, reconstructability R from Smith et al. 2018).
2. Plans each level again with the v2 method on the same level samples and targets: direction lattice per sample,
   orbits around focus points, viewer-zone stations, drone grid with five-direction obliques; lazy greedy on the
   pair objective until every sample reaches R* or nothing gains; batches by shared visibility; same chunking and
   prices as the estimate.
3. Prints one JSON object (and writes it with --out).

Run: python -X utf8 scripts/proto/vp2_proto.py examples/egypt-canal/hero-boat.yaml --out work/vp2/hero-boat.json
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gigasplat import units
from gigasplat.detail.viewer import probe_points
from gigasplat.plan import pipeline
from gigasplat.plan.batching import INPUT_FRAME, Request, price_request
from gigasplat.plan.candidates import look_at_many, tangent_frame, thin
from gigasplat.plan.chunks import (
    assign_quality,
    make_chunks,
    margin_world,
    recon_frame_limit,
)
from gigasplat.plan.estimate import plan_with_caps
from gigasplat.plan.gsd import distance_for_gsd, pair_gsd_m
from gigasplat.plan.visibility import (
    segment_blocked,
    visibility_occupancy,
    visible_pairs,
)
from gigasplat.scene import load_l0_splats, load_scene

# Smith, Moehrle, Goesele, Heidrich 2018 (SIGGRAPH Asia), pair term w1(a)*w3(a): k1 32, a1 pi/16, k3 8, a3 pi/4
K1, A1, K3, A3 = 32.0, math.pi / 16, 8.0, math.pi / 4
H_MAX = 3.0  # Smith's clamp h_max
R_TARGET = 2.0  # design target: >= 2 good pairs per sample (about 3 views 11-45 deg apart)
INC_FULL, INC_ZERO = 15.0, 75.0  # Koch et al. 2019 incidence taper (deg)
COUNT_FACTOR = 1.25  # spec §4.3: a view counts if g_c <= 1.25 G_l
K_VIEWS = 8  # views kept per sample for the pair sums (R saturates long before)
REFRESH_EVERY = 25  # full recompute of stale gains (pair gains can grow, the heap keys are then too low)
STOP_REL = 0.01  # stop when a pick adds < 1 % of the first pick's gain (diminishing returns)
Y = np.array([0.0, 1.0, 0.0])


def w13(cos_a):
    a = np.arccos(np.clip(cos_a, -1.0, 1.0))
    return (1.0 / (1.0 + np.exp(-K1 * (a - A1)))) * (1.0 - 1.0 / (1.0 + np.exp(-K3 * (a - A3))))


def viewer_align(u, vdir):
    """1 when the view is within 15 deg of the direction to the viewer, 0 beyond 45 deg (cosine taper); 0 if none.
    15 deg: PlayCanvas/RealityScan step between views; 45 deg: Smith a3 (pair term falls off past it)."""
    has = np.isfinite(vdir[:, 0])
    c = np.einsum("ij,ij->i", u, np.nan_to_num(vdir))
    t = np.degrees(np.arccos(np.clip(c, -1.0, 1.0)))
    a = 0.5 * (1.0 + np.cos(np.pi * (t - 15.0) / 30.0))
    a = np.where(t <= 15.0, 1.0, np.where(t >= 45.0, 0.0, a))
    return np.where(has, a, 0.0)


def incidence_q(cos_t):
    t = np.degrees(np.arccos(np.clip(cos_t, -1.0, 1.0)))
    q = 0.5 * (1.0 + np.cos(np.pi * (t - INC_FULL) / (INC_ZERO - INC_FULL)))
    return np.where(t <= INC_FULL, 1.0, np.where(t >= INC_ZERO, 0.0, q))


def pair_table(cams_c, ci, si, pos, normal, g_l, params):
    """Counting pairs (g_c <= 1.25 G_l) -> (cam, sample, unit dir sample->cam, q)."""
    g = pair_gsd_m(cams_c[ci], pos[si], params.hfov_deg, params.width, params.factor)
    ok = g <= COUNT_FACTOR * g_l[si]
    ci, si = ci[ok], si[ok]
    u = cams_c[ci] - pos[si]
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    q = incidence_q(np.einsum("ij,ij->i", u, normal[si]))
    keep = q > 0
    return ci[keep], si[keep], u[keep], q[keep]


def per_sample_scores(si, u, q, n):
    """R(s) = sum over view pairs of w1 w3 min(q); count of pairs with parallax 10-30 deg; views."""
    order = np.argsort(si, kind="stable")
    si, u, q = si[order], u[order], q[order]
    start = np.searchsorted(si, np.arange(n + 1))
    R, band, views = np.zeros(n), np.zeros(n, np.int64), np.diff(start)
    for s in np.nonzero(views >= 2)[0]:
        uu, qq = u[start[s]:start[s + 1]], q[start[s]:start[s + 1]]
        c = uu @ uu.T
        iu = np.triu_indices(len(uu), 1)
        R[s] = float(np.sum(w13(c[iu]) * np.minimum(qq[:, None], qq[None, :])[iu]))
        ang = np.degrees(np.arccos(np.clip(c[iu], -1, 1)))
        band[s] = int(np.sum((ang >= 10) & (ang <= 30)))
    return R, band, views


def cam_pitch_heading(c2w):
    f = -np.asarray(c2w)[:, :3, 2]
    pitch = np.degrees(np.arcsin(np.clip(f[:, 1], -1, 1)))
    head = np.degrees(np.arctan2(f[:, 2], f[:, 0])) % 360
    return pitch, head


def hist(vals, edges):
    return [int(x) for x in np.histogram(vals, bins=edges)[0]]


PITCH_EDGES = [-90.001, -60, -30, -10, 10, 90.001]
PITCH_LABELS = ["-90..-60", "-60..-30", "-30..-10", "-10..10", "10..90"]
ELEV_EDGES = [0, 15, 30, 45, 60, 85.001]


def describe(c2w, ci, si, u, q, normal, n, viewer_dir=None):
    R, band, views = per_sample_scores(si, u, q, n)
    pitch, head = cam_pitch_heading(c2w)
    elev = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", u, normal[si]), -1, 1)))
    out = {
        "cameras": len(c2w),
        "pitch_hist": dict(zip(PITCH_LABELS, hist(pitch, PITCH_EDGES))),
        "heading_hist_45": hist(head, np.arange(0, 361, 45)),
        "heading_hist_45_oblique": hist(head[pitch > -60], np.arange(0, 361, 45)),
        "view_elev_from_normal_hist": dict(zip(["0-15", "15-30", "30-45", "45-60", "60-85"], hist(elev, ELEV_EDGES))),
        "samples": int(n),
        "share_views_ge3": round(float(np.mean(views >= 3)), 3),
        "share_R_ge1": round(float(np.mean(R >= 1.0)), 3),
        "share_R_ge2": round(float(np.mean(R >= R_TARGET)), 3),
        "share_band_pairs_ge2": round(float(np.mean(band >= 2)), 3),
        "mean_score": round(float(np.mean(np.minimum(R, R_TARGET) / R_TARGET)), 4),
    }
    if viewer_dir is not None:
        has = np.isfinite(viewer_dir[:, 0])
        best = np.full(n, -1.0)
        np.maximum.at(best, si, np.einsum("ij,ij->i", u, np.nan_to_num(viewer_dir[si])))
        out["viewer_samples"] = int(has.sum())
        out["share_viewer_view_within_30deg"] = round(float(np.mean(best[has] >= math.cos(math.radians(30)))), 3)
    return out, R


def volume_probes(primitives, f):
    """Flying viewer (drone volume): probes every 10 m in XZ at 3 heights (bottom + 2 m, middle, top)."""
    out = []
    for p in primitives:
        if p.kind != "volume":
            continue
        lo, hi = np.asarray(p.box_min_m, np.float64) / f, np.asarray(p.box_max_m, np.float64) / f
        step = units.m_to_world(10.0, f)
        xs, zs = np.arange(lo[0], hi[0] + 1e-9, step), np.arange(lo[2], hi[2] + 1e-9, step)
        ys = [lo[1] + units.m_to_world(2.0, f), 0.5 * (lo[1] + hi[1]), hi[1]]
        X, Yy, Z = np.meshgrid(xs, ys, zs, indexing="ij")
        out.append(np.stack([X.ravel(), Yy.ravel(), Z.ravel()], 1))
    return np.concatenate(out) if out else np.zeros((0, 3))


def viewer_dirs(prep, pos, normal, occ):
    """Unit direction sample -> nearest unblocked viewer probe (NaN if none); approximate (nearest 3 probes tried).
    Zone probes (path, point) need the sample to face them; volume probes must also see the surface at 30-80 deg
    from its normal (a flying viewer looks at ground obliquely, not straight down)."""
    sc = prep.scene
    zone = probe_points(sc.detail.primitives, sc.viewer.eye_height_m, prep.params.factor)
    vol = volume_probes(sc.detail.primitives, prep.params.factor)
    probes = np.concatenate([zone, vol]).astype(np.float64)
    is_vol = np.r_[np.zeros(len(zone), bool), np.ones(len(vol), bool)]
    out = np.full((len(pos), 3), np.nan)
    if not len(probes):
        return None
    near = np.zeros((len(pos), 3), np.int64)
    for a in range(0, len(pos), 8000):
        to = probes[None].astype(np.float32) - pos[a:a + 8000, None, :].astype(np.float32)
        d = np.linalg.norm(to, axis=2)
        c = np.einsum("ijk,ik->ij", to, normal[a:a + 8000].astype(np.float32)) / np.maximum(d, 1e-6)
        bad = c < 0.0872
        bad |= is_vol[None] & ((c < 0.174) | (c > 0.866))
        d[bad] = np.inf
        near[a:a + 8000] = np.argsort(d, axis=1)[:, :3]
        del to, d, c, bad
    todo = np.ones(len(pos), bool)
    for k in range(near.shape[1]):
        idx = np.nonzero(todo)[0]
        if not len(idx):
            break
        j = near[idx, k]
        p = probes[j]
        to = p - pos[idx]
        dist = np.linalg.norm(to, axis=1)
        cn = np.einsum("ij,ij->i", to, normal[idx]) / np.maximum(dist, 1e-9)
        facing = (cn > 0.0872) & (~is_vol[j] | ((cn >= 0.174) & (cn <= 0.866)))
        start = pos[idx] + occ.start_offset * occ.v * normal[idx]
        free = ~segment_blocked(occ, start, p, occ.v / 2.0)
        ok = facing & free
        out[idx[ok]] = to[ok] / dist[ok, None]
        todo[idx[ok]] = False
    return out


# ---------------------------------------------------------------- v2 candidates

def reject_mask(centres, params, occ_near):
    bad = occ_near.at(centres)
    y = centres[:, 1]
    if params.water_y is not None:
        bad |= y < params.water_y + units.m_to_world(0.1, params.factor)
    for lo, hi in params.keep_out:
        bad |= np.all((centres >= np.asarray(lo)) & (centres <= np.asarray(hi)), axis=1)
    if params.camera_y_range is not None:
        bad |= (y < params.camera_y_range[0]) | (y > params.camera_y_range[1])
    return bad


def lattice(normal):
    """13 directions per normal: n; tilt 25 deg x 6 azimuths; tilt 45 deg x 6 azimuths offset 30 deg.
    n = QGC Structure Scan (camera at the surface); 45 deg = Pix4D building orbit / DJI oblique limit; neighbours
    25-26 deg apart, inside the best band of the Smith 2018 pair term."""
    t0, t1 = tangent_frame(normal)
    dirs = [normal]
    for tilt, az0 in ((25.0, 0.0), (45.0, 30.0)):
        ct, st = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
        for k in range(6):
            az = math.radians(az0 + 60.0 * k)
            dirs.append(ct * normal + st * (math.cos(az) * t0 + math.sin(az) * t1))
    return np.stack(dirs, 1)


def yaw_pitch_dirs(yaws_deg, pitches_deg):
    out = []
    for p in pitches_deg:
        for yw in yaws_deg:
            a, b = math.radians(yw), math.radians(p)
            out.append([math.cos(b) * math.cos(a), math.sin(b), math.cos(b) * math.sin(a)])
    return np.array(out)


def v2_candidates(prep, idx, g_l, level):
    """-> (c2w M×4×4, family M) for one level."""
    params, proxy, sc = prep.params, prep.proxy, prep.scene
    f = params.factor
    fam_c, fam_t, fam = [], [], []
    # F1 surface lattice (same thinning as spec §4.4)
    order = np.argsort(proxy.id[idx], kind="stable")
    ii, gg = idx[order], g_l[order]
    keep = thin(proxy.pos[ii], proxy.id[ii], (1.0 - params.overlap) * gg * params.width, f)
    rows, g = ii[keep], gg[keep]
    d = distance_for_gsd(g, params.hfov_deg, params.width, f)
    dirs = lattice(proxy.normal[rows])
    cen = (proxy.pos[rows][:, None] + d[:, None, None] * dirs).reshape(-1, 3)
    fam_c.append(cen), fam_t.append(np.repeat(proxy.pos[rows], dirs.shape[1], 0)), fam.append(np.full(len(cen), 1))
    pos = proxy.pos[idx]
    for p in sc.detail.primitives:
        if p.kind == "point":  # F2 orbits: radius r and 2r (Pix4D <= 2x), 3 rings 0/22.5/45 deg (PlayCanvas, KIRI,
            # Pix4D 45 deg), every 15 deg (PlayCanvas 15-20 deg)
            P = np.asarray(p.at_m, np.float64) / f
            j = int(np.argmin(np.linalg.norm(pos - P, axis=1)))
            r = float(distance_for_gsd(g_l[j], params.hfov_deg, params.width, f))
            if np.linalg.norm(pos[j] - P) > 2 * r:
                continue
            for rr in (r, 2 * r):
                dd = yaw_pitch_dirs(range(0, 360, 15), (0.0, 22.5, 45.0))
                c = P + rr * dd
                fam_c.append(c), fam_t.append(np.repeat(P[None], len(c), 0)), fam.append(np.full(len(c), 2))
        if p.is_viewer_zone and p.kind in ("path", "point"):  # F3 viewer stations: Varjo Teleport hip / eye /
            # above head, pitch slightly up / level / slightly down; headings every half hfov (Atlas step rule)
            if p.kind == "point":
                st = (np.asarray(p.at_m, np.float64) / f)[None]
            else:
                poly = np.asarray(p.points_m, np.float64) / f
                cum = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))])
                s = np.arange(0.0, cum[-1] + 1e-9, units.m_to_world(2.5, f))
                st = np.stack([np.interp(s, cum, poly[:, k]) for k in range(3)], 1)
            eye = sc.viewer.eye_height_m
            step = params.hfov_deg / 2.0
            yaws = np.arange(0.0, 360.0 - 1e-9, step)
            for h, pitch in ((eye - 0.6, 15.0), (eye, 0.0), (eye + 0.5, -15.0)):  # offsets and 15 deg: ours
                dd = yaw_pitch_dirs(yaws, (pitch,))
                c = st + units.m_to_world(h, f) * Y
                cc = np.repeat(c, len(dd), 0)
                fam_c.append(cc), fam_t.append(cc + np.tile(dd, (len(c), 1)) * 10.0), fam.append(np.full(len(cc), 3))
        if p.kind == "volume":  # F4 drone grid: layers h, 2h (Pix4D <= 2x); nadir + 4 x -45 deg (DJI five
            # directions, Pix4D 45 deg); spacing from Pix4D 75 % front / 60 % side overlap (QGC CameraCalc)
            lo, hi = np.asarray(p.box_min_m) / f, np.asarray(p.box_max_m) / f
            inside = np.all((pos[:, [0, 2]] >= lo[[0, 2]]) & (pos[:, [0, 2]] <= hi[[0, 2]]), axis=1)
            if not inside.any():
                continue
            h = float(np.median(distance_for_gsd(g_l[inside], params.hfov_deg, params.width, f)))
            ground = float(np.median(pos[inside, 1]))
            dd = np.concatenate([[[0, -1, 0]], yaw_pitch_dirs((0, 90, 180, 270), (-45.0,))])
            for hl in (h, 2 * h):
                y = float(np.clip(ground + hl, lo[1], hi[1]))
                fw = 2.0 * hl * math.tan(math.radians(params.hfov_deg) / 2)  # side footprint (image width)
                fh = fw * params.height / params.width  # forward footprint (image height)
                xs = np.arange(lo[0], hi[0] + 1e-9, (1.0 - 0.75) * fh)
                zs = np.arange(lo[2], hi[2] + 1e-9, (1.0 - 0.60) * fw)
                X, Z = np.meshgrid(xs, zs, indexing="ij")
                c = np.stack([X.ravel(), np.full(X.size, y), Z.ravel()], 1)
                cc = np.repeat(c, len(dd), 0)
                fam_c.append(cc), fam_t.append(cc + np.tile(dd, (len(c), 1)) * 10.0), fam.append(np.full(len(cc), 4))
    C, T, F = np.concatenate(fam_c), np.concatenate(fam_t), np.concatenate(fam)
    ok = ~reject_mask(C, params, prep.occ_near)
    return look_at_many(C[ok], T[ok]), F[ok]


# ---------------------------------------------------------------- v2 greedy

class PairGreedy:
    """Objective per sample: wq min(1, Q/2) + wr min(R, R*)/R* + wv V; Q = sum q, R = sum of pair terms,
    V = max over chosen views of viewer_align * q (samples with a viewer direction: 0.4/0.4/0.2, else 0.5/0.5/0)."""

    def __init__(self, ci, si, u, q, n_cand, n_samp, a=None, has_viewer=None):
        order = np.argsort(ci, kind="stable")
        self.ci, self.si, self.u, self.q = ci[order], si[order], u[order], q[order]
        self.a = (a[order] * self.q) if a is not None else np.zeros(len(order))
        hv = has_viewer if has_viewer is not None else np.zeros(n_samp, bool)
        self.wq = np.where(hv, 0.4, 0.5)
        self.wr = np.where(hv, 0.4, 0.5)
        self.wv = np.where(hv, 0.2, 0.0)
        self.V = np.zeros(n_samp)
        self.ptr = np.searchsorted(self.ci, np.arange(n_cand + 1))
        self.Q = np.zeros(n_samp)
        self.R = np.zeros(n_samp)
        self.U = np.zeros((n_samp, K_VIEWS, 3))
        self.UQ = np.zeros((n_samp, K_VIEWS))
        self.k = np.zeros(n_samp, np.int64)

    def _terms(self, c):
        a, b = self.ptr[c], self.ptr[c + 1]
        s, u, q, av = self.si[a:b], self.u[a:b], self.q[a:b], self.a[a:b]
        cos = np.einsum("ik,ijk->ij", u, self.U[s])
        pr = w13(cos) * np.minimum(q[:, None], self.UQ[s])
        pr[np.arange(K_VIEWS)[None, :] >= self.k[s][:, None]] = 0.0
        return s, u, q, pr.sum(1), av

    def gain(self, c):
        s, _, q, dr, av = self._terms(c)
        gq = np.minimum(1, (self.Q[s] + q) / 2) - np.minimum(1, self.Q[s] / 2)
        gr = (np.minimum(self.R[s] + dr, R_TARGET) - np.minimum(self.R[s], R_TARGET)) / R_TARGET
        gv = np.maximum(av - self.V[s], 0.0)
        return float(np.sum(self.wq[s] * gq + self.wr[s] * gr + self.wv[s] * gv))

    def add(self, c):
        s, u, q, dr, av = self._terms(c)
        self.Q[s] += q
        self.R[s] += dr
        np.maximum.at(self.V, s, av)
        room = self.k[s] < K_VIEWS
        self.U[s[room], self.k[s[room]]] = u[room]
        self.UQ[s[room], self.k[s[room]]] = q[room]
        self.k[s[room]] += 1

    def score(self):
        return float(np.sum(self.wq * np.minimum(1, self.Q / 2) + self.wr * np.minimum(self.R, R_TARGET) / R_TARGET
                            + self.wv * self.V))

    def run(self, n_cand, eps=0.05):
        """Lazy greedy (Minoux) with a full refresh every REFRESH_EVERY picks. -> chosen ids, score curve."""
        heap = [(-self.gain(c), c) for c in range(n_cand) if self.ptr[c + 1] > self.ptr[c]]
        heapq.heapify(heap)
        chosen, curve, gains = [], [], []
        while heap:
            _, c = heapq.heappop(heap)
            g = self.gain(c)
            if g < eps:
                if heap and -heap[0][0] >= eps:
                    continue
                break
            if heap and -g > heap[0][0] + 1e-12:
                heapq.heappush(heap, (-g, c))
                continue
            self.add(c)
            chosen.append(c)
            gains.append(g)
            curve.append(self.score())
            if len(chosen) % REFRESH_EVERY == 0:
                heap = [(-self.gain(x), x) for _, x in heap]
                heapq.heapify(heap)
        return np.asarray(chosen, np.int64), np.asarray(curve), np.asarray(gains)


# ---------------------------------------------------------------- batching v2 (shared visibility, wave)

def batches_v2(sel_ci, sel_si, n_sel, known0, centres, cap_edge=12, cap_inside=32, k_inside=0.8, k_min=0.5):
    """Order selected cameras into requests: next seed = most-known camera; grow by shared samples with the batch.
    known0: bool per level sample (seen by accepted frames). Returns list of camera-row lists and deferred count."""
    order = np.argsort(sel_ci, kind="stable")
    ci, si = sel_ci[order], sel_si[order]
    ptr = np.searchsorted(ci, np.arange(n_sel + 1))
    known = known0.copy()
    left = set(range(n_sel))
    out, forced = [], 0

    def kfrac(c):
        s = si[ptr[c]:ptr[c + 1]]
        return float(known[s].mean()) if len(s) else 1.0

    while left:
        ks = {c: kfrac(c) for c in left}
        seed = max(left, key=lambda c: (ks[c], -c))
        if ks[seed] < k_min:
            forced += 1  # nothing half known: a bridge view is needed (counted, not built here)
        cap = cap_inside if ks[seed] >= k_inside else cap_edge
        batch = [seed]
        left.discard(seed)
        bs = set(si[ptr[seed]:ptr[seed + 1]].tolist())
        while len(batch) < cap and left:
            best, bv = None, 0
            for c in left:
                s = si[ptr[c]:ptr[c + 1]]
                if ks[c] < k_min and cap == cap_edge:
                    continue
                v = sum(1 for x in s.tolist() if x in bs)
                if v > bv:
                    best, bv = c, v
            if best is None:  # nothing shares samples with the batch: continue the trajectory to the nearest centre
                ok = [c for c in left if ks[c] >= k_min or cap == cap_inside]
                if not ok:
                    break
                cb = centres[batch].mean(0)
                best = min(ok, key=lambda c: float(np.linalg.norm(centres[c] - cb)))
            batch.append(best)
            left.discard(best)
            bs |= set(si[ptr[best]:ptr[best + 1]].tolist())
        for c in batch:
            known[si[ptr[c]:ptr[c + 1]]] = True
        out.append(batch)
    return out, forced


def price_batches(level, batches, n_context=11):
    reqs = []
    for b, batch in enumerate(batches):
        reqs.append(price_request(Request(f"L{level}-G{b:04d}", "atlasGenerate", level,
                                          targets=[{"camera_id": f"c{i}"} for i in batch],
                                          context=[INPUT_FRAME] + [f"ctx{j}" for j in range(n_context - 1)],
                                          return_depth=True)))
    return reqs


def chunks_for(prep, level, idx, g_l, ci, si, cams_c, quality):
    proxy, params = prep.proxy, prep.params
    expected = prep.k * prep.area_m2[idx] / g_l ** 2
    ids = [f"L{level}-{i:05d}" for i in range(len(cams_c))]
    ch = make_chunks(level, proxy.pos[idx], expected, ci, si, ids, cams_c, margin_world(proxy.v, params.factor),
                     recon_frame_limit(quality))
    assign_quality(ch, quality, [False] * len(ch))
    return len(ch), sum(price_request(Request(f"R{n}", "posedImages2Splats", level,
                                              targets=[{"camera_id": i} for i in c.frame_ids], chunk_id=c.id),
                                      refine=c.quality == "refined").credits_est for n, c in enumerate(ch))


def l0_known(prep):
    """Known fraction of each current L0 target vs. what the input camera sees (generated views far from the known
    area are invented, Atlas docs: build-a-scene.md, scene.md 'about half filled with known points')."""
    if not prep.l0_cameras:
        return None
    proxy, params = prep.proxy, prep.params
    occ = visibility_occupancy(proxy)
    c2w = np.stack([c.c2w for c in prep.l0_cameras])
    ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, occ, proxy.pos, proxy.normal)
    known = np.zeros(len(proxy), bool)
    known[si[ci == 0]] = True
    fr = []
    for k in range(1, len(c2w)):
        s = si[ci == k]
        fr.append(float(known[s].mean()) if len(s) else 0.0)
    fr = np.asarray(fr)
    centres = np.unique(np.round(c2w[1:, :3, 3], 6), axis=0)
    return {"targets": len(fr), "distinct_centres": len(centres),
            "known_ge_0.5": int(np.sum(fr >= 0.5)), "known_0.25_0.5": int(np.sum((fr >= 0.25) & (fr < 0.5))),
            "known_lt_0.25": int(np.sum(fr < 0.25))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--out")
    a = ap.parse_args()
    t0 = time.perf_counter()
    spec = load_scene(a.scene)
    splats = load_l0_splats(spec)
    prep = pipeline.prepare(spec, splats)
    strategy = spec.strategy
    levels, _, _ = plan_with_caps(prep, strategy)
    proxy, params = prep.proxy, prep.params
    occ = visibility_occupancy(proxy)
    vdir_all = viewer_dirs(prep, proxy.pos, proxy.normal, occ)
    res = {"scene": spec.name, "l0": l0_known(prep), "levels": [], "planning_s": None}
    quality = spec.recon.quality
    accepted = np.zeros(len(proxy), bool)
    if prep.l0_cameras:
        c2w0 = np.stack([c.c2w for c in prep.l0_cameras])
        _, s0 = visible_pairs(c2w0, params.hfov_deg, params.width, params.height, occ, proxy.pos, proxy.normal)
        accepted[s0] = True
    tot = {"cur": [0, 0, 0.0, 0, 0.0], "v2": [0, 0, 0.0, 0, 0.0]}  # cameras, requests, gen credits, chunks, recon
    for lr in levels:
        lp = lr.cover
        idx, g_l = lp.samples, lp.g_l_m
        pos, nrm = proxy.pos[idx], proxy.normal[idx]
        vdir = vdir_all[idx] if vdir_all is not None else None
        # current plan, counting pairs over every chosen camera that sees the sample
        cc2w = np.stack([c.c2w for c in lp.cameras])
        cur_ci, cur_si, cur_u, cur_q = pair_table(cc2w[:, :3, 3], lp.seen_cam, lp.seen_sample, pos, nrm, g_l, params)
        cur, _ = describe(cc2w, cur_ci, cur_si, cur_u, cur_q, nrm, len(idx), vdir)
        hv = np.isfinite(vdir[:, 0]) if vdir is not None else None
        cur_a = viewer_align(cur_u, vdir[cur_si]) if vdir is not None else None
        gen_cur = lr.requests[strategy]
        cur["requests"] = len(gen_cur)
        cur["gen_credits"] = round(sum(r.credits_est for r in gen_cur))
        cur["chunks"] = len(lr.chunks)
        cur["recon_credits"] = round(sum(r.credits_est for r in lr.recon))
        # v2
        t1 = time.perf_counter()
        c2w, fam = v2_candidates(prep, idx, g_l, lr.level)
        centres = c2w[:, :3, 3]
        dmax = float(distance_for_gsd(COUNT_FACTOR * g_l.max(), params.hfov_deg, params.width, params.factor))
        ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, occ, pos, nrm, max_dist=dmax)
        pci, psi, pu, pq = pair_table(centres, ci, si, pos, nrm, g_l, params)
        pa = viewer_align(pu, vdir[psi]) if vdir is not None else None
        gr = PairGreedy(pci, psi, pu, pq, len(c2w), len(idx), pa, hv)
        chosen, curve, gains = gr.run(len(c2w))
        t_v2 = time.perf_counter() - t1
        thr = STOP_REL * gains[0] if len(gains) else 0.0
        low = np.nonzero(gains < thr)[0]
        n_stop = int(low[0]) if len(low) else len(chosen)
        full = len(chosen)
        chosen_all = chosen
        chosen = chosen[:n_stop]
        rows = np.sort(chosen)
        m = np.isin(pci, rows)
        remap = np.searchsorted(rows, pci[m])
        v2, _ = describe(c2w[rows], remap, psi[m], pu[m], pq[m], nrm, len(idx), vdir)
        v2["candidates"] = len(c2w)
        v2["family_candidates"] = {str(k): int(np.sum(fam == k)) for k in (1, 2, 3, 4)}
        v2["family_chosen"] = {str(k): int(np.sum(fam[rows] == k)) for k in (1, 2, 3, 4)}
        # fewer views at equal score: picks until the v2 objective reaches the current plan's objective
        cg = PairGreedy(cur_ci, cur_si, cur_u, cur_q, len(cc2w), len(idx), cur_a, hv)
        for c in range(len(cc2w)):
            cg.add(c)
        cur_obj = cg.score()
        hit = np.nonzero(curve >= cur_obj)[0]
        v2["objective"] = round(float(curve[n_stop - 1]) if n_stop else 0.0, 1)
        v2["objective_full"] = round(float(curve[-1]) if len(curve) else 0.0, 1)
        v2["cameras_full_greedy"] = full
        v2["cameras_at_frac_of_full"] = {str(f): int(np.argmax(curve >= f * curve[-1]) + 1) for f in (0.9, 0.95, 0.98, 0.99)}
        v2["first_gain"] = round(float(gains[0]), 1) if len(gains) else 0.0
        cur["objective"] = round(cur_obj, 1)
        v2["cameras_at_current_objective"] = int(hit[0] + 1) if len(hit) else None
        if len(hit):  # the same batching for the prefix that only matches the current objective
            r_eq = np.sort(chosen_all[:hit[0] + 1])
            m_eq = np.isin(ci, r_eq)
            e_ci = np.searchsorted(r_eq, ci[m_eq])
            b_eq, _ = batches_v2(e_ci, si[m_eq], len(r_eq), accepted[idx], centres[r_eq])
            q_eq = price_batches(lr.level, b_eq)
            v2["equal_objective"] = {"cameras": len(r_eq), "requests": len(q_eq),
                                     "gen_credits": round(sum(r.credits_est for r in q_eq))}
        # batches and chunks
        vis_ci, vis_si = ci[np.isin(ci, rows)], si[np.isin(ci, rows)]
        vis_ci = np.searchsorted(rows, vis_ci)
        bt, forced = batches_v2(vis_ci, vis_si, len(rows), accepted[idx], centres[rows])
        reqs = price_batches(lr.level, bt)
        v2["requests"] = len(reqs)
        v2["batch_sizes"] = [len(b) for b in bt]
        v2["seeds_below_half_known"] = forced
        v2["gen_credits"] = round(sum(r.credits_est for r in reqs))
        n_ch, rc = chunks_for(prep, lr.level, idx, g_l, vis_ci, vis_si, centres[rows], quality)
        v2["chunks"], v2["recon_credits"] = n_ch, round(rc)
        v2["seconds"] = round(t_v2, 1)
        res["levels"].append({"level": lr.level, "current": cur, "v2": v2})
        for k, d in (("cur", cur), ("v2", v2)):
            tot[k][0] += d["cameras"]
            tot[k][1] += d["requests"]
            tot[k][2] += d["gen_credits"]
            tot[k][3] += d["chunks"]
            tot[k][4] += d["recon_credits"]
        _, s_acc = visible_pairs(c2w[rows], params.hfov_deg, params.width, params.height, occ, proxy.pos, proxy.normal,
                                 max_dist=dmax)
        accepted[s_acc] = True
    res["totals"] = {k: dict(zip(["cameras", "requests", "gen_credits", "chunks", "recon_credits"], v))
                     for k, v in tot.items()}
    res["planning_s"] = round(time.perf_counter() - t0, 1)
    txt = json.dumps(res, indent=1)
    print(txt)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
