"""scripts/scene/levels/: the files, the checks and the folder of a run. No graphics card, no torch, no Node.js: tests/toy_packer.py stands in for splat-transform."""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import toy_packer
from gigasplat.geometry.ply import raw_records, read_ply, write_ply
from gigasplat.geometry.splats import Splats

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "levels"))
import level_files as files  # noqa: E402
import make_levels  # noqa: E402

UPRIGHT, FIND = "0,0,180", files.find_packer


def splats(n, seed=0, rest=0):
    r = np.random.default_rng(seed)
    x = r.normal(size=(n, 3)).astype(np.float32) * [4, 1, 4]
    x[: n // 20] *= 800                                        # a sky, far outside
    return Splats(x, r.normal(-3, 0.5, (n, 3)), r.normal(size=(n, 4)), r.normal(size=n), r.normal(size=(n, 3)), r.normal(size=(n, rest)))


@pytest.fixture
def scene(tmp_path):
    """A scene of 1,000 splats with two pictures, its levels of 500 and 250 made already, and the toy as packer: what is left is the packing."""
    d = tmp_path / "data"
    d.mkdir()
    frames = []
    for i in range(2):
        Image.fromarray(np.full((24, 32, 3), 90 * i, np.uint8)).save(d / f"{i}.png")
        frames.append(dict(file_path=f"{i}.png", transform_matrix=np.eye(4).tolist(), fl_x=30, fl_y=30, cx=16, cy=12, w=32, h=24))
    (d / "transforms.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
    write_ply(tmp_path / "best.ply", splats(1000))
    work = tmp_path / "out" / "cup-work"
    work.mkdir(parents=True)
    for k, n in ((1, 500), (2, 250)):
        write_ply(work / f"level-{k}.ply", splats(n, k))
    return tmp_path


def run(at, *more, scene="best.ply", turn=UPRIGHT):
    """The program's exit code."""
    try:
        return make_levels.main([str(at / scene), str(at / "data"), "--out", str(at / "out"), "--name", "cup", f"--turn={turn}", "--smallest", "300", "--cores", "2", *(more or ("--only", "pack"))])
    except SystemExit as e:
        return e.code


@pytest.fixture(autouse=True)
def toy(monkeypatch):
    monkeypatch.setattr(files, "find_packer", lambda *a: [sys.executable, toy_packer.__file__])


# --- how many, and in which order ---------------------------------------------------------------------------------
def test_every_level_is_half_of_the_one_above():
    assert files.counts_of(13_444_186, 0.5, 100_000) == [13444186, 6722093, 3361046, 1680523, 840262, 420131, 210066, 105033, 52516]
    assert files.counts_of(80_000, 0.5, 100_000) == [80_000, 40_000]      # a small scene has two levels all the same
    c = files.counts_of(50, 0.95, 1)
    assert c[-1] == 1 and all(b < a for a, b in zip(c, c[1:]))


def test_neighbours_come_side_by_side_and_nothing_is_lost(tmp_path):
    write_ply(tmp_path / "a.ply", splats(20_000))
    files.in_order(tmp_path / "a.ply", tmp_path / "b.ply")
    a, b = raw_records(tmp_path / "a.ply"), raw_records(tmp_path / "b.ply")
    assert sorted(r.tobytes() for r in a) == sorted(r.tobytes() for r in b)      # whole splats moved, not single values
    x, y = (np.stack([r[k] for k in "xyz"], 1) for r in (a, b))
    step = lambda v: np.median(np.linalg.norm(np.diff(v, axis=0), axis=1))  # noqa: E731
    assert step(y) < 0.15 * step(x)
    near = np.linalg.norm(y, axis=1) < 20                      # the sky, a thousand times farther out, does not press the scene into a few cells
    assert len(np.unique(files.curve(y[near], *files.middle(y)))) > 0.99 * near.sum()


# --- which way is up ----------------------------------------------------------------------------------------------
def test_the_turn_makes_the_scene_stand_upright_in_the_viewer():
    shown = lambda turn, v: files.SHOWN @ files.turning(turn) @ v  # noqa: E731
    assert np.allclose(shown((0, 0, 180), [0, 1, 0]), [0, 1, 0]) and np.allclose(shown((0, 0, 0), [0, -1, 0]), [0, 1, 0]) and np.allclose(shown((-90, 0, 0), [0, 0, 1]), [0, 1, 0])
    # x, then y, then z, in the space of the viewer: numbers of splat-transform 3.8.0 for the place 1,2,3 turned by 30,40,50
    assert np.allclose(files.turning((30, 40, 50)) @ [1, 2, 3], TURNED, atol=1e-4)
    assert files.stands([[0, 1, 0.1], [0, 1, -0.1]], (0, 0, 0)) == (pytest.approx(-1), (0, 0, 180))
    assert files.stands([[0, 0, 1]], (0, 0, 180))[1] == (-90, 0, 0)


TURNED = (-2.6438, 1.8774, 1.8670)


def test_a_wrong_turn_is_said_aloud(scene, capsys):
    assert run(scene, turn="0,0,0") == 0
    said = capsys.readouterr().out
    assert "DOWN" in said and "--turn=0,0,180" in said
    assert run(scene) == 0                                     # turned another way: the three files are made anew
    assert "NOTE" not in capsys.readouterr().out
    assert np.allclose(read_ply(scene / "out/cup.ply").pos, splats(1000).pos * [-1, -1, 1], atol=1e-3)


# --- what is refused at the start ---------------------------------------------------------------------------------
def test_colours_that_change_with_the_direction_are_refused(scene, capsys):
    write_ply(scene / "rest.ply", Splats(*(lambda s: (s.pos, s.log_scale, s.quat, s.logit_opacity, s.f_dc))(splats(1000)), np.ones((1000, 9)), 1))
    assert run(scene, scene="rest.ply") == 2
    assert "f_rest" in capsys.readouterr().err
    bad = splats(1000)
    bad.f_dc[7, 1] = np.nan
    write_ply(scene / "nan.ply", bad)
    assert run(scene, scene="nan.ply") == 2
    assert "1 of the 1000" in capsys.readouterr().err


def test_a_folder_belongs_to_one_scene(scene, capsys):
    assert run(scene) == 0
    write_ply(scene / "other.ply", splats(1000, seed=9))       # the same number: only its content tells it apart
    assert run(scene, scene="other.ply") == 2
    assert "another scene" in capsys.readouterr().err


def test_two_runs_in_one_folder(scene, capsys):
    hold = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(make_levels.__file__).parent)!r}); import make_levels, pathlib\n"
                             f"x = make_levels.OneRun(pathlib.Path({str(scene / 'out/cup-work/lock')!r})); print('has it', flush=True); sys.stdin.read()"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert hold.stdout.readline().strip() == "has it"
        assert run(scene) == 9 and not (scene / "out/cup.ply").exists()
    finally:
        hold.kill()                                            # it did not tidy up behind itself: the lock must go with it
        hold.wait()
    assert run(scene) == 0


# --- the three files ----------------------------------------------------------------------------------------------
def test_three_files_and_a_second_call_makes_none_of_them_again(scene, capsys):
    assert run(scene) == 0
    out = [scene / "out" / f for f in ("cup.ply", "cup.sog", "cup-lod.zip")]
    before = [f.stat().st_mtime_ns for f in out]
    assert files.check_archive(out[2], [1000, 500, 250]) == []
    assert run(scene) == 0 and [f.stat().st_mtime_ns for f in out] == before
    assert "3 of 4 files" in (said := capsys.readouterr().out) and "Not finished: cup-colmap.zip is missing" in said
    assert sorted(p.name for p in (scene / "out").iterdir()) == ["cup-lod.zip", "cup-work", "cup.ply", "cup.sog"]


@pytest.mark.parametrize("wrong, file", [("unit", "cup-lod.zip"), ("sog", "cup.sog"), ("ply", "cup.ply"), ("lies", "cup.sog"), ("lies", "cup-lod.zip")])
def test_a_bad_file_gets_no_name(scene, monkeypatch, capsys, wrong, file):
    monkeypatch.setenv("TOY_BREAK", wrong)
    assert run(scene) == 1
    assert file in capsys.readouterr().err and not (scene / "out" / file).exists()
    monkeypatch.delenv("TOY_BREAK")
    assert run(scene) == 0 and (scene / "out" / file).exists()


def test_the_file_of_somebody_else_is_not_written_over(scene, capsys):
    (scene / "out/cup.ply").write_bytes(b"my only scene")
    assert run(scene) == 2
    assert (scene / "out/cup.ply").read_bytes() == b"my only scene"


def test_no_packing_without_levels(scene, capsys):
    (scene / "out/cup-work/level-2.ply").unlink()
    assert run(scene, "--only", "pack") == 2
    assert "level 2" in capsys.readouterr().err


def test_the_packer_is_looked_for_before_anything_is_done(tmp_path, monkeypatch, capsys):
    (tmp_path / "cli.mjs").write_text("import sys; print('splat-transform v3.8.0 (d54459b)', file=sys.stderr)", encoding="utf-8")      # there the real one says its version
    assert FIND(str(tmp_path / "cli.mjs"), sys.executable) == [sys.executable, str(tmp_path / "cli.mjs")]
    (tmp_path / "old.mjs").write_text("raise SystemExit('needs a newer Node.js')", encoding="utf-8")
    monkeypatch.setenv("PATH", "")
    for command in (str(tmp_path / "old.mjs"), None):
        with pytest.raises(SystemExit):
            FIND(command, sys.executable)
        assert "npm install -g @playcanvas/splat-transform" in capsys.readouterr().err


# --- the check of the archive ------------------------------------------------------------------------------------
def archive(path, content, how=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", how) as z:
        for f, t in content.items():
            z.writestr(f, t)
    return path


def changed(content, change):
    m = json.loads(content["lod-meta.json"])
    change(m)
    return {**content, "lod-meta.json": json.dumps(m)}


BREAKS = {
    "lod-meta.json is not in its root": lambda c: {f"scene/{k}": v for k, v in c.items()},
    "only one level": lambda c: toy_packer.streamed([800]),
    "do not get smaller": lambda c: toy_packer.streamed([800, 800, 200]),
    "the unit 1_0/meta.json is missing": lambda c: {k: v for k, v in c.items() if k != "1_0/meta.json"},
    "2_0/sh0.webp is missing": lambda c: {k: v for k, v in c.items() if k != "2_0/sh0.webp"},
    "do not belong there": lambda c: {**c, "readme.txt": "hello"},
    "contradicts itself": lambda c: changed(c, lambda m: m.update(count=5)),
    "its tree holds": lambda c: changed(c, lambda m: m["tree"]["children"].pop()),
    "leaves out or doubles": lambda c: changed(c, lambda m: m["tree"]["children"][1]["lods"]["0"].update(offset=399)),
    "1_0 holds 390 splats, the tree uses 400": lambda c: {**c, "1_0/meta.json": toy_packer.unit(390)["meta.json"]},
    "cannot be read": lambda c: {**c, "lod-meta.json": "{"},
    "made were": lambda c: toy_packer.streamed([800, 400, 201]),
}


@pytest.mark.parametrize("says", BREAKS)
def test_a_broken_archive_is_caught(tmp_path, says):
    good = toy_packer.streamed([800, 400, 200])
    assert files.check_archive(archive(tmp_path / "good.zip", good), [800, 400, 200]) == []
    bad = files.check_archive(archive(tmp_path / "bad.zip", BREAKS[says](good)), None if says != "made were" else [800, 400, 200])
    assert any(says in x for x in bad), bad


def test_damaged_pressed_and_cut_archives_are_caught(tmp_path):
    good = toy_packer.streamed([800, 400, 200])
    p = archive(tmp_path / "a.zip", good)
    b = bytearray(p.read_bytes())
    at = b.index(b"scales.webp of 400")
    b[at] ^= 1                                                 # one bit of one file
    (tmp_path / "b.zip").write_bytes(b)
    assert any("1_0/scales.webp is damaged" in x for x in files.check_archive(tmp_path / "b.zip"))
    (tmp_path / "c.zip").write_bytes(p.read_bytes()[:-100])
    assert "cannot be read" in files.check_archive(tmp_path / "c.zip")[0]
    assert any("pressed" in x for x in files.check_archive(archive(tmp_path / "d.zip", good, zipfile.ZIP_DEFLATED)))


def test_the_scene_is_compared_value_by_value(tmp_path):
    s = splats(500)
    write_ply(tmp_path / "a.ply", s)
    t = read_ply(tmp_path / "a.ply")
    t.pos = (t.pos @ files.turning((0, 0, 180)).T).astype(np.float32)
    write_ply(tmp_path / "b.ply", t)
    assert files.check_ply(tmp_path / "a.ply", tmp_path / "b.ply", (0, 0, 180)) == []
    assert "elsewhere" in files.check_ply(tmp_path / "a.ply", tmp_path / "b.ply", (0, 0, 0))[0]
    t.logit_opacity = t.logit_opacity.copy()
    t.logit_opacity[3] += 1e-3
    write_ply(tmp_path / "c.ply", t)
    assert "opacity" in files.check_ply(tmp_path / "a.ply", tmp_path / "c.ply", (0, 0, 180))[0]
    write_ply(tmp_path / "d.ply", t.take(slice(0, 499)))
    assert "499" in files.check_ply(tmp_path / "a.ply", tmp_path / "d.ply", (0, 0, 180))[0]


# --- the pictures ------------------------------------------------------------------------------------------------
def test_pictures_are_read_with_what_they_teach(scene):
    d = scene / "data"
    t = json.loads((d / "transforms.json").read_text(encoding="utf-8"))
    left = np.zeros((24, 32), np.uint8)
    left[:, :16] = 255
    Image.fromarray(left).save(d / "mask.png")                 # white = teaches
    Image.fromarray(left.T[:24, :24]).resize((32, 24), 0).save(d / "sky.png")      # white = sky: the upper 16 rows
    t["frames"][1] |= dict(mask_path="mask.png", sky_path="sky.png")
    (d / "transforms.json").write_text(json.dumps(t), encoding="utf-8")
    book = make_levels.Book(d, 1280)
    assert book.read(scene, 2) == pytest.approx((1 + 8 * 16 / (24 * 32)) / 2)
    want = np.zeros((24, 32), bool)
    want[16:, :16] = True
    assert np.array_equal(book.teaches(scene, 1), want) and book.teaches(scene, 0).all()
    A = np.fromfile(scene / "pictures.u8", np.uint8)
    assert len(A) == 2 * 24 * 32 * 3 and A[:2304].max() == 0 and A[2304:].min() == 90
    half = make_levels.Book(d, 16)                             # pictures made smaller, and their cameras with them
    assert half.read(scene, 2) > 0 and half.F[0]["k"] == [15, 15, 8, 6] and len(np.fromfile(scene / "pictures.u8", np.uint8)) == 2 * 12 * 16 * 3
    t["frames"][0]["w"] = 31
    (d / "transforms.json").write_text(json.dumps(t), encoding="utf-8")
    with pytest.raises(SystemExit):
        make_levels.Book(d, 1280).read(scene, 1)
