"""A made-up room, exact pictures and depth: the start for the training has to stand on its walls, and only what hangs in the way of the new pictures may go. No card."""
from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image

from gigasplat.geometry.ply import read_ply, write_ply
from gigasplat.geometry.splats import Splats
from scene_worlds import HI, LO, axes, shoot, tool

W, H, TURNS = 160, 90, (0, 60, 120, 180, 240, 300)


@pytest.fixture(scope="module")
def room(tmp_path_factory):
    at, frames, views = tmp_path_factory.mktemp("room"), [], []
    for i, turn in enumerate(TURNS):
        rgb, z = shoot(1.0, 1.6, 1.0, turn)[:2]
        Image.fromarray(np.asarray(rgb, np.uint8)).save(at / f"v{i}.png")
        np.save(at / f"v{i}.npy", z.astype(np.float32))
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = axes(turn), (1.0, 1.6, 1.0)
        frames.append(dict(file_path=f"v{i}.png", depth_file_path=f"v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=W / 2, fl_y=W / 2, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"v{i}.png", request=1 if i < 3 else 2))
    (at / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (at / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    return at


def splats(X, size=0.05, solid=3.0):
    n = len(X)
    return Splats(pos=np.array(X, np.float32), log_scale=np.full((n, 3), np.log(size), np.float32), quat=np.tile(np.float32([1, 0, 0, 0]), (n, 1)),
                  logit_opacity=np.full(n, solid, np.float32), f_dc=np.zeros((n, 3), np.float32), f_rest=np.zeros((n, 0), np.float32))


def test_the_splats_lie_flat_on_the_walls_one_a_cell(room, tmp_path):
    out = tmp_path / "start.ply"
    assert tool("start_points").main([str(room), "--out", str(out), "--cell", "0.2"]) == 0
    s = read_ply(out)
    off = np.concatenate([abs(s.pos - LO), abs(s.pos - HI)], 1)          # how far from each of the six walls
    wall = off.min(1) < 1e-3
    assert len(s) > 1000 and wall.mean() > 0.95                           # the rest is the pole
    w, x, y, z = s.quat[wall].T
    side = np.stack([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)], 1)
    assert (abs(side[np.arange(len(side)), off[wall].argmin(1) % 3]) > 0.99).mean() > 0.9     # the rest lies in the folds between two walls
    assert (s.log_scale[:, 2] < s.log_scale[:, 0]).all()                  # the third axis is the thin one
    assert len(np.unique(np.floor((s.pos - s.pos.min(0)) / 0.2), axis=0)) > 0.9 * len(s)


def test_only_the_new_requests_count(room, tmp_path):
    out = tmp_path / "start.ply"
    tool("start_points").main([str(room), "--out", str(out), "--requests", "2"])
    d = (read_ply(out).pos - np.float32([1.0, 1.6, 1.0])) @ axes(60)[:, 2]    # behind the camera that looks to 60 degrees is where request 2 looks
    assert (d > 0).mean() > 0.6
    assert len(tool("start_points").start(str(room), str(out), most=900)) <= 900
    with pytest.raises(SystemExit):
        tool("start_points").main([str(room), "--out", str(out), "--requests", "7"])


def test_what_hangs_in_the_way_goes_and_the_rest_stays(room, tmp_path):
    base, out = tmp_path / "base.ply", tmp_path / "start.ply"
    ahead = lambda turn, far: np.array([1.0, 1.6, 1.0]) - axes(turn)[:, 2] * far                                      # noqa: E731
    wall = [[LO[0], 1.5, 0.5], [LO[0], 2.0, 1.5]]                         # on the left wall, which request 2 sees
    write_ply(base, Splats(**{k: np.concatenate([getattr(a, k) for a in (splats([ahead(240, 1.5)]), splats([ahead(60, 1.5)]), splats(wall), splats([[-9.0, 1.5, 1.0]]), splats([ahead(150, 2.0)], size=1.2, solid=-2.0))])
                              for k in ("pos", "log_scale", "quat", "logit_opacity", "f_dc", "f_rest")}))
    new = tool("start_points").start(str(room), str(out), [2], base=str(base), times=3)
    has = lambda x: bool((np.linalg.norm(new.pos - np.float32(x), axis=1) < 1e-4).any())                              # noqa: E731
    assert not has(ahead(240, 1.5))                                       # a new picture looks through it
    assert has(ahead(60, 1.5))                                            # only an old picture looks there: not ours to judge
    assert all(has(x) for x in wall) and has([-9.0, 1.5, 1.0])            # on the wall, and behind it
    assert not (np.linalg.norm(new.pos[4:] - np.float32(wall[0]), axis=1) < 0.09).any()     # the old surface keeps its place, no second one is laid on it
    assert not has(ahead(150, 2.0))                                       # a large thin cloud whose middle stands beside the new pictures
    top = json.loads((room / "transforms_times.json").read_text(encoding="utf-8"))
    assert sorted(f["file_path"] for f in top["frames"]).count("v4.png") == 3 and len(top["frames"]) == 12
