"""S5b (spec §2 Strategies, Appendix C): the generation strategies on the in-process mock.

Every POSTed body stays within its strategy limits and a 31-target chisel request is refused locally;
``enhancePrompt`` is false in every body and two scenes of one project POST compose (and the posed input) once;
anchored batch 2 carries the posed input + the 10 batch-1 frames nearest its centroid; the long-rollout preflight
refuses an off-centre principal point and a context of another aspect before any POST; restyle sends no context
without ``send_rgb`` (RGB renders without depth with it); a frame without depth gets our render; a failed batch's
planned context frames are replaced by renders."""
import pytest
from PIL import Image

from gigasplat.api.assets import AssetCache, LocalAsset
from gigasplat.api.client import AtlasClient
from gigasplat.api.mock import MockAtlas
from gigasplat.examples.synthetic_canal import reduced_canal
from gigasplat.gen import (STRATEGY_CLASSES, AnchoredBatches, ChiselDepth, LimitError, LongRollout, PreflightError,
                           Restyle, Session)
from gigasplat.geometry import spz
from gigasplat.geometry.camera import Camera, camera_id, look_at
from gigasplat.jobs.budget import BudgetGuard
from gigasplat.jobs.journal import Journal
from gigasplat.plan.batching import INPUT_FRAME, STRATEGIES, Request, make_requests
from gigasplat.plan.chunks import Box

PROMPT = "a canal at dusk"


@pytest.fixture(scope="module")
def scene():
    return reduced_canal(40.0, 2.0)


@pytest.fixture
def png(tmp_path):
    path = tmp_path / "input.png"
    Image.new("RGB", (16, 9), (200, 100, 50)).save(path)
    return path


DOWNSCALE = 16  # mock frames and level l−1 renders at 1/16 of the size (80×45 for 1280×720): ~10 ms per render


def new_mock(scene):
    return MockAtlas(scene, splats_per_run=500, render_downscale=DOWNSCALE)


def new_session(mock, scene, work, name="s", journal=None) -> Session:
    client = AtlasClient.for_mock(mock, sleep=lambda s: None, asset_cache=AssetCache(work / "assets.jsonl"))
    return Session(client, journal or Journal(work / "journal.jsonl"), BudgetGuard.for_backend("mock", None),
                   project="p", scene=name, work=work / name, previous=scene, render_downscale=DOWNSCALE)


def level_cameras(n, level=1, size=(1280, 720)):
    cams = []
    for i in range(n):
        x = 2.0 + 34.0 * i / max(n - 1, 1)
        z = 6.0 if i % 2 else -6.0
        cams.append(Camera.from_hfov(camera_id(level, i + 1), level, look_at((x, 2.5, z), (x + 3.0, 0.5, 0.0)), 60.0,
                                     *size))
    return cams


def start(session, png):
    """L0 steps 1-2: posed input + composed prompt."""
    inp = session.pose_input(png)
    session.compose(inp.image_asset, PROMPT)
    return inp


def plan(strategy, cams, inp=None):
    ids, centres = ([INPUT_FRAME], [inp.camera.centre]) if inp is not None else ((), None)
    return make_requests(strategy, cams[0].level, cams, ids, centres, backend="mock")


def bodies(mock, task):
    return [r["body"] for r in mock.task_requests(task)]


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_every_request_within_limits(scene, tmp_path, png):
    cams = level_cameras(4)
    for strategy in STRATEGIES:
        mock = new_mock(scene)
        s = new_session(mock, scene, tmp_path / strategy)
        inp = start(s, png)
        reqs = plan(strategy, cams, inp)
        assert len(STRATEGY_CLASSES[strategy]().run_level(s, reqs, cams)) == 4
        task = "atlasChisel" if strategy == "chisel-depth" else "atlasGenerate"
        posted = bodies(mock, task)
        assert len(posted) == len(reqs) >= 1
        for b in posted:
            assert b["returnDepth"] is True
            if strategy == "chisel-depth":
                t, c = len(b["targetFrames"]), len(b.get("contextFrames", []))
                assert t <= 30 and 4 * t + c <= 128
                assert all([f["camera"]["intrinsics"][k] for k in ("width", "height")] == [1280, 720]
                           and f["depth"]["maskAsset"]["assetId"] for f in b["targetFrames"])
                continue
            t, c = len(b["targetCameras"]), len(b["contextFrames"])
            assert c >= 1 and len({tuple(p["extrinsics"]["position"]) for p in b["targetCameras"]}) >= 2
            assert (t <= 32 and c <= 11) if strategy == "anchored-batches" else t + c <= 128
    # a 31-target chisel request (4·31 = 124 slots without context) is refused locally: nothing POSTed
    many = level_cameras(31, level=2)
    big = Request("L2-G9999", "atlasChisel", 2, targets=[{"camera_id": c.id} for c in many])
    with pytest.raises(LimitError, match="31 targets"):
        ChiselDepth().run_request(s, big, {c.id: c for c in many})
    assert mock.posts_by_task["atlasChisel"] == len(reqs)


def test_enhance_prompt_false_and_compose_once_per_project(scene, tmp_path, png):
    mock, journal = new_mock(scene), Journal(tmp_path / "journal.jsonl")
    cams = level_cameras(4)
    roi = Box.from_minmax((0.0, -1.0, -10.0), (40.0, 6.0, 10.0)).to_roi()
    prompts = []
    for name, strategy, refine in (("a", AnchoredBatches(), True), ("b", ChiselDepth(), False)):
        s = new_session(mock, scene, tmp_path, name, journal)
        inp = start(s, png)
        prompts.append(s.prompt)
        assert len(strategy.run_level(s, plan(strategy.name, cams, inp), cams)) == 4
        out = s.recon("L1-R0000", 1, [INPUT_FRAME] + [c.id for c in cams], roi=roi, refine=refine)
        assert len(spz.read_spz(out)) == 500
    assert mock.posts_by_task["atlasComposePrompt"] == 1 and mock.posts_by_task["images2PosedRGBD"] == 1
    assert prompts[0] == prompts[1] and prompts[0].startswith("mock:")
    posted = [b for t in ("atlasGenerate", "atlasChisel", "posedImages2Splats") for b in bodies(mock, t)]
    assert len(posted) == 4
    assert all(b["enhancePrompt"] is False and b["prompt"] == prompts[0] for b in posted)
    assert [b["refine"] for b in bodies(mock, "posedImages2Splats")] == [True, False]


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_anchored_context_holds_accepted_neighbours(scene, tmp_path, png):
    mock = new_mock(scene)
    s = new_session(mock, scene, tmp_path)
    inp = start(s, png)
    cams = level_cameras(34, size=(528, 704))  # two batches; the smallest frame size keeps the mock fast
    reqs = plan("anchored-batches", cams, inp)
    assert len(reqs) == 2
    AnchoredBatches().run_level(s, reqs, cams)
    b1, b2 = bodies(mock, "atlasGenerate")
    batch1 = {t["camera_id"] for t in reqs[0].targets}
    assert reqs[1].context[0] == INPUT_FRAME and len(reqs[1].context) == 11 and set(reqs[1].context[1:]) <= batch1
    assert [f["imageAsset"]["assetId"] for f in b2["contextFrames"]] == [s.frames.get(i).image_asset
                                                                          for i in reqs[1].context]
    # batch 1 has no accepted neighbour yet: the posed input + 10 renders of level l−1
    assert [f["imageAsset"]["assetId"] for f in b1["contextFrames"]] == [inp.image_asset] + [
        s.renders[r.split(":", 1)[1]].image_asset for r in reqs[0].context[1:]]


def test_failed_batch_context_falls_back_to_renders(scene, tmp_path, png):
    mock = new_mock(scene)
    s = new_session(mock, scene, tmp_path)
    inp = start(s, png)
    cams = level_cameras(4, size=(528, 704))
    first, second = [{"camera_id": c.id} for c in cams[:2]], [{"camera_id": c.id} for c in cams[2:]]
    reqs = [Request("L1-G0000", "atlasGenerate", 1, targets=first, context=[INPUT_FRAME], return_depth=True),
            Request("L1-G0001", "atlasGenerate", 1, targets=second, context=[INPUT_FRAME, cams[1].id, cams[0].id],
                    return_depth=True)]
    mock.inject("atlasGenerate", 422)
    frames = AnchoredBatches().run_level(s, reqs, cams)
    assert [f.id for f in frames] == [cams[2].id, cams[3].id]
    assert [ln["state"] for ln in s.journal.lines() if ln["task"] == "atlasGenerate"] == [
        "submitting", "failed", "submitting", "submitted", "succeeded"]
    b2 = bodies(mock, "atlasGenerate")[1]
    assert [f["imageAsset"]["assetId"] for f in b2["contextFrames"]] == [inp.image_asset] + [
        s.renders[c.id].image_asset for c in (cams[1], cams[0])]


def test_rollout_preflight_refuses_off_centre_principal_point(scene, tmp_path, png):
    mock = new_mock(scene)
    s = new_session(mock, scene, tmp_path)
    inp = start(s, png)
    cams = level_cameras(3)
    c = cams[1]  # the refused requests use other camera ids (renders are cached per camera id)
    off = [Camera(camera_id(1, 11 + i), 1, x.c2w, x.fx, x.fy, 0.6 * x.width if x is c else x.cx, x.cy, x.width,
                  x.height) for i, x in enumerate(cams)]
    with pytest.raises(PreflightError, match="off-centre"):
        LongRollout().run_request(s, plan("long-rollout", off, inp)[0], {x.id: x for x in off})
    wide = [Camera.from_hfov(camera_id(1, 21 + i), 1, x.c2w, 60.0, 960, 720) for i, x in enumerate(cams)]
    with pytest.raises(PreflightError, match="aspect"):
        LongRollout().run_request(s, plan("long-rollout", wide, inp)[0], {x.id: x for x in wide})
    assert mock.posts_by_task["atlasGenerate"] == 0
    assert not [ln for ln in s.journal.lines() if ln["task"] == "atlasGenerate"]
    assert len(LongRollout().run_request(s, plan("long-rollout", cams, inp)[0], {x.id: x for x in cams})) == 3


@pytest.mark.parametrize("send_rgb", [False, True])
def test_restyle_context_only_with_send_rgb(scene, tmp_path, send_rgb):
    mock = new_mock(scene)
    s = new_session(mock, scene, tmp_path)
    style = tmp_path / "style.png"
    Image.new("RGB", (8, 8), (10, 200, 30)).save(style)
    cams = level_cameras(4)
    reqs = plan("chisel-depth", cams)
    assert len(Restyle("papyrus relief", send_rgb, style).run_level(s, reqs, cams)) == 4
    (b,) = bodies(mock, "atlasChisel")
    assert mock.posts_by_task["atlasComposePrompt"] == 0
    assert b["prompt"] == "papyrus relief" and b["enhancePrompt"] is False
    assert b["styleReferenceImageAsset"]["assetId"] == s.upload(style)
    assert all(t["depth"]["depthAsset"]["assetId"] and t["depth"]["maskAsset"]["assetId"] for t in b["targetFrames"])
    ctx = b.get("contextFrames", [])
    if not send_rgb:
        assert ctx == []
    else:
        assert [f["imageAsset"]["assetId"] for f in ctx] == [s.renders[r.split(":", 1)[1]].image_asset
                                                             for r in reqs[0].context]
        assert len(ctx) == 4 and all("depth" not in f for f in ctx)


def test_frame_without_depth_gets_render_depth(scene, tmp_path, png, monkeypatch):
    mock = new_mock(scene)
    s = new_session(mock, scene, tmp_path)
    inp = start(s, png)
    orig = mock._do_atlasGenerate

    def first_without_depth(body):
        out = orig(body)
        out["frames"][0].pop("depth")
        return out

    monkeypatch.setattr(mock, "_do_atlasGenerate", first_without_depth)
    cams = level_cameras(3)
    frames = LongRollout().run_request(s, plan("long-rollout", cams, inp)[0], {x.id: x for x in cams})
    assert frames[0].depth_source == "numpy" and frames[0].depth_asset == s.renders[cams[0].id].depth_asset
    assert [f.depth_source for f in frames[1:]] == ["atlas", "atlas"]
    assert LocalAsset.from_path(frames[1].depth_path).content_type == "image/x-exr"
