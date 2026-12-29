"""scripts/scene/levels/ from a finished scene to its levels, on a toy: a floor, a wall and three balls of splats, twelve small pictures round them. The processor draws them with
a small exact drawing in the place of gsplat, so no graphics card is needed; tests/toy_packer.py stands in for splat-transform."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "levels"))
import level_card  # noqa: E402
import level_files as files  # noqa: E402
import make_levels  # noqa: E402
import toy_packer  # noqa: E402
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402
from gigasplat.geometry.splats import Splats  # noqa: E402

W, H, PICTURES = 48, 36, 12


def toy_drawing(means, quats, scales, opacities, colors, viewmats, Ks, width, height, sh_degree=None, near_plane=0.01, far_plane=1e10, packed=True):
    """What gsplat does, for a few hundred splats: each one a flat Gaussian on the picture, laid over each other from the front to the back."""
    V, K = viewmats[0], Ks[0]
    x = means @ V[:3, :3].T + V[:3, 3]
    u, v, z = K[0, 0] * x[:, 0] / x[:, 2] + K[0, 2], K[1, 1] * x[:, 1] / x[:, 2] + K[1, 2], x[:, 2]
    G = ((z > near_plane) & (u > -width) & (u < 2 * width) & (v > -height) & (v < 2 * height)).nonzero()[:, 0]
    G = G[z[G].argsort()]
    x, z, o = x[G], z[G], torch.zeros(len(G))
    J = torch.stack([torch.stack([K[0, 0] / z, o, -K[0, 0] * x[:, 0] / z ** 2], 1), torch.stack([o, K[1, 1] / z, -K[1, 1] * x[:, 1] / z ** 2], 1)], 1)
    B = J @ V[:3, :3] @ level_card.axes(quats[G]) @ torch.diag_embed(scales[G])
    S = torch.linalg.inv(B @ B.transpose(1, 2) + 0.3 * torch.eye(2))
    py, px = torch.meshgrid(torch.arange(height) + 0.5, torch.arange(width) + 0.5, indexing="ij")
    d = torch.stack([px.reshape(1, -1) - u[G][:, None], py.reshape(1, -1) - v[G][:, None]], 2)
    a = opacities[G][:, None] * torch.exp(-0.5 * torch.einsum("npi,nij,npj->np", d, S, d)).clamp(max=0.999)
    through = torch.cat([torch.ones(1, a.shape[1]), torch.cumprod(1 - a, 0)[:-1]])
    return ((a * through).T @ colors[G]).view(1, height, width, -1), None, {"gaussian_ids": G}


@pytest.fixture(autouse=True)
def processor(monkeypatch):
    torch.set_num_threads(2)
    monkeypatch.setattr(level_card, "rasterization", toy_drawing)
    monkeypatch.setattr(level_card, "DEVICE", "cpu")
    monkeypatch.setattr(level_card, "SHOT", 4)
    monkeypatch.setattr(files, "find_packer", lambda *a: [sys.executable, toy_packer.__file__])


def world(size=1.0):
    r, parts = np.random.default_rng(3), []
    for n, middle, half, colour in ((260, (0, 0, 0), (3, 0.02, 3), (0.5, 0.45, 0.4)), (160, (0, 1.5, -3), (3, 1.5, 0.02), (0.3, 0.5, 0.7)), (60, (-1, 0.5, 0), (0.4, 0.4, 0.4), (0.9, 0.2, 0.1)),
                                    (60, (1, 0.5, 0.5), (0.4, 0.4, 0.4), (0.1, 0.8, 0.2)), (60, (0, 0.5, 1.2), (0.4, 0.4, 0.4), (0.9, 0.8, 0.1))):
        parts.append((middle + r.uniform(-1, 1, (n, 3)) * half, np.clip(colour + r.normal(0, 0.08, (n, 3)), 0, 1), np.full((n, 3), 0.17 if n > 60 else 0.12)))
    x, c, s = (np.concatenate(p) for p in zip(*parts))
    q = r.normal(size=(len(x), 4))
    return Splats((x * size).astype(np.float32), np.log(s * size * r.uniform(0.6, 1.4, s.shape)), q, np.full(len(x), 2.0), (c - 0.5) / level_card.SH, np.zeros((len(x), 0)))


def camera(i, size=1.0):
    t = 2 * math.pi * i / PICTURES
    at = np.array([4 * math.sin(t), 1.6, 4 * math.cos(t)])
    back = at - [0, 0.6, 0]
    back /= np.linalg.norm(back)
    right = np.cross([0, 1, 0], back)
    right /= np.linalg.norm(right)
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = np.stack([right, np.cross(back, right), back], 1), at * size
    return M


def make(at, size=1.0):
    """The scene best.ply and data/ with its twelve pictures. In picture 0 a mask covers a patch that somebody painted pink."""
    (at / "data").mkdir(parents=True)
    write_ply(at / "best.ply", world(size))
    s, frames = level_card.load(at / "best.ply", size), []
    for i in range(PICTURES):
        M, k = camera(i), (38.0, 38.0, W / 2, H / 2)
        y = (level_card.draw(s, (level_card.card(M), k, W, H))[0][0].permute(1, 2, 0).clamp(0, 1).numpy() * 255).round().astype(np.uint8)
        frames.append(dict(file_path=f"{i}.png", transform_matrix=camera(i, size).tolist(), fl_x=38, fl_y=38, cx=W / 2, cy=H / 2, w=W, h=H))
        if i == 0:
            m = np.full((H, W), 255, np.uint8)
            m[10:30, 20:40], y[10:30, 20:40] = 0, (255, 0, 255)
            Image.fromarray(m).save(at / "data/mask.png")
            frames[0]["mask_path"] = "mask.png"
        Image.fromarray(y).save(at / f"data/{i}.png")
    (at / "data/transforms.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
    return at


def run(at, *more, scene="best.ply"):
    try:
        return make_levels.main([str(at / scene), str(at / "data"), "--out", str(at / "out"), "--name", "toy", "--turn", "0,0,180", "--smallest", "160", "--steps", "50,50,50,50",
                                 "--free-looks", "12", "--cores", "2", "--slow", "0", *more])
    except SystemExit as e:
        return e.code


def paints(s):
    """What all splats paint, and its colours."""
    w, _ = level_card.light(s)
    return float(w.sum()), (w[:, None] * (s["colour"] * level_card.SH + 0.5)).sum(0)


# --- joining -----------------------------------------------------------------------------------------------------
def test_joining_keeps_the_light_the_colours_and_the_middle():
    r = torch.Generator().manual_seed(1)
    n = lambda *a: torch.randn(*a, generator=r)  # noqa: E731
    s = dict(means=n(4000, 3) * 2, turn=n(4000, 4), size=n(4000, 3) * 0.4 - 3, solid=n(4000) - 1.5, colour=n(4000, 3))
    few = level_card.thin(s, 1500)
    assert [len(few[k]) for k in level_card.KEYS] == [1500] * 5
    (a, ca), (b, cb) = paints(s), paints(few)
    assert b == pytest.approx(a, rel=0.02) and torch.allclose(ca, cb, rtol=0.03)
    middle = lambda s: (level_card.light(s)[0][:, None] * s["means"]).sum(0) / level_card.light(s)[0].sum()  # noqa: E731
    assert torch.allclose(middle(s), middle(few), atol=0.02)
    # two that stood one behind the other: as wide as each was, and as long as the row of both
    two = dict(means=torch.tensor([[-1.0, 0, 0], [1, 0, 0]]), turn=torch.tensor([[1.0, 0, 0, 0]] * 2), size=torch.full((2, 3), math.log(0.1)), solid=torch.zeros(2), colour=torch.zeros(2, 3))
    one = level_card.thin(two, 1)
    assert sorted(one["size"].exp()[0].tolist()) == pytest.approx([0.1, 0.1, math.sqrt(1.01)], rel=1e-3) and abs(level_card.axes(one["turn"])[0, 0]).max() == pytest.approx(1, abs=1e-4)


def test_like_joins_like():
    """A red and a blue wall, one behind the other and nearly touching: they stay red and blue."""
    r = torch.Generator().manual_seed(2)
    x = torch.rand(2000, 3, generator=r) * torch.tensor([4.0, 4, 0])
    x[1000:, 2] = 0.03
    red = torch.zeros(2000, 3)
    red[:1000, 0], red[1000:, 2] = 1.7, 1.7
    s = dict(means=x, turn=torch.tensor([[1.0, 0, 0, 0]]).repeat(2000, 1), size=torch.log(torch.tensor([[0.08, 0.08, 0.003]])).repeat(2000, 1), solid=torch.full((2000,), 2.0), colour=red)
    few = level_card.thin(s, 1000)
    assert float(few["colour"][:, [0, 2]].min(1).values.max()) < 0.1


def test_what_nobody_sees_goes_first():
    n = 1000
    r = torch.Generator().manual_seed(5)
    s = dict(means=torch.rand(n, 3, generator=r), turn=torch.randn(n, 4, generator=r), size=torch.full((n, 3), -4.0), solid=torch.zeros(n), colour=torch.zeros(n, 3))
    s["means"][500:] += 5
    W = torch.cat([torch.full((500,), 100.0), torch.zeros(500)])       # the second heap is behind a wall
    few = level_card.thin(s, 700, W)
    assert int((few["means"][:, 0] < 3).sum()) > 400            # without W both heaps would keep 350


# --- the whole way -----------------------------------------------------------------------------------------------
def test_from_a_scene_to_its_levels_with_a_stop_in_between(tmp_path, capsys):
    make(tmp_path)
    assert run(tmp_path, "--only", "read") == 0
    assert run(tmp_path, "--only", "train", "--minutes", "0.0001") == 3
    work = tmp_path / "out/toy-work"
    first = (work / "level-1.ply").stat().st_mtime_ns
    assert not (work / "level-2.ply").exists()
    assert run(tmp_path) == 0
    said = capsys.readouterr().out
    assert (work / "level-1.ply").stat().st_mtime_ns == first and said.count("pictures read") == 1 and said.count("painted in from the scene") == 1
    assert "level 1 step 20 of 50" in said and "of the card" in said
    assert files.check_archive(tmp_path / "out/toy-lod.zip", [600, 300, 150]) == []
    assert not (work / "pictures.u8").exists()
    for r in json.loads((work / "state.json").read_text(encoding="utf-8"))["levels"].values():
        assert r["trained"]["scene quarter"] > r["joined"]["scene quarter"] + 1, r      # small levels are looked at from afar, and learnt so


def test_levels_do_not_depend_on_the_unit(tmp_path):
    out = []
    for size in (1.0, 250.0):
        at = make(tmp_path / f"{size:g}", size)
        assert run(at, "--only", "read") == 0 and run(at, "--only", "train") == 0
        state = json.loads((at / "out/toy-work/state.json").read_text(encoding="utf-8"))
        out.append((state["distance"] / size, state["levels"]["2"]["trained"]["scene full"], read_ply(at / "out/toy-work/level-2.ply").pos / size))
    assert 2.5 < out[0][0] < 6 and out[1][0] == pytest.approx(out[0][0], rel=1e-3)
    assert out[1][1] == pytest.approx(out[0][1], abs=0.5) and np.abs(out[0][2]).max() == pytest.approx(np.abs(out[1][2]).max(), rel=0.05)


def test_where_a_picture_teaches_nothing_the_scene_does(tmp_path):
    make(tmp_path)
    book = make_levels.Book(tmp_path / "data", 1280)
    book.read(tmp_path, 2)
    T = level_card.Teachers(book, tmp_path, level_card.load(tmp_path / "best.ply", 4.0), 4.0, 5)
    T.A = T.file("r+")
    pink = lambda y: int(((y[0, 0] > 0.9) & (y[0, 1] < 0.1) & (y[0, 2] > 0.9)).sum())  # noqa: E731
    assert pink(T.get(0)) == 400
    T.close()
    T.paint()
    T.open()
    assert pink(T.get(0)) == 0 and all(float((T.get(i) - T.seen(i).permute(2, 0, 1) / 255).abs().max()) < 0.01 for i in range(len(T.F)))
    far = [float((T.M[i, :3, 3] - T.M[:12, :3, 3]).norm(dim=1).min()) for i in range(12, 17)]
    assert max(far) > 0.05                                     # free cameras stand where no picture was taken


def test_a_turned_scene_is_refused(tmp_path, capsys):
    make(tmp_path)
    s = read_ply(tmp_path / "best.ply")
    s.pos = (s.pos @ files.turning((0, 90, 0)).T).astype(np.float32)
    write_ply(tmp_path / "turned.ply", s)
    assert run(tmp_path, scene="turned.ply") == 2
    assert "does not look like its pictures" in capsys.readouterr().err


def test_a_busy_card_ends_the_run_and_loses_nothing(tmp_path, capsys):
    make(tmp_path)
    assert run(tmp_path, "--steps", "201,201,201,201", "--slow", "0.00001") == 4
    assert "call again later" in capsys.readouterr().out and not (tmp_path / "out/toy-work/level-1.ply").exists()


def test_a_training_that_spoils_a_level_is_not_kept(tmp_path, monkeypatch, capsys):
    make(tmp_path)

    def spoil(s, *a, **k):
        s["colour"] = -s["colour"]
        return s
    monkeypatch.setattr(level_card, "train", spoil)
    assert run(tmp_path) == 1
    assert "made level 1 worse" in capsys.readouterr().out and not (tmp_path / "out/toy-work/level-1.ply").exists()
