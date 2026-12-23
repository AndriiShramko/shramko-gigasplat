"""The planner says how many close neighbours of the new views stay out of the context."""
import math
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
wide = pytest.importorskip("t2_wide")


def pose(x, yaw=0.0):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    M = np.eye(4)
    M[:3, :3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    M[:3, 3] = x, 0, 0
    return M


def view(i, x, yaw=0.0):
    return dict(id=str(i), c2w=pose(x, yaw).tolist(), fov_h_deg=85.0)


def row(i, x, yaw=0.0):
    return dict(id=str(i), camera=wide.camera(pose(x, yaw), 85.0))


def test_look_is_the_camera():
    M = pose(2.0, 50.0)
    u, _, vt = np.linalg.svd(wide.LEVEL)
    A = (u @ vt).T
    p, f = wide.seen_from(wide.camera(M, 85.0))
    assert np.allclose(p, A @ M[:3, 3], atol=1e-5) and np.allclose(f, -(A @ M[:3, 2]), atol=1e-5)


def test_a_camera_at_a_known_surface_is_counted_even_when_others_look_through():
    wall = np.stack(np.meshgrid(np.arange(-3, 3, .1), np.arange(-3, 3, .1), [0.0]), -1).reshape(-1, 3)
    far, area = wall + [0, 0, -40.0], np.full(len(wall), .01)
    frames = [(wall, area), (wall, area)] + [(far, area)] * 9 + [(wall[:0], area[:0])]          # two see it, nine look through
    assert wide.occupied([view("in", 0.0), view("beside", 30.0)], frames).tolist() == [2, 0]
    assert wide.occupied([view("speck", 0.0)], [(np.zeros((3, 3)), np.full(3, .01))]).tolist() == [0]


def test_counts_near_ones_that_look_the_same_way():
    rows = [row("a", 1.0), row("turned", 1.0, 90.0), row("far", 30.0), row("b", 21.0)]
    views = [view(1, 0.0), view(2, 20.0), view(3, 60.0)]
    assert wide.neighbours(views, rows, {"a", "b"}) == (2, 1.0, 0)
    close, share, alone = wide.neighbours(views, rows, {"a", "turned", "far"})
    assert (close, alone) == (2, 1) and share == pytest.approx(0.5)
    assert wide.neighbours(views, [], set()) == (0, 1.0, 0)
