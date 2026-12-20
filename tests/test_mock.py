"""S5a (spec §5.1): the in-process Atlas mock validates every body against the OpenAPI (unknown field → 422) and
behaves as specified: same Idempotency-Key → same operation, polls_until_done, injected 429 + Retry-After,
images2PosedRGBD input camera and depth, generate renders, posedImages2Splats count inside the ROI, compose prompt.
Every 2xx answer of the mock is checked against its OpenAPI response schema (``check_responses``)."""
import hashlib
import json

import httpx
import numpy as np
import pytest

from gigasplat.api import convert
from gigasplat.api.mock import MockAtlas
from gigasplat.examples.synthetic_canal import input_camera, reduced_canal
from gigasplat.geometry import spz
from gigasplat.geometry.exr import read_depth
from gigasplat.jobs.prices import api_data

BASE = api_data()["base_url"]


@pytest.fixture(scope="module")
def scene():
    return reduced_canal(40.0, 2.0)


@pytest.fixture
def mock(scene):
    return MockAtlas(scene, splats_per_run=1000)


@pytest.fixture
def http(mock):
    with httpx.Client(base_url=BASE, transport=mock.transport, headers={api_data()["auth_header"]: "k"}) as c:
        yield c


def post(http, task, body, key=None):
    return http.post(f"/tasks:{task}", json=body, headers={"Idempotency-Key": key} if key else None)


def ready(mock, n=1):
    return [mock.add_asset(b"x", "image/jpeg", f"a{i}.jpg") for i in range(n)]


def cam_json():
    return convert.camera_to_pinhole(input_camera()).model_dump(mode="json")


def test_unknown_field_is_422(mock, http):
    (a,) = ready(mock)
    good = {"frames": [{"imageAsset": {"assetId": a}}], "prompt": "canal"}
    r = post(http, "atlasComposePrompt", {**good, "promt": "typo"})
    assert r.status_code == 422 and "promt" in json.dumps(r.json())
    gen = {"contextFrames": [{"imageAsset": {"assetId": a}, "camera": cam_json(),
                              "depth": {"depthAsset": {"assetId": a}}}],
           "targetCameras": [{"pose": cam_json()["extrinsics"], "intrinsics": cam_json()["intrinsics"]}]}
    assert post(http, "atlasGenerate", gen).status_code == 422  # nested: `pose` instead of `extrinsics`
    assert post(http, "atlasComposePrompt", {"prompt": "no frames"}).status_code == 422  # required missing
    aid = http.post("/assets", json={"asset": {"displayName": "a"}}).json()["id"]
    assert http.post(f"/assets/{aid}:createUploadUrl", json={"contentType": "image/png"}).status_code == 422
    assert not mock.operations
    assert post(http, "atlasComposePrompt", good).status_code == 201
    unknown = {"frames": [{"imageAsset": {"assetId": "asset_nope"}}]}
    assert post(http, "atlasComposePrompt", unknown).status_code == 422


def test_same_key_same_operation_and_polls(mock, http):
    (a,) = ready(mock)
    body = {"frames": [{"imageAsset": {"assetId": a}}], "prompt": "canal"}
    one, two = (post(http, "atlasComposePrompt", body, "k1").json() for _ in range(2))
    three = post(http, "atlasComposePrompt", body, "k2").json()
    assert one["id"] == two["id"] != three["id"] and not one["done"]
    assert mock.posts_by_key == {"k1": 2, "k2": 1} and mock.posts_by_task["atlasComposePrompt"] == 3
    mock.polls_until_done = 2
    first = http.post(f"/operations/{three['id']}:wait", json={"timeoutSecs": 30}).json()
    second = http.get(f"/operations/{three['id']}").json()
    assert not first["done"] and second["done"] and second["error"] is None
    content = {"frames": [{"imageAsset": {"assetId": "sha256:" + hashlib.sha256(mock.assets[a]["data"]).hexdigest()}}],
               "prompt": "canal"}  # outputs follow the asset bytes, not the asset id
    assert mock.content(body) == content
    sha8 = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:8]
    assert second["response"]["enhancedPrompt"] == f"mock:{sha8}"
    listed = http.get("/operations", params={"pageSize": 1}).json()["operations"]
    assert len(listed) == 1


def test_injected_429_carries_retry_after(mock, http):
    (a,) = ready(mock)
    mock.inject("atlasComposePrompt", 429, retry_after=3)
    r = post(http, "atlasComposePrompt", {"frames": [{"imageAsset": {"assetId": a}}]}, "k")
    assert r.status_code == 429 and r.headers["Retry-After"] == "3"
    assert post(http, "atlasComposePrompt", {"frames": [{"imageAsset": {"assetId": a}}]}, "k").status_code == 201


def done_response(mock, http, task, body):
    op = post(http, task, body).json()
    return http.post(f"/operations/{op['id']}:wait", json={"timeoutSecs": 30}).json()["response"]


def test_images2posed_and_generate_renders(mock, http, tmp_path):
    (a,) = ready(mock)
    res = done_response(mock, http, "images2PosedRGBD",
                        {"frames": [{"imageAsset": {"assetId": a}}], "targetResolution": [1280, 720]})
    f = res["frames"][0]
    cam = convert.pinhole_to_camera(f["camera"])
    np.testing.assert_allclose(cam.c2w, input_camera().c2w, atol=1e-12)
    assert (cam.width, cam.height, cam.fx) == (1280, 720, input_camera().fx)
    (tmp_path / "d.exr").write_bytes(mock.assets[f["depth"]["depthAsset"]["assetId"]]["data"])
    depth = read_depth(tmp_path / "d.exr")
    assert depth.shape == (720, 1280) and 0.3 < np.isfinite(depth).mean() < 1.0
    assert np.all(np.isfinite(f["centroidWorld"]))
    body = {"contextFrames": [{"imageAsset": {"assetId": a}, "camera": cam_json(),
                               "depth": {"depthAsset": {"assetId": a}}}],
            "targetCameras": [cam_json(), cam_json()], "prompt": "p", "enhancePrompt": False, "returnDepth": True}
    frames = done_response(mock, http, "atlasGenerate", body)["frames"]
    assert len(frames) == 2 and all("depth" in fr for fr in frames)
    assert mock.assets[frames[0]["imageAsset"]["assetId"]]["mimeType"] == "image/jpeg"
    (tmp_path / "g.exr").write_bytes(mock.assets[frames[0]["depth"]["depthAsset"]["assetId"]]["data"])
    np.testing.assert_allclose(read_depth(tmp_path / "g.exr"), depth, rtol=1e-5)  # same camera, same render
    no_depth = done_response(mock, http, "atlasGenerate", {**body, "returnDepth": False})["frames"]
    assert all("depth" not in fr for fr in no_depth)


def test_splats_inside_the_roi(mock, http, scene):
    a, b = ready(mock, 2)
    frame = lambda x: {"imageAsset": {"assetId": x}, "camera": cam_json(),  # noqa: E731
                       "depth": {"depthAsset": {"assetId": x}}}
    roi = {"frame": {"position": [5, 1, 0], "quaternion": [0, 0, 0, 1]}, "halfExtents": [5, 3, 12]}
    res = done_response(mock, http, "posedImages2Splats", {"posedFrames": [frame(a), frame(b)],
                                                           "regionOfInterest": roi})
    assert list(res["refinedSplats"]) == ["1000"]
    s = spz.decode(mock.assets[res["refinedSplats"]["1000"]["assetId"]]["data"])
    assert len(s.pos) == 1000
    assert np.all(convert.roi_contains({**roi, "halfExtents": [5.01, 3.01, 12.01]}, s.pos))
    draft = done_response(mock, http, "posedImages2Splats", {"posedFrames": [frame(a), frame(b)], "refine": False})
    s2 = spz.decode(mock.assets[draft["draftSplat"]["assetId"]]["data"])
    assert len(s2.pos) == 1000 and s2.pos[:, 0].max() > 30  # no ROI: the whole scene
