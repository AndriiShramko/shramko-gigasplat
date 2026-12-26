"""scripts/scene/things knows no scene by heart: a room, one thing, a street and a garden, each also turned, moved and made 25 times larger.

The worlds are drawn by code as in test_growth_kinds.py and go through the commands themselves: things found, pictures of another drawing told apart, rings
closed, the odd drawing closed before the training, one thing scored. That part needs an NVIDIA card, torch and gsplat and is skipped without them; the
first tests need numpy alone.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pytest
from PIL import Image

import test_growth_kinds as drawn
from scene_worlds import POLE, ROOT, posed_scene, shoot, tool
from test_growth_kinds import MOVE, SIZE, STEP, TURN, Drawn, box, card, read, tube, wall  # noqa: F401  (card is the fixture)

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "things"))
import one_drawing  # noqa: E402
import shapes  # noqa: E402

# --- without a graphics card -------------------------------------------------------------------------------------------


def test_things_walls_and_floor_in_a_grid():
    """A room of cubes: the floor, the ceiling and four walls are no things; a column, a table and an arch are, and the arch is one thing with both its legs."""
    on = np.zeros((104, 84, 56), bool)
    on[2:102, 2:82, 2], on[2:102, 2:82, 52] = True, True
    on[2, 2:82, 2:53], on[101, 2:82, 2:53], on[2:102, 2, 2:53], on[2:102, 81, 2:53] = True, True, True, True
    on[20:26, 20:26, 3:50] = True                              # column
    on[70:86, 14:26, 3:18] = True                              # table
    on[40:46, 56:62, 3:30], on[62:68, 56:62, 3:30], on[40:68, 56:62, 24:30] = True, True, True      # arch
    floor, part = shapes.parts(on)
    assert np.abs(floor - 2).max() < 0.5
    names = [part[20:26, 20:26, 20].max(), part[70:86, 14:26, 10].max(), part[40:46, 56:62, 15].max()]
    assert len({*names, 0}) == 4 and part[62:68, 56:62, 15].max() == names[2] == part[50:58, 56:62, 27].max(), "column, table and arch are three things, the arch is one"
    assert set(np.unique(part)) == {0, *names} and not part[:, :, :4].any() and not part[2].any() and not part[:, 81].any()
    assert shapes.ends_of_a_strip(np.argwhere(on[2:4, 2:40, 3:40])) is not None and shapes.ends_of_a_strip(np.argwhere(on[70:86, 14:26, 3:18])) is None


def test_a_flat_thing_that_stands_alone_is_no_wall():
    """An arch and a hedge on open ground, the tallest things there: the ground goes on behind them, so they get rings. The front of a house has nothing behind it."""
    on = np.zeros((120, 120, 40), bool)
    on[2:118, 2:118, 2] = True
    on[30:34, 40:43, 3:30], on[48:52, 40:43, 3:30], on[30:52, 40:43, 26:30] = True, True, True      # arch, one ring holds it
    on[70:100, 60:62, 3:14] = True                             # hedge
    part = shapes.parts(on)[1]
    names = [part[30:34, 40:43, 15].max(), part[70:100, 60:62, 8].max()]
    assert len({*names, 0}) == 3 and part[48:52, 40:43, 15].max() == names[0]
    on[:, 90:, :] = False
    on[2:118, 88:90, 2:36] = True                              # house fronts along one side: nobody has seen what is behind
    part = shapes.parts(on)[1]
    assert not part[10:110, 88:90, 10:30].any() and len(np.unique(part)) == 3


def test_one_world_leaves_the_other_drawing_out():
    """Six pictures of one tree, four of another one; neighbours share a surface, the front and the back share a few looks at the outline only."""
    who = np.array([0] * 6 + [1] * 4)
    far = np.abs(np.arange(10)[:, None] - np.arange(10))
    yes, no = np.where(who[:, None] == who, 900.0 / (1 + far), 300.0), np.where(who[:, None] == who, 5.0, 150.0)
    take, rate = shapes.one_world(yes, no, [0])
    assert take.tolist() == [True] * 6 + [False] * 4 and rate[6:].min() > shapes.LIMIT
    take, _ = shapes.one_world(yes, no, [8])
    assert take.tolist() == [False] * 6 + [True] * 4


def test_few_looks_are_no_contradiction():
    """A thing far from its ring covers few pixels: pairs of pictures share 25 looks, all of which agree. At the usual bar that says nothing; at the bar for small things it is one drawing."""
    yes, no = np.full((8, 8), 12.5), np.zeros((8, 8))
    assert shapes.one_world(yes, no, [0])[0].sum() == 1
    assert shapes.one_world(yes, no, [0], least=shapes.LEAST // 3)[0].all()


@pytest.mark.parametrize("size", [1.0, SIZE])
def test_rings_of_low_and_tall_things(size):
    """The heights of the rings, storeys for a thing that is too tall for one frame, and nothing that depends on the size of the world."""
    reach, fill = 4.0 * size, (0.733, 0.438)
    assert shapes.storeys(0, 2.2 * size, 1.6 * size, fill, reach) == [(0, 2.2 * size)]
    tall = shapes.storeys(0, 9 * size, 1 * size, fill, reach)
    assert len(tall) == 3 and tall[0][0] == 0 and tall[-1][1] == 9 * size
    d = shapes.stand_off(1.6 * size, 2.2 * size, fill, reach)
    first, above, below = shapes.heights(1.6 * size, 1.1 * size, d)
    assert 0 < first < 20 and [round(e - first) for e in above] == [22, 44] and below == pytest.approx(first - 22) and above[-1] <= shapes.TOP
    assert d / size == pytest.approx(shapes.stand_off(1.6, 2.2, fill, 4.0))
    assert shapes.sides(first) >= shapes.STEP and shapes.sides(60) > shapes.sides(20)
    q = np.array([1.0, 2.0, 3.0])
    for az in range(0, 360, 45):
        p = shapes.on_ring(q, 5, az, 30)
        R = shapes.look_at(p, q)
        assert np.linalg.norm(p - q) == pytest.approx(5) and np.allclose(-R[:, 2], (q - p) / 5) and np.allclose(R.T @ R, np.eye(3)) and R[2, 0] == 0 and R[2, 1] > 0


A_LEVEL = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])       # right, on, up of the room of scene_worlds.py, which has y up and is entered towards -z
ONE = (np.array([-0.5, 0, -0.5]), np.array([0.5, 1.5, 0.5]), (60, 160, 60))
ODD = (np.array([-0.1, 0, -0.5]), np.array([0.9, 2.0, 0.5]), (60, 160, 60))


def test_the_thin_end_of_a_thing_belongs_into_its_frame():
    """A body with a mast: the ring aims so high that the mast is in the picture. A crumb in the air, a pole much taller than the body,
    and an end that fits into the free border of the frame change nothing."""
    body = np.argwhere(np.ones((20, 20, 40), bool))

    def post(high, low=40, x=3):                               # one cube thick and leaning
        return np.array([[x + (h - low) // 4, 5, h] for h in range(low, high)])

    top = float(np.percentile(body[:, 2], 98))
    for more, want in ((post(50), 49), (post(42), top), (post(50, low=44), top), (post(90), top), (np.zeros((0, 3), int), top)):
        assert shapes.tip(np.concatenate([body, more]), 0, top) == want
    fork = np.concatenate([post(46), post(52, 46, 4), post(49, 46, 5)])
    assert shapes.tip(np.concatenate([body, fork]), 0, top) == 51, "the longest prong counts"


@pytest.mark.parametrize("size", [1.0, SIZE])
def test_a_wide_thing_is_not_cut_into_storeys(size):
    """Its width decides how far the camera stands, so four storeys would be four rings of the same pictures. A tall one still is cut."""
    fill = shapes.FILL_W * 0.916, shapes.FILL_H * 0.515
    assert len(shapes.storeys(0, 0.2 * size, 1.5 * size, fill, size)) == 1, "a long table"
    assert len(shapes.storeys(0, 1.2 * size, 1.5 * size, fill, size)) == 2, "a giant with his arm out"
    assert len(shapes.storeys(0, 3.0 * size, 0.4 * size, fill, size)) == 3, "a tower"
    for high in (0.2, 1.2):
        n = shapes.storeys(0, high * size, 1.5 * size, fill, size)
        d = shapes.stand_off(1.5 * size, n[0][1] - n[0][0], fill, size)
        assert (n[0][1] - n[0][0]) / 2 <= d * fill[1], "every storey fits into the picture"


def round_it(a, r=3.0):
    return r * np.sin(np.radians(a)), 1.6, r * np.cos(np.radians(a)), -a, -15


def room_with_two_drawings(folder):
    """The walk and a ring show one box, a second request another one; in its last picture a pole stands before the box."""
    shots = [(round_it(a), (ONE, POLE)) for a in (-10, 10)] + [(round_it(a), (ONE, POLE)) for a in range(0, 360, 30)]
    shots += [(round_it(a), (ODD, POLE)) for a in (15, 105, 285, 180)]
    F = posed_scene(folder, shots)
    request = [0] * 2 + [1] * 12 + [2] * 4
    (folder / "masks").mkdir()
    for i, f in enumerate(F):                                  # the older pictures have outvoted the ring where the box stands
        m = np.full((90, 160), 255, np.uint8)
        m[30:60, 60:100] = 0 if request[i] == 1 else 255
        Image.fromarray(m).save(folder / f"masks/{i:03d}.png")
        f["mask_path"] = f"masks/{i:03d}.png"
    (folder / "transforms.json").write_text(json.dumps(dict(frames=F)), encoding="utf-8")
    (folder / "views.json").write_text(json.dumps(dict(made_by="atlas_to_scene.py", depth_step=STEP, points=100_000,
                                                       frames=[dict(file=f["file_path"], name=f["file_path"], request=q, walk=q == 0) for f, q in zip(F, request)])), encoding="utf-8")
    c, lo = 0.05, np.array([-3.0, -3.0, -0.2])
    x = lo + (np.stack(np.meshgrid(*(np.arange(n) for n in (120, 120, 60)), indexing="ij"), -1) + 0.5) * c
    name = np.zeros(x.shape[:3], np.int16)
    for a, b, _ in (ONE, ODD):
        a, b = np.sort([a @ A_LEVEL, b @ A_LEVEL], 0)
        name[((x > a) & (x < b)).all(-1) & (x[..., 2] > 0.1)] = 1
    (folder / "things").mkdir()
    np.savez(folder / "things/things.npz", name=name, solid=name > 0, floor=np.zeros((120, 120)), lo=lo, cube=c, A=A_LEVEL)
    (folder / "things/things.json").write_text(json.dumps(dict(things=[dict(n=1, at=[0, 0, 0], top=2.0, wide=1.6)], scale=dict(A=A_LEVEL.tolist(), reach=2.0))), encoding="utf-8")
    files = [f["file_path"] for f in F]
    trust = {"1": dict(trusted=files[:13], other=files[14:], ring=[1])}      # picture 13 of the ring saw too little of the thing to be judged
    (folder / "things/trust.json").write_text(json.dumps(trust), encoding="utf-8")
    return shots, request


def masks(folder):
    return [np.asarray(Image.open(folder / f["mask_path"])) > 127 for f in read(folder / "transforms.json")["frames"]]


def test_the_odd_drawing_is_closed(tmp_path):
    shots, request = room_with_two_drawings(tmp_path)
    assert one_drawing.main([str(tmp_path), "--things", str(tmp_path / "things"), "--times", "3"]) == 0
    m = masks(tmp_path)
    for i, (at, boxes) in enumerate(shots):
        thing, behind = (shoot(*at, boxes=b)[1] for b in (boxes, boxes[1:]))
        thing = thing < behind - 0.1                           # the pixels where the box is seen
        assert thing.sum() > 300
        if request[i] != 2:
            assert m[i][thing].mean() > 0.99, "the walk and the ring show their thing, although it was outvoted in the ring"
        if request[i] == 0:
            assert m[i].all()
        if request[i] == 2:
            assert m[i][thing].mean() < 0.01 and 0.4 < m[i].mean() < 0.95, "another drawing is closed as a whole, and no more than that"
    pole = shoot(*shots[-1][0], boxes=(POLE,))[1] < shoot(*shots[-1][0], boxes=())[1] - 0.1
    assert m[17][pole].mean() > 0.99 and pole.sum() > 100, "what stands before the thing stays open"
    # start points: none of the odd box where it sticks out of the right one
    raw = (tmp_path / "points3d.ply").read_bytes()
    p = np.frombuffer(raw[raw.index(b"end_header\n") + 11:], [("p", "<f4", 3), ("c", "u1", 3)])["p"]
    assert len(p) > 10_000 and not ((p > [0.6, 0.2, -0.6]) & (p < [1.0, 2.1, 0.6])).all(1).any()
    assert ((p > [-0.6, 0.2, -0.6]) & (p < [0.55, 1.6, 0.6])).all(1).sum() > 500
    # every picture of the ring is in three times, under names of its own; a second run changes nothing
    t = read(tmp_path / "transforms.json")["frames"]
    assert len(t) == 18 + 2 * 12 == len({f["file_path"] for f in t}) and all((tmp_path / f[k]).is_file() for f in t for k in ("file_path", "depth_file_path", "mask_path"))
    assert one_drawing.main([str(tmp_path), "--things", str(tmp_path / "things"), "--times", "3"]) == 0
    assert read(tmp_path / "transforms.json")["frames"] == t and all((a == b).all() for a, b in zip(m, masks(tmp_path)))
    assert one_drawing.main([str(tmp_path), "--things", str(tmp_path / "things")]) == 0
    assert len(read(tmp_path / "transforms.json")["frames"]) == 18 == len(read(tmp_path / "views.json")["frames"])


def test_what_the_ring_never_looks_at_stays_open(tmp_path):
    """Something hangs high over the box and was found as one thing with it. No picture of the ring has it in its frame, so closing it in the others would leave a hole."""
    room_with_two_drawings(tmp_path)
    with np.load(tmp_path / "things/things.npz") as z:
        grid = {k: z[k] for k in z.files}
    s, name = dict(A=A_LEVEL, reach=2.0), grid["name"]
    F = read(tmp_path / "transforms.json")["frames"]
    F = [{**f, "M": np.array(f["transform_matrix"])} for f in F]
    D, k = one_drawing.small_depths(tmp_path, F, STEP)
    F = [{**f, "k": x} for f, x in zip(F, k)]
    G = name == 1
    high = np.zeros_like(G)
    high[55:65, 55:65, 56:59] = True                           # 2.6 to 2.75 over the floor
    seen = one_drawing.looked_at(G | high, F, D, range(2, 14), dict(grid, cube=float(grid["cube"])), s)
    x = grid["lo"] + (np.argwhere(high) + 0.5) * float(grid["cube"])
    framed = np.zeros(len(x), int)
    for f in F[2:14]:
        u, v, d = one_drawing.io.project(x @ A_LEVEL.T, f["k"], f["M"])
        framed += (d > 0) & (u >= 0) & (u < D.shape[2]) & (v >= 0) & (v < D.shape[1])
    assert (seen[high] == (framed >= one_drawing.VOTES)).all()
    skin = G & ~np.all([np.roll(G, d, a) for a in range(3) for d in (1, -1)], 0)      # inside the box nobody looks, and nothing needs closing there
    skin[:, :, :12] = False
    assert seen[skin].mean() > 0.95
    assert (framed < one_drawing.VOTES).any(), "the test hangs its thing high enough"
    none = one_drawing.looked_at(high, F, D, [], dict(grid, cube=float(grid["cube"])), s)
    assert none.sum() == high.sum(), "without pictures there is nothing to decide by"


def test_no_ring_nothing_to_close(tmp_path, capsys):
    room_with_two_drawings(tmp_path)
    trust = read(tmp_path / "things/trust.json")
    (tmp_path / "things/trust.json").write_text(json.dumps({"1": {**trust["1"], "ring": []}}), encoding="utf-8")
    with pytest.raises(SystemExit):
        one_drawing.main([str(tmp_path), "--things", str(tmp_path / "things")])
    assert "--ring" in capsys.readouterr().err


def test_requests_that_count_although_voted_down(tmp_path):
    """frames(scene, also): a new ring that older pictures have voted down is known all the same."""
    F = posed_scene(tmp_path, [((0, 1.6, 4 - i, 10 * i), ()) for i in range(4)])
    (tmp_path / "views.json").write_text(json.dumps(dict(depth_step=STEP, frames=[dict(file=f["file_path"], request=i, walk=i == 0) for i, f in enumerate(F)])), encoding="utf-8")
    (tmp_path / "votes.json").write_text(json.dumps(dict(not_trusted=[F[2]["file_path"], F[3]["file_path"]])), encoding="utf-8")
    assert [f["request"] for f in drawn.scene_scale.frames(tmp_path)[0]] == [0, 1]
    assert [f["request"] for f in drawn.scene_scale.frames(tmp_path, [2])[0]] == [0, 1, 2]


# --- drawn worlds, on the graphics card ----------------------------------------------------------------------------------

THERE = dict(room=[(.6, .3), (-1.2, .9)], thing=[(0, 0)], street=[(-3, 8), (3, 16), (-3, 26)], garden=[(-2.2, 6), (2.4, 7.5), (-.6, 11)])
SIDES = dict(room=30, thing=80, street=55, garden=75)          # per cent of the sides that must be shown in the end, over all things: a table in a corner has two sides nobody can go to


def ball(c, r, n=10):
    out = []
    for i in range(n):
        for j in range(2 * n):
            a, b, e = np.pi * i / n, np.pi * j / n, np.pi / n
            o, u, v = (np.array(c) + r * np.array([np.sin(x) * np.cos(y), np.sin(x) * np.sin(y), np.cos(x)]) for x, y in ((a + 1e-3, b), (a + e - 1e-3, b), (a + e / 2, b + e)))
            out.append(wall(o, u - o, v - o - (u - o) / 2 + 1e-6, 14))
    return out


def arch(c, r, thick, n=16):
    out = []
    for i in range(n):
        p, q = (np.array([np.cos(a) * r, 0, np.sin(a) * r]) for a in (np.pi * i / n, np.pi * (i + 1) / n))
        d = (q - p) / np.linalg.norm(q - p)
        side, across, long = np.array([0, 1.0, 0]), np.cross(d, [0, 1.0, 0]), np.linalg.norm(q - p) * 1.1
        for s1, s2 in ((side, across), (across, side)):
            for sg in (-1, 1):
                out.append(wall(np.array(c) + (p + q) / 2 - d * long / 2 + sg * s2 * thick / 2 - s1 * thick / 2, d * long, s1 * thick, 22))
    return out


def world(kind, crown=(2.4, 7.5, 3.4), r=1.3):
    if kind == "room":                                         # four photos that turn from the column to the table
        return drawn.world(kind)[0], [(-2, -1.4, 1.5), (-1.2, -1.2, 1.5), (-.4, -1.2, 1.5), (.4, -1.2, 1.5)], [(1, .6, -.2), (.6, 1, -.2), (0, 1, -.2), (-.7, 1, -.2)]
    if kind != "garden":
        return drawn.world(kind)
    parts = [wall((-20, -8, 0), (40, 0, 0), (0, 45, 0), 320)] + arch((-2.2, 6, 0), 1.3, .4) + tube(2.4, 7.5, .3, 2.6) + ball(crown, r) + box((-.6, 11, .7), (1.8, 1.4, 1.4), 60)
    return parts, [(0, y, 1.6) for y in range(10)], [(0.15 * (-1) ** y, 1, 0) for y in range(10)]


def find_and_plan(w, only=None):
    """The three commands in their order; ``only``: plan for the thing at this place alone. Things, their places in the drawn world, the table, the plan."""
    import find_things
    import plan_rings
    import thing_trust
    folder, things = str(w.folder), str(w.folder / "things")
    assert find_things.main([folder, "--out", things]) == 0
    assert thing_trust.main([folder, "--things", things]) == 0
    J = read(w.folder / "things/things.json")
    at = w.drawn(np.array([t["at"] for t in J["things"]]) @ np.array(J["scale"]["A"]).T)
    more = ["--only", str(J["things"][int(np.linalg.norm(at[:, :2] - only, axis=1).argmin())]["n"])] if only is not None else []
    assert plan_rings.main([folder, "--things", things, "--out", str(w.folder / "rings"), "--best", "99", *more]) == 0
    return J["things"], at, {r["thing"]: r for r in read(w.folder / "rings/table.json")}, read(w.folder / "rings/rings.json")


def sound(kind, w):
    """What is asked of the things and the rings of every world, in metres of the drawn world."""
    things, at, rows, plan = find_and_plan(w)
    mine = []
    for p in THERE[kind]:
        far = np.linalg.norm(at[:, :2] - p, axis=1)
        assert far.min() < 0.9, f"nothing found at {p}, the nearest thing is {far.min():.1f} m away"
        mine.append(things[int(far.argmin())]["n"])
    P = []
    for n, g in enumerate(plan["groups"], 1):
        asked = [tool("atlas_to_scene").camera(c, "it") for c in read(w.folder / f"rings/request-{n}-cameras.json")]
        assert 0 < len(asked) == len(g["views"]) <= 32
        for (M, k), v in zip(asked, g["views"]):
            assert np.allclose(M, v["c2w_world"], atol=1e-5 * w.size) and (k["w"], k["h"]) == (1280, 720)
            P.append(w.drawn(M[:3, 3]))
    P = np.array(P)
    room = min(np.linalg.norm(w.x - p, axis=1).min() for p in P)
    assert room > 0.05 * plan["reach"] / w.size, "a camera stands at a surface"
    assert P[:, 2].min() > 0 and len(np.unique((P[:, 2] / 0.4).round())) >= 3, "cameras on three heights and more, none under the floor"
    if kind == "room":
        assert np.abs(P[:, 0]).max() < 2.5 and np.abs(P[:, 1]).max() < 2 and P[:, 2].max() < 2.7, "a camera behind a wall"
    if kind == "street":
        assert (P[np.abs(P[:, 0]) > 6, 2] > 10).all(), "a camera in a house"
    end = [rows[n]["after"][-1] if rows[n].get("after") else 0 for n in mine]
    closed = [rows[n].get("closed", 0) for n in mine]
    print(f"{kind}: {len(things)} things, those asked for {mine}, sides shown {[rows[n].get('before') for n in mine]} -> {end} %, first ring closed {closed} %, "
          f"{len(plan['groups'])} requests, {len(P)} views, nearest surface to a camera {room:.2f} m")
    assert np.mean(end) >= SIDES[kind], "too few of the sides get shown"
    if kind in ("thing", "garden"):
        assert min(closed) >= 85, "a ring stays open"
    return len(things), end, len(P), [[v["az"] for v in g["views"]] for g in plan["groups"] if g["thing"] == mine[0] and g["part"] == 0][0]


@pytest.mark.parametrize("kind", ["room", "thing", "street", "garden"])
def test_kind(card, tmp_path, kind):  # noqa: F811
    a, b = sound(kind, Drawn(world(kind), tmp_path / "as_is")), sound(kind, Drawn(world(kind), tmp_path / "turned", Q=TURN, size=SIZE, move=MOVE))
    assert abs(a[0] - b[0]) <= 1, "size changes the things"
    assert np.allclose(a[1], b[1], atol=10) and a[2] == pytest.approx(b[2], rel=0.15), "size changes the plan"
    if kind == "thing":
        assert a[3] == b[3] and a[3][:24] == list(range(0, 360, 15)), "the first request closes the whole ring in steps of 15 degrees"


def test_an_arch_alone_gets_a_ring(card, tmp_path):  # noqa: F811
    """Nothing else on the ground: it is no wall. Four photos from the front may show its legs as two things; every ring closes all the same."""
    parts = [wall((-20, -8, 0), (40, 0, 0), (0, 45, 0), 320)] + arch((-2.2, 6, 0), 1.3, .4)
    w = Drawn((parts, [(0, y, 1.6) for y in range(10)], [(0.15 * (-1) ** y, 1, 0) for y in range(10)]), tmp_path / "alone")
    things, at, table, _ = find_and_plan(w)
    assert 1 <= len(things) <= 2 and (np.linalg.norm(at[:, :2] - (-2.2, 6), axis=1) < 1.3).all(), at
    assert all(r["closed"] >= 85 for r in table.values()), table


def test_the_most_wanted_thing_comes_without_the_others(card, tmp_path, capsys):  # noqa: F811
    """A street has dozens of things and a plan holds a few: those that cannot be among them are not looked at, and the plan stays the same."""
    import plan_rings
    w = Drawn(world("street"), tmp_path / "street")
    every = find_and_plan(w)
    out = w.folder / "short"
    assert plan_rings.main([str(w.folder), "--things", str(w.folder / "things"), "--out", str(out), "--best", "1"]) == 0
    first, rows = read(out / "rings.json")["groups"], read(out / "table.json")
    top = every[3]["groups"][0]["thing"]
    assert first and first == [g for g in every[3]["groups"] if g["thing"] == top]
    assert len(rows) == len(every[0]) and sum("not looked at" in r.get("why", "") for r in rows) >= 1
    price = [50 + 10 * (len(g["views"]) - 1) for g in every[3]["groups"]]
    assert plan_rings.main([str(w.folder), "--things", str(w.folder / "things"), "--out", str(out), "--credits", str(sum(price) // 2)]) == 0
    paid = read(out / "rings.json")["groups"]
    assert 0 < sum(50 + 10 * (len(g["views"]) - 1) for g in paid) <= sum(price) // 2 and len(list(out.glob("request-*-cameras.json"))) == len(paid)
    assert all(g in every[3]["groups"] for g in paid)


def test_who_looks_at_a_giant():
    """A storey over the heads of the visitors is looked at from below, one at the height of their eyes as before."""
    assert shapes.visits(10) == shapes.visits(0) == [0, 11, 33, 50]
    first = shapes.heights(1.6, 9, 14)[0]
    assert first < -20 and shapes.visits(first)[0] == first and max(shapes.visits(first)) < 25


def test_the_best_requests_for_a_budget():
    """What shows most for its price comes first, a thing keeps the order of its requests, and the sum stays under the budget."""
    a, b, c = (1, [30, 5, 20], [32, 16, 32]), (2, [2, 28], [16, 30]), (0.1, [60], [32])
    cost = {(n, i): 50 + 10 * (t[2][i] - 1) for n, t in enumerate((a, b, c)) for i in range(len(t[2]))}
    for credits in (0, 199, 360, 600, 1000, 1300, 5000):
        order = shapes.buy(credits, [a, b, c], 50, 10)
        assert sum(cost[o] for o in order) <= credits
        assert all([i for n, i in order if n == k] == list(range(sum(n == k for n, _ in order))) for k in range(3)), "a request before the one it holds on to"
    assert shapes.buy(199, [a, b, c], 50, 10) == [] and len(shapes.buy(5000, [a, b, c], 50, 10)) == 6
    assert shapes.buy(600, [a, b, c], 50, 10) == [(1, 0), (1, 1)], "the poor first request leads to a rich second one"
    assert shapes.buy(360, [a, b, c], 50, 10) == [(0, 0)] and shapes.buy(900, [a, b, c], 50, 10)[:2] == [(1, 0), (1, 1)]


def test_the_head_of_a_giant_comes_early(card, tmp_path):  # noqa: F811
    """A column many times as tall as the visitor: its top is shown from below, from all sides, before any storey gets a second request."""
    parts = [wall((-20, -8, 0), (40, 0, 0), (0, 45, 0), 320)] + tube(2.4, 9, .8, 11)
    w = Drawn((parts, [(0, y, 1.6) for y in range(10)], [(0.15 * (-1) ** y, 1, 0.1 * (y % 3)) for y in range(10)]), tmp_path / "giant")
    plan = find_and_plan(w, only=(2.4, 9))[3]
    second = plan["groups"][1]["views"]
    low = min(v["el"] for v in second)
    ring = [w.drawn(np.array(v["c2w_world"])[:3, 3]) for v in second if v["el"] == low]
    assert low < -20 and len(ring) >= 20 and max(p[2] for p in ring) < 9, "the top is not shown from below and from all sides"


def test_a_leaf_without_depth_is_not_looked_through(card):  # noqa: F811
    """A picture that knows no depth says neither "here is a surface" nor "here is none"; one pixel beside a surface still knows it, and so does marked sky."""
    import torch
    from cubes import compare, deepen

    D = torch.zeros((1, 9, 16), device="cuda")
    D[0, :, 8:] = 5.0
    M, k = torch.eye(4, device="cuda")[None], torch.tensor([[8.0, 8.0, 8.0, 4.5, 16.0, 9.0]], device="cuda")
    x = lambda u, z: torch.tensor([[(u - 8.0) / 8 * z, 0.0, -z]], device="cuda")      # noqa: E731
    say = lambda u, z: [bool(q[0]) for q in compare(x(u, z), M, k, deepen(D), dict(clear=0.1, tol=0.01))[2:]]      # noqa: E731
    assert say(12.5, 5.0) == [True, False] and say(12.5, 2.0) == [False, True]
    assert say(7.5, 5.0) == [True, False]
    assert say(3.5, 5.0) == [False, False] and say(3.5, 2.0) == [False, False]
    sky = torch.zeros_like(D, dtype=torch.bool)
    sky[0, :, :6] = True                                       # the picture itself shows sky there: now it does look through
    say = lambda u, z: [bool(q[0]) for q in compare(x(u, z), M, k, deepen(D, sky), dict(clear=0.1, tol=0.01))[2:]]      # noqa: E731
    assert say(3.5, 5.0) == [False, True] and say(6.5, 5.0) == [False, False] and say(12.5, 5.0) == [True, False]


def test_from_two_drawings_to_one(card, tmp_path):  # noqa: F811
    """The walk shows a tree, an older request drew it with another crown. The rings are planned without these pictures; when the ring has come, the older
    pictures say nothing where the tree stands. Then the crown is scored: a sharp scene passes, a smeared one is mush."""
    import pick_context
    import thing_score
    import thing_trust
    w = Drawn(world("garden"), tmp_path / "garden")
    crown = (2.4, 7.5, 4.0), 1.4                               # higher and larger; both crowns together still fit one ring
    odd = w.paint(world("garden", *crown)[0], "odd.ply")
    middle = np.array([2.4, 7.5, 2.6])

    def ring(start, stop, step):
        out = []
        for az in range(start, stop, step):
            M = np.eye(4)
            M[:3, 3] = shapes.on_ring(middle, 5, az, 0)
            M[:3, :3] = shapes.look_at(M[:3, 3], middle)
            out.append(M)
        return out

    w.add(ring(20, 200, 15), 1280, 720, 85, 1, ply=odd)        # the older request
    plan = find_and_plan(w, middle[:2])[3]
    tree = plan["groups"][0]["thing"]
    old = {n["file"] for n in w.notes if n["request"] == 1}
    g = plan["groups"][0]
    print("pictures that drew the tree otherwise:", len(old), "left at home:", len(old & set(g["leave_out"])))
    assert set(g["leave_out"]) == old, "the older drawing stays at home, and nothing else"
    # the first request comes in; the older pictures have voted it down
    before = len(w.notes)
    w.add([v["c2w_world"] for v in g["views"]], 1280, 720, 85, 2, not_trusted=range(len(g["views"])))
    new = {x["file"] for x in w.notes[before:]}
    assert pick_context.main([str(w.folder), "--model", str(w.folder / "things/things.npz"), "--plan", str(w.folder / "rings/rings.json"), "--group", "2", "--also", "2"]) == 0
    known = set(read(w.folder / "rings/request-2-context.json"))
    assert len(known & new) > 0.5 * len(new) and not known & set(g["leave_out"]), "the second request holds on to the first, not to the other drawing"
    # and the rest of the plan: the higher rings and the upper storey, without them nobody looks at the top of the larger crown
    for n, x in enumerate(plan["groups"][1:], 3):
        assert x["thing"] == tree
        w.add([v["c2w_world"] for v in x["views"]], 1280, 720, 85, n)
    rings = set(range(2, 2 + len(plan["groups"])))
    new = {x["file"] for x in w.notes[before:]}
    assert thing_trust.main([str(w.folder), "--things", str(w.folder / "things"), "--ring", f"{tree}:" + ",".join(map(str, sorted(rings)))]) == 0
    trust = read(w.folder / "things/trust.json")[str(tree)]
    print({k: v for k, v in trust.items() if k not in ("trusted", "other")})
    assert len(new & set(trust["trusted"])) >= 0.93 * len(new) and not new & set(trust["other"]) and set(trust["other"]) == old and trust["contradict_trusted"] < 0.05 < trust["contradict"]
    import ring_by_angle
    r = ring_by_angle.run(w.folder, w.folder / "things", {tree: rings})[tree]
    assert max(r) < 0.05, "a drawn world is one thing: its ring contradicts itself at no angle"
    # one drawing: where the older pictures show their tree there is no white pixel left
    import splat_depth
    assert one_drawing.main([str(w.folder), "--things", str(w.folder / "things")]) == 0
    shown, over = [], []
    alone = splat_depth.load(w.paint(tube(2.4, 7.5, .3, 2.6) + ball(*crown), "tree.ply"))
    for f, x, m in zip(w.frames, w.notes, masks(w.folder)):
        if x["file"] not in set(trust["other"]) & old:
            assert m.all(), "the walk and the ring keep every pixel"
            continue
        M, k = splat_depth.torch.tensor(np.array(f["transform_matrix"])[None], dtype=splat_depth.torch.float32, device="cuda"), (80 * f["fl_x"] / 640, 80 * f["fl_x"] / 640, 80, 45)
        z = splat_depth.depth(alone, M, k, 160, 90, 0.05)[0].cpu().numpy()
        shown.append(m[4::8, 4::8][np.isfinite(z)].mean())
        over.append(1 - m[4::8, 4::8][~np.isfinite(z)].mean())
    print(f"of the other drawing stays open: {np.mean(shown):.3f}, at most {np.max(shown):.3f}; closed beside it: {np.mean(over):.3f}")
    assert np.mean(shown) < 0.03 and np.max(shown) < 0.1 and np.mean(over) < 0.2
    # score: ten pictures of the first ring are kept out
    held = [f for f, x in zip(w.frames, w.notes) if x["request"] == 2][::3]
    picture(w, held)
    (w.folder / "transforms_kept_out.json").write_text(json.dumps(dict(frames=held)), encoding="utf-8")
    smear = [(x, R, s * 8) for x, R, s in world("garden")[0]]
    r = thing_score.run(w.folder, w.folder / "things", tree, [("sharp", w.ply), ("smeared", w.paint(smear, "smeared.ply")), ("other", odd)], (0.45, 1))
    assert r["sharp"]["pictures"] == len(held) and r["sharp"]["db"] > 32 and 0.8 < r["sharp"]["detail"] < 1.1 and r["sharp"]["mush"] == 0
    assert r["smeared"]["detail"] < 0.6 and r["smeared"]["mush"] > 0 and r["smeared"]["db"] < r["sharp"]["db"] - 10 and r["other"]["db"] < 25


def picture(w, frames):
    """Draw the colours of the world for these frames."""
    import thing_score
    draw = thing_score.colours(w.ply)
    (w.folder / "images").mkdir(exist_ok=True)
    for f in frames:
        x = draw(np.array(f["transform_matrix"]), (f["fl_x"], f["fl_y"], f["cx"], f["cy"]), f["w"], f["h"], 0.05)
        Image.fromarray((x.cpu().numpy() * 255).round().astype(np.uint8)).save(w.folder / f["file_path"], quality=98, subsampling=0)
