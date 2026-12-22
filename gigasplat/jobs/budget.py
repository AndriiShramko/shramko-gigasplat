"""Hard budget before every task POST (spec §6, D6, D19, D20)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable

SPENDING_STATES = frozenset({"submitting", "submitted", "succeeded", "failed", "needs_check", "expired"})
MOCK_DEFAULT_BUDGET = 1_000_000_000  # mock credits (D20)


class BudgetRefused(Exception):
    def __init__(self, cap: str, est: float, spent: float, limit: float):
        self.cap, self.est, self.spent, self.limit = cap, est, spent, limit
        what = "budget (project and profile, all runs)" if cap == "budget" else cap
        super().__init__(f"refused by {what}: spent {spent:g} + estimate {est:g} > {limit:g} credits")


BUDGET_RULE = "--budget must be a finite number > 0"


def check_budget(budget) -> None:
    """Review m2: nan never compares greater, inf never caps, 0 or less caps nothing useful."""
    try:
        value = float(budget)
    except (TypeError, ValueError):
        raise ValueError(f"{BUDGET_RULE}, got {budget!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{BUDGET_RULE}, got {budget!r}")


def default_budget(backend: str, budget: float | None) -> float | None:
    """mock: 10^9 unless given; atlas: must be given (no default, D19); local: no budget."""
    if budget is not None:
        check_budget(budget)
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
        if line["state"] == "failed" and not line.get("op_id"):
            continue  # the first POST was rejected (4xx, no operation): nothing ran, nothing was charged
        if scene is not None and line.get("scene") != scene:
            continue
        if keys is not None and line["idem_key"] not in keys:
            continue
        total += float(line["credits_est"])
    return total


def spent_by(last_lines: Iterable[dict], backend: str | None, profile: str | None) -> float:
    """Credits the journal counts as spent by one backend and profile (None = any)."""
    return spent_credits(line for line in last_lines
                         if (backend is None or line.get("backend") == backend)
                         and (profile is None or line.get("profile") == profile))


@dataclass
class BudgetGuard:
    """``budget`` (``--budget``) caps the project's spend of this backend and profile across runs: spent (journal) +
    next estimate <= budget (review M2); ``max_credits`` (caps.max_credits) caps the scene across runs."""

    budget: float | None
    max_credits: float | None = None
    backend: str | None = None  # None: every line of the journal counts
    profile: str | None = None
    run_keys: set = field(default_factory=set)

    @classmethod
    def for_backend(cls, backend: str, budget: float | None, max_credits: float | None = None,
                    profile: str | None = None) -> "BudgetGuard":
        return cls(default_budget(backend, budget), max_credits, backend, profile)

    def _mine(self, lines) -> list[dict]:
        return [line for line in lines if (self.backend is None or line.get("backend") == self.backend)
                and (self.profile is None or line.get("profile") == self.profile)]

    def check(self, last_by_key: dict, *, scene: str, idem_key: str, est: float) -> None:
        others = self._mine(line for key, line in last_by_key.items() if key != idem_key)
        if self.budget is not None:
            spent = spent_credits(others)
            if spent + est > self.budget:
                raise BudgetRefused("budget", est, spent, self.budget)
        if self.max_credits is not None:
            spent_scene = spent_credits(others, scene=scene)
            if spent_scene + est > self.max_credits:
                raise BudgetRefused("caps.max_credits", est, spent_scene, self.max_credits)

    def reserve(self, idem_key: str) -> None:
        self.run_keys.add(idem_key)
