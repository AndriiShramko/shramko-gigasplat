"""One sky for a scene (scripts/scene/sky/) on drawn scenes: two "requests" and a photo look at one night, each with its own stars."""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ndimage = pytest.importorskip("scipy.ndimage")
pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "sky"))
import sky_io  # noqa: E402
import sky_marks  # noqa: E402
import sky_picture  # noqa: E402

W, H, F = 240, 160, 170.0                                      # 70 degrees wide, a pixel is a third of a degree
STAR, WIDE = 0.5, 0.4                                          # light and size (degrees) of a star
OFF = {"photo": 0.0, "a": 0.03, "b": -0.03}                    # the requests differ a little in light


def camera(turn, pitch, at=(0, 0, 0)):
    """Camera to world (right, up, back) in a world where y is up; turn 0 looks along -z, to the right is positive."""
    t, p = math.radians(turn), math.radians(pitch)
    ahead = np.array([math.sin(t) * math.cos(p), math.sin(p), -math.cos(t) * math.cos(p)])
    right = np.array([math.cos(t), 0, math.sin(t)])
    M = np.eye(4)
    M[:3, :3] = np.stack([right, np.cross(right, ahead), -ahead], 1)
    M[:3, 3] = at
    return M


def rays(M):
    v, u = np.mgrid[0:H, 0:W] + 0.5
    d = np.stack([(u - W / 2) / F, -(v - H / 2) / F, -np.ones_like(u)], -1) @ M[:3, :3].T
    return d / np.linalg.norm(d, axis=-1, keepdims=True)


def tone(d):
    """The large picture of the sky that all requests agree about: lighter towards the horizon and on one side. Three colours."""
    a = 0.22 + 0.06 * (1 - d[..., 1]) + 0.04 * d[..., 0]
    return np.stack([a * 0.8, a, a * 1.2], -1)


def some_stars(rng, n=420):
    """Directions over 12 degrees, never nearer to each other than 3 degrees."""
    out = []
    while len(out) < n and rng.random() > 1e-4:
        y, t = rng.uniform(0.2, 0.97), rng.uniform(0, 2 * math.pi)
        d = np.array([math.sqrt(1 - y * y) * math.sin(t), y, -math.sqrt(1 - y * y) * math.cos(t)])
        if not out or (np.array(out) @ d).max() < math.cos(math.radians(3)):
            out.append(d)
    return np.array(out)


def write(folder, views, paint):
    """A scene folder and its marks. ``views``: (name, camera, request, is it a photo); ``paint(d, request)`` -> (colours, is it sky)."""
    (folder / "images").mkdir(parents=True)
    (folder / "marks").mkdir()
    frames, notes = [], []
    for name, M, request, walk in views:
        rgb, mark = paint(rays(M), request)
        Image.fromarray((rgb.clip(0, 1) * 255 + 0.5).astype(np.uint8)).save(folder / "images" / f"{name}.png")
        Image.fromarray((mark * 255).astype(np.uint8)).save(folder / "marks" / f"{name}.png")
        frames.append(dict(file_path=f"images/{name}.png", transform_matrix=M.tolist(), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2))
        notes.append(dict(file=f"images/{name}.png", walk=walk, **({} if walk else {"request": request})))
    (folder / "transforms.json").write_text(json.dumps(dict(frames=frames)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(frames=notes)), encoding="utf-8")
    return folder


def ground(rgb, sky):
    return np.where(sky[..., None], rgb, np.array([0.2, 0.25, 0.1]))


@pytest.fixture(scope="module")
def night(tmp_path_factory):
    rng = np.random.default_rng(3)
    stars = {k: some_stars(rng) for k in OFF}

    def paint(d, request):
        near = np.degrees(np.arccos((d.reshape(-1, 3) @ stars[request].T).max(1).clip(-1, 1))).reshape(H, W)
        sky = d[..., 1] > 0
        return ground(tone(d) + OFF[request] + STAR * np.exp(-(near / WIDE) ** 2 / 2)[..., None], sky), sky

    views = [("photo", camera(0, 15), "photo", True)]
    for request, start in (("a", 0), ("b", 25)):
        views += [(f"{request}{i}{p}", camera(start + 45 * i, p, (0.1 * i, 0, 0)), request, False) for i in range(8) for p in (15, 45)]
    return write(tmp_path_factory.mktemp("night"), views, paint), stars


def test_dark_corners_and_haze_of_single_pictures_make_no_borders(night, tmp_path, capsys):
    """A generator gives every picture its own haze and dark corners. They must not show as patches in the sky."""
    folder, _ = night
    rng = np.random.default_rng(5)
    hazy = tmp_path / "hazy"
    (hazy / "images").mkdir(parents=True)
    for name in ("transforms.json", "views.json"):
        (hazy / name).write_bytes((folder / name).read_bytes())
    v, u = np.mgrid[0:H, 0:W] + 0.5
    corner = 1 - 0.35 * (((u - W / 2) / (W / 2)) ** 2 + ((v - H / 2) / (H / 2)) ** 2)[..., None] / 2
    for f in (folder / "images").iterdir():
        x = np.asarray(Image.open(f), np.float32) * corner + rng.uniform(-12, 12, 3)
        Image.fromarray((x + 0.5).clip(0, 255).astype(np.uint8)).save(hazy / "images" / f.name)
    assert sky_picture.main([str(hazy), "--marks", str(folder / "marks"), "--out", str(tmp_path / "sky.png")]) == 0
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("where one piece ends"))
    real, real10, none, none10 = [float(x) for x in re.findall(r"\d+\.\d", line)]
    assert real < none + 1.0 and real10 < none10 + 2.0, line


def test_sky_between_leaves_gives_no_drawing():
    """A gap of 2 degrees between leaves is left out, a window of 12 degrees keeps its whole width, also high up where a degree is many columns."""
    import torch
    w = sky_io.WHOLE
    turn = (np.arange(w) + 0.5) * 360 / w
    lat = sky_io.heights(w, sky_io.rows(w), "cpu").numpy()
    for up in (20, 60):
        c = np.zeros((1, len(lat), w), np.float32)
        wide = np.cos(np.radians(up))
        c[0, :, np.abs(turn - 100) * wide < 1] = 1
        c[0, :, np.abs(turn - 250) * wide < 6] = 1
        row = int(np.argmin(np.abs(lat - up)))
        out = sky_picture.open_sky(torch.tensor(c), sky_picture.GAP)[0, row].numpy()
        assert out[np.abs(turn - 100) * wide < 1].max() == 0
        assert out[np.abs(turn - 250) * wide < 6].mean() > 0.9


def round_picture(path):
    x = np.asarray(Image.open(path), np.float32) / 255
    assert x.shape[1] == 2 * x.shape[0]
    return x


def place(x, d):
    """Row and column of a world direction in a round picture whose middle looks along -z."""
    d = np.asarray(d)
    return ((90 - np.degrees(np.arcsin(d[..., 1]))) / 180 * x.shape[0] - 0.5,
            ((np.degrees(np.arctan2(d[..., 0], -d[..., 2])) / 360 + 0.5) * x.shape[1] - 0.5))


def test_a_star_comes_from_one_source_and_the_tone_from_all(night, tmp_path, capsys):
    folder, stars = night
    out = tmp_path / "sky.png"
    assert sky_picture.main([str(folder), "--marks", str(folder / "marks"), "--out", str(out)]) == 0
    assert "photo photo" in capsys.readouterr().out.split("the drawing comes from: ")[1].split(",")[0]          # the own photo gives its drawing first
    x = round_picture(out)
    h, w = x.shape[:2]
    lat = 90 - (np.arange(h) + 0.5) * 180 / h
    turn = np.radians(((np.arange(w) + 0.5) / w - 0.5) * 360)
    d = np.stack([np.cos(np.radians(lat))[:, None] * np.sin(turn), np.repeat(np.sin(np.radians(lat))[:, None], w, 1), -np.cos(np.radians(lat))[:, None] * np.cos(turn)], -1)
    over = (x - tone(d)).mean(-1)

    # The tone: between the stars it is the mean of the three sources, whose light is 0.03 more, 0.03 less and the same.
    everyone = np.concatenate(list(stars.values()))
    rows, columns = slice(int(h * 32 / 180), int(h * 72 / 180), 7), slice(0, w, 7)                         # 18 to 58 degrees up
    far = (d[rows, columns] @ everyone.T).max(-1) < math.cos(math.radians(2))
    assert abs(np.median(over[rows, columns][far])) < 0.02
    assert np.percentile(np.abs(over[rows, columns][far]), 95) < 0.04

    # The stars: every light of the picture is a star of one source with nearly its full light, and where one source draws, the others are silent.
    r, c = np.nonzero((over == ndimage.maximum_filter(over, 9, mode="wrap")) & (over > 0.12))
    good = (lat[r] > 18) & (lat[r] < 55)
    r, c = r[good], c[good]
    assert len(r) > 150
    nearest = {k: np.degrees(np.arccos((d[r, c] @ s.T).max(1).clip(-1, 1))) for k, s in stars.items()}
    apart = np.min(list(nearest.values()), 0)
    assert np.mean(apart < 0.5) > 0.97
    assert np.mean(over[r, c][apart < 0.5] > 0.75 * STAR) > 0.95
    who = np.array(list(stars))[np.argmin(list(nearest.values()), 0)]
    middle = np.degrees(np.arccos(d[r, c] @ camera(0, 25)[:3, :3] @ [0, 0, -1])) < 12                      # well inside the own photo
    assert middle.sum() >= 5 and set(who[middle]) == {"photo"}
    shown = 0
    for k, s in stars.items():
        a, b = (np.round(v).astype(int) for v in place(x, s))
        up = np.degrees(np.arcsin(s[:, 1]))
        shown += ((over[a.clip(0, h - 1), b % w] > 0.6 * STAR) & (up > 18) & (up < 55)).sum()
    assert 0.8 < shown / (np.mean([((s[:, 1] > math.sin(math.radians(18))) & (s[:, 1] < math.sin(math.radians(55)))).sum() for s in stars.values()])) < 1.2


def test_the_top_of_the_sky_is_not_empty(night, tmp_path):
    folder, _ = night
    out = tmp_path / "sky.png"
    sky_picture.main([str(folder), "--marks", str(folder / "marks"), "--out", str(out)])
    x = round_picture(out)
    top = x[: int(len(x) * 8 / 180)]                           # over 82 degrees nobody looked: the cameras end at 70
    assert top.max() > np.median(top) + 0.2 and abs(np.median(top[..., 1]) - 0.22) < 0.05
    low = x[int(len(x) * 88 / 180): int(len(x) * 90 / 180)]    # at the horizon only the tone
    assert (low.max((0, 1)) - low.min((0, 1))).max() < 0.15


def drawn_view(day):
    """One picture: a sky with a dark twig, and by night stars and a moon that is a hole in the mark, by day white clouds."""
    rgb = np.repeat(np.array([[[0.25, 0.5, 0.9]]]) if day else np.array([[[0.16, 0.2, 0.26]]]), H, 0).repeat(W, 1)
    v, u = np.mgrid[0:H, 0:W]
    mark = np.full((H, W), 0.6)                                # a careful network
    if day:
        cloud = np.exp(-(((u - 90) / 40) ** 2 + ((v - 50) / 14) ** 2)) + np.exp(-(((u - 170) / 30) ** 2 + ((v - 60) / 12) ** 2))
        rgb += (0.95 - rgb) * cloud.clip(0, 1)[..., None]
    else:
        for a, b in ((30, 30), (60, 200), (90, 120)):
            rgb[a:a + 2, b:b + 2] = 0.95
        moon = (v - 40) ** 2 + (u - 60) ** 2 < 9
        rgb[moon], mark[moon] = 0.9, 0.1
    twig = np.abs(v - (20 + 0.4 * u)) < 1
    rgb[twig] *= 0.3
    mark[110:], rgb[110:] = 0, 0.12
    return (rgb * 255).astype(np.uint8), mark, twig


@pytest.mark.parametrize("day", [False, True])
def test_a_twig_goes_and_the_lights_and_clouds_stay(day):
    rgb, mark, twig = drawn_view(day)
    even_mark = (mark / sky_marks.strength(mark)).clip(0, 1)
    new, _, _ = sky_marks.better(rgb, even_mark, F * math.pi / 180)
    assert new[:106][twig[:106]].max() < 0.3
    near = ndimage.binary_dilation(twig, iterations=3)
    clear = ~near[:106]
    assert new[:106][clear].min() > 0.95                       # clouds, the blue between them, stars and the moon
    assert new[112:].max() == 0


@pytest.mark.parametrize("colour", [(0.42, 0.45, 0.42), (0.30, 0.16, 0.14)])
def test_a_lit_mast_goes_and_a_cloud_as_light_as_it_stays(colour):
    """Lighter than the sky, or as light but of another colour: the network only doubts it a little, and it stands on the ground."""
    v, u = np.mgrid[0:H, 0:W]
    rgb = np.full((H, W, 3), (0.08, 0.16, 0.26))
    mark = np.ones((H, W))
    mast = (np.abs(u - 80) < 2) & (v >= 30) & (v < 112)
    cloud = ((v - 40) / 5) ** 2 + ((u - 170) / 16) ** 2 < 1        # the network doubts it as much, but nothing holds it
    for thing in (mast, cloud):
        rgb[thing], mark[thing] = colour, 0.85
    star = np.zeros((H, W), bool)
    star[20:22, 120:122] = True
    rgb[star] = 0.95
    mark[110:], rgb[110:] = 0, 0.12
    new, _, _ = sky_marks.better((rgb * 255).astype(np.uint8), mark, F * math.pi / 180)
    assert new[:108][mast[:108]].max() < 0.3
    assert new[star].min() > 0.95 and new[cloud].min() > 0.8
    assert new[:106][~ndimage.binary_dilation(mast | cloud, iterations=3)[:106]].min() > 0.95


def test_marks_as_a_command(night, tmp_path, capsys):
    folder, _ = night
    out = tmp_path / "sky2"
    assert sky_marks.main([str(folder), "--marks", str(folder / "marks"), "--out", str(out), "--sheet", str(tmp_path / "look.jpg")]) == 0
    assert "33 pictures with sky" in capsys.readouterr().out
    assert len(list(out.glob("*.png"))) == 33 and (tmp_path / "look.jpg").is_file()
    before, after = (np.asarray(Image.open(p / "a015.png"), float) / 255 for p in (folder / "marks", out))
    assert abs(before - after).mean() < 0.01                   # nothing hangs in this sky, so nothing is taken


@pytest.fixture()
def room(tmp_path):
    return write(tmp_path / "room", [(f"v{i}", camera(40 * i, 0), 1, i == 0) for i in range(3)], lambda d, r: (np.full((H, W, 3), 0.4), np.zeros((H, W))))


@pytest.mark.parametrize("script", ["sky_marks", "sky_picture"])
def test_a_scene_without_sky_ends_with_one_clear_line(room, tmp_path, capsys, script):
    with pytest.raises(SystemExit) as e:
        {"sky_marks": sky_marks, "sky_picture": sky_picture}[script].main([str(room), "--marks", str(room / "marks"), "--out", str(tmp_path / "out")])
    assert e.value.code == 2
    said = capsys.readouterr().err.strip().splitlines()
    assert len(said) == 1 and "sky" in said[0]


def test_up_is_found_when_z_is_up():
    """The round picture must not depend on which axis of the scene is up."""
    turn = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])                            # y up -> z up
    frames = [dict(file_path=f"{i}.png", M=turn @ camera(50 * i, 10), w=W, h=H, fl_x=F, fl_y=F, cx=W / 2, cy=H / 2, walk=i == 0) for i in range(5)]
    A = sky_io.level(Path("."), frames)["A"]
    assert np.allclose(A[2], [0, 0, 1], atol=1e-6) and np.allclose(A[0], [0, 1, 0], atol=1e-6) and np.allclose(A[1], [-1, 0, 0], atol=1e-6)


def test_how_far_the_sky_stands(capsys):
    import sky_splats
    assert sky_splats.radius_for(dict(walk=0.5, far=4)) == 100                   # a room
    assert sky_splats.radius_for(dict(walk=30, far=60)) == 2000                  # a wood: not more, or a viewer leaves the sky out
    assert sky_splats.radius_for(dict(walk=0, far=0)) == 2000                    # nothing known
    assert sky_splats.radius_for(dict(walk=30, far=60), 700) == 700
    assert sky_splats.radius_for(dict(walk=900, far=4000)) == 6000 and "far limit" in capsys.readouterr().out         # never inside the scene


# --- on the graphics card ------------------------------------------------------------------------------------------

@pytest.fixture
def card():
    pytest.importorskip("gsplat", reason="gsplat is not installed; sky_splats.py and put_sky.py need it and an NVIDIA card")
    import torch
    if not torch.cuda.is_available():
        pytest.skip("torch finds no NVIDIA card; sky_splats.py and put_sky.py need one")
    yield
    torch.cuda.empty_cache()                                   # the card is shared with other programs


def test_the_old_sky_goes_and_the_ground_stays(night, tmp_path, card):
    import put_sky
    import sky_splats
    from gigasplat.geometry.ply import read_ply, write_ply
    from gigasplat.geometry.splats import Splats
    folder, _ = night
    marks = ["--marks", str(folder / "marks")]
    assert sky_picture.main([str(folder), *marks, "--out", str(tmp_path / "sky.png")]) == 0
    assert sky_splats.main([str(tmp_path / "sky.png"), "--scene", str(folder), "--out", str(tmp_path / "sky.ply"), "--n", "60000", "--steps", "300", "--radius", "500"]) == 0
    sheet = np.asarray(Image.open(tmp_path / "sky.jpg"), float) / 255
    assert np.abs(sheet[:, :900] - sheet[:, 900:]).mean() < 0.03
    far = np.linalg.norm(read_ply(tmp_path / "sky.ply").pos - [0.33, 0, 0], axis=1)
    assert 495 < far.min() and far.max() < 530

    rng = np.random.default_rng(0)                             # a trained scene: ground under the cameras, and grey scraps of an old sky in the air
    g = np.stack(np.meshgrid(np.arange(-30, 30, 0.25), np.arange(-30, 30, 0.25)), -1).reshape(-1, 2)
    d = rng.normal(size=(60_000, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    d = d[d[:, 1] > 0.17]
    pos = np.concatenate([np.stack([g[:, 0], np.full(len(g), -1.0), g[:, 1]], 1), d * rng.uniform(5, 30, (len(d), 1))]).astype(np.float32)
    thing = np.arange(len(pos)) < len(g)
    rgb = np.where(thing[:, None], [0.2, 0.25, 0.1], [0.45, 0.45, 0.45])
    size = np.where(thing[:, None], np.log([0.2, 0.02, 0.2]), np.log(0.3)).astype(np.float32)
    old = Splats(pos, size, np.tile(np.array([[1, 0, 0, 0]], np.float32), (len(pos), 1)), np.where(thing, 3.0, 0.0).astype(np.float32),
                 ((rgb - 0.5) / 0.28209479).astype(np.float32), np.zeros((len(pos), 9), np.float32), 1)
    write_ply(tmp_path / "scene.ply", old)
    out = tmp_path / "new.ply"
    assert put_sky.main([str(folder), str(tmp_path / "scene.ply"), str(tmp_path / "sky.ply"), *marks, "--out", str(out), "--steps", "60"]) == 0
    new = read_ply(out)
    near = np.linalg.norm(new.pos, axis=1) < 100
    assert new.sh_degree == 1 and (~near).sum() == len(far)
    assert (near & (new.pos[:, 1] > 0)).sum() < 0.05 * len(d)
    assert (near & (new.pos[:, 1] < 0)).sum() > 0.95 * len(g)
