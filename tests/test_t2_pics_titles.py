"""N1n: the titles of sphere_top.png / end_top.png count the views DRAWN (after the trim), and the long end title is
wrapped to fit the picture."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import t2_run  # noqa: E402


def _scene():
    views = [{"order": 1, "node": "N0", "id": "a"}]
    V = []
    for i in range(17):                                   # 17 sphere views at the photo station, 5 end views
        V.append({"order": 2 + i, "node": "N0", "dir": f"S{i}", "id": f"s{i}"})
    for i in range(5):
        V.append({"order": 30 + i, "node": "N9", "dir": f"E{i}", "id": f"e{i}"})
    t = {"photo_pose": {"position": [0, 0, 0]}, "views": views + V,
         "viewer": {"walk": {"w15": {"mode": "sphere", "views": 19, "camera_m": [0.5, 1.0], "w9_station0_sphere": 0.9},
                             "w21": {"station": [1, 1, 0], "camera_m": [0.5], "w9_end_before": 0.4,
                                     "last_request": {"targets": 12, "his_context": 11}}}},
         "w9": {"shares": [0.9, 0.95]}}
    n = len(V)
    Vc = np.zeros((n, 3))
    Vf = np.tile([1.0, 0, 0], (n, 1))
    return t, V, Vc, Vf


def test_titles_count_the_drawn_views(monkeypatch, tmp_path):
    t, V, Vc, Vf = _scene()
    seen = {}

    def fake_close_top(P, C, Hc, Hf, Vc_, Vf_, sph, p0, title, path, plt, half, label, star):
        seen[Path(path).name] = (title, int(sph.sum()))

    monkeypatch.setattr(t2_run, "close_top", fake_close_top)
    t2_run.sphere_top(t, None, None, None, None, V, Vc, Vf, tmp_path, None)
    t2_run.end_top(t, None, None, None, None, V, Vc, Vf, tmp_path, None)
    title, drawn = seen["sphere_top.png"]
    assert drawn == 17 and "кадров 17" in title and "кадров 19" not in title
    title, drawn = seen["end_top.png"]
    assert drawn == 5 and "кадров 5 ·" in title
    assert max(len(x) for x in title.split("\n")) <= 90      # wrapped to fit a 9 inch picture
