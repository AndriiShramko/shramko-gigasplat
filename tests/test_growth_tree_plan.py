"""S14a growth tree: the whole planner on a synthetic box room (analytic depth instead of the splat renderer), then
``check`` must PASS on its tree.json and FAIL on both negative controls (swapped numbers, a view turned backwards)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import growth_tree as gt  # noqa: E402
import growth_tree_planner as gp  # noqa: E402

LO, HI = np.array([-12.0, -1.6, -14.0]), np.array([9.0, 6.0, 7.0])     # room walls in W (floor 1.6 m below eye)


def box_render(scene, cam, rcap=None, near=0.3):
    u, v = np.meshgrid(np.arange(cam.width) + 0.5, np.arange(cam.height) + 0.5)
    d = cam.pixel_rays(u.ravel(), v.ravel()) @ cam.c2w[:3, :3].T
    o = cam.c2w[:3, 3]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(d > 0, (HI - o) / d, (LO - o) / d)
    t = np.where(np.isfinite(t) & (t > 0), t, np.inf).min(axis=1)
    t[~np.isfinite(t)] = np.nan
    return np.zeros((cam.height, cam.width, 3)), t.reshape(cam.height, cam.width).astype(np.float32)


def plan_box(tmp_path, monkeypatch, **settings):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    scene = gt.Lite(rng.uniform(LO, HI, (500, 3)).astype(np.float32), np.full(500, 0.05, np.float32),
                    np.zeros((500, 3), np.float32))
    monkeypatch.setattr(gt, "alpha_render", box_render)
    monkeypatch.setattr(gt, "load_scene", lambda ply=None: (scene, {"synthetic": True}))
    monkeypatch.setattr(gp, "OUT", tmp_path)
    c2w = gt.c2w_of(gp.cam_R(20.0, -4.0, 2.0), np.zeros(3))
    (tmp_path / "pose.json").write_text(json.dumps({"c2w_world": c2w.tolist(), "hfov": 60.0, "photo": "p.jpeg",
                                                    "yaw": 20.0, "pitch": -4.0, "roll": 2.0}))
    args = dict(max_nodes=5, max_views=120)
    args.update(settings)
    gp.cmd_plan(SimpleNamespace(**args))
    return tmp_path, json.loads((tmp_path / "tree.json").read_text(encoding="utf-8"))


@pytest.fixture()
def planned(tmp_path, monkeypatch):
    return plan_box(tmp_path, monkeypatch)[0]


def test_plan_writes_contract_v2(planned):
    tree = json.loads((planned / "tree.json").read_text(encoding="utf-8"))
    assert tree["version"] == 2 and tree["points"] == "points.npz"
    assert tree["settings"]["max_nodes"] == 5 and tree["settings"]["skip_known"] == 0.9
    assert json.loads((planned / "settings.json").read_text())["max_views"] == 120
    gen = [v for v in tree["views"] if v["order"]]
    assert tree["n_generated"] == len(gen) >= 10 and len(tree["nodes"]) >= 2
    assert gen[0]["id"] == "N0-F" and gen[0]["image"] == "views/001_N0-F.png"
    keys = {"id", "node", "dir", "order", "skipped", "known", "empty", "fov_h_deg", "w", "h", "c2w", "image", "color",
            "level", "yaw_deg", "pitch_deg", "skip_reason", "covers"}
    assert all(set(v) == keys for v in tree["views"])
    assert set(tree["nodes"][1]) == {"id", "parent", "depth", "via_view", "position", "forward", "level",
                                     "fov_h_deg", "coverage"}
    m = np.array(gen[0]["c2w"])                     # Blender frame: the W camera looked along W -Z turned 20 deg
    assert np.allclose(-m[:3, 2], gp.to_blender(gp.cam_R(20.0, -4.0) @ [0, 0, -1]), atol=1e-6)
    assert tree["fov_schedule"] == [["photo", 1], [90, 1], [120, None]]
    depth = {n["id"]: n["depth"] for n in tree["nodes"]}
    assert {v["fov_h_deg"] for v in tree["views"] if depth[v["node"]] == 0} == {60.0}
    assert {v["fov_h_deg"] for v in tree["views"] if depth[v["node"]] == 1} == {90.0}
    assert all(n["coverage"] == 1.0 for n in tree["nodes"])
    skipped = [v for v in tree["views"] if v["order"] is None]
    assert skipped and all(v["image"] is None and v["color"] == [0.55, 0.55, 0.55] and v["skip_reason"]
                           for v in skipped)
    assert all(v["skip_reason"].startswith(("known ", "empty")) for v in skipped)
    assert not [v for v in skipped if depth[v["node"]] == 0]           # the trunk never skips
    for n in tree["nodes"]:                                             # in-node names = the layout of its FOV
        mine = [v["dir"] for v in tree["views"] if v["node"] == n["id"]]
        want = [d for d, _, _ in gp.sphere_views(n["fov_h_deg"])]
        assert mine == want, n["id"]
    pts = np.load(planned / "points.npz")
    assert pts["P"].dtype == np.float32 and pts["C"].dtype == np.uint8 and len(pts["P"]) == 500


def test_schedule_120_all_views_120_and_photo_keeps_its_fov(tmp_path, monkeypatch):
    _, tree = plan_box(tmp_path, monkeypatch, fov_schedule="120:*")
    assert {v["fov_h_deg"] for v in tree["views"] if v["id"] != "N0-F"} == {120.0}
    one = next(v for v in tree["views"] if v["order"] == 1)
    assert one["id"] == "N0-F" and one["fov_h_deg"] == 60.0
    trunk = [v["dir"] for v in tree["views"] if v["node"] == "N0"]
    assert trunk == ["F", "FW"] + [d for d, _, _ in gp.sphere_views(120.0)][1:]
    assert len(tree["nodes"]) >= 2 and all(n["coverage"] == 1.0 for n in tree["nodes"])
    assert gp.cmd_check(SimpleNamespace()) == 0


def test_skip_known_1_skips_nothing(tmp_path, monkeypatch):
    _, tree = plan_box(tmp_path, monkeypatch, skip_known=1.0)
    assert len(tree["nodes"]) >= 2 and all(v["order"] for v in tree["views"])
    _, tree = plan_box(tmp_path / "ctl", monkeypatch)                   # control: the default 0.9 does skip
    assert any(v["order"] is None for v in tree["views"])


def test_settings_file_and_cli_override(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"fov_schedule": [["photo", 1], [120, None]], "overlap": 0.4, "junk": 1}))
    s = gp.load_settings(f, overlap=None, max_views=50)
    assert s["fov_schedule"] == [["photo", 1], [120, None]] and s["overlap"] == 0.4 and s["max_views"] == 50
    assert s["row_overlap"] == 0.2 and s["render_w"] == 480
    with pytest.raises(ValueError):
        gp.load_settings(None, skip_known=1.5)


@pytest.mark.parametrize("fov", [60.0, 90.0, 120.0])
def test_layout_covers_sphere_and_every_row_is_needed(fov):
    views = gp.sphere_views(fov)
    assert gp.layout_coverage([(y, p) for _, y, p in views], fov) == 1.0
    pitches = sorted({round(p, 6) for _, _, p in views})
    assert len(pitches) >= 3                        # ring + at least one row (or cap) up and down
    for q in pitches:                               # removing any one row leaves a hole
        rest = [(y, p) for _, y, p in views if round(p, 6) != q]
        assert gp.layout_coverage(rest, fov) < 1.0, f"row at pitch {q} is not needed"


def test_layout_counts_and_ring():
    assert [gp.ring_count(f) for f in (120, 90, 60)] == [6, 8, 12]
    v = gp.sphere_views(120.0)
    ring = [(d, y) for d, y, p in v if p == 0.0]
    assert [d for d, _ in ring] == ["F", "R", "L", "R2", "L2", "B"] and ring[0][1] == 0.0 and ring[-1][1] == 180.0
    # 16:9 at 120 deg: the ring reaches elevation 44.3 deg, a view straight up starts at 45.7 deg, so 6 + U + D
    # leaves a band; the layout closes each pole with 2 views instead (6 + 2 + 2)
    six_u_d = [(y, 0.0) for _, y in ring] + [(0.0, 90.0), (0.0, -90.0)]
    assert gp.layout_coverage(six_u_d, 120.0) < 1.0
    assert len(v) == 10 and [d for d, _, _ in v[6:]] == ["U1F", "U1B", "D1F", "D1B"]
    assert len(gp.sphere_layout(90.0)) == 22 and len(gp.sphere_layout(60.0)) == 52


@pytest.mark.parametrize("fov", [60.0, 63.4, 90.0, 120.0])
def test_layout_order_every_view_touches_an_earlier_one(fov):
    pts = gp.fib_sphere()
    views = gp.sphere_views(fov)
    seen = gp.in_view(pts, views[0][1], views[0][2], fov)
    names = [d for d, _, _ in views]
    up = [i for i, d in enumerate(names) if d.startswith("U")]
    down = [i for i, d in enumerate(names) if d.startswith("D")]
    assert names[0] == "F" and names[1:3] == ["R", "L"] and names.index("B") < min(up) and max(up) < min(down)
    for d, y, p in views[1:]:
        m = gp.in_view(pts, y, p, fov)
        assert (m & seen).any(), f"{d} touches no earlier view"
        seen |= m


@pytest.mark.parametrize("how", [None, "swap", "back", "fov", "hole"])
def test_check_pass_and_negative_controls(planned, how, capsys):
    rc = gp.cmd_check(SimpleNamespace(perturb=how))
    out = capsys.readouterr().out
    assert (rc == 0) is (how is None), out
    if how == "hole":
        assert "FAIL  every node covers" in out, out
