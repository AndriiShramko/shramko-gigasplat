"""S3 presets (spec §4.2): the six files load, state every key explicitly and match the table; a file without
`display` is refused (no silent default)."""
import shutil

import pytest
import yaml
from pydantic import ValidationError

from gigasplat.detail.presets import PRESET_DIR, Preset, load_preset, preset_names

TABLE = {  # name: display, gsd_min_mm, gsd_max_mm, primitive kind, overlap, min_views, side_angle_deg, mode
    "hero-object": ("quest3", 2, 50, "point", 0.6, 3, 25, "enhance"),
    "walkthrough": ("quest3", 2, 100, "path", 0.6, 3, 25, "enhance"),
    "boat-ride": ("quest3", 2, 100, "path", 0.6, 3, 25, "enhance"),
    "drone-flight": ("quest3", 10, 200, "volume", 0.6, 3, 25, "enhance"),
    "city-overview": ("uniform", 100, 500, "volume", 0.6, 3, 25, "enhance"),
    "restyle-room": ("uniform", 5, 20, "volume", 0.6, 3, 25, "restyle"),
}
EYE = {"walkthrough": 0, "boat-ride": 0}  # lead S5a: paths drawn at eye height; other presets 1.6 m
HEIGHTS = {"walkthrough": (1.6, 1.6), "boat-ride": (1.0, 1.0), "drone-flight": (5, 60), "city-overview": (50, 300)}


def test_six_presets():
    assert preset_names() == sorted(TABLE)


@pytest.mark.parametrize("name", sorted(TABLE))
def test_preset_matches_table_with_every_key(name):
    raw = yaml.safe_load((PRESET_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    assert set(raw) == set(Preset.model_fields)  # every key written out, nothing left to a default
    p = load_preset(name)
    assert (p.display, p.gsd_min_mm, p.gsd_max_mm, p.primitive.kind, p.overlap, p.min_views, p.side_angle_deg,
            p.mode) == TABLE[name]
    assert p.primitive.height_m == HEIGHTS.get(name)
    assert p.viewer.eye_height_m == EYE.get(name, 1.6)


@pytest.mark.parametrize("key", ["display", "mode", "gsd_min_mm", "overlap"])
def test_missing_key_refused(tmp_path, key):
    shutil.copy(PRESET_DIR / "hero-object.yaml", tmp_path / "hero-object.yaml")
    raw = yaml.safe_load((tmp_path / "hero-object.yaml").read_text(encoding="utf-8"))
    del raw[key]
    (tmp_path / "hero-object.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError, match=key):
        load_preset("hero-object", tmp_path)


def test_unknown_preset_and_bad_display(tmp_path):
    with pytest.raises(ValueError, match="available: boat-ride"):
        load_preset("nope")
    raw = yaml.safe_load((PRESET_DIR / "hero-object.yaml").read_text(encoding="utf-8"))
    raw["display"] = "phone"
    (tmp_path / "hero-object.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError, match="display"):
        load_preset("hero-object", tmp_path)
