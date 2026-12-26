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


def walk_of(kind):
    """(places of the photos, distance at which things begin in each, reach) of made-up walks: metres."""
    line = lambda *x: np.array([[a, b, 1.6] for a, b in x], float)      # noqa: E731
    if kind == "corridor":
        P = line(*((0, y) for y in range(0, 21, 2)))
        return P, np.full(len(P), 1.5), 3.0
    if kind == "square":
        P = line(*((0, y) for y in range(0, 61, 5)))
        return P, np.full(len(P), 30.0), 20.0
    if kind == "a room, a door and a yard":
        P = line(*((0, y) for y in range(0, 31, 2)))
        return P, np.where(P[:, 1] < 10, 2.5, 12.0), 5.0
    if kind == "branches":                                              # the person came back to the crossing and went another way; the drone rose there too
        P = np.concatenate([line(*((0, y) for y in range(0, 21, 4))), line(*((x, 0) for x in range(4, 21, 4))), line(*((x, 0) for x in range(-4, -21, -4))),
                            [[0, 0, 1.6 + z] for z in (5, 10, 15)]])
        return P, np.full(len(P), 6.0), 6.0
    P = line((0, 0), (0, 0.1), (0.1, 0))                                # one place, several photos
    return P, np.full(3, 4.0), 4.0


@pytest.mark.parametrize("kind", ["corridor", "square", "a room, a door and a yard", "branches", "one place"])
@pytest.mark.parametrize("seed, size", [(1, 1.0), (2, 40.0), (3, 0.02)])
def test_rounds_along_any_walk(kind, seed, size):
    P, near, reach = walk_of(kind)
    A = a_world(seed)
    got = look_round.stops(P @ A.T * size, near * size, reach * size)
    same = look_round.stops(P, near, reach)
    X = np.array([x for x, _ in got]) @ A / size
    assert np.allclose(X, [x for x, _ in same], atol=1e-6)               # neither the turn nor the size of the world matters
    assert np.allclose(X[0], P[0])                                      # the person's first photo opens the scene
    wide = look_round.gap(near, reach)
    assert (np.linalg.norm(P[:, None] - X[None], axis=2).min(1) < wide).all()       # no photo of any branch is left without a round near by
    for n in range(1, len(X)):
        d = np.linalg.norm(X[:n] - X[n], axis=1).min()
        assert 0.5 * reach - 1e-6 <= d <= 1.2 * reach                   # neither wasted nor a leap: every round stands beside one that was sent before
    assert len(X) == 1 if kind == "one place" else len(X) > 1


def test_near_things_ask_for_shorter_steps():
    P, near, reach = walk_of("a room, a door and a yard")
    y = np.sort([x[1] for x, _ in look_round.stops(P, near, reach)])
    step = np.diff(y)
    assert step[y[1:] < 10].max() < step[y[:-1] > 10].min()


def test_no_round_inside_a_wall():
    """Two photos in two rooms: a round stands only where a photo has looked through, and at the photos themselves."""
    P = np.array([[0, 0, 0], [0, 9, 0]], float)
    X = np.array([x for x, _ in look_round.stops(P, [3.0, 3.0], 3.0, free=lambda x: x[1] < 4)])
    assert (X[:, 1] < 4).sum() == 2 and np.isclose(X[:, 1], 9).sum() == 1 and len(X) == 3


def test_a_photo_tells_where_the_air_is_free():
    frame = {"M": np.eye(4), "k": np.array([50.0, 50.0, 50.0, 50.0])}
    free = look_round.looked_through([frame], [np.full((100, 100), 5.0)])
    assert free(np.array([0, 0, -3.0])) and not free(np.array([0, 0, -6.0])) and not free(np.array([0, 0, 3.0])) and not free(np.array([20.0, 0, -3.0]))
