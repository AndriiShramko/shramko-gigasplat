"""The one-request wide generation: poses, coverage, body."""
import copy
import math
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
tw = pytest.importorskip("t2_wide")

P = np.array([[0.0, 4.0 * i, 0.8 + 0.4 * i] for i in range(11)])
X = np.array([[50.0, 50.0, 0.0]])


def rot(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


@pytest.mark.parametrize("yaw,pitch", [(0, 0), (37, 20), (180, -15), (-100, 78), (143, -60), (90, 0)])
def test_the_atlas_camera_is_the_planned_pose(yaw, pitch):
    M = tw.look((1, 2, 3), yaw, pitch)
    assert np.allclose(M[:3, :3].T @ M[:3, :3], np.eye(3)) and np.linalg.det(M[:3, :3]) > 0.999
    assert abs(math.degrees(math.asin(-M[2, 2])) - pitch) < 1e-6 and M[2, 1] >= 0, "looks up by the pitch, head up"
    c = tw.camera(M, 110)
    assert np.allclose(tw.LEVEL @ rot(c["extrinsics"]["quaternion"]), M[:3, :3], atol=2e-3)
    assert np.allclose(tw.LEVEL @ c["extrinsics"]["position"], M[:3, 3], atol=5e-3)
    assert abs(2 * math.degrees(math.atan(640 / c["intrinsics"]["fx"])) - 110) < 1e-6


def test_rings_look_everywhere_from_their_own_places():
    v = tw.rings(P, X)
    assert len(v) == 32 and len({x["id"] for x in v}) == 32
    pos = {tuple(np.round(np.asarray(x["c2w"])[:3, 3], 3)) for x in v}
    assert len(pos) == 32, "no two cameras in one place"
    c = tw.coverage(v, P, X)
    assert c["once"] > 0.99 and c["twice"] > 0.95
    narrow = tw.coverage([dict(x, fov_h_deg=40.0) for x in v], P, X)
    assert narrow["once"] < 0.8, "the measure sees holes"
    assert tw.coverage(v[:6], P, X)["once"] < 1.0


def test_the_body_check():
    ctx = [{"camera": {"intrinsics": {"width": 1280, "height": 720}}, "imageAsset": {"assetId": "local:a"}}]
    v = tw.rings(P, X)
    body = {"contextFrames": ctx, "targetCameras": [tw.camera(np.asarray(x["c2w"]), 110) for x in v]}
    assert tw.check(body, v) == []
    one = copy.deepcopy(body)
    for t in one["targetCameras"]:
        t["extrinsics"]["position"] = [0, 0, 0]
    assert any("one place" in b for b in tw.check(one, v))
    assert any("one id" in b for b in tw.check(body, v + v[:1]))
    assert any("mask" in b for b in tw.check(dict(body, contextFrames=[dict(ctx[0], maskAsset={"assetId": "local:m"})]), v))
    body["contextFrames"] = ctx + [{"camera": {"intrinsics": {"width": 640, "height": 360}}, "imageAsset": {"assetId": "local:b"}}]
    assert any("two sizes" in b for b in tw.check(body, v))


def test_the_second_request_stands_between_the_first_and_beside_the_walk():
    v = tw.between(P, X)
    pos = np.array([np.asarray(x["c2w"])[:3, 3] for x in v])
    assert len(v) == 64 == len({x["id"] for x in v}) and len({tuple(p.round(3)) for p in pos}) == 64
    first = np.array([np.asarray(x["c2w"])[:3, 3] for x in tw.rings(P, X)])
    assert min(np.linalg.norm(first - p, axis=1).min() for p in pos) > 0.5
    side = [np.mean([p[0] for p in pos[8 * s:8 * s + 8]]) for s in range(8)]
    assert all(a * b < 0 for a, b in zip(side, side[1:])), "left and right in turn"
    assert tw.coverage(v, P, X)["once"] > 0.95


def test_the_limit_for_views_and_drafts_holds():
    assert tw.room(850, 5000, spent=2720) == 1430
    with pytest.raises(SystemExit):
        tw.room(850, 5000, spent=4200)


def test_context_and_targets_fit_together(monkeypatch):
    import types

    monkeypatch.setattr(tw.p1, "his_manifest", lambda: [0, 1])
    S = np.zeros((6, 12), bool)
    S[2, :4], S[3, :4], S[4, 4:8], S[5, 8:] = True, True, True, True
    fake = types.SimpleNamespace(seen=lambda F: S, load=lambda rows, d, n: rows, choose=tw.draft_tools().choose)
    monkeypatch.setattr(tw, "draft_tools", lambda: fake)
    assert tw.best_context(list("abcdef"), 5, None) in (["a", "b", "c", "e", "f"], ["a", "b", "d", "e", "f"])
    assert tw.best_context(list("abc"), 5, None) == list("abc")
    v = tw.rings(P, X)
    ctx = [{"camera": {"intrinsics": {"width": 1280, "height": 720}}, "imageAsset": {"assetId": f"local:{i}"}} for i in range(100)]
    body = {"contextFrames": ctx, "targetCameras": [tw.camera(np.asarray(x["c2w"]), 110) for x in v]}
    assert any("over 128" in b for b in tw.check(body, v))


def test_no_paid_run_without_a_written_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(tw, "LIMIT", tmp_path / "limit.json")
    with pytest.raises(SystemExit, match="no spending limit"):
        tw.room(1, spent=0)
    tw.LIMIT.write_text('{"views_and_drafts": 100}', encoding="utf-8")
    assert tw.room(40, spent=50) == 10


def test_near_context_takes_the_frame_that_stands_near_what_the_views_look_at(monkeypatch, tmp_path):
    """Two frames show the same wall, one from 3 away and one from 20: the near one goes into the context, the photo always does."""
    import types

    def frame(back, x=0.0):
        z = np.full((45, 80), 2.0 + back, np.float32)
        return types.SimpleNamespace(depth=z, valid=np.ones_like(z, bool), R=np.eye(3), p=np.array([x, 0.0, back]),
                                     k=dict(fx=40.0, fy=40.0, cx=40.0, cy=22.5, width=80, height=45))

    F = [frame(1.0, x=500.0), frame(18.0), frame(1.0), frame(18.0, x=0.5)]
    monkeypatch.setattr(tw, "draft_tools", lambda: types.SimpleNamespace(load=lambda rows, d, name: F))
    U, _, Vt = np.linalg.svd(tw.LEVEL)
    M = np.eye(4)
    M[:3, :3] = U @ Vt                                          # the same look along -z, in the planner frame
    views = [dict(id="a", c2w=M.tolist(), fov_h_deg=85.0)]
    assert tw.near_context(["photo", "far", "near", "far2"], 2, views, tmp_path) == ["photo", "near"]
    assert tw.near_context(["photo", "far"], 2, views, tmp_path) == ["photo", "far"]
