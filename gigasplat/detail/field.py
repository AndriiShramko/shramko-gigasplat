"""Detail field (D23, spec §4.2): ``G(x) = min(base_gsd_mm, min_i G_i(x))`` in mm per pixel, with
``G_i(x) = clamp(gsd_min_i + 1000·α·dist_m(x, P_i), gsd_min_i, gsd_max_i)`` for a point, a polyline or an axis-aligned
box (distance 0 inside). Path tiers: the foot point of x on the polyline gives arc length s and side (left if
``(t × (x − foot))·Y > 0``, right if < 0, both sides match at 0); the first matching tier with ``from_m ≤ s < to_m``
replaces ``gsd_min``. Points are in world units; distances and arc lengths are converted to metres via ``units``.

Also the field-only estimate (S3): per tier ``t = floor(log2(G/G_min_scene))`` the sample area, GSD range and the
k-estimate ``Σ k·area/G²`` (metres) of splats.
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat import units

BLOCK = 1 << 18  # points per evaluation block (bounds the N × segments temporaries)


class DetailField:
    def __init__(self, base_gsd_mm: float, primitives, alpha: float, metres_per_unit: float = 1.0):
        self.base_gsd_mm = float(base_gsd_mm)
        self.primitives = list(primitives)
        self.alpha = float(alpha)
        self.f = float(metres_per_unit)

    @classmethod
    def from_scene(cls, scene) -> "DetailField":
        return cls(scene.detail.base_gsd_mm, scene.detail.primitives, scene.alpha, scene.metres_per_unit)

    @property
    def g_min_mm(self) -> float:
        lows = [self.base_gsd_mm]
        for p in self.primitives:
            lows += [p.gsd_min_mm] + [t.gsd_min_mm for t in getattr(p, "tiers", [])]
        return min(lows)

    def eval(self, points) -> np.ndarray:
        """points_world N×3 -> G in mm per pixel (N)."""
        x = np.asarray(points, np.float64).reshape(-1, 3)
        out = np.empty(len(x))
        for i in range(0, len(x), BLOCK):
            out[i:i + BLOCK] = self._eval_block(x[i:i + BLOCK])
        return out

    def _eval_block(self, x: np.ndarray) -> np.ndarray:
        gs = [self._prim(p, x) for p in self.primitives]
        comb = np.min(np.stack(gs), axis=0) if gs else np.full(len(x), np.inf)
        return np.minimum(self.base_gsd_mm, comb)

    def _clamp(self, gmin, gmax: float, dist_world) -> np.ndarray:
        dist_m = units.world_to_m(dist_world, self.f)
        g = gmin + units.MM_PER_M * self.alpha * dist_m
        return np.minimum(np.maximum(g, gmin), gmax)

    def _prim(self, p, x: np.ndarray) -> np.ndarray:
        if p.kind == "point":
            return self._clamp(p.gsd_min_mm, p.gsd_max_mm, np.linalg.norm(x - np.asarray(p.at_m), axis=1))
        if p.kind == "volume":
            lo, hi = np.asarray(p.box_min_m), np.asarray(p.box_max_m)
            gap = np.maximum(np.maximum(lo - x, 0.0), x - hi)
            return self._clamp(p.gsd_min_mm, p.gsd_max_mm, np.linalg.norm(gap, axis=1))
        dist, s_world, side = path_foot(np.asarray(p.points_m, np.float64), x)
        s_m = units.world_to_m(s_world, self.f)
        gmin = np.full(len(x), float(p.gsd_min_mm))
        done = np.zeros(len(x), bool)
        for t in p.tiers:
            side_ok = side >= 0 if t.side == "left" else side <= 0 if t.side == "right" else np.ones(len(x), bool)
            hit = ~done & side_ok & (s_m >= t.from_m) & (s_m < t.to_m)
            gmin[hit] = t.gsd_min_mm
            done |= hit
        return self._clamp(gmin, p.gsd_max_mm, dist)


def path_foot(poly: np.ndarray, x: np.ndarray):
    """Nearest foot point of each x on the polyline -> (distance, arc length s, side value (t × (x − foot))·Y),
    all in world units. Ties between segments go to the first segment."""
    a, d = poly[:-1], np.diff(poly, axis=0)  # S×3
    seg_len = np.linalg.norm(d, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_len)[:-1]])
    r = x[:, None, :] - a[None, :, :]  # N×S×3
    t = np.clip(np.einsum("nsk,sk->ns", r, d) / np.maximum(seg_len ** 2, 1e-300), 0.0, 1.0)
    foot = a[None] + t[..., None] * d[None]
    d2 = np.sum((x[:, None, :] - foot) ** 2, axis=2)
    j = np.argmin(d2, axis=1)
    rows = np.arange(len(x))
    rel = x - foot[rows, j]
    tan = d[j] / np.maximum(seg_len[j], 1e-300)[:, None]
    side = tan[:, 2] * rel[:, 0] - tan[:, 0] * rel[:, 2]  # y component of tan × rel
    return np.sqrt(d2[rows, j]), cum[j] + t[rows, j] * seg_len[j], side


def tiers(gsd_mm: np.ndarray, g_min_mm: float) -> np.ndarray:
    """Tier t(x) = floor(log2(G(x)/G_min_scene)) (spec §4.5); G ≥ G_min, so t ≥ 0."""
    return np.floor(np.log2(np.asarray(gsd_mm) / g_min_mm) + 1e-9).astype(np.int64)


def tier_rows(gsd_mm, area_m2, g_min_mm: float, k: float) -> list[dict]:
    """Per tier: samples, area m², GSD mm min/max, splats = Σ k·area/G² with G in metres per pixel."""
    gsd_mm, area_m2 = np.asarray(gsd_mm, np.float64), np.asarray(area_m2, np.float64)
    splats = k * area_m2 / units.mm_to_m(gsd_mm) ** 2
    t = tiers(gsd_mm, g_min_mm)
    rows = []
    for tier in np.unique(t):
        m = t == tier
        rows.append({"tier": int(tier), "samples": int(m.sum()), "area_m2": float(area_m2[m].sum()),
                     "gsd_mm_min": float(gsd_mm[m].min()), "gsd_mm_max": float(gsd_mm[m].max()),
                     "splats": float(splats[m].sum())})
    return rows


def field_only_estimate(scene, splats, k: float | None = None) -> dict:
    """Detail field over the L0 proxy samples, grouped by tier (``estimate --field-only``)."""
    from gigasplat.geometry.proxy import build_proxy, sample_spacing, voxel_size
    from gigasplat.jobs.prices import api_data

    k = api_data()["calibration"]["k_splats_per_px2"] if k is None else k
    field = DetailField.from_scene(scene)
    f = scene.metres_per_unit
    g_min_m = units.mm_to_m(field.g_min_mm)
    v_m = voxel_size(g_min_m)
    s_m = sample_spacing(g_min_m, scene.plan.overlap, scene.camera.width)
    proxy = build_proxy(splats, units.m_to_world(v_m, f), units.m_to_world(s_m, f))
    gsd = field.eval(proxy.pos)
    area_m2 = proxy.area * f * f
    rows = tier_rows(gsd, area_m2, field.g_min_mm, k)
    total = {"samples": int(len(gsd)), "area_m2": float(area_m2.sum()),
             "gsd_mm_min": float(gsd.min()) if len(gsd) else math.nan,
             "gsd_mm_max": float(gsd.max()) if len(gsd) else math.nan,
             "splats": float(sum(r["splats"] for r in rows))}
    return {"scene": scene.name, "preset": scene.preset, "display": scene.display, "alpha_rad_per_px": scene.alpha,
            "metres_per_unit": f, "g_min_scene_mm": field.g_min_mm, "voxel_m": v_m, "sample_spacing_m": s_m,
            "l0_splats": len(splats), "k_splats_per_px2": k, "tiers": rows, "total": total}


def format_field_only(est: dict) -> str:
    lines = [f"Field-only estimate: {est['scene']} (preset {est['preset']}, display {est['display']}, "
             f"alpha {est['alpha_rad_per_px']:.5f} rad/px, G_min {est['g_min_scene_mm']:g} mm)",
             f"L0 {est['l0_splats']:,} splats; voxel {est['voxel_m']:.3f} m, sample spacing {est['sample_spacing_m']:.3f} m; "
             f"k {est['k_splats_per_px2']:g} splats/px^2 (calibration, UNVERIFIED until E2)",
             f"{'tier':>4}  {'samples':>8}  {'area m2':>11}  {'GSD mm min-max':>16}  {'splats (k-estimate)':>20}"]
    for r in est["tiers"] + [dict(est["total"], tier="all")]:
        gsd = f"{r['gsd_mm_min']:.2f}-{r['gsd_mm_max']:.2f}"
        lines.append(f"{r['tier']!s:>4}  {r['samples']:>8,}  {r['area_m2']:>11,.1f}  {gsd:>16}  {r['splats']:>20,.0f}")
    return "\n".join(lines)
