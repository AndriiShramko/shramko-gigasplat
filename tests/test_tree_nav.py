"""S16 C4: keys between cameras and nodes, colour by order / level / tier, tier labels, «Высота (ярусы)» fields."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import growth_tree_show as gts  # noqa: E402

from gigasplat.studio import tree_nav as nav  # noqa: E402
from gigasplat.studio import tree_plan as tp  # noqa: E402

# orders 1..7: N0 (1, 2, 3) trunk; N1 (4, 5) and N2 (6) children of N0; N3 (7) child of N1; N4 child of N2, no view
VIEWS = {1: {"node": "N0"}, 2: {"node": "N0"}, 3: {"node": "N0"}, 4: {"node": "N1"}, 5: {"node": "N1"},
         6: {"node": "N2"}, 7: {"node": "N3"}}
NODES = {"N0": {"parent": None}, "N1": {"parent": "N0"}, "N2": {"parent": "N0"}, "N3": {"parent": "N1"},
         "N4": {"parent": "N2"}}


@pytest.mark.parametrize("step,action,want", [
    (1, "next", (2, "")), (7, "next", (7, "это последняя генерация")), (3, "prev", (2, "")),
    (1, "prev", (1, "это первая генерация")), (5, "last", (7, "")), (7, "trunk", (1, "")),
    (5, "parent", (1, "")), (7, "parent", (4, "")), (2, "parent", (2, "у ствола нет родителя")),
    (2, "child", (4, "")), (5, "child", (7, "")), (6, "child", (6, "у этого узла нет веток")),
    (99, "next", (7, "это последняя генерация")),
])
def test_target(step, action, want):
    assert nav.target(VIEWS, NODES, step, action) == want


def test_target_unknown_action():
    with pytest.raises(ValueError, match="unknown action"):
        nav.target(VIEWS, NODES, 1, "up")


def test_keys_alt_only_unique_shift_looks():
    items = nav.keymap_items()
    assert len(items) == 12 and len({(k, alt, shift) for _, k, alt, shift, _ in items}) == 12
    assert all(alt for _, _, alt, _, _ in items) and all(shift == look for _, _, _, shift, look in items)
    assert {a for a, *_ in items} == set(nav.ACTIONS)
    assert [k for k, _ in nav.HELP] == ["Alt+→", "Alt+←", "Alt+↑", "Alt+↓", "Alt+Home", "Alt+End", "+ Shift"]
    # «следующая генерац…» was cut in the sidebar's right column; ≤ 17 letters fit, these two were seen whole
    assert all(len(what) <= 17 or what in ("последняя генерация", "ещё и вид из камеры") for _, what in nav.HELP)


def test_view_fov_own_then_node():
    """S16d H7: the trunk mixes narrow and fill views, so a view's own angle wins; the node's is the fallback."""
    nd = {"fov_h_deg": 90.0}
    assert nav.view_fov({"fov_h_deg": 60.0}, nd) == 60.0 and nav.view_fov({}, nd) == 90.0
    with pytest.raises(KeyError):
        nav.view_fov({"id": "x"}, {})


def test_validator_takes_node_fov_when_view_has_none(tmp_path):
    path = gts.synth_v3_tiers(tmp_path / "t", n_points=500)
    tree = json.loads(path.read_text(encoding="utf-8"))
    del tree["views"][2]["fov_h_deg"]
    assert gts.validate(tree, path.parent) == []
    tree["nodes"][0]["fov_h_deg"] = None
    assert any("fov_h_deg" in e for e in gts.validate(tree, path.parent))


def test_trunk_fields_grey_until_planner_has_them(monkeypatch):
    s = json.loads(json.dumps(tp.DEFAULTS))
    monkeypatch.setitem(tp._PD, "d", {})
    f = tp.to_fields(s)
    assert (f["trunk_narrow"], f["trunk_fill_fov"]) == (1, 120.0)
    assert not {"trunk_narrow", "trunk_fill_fov"} & set(tp.from_fields(dict(f, trunk_narrow=3), s))
    assert not set(tp.NODE_FIELDS) & set(tp.from_fields(dict(f, prune=True), s))
    monkeypatch.setitem(tp._PD, "d", {"trunk_narrow": 1, "trunk_fill_fov": 120.0, "node_views_min": 2,
                                      "node_views_max": 8, "prune": True})
    f = tp.to_fields(s)
    assert (f["node_views_min"], f["node_views_max"], f["prune"]) == (2, 8, True)
    out = tp.from_fields(dict(f, trunk_narrow=3, trunk_fill_fov=90.0, prune=False), s)
    assert out["trunk_narrow"] == 3 and out["trunk_fill_fov"] == 90.0 and out["prune"] is False


def test_colours_and_labels():
    first, mid, last = nav.order_colour(1, 9), nav.order_colour(5, 9), nav.order_colour(9, 9)
    assert first[2] > 0.9 and first[0] < 0.3  # blue
    assert last[0] > 0.9 and last[2] < 0.3    # red
    assert mid[1] > 0.9 and mid[0] < 0.3      # green half way
    hues = [__import__("colorsys").rgb_to_hsv(*nav.order_colour(o, 20))[0] for o in range(1, 21)]
    assert all(a > b for a, b in zip(hues, hues[1:-1]))  # hue falls steadily (the last is red at 0)
    assert nav.label_text(57, 1) == "57 ↑1" and nav.label_text(88, -1) == "88 ↓1" and nav.label_text(5, 0) == "5"
    assert nav.tier_colour(5) == nav.tier_colour(3) and nav.tier_colour(-1) != nav.tier_colour(1)
    assert set(nav.view_colours(3, 9, 2, -1)) == set(nav.MODES)
    assert nav.tier_counts([{"id": 1}]) is None
    counts = nav.tier_counts([{"tier": 0}, {"tier": 1}, {"tier": 0}, {"tier": -1}])
    assert counts == [(-1, 1), (0, 2), (1, 1)]
    assert nav.tier_line(counts) == "Ярусы, узлов: ↓1 1 · 0 2 · ↑1 1"


def test_view_words_say_where_it_looks():
    """C5 lead note: the view's direction is words («смотрит вниз, назад»), never «вниз 1» next to «ярус ↑2»; the
    picture card of the stub renderer says the same."""
    cases = {"F": "смотрит вперёд", "R2": "смотрит вправо 2", "B": "смотрит назад", "U": "смотрит вверх",
             "D": "смотрит вниз", "D1B": "смотрит вниз, назад", "U1L2": "смотрит вверх, влево 2",
             "U2F": "смотрит вверх (ряд 2), вперёд", "WL2": "смотрит влево 2 (широкий)",
             "WD1F": "смотрит вниз, вперёд (широкий)", "X7": "X7"}
    assert {d: nav.look_ru(d) for d in cases} == cases
    assert gts.dir_ru("D1B") == "смотрит вниз, назад"
    for d in cases:
        assert not set("↑↓") & set(nav.look_ru(d))


def test_tier_fields_grey_until_planner_has_them(monkeypatch):
    s = json.loads(json.dumps(tp.DEFAULTS))
    monkeypatch.setitem(tp._PD, "d", {"overlap": 0.5})  # a planner without the S16d keys
    f = tp.to_fields(s)
    assert {k: f[k] for k in tp.TIER_FIELDS} == {k: tp.TIER_FALLBACK[k] for k in tp.TIER_FIELDS}
    assert not any(tp.tier_available(k) for k in tp.TIER_FIELDS)
    assert not set(tp.TIER_FIELDS) & set(tp.from_fields(dict(f, tiers_up=2), s))  # nothing written
    pd = {"tiers_up": 1, "tier_dz_up": 3.0, "tier_density_up": 0.6, "tiers_down": 1, "tier_dz_down": 2.0,
          "tier_density_down": 0.4, "ring_m": 5.0}
    monkeypatch.setitem(tp._PD, "d", pd)  # the planner landed
    f = tp.to_fields(s)
    assert {k: f[k] for k in tp.TIER_FIELDS} == pd
    out = tp.from_fields(dict(f, tiers_up=3, tier_density_down=1.0), s)
    assert out["tiers_up"] == 3 and out["tier_density_down"] == 1.0 and out["ring_m"] == 5.0
    assert tp.to_fields(out)["tiers_up"] == 3  # the file's value wins over the planner's default


def test_synth_v3_tiers_contract(tmp_path):
    path = gts.synth_v3_tiers(tmp_path / "t", n_points=2000)
    tree = json.loads(path.read_text(encoding="utf-8"))
    assert gts.validate(tree, path.parent) == []
    assert tree["version"] == 3 and all({"tier", "ring", "geo_dist"} <= set(nd) for nd in tree["nodes"])
    assert all({"tier", "ring"} <= set(v) for v in tree["views"])
    s = tp.summary(tree)
    assert sum(k for _, k in s["tiers"]) == len(tree["nodes"]) and len(s["tiers"]) > 1
    assert s["pruned"] == 4 and s["relay"] == 1 and s["skipped"] == sum(v["skipped"] for v in tree["views"]) - 4
    assert tp.prune_line(s) == f"Видов до усушки {s['generated'] + 4} → после {s['generated']}"
    assert tp.prune_line(dict(s, pruned=0)) is None
    pos = {nd["id"]: nd for nd in tree["nodes"]}
    assert all(nd["geo_dist"] > pos[nd["parent"]]["geo_dist"] for nd in tree["nodes"] if nd["parent"])


SEQ = [("next", False), ("next", True), ("prev", False), ("last", False), ("parent", False), ("parent", True),
       ("child", False), ("child", False), ("trunk", False), ("child", True), ("last", True), ("trunk", False),
       ("parent", False)]


def test_keys_colours_tiers_in_blender(tmp_path):
    """Headless Blender on a built v3 tree with tiers: 12 keymap items and no clash with Blender 5.3's default
    keymap in the 3D view / window; each operator moves the slider where ``tree_nav.target`` says, selects and
    activates that camera, Shift looks through it; labels carry the tier; the three colour modes recolour every
    view material and flip the ink; the tier fields are grey without the planner's keys and «Как у земли» then
    sets both densities to 1.0 and asks for the live recount."""
    from gigasplat.blender.run import find_blender, run_script

    if find_blender() is None:
        pytest.skip("no Blender")
    path = gts.synth_v3_tiers(tmp_path / "t", n_points=3000)
    tree = json.loads(path.read_text(encoding="utf-8"))
    # H7: one node, three angles: views #1 60°, #2 120°, #3 without its own (the node's 90°)
    trunk = {v["order"]: v for v in tree["views"] if v["order"] in (1, 2, 3)}
    assert {v["node"] for v in trunk.values()} == {tree["nodes"][0]["id"]}
    tree["nodes"][0]["fov_h_deg"] = 90.0
    trunk[1]["fov_h_deg"], trunk[2]["fov_h_deg"] = 60.0, 120.0
    del trunk[3]["fov_h_deg"]
    path.write_text(json.dumps(tree), encoding="utf-8")
    gts.build_blend(path, max_points=3000, scene_style="triangles", timeout_s=110)
    r = run_script(Path(__file__).parent / "blender_nav_check.py", dict(blend=str(path.parent / "tree.blend"),
                   seq=SEQ, fov_orders=[1, 2, 3]), tmp_path / "logs", timeout_s=200, tag="nav")
    fov = {int(k): v for k, v in r["fov"].items()}
    assert [round(fov[o][0], 3) for o in (1, 2, 3)] == [60.0, 120.0, 90.0]
    assert 2.8 < fov[2][1] / fov[1][1] < 3.1  # frame width ~ tan(60°) / tan(30°) = 3
    views = {v["order"]: v for v in tree["views"] if not v["skipped"]}
    nodes = {nd["id"]: nd for nd in tree["nodes"]}
    # keys
    assert sorted(map(tuple, r["keymap"])) == sorted((k, True, sh, False, a, lk) for a, k, _, sh, lk
                                                     in nav.keymap_items())
    relevant = [h for h in r["default_hits"] if h[1] in ("VIEW_3D", "EMPTY") and h[0] != "Font"]
    assert relevant == [], relevant
    assert r["keymap_after_unregister"] == 0
    # navigation: as tree_nav.target says, from step 1
    step, steps = 1, []
    for action, _ in SEQ:
        step, _ = nav.target(views, nodes, step, action)
        steps.append(step)
    assert [x["step"] for x in r["nav"]] == steps
    assert len(set(steps)) >= 5 and r["n"] in steps
    for x, (action, look) in zip(r["nav"], SEQ):
        cam = r["cams"][str(x["step"])]
        assert x["result"] == ["FINISHED"] and x["active"] == cam and x["selected"] == [cam], (action, x)
        if look:
            assert x["camera"] == cam
    # labels and colours
    assert r["labels"] == {str(o): nav.label_text(o, gts_tier) for o, gts_tier in
                           ((o, v.get("tier", 0)) for o, v in views.items())}
    assert any(t for t in r["tiers"].values()) and r["colour_default"] == "order"
    for mode in ("tier", "level", "order"):
        c = r["colours"][mode]
        assert c["stored"] == mode and c["max_err"] < 1e-5 and c["ink_bad"] == 0, (mode, c)
    o = r["colours"]["order"]
    assert o["first"][2] > 0.5 > o["first"][0] and o["last"][0] > 0.5 > o["last"][2]  # blue first, red last
    # «Высота (ярусы)»
    assert all(r["available_real"].values())  # growth-planner S16d/S16e merged: no field waits for the planner
    assert r["numbers"]["tiers"] == [list(t) for t in nav.tier_counts(tree["nodes"])]
    assert r["due_after_field"]
    assert r["ground_without_planner"] == ["CANCELLED"] and r["ground_with_planner"] == ["FINISHED"]
    assert r["densities"] == [1.0, 1.0] and r["due_after_ground"]
    assert r["settings_tiers"]["tier_density_up"] == 1.0 and r["settings_tiers"]["ring_m"] == 6.0
    assert r["settings_tiers"]["trunk_narrow"] == 1 and r["settings_tiers"]["trunk_fill_fov"] == 120.0
    pd = tp.planner_defaults()  # untouched fields keep the planner's own defaults
    assert r["settings_tiers"]["node_views_max"] == pd["node_views_max"] and r["settings_tiers"]["prune"] is pd["prune"]
    # H8 relay label, H10 pruned views: 4 frusta + 1 dead branch, hidden by default, shown by the toggle, no number
    assert r["relay_labels"] == [f"узел {tree['nodes'][1]['id']} проход"]
    p = r["pruned"]
    assert p == dict(objects=5, shown_off=0, shown_on=5, count=4, in_meta=[]), p
