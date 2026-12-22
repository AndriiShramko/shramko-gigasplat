"""Brief N1c (docs/wip/walk-plan.md, "## N1c"): W6 pruning keeps the pairs it counts, W4 the cap sweep and Z14
packing beyond 32 targets, W5 his web frames as fusion-only frames in the export."""
import math
from types import SimpleNamespace

import numpy as np
import pytest
from test_walk_plan import _plan, bridge  # noqa: F401  (the bridge fixture)

from gigasplat.plan import cap_sweep as cs
from gigasplat.plan import viewer_plan as vp


def _dir(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a), 0.0])


# ---------------------------------------------------------------- W6: the pruning's pair accounting
def test_prune_keeps_a_view_that_holds_the_only_pair_of_targets_seen_three_times():
    """V4 prunes a view only while its removal costs < prune_min_weight of covered-or-paired weight. The cost of the
    pairs (``crit``) reads each target's pair edges by ``searchsorted`` on the edge target ids; the edges were built
    per number of covering views (2, 3, ...), so the ids were not sorted and targets seen by 3+ views lost their
    edges: a view holding their only good pair cost 0 and was pruned (mexica foot N1b: 14 views pruned at < 0.002
    each, paired weight 0.447 -> 0.356)."""
    T = 20
    tpos = np.zeros((T, 3))
    W = np.full(T, 1.0 / T)
    # targets 0..9 (A): views 0, 1, 2; the only good pair is (0, 1) at 30 deg, view 2 stands 90 deg off both
    # targets 10..19 (B): views 3, 4, a good pair at 20 deg
    cams = np.array([10 * _dir(0), 10 * _dir(30), 10 * _dir(120), 10 * _dir(200), 10 * _dir(220)])
    tcs = [np.arange(10), np.arange(10), np.arange(10), np.arange(10, 20), np.arange(10, 20)]
    kept, info = vp.prune_viewer(tcs, cams, tpos, W, 0.01, fixed=[0])
    assert kept[1] and kept[3] and kept[4], (kept, info)
    assert not kept[2]                                # no unique target, no pair: the one free view goes
    assert info["weight_paired_after"] == info["weight_paired_before"] == 1.0
    # the invariant: every step costs < min_w, so the loss is below steps x min_w
    loss = (info["weight_covered_before"] - info["weight_covered_after"] +
            info["weight_paired_before"] - info["weight_paired_after"])
    assert loss <= info["steps"] * 0.01 + 1e-9


def test_prune_loss_stays_under_steps_times_the_floor_on_random_views():
    rng = np.random.default_rng(3)
    T, n = 400, 30
    tpos = rng.normal(size=(T, 3))
    cams = rng.normal(size=(n, 3)) * 6
    W = rng.random(T)
    W /= W.sum()
    tcs = [np.sort(rng.choice(T, rng.integers(20, 90), replace=False)) for _ in range(n)]
    for mw in (0.002, 0.01, 0.03):
        kept, info = vp.prune_viewer(tcs, cams, tpos, W, mw, fixed=[0])
        loss = (info["weight_covered_before"] - info["weight_covered_after"] +
                info["weight_paired_before"] - info["weight_paired_after"])
        assert loss <= info["steps"] * mw + 1e-3, (mw, loss, info)


# ---------------------------------------------------------------- W4: the elbow
def test_elbow_picks_the_smallest_cap_after_which_32_more_add_under_002():
    assert cs.elbow_cap({32: 0.70, 64: 0.76, 96: 0.775, 128: 0.78})[0] == 64
    assert cs.elbow_cap({32: 0.70, 64: 0.71, 96: 0.80, 128: 0.81})[0] == 32
    c, why = cs.elbow_cap({32: 0.50, 64: 0.60, 96: 0.70, 128: 0.80})
    assert c == 128 and "largest" in why
    r = cs.sweep(lambda cap: {"coverage": {32: 0.6, 64: 0.65, 96: 0.66, 128: 0.665}[cap]})
    assert r["cap"] == 64 and sorted(r["rows"]) == [32, 64, 96, 128]


# ---------------------------------------------------------------- W7: requests cut the mould way
def _line_scene():
    """His walk as one line through the photo (x = 0, sees bins -3..3); views every 2 m on both sides, the wave order
    alternates sides (+2, -2, +4, -4, ...): one wave shell lies on opposite ends. A view at x sees bins x-3..x+3."""
    photo = {"photo": True, "o": [0.0, 0.0, 1.6], "hu4": np.arange(-3, 4), "node": {"id": "N0"}, "dir": "p"}
    xs = [s * 2 * k for k in range(1, 9) for s in (1, -1)]
    vs = [{"photo": False, "o": [float(x), 0.0, 1.6], "hu4": np.arange(x - 3, x + 4), "node": {"id": f"N{i + 1}"},
           "dir": "Y0P0", "order": i + 2} for i, x in enumerate(xs)]
    return photo, vs


def _pack(cut, kgen, tmax=4, cmax=2):
    me = SimpleNamespace(S={"request_cut": cut, "request_targets_max": tmax, "request_context_max": cmax})
    return vp.ViewerMould.pack(me, kgen)


def test_patch_cut_keeps_each_request_on_one_side_and_next_to_generated_space():
    photo, vs = _line_scene()
    kgen = [photo] + vs
    plain = vp.request_report(*_pack("plain", kgen), photo)
    reqs, ctx = _pack("patch", kgen)                  # the default cut
    rep = vp.request_report(reqs, ctx, photo)
    assert max(r["spread_m"] for r in plain) >= 24    # the plain cut spans opposite ends (the W7 defect)
    assert [len(r) for r in reqs] == [4, 4, 4, 4] and all(len(c) <= 2 for c in ctx)
    assert sorted(id(e) for r in reqs for e in r) == sorted(id(e) for e in vs)
    assert max(r["spread_m"] for r in rep) <= 6.0 + 1e-9, rep
    assert vs[0] in reqs[0]                           # (c) the first request starts at the wave's first view
    for r in rep[1:]:                                 # (a, b) next to generated space, bordered by its context
        assert r["shared_share"] > 0 and r["context_bordering"] >= 1 and r["views_bordered"] >= 1, rep


def test_cross_request_pair_share():
    tpos = np.zeros((2, 3))
    cams = [10 * _dir(0), 10 * _dir(30), 10 * _dir(60)]
    tcs = [np.array([0]), np.array([0, 1]), np.array([1])]
    W = np.array([0.5, 0.5])
    assert vp.cross_pair_share(tcs, cams, [0, 1, 1], tpos, W) == 0.0    # the photo is in every request
    assert vp.cross_pair_share(tcs, cams, [1, 1, 2], tpos, W) == 0.5
    assert vp.cross_pair_share(tcs, cams, [1, 2, 3], tpos, W) == 1.0


def test_walk_plan_over_the_request_limit_goes_out_in_valid_patches(bridge):
    t = _plan(bridge, "foot", request_targets_max=4)
    ex = t["viewer"]["export"]
    n = t["n_generated"] - 1
    assert n > 8 and ex["cut"] == "patch" and len(t["requests"]) == -(-n // 4)
    assert all(len(q["views"]) <= 4 and len(q["context"]) <= 11 and q["context"][0] == "photo" for q in t["requests"])
    assert len({v for q in t["requests"] for v in q["views"]}) == n
    assert isinstance(ex["cross_pair_share"], float) and len(ex["per_request"]) == len(t["requests"])


# ---------------------------------------------------------------- W5: his frames into the fusion only
def test_his_frames_go_into_the_fusion_never_into_context(bridge, monkeypatch):
    t = _plan(bridge, "foot")
    fu, his = t["fusion"], [f"his-{i:03d}" for i in range(1, 24)]
    views = [v for q in t["requests"] for v in q["views"]]
    assert fu["fusion_only"] == his and fu["frames"] == ["photo"] + his + views and fu["max"] == 512
    assert t["viewer"]["export"]["fusion"] == {"frames": 1 + 23 + len(views), "fusion_only": 23,
                                               "new_views": len(views), "max": 512, "ok": True}
    assert not any(c.startswith("his") for q in t["requests"] for c in q["context"])
    monkeypatch.setattr(vp, "FUSION_MAX", 1 + 23 + len(views) - 1)
    with pytest.raises(ValueError, match="fusion export"):
        _plan(bridge, "foot")
