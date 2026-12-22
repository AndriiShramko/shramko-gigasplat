"""Lane Show SH3: kitchen2_v2 holds the six test-bed variants (A main, B C D D-wide E hidden), every view carries its
request number from the export (t2_requests.json), D-wide's context-only skeleton frames are «опора», and the
skeleton plans (D, D-wide) pass the builder's validator without a local angle fix."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROTO = Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(PROTO))
import growth_tree_show as gts  # noqa: E402
import show_sh1  # noqa: E402

from gigasplat.studio import tree_nav as nav  # noqa: E402

PLANS = show_sh1.TB / "plans"
pytestmark = pytest.mark.skipif(not (PLANS / "t2_requests.json").is_file(), reason="test-bed plans not on this machine")


@pytest.fixture(scope="module")
def plans():
    return {p["short"]: p for p in show_sh1.prepare("kitchen2_v2")}


@pytest.fixture(scope="module")
def export():
    return json.loads((PLANS / "t2_requests.json").read_text(encoding="utf-8"))["variants"]


def test_six_variants_a_first_all_valid(plans):
    assert list(plans) == ["Z14", "A", "B", "C", "D", "D-wide", "E"]  # S22b: «Z14 32» is the main variant
    for k, p in plans.items():
        tree = json.loads(json.dumps(dict(p["tree"], points="../points.npz")))
        gts.drop_cut_views(tree)  # as load_tree: skipped views of stations the planner cut
        assert gts.validate(tree) == [], k  # also: every yaw in -360..360 without the SH1b wrap
        assert k == "Z14" or p["label"].startswith(f"Plan {k}, {tree['n_generated']} views")


def test_every_view_has_its_export_request(plans, export):
    for k, p in ((k, p) for k, p in plans.items() if k != "Z14"):  # S22b: Z14 has its own packed requests
        want = {t["frame"]: q["request"] for q in export[k]["requests"] for t in q["targets"]}
        got = {v["id"]: v["request"] for v in p["tree"]["views"] if not v["skipped"]}
        assert {i: r for i, r in got.items() if r is not None} == want, k
        assert [i for i, r in got.items() if r is None] in ([], [next(v["id"] for v in p["tree"]["views"]
                                                                     if v.get("order") == 1)]), k
        assert len(set(want.values())) == export[k]["n_requests"], k
    assert len({v["request"] for v in plans["C"]["tree"]["views"] if v.get("request")}) == 20
    assert {v["request"] for v in plans["E"]["tree"]["views"] if v.get("request")} == {1}


def test_dwide_context_frames_are_opora(plans, export):
    ctx = plans["D-wide"]["context"]
    assert len(ctx) == 12 and all(i.startswith("S") for i in ctx)
    assert sorted(ctx) == sorted(t["frame"] for q in export["D-wide"]["requests"] for t in q["targets"]
                                 if t["context_only"])
    assert plans["D-wide"]["label"].endswith(", 12 опора")
    assert all(not plans[k]["context"] for k in plans if k != "D-wide")


def test_skeleton_card_shows_request_not_a_false_known(plans):
    v = next(v for v in plans["D"]["tree"]["views"] if v.get("order") == 2)
    assert v["known_na"] and v["sky_share"] == v["sky"]
    m = dict(order=v["order"], node=v["node"], dir=v["dir"], known=None, tier=0, gen=v["gen"], k=v["gen_k"],
             request=v["request"], sky=v["sky_share"], near=v["near_share"])
    c = nav.caption(m)
    assert "известно" not in c and f"запрос {v['request']}" in c and " ·  · " not in c
    assert c.startswith(f"{v['gen']}·{v['gen_k']} · #2 · узел {v['node']} · ")


def test_apply_requests_refuses_a_different_export(plans):
    tree = json.loads(json.dumps(plans["A"]["tree"]))
    with pytest.raises(ValueError, match="differ"):
        show_sh1.apply_requests(tree, {"no-such-frame": 1})
