"""The fourth file of a finished scene (scripts/scene/levels/colmap_out.py) and its check (colmap_check.py), on the toy of tests/test_levels_card.py: no graphics card, no COLMAP."""
from __future__ import annotations

import io
import json
import shutil
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
import test_levels_card as toy  # noqa: E402
from test_levels_card import files, level_card, make_levels, processor  # noqa: E402, F401
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402

import colmap_check  # noqa: E402
import colmap_out  # noqa: E402

TURN = (-90.0, 20.0, 100.0)                                    # not its own opposite, as -90,0,180 is: a turn the wrong way round must be seen
SET = dict(points=200, per_picture=150, least=3, agree=0.03, cores=2)


@pytest.fixture(scope="module")
def ready(tmp_path_factory):
    """The toy with its turned scene. Pictures lie in two folders and are called alike there; two more pictures were held back, their cameras are in a list of their own."""
    at = tmp_path_factory.mktemp("toy")
    was = level_card.rasterization, level_card.DEVICE
    level_card.rasterization, level_card.DEVICE = toy.toy_drawing, "cpu"
    try:
        toy.make(at)
    finally:
        level_card.rasterization, level_card.DEVICE = was
    d = at / "data"
    F = json.loads((d / "transforms.json").read_text(encoding="utf-8"))["frames"]
    for i, f in enumerate(F):
        (d / f"r{i // 6}").mkdir(exist_ok=True)
        shutil.move(d / f"{i}.png", d / f"r{i // 6}" / f"{i % 6:03d}.png")
        f |= dict(file_path=f"r{i // 6}/{i % 6:03d}.png", name=f"r{i // 6}_{i % 6:02d}")
    (d / "transforms.json").write_text(json.dumps({"frames": F[:10]}), encoding="utf-8")
    (at / "home.json").write_text(json.dumps([dict(f, file_path=f"data/{f['file_path']}") for f in F[8:]]), encoding="utf-8")
    (at / "held.json").write_text(json.dumps({"r1_04": "a", "r1_05": "b"}), encoding="utf-8")
    s = read_ply(at / "best.ply")
    s.pos = (s.pos @ files.turning(TURN).T).astype(np.float32)
    R = torch.tensor(files.turning(TURN), dtype=torch.float32)
    s.quat = level_card.quaternion(R @ level_card.axes(torch.from_numpy(np.asarray(s.quat, np.float32)))).numpy()
    write_ply(at / "toy.ply", s)
    return at


def build(at, out, turn=TURN, **more):
    a = SimpleNamespace(**SET, turn=turn)
    F = colmap_out.gather(at / "data", at / "held.json", at / "home.json")
    colmap_out.build(at / "best.ply", F, out, "toy", turn, a, say=lambda *x: None)
    return colmap_check.check(out, at / "toy.ply", 2)


@pytest.fixture(scope="module")
def good(ready):
    """A right archive, made once."""
    was = level_card.rasterization, level_card.DEVICE
    level_card.rasterization, level_card.DEVICE = toy.toy_drawing, "cpu"
    try:
        bad, facts = build(ready, ready / "good.zip")
        assert bad == [], bad
        bad, seen = colmap_check.look(ready / "good.zip", ready / "toy.ply")
        assert bad == [], bad
    finally:
        level_card.rasterization, level_card.DEVICE = was
    return ready / "good.zip", facts


def tampered(src, out, change):
    """The archive with other content: ``change`` gets name -> bytes."""
    with zipfile.ZipFile(src) as z:
        c = {n: z.read(n) for n in z.namelist()}
    change(c)
    with zipfile.ZipFile(out, "w") as z:
        for n, b in c.items():
            z.writestr(n, b)
    return out


# --- what is in it -----------------------------------------------------------------------------------------------
def test_everything_is_in_it_once_and_under_its_own_name(good, ready):
    path, facts = good
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        cameras, images, points = colmap_check.read(z)
        assert sorted(n for n in names if n.startswith("images/")) == sorted(f"images/r{i // 6}_{i % 6:02d}.png" for i in range(12))      # 000.png to 005.png were there twice
        assert z.read("images/r1_03.png") == (ready / "data/r1/003.png").read_bytes()
        assert [n for n in names if n.startswith("masks/")] == ["masks/r0_00.png.png"]
        m = np.asarray(Image.open(io.BytesIO(z.read("masks/r0_00.png.png"))))
        assert set(np.unique(m)) == {0, 255} and (m == 0).sum() == 400
        assert z.read("test.txt").decode().split() == ["r1_04.png", "r1_05.png"] and "2 pictures that the scene was not trained on" in z.read("README.txt").decode()
        assert all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
    assert list(cameras.values()) == [(1, 48, 36, (38.0, 38.0, 24.0, 18.0))]
    assert 100 < len(points) <= SET["points"] and min(len(t) for _, t in points.values()) >= SET["least"] and max(len(i["ids"]) for i in images.values()) <= SET["per_picture"]
    assert float(facts.split("worst error ")[1].split()[0]) < 1e-6
    hidden = next(i for i in images.values() if i["name"] == "r0_00.png")["xy"]
    assert not ((hidden[:, 0] > 21) & (hidden[:, 0] < 39) & (hidden[:, 1] > 11) & (hidden[:, 1] < 29)).any()      # nothing is seen behind its mask


def test_a_picture_sees_no_point_behind_a_surface(ready):
    F = colmap_out.gather(ready / "data")
    s = level_card.load(ready / "best.ply", 4.0)
    X = s["means"][colmap_out.places(s, level_card.card([f["M"][:3, 3] / 4 for f in F]), 300, level_card)]
    eye = level_card.card(F[2]["M"][:3, 3] / 4)
    near, far = X, eye + (X - eye) * 1.3
    img, pt, z = colmap_out.watch(s, torch.cat([near, far]), F[2:3], 4.0, 0.03, 1, level_card)
    assert (pt < len(X)).sum() > 25 and (pt >= len(X)).sum() < 0.2 * (pt < len(X)).sum(), ((pt < len(X)).sum(), (pt >= len(X)).sum())


def test_points_lie_evenly_and_not_where_splats_are_dense():
    r = torch.Generator().manual_seed(4)
    x = torch.rand(6000, 3, generator=r) * torch.tensor([2.0, 0.01, 1])
    x[:5000, 0] = x[:5000, 0] * 0.5                            # five times as many splats on one half
    x[5500:, 0] += 100                                         # and some far away, looking a hundredth as large
    s = dict(means=x, turn=torch.randn(6000, 4, generator=r), size=torch.full((6000, 3), -5.0), solid=torch.full((6000,), 2.0), colour=torch.zeros(6000, 3))
    s["solid"][:200] = -2.0
    i = colmap_out.places(s, torch.tensor([[1.0, 0.5, 0.5]]), 400, level_card)
    left, right, far = ((x[i, 0] < 1).sum(), ((x[i, 0] > 1) & (x[i, 0] < 3)).sum(), (x[i, 0] > 50).sum())
    assert 340 < len(i) < 460 and 0.7 < left / right < 1.8 and far < 10 and int(i.min()) >= 200


def test_which_looks_are_kept():
    r = np.random.default_rng(1)
    img, pt = (x.ravel().astype(np.int32) for x in np.meshgrid(np.arange(20), np.arange(300), indexing="ij"))
    seen = r.random(len(pt)) < np.where(pt < 100, 0.25, 1.0)   # a hundred points that few pictures see
    img, pt = img[seen], pt[seen]
    n = np.bincount(pt)
    i, p = colmap_out.choose(img, pt, r.random(len(pt)).astype(np.float32), 300, 100, 3)
    assert np.bincount(i).max() <= 100 and np.bincount(p)[np.unique(p)].min() >= 3
    assert len(np.unique(p)) > 0.95 * (n >= 3).sum()           # without a rule the rare ones would be lost
    few = np.bincount(colmap_out.choose(img, pt, r.random(len(pt)).astype(np.float32), 300, 20, 3)[1])      # room for 400 looks: a point that is left with two goes
    assert few[few > 0].min() >= 3 and len(few[few > 0]) > 20
    assert len(np.unique(colmap_out.choose(img, pt, r.random(len(pt)).astype(np.float32), 50, 100, 3)[1])) <= 50


# --- what must be caught -----------------------------------------------------------------------------------------
def test_another_turn_than_the_scene_is_caught_twice(ready, tmp_path):
    bad, _ = build(ready, tmp_path / "a.zip", turn=(0.0, 0.0, 180.0))
    assert any("have not one world" in x for x in bad), bad
    bad, facts = colmap_check.look(tmp_path / "a.zip", ready / "toy.ply")
    assert "does not look like its pictures" in bad[0]


def test_wrong_axes_of_the_cameras_are_caught(ready, good, tmp_path, monkeypatch):
    right = colmap_out.pose

    def axes(*flip):
        def wrong(M, R):
            M = M.copy()
            M[:3, :3] = M[:3, :3] * flip
            return right(M, R)
        return wrong
    monkeypatch.setattr(colmap_out, "pose", axes(1, -1, -1))   # the axes of the pictures' cameras not changed to those of COLMAP
    bad, _ = build(ready, tmp_path / "a.zip")
    assert any("behind the camera" in x for x in bad), bad[:3]
    monkeypatch.setattr(colmap_out, "pose", axes(-1, -1, 1))   # upside down: the points agree with themselves, only the drawing tells
    build(ready, tmp_path / "b.zip")
    assert "does not look like its pictures" in colmap_check.look(tmp_path / "b.zip", ready / "toy.ply")[0][0]

    def mirror(c):
        for n in c:
            if n.startswith("images/"):
                b = io.BytesIO()
                Image.open(io.BytesIO(c[n])).transpose(Image.FLIP_LEFT_RIGHT).save(b, "PNG")
                c[n] = b.getvalue()
    assert "does not look like its pictures" in colmap_check.look(tampered(good[0], tmp_path / "c.zip", mirror), ready / "toy.ply")[0][0]


def frames(at, tmp_path, change):
    """data/ again with other frames."""
    d = tmp_path / "data"
    shutil.copytree(at / "data", d)
    F = json.loads((d / "transforms.json").read_text(encoding="utf-8"))["frames"]
    change(F)
    (d / "transforms.json").write_text(json.dumps(F), encoding="utf-8")
    return d


def test_doubled_names_and_mirrored_cameras_are_refused(ready, tmp_path, capsys):
    def twice(F):
        F.append(dict(F[3]))
    assert len(colmap_out.gather(frames(ready, tmp_path / "a", twice))) == 10      # learnt twice as often: still one picture

    def alike(F):
        F[7]["name"] = F[1]["name"].upper()                    # on many computers one file
    with pytest.raises(SystemExit):
        colmap_out.gather(frames(ready, tmp_path / "b", alike))
    assert "two pictures are called" in capsys.readouterr().err

    def mirrored(F):
        F[2]["transform_matrix"] = (np.array(F[2]["transform_matrix"]) * [-1, 1, 1, 1]).tolist()
    with pytest.raises(SystemExit):
        colmap_out.gather(frames(ready, tmp_path / "c", mirrored))
    assert "mirrored" in capsys.readouterr().err

    def nameless(F):
        for f in F:
            del f["name"]
    assert [f["name"] for f in colmap_out.gather(frames(ready, tmp_path / "d", nameless))][5:7] == ["r0_005.png", "r1_000.png"]
    d = frames(ready, tmp_path / "e", nameless)                # pictures kept back by atlas_to_scene.py --keep-out: found by themselves, and named together with the others
    F = json.loads((d / "transforms.json").read_text(encoding="utf-8"))
    (d / "transforms.json").write_text(json.dumps(F[:6]), encoding="utf-8")
    (d / "transforms_kept_out.json").write_text(json.dumps({"frames": F[6:8]}), encoding="utf-8")
    assert [(f["name"], f["held"]) for f in colmap_out.gather(d)][5:] == [("r0_005.png", False), ("r1_000.png", True), ("r1_001.png", True)]
    (tmp_path / "held.txt").write_text("r1_04\nnobody\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        colmap_out.gather(ready / "data", tmp_path / "held.txt", ready / "home.json")
    assert "nobody" in capsys.readouterr().err


def test_a_folder_of_colmap_is_as_good_as_transforms_json(ready, good, tmp_path, capsys):
    """Real photos have no transforms.json. The archive itself, unpacked, is such a folder: it lies in the world of the turned scene."""
    with zipfile.ZipFile(good[0]) as z:
        z.extractall(tmp_path)
    old, new = colmap_out.gather(ready / "data", ready / "held.json", ready / "home.json"), colmap_out.gather(tmp_path)
    assert [f["name"] for f in new] == [f["name"] for f in old] and [f["mask"] is None for f in new] == [f["mask"] is None for f in old]
    for a, b in zip(old, new):
        assert np.allclose(files.turning(TURN) @ a["M"][:3], b["M"][:3], atol=1e-6) and a["k"] == b["k"] and (a["w"], a["h"]) == (b["w"], b["h"])
    book = make_levels.Book(tmp_path, 1280)
    assert book.read(tmp_path, 2) > 0.9 and len(book.F) == 12
    p = tmp_path / "sparse/0/cameras.bin"
    b = p.read_bytes()
    p.write_bytes(b[:12] + (4).to_bytes(4, "little") + b[16:] + np.array([0.1, 0, 0, 0]).tobytes())      # OPENCV, with a bend
    with pytest.raises(SystemExit):
        colmap_out.gather(tmp_path)
    assert "image_undistorter" in capsys.readouterr().err


def test_a_broken_archive_is_caught(ready, good, tmp_path):
    def says(change, i=[0]):
        i[0] += 1
        return " | ".join(colmap_check.check(tampered(good[0], tmp_path / f"{i[0]}.zip", change), ready / "toy.ply", 2)[0])
    assert says(lambda c: None) == ""
    assert "has a camera and no picture" in says(lambda c: c.pop("images/r0_02.png"))
    assert "has no camera" in says(lambda c: c.update({"images/x.png": c["images/r0_02.png"]}))

    def smaller(c):
        b = io.BytesIO()
        Image.new("RGB", (47, 36)).save(b, "PNG")
        c["images/r0_02.png"] = b.getvalue()
    assert "47 x 36" in says(smaller)
    im = "sparse/0/images.bin"
    assert "two pictures have one name" in says(lambda c: c.update({im: c[im].replace(b"r0_03.png", b"r0_02.png")}))
    with zipfile.ZipFile(good[0]) as z:
        first = next(iter(colmap_check.read(z)[1].values()))["xy"][0]

    def nudged(c):
        c[im] = c[im].replace(first.tobytes(), (first + [0.5, 0]).tobytes(), 1)
    assert "0.50 pixels beside" in says(nudged)
    p3 = "sparse/0/points3D.bin"

    def other_track(c):
        b = bytearray(c[p3])
        b[8 + 51] = 1 if b[8 + 51] != 1 else 2                 # the first look of the first point belongs to another picture
        c[p3] = bytes(b)
    assert "do not agree with their pictures" in says(other_track)
    assert "cannot be read" in says(lambda c: c.update({p3: c[p3][:-5]})) and "cannot be read" in says(lambda c: c.pop("sparse/0/cameras.bin"))
    assert "test.txt names" in says(lambda c: c.update({"test.txt": b"r9_09.png\n"}))


def test_one_command_makes_all_four(ready, tmp_path, capsys):
    for x in ("best.ply", "held.json", "home.json"):
        shutil.copy(ready / x, tmp_path)
    shutil.copytree(ready / "data", tmp_path / "data")
    more = ("--held", str(tmp_path / "held.json"), "--held-from", str(tmp_path / "home.json"), "--points", "200", "--agree", "0.03")
    assert toy.run(tmp_path, *more) == 0
    said = capsys.readouterr().out
    assert "4 of 4 files are there" in said and "drawn from cameras of the archive" in said
    out = sorted(p.name for p in (tmp_path / "out").iterdir() if p.is_file())
    assert out == ["toy-colmap.zip", "toy-lod.zip", "toy.ply", "toy.sog"]
    was = (tmp_path / "out/toy-colmap.zip").stat().st_mtime_ns
    assert toy.run(tmp_path, *more) == 0 and (tmp_path / "out/toy-colmap.zip").stat().st_mtime_ns == was
    assert toy.run(tmp_path, *more, "--least", "4", "--only", "colmap") == 0 and (tmp_path / "out/toy-colmap.zip").stat().st_mtime_ns != was
