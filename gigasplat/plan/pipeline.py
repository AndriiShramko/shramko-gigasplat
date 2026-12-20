"""Scene planner (spec §2, §4.3–4.5): L0 rig → L0 visibility → levels → cover → requests → chunks.

``prepare`` does the per-scene work once (proxy, occupancies, L0 rig, G_ach_L0); ``plan_levels`` plans every level for
a given detail field G (mm per sample), so the caps loop (``relax``) replans only the levels.
L0 sources: ``synthetic`` plans the L0 rig from the synthetic input camera against the canal; ``ply`` and restyle
(``inputs.scan``) have no L0 rig: one level covers every sample at G (spec §2 Restyle). ``generate`` without an L0 has
no proxy yet: the estimate prints the L0 block only ("levels need L0").
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from gigasplat import units
from gigasplat.detail.field import DetailField
from gigasplat.detail.viewer import viewer_field
from gigasplat.geometry.proxy import build_proxy, sample_spacing, voxel_size
from gigasplat.jobs.prices import api_data
from gigasplat.plan import batching
from gigasplat.plan.batching import INPUT_FRAME, Request, make_requests, price_request
from gigasplat.plan.chunks import assign_quality, make_chunks, margin_world, recon_frame_limit
from gigasplat.plan.cover import LevelPlan, plan_cover
from gigasplat.plan.l0 import L0Plan, plan_l0
from gigasplat.plan.orient import orient_normals
from gigasplat.plan.levels import PlanParams, in_level, l0_achieved_gsd, level_target, n_levels
from gigasplat.plan.visibility import Occupancy, visibility_occupancy, visible_pairs


@dataclass
class Prepared:
    scene: object
    params: PlanParams
    field: DetailField
    k: float
    v_m: float
    s_m: float
    proxy: object = None
    occ_near: Occupancy = None
    l0: L0Plan | None = None
    l0_cameras: list = field(default_factory=list)  # input + kept L0 targets (no repeats)
    g_ach_l0_m: np.ndarray | None = None  # per sample; None without an L0 rig
    l0_extent_m: float | None = None  # largest side of the L0 splats' AABB (l0_voxel_m)
    l0_v_m: float | None = None  # voxel the L0 rig is planned on
    g_mm: np.ndarray | None = None  # unrelaxed field per sample
    orient: dict = field(default_factory=dict)  # normal sign counts per rule (plan/orient.py)
    hidden: np.ndarray | None = None  # samples no viewer-zone probe sees (detail/viewer.py)
    viewer: dict = field(default_factory=dict)  # viewer-zone counts
    timings: dict = field(default_factory=dict)

    @property
    def has_l0(self) -> bool:
        return self.proxy is not None

    @property
    def area_m2(self) -> np.ndarray:
        f = self.params.factor
        return self.proxy.area * f * f


@dataclass
class LevelResult:
    level: int
    cover: LevelPlan
    requests: dict  # strategy -> generation requests (Morton order); the cover and chunks do not depend on it
    chunks: list
    recon: list  # one posedImages2Splats request per chunk
    expected: np.ndarray  # k·area/G_l² per level sample
    area_m2: float
    seconds: float


L0_VOXEL_PER_EXTENT = 1.0 / 128.0  # lead (S7b, D21): the L0 rig's voxel follows the scene extent, not the finest GSD
L0_SAMPLE_M = 0.5  # sample spacing of the L0 proxy (only its occupancy is used)


def l0_voxel_m(splats, factor: float) -> tuple[float, float]:
    """(extent_m, v_L0_m) of the L0 splats: extent = largest side of the AABB of the centres with opacity >= 0.1, in
    metres (scale hint applied, rounded to 1 um); v_L0 = clamp(extent / 128, 0.02, 0.25) m. The L0 rig is planned on
    v_L0, so every scene of one input (any finest GSD, any level count) gets the same rig and shares one L0 (D21)."""
    from gigasplat.geometry.proxy import MIN_OPACITY
    from gigasplat.geometry.splats import logit

    pos = np.asarray(splats.pos, np.float64)[np.asarray(splats.logit_opacity, np.float64) >= float(logit(MIN_OPACITY))]
    extent = round(float(np.max(pos.max(axis=0) - pos.min(axis=0))) * factor, 6) if len(pos) else 0.0
    return extent, float(np.clip(extent * L0_VOXEL_PER_EXTENT, 0.02, 0.25))


def prepare(scene, splats=None) -> Prepared:
    from gigasplat.scene import load_l0_splats

    t0 = time.perf_counter()
    params = PlanParams.from_scene(scene)
    fld = DetailField.from_scene(scene)
    k = float(api_data()["calibration"]["k_splats_per_px2"])
    g_min_m = units.mm_to_m(fld.g_min_mm)
    v_m, s_m = voxel_size(g_min_m), sample_spacing(g_min_m, params.overlap, params.width)
    prep = Prepared(scene, params, fld, k, v_m, s_m)
    splats = load_l0_splats(scene) if splats is None else splats
    if splats is None:
        return prep
    f = params.factor
    v, s = units.m_to_world(v_m, f), units.m_to_world(s_m, f)
    proxy = build_proxy(splats, v, s)
    occ, near = Occupancy.from_proxy(proxy), Occupancy.from_proxy(proxy, dilate=1)
    prep.occ_near = near
    if scene.l0.source in ("synthetic", "generate") and scene.mode != "restyle":
        from gigasplat.examples.synthetic_canal import input_camera
        cam = input_camera()
        prep.l0_extent_m, prep.l0_v_m = l0_voxel_m(splats, f)
        v0, occ0, near0 = units.m_to_world(prep.l0_v_m, f), occ, near
        if v0 != v:
            p0 = build_proxy(splats, v0, units.m_to_world(L0_SAMPLE_M, f))
            occ0, near0 = Occupancy.from_proxy(p0), Occupancy.from_proxy(p0, dilate=1)
        prep.l0 = plan_l0(cam, occ0, near0)
        prep.l0_cameras = [cam] + [c for i, c in sorted(prep.l0.cameras.items()) if i not in prep.l0.repeats]
        centres = np.stack([c.centre for c in prep.l0_cameras])
        proxy = build_proxy(splats, v, s, cam_centres=centres)
    prep.timings["proxy_l0_s"] = time.perf_counter() - t0
    t1 = time.perf_counter()
    c2w_l0 = np.stack([c.c2w for c in prep.l0_cameras]) if prep.l0_cameras else None
    prep.orient = orient_normals(proxy, occ, c2w_l0, params.hfov_deg, params.width, params.height)
    prep.timings["orient_s"] = time.perf_counter() - t1
    prep.proxy = proxy
    t1 = time.perf_counter()
    prep.g_mm, prep.hidden, prep.viewer = viewer_field(fld, proxy.pos, proxy.normal, visibility_occupancy(proxy),
                                                       scene.viewer.eye_height_m)
    prep.timings["viewer_s"] = time.perf_counter() - t1
    if prep.l0 is not None:
        t1 = time.perf_counter()
        c2w = np.stack([c.c2w for c in prep.l0_cameras])
        ci, si = visible_pairs(c2w, params.hfov_deg, params.width, params.height, visibility_occupancy(proxy),
                               proxy.pos, proxy.normal)
        prep.g_ach_l0_m = l0_achieved_gsd(ci, si, c2w[:, :3, 3], proxy.pos, params)
        prep.timings["l0_visibility_s"] = time.perf_counter() - t1
    return prep


def has_level_work(prep: Prepared, g_mm) -> np.ndarray:
    """Samples in level 1 (``G_ach_L0 > 1.001·G``); every sample when there is no L0 rig."""
    if prep.g_ach_l0_m is None:
        return np.ones(len(g_mm), bool)
    return in_level(units.mm_to_m(np.asarray(g_mm)), prep.g_ach_l0_m, 1)


def level_count(prep: Prepared, g_mm) -> int:
    if prep.g_ach_l0_m is None:
        return 1 if len(g_mm) else 0
    return n_levels(units.mm_to_m(np.asarray(g_mm)), prep.g_ach_l0_m, prep.params.max_levels)


def plan_levels(prep: Prepared, g_mm, strategies=("anchored-batches",), backend: str = "atlas") -> list[LevelResult]:
    params, proxy, scene = prep.params, prep.proxy, prep.scene
    if isinstance(strategies, str):
        strategies = (strategies,)
    for st in strategies:
        batching.check_strategy(st, params.width, params.height)
    g_m = units.mm_to_m(np.asarray(g_mm, np.float64))
    quality = scene.recon.quality
    n_lv = level_count(prep, g_mm)
    margin = margin_world(proxy.v, params.factor)
    lo, hi = proxy.pos.min(0), proxy.pos.max(0)
    acc_ids = [c.id for c in prep.l0_cameras]
    acc_c = [c.centre for c in prep.l0_cameras]
    if not acc_ids:  # restyle / ply: no posed input
        acc_ids, acc_c = [], []
    out = []
    for level in range(1, n_lv + 1):
        t = time.perf_counter()
        if prep.g_ach_l0_m is None:
            idx = np.arange(len(proxy))
            g_l = g_m.copy()
        else:
            idx = np.nonzero(in_level(g_m, prep.g_ach_l0_m, level))[0]
            g_l = level_target(g_m[idx], prep.g_ach_l0_m[idx], level)
        lp = plan_cover(params, proxy, prep.occ_near, idx, g_l, level, scene.detail.primitives)
        reqs = {st: make_requests(st, level, lp.cameras, acc_ids, acc_c, lo, hi, backend) for st in strategies}
        area = prep.area_m2[idx]
        expected = prep.k * area / g_l ** 2
        cam_ids = [c.id for c in lp.cameras]
        centres = np.stack([c.centre for c in lp.cameras]) if lp.cameras else np.zeros((0, 3))
        chunks = make_chunks(level, proxy.pos[idx], expected, lp.seen_cam, lp.seen_sample, cam_ids, centres, margin,
                             recon_frame_limit(quality))
        if prep.g_ach_l0_m is not None and level < n_lv:
            nxt = in_level(g_m, prep.g_ach_l0_m, level + 1)
            finer = [bool(nxt[idx[ch.samples]].any()) for ch in chunks]
        else:
            finer = [False] * len(chunks)
        assign_quality(chunks, quality, finer)
        recon = [price_request(Request(f"L{level}-R{n:04d}", "posedImages2Splats", level,
                                       targets=[{"camera_id": i} for i in ch.frame_ids], chunk_id=ch.id),
                               backend, refine=ch.quality == "refined") for n, ch in enumerate(chunks)]
        out.append(LevelResult(level, lp, reqs, chunks, recon, expected, float(area.sum()), time.perf_counter() - t))
        acc_ids = acc_ids + cam_ids
        acc_c = acc_c + list(centres)
    return out


def l0_requests(prep: Prepared, backend: str = "atlas") -> list[Request]:
    """L0 block (spec §2): images2PosedRGBD, atlasComposePrompt, the L0 atlasGenerate batches, one draft/refined recon.
    Without an L0 rig (generate before the API) the rig is the upper bound: all 36 rotations + 3 dolly kept."""
    scene = prep.scene
    if scene.mode == "restyle" or scene.l0.source == "ply":
        return []
    out = [price_request(Request("L0-I0000", "images2PosedRGBD", 0, targets=[{"camera_id": INPUT_FRAME}]), backend),
           price_request(Request("L0-P0000", "atlasComposePrompt", 0, targets=[{"camera_id": INPUT_FRAME}]), backend)]
    if prep.l0 is not None:
        batches = [(b.targets, b.context) for b in prep.l0.batches]
        frames = [INPUT_FRAME] + sorted(prep.l0.cameras)
    else:
        from gigasplat.plan.l0 import PITCHES_DEG, YAWS_DEG, DOLLY_STEPS, ROTATIONS_PER_BATCH
        from gigasplat.plan.batching import split_even
        n_rot, n_dolly = len(YAWS_DEG) * len(PITCHES_DEG), len(DOLLY_STEPS)
        groups = split_even(n_rot, ROTATIONS_PER_BATCH)
        batches = [([f"L0-{i + 1:05d}" for i in g]
                    + [f"L0-{n_rot + 1 + j:05d}" for j in range(n_dolly) if j % len(groups) == b % n_dolly],
                    [INPUT_FRAME] + ([] if b == 0 else [f"L0-{i + 1:05d}" for i in groups[0]][:10]))
                   for b, g in enumerate(groups)]
        frames = [INPUT_FRAME] + [f"L0-{i:05d}" for i in range(1, n_rot + n_dolly + 1)]
    for b, (targets, context) in enumerate(batches):
        out.append(price_request(Request(f"L0-G{b:04d}", "atlasGenerate", 0, targets=[{"camera_id": i} for i in targets],
                                         context=list(context), return_depth=True), backend))
    out.append(price_request(Request("L0-R0000", "posedImages2Splats", 0, targets=[{"camera_id": i} for i in frames],
                                     chunk_id="L0-C0000"), backend, refine=scene.l0.quality == "refined"))
    return out
