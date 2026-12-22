"""S16 C6: views grouped by generation (growth-planner S17c E4: view ``gen`` / ``request``): «gen·k» labels, colour by
generation, the panel line «генерация G из N · кадр k из m · запрос R», Alt+→ / Alt+← by generation; a plan
without ``gen`` keeps the order behaviour."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import growth_tree_show as gts  # noqa: E402

from gigasplat.studio import tree_nav as nav  # noqa: E402

# hand-made: 3 generations; generation 2 holds 2 requests (2 and 3) interleaved by order; N4 has no view
VIEWS_G = {1: dict(node="N0", gen=1, request=1), 2: dict(node="N0", gen=1, request=1),
           3: dict(node="N1", gen=2, request=2), 4: dict(node="N2", gen=2, request=3),
           5: dict(node="N1", gen=2, request=2), 6: dict(node="N3", gen=3, request=4),
           7: dict(node="N3", gen=3, request=4)}
NODES = {"N0": {"parent": None}, "N1": {"parent": "N0"}, "N2": {"parent": "N0"}, "N3": {"parent": "N1"},
         "N4": {"parent": "N2"}}
VIEWS_OLD = {o: {"node": v["node"]} for o, v in VIEWS_G.items()}  # the same plan before S17c: no gen


def test_gen_info_lines_labels():
    gi = nav.gen_info(VIEWS_G)
    assert gi["n"] == 3 and gi["first"] == {1: 1, 2: 3, 3: 6} and gi["last"] == {1: 2, 2: 5, 3: 7}
    assert gi["of"][4] == (2, 2, 3, 3) and gi["of"][5] == (2, 3, 3, 2) and gi["of"][6] == (3, 1, 2, 4)
    assert nav.gen_line(VIEWS_G, 4) == "генерация 2 из 3 · кадр 2 из 3 · запрос 3"
    assert nav.gen_line(VIEWS_G, 6) == "генерация 3 из 3 · кадр 1 из 2 · запрос 4"
    no_req = {o: {k: x for k, x in v.items() if k != "request"} for o, v in VIEWS_G.items()}
    assert nav.gen_line(no_req, 1) == "генерация 1 из 3 · кадр 1 из 2"
    assert nav.label_text(4, 0, 2, 2) == "2·2" and nav.label_text(4, 1, 2, 2) == "2·2 ↑1"
    assert nav.label_text(4, -1) == "4 ↓1" and nav.label_width("2·2") == 1.25
    assert {m: name for m, name, _ in nav.COLOUR_MODES}["order"] == "генерация"


@pytest.mark.parametrize("step,action,want", [
    (1, "next", (5, 3, "")), (4, "next", (7, 6, "")), (5, "next", (7, 6, "")),
    (7, "next", (7, 7, "это последняя генерация")), (99, "next", (7, 7, "это последняя генерация")),
    (6, "prev", (5, 3, "")), (4, "prev", (2, 1, "")), (2, "prev", (2, 2, "это первая генерация")),
    (7, "parent", (3, 3, "")), (2, "child", (3, 3, "")), (6, "trunk", (1, 1, "")), (3, "last", (7, 7, "")),
])
def test_move_by_generation(step, action, want):
    assert nav.move(VIEWS_G, NODES, step, action) == want


def test_fallback_without_gen():
    """A plan without ``gen`` (or with one view lacking it): every view its own generation, as before C6."""
    assert nav.gen_info(VIEWS_OLD) is None and nav.gen_line(VIEWS_OLD, 3) is None
    mixed = {**VIEWS_G, 4: {"node": "N2", "request": 3}}
    assert nav.gen_info(mixed) is None
    for views in (VIEWS_OLD, mixed):
        for step in range(1, 8):
            for action in nav.ACTIONS:
                s, note = nav.target(views, NODES, step, action)
                assert nav.move(views, NODES, step, action) == (s, s, note)
    assert nav.move(VIEWS_OLD, NODES, 1, "next") == (2, 2, "")


def test_fixture_three_generations_two_requests(tmp_path):
    path = gts.synth_v3_generations(tmp_path / "g", n_points=300)
    tree = json.loads(path.read_text(encoding="utf-8"))
    assert gts.validate(tree, path.parent) == []
    gen = sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    assert [v["gen"] for v in gen] == [1] * 5 + [2] * 6 + [3] * 3
    assert [x["gen"] for x in tree["generations"]] == [1, 2, 3]
    assert [len(x["requests"]) for x in tree["generations"]] == [1, 2, 1]
    assert {nd["id"]: nd["gen"] for nd in tree["nodes"]} == {"N0": 1, "N1": 2, "N2": 2, "N3": 3, "NX": 3}
    old = json.loads(gts.synth_v3_generations(tmp_path / "f", n_points=300, with_gen=False).read_text("utf-8"))
    assert gts.validate(old, tmp_path / "f") == [] and not any("gen" in v for v in old["views"])


def test_event_simulate_refused_for_maintainer(tmp_path):
    """C6 step 2: a Blender with --enable-event-simulate ignores live input, so never on a maintainer's window."""
    from gigasplat.studio import launch

    with pytest.raises(OSError, match="test windows only"):
        launch.studio_command(None, tmp_path / "work" / "studio_maintainer", event_simulate=True)
    with pytest.raises(OSError, match="test windows only"):
        launch.studio_command(None, tmp_path / "maintainer" / "x", event_simulate=True, bridge=False)


def _lin(c):
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


def _close(a, b, eps=1e-4):
    return max(abs(x - y) for x, y in zip(a, b)) < eps


# (action, look) from step 1, and the expected (step, camera's order) with generations / without (fallback)
SEQ = [("next", False), ("next", True), ("next", False), ("prev", False), ("prev", True), ("prev", False),
       ("child", False), ("child", False), ("parent", True), ("last", False), ("trunk", True), ("last", True)]
WANT_GEN = [(11, 6), (14, 12), (14, 14), (11, 6), (5, 1), (5, 5), (6, 6), (12, 12), (6, 6), (14, 14), (1, 1),
            (14, 14)]
WANT_OLD = [(2, 2), (3, 3), (4, 4), (3, 3), (2, 2), (1, 1), (6, 6), (12, 12), (6, 6), (14, 14), (1, 1), (14, 14)]


def test_generations_in_blender(tmp_path):
    """Headless Blender on the fixture built twice (with generations, and without = fallback): labels «gen·k» with
    the tier, view and node colours by generation, the panel line and one more view per slider step, Alt+→ / Alt+←
    select the first camera of a generation and show it whole, the other keys as before; the fallback file keeps
    order labels, order colours and one view per Alt+→."""
    from gigasplat.blender.run import find_blender, run_script

    if find_blender() is None:
        pytest.skip("no Blender")
    blends, trees = [], {}
    for name, with_gen in (("gen", True), ("old", False)):
        path = gts.synth_v3_generations(tmp_path / name, n_points=300, with_gen=with_gen)
        trees[name] = json.loads(path.read_text(encoding="utf-8"))
        gts.build_blend(path, max_points=300, scene_style="triangles", timeout_s=110)
        blends.append(str(path.parent / "tree.blend"))
    r = run_script(Path(__file__).parent / "blender_gen_check.py", dict(blends=blends, names=["gen", "old"], seq=SEQ),
                   tmp_path / "logs", timeout_s=200, tag="gen")
    views = {v["order"]: v for v in trees["gen"]["views"] if not v["skipped"]}
    place = {}
    for o in sorted(views):
        place[o] = sum(1 for p in views if views[p]["gen"] == views[o]["gen"] and p <= o)
    m = {g: sum(1 for v in views.values() if v["gen"] == g) for g in (1, 2, 3)}
    for name, want in (("gen", WANT_GEN), ("old", WANT_OLD)):
        x = r[name]
        cams = {int(k): c for k, c in x["cams"].items()}
        assert x["n"] == 14 and x["slider"] == [1, 14, 1], name
        assert {int(k): s for k, s in x["shown"].items()} == {s: s for s in range(1, 15)}, name  # one view a step
        got = [(y["step"], y["active"]) for y in x["nav"]]
        assert got == [(s, cams[c]) for s, c in want], (name, got)
        for y, (_, look), (_, c) in zip(x["nav"], SEQ, want):
            assert y["result"] == ["FINISHED"] and y["selected"] == [cams[c]], (name, y)
            if look:
                assert y["camera"] == cams[c], (name, y)
        labels = {int(k): t for k, t in x["labels"].items()}
        cols = {int(k): c for k, c in x["meta_colours"].items()}
        mats = {int(k): c for k, c in x["view_colours"].items()}
        assert all(_close(mats[o], _lin(cols[o])) for o in cols), name
        tier = {o: nav.tier_mark(v["tier"]) for o, v in views.items()}
        if name == "gen":
            assert labels == {o: f"{v['gen']}·{place[o]}" + (f" {tier[o]}" if v["tier"] else "")
                              for o, v in views.items()}
            assert labels[1] == "1·1" and labels[9] == "2·4 ↓1" and labels[14] == "3·3 ↑2"
            g_col = {g: list(nav.order_colour(g, 3)) for g in (1, 2, 3)}
            assert cols == {o: g_col[v["gen"]] for o, v in views.items()}
            assert g_col[1][2] > 0.9 > 0.3 > g_col[1][0] and g_col[3][0] > 0.9 > 0.3 > g_col[3][2]
            node_gen = {"N0": 1, "N1": 2, "N2": 2, "N3": 3}
            assert all(_close(x["node_colours"][k], _lin(g_col[g])) for k, g in node_gen.items()), x["node_colours"]
            lines = {int(k): t for k, t in x["lines"].items()}
            assert lines == {o: f"генерация {v['gen']} из 3 · кадр {place[o]} из {m[v['gen']]} · запрос {v['request']}"
                             for o, v in views.items()}
            assert lines[9] == "генерация 2 из 3 · кадр 4 из 6 · запрос 3"
            assert x["captions"]["9"].startswith("2·4 · #9 · узел N2")
        else:
            assert labels == {o: str(o) + (f" {tier[o]}" if v["tier"] else "") for o, v in views.items()}
            assert cols == {o: list(nav.order_colour(o, 14)) for o in views}
            assert set(x["lines"].values()) == {None} and x["captions"]["9"].startswith("#9 · узел N2")
