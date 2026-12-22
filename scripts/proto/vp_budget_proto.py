"""PROTOTYPE for docs/design/budget-and-fov.md. Not the planner: numbers for the design only.

1. FOV table at 1280x720: focal length, vertical FOV, pixels per degree (centre, edge, mean), edge stretch, solid
   angle and the least number of views that tile the sphere.
2. Holes and the zero-hole floor. Rays leave viewer probes (input camera, viewer-zone probes every 10 m, drone-volume
   probes, a ring around a focus point that is not a viewer zone) in Fibonacci directions. A ray is covered when a
   chosen view sees its first-hit surface sample (any GSD) or, for a ray that escapes (sky, far), when a chosen view
   contains the direction and the view's own ray in that direction escapes too (content at infinity). The floor is
   a greedy weighted set cover (Chvatal 1979) of what L0 leaves uncovered, with candidate views at the probes, for
   the scene's fixed hfov and for a mixed hfov family. B_min = L0 + floor generation + floor draft recon.
3. Detail levels at full detail, fixed vs mixed hfov: the v2 candidates (vp2_proto.py) are built once per hfov (each
   camera at the distance that meets G_l for its hfov); lazy greedy on the v2 pair objective over a random subset
   of the level samples. Views per level, their hfov mix, pair shares, and alpha = views / (E_l / (k W H)): views
   per image-load of the level.
4. Budgets. The budget left after B_min buys levels. Generation = alpha E_l / kWH views per level in requests of
   <= 112 targets + 16 context (128 views per request) at 40 credits per slot; recon = runs of <= 800k splats and
   the frame limit (refined 5000, draft 500). Three allocations: the shipped rule (spec 4.5, relax.py: the coarsest
   tier with level work x2 per round) and the proposed value-order fill (allocate: (sample, level) items in priority
   order, filling open recon runs before opening a new one) with two priority orders, tiered and uniform. Single pass
   (refined) and draft/final split (draft recon first; the final gets every draft frame free, adds finer items and
   reconstructs refined). Use --from-json to recompute only this part from an earlier run.

Run: python -X utf8 scripts/proto/vp_budget_proto.py examples/egypt-canal/hero-boat.yaml --out work/vpb/hero-boat.json
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
import time
import types
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import vp2_proto as v2

from gigasplat import units
from gigasplat.detail.field import tiers
from gigasplat.detail.viewer import probe_points
from gigasplat.plan import pipeline
from gigasplat.plan.candidates import look_at_many
from gigasplat.plan.gsd import distance_for_gsd
from gigasplat.plan.levels import in_level, level_target
from gigasplat.plan.visibility import (
    BORDER,
    first_hit,
    visibility_occupancy,
    visible_pairs,
)
from gigasplat.scene import load_l0_splats, load_scene

SLOT = 40.0  # credits per slot: unknown-price rule (spec §6, U2); atlasGenerate with returnDepth
# One atlasGenerate request holds at most 128 views, context plus targets: World Labs Blender extension Atlas 0.1.4
# cameras.py validate_generation and the atlas-blender skill ("at most 128 views, context plus targets"). 11 context /
# 32 targets is only the in-call depth path (atlas-generate.md), not a cap; above it depth is a separate step that
# needs one aspect ratio and centred principal points (ours are). Context 16: the atlas-blender skill's "16 or more
# for a larger scene". The web app (operation metadata, measured 2026-12-20) sent 16-63 context frames per target.
VIEWS_PER_REQUEST = 128
CTX = 16
TGT = VIEWS_PER_REQUEST - CTX
P_REFINED, P_DRAFT = 5000.0, 500.0  # posedImages2Splats per run (Atlas docs)
LIM_REFINED, LIM_DRAFT = 512, 32  # frames per recon run
T_SPLATS = 0.8 * 0.5 * 2_000_000  # chunk split threshold 0.8 * roi_share * splats_per_run (spec §4.5)
MIN_LEVEL_VIEWS = 4  # a level is never bought with fewer views (hero-boat L4 in v2: 4 views)
N_DIRS = 256  # Fibonacci directions per probe (about 12.7 deg apart)
MAX_PROBES = 64
PATH_PROBE_EVERY = 2  # keep every 2nd viewer probe of a path (probes are 5 m apart -> 10 m)
RING_M, RING_UP_M = 5.0, 1.0  # ring of 8 probes around a focus point that is not a viewer zone (ours)
FLOOR_PITCHES = (-75.0, -45.0, -15.0, 15.0, 45.0, 75.0)
FLOOR_HEAD_STEP = 30.0
SPLIT_DRAFT_SHARE = 0.25
SQRT2 = math.sqrt(2.0)


# ---------------------------------------------------------------- FOV table

def fov_row(h: float, w: int, hh: int) -> dict:
    hr = math.radians(h)
    f = w / (2.0 * math.tan(hr / 2.0))
    vr = 2.0 * math.atan(hh / (2.0 * f))
    omega = 4.0 * math.asin(math.sin(hr / 2.0) * math.sin(vr / 2.0))
    dr = 2.0 * math.atan(math.hypot(w, hh) / (2.0 * f))
    return {"hfov": h, "fx_px": round(f, 1), "vfov": round(math.degrees(vr), 1), "dfov": round(math.degrees(dr), 1),
            "ppd_centre": round(f * math.pi / 180.0, 2), "ppd_edge": round(w / math.sin(hr) * math.pi / 180.0, 2),
            "ppd_mean": round(w / h, 2), "edge_stretch": round(1.0 / math.cos(hr / 2.0) ** 2, 2),
            "solid_angle_sr": round(omega, 3), "min_views_sphere": round(4.0 * math.pi / omega, 1),
            "distance_for_same_gsd_vs_60": round(f / (w / (2.0 * math.tan(math.radians(30.0)))), 3),
            "counted_offaxis_deg_at_target_distance": round(min(h / 2.0, math.degrees(math.acos(1 / 1.25))), 1)}


# ---------------------------------------------------------------- probes, rays, coverage

def fib_dirs(n: int) -> np.ndarray:
    i = np.arange(n) + 0.5
    y = 1.0 - 2.0 * i / n
    r = np.sqrt(1.0 - y * y)
    phi = math.pi * (3.0 - math.sqrt(5.0)) * i
    return np.stack([r * np.cos(phi), y, r * np.sin(phi)], 1)


def viewer_probes(prep, occ) -> tuple[np.ndarray, list]:
    sc, params = prep.scene, prep.params
    f = params.factor
    pts, kinds = [], []
    if prep.l0_cameras:
        pts.append(prep.l0_cameras[0].centre[None])
        kinds += ["input"]
    zone = probe_points(sc.detail.primitives, sc.viewer.eye_height_m, f)[::PATH_PROBE_EVERY]
    pts.append(zone)
    kinds += ["zone"] * len(zone)
    vol = v2.volume_probes(sc.detail.primitives, f)
    pts.append(vol)
    kinds += ["volume"] * len(vol)
    for p in sc.detail.primitives:
        if p.kind == "point" and not p.is_viewer_zone:
            c = np.asarray(p.at_m, np.float64) / f
            az = np.radians(np.arange(0, 360, 45))
            r = units.m_to_world(RING_M, f)
            ring = np.stack([c[0] + r * np.cos(az), np.full(8, c[1] + units.m_to_world(RING_UP_M, f)),
                             c[2] + r * np.sin(az)], 1)
            pts.append(ring)
            kinds += ["ring"] * 8
    P = np.concatenate([p for p in pts if len(p)]).astype(np.float64)
    kinds = np.asarray(kinds)
    ok = ~occ.at(P)
    if params.water_y is not None:
        ok &= P[:, 1] > params.water_y
    P, kinds = P[ok], kinds[ok]
    if len(P) > MAX_PROBES:  # keep the input camera, spread the rest evenly
        rest = np.nonzero(kinds != "input")[0]
        keep = rest[np.round(np.linspace(0, len(rest) - 1, MAX_PROBES - 1)).astype(int)]
        sel = np.r_[np.nonzero(kinds == "input")[0], keep]
        P, kinds = P[sel], kinds[sel]
    return P, kinds.tolist()


def cast(occ, starts, dirs, max_dist):
    """First hit along each ray -> (hit bool, hit point)."""
    step = occ.v / 2.0
    n = int(max_dist / step) + 1
    k = first_hit(occ, starts, dirs, n, step)
    return k >= 0, starts + (np.maximum(k, 0) * step)[:, None] * dirs


def dirs_in_view(c2w, hfov, w, hh, dirs, border=BORDER) -> np.ndarray:
    """M x N bool: direction n inside the frustum of camera m (same projection and border as visible_pairs)."""
    f = w / (2.0 * math.tan(math.radians(hfov) / 2.0))
    dc = np.einsum("nk,mkl->mnl", dirs, c2w[:, :3, :3])
    z = -dc[..., 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u, v = w / 2.0 + f * dc[..., 0] / z, hh / 2.0 - f * dc[..., 1] / z
    return (z > 0) & (u >= border * w) & (u <= (1 - border) * w) & (v >= border * hh) & (v <= (1 - border) * hh)


class Universe:
    """Elements to cover: surface samples first hit by a probe ray (weight = rays), then escaping directions (weight =
    rays). ``ray_elem`` maps every probe ray to its element (-1 = unmapped hit)."""

    def __init__(self, prep, occ, probes, dirs, max_dist):
        proxy = prep.proxy
        P = np.repeat(probes, len(dirs), 0)
        D = np.tile(dirs, (len(probes), 1))
        hit, X = cast(occ, P, D, max_dist)
        tree = cKDTree(proxy.pos)
        dist, near = tree.query(X[hit], distance_upper_bound=4.0 * occ.v)
        mapped = np.isfinite(dist)
        # the ray stops at the dilated occupancy shell, so its nearest sample can be one the probe cannot see; such
        # rays are mapping artefacts and are left out (counted as unmapped): the sample must pass the planner's own
        # visibility test from the probe (six 120 deg views at the probe)
        hit_idx0 = np.nonzero(hit)[0]
        if mapped.any():
            cand = np.unique(near[mapped])
            cube = np.array([[1, 0, 0], [-1, 0, 0], [0, 0, 1], [0, 0, -1], [0, 1, 1e-3], [0, -1, 1e-3]], np.float64)
            c2w = look_at_many(np.repeat(probes, 6, 0), np.repeat(probes, 6, 0) + 10.0 * np.tile(cube, (len(probes), 1)))
            p = prep.params
            ci, si = visible_pairs(c2w, 120.0, p.width, p.height, occ, proxy.pos[cand], proxy.normal[cand])
            seen = np.zeros((len(probes), len(cand)), bool)
            seen[ci // 6, si] = True
            probe_of = hit_idx0[mapped] // len(dirs)
            ok = seen[probe_of, np.searchsorted(cand, near[mapped])]
            mapped[np.nonzero(mapped)[0][~ok]] = False
        hs = near[mapped]
        self.surf, inv = np.unique(hs, return_inverse=True)
        self.n_surf = len(self.surf)
        ray_elem = np.full(len(P), -1, np.int64)
        ray_elem[hit_idx0[mapped]] = inv
        esc = ~hit
        self.esc = esc.reshape(len(probes), len(dirs))
        self.sky_dirs = np.nonzero(self.esc.any(0))[0]
        sky_pos = np.full(len(dirs), -1, np.int64)
        sky_pos[self.sky_dirs] = np.arange(len(self.sky_dirs))
        dir_of_ray = np.tile(np.arange(len(dirs)), len(probes))
        ray_elem[esc] = self.n_surf + sky_pos[dir_of_ray[esc]]
        self.ray_elem = ray_elem
        self.n = self.n_surf + len(self.sky_dirs)
        self.weight = np.bincount(ray_elem[ray_elem >= 0], minlength=self.n).astype(np.float64)
        self.rays = len(P)
        self.unmapped = int(np.sum(ray_elem < 0))
        self.sky_rays = int(esc.sum())

    def holes(self, covered) -> dict:
        m = self.ray_elem >= 0
        cov = covered[self.ray_elem[m]]
        sky = self.ray_elem[m] >= self.n_surf
        return {"rays": int(m.sum()), "holes_share": round(float(1 - cov.mean()), 4),
                "sky_rays": int(sky.sum()), "sky_holes_share": round(float(1 - cov[sky].mean()) if sky.any() else 0, 4),
                "surface_holes_share": round(float(1 - cov[~sky].mean()) if (~sky).any() else 0, 4)}


def cover_lists(prep, occ, uni, dirs, c2w, hfovs, sky_ok) -> list[np.ndarray]:
    """Element lists per camera. ``sky_ok``: M x N bool, the camera's own ray in direction n escapes."""
    params, proxy = prep.params, prep.proxy
    w, hh = params.width, params.height
    spos, snrm = proxy.pos[uni.surf], proxy.normal[uni.surf]
    out = [[] for _ in range(len(c2w))]
    for h in np.unique(hfovs):
        rows = np.nonzero(hfovs == h)[0]
        if uni.n_surf:
            ci, si = visible_pairs(c2w[rows], float(h), w, hh, occ, spos, snrm)
            order = np.argsort(ci, kind="stable")
            ci, si = ci[order], si[order]
            ptr = np.searchsorted(ci, np.arange(len(rows) + 1))
            for k, r in enumerate(rows):
                out[r].append(si[ptr[k]:ptr[k + 1]])
        if len(uni.sky_dirs):
            ins = dirs_in_view(c2w[rows], float(h), w, hh, dirs[uni.sky_dirs]) & sky_ok[rows][:, uni.sky_dirs]
            for k, r in enumerate(rows):
                out[r].append(uni.n_surf + np.nonzero(ins[k])[0])
    return [np.concatenate(x) if x else np.zeros(0, np.int64) for x in out]


def greedy_cover(lists, weight, covered0):
    """Chvatal greedy (unit cost): pick the view covering the most uncovered weight, lazily. -> picks, covered."""
    covered = covered0.copy()

    def gain(c):
        e = lists[c]
        return float(weight[e[~covered[e]]].sum()) if len(e) else 0.0

    heap = [(-gain(c), c) for c in range(len(lists))]
    heap = [x for x in heap if x[0] < 0]
    heapq.heapify(heap)
    picks = []
    while heap:
        _, c = heapq.heappop(heap)
        g = gain(c)
        if g <= 0:
            continue
        if heap and -g > heap[0][0] + 1e-12:
            heapq.heappush(heap, (-g, c))
            continue
        picks.append(c)
        covered[lists[c]] = True
    return picks, covered


def gen_credits(n: int, ctx: int = CTX, tgt: int = TGT) -> float:
    """Generation requests of <= tgt targets + ctx context, 40 credits per slot (slots = targets + context, U4)."""
    return SLOT * (n + ctx * math.ceil(n / tgt)) if n > 0 else 0.0


def recon_credits(n_views: int, e_splats: float, quality: str) -> tuple[int, float]:
    if n_views <= 0:
        return 0, 0.0
    lim, price = (LIM_DRAFT, P_DRAFT) if quality == "draft" else (LIM_REFINED, P_REFINED)
    ch = max(math.ceil(e_splats / T_SPLATS), math.ceil(n_views / lim), 1)
    return ch, ch * price


def floor_part(prep, occ, l0_credits, fov_sets):
    params, proxy = prep.params, prep.proxy
    w, hh = params.width, params.height
    probes, kinds = viewer_probes(prep, occ)
    dirs = fib_dirs(N_DIRS)
    lo, hi = proxy.pos.min(0), proxy.pos.max(0)
    max_dist = 1.5 * float(np.max(hi - lo))
    uni = Universe(prep, occ, probes, dirs, max_dist)
    # L0 coverage
    covered0 = np.zeros(uni.n, bool)
    if prep.l0_cameras:
        c2w = np.stack([c.c2w for c in prep.l0_cameras])
        hf = np.array([round(c.hfov_deg, 3) for c in prep.l0_cameras])
        sky_ok = np.zeros((len(c2w), len(dirs)), bool)
        for m in range(len(c2w)):
            ins = dirs_in_view(c2w[m:m + 1], hf[m], w, hh, dirs)[0]
            j = np.nonzero(ins)[0]
            hit, _ = cast(occ, np.repeat(c2w[m:m + 1, :3, 3], len(j), 0), dirs[j], max_dist)
            sky_ok[m, j[~hit]] = True
        for e in cover_lists(prep, occ, uni, dirs, c2w, hf, sky_ok):
            covered0[e] = True
    out = {"probes": len(probes), "probe_kinds": {k: kinds.count(k) for k in sorted(set(kinds))},
           "directions_per_probe": N_DIRS, "rays": uni.rays, "unmapped_hit_rays": uni.unmapped,
           "escaping_rays": uni.sky_rays, "surface_elements": uni.n_surf, "sky_elements": len(uni.sky_dirs),
           "l0_only": uni.holes(covered0), "floors": {}}
    # candidates at the probes
    base = yaw_pitch = v2.yaw_pitch_dirs(np.arange(0.0, 360.0, FLOOR_HEAD_STEP), FLOOR_PITCHES)
    del base
    for name, fovs in fov_sets.items():
        C2W, HF, PR = [], [], []
        for h in fovs:
            for p, c in enumerate(probes):
                C2W.append(look_at_many(np.repeat(c[None], len(yaw_pitch), 0), c + 10.0 * yaw_pitch))
                HF.append(np.full(len(yaw_pitch), float(h)))
                PR.append(np.full(len(yaw_pitch), p))
        C2W, HF, PR = np.concatenate(C2W), np.concatenate(HF), np.concatenate(PR)
        sky_ok = uni.esc[PR]  # a camera at probe p: its ray in direction n escapes iff the probe's ray does
        lists = cover_lists(prep, occ, uni, dirs, C2W, HF, sky_ok)
        picks, cov = greedy_cover(lists, uni.weight, covered0)
        n = len(picks)
        gen = gen_credits(n)
        ch, rc = recon_credits(n, 0.0, "draft")
        mix = {str(int(h)): int(np.sum(HF[picks] == h)) for h in fovs}
        pitch = np.degrees(np.arcsin(np.clip(-C2W[picks, 1, 2], -1, 1))) if n else np.zeros(0)
        out["floors"][name] = {
            "fovs": list(fovs), "candidates": len(C2W), "views": n, "fov_mix": mix,
            "views_pitch_ge_30": int(np.sum(pitch >= 30)),
            "after": uni.holes(cov), "uncoverable_weight_share": round(float(uni.weight[~cov].sum() / uni.weight.sum()), 4),
            "gen_credits": round(gen), "recon_chunks_draft": ch, "recon_credits": round(rc),
            "l0_credits": round(l0_credits), "B_min": round(l0_credits + gen + rc)}
    return out


# ---------------------------------------------------------------- detail levels, fixed vs mixed hfov

def level_sets(prep, g_mm):
    g_m = units.mm_to_m(np.asarray(g_mm, np.float64))
    gach = prep.g_ach_l0_m
    out = []
    for lv in range(1, pipeline.level_count(prep, g_mm) + 1):
        idx = np.nonzero(in_level(g_m, gach, lv))[0]
        out.append((lv, idx, level_target(g_m[idx], gach[idx], lv)))
    return out


def detail_level(prep, occ, idx, g_l, level, fovs, max_samples, rng):
    proxy, params = prep.proxy, prep.params
    sub = np.sort(rng.choice(len(idx), max_samples, replace=False)) if len(idx) > max_samples else np.arange(len(idx))
    ii, gg = idx[sub], g_l[sub]
    pos, nrm = proxy.pos[ii], proxy.normal[ii]
    C2W, HF, FAM, PCI, PSI, PU, PQ = [], [], [], [], [], [], []
    off = 0
    for h in fovs:
        pf = replace(params, hfov_deg=float(h))
        shim = types.SimpleNamespace(params=pf, proxy=proxy, scene=prep.scene, occ_near=prep.occ_near)
        c2w, fam = v2.v2_candidates(shim, ii, gg, level)
        if not len(c2w):
            continue
        dmax = float(distance_for_gsd(v2.COUNT_FACTOR * gg.max(), float(h), params.width, params.factor))
        ci, si = visible_pairs(c2w, float(h), params.width, params.height, occ, pos, nrm, max_dist=dmax)
        pci, psi, pu, pq = v2.pair_table(c2w[:, :3, 3], ci, si, pos, nrm, gg, pf)
        C2W.append(c2w), HF.append(np.full(len(c2w), float(h))), FAM.append(fam)
        PCI.append(pci + off), PSI.append(psi), PU.append(pu), PQ.append(pq)
        off += len(c2w)
    C2W, HF, FAM = np.concatenate(C2W), np.concatenate(HF), np.concatenate(FAM)
    PCI, PSI, PU, PQ = np.concatenate(PCI), np.concatenate(PSI), np.concatenate(PU), np.concatenate(PQ)
    gr = v2.PairGreedy(PCI, PSI, PU, PQ, off, len(ii))
    chosen, _curve, gains = gr.run(off)
    thr = v2.STOP_REL * gains[0] if len(gains) else 0.0
    low = np.nonzero(gains < thr)[0]
    n_stop = int(low[0]) if len(low) else len(chosen)
    rows = np.sort(chosen[:n_stop])
    m = np.isin(PCI, rows)
    d, _ = v2.describe(C2W[rows], np.searchsorted(rows, PCI[m]), PSI[m], PU[m], PQ[m], nrm, len(ii))
    e_full = float(np.sum(prep.k * prep.area_m2[idx] / g_l ** 2))
    kwh = prep.k * params.width * params.height
    # distance from each chosen camera to the samples it counts for (median), per hfov
    dist = {}
    for h in fovs:
        rr = rows[HF[rows] == h]
        mm = np.isin(PCI, rr)
        if mm.any():
            dist[str(int(h))] = round(float(np.median(np.linalg.norm(C2W[PCI[mm], :3, 3] - pos[PSI[mm]], axis=1)))
                                      * params.factor, 2)
    return {"level": level, "samples": len(idx), "samples_used": len(ii), "candidates": int(off),
            "views": len(rows), "fov_mix": {str(int(h)): int(np.sum(HF[rows] == h)) for h in fovs},
            "family_mix": {str(k): int(np.sum(FAM[rows] == k)) for k in (1, 2, 3, 4)},
            "median_range_m": dist, "E_splats": round(e_full), "alpha": round(len(rows) / max(e_full / kwh, 1e-9), 3),
            "share_views_ge3": d["share_views_ge3"], "share_R_ge2": d["share_R_ge2"],
            "share_band_pairs_ge2": d["share_band_pairs_ge2"], "mean_score": d["mean_score"]}


# ---------------------------------------------------------------- budgets

class Model:
    """Cost of a detail field from the measured alpha per level (one hfov mode)."""

    def __init__(self, prep, levels_meas):
        self.prep = prep
        self.alpha = [x["alpha"] for x in levels_meas]
        self.r2 = [x["share_R_ge2"] for x in levels_meas]
        self.mix = [x["fov_mix"] for x in levels_meas]
        p = prep.params
        self.kwh = prep.k * p.width * p.height

    def views(self, lv, e):
        a = self.alpha[min(lv, len(self.alpha)) - 1]
        return max(math.ceil(a * e / self.kwh), MIN_LEVEL_VIEWS)

    def levels(self, g_mm):
        out = []
        for lv, idx, gl in level_sets(self.prep, g_mm):
            e = float(np.sum(self.prep.k * self.prep.area_m2[idx] / gl ** 2))
            out.append({"level": lv, "idx": idx, "gl": gl, "E": e, "views": self.views(lv, e)})
        return out

    def cost(self, g_mm, quality="refined"):
        rows = self.levels(g_mm)
        gen = rec = 0.0
        ch = 0
        for r in rows:
            gen += gen_credits(r["views"])
            c, rc = recon_credits(r["views"], r["E"], quality)
            ch, rec = ch + c, rec + rc
        return gen + rec, {"gen": gen, "recon": rec, "chunks": ch, "views": sum(r["views"] for r in rows),
                           "levels": len(rows), "rows": rows}


def relax(prep, cost_fn, budget, policy):
    """Coarsen G until cost_fn(g) <= budget. tiered: spec 4.5 (coarsest tier with level work x2); uniform: all x sqrt2."""
    g = np.asarray(prep.g_mm, np.float64).copy()
    g_min = prep.field.g_min_mm
    rounds = 0
    while True:
        c, info = cost_fn(g)
        if c <= budget or rounds >= 80:
            return g, c, info, rounds
        work = pipeline.has_level_work(prep, g)
        if not work.any():
            return g, c, info, rounds
        if policy == "tiered":
            t = tiers(g, g_min)
            g[work & (t == int(t[work].max()))] *= 2.0
        else:
            g *= math.sqrt(2.0)
        rounds += 1


def level_items(prep, g_mm=None):
    """All (sample, level) upgrades of a field (default: the requested one): splats e = k area / G_l^2 at the level
    target. Tiers (priority) always come from the requested field."""
    g_mm = np.asarray(prep.g_mm if g_mm is None else g_mm, np.float64)
    g_m = units.mm_to_m(g_mm)
    gach = prep.g_ach_l0_m
    xs, ls, gls, es = [], [], [], []
    for lv in range(1, pipeline.level_count(prep, g_mm) + 1):
        idx = np.nonzero(in_level(g_m, gach, lv))[0]
        gl = level_target(g_m[idx], gach[idx], lv)
        xs.append(idx)
        ls.append(np.full(len(idx), lv))
        gls.append(gl)
        es.append(prep.k * prep.area_m2[idx] / gl ** 2)
    if not xs:
        z = np.zeros(0)
        return {"x": z.astype(np.int64), "level": z.astype(np.int64), "gl": z, "e": z,
                "n_x": np.zeros(len(g_m), np.int64), "tier": tiers(np.asarray(prep.g_mm), prep.field.g_min_mm)}
    x, lv, gl, e = (np.concatenate(a) for a in (xs, ls, gls, es))
    n_x = np.bincount(x, minlength=len(g_m))
    return {"x": x, "level": lv, "gl": gl, "e": e, "n_x": n_x, "tier": tiers(np.asarray(prep.g_mm), prep.field.g_min_mm)}


def relax_seq(prep, cost_fn, budget, policy, step=SQRT2, max_rounds=80):
    """Fields from the request to the first that fits cost_fn <= budget: tiered multiplies the coarsest tier that
    still has level work by `step` (spec 4.5 with x2), uniform multiplies every G by `step`."""
    g = np.asarray(prep.g_mm, np.float64).copy()
    g_min = prep.field.g_min_mm
    seq = [g.copy()]
    while len(seq) <= max_rounds:
        c, _ = cost_fn(g)
        if c <= budget:
            break
        work = pipeline.has_level_work(prep, g)
        if not work.any():
            break
        if policy == "tiered":
            t = tiers(g, g_min)
            g[work & (t == int(t[work].max()))] *= step
        else:
            g *= step
        seq.append(g.copy())
    return seq


def achieved(prep, info):
    ach = prep.g_ach_l0_m.copy()
    deep = np.zeros(len(ach), np.int64)
    for r in info["rows"]:
        ach[r["idx"]] = r["gl"]
        deep[r["idx"]] = r["level"]
    return ach, deep


def shortfall(prep, info):
    """Levels short of the request per sample: log2(achieved / requested), 0 when met."""
    ach, _ = achieved(prep, info)
    req = units.mm_to_m(np.asarray(prep.g_mm, np.float64))
    return np.log2(np.maximum(ach / req, 1.0))


def objective(prep, info, policy, t0):
    """tiered: per-tier mean shortfall, finest tier first (lexicographic); uniform: mean shortfall."""
    s = shortfall(prep, info)
    if policy == "tiered":
        return tuple(round(float(s[t0 == t].mean()), 2) for t in np.unique(t0))
    return (round(float(s.mean()), 3),)


def free_mask(items, prev_items, prev_bought):
    """Items of this pass already generated in an earlier pass: same sample, level and target."""
    if prev_items is None or not prev_bought.any():
        return None
    k_prev = prev_items["x"][prev_bought] * 64 + prev_items["level"][prev_bought]
    g_prev = prev_items["gl"][prev_bought]
    o = np.argsort(k_prev)
    k_prev, g_prev = k_prev[o], g_prev[o]
    k = items["x"] * 64 + items["level"]
    j = np.clip(np.searchsorted(k_prev, k), 0, len(k_prev) - 1)
    return (k_prev[j] == k) & (np.abs(g_prev[j] - items["gl"]) <= 1e-9 * items["gl"])


def best_fill(prep, model, budget, policy, quality="refined", prev=None, stride=4):
    """Proposed allocation: relax the request in sqrt2 steps (policy order) until the fast cost model fits, run the
    value-order fill on the fields of that sequence (the request, every field where the focus tier changed, every
    `stride`-th field and the last) and keep the best by the policy's objective. The fill spends what the relaxation
    leaves; the relaxation lets the last level of a tier stop between ladder rungs."""
    t0 = tiers(np.asarray(prep.g_mm, np.float64), prep.field.g_min_mm)
    seq = relax_seq(prep, lambda g: model.cost(g, quality), budget, policy)
    keep = {0, len(seq) - 1} | set(range(0, len(seq), stride))
    keep |= {i for i in range(1, len(seq)) if not np.array_equal(seq[i][t0 == 0], seq[i - 1][t0 == 0])}
    cands = [seq[i] for i in sorted(keep)]
    if policy == "tiered":  # the shipped x2 rule's field too, so the fill is never worse than that rule
        cands.append(relax(prep, lambda g: model.cost(g, quality), budget, "tiered")[0])
    best = None
    for g in cands:
        items = level_items(prep, g)
        if not len(items["x"]):
            continue
        free = free_mask(items, *prev) if prev is not None else None
        c, info = allocate(prep, model, items, budget, policy, quality, free)
        score = objective(prep, info, policy, t0)
        if best is None or score < best[0]:
            best = (score, c, info, items)
    if best is None:
        return 0.0, {"gen": 0.0, "recon": 0.0, "chunks": 0, "views": 0, "new_views": 0, "levels": 0, "rows": [],
                     "bought": np.zeros(0, bool)}, None
    return best[1], best[2], best[3]


def allocate(prep, model, items, budget, policy, quality="refined", free=None):
    """Proposed allocator (design §3.4): Funkhouser-Sequin value order with fixed run costs.

    Items (sample x, level l) are taken in the policy's priority order; level l of x needs level l-1 of x. An item
    goes into the open recon run of its level when that run has room (splats <= T, frames <= limit): it then costs only
    the exact increase of its level's generation credits (alpha e / kWH views; requests of 112 targets + 16 context;
    at least 4 views per level). Otherwise it also opens a run (5,000 refined / 500 draft) if the budget allows, else
    it is skipped and later items may still fill open runs. tiered: (tier, level) ascending, so the focus gets every
    level before the background gets any (the order spec §4.5 relaxes in reverse). uniform: (n_x - l) descending, so
    every sample is short of its request by the same number of levels. `free` = items already generated (draft),
    which cost no generation in the final pass."""
    p_run, lim = (P_REFINED, LIM_REFINED) if quality == "refined" else (P_DRAFT, LIM_DRAFT)
    x, lv, e = items["x"], items["level"], items["e"]
    g_req = np.asarray(prep.g_mm, np.float64)
    if policy == "tiered":
        order = np.lexsort((g_req[x], lv, items["tier"][x]))
    else:
        order = np.lexsort((g_req[x], items["tier"][x], -(items["n_x"][x] - lv)))

    alpha = np.array([model.alpha[min(int(v), len(model.alpha)) - 1] for v in range(1, int(lv.max()) + 1)])
    dv_all = alpha[lv - 1] * e / model.kwh
    have = np.zeros(len(prep.g_mm), np.int64)
    bought = np.zeros(len(x), bool)
    n_lev = int(lv.max())
    run_s = np.zeros(n_lev + 1)
    run_v = np.zeros(n_lev + 1)
    runs = np.zeros(n_lev + 1, np.int64)
    spent = 0.0
    free = np.zeros(len(x), bool) if free is None else free
    have = have.tolist()
    run_s, run_v, runs = run_s.tolist(), run_v.tolist(), runs.tolist()
    vn = [0.0] * (n_lev + 1)  # new (generated in this pass) views per level, fractional
    xl, lvl, el, dvl, frl = x.tolist(), lv.tolist(), e.tolist(), dv_all.tolist(), free.tolist()
    for i in order.tolist():
        l_i = lvl[i]
        xi = xl[i]
        if have[xi] != l_i - 1:
            continue
        dv = dvl[i]
        e_i = el[i]
        if frl[i]:
            g_cost = 0.0
        else:
            before = gen_credits(max(math.ceil(vn[l_i] - 1e-9), MIN_LEVEL_VIEWS)) if vn[l_i] > 0 else 0.0
            g_cost = gen_credits(max(math.ceil(vn[l_i] + dv - 1e-9), MIN_LEVEL_VIEWS)) - before
        if runs[l_i] and run_s[l_i] + e_i <= T_SPLATS and run_v[l_i] + dv <= lim:
            cost = g_cost
            new_run = False
        else:
            cost = g_cost + p_run
            new_run = True
        if spent + cost > budget:
            continue
        spent += cost
        if not frl[i]:
            vn[l_i] += dv
        if new_run:
            runs[l_i] += 1
            run_s[l_i] = run_v[l_i] = 0.0
        run_s[l_i] += e_i
        run_v[l_i] += dv
        have[xi] = l_i
        bought[i] = True
    runs = np.asarray(runs, np.int64)
    rows = []
    gen = rec = 0.0
    for l_i in range(1, n_lev + 1):
        m = bought & (lv == l_i)
        if not m.any():
            continue
        e_l = float(e[m].sum())
        views = max(math.ceil(float(dv_all[m].sum())), MIN_LEVEL_VIEWS)
        new_views = max(math.ceil(vn[l_i] - 1e-9), MIN_LEVEL_VIEWS) if vn[l_i] > 0 else 0
        gen += gen_credits(new_views) if new_views else 0.0
        rec += runs[l_i] * p_run
        rows.append({"level": l_i, "idx": x[m], "gl": items["gl"][m], "E": e_l, "views": views,
                     "new_views": new_views, "runs": int(runs[l_i])})
    info = {"gen": gen, "recon": rec, "chunks": int(runs.sum()), "views": sum(r["views"] for r in rows),
            "new_views": sum(r["new_views"] for r in rows), "levels": len(rows), "rows": rows, "bought": bought}
    return gen + rec, info


def summarise(prep, model, info, focus, back):
    ach, deep = achieved(prep, info)
    req = units.mm_to_m(np.asarray(prep.g_mm, np.float64))
    short = np.log2(np.maximum(ach / req, 1.0))
    has = deep >= 1
    r2 = np.array(model.r2)[np.minimum(deep[has], len(model.r2)) - 1] if has.any() else np.zeros(0)
    mix = {}
    for r in info["rows"]:
        m = model.mix[min(r["level"], len(model.mix)) - 1]
        tot = max(sum(m.values()), 1)
        for k, v in m.items():
            mix[k] = mix.get(k, 0.0) + r["views"] * v / tot
    return {"levels": info["levels"], "views": info["views"], "fov_mix_est": {k: round(v) for k, v in mix.items()},
            "gsd_focus_mm": round(float(np.median(ach[focus])) * 1000, 2),
            "gsd_background_mm": round(float(np.median(ach[back])) * 1000, 2),
            "share_samples_with_levels": round(float(has.mean()), 3),
            "share_at_request": round(float(np.mean(ach <= 1.001 * req)), 3),
            "shortfall_mean": round(float(short.mean()), 3),
            "shortfall_focus": round(float(short[focus].mean()), 3),
            "shortfall_max": round(float(short.max()), 2),
            "share_R_ge2_where_levels": round(float(r2.mean()), 3) if len(r2) else None}


def budget_part(prep, models, floors, budgets):
    g0 = np.asarray(prep.g_mm, np.float64)
    t0 = tiers(g0, prep.field.g_min_mm)
    focus, back = t0 == 0, t0 == int(t0.max())
    items0 = level_items(prep)
    out = {"focus_samples": int(focus.sum()), "background_samples": int(back.sum()),
           "requested_focus_mm": round(float(np.median(g0[focus])), 2),
           "requested_background_mm": round(float(np.median(g0[back])), 2),
           "l0_only": {"gsd_focus_mm": round(float(np.median(prep.g_ach_l0_m[focus])) * 1000, 2),
                       "gsd_background_mm": round(float(np.median(prep.g_ach_l0_m[back])) * 1000, 2)},
           "items": len(items0["x"]), "full": {}, "single": [], "split": []}

    def row_of(model, info, c, bmin, extra):
        return {**extra, "status": "ok" if info["levels"] else "warn: floor only, no detail level fits",
                "credits": round(bmin + c), "floor": bmin, "gen": round(info["gen"]), "recon": round(info["recon"]),
                "chunks": info["chunks"], **summarise(prep, model, info, focus, back)}

    for mode, model in models.items():
        bmin = floors[mode]["B_min"]
        c, info = allocate(prep, model, items0, 1e15, "tiered")
        out["full"][mode] = row_of(model, info, c, bmin, {"B_min": bmin, "detail_credits": round(c)})
    for b in budgets:
        for mode, model in models.items():
            bmin = floors[mode]["B_min"]
            if b < bmin:
                out["single"].append({"budget": b, "mode": mode, "status": f"refuse: below zero-hole minimum {bmin}"})
                out["split"].append({"budget": b, "mode": mode, "status": f"refuse: below zero-hole minimum {bmin}"})
                continue
            _g, c, info, rounds = relax(prep, lambda x, m=model: m.cost(x, "refined"), b - bmin, "tiered")
            out["single"].append(row_of(model, info, c, bmin, {"budget": b, "mode": mode,
                                                                "policy": "tiered-x2 (spec 4.5)", "rounds": rounds}))
            for policy in ("tiered", "uniform"):
                c, info, _ = best_fill(prep, model, b - bmin, policy)
                out["single"].append(row_of(model, info, c, bmin, {"budget": b, "mode": mode,
                                                                    "policy": policy + "-fill"}))
            # draft / final split, tiered: the final pass gets every frame the draft generated for free
            bd = max(round(SPLIT_DRAFT_SHARE * b), bmin)
            cd, infod, itd = best_fill(prep, model, bd - bmin, "tiered", "draft")
            bf = b - bmin - cd  # what the draft did not spend rolls over to the final
            prev = (itd, infod["bought"]) if itd is not None else None
            cf, infof, _ = best_fill(prep, model, bf, "tiered", "refined", prev=prev)
            out["split"].append({
                "budget": b, "mode": mode, "draft_budget": bd, "final_budget": bf,
                "draft": row_of(model, infod, cd, bmin, {}),
                "final": {**row_of(model, infof, cf, 0, {}), "new_views": infof["new_views"],
                          "reused_views": infof["views"] - infof["new_views"]},
                "total": round(bmin + cd + cf)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--out")
    ap.add_argument("--mixed", default="40,60,90,120", help="hfov family for the mixed mode (deg)")
    ap.add_argument("--floor-mixed", default="60,90,120,144", help="hfov family for the mixed zero-hole floor (deg)")
    ap.add_argument("--budgets", default="5000,15000,40000,90000")
    ap.add_argument("--max-samples", type=int, default=5000, help="level samples used by the greedy (random subset)")
    ap.add_argument("--from-json", help="reuse floor and detail of an earlier run; recompute the budget part only")
    a = ap.parse_args()
    t0 = time.perf_counter()
    spec = load_scene(a.scene)
    prep = pipeline.prepare(spec, load_l0_splats(spec))
    params = prep.params
    occ = visibility_occupancy(prep.proxy)
    fixed = [float(params.hfov_deg)]
    mixed = [float(x) for x in a.mixed.split(",")]
    floor_mixed = [float(x) for x in a.floor_mixed.split(",")]
    res = {"scene": spec.name, "prototype": True, "hfov_fixed": fixed[0],
           "fov_table": [fov_row(h, params.width, params.height)
                         for h in sorted(set(mixed + fixed + floor_mixed + [113.3]))]}
    l0c = sum(r.credits_est for r in pipeline.l0_requests(prep))
    if a.from_json:
        old_res = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        res["holes"], res["detail"] = old_res["holes"], old_res["detail"]
        models = {m: Model(prep, res["detail"][m]) for m in ("fixed", "mixed")}
        res["budgets"] = budget_part(prep, models, res["holes"]["floors"], [int(x) for x in a.budgets.split(",")])
        res["seconds"] = round(time.perf_counter() - t0, 1)
        txt = json.dumps(res, indent=1)
        Path(a.out or a.from_json).write_text(txt, encoding="utf-8")
        print(f"[{spec.name}] budgets recomputed {res['seconds']} s", file=sys.stderr, flush=True)
        return
    t1 = time.perf_counter()
    res["holes"] = floor_part(prep, occ, l0c, {"fixed": fixed, "mixed": floor_mixed})
    res["holes"]["seconds"] = round(time.perf_counter() - t1, 1)
    print(f"[{spec.name}] floor done {res['holes']['seconds']} s", file=sys.stderr, flush=True)
    rng = np.random.default_rng(0)
    res["detail"] = {}
    for mode, fovs in (("fixed", fixed), ("mixed", mixed)):
        rows = []
        for lv, idx, gl in level_sets(prep, prep.g_mm):
            t1 = time.perf_counter()
            r = detail_level(prep, occ, idx, gl, lv, fovs, a.max_samples, rng)
            r["seconds"] = round(time.perf_counter() - t1, 1)
            rows.append(r)
            print(f"[{spec.name}] {mode} L{lv}: {r['views']} views {r['fov_mix']} R2 {r['share_R_ge2']} "
                  f"{r['seconds']} s", file=sys.stderr, flush=True)
        res["detail"][mode] = rows
    models = {m: Model(prep, res["detail"][m]) for m in ("fixed", "mixed")}
    res["budgets"] = budget_part(prep, models, res["holes"]["floors"], [int(x) for x in a.budgets.split(",")])
    res["seconds"] = round(time.perf_counter() - t0, 1)
    txt = json.dumps(res, indent=1)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
