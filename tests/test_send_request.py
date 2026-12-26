"""scripts/scene/send_request.py against the free stand-in of the service: nothing goes out without --paid-send, never over the cap, never twice, and what comes back is known for the next request."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("jsonschema")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/scene"))
import send_request as s  # noqa: E402

from gigasplat.api.assets import LocalAsset  # noqa: E402
from gigasplat.api.client import AtlasClient  # noqa: E402
from gigasplat.api.mock import MockAtlas  # noqa: E402
from gigasplat.geometry.splats import Splats  # noqa: E402


def cam(x, w=64, h=36):
    return {"extrinsics": {"position": [x, 0.0, 0.0], "quaternion": [0.0, 0.0, 0.0, 1.0], "coordinateSystem": "rub"},
            "intrinsics": {"fx": 32.0, "fy": 32.0, "cx": w / 2, "cy": h / 2, "width": w, "height": h}}


@pytest.fixture
def ready(tmp_path):
    """A walk of two frames that the stand-in knows, three planned cameras, the words."""
    from PIL import Image
    n = 200
    rng = np.random.default_rng(0)
    pos = np.c_[rng.uniform(-3, 3, (n, 2)), rng.uniform(-6, -4, n)]
    mock = MockAtlas(Splats(pos, np.full((n, 3), -1.5), np.tile([1.0, 0, 0, 0], (n, 1)), np.full(n, 4.0), np.zeros((n, 3)), np.zeros((n, 0))), render_downscale=1)
    client = lambda: AtlasClient.for_mock(mock, sleep=lambda x: None)  # noqa: E731
    d = tmp_path / "web/frames"
    d.mkdir(parents=True)
    frames = []
    with client() as c:
        for i in range(2):
            Image.new("RGB", (64, 36), (i * 90, 80, 90)).save(d / f"{i:03d}.jpg")
            (d / f"{i:03d}-depth.exr").write_bytes(b"depth %d" % i)
            frames.append(dict(n=i, camera=cam(i), image=c.upload(LocalAsset.from_path(d / f"{i:03d}.jpg")), depth=c.upload(LocalAsset.from_path(d / f"{i:03d}-depth.exr"))))
    (tmp_path / "web/frames.json").write_text(json.dumps({"frames": frames}))
    (tmp_path / "words.txt").write_text("a street\n")
    (tmp_path / "cams.json").write_text(json.dumps([cam(0.1 * i) for i in range(3)]))
    s.main([str(tmp_path / "w"), "--walk", str(tmp_path / "web/frames.json"), "--prompt", str(tmp_path / "words.txt")])
    return tmp_path, mock, client


def line(t, name="r1", *more):
    return [str(t / "w"), "--name", name, "--cameras", str(t / "cams.json"), *more]


def test_without_the_word_nothing_goes_out(ready, capsys):
    t, mock, client = ready
    assert s.main(line(t, "r1", "--budget", "100"), client()) == 0
    assert "70 credits" in capsys.readouterr().out and mock.posts_by_task["atlasGenerate"] == 0
    body = json.loads((t / "w/r1.json").read_text())
    assert len(body["contextFrames"]) == 2 and body["enhancePrompt"] is False and "confidence" not in json.dumps(body)


def test_sent_once_and_known_afterwards(ready, capsys):
    t, mock, client = ready
    s.main(line(t, "r1", "--budget", "200", "--paid-send"), client())
    assert mock.posts_by_task["atlasGenerate"] == 1
    op = json.loads((t / "w/r1/operation.json").read_text())["response"]["frames"]
    assert all((t / "w/r1" / f["imageAsset"]["path"]).is_file() and (t / "w/r1" / f["depth"]["depthAsset"]["path"]).is_file() for f in op) and len(op) == 3
    with pytest.raises(SystemExit):
        s.main(line(t, "r1", "--budget", "200", "--paid-send"), client())
    s.main(line(t, "r2", "--context", "images/r1_01.jpg,r1_02", "--leave-out", "001"), client())
    assert "3 frames go along (1 of the walk)" in capsys.readouterr().out and mock.posts_by_task["atlasGenerate"] == 1


def test_names_of_a_scene_folder_become_names_of_views(ready, capsys):
    t, mock, client = ready
    s.main(line(t, "r1", "--budget", "200", "--paid-send"), client())
    (t / "scene").mkdir()
    (t / "scene/views.json").write_text(json.dumps({"frames": [{"file": "images/000.jpg", "name": "000"}, {"file": "images/004.jpg", "name": "r1_02"}]}))
    (t / "picked.json").write_text(json.dumps(["images/000.jpg", "images/004.jpg"]))
    s.main(line(t, "r2", "--context", str(t / "picked.json"), "--scene", str(t / "scene")), client())
    known = {k["image"]: k["name"] for k in json.loads((t / "w/known.json").read_text())}
    assert [known[f["imageAsset"]["assetId"]] for f in json.loads((t / "w/r2.json").read_text())["contextFrames"]] == ["000", "001", "r1_02"]


def test_the_cap_counts_all_requests_of_the_folder(ready):
    t, mock, client = ready
    s.main(line(t, "r1", "--budget", "100", "--paid-send"), client())
    with pytest.raises(SystemExit):
        s.main(line(t, "r2", "--budget", "999", "--paid-send"), client())                       # the same request under another name
    with pytest.raises(SystemExit):
        s.main(line(t, "r2", "--budget", "100", "--paid-send", "--seed", "2"), client())
    with pytest.raises(SystemExit):
        s.main(line(t, "r3", "--paid-send"), client())
    assert mock.posts_by_task["atlasGenerate"] == 1


def test_what_the_service_would_refuse_is_said_before(ready, tmp_path):
    t, mock, client = ready
    for cams in ([cam(0, 128, 72)], [cam(0)] * 33, [], [{"extrinsics": {}, "intrinsics": cam(0)["intrinsics"]}]):
        (t / "cams.json").write_text(json.dumps(cams))
        with pytest.raises(SystemExit):
            s.main(line(t, "r9", "--budget", "9999", "--paid-send"), client())
    (t / "cams.json").write_text(json.dumps([cam(0)]))
    with pytest.raises(SystemExit):
        s.main(line(t, "r9", "--context", "r7_01"), client())
    assert not mock.posts_by_task["atlasGenerate"]


def test_two_requests_at_once_lose_no_views(ready, monkeypatch):
    """r2 is sent and comes home while r1 is still on its way: both are known afterwards."""
    t, mock, client = ready
    fetch = s.fetch

    def slow(c, response, folder, name):
        if name == "r1":
            s.main(line(t, "r2", "--budget", "200", "--paid-send", "--seed", "2"), client())
        return fetch(c, response, folder, name)

    monkeypatch.setattr(s, "fetch", slow)
    s.main(line(t, "r1", "--budget", "200", "--paid-send"), client())
    names = [k["name"] for k in json.loads((t / "w/known.json").read_text())]
    assert sorted(names) == ["000", "001", *[f"r{r}_0{i}" for r in (1, 2) for i in range(3)]]
