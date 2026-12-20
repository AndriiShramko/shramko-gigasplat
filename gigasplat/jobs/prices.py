"""Prices and API facts from ``gigasplat/data/worldlabs_api.json`` (D14, D20). Code never hard-codes them."""
from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
API_DATA = DATA_DIR / "worldlabs_api.json"
OPENAPI = DATA_DIR / "atlas-openapi.json"


@lru_cache(maxsize=None)
def api_data() -> dict:
    return json.loads(API_DATA.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def openapi() -> dict:
    return json.loads(OPENAPI.read_text(encoding="utf-8"))


def is_free(call: str) -> bool:
    """Health, assets.* and operations.* cost nothing (data ``free``; U13)."""
    return any(fnmatch.fnmatchcase(call, pattern) for pattern in api_data()["free"])


def price_key(task: str, *, return_depth: bool = False, refine: bool = True) -> str:
    if task == "posedImages2Splats":
        return "posedImages2Splats.refined" if refine else "posedImages2Splats.draft"
    if task == "atlasGenerate" and return_depth:
        return "atlasGenerate.returnDepth"
    return task


@dataclass(frozen=True)
class Quote:
    credits: float
    known: bool
    key: str
    note: str = ""

    def display(self) -> str:
        """Unknown prices print with ``≥`` (spec §4.5, §6)."""
        return f"{self.credits:g}" if self.known else f"≥ {self.credits:g}"


def price_table(backend: str) -> dict:
    data = api_data()
    if backend == "mock":
        return data["mock_prices"]
    if backend == "atlas":
        return data["prices"]
    raise ValueError(f"no price table for backend {backend!r}")


def quote(task: str, *, backend: str = "mock", targets: int = 0, slots: int = 0,
          return_depth: bool = False, refine: bool = True) -> Quote:
    """``credits_est`` of one request (spec §6 Budget).

    Known: posedImages2Splats refined/draft flat per run; atlasGenerate without depth
    ``first + each_next * (targets - 1)``. Unknown: ``unknown_price_rule.credits_per_slot * slots``.
    """
    if is_free(task):
        return Quote(0.0, True, task)
    table = price_table(backend)
    key = price_key(task, return_depth=return_depth, refine=refine)
    if key not in table:
        raise KeyError(f"no price entry for task {task!r} (key {key!r})")
    entry = table[key]
    if entry["known"]:
        if "credits_first" in entry:
            if targets < 1:
                raise ValueError(f"{task}: a priced request needs at least one target")
            credits = entry["credits_first"] + entry["credits_each_next"] * (targets - 1)
        else:
            credits = entry["credits"]
        return Quote(float(credits), True, key)
    if slots < 1:
        raise ValueError(f"{task}: unknown price needs the request's slot count")
    credits = api_data()["unknown_price_rule"]["credits_per_slot"] * slots
    return Quote(float(credits), False, key, entry.get("note", ""))
