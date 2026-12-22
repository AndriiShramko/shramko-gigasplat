"""P1 runner of the paid pilot (scripts/pilot/t2_p1.py): request-1 body vs schema, the pose round trip, paid stages
refuse without --paid-send and when the journal shows the request sent, one POST with an idempotent resume and a cap
that refuses (mock), the draft frame limit, the mask only on the planted view, the disc colour test on synthetic
renders. Nothing leaves the PC."""
from __future__ import annotations

import importlib.util
import json
import pathlib

import numpy as np
import pytest
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("t2_p1", ROOT / "scripts" / "pilot" / "t2_p1.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

inputs = pytest.mark.skipif(not ((m.PLAN_I / "requests.json").exists() and (m.WEB_T2 / "cameras.json").exists()),
                            reason="plan_i or web_t2 not on this PC")


def boom(d):
    raise AssertionError("a client was made: the paid path went past its refusal")


@pytest.fixture(scope="module")
def p1(tmp_path_factory):
    d = tmp_path_factory.mktemp("p1")
    m.stage_build(d)
    return d


@inputs
def test_request1_body_schema(p1):
    body, plan, q = m.jload(p1 / "request.json"), m.jload(p1 / "plan.json"), m.jload(p1 / "quote.json")
    assert m.check_p1_body(body, 28) == []
    assert len(body["targetCameras"]) == len(plan["views"]) == 28
    assert plan["context"] == ["photo"] + [f"his-{k:03d}" for k in range(1, 6)]
    ctx = body["contextFrames"]
    assert len(ctx) <= m.CONTEXT_MAX and len([c for c in plan["context"] if c != "photo"]) <= 10
    assert all(c["depth"]["depthAsset"] and c["depth"]["confidenceAsset"] and not c["maskAsset"] for c in ctx)
    assert body["returnDepth"] is True and body["enhancePrompt"] is False
    fields, seeds = m.walk_fields()
    assert body["prompt"] == fields["prompt"] and seeds == list(range(42, 52))
    assert body["modelParameters"] == dict(fields["mp"], seed=52)
    assert all(a.startswith(m.LOCAL) for a in m.asset_ids(body))
    assert all(t["intrinsics"]["width"] == 1280 and t["intrinsics"]["height"] == 720 for t in body["targetCameras"])
    assert (q["normal"], q["worst"], q["cap"]) == (1120, 1400, 1400)
    bad = json.loads(json.dumps(body))
    bad["contextFrames"] = bad["contextFrames"] * 2
    bad["contextFrames"][0] = dict(bad["contextFrames"][0], maskAsset={"assetId": "local:C:/x.png"})
    bad["enhancePrompt"] = True
    probs = " | ".join(m.check_p1_body(bad, 28))
    assert "context 12" in probs and "has a mask" in probs and "enhancePrompt" in probs


@inputs
def test_pose_round_trip_his_frames():
    from gigasplat.plan import walk_plan as wp

    tree = m.jload(m.PLAN_I / "tree.json")
    for f, man in zip(wp.load_atlas_walk(m.WEB_T2 / "cameras.json", tree["frame_fix"]), m.his_manifest()):
        cam = m.api_camera(m.plan_to_rub(f["c2w"], tree["frame_fix"]), man["camera"]["intrinsics"])
        e0, e1 = man["camera"]["extrinsics"], cam["extrinsics"]
        q0, q1 = np.array(e0["quaternion"]), np.array(e1["quaternion"])
        assert np.abs(np.array(e1["position"]) - e0["position"]).max() < 1e-6
        assert min(np.abs(q1 - q0).max(), np.abs(q1 + q0).max()) < 1e-6


@inputs
def test_paid_stages_refuse_without_flag(p1, tmp_path, monkeypatch, capsys):
    d = tmp_path / "p1"
    m.copy_request(p1, d)
    assert m.paid_stage("p1", d, False, 1400, boom) == "held"
    dd = tmp_path / "draft"
    dd.mkdir()
    m.jdump(dd / "plan.json", {"quote": {"normal": 500, "worst": 500, "estimate": 500}})
    m.jdump(dd / "request.json", {"posedFrames": [], "refine": False})
    assert m.paid_stage("draft", dd, False, 500, boom) == "held"
    monkeypatch.setattr(m, "P1", d)
    monkeypatch.setattr(m, "DRAFT", dd)
    monkeypatch.setattr(m, "real_client", boom)
    m.main(["send"])
    m.main(["draft-send"])
    out = capsys.readouterr().out
    assert out.count("held: this is the paid step") == 4 and "--paid-send --budget 1400" in out
    assert not (d / "journal.jsonl").exists() and not (dd / "journal.jsonl").exists()


@inputs
def test_paid_stage_refuses_when_journal_shows_sent(p1, tmp_path, capsys):
    d = tmp_path / "p1"
    m.copy_request(p1, d)
    line = {"ts": "2026-12-22T00:00:00Z", "request_id": m.REQ_ID, "idem_key": "k1", "state": "succeeded",
            "op_id": "op_1", "credits_est": 1400.0, "backend": "atlas", "profile": m.PROFILE, "scene": "t2"}
    (d / "journal.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    assert m.paid_stage("p1", d, True, 1400, boom) == "already-sent"
    out = capsys.readouterr().out
    assert "refused:" in out and "op_1" in out and "existing result" in out and "spent 1400" in out


@inputs
def test_one_post_resume_and_cap_on_the_mock(p1, tmp_path):
    from gigasplat.api.mock import MockAtlas

    d = tmp_path / "small"
    m.copy_request(p1, d)
    body, plan = m.jload(d / "request.json"), m.jload(d / "plan.json")
    body["targetCameras"], body["contextFrames"] = body["targetCameras"][:2], body["contextFrames"][:1]
    plan["views"], plan["quote"] = plan["views"][:2], m.p1_quote(2)
    m.jdump(d / "request.json", body)
    m.jdump(d / "plan.json", plan)
    mock = MockAtlas(splats=m.t2_splats(64))
    mk = m.mock_factory(mock)
    assert m.paid_stage("p1", d, True, 100, mk) == "sent"
    assert m.paid_stage("p1", d, True, 100, mk) == "already-sent"
    with mk(d) as c:
        m.run_paid(c, d, "p1", 100)
    assert mock.posts_by_task["atlasGenerate"] == 1
    assert len(m.jload(d / "real" / "frames.json")["frames"]) == 2
    assert m.spent(d / "journal.jsonl") == 100
    cap = tmp_path / "cap"
    m.copy_request(d, cap)
    with pytest.raises(SystemExit, match="refused before any upload or POST"):
        m.paid_stage("p1", cap, True, 99, mk)
    assert mock.posts_by_task["atlasGenerate"] == 1 and not (cap / "journal.jsonl").exists()


def _rec(i, kind, x):
    return dict(id=f"{kind}{i}", kind=kind, image=f"C:/nowhere/{kind}{i}.jpg",
                camera={"extrinsics": {"position": [x, 0.0, 0.0]}})


def test_draft_frame_limit():
    views = [_rec(i, "view", 0.1 * i) for i in range(40)]
    photo = _rec(0, "photo", 0.0)
    his = [_rec(i, "his", 10.0 - i) for i in range(1, 11)]
    out = m.select_frames(views, photo, his)
    assert len(out) == 32 and sum(r["kind"] == "view" for r in out) == 31 and out[31]["kind"] == "photo"
    few = m.select_frames(views[:5], photo, his)
    assert len(few) == 16 and [r["id"] for r in few[6:9]] == ["his10", "his9", "his8"]
    fr0 = {"imageAsset": {"assetId": "local:C:/a/x.jpg"}, "camera": {}, "depth": {"depthAsset": {"assetId": "local:C:/a/x.exr"}}}
    fr = dict(fr0, maskAsset={"assetId": "local:C:/a/x" + m.MASK_ONES})
    planted = dict(fr, imageAsset={"assetId": "local:C:/a/v_planted_blue.jpg"}, maskAsset={"assetId": "local:C:/a/m.png"})
    body = {"posedFrames": [planted] + [fr] * 32, "refine": False}
    assert any("33 frames" in x for x in m.check_draft_body(body))
    body["posedFrames"] = body["posedFrames"][:32]
    assert m.check_draft_body(body) == []
    partial = {"posedFrames": [planted] + [fr0] * 5, "refine": False}  # the body Atlas refused with 422 on 22.12
    assert any("every frame or on none" in x for x in m.check_draft_body(partial))
    body["posedFrames"][1] = dict(fr, maskAsset={"assetId": "local:C:/a/m.png"})
    assert any("not the planted blue view" in x for x in m.check_draft_body(body, mask_frames=2))


@inputs
def test_draft_body_mask_only_where_planted(tmp_path):
    p1f = tmp_path / "p1f"
    frames = []
    for k in range(1, 11):
        r = m.his_record(k)
        frames.append(dict(name=f"v{k:02d}", view=f"v{k:02d}", image=str(r["image"]), depth=str(r["depth"]),
                           confidence=str(r["confidence"]), camera=r["camera"]))
    m.jdump(p1f / "real" / "frames.json", {"frames": frames})
    m.jdump(p1f / "verdict.json", {"passing": [f["name"] for f in frames]})
    d = tmp_path / "draft"
    planted = m.stage_draft_build(p1f, d)
    body = m.jload(d / "request.json")
    assert m.check_draft_body(body) == [] and len(body["posedFrames"]) == 11 and body["refine"] is False
    assert all(f.get("maskAsset") for f in body["posedFrames"])
    masks = [f for f in body["posedFrames"] if not f["maskAsset"]["assetId"].endswith(m.MASK_ONES)]
    assert len(masks) == 1
    assert masks[0]["imageAsset"]["assetId"] == m.asset(planted["blue"]["image"])["assetId"]
    for f in body["posedFrames"]:
        if f["maskAsset"]["assetId"].endswith(m.MASK_ONES):
            ones = np.asarray(Image.open(f["maskAsset"]["assetId"][len(m.LOCAL):]))
            img = Image.open(f["imageAsset"]["assetId"][len(m.LOCAL):])
            assert ones.shape == (img.size[1], img.size[0]) and (ones == 255).all()
    assert planted["red"]["view"] != planted["blue"]["view"] and not planted["red"]["mask"]
    b = planted["blue"]
    mask = np.asarray(Image.open(b["mask"]))
    inside = m.disc(mask.shape, b["centre_px"][0], b["centre_px"][1], b["radius_px"])
    assert set(np.unique(mask)) == {0, 255} and (mask[inside] == 0).all()
    assert (mask == 0).sum() < 1.2 * inside.sum()
    for colour, want in (("red", (255, 0, 0)), ("blue", (0, 0, 255))):
        p = planted[colour]
        a = np.asarray(Image.open(p["image"]).convert("RGB"), int)
        o = np.asarray(Image.open(p["original"]).convert("RGB"), int)
        dsk = m.disc(a.shape[:2], p["centre_px"][0], p["centre_px"][1], p["radius_px"] - 3)
        assert np.abs(a[dsk] - want).max() < 40
        far = ~m.disc(a.shape[:2], p["centre_px"][0], p["centre_px"][1], p["radius_px"] + 8)
        assert np.abs(a[far] - o[far]).mean() < 3


def test_disc_colour_test_on_synthetic_renders():
    from gigasplat.api import convert

    rng = np.random.default_rng(0)
    img = (rng.uniform(0.1, 0.5, (180, 320, 3)) * 255).astype(np.uint8)
    camera = {"extrinsics": {"position": [0.0, 0.0, 0.0], "quaternion": [0.0, 0.0, 0.0, 1.0], "coordinateSystem": "rub"},
              "intrinsics": {"fx": 400.0, "fy": 400.0, "cx": 160.0, "cy": 90.0, "width": 320, "height": 180}}
    cam = convert.pinhole_to_camera(camera)
    depth = np.full((180, 320), 5.0, np.float32)
    dsk = m.disc(img.shape[:2], 100, 60, 19)
    out = {}
    for colour, rgb in (("red", (255, 0, 0)), ("blue", (0, 0, 255))):
        a = img.copy()
        a[dsk] = rgb
        for masked in (False, True):
            s = m.lift_splats(a, depth, ~dsk if masked else np.ones(depth.shape, bool), cam, stride=2)
            ren, drawn, (x0, y0, _, _) = m.render_crop(s, camera, (100, 60), 19, k=1)
            share, _ = m.colour_share(ren, 100 - x0, 60 - y0, 19, colour, drawn)
            base, _ = m.colour_share(img.astype(float) / 255, 100, 60, 19, colour)
            out[colour, masked] = (share, base, m.appears(share, base))
    assert out["red", False][2] and out["blue", False][2] and out["red", False][0] > 0.8
    assert not out["red", True][2] and not out["blue", True][2]
    assert max(v[1] for v in out.values()) < 0.02
    plain = img.astype(float) / 255
    half = plain.copy()
    ys, xs = np.mgrid[:180, :320]
    half[dsk & ((xs + ys) % 2 == 0)] = (1, 0, 0)
    assert m.appears(m.colour_share(half, 100, 60, 19, "red")[0], 0.0)
    faint = plain.copy()
    faint[dsk & (xs % 10 == 0)] = (1, 0, 0)
    assert not m.appears(m.colour_share(faint, 100, 60, 19, "red")[0], 0.0)
    assert m.colour_share(half, 100, 60, 19, "blue")[0] == 0
