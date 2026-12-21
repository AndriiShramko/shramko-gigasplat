"""Growth tree in Blender (scripts/proto/growth_tree_show.py, growth_tree_blend.py): the synthetic tree follows contract
v1, the validator rejects broken files, and the order slider shows exactly ``step`` views in a headless Blender."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

PROTO = Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(PROTO))
import growth_tree_show as gts  # noqa: E402


@pytest.fixture(scope="module")
def synth_tree(tmp_path_factory):
    path = gts.synth(tmp_path_factory.mktemp("tree") / "t", n_points=5000)
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_synth_follows_contract(synth_tree):
    path, tree = synth_tree
    assert gts.validate(tree, path.parent) == []
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    assert tree["n_generated"] == len(gen) == 20
    assert [v["id"] for v in gen[:7]] == ["N0-F", "N0-R", "N0-L", "N0-U", "N0-D", "N0-R2", "N0-L2"]
    assert {v["id"] for v in tree["views"] if v["skipped"]} >= {"N0-B"}
    assert max(n["depth"] for n in tree["nodes"]) == 2
    with np.load(path.parent / "points.npz") as z:
        assert z["P"].shape == (5000, 3) and z["C"].dtype == np.uint8


def _broken(tree, how):
    t = copy.deepcopy(tree)
    views = {v["id"]: v for v in t["views"]}
    if how == "duplicate order":
        views["N0-R"]["order"] = views["N0-F"]["order"]
    elif how == "skipped with order":
        views["N0-B"]["order"] = 99
    elif how == "bad c2w":
        views["N1-F"]["c2w"][0][0] = 2.0
    elif how == "unknown parent":
        t["nodes"][1]["parent"] = "N9"
    elif how == "n_generated":
        t["n_generated"] += 1
    elif how == "version":
        t["version"] = 2
    elif how == "missing image":
        views["N2-U"]["image"] = "views/nothing.png"
    elif how == "colour out of range":
        views["N0-L"]["color"] = [1.2, 0, 0]
    return t


@pytest.mark.parametrize("how", ["duplicate order", "skipped with order", "bad c2w", "unknown parent", "n_generated",
                                 "version", "missing image", "colour out of range"])
def test_validator_rejects_broken_tree(synth_tree, how):
    path, tree = synth_tree
    errs = gts.validate(_broken(tree, how), path.parent)
    assert errs, f"a tree with '{how}' passed the validator"


def test_slider_shows_step_views_in_blender(synth_tree, monkeypatch):
    """Headless Blender: build tree.blend, reopen it, and at step 1, mid and N exactly that many view collections are
    visible (depsgraph, hide_viewport and visible_get agree), only view #step is highlighted, and a node's branch
    shows with its first view."""
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree = synth_tree
    n = tree["n_generated"]
    mid = (n + 1) // 2
    r = gts.build_blend(path, check_steps=[1, mid, n], timeout_s=110)
    chk = r["check"]
    assert chk["simple"] and chk["drivers"] > 0, "drivers must be simple expressions (no Python auto-run needed)"
    assert chk["preview"] == [480, 270], "the panel's large picture: a custom preview saved in the file"
    assert chk["skipped_hidden"] is True
    first_orders = {}
    for v in sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"]):
        first_orders.setdefault(v["node"], v["order"])
    for k in (1, mid, n):
        got = chk[str(k)]
        assert got["views_dg"] == got["views_hide"] == got["views_visible_get"] == k, (k, got)
        assert got["newest"] == [k], (k, got)
        shown_nodes = sum(o <= k for o in first_orders.values())
        assert got["branch"] == shown_nodes + (shown_nodes - 1), (k, got)  # spheres + lines to non-root nodes


def test_blend_refuses_broken_tree(synth_tree, tmp_path):
    path, tree = synth_tree
    bad = tmp_path / "tree.json"
    bad.write_text(json.dumps(_broken(tree, "duplicate order")), encoding="utf-8")
    with pytest.raises(SystemExit, match="not a tree.json v1"):
        gts.build_blend(bad)
