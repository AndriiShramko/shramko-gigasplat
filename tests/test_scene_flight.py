"""scripts/scene/flight/fly.py: the smooth way, the air round it, the settings file and the pipe of the film. No graphics card, no torch, no ffmpeg."""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from gigasplat.geometry.ply import write_ply
from gigasplat.geometry.splats import Splats

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scene" / "flight" / "fly.py"
sys.path.insert(0, str(SCRIPT.parent))
import fly  # noqa: E402

GOOD = {"seconds": 12, "soft": 1.0, "knots": [[0, [0, 2, 10], [0, 2, 0], 50], [4, [0, 2, 6], [1, 2, -10], 60], [8, [0, 2, 2], [-1, 2, -10], 60], [12, [0, 2, -2], [0, 2, -20], 55]]}
TURN = np.array([-1.0, -1.0, 1.0])


def write(path, X, solidity=0.9):
    """A scene of small round splats at ``X``."""
    n = len(X)
    logit = np.broadcast_to(np.log(np.asarray(solidity) / (1 - np.asarray(solidity))), n)
    write_ply(path, Splats(np.asarray(X, np.float32), np.full((n, 3), -4.0), np.tile([1.0, 0, 0, 0], (n, 1)), logit, np.zeros((n, 3)), np.zeros((n, 0))))
    return path


def ground():
    """A floor two units under the camera and a wall behind the end of the way: the scene without anything in the way."""
    x, z = np.meshgrid(np.arange(-15, 15.01, 0.25), np.arange(-25, 15.01, 0.25))
    a, b = np.meshgrid(np.arange(-15, 15.01, 0.25), np.arange(0, 8, 0.25))
    return np.concatenate([np.stack([x, 0 * x, z], -1).reshape(-1, 3), np.stack([a, b, 0 * a - 20], -1).reshape(-1, 3)])


def ball(centre, r=0.3, n=400):
    v = np.random.default_rng(1).normal(size=(n, 3))
    return np.asarray(centre) + r * v / np.linalg.norm(v, axis=1, keepdims=True)


def route(tmp_path, **more):
    (tmp_path / "route.json").write_text(json.dumps({**GOOD, **more}), encoding="utf-8")
    return tmp_path / "route.json"


def run(*args):
    """The program's exit code."""
    try:
        return fly.main([str(a) for a in args])
    except SystemExit as e:
        return e.code


# --- the way -------------------------------------------------------------------------------------------------------
def test_the_way_is_the_knots_seen_through_a_soft_window(tmp_path):
    r = fly.Route(route(tmp_path))
    t = np.array([0.0, 0.7, 3.9, 6.0, 11.2, 12.0])
    s = np.linspace(-8, 8, 160_001)                            # the same window, by plain summing
    w = np.exp(-s * s / 2)
    by_hand = np.stack([[(w * np.interp(x + s, r.when, r.what[:, i])).sum() / w.sum() for i in range(7)] for x in t])
    assert np.allclose(np.concatenate([*(v for v in r.at(t)[:2]), r.at(t)[2][:, None]], 1), by_hand, atol=1e-6)


def test_the_way_begins_and_ends_at_its_knots_and_never_swings_beyond_them(tmp_path):
    zigzag = [[0, [0, 0, 0], [9, 0, 1], 40], [2, [5, 0, 0], [9, 0, 1], 70], [3, [5, 3, 0], [9, 0, 1], 70], [4, [0, 3, 0], [9, 0, 1], 40], [9, [0, 3, 0], [9, 0, 1], 40]]
    r = fly.Route(route(tmp_path, seconds=9, soft=0.8, knots=zigzag))
    t = r.moments(100)
    eye, _, angle = r.at(t)
    assert (eye >= -1e-9).all() and (eye <= [5 + 1e-9, 3 + 1e-9, 1e-9]).all() and angle.min() >= 40 - 1e-9 and angle.max() <= 70 + 1e-9
    assert np.linalg.norm(eye[0] - [0, 0, 0]) <= 0.4 * 0.8 * 2.5 and np.linalg.norm(eye[-1] - [0, 3, 0]) < 1e-6      # a flying start is 0.4 x soft x speed inside
    jump = np.linalg.norm(np.diff(eye, 2, axis=0), axis=1).max() / 0.01 ** 2
    assert jump < 1.2 * math.hypot(5, 5) / (0.8 * math.sqrt(2 * math.pi))   # the speed changes no faster than the window allows


def test_soft_comes_from_the_knots_when_nobody_says_it(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({k: v for k, v in GOOD.items() if k != "soft"}))
    assert fly.Route(p).soft == pytest.approx(1.6)


@pytest.mark.parametrize("more, says", [
    ({"seconds": 0}, "seconds"), ({"seconds": 601}, "seconds"), ({"seconds": True}, "seconds"), ({"soft": 0}, "soft"), ({"softness": 1}, "no other word"),
    ({"knots": GOOD["knots"][:1]}, "two knots"),
    ({"knots": [GOOD["knots"][1], GOOD["knots"][0]]}, "must grow"),
    ({"seconds": 11}, "must grow"),
    ({"knots": [[0, [0, 0], [0, 0, 1], 50], GOOD["knots"][1]]}, "knot 1"),
    ({"knots": [[0, [0, 0, float("nan")], [0, 0, 1], 50], GOOD["knots"][1]]}, "knot 1"),
    ({"knots": [[0, [0, 0, 0], [0, 0, 1], 500], GOOD["knots"][1]]}, "angle"),
    ({"knots": [[0, [0, 0, 0], [0, 0, 0], 50], [12, [0, 0, 0], [0, 0, 0], 50]]}, "stands in the point"),
    ({"knots": [[0, [0, 0, 0], [0, 9, 0], 50], [12, [1, 0, 0], [1, 9, 0], 50]]}, "straight up or down"),
])
def test_a_bad_route_is_refused(tmp_path, capsys, more, says):
    assert run("settings", route(tmp_path, **more), "--out", tmp_path / "s.json") == 2
    assert says in capsys.readouterr().err and not (tmp_path / "s.json").exists()


def test_the_route_in_the_readme_is_a_good_one(tmp_path):
    text = (SCRIPT.parent / "README.md").read_text(encoding="utf-8")
    (tmp_path / "r.json").write_text(re.search(r"```json\n(.*?)```", text, re.S)[1], encoding="utf-8")
    assert run("settings", tmp_path / "r.json", "--out", tmp_path / "s.json") == 0


# --- the air -------------------------------------------------------------------------------------------------------
def test_nearest_is_exact():
    g = np.random.default_rng(0)
    X = np.concatenate([g.normal(size=(60_000, 3)) * [8, 2, 8], g.normal(size=(500, 3)) * 5000]).astype(np.float32)
    P = np.cumsum(g.normal(size=(50, 3)) * 0.4, 0)
    far, who = fly.nearest(X, P)
    all_of_them = np.linalg.norm(X[None] - P.astype(np.float32)[:, None], axis=2)
    assert np.allclose(far, all_of_them.min(1)) and np.allclose(all_of_them[np.arange(50), who], far)


def test_a_clear_way_is_clear(tmp_path, capsys):
    scene = write(tmp_path / "a.ply", np.concatenate([ground(), [[0, 2, 4]]]), np.append(np.full(len(ground()), 0.9), 0.1))      # and a veil on the way is no thing
    assert run("check", scene, route(tmp_path), "--as-is", "--clear", "1") == 0
    out = capsys.readouterr().out
    assert out.rstrip().endswith("CLEAR") and "NOT" not in out and "warning" not in out


def test_the_planted_thing_is_found_and_the_free_side_is_named(tmp_path, capsys):
    """A tall thing stands right of the way and catches the eye; what is really near is a small one on the left."""
    pole = np.concatenate([ball((1.7, y, 4), 0.2) for y in np.arange(0, 8, 0.3)])
    scene = write(tmp_path / "a.ply", np.concatenate([ground(), pole, ball((-0.7, 2, 4))]))
    knots = [[0, [0, 2, 10], [0, 2, -20], 50], [12, [0, 2, -2], [0, 2, -20], 50]]
    assert run("check", scene, route(tmp_path, knots=knots), "--as-is", "--clear", "0.8") == 1
    out = capsys.readouterr().out
    near, second = (float(x) for x in re.search(r"nearest to anything: ([\d.]+) at second ([\d.]+)", out).groups())
    assert near == pytest.approx(0.4, abs=0.02) and second == pytest.approx(6, abs=0.3) and "NOT CLEAR" in out
    assert re.search(r"The thing is 0\.\d+ to the left", out)
    free = re.search(r"free air for the whole stretch: (.*)", out)[1]
    ways = {side: float(x) for x, side in re.findall(r"([\d.]+) ([a-z ]+)", free)}
    assert ways["right"] == pytest.approx(0.4, abs=0.03) and "left" not in ways             # to the left it would go through the thing

    def moved(by):
        k = [[s, (np.array(e) + by).tolist(), q, f] for s, e, q, f in knots]
        code = run("check", scene, route(tmp_path, knots=k), "--as-is", "--clear", "0.8")
        return code, float(re.search(r"nearest to anything: ([\d.]+)", capsys.readouterr().out)[1])
    step = json.loads(re.search(r"add at least (\[.*?\])", out)[1])
    assert moved(step)[0] == 0                                 # as the program says it is clear
    assert moved([-0.4, 0, 0])[1] < near                       # away from what catches the eye it is worse


def test_nobody_is_sent_through_the_floor():
    p, down, up = np.array([[0.0, 0.5, 0.0]]), np.array([[0.0, -1.0, 0.0]]), np.array([[0.0, 1.0, 0.0]])
    x, z = np.meshgrid(np.arange(-8, 8, 0.1), np.arange(-8, 8, 0.1))
    floor = np.stack([x, 0 * x, z], -1).reshape(-1, 3)
    assert fly.way_out(floor, p, down, 1.0) is None
    assert fly.way_out(floor, p, up, 1.0) == pytest.approx(0.5, abs=0.01)
    assert fly.way_out(floor + [0, -9, 0], p, up, 1.0) == 0.0


def test_a_pole_between_two_quarter_seconds_is_found(tmp_path, capsys):
    pole = np.stack([np.zeros(80), np.arange(80) / 10, np.full(80, 0.0)], 1) + [0, 0, 2.5]
    knots = [[0, [0, 2, 10], [0, 2, -60], 50], [1, [0, 2, -10], [0, 2, -60], 50]]
    scene = write(tmp_path / "a.ply", np.concatenate([ground() * [1, 1, 1], pole]))
    assert run("check", scene, route(tmp_path, seconds=1, soft=0.05, knots=knots), "--as-is", "--clear", "0.5") == 1
    near = float(re.search(r"nearest to anything: ([\d.]+)", capsys.readouterr().out)[1])
    assert near <= 0.125                                       # 20 units a second: a quarter second is 5 units, and the pole stands 2.5 from such a moment


def test_the_file_that_is_handed_over_is_turned_and_the_wrong_kind_is_told(tmp_path, capsys):
    X = np.concatenate([ground(), ball((-0.7, 2, 4))])
    here, turned, r = write(tmp_path / "scene.ply", X), write(tmp_path / "NAME.ply", X * TURN), route(tmp_path, knots=[[0, [0, 2, 10], [3, 1, -20], 50], [12, [0, 2, -2], [3, 6, -20], 50]])
    said = []
    for args in ((here, r, "--as-is"), (turned, r)):
        assert run("check", *args) == 1
        said.append(capsys.readouterr().out)
    assert said[0] == said[1] and "warning" not in said[0] and "a twentieth of" in said[0]
    for args, says in (((here, r), "Try with --as-is"), ((turned, r, "--as-is"), "Try without --as-is")):
        assert run("check", *args, "--clear", "0.01") == 1     # nothing is near in the wrong world, and still it is no pass
        out = capsys.readouterr().out
        assert says in out and "NOT SURE" in out.splitlines()[-1]


def test_the_air_wanted_grows_with_the_scene():
    X = ground()
    assert fly.wanted_air(X * 7, None)[0] == pytest.approx(7 * fly.wanted_air(X, None)[0]) and fly.wanted_air(X, 3.0)[0] == 3.0


def test_files_that_are_no_scene_are_refused(tmp_path, capsys):
    (tmp_path / "x.ply").write_text("ply\nformat ascii 1.0\nend_header\n")
    assert run("check", tmp_path / "x.ply", route(tmp_path)) == 2 and run("check", tmp_path / "none.ply", route(tmp_path)) == 2
    assert run("check", write(tmp_path / "veil.ply", ground(), 0.1), route(tmp_path)) == 2
    assert "no splat more solid" in capsys.readouterr().err


# --- the settings file ---------------------------------------------------------------------------------------------
def test_the_settings_are_what_the_viewer_reads(tmp_path):
    assert run("settings", route(tmp_path, seconds=12.5), "--out", tmp_path / "s.json", "--name", "Round the cup", "--loop", "pingpong", "--background", "0,0.5,1") == 0
    s, r = json.loads((tmp_path / "s.json").read_text(encoding="utf-8")), fly.Route(tmp_path / "route.json")
    assert set(s) == {"version", "tonemapping", "highPrecisionRendering", "background", "postEffectSettings", "animTracks", "cameras", "annotations", "startMode"}
    assert s["version"] == 2 and s["startMode"] == "animTrack" and s["background"] == {"color": [0, 0.5, 1]} and s["annotations"] == []
    assert {k: set(v) for k, v in s["postEffectSettings"].items()} == {
        "sharpness": {"enabled", "amount"}, "bloom": {"enabled", "intensity", "blurLevel"}, "grading": {"enabled", "brightness", "contrast", "saturation", "tint"},
        "vignette": {"enabled", "intensity", "inner", "outer", "curvature"}, "fringing": {"enabled", "intensity"}}
    assert s["postEffectSettings"]["bloom"]["intensity"] <= 0.1 and not any(v["enabled"] for v in s["postEffectSettings"].values())     # more is refused, even switched off
    assert run("settings", tmp_path / "route.json", "--out", tmp_path / "long.json", "--name", "x" * 121) == 2
    [track], [camera] = s["animTracks"], s["cameras"]
    assert (track["name"], track["duration"], track["frameRate"], track["loopMode"], track["interpolation"], track["smoothness"]) == ("Round the cup", 12.5, 30, "pingpong", "spline", 1)
    times, v = track["keyframes"]["times"], track["keyframes"]["values"]
    assert times == [*range(0, 361, 30), 375] and all(type(t) is int for t in times)        # frames, not seconds
    assert len(v["position"]) == len(v["target"]) == 3 * len(times) and len(v["fov"]) == len(times)
    eye, look, angle = r.at(5.0)
    assert np.allclose(v["position"][15:18], eye[0], atol=1e-5) and np.allclose(v["target"][15:18], look[0], atol=1e-5)
    assert camera == {"initial": {"position": v["position"][-3:], "target": v["target"][-3:], "fov": v["fov"][-1]}}
    wide = 640 / 2 / math.tan(math.radians(v["fov"][5]) / 2)   # the lens of a 640 x 360 picture, from either angle
    assert wide == pytest.approx(360 / 2 / math.tan(math.radians(angle[0]) / 2), rel=1e-5) and v["fov"][5] > angle[0] + 20


@pytest.mark.parametrize("angle, code", [(5, 2), (6, 0), (88, 0), (89, 2)])
def test_angles_the_viewer_does_not_take_are_refused(tmp_path, angle, code):
    assert run("settings", route(tmp_path, knots=[[k[0], k[1], k[2], angle] for k in GOOD["knots"]]), "--out", tmp_path / "s.json") == code


@pytest.mark.parametrize("seconds", [0.1, 0.5, 1, 600])
def test_short_and_long_flights_keep_the_limits(tmp_path, seconds):
    r = fly.Route(route(tmp_path, seconds=seconds, knots=[[0, *GOOD["knots"][0][1:]], [seconds, *GOOD["knots"][1][1:]]]))
    track = fly.settings_of(r, "x", "none", [0, 0, 0])["animTracks"][0]
    times = track["keyframes"]["times"]
    assert 2 <= len(times) <= 1000 and times == sorted(set(times)) and times[-1] / 30 == track["duration"] == pytest.approx(seconds)


def test_between_the_keys_the_viewer_keeps_to_the_way(tmp_path, capsys):
    T = np.array([0, 1, 2, 3, 3.5])
    line = np.stack([T, 2 * T, -T], 1)
    assert np.allclose(fly.halfway(T, line), (line[1:] + line[:-1]) / 2)
    run("settings", route(tmp_path), "--out", tmp_path / "s.json")
    soft = float(re.search(r"at most ([\d.e-]+) units", capsys.readouterr().out)[1])
    run("settings", route(tmp_path, soft=0.05, knots=[[0, [0, 0, 0], [9, 0, 9], 50], [6.5, [5, 0, 0], [9, 0, 9], 50], [12, [0, 0, 0], [9, 0, 9], 50]]), "--out", tmp_path / "s.json")
    assert soft < 0.05 < 0.1 < float(re.search(r"at most ([\d.e-]+) units", capsys.readouterr().out)[1])


# --- the pictures: what can be proven without a card ---------------------------------------------------------------
def test_half_a_circle_turns_places_splats_and_colours_together():
    g = np.random.default_rng(3)
    names = ["x", "y", "z", "rot_0", "rot_1", "rot_2", "rot_3", "scale_0", "scale_1", "scale_2", "opacity", "f_dc_0", "f_dc_1", "f_dc_2", *(f"f_rest_{i}" for i in range(24))]
    r = np.zeros(5, [(k, "<f4") for k in names])
    for k in names:
        r[k] = g.normal(size=5)
    (x, q, s, o, c), (x2, q2, s2, o2, c2) = fly.splats_of(r, True, 24), fly.splats_of(r, False, 24)

    def matrix(q):
        w, a, b, c = q / np.linalg.norm(q)
        return np.array([[1 - 2 * (b * b + c * c), 2 * (a * b - w * c), 2 * (a * c + w * b)], [2 * (a * b + w * c), 1 - 2 * (a * a + c * c), 2 * (b * c - w * a)], [2 * (a * c - w * b), 2 * (b * c + w * a), 1 - 2 * (a * a + b * b)]])

    def seen(c, d):
        """The colour from a direction, orders 0 to 2 in the order of the PLY of 3DGS."""
        a, b, z = d
        return np.array([0.2820948, -0.4886025 * b, 0.4886025 * z, -0.4886025 * a, 1.0925484 * a * b, -1.0925484 * b * z, 0.3153916 * (3 * z * z - 1), -1.0925484 * a * z, 0.5462742 * (a * a - b * b)]) @ c
    d = np.array([0.36, 0.48, 0.8])
    for i in range(5):
        assert np.allclose(x2[i], x[i] * TURN) and np.allclose(matrix(q2[i]), np.diag(TURN) @ matrix(q[i]), atol=1e-5) and np.allclose(seen(c2[i], d * TURN), seen(c[i], d), atol=1e-5)
    assert np.allclose(s, s2) and np.allclose(o, o2) and fly.splats_of(r, False, 0)[4].shape == (5, 3)


def test_the_camera_looks_where_it_should_with_its_head_up():
    eye, look = np.array([3.0, 2.0, 1.0]), np.array([-4.0, 5.0, -9.0])
    V = fly.view_of(eye, look)
    see = lambda p: V[:3, :3] @ p + V[:3, 3]  # noqa: E731
    assert np.allclose(see(eye), 0) and np.allclose(see(look), [0, 0, np.linalg.norm(look - eye)]) and np.linalg.det(V[:3, :3]) == pytest.approx(1)
    assert see(look + [0, 1, 0])[1] < 0 and see(look + [0, 1, 0])[0] == pytest.approx(0)    # down is +y in a picture, and the horizon is level


TOY = """import pathlib, sys
if "lavfi" in sys.argv:
    sys.exit(1)
data = sys.stdin.buffer.read({most})
if {most} >= 0:
    sys.exit(3)
pathlib.Path(sys.argv[-1]).write_text(f"{{len(data)}} {{sys.argv[sys.argv.index('-s') + 1]}} {{sys.argv[sys.argv.index('-r') + 1]}} {{sys.argv[sys.argv.index('-c:v') + 1]}}")
"""


def test_the_colour_behind_shows_only_where_the_scene_is_not_solid():
    colour, part = np.array([[[0.5, 0.5, 0.5], [0.2, 0.1, 0.0], [0.0, 0.0, 0.0]]]), np.array([[[1.0], [0.5], [0.0]]])
    got = fly.behind(colour, part, np.array([0.0, 0.2, 0.4]))
    assert np.allclose(got, [[[0.5, 0.5, 0.5], [0.2, 0.2, 0.2], [0.0, 0.2, 0.4]]])


class ToyCard:
    asked = []

    def __init__(self, *a):
        self.asked.clear()

    def draw(self, eye, look, angle, w, h):
        self.asked.append((float(eye[2]), angle, w))
        return np.zeros((h, w, 3), np.uint8)


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A film without card and ffmpeg: a card that draws black, and a toy that counts the bytes it gets."""
    def with_toy(most=-1):
        (tmp_path / "toy.py").write_text(TOY.format(most=most))
        monkeypatch.setattr(fly, "find_ffmpeg", lambda name: [sys.executable, str(tmp_path / "toy.py")])
        monkeypatch.setattr(fly, "Card", ToyCard)
        return ["film", write(tmp_path / "a.ply", ground()), route(tmp_path), "--as-is", "--wide", tmp_path / "w.mp4", "--wide-size", "64x36", "--wide-rate", "10",
                "--upright", tmp_path / "u.mp4", "--upright-size", "36x64", "--upright-rate", "4"]
    return with_toy


def test_both_films_get_all_their_pictures_in_one_pass(studio, tmp_path):
    assert run(*studio()) == 0
    assert (tmp_path / "w.mp4").read_text() == f"{121 * 64 * 36 * 3} 64x36 10 libx264"      # no encoder on the card: libx264
    assert (tmp_path / "u.mp4").read_text() == f"{49 * 64 * 36 * 3} 36x64 4 libx264"
    way = [z for z, _, _ in ToyCard.asked]
    assert way == sorted(way, reverse=True)                    # once along the way, both films together
    wide, tall = (next(a for _, a, w in ToyCard.asked if w == n) for n in (64, 36))
    assert math.tan(math.radians(tall) / 2) == pytest.approx(1.25 * math.tan(math.radians(wide) / 2)) and not list(tmp_path.glob("*.part*"))


def test_a_film_that_broke_gets_no_name(studio, tmp_path, capsys):
    assert run(*studio(most=1000)) == 1
    assert not (tmp_path / "w.mp4").exists() and not list(tmp_path.glob("*.part*")) and "stopped" in capsys.readouterr().out


def test_check_and_settings_need_no_torch(tmp_path):
    scene, r = write(tmp_path / "a.ply", ground()), route(tmp_path)
    code = "import sys; sys.modules['torch'] = sys.modules['gsplat'] = None; sys.path.insert(0, sys.argv[1]); import fly; sys.exit(fly.main(sys.argv[2:]))"
    for args in (["check", scene, r, "--as-is", "--clear", "1"], ["settings", r, "--out", tmp_path / "s.json"]):
        assert subprocess.run([sys.executable, "-c", code, str(SCRIPT.parent), *map(str, args)]).returncode == 0
