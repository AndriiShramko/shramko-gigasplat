"""scripts/scene/cut_floaters.py on a made-up room of splats: scraps in the air go; walls, a thin pole, everything the judge cannot see
and a post that the frames show and the judge lacks stay."""
import json
import shutil

import numpy as np
import pytest
from PIL import Image

import scene_worlds as sw
from gigasplat.geometry.ply import read_header, read_ply, write_ply
from gigasplat.geometry.splats import Splats

tool = sw.tool("cut_floaters")
RING = [(2.5 * np.sin(t), 1.6, 2.5 * np.cos(t), np.degrees(-t) + turn) for t in np.linspace(0, 2 * np.pi, 8, endpoint=False) for turn in (0, 60)]
OPEN = 2.0                                                     # the judge has no wall at x = -6 beyond this z: nothing is known there
POST = (np.array([-0.15, 0.0, 1.3]), np.array([0.15, 4.0, 1.6]), (40, 40, 230))             # the frames show it, the judge does not have it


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


def pole(rng, n=2500, box=sw.POLE):
    return rng.uniform(box[0], box[1], (n, 3)), np.full((n, 3), 0.025)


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


@pytest.fixture(scope="module")
def post(world):
    """The same room with a post in it: every frame shows it, the scene has it, the judge does not."""
    d, part = world
    s, (x, r) = read_ply(d / "scene.ply"), pole(np.random.default_rng(6), 4000, POST)
    p = splats([(x, r)], 0.9)
    p = Splats(*(np.concatenate([getattr(s, k), getattr(p, k)]) for k in ("pos", "log_scale", "quat", "logit_opacity", "f_dc", "f_rest")))
    write_ply(d / "post.ply", p)
    sw.posed_scene(d / "with_post", [(at, (sw.POLE, POST)) for at in RING])
    return d, {**part, "post": slice(len(s.pos), len(p.pos))}


def cut(d, *more, scene="scene.ply", judge="judge.ply", out="cut.ply", frames="scene"):
    code = tool.main([str(d / scene), "--judge", str(d / judge), "--scene", str(d / frames), "--width", "160", "--out", str(d / out), *more])
    return code, (d / out)


def kept(d, out, scene="scene.ply"):
    """Which splats of the scene are still there (the order is kept)."""
    left = {x.tobytes() for x in read_ply(out).pos}
    return np.array([x.tobytes() in left for x in read_ply(d / scene).pos])


def shares(said):
    """What --measure printed: percent of the colour in the air before and after the cut."""
    return tuple(float(said.split(f"{w} the cut: ")[1].split("%")[0]) for w in ("before", "after"))


def test_scraps_go_and_a_thin_pole_stays(world, capsys):
    d, part = world
    code, out = cut(d, "--measure")
    assert code == 0
    k = kept(d, out)
    assert k[part["scraps"]].mean() < 0.03, "scraps in free air are cut"
    assert k[part["pole"]].mean() > 0.99, "the pole of 12 cm, which the judge has too, stays"
    assert k[part["walls"]].mean() > 0.995
    said = capsys.readouterr().out
    before, after = shares(said)
    assert before > 1.0 and after < 0.25 * before
    assert "--init-ply" in said and "--means-lr 0 --means-lr-final 0 --noise-lr 0 --noise-lr-final 0 --refine-start-iter 999999 --floater-suppression strong --num-iterations 1200" in said


def test_what_the_frames_show_and_the_judge_lacks_stays(post, capsys):
    d, part = post
    code, out = cut(d, "--measure", scene="post.ply", out="post_kept.ply", frames="with_post")
    said = capsys.readouterr().out
    k = kept(d, out, "post.ply")
    assert code == 0 and "the frames show them, the judge does not" in said
    assert k[part["post"]].mean() > 0.99, "every frame shows the post"
    assert k[part["scraps"]].mean() < 0.03, "no frame shows the scraps"
    assert k[part["pole"]].mean() > 0.99 and k[part["walls"]].mean() > 0.995
    before, after = shares(said)

    code, out = cut(d, "--measure", "--judge-alone", "--most", "1", scene="post.ply", out="post_gone.ply", frames="with_post")
    said = capsys.readouterr().out
    k = kept(d, out, "post.ply")
    assert code == 0 and "the frames show them" not in said
    assert k[part["post"]].mean() < 0.4, "a judge without the post takes most of it away; near floor and ceiling it has no clear word"
    assert k[part["scraps"]].mean() < 0.03
    alone = shares(said)[0]
    assert after < 0.25 * before and before < 0.7 * alone, "the post is not counted as rubbish when the frames confirm it"


def test_a_scene_without_depth_is_cut_by_the_judge_alone(post, capsys):
    d, part = post
    top = json.loads((d / "with_post" / "transforms.json").read_text(encoding="utf-8"))
    (d / "no_depth").mkdir()
    for f in top["frames"]:
        del f["depth_file_path"]
    (d / "no_depth" / "transforms.json").write_text(json.dumps(top), encoding="utf-8")
    code, out = cut(d, "--most", "1", scene="post.ply", out="no_depth.ply", frames="no_depth")
    k = kept(d, out, "post.ply")
    assert code == 0 and "no frame of this folder has a depth file" in capsys.readouterr().out
    assert k[part["scraps"]].mean() < 0.03 and k[part["pole"]].mean() > 0.99 and k[part["post"]].mean() < 0.4


def test_black_in_the_mask_has_no_word(post):
    """The post is black in every mask: then no frame speaks for it."""
    d, part = post
    shutil.copytree(d / "with_post", d / "masked")
    top = json.loads((d / "masked" / "transforms.json").read_text(encoding="utf-8"))
    (d / "masked" / "masks").mkdir()
    for f in top["frames"]:
        f["mask_path"] = f["file_path"].replace("images", "masks")
        rgb = np.asarray(Image.open(d / "masked" / f["file_path"]))
        black = Image.fromarray(((rgb != np.array(POST[2])).any(-1) * 255).astype(np.uint8))
        black.resize((2 * sw.W, 2 * sw.H), Image.NEAREST).save(d / "masked" / f["mask_path"])       # a mask may be larger than the depth
    (d / "masked" / "transforms.json").write_text(json.dumps(top), encoding="utf-8")
    code, out = cut(d, "--most", "1", scene="post.ply", out="masked.ply", frames="masked")
    k = kept(d, out, "post.ply")
    assert code == 0 and k[part["post"]].mean() < 0.4 and k[part["walls"]].mean() > 0.995
    (d / "masked" / top["frames"][3]["mask_path"]).unlink()
    with pytest.raises(SystemExit) as e:
        cut(d, scene="post.ply", out="x.ply", frames="masked")
    assert e.value.code == 2


def test_a_wrong_step_of_the_depth_is_noticed(post, capsys):
    """Depth in the wrong unit would protect nothing: that must not pass in silence. views.json names the right step."""
    d, part = post
    code, out = cut(d, "--depth-step", "0.001", "--most", "1", scene="post.ply", out="wrong.ply", frames="with_post")
    assert code == 1 and not out.exists() and "--depth-step" in capsys.readouterr().out
    sw.posed_scene(d / "millimetres", [(at, (sw.POLE, POST)) for at in RING], step=0.001)
    (d / "millimetres" / "views.json").write_text(json.dumps({"depth_step": 0.001, "frames": []}), encoding="utf-8")
    code, out = cut(d, scene="post.ply", out="right.ply", frames="millimetres")
    assert code == 0 and kept(d, out, "post.ply")[part["post"]].mean() > 0.99


def test_a_frame_that_is_in_twice_has_one_voice(post):
    d, _ = post
    top = json.loads((d / "with_post" / "transforms.json").read_text(encoding="utf-8"))
    again = {**top["frames"][0], "depth_file_path": "depths/again.png"}
    shutil.copyfile(d / "with_post" / "depths/000.png", d / "with_post" / "depths/again.png")
    frames = [{**f, "M": np.array(f["transform_matrix"])} for f in (*top["frames"], again, {**again, "depth_file_path": "depths/none.png"})]
    assert [f["depth_file_path"] for f in tool.with_depth(d / "with_post", frames)] == [f["depth_file_path"] for f in top["frames"]]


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


def test_the_pictures_alone_cut_the_scraps_and_leave_the_walls(world, tmp_path):
    """No cleaner scene at hand: the depth of the pictures is judge enough. (The scraps close to the far wall stay: too near to it to be called free air.)"""
    d, part = world
    assert tool.main([str(d / "scene.ply"), "--scene", str(d / "scene"), "--out", str(tmp_path / "cut.ply")]) == 0
    here, left = read_ply(d / "scene.ply").pos, {x.tobytes() for x in read_ply(tmp_path / "cut.ply").pos}
    stays = np.array([x.tobytes() in left for x in here])
    assert stays[part["scraps"]].mean() < 0.05
    assert stays[part["walls"]].mean() > 0.97
    assert stays[part["pole"]].mean() < 0.5                                # no picture of this room shows the pole, so it is rubbish like the scraps


def test_what_hangs_before_the_sky_goes_with_the_marks(tmp_path):
    """A mast before the open sky: the pictures have no depth there, only the marks know that the scraps beside the mast hang before nothing."""
    scene, marks, rng = tmp_path / "scene", tmp_path / "marks", np.random.default_rng(3)
    F = sw.posed_scene(scene, [(s, ()) for s in RING])
    marks.mkdir()
    mast = np.stack([np.full(400, 0.0), rng.uniform(0.6, 2.6, 400), np.full(400, 0.0)], 1) + rng.normal(0, 0.01, (400, 3))
    scraps = rng.uniform((-0.6, 1.0, -0.6), (0.6, 2.4, 0.6), (400, 3))
    scraps = scraps[np.hypot(scraps[:, 0], scraps[:, 2]) > 0.3]
    for i, f in enumerate(F):
        w, h, M = int(f["w"]), int(f["h"]), np.array(f["transform_matrix"])
        u, v, z = tool.io.project(mast, [f["fl_x"], f["fl_y"], f["cx"], f["cy"]], M)
        depth, sky = np.zeros((h, w)), np.full((h, w), 255, np.uint8)
        for a, b, c in zip(u.astype(int), v.astype(int), z):
            if c > 0 and 2 <= a < w - 2 and 2 <= b < h - 2:
                depth[b - 2:b + 3, a - 2:a + 3], sky[b - 2:b + 3, a - 2:a + 3] = c, 0
        Image.fromarray(np.round(depth / 0.0025).astype(np.uint16)).save(scene / f["depth_file_path"])
        Image.fromarray(sky).save(marks / f"{i:03d}.png")
    (scene / "views.json").write_text(json.dumps({"depth_step": 0.0025, "frames": [{"file": f["file_path"], "request": 1} for f in F]}), encoding="utf-8")
    write_ply(tmp_path / "s.ply", splats([(mast, np.full((len(mast), 3), 0.02)), (scraps, np.full((len(scraps), 3), 0.02))], 0.9))
    base = [str(tmp_path / "s.ply"), "--scene", str(scene), "--force", "--out"]
    for name, more in (("sky", ["--sky", str(marks)]), ("ring", ["--outline", "1", "--around", "0", "1.6", "0", "1.5"])):
        assert tool.main(base + [str(tmp_path / f"{name}.ply")] + more) == 0
        left = {x.tobytes() for x in read_ply(tmp_path / f"{name}.ply").pos}
        stays = np.array([x.tobytes() in left for x in read_ply(tmp_path / "s.ply").pos])
        assert stays[:400].mean() > 0.97 and stays[400:].mean() < 0.05, name
