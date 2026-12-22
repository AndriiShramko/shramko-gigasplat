"""SH-T2: his scene «тест 2» in a third show window.

Step 1: a scene without splats (the depth points of web-import work/web_t2), his 11 cameras as a layer «Путь Андрея:
11 кадров» (000-010, frame 000 = the plan's photo), the walk planner's plan as the main layer, the plan folder a launch
option. Step 2: the panel's «запрос» colour mode (frusta and labels by request, the Russian legend «запрос 1 из 2
синие»). Old code (3a6e77f): no scene «t2», no «request» colour mode.
"""
import json
import pathlib
import shutil
import sys

import numpy as np
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import show_sh1  # noqa: E402
from gigasplat.studio import tree_nav  # noqa: E402

PLAN = pathlib.Path("C:/dev/gigasplat-wt/walk-plan/work/t2/plan_i")
need = pytest.mark.skipif(not (PLAN / "tree.json").exists() or not (show_sh1.WEB_T2 / "tree_his.json").exists(),
                          reason="walk-plan work/t2/plan_i or web-import work/web_t2 missing")


def test_request_colour_mode():
    assert "request" in tree_nav.MODES                    # the panel keeps gs_colour «request» (else falls to order)
    assert dict((m, t) for m, t, _ in tree_nav.COLOUR_MODES)["request"] == "запрос"
    c = tree_nav.view_colours(3, 5, 1, 0, 2)
    assert c["request"] == list(tree_nav.request_colour(2)) != list(tree_nav.request_colour(1))
    assert tree_nav.view_colours(1, 5, 0, 0)["request"] == [1.0, 1.0, 1.0]  # the photo: no request, white
    assert tree_nav.request_legend([2, 1, None, 1]) == "запрос 1 из 2 синие · запрос 2 из 2 зелёные"
    assert show_sh1.HIS_RGB not in [rgb for _, rgb in tree_nav.REQUEST_COLOURS]


@need
def test_t2_plan_by_request():
    show_sh1.set_plan(PLAN)
    plans = show_sh1.prepare("t2")
    assert len(plans) == 1 and plans[0]["colour"] == "request"
    views = [v for v in plans[0]["tree"]["views"] if not v["skipped"]]
    per = {}
    for v in views:
        per[v["request"]] = per.get(v["request"], 0) + 1
    reqs = json.loads((PLAN / "requests.json").read_text(encoding="utf-8"))
    assert per == {None: 1, **{q["request"]: len(q["views"]) for q in reqs}}  # the photo + the export's requests
    assert sum(len(q["views"]) for q in reqs) == len(views) - 1
    assert "(plan_i)" in plans[0]["label"] and "запрос 1 из 4 синие · запрос 2 из 4 зелёные" in plans[0]["label"]


@need
def test_t2_his_layer_and_scene():
    sc = show_sh1.scenes()["t2"]
    assert "ply" not in sc and sc["points"].name == "points.npz" and sc["his"]["label"] == "Путь Андрея: 11 кадров"
    fr = show_sh1.his_frames(sc["his"]["path"])
    assert [f["name"] for f in fr] == [f"{k:03d}" for k in range(11)]
    tree = json.loads((PLAN / "tree.json").read_text(encoding="utf-8"))
    assert np.allclose(np.asarray(fr[0]["c2w"]), np.asarray(tree["photo_pose"]["c2w"]), atol=1e-4)  # 000 = photo
    with np.load(sc["points"]) as z:
        assert z["P"].shape[1] == 3 and len(z["C"]) == len(z["P"])


@need
def test_t2_plan_folder_is_an_option(tmp_path):
    f = tmp_path / "plan_f"
    f.mkdir()
    for n in ("tree.json", "requests.json"):
        shutil.copy2(PLAN / n, f / n)
    try:
        show_sh1.set_plan(f)
        assert pathlib.Path(show_sh1.scenes()["t2"]["plans"][0]["tree"]).parent == f.resolve()
        assert "(plan_f)" in show_sh1.prepare("t2")[0]["label"]
    finally:
        show_sh1.set_plan(PLAN)
