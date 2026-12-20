"""S4a visibility (spec §4.4): a wall blocks the march; image border, 85° and distance limits; occupancy lookups."""
import math

import numpy as np
import pytest

from gigasplat.geometry.camera import look_at
from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.proxy import build_proxy
from gigasplat.geometry.splats import Splats
from gigasplat.plan import visibility
from gigasplat.plan.visibility import Occupancy, segment_blocked, visible_pairs

V = 0.1
W, H, HFOV = 1280, 720, 60.0


def plane(axis, value, lo, hi, normal_sign, density, rng):
    a, b = [k for k in range(3) if k != axis]
    n = int(round((hi[0] - lo[0]) * (hi[1] - lo[1]) * density))
    p = np.empty((n, 3))
    p[:, axis] = value
    p[:, a] = rng.uniform(lo[0], hi[0], n)
    p[:, b] = rng.uniform(lo[1], hi[1], n)
    nrm, u = np.zeros(3), np.zeros(3)
    nrm[axis], u[a] = normal_sign, 1.0
    rot = np.stack([u, np.cross(nrm, u), nrm], axis=1)
    return p, np.repeat(rot[None], n, axis=0)


def occupancy(with_wall: bool, dilate: int = 0) -> Occupancy:
    rng = np.random.default_rng(0)
    parts = [plane(1, 0.0, (-5.0, -5.0), (5.0, 5.0), +1.0, 400.0, rng)]  # floor y = 0
    if with_wall:
        parts.append(plane(2, 3.0, (-5.0, 0.0), (5.0, 6.0), +1.0, 400.0, rng))  # wall z = 3, y 0…6
    pos = np.concatenate([p for p, _ in parts])
    quat = matrix_to_quat_wxyz(np.concatenate([r for _, r in parts]))
    s = Splats.from_linear(pos, np.full((len(pos), 3), 0.01), quat, 0.9, (0.5, 0.5, 0.5))
    return Occupancy.from_proxy(build_proxy(s, v=V, s=0.5), dilate=dilate)


@pytest.fixture(scope="module")
def occ_wall():
    return occupancy(True)


@pytest.fixture(scope="module")
def occ_floor():
    return occupancy(False)


def vis(c2w, occ, pos, normal, max_dist=None):
    ci, si = visible_pairs(np.asarray(c2w)[None], HFOV, W, H, occ, np.atleast_2d(pos), np.atleast_2d(normal), max_dist)
    return si.tolist()


def test_wall_blocks(occ_wall, occ_floor):
    cam = look_at((0.0, 2.0, 8.0), (0.0, 0.0, 0.0))
    x, n = [0.0, 0.0, 0.0], [0.0, 1.0, 0.0]
    assert vis(cam, occ_floor, x, n) == [0]  # open floor: visible
    assert vis(cam, occ_wall, x, n) == []  # the wall at z = 3 crosses the line of sight at y ≈ 0.84
    # beside the wall (x = 6 > 5) the same view is free again
    side = look_at((6.0, 2.0, 8.0), (6.0, 0.0, 0.0))
    assert vis(side, occ_wall, [6.0, 0.0, 0.0], n) == [0]
    assert segment_blocked(occ_wall, [[0.0, 0.15, 0.0]], [[0.0, 2.0, 8.0]], V / 2).tolist() == [True]


def test_border_angle_and_distance(occ_floor):
    c = np.array([0.0, 3.0, 6.0])
    cam = look_at(c, (0.0, 3.0, 0.0))  # looks −Z, horizontal
    f = W / (2.0 * math.tan(math.radians(HFOV) / 2.0))

    def at_pixel(u, v, z=4.0):
        pc = np.array([(u - W / 2) / f * z, -(v - H / 2) / f * z, -z])
        x = cam[:3, :3] @ pc + c
        return x, (c - x) / np.linalg.norm(c - x)

    for u, v, seen in ((0.01 * W, H / 2, False), (0.03 * W, H / 2, True), (W / 2, 0.99 * H, False),
                       (W / 2, 0.97 * H, True), (0.97 * W, 0.03 * H, True)):
        x, n = at_pixel(u, v)
        assert (vis(cam, occ_floor, x, n) == [0]) is seen, (u, v)
    x, to = at_pixel(W / 2, H / 2)
    side = np.array([1.0, 0.0, 0.0])
    for deg, seen in ((84.0, True), (86.0, False)):
        n = math.cos(math.radians(deg)) * to + math.sin(math.radians(deg)) * side
        assert (vis(cam, occ_floor, x, n) == [0]) is seen, deg
    behind = c + np.array([0.0, 0.0, 4.0])
    assert vis(cam, occ_floor, behind, [0.0, 0.0, -1.0]) == []
    assert vis(cam, occ_floor, x, to, max_dist=3.9) == []
    assert vis(cam, occ_floor, x, to, max_dist=4.1) == [0]


def test_shared_centre_and_order(occ_floor):
    c = (0.0, 4.0, 0.0)
    cams = np.stack([look_at(c, (3.0, 0.0, 0.0)), look_at(c, (-3.0, 0.0, 0.0)), look_at(c, (0.0, 0.0, 3.0))])
    pos = np.array([[-3.0, 0.0, 0.0], [3.0, 0.0, 0.0], [0.0, 0.0, 3.0]])
    ci, si = visible_pairs(cams, HFOV, W, H, occ_floor, pos, np.tile([0.0, 1.0, 0.0], (3, 1)))
    assert list(zip(ci.tolist(), si.tolist())) == [(0, 1), (1, 0), (2, 2)]


def test_dense_and_sparse_lookup_agree(monkeypatch):
    rng = np.random.default_rng(3)
    pts = rng.uniform(-6.0, 6.0, (5000, 3))
    dense, dense1 = occupancy(True), occupancy(True, dilate=1)
    monkeypatch.setattr(visibility, "DENSE_MAX", 0)
    sparse, sparse1 = occupancy(True), occupancy(True, dilate=1)
    assert dense.grid is not None and sparse.keys is not None
    np.testing.assert_array_equal(dense.at(pts), sparse.at(pts))
    np.testing.assert_array_equal(dense1.at(pts), sparse1.at(pts))
    # dilated = within one voxel: a point 0.15 above the floor is out, 0.05 + 0.1 inside the dilated set
    assert not dense.at([[0.0, 0.15, 0.0]])[0] and dense1.at([[0.0, 0.15, 0.0]])[0]
    assert not dense1.at([[0.0, 0.25, -4.0]])[0]
