"""A drawn wall that stands in a floor of water, seen by three cameras: carry_drawing.py must bring the lines of the person's own photo to the wall in all pictures and leave the
water alone; vote_marks.py must see through one wrong mark; the network is fetched only with the right SHA-256 and not at all when it is switched off. No net, no card needed."""
from __future__ import annotations

import hashlib
import io as bytes_io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "even"))
import carry_drawing  # noqa: E402
import get_recogniser  # noqa: E402
import mark_surfaces  # noqa: E402
import vote_marks  # noqa: E402

W, H, F = 320, 240, 200.0
FLOOR = -1.0                                                    # the water stands one unit under the cameras, the wall five units before them
AT = (0.0, 0.7, 1.4)


def lines(x, y, kind):
    """Large lines all requests agree on, and the fine ones each draws its own way."""
    large = 0.45 + 0.12 * np.sin(1.1 * x) * np.cos(0.9 * y)
    turn = {0: (45.0, 13.0), 1: (-16.0, 42.0), 2: (29.0, -34.0)}[kind]
    return large + 0.07 * np.sign(np.sin(turn[0] * x + turn[1] * y))


def view(i, kind):
    v, u = np.mgrid[0:H, 0:W] + 0.5
    dx, dy = (u - W / 2) / F, -(v - H / 2) / F
    wall = dy * 5 > FLOOR
    z = np.where(wall, 5.0, FLOOR / np.minimum(dy, -1e-6))
    x, y = dx * z + AT[i], dy * z
    water = 0.35 + 0.1 * np.sin(9 * x + 0.8 * kind) * np.cos(7 * z + 0.4 * kind)              # the reflection moves a little from camera to camera
    a = np.where(wall, lines(x, y, kind), water)
    return np.stack([a, a * 0.9 + 0.03, a * 0.8 + 0.05], -1), z.astype(np.float32), wall


@pytest.fixture()
def scene(tmp_path):
    folder, frames, views = tmp_path / "scene", [], []
    for d in ("images", "depth", "masks", "marks"):
        (folder / d).mkdir(parents=True)
    for i in range(3):
        x, z, wall = view(i, i)
        Image.fromarray((x * 255 + 0.5).astype(np.uint8)).save(folder / f"images/v{i}.png")
        np.save(folder / f"depth/v{i}.npy", z)
        Image.fromarray((~wall * 255).astype(np.uint8)).save(folder / f"marks/v{i}.png")
        old = np.full((H, W), 255, np.uint8)
        old[40:80, 100:200] = 0                                 # vote.py had closed a piece: its drawing was another one
        Image.fromarray(old).save(folder / f"masks/v{i}.png")
        M = np.eye(4)
        M[0, 3] = AT[i]
        frames.append(dict(file_path=f"images/v{i}.png", depth_file_path=f"depth/v{i}.npy", mask_path=f"masks/v{i}.png", transform_matrix=M.tolist(),
                           w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"images/v{i}.png", walk=i == 0))
    frames.append(dict(frames[2]))                              # a picture that is in the scene twice
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    return folder


def read(p):
    return np.asarray(Image.open(p).convert("RGB"), float) / 255


def test_the_first_drawing_is_on_the_wall_and_the_water_is_untouched(scene, tmp_path):
    out = tmp_path / "one"
    assert carry_drawing.main([str(scene), "--own-depth", "--out", str(out), "--marks", str(scene / "marks"), "--sheet", str(tmp_path / "sheet.jpg")]) == 0
    frames = json.loads((out / "transforms.json").read_text(encoding="utf-8"))["frames"]
    assert [f["file_path"] for f in frames] == ["images/v0.png", "images_one/v1.jpg", "images_one/v2.jpg", "images_one/v2.jpg"]
    assert (out / "images/v0.png").read_bytes() == (scene / "images/v0.png").read_bytes()    # the person's own picture is never touched
    assert (tmp_path / "sheet.jpg").is_file()
    v, u = np.mgrid[0:H, 0:W] + 0.5
    for i in (1, 2):
        new, old, led = read(out / f"images_one/v{i}.jpg"), read(scene / f"images/v{i}.png"), np.asarray(Image.open(out / f"drawn/v{i}.png")) > 0
        _, _, wall = view(i, i)
        first = view(i, 0)[0]                                   # the wall as the first photo would show it from here
        seen_by_first = wall & ((u - W / 2) / F * 5 + AT[i] < (W / 2 - 6) / F * 5) & ((u - W / 2) / F * 5 + AT[i] > -(W / 2 - 6) / F * 5)
        inside = seen_by_first & (v > 8) & (v < 140)
        assert led[inside].mean() > 0.9
        k = inside & led
        assert abs(new - first)[k].mean() < 0.35 * abs(old - first)[k].mean(), i
        water = ~wall & (v > 170)
        assert not led[water].any() and abs(new - old)[water].mean() < 0.012             # only the JPEG
        mask = np.asarray(Image.open(out / frames[i]["mask_path"]))
        closed = np.zeros((H, W), bool)
        closed[40:80, 100:200] = True
        assert (mask[closed & led] == 255).all() and mask[~closed].min() == 255
    # started again, it finds everything done; other settings are refused instead of mixed
    stamp = (out / "images_one/v1.jpg").stat().st_mtime_ns
    assert carry_drawing.main([str(scene), "--own-depth", "--out", str(out), "--marks", str(scene / "marks")]) == 0
    assert (out / "images_one/v1.jpg").stat().st_mtime_ns == stamp
    with pytest.raises(SystemExit):
        carry_drawing.main([str(scene), "--own-depth", "--out", str(out)])
    # the depth of a generator is not exact: which depth is meant has to be said
    with pytest.raises(SystemExit):
        carry_drawing.main([str(scene), "--out", str(tmp_path / "other")])


def test_without_marks_the_water_gets_a_foreign_reflection(scene, tmp_path, capsys):
    """The control: the marks are what protects the water."""
    out = tmp_path / "blind"
    assert carry_drawing.main([str(scene), "--own-depth", "--out", str(out)]) == 0
    assert "no --marks" in capsys.readouterr().out
    led = np.asarray(Image.open(out / "drawn/v1.png")) > 0
    assert led[~view(1, 1)[2]].mean() > 0.3


@pytest.mark.parametrize("same", [True, False])
def test_a_far_picture_changes_a_near_one_only_when_both_drew_the_same_shapes(tmp_path, same):
    """The photo sees the wall from 5 units, the added picture from 1.5. Other shapes there: the near picture stays as it is, instead of two ferns laid through each other."""
    folder, frames, views = tmp_path / "scene", [], []
    for d in ("images", "depth"):
        (folder / d).mkdir(parents=True)
    v, u = np.mgrid[0:H, 0:W] + 0.5
    for i, z in enumerate((5.0, 1.5)):
        x, y, turn = (u - W / 2) / F * z, -(v - H / 2) / F * z, 0.0 if same or i == 0 else 1.6
        shapes = 0.1 * np.sin(24 * (x * np.cos(turn) + y * np.sin(turn)))
        a = 0.45 + (0.05 if i else 0) + shapes + (0.05 * np.sign(np.sin(150 * x + 90 * y)) if i else 0)        # the near one is lighter and has lines the far one cannot show
        Image.fromarray((np.stack([a] * 3, -1) * 255 + 0.5).astype(np.uint8)).save(folder / f"images/v{i}.png")
        np.save(folder / f"depth/v{i}.npy", np.full((H, W), z, np.float32))
        M = np.eye(4)
        M[2, 3] = z
        frames.append(dict(file_path=f"images/v{i}.png", depth_file_path=f"depth/v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"images/v{i}.png", walk=i == 0))
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    assert carry_drawing.main([str(folder), "--own-depth", "--out", str(tmp_path / "one")]) == 0
    led = np.asarray(Image.open(tmp_path / "one/drawn/v1.png"))[20:-20, 20:-20] > 0
    new, old = (read(p)[20:-20, 20:-20].mean(-1) for p in (tmp_path / "one/images_one/v1.jpg", folder / "images/v1.png"))
    if same:
        assert led.mean() > 0.9 and old.mean() - new.mean() > 0.035                 # the light of the photo has come
        assert new.std() > 0.9 * old.std()                                          # and the fine lines are still there
    else:
        assert led.mean() < 0.1 and abs(new - old).mean() < 0.012


def test_leaves_of_another_drawing_do_not_get_onto_the_wall(tmp_path):
    """Both see the same pale wall from the same distance. The photo has a climbing plant on its left half, the added picture has none: there the wall stays clean, on the right half the
    plaster of the photo is taken over."""
    folder, frames, views = tmp_path / "scene", [], []
    for d in ("images", "depth"):
        (folder / d).mkdir(parents=True)
    v, u = np.mgrid[0:H, 0:W] + 0.5
    for i, at in enumerate((0.0, 0.3)):
        x, y = (u - W / 2) / F * 5 + at, -(v - H / 2) / F * 5
        a = np.stack([0.74 + 0.03 * np.sign(np.sin((45 - 80 * i) * x + (13 + 30 * i) * y))] * 3, -1)
        if i == 0:
            a[(np.sin(9 * x) * np.sin(9 * y) > 0.35) & (x < 0)] = (0.2, 0.42, 0.15)
        Image.fromarray((a * 255 + 0.5).astype(np.uint8)).save(folder / f"images/v{i}.png")
        np.save(folder / f"depth/v{i}.npy", np.full((H, W), 5, np.float32))
        M = np.eye(4)
        M[0, 3] = at
        frames.append(dict(file_path=f"images/v{i}.png", depth_file_path=f"depth/v{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"images/v{i}.png", walk=i == 0))
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    assert carry_drawing.main([str(folder), "--own-depth", "--out", str(tmp_path / "one")]) == 0
    new, led = read(tmp_path / "one/images_one/v1.jpg"), np.asarray(Image.open(tmp_path / "one/drawn/v1.png")) > 0
    left, right = np.s_[20:-20, 20:130], np.s_[20:-20, 180:-30]
    assert (new[left][..., 0] < 0.5).mean() < 0.01 and led[right].mean() > 0.9


def test_the_vote_gives_four_right_marks_of_five(tmp_path):
    """Five pictures of a wall with a mirror. One forgot the mirror and named another place instead."""
    folder, marks, frames, views = tmp_path / "scene", tmp_path / "marks", [], []
    for d in (folder / "images", folder / "depth", marks):
        d.mkdir(parents=True)
    v, u = np.mgrid[0:H, 0:W] + 0.5
    true = []
    for i in range(5):
        x, y = (u - W / 2) / F * 5 + 0.3 * i, -(v - H / 2) / F * 5
        mirror, wrong = (abs(x - 0.6) < 0.8) & (abs(y) < 0.9), (abs(x + 1.6) < 0.5) & (abs(y - 1.5) < 0.5)
        true.append(mirror)
        Image.fromarray(np.full((H, W, 3), 128, np.uint8)).save(folder / f"images/m{i}.png")
        Image.fromarray(((wrong if i == 2 else mirror) * 255).astype(np.uint8)).resize((W // 2, H // 2)).save(marks / f"m{i}.png")
        np.save(folder / f"depth/m{i}.npy", np.full((H, W), 5.0, np.float32))
        M = np.eye(4)
        M[0, 3] = 0.3 * i
        frames.append(dict(file_path=f"images/m{i}.png", depth_file_path=f"depth/m{i}.npy", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        views.append(dict(file=f"images/m{i}.png", walk=i == 0))
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
    assert vote_marks.main([str(folder), str(marks), "--out", str(tmp_path / "voted")]) == 0
    for i in range(5):
        got = np.asarray(Image.open(tmp_path / f"voted/m{i}.png").resize((W, H))) > 127
        assert (got & true[i]).sum() / (got | true[i]).sum() > 0.9, i
    # the same by mark_surfaces.py, for a person who has marks and leaves the network out
    assert mark_surfaces.main([str(folder), "--out", str(tmp_path / "all"), "--by-own-marks", str(marks), "--sheet", str(tmp_path / "s.jpg")]) == 0
    assert (tmp_path / "all/not_solid/m2.png").read_bytes() == (tmp_path / "voted/m2.png").read_bytes()
    assert carry_drawing.mark_folders([tmp_path / "all"]) == [tmp_path / "all" / "not_solid"]


def test_the_network_is_fetched_only_when_it_is_the_right_one(tmp_path, monkeypatch, scene, capsys):
    good = hashlib.sha256(b"weights").hexdigest()
    get_recogniser.fetch(bytes_io.BytesIO(b"weights"), good, tmp_path / "a/model.bin")
    assert (tmp_path / "a/model.bin").read_bytes() == b"weights"
    with pytest.raises(SystemExit, match="SHA-256"):
        get_recogniser.fetch(bytes_io.BytesIO(b"others"), good, tmp_path / "b/model.bin")
    assert not any((tmp_path / "b").iterdir())
    assert all(len(s) == 64 for s in get_recogniser.FILES.values()) and len(get_recogniser.VERSION) == 40 and all("==" in p for p in get_recogniser.PACKAGES)
    monkeypatch.setenv("GIGASPLAT_MODELS", str(tmp_path / "none"))
    with pytest.raises(SystemExit):
        mark_surfaces.main([str(scene), "--out", str(tmp_path / "m")])
    assert "get_recogniser.py" in capsys.readouterr().err
    monkeypatch.setenv("GIGASPLAT_MARKS", "off")
    monkeypatch.setattr(get_recogniser.urllib.request, "urlopen", lambda *a: pytest.fail("the net was asked although the step is off"))
    assert get_recogniser.main() == 0
    with pytest.raises(SystemExit):
        mark_surfaces.main([str(scene), "--out", str(tmp_path / "m")])
    assert "--by-own-marks" in capsys.readouterr().err
