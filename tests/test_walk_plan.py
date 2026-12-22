"""Walk plan (docs/wip/walk-plan.md): stations along his walk, foot and drone, his frames as context or poses only.

Synthetic scene: the S18 bridge (valley floor z 0, deck z 8 across y 8..12, side walls), two lines of his cameras
3 m over the deck: line A along the whole deck (2 m steps), line B a branch from A's x 16 with 0.8 m steps (he walked
x 16..26 twice and more densely). The real check of his mexica frame runs when the lane inputs are on this machine."""
import json
import math
import pathlib

import numpy as np
import pytest
from test_order_zone_s18 import DECK_Z, bridge_points
from test_tree_plan_s16 import make_grid

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import walk_plan as wp

EYE = DECK_Z + 1.6
PHOTO = {"position": np.array([4.0, 10.0, EYE]), "heading": 0.0, "pitch": 0.0, "hfov": 81.0}
A = [[x, 10.0, DECK_Z + 3.0] for x in np.arange(4.0, 26.1, 2.0)]
B = [[16.0 + 0.8 * k, 8.8, DECK_Z + 3.0] for k in range(1, 13)]
CAP = 13


def _frames():
    out = []
    for i, p in enumerate(A + B):
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = tp.cam_rot(0.0 if i < len(A) else 180.0, 0.0), p
        out.append({"id": i, "c2w": c2w, "fov": 120.0, "position": np.asarray(p, np.float64)})
    return out


@pytest.fixture(scope="module")
def bridge():
    return make_grid(bridge_points())


def _plan(bridge, variant, **kw):
    S = {"growth": "mould", "objective": "viewer", "max_views": CAP, **wp.walk_settings(_frames(), variant=variant)}
    S.update(kw)
    return tp.plan(bridge, S, dict(PHOTO))


@pytest.fixture(scope="module")
def foot(bridge):
    return _plan(bridge, "foot")


@pytest.fixture(scope="module")
def drone(bridge):
    return _plan(bridge, "drone", walk_tiers_m=[3.0, 6.0])


def _seg_dist(p, lines):
    best = np.inf
    for L in lines:
        L = np.asarray(L, np.float64)[:, :2]
        for a, b in zip(L[:-1], L[1:]):
            t = np.clip(np.dot(p[:2] - a, b - a) / max(np.dot(b - a, b - a), 1e-12), 0, 1)
            best = min(best, float(np.linalg.norm(p[:2] - (a + t * (b - a)))))
    return best


def test_walk_lines_split_at_the_branch():
    lines = wp.walk_lines(np.array(A + B))
    assert lines == [list(range(len(A))), [A.index([16.0, 10.0, DECK_Z + 3.0])] + list(range(len(A), len(A) + len(B)))]


def test_rub_to_plan_maps_atlas_up_to_the_ply_frame_and_back():
    M = wp.rub_to_plan(np.eye(4))                     # raw PLY is upside down (S17 G1): rub +y -> -z before frame_fix
    assert np.allclose(M @ [0, 1, 0], [0, 0, -1]) and np.allclose(M @ [1, 0, 0], [1, 0, 0])
    ff = np.diag([1.0, -1.0, -1.0, 1.0])              # frame_fix 180 deg about X: rub up -> +z
    assert np.allclose(wp.rub_to_plan(ff) @ [0, 1, 0], [0, 0, 1])


def test_foot_stations_stand_on_his_lines_at_eye_height(bridge, foot):
    w = foot["viewer"]["walk"]
    assert w["variant"] == "foot" and w["lines"] == 2 and w["stations"] > 0
    nodes = foot["nodes"][1:]
    assert nodes, "no station beyond the photo"
    for n in nodes:
        p = np.asarray(n["position"])
        assert _seg_dist(p, [[a for a in A], [A[6]] + B]) < 0.05, n["id"]
        g = float(bridge.ground_below(p[None])[0])   # the deck top face under the station
        assert abs(g - DECK_Z) < 0.5 and abs(p[2] - g - 1.6) < 0.01, (n["id"], p, g)   # eye height (he flew 3 m up)


def test_foot_fits_the_cap_and_exports_requests(foot):
    assert 1 < foot["n_generated"] <= CAP
    assert foot.get("requests") and all(len(q["views"]) <= 32 for q in foot["requests"])
    assert all(not any(c.startswith("his-") for c in q["context"]) for q in foot["requests"])   # default: poses
    assert foot["viewer"]["walk"]["copy_vs_his"]["targets"] == foot["n_generated"] - 1


def test_station_density_follows_his_walk(bridge):
    S = tp.normalize_settings({"growth": "mould", "objective": "viewer", "max_views": CAP,
                               **wp.walk_settings(_frames(), variant="foot")})
    P = wp.WalkMould(bridge, S)
    P.run(dict(PHOTO))
    C = P.C
    x = C["pos"][:, 0]
    dense, sparse = ((x >= 16) & (x <= 26)).sum() / 10.0, ((x >= 4) & (x < 16)).sum() / 12.0
    assert dense > 1.3 * sparse, (dense, sparse)
    w = P.walk_extra["w"][:len(x)]
    assert w[x >= 17].mean() > w[x < 15].mean()


def test_drone_adds_tiers_over_the_ground_under_his_line(bridge, drone):
    tiers = {t["tier"]: t for t in drone["viewer"]["walk"]["tiers"]}
    assert set(tiers) == {0, 1, 2} and all(t["stations"] > 0 for t in tiers.values())
    ring = {v["node"] for v in drone["views"] if v.get("ring_goal")}
    zs = {round(n["position"][2] - float(bridge.ground_below(np.asarray(n["position"])[None])[0]), 2)
          for n in drone["nodes"][1:] if n["id"] not in ring}
    assert zs <= {1.6, 3.0, 6.0} and len(zs) >= 2, zs
    assert drone["viewer"]["walk"]["variant"] == "drone" and drone["n_generated"] <= CAP


def test_his_frames_as_context_when_asked(bridge):
    t = _plan(bridge, "foot", walk_context="frames")
    ctx = [c for q in t["requests"] for c in q["context"]]
    assert any(c.startswith("his-") for c in ctx)
    assert all(len(q["context"]) <= 11 for q in t["requests"])     # photo + request_context_max (10)


# ---------------------------------------------------------------- N1b W1: reach follows his walk
# Two decks (floor z 0, x 0..10 and x 12..22, y 0..8) parted by a closed 14.5 m wall (above the field's 13.8 m band)
# that reaches 6 m past the floor on both sides (beyond the walk fill): the photo's field cannot reach deck B; he flew
# over the wall (16.5 m) and down to deck B, every segment in free air. Sparse wall faces keep the floor the ground plane.
DECK_A, DECK_B, WALL_H = (0.0, 10.0), (12.0, 22.0), 14.5
AIR = ([[x, 4.0, 3.0] for x in (2.0, 4.0, 6.0, 8.0)] + [[9.0, 4.0, 10.0], [9.5, 4.0, 16.5], [11.0, 4.0, 16.5],
                                                        [12.5, 4.0, 16.5], [13.0, 4.0, 10.0]]
       + [[x, 4.0, 3.0] for x in (14.0, 16.0, 18.0, 20.0)])
AIR_PHOTO = {"position": np.array([2.0, 4.0, 1.6]), "heading": 0.0, "pitch": 0.0, "hfov": 81.0}


def _air_frames():
    out = []
    for i, p in enumerate(AIR):
        c2w = np.eye(4)
        c2w[:3, :3], c2w[:3, 3] = tp.cam_rot(0.0, 0.0), p
        out.append({"id": i, "c2w": c2w, "fov": 120.0, "position": np.asarray(p, np.float64)})
    return out


@pytest.fixture(scope="module")
def decks():
    from test_order_zone_s18 import _plane
    flat = lambda z: lambda a, b: np.c_[a, b, np.full(len(a), z)]          # noqa: E731
    face = lambda x: lambda a, b: np.c_[np.full(len(a), x), a, b]          # noqa: E731
    pts = np.concatenate([_plane(DECK_A[0], DECK_B[1], 0.0, 8.0, 0.07, flat(0.0)),
                          _plane(DECK_A[1], DECK_B[0], -6.0, 14.0, 0.2, flat(WALL_H))]
                         + [_plane(-6.0, 14.0, 0.0, WALL_H, 0.2, face(x)) for x in (DECK_A[1], DECK_B[0])])
    return make_grid(pts)


def _air_stations(grid, variant, **kw):
    S = tp.normalize_settings({"growth": "mould", "objective": "viewer", "max_views": CAP,
                               **wp.walk_settings(_air_frames(), lines=[list(range(len(AIR)))], variant=variant),
                               **kw})
    P = wp.WalkMould(grid, S)
    P.run(dict(AIR_PHOTO))
    return P


@pytest.mark.parametrize("variant", ["foot", "drone"])
def test_reach_follows_his_walk_across_the_air(decks, variant):
    tiers = {"walk_tiers_m": [3.0, 6.0]} if variant == "drone" else {}
    P = _air_stations(decks, variant, **tiers)
    x = P.C["pos"][:, 0]
    assert (x <= DECK_A[1]).any() and (x >= DECK_B[0]).any(), x       # stations on both decks
    r = P.walk_info["reach"]
    assert r["mode"] == "walk" and r["segments_free"] == r["segments"] == len(AIR) - 1 and r["seeds_in_band"] > 0
    assert np.isfinite(P.C["geo"]).all()
    P0 = _air_stations(decks, variant, walk_reach="photo", **tiers)    # N1 reach (photo only) stays as a setting
    assert (P0.C["pos"][:, 0] <= DECK_A[1]).any() and not (P0.C["pos"][:, 0] >= DECK_B[0]).any()


# ---------------------------------------------------------------- his mexica frame (lane inputs, read-only)
WEB = pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web/cameras.json")
HIS = pathlib.Path("C:/dev/gigasplat-wt/s17-calib/work/s17_calib/web65/tree.json")


@pytest.mark.skipif(not (WEB.exists() and HIS.exists()), reason="lane inputs not on this machine")
def test_his_65_land_on_the_planner_frame():
    his = json.loads(HIS.read_text(encoding="utf-8"))
    fr = wp.load_atlas_walk(WEB, his["frame_fix"])
    vs = sorted((v for v in his["views"] if v.get("order")), key=lambda v: v["order"])
    assert len(fr) == len(vs) == 65
    P = np.array([f["position"] for f in fr])
    Q = np.array([np.asarray(v["c2w"])[:3, 3] for v in vs])
    assert np.abs(P - Q).max() < 1e-3                 # the calibration's planner-frame cameras, every one
    c0 = np.asarray(vs[0]["c2w"])                     # the planner's photo pose (s18_run.mexica: his first view)
    f0 = fr[0]["c2w"]
    assert np.linalg.norm(f0[:3, 3] - c0[:3, 3]) < 1e-3
    assert math.degrees(math.acos(np.clip(-f0[:3, 2] @ -c0[:3, 2], -1, 1))) < 0.1
    assert abs(fr[0]["fov"] - float(vs[0]["fov_h_deg"])) < 0.01
