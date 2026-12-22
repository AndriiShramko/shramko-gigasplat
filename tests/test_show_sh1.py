"""Lane Show SH1: the panel's card reads the S20 plan format (request, sky and near shares beside the known share)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gigasplat.studio import tree_nav as nav

S20_MEX = Path("C:/dev/gigasplat-wt/growth-planner/work/s20/s20c/mex/tree.json")


def _meta(v: dict) -> dict:
    """The fields the builder (``growth_tree_blend.build_tree``) puts into the view meta from one tree.json view."""
    return dict(order=v["order"], node=v["node"], dir=v["dir"], known=v["known"], tier=v.get("tier") or 0,
                gen=v.get("gen"), k=v.get("gen_k"), request=v.get("request"), sky=v.get("sky_share"),
                near=v.get("near_share"))


def test_caption_shows_request_sky_and_near():
    v = dict(order=9, node="N2", dir="F", known=0.4123, tier=0, gen=2, k=4, request=3, sky=0.1234, near=0.05)
    c = nav.caption(v)
    assert c.startswith("2·4 · #9 · узел N2")
    assert "известно 41 %" in c and "запрос 3" in c and "небо 12 %" in c and "близко 5 %" in c


def test_caption_older_plan_unchanged():
    """A plan without the S20 fields keeps the C6 caption (no empty «небо» / «близко» parts)."""
    c = nav.caption(dict(order=1, node="N0", dir="F", known=1.0, tier=0))
    assert c.startswith("#1 · узел N0") and c.endswith("фото")
    assert "небо" not in c and "близко" not in c and "запрос" not in c


def test_caption_request_without_generations():
    c = nav.caption(dict(order=5, node="N1", dir="F", known=0.3, tier=0, request=2))
    assert "запрос 2" in c and "·" not in c.split("#")[0]


S20D_MEX = S20_MEX.parents[2] / "s20d/mex/tree.json"  # SH2: the main mexica plan of the show


@pytest.mark.parametrize("plan", [S20_MEX, S20D_MEX], ids=["s20c", "s20d"])
def test_caption_on_the_real_s20_plan(plan):
    if not plan.is_file():
        pytest.skip("S20 mexica plan of growth-planner not on this machine")
    tree = json.loads(plan.read_text(encoding="utf-8"))
    views = [v for v in tree["views"] if not v["skipped"]]
    assert all("sky_share" in v and "near_share" in v and "request" in v for v in views)
    for v in views:
        c = nav.caption(_meta(v))
        assert f"запрос {v['request']}" in c
        assert f"небо {round(100 * v['sky_share'])} %" in c
        assert f"близко {round(100 * v['near_share'])} %" in c
