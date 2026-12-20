"""S2 normals: flat splat -> smallest-scale axis; isotropic -> PCA of centres; quaternion helpers."""
import numpy as np

from gigasplat.geometry.normals import matrix_to_quat_wxyz, pca_normal, quat_wxyz_to_matrix, splat_normals
from gigasplat.geometry.proxy import build_proxy
from gigasplat.geometry.splats import Splats


def _random_quats(n, seed=0):
    q = np.random.default_rng(seed).normal(size=(n, 4))
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def test_quaternion_matrix_round_trip():
    q = _random_quats(200)
    m = quat_wxyz_to_matrix(q)
    assert np.allclose(np.einsum("nij,nkj->nik", m, m), np.eye(3), atol=1e-12)
    assert np.allclose(np.linalg.det(m), 1.0)
    back = matrix_to_quat_wxyz(m)
    assert np.allclose(np.abs(np.sum(back * q, axis=1)), 1.0)
    # 90° about +Y (w x y z): local +X -> world −Z
    assert np.allclose(quat_wxyz_to_matrix([np.cos(np.pi / 4), 0, np.sin(np.pi / 4), 0])[0] @ [1, 0, 0], [0, 0, -1])


def test_flat_splat_normal_is_smallest_axis():
    q = _random_quats(300, seed=1)
    rot = quat_wxyz_to_matrix(q)
    for axis in range(3):
        ls = np.log(np.full((300, 3), 0.05))
        ls[:, (axis + 1) % 3] = np.log(0.08)
        ls[:, axis] = np.log(0.005)  # smallest
        n, iso = splat_normals(q, ls)
        assert not iso.any()
        assert np.allclose(np.abs(np.sum(n * rot[:, :, axis], axis=1)), 1.0)


def test_isotropic_flag_within_ten_percent():
    q = _random_quats(3)
    ls = np.log([[1.0, 1.05, 1.09], [1.0, 1.0, 1.2], [0.5, 0.5, 0.5]])
    _n, iso = splat_normals(q, ls)
    assert iso.tolist() == [True, False, True]


def test_pca_normal_of_plane():
    rng = np.random.default_rng(2)
    n_true = np.array([1.0, 2.0, 2.0]) / 3.0
    a = np.cross(n_true, [0, 0, 1.0])
    a /= np.linalg.norm(a)
    b = np.cross(n_true, a)
    p = rng.normal(size=(500, 1)) * a + rng.normal(size=(500, 1)) * b * 3 + 0.001 * rng.normal(size=(500, 1)) * n_true
    assert abs(abs(pca_normal(p) @ n_true) - 1) < 1e-4


def test_proxy_uses_pca_for_isotropic_splats():
    rng = np.random.default_rng(3)
    n = 4000
    pos = np.c_[rng.uniform(0, 2, n), np.full(n, 1.0), rng.uniform(0, 2, n)]
    s = Splats.from_linear(pos, np.full((n, 3), 0.02), _random_quats(n, 4), 0.9, np.full((n, 3), 0.5))
    p = build_proxy(s, v=0.1, s=0.5, cam_centres=[[1, 5, 1]])
    assert len(p) == 16
    assert np.allclose(p.normal, [0, 1, 0], atol=1e-6)
