"""The far water of a sunken place is its sky, a pond and a wall are not (scripts/scene/sky/far_water.py). A drawn place, turned and scaled; no net, no card needed."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("torch")
S = Path(__file__).resolve().parents[1] / "scripts" / "scene"
sys.path[:0] = [str(S / "sky"), str(S / "even")]
import far_water  # noqa: E402
import mark_surfaces  # noqa: E402

W, H, F = 320, 240, 200.0
AT = (0.0, 0.5, 1.0, 1.5, 2.0)


def view(i):
    """Depth and what stands there: 1 the ground, 2 a pond in it, 3 a wall five units ahead on the left, 0 the deep."""
    v, u = np.mgrid[0:H, 0:W] + 0.5
    dx, dy = (u - W / 2) / F, -(v - H / 2) / F
    z = np.where(dy < -0.02, -1.0 / np.minimum(dy, -1e-6), 0)
    kind = np.where((z > 0) & (z < 12), 1, 0)
    x = dx * z + AT[i]
    kind[(kind == 1) & (np.abs(x - 1.2) < 0.9) & (z < 4)] = 2
    wall = (dx * 5 + AT[i] < 0.4) & (dy * 5 < 1.5) & ((z == 0) | (z > 5))
    return np.where(wall, 5.0, np.where(kind == 0, 0, z)).astype(np.float32), np.where(wall, 3, kind)


def place(folder, turn, size, wrong=1):
    """Five pictures. The first is the person's own: its depth of the deep is an invented wall, as such tools give it. Picture ``wrong`` has the wall marked as water."""
    q = np.eye(4)
    q[:3, :3] = np.linalg.qr(np.random.default_rng(turn).normal(size=(3, 3)))[0]
    q[:3, :3] *= np.sign(np.linalg.det(q[:3, :3]))
    for d in ("images", "depth", "marks/sky", "marks/not_solid_seen"):
        (folder / d).mkdir(parents=True)
    frames, notes, kinds = [], [], []
    for i in range(5):
        z, kind = view(i)
        kinds.append(kind)
        water = (kind == 0) | (kind == 2) | ((kind == 3) & (i == wrong))
        if i == 0:
            z = np.where(kind == 0, 7.0, z).astype(np.float32)
        M = np.eye(4)
        M[0, 3] = AT[i]
        M = q @ M
        M[:3, 3] *= size
        Image.fromarray(np.full((H, W, 3), 90, np.uint8)).save(folder / f"images/v{i}.png")
        np.save(folder / f"depth/v{i}.npy", z * size)
        Image.fromarray((water * 255).astype(np.uint8)).save(folder / f"marks/not_solid_seen/v{i}.png")
        Image.fromarray(np.zeros((H, W), np.uint8)).save(folder / f"marks/sky/v{i}.png")
        frames.append(dict(file_path=f"images/v{i}.png", depth_file_path=f"depth/v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        notes.append(dict(file=f"images/v{i}.png", walk=i == 0, **({} if i == 0 else {"request": 1})))
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=notes)), encoding="utf-8")
    return kinds


@pytest.mark.parametrize("turn, size", [(1, 1.0), (2, 30.0), (3, 0.03)])
def test_the_deep_is_sky_and_the_pond_is_not(tmp_path, turn, size, capsys):
    kinds = place(tmp_path / "scene", turn, size)
    marks = tmp_path / "scene/marks"
    assert far_water.main([str(tmp_path / "scene"), "--marks", str(marks), "--out", str(tmp_path / "far"), "--sheet", str(tmp_path / "s.jpg")]) == 0
    assert "stays water" in capsys.readouterr().out and (tmp_path / "s.jpg").is_file()
    for i, kind in enumerate(kinds):
        got = np.asarray(Image.open(tmp_path / f"far/v{i}.png")) > 127
        assert got[kind == 0].mean() > 0.9, i                   # also where the own photo has an invented depth
        assert got[kind == 2].mean() < 0.1, i                   # the pond stays water
        assert got[kind == 3].mean() < 0.1, i                   # and the wall that one picture took for water stays a wall
        assert not got[kind == 1].any(), i


def test_the_marks_tell_when_the_step_is_needed(tmp_path, capsys):
    place(tmp_path / "scene", 1, 1.0)
    F_ = mark_surfaces.even.pictures(tmp_path / "scene")[1]
    assert mark_surfaces.deep(tmp_path / "scene", F_, tmp_path / "scene/marks/not_solid_seen") > 0.2
    for i in range(5):                                          # a room with a pond: every water has a depth
        z, kind = view(i)
        Image.fromarray(((kind == 2) * 255).astype(np.uint8)).save(tmp_path / f"scene/marks/not_solid_seen/v{i}.png")
    assert mark_surfaces.deep(tmp_path / "scene", F_, tmp_path / "scene/marks/not_solid_seen") < 0.01


def test_marks_that_are_not_there(tmp_path):
    place(tmp_path / "scene", 1, 1.0)
    with pytest.raises(SystemExit):
        far_water.main([str(tmp_path / "scene"), "--marks", str(tmp_path / "scene/images"), "--out", str(tmp_path / "far")])
