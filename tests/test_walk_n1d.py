"""Brief N1d (docs/wip/walk-plan.md, "## N1d"): W7b a request takes the whole height stack over its path segment."""
from types import SimpleNamespace

import numpy as np

from gigasplat.plan import viewer_plan as vp


def _stack_scene():
    """His walk as one line through the photo (x = 0, sees bins -3..3); eye views every 2 m on both sides in the
    alternating wave order (a view at x sees bins x-3..x+3); +48 m views (tier 3) over x = +-4, 8, 12, 16 see the
    valley floor only (bins 1000+x-6..1000+x+6): no cell an eye view or the photo saw (mexica drone 96 / 128)."""
    photo = {"photo": True, "o": [0.0, 0.0, 1.6], "hu4": np.arange(-3, 4), "node": {"id": "N0", "tier": 0}, "dir": "p"}
    xs = [s * 2 * k for k in range(1, 9) for s in (1, -1)]
    vs = [{"photo": False, "o": [float(x), 0.0, 1.6], "hu4": np.arange(x - 3, x + 4),
           "node": {"id": f"E{i}", "tier": 0}, "dir": "Y0P0"} for i, x in enumerate(xs)]
    hs = [{"photo": False, "o": [float(x), 0.0, 49.6], "hu4": np.arange(1000 + x - 6, 1000 + x + 7),
           "node": {"id": f"H{i}", "tier": 3}, "dir": "Y0P-60"} for i, x in enumerate(x for x in xs if x % 4 == 0)]
    for o, e in enumerate(vs + hs, 2):
        e["order"] = o
    return photo, vs, hs


def test_patch_takes_the_height_stack_no_detached_tier():
    photo, vs, hs = _stack_scene()
    me = SimpleNamespace(S={"request_cut": "patch", "request_targets_max": 8, "request_context_max": 3})
    reqs, ctx = vp.ViewerMould.pack(me, [photo] + vs + hs)
    assert sorted(id(e) for r in reqs for e in r) == sorted(id(e) for e in vs + hs)
    assert all(len(r) <= 8 for r in reqs)
    for r in reqs:                                    # no request is a tier alone
        assert any(e["node"]["tier"] == 0 for e in r), [e["node"]["id"] for e in r]
    for h in hs:                                      # each +48 m view goes with the eye view under it
        below = next(e for e in vs if e["o"][0] == h["o"][0])
        assert any(h in r and below in r for r in reqs), h["node"]["id"]
    rep = vp.request_report(reqs, ctx, photo)
    for r in rep[1:]:                                 # every later request is next to generated space and bordered
        assert r["shared_share"] > 0 and r["context_bordering"] >= 1, rep


def _c2w(yaw_deg, pos):
    """rub columns (right, up, back), forward -z = the heading ``yaw_deg`` in the xy plane."""
    a = np.radians(yaw_deg)
    f = np.array([np.cos(a), np.sin(a), 0.0])
    r = np.array([np.sin(a), -np.cos(a), 0.0])
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, [0, 0, 1], -f, pos
    return M


def test_w9_direction_cover_counts_views_within_4m_on_the_band_of_the_sphere():
    from gigasplat.plan import walk_plan as wp
    st = wp.path_stations([[[0, 0, 1.5], [10, 0, 1.5]]], 2.0)
    assert len(st) == 6 and np.allclose(st[:, 0], [0, 2, 4, 6, 8, 10]) and np.allclose(st[:, 2], 1.5)
    ring = [{"c2w": _c2w(y, [0, 0, 1.5]), "fov_h": 90.0, "fov_v": 90.0} for y in (0, 90, 180, 270)]
    r = wp.direction_cover([[0, 0, 1.5]], ring, near=4.0, elev=60.0, ndir=20000)
    c = np.cos(np.radians(np.linspace(-45, 45, 2001)))      # a 90 x 90 frustum reaches elevation atan(cos(az))
    exp = float(np.mean(c / np.sqrt(1 + c * c))) / np.sin(np.radians(60))
    assert abs(r["mean"] - exp) < 0.01, (r["mean"], exp)
    far = [dict(v, c2w=_c2w(y, [5, 0, 1.5])) for v, y in zip(ring, (0, 90, 180, 270))]
    assert wp.direction_cover([[0, 0, 1.5]], far)["mean"] == 0.0                            # 5 m away: none
    one = wp.direction_cover([[0, 0, 1.5], [9, 0, 1.5]], ring[:1], ndir=20000)
    assert one["min"] == 0.0 and one["worst"][0][0] == 1 and abs(one["shares"][0] - exp / 4) < 0.01


def test_w8_his_nearest_frames_first_and_our_bordering_views_keep_slots():
    from gigasplat.plan import walk_plan as wp
    photo, vs = _line_scene()
    me = object.__new__(wp.WalkMould)
    me.S = {"request_cut": "patch", "request_targets_max": 4, "request_context_max": 4}
    me.ctx_mode = "frames"
    me.path = False                                                     # N1o: pack asks for bought views on a path only
    me._his = [{"photo": False, "o": [float(x), 0.5, 1.6], "hu4": np.arange(x - 5, x + 6), "dir": f"{i:03d}",
                "node": {"id": "his"}} for i, x in enumerate(range(-18, 19, 4))]
    reqs, ctx = me.pack([photo] + vs)
    for q, (r, cx) in enumerate(zip(reqs, ctx)):
        his = [c for c in cx if c["node"]["id"] == "his"]
        ours = [c for c in cx if c["node"]["id"] != "his"]
        assert len(cx) <= 4 and cx[:len(his)] == his                    # his frames first
        if q:
            assert len(ours) >= 1, (q, [c["dir"] for c in cx])          # our bordering views keep slots
        O = np.array([e["o"] for e in r])
        dn = sorted(float(np.min(np.linalg.norm(O - np.array(h["o"]), axis=1))) for h in me._his)
        got = [float(np.min(np.linalg.norm(O - np.array(h["o"]), axis=1))) for h in his]
        assert max(got) <= dn[len(his) - 1] + 1e-9                     # the nearest of his frames


def _line_scene():
    photo = {"photo": True, "o": [0.0, 0.0, 1.6], "hu4": np.arange(-3, 4), "node": {"id": "N0"}, "dir": "p"}
    xs = [s * 2 * k for k in range(1, 9) for s in (1, -1)]
    vs = [{"photo": False, "o": [float(x), 0.0, 1.6], "hu4": np.arange(x - 3, x + 4), "node": {"id": f"N{i + 1}"},
           "dir": "Y0P0", "order": i + 2} for i, x in enumerate(xs)]
    return photo, vs


def test_height_stacks_join_each_upper_view_to_the_nearest_lowest_tier_view():
    _, vs, hs = _stack_scene()
    st = vp.height_stacks(vs + hs)
    assert len(st) == len(vs) and sorted(j for s in st for j in s) == list(range(len(vs + hs)))
    assert vp.height_stacks([{"o": [0, 0, 0]}, {"o": [1, 0, 0]}]) == [[0], [1]]     # no tiers: one view each
