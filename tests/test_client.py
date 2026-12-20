"""S5a (spec §5.2, §6): the Atlas client against the in-process mock.

Upload flow (create → upload URL → PUT without the key → complete, cached per profile), Idempotency-Key = journal key,
wait loop, 402 stops the run, 429 retries the same key after Retry-After, 422 is not retried, 5xx backs off 2, 4 s,
an operation error fails the line, downloads by createReadUrl and by url never carry the key."""
import pytest
from PIL import Image

from gigasplat.api import convert
from gigasplat.api import models as M
from gigasplat.api.assets import AssetCache, LocalAsset
from gigasplat.api.client import AtlasClient, RunStopped, TransientError
from gigasplat.api.mock import MockAtlas
from gigasplat.examples.synthetic_canal import input_camera, reduced_canal
from gigasplat.jobs.budget import BudgetGuard
from gigasplat.jobs.journal import Journal, TaskRequest

KEY = "wlt-api-key"


@pytest.fixture(scope="module")
def scene():
    return reduced_canal(40.0, 2.0)


@pytest.fixture
def mock(scene):
    return MockAtlas(scene, splats_per_run=1000)


@pytest.fixture
def env(mock, tmp_path):
    sleeps = []
    client = AtlasClient.for_mock(mock, sleep=sleeps.append, asset_cache=AssetCache(tmp_path / "assets.jsonl"))
    Image.new("RGB", (16, 9), (200, 100, 50)).save(tmp_path / "input.png")
    asset = LocalAsset.from_path(tmp_path / "input.png")
    return client, Journal(tmp_path / "journal.jsonl"), BudgetGuard.for_backend("mock", None), asset, sleeps


def compose(client, aid, prompt="canal"):
    body = M.body(M.AtlasComposePromptRequest(frames=[M.AtlasComposePromptImageInput(imageAsset=M.TaskAsset(
        assetId=aid))], prompt=prompt))
    # one logical step per prompt: a step that ran once is frozen (review M1), these are independent requests
    return TaskRequest(project="p", scene="s", level=0, request_id=f"L0-P-{prompt}", task="atlasComposePrompt", body=body,
                       credits_est=40.0, price_known=False, profile="mock", backend="mock",
                       asset_hashes=dict(client.asset_hashes))


def test_upload_flow_and_cache(env, mock, tmp_path):
    client, *_, asset, _ = env
    aid = client.upload(asset)
    steps = [(r["method"], r["host"], r["path"].rsplit("/", 1)[-1]) for r in mock.requests]
    assert steps == [("POST", "api.atlas.worldlabs.ai", "assets"),
                     ("POST", "api.atlas.worldlabs.ai", f"{aid}:createUploadUrl"),
                     ("PUT", "mock.invalid", aid),
                     ("POST", "api.atlas.worldlabs.ai", f"{aid}:completeUpload")]
    put = mock.requests[2]
    assert KEY not in put["headers"] and put["headers"]["content-type"] == "image/png"
    assert all(r["headers"][KEY] == "***" for r in mock.requests if r["host"] != "mock.invalid")
    assert mock.requests[3]["body"] == {"width": 16, "height": 9}
    assert mock.assets[aid]["state"] == "READY" and mock.assets[aid]["data"] == asset.read_bytes()
    assert client.asset_hashes[aid] == asset.sha256
    again = AtlasClient.for_mock(mock, asset_cache=AssetCache(tmp_path / "assets.jsonl"))
    assert again.upload(asset) == aid and len(mock.requests) == 4  # cached per profile: no new call
    other = AtlasClient.for_mock(mock, profile="other", asset_cache=AssetCache(tmp_path / "assets.jsonl"))
    assert other.upload(asset) != aid


def test_idempotency_key_sent_and_reused(env, mock):
    client, journal, guard, asset, _ = env
    req = compose(client, client.upload(asset))
    res = client.run_task(journal, req, guard)
    assert res.succeeded and res.line["idem_key"] == req.key
    posts = mock.task_requests("atlasComposePrompt")
    assert [p["headers"].get("idempotency-key") for p in posts] == [req.key]
    assert res.response().enhancedPrompt.startswith("mock:")
    again = client.run_task(journal, req, guard)  # succeeded in the journal: reuse, no POST
    assert len(mock.task_requests("atlasComposePrompt")) == 1
    assert again.response().enhancedPrompt == res.response().enhancedPrompt


def test_wait_loop(env, mock):
    client, journal, guard, asset, _ = env
    mock.polls_until_done = 3
    res = client.run_task(journal, compose(client, client.upload(asset)), guard)
    waits = [r for r in mock.requests if r["path"].endswith(f"{res.line['op_id']}:wait")]
    assert len(waits) == 3 and all(w["body"] == {"timeoutSecs": 30} for w in waits) and res.succeeded


def test_402_stops_the_run(env, mock):
    client, journal, guard, asset, _ = env
    mock.inject("atlasComposePrompt", 402)
    req = compose(client, client.upload(asset))
    with pytest.raises(RunStopped):
        client.run_task(journal, req, guard)
    last = journal.lines()[-1]
    assert (last["state"], last["error_code"]) == ("failed", "402")
    assert mock.posts_by_key[req.key] == 1 and not mock.operations


def test_429_retries_the_same_key(env, mock):
    client, journal, guard, asset, sleeps = env
    mock.inject("atlasComposePrompt", 429, retry_after=1, times=2)
    req = compose(client, client.upload(asset))
    assert client.run_task(journal, req, guard).succeeded
    assert dict(mock.posts_by_key) == {req.key: 3} and sleeps == [1, 1]
    mock.inject("atlasComposePrompt", 429, times=5)  # no Retry-After: 10 s each, 5 tries, then give up
    req2 = compose(client, req.body["frames"][0]["imageAsset"]["assetId"], prompt="other")
    with pytest.raises(TransientError):
        client.run_task(journal, req2, guard)
    assert sleeps[2:] == [10.0] * 4 and journal.lines()[-1]["state"] == "submitting"
    assert client.run_task(journal, req2, guard).succeeded  # resume: same key again
    assert mock.posts_by_key[req2.key] == 6 and len(mock.posts_by_key) == 2


def test_422_is_not_retried(env, mock):
    client, journal, guard, asset, _ = env
    aid = client.upload(asset)
    mock.inject("atlasComposePrompt", 422)
    res = client.run_task(journal, compose(client, aid), guard)
    assert (res.line["state"], res.line["error_code"]) == ("failed", "422")
    bad = compose(client, aid, prompt="typo")
    bad.body["promt"] = bad.body.pop("prompt")  # schema validation in the mock
    res = client.run_task(journal, bad, guard)
    assert (res.line["state"], res.line["error_code"]) == ("failed", "422")
    assert sum(mock.posts_by_key.values()) == 2 and not mock.operations


def test_5xx_backoff_and_operation_error(env, mock):
    client, journal, guard, asset, sleeps = env
    aid = client.upload(asset)
    mock.inject("atlasComposePrompt", 500, times=2)
    req = compose(client, aid)
    assert client.run_task(journal, req, guard).succeeded
    assert sleeps == [2, 4] and mock.posts_by_key[req.key] == 3
    mock.inject("atlasComposePrompt", "op_error")
    res = client.run_task(journal, compose(client, aid, prompt="fails"), guard)
    assert (res.line["state"], res.line["error_code"]) == ("failed", "13")


def test_downloads_never_carry_the_key(env, mock, tmp_path):
    client, journal, guard, asset, _ = env
    aid = client.upload(asset)
    cam = convert.camera_to_pinhole(input_camera())
    ctx = M.PosedRGBDAsset(imageAsset=M.TaskAsset(assetId=aid), camera=cam,
                           depth=M.LinearDepthBufferAsset(depthAsset=M.TaskAsset(assetId=aid)))
    body = M.body(M.AtlasGenerateRequest(contextFrames=[ctx], targetCameras=[cam], prompt="mock:x"))
    req = TaskRequest(project="p", scene="s", level=0, request_id="L0-G0000", task="atlasGenerate", body=body,
                      credits_est=80.0, price_known=False, profile="mock", backend="mock",
                      asset_hashes=dict(client.asset_hashes))
    frame = client.run_task(journal, req, guard).response().frames[0]
    got = client.download(frame.imageAsset, tmp_path / "out" / "f.jpg")
    assert got.read_bytes() == mock.assets[frame.imageAsset.assetId]["data"]
    by_url = client.download(M.TaskAsset(url=f"https://mock.invalid/read/{frame.depth.depthAsset.assetId}"),
                             tmp_path / "out" / "d.exr")
    assert by_url.read_bytes() == mock.assets[frame.depth.depthAsset.assetId]["data"]
    reads = [r for r in mock.requests if r["host"] == "mock.invalid" and r["method"] == "GET"]
    assert len(reads) == 2 and all(KEY not in r["headers"] for r in reads)
    assert client.asset_hashes[frame.imageAsset.assetId] == LocalAsset.from_path(got).sha256
