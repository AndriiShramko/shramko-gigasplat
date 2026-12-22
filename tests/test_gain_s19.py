"""S19 Y6 amendment (docs/wip/growth-tree-s16.md; lane Q findings 2 and 5): the GSD floor and the pair stop at R = 2.

- GSD floor: no reward for GSD finer than 30 mm/px. In the measure, vppd uses max(GSD, 30 mm), so in a 20 m hall,
  where every viewer stands nearer than 25.8 m to every target, no target is covered at detail (vppd >= 15), however
  close the camera stands, while plain coverage at need x 1 stays.
- Pair stop: the pair gain (and the plan's pair flag) comes only from a target's second covering view; a third view
  that would make a good pair with the first two gains nothing.
The brief's Status names the negative control against ffe0986."""
import math
from types import SimpleNamespace

import numpy as np
from test_tree_plan_s16 import box_points, hall_points, make_grid

from gigasplat.plan import viewer_cover as vc
from gigasplat.plan import viewer_plan as vp

DECK = (5.0, 15.0, 3.0, 7.0, 0.0, 2.0)


def _view(c, fwd, hfov=60.0):
    f = np.asarray(fwd, float) / np.linalg.norm(fwd)
    Z = -f
    X = np.cross(np.array([0.0, 0.0, 1.0]), Z)
    X /= np.linalg.norm(X)
    Y = np.cross(Z, X)
    return {"id": "t", "c": np.asarray(c, float), "R": np.c_[X, Y, Z], "hfov": hfov, "w": vc.ATLAS_W,
            "h": vc.ATLAS_H, "pitch": float(np.degrees(np.arcsin(f[2])))}


def test_gsd_floor_and_pair_stop_at_r2():
    # --- GSD floor in the measure: near cameras (GSD ~2 mm/px) cover, but nothing reaches vppd 15 in a 20 m hall
    hall = make_grid(np.concatenate([hall_points(L=20.0, W=10.0, H=3.0), box_points(*DECK)]))
    Z, _ = vc.viewer_zone(hall, [2.0, 5.0, 1.6])
    vps, tier = vc.zone_viewpoints(hall, Z)
    tg = vc.Targets(hall, vps, tier)
    lim = vc.VPPD_MIN * 0.030 * 180.0 / math.pi                    # 25.8 m: nearer viewers cannot reach vppd 15
    assert float(tg.view_dist.max()) < lim
    views = [_view([3.0, 1.5, 1.6], [1.0, 0.0, 0.0]), _view([3.0, 8.5, 1.6], [1.0, 0.0, 0.0])]
    rep, cov, _ = vc.evaluate(hall, tg, views, gsd_floor_m=vc.GSD_FLOOR_M)   # S20 Z6: the floor is now a setting
    assert rep["coverage"] > 0.02
    detail = rep["coverage_at_detail"]
    assert detail == 0.0 and rep["vppd15_share_of_covered"] == 0.0, f"at detail {detail} under the 30 mm floor"
    assert vc.evaluate(hall, tg, views)[0]["vppd15_share_of_covered_floor30"] == 0.0     # default 0: reported at 30
    _gains_stop_at_r2()


def _gains_stop_at_r2():

    # --- pair stop at R = 2: target 0 has 1 view, target 1 has 2 views (same direction, no pair yet)
    u = np.array([1.0, 0.0, 0.0])
    obs = np.zeros((2, vp.PAIR_OBS, 3), np.float32)
    obs[0, 0] = obs[1, 0] = obs[1, 1] = u
    st = SimpleNamespace(tW=np.array([0.25, 0.75]), tcov=np.array([True, True]), tpair=np.zeros(2, bool),
                         tobs=obs, tnobs=np.array([1, 2], np.int64), tpos=np.zeros((2, 3)))
    a = math.radians(20.0)                                         # 20 deg from both: a good pair (11.25-45)
    cam = 10.0 * np.array([math.cos(a), math.sin(a), 0.0])
    A = {"tc": [np.array([0, 1], np.int64)], "o": cam[None]}
    g = vp.ViewerMould.gains(st, A, [0])
    assert abs(float(g[0]) - 0.25 * vp.GAIN_UNITS) < 1e-6, g[0] / vp.GAIN_UNITS   # only target 0's 2nd view gains
    vp.ViewerMould.observe_targets(st, A["tc"][0], cam)
    assert st.tpair.tolist() == [True, False]                      # the third view of target 1 completes no pair
    assert st.tnobs.tolist() == [2, 3]
