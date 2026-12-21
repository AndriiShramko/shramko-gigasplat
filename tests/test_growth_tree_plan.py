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


@pytest.fixture()
def planned(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    scene = gt.Lite(rng.uniform(LO, HI, (500, 3)).astype(np.float32), np.full(500, 0.05, np.float32),
                    np.zeros((500, 3), np.float32))
    monkeypatch.setattr(gt, "alpha_render", box_render)
    monkeypatch.setattr(gt, "load_scene", lambda ply=None: (scene, {"synthetic": True}))
    monkeypatch.setattr(gt, "MAX_NODES", 5)
    monkeypatch.setattr(gt, "MAX_VIEWS", 40)
    monkeypatch.setattr(gp, "OUT", tmp_path)
    c2w = gt.c2w_of(gp.cam_R(20.0), np.zeros(3))
    (tmp_path / "pose.json").write_text(json.dumps({"c2w_world": c2w.tolist(), "hfov": 60.0, "photo": "p.jpeg"}))
    gp.cmd_plan(SimpleNamespace())
    return tmp_path


def test_plan_writes_contract_v1(planned):
    tree = json.loads((planned / "tree.json").read_text(encoding="utf-8"))
    assert tree["version"] == 1 and tree["points"] == "points.npz"
    gen = [v for v in tree["views"] if v["order"]]
    assert tree["n_generated"] == len(gen) >= 10 and len(tree["nodes"]) >= 2
    assert gen[0]["id"] == "N0-F" and gen[0]["image"] == "views/001_N0-F.png"
    keys = {"id", "node", "dir", "order", "skipped", "known", "empty", "fov_h_deg", "w", "h", "c2w", "image", "color"}
    assert all(set(v) == keys for v in tree["views"])
    assert set(tree["nodes"][1]) == {"id", "parent", "depth", "via_view", "position", "forward"}
    m = np.array(gen[0]["c2w"])                     # Blender frame: the W camera looked along W -Z turned 20 deg
    assert np.allclose(-m[:3, 2], gp.to_blender(gp.cam_R(20.0) @ [0, 0, -1]), atol=1e-6)
    assert tree["fov_schedule"] == [["photo", 1], [90, 1], [120, None]]
    depth = {n["id"]: n["depth"] for n in tree["nodes"]}
    assert {v["fov_h_deg"] for v in tree["views"] if depth[v["node"]] == 0} == {60.0}
    assert {v["fov_h_deg"] for v in tree["views"] if depth[v["node"]] == 1} == {90.0}
    assert {v["fov_h_deg"] for v in tree["views"] if depth[v["node"]] >= 2} <= {120.0}
    pts = np.load(planned / "points.npz")
    assert pts["P"].dtype == np.float32 and pts["C"].dtype == np.uint8 and len(pts["P"]) == 500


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


@pytest.mark.parametrize("how", [None, "swap", "back", "fov"])
def test_check_pass_and_negative_controls(planned, how, capsys):
    rc = gp.cmd_check(SimpleNamespace(perturb=how))
    out = capsys.readouterr().out
    assert (rc == 0) is (how is None), out
