"""The repair step: it can be switched off, takes no file with another checksum, works outward from the own pictures and refuses what a model makes up. No card, no net."""
from __future__ import annotations

import hashlib
import io
import sys

import numpy as np
import pytest

from scene_worlds import ROOT

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "repair"))
import get_model  # noqa: E402
import repair_looks as step  # noqa: E402


def test_one_switch_turns_it_off(monkeypatch, tmp_path, capsys):
    for word in ("off", "0", "No", "FALSE"):
        monkeypatch.setenv("GIGASPLAT_REPAIR", word)
        assert get_model.switched_off()
        assert step.main([str(tmp_path), "none.ply", "--out", str(tmp_path / "new")]) is None and not (tmp_path / "new").exists()
    monkeypatch.delenv("GIGASPLAT_REPAIR")
    assert not get_model.switched_off(), "it is on by default"
    assert "nothing was changed" in capsys.readouterr().out


def test_a_file_with_another_checksum_is_refused(tmp_path):
    good = b"a file of the model"
    get_model.small(io.BytesIO(good), hashlib.sha256(good).hexdigest(), tmp_path / "a")
    assert (tmp_path / "a").read_bytes() == good
    with pytest.raises(SystemExit, match="SHA-256"):
        get_model.small(io.BytesIO(good + b"!"), hashlib.sha256(good).hexdigest(), tmp_path / "b")
    assert not (tmp_path / "b").exists()
    head = b'{"x":{"dtype":"F32","shape":[2],"data_offsets":[0,8]}}'
    file = len(head).to_bytes(8, "little") + head + np.array([1.5, -2], np.float32).tobytes()
    get_model.weights(io.BytesIO(file), hashlib.sha256(file).hexdigest(), tmp_path / "w.safetensors")
    assert np.frombuffer((tmp_path / "w.safetensors").read_bytes()[-4:], np.float16).tolist() == [1.5, -2]
    with pytest.raises(SystemExit, match="SHA-256"):
        get_model.weights(io.BytesIO(file), "0" * 64, tmp_path / "v.safetensors")
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("v")] == []
    assert all(len(s) == 64 for s in (*get_model.SMALL.values(), *get_model.LARGE.values())) and "main" not in get_model.OFFICIAL


def test_what_the_model_makes_up_is_seen():
    rng = np.random.default_rng(1)
    look = np.full((240, 320, 3), 60, np.uint8)
    look[:, 160:] = rng.integers(40, 90, (240, 160, 1), np.uint8)              # left: empty water, right: bark
    crisp = look.astype(int)
    crisp[:, 160:] += rng.integers(-6, 7, (240, 160, 1))                       # the bark a little crisper: allowed
    assert step.honest(crisp.clip(0, 255), look, look).mean() > .97
    crisp[60:180, 20:120] += rng.integers(-40, 41, (120, 100, 1))               # roots on the empty water: not allowed
    seen = step.honest(crisp.clip(0, 255), look, look)
    assert not seen[80:160, 40:100].any() and seen[:, 200:].mean() > .95
    assert not step.honest(look + 30, look, look).any(), "another colour is refused as well"


def test_stars_that_the_scene_has_lost_are_left_out():
    rng = np.random.default_rng(2)
    old = np.full((240, 320, 3), 30, np.uint8)
    old[:, 160:] = rng.integers(40, 90, (240, 160, 1), np.uint8)               # right: bark
    old[rng.integers(0, 240, 900), rng.integers(0, 150, 900)] = 220            # left: a sky with stars
    look = old.copy()
    look[:, :155] = 30                                                         # the scene shows the bark and an empty sky
    assert step.honest(look, look, old).mean() > .97, "nothing was made up"
    seen = step.kept(look, old)
    assert seen[:, 190:].mean() > .97 and seen[40:200, 20:130].mean() < .05


def test_it_goes_outward_and_leans_on_nothing_that_was_refused():
    n = 7                                                                       # one own picture, then a row: each shares half with its neighbours
    V = np.array([[max(0, 1 - abs(i - j) / 2) for j in range(n)] for i in range(n)], np.float32)
    seen = []
    used = step.outward(V, 1, lambda i, j: seen.append((i, j)) or i != 4, at_once=1)
    assert [i for i, _ in seen] == list(range(1, n)) and used == [1, 2, 3, 5, 6]
    assert dict(seen)[1] == 0 and dict(seen)[3] == 2 and dict(seen)[5] is None and dict(seen)[6] == 5
    q = np.stack([np.arange(100.), np.zeros(100)], 1)
    take = step.spread(q, 10)
    assert len(set(take)) == 10 and {0, 99} <= set(take) and np.diff(take).max() < 25 and step.spread(q, 0) == list(range(100))
