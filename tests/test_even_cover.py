"""A made-up hall whose pictures all look to one end: the plan has to look where they did not, stand where a person can stand, and be the same in a hall 25 times larger. No card."""
from __future__ import annotations

import json
import sys

import numpy as np

from scene_worlds import HI, LO, ROOT, axes
from test_walk_behind import hall

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "growth"))
import even_cover  # noqa: E402


def one_sided(at, size=1.0):
    """The same hall, but no picture of the last three places on the walk looks to the right (+x)."""
    hall(at, size)
    for name, key in (("transforms.json", "file_path"), ("views.json", "file")):
        t = json.loads((at / name).read_text(encoding="utf-8"))
        t["frames"] = [f for f in t["frames"] if int(f[key][1:-4]) < 12 or int(f[key][1:-4]) % 4 != RIGHT]
        (at / name).write_text(json.dumps(t), encoding="utf-8")
    return at


RIGHT = max(range(4), key=lambda i: -axes((-90, 0, 90, 180)[i], -10)[0, 2])        # which of the four looks of a place goes to +x


def cameras(res):
    return np.array([v["c2w_world"] for g in res["groups"] for v in g["views"]])


def test_the_new_cameras_bring_what_is_missing(tmp_path, capsys):
    res = even_cover.run(one_sided(tmp_path / "hall"), tmp_path / "plan", requests=2, eye=1.5, within=5.0)
    said = capsys.readouterr().out
    known = [int(line.split(":")[1].split("%")[0]) for line in said.splitlines() if line.startswith("  request")]
    first = int(said.split("looks: ")[1].split("%")[0])
    assert first < known[0] <= known[-1] and known[0] - first >= known[-1] - known[0]     # each request brings less than the one before
    M = cameras(res)
    x, y, z = M[:, :3, 3].T
    assert 0 < len(M) <= 64 and (M[:, :3, 3] > LO).all() and (M[:, :3, 3] < HI).all() and (y > 0.8).all() and (y < 2.4).all()       # inside the hall, eyes over the floor
    assert (M[:, 1, 1] > 0.9).all() and np.allclose(np.linalg.det(M[:, :3, :3]), 1)
    assert (tmp_path / "plan" / "map.jpg").is_file() and all(len(g["views"]) <= 32 for g in res["groups"])


def test_without_a_number_of_requests_it_only_measures(tmp_path):
    assert even_cover.run(one_sided(tmp_path / "hall"), tmp_path / "plan", eye=1.5, within=5.0) is None
    assert not (tmp_path / "plan" / "growth.json").exists()


def test_no_length_of_one_scene_is_in_it(tmp_path):
    a = cameras(even_cover.run(one_sided(tmp_path / "small"), tmp_path / "p1", requests=1, eye=1.5, within=5.0))
    b = cameras(even_cover.run(one_sided(tmp_path / "large", 25.0), tmp_path / "p2", requests=1, eye=37.5, within=125.0))
    a, b = a[np.lexsort(a[:, :3, 3].round(2).T)], b[np.lexsort((b[:, :3, 3] / 25).round(2).T)]
    near = np.linalg.norm(a[:, None, :3, 3] * 25 - b[None, :, :3, 3], axis=-1).min(1) < 12
    assert len(a) == len(b) and near.mean() > 0.8


def test_a_stray_point_is_no_wall_for_the_plan(tmp_path):
    F, D = even_cover.frames(hall(tmp_path / "hall"))
    X = even_cover.points(F, D)
    eye = np.array(F[0]["M"])[:3, 3]
    stray = eye + (X[:200] - eye) * 0.4                                             # hangs before the wall that the first picture sees
    left = even_cover.confirmed(np.concatenate([X, stray]).astype(np.float32), F, D)
    assert len(left) >= 0.97 * len(X)                                               # the hall itself stays
    near = np.linalg.norm(left[:, None] - stray[None, ::10].astype(np.float32), axis=-1).min(0)
    assert (near > 1e-3).all()
