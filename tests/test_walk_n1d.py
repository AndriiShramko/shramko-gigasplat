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


def test_height_stacks_join_each_upper_view_to_the_nearest_lowest_tier_view():
    _, vs, hs = _stack_scene()
    st = vp.height_stacks(vs + hs)
    assert len(st) == len(vs) and sorted(j for s in st for j in s) == list(range(len(vs + hs)))
    assert vp.height_stacks([{"o": [0, 0, 0]}, {"o": [1, 0, 0]}]) == [[0], [1]]     # no tiers: one view each
