"""After a round: which cameras came home whole, and what was known of their views before. A made-up room, no card."""
from __future__ import annotations

import json
import sys

import numpy as np
import pytest

from scene_worlds import ROOT, atlas_camera, axes, shoot

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "growth"))
import what_came  # noqa: E402

WALK = [(0.0, 1.6, 4.0, 0), (0.0, 1.6, 2.0, 0)]                                      # both look along -z
VIEWS = [(1, 0.3, 1.6, 3.0, 5, True, 0.02), (1, 0.0, 1.6, 3.0, 180, False, 0.40), (1, -0.3, 1.6, 3.0, -5, True, 0.05),        # request, place, turn, trusted, outvoted
         (2, 0.0, 1.6, 0.0, 0, True, 0.03), (2, 0.0, 1.6, 0.0, 175, False, 0.80), (2, 0.0, 1.6, 2.5, 180, False, 0.30)]


def scene(at, size=1.0):
    at.mkdir()
    frames, notes, votes = [], [], []
    for i, (q, x, y, z, turn, ok, bad) in enumerate([(None, *w, True, 0.0) for w in WALK] + VIEWS):
        np.save(at / f"v{i}.npy", shoot(x, y, z, turn, boxes=())[1] * size)
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = axes(turn), np.array([x, y, z]) * size
        frames.append(dict(file_path=f"v{i}.png", depth_file_path=f"v{i}.npy", transform_matrix=M.tolist(), w=160, h=90, fl_x=80.0, fl_y=80.0, cx=80.0, cy=45.0))
        notes.append(dict(file=f"v{i}.png", name=f"n{i}", request=q, walk=q is None))
        votes.append(dict(file=f"v{i}.png", walk=q is None, trusted=ok, outvoted=bad, confirmed=0.9, asked=9))
    for name, data in (("transforms.json", dict(frames=frames)), ("views.json", dict(frames=notes)), ("votes.json", dict(views=votes))):
        (at / name).write_text(json.dumps(data), encoding="utf-8")
    return at


def test_it_says_what_was_known_and_how_the_views_came_home(tmp_path, capsys):
    rows = what_came.run(scene(tmp_path / "room"), out=tmp_path / "all.json")
    said = capsys.readouterr().out
    r = {x["name"]: x for x in rows}
    assert [r[f"n{i}"]["way"] for i in range(2, 8)] == ["whole", "part", "whole", "whole", "lost", "part"]
    assert r["n2"]["known"] > 0.8 and r["n3"]["known"] < 0.1 and r["n5"]["known"] > 0.6      # beside the walk, turned round, a step on
    assert r["n6"]["known"] < 0.2, "a view that was not trusted teaches nothing about the next one"
    assert r["n2"]["angle"] < 15 < 90 < r["n3"]["angle"] and abs(r["n2"]["up"]) < 1 and abs(r["n2"]["height"]) < 0.1
    known = next(x for x in said.splitlines() if x.startswith("known"))
    assert "100%" in known.split()[1] and "50% came home whole" in said and "in the worst request (2) 33%" in said
    assert "under 50% known: 3 views, 0% whole" in said and len(json.loads((tmp_path / "all.json").read_text(encoding="utf-8"))["views"]) == 6


def test_the_size_of_the_scene_does_not_matter(tmp_path):
    a, b = (what_came.run(scene(tmp_path / str(n), n)) for n in (1.0, 25.0))
    for x, y in zip(a, b, strict=True):
        assert all(x[k] == y[k] or x[k] == pytest.approx(y[k], abs=0.02) for k in ("known", "close", "quarrel", "angle", "far", "height", "step", "up"))


def test_with_the_bodies_only_the_pictures_that_went_along_count(tmp_path):
    at = scene(tmp_path / "room")
    x, y, z, turn = WALK[0]
    bodies = []
    for n, looks in ((1, []), (2, [atlas_camera(x, y, z, turn)])):
        bodies.append(tmp_path / f"r{n}.json")
        bodies[-1].write_text(json.dumps(dict(contextFrames=[dict(camera=c) for c in looks])), encoding="utf-8")
    r = {v["name"]: v for v in what_came.run(at, bodies=bodies)}
    assert r["n2"]["known"] == 0 and r["n2"]["along"] == 0 and r["n5"]["along"] == 1 and r["n5"]["known"] < 0.6


def test_the_word_of_the_person_counts_more(tmp_path):
    (tmp_path / "v.json").write_text(json.dumps({"n2": "lost", "v3.png": "whole"}), encoding="utf-8")
    r = {v["name"]: v["way"] for v in what_came.run(scene(tmp_path / "room"), only=[1], verdicts=tmp_path / "v.json")}
    assert r == {"n2": "lost", "n3": "whole", "n4": "whole"}
    (tmp_path / "v.json").write_text(json.dumps({"n2": "fine"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        what_came.run(tmp_path / "room", verdicts=tmp_path / "v.json")


def test_a_hard_place_is_not_taken_for_a_rule():
    """Request 1 is a hall: few views come home, and all of them were better known than those of request 2. Inside each request the known share says nothing."""
    rows = [dict(request=1, known=k, way="whole" if i % 4 == 0 else "part") for i, k in enumerate([0.8, 0.8, 0.8, 0.8] * 5)]
    rows += [dict(request=2, known=k, way="part" if i % 4 == 0 else "whole") for i, k in enumerate([0.4, 0.4, 0.4, 0.4] * 5)]
    assert what_came.tells([r["known"] for r in rows], [r["way"] == "whole" for r in rows]) == pytest.approx(0.25)
    assert what_came.inside(rows, "known") == pytest.approx(0.5)
    assert what_came.tells([1, 2], [True, True]) is None


def test_a_view_you_took_out_was_paid_for_and_counts_as_lost(tmp_path):
    at = scene(tmp_path / "room")
    top, votes = (json.loads((at / f).read_text(encoding="utf-8")) for f in ("transforms.json", "votes.json"))
    (at / "transforms_dropped.json").write_text(json.dumps({"at": [2], "frames": [top["frames"].pop(2)]}), encoding="utf-8")
    votes["views"][2].update(trusted=False, outvoted=0.02, dropped=True)
    (at / "transforms.json").write_text(json.dumps(top), encoding="utf-8")
    (at / "votes.json").write_text(json.dumps(votes), encoding="utf-8")
    assert {v["name"]: v["way"] for v in what_came.run(at, only=[1])} == {"n2": "lost", "n3": "part", "n4": "whole"}
