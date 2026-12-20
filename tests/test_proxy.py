"""S2 proxy (spec §4.2): sizes, occupancy, samples whose area sums to the canal area, normal sign."""
import numpy as np
import pytest

from gigasplat.examples import synthetic_canal as canal
from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.proxy import build_proxy, pack_keys, sample_spacing, unpack_keys, voxel_size
from gigasplat.geometry.splats import Splats


def test_voxel_and_sample_sizes():
    assert voxel_size(0.002) == pytest.approx(0.1)
    assert voxel_size(0.0001) == 0.02 and voxel_size(0.01) == 0.25
    assert sample_spacing(0.002, 0.6, 1280) == 0.5  # 0.512 clamped
    assert sample_spacing(0.001, 0.6, 640) == pytest.approx(0.128)
    assert sample_spacing(0.0001, 0.6, 640) == 0.05


def test_pack_keys_round_trip_and_range():
    ijk = np.array([[0, 0, 0], [-5, 7, 1_000_000], [-1_048_576, 1_048_575, -3]])
    assert np.array_equal(unpack_keys(pack_keys(ijk)), ijk)
    with pytest.raises(ValueError, match="too large"):
        pack_keys(np.array([[1_048_576, 0, 0]]))


@pytest.fixture(scope="module")
def canal_proxy():
    s = canal.make_canal(density_per_m2=100.0)
    cam = canal.input_camera()
    return s, build_proxy(s, v=0.1, s=0.25, cam_centres=[cam.centre])


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_sample_area_sums_to_canal_area(canal_proxy):
    _s, p = canal_proxy
    # One sample per occupied 0.25 m cell, area s²; corner cells shared by two faces cost about 0.5 %.
    assert abs(p.area.sum() - canal.VISIBLE_AREA_M2) / canal.VISIBLE_AREA_M2 < 0.01
    assert np.allclose(p.area, 0.0625)
    assert np.array_equal(p.id, np.arange(len(p)))


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_occupancy_and_normals_on_the_canal(canal_proxy):
    s, p = canal_proxy
    assert np.all(np.diff(p.occupied) > 0)
    assert p.occupied_at(s.pos[::1000]).all()
    assert not p.occupied_at([[100, 2, 0], [50, 10, 20], [-1, 0, 0]]).any()
    water = (np.abs(p.pos[:, 1]) < 1e-9) & (np.abs(p.pos[:, 2]) < 9.5) & (p.pos[:, 0] > 30)
    assert water.sum() > 1000 and np.allclose(p.normal[water], [0, 1, 0], atol=1e-6)
    left_wall = (np.abs(p.pos[:, 2] - 10) < 1e-9) & (p.pos[:, 1] > 0.5) & (p.pos[:, 1] < 3.5)
    assert np.allclose(p.normal[left_wall], [0, 0, -1], atol=1e-6)


def test_normal_sign_towards_nearest_camera_and_transparent_ignored():
    rng = np.random.default_rng(5)
    n = 2000
    pos = np.c_[rng.uniform(0, 1, n), np.zeros(n), rng.uniform(0, 1, n)]
    up = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])  # columns: local x = X, y = −Z, z = +Y
    down = np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])  # local z = −Y for half of the splats
    q = matrix_to_quat_wxyz(np.where((np.arange(n) % 2 == 0)[:, None, None], up, down))
    s = Splats.from_linear(pos, np.tile([0.05, 0.05, 0.005], (n, 1)), q, 0.9, np.full((n, 3), 0.5))
    below = build_proxy(s, v=0.1, s=0.5, cam_centres=[[0.5, -3, 0.5], [50, 50, 50]])
    above = build_proxy(s, v=0.1, s=0.5, cam_centres=[[0.5, 3, 0.5]])
    assert np.allclose(below.normal, [0, -1, 0]) and np.allclose(above.normal, [0, 1, 0])
    faint = Splats.from_linear(pos, np.tile([0.05, 0.05, 0.005], (n, 1)), q, 0.05, np.full((n, 3), 0.5))
    p = build_proxy(faint, v=0.1, s=0.5)
    assert len(p) == 0 and len(p.occupied) == 0
