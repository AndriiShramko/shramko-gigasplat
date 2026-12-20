"""S7 closes two S6 gaps on merged tiles: ``depth --level 2`` renders the master tiles (not L0), with numpy and
Blender, and ``preview`` imports the master tiles. The L0 is the tilted plane at 2.0 m; a level-1 chunk refines it
to a plane at 1.8 m, so the master and L0 give different depths."""
import json

import numpy as np
import pytest
from typer.testing import CliRunner

from gigasplat.blender.build_preview import build_preview
from gigasplat.blender.run import find_blender
from gigasplat.cli import app
from gigasplat.examples.tilted_plane import analytic_depth, plane_camera, tilted_plane
from gigasplat.geometry.camera import Camera
from gigasplat.geometry.exr import read_depth
from gigasplat.geometry.ply import write_ply
from gigasplat.merge.master import L0_CHUNK, ChunkInput, merge_master, scene_region
from gigasplat.merge.ownership import Region
from gigasplat.workdir import write_samples

needs_blender = pytest.mark.skipif(find_blender() is None, reason="no Blender: set GIGASPLAT_BLENDER or put it on PATH")
PIXELS = [(64, 64), (100, 100)]


def _cam_json(c):
    return {"id": c.id, "level": c.level, "c2w": c.c2w.tolist(), "fx": c.fx, "fy": c.fy, "cx": c.cx, "cy": c.cy,
            "width": c.width, "height": c.height}


@pytest.fixture(scope="module")
def workdir(tmp_path_factory):
    wd = tmp_path_factory.mktemp("work") / "proj" / "scene"
    (wd / "plan").mkdir(parents=True)
    (wd / "chunks").mkdir()
    l0 = tilted_plane(distance=2.0, spacing=0.04, sigma=0.01)
    l1 = tilted_plane(distance=1.8, spacing=0.04, sigma=0.01)
    write_ply(wd / "plan" / "l0.ply", l0)
    write_ply(wd / "chunks" / "L1-C0000.ply", l1)
    lo, hi = l1.pos.min(0) - 0.1, l1.pos.max(0) + 0.1
    reg = Region(lo, hi, lo + 0.1, hi - 0.1, 0.1)
    merge_master([ChunkInput(L0_CHUNK, 0, scene_region(wd / "plan" / "l0.ply"), wd / "plan" / "l0.ply"),
                  ChunkInput("L1-C0000", 1, reg, wd / "chunks" / "L1-C0000.ply")], wd / "master")
    c = plane_camera()
    for lv in (0, 1, 2):
        cam = Camera(f"L{lv}-00000", lv, c.c2w, c.fx, c.fy, c.cx, c.cy, c.width, c.height)
        doc = {"level": lv, "cameras": [_cam_json(cam)], "uncovered_ids": [], "requests": []}
        (wd / "plan" / f"level_{lv}.json").write_text(json.dumps(doc), encoding="utf-8")
    pos = l0.pos[::9]
    write_samples(wd, np.arange(len(pos)), pos, np.geomspace(3.0, 12.0, len(pos)), 0.1)
    return wd


@pytest.mark.parametrize("engine", ["numpy", pytest.param("blender", marks=needs_blender)])
def test_depth_level2_renders_master_tiles(workdir, engine):
    r = CliRunner().invoke(app, ["depth", str(workdir), "--level", "2", "--engine", engine])
    assert r.exit_code == 0, r.output
    assert "from 2 PLY" in r.output  # the two master tiles, not the L0
    z = read_depth(workdir / "depth" / "L2-00000.exr")
    cam = plane_camera()
    tol = 0.01 if engine == "blender" else 0.02
    for i, j in PIXELS:
        assert abs(z[i, j] - analytic_depth(cam, i, j, distance=1.8)) < tol
        assert analytic_depth(cam, i, j, distance=2.0) - z[i, j] > 0.15


@needs_blender
def test_preview_imports_master_tiles(workdir):
    res = build_preview(workdir, size=160)
    assert "master" in res["collections"] and res["master_tiles"] == 2
    assert res["master_points"] == res["master_splats"] > 0
