"""T3-world: the «тест 2» window must draw the CURRENT web_t2 points.npz.

Maintainer, 22.12.2026: after the frame-000 pose fix the camera looked right but the world around it was still turned.
Measured: the window's «Сцена точки» was the pre-fix points.npz (work/show/t2/points.npz kept from the first build;
frame 000's points turned 36.2 deg about the vertical against 001-002). Cause: show_sh1.build copied the scene's
points only when the copy was missing. Old code (a2b3cda): the second build keeps the first cloud.
"""
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import show_sh1  # noqa: E402


def _fake_build(monkeypatch, tmp_path, src):
    import gigasplat.blender.run as gbr

    monkeypatch.setenv("GIGASPLAT_MEM_LIMIT_GB", "3")
    monkeypatch.setenv("GIGASPLAT_MIN_FREE_GB", "2")
    monkeypatch.setattr(show_sh1, "OUT", tmp_path / "show")
    monkeypatch.setattr(show_sh1, "scenes", lambda: {"tw": dict(points=src)})
    monkeypatch.setattr(show_sh1, "prepare", lambda name: [dict(tree={}, label="plan", short="walk", source="x",
                                                                 context=0, known_na=True)])
    monkeypatch.setattr(show_sh1, "plan_frustum", lambda tree, style=None: 1.0)
    for f, v in (("load_tree", None), ("resolve_up", (None, None)), ("display_rotation", None), ("up_gate", "ok")):
        monkeypatch.setattr(show_sh1.gts, f, (lambda v: lambda *a, **k: v)(v))
    monkeypatch.setattr(show_sh1.gts, "ply_frame", lambda tree: np.eye(4))
    seen = []
    monkeypatch.setattr(gbr, "run_script", lambda script, args, *a, **k: seen.append(args) or {})
    return seen


def test_rebuild_takes_the_changed_source_cloud(monkeypatch, tmp_path):
    src = tmp_path / "web_t2_points.npz"
    old = np.array([[1.0, 0.0, 0.0]], np.float32)
    new = np.array([[0.8, 0.6, 0.0]], np.float32)          # the same point turned 36.87 deg: the pose fix
    seen = _fake_build(monkeypatch, tmp_path, src)
    np.savez_compressed(src, P=old, C=np.zeros((1, 3), np.uint8))
    show_sh1.build("tw")
    drawn = pathlib.Path(seen[-1]["points_npz"])
    assert np.array_equal(np.load(drawn)["P"], old)
    np.savez_compressed(src, P=new, C=np.zeros((1, 3), np.uint8))   # web-import rebuilt its points.npz
    show_sh1.build("tw")
    assert np.array_equal(np.load(pathlib.Path(seen[-1]["points_npz"]))["P"], new)   # old code: still `old`


def test_unchanged_source_is_not_copied_again(monkeypatch, tmp_path):
    src = tmp_path / "web_t2_points.npz"
    np.savez_compressed(src, P=np.ones((2, 3), np.float32), C=np.zeros((2, 3), np.uint8))
    dst = tmp_path / "copy.npz"
    assert show_sh1.sync_points(src, dst) is True
    assert show_sh1.sync_points(src, dst) is False
    assert dst.read_bytes() == src.read_bytes()
