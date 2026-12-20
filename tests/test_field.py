"""S3 detail field: spec §4.2 hand values (±0.001 mm) on the three Egypt scenes, combination by minimum, path tier
sides, the bank-top splat oracle and the field-only estimate command."""
import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from gigasplat.cli import app
from gigasplat.detail.field import DetailField, tier_rows, tiers
from gigasplat.examples.synthetic_canal import TOMB_SIZE, TOMB_X, TOMB_Z
from gigasplat.scene import load_scene, scene_from_dict

ROOT = Path(__file__).resolve().parents[1]
EGYPT = ROOT / "examples" / "egypt-canal"

HAND = [  # spec §4.2: scene, point, G mm
    ("hero-boat", (24, 0.6, -1.0), 2.000),
    ("hero-boat", (10, 6, -14), 15.897),
    ("hero-boat", (100, 0, 0), 50.000),
    ("canal-ride", (50, 2, -10), 9.035),
    ("canal-ride", (150, 2, 10), 12.035),
    ("canal-ride", (50, 2, 10), 9.035),
    ("drone", (100, 4, 20), 13.500),
    ("drone", (100, 0, 0), 16.300),
]


def _field(scene):
    return DetailField.from_scene(load_scene(EGYPT / f"{scene}.yaml"))


@pytest.mark.parametrize("scene,point,g", HAND)
def test_hand_values(scene, point, g):
    assert _field(scene).eval([point])[0] == pytest.approx(g, abs=1e-3)


def test_tier_applies_on_its_side_and_range_only():
    f = _field("canal-ride")
    pts = [(150, 2, 10), (150, 2, -10), (99, 2, 10), (200.5, 2, 10), (150, 1, 0)]
    # right side in [100, 200): tier 5 mm; left side and outside the range: 2 mm; on the line (side 0): both match
    assert f.eval(pts) == pytest.approx([12.035, 9.035, 9.035, 2 + 0.7 * np.sqrt(0.25 + 1 + 100), 5.0], abs=1e-3)


def test_combined_by_minimum_over_primitives():
    s = scene_from_dict({"name": "two", "project": "p", "preset": "hero-object", "l0": {"source": "synthetic"},
                         "detail": {"primitives": [
                             {"kind": "point", "name": "a", "at_m": [0, 0, 0]},
                             {"kind": "point", "name": "b", "at_m": [40, 0, 0], "gsd_min_mm": 10}]}})
    f = DetailField.from_scene(s)
    g = f.eval([(0, 0, 0), (40, 0, 0), (20, 0, 0), (200, 0, 0)])
    assert g == pytest.approx([2.0, 10.0, 2 + 0.7 * 20, 50.0], abs=1e-9)
    assert f.g_min_mm == 2.0


def test_volume_distance_and_scale_factor():
    d = {"name": "v", "project": "p", "preset": "drone-flight", "l0": {"source": "synthetic"},
         "detail": {"primitives": [{"kind": "volume", "name": "box", "box_min_m": [0, 0, 0], "box_max_m": [1, 1, 1]}]}}
    pts = [(0.5, 0.5, 0.5), (4, 5, 0.5), (1, 1, 1)]
    assert DetailField.from_scene(scene_from_dict(d)).eval(pts) == pytest.approx([10, 10 + 0.7 * 5, 10], abs=1e-9)
    d["scale_hint"] = {"factor": 2.0}  # 1 world unit = 2 m
    assert DetailField.from_scene(scene_from_dict(d)).eval(pts)[1] == pytest.approx(10 + 0.7 * 10, abs=1e-9)


def _bank_top_grid(cell=0.5):
    xs = np.arange(0, 200, cell) + cell / 2
    pts = []
    for z0, z1 in ((10, 30), (-30, -10)):
        zs = np.arange(z0, z1, cell) + cell / 2
        gx, gz = np.meshgrid(xs, zs, indexing="ij")
        pts.append(np.column_stack([gx.ravel(), np.full(gx.size, 4.0), gz.ravel()]))
    p = np.concatenate(pts)
    tomb = np.zeros(len(p), bool)
    for x in TOMB_X:
        for z in TOMB_Z:
            tomb |= (np.abs(p[:, 0] - x) < TOMB_SIZE[0] / 2) & (np.abs(p[:, 2] - z) < TOMB_SIZE[2] / 2)
    return p[~tomb], cell * cell


def test_bank_top_splat_oracle():
    pts, a = _bank_top_grid()
    assert len(pts) * a == pytest.approx(7880.0)
    g = _field("drone").eval(pts)
    assert g == pytest.approx(13.5, abs=1e-9)
    rows = tier_rows(g, np.full(len(pts), a), 10.0, 0.25)
    assert [r["tier"] for r in rows] == [0]
    assert rows[0]["splats"] == pytest.approx(10_809_328, rel=0.01)


def test_tiers_are_log2_bands():
    assert list(tiers([2.0, 3.99, 4.0, 15.9, 16.0, 50.0], 2.0)) == [0, 0, 1, 2, 3, 4]


def test_estimate_field_only_command():
    r = CliRunner().invoke(app, ["estimate", str(EGYPT / "drone.yaml"), "--field-only", "--json"])
    assert r.exit_code == 0, r.output
    est = json.loads(r.output)
    assert est["g_min_scene_mm"] == 10 and est["voxel_m"] == 0.25 and est["sample_spacing_m"] == 0.5
    assert est["total"]["area_m2"] == pytest.approx(14_020, rel=0.03)  # proxy at 20 splats/m², s = 0.5 m
    assert 12.0 <= est["total"]["gsd_mm_min"] and est["total"]["gsd_mm_max"] <= 16.3 + 1e-9  # tomb tops … water
    assert est["total"]["splats"] == pytest.approx(sum(t["splats"] for t in est["tiers"]))
    # the full estimate is built since S4b (tests/test_estimate.py); here only its argument check
    r = CliRunner().invoke(app, ["estimate", str(EGYPT / "drone.yaml"), "--strategy", "fast"])
    assert r.exit_code == 1 and "unknown strategy" in r.output
