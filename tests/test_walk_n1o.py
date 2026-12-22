"""N1o (docs/wip/walk-plan.md "## N1o"): the bought request 1 in the plan of the next requests: accepted views
pre-cover, stand as context candidates and go into the fusion as bought; a failed view is never known; bought views
are never bought again; real depth goes into the grid."""
import numpy as np
import pytest
from test_walk_n1f import holed  # noqa: F401 (fixture)
from test_walk_n1l import _plan

from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_plan as wp


def _new(t):
    return [v for v in t["views"] if v.get("order") and not v.get("photo") and v["order"] != 1]


@pytest.fixture(scope="module")
def base(holed):  # noqa: F811
    return _plan(holed, walk_end_sphere=True)[1]


@pytest.fixture(scope="module")
def bought(base):
    """The first half (by order) of the base plan's views: the first is the failed one, the rest are accepted."""
    V = sorted(_new(base), key=lambda v: v["order"])[:max(3, len(_new(base)) // 3)]
    acc = [{"id": v["id"], "c2w": v["c2w"], "fov": float(v["fov_h_deg"])} for v in V[1:]]
    return acc, V[0]["id"]


@pytest.fixture(scope="module")
def replan(holed, bought):  # noqa: F811
    return _plan(holed, walk_end_sphere=True, walk_bought=bought[0])[1]


def test_bought_views_are_in_the_fusion_and_never_bought_again(replan, bought):
    acc, failed = bought
    ids = {b["id"] for b in acc}
    fus = set(replan["fusion"]["frames"])
    assert ids <= fus, sorted(ids - fus)
    new = _new(replan)
    assert not ids & {v["id"] for v in new}
    P = np.array([np.asarray(b["c2w"])[:3, 3] for b in acc])
    for v in new:
        d = float(np.linalg.norm(P - np.asarray(v["c2w"])[:3, 3], axis=1).min())
        assert d >= wp.HIS_MIN_M - 1e-9, (v["id"], d)
    # the failed frame is not known: never fusion-only (bought) and never context, unless the replan bought its pose
    # again as a new view of an earlier request
    assert failed not in set(replan["fusion"].get("fusion_only") or [])
    earlier = set()
    for q in replan["requests"]:
        assert failed not in q["context"] or failed in earlier, q["request"]
        earlier |= set(q["views"])
    assert (replan["viewer"]["walk"].get("bought") or {}).get("views") == len(acc)


def test_context_is_photo_his_bought_or_earlier_requests(replan, bought):
    ids = {b["id"] for b in bought[0]}
    earlier = set()
    for q in replan["requests"]:
        for c in q["context"]:
            assert c == "photo" or c.startswith("his-") or c in ids or c in earlier, (q["request"], c)
        assert len(q["context"]) <= 11
        earlier |= set(q["views"])


def test_verdict_split_keeps_only_accepted():
    v = {"frames": [{"frame": "real/01_N0-S30P0", "verdict": "pass"},
                    {"frame": "real/18_N2-Y90P0", "verdict": "fail", "use_for_context": False},
                    {"frame": "real/19_N2-Y225P-45", "verdict": "warn"},
                    {"frame": "real/20_N3-Y0P0", "verdict": "warn", "use_for_fusion": False}]}
    ok, bad = wb.verdict_split(v)
    assert ok == ["N0-S30P0", "N2-Y225P-45"] and bad == ["N2-Y90P0", "N3-Y0P0"]


class _G:
    """A 10 m cube of 1 m voxels, all unknown (blocked, dist 0)."""
    def __init__(self):
        self.origin, self.vox, self.shape = np.zeros(3), 1.0, (10, 10, 10)
        self.dist = np.zeros(1000, np.uint8)

    def ijk(self, p):
        return np.floor((np.asarray(p) - self.origin) / self.vox).astype(np.int64)

    def inb(self, q):
        return ((q >= 0) & (q < np.array(self.shape))).all(-1)

    def flat(self, q):
        return np.ravel_multi_index(tuple(np.asarray(q).T), self.shape)


def test_add_depth_marks_the_surface_and_carves_unknown_before_it():
    g, known = _G(), np.zeros(1000, bool)
    known[g.flat(np.array([[5, 5, 8]]))] = True                 # his seen-occupied voxel on the ray: not carved
    c2w = np.eye(4)
    c2w[:3, 3] = [5.5, 5.5, 9.5]                                # looking down (-z), z-depth 5 -> surface at z 4.5
    v = {"c2w": c2w.tolist(), "fov": 90.0}
    rep = wb.add_depth(g, known, [v], lambda _: (np.full((1, 1), 5.0, np.float32), None), stride=1)
    f = lambda *ijk: int(g.flat(np.array([ijk]))[0])
    assert known[f(5, 5, 4)] and g.dist[f(5, 5, 4)] == 0
    assert g.dist[f(5, 5, 9)] == 1 and g.dist[f(5, 5, 7)] == 1     # carved: free, smallest clearance
    assert g.dist[f(5, 5, 8)] == 0 and rep["conflicts_vox"] == 1     # his voxel kept
    assert g.dist[f(5, 5, 5)] == 0                                 # the gap before the surface stays
    assert wb.rate_card_credits(28) == 320 and wb.rate_card_credits(0) == 0
