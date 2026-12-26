"""scripts/scene/growth/step_aside.py tells a clean scene from a crumbled, a speckled and a veiled one, and says the same of a scene turned and made 25 times larger."""
from __future__ import annotations

import numpy as np
import pytest

from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.ply import read_ply, write_ply
from gigasplat.geometry.splats import Splats
from test_growth_kinds import MOVE, SIZE, TURN, Drawn, card  # noqa: F401


def more(s, pos, size, quat, solid, colour):
    """The scene ``s`` and more splats."""
    k = len(pos)
    return Splats(np.concatenate([s.pos, pos]), np.concatenate([s.log_scale, np.log(np.tile(size, (k, 1)))]), np.concatenate([s.quat, quat]),
                  np.concatenate([s.logit_opacity, np.full(k, solid)]), np.concatenate([s.f_dc, np.full((k, 3), colour)]), np.zeros((len(s) + k, 0)))


def test_it_tells_what_is_wrong(card, tmp_path):  # noqa: F811
    import step_aside
    w, rng = Drawn("room", tmp_path / "room"), np.random.default_rng(0)
    s = read_ply(w.ply)
    some = rng.choice(len(s), 60_000)                          # black dots of 2 mm, a hair before the walls, on both sides of them
    write_ply(w.folder / "dots.ply", more(s, s.pos[some] + rng.choice([-0.02, 0.02], (len(some), 1)), [0.002] * 3, s.quat[some], 6.0, -1.7))
    write_ply(w.folder / "layers.ply", Splats(s.pos + rng.normal(0, 0.6, s.pos.shape), s.log_scale, s.quat, np.zeros(len(s)), s.f_dc, s.f_rest))
    r = step_aside.run(w.folder, [("clean", w.ply), ("layers", w.folder / "layers.ply"), ("dots", w.folder / "dots.ply")], (0, 0.2), tmp_path / "out")
    for d in (0.0, 0.2):
        assert r["clean"][d]["one_surface"] > 0.85 and r["layers"][d]["one_surface"] < 0.5 * r["clean"][d]["one_surface"]
        assert r["dots"][d]["specks"] > 1.5 * r["clean"][d]["specks"] and r["dots"][d]["one_surface"] > 0.85
        assert r["clean"][d]["veiled"] == 0
    assert (tmp_path / "out/clean.jpg").stat().st_size > 20_000


def test_a_veil_before_the_eyes(card, tmp_path):  # noqa: F811
    import step_aside
    w = Drawn("room", tmp_path / "room")
    s = read_ply(w.ply)
    F, D = step_aside.scale.frames(w.folder)
    m = step_aside.scale.measure(F, D)
    L = step_aside.looks(m, (0,))
    eyes = np.array([M[:3, 3] - 0.3 * m["clear"] * M[:3, 2] for _, M, *_ in L])      # one thin grey splat a third of the clear room before every eye
    q = matrix_to_quat_wxyz(np.array([M[:3, :3] for _, M, *_ in L]))
    write_ply(w.folder / "veil.ply", more(s, eyes, [m["clear"], m["clear"], 1e-3], q, 0.0, 1.5))
    r = step_aside.run(w.folder, [("clean", w.ply), ("veil", w.folder / "veil.ply")], (0,))
    assert r["clean"][0.0]["veiled"] == 0 and r["veil"][0.0]["veiled"] > 0.9


def test_size_and_turn_of_the_world_do_not_matter(card, tmp_path):  # noqa: F811
    import step_aside
    a, b = Drawn("room", tmp_path / "a"), Drawn("room", tmp_path / "b", TURN, SIZE, MOVE)
    ra, rb = (step_aside.run(w.folder, [("x", w.ply)], (0, 0.2))["x"] for w in (a, b))
    for d in ra:
        for k in ("one_surface", "edges"):
            assert rb[d][k] == pytest.approx(ra[d][k], rel=0.05), (d, k)
