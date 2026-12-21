"""Growth tree in Blender (scripts/proto/growth_tree_show.py, growth_tree_blend.py): the synthetic tree follows contract
v2 (full-sphere layout per node, docs/wip/growth-tree-360.md) and v1 trees stay valid, the validator rejects broken
files, and the order slider shows exactly ``step`` views plus the skipped views due by then in a headless Blender."""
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

ALL_120 = {"fov_schedule": [[120, None]]}


@pytest.fixture(scope="module")
def synth_tree(tmp_path_factory):
    path = gts.synth(tmp_path_factory.mktemp("tree") / "t", n_points=5000)
    return path, json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tree_120(tmp_path_factory):
    path = gts.synth(tmp_path_factory.mktemp("tree120") / "t", n_points=5000, settings=ALL_120)
    return path, json.loads(path.read_text(encoding="utf-8"))


def _gen(tree):
    return sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])


def test_synth_follows_contract_v2(synth_tree):
    path, tree = synth_tree
    assert gts.validate(tree, path.parent) == []
    assert tree["version"] == 2 and tree["settings"]["fov_schedule"] == [["photo", 1], [90, 1], [120, None]]
    gen = _gen(tree)
    assert tree["n_generated"] == len(gen) and gen[0]["id"] == "N0-F" and gen[0]["fov_h_deg"] == gts.PHOTO_FOV
    assert [n["fov_h_deg"] for n in tree["nodes"]] == [gts.PHOTO_FOV, 90.0, 90.0, 120.0]  # photo:1, 90:1, 120:*
    assert all(n["coverage"] == 1.0 for n in tree["nodes"])
    for nid in ("N1", "N2", "N3"):
        ring = [v["dir"] for v in tree["views"] if v["node"] == nid and v["pitch_deg"] == 0]
        assert ring[0] == "F" and ring[-1] == "B", ring  # D2: F first, straight back last on the ring
    skipped = [v for v in tree["views"] if v["skipped"]]
    assert {v["id"] for v in skipped} >= {"N1-B", "N2-B"}
    assert all(v["order"] is None and v["image"] is None and v["color"] == [0.55, 0.55, 0.55] and v["skip_reason"]
               for v in skipped)
    assert not any(v["skipped"] for v in tree["views"] if v["node"] == "N0")  # the trunk never skips
    with np.load(path.parent / "points.npz") as z:
        assert z["P"].shape == (5000, 3) and z["C"].dtype == np.uint8


def test_schedule_120_everywhere(tree_120):
    """``120:*``: every generated view is 120 deg except the photo, and a node holds 6 ring views + U + D."""
    path, tree = tree_120
    assert gts.validate(tree, path.parent) == []
    gen = _gen(tree)
    assert gen[0]["fov_h_deg"] == gts.PHOTO_FOV and all(v["fov_h_deg"] == 120.0 for v in gen[1:])
    for n in tree["nodes"]:
        assert sum(v["node"] == n["id"] for v in tree["views"]) == 8, n["id"]
    assert gts.views_per_level(tree)[0] == (0, 8, 0)


def test_skip_known_1_generates_everything(tmp_path):
    path = gts.synth_plan(tmp_path / "t", {"skip_known": 1.0}, n_points=2000, log=lambda *_: None)
    tree = json.loads(path.read_text(encoding="utf-8"))
    assert not any(v["skipped"] for v in tree["views"])
    assert gts.validate(tree, path.parent, allow_missing_images=True) == []
    assert gts.validate(tree, path.parent), "before render the pictures are missing: the full check must say so"


def test_skipped_view_appears_with_next_picture_of_its_node(synth_tree):
    _, tree = synth_tree
    steps = gts.skip_steps(tree)
    for v in (v for v in tree["views"] if v["skipped"]):
        vs = [w for w in tree["views"] if w["node"] == v["node"]]
        later = [w["order"] for w in vs[vs.index(v) + 1:] if not w["skipped"]]
        assert steps[v["id"]] == (later[0] if later else max(w["order"] for w in vs if not w["skipped"])), v["id"]
    assert gts.skip_label({"skip_reason": "known 93 %"}) == "уже известно 93 %"
    assert gts.skip_label({"skip_reason": "empty (sky)"}) == "пусто (небо)"


def _as_v1(tree):
    """The same tree written by a v1 planner: no v2 fields, only v1 view names, orders renumbered."""
    t = copy.deepcopy(tree)
    t["version"] = 1
    t.pop("settings")
    for n in t["nodes"]:
        for k in ("level", "fov_h_deg", "coverage"):
            n.pop(k)
    keep = [v for v in t["views"] if gts.DIR_RE.match(v["dir"])]
    k = 0
    for v in keep:
        for key in ("level", "yaw_deg", "pitch_deg", "skip_reason", "covers"):
            v.pop(key)
        if not v["skipped"]:
            k += 1
            v["order"] = k
    t["views"], t["n_generated"] = keep, k
    return t


def test_v1_tree_still_valid(synth_tree):
    path, tree = synth_tree
    assert gts.validate(_as_v1(tree), path.parent) == []


def _broken(tree, how):
    t = copy.deepcopy(tree)
    views = {v["id"]: v for v in t["views"]}
    if how == "duplicate order":
        views["N0-R1"]["order"] = views["N0-F"]["order"]
    elif how == "skipped with order":
        views["N1-B"]["order"] = 999
    elif how == "bad c2w":
        views["N1-F"]["c2w"][0][0] = 2.0
    elif how == "unknown parent":
        t["nodes"][1]["parent"] = "N9"
    elif how == "n_generated":
        t["n_generated"] += 1
    elif how == "version":
        t["version"] = 3
    elif how == "missing image":
        views["N2-U"]["image"] = "views/nothing.png"
    elif how == "colour out of range":
        views["N0-L1"]["color"] = [1.2, 0, 0]
    elif how == "v2 no settings":
        del t["settings"]
    elif how == "v2 reason on a generated view":
        views["N0-R1"]["skip_reason"] = "known 95 %"
    elif how == "v2 level is not depth":
        t["nodes"][2]["level"] = 5
    elif how == "v2 pitch out of range":
        views["N1-U"]["pitch_deg"] = 120.0
    return t


@pytest.mark.parametrize("how", ["duplicate order", "skipped with order", "bad c2w", "unknown parent", "n_generated",
                                 "version", "missing image", "colour out of range", "v2 no settings",
                                 "v2 reason on a generated view", "v2 level is not depth", "v2 pitch out of range"])
def test_validator_rejects_broken_tree(synth_tree, how):
    path, tree = synth_tree
    errs = gts.validate(_broken(tree, how), path.parent)
    assert errs, f"a tree with '{how}' passed the validator"


def test_slider_shows_step_views_in_blender(tree_120):
    """Headless Blender: build tree.blend, reopen it, and at step 1, mid and N exactly that many view collections are
    visible (depsgraph, hide_viewport and visible_get agree), only view #step is highlighted, a node's branch shows
    with its first view, and the skipped views (grey, not hidden) show from their step on."""
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree = tree_120
    n = tree["n_generated"]
    mid = (n + 1) // 2
    r = gts.build_blend(path, check_steps=[1, mid, n], timeout_s=110)
    chk = r["check"]
    assert chk["simple"] and chk["drivers"] > 0, "drivers must be simple expressions (no Python auto-run needed)"
    assert chk["preview"] == [480, 270], "the panel's large picture: a custom preview saved in the file"
    assert chk["skipped_hidden"] is False, "skipped views are shown (S15), not hidden"
    first_orders = {}
    for v in _gen(tree):
        first_orders.setdefault(v["node"], v["order"])
    steps = gts.skip_steps(tree)
    assert steps and r["skipped"] == len(steps)
    for k in (1, mid, n):
        got = chk[str(k)]
        assert got["views_dg"] == got["views_hide"] == got["views_visible_get"] == k, (k, got)
        assert got["newest"] == [k], (k, got)
        shown_nodes = sum(o <= k for o in first_orders.values())
        assert got["branch"] == shown_nodes + (shown_nodes - 1), (k, got)  # spheres + lines to non-root nodes
        assert got["skipped"] == sum(s <= k for s in steps.values()), (k, got)


def test_blend_refuses_broken_tree(synth_tree, tmp_path):
    path, tree = synth_tree
    bad = tmp_path / "tree.json"
    bad.write_text(json.dumps(_broken(tree, "duplicate order")), encoding="utf-8")
    with pytest.raises(SystemExit, match="not a valid tree.json"):
        gts.build_blend(bad)
