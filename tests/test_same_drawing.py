"""A drawn wall seen by nine cameras of two requests, each with fine lines of its own: same_drawing.py must see that they quarrel, that a common drawing does not, and must not take a
small shift for another drawing. No net, no card."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "even"))
import same_drawing  # noqa: E402

W, H, F, FAR = 320, 240, 260.0, 5.0


def folder(at, kind, shift=0.0):
    """Nine cameras side by side before a wall. ``kind(i)``: which drawing camera i shows; ``shift``: every second one is off by so many pixels."""
    frames, views = [], []
    for d in ("images", "depth"):
        (at / d).mkdir(parents=True)
    noise = [np.random.default_rng(k).normal(size=(400, 700)) for k in range(9)]
    v, u = np.mgrid[0:H, 0:W] + 0.5
    for i in range(9):
        x, y = (u + shift * (i % 2) - W / 2) / F * FAR + 0.45 * i, -(v - H / 2) / F * FAR
        n = noise[kind(i)][((y + 6) * 26).astype(int) % 400, ((x + 6) * 26).astype(int) % 700]
        a = 0.5 + 0.06 * n
        Image.fromarray((np.stack([a] * 3, -1).clip(0, 1) * 255 + 0.5).astype(np.uint8)).save(at / f"images/v{i}.png")
        np.save(at / f"depth/v{i}.npy", np.full((H, W), FAR, np.float32))
        M = np.eye(4)
        M[0, 3] = 0.45 * i
        frames.append(dict(file_path=f"images/v{i}.png", depth_file_path=f"depth/v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"images/v{i}.png", walk=i == 0, request=1 + i % 2))
    (at / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (at / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    return at


def test_other_lines_quarrel_and_common_ones_do_not(tmp_path, capsys):
    own, one = folder(tmp_path / "own", lambda i: i % 2), folder(tmp_path / "one", lambda i: 0, shift=1.0)
    assert same_drawing.main([str(own), str(one), "--own-depth", "--pairs", "24", "--json", str(tmp_path / "r.json")]) == 0
    R = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    inside, between = ([x for x in R if x["one_request"] is k] for k in (True, False))
    assert len(inside) > 3 and len(between) > 3
    assert np.median([x["alike"][0] for x in inside]) > 0.8 and np.median([x["alike"][0] for x in between]) < 0.15
    assert min(x["alike"][1] for x in R) > 0.8                  # one pixel aside is not another drawing
    assert "It agrees better." in capsys.readouterr().out


def test_a_step_that_spoils_the_drawing_is_refused(tmp_path, capsys):
    one, own = folder(tmp_path / "before", lambda i: 0), folder(tmp_path / "after", lambda i: i)
    assert same_drawing.main([str(one), str(own), "--own-depth", "--pairs", "12"]) == 0
    assert "train on before" in capsys.readouterr().out


def test_the_depth_has_to_be_named_and_the_folders_must_match(tmp_path):
    a = folder(tmp_path / "a", lambda i: 0)
    with pytest.raises(SystemExit):
        same_drawing.main([str(a)])
    b = folder(tmp_path / "b", lambda i: 0)
    t = json.loads((b / "transforms.json").read_text(encoding="utf-8"))
    (b / "transforms.json").write_text(json.dumps(dict(frames=t["frames"][:5])), encoding="utf-8")
    with pytest.raises(SystemExit):
        same_drawing.main([str(a), str(b), "--own-depth"])
