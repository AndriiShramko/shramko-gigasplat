"""download.py takes a frame's camera from the walk (the camera later requests send with it as context), not from
the posed photo's own images2PosedRGBD response: the web app turns that world about +Y before the walk (36.87 deg
in both of his accounts), and the generated frames live in the walk's world."""
from __future__ import annotations

import json
import math
import os
import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "web_import"
INTR = {"cx": 64.0, "cy": 36.0, "fx": 95.0, "fy": 95.0, "width": 128, "height": 72}


def _cam(q, pos):
    return {"extrinsics": {"coordinateSystem": "rub", "position": list(pos), "quaternion": list(q)},
            "intrinsics": dict(INTR)}


def _yaw_q(deg, pitch_q=(0.11, 0.0, 0.0, 0.9939)):
    """Pre-multiply a pitch quaternion (x, y, z, w) by a world yaw about +Y."""
    h = math.radians(deg) / 2
    a = (0.0, math.sin(h), 0.0, math.cos(h))
    bx, by, bz, bw = pitch_q
    ax, ay, az, aw = a
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


POSED = _cam((0.11, 0.0, 0.0, 0.9939), (0.0, 0.757, 0.0))          # the posing op's answer for the photo
WALK0 = _cam(_yaw_q(36.87), (0.0, 0.757, 0.0))                      # the same photo as the walk sends it
GEN1 = _cam(_yaw_q(36.0, (0.098, 0.0, 0.0, 0.9952)), (-0.49, 0.74, -0.68))


def _fake_walk(out: pathlib.Path):
    (out / "ops").mkdir(parents=True)
    index = [{"id": "op0", "task": "images2PosedRGBD", "createdAtSecs": 1, "time": "t0"},
             {"id": "op1", "task": "atlasGenerate", "createdAtSecs": 2, "time": "t1"},
             {"id": "op2", "task": "atlasGenerate", "createdAtSecs": 3, "time": "t2"}]

    def resp(k, cam):
        return {"camera": cam, "imageAsset": {"assetId": f"img{k}"},
                "depth": {"depthAsset": {"assetId": f"d{k}"}, "confidenceAsset": {"assetId": f"c{k}"}}}

    gen1_noisy = json.loads(json.dumps(GEN1))                       # float noise only: must not count as different
    gen1_noisy["extrinsics"]["position"][0] += 1e-12
    traces = {
        "op0": {"request": {"frames": [{"imageAsset": {"assetId": "srcA"}, "camera": None}]},
                "response": {"frames": [resp(0, POSED)]}},
        "op1": {"request": {"contextFrames": [{"imageAsset": {"assetId": "img0"}, "camera": WALK0}],
                            "targetCameras": [GEN1]},
                "response": {"frames": [resp(1, GEN1)]}},
        "op2": {"request": {"contextFrames": [{"imageAsset": {"assetId": "img0"}, "camera": WALK0},
                                              {"imageAsset": {"assetId": "img1"}, "camera": gen1_noisy}]},
                "response": {"frames": [resp(2, GEN1)]}}}
    (out / "index.json").write_text(json.dumps(index), encoding="utf-8")
    for k, t in traces.items():
        (out / "ops" / f"{k}.trace.json").write_text(json.dumps(t), encoding="utf-8")
    (out / "frames").mkdir()
    (out / "source").mkdir()
    for k in (0, 1, 2):
        for name in (f"{k:03d}.jpg", f"{k:03d}-depth.exr", f"{k:03d}-confidence.png"):
            (out / "frames" / name).write_bytes(b"x")
    (out / "source" / "source_00_srcA.jpg").write_bytes(b"x")


@pytest.mark.skipif(sys.platform != "win32", reason="scripts/web_import reads the Windows registry: see tricks/WANTED.md")
def test_photo_camera_comes_from_the_walk(tmp_path):
    out = tmp_path / "work" / "web_t2"
    _fake_walk(out)
    env = {k: v for k, v in os.environ.items() if k not in ("WEB_IMPORT_OUT", "WEB_IMPORT_TAG")}
    r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "download.py"), "--out", str(out)], cwd=tmp_path,
                       env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    cams = [f["camera"] for f in json.loads((out / "cameras.json").read_text(encoding="utf-8"))["frames"]]
    frames = json.loads((out / "frames.json").read_text(encoding="utf-8"))["frames"]
    # the photo: the walk's camera (yawed 36.87 deg), its own answer kept aside
    assert cams[0]["extrinsics"] == WALK0["extrinsics"]
    assert cams[0]["intrinsics"] == INTR
    assert frames[0]["camera_response"]["extrinsics"] == POSED["extrinsics"]
    # generated frames: their own response, float noise in a later context does not replace it
    assert cams[1]["extrinsics"] == GEN1["extrinsics"] and "camera_response" not in frames[1]
    assert cams[2]["extrinsics"] == GEN1["extrinsics"] and "camera_response" not in frames[2]
