"""The first request of a scene from one photo looks to all sides and stands level, whatever way the world is turned."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "growth"))
look_round = pytest.importorskip("look_round")
from scene_scale import turn  # noqa: E402


def a_world(seed):
    """Some turned level frame: right, on, up as columns."""
    q = np.linalg.qr(np.random.default_rng(seed).normal(size=(3, 3)))[0]
    return q * np.sign(np.linalg.det(q))


@pytest.mark.parametrize("seed, yaw, size", [(1, 0, 1.0), (2, 130, 40.0), (3, -75, 0.02)])
def test_one_request_sees_the_whole_border(seed, yaw, size):
    A, photo = a_world(seed), np.eye(4)
    photo[:3, :3], photo[:3, 3] = A @ turn(yaw, 0), A @ (np.array([3, -2, 1.5]) * size)
    V = look_round.cameras(photo, A, size)
    assert 1 < len(V) <= 32                                                     # fits into one request
    look = np.array([-c[:3, 2] for _, _, c in V])
    at = np.array([c[:3, 3] for _, _, c in V])
    assert np.allclose([np.linalg.det(c[:3, :3]) for _, _, c in V], 1)
    assert np.allclose([c[:3, 0] @ A[:, 2] for _, _, c in V], 0, atol=1e-9)     # nothing is rolled
    assert np.allclose(np.linalg.norm(at - photo[:3, 3], axis=1), 0.06 * size)  # the step back follows the size of the scene
    assert np.allclose((at - photo[:3, 3]) @ A[:, 2], 0, atol=1e-9 * size)      # and keeps the height
    level = np.array([pitch == 0 for _, pitch, _ in V])
    near = np.degrees(np.arccos(np.clip(look[level] @ look[level].T, -1, 1))) + 999 * np.eye(level.sum())
    assert near.min(1).max() < 25                                               # neighbours cross by far more than half of 85 degrees
    assert np.degrees(np.arccos(np.clip(look @ -photo[:3, 2], -1, 1))).argmin() in (0, 1)      # from the photo outward


def test_the_plan_tells_the_size_of_its_views(tmp_path, monkeypatch):
    """pick_context.py reads the plan of a round like the plan of a ring: it needs the size of the picture too."""
    frame = {"walk": True, "file_path": "images/000.jpg", "M": np.eye(4)}
    monkeypatch.setattr(look_round, "frames", lambda scene: ([frame], np.ones((1, 2, 2))))
    monkeypatch.setattr(look_round, "measure", lambda F, D: {"A": np.eye(3), "reach": 1.0})
    monkeypatch.setattr(sys, "argv", ["look_round.py", str(tmp_path), "--out", str(tmp_path / "plan"), "--width", "1024", "--height", "576"])
    look_round.main()
    plan = look_round.io.read_json(tmp_path / "plan/growth.json")
    assert (plan["width"], plan["height"]) == (1024, 576) and len(plan["groups"][0]["views"]) > 20
