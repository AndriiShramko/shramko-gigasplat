"""L0 camera rig (spec §2 step 3).

From the input camera c0: yaw 0, 30 … 330° about world +Y through c0 × pitch −15, 0, +15° about the camera's right
axis (36 rotations, ids L0-00001 … L0-00036, yaw-major), plus dolly steps c0 + i·0.25·D·forward, i = 1…3 (L0-00037 …),
D = median input depth. A rotation is kept if ≥ 25 % of a 32 × 18 probe-ray grid hits the proxy within 1 voxel; a dolly
step if its centre is in free space and closer than the centre-pixel depth minus 1 voxel. Batches: kept rotations
split evenly into ceil(n/30) requests; dolly cameras dealt round-robin, every batch gets ≥ 1 (a repeat with a new id
if needed) so no batch has a single camera centre. Context = the posed input (L0-00000); batch ≥ 2 adds ≤ 10 frames of
batch 1, nearest by view direction.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np

from gigasplat.geometry.camera import Camera, camera_id
from gigasplat.geometry.proxy import build_proxy
from gigasplat.geometry.splats import Splats
from gigasplat.jobs.prices import api_data
from gigasplat.plan.visibility import Occupancy, first_hit

YAWS_DEG = tuple(float(y) for y in range(0, 360, 30))
PITCHES_DEG = (-15.0, 0.0, 15.0)
DOLLY_STEPS = (1, 2, 3)
DOLLY_FRACTION = 0.25
PROBE_GRID = (32, 18)
KEEP_HIT_FRACTION = 0.25
ROTATIONS_PER_BATCH = 30
CONTEXT_FROM_BATCH1 = 10
INPUT_ID = camera_id(0, 0)


def _rot_y(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rot_x(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def rotation_c2w(c2w0, yaw_deg: float, pitch_deg: float) -> np.ndarray:
    """c0 turned by ``yaw`` about world +Y through its centre, then pitched about its own right axis (+ = up)."""
    c2w = np.array(c2w0, np.float64)
    c2w[:3, :3] = _rot_y(yaw_deg) @ c2w[:3, :3] @ _rot_x(pitch_deg)
    return c2w


def forward(c2w) -> np.ndarray:
    return -np.asarray(c2w, np.float64)[:3, 2]


def probe_directions(c2w, hfov_deg: float, width: int, height: int, grid=PROBE_GRID):
    """Unit world directions of a ``nx × ny`` grid of pixel rays (row-major, top row first) and their z per unit t."""
    nx, ny = grid
    f = width / (2.0 * math.tan(math.radians(hfov_deg) / 2.0))
    uu, vv = np.meshgrid((np.arange(nx) + 0.5) * width / nx, (np.arange(ny) + 0.5) * height / ny)
    d = np.stack([(uu - width / 2.0) / f, -(vv - height / 2.0) / f, -np.ones_like(uu)], -1).reshape(-1, 3)
    norm = np.linalg.norm(d, axis=1)
    return (d @ np.asarray(c2w, np.float64)[:3, :3].T) / norm[:, None], 1.0 / norm


def ray_hits(occ: Occupancy, origin, dirs) -> np.ndarray:
    """Distance t to the first occupied point of each ray (march in steps of v/2 inside the occupancy box); NaN = miss."""
    dirs = np.asarray(dirs, np.float64).reshape(-1, 3)
    o = np.asarray(origin, np.float64).reshape(-1, 3)
    o = np.broadcast_to(o, dirs.shape)
    if occ.empty:
        return np.full(len(dirs), np.nan)
    lo, hi = occ.bounds
    safe = np.where(np.abs(dirs) < 1e-300, 1e-300, dirs)
    t1, t2 = (lo - o) / safe, (hi - o) / safe
    t0 = np.maximum(np.max(np.minimum(t1, t2), axis=1), 0.0)
    t_end = np.min(np.maximum(t1, t2), axis=1)
    step = occ.v / 2.0
    n = np.where(t_end >= t0, np.floor((t_end - t0) / step) + 1, 0).astype(np.int64)
    k = first_hit(occ, o + t0[:, None] * dirs, dirs, n, step)
    return np.where(k >= 0, t0 + k * step, np.nan)


def probe_depth(occ: Occupancy, cam: Camera):
    """Input depth from the proxy when no depth map exists: z of the first hit on the 32 × 18 probe grid (NaN = miss)
    and z of the ray through the image centre."""
    dirs, zs = probe_directions(cam.c2w, cam.hfov_deg, cam.width, cam.height)
    z = ray_hits(occ, cam.centre, dirs) * zs
    zc = float(ray_hits(occ, cam.centre, forward(cam.c2w)[None])[0])
    return z.reshape(PROBE_GRID[1], PROBE_GRID[0]), zc


def depth_points(cam: Camera, depth) -> np.ndarray:
    """Unproject a z-depth map (H×W, NaN = no data) of ``cam`` to world points (pixel centres)."""
    depth = np.asarray(depth, np.float64)
    jj, ii = np.mgrid[0:depth.shape[0], 0:depth.shape[1]]
    ok = np.isfinite(depth) & (depth > 0)
    pc = cam.pixel_rays(ii[ok] + 0.5, jj[ok] + 0.5) * depth[ok][:, None]
    return pc @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]


def proxy_from_depth(cam: Camera, depth, v: float, s: float):
    """L0 proxy of a ``generate`` scene: the input depth unprojected (isotropic splats of size v/2)."""
    pts = depth_points(cam, depth)
    n = len(pts)
    splats = Splats.from_linear(pts, np.full((n, 3), v / 2.0), np.tile([1.0, 0.0, 0.0, 0.0], (n, 1)), 0.9,
                                (0.5, 0.5, 0.5))
    return build_proxy(splats, v, s, cam_centres=[cam.centre])


@dataclass
class L0Candidate:
    id: str
    kind: str  # rotation | dolly
    yaw_deg: float
    pitch_deg: float
    step: float  # dolly length / (0.25·D); 0 for rotations
    c2w: np.ndarray
    kept: bool
    reason: str
    hit_fraction: float | None = None


@dataclass
class L0Batch:
    targets: list
    context: list


@dataclass
class L0Plan:
    input_camera: Camera
    candidates: list
    cameras: dict  # target id -> Camera (kept candidates and repeats)
    batches: list
    depth_median: float
    depth_centre: float
    repeats: dict = field(default_factory=dict)  # repeat id -> source id
    dropped: list = field(default_factory=list)  # dolly ids that fit no batch

    def canonical(self) -> str:
        """Deterministic JSON of the plan (part of ``l0_hash``, spec §2)."""
        r = lambda a: [round(float(x), 9) for x in np.asarray(a).reshape(-1)]  # noqa: E731
        return json.dumps({
            "input": r(self.input_camera.c2w),
            "cameras": {k: r(c.c2w) for k, c in sorted(self.cameras.items())},
            "batches": [{"targets": b.targets, "context": b.context} for b in self.batches],
        }, sort_keys=True, separators=(",", ":"))


def make_batches(rot_ids, dolly_ids, max_targets: int, new_id):
    """-> (target lists, repeats {new id: source id}, dropped dolly ids). Rotations split evenly into
    ceil(n/30) consecutive groups; dolly ids dealt round-robin; a batch left without one gets a repeat."""
    rot_ids, dolly_ids = list(rot_ids), list(dolly_ids)
    nb = max(1, math.ceil(len(rot_ids) / ROTATIONS_PER_BATCH))
    base, extra = divmod(len(rot_ids), nb)
    groups, i = [], 0
    for b in range(nb):
        size = base + (1 if b < extra else 0)
        groups.append(rot_ids[i:i + size])
        i += size
    repeats, dropped = {}, []
    for b, g in enumerate(groups):
        mine = dolly_ids[b::nb]
        if not mine and dolly_ids:
            rid = new_id()
            repeats[rid] = dolly_ids[b % len(dolly_ids)]
            mine = [rid]
        room = max_targets - len(g)
        g.extend(mine[:room])
        dropped += mine[room:]
    return groups, repeats, dropped


def choose_context(groups, fwd: dict, k: int = CONTEXT_FROM_BATCH1) -> list:
    """Context per batch: the input; batch ≥ 2 adds the ≤ k frames of batch 1 whose view direction is nearest to one
    of its targets (largest dot product; ties → lower id)."""
    out = [[INPUT_ID]]
    first = groups[0] if groups else []
    for g in groups[1:]:
        c = np.stack([fwd[t] for t in first])
        f = np.stack([fwd[t] for t in g])
        score = np.round((c @ f.T).max(axis=1), 12)
        order = sorted(range(len(first)), key=lambda i: (-score[i], first[i]))
        out.append([INPUT_ID] + [first[i] for i in order[:k]])
    return out


def plan_l0(input_cam: Camera, occ: Occupancy, occ_near: Occupancy, input_depth=None,
            max_targets: int | None = None) -> L0Plan:
    """L0 rig for ``input_cam`` against the L0 proxy (``occ`` plain, ``occ_near`` dilated by one voxel).
    ``input_depth`` (H×W z-depth, NaN = none) comes from images2PosedRGBD; without it the proxy is probed."""
    limits = api_data()["limits"]
    max_targets = int(limits["generate_depth_max_targets"] if max_targets is None else max_targets)
    k_ctx = min(CONTEXT_FROM_BATCH1, int(limits["generate_depth_max_context"]) - 1)
    c0 = input_cam.c2w
    if input_depth is not None:
        depth = np.asarray(input_depth, np.float64)
        d_med = float(np.nanmedian(depth)) if np.isfinite(depth).any() else math.nan
        h, w = depth.shape
        d_ctr = float(depth[h // 2, w // 2])
    else:
        z, d_ctr = probe_depth(occ, input_cam)
        d_med = float(np.nanmedian(z)) if np.isfinite(z).any() else math.nan

    cands, n = [], 1
    rot_c2w = [rotation_c2w(c0, y, p) for y in YAWS_DEG for p in PITCHES_DEG]
    dirs = [probe_directions(c, input_cam.hfov_deg, input_cam.width, input_cam.height)[0] for c in rot_c2w]
    hits = np.isfinite(ray_hits(occ_near, input_cam.centre, np.concatenate(dirs))).reshape(len(rot_c2w), -1)
    frac = hits.mean(axis=1)
    for j, (y, p) in enumerate((y, p) for y in YAWS_DEG for p in PITCHES_DEG):
        kept = bool(frac[j] >= KEEP_HIT_FRACTION)
        reason = "kept" if kept else f"probe {frac[j]:.0%} < {KEEP_HIT_FRACTION:.0%}"
        cands.append(L0Candidate(camera_id(0, n), "rotation", y, p, 0.0, rot_c2w[j], kept, reason, float(frac[j])))
        n += 1

    fwd0 = forward(c0)
    limit = d_ctr - occ.v if math.isfinite(d_ctr) else math.inf

    def dolly(step: float, length: float) -> L0Candidate:
        nonlocal n
        c2w = np.array(c0)
        c2w[:3, 3] = input_cam.centre + length * fwd0
        free = not bool(occ.at(c2w[:3, 3])[0])
        kept = free and length < limit
        reason = "kept" if kept else ("occupied" if not free else "beyond centre depth − v")
        cand = L0Candidate(camera_id(0, n), "dolly", 0.0, 0.0, step, c2w, kept, reason)
        n += 1
        return cand

    if math.isfinite(d_med) and d_med > 0:
        cands += [dolly(float(i), i * DOLLY_FRACTION * d_med) for i in DOLLY_STEPS]
    if not any(c.kept for c in cands if c.kind == "dolly") and math.isfinite(limit) and limit > 0:
        half = 0.5 * limit  # fallback: half the free distance along the centre ray
        cands.append(dolly(half / (DOLLY_FRACTION * d_med) if d_med > 0 else 0.0, half))

    kept = {c.id: c for c in cands if c.kept}
    rot_ids = [c.id for c in cands if c.kept and c.kind == "rotation"]
    dolly_ids = [c.id for c in cands if c.kept and c.kind == "dolly"]
    if not dolly_ids:
        raise ValueError("L0: no dolly camera in free space; every batch needs ≥ 2 camera centres")

    def new_id() -> str:
        nonlocal n
        n += 1
        return camera_id(0, n - 1)

    groups, repeats, dropped = make_batches(rot_ids, dolly_ids, max_targets, new_id)
    mk = lambda i, c2w: Camera.from_hfov(i, 0, c2w, input_cam.hfov_deg, input_cam.width, input_cam.height)  # noqa: E731
    cameras = {i: mk(i, c.c2w) for i, c in kept.items() if i not in dropped}
    cameras.update({r: mk(r, kept[s].c2w) for r, s in repeats.items()})
    for g in groups:
        centres = np.unique(np.round([cameras[t].centre for t in g], 9), axis=0)
        if len(g) > max_targets or len(centres) < 2:
            raise ValueError(f"L0 batch {g[:2]}…: {len(g)} targets, {len(centres)} centre(s)")
    ctx = choose_context(groups, {i: forward(c.c2w) for i, c in cameras.items()}, k_ctx)
    batches = [L0Batch(g, c) for g, c in zip(groups, ctx)]
    return L0Plan(input_cam, cands, cameras, batches, d_med, d_ctr, repeats, dropped)
