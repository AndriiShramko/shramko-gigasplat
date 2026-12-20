"""S2 numpy render oracle (spec §7): tilted-plane z-depth, red RGB, z-buffer order, PNG + EXR frame, EXR rules."""
import numpy as np
import OpenEXR
import pytest
from PIL import Image

from gigasplat.examples.tilted_plane import analytic_depth, plane_camera, tilted_plane
from gigasplat.geometry.exr import read_depth, write_depth
from gigasplat.geometry.render import RenderedFrame, render, render_frame
from gigasplat.geometry.splats import Splats


@pytest.fixture(scope="module")
def plane():
    cam = plane_camera(128)
    return cam, tilted_plane(), cam


def test_tilted_plane_z_depth_off_centre(plane):
    cam, s, _ = plane
    _rgb, depth = render(s, cam)
    assert not np.isnan(depth).any()
    for i, j in [(64, 64), (100, 100), (20, 110), (10, 5)]:
        z = analytic_depth(cam, i, j)
        assert abs(depth[j, i] - z) / z < 0.01, (i, j, depth[j, i], z)
    assert analytic_depth(cam, 64, 64) == pytest.approx(2.0, abs=0.02)


def test_red_plane_frame_files(plane, tmp_path):
    cam, s, _ = plane
    frame = render_frame(s, cam, tmp_path)
    assert isinstance(frame, RenderedFrame) and frame.source == "numpy" and frame.camera_id == "L0-00000"
    assert frame.rgb_path == tmp_path / "rgb" / "L0-00000.png"
    img = np.asarray(Image.open(frame.rgb_path))
    assert img.shape == (128, 128, 3) and (img == [255, 0, 0]).all()
    z = read_depth(frame.depth_path)
    assert z.dtype == np.float32 and z.shape == (128, 128)
    assert abs(z[100, 100] - analytic_depth(cam, 100, 100)) / analytic_depth(cam, 100, 100) < 0.01


def test_nearest_disc_wins_and_background_is_nan():
    cam = plane_camera(64)
    pos = [[0, 0, -3.0], [0, 0, -2.0], [0.02, 0, -2.5]]
    s = Splats.from_linear(pos, np.full((3, 3), 0.05), np.tile([1.0, 0, 0, 0], (3, 1)), 0.9,
                           [[0, 0, 1.0], [0, 1.0, 0], [1.0, 0, 0]])
    rgb, depth = render(s, cam)
    assert depth[32, 32] == pytest.approx(2.0) and np.allclose(rgb[32, 32], [0, 1, 0])
    assert np.isnan(depth[0, 0]) and np.isnan(depth).sum() > 3000


def test_exr_reader_rules(tmp_path):
    z = np.arange(12, dtype=np.float32).reshape(3, 4)
    z[1, 1] = np.nan
    p = write_depth(tmp_path / "a.exr", z)
    back = read_depth(p)
    assert np.array_equal(np.isnan(back), np.isnan(z)) and np.allclose(back[~np.isnan(z)], z[~np.isnan(z)])
    hdr = {"type": OpenEXR.scanlineimage, "compression": OpenEXR.ZIP_COMPRESSION}
    OpenEXR.File(hdr, {"depth": z}).write(str(tmp_path / "one.exr"))
    assert np.allclose(read_depth(tmp_path / "one.exr")[0], z[0])
    OpenEXR.File(hdr, {"A": z, "B": z}).write(str(tmp_path / "two.exr"))
    with pytest.raises(ValueError, match="no Z channel"):
        read_depth(tmp_path / "two.exr")
