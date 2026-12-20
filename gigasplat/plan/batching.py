"""Requests per strategy (spec §2 Strategies, §5 ``Request``).

Cameras of a level are sorted by the Morton code of their centre (21 bits per axis over the scene AABB) and cut
consecutively into ceil(n / max_targets) near-equal batches; requests run in that order. Context at plan time = the
frames accepted before the batch (L0 frames, earlier levels, earlier batches of this level), nearest the batch
centroid; if fewer, renders of level l−1 at the nearest batch cameras (``render:<camera id>``, U10).

| strategy | task | targets | context |
| anchored-batches | atlasGenerate + depth | ≤ 32 | posed input + ≤ 10 accepted (≤ 11) |
| long-rollout | atlasGenerate + depth | targets + context ≤ 128 | posed input + ≤ 8 accepted |
| chisel-depth | atlasChisel + depth | 4·targets + context ≤ 128 → 30 | ≤ 8 accepted |

``body`` and ``idem_key`` stay None here: bodies need uploaded assets and are built by the strategies (S5b).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from gigasplat.jobs.prices import api_data, quote
from gigasplat.plan.slots import chisel_max_slots, slots

STRATEGIES = ("anchored-batches", "long-rollout", "chisel-depth")
INPUT_FRAME = "L0-00000"
LONG_ACCEPTED = 8
CHISEL_CONTEXT = 8
MORTON_BITS = 21


@dataclass
class Request:
    id: str
    task: str
    level: int
    body: dict | None = None
    targets: list = field(default_factory=list)  # [{camera_id, depth_ref?, image_ref?, mask_ref?}]
    context: list = field(default_factory=list)  # frame ids; render:<id> for renders of level l−1
    slots: int = 0
    credits_est: float = 0.0
    price_known: bool = True
    idem_key: str | None = None
    slots_unverified: bool = False
    return_depth: bool = False
    chunk_id: str | None = None
    refine: bool | None = None  # posedImages2Splats: refined (True) or draft (False); set by ``price_request``

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "task", "level", "targets", "context", "slots", "credits_est",
                                              "price_known", "slots_unverified", "return_depth", "chunk_id")}


@dataclass(frozen=True)
class StrategyLimits:
    task: str
    max_targets: int
    accepted: int  # accepted frames in the context
    with_input: bool  # posed input in the context


def strategy_limits(strategy: str) -> StrategyLimits:
    lim = api_data()["limits"]
    if strategy == "anchored-batches":
        max_targets = int(lim["generate_depth_max_targets"])
        return StrategyLimits("atlasGenerate", max_targets, int(lim["generate_depth_max_context"]) - 1, True)
    if strategy == "long-rollout":
        return StrategyLimits("atlasGenerate", int(lim["long_rollout_max_views"]) - 1 - LONG_ACCEPTED, LONG_ACCEPTED,
                              True)
    if strategy == "chisel-depth":
        per = int(api_data()["slots"]["atlasChisel"]["target_with_depth_or_image"])
        return StrategyLimits("atlasChisel", (chisel_max_slots() - CHISEL_CONTEXT) // per, CHISEL_CONTEXT, False)
    raise ValueError(f"unknown strategy {strategy!r}; one of {STRATEGIES}")


def check_strategy(strategy: str, width: int, height: int) -> None:
    """Local preflight of the camera size (spec §2): raises ValueError when the strategy cannot take it."""
    lim = api_data()["limits"]
    if strategy == "anchored-batches" and [width, height] == list(lim["generate_depth_forbidden_resolution"]):
        raise ValueError(f"anchored-batches: {width}×{height} is rejected with returnDepth")
    if strategy == "chisel-depth" and [width, height] != list(lim["chisel_resolution"]):
        raise ValueError(f"chisel-depth: only {lim['chisel_resolution'][0]}×{lim['chisel_resolution'][1]}")
    if strategy == "long-rollout":
        iw, ih = lim["default_resolution"]  # the posed input comes back at targetResolution 1280×720
        if abs(width / height - iw / ih) > 1e-9:
            raise ValueError(f"long-rollout: context aspect {iw}×{ih} ≠ target aspect {width}×{height}")
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}")


def morton_codes(points, lo, hi, bits: int = MORTON_BITS) -> np.ndarray:
    """Morton code (x bit lowest) of points quantised to ``bits`` per axis over the box [lo, hi]."""
    p = np.asarray(points, np.float64).reshape(-1, 3)
    lo, hi = np.asarray(lo, np.float64), np.asarray(hi, np.float64)
    span = np.where(hi > lo, hi - lo, 1.0)
    top = (1 << bits) - 1
    q = np.clip(np.floor((p - lo) / span * top), 0, top).astype(np.uint64)
    code = np.zeros(len(p), np.uint64)
    for b in range(bits):
        for ax in range(3):
            code |= ((q[:, ax] >> np.uint64(b)) & np.uint64(1)) << np.uint64(3 * b + ax)
    return code


def morton_order(points, lo, hi) -> np.ndarray:
    return np.argsort(morton_codes(points, lo, hi), kind="stable")


def split_even(n: int, max_size: int) -> list[range]:
    """Consecutive near-equal groups of size ≤ max_size (larger groups first)."""
    if n <= 0:
        return []
    k = math.ceil(n / max_size)
    base, extra = divmod(n, k)
    out, start = [], 0
    for i in range(k):
        size = base + (1 if i < extra else 0)
        out.append(range(start, start + size))
        start += size
    return out


def _nearest(pool_ids, pool_centres, point, k: int) -> list:
    if k <= 0 or not pool_ids:
        return []
    d = np.linalg.norm(np.asarray(pool_centres) - point, axis=1)
    order = np.lexsort((np.asarray(pool_ids), d))
    return [pool_ids[i] for i in order[:k]]


def price_request(req: Request, backend: str = "atlas", refine: bool = True) -> Request:
    """Fill ``slots`` and ``credits_est`` (spec §6): known prices from the data, unknown = 40 × slots."""
    if req.task in ("atlasChisel", "atlasGenerate"):
        sc = slots(req.task, targets=len(req.targets), context=len(req.context))
    else:
        sc = slots(req.task, frames=max(len(req.targets), 1))
    q = quote(req.task, backend=backend, targets=len(req.targets), slots=sc.n, return_depth=req.return_depth,
              refine=refine)
    req.slots, req.slots_unverified = sc.n, sc.unverified
    req.credits_est, req.price_known = q.credits, q.known
    req.refine = refine if req.task == "posedImages2Splats" else None
    return req


def make_requests(strategy: str, level: int, cameras, accepted_ids=(), accepted_centres=None, lo=None, hi=None,
                  backend: str = "atlas") -> list[Request]:
    """Generation requests of one level. ``cameras``: the level's Camera list; ``accepted_*``: frames accepted before
    this level (ids and centres, the posed input included); ``lo``/``hi``: scene AABB for the Morton codes."""
    lim = strategy_limits(strategy)
    if not cameras:
        return []
    centres = np.stack([c.centre for c in cameras])
    lo = centres.min(0) if lo is None else np.minimum(lo, centres.min(0))
    hi = centres.max(0) if hi is None else np.maximum(hi, centres.max(0))
    order = morton_order(centres, lo, hi)
    pool_ids = [i for i in accepted_ids if i != INPUT_FRAME]
    pool_c = [] if accepted_centres is None else [c for i, c in zip(accepted_ids, accepted_centres)
                                                  if i != INPUT_FRAME]
    has_input = INPUT_FRAME in accepted_ids
    out = []
    for b, grp in enumerate(split_even(len(order), lim.max_targets)):
        rows = order[list(grp)]
        batch = [cameras[r] for r in rows]
        centroid = centres[rows].mean(0)
        ctx = [INPUT_FRAME] if lim.with_input and has_input else []
        near = _nearest(pool_ids, pool_c, centroid, lim.accepted)
        if len(near) < lim.accepted:
            d = np.linalg.norm(centres[rows] - centroid, axis=1)
            fill = [batch[i].id for i in np.lexsort(([c.id for c in batch], d))][:lim.accepted - len(near)]
            near += [f"render:{i}" for i in fill]
        ctx += near
        if lim.task == "atlasChisel":
            targets = [{"camera_id": c.id, "depth_ref": f"render:{c.id}", "mask_ref": f"render:{c.id}"} for c in batch]
        else:
            targets = [{"camera_id": c.id} for c in batch]
        req = Request(f"L{level}-G{b:04d}", lim.task, level, targets=targets, context=ctx, return_depth=True)
        out.append(price_request(req, backend))
        pool_ids += [c.id for c in batch]
        pool_c += [c.centre for c in batch]
    return out
