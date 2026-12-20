"""S4a visibility (spec §4.4): a wall blocks the march; image border, 85° and distance limits; occupancy lookups."""
import math

import numpy as np
import pytest

from gigasplat.geometry.camera import look_at
from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.proxy import build_proxy, median_nn_spacing
from gigasplat.geometry.splats import Splats
from gigasplat.plan import visibility
from gigasplat.examples.synthetic_canal import make_canal
from gigasplat.plan.visibility import Occupancy, first_hit, segment_blocked, visibility_occupancy, visible_pairs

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


def occupancy(with_wall: bool, dilate: int = 0, faces: bool = False) -> Occupancy:
    rng = np.random.default_rng(0)
    parts = [plane(1, 0.0, (-5.0, -5.0), (5.0, 5.0), +1.0, 400.0, rng)]  # floor y = 0
    if with_wall:
        parts.append(plane(2, 3.0, (-5.0, 0.0), (5.0, 6.0), +1.0, 400.0, rng))  # wall z = 3, y 0…6
    pos = np.concatenate([p for p, _ in parts])
    quat = matrix_to_quat_wxyz(np.concatenate([r for _, r in parts]))
    s = Splats.from_linear(pos, np.full((len(pos), 3), 0.01), quat, 0.9, (0.5, 0.5, 0.5))
    return Occupancy.from_proxy(build_proxy(s, v=V, s=0.5), dilate=dilate, faces=faces)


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


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_dense_and_sparse_lookup_agree(monkeypatch):
    rng = np.random.default_rng(3)
    pts = rng.uniform(-6.0, 6.0, (5000, 3))
    dense, dense1, dense6 = occupancy(True), occupancy(True, dilate=1), occupancy(True, dilate=1, faces=True)
    monkeypatch.setattr(visibility, "DENSE_MAX", 0)
    sparse, sparse1, sparse6 = occupancy(True), occupancy(True, dilate=1), occupancy(True, dilate=1, faces=True)
    assert dense.grid is not None and sparse.keys is not None
    np.testing.assert_array_equal(dense.at(pts), sparse.at(pts))
    np.testing.assert_array_equal(dense1.at(pts), sparse1.at(pts))
    np.testing.assert_array_equal(dense6.at(pts), sparse6.at(pts))
    assert dense6.grid.sum() < dense1.grid.sum() and np.all(dense6.at(pts) <= dense1.at(pts))
    # the dense march skips empty space by the distance field; it must hit exactly where the plain sparse march does
    start = rng.uniform(-8.0, 8.0, (4000, 3))
    d = rng.normal(size=(4000, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    for a, b in ((dense, sparse), (dense6, sparse6)):
        ka, kb = first_hit(a, start, d, 400, V / 2), first_hit(b, start, d, 400, V / 2)
        np.testing.assert_array_equal(ka, kb)
        assert (ka >= 0).sum() > 500 and (ka < 0).sum() > 500
    # dilated = within one voxel: a point 0.15 above the floor is out, 0.05 + 0.1 inside the dilated set
    assert not dense.at([[0.0, 0.15, 0.0]])[0] and dense1.at([[0.0, 0.15, 0.0]])[0]
    assert not dense1.at([[0.0, 0.25, -4.0]])[0]


def test_dilated_canal_wall_blocks():
    """Lead decision (S4b): visibility marches on the occupancy dilated by one voxel over the 6 face neighbours.
    At mock density 20 and v = 0.1 m most wall voxels are empty (spacing 0.22 m > v): a sightline from a camera in
    the canal through the wall z = 10 to a sample behind it leaks on the plain grid and is blocked on the dilated one."""
    proxy = build_proxy(make_canal(20.0, seed=0), v=V, s=0.5)
    plain, occ = Occupancy.from_proxy(proxy), visibility_occupancy(proxy)
    assert visibility_occupancy(proxy) is occ  # built once per proxy
    c, x, n = (30.0, 0.353, 8.0), [30.0, 0.353, 12.0], [0.0, 0.0, -1.0]
    cam = look_at(c, x)
    assert vis(cam, plain, x, n) == [0]  # undilated: the sightline passes through an empty wall voxel
    assert vis(cam, occ, x, n) == []  # dilated: blocked
    # rays perpendicular through the wall: the plain grid leaks ~82 %; lead (S4c): the visibility grid (voxel
    # max(v, 2 × median splat spacing) ≈ 0.21 m, 26-dilated) lets < 5 % through
    gx, gy = np.meshgrid(np.arange(30.0, 50.0, 0.37), np.arange(0.9, 3.1, 0.13), indexing="ij")
    start = np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, 7.0)], 1)
    end = start + [0.0, 0.0, 6.0]
    leak_plain = 1.0 - segment_blocked(plain, start, end, V / 2).mean()
    leak = 1.0 - segment_blocked(occ, start, end, occ.v / 2).mean()
    assert leak_plain > 0.7 and leak < 0.05
    assert occ.v == proxy.vis_v and 0.18 < proxy.vis_v < 0.24  # 2 × 0.105 m (Poisson median at 20/m²)


def test_median_nn_spacing_matches_brute_force():
    rng = np.random.default_rng(3)
    pts = np.concatenate([rng.uniform(0, 10, (1500, 3)) * [1, 0, 1], rng.uniform(0, 1, (300, 3)) + [20, 0, 0]])
    d = np.linalg.norm(pts[:, None] - pts[None], axis=2)
    np.fill_diagonal(d, np.inf)
    for h0 in (0.01, 0.2, 5.0):  # exact whatever the first cell edge
        assert median_nn_spacing(pts, h0, max_queries=len(pts)) == pytest.approx(np.median(d.min(1)), rel=1e-12)
    assert median_nn_spacing(pts[:1], 0.1) == 0.0
