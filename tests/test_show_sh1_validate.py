"""Lane Show SH1: the panel's validator reads S17+ viewer plans, where a node's depth is its band (``generations``).

A station may stay in its parent's band or skip bands outward (S19 mexica: N1 0 under N0 0, N96 8 under N89 6); it
never goes inward. Older trees keep the strict rule depth == parent depth + 1."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

PROTO = Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(PROTO))
import growth_tree_show as gts  # noqa: E402

S19_MEX = Path("C:/dev/gigasplat-wt/growth-planner/work/s19/mexica_cache/tree.json")
pytestmark = pytest.mark.skipif(not S19_MEX.is_file(), reason="S19 mexica plan of growth-planner not on this machine")


def _tree() -> dict:
    return json.loads(S19_MEX.read_text(encoding="utf-8"))


def _depth_errs(tree: dict) -> list[str]:
    return [e for e in gts.validate(tree, allow_missing_images=True) if "depth" in e]


def test_band_plan_with_same_and_skipped_bands_is_valid():
    tree = _tree()
    nodes = {n["id"]: n for n in tree["nodes"]}
    kids = [n for n in tree["nodes"] if n.get("parent") is not None]
    assert any(n["depth"] == nodes[n["parent"]]["depth"] for n in kids)  # same band (N1 under N0)
    assert any(n["depth"] > nodes[n["parent"]]["depth"] + 1 for n in kids)  # skipped band (N96 under N89)
    assert _depth_errs(tree) == []


def test_band_plan_refuses_a_station_inward_of_its_parent():
    tree = _tree()
    nodes = {n["id"]: n for n in tree["nodes"]}
    kid = next(n for n in tree["nodes"] if n.get("parent") is not None and nodes[n["parent"]]["depth"] >= 1)
    kid["depth"] = nodes[kid["parent"]]["depth"] - 1
    if "level" in kid:  # the validator also wants level == depth
        kid["level"] = kid["depth"]
    errs = _depth_errs(tree)
    assert errs == [f"node {kid['id']}: depth {kid['depth']} < parent depth"]


def test_older_tree_keeps_parent_plus_one():
    tree = copy.deepcopy(_tree())
    tree.pop("generations")
    errs = _depth_errs(tree)
    assert errs and all(e.endswith("!= parent depth + 1") for e in errs)
