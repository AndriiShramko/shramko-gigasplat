"""scripts/scene/growth knows no scene by heart: a room, one thing and a street, each also turned, moved and made 25 times larger, give sound and equal plans.

Every world is drawn by code as flat splats, photographed by a short walk, written as a scene folder the way atlas_to_scene.py and vote.py leave it, and
planned by the commands themselves. These tests need an NVIDIA card, torch and gsplat and are skipped without them; the first three need nothing.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pytest
from PIL import Image

from gigasplat.geometry.normals import matrix_to_quat_wxyz
from gigasplat.geometry.ply import write_ply
from gigasplat.geometry.splats import Splats, rgb_to_f_dc
from scene_worlds import ROOT, atlas_camera, axes, colour, posed_scene, tool

sys.path.insert(0, str(ROOT / "scripts" / "scene" / "growth"))
import scene_scale  # noqa: E402

STEP, SIZE, MOVE = 0.0025, 25.0, np.array([300.0, -80.0, 40.0])


def about(axis, degrees):
    c, s, (i, j) = np.cos(np.radians(degrees)), np.sin(np.radians(degrees)), [(1, 2), (2, 0), (0, 1)][axis]
    R = np.eye(3)
    R[i, i], R[j, j], R[i, j], R[j, i] = c, c, -s, s
    return R


TURN = about(0, -40) @ about(1, 25) @ about(2, 70)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- without a graphics card -------------------------------------------------------------------------------------

@pytest.mark.parametrize("shots, how", [([(0, 1.6, 4, 0, -8), (.5, 1.6, 2, 60, 0), (0, 1.6, 0, 200, 5)], "level sides"), ([(0, 1.6, 4 - i, 0, -12) for i in range(3)], "floor")])
def test_scale_and_up_of_a_turned_and_larger_room(tmp_path, shots, how):
    """The room of scene_worlds.py has y up. The second folder holds the same pictures; its cameras are turned and moved and one step of depth is 25 times longer."""
    posed_scene(tmp_path / "a", [(s, ()) for s in shots])
    posed_scene(tmp_path / "b", [(s, ()) for s in shots])
    t = read(tmp_path / "b/transforms.json")
    for f in t["frames"]:
        M = np.array(f["transform_matrix"])
        M[:3, :3], M[:3, 3] = TURN @ M[:3, :3], TURN @ M[:3, 3] * SIZE + MOVE
        f["transform_matrix"] = M.tolist()
    (tmp_path / "b/transforms.json").write_text(json.dumps(t), encoding="utf-8")
    (tmp_path / "b/views.json").write_text(json.dumps(dict(depth_step=STEP * SIZE, frames=[])), encoding="utf-8")
    a, b = (scene_scale.measure(*scene_scale.frames(tmp_path / x)) for x in "ab")
    assert how in a["up_from"] and how in b["up_from"]
    assert a["A"][:, 2] @ [0, 1, 0] > np.cos(np.radians(1)) and b["A"][:, 2] @ TURN[:, 1] > np.cos(np.radians(1))
    assert 1 < a["reach"] < 6 and b["reach"] == pytest.approx(SIZE * a["reach"], rel=1e-3)
    assert np.allclose(np.linalg.norm(np.diff(b["path"], axis=0), axis=1), SIZE * np.linalg.norm(np.diff(a["path"], axis=0), axis=1))
    assert np.linalg.det(b["A"]) == pytest.approx(1)


def test_known_pictures(tmp_path):
    """The walk once, although it is in twice; trusted views, kept out of the training or not; no view that was voted down; the depth near_depth.py put aside."""
    posed_scene(tmp_path, [((0, 1.6, 4 - i, 10 * i), ()) for i in range(5)])
    t = read(tmp_path / "transforms.json")
    F = t["frames"]
    Image.open(tmp_path / F[0]["file_path"]).save(tmp_path / "images/000_2.png")
    again = {**F[0], "file_path": "images/000_2.png"}
    (tmp_path / "transforms.json").write_text(json.dumps({**t, "frames": [F[0], F[1], F[2], F[3], again]}), encoding="utf-8")
    (tmp_path / "transforms_kept_out.json").write_text(json.dumps({**t, "frames": [F[4]]}), encoding="utf-8")
    (tmp_path / "views.json").write_text(json.dumps(dict(depth_step=STEP, frames=[dict(file=f["file_path"], walk=f in (F[0], again)) for f in (*F, again)])), encoding="utf-8")
    (tmp_path / "votes.json").write_text(json.dumps(dict(not_trusted=[F[2]["file_path"]])), encoding="utf-8")
    (tmp_path / "depths_full/depths").mkdir(parents=True)
    (tmp_path / F[1]["depth_file_path"]).rename(tmp_path / "depths_full" / F[1]["depth_file_path"])
    Image.fromarray(np.zeros((90, 160), np.uint16)).save(tmp_path / F[1]["depth_file_path"])
    got, D = scene_scale.frames(tmp_path)
    assert [(f["file_path"], f["walk"]) for f in got] == [("images/000.png", True), ("images/001.png", False), ("images/003.png", False), ("images/004.png", False)]
    assert D.shape == (4, 90, 160) and (D > 0).all()


def test_the_camera_of_a_request(tmp_path):
    """The quaternion against the snippet of the guide, against its matrix, and read back by atlas_to_scene.py."""
    back = tool("atlas_to_scene").camera
    for turn, up in ((0, 0), (30, -14), (120, 20), (180, -4), (270, 10), (-91, 60)):
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = axes(turn, up), (1, 2, 3)
        a, b = scene_scale.request_camera(M, 85, 1280, 720), atlas_camera(1, 2, 3, turn, up, 85, 1280, 720)
        assert abs(np.dot(a["extrinsics"]["quaternion"], b["extrinsics"]["quaternion"])) == pytest.approx(1, abs=1e-9)
        assert a["extrinsics"]["position"] == b["extrinsics"]["position"] and a["extrinsics"]["coordinateSystem"] == "rub" and a["intrinsics"] == pytest.approx(b["intrinsics"])
    for yaw in range(0, 360, 30):
        for pitch in (-42, -28, -14, -4, 10, 20, 38):
            M = np.eye(4)
            M[:3, :3] = TURN @ scene_scale.turn(yaw, pitch)
            assert np.allclose(back(json.loads(json.dumps(scene_scale.request_camera(M, 85, 1280, 720))), "it")[0], M, atol=1e-9)
            x, y, z, w = scene_scale.request_camera(M, 85, 1280, 720)["extrinsics"]["quaternion"]
            v, ahead = np.array([x, y, z]), np.array([0, 0, -1.0])                               # the look, turned by the quaternion alone
            assert np.allclose(ahead + 2 * np.cross(v, np.cross(v, ahead) + w * ahead), -M[:3, 2])


# --- drawn worlds, on the graphics card --------------------------------------------------------------------------

@pytest.fixture
def card():
    for name in ("torch", "gsplat"):
        pytest.importorskip(name, reason=f"{name} is not installed; the growth planner needs torch, gsplat and an NVIDIA card")
    import torch
    if not torch.cuda.is_available():
        pytest.skip("torch finds no NVIDIA card; the growth planner needs one")
    yield
    torch.cuda.empty_cache()                                   # the card is shared with other programs


def wall(o, u, v, n):
    """n x n flat splats on the parallelogram o + a u + b v: places, turns, sizes."""
    o, u, v = (np.array(x, float) for x in (o, u, v))
    a, b = np.meshgrid((np.arange(n) + .5) / n, (np.arange(n) + .5) / n)
    x = o + a.reshape(-1, 1) * u + b.reshape(-1, 1) * v
    e = np.stack([u / np.linalg.norm(u), v / np.linalg.norm(v)])
    e = np.vstack([e, np.cross(e[0], e[1])])
    s = np.array([np.linalg.norm(u) / n, np.linalg.norm(v) / n, 0.02 * np.linalg.norm(u) / n]) * 0.6
    return x, np.repeat(e.T[None], len(x), 0), np.repeat(s[None], len(x), 0)


def box(c, s, n):
    c, s, out = np.array(c, float), np.array(s, float), []
    for ax in range(3):
        for sg in (-1, 1):
            i, j = [k for k in range(3) if k != ax]
            o, u, v = c - s / 2, np.zeros(3), np.zeros(3)
            o[ax], u[i], v[j] = c[ax] + sg * s[ax] / 2, s[i], s[j]
            out.append(wall(o, u, v, n))
    return out


def tube(x, y, r, h):
    p = [np.array([x + r * np.cos(a), y + r * np.sin(a), 0]) for a in np.linspace(0, 2 * np.pi, 25)]
    return [wall(a, b - a, (0, 0, h), 16) for a, b in zip(p[:-1], p[1:])]


def world(kind):
    """(surfaces, places of the walk, looks) with z up, metres."""
    if kind == "room":                                         # 5 x 4 x 2.7 m, a column and a table; three photos from the door inwards
        return box((0, 0, 1.35), (5, 4, 2.7), 160) + tube(.6, .3, .25, 2.7) + box((-1.2, .9, .4), (.9, .7, .8), 50), [(-2, -1.4, 1.5), (-1.2, -1.2, 1.5), (-.4, -1.2, 1.5)], [(1, .6, 0)] * 3
    if kind == "thing":                                        # a statue on open ground, five photos from one side
        at = [(np.sin(a) * 4, -np.cos(a) * 4, 1.6) for a in (-.4, -.2, 0, .2, .4)]
        return [wall((-15, -15, 0), (30, 0, 0), (0, 30, 0), 260)] + tube(0, 0, .5, 2.2) + box((0, 0, .3), (1.6, 1.6, .6), 60), at, [(-x, -y, 0) for x, y, _ in at]
    houses = box((-9, 25, 5), (6, 60, 10), 170) + box((9, 25, 5), (6, 60, 10), 170)
    return [wall((-20, -10, 0), (40, 0, 0), (0, 70, 0), 300)] + houses + tube(-3, 8, .35, 6) + tube(3, 16, .35, 6) + tube(-3, 26, .35, 6), [(0, y, 1.6) for y in range(0, 21, 5)], [(0, 1, 0)] * 5


class Drawn:
    """A drawn world on disk: scene.ply and a scene folder whose pictures are the walk; ``add`` photographs more cameras. ``kind``: a name, or what world() returns."""

    def __init__(self, kind, folder, Q=np.eye(3), size=1.0, move=np.zeros(3)):
        self.folder, self.Q, self.size, self.move, self.notes, self.frames = folder, Q, size, move, [], []
        parts, at, looks = world(kind) if isinstance(kind, str) else kind
        (folder / "depths").mkdir(parents=True)
        self.ply = self.paint(parts, "scene.ply")
        self.x = np.concatenate([p[0] for p in parts])
        cameras = []
        for p, d in zip(np.array(at, float), np.array(looks, float)):
            d /= np.linalg.norm(d)
            r = np.cross(d, [0, 0, 1.0])
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = Q @ np.stack([r, np.cross(r, d), -d], 1), Q @ p * size + move
            cameras.append(M)
        self.add(cameras, 640, 360, 90, 0)

    def paint(self, parts, name):
        """The surfaces as splats, every place in its own colour."""
        x, R, s = (np.concatenate([p[i] for p in parts]) for i in range(3))
        R = self.Q @ R
        R[np.linalg.det(R) < 0] *= -1
        write_ply(self.folder / name, Splats(x @ self.Q.T * self.size + self.move, np.log(s * self.size), matrix_to_quat_wxyz(R), np.full(len(x), 6.0), rgb_to_f_dc(colour(4 * x) / 255), np.zeros((len(x), 0))))
        return self.folder / name

    def add(self, cameras, w, h, fov, request, not_trusted=(), ply=None):
        """``ply``: another world to photograph, for a request that drew something otherwise."""
        import splat_depth
        m, f = splat_depth.load(ply or self.ply), w / 2 / np.tan(np.radians(fov) / 2)
        for i, M in enumerate(cameras):
            z = splat_depth.depth(m, splat_depth.torch.tensor(np.array(M)[None], dtype=splat_depth.torch.float32, device="cuda"), (f, f, w / 2, h / 2), w, h, 0.01 * self.size)[0].cpu().numpy()
            n = f"{len(self.frames):03d}"
            Image.fromarray(np.round(np.where(np.isfinite(z), z, 0) / (STEP * self.size)).astype(np.uint16)).save(self.folder / f"depths/{n}.png")
            (self.folder / "sky").mkdir(exist_ok=True)
            Image.fromarray(np.where(np.isfinite(z), 0, 255).astype(np.uint8)).save(self.folder / f"sky/{n}.png")        # a drawn world has no leaf without depth
            self.frames.append(dict(file_path=f"images/{n}.jpg", depth_file_path=f"depths/{n}.png", fl_x=f, fl_y=f, cx=w / 2, cy=h / 2, w=w, h=h, transform_matrix=np.array(M).tolist()))
            self.notes.append(dict(file=f"images/{n}.jpg", name=n, request=request, walk=request == 0, kept_out=False, trusted=i not in not_trusted))
        for name, data in (("transforms", dict(frames=self.frames)), ("views", dict(depth_step=STEP * self.size, frames=self.notes)), ("votes", dict(not_trusted=[n["file"] for n in self.notes if not n["trusted"]]))):
            (self.folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def drawn(self, x):
        """World -> the drawn world: upright, in metres."""
        return (np.asarray(x) - self.move) @ self.Q / self.size

    def blind(self, name):
        import blind_sides
        assert blind_sides.main([str(self.folder), "--model", str(self.ply), "--out", str(self.folder / name)]) == 0
        return read(self.folder / name / "blind.json")

    def plan(self, name, views):
        import plan_growth
        assert plan_growth.main([str(self.folder / name), "--views", str(views)]) == 0
        return read(self.folder / name / "growth.json")

    def pick(self, name, group, room):
        import pick_context
        assert pick_context.main([str(self.folder), "--model", str(self.ply), "--plan", str(self.folder / name / "growth.json"), "--group", str(group), "--room", str(room)]) == 0
        return read(self.folder / name / f"request-{group}-context.json")


def planned(kind, views, folder, **how):
    """Draw, measure and plan one world; what is asked of every plan is checked here, in metres of the drawn world."""
    w = Drawn(kind, folder, **how)
    blind = w.blind("growth")
    g = w.plan("growth", views)
    s = blind["scale"]
    up = np.degrees(np.arccos(min(1, np.array(s["A"])[:, 2] @ w.Q[:, 2])))
    assert up < 3, f"up is {up:.1f} degrees off, from {s['up_from']}"
    assert g["entered_from_a_jump"] == 0 and min(x["least_known"] for x in g["groups"]) >= 0.5, "a view jumps into the unknown"
    cameras = []
    for n, x in enumerate(g["groups"], 1):
        asked = [tool("atlas_to_scene").camera(c, "it") for c in read(w.folder / f"growth/request-{n}-cameras.json")]
        assert len(asked) == len(x["views"]) <= 32
        for (M, k), v in zip(asked, x["views"]):
            assert np.allclose(M, v["c2w_world"], atol=1e-5 * w.size) and (k["w"], k["h"]) == (1280, 720)
            cameras.append(w.drawn(M[:3, 3]))
    assert not (w.folder / f"growth/request-{len(g['groups']) + 1}-cameras.json").exists()
    room = min(np.linalg.norm(w.x - c, axis=1).min() for c in cameras) / (s["clear"] / w.size)
    print(f"{kind}: up {up:.2f} degrees off, reach {s['reach'] / w.size:.2f} m, {blind['places']} places, nearest surface to a camera {room:.2f} of clear, "
          f"blind {blind['rows'][0]['over_30']:.3f}, mended {g['curve'][31]:.3f} {g['curve'][-1]:.3f}")
    assert room > 0.8, "a camera stands at a surface"
    at = np.concatenate([w.drawn(np.load(w.folder / "growth/air.npz")["at"]), cameras])
    if kind == "room":
        assert np.abs(at[:, 0]).max() < 2.5 and np.abs(at[:, 1]).max() < 2.0, "somebody stands behind a wall"
    assert at[:, 2].min() > 0 and (kind != "room" or at[:, 2].max() < 2.7), "somebody stands under the floor or over the ceiling"
    heights = np.array(cameras)[:, 2]
    assert np.mean(np.abs(heights - np.median(at[:, 2])) > 0.1 * s["reach"] / w.size) > 0.15, "the plan keeps to one height"
    assert len(blind["levels"]) >= 4 and (w.folder / "growth/growth_side.jpg").exists()
    if kind == "street":
        assert np.abs(at[:, 0]).max() < 6.0, "somebody stands in a house"
    assert w.pick("growth", 1, 90) == [n["file"] for n in w.notes], "the walk always goes along"
    return blind, g, s["reach"] / w.size


# mended: a tenth or so under what was measured. A street has far more sides than a room; 64 pictures there keep the test short.
@pytest.mark.parametrize("kind, views, mended", [("room", 160, .33), ("thing", 160, .55), ("street", 64, .09)])
def test_kind(card, tmp_path, kind, views, mended):
    (blind, g, reach), (blind2, g2, reach2) = planned(kind, views, tmp_path / "as_is"), planned(kind, views, tmp_path / "turned", Q=TURN, size=SIZE, move=MOVE)
    assert g["curve"][-1] > mended, "too few of the blind sides are mended"
    assert reach == pytest.approx(reach2, rel=0.02) and blind["places"] == pytest.approx(blind2["places"], rel=0.1), "size changes the places"
    assert blind["rows"][0]["over_30"] == pytest.approx(blind2["rows"][0]["over_30"], abs=0.05), "size changes what is blind"
    n = min(96, views) - 1                                     # from three photos one or two first steps are open and chance picks between them: compare when more is known
    assert g["curve"][n] == pytest.approx(g2["curve"][n], abs=0.06), "size changes the plan"


def test_one_request_later(card, tmp_path):
    """The views of request 1 are photographed as the plan says: fewer sides are blind then, and the next request takes the views that show its surfaces, never one that was voted down."""
    w = Drawn("room", tmp_path / "room")
    before = w.blind("growth")
    g = w.plan("growth", 64)
    import check_gain
    assert check_gain.main([str(w.folder), str(w.folder / "growth")]) == 3, "nothing new was shown: stop"
    w.add([v["c2w_world"] for v in g["groups"][0]["views"]], 1280, 720, 85, 1, not_trusted=(3, 4))
    assert check_gain.main([str(w.folder), str(w.folder / "growth")]) == 0, "the request showed what the plan promised"
    after = w.blind("growth_2")
    print("over 30 degrees, before and after:", [(round(a["over_30"], 3), round(b["over_30"], 3)) for a, b in zip(before["rows"], after["rows"])])
    change = [b["over_30"] / a["over_30"] for a, b in zip(before["rows"], after["rows"])]
    assert max(change[:3]) < 0.5 and change[3] < 0.9, "one request must mend the sides near the walk; the farthest band waits for the next ones"
    names = w.pick("growth", 2, 11)
    lost = {n["file"] for n in w.notes if not n["trusted"]}
    assert len(names) == 11 == len(set(names)) and names[:3] == [n["file"] for n in w.notes[:3]] and not lost & set(names) and len(lost) == 2


def test_haze_asks_for_nothing(card, tmp_path):
    """A veil over the ground that only the trained scene has: every picture looks through it, so from the walk nothing is blind because of it."""
    w = Drawn("thing", tmp_path / "thing")
    clean = w.blind("clean")
    parts = world("thing")[0] + [wall((-6, -6, .6), (12, 0, 0), (0, 12, 0), 240)]
    x, R, s = (np.concatenate([p[i] for p in parts]) for i in range(3))
    R[np.linalg.det(R) < 0] *= -1
    w.ply, none = w.folder / "hazy.ply", np.zeros((len(x), 3))
    write_ply(w.ply, Splats(x, np.log(s), matrix_to_quat_wxyz(R), np.full(len(x), 6.0), none, none[:, :0]))
    hazy = w.blind("hazy")
    print("over 30 degrees near the walk, without and with the veil:", clean["rows"][0]["over_30"], hazy["rows"][0]["over_30"])
    assert hazy["rows"][0]["over_30"] < clean["rows"][0]["over_30"] + 0.05
