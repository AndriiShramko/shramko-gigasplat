"""Votes: a view is judged by the share of its surface the others outvote, not by one bad pair."""
import pathlib
import sys
import types

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
v = pytest.importorskip("t2_votes")
K = dict(fx=40.0, fy=40.0, cx=40.0, cy=22.5, width=80, height=45)


def frame(x, wall=10.0, colour=0.5, patch=None):
    """A camera at (x, 0, 0) that looks along -z at a wall ``wall`` away; ``patch``: (columns, depth) of a thing only it sees."""
    z, rgb = np.full((45, 80), wall, np.float32), np.full((45, 80, 3), colour, np.float32)
    if patch:
        z[:, patch[0]] = patch[1]
    return types.SimpleNamespace(depth=z, valid=np.ones_like(z, bool), rgb=rgb, R=np.eye(3), p=np.array([x, 0.0, 0.0]), k=K, name=f"real/{x}")


def shares(F, i, walk=()):
    return v.Views(F, [k in walk for k in range(len(F))], step=1).judge(i)


def test_views_of_one_wall_confirm_each_other():
    no, yes = shares([frame(0), frame(1), frame(2)], 0)
    assert no == 0 and yes > 0.8                                # the edge only this one sees


def test_a_thing_only_one_view_sees_is_outvoted_where_it_stands():
    no, yes = shares([frame(0, patch=(slice(30, 50), 5.0)), frame(1), frame(-1)], 0)
    assert 0.15 < no < 0.35 and yes > 0.5                       # a quarter of the picture, not the whole view


def test_another_colour_is_a_no():
    assert shares([frame(0, colour=0.9), frame(0.5), frame(-0.5)], 0)[0] > 0.9


def test_the_nearer_camera_has_the_word():
    far = frame(0, patch=(slice(30, 50), 9.0))                  # the thing stands 9 before this one
    near = frame(0)
    near.p, near.depth[:] = np.array([0.0, 0.0, -8.0]), 2.0     # this one stands 1 before the place and sees through to the wall
    assert shares([far, near], 0)[0] > 0.005                    # as much of it as fits into its picture
    near.p, near.depth[:] = np.array([0.0, 0.0, 30.0]), 40.0    # from 39 away it must not outvote
    assert shares([far, near], 0)[0] == 0


def test_a_view_alone_is_neither_confirmed_nor_outvoted():
    assert shares([frame(0), frame(500)], 0) == (0.0, 0.0)
