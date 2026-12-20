"""Caps (spec §4.5): tier ``t(x) = floor(log2(G(x)/G_min_scene))``. While the estimate exceeds ``caps.max_splats`` or
``caps.max_credits``, multiply G by 2 for the samples of the highest (coarsest) tier that still has level work and
replan; at most 20 rounds, then refuse. Every round (tier, samples, binding cap) is returned for ``estimate`` and
``report.md``. G here is the detail field in mm per sample; tiers keep the scene's unrelaxed G_min.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from gigasplat.detail.field import tiers

MAX_ROUNDS = 20


class CapsRefused(Exception):
    def __init__(self, reason: str, rounds: list):
        super().__init__(reason)
        self.reason, self.rounds = reason, rounds


@dataclass
class Relaxed:
    result: object  # whatever ``evaluate`` returned for the accepted G
    g_mm: np.ndarray
    splats: float
    credits: float
    rounds: list = field(default_factory=list)  # {round, tier, samples, binding, splats, credits}

    @property
    def binding(self) -> str:
        return self.rounds[-1]["binding"] if self.rounds else "none"


def over_caps(splats: float, credits: float, max_splats, max_credits) -> list[str]:
    return [name for name, cap, val in (("max_splats", max_splats, splats), ("max_credits", max_credits, credits))
            if cap is not None and val > cap]


def relax_caps(g_mm, g_min_mm: float, has_work: Callable, evaluate: Callable, max_splats=None, max_credits=None,
               max_rounds: int = MAX_ROUNDS) -> Relaxed:
    """``evaluate(g_mm) -> (result, splats, credits)``; ``has_work(g_mm) -> bool`` per sample (in level 1)."""
    g = np.asarray(g_mm, np.float64).copy()
    rounds = []
    result, splats, credits = evaluate(g)
    while True:
        over = over_caps(splats, credits, max_splats, max_credits)
        if not over:
            return Relaxed(result, g, float(splats), float(credits), rounds)
        if len(rounds) >= max_rounds:
            raise CapsRefused(f"still over {'+'.join(over)} after {max_rounds} rounds", rounds)
        work = np.asarray(has_work(g), bool)
        if not work.any():
            raise CapsRefused(f"over {'+'.join(over)} with no level work left to relax", rounds)
        t = tiers(g, g_min_mm)
        tier = int(t[work].max())
        sel = work & (t == tier)
        g[sel] *= 2.0
        rounds.append({"round": len(rounds) + 1, "tier": tier, "samples": int(sel.sum()), "binding": "+".join(over),
                       "splats": float(splats), "credits": float(credits)})
        result, splats, credits = evaluate(g)
