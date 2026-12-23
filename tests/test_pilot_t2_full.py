"""The one refined run of up to 512 frames: a body the service would refuse never leaves, and no yes means no run."""
import copy
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
full = pytest.importorskip("t2_full")


def body(tmp_path, n=3):
    frames = []
    for i in range(n):
        for kind in ("image", "depth", "mask"):
            (tmp_path / f"{kind}{i}").write_bytes(b"x")
        a = {k: {"assetId": f"{full.p1.LOCAL}{(tmp_path / f'{k}{i}').as_posix()}"} for k in ("image", "depth", "mask")}
        frames.append(dict(imageAsset=a["image"], depth=dict(depthAsset=a["depth"]), maskAsset=a["mask"],
                           camera=dict(extrinsics=dict(position=[i, 0, 0], quaternion=[0, 0, 0, 1]), intrinsics=dict(width=1280, height=720))))
    return dict(posedFrames=frames)


def test_good_body_passes(tmp_path):
    assert full.check(body(tmp_path)) == []


@pytest.mark.parametrize("spoil", [
    lambda f: f[1].pop("maskAsset"),
    lambda f: f[1]["depth"].pop("depthAsset"),
    lambda f: f[1].update(imageAsset=f[0]["imageAsset"]),
    lambda f: f[1]["camera"]["intrinsics"].update(width=640),
    lambda f: f[1]["camera"]["extrinsics"].update(quaternion=[0, 0, 0, 2]),
    lambda f: f[1]["imageAsset"].update(assetId=full.p1.LOCAL + "nowhere.jpg"),
    lambda f: f[1:].clear() or f.__delitem__(slice(1, None)),
])
def test_bad_body_is_named(tmp_path, spoil):
    b = copy.deepcopy(body(tmp_path))
    spoil(b["posedFrames"])
    assert full.check(b)


def test_no_yes_no_run(tmp_path, monkeypatch):
    monkeypatch.setattr(full.wide, "LIMIT", tmp_path / "limit.json")
    (tmp_path / "limit.json").write_text(json.dumps({"views_and_drafts": 10000, "full": {full.p1.PROFILE: 500}}), encoding="utf-8")
    with pytest.raises(SystemExit):
        full.allowed(tmp_path)
    (tmp_path / "limit.json").write_text(json.dumps({"full": {full.p1.PROFILE: 5000}}), encoding="utf-8")
    full.allowed(tmp_path)
