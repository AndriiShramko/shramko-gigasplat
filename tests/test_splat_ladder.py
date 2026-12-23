"""The ladder that finds how many splats a scene needs (scripts/qa/splat_ladder.py), without a trainer and without a card."""
import importlib.util
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("splat_ladder", ROOT / "scripts" / "qa" / "splat_ladder.py")
sl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sl)


def step(cap, lpips, seconds=None, mib=None, splats=None):
    n = splats or cap
    return dict(name="x", cap=cap, splats=n, seconds=seconds or n / 1e4, peak_mib=mib, scores=dict(lpips=lpips))


def ask(*steps, **k):
    return sl.verdict(list(steps), ["lpips"], [], **k)


M = 1_000_000


def test_goes_on_while_it_gets_better():
    assert ask(step(M, 0.40), step(2 * M, 0.36))["do"] == "go on"


def test_stops_on_the_plateau_and_names_the_smaller_scene():
    v = ask(step(M, 0.40), step(2 * M, 0.36), step(4 * M, 0.355))
    assert (v["do"], v["splats"]) == ("stop", 2 * M)


def test_stops_when_it_gets_worse():
    assert ask(step(M, 0.40), step(2 * M, 0.43))["splats"] == M


def test_stops_when_the_trainer_leaves_the_cap_unused():
    v = ask(step(2 * M, 0.40), step(4 * M, 0.35, splats=int(2.5 * M)))
    assert (v["do"], v["splats"]) == ("stop", int(2.5 * M))


def test_a_full_card_means_pieces_not_the_end():
    v = ask(step(2 * M, 0.40, mib=3000), step(4 * M, 0.30, mib=5000), total=8192)
    assert v["do"] == "pieces" and v["pieces"] == 2 and 6 * M < v["fits"] < 7 * M


def test_a_big_card_goes_on_from_the_same_numbers():
    assert ask(step(2 * M, 0.40, mib=3000), step(4 * M, 0.30, mib=5000), total=24576)["do"] == "go on"


def test_swapping_is_seen_by_the_time():
    v = ask(step(2 * M, 0.40, seconds=100), step(4 * M, 0.30, seconds=900))
    assert (v["do"], v["splats"]) == ("pieces", 2 * M)


def test_own_limit_is_called_a_limit():
    v = ask(step(2 * M, 0.40), step(4 * M, 0.30), most=6 * M)
    assert v["do"] == "stop" and "limit of yours" in v["why"]


def test_gain_counts_per_doubling():
    assert sl.gains(step(M, 0.4), step(4 * M, 0.2), ["lpips"], [])["lpips"] == pytest.approx(0.25)


def test_whole_run_with_a_toy_trainer_and_no_second_training(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sl, "gpu", lambda: None)
    toy = tmp_path / "toy.py"
    toy.write_text("import sys, json, pathlib\n"
                   "what, name, cap, d = sys.argv[1], sys.argv[2], int(sys.argv[3]), pathlib.Path(sys.argv[4])\n"
                   "if what == 'train':\n"
                   "    (d / 'runs.txt').open('a').write(name + '\\n')\n"
                   "    (d / (name + '.ply')).write_bytes(b'ply\\nelement vertex %d\\nend_header\\n' % cap)\n"
                   "else:\n"
                   "    print('noise'); print(json.dumps(dict(lpips=0.2 + 0.2 * (1e6 / cap) ** 2)))\n", encoding="utf-8")
    py, t, d = sys.executable.replace("\\", "/"), toy.as_posix(), tmp_path.as_posix()
    args = ["--out", d + "/l", "--train", f'"{py}" "{t}" train {{name}} {{cap}} "{d}"', "--score", f'"{py}" "{t}" score {{name}} {{cap}} "{d}"',
            "--file", d + "/{name}.ply", "--lower", "lpips", "--gain", "0.05"]
    monkeypatch.setattr(sl, "verdict", lambda s, *a, _v=sl.verdict, **k: _v([dict(x, seconds=x["cap"] / 1e4) for x in s], *a, **k))
    v = sl.main(args)
    assert (v["do"], v["splats"]) == ("stop", 4 * M)
    n = len((tmp_path / "runs.txt").read_text().split())
    assert sl.main(args) == v and len((tmp_path / "runs.txt").read_text().split()) == n == 4
    assert len(json.loads((tmp_path / "l" / "ladder.json").read_text())["steps"]) == 4
