import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_api_data", ROOT / "tools" / "build_api_data.py")
bad = importlib.util.module_from_spec(_spec)
sys.modules["build_api_data"] = bad  # dataclasses need the module registered
_spec.loader.exec_module(bad)

FACTS = json.loads(bad.FACTS.read_text(encoding="utf-8"))
OPENAPI = json.loads(bad.OPENAPI.read_text(encoding="utf-8"))
DATA = json.loads(bad.OUT.read_text(encoding="utf-8"))


def _get(data, key):
    cur = data
    for k in key:
        cur = cur[k]
    return cur


@pytest.mark.parametrize("row", bad.ROWS, ids=lambda r: ".".join(r.key))
def test_every_row(row):
    """Each table row is its own test case: facts text -> parser -> expected value -> data file."""
    assert bad.parse_row(row, FACTS, OPENAPI) == row.expected
    got = _get(DATA, row.key)
    if isinstance(row.expected, dict):
        assert {k: got[k] for k in row.expected} == row.expected
    else:
        assert got == row.expected


def test_generate_price_is_first_plus_next_not_sum():
    assert bad.p_first_plus_next("40 + 8") == {"credits_first": 40, "credits_each_next": 8}
    assert DATA["prices"]["atlasGenerate"]["credits_first"] == 40
    assert DATA["prices"]["atlasGenerate"]["credits_each_next"] == 8


def test_free_text_never_becomes_a_number():
    with pytest.raises(bad.BuildError):
        bad.p_unpublished("$0.05 per view")
    with pytest.raises(bad.BuildError):
        bad.p_int("5000")


def test_unmapped_prices_and_slots_are_unverified():
    numeric = {r.key[1] for r in bad.ROWS if r.key[0] == "prices" and r.expected is not None}
    assert set(DATA["prices"]) == set(bad.PRICE_KEYS)
    for key, entry in DATA["prices"].items():
        assert entry["known"] == (key in numeric), key
        if not entry["known"]:
            assert entry["credits"] is None and entry["confidence"] == "none" and "U2" in entry["note"]
    assert {"atlasGenerate.returnDepth", "atlasChisel", "images2PosedRGBD", "atlasComposePrompt"} == \
        {k for k, e in DATA["prices"].items() if not e["known"]}
    mapped_slots = {r.key[1] for r in bad.ROWS if r.key[0] == "slots"}
    for task, rule in DATA["slots"].items():
        assert rule.get("unverified", False) == (task not in mapped_slots), task
    assert [u["id"] for u in DATA["unverified"]] == [f"U{i}" for i in range(1, 17)]


def test_unknown_price_rule_and_mock_prices():
    assert DATA["unknown_price_rule"]["credits_per_slot"] == 40
    assert set(DATA["mock_prices"]) == set(DATA["prices"])
    for key, entry in DATA["mock_prices"].items():
        assert entry["unit"] == "mock_credit"
        assert {k: v for k, v in entry.items() if k != "unit"} == \
            {k: v for k, v in DATA["prices"][key].items() if k != "unit"}


def test_sources_and_inheritance():
    for row in bad.ROWS:
        src = DATA["sources"][".".join(row.key)]
        assert src["url"].startswith("https://") and src["checked"]
    # pricing.posedImages2Splats_refined has its own source_url but no checked -> inherited
    assert DATA["sources"]["prices.posedImages2Splats.refined.credits"]["inherited"] is True
    # api has both -> own
    assert DATA["sources"]["base_url"]["inherited"] is False


def test_endpoints_from_openapi():
    eps = DATA["endpoints"]
    assert eps["atlasGenerate"] == {"method": "POST", "path": "/tasks:atlasGenerate",
                                    "request_schema": "AtlasGenerateRequest",
                                    "response_schema": "AtlasGenerateResponseOperation"}
    assert eps["health"]["method"] == "GET" and eps["health"]["path"] == "/health"
    for name, ep in eps.items():
        assert ep["path"] and not ep["path"].startswith("/api/v2"), name
    assert DATA["calibration"] == {"k_splats_per_px2": 0.25, "roi_share": 0.5, "source": "product default"}


def test_committed_outputs_are_fresh():
    assert bad.render(bad.build(FACTS, OPENAPI)) == bad.OUT.read_text(encoding="utf-8")
    assert bad.OPENAPI_COPY.read_bytes() == bad.OPENAPI.read_bytes()
