"""scripts/scene/atlas_to_scene.py on a made-up room: cameras, axes, depth, unknown pixels, the walk once, kept-out views, the check."""
import json

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw

tool = sw.tool("atlas_to_scene")
WALK = [(0, 1.6, 4 - k, 0.0) for k in range(3)]                                   # three steps forward
FIRST = [(0.5 * (-1) ** k, 1.6, 1.0, 45.0 * k, 10.0 * (-1) ** k) for k in range(8)]    # a circle, tilted up and down in turn
SECOND = [(1.0, 1.6, -0.5, 40.0 * k) for k in range(6)]


def known(z):
    """Confidence: a patch the service has no word on, a patch it is not sure of."""
    c = np.full(z.shape, 255)
    c[:20, :30], c[-15:, -25:] = 0, 40
    return c


@pytest.fixture()
def world(tmp_path):
    for name, shots, cli in (("walk", WALK, False), ("v1", FIRST, True), ("v2", SECOND, False)):
        for i, s in enumerate(shots):
            rgb, z = sw.shoot(*s)
            c = known(z)
            z = np.where(c == 0, np.nan, z)
            sw.save(tmp_path / name, f"frames_{i}" if cli else f"{i:03d}_X", rgb, z, c, cli)
    walk = [sw.context(tmp_path / "walk", f"{i:03d}_X", sw.atlas_camera(*s)) for i, s in enumerate(WALK)]
    # the second request saw the walk again and two views of the first request, uploaded anew under other names
    again = [{"imageAsset": {"assetId": f"asset_{i}"}, "depth": {"depthAsset": {"assetId": f"asset_d{i}"}}, "camera": sw.atlas_camera(*FIRST[i])} for i in (0, 3)]
    r1 = sw.write_request(tmp_path / "r1.json", [sw.atlas_camera(*s) for s in FIRST], walk)
    r2 = sw.write_request(tmp_path / "r2.json", [sw.atlas_camera(*s) for s in SECOND], walk + again)
    return tmp_path, ["--request", str(r1), "--views", str(tmp_path / "v1"), "--request", str(r2), "--views", str(tmp_path / "v2")]


def run(args, out, *more):
    code = tool.main([*args, "--out", str(out), *more])
    return code, json.loads((out / "transforms.json").read_text(encoding="utf-8"))["frames"], json.loads((out / "views.json").read_text(encoding="utf-8"))["frames"]


def test_cameras_depth_and_what_is_not_known(world):
    tmp, args = world
    code, F, notes = run(args, tmp / "scene", "--keep-out", "0", "--walk-times", "1")
    assert code == 0
    shots = WALK + FIRST + SECOND
    assert len(F) == len(notes) == len(shots), "the walk goes in once, views of a named request are not taken twice"
    assert [n["walk"] for n in notes] == [True] * 3 + [False] * 14
    for f, s in zip(F, shots):
        M = np.array(f["transform_matrix"])
        assert np.allclose(M[:3, :3], sw.axes(*s[3:5]), atol=1e-6) and np.allclose(M[:3, 3], s[:3])
        rgb, z = sw.shoot(*s)
        got = np.asarray(Image.open(tmp / "scene" / f["depth_file_path"]))
        assert got.dtype == np.uint16
        sure = known(z) == 255
        assert np.abs(got * 0.0025 - z)[sure].max() <= 0.00126
        assert (got[~sure] == 0).all(), "not known and not sure are 0"
        assert (np.asarray(Image.open(tmp / "scene" / f["file_path"])) == rgb).all()


def test_start_points_lie_on_the_walls(world):
    tmp, args = world
    run(args, tmp / "scene")
    raw = (tmp / "scene" / "points3d.ply").read_bytes()
    at = raw.index(b"end_header\n") + 11
    p = np.frombuffer(raw, [("p", "<f4", 3), ("c", "u1", 3)], offset=at)
    x = p["p"]
    wall = np.minimum(np.abs(x - sw.LO), np.abs(x - sw.HI)).min(1)
    pole = np.hypot(x[:, 0], x[:, 2] + 2) < 0.1
    assert len(x) > 1000 and (np.minimum(wall, np.where(pole, 0, 9)) < 0.03).mean() > 0.999
    assert (np.abs(p["c"][wall < 0.03].astype(float) - sw.colour(x[wall < 0.03])).max(1) < 12).mean() > 0.95


def test_kept_out_and_repeats(world):
    tmp, args = world
    _, F, notes = run(args, tmp / "scene", "--keep-out", "4", "--walk-times", "3")
    held = json.loads((tmp / "scene" / "kept_out.json").read_text(encoding="utf-8"))["views"]
    other = json.loads((tmp / "scene" / "transforms_kept_out.json").read_text(encoding="utf-8"))["frames"]
    assert [h["name"] for h in held] == ["frames_2_image", "frames_6_image", "002_X"] and not any(h["walk"] for h in held)
    names = {f["file_path"] for f in F}
    assert {h["file"] for h in held} == {f["file_path"] for f in other} and not names & {h["file"] for h in held}
    assert len(F) == len(names) == 3 * 3 + 14 - 3
    assert sum("repeat_of" in n for n in notes) == 6
    assert all((tmp / "scene" / f[k]).is_file() for f in F + other for k in ("file_path", "depth_file_path"))


def test_the_walk_gets_a_fifth_of_the_looks_by_itself(world):
    tmp, args = world
    _, F, notes = run(args, tmp / "scene")
    walk = [n for n in notes if n["walk"]]
    own = [n for n in walk if "repeat_of" not in n]
    assert len(walk) % len(own) == 0 and len(walk) >= 0.2 * len(F)
    assert len(walk) == len(own) or len(walk) - len(own) < 0.2 * (len(F) - len(own)), "not one round more than needed"


def test_the_check_sees_wrong_axes(world, monkeypatch, capsys):
    tmp, args = world
    right = tool.camera

    def turned(c, what):
        M, k = right(c, what)
        return M @ np.diag([1.0, -1.0, -1.0, 1.0]), k          # the axes of OpenCV, a common mistake

    monkeypatch.setattr(tool, "camera", turned)
    assert tool.main([*args, "--out", str(tmp / "bad")]) == 1
    assert "do not train" in capsys.readouterr().out
    assert (tmp / "bad" / "check.jpg").is_file()


def test_assets_by_number_need_the_folder_of_the_walk(world, capsys):
    tmp, args = world
    r = json.loads((tmp / "r1.json").read_text(encoding="utf-8"))
    for i, c in enumerate(r["contextFrames"]):
        c["imageAsset"], c["depth"] = {"assetId": f"asset_{i}"}, {"depthAsset": {"assetId": f"asset_d{i}"}}
    (tmp / "r1.json").write_text(json.dumps(r), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        tool.main([*args[:4], "--out", str(tmp / "no")])
    assert e.value.code == 2 and "--walk" in capsys.readouterr().err
    code, F, _ = run(args[:4], tmp / "scene", "--walk", str(tmp / "walk"), "--keep-out", "0")
    assert code == 0 and len(F) == 11
    assert (np.asarray(Image.open(tmp / "scene" / F[1]["file_path"])) == sw.shoot(*WALK[1])[0]).all()


def test_a_missing_view_is_not_guessed(world, capsys):
    tmp, args = world
    for f in (tmp / "v2").glob("003_X*"):
        f.unlink()
    with pytest.raises(SystemExit) as e:
        tool.main([*args, "--out", str(tmp / "no")])
    assert e.value.code == 2 and "which picture is which" in capsys.readouterr().err
    for f in (tmp / "v1").glob("frames_3_*"):                  # numbered names say which one is missing
        f.unlink()
    code, F, _ = run(args[:4], tmp / "scene", "--keep-out", "0")
    assert code == 0 and len(F) == 10
    assert np.allclose(np.array(F[3 + 3]["transform_matrix"])[:3, :3], sw.axes(*FIRST[4][3:5]), atol=1e-6)
