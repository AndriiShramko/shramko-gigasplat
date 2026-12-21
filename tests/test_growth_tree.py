"""S14a growth tree: pure parts of the planner (step rule, skip rule, in-node order, BFS order, colour, known share)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import growth_tree as gt  # noqa: E402
import growth_tree_planner as gp  # noqa: E402


@pytest.mark.parametrize("free, step, walk", [
    (10.0, 3.0, True),          # 30 % = 3.0, clipped at 3 m; 10 >= 4.5
    (4.0, 1.2, True),           # 30 % of 4 m
    (1.0, 0.5, True),           # clipped up to 0.5; 1.0 >= 0.75
    (0.7, 0.5, False),          # 0.7 < 1.5 steps: a wall, no walk
    (float("inf"), 3.0, True),  # open sky ahead
])
def test_step_rule(free, step, walk):
    s, ok = gp.step_rule(free)
    assert s == pytest.approx(step) and ok is walk


@pytest.mark.parametrize("known, empty, out", [
    (0.50, 0.1, "gen"), (0.40, 0.0, "gen"), (0.70, 0.0, "gen"),
    (0.95, 0.0, "skip: >90 % known"), (0.80, 0.0, "skip: 70-90 % known"),
    (0.30, 0.0, "skip: <40 % known"), (0.50, 0.99, "skip: empty (sky)"),
])
def test_skip_rule(known, empty, out):
    assert gp.verdict(known, empty) == out


def test_fov_schedule_parse():
    assert gp.parse_fov_schedule(gp.DEFAULT_FOV_SCHEDULE) == [["photo", 1], [90, 1], [120, None]]
    assert gp.parse_fov_schedule(" Photo:2 , 100.5:* ") == [["photo", 2], [100.5, None]]
    for bad in ("", "90", "90:*,120:1", "90:0", "200:1", "abc:1", "90:x"):
        with pytest.raises(ValueError):
            gp.parse_fov_schedule(bad)


def test_fov_for_depth():
    s = gp.parse_fov_schedule(gp.DEFAULT_FOV_SCHEDULE)
    assert [gp.fov_for_depth(s, d, 60.0) for d in range(5)] == [60.0, 90.0, 120.0, 120.0, 120.0]
    s = gp.parse_fov_schedule("photo:2,100:1")                   # finite: the last entry holds past its end
    assert [gp.fov_for_depth(s, d, 45.0) for d in range(5)] == [45.0, 45.0, 100.0, 100.0, 100.0]
    assert gp.vfov(120.0) == pytest.approx(88.5, abs=0.1)        # 16:9 keeps 120 deg h at about 88 deg v
    with pytest.raises(ValueError):
        gp.fov_for_depth(s, -1, 45.0)


def test_in_node_order():
    assert gp.node_dirs_ok(["F", "R", "L", "U", "D", "R2", "L2", "R3", "B"])
    assert gp.node_dirs_ok(["F", "R", "L", "U", "D", "B"])
    assert gp.node_dirs_ok(["F", "R", "L"])                       # cut by the cap
    assert not gp.node_dirs_ok(["F", "L", "R", "U", "D", "B"])    # L before R
    assert not gp.node_dirs_ok(["F", "R", "L", "U", "D", "B", "R2"])
    assert not gp.node_dirs_ok(["R", "F", "L", "U", "D"])
    assert not gp.node_dirs_ok(["F", "R", "L", "R2", "B"])        # ring before U and D


def _tree():
    nodes = [{"id": "N0", "parent": None, "depth": 0, "via_view": None},
             {"id": "N1", "parent": "N0", "depth": 1, "via_view": "N0-F"},
             {"id": "N2", "parent": "N0", "depth": 1, "via_view": "N0-L"},
             {"id": "N3", "parent": "N1", "depth": 2, "via_view": "N1-R"}]
    views = [{"node": "N0", "order": 1}, {"node": "N0", "order": 2}, {"node": "N0", "order": None},
             {"node": "N1", "order": 3}, {"node": "N1", "order": 4}, {"node": "N2", "order": 5},
             {"node": "N3", "order": 6}]
    return nodes, views


def test_bfs_order():
    nodes, views = _tree()
    assert gp.bfs_problems(nodes, views) == []
    views[1]["order"], views[3]["order"] = 3, 2                  # a view of N1 numbered before N0 is done
    assert gp.bfs_problems(nodes, views)
    nodes, views = _tree()
    nodes[1], nodes[2] = nodes[2], nodes[1]                       # siblings L before F
    assert gp.bfs_problems(nodes, views)
    nodes, views = _tree()
    nodes[3]["depth"] = 3
    assert gp.bfs_problems(nodes, views)


def test_colour_monotonic_cold_to_warm():
    n = 12
    views = [{"id": f"v{k}", "order": k, "color": gp.colour_of(k, n)} for k in range(1, n + 1)]
    assert gp.colour_problems(views) == []
    params = [gt.colour_param(k, n) for k in range(1, n + 1)]
    assert params == sorted(params) and params[0] == 0 and params[-1] == 1
    views[3]["color"], views[4]["color"] = views[4]["color"], views[3]["color"]
    assert gp.colour_problems(views)


def _wall_depth(cam, z=5.0):
    """z-depth of the world wall z = -z seen by ``cam`` at the origin (NaN where a ray never meets it)."""
    u, v = np.meshgrid(np.arange(cam.width) + 0.5, np.arange(cam.height) + 0.5)
    d = cam.pixel_rays(u.ravel(), v.ravel()) @ cam.c2w[:3, :3].T     # unit camera-z rays in the world
    with np.errstate(divide="ignore"):
        t = np.where(d[:, 2] < -1e-6, -z / d[:, 2], np.nan)
    return t.reshape(cam.height, cam.width).astype(np.float32)


def test_known_share_z_buffer():
    c0 = gp.plan_cam(np.eye(4), 90.0)
    d0 = _wall_depth(c0)
    same = gp.known_share(c0, d0, [(c0, d0)])
    assert same == (pytest.approx(1.0), pytest.approx(0.0))
    turned = gp.plan_cam(gt.c2w_of(gt.rot_y(45.0), np.zeros(3)), 90.0)
    k, _ = gp.known_share(turned, _wall_depth(turned), [(c0, d0)])
    assert 0.3 < k < 0.7                                          # about half the turned view is the old wall
    k, _ = gp.known_share(gp.plan_cam(gt.c2w_of(gt.rot_y(180.0), np.zeros(3)), 90.0), d0, [(c0, d0)])
    assert k == 0.0                                               # looking back: nothing seen
    hidden = np.full_like(d0, 2.0)                                # an earlier view whose surface is nearer: occluded
    k, _ = gp.known_share(c0, d0, [(c0, hidden)])
    assert k == 0.0
    sky = np.full_like(d0, np.nan)
    assert gp.known_share(c0, sky, [(c0, d0)]) == (0.0, 1.0)


def test_central_free():
    d = np.full((90, 160), np.nan, np.float32)
    assert gp.central_free(d) == float("inf")
    d[40:50, 70:90] = 4.0
    assert gp.central_free(d) == pytest.approx(4.0)
