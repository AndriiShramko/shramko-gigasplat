"""scripts/scene/cut_floaters.py on a made-up room of splats: scraps in the air go, walls, a thin pole and everything the judge cannot see stay."""
import json

import numpy as np
import pytest

import scene_worlds as sw
from gigasplat.geometry.ply import read_header, read_ply, write_ply
from gigasplat.geometry.splats import Splats

tool = sw.tool("cut_floaters")
RING = [(2.5 * np.sin(t), 1.6, 2.5 * np.cos(t), np.degrees(-t) + turn) for t in np.linspace(0, 2 * np.pi, 8, endpoint=False) for turn in (0, 60)]
OPEN = 2.0                                                     # the judge has no wall at x = -6 beyond this z: nothing is known there


def walls(rng, gap=0.15, size=0.1):
    """Flat splats on the six sides of the room, close enough to be opaque; the judge and the scene each have their own."""
    X, S = [], []
    for side in range(6):
        axis = side % 3
        i, j = [k for k in range(3) if k != axis]
        a, b = np.meshgrid(np.arange(sw.LO[i], sw.HI[i] + gap, gap), np.arange(sw.LO[j], sw.HI[j] + gap, gap))
        x = np.empty((a.size, 3))
        x[:, i], x[:, j], x[:, axis] = a.ravel(), b.ravel(), (sw.LO if side < 3 else sw.HI)[axis]
        x[:, [i, j]] += rng.uniform(-0.02, 0.02, (a.size, 2))
        s = np.full((a.size, 3), size)
        s[:, axis] = 0.004
        X.append(x), S.append(s)
    return np.concatenate(X), np.concatenate(S)


def pole(rng, n=2500):
    return rng.uniform(sw.POLE[0], sw.POLE[1], (n, 3)), np.full((n, 3), 0.025)


def splats(parts, opacity):
    x, s = (np.concatenate(p) for p in zip(*parts))
    q = np.tile([1.0, 0, 0, 0], (len(x), 1))
    return Splats.from_linear(x, s, q, opacity, np.full((len(x), 3), 0.5))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("cut")
    rng = np.random.default_rng(5)
    sw.posed_scene(d / "scene", [(s, ()) for s in RING])
    w, s = walls(rng)
    hole = (w[:, 0] < -5.99) & (w[:, 2] > OPEN)
    write_ply(d / "judge.ply", splats([(w[~hole], s[~hole]), pole(rng)], 0.95))
    w, s = walls(rng)
    a = rng.uniform((-1.5, 0.8, -0.5), (1.5, 3.0, 1.0), (300, 3))                      # scraps in the middle of the room, where every camera sees through
    b = np.stack([np.full(60, -5.0), rng.uniform(1.0, 3.0, 60), rng.uniform(3.5, 5.5, 60)], 1)       # scraps before the hole of the judge
    scene = [(w, s), pole(rng), (a, np.full((300, 3), 0.04)), (b, np.full((60, 3), 0.04))]
    write_ply(d / "scene.ply", splats(scene, 0.9))
    n = np.cumsum([0] + [len(x) for x, _ in scene])
    return d, {k: slice(n[i], n[i + 1]) for i, k in enumerate(("walls", "pole", "scraps", "unknown"))}


def cut(d, *more, scene="scene.ply", judge="judge.ply", out="cut.ply"):
    code = tool.main([str(d / scene), "--judge", str(d / judge), "--scene", str(d / "scene"), "--width", "160", "--out", str(d / out), *more])
    return code, (d / out)


def kept(d, out):
    """Which splats of the scene are still there (the order is kept)."""
    left = {x.tobytes() for x in read_ply(out).pos}
    return np.array([x.tobytes() in left for x in read_ply(d / "scene.ply").pos])


def test_scraps_go_and_a_thin_pole_stays(world, capsys):
    d, part = world
    code, out = cut(d, "--measure")
    assert code == 0
    k = kept(d, out)
    assert k[part["scraps"]].mean() < 0.03, "scraps in free air are cut"
    assert k[part["pole"]].mean() > 0.99, "the pole of 12 cm, which the judge has too, stays"
    assert k[part["walls"]].mean() > 0.995
    said = capsys.readouterr().out
    before, after = (float(said.split(f"{w} the cut: ")[1].split("%")[0]) for w in ("before", "after"))
    assert before > 1.0 and after < 0.25 * before
    assert "--init-ply" in said and "--means-lr 0 --means-lr-final 0 --noise-lr 0 --noise-lr-final 0 --refine-start-iter 999999 --floater-suppression strong --num-iterations 1200" in said


def test_no_word_no_cut(world):
    """Before the hole of the judge the splats stay when only cameras without a word look at them."""
    d, part = world
    top = json.loads((d / "scene" / "transforms.json").read_text(encoding="utf-8"))
    look = []                                                  # cameras that look at the hole straight on, so that nothing solid is behind the scraps
    for z in np.linspace(4.2, 4.8, 6):
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = sw.axes(-90.0), (-1.0, 2.0, z)
        look.append({**top["frames"][0], "transform_matrix": M.tolist(), "fl_x": 260.0, "fl_y": 260.0})
    (d / "hole").mkdir(exist_ok=True)
    (d / "hole" / "transforms.json").write_text(json.dumps({**top, "frames": top["frames"] + look}), encoding="utf-8")
    assert tool.main([str(d / "scene.ply"), "--judge", str(d / "judge.ply"), "--scene", str(d / "hole"), "--width", "160", "--out", str(d / "cut_hole.ply")]) == 0
    k = kept(d, d / "cut_hole.ply")
    assert k[part["unknown"]].mean() > 0.95 and k[part["scraps"]].mean() < 0.03


def test_how_votes_are_counted():
    """A wall 4 units away with a pole of one pixel before it, 2 units away; the camera stands in the origin and looks along -z."""
    k, M = np.array([50.0, 50.0, 50.0, 50.0]), np.eye(4)
    wall = np.full((100, 100), 4.0, np.float32)
    wall[:, 50] = 2.0
    wall[:20] = 0
    at = lambda u, v, d: [(u + 0.5 - 50) / 50 * d, -(v + 0.5 - 50) / 50 * d, -d]  # noqa: E731
    X = np.array([at(30, 50, 2.0), at(30, 50, 4.0), at(30, 50, 3.5), at(51, 50, 2.0), at(30, 5, 2.0), at(30, 20, 2.0), at(30, 50, 6.0)], np.float32)
    n, against, word = tool.vote(X, (100, 100, k, M), wall, 0.01)
    said = dict(zip(n.tolist(), against.tolist()))
    assert said == {0: True, 1: False, 3: False}, "free air; the wall; one pixel beside the pole counts as the pole; no word: near the wall, unknown, its edge, behind"
    assert np.allclose(word, 1 / (X[n] ** 2).sum(1))


def test_two_cameras_are_not_enough(world, capsys):
    """Two cameras are refused, and with three only what all of them see through goes."""
    d, part = world
    top = json.loads((d / "scene" / "transforms.json").read_text(encoding="utf-8"))
    ahead = [f for f in top["frames"] if abs(np.array(f["transform_matrix"])[:3, 2] @ np.array(f["transform_matrix"])[:3, 3] - 2.5) < 0.01]
    left = {}
    for n in (2, 3, 6):
        (d / f"few{n}").mkdir()
        (d / f"few{n}" / "transforms.json").write_text(json.dumps({**top, "frames": ahead[:n]}), encoding="utf-8")
        args = [str(d / "scene.ply"), "--judge", str(d / "judge.ply"), "--scene", str(d / f"few{n}"), "--width", "160", "--out", str(d / f"few{n}.ply")]
        if n == 2:
            with pytest.raises(SystemExit) as e:
                tool.main(args)
            assert e.value.code == 2 and "only 2 different cameras" in capsys.readouterr().err
            continue
        assert tool.main(args) == 0
        left[n] = kept(d, d / f"few{n}.ply")[part["scraps"]].mean()
    assert left[6] < 0.2 < left[3]


def test_everything_else_in_the_file_stays_as_it_was(world):
    d, _ = world
    h = read_header(d / "scene.ply")
    r = np.fromfile(d / "scene.ply", h.dtype, offset=h.offset)
    extra = np.zeros(len(r), [("nx", "<f4"), *h.dtype.descr, ("own", "<f4")])                         # other properties in another order, and a count with zeros before it
    for n in h.dtype.names:
        extra[n] = r[n]
    extra["own"] = np.arange(len(r))
    props = "".join(f"property float {n}\n" for n in extra.dtype.names)
    (d / "odd.ply").write_bytes(f"ply\nformat binary_little_endian 1.0\nelement vertex {len(r):020d}\n{props}end_header\n".encode() + extra.tobytes())
    code, out = cut(d, scene="odd.ply", out="odd_cut.ply")
    assert code == 0
    h2 = read_header(out)
    got = np.fromfile(out, h2.dtype, offset=h2.offset)
    assert h2.dtype.names == extra.dtype.names and h2.count == len(got) < len(r)
    assert (got == extra[got["own"].astype(int)]).all()


def test_refuses_what_looks_wrong(world, capsys):
    d, _ = world
    code, out = cut(d, "--most", "0.001", out="no.ply")
    assert code == 1 and not out.exists() and "REFUSED" in capsys.readouterr().out
    code, out = cut(d, "--most", "0.001", "--force", out="yes.ply")
    assert code == 0 and out.exists()
    s = read_ply(d / "scene.ply")
    s.pos[:] = s.pos * 0.5 + np.array([0, 0.8, 0], np.float32)   # a scene of another size fits no judge
    write_ply(d / "half.ply", s)
    code, out = cut(d, "--most", "1", scene="half.ply", out="no2.ply")
    assert code == 1 and not out.exists() and "same place" in capsys.readouterr().out


def test_clear_errors(world, capsys):
    d, _ = world
    for args, word in ((["--judge", str(d / "none.ply"), "--out", str(d / "x.ply")], "does not exist"), (["--judge", str(d / "judge.ply")], "nothing to do"),
                       (["--judge", str(d / "judge.ply"), "--out", str(d / "scene.ply")], "must not be the scene")):
        with pytest.raises(SystemExit) as e:
            tool.main([str(d / "scene.ply"), "--scene", str(d / "scene"), *args])
        assert e.value.code == 2 and word in capsys.readouterr().err


def test_the_judge_is_drawn_at_the_right_distance(world):
    d, _ = world
    J = tool.Splats(d / "judge.ply")
    cams = tool.choose(tool.io.frames_of(d / "scene"), 200, 160)
    assert len(cams) == len(RING)
    for cam in cams[::3]:
        at = next(s for s in RING if np.allclose(cam[3][:3, 3], s[:3]) and np.allclose(cam[3][:3, :3], sw.axes(s[3]), atol=1e-6))
        z, wall = sw.shoot(*at)[1], tool.surface(J, cam)
        ok = wall > 0
        assert ok.mean() > 0.8
        assert np.percentile(np.abs(wall[ok] / z[ok] - 1), 90) < 0.06
