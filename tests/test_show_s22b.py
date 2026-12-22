"""S22b (Z14b): the Z14 default plan (cap 32, one request, known_lo 0) is the main plan of both Blender shows.

mexica_v2: Z14 first (coloured by request), S20d a hidden comparison; kitchen2_v2: new main variant «Z14 32», the six
test-bed variants hidden and still carrying their export's request numbers. A view dropped by the export copy check
keeps its reason (``copy_note``) for the grey frustum's name and label. Old code (b75f320): S20d / A are the main
plans and a copy-dropped view reads «уже известно 0 %».
"""
import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import growth_tree_show as gts  # noqa: E402
import show_sh1  # noqa: E402

Z14 = {s: show_sh1.GP / f"s22b/{s}_z14/tree.json" for s in ("mexica", "kitchen2")}
need = pytest.mark.skipif(not all(p.exists() for p in Z14.values()) or not show_sh1.TB.exists(),
                          reason="growth-planner work/s22b plans or test-bed plans missing")


def test_copy_view_label_says_why():
    v = {"id": "N1-Y3P0", "skipped": True, "skip_reason": "copy", "known": 0.0}
    assert gts.skip_label(v) == "отброшен: копия"
    tree = {"views": [v], "viewer": {"export": {"copy_flags": [
        {"view": "N1-Y3P0", "request": 1, "flags": [["known1", "photo", 0.574]]}]}}}
    assert show_sh1.copy_notes(tree) == 1
    assert gts.skip_label(v) == "отброшен: копия фото 57 %"


def _one_request(p):
    gen = [v for v in p["tree"]["views"] if not v["skipped"] and v["order"] != 1]
    assert 0 < len(gen) <= 32
    assert {v["request"] for v in gen} == {1}
    assert p["colour"] == "request"
    assert p["tree"]["settings"]["known_lo"] == 0
    return gen


@need
def test_mexica_v2_main_is_z14():
    plans = show_sh1.prepare("mexica_v2")
    assert [p["short"] for p in plans][:2] == ["Z14", "S20d"]
    _one_request(plans[0])
    assert "запрос 1 из 1 синие" in plans[0]["label"]  # SH-T2: one palette with the panel's «запрос» mode


@need
def test_kitchen2_v2_main_is_z14_with_the_copy_drop():
    plans = show_sh1.prepare("kitchen2_v2")
    assert [p["short"] for p in plans] == ["Z14", *show_sh1.VARIANTS]
    _one_request(plans[0])
    drop = [v for v in plans[0]["tree"]["views"] if v.get("skip_reason") == "copy"]
    assert drop and all(v["copy_note"].startswith("копия ") for v in drop)
    assert f"отброшено проверкой копий: {len(drop)}" in plans[0]["label"]
    a = next(p for p in plans if p["short"] == "A")      # the test-bed variants keep their export's requests
    assert max(v["request"] or 0 for v in a["tree"]["views"] if not v["skipped"]) == 3
    json.dumps([p["tree"] for p in plans])                # the show copies stay JSON
