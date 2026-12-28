"""Cleaned drives go back into a scene (scripts/scene/clean): two drawings of one place never meet, and a place no drive shows is not forgotten. No graphics card is needed."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parents[1] / "scripts/scene/clean"
sys.path.insert(0, str(HERE))
import mix_frames as mix  # noqa: E402

FLIP = np.diag([1.0, -1, -1, 1])
W, H, F = 1280, 720, 800.0
WALL = 5.0                                                     # a wall in front of the first camera


def camera(x=0.0, z=0.0, yaw=0.0):
    a = np.radians(yaw)
    M = np.eye(4)
    M[:3, :3] = [[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]]
    M[:3, 3] = x, 0, z
    return M


def wall_depth(M, w=W, h=H, f=F):
    """Depth of the wall z = -WALL, 0 where the camera looks past it."""
    u, v = np.meshgrid((np.arange(w) + 0.5 - w / 2) / f, -(np.arange(h) + 0.5 - h / 2) / f)
    d = np.stack([u, v, -np.ones_like(u)], -1) @ M[:3, :3].T
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (-WALL - M[2, 3]) / d[..., 2]
    return np.where(np.isfinite(z) & (z > 0), z, 0).astype(np.float32)


@pytest.fixture
def place(tmp_path):
    """One bought picture that looks straight at a wall, and a place for drives."""
    scene = tmp_path / "scene"
    (scene / "images").mkdir(parents=True)
    Image.new("RGB", (W, H), (90, 90, 90)).save(scene / "images/a.jpg")
    np.save(scene / "a.npy", wall_depth(camera()))
    json.dump(dict(camera_model="OPENCV", frames=[dict(file_path="images/a.jpg", depth_file_path="a.npy", w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2, transform_matrix=camera().tolist())]),
              open(scene / "transforms.json", "w"))

    def drive(name, cams, size=(W, H), missing=0):
        pack, done = tmp_path / "packs" / name, tmp_path / "cleaned" / name
        pack.mkdir(parents=True)
        done.mkdir(parents=True)
        K = np.array([[F, 0, W / 2], [0, F, H / 2], [0, 0, 1]], np.float32)
        np.savez(pack / "cameras.npz", target_poses=np.array([M @ FLIP for M in cams], np.float32), target_intrinsics=np.stack([K] * len(cams)))
        np.save(pack / "rendering.npy", np.stack([np.dstack([np.zeros((H, W, 3), np.float32), wall_depth(M), np.ones((H, W), np.float32)]) for M in cams]))
        for i in range(len(cams) - missing):
            Image.new("RGB", size, (120, 60, 30)).save(done / f"{i:03d}.png")

    def go(**k):
        r = mix.run(scene, tmp_path / "packs", tmp_path / "cleaned", tmp_path / "out", keep=0, **k)
        J = json.load(open(tmp_path / "out/transforms.json"))["frames"]
        old = [f for f in J if f["file_path"].endswith("a.jpg")]
        mask = np.asarray(Image.open(tmp_path / "out" / old[0]["mask_path"])) > 127 if old else np.zeros((H, W), bool)
        return r, J, mask

    return drive, go, tmp_path


def test_a_bought_picture_teaches_only_what_no_cleaned_frame_shows(place):
    drive, go, _ = place
    drive("d000", [camera(yaw=np.degrees(np.arctan(W / 2 / F)))])                             # turned to the left by half a picture: it shows the left half of the wall
    _, _, mask = go()
    assert mask[:, W // 2 + 40:].mean() > 0.99                 # the right half still teaches: nothing is forgotten
    assert not mask[H // 4:-H // 4, :W // 2 - 40].any()        # the left half has one drawing only (its corners by the middle lie outside of the turned picture)


@pytest.mark.parametrize("name, cam", [("from the side", camera(x=-7.0, z=-3.0, yaw=-70)), ("from far away", camera(z=20.0))])
def test_a_frame_from_another_side_or_too_far_away_does_not_count(place, name, cam):
    drive, go, _ = place
    drive("d000", [cam])
    _, _, mask = go()
    assert mask.mean() > 0.95, name


def test_the_model_cuts_the_middle_out_and_does_not_squeeze(place):
    drive, go, out = place
    drive("d000", [camera()], size=(832, 480))
    r, J, _ = go()
    f = next(f for f in J if f["file_path"].endswith(".png"))
    assert f["fl_x"] == pytest.approx(f["fl_y"], rel=2e-3)     # square pixels: 853 x 480 with the sides cut off
    assert f["cx"] == pytest.approx(416, abs=1) and f["cy"] == pytest.approx(240, abs=1)
    assert 0.005 < r["left"][0] < 0.04                         # the strips that were cut off (16 of 1280 pixels on both sides) are not said to be shown


def test_a_drive_that_is_not_complete_is_left_out(place):
    drive, go, _ = place
    drive("d000", [camera(), camera(x=0.1)], missing=1)
    drive("d001", [camera(x=0.2)])
    r, J, _ = go()
    assert r["cleaned"] == 1 and all("d000" not in f["file_path"] for f in J)


def test_frames_are_kept_out_for_the_score(place):
    drive, _, tmp = place
    drive("d000", [camera(x=0.05 * i) for i in range(10)])
    r = mix.run(tmp / "scene", tmp / "packs", tmp / "cleaned", tmp / "out", keep=5)
    held = json.load(open(tmp / "out/transforms_kept_out.json"))["frames"]
    train = {f["file_path"] for f in json.load(open(tmp / "out/transforms.json"))["frames"]}
    assert r["kept_out"] == 2 == len(held) and not train & {f["file_path"] for f in held}


def test_the_runner_skips_what_is_done_and_refuses_what_is_no_pack(place):
    drive, _, tmp = place
    drive("d000", [camera()])
    call = [sys.executable, str(HERE / "run_worldverse.py"), "--code", str(tmp), "--model", str(tmp), "--out", str(tmp / "cleaned")]
    r = subprocess.run([*call, str(tmp / "packs/d000")], capture_output=True, text=True)
    assert r.returncode == 0 and "1 of 1 frames are there" in r.stdout
    r = subprocess.run([*call, str(tmp / "scene")], capture_output=True, text=True)
    assert r.returncode == 2 and "no pack" in r.stderr


def test_the_runner_looks_at_memory_and_card_before_it_starts():
    import run_worldverse as run
    assert run.in_the_way(0, 0) == ""
    assert "memory are free" in run.in_the_way(1e9, 0)
    assert "other programs" in run.in_the_way(0, 12)


def test_the_windows_build_of_sageattention_changes_only_what_it_knows():
    import sage_windows as sage
    linux = ('CXX_FLAGS = ["-g", "-O3", "-std=c++17"]\nNVCC_FLAGS = [\n        "-Xptxas=-v",\n]\n    CXX_FLAGS += [f"-D_GLIBCXX_USE_CXX11_ABI={ABI}"]\n'
             '    NVCC_FLAGS += [f"-D_GLIBCXX_USE_CXX11_ABI={ABI}"]\nrest\n')
    out = sage.for_windows(linux)
    assert "/std:c++17" in out and "-O3" not in out and "GLIBCXX" not in out and "-allow-unsupported-compiler" in out and out.endswith("rest\n")
    with pytest.raises(ValueError, match="has changed"):
        sage.for_windows(out)
