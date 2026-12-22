"""S3 SceneSpec (Appendix A): backend atlas and unknown keys rejected, preset deep merge with lists replaced,
primitive defaults from the preset, cross-field rules, the three Egypt files."""
from pathlib import Path

import pytest
from pydantic import ValidationError

from gigasplat.scene import ATLAS_BACKEND_ERROR, deep_merge, load_scene, scene_from_dict

ROOT = Path(__file__).resolve().parents[1]
EGYPT = ROOT / "examples" / "egypt-canal"


def _base(**over):
    d = {"name": "t", "project": "p", "preset": "hero-object", "l0": {"source": "synthetic"},
         "detail": {"primitives": [{"kind": "point", "name": "a", "at_m": [0, 0, 0]}]}}
    return deep_merge(d, over)


def test_backend_atlas_rejected_with_cli_hint():
    with pytest.raises(ValidationError, match=ATLAS_BACKEND_ERROR):
        scene_from_dict(_base(backend="atlas"))
    assert scene_from_dict(_base(backend="local")).backend == "local"
    assert scene_from_dict(_base()).backend == "mock"


@pytest.mark.parametrize("over", [{"colour": "red"}, {"plan": {"overlapp": 0.5}}, {"camera": {"fov": 60}},
                                  {"l0": {"source": "synthetic", "path": "x"}}])
def test_unknown_keys_rejected(over):
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        scene_from_dict(_base(**over))


def test_deep_merge_dicts_merge_lists_replace():
    a = {"plan": {"overlap": 0.6, "min_views": 3}, "keep_out": [1, 2], "x": {"l": [1, 2], "k": 1}}
    b = {"plan": {"min_views": 5}, "keep_out": [3], "x": {"l": [9]}}
    assert deep_merge(a, b) == {"plan": {"overlap": 0.6, "min_views": 5}, "keep_out": [3], "x": {"l": [9], "k": 1}}
    assert a["plan"]["min_views"] == 3  # inputs untouched


def test_preset_defaults_merged_under_the_scene():
    s = scene_from_dict(_base(plan={"min_views": 5}, display="monitor4k"))
    assert (s.plan.overlap, s.plan.min_views, s.plan.side_angle_deg, s.plan.max_levels) == (0.6, 5, 25, 6)
    assert s.display == "monitor4k" and s.detail.base_gsd_mm == 50 and s.mode == "enhance"
    p = s.detail.primitives[0]
    assert (p.gsd_min_mm, p.gsd_max_mm) == (2, 50)  # primitive defaults from the preset
    assert (s.camera.hfov_deg, s.camera.width, s.camera.height) == (60, 1280, 720)


def test_scene_list_replaces_not_appends(tmp_path):
    s = scene_from_dict(_base(detail={"primitives": [{"kind": "point", "name": "b", "at_m": [1, 2, 3]}]}))
    assert [p.name for p in s.detail.primitives] == ["b"]


@pytest.mark.parametrize("over,msg", [
    ({"name": "Bad Name"}, "pattern"),
    ({"schema_version": 2}, "schema_version"),
    ({"preset": "nope"}, "unknown preset"),
    ({"l0": {"source": "generate"}}, "inputs.image is required"),
    ({"l0": {"source": "ply", "ply": "missing.ply"}}, "existing l0.ply"),
    ({"mode": "restyle"}, "needs inputs.scan"),
    ({"mode": "restyle", "inputs": {"scan": "room.ply"}}, "style_prompt"),
    ({"inputs": {"scan": "room.obj"}}, ".ply or .spz"),
    ({"camera": {"width": 1000, "height": 700}}, "resolutions"),
    ({"camera": {"hfov_deg": 100}}, "hfov_deg"),
    ({"detail": {"base_gsd_mm": 1}}, "base_gsd_mm"),
    ({"scale_hint": {"factor": 2, "points": [[0, 0, 0], [1, 0, 0]], "length_m": 1}}, "exclusive"),
    ({"plan": {"camera_y_range_m": [5, 1]}}, "camera_y_range_m"),
    ({"caps": {"max_splats": 0}}, "max_splats"),
    ({"prompt": "x" * 4001}, "prompt"),
])
def test_rules_rejected(over, msg):
    with pytest.raises(ValueError, match=msg):
        scene_from_dict(_base(**over))


def test_rules_accepted_and_paths_resolved(tmp_path):
    (tmp_path / "room.ply").write_bytes(b"")
    s = scene_from_dict(_base(mode="restyle", inputs={"scan": "room.ply"}, restyle={"style_prompt": "marble"},
                              strategy="anchored-batches", scale_hint={"points": [[0, 0, 0], [2, 0, 0]], "length_m": 1}),
                        base_dir=tmp_path)
    assert s.strategy == "chisel-depth"  # restyle forces chisel
    assert s.inputs.scan == (tmp_path / "room.ply").resolve()
    assert s.metres_per_unit == pytest.approx(0.5)


def test_duplicate_primitive_names_rejected():
    prims = [{"kind": "point", "name": "a", "at_m": [0, 0, 0]}, {"kind": "volume", "name": "a",
                                                                  "box_min_m": [0, 0, 0], "box_max_m": [1, 1, 1]}]
    with pytest.raises(ValueError, match="unique"):
        scene_from_dict(_base(detail={"primitives": prims}))


def test_egypt_files():
    hero, ride, drone = (load_scene(EGYPT / f"{n}.yaml") for n in ("hero-boat", "canal-ride", "drone"))
    for s in (hero, ride, drone):
        assert s.project == "egypt-canal" and s.l0.source == "synthetic" and s.water_plane_y_m == 0
    assert hero.preset == "hero-object" and hero.detail.primitives[0].at_m == (24, 0.6, -1.0)
    t = ride.detail.primitives[0].tiers[0]
    assert ride.preset == "boat-ride" and (t.side, t.from_m, t.to_m, t.gsd_min_mm) == ("right", 100, 200, 5)
    v = drone.detail.primitives[0]
    assert drone.preset == "drone-flight" and (v.box_min_m, v.box_max_m) == ((0, 9, -30), (200, 64, 30))
    assert (hero.g_min_scene_mm, ride.g_min_scene_mm, drone.g_min_scene_mm) == (2, 2, 10)


def test_env_path_expanded(tmp_path, monkeypatch):
    """E1: a public scene names a private file as ${NAME}; the variable's value is the path, relative to the scene."""
    monkeypatch.setenv("GIGASPLAT_TEST_IMAGE", str(tmp_path / "photo.jpg"))
    s = scene_from_dict(_base(l0={"source": "generate"}, inputs={"image": "${GIGASPLAT_TEST_IMAGE}"}),
                        base_dir=ROOT)
    assert s.inputs.image == (tmp_path / "photo.jpg").resolve()
    monkeypatch.setenv("GIGASPLAT_TEST_DIR", "sub")
    s = scene_from_dict(_base(l0={"source": "generate"}, inputs={"image": "${GIGASPLAT_TEST_DIR}/in.png"}),
                        base_dir=tmp_path)
    assert s.inputs.image == (tmp_path / "sub" / "in.png").resolve()


@pytest.mark.parametrize("value", [None, ""])
def test_env_path_unset_is_an_error(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("GIGASPLAT_TEST_IMAGE", raising=False)
    else:
        monkeypatch.setenv("GIGASPLAT_TEST_IMAGE", value)
    with pytest.raises(ValueError, match="inputs.image: environment variable GIGASPLAT_TEST_IMAGE is not set"):
        scene_from_dict(_base(l0={"source": "generate"}, inputs={"image": "${GIGASPLAT_TEST_IMAGE}"}))


def test_egypt_real_files(monkeypatch):
    """E1 scenes: L0 generated from the photo named by GIGASPLAT_E1_IMAGE (no user folder in git), metres around the
    posed input at the origin, scale_hint left to U1 until L0 exists."""
    real = ROOT / "examples" / "egypt-real"
    monkeypatch.setenv("GIGASPLAT_E1_IMAGE", str(ROOT / "work" / "photo.jpg"))
    hero, ride, drone = (load_scene(real / f"{n}.yaml") for n in ("hero-boat", "canal-ride", "drone"))
    for s in (hero, ride, drone):
        assert s.project == "egypt-real" and s.l0.source == "generate" and s.l0.quality == "draft"
        assert s.inputs.image == (ROOT / "work" / "photo.jpg").resolve() and s.water_plane_y_m == -2.0
        assert s.scale_hint.factor is None and s.scale_hint.points is None
    assert hero.preset == "hero-object" and hero.detail.primitives[0].at_m == (-4.0, -1.5, -12.0)
    assert ride.preset == "boat-ride" and ride.detail.primitives[0].tiers[0].side == "both"
    assert drone.preset == "drone-flight" and drone.detail.primitives[0].box_min_m == (-10, 0, -80)
    text = "".join((real / f"{n}.yaml").read_text(encoding="utf-8") for n in ("hero-boat", "canal-ride", "drone"))
    assert ":\\" not in text and ":/" not in text  # no absolute path in the public files
