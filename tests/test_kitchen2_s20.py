"""S20 Z1 / Z2 / Z4 / Z5 on lane T's kitchen2 (test-bed worktree, read-only: its grid and photo camera), plan A at
budget 24 (max_views 25 with the photo), default settings. Old code (28d3755, lane T's T1c): 10 of 19 views at the photo
spot, +30 views 56-69 % sky. Skipped without the test-bed files (``GIGASPLAT_TESTBED`` overrides the worktree)."""
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

from gigasplat.api.convert import xyzw_to_matrix
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp

TB = Path(os.environ.get("GIGASPLAT_TESTBED", "C:/dev/gigasplat-wt/test-bed")) / "work" / "t_bed"
GRID, PHOTO = TB / "grid_kitchen2_l1.npz", TB / "photo" / "cameras.json"
pytestmark = pytest.mark.skipif(not (GRID.exists() and PHOTO.exists()), reason="no test-bed kitchen2 grid / photo")


def photo_pose():
    """As test-bed's ``t_plans.photo_pose``: the photo camera (rub) in the raw PLY frame."""
    fr = json.loads(PHOTO.read_text(encoding="utf-8"))["frames"][0]
    e, k = fr["camera"]["extrinsics"], fr["camera"]["intrinsics"]
    c2w = np.eye(4)
    c2w[:3, :3] = xyzw_to_matrix(e["quaternion"])
    c2w[:3, 3] = e["position"]
    f = -c2w[:3, 2]
    return {"c2w": c2w, "position": c2w[:3, 3], "heading": tp.heading_of(f),
            "pitch": math.degrees(math.asin(float(np.clip(f[2], -1, 1)))),
            "hfov": math.degrees(2 * math.atan(k["width"] / 2 / k["fx"]))}


@pytest.fixture(scope="module")
def plan_a():
    grid = tp.load_grid(str(GRID))
    # S20d: Z2 as in S20a (Z2b: s20d). S22: the export copy check off, so the growth rules are tested on the grown
    # generations (on kitchen2 it drops the first gen-2 view, a copy of the photo, and gen 3 becomes gen 2)
    tree = tp.plan(grid, {"max_views": 25, "z2b_photo_views": 0, "copy_drop": False}, photo_pose())
    kept = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    nodes = {n["id"]: n for n in tree["nodes"]}
    return grid, tree, kept, nodes


def _b(grid, S, P, fov):
    P = np.atleast_2d(np.asarray(P, np.float64))
    return pg.spacing(pg.station_depth(grid, P, P[:, 2] - grid.walk_at(P), S["cam_height"], S["max_dist"]), fov)


def test_kitchen2_z2_one_view_at_the_photo_station(plan_a):
    grid, tree, kept, nodes = plan_a
    at = [v["dir"] for v in kept if v["node"] == kept[0]["node"]]
    assert at == [kept[0]["dir"]], at
    p0 = np.asarray(nodes[kept[0]["node"]]["position"], np.float64)
    for v in kept:
        if v.get("gen") == 2:
            p = np.asarray(nodes[v["node"]]["position"], np.float64)
            assert np.linalg.norm(p[:2] - p0[:2]) >= 0.5 * float(_b(grid, tree["settings"], p, [v["fov_h_deg"]])[0])


def test_kitchen2_z1_no_heaps(plan_a):
    """As ``s19_y7pics``: no station with 3 or more stations (itself counted) within 0.5 b (median R7 b) in XY."""
    grid, tree, kept, nodes = plan_a
    ids = list(dict.fromkeys(v["node"] for v in kept))
    P = np.array([nodes[i]["position"] for i in ids], np.float64)
    b = float(np.median(_b(grid, tree["settings"], P, [nodes[i]["fov_h_deg"] for i in ids])))
    d = np.linalg.norm(P[:, None, :2] - P[None, :, :2], axis=2)
    sizes = (d <= 0.5 * b).sum(1)
    assert sizes.max() <= 2, [ids[i] for i in np.flatnonzero(sizes >= 3)]


def test_kitchen2_z4_z5_no_view_into_the_sky_or_a_wall(plan_a):
    grid, tree, kept, nodes = plan_a
    bad = []
    for v in kept[1:]:
        c2w = np.asarray(v["c2w"], np.float64)
        d = tp._base_rays(float(v["fov_h_deg"]), tp.RAYS_W, tp.RAYS_H) @ c2w[:3, :3].T
        hit, t = grid.march(np.repeat(c2w[:3, 3][None], len(d), 0), d, tmax=300.0, maxit=tp.MARCH_MAXIT)
        h = hit >= 0
        sky, near = float((~h & (d[:, 2] >= -1e-9)).mean()), float((h & (t < 0.5)).mean())
        med = float(np.median(t[h])) if h.any() else 0.0
        if sky > 0.25 + 1e-9 or near > 0.30 + 1e-9 or med < 1.0 - 1e-9:
            bad.append((v["id"], v["dir"], round(sky, 3), round(near, 3), round(med, 2)))
    assert len(kept) >= 7 and not bad, (len(kept), bad)
