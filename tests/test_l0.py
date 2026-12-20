"""S4a L0 rig (spec §2 step 3): 36 + 3 candidates, probe and dolly rules, batches ≤ 32 with ≥ 2 centres, context."""
import itertools
import math

import numpy as np
import pytest

from gigasplat.examples import box_room
from gigasplat.examples import synthetic_canal as canal
from gigasplat.geometry.camera import Camera, look_at
from gigasplat.geometry.proxy import build_proxy
from gigasplat.jobs.prices import api_data
from gigasplat.plan.l0 import (INPUT_ID, depth_points, forward, make_batches, plan_l0, probe_depth,
                               proxy_from_depth)
from gigasplat.plan.visibility import Occupancy

LIMITS = api_data()["limits"]


def occs(splats, v=0.25):
    proxy = build_proxy(splats, v=v, s=0.5)
    return Occupancy.from_proxy(proxy), Occupancy.from_proxy(proxy, dilate=1)


@pytest.fixture(scope="module")
def room_plan():
    occ, near = occs(box_room.make_room(density_per_m2=20.0))
    return plan_l0(box_room.room_camera(), occ, near)


def centres(plan, ids):
    return np.unique(np.round([plan.cameras[i].centre for i in ids], 9), axis=0)


def test_room_candidates(room_plan):
    p = room_plan
    kinds = [c.kind for c in p.candidates]
    assert len(p.candidates) == 39 and kinds.count("rotation") == 36 and kinds.count("dolly") == 3
    assert [c.id for c in p.candidates] == [f"L0-{n:05d}" for n in range(1, 40)]
    assert all(c.kept for c in p.candidates)  # closed room: every probe ray hits, every dolly is free
    assert all(c.hit_fraction == 1.0 for c in p.candidates if c.kind == "rotation")
    c0 = box_room.room_camera()
    by = {(c.yaw_deg, c.pitch_deg): c for c in p.candidates if c.kind == "rotation"}
    assert sorted(by) == sorted(itertools.product(range(0, 360, 30), (-15.0, 0.0, 15.0)))
    np.testing.assert_allclose(forward(by[(0.0, -15.0)].c2w), [math.cos(math.radians(15)), -math.sin(math.radians(15)), 0], atol=1e-12)
    np.testing.assert_allclose(forward(by[(90.0, 0.0)].c2w), [0.0, 0.0, -1.0], atol=1e-12)
    np.testing.assert_allclose(forward(by[(180.0, 15.0)].c2w), [-math.cos(math.radians(15)), math.sin(math.radians(15)), 0], atol=1e-12)
    for c in p.candidates:
        if c.kind == "rotation":
            np.testing.assert_allclose(c.c2w[:3, 3], c0.centre)
        else:
            want = c0.centre + c.step * 0.25 * p.depth_median * np.array([1.0, 0.0, 0.0])
            np.testing.assert_allclose(c.c2w[:3, 3], want, atol=1e-9)
            np.testing.assert_allclose(c.c2w[:3, :3], c0.c2w[:3, :3])
    assert p.depth_centre == pytest.approx(10.0, abs=0.25)  # wall x = 20, camera at x = 10
    assert 5.0 < p.depth_median < 12.0


def test_room_batches(room_plan):
    p = room_plan
    assert len(p.batches) == 2  # ceil(36/30)
    dolly = {c.id for c in p.candidates if c.kind == "dolly"}
    rots = [[t for t in b.targets if t not in dolly] for b in p.batches]
    assert [len(r) for r in rots] == [18, 18]
    assert [sorted(set(b.targets) & dolly) for b in p.batches] == [["L0-00037", "L0-00039"], ["L0-00038"]]
    for b in p.batches:
        assert len(b.targets) <= LIMITS["generate_depth_max_targets"]
        assert len(centres(p, b.targets)) >= 2  # returnDepth needs two camera centres
        assert len(b.context) <= LIMITS["generate_depth_max_context"]
    assert p.batches[0].context == [INPUT_ID]
    ctx = p.batches[1].context
    assert ctx[0] == INPUT_ID and len(ctx) == 11 and set(ctx[1:]) <= set(p.batches[0].targets)
    # nearest by view direction: batch 2 holds yaw 180…330, so batch 1's yaw 150 and yaw 0 frames come first
    yaw = {c.id: c.yaw_deg for c in p.candidates}
    assert {yaw[i] for i in ctx[1:4]} <= {0.0, 150.0}
    assert sorted(t for b in p.batches for t in b.targets) == sorted(p.cameras)
    assert json_stable(p)


def json_stable(p):
    return p.canonical() == p.canonical() and '"batches"' in p.canonical()


def test_make_batches_rules():
    ids = iter(range(100, 200))
    new = lambda: f"L0-{next(ids):05d}"  # noqa: E731
    rot = [f"R{i:02d}" for i in range(36)]
    groups, rep, dropped = make_batches(rot, ["D1", "D2", "D3"], 32, new)
    assert [g[-2:] if len(g) == 20 else g[-1:] for g in groups] == [["D1", "D3"], ["D2"]]
    groups, rep, dropped = make_batches(rot, ["D1"], 32, new)  # one dolly, two batches: repeated with a new id
    assert groups[0][-1] == "D1" and groups[1][-1] == "L0-00100" and rep == {"L0-00100": "D1"}
    groups, rep, dropped = make_batches(rot[:30], ["D1", "D2", "D3"], 32, new)  # 30 + 3 > 32: one dolly dropped
    assert len(groups) == 1 and len(groups[0]) == 32 and dropped == ["D3"]
    groups, _, _ = make_batches(rot + rot[:25], ["D1", "D2"], 32, new)  # 61 rotations: 3 batches of 21/20/20
    assert [sum(t.startswith("R") for t in g) for g in groups] == [21, 20, 20]
    assert all(any(t.startswith(("D", "L0")) for t in g) for g in groups)


def test_canal_rig():
    occ, near = occs(canal.make_canal(density_per_m2=2.0))
    cam = canal.input_camera()
    p = plan_l0(cam, occ, near)
    by = {(c.yaw_deg, c.pitch_deg): c for c in p.candidates if c.kind == "rotation"}
    assert by[(0.0, 0.0)].kept and by[(0.0, -15.0)].kept  # down the canal
    assert not by[(180.0, 0.0)].kept and not by[(180.0, 15.0)].kept  # away from it: open sky and nothing
    assert all((c.hit_fraction >= 0.25) == c.kept for c in by.values())
    assert math.isnan(p.depth_centre)  # the centre ray runs out of the canal's far end
    assert len(p.batches) == 1 and len(centres(p, p.batches[0].targets)) >= 2
    assert len(p.batches[0].targets) <= LIMITS["generate_depth_max_targets"]


def test_depth_unprojection_and_probe():
    cam = Camera.from_hfov("L0-00000", 0, look_at((0.0, 1.0, 5.0), (0.0, 1.0, 0.0)), 60.0, 128, 72)
    depth = np.full((72, 128), 5.0)
    depth[0, 0] = np.nan
    pts = depth_points(cam, depth)
    assert len(pts) == 72 * 128 - 1
    np.testing.assert_allclose(pts[:, 2], 0.0, atol=1e-9)  # z-depth 5 from z = 5 looking −Z: the plane z = 0
    proxy = proxy_from_depth(cam, depth, v=0.1, s=0.5)
    occ = Occupancy.from_proxy(proxy)
    z, zc = probe_depth(occ, cam)
    assert zc == pytest.approx(5.0, abs=0.1) and np.nanmax(np.abs(z - 5.0)) < 0.1
    assert np.isfinite(z).mean() > 0.9
