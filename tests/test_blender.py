"""S6 Blender bridge (spec §7): the tilted plane's z-depth from a headless Blender equals the analytic z and the numpy
oracle; the off-centre principal point, the empty view and the voxel fallback; ``preview`` and ``depth`` commands.

Skips with the reason only when no Blender is found (``GIGASPLAT_BLENDER`` or ``PATH``).
"""
import json

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from gigasplat.blender.build_preview import build_preview, gsd_colours, marker_corners, viridis
from gigasplat.blender.render_depth import depth_log, render_depth
from gigasplat.blender.run import find_blender
from gigasplat.cli import app
from gigasplat.examples.tilted_plane import analytic_depth, plane_camera, tilted_plane
from gigasplat.geometry.camera import Camera, look_at
from gigasplat.geometry.exr import read_depth
from gigasplat.geometry.ply import write_ply
from gigasplat.geometry.render import render
from gigasplat.workdir import write_samples

BLENDER = find_blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="no Blender: set GIGASPLAT_BLENDER or put blender on PATH")


def _cam_json(c):
    return {"id": c.id, "level": c.level, "c2w": c.c2w.tolist(), "fx": c.fx, "fy": c.fy, "cx": c.cx, "cy": c.cy,
            "width": c.width, "height": c.height}


@pytest.fixture(scope="module")
def workdir(tmp_path_factory):
    """A planned scene in miniature: the plane as L0, two levels of cameras, samples with GSD 3…12 mm."""
    wd = tmp_path_factory.mktemp("work") / "proj" / "scene"
    (wd / "plan").mkdir(parents=True)
    splats = tilted_plane(spacing=0.04, sigma=0.01)
    write_ply(wd / "plan" / "l0.ply", splats)
    l1 = [Camera.from_hfov(f"L1-0000{k}", 1, look_at([x, 0.4, -0.6], [x, 0.3, -2.0]), 60.0, 96, 64)
          for k, x in enumerate([-0.5, 0.5])]
    docs = {0: {"level": 0, "cameras": [_cam_json(plane_camera())], "requests": []},
            1: {"level": 1, "cameras": [_cam_json(c) for c in l1], "uncovered_ids": [0, 1, 2], "requests": []}}
    for lv, doc in docs.items():
        (wd / "plan" / f"level_{lv}.json").write_text(json.dumps(doc), encoding="utf-8")
    pos = splats.pos[::9]
    write_samples(wd, np.arange(len(pos)), pos, np.geomspace(3.0, 12.0, len(pos)), 0.1)
    return wd


def test_gsd_colours_log_scale():
    rgb, lo, hi = gsd_colours([3.0, 6.0, 12.0])
    assert (lo, hi) == (3.0, 12.0)
    assert np.allclose(rgb[0], viridis(0.0)) and np.allclose(rgb[2], viridis(1.0))
    assert np.allclose(rgb[1], viridis(0.5))  # 6 mm is the geometric middle of 3 and 12
    assert rgb[0][2] > rgb[0][1] and rgb[2][0] > rgb[2][2]  # fine = purple, coarse = yellow


def test_marker_corners():
    cam = Camera.from_hfov("L1-00000", 1, look_at([1, 2, 3], [1, 2, 0]), 60.0, 160, 90)
    m = marker_corners(cam, 0.5)
    assert m.shape == (5, 4, 3)
    assert np.allclose(m[0, 0], [1, 2, 3]) and np.allclose(m[0, 3], [1, 2, 3])
    assert np.allclose(m[4].mean(axis=0), [1, 2, 2.5])  # image centre at depth h along the view
    assert np.isclose(np.ptp(m[4][:, 0]), 2 * 0.5 * np.tan(np.radians(30)))


def test_depth_command_numpy(workdir):
    r = CliRunner().invoke(app, ["depth", str(workdir), "--level", "1", "--engine", "numpy"])
    assert r.exit_code == 0, r.output
    z = read_depth(workdir / "depth" / "L1-00000.exr")
    assert z.shape == (64, 96) and np.isfinite(z).mean() > 0.5
    assert not (workdir / "rgb").exists()
    r = CliRunner().invoke(app, ["depth", str(workdir), "--level", "2"])
    assert r.exit_code == 1 and "plan/level_2.json missing" in r.output.replace("\\", "/")


@needs_blender
@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_depth_command_blender_rgb(workdir):
    r = CliRunner().invoke(app, ["depth", str(workdir), "--level", "0", "--engine", "blender", "--rgb"])
    assert r.exit_code == 0, r.output
    assert "splats 1" in r.output
    z = read_depth(workdir / "depth" / "L0-00000.exr")
    assert abs(z[100, 100] - analytic_depth(plane_camera(), 100, 100)) < 0.01
    px = np.asarray(Image.open(workdir / "rgb" / "L0-00000.png").convert("RGB"))[64, 64]
    assert px[0] > 200 and px[1] < 40 and px[2] < 40  # the red plane through EEVEE


@needs_blender
@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_preview_blend_and_thumbs(workdir):
    res = build_preview(workdir, size=320)
    assert (workdir / "preview.blend").stat().st_size > 10_000
    for name in ("L0", "samples (log10 GSD mm)", "uncovered samples", "camera markers", "cameras L0", "cameras L1",
                 "thumb cameras"):
        assert name in res["collections"]
    assert res["camera_names"] == {"cameras L0": ["L0-00000"], "cameras L1": ["L1-00000", "L1-00001"]}
    assert res["uncovered"] == 3 and res["gsd_mm"] == pytest.approx([3.0, 12.0])
    top = np.asarray(Image.open(res["thumbs"][0]).convert("RGB")).astype(int)
    body = top[:-70]  # above the legend bar
    norm = np.linalg.norm(body, axis=2, keepdims=True)
    for c in (viridis(1.0) * 255, viridis(0.0) * 255):  # yellow (coarse) and purple (fine) blobs, any brightness
        hue = np.linalg.norm(body / np.maximum(norm, 1) - c / np.linalg.norm(c), axis=2) < 0.1
        assert (hue & (norm[..., 0] > 0.4 * np.linalg.norm(c))).sum() > 20
    assert json.loads((workdir / "preview.json").read_text(encoding="utf-8"))["levels"] == {"L0": 1, "L1": 2}
PIXELS = [(64, 64), (100, 100)] + [(i, j) for i in range(8, 128, 24) for j in range(8, 128, 24)]


def _cams():
    cam = plane_camera()
    off = Camera("L0-00001", 0, np.eye(4), cam.fx, cam.fy, cam.cx + 9, cam.cy - 7, 128, 128)
    away = Camera("L0-00002", 0, np.diag([-1.0, 1.0, -1.0, 1.0]), cam.fx, cam.fy, 64, 64, 128, 128)  # looks +Z
    return cam, off, away


@pytest.fixture(scope="module")
def plane_run(tmp_path_factory):
    if BLENDER is None:
        pytest.skip("no Blender: set GIGASPLAT_BLENDER or put blender on PATH")
    d = tmp_path_factory.mktemp("plane")
    splats = tilted_plane()
    write_ply(d / "plane.ply", splats)
    cams = _cams()
    frames = render_depth([d / "plane.ply"], cams, d / "auto")
    vox = render_depth([d / "plane.ply"], cams[:1], d / "vox", method="voxels", voxel_m=0.03)
    return d, splats, cams, frames, vox


@needs_blender
def test_tilted_plane_depth_matches_analytic_and_oracle(plane_run):
    d, splats, (cam, off, away), frames, _ = plane_run
    assert [f.camera_id for f in frames] == [cam.id, off.id, away.id]
    assert all(f.source == "blender" and f.rgb_path is None for f in frames)
    z = read_depth(frames[0].depth_path)
    assert z.shape == (128, 128) and z.dtype == np.float32
    _, oracle = render(splats, cam)
    for i, j in [(64, 64), (100, 100)]:  # spec §7: within 0.01 m of the analytic z and of the oracle
        assert abs(z[j, i] - analytic_depth(cam, i, j)) < 0.01
        assert abs(z[j, i] - oracle[j, i]) < 0.01
    assert abs(z[100, 100] - 2.0) > 0.25  # the tilt is there (an untilted plane is 2.0 everywhere)
    # the quads lie in the plane: every probed pixel is exact to float precision, not just within 0.01 m
    err = [abs(z[j, i] - analytic_depth(cam, i, j)) for i, j in PIXELS]
    assert max(err) < 2e-3, max(err)
    assert depth_log(d / "auto")["cameras"][cam.id]["method"] == "splats"


@needs_blender
def test_off_centre_principal_point(plane_run):
    _, _, (_, off, _), frames, _ = plane_run
    z = read_depth(frames[1].depth_path)
    err = [abs(z[j, i] - analytic_depth(off, i, j)) for i, j in PIXELS]
    assert max(err) < 2e-3, max(err)


@needs_blender
def test_empty_view_is_nan_and_falls_back_to_voxels(plane_run):
    d, _, (_, _, away), frames, _ = plane_run
    assert np.isnan(read_depth(frames[2].depth_path)).all()
    log = depth_log(d / "auto")
    assert log["cameras"][away.id] == {"method": "voxels", "hits": 0, "seconds": log["cameras"][away.id]["seconds"]}
    assert [r["method"] for r in log["runs"]] == ["splats", "voxels"]
    assert log["runs"][0]["import_type"] == "POINTCLOUD" and log["runs"][0]["blender"].startswith("5.")


@needs_blender
def test_voxel_fallback_depth(plane_run):
    d, _, (cam, _, _), _, vox = plane_run
    z = read_depth(vox[0].depth_path)
    log = depth_log(d / "vox")
    assert log["cameras"][cam.id]["method"] == "voxels" and log["runs"][0]["voxel_m"] == 0.03
    for i, j in [(64, 64), (100, 100)]:
        assert abs(z[j, i] - analytic_depth(cam, i, j)) < 2 * 0.03
    assert np.isfinite(z[16:112, 16:112]).all()
