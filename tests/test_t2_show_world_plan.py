"""A request that is built and not sent is drawn as a plan: every camera, its price, and never the word "bought"."""
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import t2_show_world as w  # noqa: E402


def _plan(tmp_path, n=3):
    views = [dict(id=f"C{k:02d}", c2w=np.eye(4).tolist(), fov_h_deg=85.0) for k in range(n)]
    (tmp_path / "plan.json").write_text(json.dumps(dict(planned=views, quote=dict(normal=70.0))), encoding="utf-8")
    return tmp_path


def test_planned_request_keeps_every_camera_and_its_price(tmp_path):
    op = w.planned(_plan(tmp_path), 5)
    assert [v["id"] for v in op["views"]] == ["C00", "C01", "C02"]
    assert {v["state"] for v in op["views"]} == {"planned"} and not op["bought"] and op["send"] == 5
    assert all(v["image"] is None and not v["shown_result"] for v in op["views"])
    assert w.rows([op], 10)[0] == "План, ещё не отправлен: 3 видов, 70 кредитов"
    both = w.rows([op, dict(op, send=6)], 10, before=7)
    assert both[0] == "План, ещё не отправлен: 6 видов, 140 кредитов"
    assert [x[0] for x in both[1]] == ["запрос 5: 3", "запрос 6: 3", "уже есть: 7", "путь"]


def test_a_bought_request_is_not_called_a_plan(tmp_path):
    op = dict(w.planned(_plan(tmp_path), 1), bought=True)
    assert "План" not in w.rows([op], 10)[0]
