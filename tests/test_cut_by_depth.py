"""scripts/scene/cut_by_depth.py on a made-up room of splats with exact depth from 16 cameras: what hangs in the air goes, also close before a wall;
walls, floor and a thin pole that the pictures show stay; a pixel without depth has no voice; a wrong scale stops the program."""
import json

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw
from gigasplat.geometry.ply import read_header, write_ply
from gigasplat.geometry.splats import Splats

tool = sw.tool("cut_by_depth")
RING = [(2.5 * np.sin(t), 1.6, 2.5 * np.cos(t), np.degrees(-t) + turn) for t in np.linspace(0, 2 * np.pi, 8, endpoint=False) for turn in (0, 60)]
TURNED = (0.8, 0.36, 0.48, 0.0)                                # a quaternion, w first: 74 degrees round a slanted axis


def matrix(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def room(rng, gap=0.2, size=0.13):
    """Flat splats on the six sides, close enough to be opaque, by side: floor, ceiling, walls."""
    out = {"floor": [], "ceiling": [], "walls": []}
    for side in range(6):
        axis = side % 3
        i, j = [k for k in range(3) if k != axis]
        a, b = np.meshgrid(np.arange(sw.LO[i], sw.HI[i] + gap, gap), np.arange(sw.LO[j], sw.HI[j] + gap, gap))
        x, s = np.empty((a.size, 3)), np.full((a.size, 3), size)
        x[:, i], x[:, j], x[:, axis], s[:, axis] = a.ravel(), b.ravel(), (sw.LO if side < 3 else sw.HI)[axis], 0.004
        x[:, [i, j]] += rng.uniform(-0.02, 0.02, (a.size, 2))
        out["walls" if axis != 1 else "floor" if side < 3 else "ceiling"].append((x, s))
    return {k: tuple(np.concatenate(p) for p in zip(*v)) for k, v in out.items()}


def world(d, q=(1.0, 0, 0, 0), size=1.0, boxes=(sw.POLE,), wrong=1.0, npy=False, change=None):
    """Scene folder and good.ply, turned by q and ``size`` times as large -> {part: its splats}. ``wrong``: the depth has another scale than the scene."""
    d.mkdir(parents=True, exist_ok=True)
    rng, R, step = np.random.default_rng(5), matrix(q), 0.0025 * size
    F = sw.posed_scene(d / "scene", [(at, boxes) for at in RING])
    for i, (f, at) in enumerate(zip(F, RING)):
        M = np.array(f["transform_matrix"])
        M[:3, :3], M[:3, 3] = R @ M[:3, :3], size * R @ M[:3, 3]
        f["transform_matrix"], z = M.tolist(), sw.shoot(*at, boxes=boxes)[1]
        if change:
            z = change(i, z.copy(), at)
        if npy:
            f["depth_file_path"] = f"depths/{i:03d}.npy"
            np.save(d / "scene" / f["depth_file_path"], (z * size * wrong).astype(np.float32))
        else:
            Image.fromarray(np.round(z * size * wrong / step).astype(np.uint16)).save(d / "scene" / f["depth_file_path"])
    (d / "scene" / "transforms.json").write_text(json.dumps({"frames": F}), encoding="utf-8")
    (d / "scene" / "views.json").write_text(json.dumps({"depth_step": step, "frames": []}), encoding="utf-8")
    small = lambda x, s: (x, np.full(x.shape, s))  # noqa: E731
    parts = {**room(rng), "pole": small(rng.uniform(*sw.POLE[:2], (1500, 3)), 0.025),
             "air": small(rng.uniform((-1.5, 0.8, -0.5), (1.5, 3.0, 1.0), (300, 3)), 0.03),
             "close": small(rng.uniform((-5.4, 0.8, -3.0), (-5.2, 3.2, 3.0), (200, 3)), 0.03)}       # 60 to 80 cm before a wall that is 3 to 9 m away
    x, s = (np.concatenate(p) for p in zip(*parts.values()))
    write_ply(d / "good.ply", Splats.from_linear(size * x @ R.T, size * s, np.tile(q, (len(x), 1)), 0.9, np.full((len(x), 3), 0.5)))
    n = np.cumsum([0] + [len(p[0]) for p in parts.values()])
    return {k: slice(n[i], n[i + 1]) for i, k in enumerate(parts)}


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    d = tmp_path_factory.mktemp("plain")
    return d, world(d)


def run(d, *more, scene="scene", ply="good.ply", out="cut.ply"):
    return tool.main([str(d / ply), "--scene", str(d / scene), "--out", str(d / out), *more])


def records(path):
    h = read_header(path)
    return np.fromfile(path, h.dtype, offset=h.offset)


def stays(d, out="cut.ply", ply="good.ply"):
    left = {r.tobytes() for r in records(d / out)}
    return np.array([r.tobytes() in left for r in records(d / ply)])


def says(k, part):
    return {name: round(float(k[s].mean()), 3) for name, s in part.items()}


@pytest.mark.parametrize("how", [dict(), dict(q=TURNED, size=40.0), dict(q=TURNED, size=0.03, npy=True)],
                         ids=["room", "valley, turned", "thing, turned"])
def test_the_air_is_cleared_and_every_surface_stays(tmp_path, how, capsys):
    part = world(tmp_path, **how)
    assert run(tmp_path) == 0
    said, k = capsys.readouterr().out, says(stays(tmp_path), part)
    assert k["air"] < 0.02 and k["close"] < 0.05, k
    assert min(k["floor"], k["ceiling"], k["walls"]) > 0.995 and k["pole"] > 0.99, k
    assert f"cut {(~stays(tmp_path)).sum()} " in said and "margin 2%" in said and "short time" in said.splitlines()[-1]


def test_a_pole_that_no_picture_shows_goes(tmp_path):
    """The control of the pole above: it stays because the pictures show it, not because it is thin."""
    part = world(tmp_path, boxes=())
    assert run(tmp_path, "--margin", "0.05") == 0
    k = says(stays(tmp_path), part)
    assert k["pole"] < 0.2 and k["walls"] > 0.995, "only its two ends, which touch floor and ceiling, may stay"


@pytest.mark.parametrize("how", ["no depth", "masked"])
def test_a_pixel_without_depth_has_no_voice(plain, tmp_path, how, capsys):
    """Every picture is blind in its lower and upper half beside a band at the height of the eye: what hangs outside of the bands stays."""
    d, part = plain
    blind = np.ones((sw.H, sw.W), bool)
    blind[30:60] = False
    (tmp_path / "masks").mkdir()
    top = json.loads((d / "scene" / "transforms.json").read_text(encoding="utf-8"))
    for i, f in enumerate(top["frames"]):
        z = np.asarray(Image.open(d / "scene" / f["depth_file_path"])).copy()
        if how == "masked":
            Image.fromarray(np.where(blind, 0, 255).astype(np.uint8)).save(tmp_path / "masks" / f"{i}.png")
            f["mask_path"] = f"masks/{i}.png"
        else:
            z[blind] = 0
        f["depth_file_path"] = f"{i}.png"
        Image.fromarray(z).save(tmp_path / f["depth_file_path"])
    (tmp_path / "transforms.json").write_text(json.dumps(top), encoding="utf-8")
    assert run(d, "--margin", "0.05", scene=tmp_path, out=f"{how}.ply") == 0
    X, k = np.stack([records(d / "good.ply")[c] for c in "xyz"], 1), stays(d, f"{how}.ply")
    seen = np.zeros(len(X), int)
    for f in top["frames"]:
        u, v, z = tool.io.project(X, [f["fl_x"], f["fl_y"], f["cx"], f["cy"]], np.array(f["transform_matrix"], np.float32))
        seen += (z > 0) & (u >= 0) & (u < sw.W) & (v >= 30) & (v < 60)
    air = np.zeros(len(X), bool)
    air[part["air"]] = True
    assert (air & (seen < 3)).sum() > 20 and k[air & (seen < 3)].all(), "fewer than three pictures know the depth behind it"
    assert (air & (seen > 5)).sum() > 50 and k[air & (seen > 5)].mean() < 0.02
    assert k[seen == 0].all() and int(capsys.readouterr().out.split("had a voice about ")[1].split()[0]) >= (seen == 0).sum() > 5000


@pytest.mark.parametrize("wrong", [0.9, 1.1, 4.0])
def test_a_wrong_scale_of_the_depth_stops_the_program(tmp_path, wrong, capsys):
    world(tmp_path, wrong=wrong)
    assert run(tmp_path) == 1
    said = capsys.readouterr().out
    assert "REFUSED, nothing written" in said and not (tmp_path / "cut.ply").exists()
    assert float(said.split("lies at ")[1].split(" times")[0]) == pytest.approx(1 / wrong, rel=0.03)
    if wrong == 1.1:
        assert run(tmp_path, "--force", "--margin", "0.05") == 0 and (tmp_path / "cut.ply").exists()


def test_fewer_witnesses_than_asked_cut_nothing(plain, tmp_path, capsys):
    d, part = plain
    assert run(d, "--margin", "0.05", "--witnesses", "16", out="sixteen.ply") == 0           # no place in the air is in view of all 16
    assert stays(d, "sixteen.ply").all() and "cut 0 " in capsys.readouterr().out
    top = json.loads((d / "scene" / "transforms.json").read_text(encoding="utf-8"))
    for f in top["frames"]:
        f["file_path"], f["depth_file_path"] = str(d / "scene" / f["file_path"]), str(d / "scene" / f["depth_file_path"])
    ahead = [top["frames"][i] for i in (0, 4, 8)]              # three pictures that look through the middle of the room
    M = np.array(ahead[2]["transform_matrix"])
    M[:3, :3] = M[:3, :3] @ np.diag([-1, 1, -1])               # the third looks the other way, and the first is in twice
    for name, F, code in (("three", ahead, 0), ("twice", [*ahead[:2], ahead[0], {**ahead[2], "transform_matrix": M.tolist()}], 0), ("two", ahead[:2], 2)):
        (tmp_path / "transforms.json").write_text(json.dumps({"frames": F}), encoding="utf-8")
        if code:
            with pytest.raises(SystemExit) as e:
                run(d, "--margin", "0.05", scene=tmp_path, out=f"{name}.ply")
            assert e.value.code == code and "only 2 pictures" in capsys.readouterr().err
        else:
            assert run(d, "--margin", "0.05", scene=tmp_path, out=f"{name}.ply") == 0
    assert stays(d, "three.ply")[part["air"]].mean() < 0.5
    assert stays(d, "twice.ply")[part["air"]].all(), "the same picture twice is one voice"


def test_how_votes_are_counted():
    """A wall 4 away, a pole of one pixel before it, 2 away; the camera stands in the origin and looks along -z."""
    L = tool.Look.__new__(tool.Look)
    L.w, L.h, L.k, L.M, L.z = 100, 100, np.array([50.0] * 4), np.eye(4), np.full((100, 100), 4.0, np.float32)
    L.z[:, 50], L.z[:20] = 2.0, 0
    L.look()
    place = lambda u, v, d: [(u + 0.5 - 50) / 50 * d, -(v + 0.5 - 50) / 50 * d, -d]  # noqa: E731
    X = np.array([place(30, 50, 2.0), place(30, 50, 3.7), place(30, 50, 3.9), place(30, 50, 4.1), place(30, 50, 4.3), place(52, 50, 2.0), place(52, 50, 3.0),
                  place(53, 50, 2.0), place(30, 5, 2.0), place(30, 50, -2.0), place(130, 50, 2.0)], np.float32)
    said = {int(n): "through" if t else "here" if s else "hidden" for n, _, t, s in zip(*L.says(X, 0.05))}
    assert said == {0: "through", 1: "through", 2: "here", 3: "here", 4: "hidden", 5: "here", 6: "hidden", 7: "through"}
    assert np.allclose(L.says(X, 0.05)[1][:3], [1 / 2, 1 / 3.7, 1 / 3.9]), "a look from near weighs more"
    assert np.allclose(L.says(X[:1] * 0.01, 0.05)[1], 1 / 0.2), "but not without an end: 0.05 of the middle depth"
    n, no, yes = np.array([2, 3, 4, 5, 200], np.uint16), np.array([2, 3, 4, 5, 200], np.float32), np.array([0, 0, 1, 1, 50], np.float32)
    assert tool.hangs(n, no, yes, 3, 4).tolist() == [False, True, False, True, False]


def test_only_the_slant_right_at_the_pixel_counts():
    """A floor seen at a low angle: the depth two rows on is far behind, a splat that hangs over the floor must not pass for a part of it."""
    L = tool.Look.__new__(tool.Look)
    L.w, L.h, L.k, L.M = 100, 100, np.array([50.0] * 4), np.eye(4)
    L.z = np.tile((4.0 * 1.03 ** np.arange(100))[::-1, None], (1, 100)).astype(np.float32)          # 3 % farther with every row upwards
    L.look()
    d = L.z[50, 30]
    X = np.array([[(30.5 - 50) / 50 * q, -(50.5 - 50) / 50 * q, -q] for q in (d, 1.075 * d, 0.9 * d, 1.1 * d)], np.float32)
    assert L.says(X, 0.05)[3].tolist() == [True, True, False, False]


def test_one_look_from_near_outweighs_many_from_far(tmp_path):
    """The same place in the air, three pictures look through it and one has a surface there. Only the distances differ."""
    F = []
    for name, d, z in (("a", 1.0, 9.0), ("b", 1.0, 9.0), ("c", 1.0, 9.0), ("near", 1.0, 1.0), ("far", 8.0, 8.0)):
        np.save(tmp_path / f"{name}.npy", np.full((20, 20), z, np.float32))
        M = np.eye(4)
        M[2, 3] = d                                            # looks along -z from so far away at the origin
        F.append(dict(file_path=f"{name}.png", depth_file_path=f"{name}.npy", w=20, h=20, fl_x=20.0, fl_y=20.0, cx=10.0, cy=10.0, M=M))
    B = tool.Blocks(np.zeros((1, 3), np.float32))
    cut = lambda F: bool(tool.hangs(*tool.votes(B, F, (tmp_path, 1.0, 1280), 0.05), 3, 4)[0])  # noqa: E731
    assert not cut(F[:4]) and cut([*F[:3], F[4]])


def test_what_is_far_from_every_camera_stays(plain, capsys):
    """Far away the pictures know the distance badly, and the sky and the backdrop stand there: only what is near to a camera is cut."""
    d, part = plain
    assert run(d, "--margin", "0.05", "--reach", "0.3", out="reach.ply") == 0
    said, k = capsys.readouterr().out, stays(d, "reach.ply")
    reach = float(said.split("no camera is within ")[1].split()[0])
    z = [sw.shoot(*at, boxes=(sw.POLE,))[1] for at in RING]
    assert reach == pytest.approx(0.3 * np.median([np.median(a) for a in z]), rel=0.03)
    X = np.stack([records(d / "good.ply")[c] for c in "xyz"], 1)[part["air"]]
    far = np.min([np.linalg.norm(X - at[:3], axis=1) for at in RING], 0) - reach
    assert (far > 0.02).sum() > 30 and k[part["air"]][far > 0.02].all()
    assert (far < -0.02).sum() > 30 and k[part["air"]][far < -0.02].mean() < 0.05


def test_the_margin_comes_from_the_pictures(tmp_path, capsys):
    """Pictures that are each off by up to 6 % look through true walls at a small margin; the program sees that and takes a wider one."""
    off = np.random.default_rng(1).permutation(np.linspace(-0.06, 0.06, len(RING)))
    part = world(tmp_path, change=lambda i, z, at: z * (1 + off[i]))
    assert run(tmp_path) == 0
    said, k = capsys.readouterr().out, says(stays(tmp_path), part)
    margin = int(said.split("\nmargin ")[1].split("%")[0])
    row = {int(m[:-1]): float(s[:-1]) for m, s in zip(*(said.split(f"  {w} ")[1].splitlines()[0].split() for w in ("margin", "pairs ")))}
    assert margin >= 7 and row[margin] <= 2.5 < min(s for m, s in row.items() if m < margin)
    assert k["walls"] > 0.995 and k["floor"] > 0.995 and k["air"] < 0.02
    world(tmp_path / "quarrel", change=lambda i, z, at: z * (1 + 6 * off[i]))
    assert run(tmp_path / "quarrel", "--force") == 1 and "do not agree" in capsys.readouterr().out and not (tmp_path / "quarrel" / "cut.ply").exists()


def test_blocks_change_nothing(plain, monkeypatch):
    """Whole blocks out of view are not asked; the votes are the same as when every splat is asked."""
    d, _ = plain
    r = records(d / "good.ply")
    X = np.stack([r[c] for c in "xyz"], 1)
    X[7] = np.nan
    F, where = tool.io.frames_of(d / "scene"), (d / "scene", 0.0025, 1280)
    monkeypatch.setattr(tool, "BLOCK", 100)
    B = tool.Blocks(X)
    assert np.array_equal(np.sort(B.order), np.arange(len(X))) and len(B.ends) > 100
    got = tool.votes(B, F, where, 0.05)
    assert np.mean([len(B.not_hidden(tool.Look(f, *where), 0.05)) for f in F]) < 0.6 * len(B.ends)
    monkeypatch.setattr(tool.Blocks, "not_hidden", lambda self, L, m: self.ends)
    assert all(np.array_equal(a, b) for a, b in zip(got, tool.votes(B, F, where, 0.05)))
    assert sum(a[7] for a in got) == 0 and got[0].max() >= 5


def test_several_processes_count_the_same(plain, monkeypatch):
    """A large scene is shared among processes; here a small one is, with the program loaded under its own name so that they find it."""
    d, _ = plain
    import cut_by_depth as big
    monkeypatch.setattr(big, "MANY", 0)
    X, F, where = np.stack([records(d / "good.ply")[c] for c in "xyz"], 1), big.io.frames_of(d / "scene"), (d / "scene", 0.0025, 1280)
    B = big.Blocks(X)
    many, one = (big.votes(B, F, where, 0.05, workers=n) for n in (2, 1))
    assert np.array_equal(many[0], one[0]) and all(np.allclose(a, b, rtol=1e-5) for a, b in zip(many[1:], one[1:])) and one[2].max() > 0


def test_every_field_stays_and_dry_writes_nothing(plain, capsys):
    d, _ = plain
    r = records(d / "good.ply")
    extra = np.zeros(len(r), [("nx", "<f4"), *r.dtype.descr, ("own", "<f4")])
    for n in r.dtype.names:
        extra[n] = r[n]
    extra["own"] = np.arange(len(r))
    props = "".join(f"property float {n}\n" for n in extra.dtype.names)
    (d / "odd.ply").write_bytes(f"ply\nformat binary_little_endian 1.0\nelement vertex {len(r)}\n{props}end_header\n".encode() + extra.tobytes())
    assert run(d, "--margin", "0.05", "--dry", ply="odd.ply", out="odd_cut.ply") == 0
    assert not (d / "odd_cut.ply").exists() and "nothing written" in capsys.readouterr().out
    assert run(d, "--margin", "0.05", ply="odd.ply", out="odd_cut.ply") == 0
    got = records(d / "odd_cut.ply")
    assert got.dtype == extra.dtype and 0 < len(got) < len(r) and (np.diff(got["own"]) > 0).all()
    assert (got == extra[got["own"].astype(int)]).all()


def test_clear_errors(plain, capsys):
    d, _ = plain
    for args, word in (([], "nothing to do"), (["--out", str(d / "good.ply")], "must not be the scene"), (["--dry", "--margin", "wide"], "give auto"),
                       (["--dry", "--margin", "5"], "between 0 and 1"), (["--dry", "--witnesses", "0"], "at least 1"), (["--dry", "--reach", "0"], "above 0")):
        with pytest.raises(SystemExit) as e:
            tool.main([str(d / "good.ply"), "--scene", str(d / "scene"), *args])
        assert e.value.code == 2 and word in capsys.readouterr().err
