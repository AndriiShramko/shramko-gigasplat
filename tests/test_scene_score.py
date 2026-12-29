"""scripts/scene/score.py on a made-up room of small coloured splats, drawn by the processor: the same scene is SAME, every spoiled copy is WORSE for its own reason,
a blurred scene never wins, unfair pictures stay out, and the history keeps one line for a comparison."""
import json

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")

import scene_worlds as sw  # noqa: E402
from gigasplat.geometry.ply import write_ply  # noqa: E402
from gigasplat.geometry.splats import Splats  # noqa: E402

tool = sw.tool("score")
FRONT = [(x, 1.7, 1.5 - 0.3 * i, t, 0.0, 70.0) for i, x in enumerate((-2.0, 0.0, 2.0)) for t in (-10, 10)]       # they look at the wall z = -6
BACK = [(x, y, -z, 180 + t, u, f) for x, y, z, t, u, f in FRONT]                                                       # and these at the wall z = 6
KEPT = [(x + 0.35, 1.9, z, t + 6, 0.0, 70.0) for x, _, z, t, _, _ in FRONT[::2] + BACK[::2]]
SILENT = dict(say=lambda *x: None)


def room(size=1.0, noise=0.0, seed=3):
    """(centres, half axes, colours) of flat splats on the six sides, every splat with a colour of its own: a fine drawing."""
    rng, X, S = np.random.default_rng(seed), [], []
    for side in range(6):
        axis, gap = side % 3, 0.2
        i, j = [k for k in range(3) if k != axis]
        a, b = np.meshgrid(np.arange(sw.LO[i], sw.HI[i] + gap, gap), np.arange(sw.LO[j], sw.HI[j] + gap, gap))
        x, s = np.empty((a.size, 3)), np.full((a.size, 3), 0.16 * size)
        x[:, i], x[:, j], x[:, axis], s[:, axis] = a.ravel(), b.ravel(), (sw.LO if side < 3 else sw.HI)[axis], 0.004
        X.append(x)
        S.append(s)
    X, S = np.concatenate(X), np.concatenate(S)
    C = sw.colour(X) / 255 + rng.uniform(-0.25, 0.25, (len(X), 1))
    return X, S, np.clip(C + np.random.default_rng(9).normal(0, 1, C.shape) * noise, 0, 1)


def put(path, X, S, C, solid=0.97):
    write_ply(path, Splats.from_linear(X, S, np.tile((1.0, 0, 0, 0), (len(X), 1)), solid, C))
    return path


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """scene/ whose pictures are drawn from the true splats, true.ply, and good.ply: the same with a little noise and a little blur, as a training leaves it."""
    d = tmp_path_factory.mktemp("score")
    put(d / "true.ply", *room())
    put(d / "good.ply", *room(1.12, 0.03))
    true, scene = tool.Scene(d / "true.ply", "cpu"), d / "scene"
    F = sw.posed_scene(scene, [(at, ()) for at in FRONT + BACK + KEPT])
    for f, at in zip(F, FRONT + BACK + KEPT):
        z = sw.shoot(*at, boxes=())[1]
        P = dict(M=np.array(f["transform_matrix"]), k=[f[a] for a in ("fl_x", "fl_y", "cx", "cy")], w=f["w"], h=f["h"], near=0.05)
        rgb = tool.by_processor(true, P, P["M"], torch.zeros(len(true.x), 1))[0]
        Image.fromarray((rgb.clamp(0, 1) * 255).round().byte().numpy()).save(scene / f["file_path"])
        assert z.shape == (f["h"], f["w"])
        f["place"] = "front wall" if at[2] > 0 else "back wall"
    n = len(FRONT + BACK)
    (scene / "transforms.json").write_text(json.dumps({"frames": F[:n]}), encoding="utf-8")
    (scene / "transforms_kept_out.json").write_text(json.dumps({"frames": F[n:]}), encoding="utf-8")
    return d


def run(world, new, was, out, *more):
    code = tool.main([str(new), "--was", str(was), "--scene", str(world / "scene"), "--out", str(out), "--processor", "--width", "120", *map(str, more)])
    p = out / "history.jsonl"
    return code, json.loads(p.read_text(encoding="utf-8").splitlines()[-1])


def test_the_same_scene_is_the_same(world, tmp_path):
    code, h = run(world, world / "good.ply", world / "good.ply", tmp_path)
    assert (code, h["word"], h["worse"], h["better"]) == (0, "SAME", [], [])
    assert h["whole"]["db"]["d"] == 0 and h["pictures"] == 18 and set(h["kinds"]) == {"front wall", "back wall"}


def test_sharper_is_better_and_blurred_is_worse_in_sharpness(world, tmp_path, capsys):
    code, h = run(world, world / "true.ply", world / "good.ply", tmp_path)
    assert (code, h["word"]) == (0, "BETTER") and ["whole scene", "sharpness"] in h["better"]
    put(tmp_path / "blurred.ply", *room(1.6, 0.03))
    code, h = run(world, tmp_path / "blurred.ply", world / "good.ply", tmp_path)
    assert (code, h["word"]) == (1, "WORSE") and ["whole scene", "sharpness"] in h["worse"] and h["whole"]["lines"]["d"] < -0.1 and h["whole"]["flicker"]["d"] < 0
    assert Image.open(tmp_path / "blurred_vs_good.jpg").width == 1920
    assert "lost most: " in (tmp_path / "blurred_vs_good.txt").read_text(encoding="utf-8")


def test_a_gain_that_was_paid_for_is_mixed(world, tmp_path):
    X, S, C = room()
    rng = np.random.default_rng(1)
    hung = rng.uniform((-5, 0.8, -4.5), (5, 3.0, -3.5), (500, 3))                      # scraps before the front wall only
    put(tmp_path / "hung.ply", np.concatenate([X, hung]), np.concatenate([S, np.full((500, 3), 0.05)]), np.concatenate([C, np.full((500, 3), 0.5)]), solid=0.5)
    put(tmp_path / "blurred.ply", *room(1.6))
    code, h = run(world, tmp_path / "hung.ply", tmp_path / "blurred.ply", tmp_path)
    assert (code, h["word"]) == (1, "MIXED")
    assert ["front wall", "haze"] in h["worse"] and ["back wall", "haze"] not in h["worse"] and ["back wall", "sharpness"] in h["better"]


def test_every_spoiled_copy_is_seen_for_its_reason(world):
    frames = tool.choose(world / "scene", 60, 60, None)
    G = tool.Gauge(world / "scene", frames, 120, processor=True, **SILENT)
    places, s = {f["name"]: f["place"] for f in frames}, tool.Scene(world / "good.ply", "cpu")
    real = G.one(s)[0]
    front = [tool.read(f, world / "scene", G.step, 120) for f in frames if f["place"] == "front wall"]
    for how, (want, _) in tool.SPOILED.items():
        R = tool.compare(G.one(tool.spoil(s, how, front))[0], real, places, tool.MARGIN)
        assert (R["word"] == "SAME") if want is None else any(g == want for _, g in R["worse"]), (how, R["worse"])
        if how == "hole":
            assert ("front wall", "holes") in R["worse"] and R["kinds"]["back wall"]["word"] == "SAME"
            assert R["first"][0]["kind"] == "front wall"
        if how == "tint":
            assert {g for _, g in R["worse"]} == {"likeness"}


def test_a_picture_only_one_scene_was_trained_on_stays_out(world, tmp_path, capsys):
    other = tmp_path / "before"
    other.mkdir()
    F = json.loads((world / "scene" / "transforms.json").read_text(encoding="utf-8"))["frames"]
    K = json.loads((world / "scene" / "transforms_kept_out.json").read_text(encoding="utf-8"))["frames"]
    for f in F[4:] + K[:2]:                                    # the old scene did not know 4 pictures, and was trained on two test pictures; its files have other names
        f["file_path"] = f["file_path"].replace("images/", "old/")
    (other / "transforms.json").write_text(json.dumps({"frames": F[4:] + K[:2]}), encoding="utf-8")
    code, h = run(world, world / "good.ply", world / "true.ply", tmp_path, "--was-scene", other)
    said = capsys.readouterr().out
    assert code == 1 and h["pictures"] == 18 - 6
    assert "left out, 4: only the new scene was trained on them" in said and "left out, 2: only the old scene was trained on them" in said
    assert "WARNING: 2 TEST pictures were trained on" in said


def test_the_history_keeps_one_line_for_a_comparison(world, tmp_path, capsys):
    for note in ("first try", "said better"):
        run(world, world / "true.ply", world / "good.ply", tmp_path, "--older", "4", "--tests", "4", "--note", note)
    run(world, world / "good.ply", world / "true.ply", tmp_path, "--older", "4", "--tests", "4", "--note", "back again")
    assert len((tmp_path / "history.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    capsys.readouterr()
    assert tool.main(["--table", "--out", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "said better" in said and "first try" not in said and "| good | true | back again | **WORSE** |" in said


def test_one_broken_place_does_not_drown_in_the_mean():
    """40 pictures, in 5 of them one piece breaks: the mean says nothing, the places do. Two trainings that differ by as much make it no news; what heals weighs against it."""
    calm = lambda: dict(holes=0.02, db=25.0, pieces=[[0.02] * 144, [0.03] * 144])  # noqa: E731
    was = {str(i): calm() for i in range(40)}
    new = {n: calm() for n in was}
    for i in range(5):
        new[str(i)]["pieces"][0][17] = 0.6
        new[str(i)]["holes"] = 0.0204
    places = dict.fromkeys(was, "hall")
    R = tool.compare(new, was, places, tool.MARGIN)
    assert R["word"] == "WORSE" and R["worse"] == [("hall", "places"), ("whole scene", "places")] and R["kinds"]["hall"]["broke"] == list("01234")
    assert tool.pieces(new["0"], was["0"]) == ([17], []) and tool.pieces(was["0"], new["0"]) == ([], [17])
    assert tool.compare(new, was, places, {**tool.MARGIN, "places": 5})["word"] == "SAME"
    for i in range(20, 23):
        new[str(i)]["pieces"][1][3], was[str(i)]["pieces"][1][3] = 0.03, 0.2
    assert tool.compare(new, was, places, tool.MARGIN)["word"] == "SAME"
    new["0"]["pieces"][0][17] = was["0"]["pieces"][0][17] = -1                         # no depth there: no word
    assert tool.pieces(new["0"], was["0"]) == ([], [])


def test_margins_come_from_two_runs_and_hold(world, tmp_path):
    put(tmp_path / "run2.ply", *room(1.4, 0.03))
    assert tool.main(["--margin-from", str(world / "good.ply"), str(tmp_path / "run2.ply"), "--scene", str(world / "scene"), "--out", str(tmp_path), "--processor", "--width", "120"]) == 0
    m = json.loads((tmp_path / "margins.json").read_text(encoding="utf-8"))["margin"]
    assert m["lines"] > 0.05 and m["places"] >= 1
    assert run(world, tmp_path / "run2.ply", world / "good.ply", tmp_path)[1]["word"] == "SAME"      # what two such runs differ by is no news any more


def test_the_processor_lays_splats_over_each_other(tmp_path):
    """Three splats on one line of sight, given in the wrong order: red before green before blue."""
    X = np.array([[0, 0, -3.0], [0, 0, -1.0], [0, 0, -2.0]])
    put(tmp_path / "three.ply", X, np.array([[3.0] * 3, [1.0] * 3, [2.0] * 3]) * 0.3, np.array([[0, 0, 1.0], [1.0, 0, 0], [0, 1.0, 0]]), solid=0.6)
    s = tool.Scene(tmp_path / "three.ply", "cpu")
    P = dict(M=np.eye(4), k=[60.0, 60.0, 32.5, 24.5], w=65, h=49, near=0.01)
    rgb, light, cover = tool.by_processor(s, P, P["M"], torch.eye(3))
    assert rgb[24, 32].numpy() == pytest.approx([0.6, 0.24, 0.096], abs=0.003)       # .6, .6 of what is left, .6 of what is left then
    assert light[24, 32].numpy() == pytest.approx([0.096, 0.6, 0.24], abs=0.003) and float(cover[24, 32]) == pytest.approx(0.936, abs=0.003)
    assert float(cover[24, 32 + 18]) == pytest.approx(1 - (1 - 0.6 * np.exp(-0.5 * 18 ** 2 / (18 ** 2 + 0.3))) ** 3, abs=0.02)      # one half axis (18 pixels) to the side


@pytest.mark.skipif(bool(tool.no_card()), reason="needs an NVIDIA card and gsplat")
def test_card_and_processor_draw_the_same(world):
    f = tool.choose(world / "scene", 1, 1, None)[0]
    P = tool.read(f, world / "scene", 0.0025, 120)
    a, b = (draw(tool.Scene(world / "good.ply", dev), P, P["M"], torch.ones(len(room()[0]), 1, device=dev)) for draw, dev in ((tool.by_card, "cuda"), (tool.by_processor, "cpu")))
    assert float((a[0].cpu() - b[0]).abs().mean()) < 0.01 and float((a[2].cpu() - b[2]).abs().mean()) < 0.01


def test_a_small_card_draws_both_scenes_smaller(world):
    """The card holds the first scene at the full width and not the second one: then both are measured anew at half of it."""
    said, asked = [], []
    G = tool.Gauge(world / "scene", tool.choose(world / "scene", 2, 1, None), 600, processor=True, say=said.append)

    def draw(s, P, M, extra):
        asked.append(G.width)
        if len(asked) > 7 and G.width > 300:
            raise torch.cuda.OutOfMemoryError("full")
        return torch.zeros(P["h"], P["w"], 3), torch.zeros(P["h"], P["w"], extra.shape[1]), torch.zeros(P["h"], P["w"])
    G.draw = draw
    (a, _, n), (b, _, _) = G.scenes(world / "good.ply", world / "true.ply")
    assert G.width == 300 and any("300 wide" in t for t in said) and a == b and len(a) == 3 and n > 1000
    assert asked == [600] * 8 + [300] * 12


def test_few_pictures_give_no_word_and_a_wide_interval():
    c, lo, hi = tool.interval([0.1, 0.2, 0.3, 0.4])
    c2, lo2, hi2 = tool.interval([0.1, 0.2, 0.3, 0.4] * 10)
    assert c == pytest.approx(0.25) and hi - lo > 4 * (hi2 - lo2) and lo < 0
    n = {str(i): dict(db=20.0 + i) for i in range(3)}
    assert tool.compare(n, n, dict.fromkeys(n, "hall"), tool.MARGIN)["word"] == "TOO FEW"


def test_places_come_from_a_file_or_from_the_cameras(world, tmp_path):
    p = tmp_path / "places.json"
    p.write_text(json.dumps({"images/000.png": "hall", "images/001": "yard"}), encoding="utf-8")
    got = {f["name"]: f["place"] for f in tool.choose(world / "scene", 60, 60, p)}
    assert got["images/000"] == "hall" and got["images/001"] == "yard" and got["images/002"] == "front wall"
    frames = [dict(name=str(i), M=np.array([[1, 0, 0, i], [0, 1, 0, 0], [0, 0, 1, i % 3], [0, 0, 0, 1.0]])) for i in range(45)]
    kinds = tool.areas(frames, least=10)
    count = [list(kinds.values()).count(k) for k in set(kinds.values())]
    assert len(kinds) == 45 and len(count) == 4 and min(count) >= 10
    assert kinds["0"] == kinds["9"] != kinds["44"]
