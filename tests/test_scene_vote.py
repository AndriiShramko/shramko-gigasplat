"""scripts/scene/vote.py on a made-up room: a wrong object and a wrong colour are outvoted, what is not known stays unknown, the walk is left alone."""
import json

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw

tool = sw.tool("vote")
WRONG = (np.array([-1.6, 0.0, -1.0]), np.array([-0.4, 2.6, -0.2]), (90, 200, 90))        # a block that only one view has
RING = [(0.6 * np.sin(np.radians(t)), 1.6, 3 + 0.6 * np.cos(np.radians(t)), a) for t, a in zip(range(0, 360, 40), (-20, -10, 0, 10, 20, 15, 5, -5, -15))]
LIAR = 4


def votes_of(scene, *more):
    assert tool.main([str(scene), "--width", str(sw.W), *more]) == 0
    v = json.loads((scene / "votes.json").read_text(encoding="utf-8"))
    return v, {r["file"]: r for r in v["views"]}


def mask(scene, i):
    return np.asarray(Image.open(scene / f"masks/{i:03d}.png")) > 0


def shots(liar=(sw.POLE, WRONG)):
    return [(s, liar if i == LIAR else (sw.POLE,)) for i, s in enumerate(RING)]


def seen(i, box):
    """Where a view shows the box."""
    return sw.shoot(*RING[i], boxes=(box,))[1] < sw.shoot(*RING[i], boxes=())[1] - 0.05


def test_a_planted_object_is_masked_and_its_view_not_trusted(tmp_path):
    F = sw.posed_scene(tmp_path, shots())
    v, by = votes_of(tmp_path)
    assert v["not_trusted"] == [f"images/{LIAR:03d}.png"] and len(v["trusted"]) == len(RING) - 1
    assert "outvoted" in by[f"images/{LIAR:03d}.png"]["reason"]
    block, use = seen(LIAR, WRONG), mask(tmp_path, LIAR)
    assert block.mean() > 0.12
    assert (~use)[block].mean() > 0.9, "the block is black in the mask"
    edge = np.zeros_like(block)
    ys, xs = np.nonzero(block)
    edge[max(0, ys.min() - 6):ys.max() + 7, max(0, xs.min() - 6):xs.max() + 7] = True
    assert use[~edge].mean() > 0.97, "the rest of that view is used"
    for i in range(len(RING)):
        if i != LIAR:
            assert mask(tmp_path, i).mean() > 0.95, "one wrong view does not spoil the others"
    top = json.loads((tmp_path / "transforms.json").read_text(encoding="utf-8"))["frames"]
    assert [f["mask_path"] for f in top] == [f"masks/{i:03d}.png" for i in range(len(F))]


def test_the_same_surface_in_another_colour_is_outvoted(tmp_path):
    sw.posed_scene(tmp_path, shots((sw.POLE,)))
    f = tmp_path / f"images/{LIAR:03d}.png"
    rgb = np.asarray(Image.open(f)).copy()
    rgb[40:80, 40:120] += 128                                 # wraps around: every channel is far off
    Image.fromarray(rgb).save(f)
    votes_of(tmp_path)
    use = mask(tmp_path, LIAR)
    assert use[45:75, 45:115].mean() < 0.1 and use[:30].mean() > 0.95


def test_unknown_depth_is_no_word_against_anybody(tmp_path):
    F = sw.posed_scene(tmp_path, shots((sw.POLE,)))
    for i in range(1, len(F)):                                 # all but the first lose the depth of their right half; one knows nothing at all
        d = tmp_path / F[i]["depth_file_path"]
        z = np.asarray(Image.open(d)).copy()
        z[:, sw.W // 2:] = 0
        Image.fromarray(z if i != 3 else z * 0).save(d)
    v, by = votes_of(tmp_path)
    for i in range(len(F)):
        assert mask(tmp_path, i).mean() > 0.95, "nothing is called empty or sky because its depth is missing"
        assert by[f"images/{i:03d}.png"]["outvoted"] < 0.02
    assert by["images/003.png"]["trusted"] is False and "no depth" in by["images/003.png"]["reason"]
    assert by["images/003.png"]["not_known"] == 1.0


def test_the_walk_counts_four_times_and_is_never_masked(tmp_path):
    # two frames show the block, two do not, all from nearly the same place: the walk decides
    s = [(0.05 * k, 1.6, 3.0, 0.0) for k in range(4)]
    boxes = [(WRONG,), (WRONG,), (), ()]
    sw.posed_scene(tmp_path, list(zip(s, boxes)))
    block = sw.shoot(*s[1], boxes=(WRONG,))[1] < sw.shoot(*s[1], boxes=())[1] - 0.05
    _, by = votes_of(tmp_path, "--walk", "images/003.png")
    assert (~mask(tmp_path, 1))[block].mean() > 0.9 and (~mask(tmp_path, 0))[block].mean() > 0.9
    assert mask(tmp_path, 3).all() and by["images/003.png"]["walk"]
    votes_of(tmp_path, "--walk", "images/000.png")
    assert mask(tmp_path, 1)[block].mean() > 0.9 and mask(tmp_path, 0).all()


def test_even_an_outvoted_walk_frame_is_used_whole(tmp_path):
    sw.posed_scene(tmp_path, [((0.05 * k, 1.6, 3.0, 0.0), (WRONG,) if k == 0 else ()) for k in range(8)])
    _, by = votes_of(tmp_path, "--walk", "images/000.png")
    assert by["images/000.png"]["outvoted"] > 0.1, "seven others say no, the frame itself counts four"
    assert mask(tmp_path, 0).all() and by["images/000.png"]["reason"] == "the person's own frame"


def test_repeats_have_one_voice_and_kept_out_views_none(tmp_path):
    s = [(0.05 * k, 1.6, 3.0, 0.0) for k in range(5)]
    F = sw.posed_scene(tmp_path, list(zip(s, [(WRONG,), (), (), (WRONG,), (WRONG,)])))
    top = {"camera_model": "OPENCV"}
    twins = []
    for t in range(6):                                         # the liar is put in seven times, two more liars are kept out
        name = f"images/000_{t}.png"
        Image.open(tmp_path / "images/000.png").save(tmp_path / name)
        twins.append({**F[0], "file_path": name})
    (tmp_path / "transforms.json").write_text(json.dumps({**top, "frames": F[:3] + twins}), encoding="utf-8")
    (tmp_path / "transforms_kept_out.json").write_text(json.dumps({**top, "frames": F[3:]}), encoding="utf-8")
    v, by = votes_of(tmp_path)
    block = sw.shoot(*s[0], boxes=(WRONG,))[1] < sw.shoot(*s[0], boxes=())[1] - 0.05
    assert (~mask(tmp_path, 0))[block].mean() > 0.9, "two honest frames outvote one liar, however often it is put in"
    assert mask(tmp_path, 1).mean() > 0.95 and mask(tmp_path, 2).mean() > 0.95
    assert len(by) == 5 and by["images/003.png"]["kept_out"] and not by["images/003.png"]["trusted"]
    top = json.loads((tmp_path / "transforms.json").read_text(encoding="utf-8"))["frames"]
    assert len({f["mask_path"] for f in top}) == 9 and all((tmp_path / f["mask_path"]).is_file() for f in top)


def test_two_requests_may_ask_for_one_camera(tmp_path):
    s = [(0.0, 1.6, 3.0, 0.0), (0.0, 1.6, 3.0, 0.0), (0.05, 1.6, 3.0, 0.0), (0.1, 1.6, 3.0, 0.0)]
    sw.posed_scene(tmp_path, list(zip(s, [(WRONG,), (), (), ()])))
    _, by = votes_of(tmp_path)
    assert len(by) == 4 and not by["images/000.png"]["trusted"] and by["images/001.png"]["trusted"]
    assert mask(tmp_path, 0).mean() < 0.9 and mask(tmp_path, 1).mean() > 0.95


def test_clear_errors(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        tool.main([str(tmp_path)])
    assert e.value.code == 2 and "transforms.json does not exist" in capsys.readouterr().err
    sw.posed_scene(tmp_path, shots()[:3])
    with pytest.raises(SystemExit) as e:
        tool.main([str(tmp_path), "--walk", "walk/*.jpg"])
    assert e.value.code == 2 and "walk/*.jpg" in capsys.readouterr().err


def test_after_atlas_to_scene_the_walk_is_known_and_start_points_are_cleaned(tmp_path):
    make = sw.tool("atlas_to_scene")
    walk = [(0, 1.6, 4 - k, 0.0) for k in range(3)]
    views = [(0.3, 1.6, 3.5 - 0.5 * k, 0.0) for k in range(4)]
    for i, s in enumerate(walk):
        sw.save(tmp_path / "walk", f"{i:03d}", *sw.shoot(*s))
    for i, s in enumerate(views):
        sw.save(tmp_path / "views", f"{i:03d}", *sw.shoot(*s, boxes=(sw.POLE, WRONG) if i == 1 else (sw.POLE,)))
    r = sw.write_request(tmp_path / "r.json", [sw.atlas_camera(*s) for s in views], [sw.context(tmp_path / "walk", f"{i:03d}", sw.atlas_camera(*s)) for i, s in enumerate(walk)])
    out = tmp_path / "scene"
    assert make.main(["--request", str(r), "--views", str(tmp_path / "views"), "--out", str(out), "--walk-times", "2"]) == 0

    def on_block():
        raw = (out / "points3d.ply").read_bytes()
        x = np.frombuffer(raw, [("p", "<f4", 3), ("c", "u1", 3)], offset=raw.index(b"end_header\n") + 11)["p"]
        return int(((x > WRONG[0] - 0.02) & (x < WRONG[1] + 0.02) & (x[:, 1:2] > 0.1)).all(1).sum()), len(x)     # the floor under it is real

    assert on_block()[0] > 10
    _, by = votes_of(out)
    assert sum(r["walk"] for r in by.values()) == 3 and len(by) == 7
    left, all_ = on_block()
    assert left <= 0.001 * all_ and all_ > 1000


def test_a_bad_view_leaves_by_your_word_and_comes_back_without_it(tmp_path, capsys):
    sw.posed_scene(tmp_path, shots((sw.POLE,)))
    notes = [dict(file=f"images/{i:03d}.png", name="same" if i > 6 else f"r1_{i:02d}", request=1 + (i == 8), walk=i == 0) for i in range(len(RING))]
    (tmp_path / "views.json").write_text(json.dumps({"frames": notes}), encoding="utf-8")
    before = json.loads((tmp_path / "transforms.json").read_text(encoding="utf-8"))["frames"]
    word = tmp_path / "words.json"
    word.write_text(json.dumps({"r1_03": "lost", "images/005.png": "part", "2/same": "lost"}), encoding="utf-8")
    for _ in range(2):                                          # a second run changes nothing
        v, by = votes_of(tmp_path, "--verdicts", str(word))
        now = [f["file_path"] for f in json.loads((tmp_path / "transforms.json").read_text(encoding="utf-8"))["frames"]]
        assert now == [f"images/{i:03d}.png" for i in (0, 1, 2, 4, 5, 6, 7)] and {"images/003.png", "images/005.png", "images/008.png"} == set(v["not_trusted"])
        assert by["images/003.png"]["dropped"] and "dropped" not in by["images/005.png"] and by["images/005.png"]["reason"] == "your word: part"
        assert all(r["asked"] <= 6 for r in v["views"] if not r.get("dropped")), "a view that is out has no voice"
    v, _ = votes_of(tmp_path)
    top = json.loads((tmp_path / "transforms.json").read_text(encoding="utf-8"))["frames"]
    assert [f["file_path"] for f in top] == [f["file_path"] for f in before] and not (tmp_path / "transforms_dropped.json").exists() and not v["not_trusted"]
    for bad, say in (({"r1_00": "lost"}, "own frame"), ({"same": "lost"}, "REQUEST/NAME"), ({"r9_00": "lost"}, "no view has the name"), ({"r1_01": "bad"}, "none of whole")):
        word.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(SystemExit):
            tool.main([str(tmp_path), "--verdicts", str(word)])
        assert say in capsys.readouterr().err


def test_your_word_makes_a_view_trusted(tmp_path):
    sw.posed_scene(tmp_path, shots())
    (tmp_path / "words.json").write_text(json.dumps({f"images/{LIAR:03d}.png": "whole"}), encoding="utf-8")
    v, _ = votes_of(tmp_path, "--verdicts", str(tmp_path / "words.json"))
    assert not v["not_trusted"] and mask(tmp_path, LIAR).mean() < 0.95, "its mask stays"
