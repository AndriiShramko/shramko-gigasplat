"""Lead decision S4c 3: viewer zones keep fine detail only where a probe at eye height sees the surface.

Canal cut to x < 40 m, a boat path at y = 1 m with the eye 2 m above it (probes at 3 m, below the bank tops at 4 m)
and the inscription point (a viewer zone by default: its own probe at 2.6 m sees nothing of the panel at 90°, the boat
probes do)."""
import numpy as np
import pytest

from gigasplat.detail.field import DetailField
from gigasplat.examples.synthetic_canal import BANK_Y, PANEL, reduced_canal
from gigasplat.plan import pipeline
from gigasplat.scene import load_scene, scene_from_dict

BOAT_SCENE = {"name": "t", "project": "p", "preset": "boat-ride", "l0": {"source": "synthetic"}, "water_plane_y_m": 0,
              "viewer": {"eye_height_m": 2.0},
              "detail": {"primitives": [
                  {"kind": "path", "name": "boat", "points_m": [[0, 1, 0], [40, 1, 0]], "gsd_min_mm": 2},
                  {"kind": "point", "name": "inscription", "at_m": [24, 0.6, -1.0], "gsd_min_mm": 2,
                   "gsd_max_mm": 50}]}}


@pytest.fixture(scope="module")
def boat():
    scene = scene_from_dict(BOAT_SCENE)
    return scene, pipeline.prepare(scene, reduced_canal(40.0))


def test_bank_tops_hidden_from_the_boat_get_base(boat):
    scene, prep = boat
    pos = prep.proxy.pos
    field = DetailField.from_scene(scene).eval(pos)
    base = scene.detail.base_gsd_mm
    bank = (np.abs(pos[:, 1] - BANK_Y) < 0.05) & (np.abs(pos[:, 2]) > 10.5)
    assert np.mean(field[bank] < base) > 0.5  # the path alone would sharpen most bank tops
    np.testing.assert_array_equal(prep.g_mm[bank], base)
    assert prep.hidden[bank].all()


def test_panel_and_visible_surfaces_keep_the_target(boat):
    scene, prep = boat
    pos = prep.proxy.pos
    field = DetailField.from_scene(scene).eval(pos)
    (x0, y0), (x1, y1) = PANEL
    panel = (pos[:, 0] > x0) & (pos[:, 0] < x1) & (pos[:, 1] > y0 - 0.25) & (pos[:, 1] < y1 + 0.25) \
        & (np.abs(pos[:, 2] + 1.0) < 0.05)
    assert panel.sum() >= 2 and np.all(prep.g_mm[panel] < 3.0)
    np.testing.assert_array_equal(prep.g_mm[panel], field[panel])
    wall = (np.abs(np.abs(pos[:, 2]) - 10.0) < 0.05) & (pos[:, 1] > 0.5) & (pos[:, 1] < 3.5) & (pos[:, 0] > 5) \
        & (pos[:, 0] < 35)
    np.testing.assert_array_equal(prep.g_mm[wall], field[wall])  # canal walls face the boat
    assert prep.viewer["probes"] == 10 and prep.viewer["zones"] == 2


def test_zone_defaults_and_probes():
    from gigasplat.detail.viewer import probe_points

    scene = scene_from_dict(BOAT_SCENE)
    path, point = scene.detail.primitives
    assert path.is_viewer_zone and point.is_viewer_zone and scene.viewer.eye_height_m == 2.0
    d = dict(BOAT_SCENE, viewer={})
    d["detail"] = {"primitives": [dict(BOAT_SCENE["detail"]["primitives"][1], viewer_zone=False),
                                  {"kind": "volume", "name": "v", "box_min_m": [0, 0, 0], "box_max_m": [1, 1, 1]}]}
    s2 = scene_from_dict(d)
    assert s2.viewer.eye_height_m == 0.0 and not any(p.is_viewer_zone for p in s2.detail.primitives)
    assert probe_points(s2.detail.primitives, 1.6).shape == (0, 3)
    pts = probe_points(scene.detail.primitives, 2.0)
    np.testing.assert_allclose(pts[:9, 0], np.arange(0, 41, 5.0))
    np.testing.assert_allclose(pts[:9, 1:], np.tile([3.0, 0.0], (9, 1)))
    np.testing.assert_allclose(pts[9], [24, 2.6, -1.0])
    with pytest.raises(ValueError, match="viewer zones"):
        bad = dict(d, detail={"primitives": [dict(d["detail"]["primitives"][1], viewer_zone=True)]})
        scene_from_dict(bad)


def test_canal_ride_probes_at_the_path_height():
    """lead S5a: boat-ride draws its path at eye height (eye_height_m 0), so the canal-ride probes sit on the path,
    not 1.6 m above it."""
    from pathlib import Path

    from gigasplat.detail.viewer import probe_points

    scene = load_scene(Path(__file__).resolve().parents[1] / "examples" / "egypt-canal" / "canal-ride.yaml")
    path = next(p for p in scene.detail.primitives if p.kind == "path")
    pts = probe_points([path], scene.viewer.eye_height_m)
    assert len(pts) > 2
    path_y = np.interp(pts[:, 0], np.asarray(path.points_m)[:, 0], np.asarray(path.points_m)[:, 1])
    np.testing.assert_allclose(pts[:, 1], path_y)
    assert np.all(pts[:, 1] == 1.0)
