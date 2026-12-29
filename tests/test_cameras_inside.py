"""A camera inside a drawn pillar is counted, one in free air is not."""
import importlib.util
import json
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("cameras_inside", Path(__file__).parents[1] / "scripts/qa/cameras_inside.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


def cam(x, z, name):
    M = np.eye(4)
    M[:3, 3] = x, 0, z
    return dict(fl_x=160.0, fl_y=160.0, cx=160.0, cy=90.0, w=320, h=180, transform_matrix=M.tolist(), file_path=name, depth_file_path=f"{name}.npy")


def scene(tmp_path):
    # five cameras in a row look along -z at a wall 10 away; "in" stands on that wall, "free" stands half way to it
    fs = [cam(x, 0.0, f"row{x}") for x in (-2, -1, 0, 1, 2)] + [cam(0, -10.0, "in"), cam(0, -5.0, "free")]
    depth = {f["file_path"]: np.full((180, 320), 10.0, np.float32) for f in fs}
    depth["in"][:] = depth["free"][:] = 0.0                      # these two know nothing themselves
    for f in fs:
        np.save(tmp_path / f["depth_file_path"], depth[f["file_path"]])
    (tmp_path / "transforms.json").write_text(json.dumps({"frames": fs}), encoding="utf-8")
    return fs, depth


def test_counts_only_the_camera_on_the_wall(tmp_path):
    fs, depth = scene(tmp_path)
    n = dict(zip([f["file_path"] for f in fs], ci.count_inside(fs, lambda f: depth[f["file_path"]])))
    assert n["in"] == 5 and n["free"] == 0 and n["row0"] == 0


def test_own_depth_does_not_count(tmp_path):
    f = cam(0, 0.0, "a")
    assert ci.count_inside([f], lambda _: np.full((180, 320), 0.5, np.float32)).tolist() == [0]


def test_command_names_the_camera(tmp_path, capsys):
    scene(tmp_path)
    assert ci.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "camera of in" in out and "free" not in out and "1 of 7 cameras" in out


def test_the_radius_follows_the_size_of_the_scene_and_pictures_of_depth_are_read(tmp_path, capsys):
    """The same room 25 times smaller, with the 16-bit depth of atlas_to_scene.py: the free camera stands 0.2 units from the wall and is still free."""
    from PIL import Image
    fs, depth = scene(tmp_path)
    for f in fs:
        M = np.array(f["transform_matrix"])
        M[:3, 3] /= 25
        f["transform_matrix"], f["depth_file_path"] = M.tolist(), f"{f['file_path']}.png"
        Image.fromarray(np.round(depth[f["file_path"]] / 25 / 0.0025).astype(np.uint16)).save(tmp_path / f["depth_file_path"])
    (tmp_path / "transforms.json").write_text(json.dumps({"frames": fs}), encoding="utf-8")
    assert ci.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "camera of in" in out and "free" not in out and "1 of 7 cameras" in out
