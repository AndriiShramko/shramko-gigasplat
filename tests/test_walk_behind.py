"""A made-up hall with a row of pillars: the plan has to go in from the open side, walk behind the pillars, and be the same plan in a hall 25 times larger. No card."""
from __future__ import annotations

import json
import sys

import numpy as np
import pytest
from PIL import Image

from scene_worlds import ROOT, axes, shoot

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "growth"))
import walk_behind  # noqa: E402

PILLARS = tuple((np.array([-3.2, 0.0, z - 0.2]), np.array([-2.8, 4.0, z + 0.2]), (200, 200, 200)) for z in (-5.0, -3.0, -1.0, 1.0, 3.0, 5.0))


def hall(at, size=1.0):
    """The walk goes along the middle of the hall, z from 5 to -5; the passage lies between the pillars (x -3) and the left wall (x -6)."""
    at.mkdir()
    frames, views = [], []
    for i, (z, turn) in enumerate([(z, t) for z in (5.0, 2.5, 0.0, -2.5, -5.0) for t in (-90, 0, 90, 180)]):
        rgb, d = shoot(0.0, 1.6, z, turn, up=-10, boxes=PILLARS)[:2]
        Image.fromarray(np.asarray(rgb, np.uint8)).save(at / f"v{i}.png")
        np.save(at / f"v{i}.npy", (d * size).astype(np.float32))
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = axes(turn, -10), np.array([0.0, 1.6, z]) * size
        frames.append(dict(file_path=f"v{i}.png", depth_file_path=f"v{i}.npy", transform_matrix=M.tolist(), w=160, h=90, fl_x=80.0, fl_y=80.0, cx=80.0, cy=45.0))
        views.append(dict(file=f"v{i}.png", request=1, walk=True))
    (at / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (at / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    return at


def cameras(res):
    return [(v["what"], np.array(v["c2w_world"])) for g in res["groups"] for v in g["views"]]


def test_it_goes_in_from_the_open_side_and_walks_behind_the_pillars(tmp_path):
    scene, out = hall(tmp_path / "hall"), tmp_path / "plan"
    assert walk_behind.run(scene, out) is None                             # first only the map
    assert (out / "map.jpg").is_file() and not (out / "growth.json").exists()
    res = walk_behind.run(scene, out, [(-4.5, -4.5), (-4.5, 4.5)], "left", eye=1.5)      # the level frame: x to the right, y along the walk (-z)
    C = cameras(res)
    assert {w for w, _ in C} == {"in", "on", "wall", "columns", "back"}
    assert C[0][0] == "in" and C[0][1][0, 3] > -2.8                        # it starts in the open hall
    for w, M in C:
        x, y, z = M[:3, 3]
        ahead = -M[:3, 2]
        assert abs(np.linalg.det(M[:3, :3]) - 1) < 1e-6 and abs(M[1, 0]) < 1e-6 and M[1, 1] > 0.8        # level, not rolled, not on its head
        assert w == "in" or (-6 < x < -3.2 and 1.2 < y < 1.8)              # behind the pillars, eyes over the floor
        assert {"wall": ahead[0] < -0.8, "columns": ahead[0] > 0.8, "on": ahead[2] < -0.8, "back": ahead[2] > 0.8, "in": True}[w]
    files = sorted(out.glob("request-*-cameras.json"))
    assert len(files) == len(res["groups"]) and all(len(json.loads(f.read_text(encoding="utf-8"))) <= 32 for f in files)


def test_a_long_way_is_cut_and_the_wall_may_lie_on_the_other_side(tmp_path):
    res = walk_behind.run(hall(tmp_path / "hall"), tmp_path / "plan", [(-4.5, 4.5), (-4.5, -4.5)], "right", eye=0.3)
    assert len(res["groups"]) > 1 and max(len(g["views"]) for g in res["groups"]) <= 32
    assert all(g["views"][0]["what"] == "in" for g in res["groups"])       # each request finds its own way in
    assert all((-M[:3, 2])[0] < -0.8 for w, M in cameras(res) if w == "wall")


def test_no_length_of_one_scene_is_in_it(tmp_path):
    a = walk_behind.run(hall(tmp_path / "small"), tmp_path / "p1", [(-4.5, -4), (-4.5, 4)])
    b = walk_behind.run(hall(tmp_path / "large", 25.0), tmp_path / "p2", [(-4.5 * 25, -4 * 25), (-4.5 * 25, 4 * 25)])
    for (w, M), (v, N) in zip(cameras(a), cameras(b), strict=True):
        assert w == v and np.allclose(M[:3, 3] * 25, N[:3, 3], atol=0.6) and np.allclose(M[:3, :3], N[:3, :3], atol=0.02)


def test_a_way_without_a_floor_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        walk_behind.run(hall(tmp_path / "hall"), tmp_path / "plan", [(60, 60), (60, 70)])
