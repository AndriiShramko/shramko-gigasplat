"""Pictures of one drawn scene, some painted lighter and paler by "requests": one_light.py must bring them back to the person's own photo."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("torch")
pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "even"))
one_light = pytest.importorskip("one_light")
import even_io  # noqa: E402

W, H, F = 320, 240, 200.0


def wall(x, y):
    """Colour of a wall at z = -5, dark and bright places, three colours that differ."""
    a = 0.42 + 0.22 * np.sin(1.3 * x) * np.cos(1.1 * y) + 0.13 * np.sin(2.9 * x + 1.7 * y)
    return np.stack([a, a * 0.8 + 0.05, a * 0.6 + 0.1], -1)


@pytest.fixture()
def scene(tmp_path):
    rng, frames, views, true = np.random.default_rng(0), [], [], {}
    (tmp_path / "images").mkdir()
    (tmp_path / "depth").mkdir()
    v, u = np.mgrid[0:H, 0:W] + 0.5
    for i in range(10):
        at = np.array([0.35 * i, 0.1 * (i % 3), 0.0])
        pic = wall((u - W / 2) / F * 5 + at[0], -(v - H / 2) / F * 5 + at[1])
        gain, shift = (1.0, 0.0) if i == 0 else (rng.uniform(0.75, 0.95), rng.uniform(0.03, 0.12))      # the haze of a request: paler and lighter
        true[i] = pic
        name = f"images/v{i}.png"
        Image.fromarray(((pic * gain + shift).clip(0, 1) * 255 + 0.5).astype(np.uint8)).save(tmp_path / name)
        np.save(tmp_path / "depth" / f"v{i}.npy", np.full((H, W), 5.0, np.float32))
        M = np.eye(4)
        M[:3, 3] = at
        frames.append(dict(file_path=name, depth_file_path=f"depth/v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=name, walk=i == 0))
    (tmp_path / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (tmp_path / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    return tmp_path, true


def test_the_light_of_the_photo_comes_back(scene, tmp_path):
    folder, true = scene
    out = tmp_path / "lit"
    assert one_light.main([str(folder), "--out", str(tmp_path / "light.json"), "--apply", str(out)]) == 0
    light = json.loads((tmp_path / "light.json").read_text(encoding="utf-8"))
    assert light["images/v0.png"] == {"gain": [1, 1, 1], "shift": [0, 0, 0]}                # the photo is never touched
    new = {f["file_path"] for f in json.loads((out / "transforms.json").read_text(encoding="utf-8"))["frames"]}
    before, after = [], []
    for i in range(1, 10):
        a = np.asarray(Image.open(folder / f"images/v{i}.png"), float) / 255
        assert f"images_lit/v{i}.jpg" in new
        b = np.asarray(Image.open(out / f"images_lit/v{i}.jpg"), float) / 255
        before.append(abs(a - true[i]).mean())
        after.append(abs(b - true[i]).mean())
    assert np.mean(after) < 0.25 * np.mean(before) and max(after) < 0.02, (before, after)


def test_dark_places_keep_their_drawing():
    """A shift that grows with the distance from the photos must not press a dark place to black."""
    G, B = one_light.no_black(np.full((1, 3), 1.2), np.full((1, 3), -0.15), low=0.055, high=0.16)
    assert abs((0.1 * G + B).mean() - 0.055) < 1e-9
    dark = np.linspace(0.02, 0.12, 6)[:, None] * np.ones(3)
    y = even_io.apply_light(dark.astype(np.float32), dict(gain=[1.2] * 3, shift=[-0.15] * 3)).mean(1)
    assert (np.diff(y) > 0).all() and y[0] > 0


def test_fog_is_not_the_light_of_a_request(tmp_path):
    """A wall beside a street, in fog. From each place one picture looks ahead and one back, all in the same light. The next place sees the wall from nearer and
    so with more contrast: that is the air. The looks back see it from as far as the place before, and the pictures must stay as they are."""
    (tmp_path / "images").mkdir()
    (tmp_path / "depth").mkdir()
    v, u = np.mgrid[0:H, 0:W] + 0.5
    ray = np.stack([(u - W / 2) / F, -(v - H / 2) / F, -np.ones((H, W))], -1)
    frames, views = [], []
    for x in (0.0, 4.0, 8.0, 12.0, 16.0):
        for turn in (-55, 55):                                                                                      # ahead is +x, the wall stands at z = -2
            c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
            M = np.eye(4)
            M[:3, :3], M[0, 3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]], x
            d = ray @ M[:3, :3].T
            far = np.where(d[..., 2] < -0.05, -2 / np.minimum(d[..., 2], -0.05), 60)                                  # the ray meets the wall there, or only fog
            clear = np.exp(-far * np.linalg.norm(ray, axis=-1) / 7)[..., None]
            pic = wall(x + far * d[..., 0], far * d[..., 1]) * clear + np.array([0.1, 0.2, 0.3]) * (1 - clear)
            name = f"v{len(frames)}"
            Image.fromarray((pic.clip(0, 1) * 255 + 0.5).astype(np.uint8)).save(tmp_path / f"images/{name}.png")
            np.save(tmp_path / f"depth/{name}.npy", np.where(far < 25, far, np.nan).astype(np.float32))
            frames.append(dict(file_path=f"images/{name}.png", depth_file_path=f"depth/{name}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
            views.append(dict(file=f"images/{name}.png", walk=len(views) == 0))
    (tmp_path / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (tmp_path / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    _, light = one_light.fit_light(tmp_path)
    gain = np.array([np.mean(light[f["file_path"]]["gain"]) for f in frames])
    print("gains:", np.round(gain, 2))
    assert gain.min() > 0.75 and gain.max() < 1.3
