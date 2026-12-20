"""S7 export (spec §8): SPZ with our writer (always), Blender frame = (x, −z, y) with rotated splat quaternions, SOG
through splat-transform and RAD through Spark build-lod, each skipped with a reason when its tool is absent."""
import numpy as np
import pytest
from typer.testing import CliRunner

from gigasplat.api.convert import wxyz_to_xyzw, xyzw_to_matrix
from gigasplat.cli import app
from gigasplat.export import find_tool, to_frame
from gigasplat.export.spz import export_spz
from gigasplat.geometry.ply import write_ply
from gigasplat.geometry.splats import Splats
from gigasplat.geometry.spz import read_spz
from gigasplat.merge.manifest import build_manifest, write_manifest
from gigasplat.merge.master import L0_CHUNK, ChunkInput, merge_master, scene_region
from gigasplat.scene import scene_from_dict

SCENE = {"name": "s", "project": "p", "preset": "hero-object", "l0": {"source": "synthetic"},
         "detail": {"primitives": [{"kind": "point", "name": "x", "at_m": [1, 0, 0], "viewer_zone": False}]}}
N = 1500


def cloud(seed=0, n=N):
    rng = np.random.default_rng(seed)
    q = rng.normal(size=(n, 4))
    return Splats.from_linear(rng.uniform(-2, 2, (n, 3)), rng.uniform(0.01, 0.05, (n, 3)),
                              q / np.linalg.norm(q, axis=1, keepdims=True), 0.7, rng.uniform(0, 1, (n, 3)))


@pytest.fixture(scope="module")
def workdir(tmp_path_factory):
    wd = tmp_path_factory.mktemp("exp") / "p" / "s"
    wd.mkdir(parents=True)
    write_ply(wd / "l0.ply", cloud())
    stats = merge_master([ChunkInput(L0_CHUNK, 0, scene_region(wd / "l0.ply"), wd / "l0.ply")], wd / "master")
    write_manifest(wd / "master", build_manifest(scene_from_dict(SCENE), stats, "mock"))
    return wd


def test_spz_atlas_and_blender_frames(workdir):
    src = cloud()
    a = read_spz(export_spz(workdir))
    b = read_spz(export_spz(workdir, "blender"))
    assert len(a) == len(b) == N
    assert np.abs(a.pos - src.pos).max() < 1e-3
    expect = np.stack([src.pos[:, 0], -src.pos[:, 2], src.pos[:, 1]], 1)
    assert np.abs(b.pos - expect).max() < 1e-3
    r = np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])
    t = to_frame(src, "blender")  # exact (the SPZ files quantise rotations to 8 bits)
    for i in range(0, N, 97):  # rotation of each splat: R_b = R · R_a
        ra = xyzw_to_matrix(wxyz_to_xyzw(src.quat[i]))
        rb = xyzw_to_matrix(wxyz_to_xyzw(t.quat[i]))
        assert np.abs(rb - r @ ra).max() < 1e-5


def test_blender_frame_refuses_higher_sh():
    s = cloud(n=10)
    s1 = Splats(s.pos, s.log_scale, s.quat, s.logit_opacity, s.f_dc, np.zeros((10, 9), np.float32), 1)
    with pytest.raises(ValueError, match="SH rotation"):
        to_frame(s1, "blender")


def test_sog_with_splat_transform(workdir):
    if find_tool("splat-transform") is None:
        pytest.skip("splat-transform not installed: run `npm ci` in the repo root (needs Node.js)")
    r = CliRunner().invoke(app, ["export", str(workdir), "--to", "sog"])
    assert r.exit_code == 0, r.output
    out = workdir / "export" / "s.sog"
    assert out.is_file() and out.stat().st_size > 1000


def test_rad_with_build_lod(workdir):
    """Lead (S7b 4): Spark v2.4.0 build-lod (tools/spark-build-lod.pin.json) writes a RAD with the master's splats."""
    from gigasplat.export.rad import read_rad_meta

    if find_tool("build-lod") is None:
        pytest.skip("Spark build-lod not built: tools/spark-build-lod.pin.json, then work/tools/bin/build-lod")
    r = CliRunner().invoke(app, ["export", str(workdir), "--to", "rad"])
    assert r.exit_code == 0, r.output
    out = workdir / "export" / "s.rad"
    meta = read_rad_meta(out)
    assert out.stat().st_size > 1000 and not list(out.parent.glob("*-lod.rad"))
    assert meta["count"] >= N, meta  # every master splat, plus the LoD parents


def test_rad_skips_without_build_lod(workdir, monkeypatch):
    monkeypatch.setattr("gigasplat.export.rad.find_tool", lambda name: None)
    r = CliRunner().invoke(app, ["export", str(workdir), "--to", "rad"])
    assert r.exit_code == 3 and "skipped" in r.output and "never installed automatically" in r.output
