"""A made-up hall whose pictures all look to one end: the plan has to look where they did not, stand where a person can stand, and be the same in a hall 25 times larger.
A second hall has a gallery: the gate has to notice that no picture was taken up there. No card."""
from __future__ import annotations

import json
import sys

import numpy as np
import pytest

import scene_worlds
from scene_worlds import HI, LO, ROOT, axes, shoot
from test_walk_behind import hall

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "growth"))
import even_cover  # noqa: E402


def one_sided(at, size=1.0):
    """The same hall, but no picture of the last three places on the walk looks to the right (+x)."""
    hall(at, size)
    for name, key in (("transforms.json", "file_path"), ("views.json", "file")):
        t = json.loads((at / name).read_text(encoding="utf-8"))
        t["frames"] = [f for f in t["frames"] if int(f[key][1:-4]) < 12 or int(f[key][1:-4]) % 4 != RIGHT]
        (at / name).write_text(json.dumps(t), encoding="utf-8")
    return at


RIGHT = max(range(4), key=lambda i: -axes((-90, 0, 90, 180)[i], -10)[0, 2])        # which of the four looks of a place goes to +x


def cameras(res):
    return np.array([v["c2w_world"] for g in res["groups"] for v in g["views"]])


def test_the_new_cameras_bring_what_is_missing(tmp_path, capsys):
    res = even_cover.run(one_sided(tmp_path / "hall"), tmp_path / "plan", requests=2, eye=1.5, within=5.0)
    said = capsys.readouterr().out
    known = [int(line.split(":")[1].split("%")[0]) for line in said.splitlines() if line.startswith("  request")]
    first = int(said.split("looks: ")[1].split("%")[0])
    assert first < known[0] <= known[-1] and known[0] - first >= known[-1] - known[0]     # each request brings less than the one before
    M = cameras(res)
    x, y, z = M[:, :3, 3].T
    assert 0 < len(M) <= 64 and (M[:, :3, 3] > LO).all() and (M[:, :3, 3] < HI).all() and (y > 0.8).all() and (y < 2.4).all()       # inside the hall, eyes over the floor
    assert (M[:, 1, 1] > 0.9).all() and np.allclose(np.linalg.det(M[:, :3, :3]), 1)
    assert (tmp_path / "plan" / "map.jpg").is_file() and all(len(g["views"]) <= 32 for g in res["groups"])


def test_without_a_number_of_requests_it_only_measures(tmp_path):
    assert even_cover.run(one_sided(tmp_path / "hall"), tmp_path / "plan", eye=1.5, within=5.0) is None
    assert not (tmp_path / "plan" / "growth.json").exists()
    res = json.loads((tmp_path / "plan" / "cover.json").read_text(encoding="utf-8"))
    assert res["rule"] == dict(times_as_far=1.5, cosine=0.8)                       # one rule for every question
    even_cover.main([str(tmp_path / "hall"), "--out", str(tmp_path / "old"), "--eye", "1.5", "--within", "5", "--old-rule"])
    old = json.loads((tmp_path / "old" / "cover.json").read_text(encoding="utf-8"))
    assert old["rule"] == dict(times_as_far=1.6, cosine=0.5) and old["all"]["shown"] > res["all"]["shown"]      # so older numbers can be compared


def test_no_length_of_one_scene_is_in_it(tmp_path):
    a = cameras(even_cover.run(one_sided(tmp_path / "small"), tmp_path / "p1", requests=1, eye=1.5, within=5.0))
    b = cameras(even_cover.run(one_sided(tmp_path / "large", 25.0), tmp_path / "p2", requests=1, eye=37.5, within=125.0))
    a, b = a[np.lexsort(a[:, :3, 3].round(2).T)], b[np.lexsort((b[:, :3, 3] / 25).round(2).T)]
    near = np.linalg.norm(a[:, None, :3, 3] * 25 - b[None, :, :3, 3], axis=-1).min(1) < 12
    assert len(a) == len(b) and near.mean() > 0.8


def test_a_stray_point_is_no_wall_for_the_plan(tmp_path):
    F, D = even_cover.frames(hall(tmp_path / "hall"))
    X = even_cover.points(F, D)
    eye = np.array(F[0]["M"])[:3, 3]
    stray = eye + (X[:200] - eye) * 0.4                                             # hangs before the wall that the first picture sees
    left = even_cover.confirmed(np.concatenate([X, stray]).astype(np.float32), F, D)
    assert len(left) >= 0.97 * len(X)                                               # the hall itself stays
    near = np.linalg.norm(left[:, None] - stray[None, ::10].astype(np.float32), axis=-1).min(0)
    assert (near > 1e-3).all()


GALLERY = (np.array([-6.0, 3.0, -6.0]), np.array([-2.0, 3.3, 6.0]), (180, 180, 180))          # its floor lies two heights of the eyes over the hall
SOLID = (np.array([3.0, 3.0, -6.0]), np.array([6.0, 8.0, 6.0]), (90, 90, 90))                 # the ceiling of a low aisle: over it is only wall, nobody stands there


@pytest.fixture
def two_floors(tmp_path, monkeypatch):
    """Builds a hall 8 high with a gallery on the left. Pictures to all sides from many places below, and from the gallery only when ``up`` says so."""
    monkeypatch.setattr(scene_worlds, "HI", np.array([6.0, 8.0, 6.0]))

    def build(name, up, size=1.0):
        at = tmp_path / name
        at.mkdir()
        stands = [(x, 1.5, z) for z in (4.8, 1.6, -1.6, -4.8) for x in (0.0, -4.0, 4.0)] + [(-4.0, 4.8, z) for z in (4.8, 1.6, -1.6, -4.8) if up]
        frames, views = [], []
        for i, (x, y, z, turn, tilt) in enumerate((*p, turn, tilt) for p in stands for turn in range(0, 360, 45) for tilt in (-12, 25)):
            np.save(at / f"v{i}.npy", shoot(x, y, z, turn, up=tilt, boxes=(GALLERY, SOLID))[1] * size)
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = axes(turn, tilt), np.array([x, y, z]) * size
            frames.append(dict(file_path=f"v{i}.png", depth_file_path=f"v{i}.npy", transform_matrix=M.tolist(), w=160, h=90, fl_x=80.0, fl_y=80.0, cx=80.0, cy=45.0))
            views.append(dict(file=f"v{i}.png", request=1, walk=x == 0))
        (at / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
        (at / "views.json").write_text(json.dumps(dict(frames=views)), encoding="utf-8")
        return at
    return build


def gate(scene, out, *more, size=1.0):
    """The exit code and the numbers of the gate."""
    code = even_cover.main([str(scene), "--out", str(out), "--eye", str(1.5 * size), "--within", str(5 * size), *more])
    return code, json.loads((out / "cover.json").read_text(encoding="utf-8"))


def test_a_gallery_without_pictures_is_not_ready(two_floors, tmp_path, capsys):
    scene = two_floors("hall", up=False)
    code, below = gate(scene, tmp_path / "a", "--gate")
    assert code == 0 and len(below["levels"]) == 1 and "\nREADY" in capsys.readouterr().out                 # the floor of the walk alone hides it
    code, res = gate(scene, tmp_path / "b", "--levels", "--requests", "1", "--gate", "0.7")
    line = capsys.readouterr().out.splitlines()[-1]
    low, high = res["levels"]
    assert res["rule"] == dict(times_as_far=1.5, cosine=0.8)
    assert code == 1 and low["height"] == 0 and 1.9 < high["height"] < 2.3
    assert low["shown"] > 0.8 * low["ceiling"] and high["shown"] < 0.5 * high["ceiling"]
    g = res["gate"]
    assert g["of_ceiling"] > 0.7 and not g["ready"] and g["worst_level"] == high["height"] and g["missing"]["count_on"]["requests"] >= 1
    assert line.startswith("NOT READY") and f"level {high['height']:+.1f}" in line and g["worst_height"] in line and "Missing: 1 request" in line
    x, y = np.array([v["pos"] for v in json.loads((tmp_path / "b" / "growth.json").read_text(encoding="utf-8"))["groups"][0]["views"]])[:, [0, 2]].T
    assert (y > 4).any() and (y < 2).any() and (x[y > 4] < -2).all()                                        # cameras on both floors, none over the aisle
    assert (tmp_path / "b" / f"map{high['height']:+.1f}.jpg").is_file()


def test_everything_is_shown_and_the_gate_opens(two_floors, tmp_path, capsys):
    code, res = gate(two_floors("hall", up=True), tmp_path / "out", "--levels", "--gate")
    assert code == 0 and res["gate"]["ready"] and capsys.readouterr().out.splitlines()[-1].startswith("READY")
    assert len(res["levels"]) == 2 and all(t["shown"] >= 0.8 * t["ceiling"] for t in res["levels"]) and res["gate"]["missing"]["views"] == 0


def test_the_gate_says_the_same_in_a_hall_25_times_larger(two_floors, tmp_path):
    (a, small), (b, large) = (gate(two_floors(f"h{n}", False, n), tmp_path / f"o{n}", "--levels", "--gate", size=n) for n in (1.0, 25.0))
    assert a == b == 1 and small["gate"]["worst_height"] == large["gate"]["worst_height"]
    for s, t in zip([small["all"], *small["levels"]], [large["all"], *large["levels"]], strict=True):
        assert s.get("places") == t.get("places") and abs(s.get("height", 0) - t.get("height", 0)) < 0.05
        assert abs(s["ceiling"] - t["ceiling"]) < 0.03 and all(abs(s["shown_by"][k] - t["shown_by"][k]) < 0.03 for k in s["shown_by"])


def test_how_many_pictures_show_a_spot():
    """Four spots on a wall, the walker 4 away and square to it. Worked out by hand: the first is in no picture, the others in one, two and three."""
    X, look_, far = np.array([[-5.0, 0, 0], [-1.5, 0, 0], [-0.2, 0, 0], [2.0, 0, 0]]), np.array([[0, 0, 1.0]] * 4), np.full(4, 4.0)
    #      x, distance, what the depth says: the fourth is too far away, before the fifth stands a thing
    shots = [(0, 4, 4), (3, 4, 4), (3, 5, 5), (3, 8, 8), (2, 4, 1)]
    turned, D = [], []
    for x, d, z in shots:
        M = np.eye(4)
        M[:3, 3] = x, 0, d
        turned.append((M, [80.0, 80.0, 80.0, 45.0])), D.append(np.full((90, 160), z, np.float32))
    B = even_cover.blocks(X, far)
    n = np.zeros(4, int)
    n[B["order"]] = even_cover.how_many(turned, D, B, look_, far, even_cover.RULE)
    assert n.tolist() == [0, 1, 2, 3]
    n[B["order"]] = even_cover.how_many(turned, D, B, look_, far, even_cover.OLD_RULE)
    assert n.tolist() == [0, 1, 3, 3]                                               # 60 degrees let in one more
    t = even_cover.table(np.array([0, 1, 2, 3, 7, 0, 0, 0]), np.array([1, 1, 1, 1, 1, 1, 0, 0], bool), np.ones(8, bool))
    assert list(t["shown_by"].values()) == [0.5, 0.125, 0.125, 0.25] and t["shown"] == 0.5 and t["ceiling"] == 0.75


def test_a_wall_and_a_tree_are_no_floor():
    rng = np.random.default_rng(0)
    floor = np.c_[rng.uniform(-0.5, 0.5, (400, 2)), rng.normal(3, 0.02, 400)]
    wall = np.c_[np.full(400, 0.3), rng.uniform(-0.5, 0.5, 400), rng.uniform(3, 7, 400)]
    tree = np.c_[rng.uniform(-0.5, 0.5, (2000, 2)), rng.uniform(3, 7, 2000)]
    over = lambda X: even_cover.floors_over(X, np.zeros(2), 0.5, 1.5)                # noqa: E731
    assert np.allclose(over(np.concatenate([floor, wall])), 3, atol=0.1) and over(wall) == [] and over(wall[wall[:, 2] < 3.6]) == [] and over(tree) == []


def test_the_floor_of_the_walk_has_no_minus():
    assert [even_cover.signed(h) for h in (-0.04, 0.0, -1.26)] == ["+0.0", "+0.0", "-1.3"]


def test_the_bill_goes_by_the_rate_card():
    b = even_cover.bill(33)
    assert (b["requests"], b["credits"]) == (2, 2 * 50 + 31 * 10) and b["count_on"]["views"] == 50


def test_a_camera_that_knows_too_little_waits_for_its_neighbour():
    """Eleven spots in a row, every camera sees four or five of them. Only the first two are known: the camera at the far end shows most that is new, and it is a jump."""
    gives = [np.array([0, 1, 2, 3]), np.array([2, 3, 4, 5]), np.array([6, 7, 8, 9, 10])]
    own = np.array([0, 0, 0, 0, 1, 1, 2, 2, 2, 2, 2])
    known = np.zeros(11, bool)
    known[:2] = True
    assert [i for i, _ in even_cover.choose(gives, ~known)][0] == 2
    assert [(i, x.tolist()) for i, x in even_cover.grow(gives, known, own, 3)] == [(0, [2, 3])]                # the second one found only spots 4 and 5: nothing of them is known
    own[2:4] = 1                                                                                               # now it found 2, 3, 4 and 5, and the first camera shows half of that
    assert [i for i, _ in even_cover.grow(gives, known, own, 3)] == [0, 1]


@pytest.mark.parametrize("seen, taken", [(3, [0]), (4, [])])
def test_a_third_known_is_enough_and_a_quarter_is_not(seen, taken):
    known = np.zeros(seen, bool)
    known[0] = True
    assert [i for i, _ in even_cover.grow([np.arange(seen)], known, np.zeros(seen, int), 1)] == taken


def test_the_forecast_counts_only_the_views_that_came_home(tmp_path):
    say = lambda *ok: (tmp_path / "votes.json").write_text(json.dumps(dict(views=[dict(trusted=x) for x in ok] + [dict(trusted=True, walk=True)] * 50)), encoding="utf-8")      # noqa: E731
    assert even_cover.kept(tmp_path) == even_cover.KEPT
    say(*[True] * 20 + [False] * 20)
    assert even_cover.kept(tmp_path) == 0.5
    say(*[True] * 40)
    assert even_cover.kept(tmp_path) == even_cover.KEPT                                                        # never more than two thirds
    say(True, False, False)
    assert even_cover.kept(tmp_path) == even_cover.KEPT                                                        # three views say nothing
    assert even_cover.bill(32, 0.5)["count_on"]["views"] == 64
