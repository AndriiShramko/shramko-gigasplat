"""scripts/scene/first_folder.py on a made-up room: from what the service says about a photo to the folder every planner reads, and on to the first requests, against the free stand-in of the service."""
from __future__ import annotations

import base64
import io
import json
import sys

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw

tool = sw.tool("first_folder")
sys.path.insert(0, str(sw.ROOT / "scripts" / "scene" / "growth"))
import look_round  # noqa: E402
import scene_scale  # noqa: E402

PHOTO = (0.0, 1.6, 4.0, 0.0)                                    # looks along -z at a wall ten units away
CAMERA = sw.atlas_camera(*PHOTO)


def download(folder, shots, cli=True, asset="a", box=(), depth=lambda z: z):
    """What `worldlabs operations download` leaves behind: files and operation.json with cameras, asset numbers and paths."""
    said = []
    for i, s in enumerate(shots):
        rgb, z = sw.shoot(*s, boxes=box)
        image, d, c = sw.save(folder, f"frames_{i:02d}", rgb, depth(z), np.full(z.shape, 255), cli)
        said.append({"imageAsset": {"assetId": f"{asset}{i}", "path": image}, "camera": sw.atlas_camera(*s),
                     "depth": {"depthAsset": {"assetId": f"{asset}{i}d", "path": d}, "confidenceAsset": {"assetId": f"{asset}{i}c", "path": c}}, "centroidWorld": [0, 0, 0]})
    (folder / "operation.json").write_text(json.dumps({"id": "op", "response": {"frames": said}}), encoding="utf-8")
    return folder


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_one_photo_becomes_a_folder_that_the_planners_read(tmp_path):
    photo = download(tmp_path / "photo", [PHOTO])
    assert tool.main([str(photo), "--out", str(tmp_path / "first")]) == 0
    [f] = read(tmp_path / "first/frames.json")["frames"]
    assert (f["image"], f["depth"], f["camera"]) == ("a0", "a0d", CAMERA)
    [v] = read(tmp_path / "first/scene/views.json")["frames"]
    assert v["walk"] and not v["kept_out"] and len(read(tmp_path / "first/scene/transforms.json")["frames"]) == 1
    m = scene_scale.measure(*scene_scale.frames(tmp_path / "first/scene"))
    assert m["walk"] == 1 and m["A"][1, 2] > 0.999 and 1 < m["reach"] < 10
    look_round.main([str(tmp_path / "first/scene"), "--out", str(tmp_path / "plan"), "--width", str(sw.W), "--height", str(sw.H)])
    assert len(read(tmp_path / "plan/request-1-cameras.json")) == 31


def test_the_walk_goes_straight_ahead_and_stops_before_the_wall(tmp_path):
    """The photo looks 20 degrees down and to the side; the walk is level all the same, in the direction of the photo."""
    photo = download(tmp_path / "photo", [(0.0, 1.6, 4.0, 15.0, -20.0)])
    assert tool.main([str(photo), "--out", str(tmp_path / "first"), "--ahead", "30", "--step", "0.4"]) == 0
    C = read(tmp_path / "first/walk-cameras.json")
    P = np.array([c["extrinsics"]["position"] for c in C])
    step = np.diff(np.concatenate([[[0.0, 1.6, 4.0]], P]), axis=0)
    ahead = np.array([np.sin(np.radians(15)), 0, -np.cos(np.radians(15))])
    m = scene_scale.measure(*scene_scale.frames(tmp_path / "first/scene"))
    assert 2 < len(C) < 30, "it ends where the photo shows no free air any more"
    assert np.allclose(np.linalg.norm(step, axis=1), 0.4 * m["reach"], rtol=1e-4) and np.allclose(step / np.linalg.norm(step, axis=1)[:, None], ahead, atol=0.02)
    assert (P > sw.LO + 0.05 * m["reach"]).all() and (P < sw.HI - 0.05 * m["reach"]).all()
    assert all(c["intrinsics"] == CAMERA["intrinsics"] for c in C)
    for c in C:                                                 # level: right and ahead have no part upwards
        M = tool.a2s.camera(c, "walk")[0]
        assert abs(M[1, 0]) < 0.02 and abs(M[1, 2]) < 0.02


def test_a_thing_in_the_way_ends_the_walk(tmp_path):
    block = ((np.array([-1.0, 0.0, -0.5]), np.array([1.0, 3.0, 0.5]), (90, 200, 90)),)
    photo = download(tmp_path / "photo", [PHOTO], box=block)
    assert tool.main([str(photo), "--out", str(tmp_path / "first"), "--ahead", "20", "--step", "0.2"]) == 0
    assert min(c["extrinsics"]["position"][2] for c in read(tmp_path / "first/walk-cameras.json")) > 0.5


def test_before_an_open_sky_the_ground_says_that_the_way_is_free(tmp_path):
    def no_far_wall(z):
        return np.where(np.arange(sw.H)[:, None] < sw.H / 2 + 1, np.nan, z)          # nothing is known at the height of the eyes and above
    photo = download(tmp_path / "photo", [PHOTO], depth=no_far_wall)
    assert tool.main([str(photo), "--out", str(tmp_path / "first"), "--ahead", "3", "--step", "0.2"]) == 0
    assert len(read(tmp_path / "first/walk-cameras.json")) == 3


def test_a_walk_that_was_asked_for_joins_the_photo(tmp_path):
    photo, walk = download(tmp_path / "photo", [PHOTO]), download(tmp_path / "r0", [(0, 1.6, 3.0, 0), (0, 1.6, 2.0, 0)], cli=False, asset="b")
    assert tool.main([str(photo), str(walk), "--out", str(tmp_path / "first")]) == 0
    assert [(f["n"], f["image"]) for f in read(tmp_path / "first/frames.json")["frames"]] == [(0, "a0"), (1, "b0"), (2, "b1")]
    assert [v["walk"] for v in read(tmp_path / "first/scene/views.json")["frames"]] == [True] * 3


def test_a_walk_of_the_web_app_is_read_as_well(tmp_path, capsys):
    web, rows = tmp_path / "web", []
    for i in range(4):
        rgb, z = sw.shoot(0, 1.6, 4.0 - i, 0, boxes=())
        image, d, _ = sw.save(web / "frames", f"{i:03d}", rgb, z)
        rows.append(dict(n=i, walk=1 + i // 3, camera=sw.atlas_camera(0, 1.6, 4.0 - i, 0), image=f"w{i}", depth=f"w{i}d", image_file=f"frames/{image}", depth_file=f"frames/{d}"))
    (web / "frames.json").write_text(json.dumps({"frames": rows}), encoding="utf-8")
    with pytest.raises(SystemExit):
        tool.main([str(web), "--out", str(tmp_path / "x")])
    assert "--walk N" in capsys.readouterr().err
    assert tool.main([str(web), "--walk", "1", "--out", str(tmp_path / "first")]) == 0
    assert [f["image"] for f in read(tmp_path / "first/frames.json")["frames"]] == ["w0", "w1", "w2"]


def test_the_measuring_request_is_what_the_service_describes(tmp_path):
    pytest.importorskip("jsonschema")
    from gigasplat.api.mock import component, schema_errors
    im = Image.new("RGB", (90, 160), (200, 10, 10))
    e = im.getexif()
    e[0x0112] = 6                                               # a phone held upright: stored lying, to be turned
    im.save(tmp_path / "phone.jpg", exif=e)
    assert tool.main(["--ask", str(tmp_path / "phone.jpg"), "--out", str(tmp_path / "first")]) == 0
    body = read(tmp_path / "first/ask.json")
    assert not schema_errors(component("Images2PosedRGBDRequest"), body) and body["targetResolution"] == [1280, 720]
    sent = Image.open(io.BytesIO(base64.b64decode(body["frames"][0]["imageAsset"]["base64"].split(",")[1])))
    assert sent.size == (160, 90) and sent.getexif().get(0x0112, 1) == 1
    photo = download(tmp_path / "photo", [PHOTO])
    assert tool.main([str(photo), "--out", str(tmp_path / "first")]) == 0, "the folder that holds ask.json only is good for the next step"


def test_what_is_missing_is_said(tmp_path, capsys):
    photo = download(tmp_path / "photo", [PHOTO])
    (photo / "frames_00_depth.exr").unlink()
    for args, word in (([str(photo)], "download the operation again"), ([], "--ask PHOTO"), ([str(tmp_path / "nothing")], "does not exist")):
        with pytest.raises(SystemExit):
            tool.main([*args, "--out", str(tmp_path / "first")])
        assert word in capsys.readouterr().err


def test_from_the_photo_to_the_round_without_a_line_of_code_between(tmp_path, capsys):
    """The whole beginning, each step by a program: the walk is asked for, joins the photo, and the round after it takes all of them along."""
    pytest.importorskip("jsonschema")
    import send_request
    from gigasplat.api.assets import LocalAsset
    from gigasplat.api.client import AtlasClient
    from gigasplat.api.mock import MockAtlas
    from gigasplat.geometry.splats import Splats
    rng = np.random.default_rng(0)
    pos = np.c_[rng.uniform(-3, 3, (300, 1)), rng.uniform(0, 3, (300, 1)), rng.uniform(-6, -4, 300)]
    mock = MockAtlas(Splats(pos, np.full((300, 3), -1.5), np.tile([1.0, 0, 0, 0], (300, 1)), np.full(300, 4.0), np.zeros((300, 3)), np.zeros((300, 0))), render_downscale=1)
    client = lambda: AtlasClient.for_mock(mock, sleep=lambda x: None)  # noqa: E731
    photo = download(tmp_path / "photo", [PHOTO])
    op = read(photo / "operation.json")
    with client() as c:                                         # the stand-in must know the photo
        a = op["response"]["frames"][0]
        a["imageAsset"]["assetId"] = c.upload(LocalAsset.from_path(photo / a["imageAsset"]["path"]))
        a["depth"]["depthAsset"]["assetId"] = c.upload(LocalAsset.from_path(photo / a["depth"]["depthAsset"]["path"]))
    (photo / "operation.json").write_text(json.dumps(op), encoding="utf-8")
    (tmp_path / "words.txt").write_text("a room", encoding="utf-8")
    first, work = tmp_path / "first", str(tmp_path / "work")
    assert tool.main([str(photo), "--out", str(first), "--ahead", "2", "--step", "0.2"]) == 0
    send_request.main([work, "--walk", str(first / "frames.json"), "--prompt", str(tmp_path / "words.txt")])
    send_request.main([work, "--name", "r0", "--cameras", str(first / "walk-cameras.json"), "--budget", "60", "--paid-send"], client())
    came = tool.came_back(tmp_path / "work/r0")
    assert len(came) == 2 and all(f["image"] and f["depth"] for f in came)
    tool.write_known(tool.came_back(photo) + came, tmp_path / "both")
    send_request.main([work, "--walk", str(tmp_path / "both/frames.json")])
    look_round.main([str(first / "scene"), "--out", str(tmp_path / "plan"), "--width", str(sw.W), "--height", str(sw.H)])
    send_request.main([work, "--name", "r1", "--cameras", str(tmp_path / "plan/request-1-cameras.json")])
    assert "r1: 31 views, 3 frames go along (3 of the walk), 350 credits" in capsys.readouterr().out
    body = tmp_path / "work/r1.json"
    own = tool.a2s.walk_of([read(body)], [tmp_path], [], tmp_path / "both/frames", tmp_path)
    assert [o["name"] for o in own] == ["000", "001", "002"], "atlas_to_scene.py finds the frames that went along"
