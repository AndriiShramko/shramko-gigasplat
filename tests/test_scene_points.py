"""S15 C1: the scene in tree.blend as the splats themselves (default «discs»: each splat a flat 1-sigma ellipse,
colour in an atlas and the active colour attribute), coloured in the Studio's Solid / TEXTURE mode. Four big splats, red, green, blue and yellow, stand in front of a probe camera;
the render must show those colours where they stand. Flat grey there means the colour is not the one Blender shows
(try 1 of the study came out flat light grey)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

PROTO = Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(PROTO))
import growth_tree_show as gts  # noqa: E402

RGB = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "yellow": (1, 1, 0)}
AT = {"red": (-0.6, 10, 0.6), "green": (0.6, 10, 0.6), "blue": (-0.6, 10, -0.6), "yellow": (0.6, 10, -0.6)}
PIXEL = {"red": (11, 25), "green": (11, 39), "blue": (25, 25), "yellow": (25, 39)}  # (row, column) of 64 x 36
LOOK_Y = [[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]  # camera at the origin looking along +Y, Z up


def four_splats(path):
    from gigasplat.geometry.ply import write_ply
    from gigasplat.geometry.splats import Splats

    names = list(RGB)
    raw = np.array([AT[k] for k in names], np.float32) @ gts.ply_to_tree_frame().astype(np.float32)  # tree -> PLY
    c = np.array([RGB[k] for k in names], np.float32)
    write_ply(path, Splats(raw, np.log(np.tile([0.4, 0.4, 0.01], (4, 1))).astype(np.float32), np.tile([1, 0, 0, 0], (4, 1)).astype(np.float32),
                           np.full(4, 6.0, np.float32), ((c - 0.5) / 0.28209479).astype(np.float32),
                           np.zeros((4, 0), np.float32)))


def test_default_scene_style_is_points():
    assert gts.SCENE_STYLE == "points" and set(gts.SCENE_STYLES) == {"points", "discs", "triangles"}


def test_scene_point_cloud_coloured_in_blender(tmp_path):
    """S15 C2: the default «points» (Blender's own 3DGS point cloud) must render the splats' colours in the Studio's
    Solid mode. Blender 5.3 colours it from ``radiance:base`` only; the C1 builder removed that attribute (and baked
    the frame into the positions, which left the ellipsoids edge-on), and these four splats came out grey 65-87."""
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path = gts.synth(tmp_path / "t", n_points=2000)
    tree = json.loads(path.read_text(encoding="utf-8"))
    tree["ply"] = str(tmp_path / "four.ply")
    four_splats(tree["ply"])
    path.write_text(json.dumps(tree), encoding="utf-8")
    r = gts.build_blend(path, check_steps=[1], timeout_s=110, probe=dict(c2w=LOOK_Y, fov=30.0, res=[64, 36]))
    assert r["scene_style"] == "points"
    px = np.asarray(r["check"]["probe"], int)
    for name, (row, col) in PIXEL.items():  # the ellipsoids are drawn dithered: the median of 5 x 5 pixels
        want, got = np.array(RGB[name]), np.median(px[row - 2:row + 3, col - 2:col + 3].reshape(-1, 3), 0)
        assert (got[want == 1] >= 150).all() and (got[want == 0] <= 90).all(), (name, got.tolist())
    pts = r["check"]["points"]
    assert pts["type"] == "POINTCLOUD" and pts["n"] == 4 and "radiance:base" in pts.get("attributes", [])
    assert pts["scale"] == {"0.3": 0.3, "4.0": 4.0} and pts["hidden_when_off"] and pts["shown_when_on"]


def test_scene_discs_coloured_in_blender(tmp_path):
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path = gts.synth(tmp_path / "t", n_points=2000)
    tree = json.loads(path.read_text(encoding="utf-8"))
    tree["ply"] = str(tmp_path / "four.ply")
    four_splats(tree["ply"])
    path.write_text(json.dumps(tree), encoding="utf-8")
    r = gts.build_blend(path, check_steps=[1], timeout_s=110, probe=dict(c2w=LOOK_Y, fov=30.0, res=[64, 36]),
                        scene_style="discs")
    assert r["scene_style"] == "discs"
    pts = r["check"]["points"]
    assert pts["type"] == "MESH" and pts["n"] == 4 and pts["corners"] == gts.DISC_SIDES
    assert pts["colour_attributes"] == ["col"] and pts["active_colour"] == "col" and pts["uv"] == ["UVMap"]
    px = np.asarray(r["check"]["probe"], int)
    for name, (row, col) in PIXEL.items():
        want, got = np.array(RGB[name]), px[row, col]
        assert (got[want == 1] >= 200).all() and (got[want == 0] <= 60).all(), (name, got.tolist())
