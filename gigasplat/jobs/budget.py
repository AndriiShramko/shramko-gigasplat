"""Hard budget before every task POST (spec §6, D6, D19, D20)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

SPENDING_STATES = frozenset({"submitting", "submitted", "succeeded", "failed"})
MOCK_DEFAULT_BUDGET = 1_000_000_000  # mock credits (D20)


class BudgetRefused(Exception):
    def __init__(self, cap: str, est: float, spent: float, limit: float):
        self.cap, self.est, self.spent, self.limit = cap, est, spent, limit
        super().__init__(f"refused by {cap}: spent {spent:g} + estimate {est:g} > {limit:g} credits")


def default_budget(backend: str, budget: float | None) -> float | None:
    """mock: 10^9 unless given; atlas: must be given (no default, D19); local: no budget."""
    if budget is not None:
        if budget < 0:
            raise ValueError("budget must be >= 0")
        return float(budget)
    if backend == "mock":
        return float(MOCK_DEFAULT_BUDGET)
    if backend == "atlas":
        raise ValueError("--backend atlas needs --budget <credits>")
    return None


def spent_credits(last_lines: Iterable[dict], *, scene: str | None = None, keys: set | None = None) -> float:
    """Sum of ``credits_est`` over the last line per key in a spending state."""
    total = 0.0
    for line in last_lines:
        if line["state"] not in SPENDING_STATES:
            continue
        if scene is not None and line.get("scene") != scene:
            continue
        if keys is not None and line["idem_key"] not in keys:
            continue
        total += float(line["credits_est"])
    return total


@dataclass
class BudgetGuard:
    """``budget`` caps this run, ``max_credits`` (caps.max_credits) caps the scene across runs."""

    budget: float | None
    max_credits: float | None = None
    run_keys: set = field(default_factory=set)

    @classmethod
    def for_backend(cls, backend: str, budget: float | None, max_credits: float | None = None) -> "BudgetGuard":
        return cls(default_budget(backend, budget), max_credits)

    def check(self, last_by_key: dict, *, scene: str, idem_key: str, est: float) -> None:
        others = [line for key, line in last_by_key.items() if key != idem_key]
        if self.budget is not None:
            spent_run = spent_credits(others, keys=self.run_keys)
            if spent_run + est > self.budget:
                raise BudgetRefused("run budget", est, spent_run, self.budget)
        if self.max_credits is not None:
            spent_scene = spent_credits(others, scene=scene)
            if spent_scene + est > self.max_credits:
                raise BudgetRefused("caps.max_credits", est, spent_scene, self.max_credits)

    def reserve(self, idem_key: str) -> None:
        self.run_keys.add(idem_key)
