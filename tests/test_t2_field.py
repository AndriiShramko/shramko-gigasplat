"""The field of cameras around the walk: three bands to each side, in free air, every view of a place through its middle."""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
f = pytest.importorskip("t2_field")


def _map(block=None, kind=f.SOLID):
    a, s, h = (np.arange(lo + .5, hi, 1.0) for lo, hi in (f.ALONG, f.SIDE, f.UP))
    k = np.full((len(a), len(s), len(h)), f.FREE, np.uint8)
    if block:
        A, S, H = np.meshgrid(a, s, h, indexing="ij")
        k[(np.abs(A - block[0]) < block[3]) & (np.abs(S - block[1]) < block[3]) & (H < block[2])] = kind
    walk = np.stack([np.zeros(11), np.linspace(0, 46, 11), np.linspace(0.8, 5.0, 11)], 1)
    return dict(kind=k, a=a, s=s, h=h, walk=walk)


def _side(m, views):
    return f.Walk(m["walk"]).local(np.array([np.array(v["c2w"])[:3, 3] for v in views]))


def test_ground_request_reaches_three_bands_to_each_side():
    m = _map()
    views, rep = f.layout(m, f.REQUESTS["ground"])
    L = _side(m, views)
    assert len(views) == 96 and len({v["id"] for v in views}) == 96 and all(r["place"] for r in rep)
    assert L[:, 1].min() < -24 and L[:, 1].max() > 24 and np.abs(L[:, 1]).max() < 3.5 * f.BAND + 1
    assert abs((L[:, 1] > 0).sum() - 48) <= 1


def test_storeys_stand_one_and_two_bands_higher_and_look_down():
    m = _map()
    views, _ = f.layout(m, f.REQUESTS["storeys"])
    over = _side(m, views)[:, 2] - np.array([f.Walk(m["walk"]).eye(x) for x in _side(m, views)[:, 0]])
    assert len(views) == 96 and over.min() > 5 and over.max() > 14
    assert all(-np.array(v["c2w"])[2, 2] < -0.3 for v in views)


def test_views_of_a_place_cross_and_never_share_a_point():
    m = _map()
    views, _ = f.layout(m, f.REQUESTS["ground"])
    C = np.array([np.array(v["c2w"])[:3, 3] for v in views])
    d = np.linalg.norm(C[:, None] - C[None], axis=2) + 99 * np.eye(len(C))
    assert d.min() > 1.4
    four, F = C[:4], np.array([-np.array(v["c2w"])[:3, 2] for v in views[:4]])
    assert ((four.mean(0) - four) * F).sum(1).min() > 1.5                 # each looks through the middle


def test_a_camera_never_stands_in_a_solid_thing():
    m = _map(block=(10.0, 8.0, 12.0, 3.0))
    L = _side(m, f.layout(m, f.REQUESTS["ground"])[0])
    inside = (np.abs(L[:, 0] - 10) < 3 + 1) & (np.abs(L[:, 1] - 8) < 3 + 1) & (L[:, 2] < 12)
    assert not inside.any()
    empty = _side(_map(), f.layout(_map(), f.REQUESTS["ground"])[0])          # the control: without the block one does
    assert ((np.abs(empty[:, 0] - 10) < 4) & (np.abs(empty[:, 1] - 8) < 4) & (empty[:, 2] < 12)).any()


def test_unknown_air_is_used_last_and_said():
    m = _map(block=(10.0, 8.0, 30.0, 2.0), kind=f.UNKNOWN)
    assert f.settle(m, np.array([10.0, 8.0, 3.0]), [])[1] == "free"
    m["kind"][:] = f.UNKNOWN
    assert f.settle(m, np.array([10.0, 8.0, 3.0]), [])[1] == "unknown"
