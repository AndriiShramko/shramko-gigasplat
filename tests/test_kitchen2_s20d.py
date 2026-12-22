"""S20 Z12 and Z2b on lane T's kitchen2 (test-bed worktree, read-only), plan A at budget 24 (max_views 25 with the
photo), default settings.

Z12: known share is counted per generation again (``anchor_mode`` "generation", the default); the requests sent to
Atlas are formed at export by merging consecutive generations into requests of <= 12 views; each view reports whether
its station was shown empty by the photo and earlier requests. Old code (9a8f1c9, S20c): request-level known, kitchen2
A in 7 requests of 1-8 views.

Z2b: the photo station holds up to 3 generated views at pitch 0, >= FOV / 2 apart in yaw from each other and from
the photo, sky and walls as every view, and only in a request that holds >= 2 other positions. Old code: the photo
alone at its station."""
import numpy as np
import pytest

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr

from test_kitchen2_s20 import GRID, PHOTO, photo_pose

pytestmark = pytest.mark.skipif(not (GRID.exists() and PHOTO.exists()), reason="no test-bed kitchen2 grid / photo")


@pytest.fixture(scope="module")
def plan_d():
    grid = tp.load_grid(str(GRID))
    tree = tp.plan(grid, {"max_views": 25, "request_packing": "z12", "known_lo": 0.30},
                   photo_pose())   # S22b: pinned to S20 Z12 requests and known_lo 0.30
    kept = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    return grid, tree, kept


def _requests(tree, kept):
    """The requests as lists of view ids: Z12's export, or (older trees) each generation's own requests."""
    if tree.get("requests") is not None:
        return [list(q["views"]) for q in tree["requests"]]
    first = kept[0]["id"]
    return [[i for i in r if i != first] for g in tree["generations"] for r in g["requests"]
            if [i for i in r if i != first]]


def test_z12_known_per_generation_requests_merged_at_export(plan_d):
    grid, tree, kept = plan_d
    reqs = _requests(tree, kept)
    gen_of = {v["id"]: v["gen"] for v in kept}
    # every kept view but the photo in exactly one request, in generation order, <= 12 per request
    assert [i for q in reqs for i in q] == [v["id"] for v in kept[1:]]
    assert all(1 <= len(q) <= 12 for q in reqs), [len(q) for q in reqs]
    # merged: a request takes the next generation whenever it fits (Z9 on kitchen2 at 24: 2-3 requests)
    sizes = {}
    for v in kept[1:]:
        sizes[v["gen"]] = sizes.get(v["gen"], 0) + 1
    for a, b in zip(reqs, reqs[1:]):
        g = gen_of[b[0]]
        if gen_of[a[-1]] != g:                         # the next request starts a new generation: it did not fit
            assert len(a) + sizes[g] > 12, (len(a), g, sizes[g])
    assert 2 <= len(reqs) <= 3, [len(q) for q in reqs]
    # known per generation, as S19c: no one-hop view, R4 passes on every view
    assert not any(v.get("one_hop") for v in kept)
    rep = tr.check_requirements(tree, grid, tree["settings"])
    r4 = next(r for r in rep["rows"] if r["R"] == "R4")
    assert r4["pass"] is True, r4
    assert tree["settings"]["anchor_mode"] == "generation"
    # the reported column: the share of views whose station the photo and earlier requests do not show empty
    ex = tree["viewer"]["export"]
    flags = [v["station_shown_empty"] for v in kept[1:]]
    assert ex["not_shown_empty_share"] == pytest.approx(round(flags.count(False) / len(flags), 4))
    assert ex["requests"] == len(reqs) and ex["views_per_request"] == [len(q) for q in reqs]


def test_z2b_up_to_three_level_turned_views_at_the_photo_station(plan_d):
    grid, tree, kept = plan_d
    photo = kept[0]
    at = [v for v in kept[1:] if v["node"] == photo["node"]]
    assert 1 <= len(at) <= 3, [v["dir"] for v in at]
    fov = float(tree["settings"]["fov_deg"])
    yaws = [float(photo["yaw_deg"])] + [float(v["yaw_deg"]) for v in at]
    for i, v in enumerate(at, 1):
        assert abs(float(v["pitch_deg"])) < 1e-3, v["dir"]
        for j in range(i):
            d = abs((yaws[i] - yaws[j] + 180.0) % 360.0 - 180.0)
            assert d >= 0.5 * fov - 1e-6, (v["dir"], d, fov)
        assert v["sky_share"] <= tr.SKY_MAX and v["near_share"] <= tr.NEAR_MAX
        assert v["depth_median_m"] >= tr.DEPTH_MIN_M
    # each request holding photo-station views also holds views at >= 2 other positions
    reqs = _requests(tree, kept)
    node = {v["id"]: v["node"] for v in kept}
    for q in reqs:
        if any(node[i] == photo["node"] for i in q):
            assert len({node[i] for i in q if node[i] != photo["node"]}) >= 2, q


def test_z2b_turns_by_exactly_half_the_fov_off_the_trunk_grid():
    """The trunk's yaw grid (360 / ny, ny from the photo's FOV) can miss FOV / 2 by a hair (mexica: 40.0 deg steps,
    FOV / 2 = 40.66), and one grid step further the known share is under the window. Z2b lays its level views at
    exactly FOV / 2 and FOV. kitchen2 at fov_deg 81.3 (photo grid 36 deg) has the same gap."""
    grid = tp.load_grid(str(GRID))
    tree = tp.plan(grid, {"max_views": 25, "fov_deg": 81.3, "known_lo": 0.30}, photo_pose())   # S22b: pinned
    kept = sorted((v for v in tree["views"] if v["order"]), key=lambda v: v["order"])
    at = [v for v in kept[1:] if v["node"] == kept[0]["node"]]
    assert 1 <= len(at) <= 3, [v["dir"] for v in at]
    d = [abs((float(v["yaw_deg"]) - float(kept[0]["yaw_deg"]) + 180.0) % 360.0 - 180.0) for v in at]
    assert all(min(abs(x - 40.65), abs(x - 81.3)) < 1e-3 for x in d), d
