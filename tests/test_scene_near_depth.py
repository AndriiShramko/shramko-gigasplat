"""scripts/scene/near_depth.py: far depth becomes 'not known', near depth stays to the last step, and everything can be put back."""
import json

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw

tool = sw.tool("near_depth")
SHOTS = [((0, 1.6, 3, a), (sw.POLE,)) for a in (0, 20, 160)]


def depth(scene, i, folder="."):
    f = json.loads((scene / "transforms.json").read_text(encoding="utf-8"))["frames"][i]["depth_file_path"]
    return np.asarray(Image.open(scene / folder / f)).astype(np.int64)


def test_only_what_is_near_keeps_its_depth(tmp_path, capsys):
    sw.posed_scene(tmp_path, SHOTS)
    was = [depth(tmp_path, i) for i in range(3)]
    assert tool.main([str(tmp_path), "--within", "5"]) == 0
    for i, z in enumerate(was):
        now, near = depth(tmp_path, i), z * 0.0025 <= 5
        assert (now[near] == z[near]).all() and (now[~near] == 0).all()
        assert (depth(tmp_path, i, "depths_full") == z).all()
    assert "within 5 scene units" in capsys.readouterr().out


def test_another_distance_starts_from_the_full_depth_and_undo_gives_it_back(tmp_path):
    sw.posed_scene(tmp_path, SHOTS)
    was = [depth(tmp_path, i) for i in range(3)]
    for d in ("3", "7"):
        assert tool.main([str(tmp_path), "--within", d]) == 0
    assert (depth(tmp_path, 0) == np.where(was[0] * 0.0025 <= 7, was[0], 0)).all(), "the second cut does not start from the first one"
    assert tool.main([str(tmp_path), "--undo"]) == 0
    assert all((depth(tmp_path, i) == z).all() for i, z in enumerate(was)) and not (tmp_path / "depths_full").exists()


def test_without_a_distance_the_middle_depth_decides(tmp_path):
    sw.posed_scene(tmp_path, SHOTS)
    was = depth(tmp_path, 0)
    assert tool.main([str(tmp_path)]) == 0
    assert 0.2 < (depth(tmp_path, 0) > 0).mean() / (was > 0).mean() < 0.9


@pytest.mark.parametrize("args, word", [(["--undo"], "was not cut"), (["--within", "0"], "more than 0")])
def test_wrong_use_is_said_in_one_line(tmp_path, capsys, args, word):
    sw.posed_scene(tmp_path, SHOTS)
    with pytest.raises(SystemExit) as e:
        tool.main([str(tmp_path), *args])
    assert e.value.code == 2 and word in capsys.readouterr().err
