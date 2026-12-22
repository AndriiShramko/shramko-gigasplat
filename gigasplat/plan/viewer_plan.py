"""S18 mould planner on the viewer measure (docs/wip/growth-tree-s16.md, "Decisions S18", V1-V4).

``ViewerMould`` is the S17 mould (``mould_plan.MouldPlanner``: stations, bands, rounds, the Atlas gate, generations,
the budget) with the objective moved from the 20 m reach cells to the viewer measure of ``viewer_cover`` (lane
s17-calib, M1-M3). ``tree_plan.plan`` uses it when ``growth`` is "mould" and ``objective`` is "viewer" (the default);
``objective = "reach"`` keeps the S17 planner.

- V1 targets: the surface a viewer sees from the M1 zone of the trunk, at eye height plus the ``tiers_up`` layers,
  need x 2 (``viewer_cover.NEED_FACTOR``) at the Atlas output width 1,280 x 720 px. A uniform sample of at most
  ``VIEWER_SAMPLE`` targets (seed 0) carries the plan; weights are the viewers' solid angles, as shares of the total.
  Gain of a view = the weight of the targets it newly covers + the weight of covered targets that get their first good
  pair from it (11.25-45 deg, Smith 2018), in ``GAIN_UNITS`` per total weight; growth stops under ``min_gain_weight``.
- Covered, for planning: in the frustum (2 % border), GSD at 1,280 px within the target's need, incidence <= 75 deg or
  within 30 deg of the viewer's line (the ``viewer_cover`` rules), and visible from the station: no further than the
  station's cube-map depth in its direction + ``VIS_TOL_VOX`` voxels + ``VIS_TOL_REL`` of the distance (ours: one
  6 x 24 x 24 ray cube per station, cached, instead of one ray per target; the report uses ``viewer_cover.evaluate``
  with exact rays).
- Ground (ours): the M1 zone overrides the walk map where it is defined, because a viewer stands where the trunk
  stands (on mexica the walk map is the valley floor and his frame 0 stands on the bridge). The zone grows from the
  photo position when it stands free over a surface that is not under the walk map, else from the S16 trunk.
- V2 FOV: each view direction of a band station is a candidate at every ``VIEW_FOVS`` value up to the station's
  schedule FOV (so schedule 144 offers 90 / 120 / 144 and schedule 120 offers 90 / 120); the default schedule is
  "photo:1,144:*" (``tree_plan.VIEWER_DEFAULTS``) and the trunk's wide views are ``trunk_fill_fov`` (144).
- V4 pruning (``prune_viewer``), sequential as F3: drop the view whose removal costs the least covered-or-paired target
  weight while that cost is under ``prune_min_weight``, recount the views that share its targets, repeat; the photo
  stays; a view whose removal would drop a later view under the Atlas gate stays for good (F3, H10 rule (ii)).
  Pairs are checked among the first ``PRUNE_PAIR_CAP`` covering views of a target (by order).
The Atlas gate (known share of a view's rays, S17b D2) of the coarse candidate casts stays on grid cells cast to
``VIEW_TMAX``; it only pre-filters and ranks.

S18c (docs/wip/growth-tree-s16.md, "Decisions S18c"):
- W1 a view enters only if its known share >= ``mp.GATE`` computed as R4 computes it (``pg.cast_views`` to max_dist,
  RAYS_W x RAYS_H, the share of hitting rays whose cell an earlier view hit), except that a view with fewer than
  ``SKY_HITS`` hitting rays (mostly sky) gets known 0 and never enters. Growth compares against the views of earlier
  rounds only (a subset of its predecessors in the final order, so R4's value is never lower); pruning keeps the gate
  on the same cells; a last exact pass in the final order drops any view still under it.
- W2 spacing uses R7's b: ``pg.spacing`` of ``pg.station_depth`` on the original walk map (not the M1 zone), and the
  spacing rules (E3 0.5 b, F1) rule a station out before its views are scored, each round.
- W3 F1 compares phases: the trunk phase (generations 1..T) is phase 1, the first band generation phase 2.

S19 (docs/wip/growth-tree-s16.md, "Decisions S19", Y1-Y8; vault research note 07, rules P1-P15):
- Y1 one FOV: every generated view takes ``fov_deg`` (0 = the photo's FOV when it lies in ``FOV_RANGE``, else
  ``FOV_FALLBACK``); up / down layers take ``fov_up`` / ``fov_down`` (0 = ``fov_deg``); no per-view FOV candidates.
  Y8 ``trunk_widen``: the first view stands at the photo's position at ``fov_deg`` and replaces the photo.
- Y2 one view per station (``node_views_max`` 1, settable up to 3; extra views of a station differ in yaw by >= FOV / 2)
  and no two stations closer than 0.5 b in 3D, whichever layer (``spacing_at``).
- Y3 a view enters with known in [``KNOWN_LO``, ``KNOWN_HI``], ranked by ``prefer`` (1 at 0.5); above ``KNOWN_HI`` only
  as a second look: it completes good pairs (>= the gain floor) on targets nearer than its median depth.
- Y4 a round is one request of at most ``round_views_max`` views: ``round_anchors`` anchors farthest-first (the largest
  minimum 3D distance to every station so far), then by gain; known against the views of earlier rounds only (the
  trunk and its steps are rounds too); one request per generation.
- Y5 ``look_back``: after the outward rounds one closing round; per ``LOOK_SECTORS`` azimuth sector around the trunk the
  station farthest by geodesic distance is the far end, and a new station within ``LOOK_REACH_B`` x b of it looks back
  at the trunk when the view passes Y3 and adds weight.
- Y6 the targets' need is x ``viewer_cover.NEED_FACTOR`` (1, display-limited), never finer than
  ``viewer_cover.GSD_FLOOR_M`` (30 mm/px; a guard: the need is >= 80 mm/px at x 1); the pair gain stops at R = 2
  (``PAIR_R``): only a target's second covering view can complete its pair (gain, second look, ``tpair``).

S20 (docs/wip/s20-decisions.md):
- Z6 the need floor is the per-scene setting ``gsd_floor_mm`` (default 0, off); 30 mm/px was mexica's.
- Z2 no generated view at the photo's station (``trunk_extra`` False; with ``trunk_widen`` its one wide view replaces
  the photo there); every station of the first request (generation 2) stands >= 0.5 b from it in XY.
- Z1 at most 2 stations in any station's XY disk of radius 0.5 b, all tiers counted; the second on another tier.
- Z4 / Z5 a view is refused when its full cast (the one its known and gain use) has sky share > 0.25 (no hit at or
  above the horizon), near share > 0.30 (hits within 0.5 m) or median hit depth < 1.0 m (``tr.shares_ok``); R13 / R14.
"""
import copy
import heapq
import math
import time

import numpy as np

from gigasplat.plan import heaps
from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr
from gigasplat.plan import viewer_cover as vc
from gigasplat.plan.tree_order import los_free

VIEW_FOVS = (90.0, 120.0, 144.0)      # V2
VIEWER_SAMPLE = 30_000                # targets that carry the plan (ours)
GAIN_UNITS = 1.0e5                    # gain per total target weight (ours; min_new_cells is set to the floor in these)
VIEW_TMAX = 300.0                     # rays of views and station cubes (the calibration's TMAX)
VIS_N = 24                            # station cube texels per face edge (as the viewer measure)
VIS_TOL_VOX, VIS_TOL_REL = 2.0, 0.08  # ours
GPX_FLOOR = 2.0 * math.tan(math.radians(20.0)) / vc.ATLAS_W   # a station keeps targets a 40 deg frame could resolve
PAIR_OBS = 4                          # camera directions kept per target for the pair test
PAIR_R = 2                            # S19 Y6 amendment (lane Q finding 5): a pair gains only as the target's 2nd view
PRUNE_PAIR_CAP = 8
FUSION_MAX = 512                        # N1c W5: posed frames of one refined recon (api.models PosedRGBDAsset list)
_A8 = np.radians(np.arange(0, 360, 45))
R1_PROBES = np.r_[[[0.0, 0.0, 0.0], [0.0, 0.0, -tp.OFFSET]],     # S19c: where a station's view origins can be
                  np.c_[tp.OFFSET * np.cos(_A8), tp.OFFSET * np.sin(_A8), np.full(8, -tp.OFFSET)]]
CACHE_MAX = 600
FULL_CACHE_MAX = 1500                 # S19c: try_emit's full casts
_LO, _HI = math.cos(math.radians(vc.PAIR_DEG[1])), math.cos(math.radians(vc.PAIR_DEG[0]))
_CH = 500_000
KNOWN_LO, KNOWN_HI, KNOWN_PREF = tr.KNOWN_LO, tr.KNOWN_HI, 0.5    # S19 Y3 (P3)
FOV_RANGE, FOV_FALLBACK = (60.0, 110.0), 80.0                    # S19 Y1 (P1)
REQ_MIN = 6                                                      # S20 Z3: a request holds 6-12 views
EMPTY_MARGIN_M = 0.5                                             # S20 Z11: a station stands >= 0.5 m before a hit
Z7_K = 2.6                                                       # S20 Z7: b_eff = sqrt(A_zone / (2.6 cap))
Z8_STEPS = (0.5, 0.25)                                           # S20 Z8a: fractions of station -> nearest empty cell
CHAIN_CELL_M = 0.5                                               # S21 Z13a: cell of the chains' free-space grid (ours)
_OFF8 = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
LOOK_SECTORS = 8                                               # S19 Y5: the outermost clusters, 45 deg sectors (ours)
LOOK_REACH_B = 2.0                                               # S19 Y5: a look-back station within 2 b of the far end


def _nearest(A, B, chunk=4096):
    """For each point of A (N x 2) its nearest point of B (M x 2): (distance, index); chunked numpy (no scipy in the
    planner's venv)."""
    A, B = np.asarray(A, np.float64), np.asarray(B, np.float64)
    chunk = max(1, min(chunk, 4_000_000 // max(1, len(B))))       # <= ~100 MB a chunk (4096 x 17722 took 1.1 GB)
    d, j = np.empty(len(A)), np.empty(len(A), np.int64)
    for i in range(0, len(A), chunk):
        D = ((A[i:i + chunk, None, :] - B[None]) ** 2).sum(2)
        j[i:i + chunk] = D.argmin(1)
        d[i:i + chunk] = np.sqrt(D[np.arange(len(D)), j[i:i + chunk]])
    return d, j


def geodist(F, src, h, E=None):
    """S21 Z13a: shortest-path length inside the free cells ``F`` (8 neighbours, steps h and h sqrt 2) from the
    ``src`` cells; inf where F does not connect them. Relaxed to a fixed point (numpy only)."""
    D = np.full(F.shape, np.inf)
    D[src & F] = 0.0
    nx, ny = F.shape
    for _ in range(F.size):
        Dn = D.copy()
        for di, dj in _OFF8:
            w = h * (math.sqrt(2.0) if di and dj else 1.0)
            a, b = slice(max(di, 0), nx + min(di, 0)), slice(max(dj, 0), ny + min(dj, 0))
            a0, b0 = slice(max(-di, 0), nx + min(-di, 0)), slice(max(-dj, 0), ny + min(-dj, 0))
            c = D[a0, b0] + w
            if E is not None:                         # only along edges with a free line of sight
                c[~E[(di, dj)][a0, b0]] = np.inf
            np.minimum(Dn[a, b], c, out=Dn[a, b])
        Dn[~F] = np.inf
        if np.array_equal(Dn, D):
            break
        D = Dn
    return D


def descend(D, c, E=None):
    """S21 Z13a: the cells from ``c`` down the distance field ``D`` to a source cell (D = 0), along edges ``E``."""
    nx, ny = D.shape
    path = [tuple(c)]
    while D[path[-1]] > 0:
        i, j = path[-1]
        nb = [(i + di, j + dj) for di, dj in _OFF8 if 0 <= i + di < nx and 0 <= j + dj < ny
              and (E is None or E[(di, dj)][i, j])]
        if not nb:
            break
        q = min(nb, key=lambda x: D[x])
        if not D[q] < D[i, j]:
            break
        path.append(q)
    return path


def label8(M):
    """S21 Z13a: 8-connected components of the bool grid ``M`` (1..n, 0 outside)."""
    lab = np.zeros(M.shape, np.int32)
    n = 0
    for i, j in zip(*np.nonzero(M)):
        if lab[i, j]:
            continue
        n += 1
        lab[i, j] = n
        st = [(i, j)]
        while st:
            a, b = st.pop()
            for di, dj in _OFF8:
                p, q = a + di, b + dj
                if 0 <= p < M.shape[0] and 0 <= q < M.shape[1] and M[p, q] and not lab[p, q]:
                    lab[p, q] = n
                    st.append((p, q))
    return lab


def _path_at(path, s):
    """S21c: the point at arc length s along a polyline (n, 2); its end beyond the last point."""
    path = np.asarray(path, np.float64)
    if len(path) < 2:
        return path[0]
    seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
    arc = np.r_[0.0, np.cumsum(seg)]
    k = int(np.clip(np.searchsorted(arc, s) - 1, 0, len(seg) - 1))
    t = np.clip((s - arc[k]) / max(seg[k], 1e-9), 0.0, 1.0)
    return path[k] + t * (path[k + 1] - path[k])


def _fwd(yaw, pitch):
    y, p = math.radians(float(yaw)), math.radians(float(pitch))
    return np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])


def _ang(y0, p0, y1, p1):
    """S21d: the angle (deg) between two view directions (yaw, pitch)."""
    return math.degrees(math.acos(float(np.clip(_fwd(y0, p0) @ _fwd(y1, p1), -1.0, 1.0))))


def _turn(y0, p0, y1, p1, amax):
    """S21d: (yaw, pitch) turned from (y0, p0) toward (y1, p1) by at most ``amax`` deg (along the great circle)."""
    a = _ang(y0, p0, y1, p1)
    if a <= amax:
        return float(y1) % 360.0, float(p1)
    u0, u1 = _fwd(y0, p0), _fwd(y1, p1)
    w = u1 - (u0 @ u1) * u0
    w /= max(np.linalg.norm(w), 1e-12)
    t = math.radians(amax)
    v = math.cos(t) * u0 + math.sin(t) * w
    return math.degrees(math.atan2(v[1], v[0])) % 360.0, math.degrees(math.asin(float(np.clip(v[2], -1.0, 1.0))))


def _wrap(a):
    return (float(a) + 180.0) % 360.0 - 180.0


def pack_requests(views, tmax=32, cmax=10):
    """S22 Z14 1: the export requests. The targets in placement order, ``tmax`` per request (32: the returnDepth
    limit); request 1 has the photo alone as context; each later request has the photo plus the ``cmax`` views of
    earlier requests whose hit cells (``hu4``) overlap its targets' hit cells most (no overlap: left out).
    -> (requests [[view]], contexts [[view]] per request, the photo not included)"""
    tmax = max(1, int(tmax))
    reqs = [list(views[i:i + tmax]) for i in range(0, len(views), tmax)]
    ctx = []
    for q, vs in enumerate(reqs):
        prev = [e for r in reqs[:q] for e in r]
        if not prev:
            ctx.append([])
            continue
        U = np.unique(np.concatenate([np.asarray(e["hu4"], np.int64) for e in vs]))
        ov = [int(np.isin(np.asarray(e["hu4"], np.int64), U).sum()) for e in prev]
        top = sorted((j for j in range(len(prev)) if ov[j] > 0), key=lambda j: (-ov[j], j))[:max(0, int(cmax))]
        ctx.append([prev[j] for j in sorted(top)])
    return reqs, ctx


def _cells(e):
    return np.asarray(e["hu4"], np.int64)


def patch_context(vs, prev, cmax=10):
    """N1c W7 (a): the context frames of one request: earlier views chosen greedily to border the whole patch (each
    next frame sees the most of the patch's hit cells that no chosen frame sees yet), up to ``cmax``; in order."""
    U = np.unique(np.concatenate([_cells(e) for e in vs])) if vs else np.zeros(0, np.int64)
    left, pick = U, []
    cand = list(range(len(prev)))
    while len(pick) < max(0, int(cmax)) and len(left) and cand:
        ov = [int(np.isin(_cells(prev[j]), left).sum()) for j in cand]
        b = int(np.argmax(ov))
        if ov[b] <= 0:
            break
        j = cand.pop(b)
        pick.append(j)
        left = left[~np.isin(left, _cells(prev[j]))]
    return [prev[j] for j in sorted(pick)]


def height_stacks(views, by_node=False):
    """N1d W7b: the height stacks. A view of the lowest tier present (``node["tier"]``) heads its own stack; every
    view of a higher tier joins the stack of the nearest (xy) lowest-tier view: the tiers above the same ground cells.
    Views without tiers: one view per stack. N1f W12 ``by_node``: a lowest-tier view joins the stack of an earlier
    view of the same station (one request per station: a later view there would be a pure rotation of a context
    frame, Atlas 422). -> [[view index]] sorted by their first index"""
    n = len(views)
    if not n:
        return []
    T = np.array([int((e.get("node") or {}).get("tier", 0) or 0) for e in views])
    O = np.array([np.asarray(e["o"], np.float64) for e in views]).reshape(-1, 3)
    lab = np.arange(n)
    base, up = np.flatnonzero(T == T.min()), np.flatnonzero(T != T.min())
    if by_node:
        first = {}
        for j in base:
            nd = views[j].get("node")
            lab[j] = first.setdefault(id(nd) if nd is not None else -1 - int(j), j)
        base = np.array(sorted(set(lab[base].tolist())), np.int64)
    if len(up):
        lab[up] = lab[base[np.argmin(np.linalg.norm(O[up, None, :2] - O[None, base, :2], axis=2), axis=1)]]
    st = {}
    for j in range(n):
        st.setdefault(int(lab[j]), []).append(j)
    return sorted((sorted(v) for v in st.values()), key=lambda v: v[0])


def pack_patches(views, tmax=32, cmax=10, overlap=0.3, photo=None, stack=True, by_node=False):
    """N1c W7: the export requests cut the mould way. The views in placement order (the wave from the photo); the
    requests are compact patches of the growth front, each next to what the photo and earlier requests generated:
    (c) a patch starts at the earliest view that sees cells already generated (none: the view nearest to the
    generated cameras); (a) it grows by the remaining view nearest to its cameras (along his walk: a path segment);
    (b) while the share of its hit cells already generated is under ``overlap``, views that see generated cells count
    at half their distance (the overlap band). Sizes are balanced: ceil(n / ceil(n / tmax)) targets per request. Each
    request's context frames border the patch (``patch_context``). ``photo``: the photo view (its cells and camera
    are generated space). N1d W7b (``stack``): the patch grows by whole height stacks (``height_stacks``, a stack
    larger than ``tmax`` is split), so no tier leaves its path segment as a detached request.
    -> (requests [[view]], contexts [[view]], photo not included), as ``pack_requests``."""
    n = len(views)
    if not n:
        return [], []
    tmax = max(1, int(tmax))
    nreq = -(-n // tmax)
    size = -(-n // nreq)
    O = np.array([np.asarray(e["o"], np.float64) for e in views]).reshape(-1, 3)
    H = [_cells(e) for e in views]
    gen_cells = _cells(photo) if photo is not None else np.zeros(0, np.int64)
    gen_cams = [np.asarray(photo["o"], np.float64)] if photo is not None else []
    stk = [s[i:i + tmax] for s in (height_stacks(views, by_node) if stack else [[j] for j in range(n)])
           for i in range(0, len(s), tmax)]
    left = list(range(len(stk)))                       # stacks in placement order of their first view
    first = [s[0] for s in stk]

    def sees_gen(s):
        return bool(len(gen_cells)) and any(np.isin(H[j], gen_cells).any() for j in stk[s])

    reqs, ctx = [], []
    while left:
        touch = [s for s in left if sees_gen(s)]
        if touch:
            seed = touch[0]
        elif gen_cams:
            G = np.array(gen_cams)
            seed = min(left, key=lambda s: (min(float(np.min(np.linalg.norm(G - O[j], axis=1))) for j in stk[s]),
                                            first[s]))
        else:
            seed = left[0]
        patch = list(stk[seed])
        left.remove(seed)
        pc = np.unique(np.concatenate([H[j] for j in patch]))
        while len(patch) < size and left:
            fit = [s for s in left if len(patch) + len(stk[s]) <= tmax]
            if not fit:
                break
            P = O[patch]
            d = np.array([min(float(np.min(np.linalg.norm(P - O[j], axis=1))) for j in stk[s]) for s in fit])
            share = float(np.isin(pc, gen_cells).mean()) if len(pc) and len(gen_cells) else 1.0
            if share < overlap and len(gen_cells):
                d = d * np.where([sees_gen(s) for s in fit], 0.5, 1.0)
            s = fit[int(np.lexsort((np.array([first[s] for s in fit]), d))[0])]
            patch += stk[s]
            left.remove(s)
            pc = np.union1d(pc, np.concatenate([H[j] for j in stk[s]]))
        patch.sort()
        prev = [views[j] for r in reqs for j in r]
        ctx.append(patch_context([views[j] for j in patch], prev, cmax) if prev else [])
        reqs.append(patch)
        gen_cells = np.union1d(gen_cells, pc)
        gen_cams += [O[j] for j in patch]
    return [[views[j] for j in r] for r in reqs], ctx


def request_report(reqs, ctx, photo=None, border=0.1):
    """N1c W7 per request: ``spread_m`` (max distance between its cameras), ``shared_share`` (its hit cells already
    seen by the photo and earlier requests), ``context_bordering`` (context frames that see its cells) and
    ``views_bordered`` (its views with >= ``border`` of their hit cells seen by the photo or its context frames)."""
    out, seen = [], _cells(photo) if photo is not None else np.zeros(0, np.int64)
    for q, (vs, cx) in enumerate(zip(reqs, ctx), 1):
        O = np.array([np.asarray(e["o"], np.float64) for e in vs]).reshape(-1, 3)
        sp = float(np.max(np.linalg.norm(O[:, None] - O[None], axis=2))) if len(O) > 1 else 0.0
        U = np.unique(np.concatenate([_cells(e) for e in vs])) if vs else np.zeros(0, np.int64)
        C = np.unique(np.concatenate([_cells(c) for c in cx] + ([_cells(photo)] if photo is not None else []) +
                                     [np.zeros(0, np.int64)]))
        bd = sum(1 for e in vs if len(_cells(e)) and np.isin(_cells(e), C).mean() >= border)
        out.append({"request": q, "targets": len(vs), "context": len(cx), "spread_m": round(sp, 2),
                    "shared_share": round(float(np.isin(U, seen).mean()), 3) if len(U) else 0.0,
                    "context_bordering": int(sum(bool(np.isin(_cells(c), U).any()) for c in cx)),
                    "views_bordered": bd})
        seen = np.union1d(seen, U)
    return out


def cross_pair_share(tcs, cams, req, tpos, W, cap=None):
    """N1c W4 (T2c): the target weight of good view pairs (11.25-45 deg at the target, among its first ``cap``
    covering views, as V4) whose two views sit in different requests, over the weight of all good pairs. ``req[v]``
    the request of view v (0 = the photo, the input of every request: its pairs are within). None: no good pair."""
    cap = int(cap or PRUNE_PAIR_CAP)
    if not len(tcs):
        return None
    cams = np.asarray(cams, np.float64).reshape(-1, 3)
    req = np.asarray(req, np.int64)
    tv = np.concatenate([np.full(len(np.unique(t)), i, np.int64) for i, t in enumerate(tcs)])
    tt = np.concatenate([np.unique(np.asarray(t, np.int64)) for t in tcs])
    o = np.lexsort((tv, tt))
    tv, tt = tv[o], tt[o]
    ut, s0 = np.unique(tt, return_index=True)
    ncov = np.r_[s0[1:], len(tt)] - s0
    mm = np.minimum(ncov, cap)
    W = np.asarray(W, np.float64)
    tot = cross = 0.0
    for m in range(2, cap + 1):
        ks = np.flatnonzero(mm == m)
        if not len(ks):
            continue
        ia, ib = np.triu_indices(m, 1)
        V = tv[s0[ks][:, None] + np.arange(m)[None]]
        U = _unit(cams[V] - np.asarray(tpos, np.float64)[ut[ks]][:, None])
        G = np.einsum("kid,kjd->kij", U, U)[:, ia, ib]
        good = (G >= _LO) & (G <= _HI)
        ra, rb = req[V[:, ia]], req[V[:, ib]]
        x = (ra != rb) & (ra > 0) & (rb > 0)
        w = W[ut[ks]][:, None]
        tot += float((w * good).sum())
        cross += float((w * (good & x)).sum())
    return round(cross / tot, 4) if tot > 0 else None


def copy_flags(e, frames, known1=0.5, deg=5.0, short=None):
    """S22 Z14 3 (the T2b copy rule): why view ``e`` may come back as a copy of one of its context frames.
    'known1': one frame's hit cells hold >= ``known1`` of e's hits; 'heading': a frame looks within ``deg`` of e's
    direction and stands within ``short(frame)`` m of it (short range: 1/3 of the frame's median depth, the
    one-image move). -> [(kind, frame, value)]"""
    out = []
    hu, hc, n = np.asarray(e["hu4"], np.int64), np.asarray(e["hcnt4"], np.float64), int(e.get("nhit4") or 0)
    for c in frames:
        if c is e:
            continue
        if n and len(hu):
            k1 = float(hc[np.isin(hu, np.asarray(c["hu4"], np.int64))].sum()) / n
            if k1 >= known1 - 1e-12:
                out.append(("known1", c, round(k1, 3)))
        a = _ang(e["yaw"], e["pitch"], c["yaw"], c["pitch"])
        d = float(np.linalg.norm(np.asarray(e["o"], np.float64) - np.asarray(c["o"], np.float64)))
        if a <= deg + 1e-9 and d <= (short(c) if short else 0.0) + 1e-9:
            out.append(("heading", c, round(a, 1)))
    return out


def view_fov(S, photo_hfov):
    """Y1: ``fov_deg`` when set, else the photo's horizontal FOV if it lies in FOV_RANGE, else FOV_FALLBACK."""
    f = float(S.get("fov_deg") or 0.0)
    if f > 0:
        return f
    h = float(photo_hfov)
    return h if FOV_RANGE[0] <= h <= FOV_RANGE[1] else FOV_FALLBACK


def prefer(kf):
    """Y3: the score factor of a known share: 1 at KNOWN_PREF, linear to 0.6 at 0.3 and 0.3 at 0.85 (floor 0.05)."""
    return np.maximum(0.05, 1.0 - np.abs(np.asarray(kf, np.float64) - KNOWN_PREF) / 0.5)


def _unit(v):
    v = np.asarray(v, np.float64)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _take(s0, s1, sel):
    """Concatenated row indices s0[k]..s1[k] for k in ``sel`` and the position in ``sel`` of each."""
    lo, hi = s0[sel], s1[sel]
    cnt = hi - lo
    idx = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))
    return idx.astype(np.int64), np.repeat(np.arange(len(sel)), cnt)


def _good(obs, nobs, u):
    """Rows whose kept camera directions ``obs`` (k x PAIR_OBS x 3, ``nobs`` valid) make a good pair with ``u``."""
    cs = np.einsum("kjd,kd->kj", obs, u)
    have = np.arange(obs.shape[1])[None] < nobs[:, None]
    return ((cs >= _LO) & (cs <= _HI) & have).any(1)


def prune_viewer(tcs, cams, tpos, W, min_w, fixed=None, hits=None, nhit=None, min_overlap=mp.GATE, gate_fn=None):
    """V4 on views in order (index 0 first). ``tcs[v]`` the target ids view v covers, ``cams[v]`` its centre, ``W`` the
    target weights (shares of the total), ``min_w`` the floor. ``hits[v]`` = (cells, ray counts) and ``nhit[v]`` feed
    the gate rule (None: no gate rule). S19b: ``gate_fn(kept) -> bool`` (when given) replaces that rule: a drop is
    allowed only when the kept set still passes it. Returns (kept mask, info)."""
    n = len(tcs)
    kept = np.ones(n, bool)
    if not n:
        return kept, {"steps": 0}
    cams = np.asarray(cams, np.float64).reshape(-1, 3)
    W = np.asarray(W, np.float64)
    tv = np.concatenate([np.full(len(t), i, np.int64) for i, t in enumerate(tcs)])
    tt = np.concatenate([np.asarray(t, np.int64) for t in tcs])
    o = np.lexsort((tv, tt))
    tv, tt = tv[o], tt[o]
    ut, s0 = np.unique(tt, return_index=True)
    s1 = np.r_[s0[1:], len(tt)].astype(np.int64)
    seg = np.repeat(np.arange(len(ut)), s1 - s0)
    Wt = W[ut]
    ncov = (s1 - s0).astype(np.int64)
    ov = np.argsort(tv, kind="stable")
    cut = np.searchsorted(tv[ov], np.arange(n + 1))
    seg_of = [np.unique(seg[ov[cut[i]:cut[i + 1]]]) for i in range(n)]
    ea, eb, es = [], [], []
    mm = np.minimum(ncov, PRUNE_PAIR_CAP)
    for m in range(2, PRUNE_PAIR_CAP + 1):           # good pairs among the first PRUNE_PAIR_CAP covering views
        ks = np.flatnonzero(mm == m)
        if not len(ks):
            continue
        ia, ib = np.triu_indices(m, 1)
        for a in range(0, len(ks), 20000):
            k = ks[a:a + 20000]
            V = tv[s0[k][:, None] + np.arange(m)[None]]
            U = _unit(cams[V] - tpos[ut[k]][:, None])
            G = np.einsum("kid,kjd->kij", U, U)[:, ia, ib]
            r, c = np.nonzero((G >= _LO) & (G <= _HI))
            ea.append(V[r, ia[c]])
            eb.append(V[r, ib[c]])
            es.append(k[r].astype(np.int64))
    ea, eb, es = (np.concatenate(x) if x else np.zeros(0, np.int64) for x in (ea, eb, es))
    o = np.argsort(es, kind="stable")                 # N1c W6: built per m, so es is sorted only within each m;
    ea, eb, es = ea[o], eb[o], es[o]                  # searchsorted below needs it sorted (else pairs cost 0)
    e0 = np.searchsorted(es, np.arange(len(ut)))
    e1 = np.searchsorted(es, np.arange(len(ut)), "right")

    def crit(segs):
        """(view, weight): for every target in ``segs`` with a good pair, the views that all its kept pairs use."""
        idx, g = _take(e0, e1, segs)
        al = kept[ea[idx]] & kept[eb[idx]]
        idx, g = idx[al], g[al]
        if not len(idx):
            return np.zeros(0, np.int64), np.zeros(0)
        cnt = np.bincount(g, minlength=len(segs))
        uk, c = np.unique(np.r_[g, g] * n + np.r_[ea[idx], eb[idx]], return_counts=True)
        gk, vk = uk // n, uk % n
        cr = c == cnt[gk]
        return vk[cr], Wt[segs[gk[cr]]]

    def paired_w():
        al = kept[ea] & kept[eb]
        has = np.zeros(len(ut), bool)
        has[es[al]] = True
        return float(Wt[has & (ncov > 0)].sum())

    allseg = np.arange(len(ut))
    one = ncov[seg] == 1
    uniq = np.bincount(tv[one], weights=Wt[seg[one]], minlength=n).astype(np.float64)
    v_, w_ = crit(allseg)
    ploss = np.bincount(v_, weights=w_, minlength=n).astype(np.float64)
    info = {"weight_covered_before": round(float(Wt.sum()), 4), "weight_paired_before": round(paired_w(), 4)}
    gate = hits is not None
    if gate:                                          # tree_wave.prune_order (ii), as mould_plan.prune_sequential
        nh = np.maximum(1, np.asarray(nhit, np.float64))
        hv = np.concatenate([np.full(len(c), i, np.int64) for i, (c, _) in enumerate(hits)])
        hc = np.concatenate([np.asarray(c, np.int64) for c, _ in hits])
        hn = np.concatenate([np.asarray(w, np.float64) for _, w in hits])
        o = np.lexsort((hv, hc))
        hv, hc, hn = hv[o], hc[o], hn[o]
        ucell, start = np.unique(hc, return_index=True)
        end = np.r_[start[1:], len(hc)]
        first = np.repeat(hv[start], end - start)
        ovl = np.bincount(hv, weights=hn * (first < hv), minlength=n)
        hseg = np.split(np.searchsorted(ucell, np.concatenate([np.asarray(c, np.int64) for c, _ in hits])),
                        np.cumsum([len(c) for c, _ in hits])[:-1])

        def gate_loss(v):
            sg = hseg[v]
            idx, rows = _take(start, end, sg)
            m = kept[hv[idx]]
            rows, idx = rows[m], idx[m]
            f_ = np.flatnonzero(np.r_[True, rows[1:] != rows[:-1]])
            sec = f_ + 1
            has2 = np.r_[rows, -1][np.minimum(sec, len(rows))] == rows[f_]
            sel = (hv[idx[f_]] == v) & has2
            return np.bincount(hv[idx[sec[sel]]], weights=hn[idx[sec[sel]]], minlength=n)

    fixm = np.zeros(n, bool)
    fixm[list(fixed or [])] = True
    blocked = np.zeros(n, bool)
    steps = 0
    while True:
        con = uniq + ploss
        cand = np.flatnonzero(kept & ~fixm & ~blocked & (con < min_w - 1e-15))
        if not len(cand):
            break
        v = int(cand[np.lexsort((-cand, con[cand]))[0]])   # the smallest cost; ties: the latest view
        if gate_fn is not None:                       # S19b: the exact gate decides (R4's per-generation known)
            kept[v] = False
            ok = bool(gate_fn(kept))
            kept[v] = True
            if not ok:
                blocked[v] = True
                continue
        elif gate:
            gl = gate_loss(v)
            aff = np.flatnonzero(gl > 0)
            if len(aff) and ((ovl[aff] / nh[aff] >= min_overlap - 1e-12)
                             & ((ovl[aff] - gl[aff]) / nh[aff] < min_overlap - 1e-12)).any():
                blocked[v] = True
                continue
        segs = seg_of[v]
        v0_, w0_ = crit(segs)
        kept[v] = False
        v1_, w1_ = crit(segs)
        ploss += np.bincount(v1_, weights=w1_, minlength=n) - np.bincount(v0_, weights=w0_, minlength=n)
        ncov[segs] -= 1
        lone = segs[ncov[segs] == 1]
        if len(lone):
            idx, g = _take(s0, s1, lone)
            m = kept[tv[idx]]
            np.add.at(uniq, tv[idx[m]], Wt[lone[g[m]]])
        uniq[v] = ploss[v] = 0.0
        if gate:
            ovl -= gl
        steps += 1
    info.update(weight_covered_after=round(float(Wt[ncov > 0].sum()), 4), weight_paired_after=round(paired_w(), 4),
                steps=steps, blocked_by_gate=int(blocked.sum()),
                known_below_gate_after=int((ovl[kept][1:] / nh[kept][1:] < min_overlap - 1e-9).sum()) if gate else None)
    return kept, info


class ViewerMould(mp.MouldPlanner):
    def __init__(self, grid, S):
        super().__init__(copy.copy(grid), S)        # the zone replaces walk on this copy only
        self.ray_tmax = VIEW_TMAX
        self.vis_cache = {}
        self.vinfo = {}
        self.tW = np.zeros(0)
        self.g0 = grid                                # the original walk map: R7's b (S18c W2)
        self.known4 = np.zeros(len(grid.surf), bool)  # W1: cells hit by R4's casts of the generated views
        self.known4_prev = np.zeros(len(grid.surf), bool)
        self.trunk_T = None                           # W3: generations of the trunk phase (set when it ends)
        self.prefilter_spacing = True                 # W2
        self.exact_gate_dropped = 0
        self.full_cache, self.full_cache_hits = {}, 0  # S19c: try_emit's full casts (geometry only), exact keys
        self.trunk_rounds = True                      # S19 Y4
        self.known_lo = KNOWN_LO                      # S19 Y3; S22b Z14b: setting known_lo, default 0 (no lower bound)
        if S.get("known_lo") is not None:
            self.known_lo = float(S["known_lo"])
        # S22 Z14 1 / 3: export packing and the copy check
        self.packing = str(S.get("request_packing") or "z14").strip().lower() == "z14"
        self.copy_info = {}
        self.round_max = int(S.get("round_views_max") or mp.REQ_MAX)
        self.real_st = self.dead_st = None
        self.nodes_of, self.round_sizes, self.look_info = {}, [], {}
        on = lambda k: bool(S.get(k, True))           # S20 Z10: each S20 rule can be switched off (default on)
        self.z1, self.z2, self.z4, self.z5 = on("z1_heaps"), on("z2_photo"), on("z4_sky"), on("z5_walls")
        # S20 Z2b (replaces Z2): up to z2b_photo_views level views turned >= FOV / 2 at the photo station
        # (``trunk_pick_ok``); 0 = S20a's Z2 (the photo alone)
        self.z2b = int(S.get("z2b_photo_views", 3) or 0) if self.z2 else 0
        self.trunk_extra = not self.z2 or self.z2b > 0
        # S20 Z12: "generation" counts known per generation (S19c); "request" is S20c's request-level known
        self.req_mode = str(S.get("anchor_mode") or "generation").strip().lower() == "request"
        if not self.req_mode:                         # Z3's request_size_min, Z11's one hop and empty space are
            S["one_hop"] = S["station_empty"] = False  # request-mode rules (R4 reads one_hop from the tree)
        self.share_refused = {"sky": 0, "near": 0, "depth": 0}   # S20 Z4 / Z5
        self.z_refused = {"z1_tier": 0, "z1_three": 0, "z2_photo": 0}
        # S20b Z10: why try_emit refused a candidate on its full cast (sky / wall, gain under the floor, known under
        # KNOWN_LO, a second look above KNOWN_HI without a near pair)
        self.emit_refused = {"shares": 0, "gain": 0, "known_lo": 0, "second": 0}
        self._xy = None                               # S20 Z1: XY disk counts of the stations so far
        # S20 Z3 / Z11: the round is the request. A request holds request_size_min..request_size_max views (only the
        # last may be smaller); known counts the photo and earlier requests only (committed when a request closes);
        # a view under KNOWN_LO qualifies by one hop (overlap >= KNOWN_LO with a same-request view whose own known is
        # in the window); every new station stands in space the photo and earlier requests show as empty.
        self.req_max = int(S.get("request_size_max") or self.round_max)
        self.req_min = min(int(S.get("request_size_min") or REQ_MIN), self.req_max) if self.req_mode else 1
        self.one_hop, self.st_empty = on("one_hop"), on("station_empty")
        self.z8 = on("frontier_fallback")             # S20 Z8 / Z8a
        self.zone_xy = None                           # XY of the viewer-zone cells (place_trunk)
        self.z8_src, self.z8_keys = {}, {}            # fallback station -> [source position, fraction, distance]
        self.z8_info = {"steps": [], "stations_tried": 0, "views": 0, "refused_order_c": 0, "refused_spacing": 0}
        self.z7a, self.b_cap = on("z7a_b_eff"), 0.0   # S20 Z7a: b_eff_i = max(b_i, sqrt(A / (2.6 cap)))
        self.z8b = on("z8b_behind_wall")              # S20 Z8b: ring = source + 1; behind a wall out of (b) / (c)
        self.z8_ring, self.z8_wall = {}, {}           # fallback station -> its ring; -> its target is unseen
        if self.z8b:
            self.z8_info.update(refused_order_b=0, behind_wall_stations=0, behind_wall_views=0)
        self.chain_on = on("chains")                  # S21 Z13a: goal-driven chains after the wave
        self.ring_on = bool(S.get("goal_ring", False))   # S21 Z13a: the viewer-zone goal ring (off by default)
        self.zone_ij, self._cfree = None, None
        self.chain_info = {"on": self.chain_on, "goal_ring": self.ring_on, "chains": [], "rungs": 0}
        self.req = None                               # the open request: {"g", "views", "anchors" (hu4 arrays)}
        self.free_views, self._free_n = [], 0         # committed views' rays: origin, unit dirs, free depth, tol
        self._eok, self._ever = {}, {}                # station -> shown empty; the free-view count it was judged at
        self._defer = False
        self.req_info = {"one_hop": [], "empty_refused": 0, "hop_refused": 0}

    # ---------------------------------------------------------------- S20 Z4 / Z5 sky and walls
    def view_ok(self, A, idx):
        """Z4 / Z5 on the view's own full cast (the cast its gain and known come from): sky share <= tr.SKY_MAX,
        near share <= tr.NEAR_MAX, median hit depth >= tr.DEPTH_MIN_M. Coarse casts are not judged here."""
        idx = np.atleast_1d(np.asarray(idx, np.int64))
        if "sky" not in A or not (self.z4 or self.z5):
            return np.ones(len(idx), bool)
        sky, near, med = A["sky"][idx], A["near"][idx], A["dmed"][idx]
        ok = np.ones(len(idx), bool)
        if self.z4:
            bad = sky > tr.SKY_MAX + 1e-12
            ok &= ~bad
            self.share_refused["sky"] += int(bad.sum())
        if self.z5:
            bn, bd = near > tr.NEAR_MAX + 1e-12, med < tr.DEPTH_MIN_M - 1e-12
            ok &= ~(bn | bd)
            self.share_refused["near"] += int(bn.sum())
            self.share_refused["depth"] += int(bd.sum())
        return ok

    # ---------------------------------------------------------------- S20 Z1 heaps, Z2 first request
    def xy_state(self):
        """Per station so far: XY position, b, tier and how many other stations stand in its Z1 disk (incremental)."""
        ns = [n for n in self.nodes if n.get("b") is not None]
        if self._xy is None:
            self._xy = {"n": 0, "P": np.zeros((0, 2)), "b": np.zeros(0), "t": np.zeros(0, np.int64)}
        X = self._xy
        if len(ns) > X["n"]:
            new = ns[X["n"]:]
            X["P"] = np.r_[X["P"], np.array([np.asarray(n["pos"], np.float64)[:2] for n in new])]
            X["b"] = np.r_[X["b"], [float(n["b"]) for n in new]]
            X["t"] = np.r_[X["t"], [int(n.get("tier", 0)) for n in new]]
            X["n"] = len(ns)
            X["M"] = heaps.close_matrix(X["P"], X["b"])          # S20 Z1a: close pairs (own b), for z_ok
        return X

    def z_ok(self, p, b, tier, gen):
        """Z1a: refused only when the station would complete a heap (``heaps.completes_heap``: 3 stations pairwise
        closer than 0.5 max(b_i, b_j) in XY, own b each, any tiers; the same rule s19_y7pics counts). Z2: a station
        of the first request (generation 2; the photo is 1) stands >= 0.5 b (the larger of its and the photo
        station's) from the photo station in XY."""
        X = self.xy_state()
        p = np.asarray(p, np.float64)
        if self.z2 and gen is not None and int(gen) <= 2 and self.nodes:
            t0 = self.nodes[0]
            if np.linalg.norm(p[:2] - np.asarray(t0["pos"], np.float64)[:2]) < 0.5 * max(b, float(t0.get("b") or 0)):
                self.z_refused["z2_photo"] += 1
                return False
        if not self.z1 or X["n"] < 2:
            return True
        if heaps.completes_heap(X["P"], X["b"], p, b, X["M"]):    # S20 Z1a: the shared heap rule
            self.z_refused["z1_three"] += 1
            return False
        return True

    def trunk_extra_dirs(self, fov):
        """S20 Z2b: level directions exactly FOV / 2 and FOV either side of the photo. The trunk's own grid of
        360 / ny may miss FOV / 2 by a hair (mexica: 40.0 deg steps, FOV / 2 = 40.66), and one step further the known
        share drops under the window (mexica at 80 deg: 0.125)."""
        if not self.z2 or self.z2b <= 0:
            return []
        return [(s * k * 0.5 * float(fov), 0.0) for k in (1, 2) for s in (1, -1)]

    def trunk_pick_ok(self, st, yaw, pitch, fov, kind):
        """S20 Z2b: with Z2 on, the photo station holds at most z2b_photo_views generated views, each a wide view
        at pitch 0, turned >= FOV / 2 in yaw from the photo and from each other (Z4 / Z5 apply in the trunk loop)."""
        if not self.z2:
            return True
        extra = sum(1 for e in st["views"] if not e.get("photo"))
        return (kind == "wide" and abs(float(pitch)) < 1e-3 and extra < self.z2b
                and self.yaw_ok(st, st["heading"] + float(yaw), fov))

    def spacing_ok(self, C, s, real, gen=None):
        s = int(s)
        band, rule = int(C["band"][s]), True
        if s in self.z8_ring:                         # S20 Z8b: a fallback station's own ring (source + 1); behind a
            band, rule = self.z8_ring[s], not self.z8_wall.get(s, False)   # wall it is out of the ring rule (c)
        return self.spacing_at(C["pos"][s], float(C["b"][s]), band, gen, tier=int(C["tier"][s]), ring_rule=rule)

    # ---------------------------------------------------------------- S19 Y1 FOV, Y3 window
    def resolve_fov(self, photo_hfov):
        """Y1: fix fov_deg / fov_up / fov_down and make the trunk fill and the band schedule use them."""
        S = self.S
        f = view_fov(S, photo_hfov)
        S["fov_deg"] = f
        S["fov_up"] = float(S.get("fov_up") or 0.0) or f
        S["fov_down"] = float(S.get("fov_down") or 0.0) or f
        S["trunk_fill_fov"] = f
        S["fov_schedule"] = [(f, None)]
        return f

    def admit(self, kf, gain, need):
        kf = np.asarray(kf, np.float64)
        return (kf >= self.known_lo - 1e-12) & (kf <= KNOWN_HI + 1e-12) & (np.asarray(gain) >= need)

    def score(self, gain, kf):
        return np.asarray(gain, np.float64) * prefer(kf)

    def near_pair_gain(self, F, i=0):
        """Y3 second look: the weight (gain units) of covered, still unpaired targets nearer than the view's median
        depth that this view gives a good pair."""
        c, t = F["c"][i], F["t"][i]
        h = c >= 0
        tc = np.asarray(F["tc"][i], np.int64)
        if not h.any() or not len(tc):
            return 0.0
        o = F["o"][i]
        near = tc[np.linalg.norm(self.tpos[tc] - o, axis=1) < float(np.median(t[h]))]
        m = near[self.tcov[near] & ~self.tpair[near] & (self.tnobs[near] < PAIR_R)]
        if not len(m):
            return 0.0
        good = _good(self.tobs[m], self.tnobs[m], _unit(o - self.tpos[m]))
        return float(self.tW[m][good].sum()) * GAIN_UNITS

    def spacing_at(self, p, b, band, gen=None, tier=0, ring_rule=True):
        """Y2: no station closer than 0.5 b (mean of the two) in 3D, whichever layer, seen or not; S20 Z1 / Z2
        (``z_ok``; ``tier`` 0 for the trunk steps); then E3 / F1 (``ring_rule``: S20 Z8b)."""
        if not self.z_ok(p, b, tier, gen):
            return False
        ns = [n for n in self.nodes if n.get("b") is not None]
        if ns:
            Q = np.array([n["pos"] for n in ns], np.float64)
            bb = 0.5 * (np.array([n["b"] for n in ns]) + b)
            if (np.linalg.norm(Q - np.asarray(p, np.float64), axis=1) < mp.NN_MIN * bb).any():
                return False
        return super().spacing_at(p, b, band, gen, ring_rule=ring_rule)

    def yaw_ok(self, nd, yaw, fov):
        """Y2: a further view of a station differs in yaw by >= FOV / 2 from each of its views."""
        return all(abs((float(yaw) - float(e["yaw"]) + 180.0) % 360.0 - 180.0) >= 0.5 * float(fov) - 1e-9
                   for e in nd["views"])

    # ---------------------------------------------------------------- S18c W1 gate as R4, W2 spacing as R7, W3 phases
    def r4_known(self, c, prev):
        """R4's known share of each row of cells ``c`` (n, RAYS_W x RAYS_H) against the known cells ``prev``; a row
        with fewer than R4's SKY_HITS hitting rays (mostly sky) gets 0 (W1), not R4's 1."""
        c = np.atleast_2d(c)
        h = c >= 0
        n = h.sum(1)
        k = (prev[np.where(h, c, 0)] & h).sum(1)
        return np.where(n < tr.SKY_HITS * c.shape[1], 0.0, k / np.maximum(n, 1))

    def known_frac(self, A, idx):
        kf, hf = super().known_frac(A, idx)
        if "c4" not in A:                             # coarse candidate casts: pre-filter and rank only
            return kf, hf
        return self.r4_known(A["c4"][np.atleast_1d(idx)], self.known4_prev), hf

    def commit_known(self):
        if self._defer:                               # S20 Z3: the trunk steps may stay an open request
            return
        super().commit_known()
        self.known4_prev |= self.known4
        for nd in self.nodes:                         # S20 Z11: the committed views' free space
            for e in nd["views"]:
                if "_fd" in e and not e.get("_free"):
                    e["_free"] = True
                    self.free_views.append((np.asarray(e["o"], np.float64), e["_fd"], e["_ft"],
                                            math.cos(math.radians(float(e["fov"]) / tp.RAYS_W))))

    # ---------------------------------------------------------------- S20 Z3 / Z11 requests, one hop, empty space
    def req_open(self):
        if self.req is None:
            self.req = {"g": self.gen_cnt + 1, "views": [], "anchors": []}
        return self.req

    def req_close(self):
        """Close the open request: it becomes one generation and its frames become known."""
        R, self.req = self.req, None
        if R is not None and R["views"]:
            self.gen_cnt = R["g"]
            self.round_sizes.append(len(R["views"]))
            self.commit_known()

    def req_add(self, e):
        R = self.req_open()
        R["views"].append(e)
        if not e.get("one_hop") and self.known_lo - 1e-12 <= float(e["overlap_frac"]) <= KNOWN_HI + 1e-12:
            R["anchors"].append(np.asarray(e["hu4"], np.int64))

    def hop_overlap(self, c):
        """Z11: the largest share of the hitting rays ``c`` (R4 cells) whose cell a window view of the open request
        hit (0 without such a view or with too few hits)."""
        R = self.req
        h = c >= 0
        if R is None or not R["anchors"] or h.sum() < tr.SKY_HITS * h.size:
            return 0.0
        return max(float(np.isin(c[h], a).mean()) for a in R["anchors"])

    def shown_empty(self, P, free=None):
        """Z11: P (n, 3) stands in space a committed view shows empty: inside its frustum (within one ray spacing of
        a ray) and >= EMPTY_MARGIN_M before that ray's hit (rays without a hit: VIEW_TMAX). ``free``: these views'
        rays instead of the committed ones (Z12's export column)."""
        P = np.atleast_2d(np.asarray(P, np.float64))
        ok = np.zeros(len(P), bool)
        for o, D, T, cos_tol in (self.free_views if free is None else free):
            m = np.flatnonzero(~ok)
            if not len(m):
                break
            d = P[m] - o
            r = np.linalg.norm(d, axis=1)
            u = d / np.maximum(r, 1e-9)[:, None]
            dots = u @ D.T
            j = np.argmax(dots, axis=1)
            ok[m] = (dots[np.arange(len(m)), j] >= cos_tol) & (r <= T[j] - EMPTY_MARGIN_M)
        return ok

    def empty_ok(self, C, sts):
        """Z11 per station index of C: real stations pass; a new one passes once it is shown empty (re-judged when
        a request closes)."""
        sts = np.atleast_1d(np.asarray(sts, np.int64))
        if not self.st_empty or not len(sts):
            return np.ones(len(sts), bool)
        ver = len(self.free_views)
        todo = [int(s) for s in np.unique(sts) if not self.real_st[s] and not self._eok.get(int(s))
                and self._ever.get(int(s)) != ver]
        if todo:
            for s, v in zip(todo, self.shown_empty(C["pos"][todo])):
                self._eok[s], self._ever[s] = bool(v), ver
        return np.array([bool(self.real_st[s]) or bool(self._eok.get(int(s))) for s in sts], bool)

    def grow_steps(self, st, pitch, hfov, D_photo):
        """Z3: the trunk steps open the first request; it closes here only when it is already full enough (Z12
        generation mode: the trunk steps as in S19c)."""
        if not self.req_mode:
            return super().grow_steps(st, pitch, hfov, D_photo)
        self._defer = True
        try:
            super().grow_steps(st, pitch, hfov, D_photo)
        finally:
            self._defer = False
        vs = [e for nd in self.nodes if nd.get("step_from_trunk") for e in nd["views"]]
        if not vs:
            return
        self.gen_cnt = int(vs[0]["g0"]) - 1
        for e in vs:
            self.req_add(e)
        if len(self.req["views"]) >= self.req_min:
            self.req_close()

    def fill_hits(self, e):
        return e["hu4"], e["hcnt4"], e["nhit4"], 0.0

    def spacing_b(self, P, hag, fov):
        """R7's b: ``pg.spacing`` at ``pg.station_depth`` with the height over the original walk map (``hag`` is
        ignored; the planner's own hag is over the M1 zone)."""
        G = self.g0
        P = np.atleast_2d(np.asarray(P, np.float64))
        D = pg.station_depth(G, P, P[:, 2] - G.walk_at(P), self.S["cam_height"], self.S["max_dist"])
        b = pg.spacing(D, fov)
        return np.maximum(b, self.b_cap) if self.b_cap > 0 else b   # S20 Z7a: b_eff_i under a cap

    def node_ok(self, P, T):
        """The mould's test on the zone ground, and the node test ``tp.plan`` makes afterwards (``check_up`` on the
        original walk map: above its walkable ground, or the ground below for down layers and off the map); without
        it a station over the zone but under the original walk map stops the plan (S18c mexica run 1, node 48).
        S19c: and R1's test on every camera origin the station can have: a view's origin is ``tp.OFFSET`` (0.3 m)
        ahead of the station, so the station must stand above the zone ground (R1's ``order_ground``: a missing walk
        fails) also at ``R1_PROBES`` (the station, 0.3 m straight down, and 8 points 0.3 m out and 0.3 m down).
        Without it a station beside a deck or ledge edge passed while a view's origin poked under the edge (mexica
        S19: N59 tier -1 origin 1.3 m under the deck, N97 tier 2 origin 4.8 m under a ledge; R1 failed)."""
        ok = super().node_ok(P, T)
        G = self.g0
        P = np.atleast_2d(np.asarray(P, np.float64))
        w, gb = G.walk_at(P), G.ground_below(P)
        gg = np.where((np.asarray(T) < 0) | ~np.isfinite(w), gb, w)
        Q = (P[:, None, :] + R1_PROBES[None]).reshape(-1, 3)
        with np.errstate(invalid="ignore"):
            above = (Q[:, 2] > self.g.walk_at(Q)).reshape(len(P), -1).all(1)
            return ok & np.isfinite(gg) & (P[:, 2] - gg > 0) & ~(gb >= P[:, 2]) & above

    def phase(self, g):
        g = np.asarray(g)
        if self.trunk_T is None:
            return np.ones_like(g)
        return np.where(g <= self.trunk_T, 1, g - self.trunk_T + 1)

    def candidates(self, trunk_pos, trunk_fov):
        self.trunk_T = int(self.gen_cnt)              # the trunk phase is over when the band stations are laid
        if not self.S.get("fov_deg"):
            self.resolve_fov(trunk_fov)
        C = super().candidates(trunk_pos, trunk_fov)
        if len(C["pos"]):
            S, T = self.S, C["tier"]                  # Y1: one FOV per layer
            C["fov"] = np.where(T > 0, S["fov_up"], np.where(T < 0, S["fov_down"], S["fov_deg"])).astype(np.float64)
            C["b"] = self.spacing_b(C["pos"], None, C["fov"])   # = R7's b at every FOV >= 73.7 (clamped to 0.6 D)
        return C

    def exact_gate_known(self, gen, kept):
        """Y4: known of each kept view against the kept views of earlier generations (g0), as R4 computes it."""
        seen = np.zeros(len(self.known4), bool)
        out, pend, cur = {}, [], None
        for j in np.flatnonzero(kept):
            e = gen[j]
            if e["g0"] != cur:
                for x in pend:
                    seen[x] = True
                pend, cur = [], e["g0"]
            out[j] = 0.0 if e["nhit4"] < tr.SKY_HITS * tp.RAYS_W * tp.RAYS_H else \
                float(e["hcnt4"][seen[e["hu4"]]].sum()) / max(1, e["nhit4"])
            pend.append(e["hu4"])
        return out

    def exact_gate_pass(self, gen, kept):
        """S20 Z11 as R4 judges it: a kept view passes when it is the photo, its known is >= self.known_lo, or it overlaps
        >= self.known_lo with a kept view of its own generation whose known is in the window (one hop)."""
        kn = self.exact_gate_known(gen, kept)
        by = {}
        for j in kn:
            by.setdefault(gen[j]["g0"], []).append(j)
        out = {}
        for js in by.values():
            anc = [j for j in js if self.known_lo - 1e-12 <= kn[j] <= KNOWN_HI + 1e-12]
            for j in js:
                e = gen[j]
                if e["photo"] or e.get("sphere") or kn[j] >= self.known_lo - 1e-12:   # N1h W15: the photo sphere
                    out[j] = True
                elif not self.one_hop or e["nhit4"] < tr.SKY_HITS * tp.RAYS_W * tp.RAYS_H:
                    out[j] = False
                else:
                    out[j] = any(float(e["hcnt4"][np.isin(e["hu4"], gen[a]["hu4"])].sum()) / e["nhit4"]
                                 >= self.known_lo - 1e-12 for a in anc if a != j)
        return out

    def fill_hop(self, e, taken):
        """S20 Z11 in the budget fill: overlap >= self.known_lo with a taken window view of the same generation."""
        if not self.one_hop or e["nhit4"] < tr.SKY_HITS * tp.RAYS_W * tp.RAYS_H:
            return False
        return any(not a.get("one_hop") and self.known_lo - 1e-12 <= float(a["overlap_frac"]) <= KNOWN_HI + 1e-12
                   and float(e["hcnt4"][np.isin(e["hu4"], a["hu4"])].sum()) / e["nhit4"] >= self.known_lo - 1e-12
                   for a in taken)

    def exact_gate(self, gen, kept):
        """W1 / Y3 / Y4 in the final order: drop the first non-photo view under KNOWN_LO against the earlier
        generations, recount, repeat (pruning only lowers known, so KNOWN_HI cannot be crossed here)."""
        while True:
            ok = self.exact_gate_pass(gen, kept)
            drop = next((j for j in np.flatnonzero(kept) if not ok[j]), None)
            if drop is None:
                return kept
            kept[drop] = False
            self.exact_gate_dropped += 1

    # ---------------------------------------------------------------- V1 zone and targets
    def zone_source(self, p0):
        g, S = self.g, self.S
        p = np.asarray(p0, np.float64)
        if not g.occupied(p[None])[0] and g.clearance(p[None])[0] >= S["clearance_m"] - 1e-6:
            gb, w = float(g.ground_below(p[None])[0]), float(g.walk_at(p[None])[0])
            if np.isfinite(gb) and (not np.isfinite(w) or gb >= w - 0.5):
                return p, "the photo position"
        pos, _, _, how = tp._Planner.place_trunk(self, p)
        return pos, f"the S16 trunk ({how})"

    def place_trunk(self, p0):
        g = self.g
        src, how = self.zone_source(p0)
        Z, zst = vc.viewer_zone(g, src)
        fin = np.isfinite(Z)
        g.walk = np.where(fin, Z, g.walk).astype(g.walk.dtype)
        ii, jj = np.nonzero(fin)                      # S20 Z8: the zone cells, as s19_y7pics counts the empty share
        self.zone_xy = np.c_[g.origin[0] + (ii + 0.5) * g.vox, g.origin[1] + (jj + 0.5) * g.vox]
        self.zone_ij = (ii, jj)                       # S21 Z13a: the chains' free-space grid
        zst["z13c"] = self.zone_reach(src)            # S21 Z13c: only what a station can reach from the source
        if zst["z13c"].get("dropped"):                # also out of the targets' viewpoints (setup_targets)
            Z = Z.copy()
            Z[tuple(np.asarray(zst["z13c"]["drop_ij"]).T)] = np.nan
        ii, jj = self.zone_ij
        cap = int(self.S.get("max_views") or 0) - 1   # S20 Z7a: the generated views under a cap (the photo is not)
        area = float(len(ii)) * g.vox ** 2
        if self.z7a and cap > 0:
            self.b_cap = math.sqrt(area / (Z7_K * cap))
        self.vinfo["z7a"] = {"on": bool(self.z7a), "cap": max(cap, 0), "zone_m2": round(area, 2),
                             "b_cap_m": round(self.b_cap, 4)}
        zst.update(source=how)
        self.vinfo["zone"] = zst
        res = super().place_trunk(p0)
        self.setup_targets(Z)
        return res

    def setup_targets(self, Z):
        g, S = self.g, self.S
        t0 = time.perf_counter()
        vps, tier = vc.zone_viewpoints(g, Z, tiers_up=S["tiers_up"], cam_height=S["cam_height"])
        tg = vc.Targets(g, vps, tier)
        sel = np.arange(len(tg))
        if len(tg) > VIEWER_SAMPLE:
            sel = np.sort(np.random.default_rng(0).choice(len(tg), VIEWER_SAMPLE, replace=False))
        w = tg.weight[sel]
        self.tW = w / max(w.sum(), 1e-12)
        self.tpos, self.tnrm, self.tvd = tg.pos[sel], tg.normal[sel], tg.view_dir[sel]
        floor = float(S.get("gsd_floor_mm") or 0.0) / 1000.0     # S20 Z6: per-scene floor, 0 = off
        self.tneed = np.maximum(tg.need[sel] * vc.NEED_FACTOR, floor)
        self.tflat = np.linalg.norm(self.tnrm, axis=1) < 1e-6
        T = len(sel)
        self.vis_tmax = float(min(VIEW_TMAX, self.tneed.max() / GPX_FLOOR + 1.0)) if T else VIEW_TMAX
        self.tcov, self.tpair = np.zeros(T, bool), np.zeros(T, bool)
        self.tobs, self.tnobs = np.zeros((T, PAIR_OBS, 3), np.float32), np.zeros(T, np.int64)
        self.vinfo.update(viewpoints=int(len(tg.vps)), dropped_enclosed=tg.dropped_enclosed, targets_all=int(len(tg)),
                          targets_plan=int(T), tiers_up=int(S["tiers_up"]), vis_tmax_m=round(self.vis_tmax, 1), need_factor=vc.NEED_FACTOR,
                          frame=[vc.ATLAS_W, vc.ATLAS_H], fov_deg=self.S.get("fov_deg"),
                          min_gain_weight=S["min_gain_weight"], prune_min_weight=S["prune_min_weight"],
                          seconds_targets=round(time.perf_counter() - t0, 1))

    def station_vis(self, P):
        """Per station (row of P): (target ids, offsets target - station, distances) of the targets it sees that pass
        incidence / line of sight and a 40 deg frame's GSD. Cached by position (1 cm)."""
        g = self.g
        keys = [tuple(np.round(p, 2)) for p in np.asarray(P, np.float64).reshape(-1, 3)]
        miss = list(dict.fromkeys(k for k in keys if k not in self.vis_cache))
        if miss:
            dirs, _ = vc.cube_dirs(VIS_N)
            D = len(dirs)
            cos_inc, cos_los = math.cos(math.radians(vc.INC_DEG)), math.cos(math.radians(vc.LOS_DEG))
            for a in range(0, len(miss), 64):
                Q = np.array(miss[a:a + 64], np.float64)
                # S18b: rays stop at the farthest distance any target can be resolved at (exact: a target further
                # than the first hit is hidden either way, and none passes the GSD test beyond vis_tmax)
                pre = []
                for q in Q:
                    rel = self.tpos - q
                    dist = np.linalg.norm(rel, axis=1)
                    c = np.flatnonzero((GPX_FLOOR * dist <= self.tneed) & (dist > 1e-6))   # cheap tests first
                    r, d = rel[c], dist[c]
                    geo = (self.tflat[c] | (-np.einsum("ij,ij->i", r, self.tnrm[c]) >= cos_inc * d)
                           | (np.einsum("ij,ij->i", r, self.tvd[c]) >= cos_los * d))
                    c, r, d = c[geo], r[geo], d[geo]
                    ti = vc.cube_index(r / d[:, None], VIS_N)
                    pre.append((c, r, d, ti, np.unique(ti)))
                # S18b: only the cube texels that hold a candidate target are cast (the others are never looked up)
                nt = [len(p[4]) for p in pre]
                h, t = g.march(np.repeat(Q, nt, 0), dirs[np.concatenate([p[4] for p in pre])],
                               tmax=getattr(self, "vis_tmax", VIEW_TMAX), maxit=vc.MAXIT)
                self.rays += int(sum(nt))
                depth = np.split(np.where(h >= 0, t, np.inf), np.cumsum(nt)[:-1])
                for j, (c, r, d, ti, ut) in enumerate(pre):
                    dep = depth[j][np.searchsorted(ut, ti)]
                    vis = d <= dep + VIS_TOL_VOX * g.vox + VIS_TOL_REL * d
                    self.vis_cache[miss[a + j]] = (c[vis], r[vis].astype(np.float32), d[vis].astype(np.float32))
        out = [self.vis_cache[k] for k in keys]
        if len(self.vis_cache) > CACHE_MAX:
            for k in list(self.vis_cache)[:len(self.vis_cache) - CACHE_MAX]:
                del self.vis_cache[k]
        return out

    def view_targets(self, O, R, FOV):
        """Target ids each view (centre O, rotation R, horizontal FOV) covers (V1, planning approximation)."""
        O = np.asarray(O, np.float64).reshape(-1, 3)
        Rm = np.array([np.asarray(r, np.float64) for r in R]).reshape(-1, 3, 3)
        st = O + tp.OFFSET * Rm[:, :, 2]                                    # views stand OFFSET ahead of the station
        vis = self.station_vis(st)
        th = np.tan(np.radians(np.asarray(FOV, np.float64)) / 2)
        groups = {}
        for k, v in enumerate(vis):                     # S18b: all views of one station in one product
            groups.setdefault(id(v), []).append(k)
        out = [None] * len(O)
        for ks in groups.values():
            ids, rel, dist = vis[ks[0]]
            ks = np.array(ks)
            Rk = Rm[ks]
            loc = (rel.astype(np.float64) @ Rk.transpose(1, 0, 2).reshape(3, -1)).reshape(len(ids), len(ks), 3)
            loc -= np.einsum("vd,vde->ve", O[ks] - st[ks], Rk)[None]          # (targets, views, 3), one BLAS product
            z = -loc[..., 2]
            t = th[ks][None]
            m = (z > 1e-6) & (np.abs(loc[..., 0]) <= t * (1 - vc.BORDER) * z) \
                & (np.abs(loc[..., 1]) <= t * (1 - vc.BORDER) * vc.ATLAS_H / vc.ATLAS_W * z) \
                & (2 * t / vc.ATLAS_W * dist[:, None] <= self.tneed[ids][:, None])
            m = np.ascontiguousarray(m.T)
            for i, k in enumerate(ks):
                out[k] = ids[m[i]]
        return out

    # ---------------------------------------------------------------- V1 gain on the targets
    def cast_rays(self, O, R, FOV, w, h):
        if (w, h) == (mp.LO_W, mp.LO_H) and len(FOV) > 1 and getattr(self, "share_coarse", True):
            # S18b: coarse rays only feed the gate (known_frac; the viewer gain counts targets): the FOV variants of
            # one direction share the cast of the widest one; the chosen view's own full cast decides admit()
            O = np.asarray(O, np.float64).reshape(-1, 3)
            key = [(tuple(np.round(o, 4)), tuple(np.round(np.asarray(r)[:, 2], 6))) for o, r in zip(O, R)]
            wide = {}
            for i, k in enumerate(key):
                if k not in wide or FOV[i] > FOV[wide[k]]:
                    wide[k] = i
            u = list(wide.values())
            pos = {k: j for j, k in enumerate(wide)}
            A0 = super().cast_rays(O[u], [R[i] for i in u], [FOV[i] for i in u], w, h)
            rep = np.array([pos[k] for k in key], np.int64)
            A = {k: v[rep] for k, v in A0.items()}
            self.coarse_shared = getattr(self, "coarse_shared", 0) + len(O) - len(u)
        else:
            A = super().cast_rays(O, R, FOV, w, h)
        A["o"] = np.asarray(O, np.float64).reshape(-1, 3)
        if (w, h) == (tp.RAYS_W, tp.RAYS_H):          # S20 Z4 / Z5: shares of this same cast (no second cast)
            A["sky"], A["near"], A["dmed"] = tr.ray_shares(A["c"] >= 0, A["t"], -A["u"][..., 2])
        if (w, h) == (tp.RAYS_W, tp.RAYS_H):          # W1: the cast R4 makes of this view
            A["c4"] = pg.cast_views(self.g, A["o"], [np.asarray(r, np.float64) for r in R], [float(f) for f in FOV],
                                    self.S["max_dist"], self.S["max_incidence"])[0]
        A["tc"] = self.view_targets(A["o"], R, FOV)
        return A

    def gains(self, A, idx):
        idx = np.atleast_1d(np.asarray(idx, np.int64))
        tcl = [A["tc"][i] for i in idx]
        lens = np.array([len(x) for x in tcl], np.int64)
        out = np.zeros(len(idx))
        if not lens.sum():
            return out
        tt = np.concatenate(tcl).astype(np.int64)
        vv = np.repeat(np.arange(len(idx)), lens)
        cv = self.tcov[tt]
        out += np.bincount(vv, weights=self.tW[tt] * ~cv, minlength=len(idx))
        pm = np.flatnonzero(cv & ~self.tpair[tt] & (self.tnobs[tt] < PAIR_R))   # S19: the pair gain stops at R = 2
        for a in range(0, len(pm), _CH):
            k = pm[a:a + _CH]
            t2 = tt[k]
            good = _good(self.tobs[t2], self.tnobs[t2], _unit(A["o"][idx[vv[k]]] - self.tpos[t2]))
            out += np.bincount(vv[k], weights=self.tW[t2] * good, minlength=len(idx))
        return out * GAIN_UNITS

    def observe_targets(self, tc, cam):
        tc = np.asarray(tc, np.int64)
        if not len(tc):
            return
        u = _unit(np.asarray(cam, np.float64) - self.tpos[tc])
        cv = self.tcov[tc] & (self.tnobs[tc] < PAIR_R)     # S19: only the second view (R = 2) can complete the pair
        if cv.any():
            t2 = tc[cv]
            self.tpair[t2[_good(self.tobs[t2], self.tnobs[t2], u[cv])]] = True
        room = self.tnobs[tc] < PAIR_OBS
        t3 = tc[room]
        self.tobs[t3, self.tnobs[t3]] = u[room]
        self.tnobs[t3] += 1
        self.tcov[tc] = True

    def observe(self, A, i):
        r = super().observe(A, i)
        self.observe_targets(A["tc"][i], A["o"][i])
        if "c4" in A:
            c = A["c4"][i]
            self.known4[c[c >= 0]] = True
        return r

    def emit(self, st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=False):
        e = super().emit(st, yaw, pitch, fov, A, i, gain, kf, hits, grown, photo=photo)
        e["tc"] = np.asarray(A["tc"][i], np.int64)
        c = A["c4"][i]
        e["hu4"], e["hcnt4"] = np.unique(c[c >= 0], return_counts=True)
        e["nhit4"] = int((c >= 0).sum())
        if "u" in A and "t" in A:                     # S20 Z11: this view's free space once its request closes
            e["_fd"] = (-np.asarray(A["u"][i], np.float64))
            e["_ft"] = np.minimum(np.nan_to_num(np.asarray(A["t"][i], np.float64), nan=0.0, posinf=VIEW_TMAX),
                                  VIEW_TMAX)               # the ray's own march depth (no hit: its tmax)
        if "sky" in A:                               # S20 Z4 / Z5, written to tree.json
            e.update(sky_share=round(float(A["sky"][i]), 4), near_share=round(float(A["near"][i]), 4),
                     depth_median_m=round(float(A["dmed"][i]), 3) if np.isfinite(A["dmed"][i]) else None)
        return e

    def coverage(self):
        return float(self.tW[self.tcov].sum()) if len(self.tW) else 0.0

    def run(self, photo_pose):
        keep = self.S["min_new_cells"]
        self.S["min_new_cells"] = int(math.ceil(self.S["min_gain_weight"] * GAIN_UNITS))   # the floor in gain units
        f = self.resolve_fov(float(photo_pose.get("hfov", 60.0)))
        if self.S.get("trunk_widen"):                 # Y8: the first view replaces the photo in place at fov_deg
            photo_pose = dict(photo_pose, hfov=f)
            self.vinfo["trunk_widen"] = True
        try:
            return super().run(photo_pose)
        finally:
            self.S["min_new_cells"] = keep

    # ---------------------------------------------------------------- S19 Y2-Y5 rounds
    def grow_bands(self, C):
        S = self.S
        nst = len(C["pos"])
        self.real_st, self.dead_st = np.zeros(nst, bool), np.zeros(nst, bool)
        empty = 0
        top = int(C["band"].max()) if nst else 0
        stop = f"no stations beyond band {top}"
        for k in range(1, top + 1):
            if self.n_gen >= mp.MAX_GROWN:
                stop = f"view safety cap {mp.MAX_GROWN}: after band {k - 1}"
                break
            sts, B = self.band_B(C, k)
            info = {"band": k, "stations": int(len(sts)), "views_cand": len(B["st"]) if B else 0, "gate_ok": 0,
                    "chosen": 0, "spacing_killed": 0, "rounds": [], "stall_closed": 0}
            n_band = 0
            if B is not None:
                for r in range(1, mp.MAX_ROUNDS + 1):
                    if self.n_gen >= mp.MAX_GROWN:
                        break
                    chosen = self.grow_round(C, B, k, r, info)
                    n_band += len(chosen)
                    if chosen:
                        continue
                    # S20 Z3: an open request under request_size_min closes here, so this band goes on with its frames
                    # known, when this band added nothing to it or no view of the next band can join it (coarse
                    # known or one hop, shown-empty station); otherwise it is carried into the next band
                    if self.req and self.req["views"] and (n_band == 0 or k == top or self.peek_live(C, k + 1) == 0):
                        self.req_close()
                        info["stall_closed"] += 1
                        continue
                    break
                info["gate_ok"] = info["rounds"][0][0] if info["rounds"] else 0
            info["frontier"] = self.frontier(C, k, info, k)   # S20 Z8: a band ends only when no empty cell it
            n_band += info["frontier"]                        # passed is reachable
            info["chosen"] = n_band
            self.bands.append(info)
            empty = 0 if n_band else empty + 1
            if empty and empty * self.band_w >= S["max_dist"] - 1e-9:
                stop = (f"bands {k - empty + 1}..{k} added no view (gain >= {S['min_new_cells']} and known in "
                        f"[{KNOWN_LO}, {KNOWN_HI}])")
                break
        if self.bands and self.n_gen < mp.MAX_GROWN:   # S20 Z8: then every far cell, in the last band visited
            n8 = self.frontier(C, self.bands[-1]["band"], self.bands[-1])
            if n8:
                self.bands[-1]["frontier"] += n8
                self.bands[-1]["chosen"] += n8
                stop += f"; frontier fallback after the bands: {n8} views"
        n = self.look_back(C)
        self.req_close()                              # S20 Z3: the last request may be smaller
        nc = self.chains(C) if self.n_gen < mp.MAX_GROWN else 0   # S21 Z13a: goal-driven chains after the wave
        nr = self.goal_ring(C) if self.n_gen < mp.MAX_GROWN else 0   # S21d Z13a: the viewer-zone goal ring
        return f"{stop}; look-back round: {n} views; chains: {nc} rungs; ring: {nr} views"

    def band_B(self, C, k):
        """The candidate views of band k with their coarse casts (built once; S20 Z3 may build it early to peek)."""
        cache = self.__dict__.setdefault("_band_B", {})
        if k in cache:
            return cache.pop(k)
        sts = np.flatnonzero((C["band"] == k) & ~self.dead_st)
        vst, vy, vp, vf = self.band_views(C, sts)
        if not vst:
            return sts, None
        return sts, self.make_B(C, vst, vy, vp, vf)

    def make_B(self, C, vst, vy, vp, vf):
        """Candidate views (station, yaw, pitch, fov) with their coarse casts, as grow_round takes them."""
        Rs = [mp._rot(y, p) for y, p in zip(vy, vp)]
        B = {"st": np.array(vst), "y": vy, "p": vp, "f": vf, "R": Rs,
             "O": [C["pos"][s] + tp.OFFSET * (-R[:, 2]) for s, R in zip(vst, Rs)],
             "used": np.zeros(len(vst), bool), "closed": np.zeros(len(C["pos"]), bool)}
        B["A"] = self.cast_rays(B["O"], Rs, vf, mp.LO_W, mp.LO_H)
        self.n_lo += len(vst)
        return B

    # ---------------------------------------------------------------- S20 Z8 / Z8a frontier fallback
    def far_cells(self, kmax=None):
        """Z8: viewer-zone cells farther than b from every station with a view, in XY; b = the median own b of those
        stations, as ``s19_y7pics`` counts the empty share. ``kmax``: only cells the wave has passed (geodesic band
        <= kmax at cam_height over the zone; cells the field does not reach are left out). -> (nodes with a view,
        far cell XY)"""
        nd = [n for n in self.nodes if n["views"]]
        if not nd or self.zone_xy is None or not len(self.zone_xy):
            return nd, np.zeros((0, 2))
        if getattr(self, "zone_band", None) is None:
            Q = np.c_[self.zone_xy, np.zeros(len(self.zone_xy))]
            Q[:, 2] = self.g.walk_at(Q) + self.S["cam_height"]
            geo = self.field.at(Q)
            self.zone_band = np.where(np.isfinite(geo), np.floor(np.nan_to_num(geo) / self.band_w) + 1, np.inf)
        P = np.array([np.asarray(n["pos"], np.float64)[:2] for n in nd])
        d, _ = _nearest(self.zone_xy, P)
        far = (d > float(np.median([n["b"] for n in nd]))) & np.isfinite(self.zone_band)
        if kmax is not None:
            far &= self.zone_band <= kmax
        return nd, self.zone_xy[far]

    def frontier_stations(self, C, k, t, kmax=None):
        """Z8a: from every station that is the nearest station of an empty (far) cell, a new tier-0 candidate at
        fraction t of the XY way to that station's own nearest far cell, on the zone ground + cam_height. A new
        station within ring_m of a visible node of ring <= k - 2 is refused (the order law (c)); then the candidate tests of
        ``candidates`` (valid, node_ok, geodesic field) and the spacing rule Y2 with Z1a. New stations join C with
        band k. -> station indices (empty when none is reachable), or None when no zone cell is far"""
        nd, cells = self.far_cells(kmax)
        if not len(cells):
            return None
        S = self.S
        P = np.array([np.asarray(n["pos"], np.float64) for n in nd])
        src = np.unique(_nearest(cells, P[:, :2])[1])
        d, j = _nearest(P[src, :2], cells)
        tg = cells[j]
        if self.z8b:                                  # S20 Z8b: also toward the far cells no earlier view sees (a
            un = cells[~self.cells_seen(cells)]       # station nearest a seen gap would never target them)
            if len(un):
                s2 = np.unique(_nearest(un, P[:, :2])[1])
                d2, j2 = _nearest(P[s2, :2], un)
                src, d, tg = np.r_[src, s2], np.r_[d, d2], np.r_[tg, un[j2]]
        Q = np.c_[P[src, :2] + t * (tg - P[src, :2]), np.zeros(len(src))]
        Q[:, 2] = self.g.walk_at(Q) + S["cam_height"]
        T = np.zeros(len(Q), np.int64)
        ok = np.isfinite(Q[:, 2])
        ok[ok] = self.valid(Q[ok]) & self.node_ok(Q[ok], T[ok])
        geo = np.full(len(Q), np.nan)
        if ok.any():
            geo[ok] = self.field.at(Q[ok])
        ok &= np.isfinite(geo)
        low = np.array([np.asarray(n["pos"], np.float64) for n in nd if int(n["ring"]) <= k - 2]).reshape(-1, 3)
        out = []
        for q in np.flatnonzero(ok):
            key = tuple(np.round(Q[q], 3))
            if self.z8b:                              # S20 Z8b: ring = source + 1; (b) / (c) waived behind a wall
                r_new = int(nd[src[q]]["ring"]) + 1
                wall = not self.area_seen(tg[q])
                s = self.z8_keys.get(key)
                if s is not None and (self.dead_st[s] or self.real_st[s] or s in out):
                    continue
                if not wall and not self.order_station_ok(Q[q], r_new, nd):
                    if s is not None:                 # its target is seen now: the order rules hold for it again
                        self.dead_st[s] = True
                    continue
                if s is not None:
                    self.z8_wall[s] = wall
                    out.append(s)
                    continue
            elif key in self.z8_keys:                 # tried before: retried with the grown known unless dead
                s = self.z8_keys[key]
                if not self.dead_st[s] and not self.real_st[s] and s not in out:
                    out.append(s)
                continue
            if self.z8b:
                pass
            elif len(low):
                cl = np.flatnonzero(np.linalg.norm(low - Q[q], axis=1) < self.band_w)
                if len(cl) and los_free(self.g0, np.repeat(Q[q][None], len(cl), 0), low[cl]).any():
                    self.z8_info["refused_order_c"] += 1
                    continue
            fov = float(S["fov_deg"])
            hag = float(Q[q, 2] - self.g.walk_at(Q[q][None])[0])
            new = {"pos": Q[q][None], "tier": np.zeros(1, np.int64), "geo": geo[q:q + 1], "band": np.array([k]),
                   "b": np.atleast_1d(self.spacing_b(Q[q][None], None, fov)).astype(np.float64),
                   "fov": np.array([fov]), "hag": np.array([hag]),
                   "D": np.atleast_1d(self.station_depth(Q[q][None], np.array([hag]))).astype(np.float64)}
            s = len(C["pos"])
            for key_c in C:
                C[key_c] = np.concatenate([C[key_c], new[key_c].astype(C[key_c].dtype)])
            self.real_st, self.dead_st = np.r_[self.real_st, False], np.r_[self.dead_st, False]
            self.z8_keys[key] = s
            self.z8_src[s] = [np.round(np.asarray(nd[src[q]]["pos"], np.float64), 3).tolist(), t, round(float(d[q]), 3)]
            if self.z8b:
                self.z8_ring[s], self.z8_wall[s] = r_new, wall
            if not self.spacing_ok(C, s, self.real_st):
                self.dead_st[s] = True
                self.z8_info["refused_spacing"] += 1
                continue
            out.append(s)
        return np.array(out, np.int64)

    def area_seen(self, xy):
        return bool(self.cells_seen(np.atleast_2d(xy))[0])

    def cells_seen(self, XY, near_m=None):
        """S20 Z8b: an earlier view sees the zone cell at each XY: a known coverage cell (``known_prev``: hit by the
        photo or a committed view, the planner's own visibility) in its column, from one voxel under the zone ground
        up to cam_height above it. Off the grid or without ground: seen (no exemption). Z13d decision 1 (``near_m``,
        b_eff): only a view standing within ``near_m`` (XY) of the cell counts; seen from farther means seen without
        the needed detail (vppd law)."""
        g = self.g
        XY = np.atleast_2d(np.asarray(XY, np.float64))[:, :2]
        z = g.walk_at(np.c_[XY, np.zeros(len(XY))])
        out = np.ones(len(XY), bool)
        q = np.floor((XY - g.origin[:2]) / g.vox).astype(np.int64)
        m = np.flatnonzero(np.isfinite(z) & (q[:, 0] >= 0) & (q[:, 0] < g.shape[0]) & (q[:, 1] >= 0)
                           & (q[:, 1] < g.shape[1]))
        if not len(m):
            return out
        kz = np.floor((z[m] - g.origin[2]) / g.vox).astype(np.int64)
        k0 = np.clip(kz - 1, 0, g.shape[2] - 1) // g.cell
        k1 = np.clip(np.floor((z[m] + self.S["cam_height"] - g.origin[2]) / g.vox).astype(np.int64), 0,
                     g.shape[2] - 1) // g.cell
        k1 = np.maximum(k0, k1)
        cs = g.cshape
        base = ((q[m, 0] // g.cell) * cs[1] + q[m, 1] // g.cell) * cs[2]
        seen = np.zeros(len(m), bool)
        if near_m is None:
            for o in range(int((k1 - k0).max()) + 1):
                seen |= self.known_prev[base + np.minimum(k0 + o, k1)]
        else:
            for e in (e for n in self.nodes for e in n["views"] if "hu" in e):
                idx = np.flatnonzero(np.hypot(*(XY[m] - np.asarray(e["o"], np.float64)[:2]).T) <= near_m)
                idx = idx[~seen[idx]]
                if not len(idx):
                    continue
                hs = np.asarray(e["hu"], np.int64)
                for o in range(int((k1[idx] - k0[idx]).max()) + 1):
                    seen[idx] |= np.isin(base[idx] + np.minimum(k0[idx] + o, k1[idx]), hs)
        out[m] = seen
        return out

    def order_station_ok(self, p, r_new, nd, b_rule=True):
        """S20 Z8b, a fallback station whose target an earlier view sees: the order law as a station rule. (b) no
        higher ring than ``r_new`` started (out of the look-back and behind-wall nodes; a higher one would also put
        its rounds out of order); (c) no visible node within ring_m (the band width) more than one ring away."""
        live = [n for n in nd if not n.get("behind_wall")]
        top = max((int(n["ring"]) for n in live), default=0)
        if b_rule and r_new != top:                   # S21 Z13b: rungs hold (b) by their ring (chains)
            self.z8_info["refused_order_b"] += 1
            return False
        P = np.array([np.asarray(n["pos"], np.float64) for n in live]).reshape(-1, 3)
        rg = np.array([int(n["ring"]) for n in live])
        cl = np.flatnonzero((np.linalg.norm(P - p, axis=1) < self.band_w) & (np.abs(rg - r_new) > 1))
        if len(cl) and los_free(self.g0, np.repeat(np.asarray(p)[None], len(cl), 0), P[cl]).any():
            self.z8_info["refused_order_c"] += 1
            return False
        return True

    def frontier(self, C, k, info, kmax=None):
        """S20 Z8 / Z8a at the end of band k: while zone cells farther than b remain, step from their nearest
        stations at 1/2, then 1/4 of the distance to each station's nearest far cell and grow rounds on the new
        stations (known window, Z1a, Z4, Z5, Y2 as every round). Repeats while it adds views. -> views added"""
        if not self.z8 or "pos" not in C or not len(C["pos"]):
            return 0
        total = 0
        while self.n_gen < mp.MAX_GROWN:
            got = 0
            for t in Z8_STEPS:
                new = self.frontier_stations(C, k, t, kmax)
                if new is None:
                    return total
                if not len(new):
                    continue
                self.z8_info["stations_tried"] += int(len(new))
                r0 = dict(self.emit_refused, **self.share_refused)
                vst, vy, vp, vf = self.band_views(C, new)
                if vst:
                    B = self.make_B(C, vst, vy, vp, vf)
                    while self.n_gen < mp.MAX_GROWN:
                        chosen = self.grow_round(C, B, k, len(info["rounds"]) + 1, info)
                        for e in chosen:
                            e["frontier"] = list(self.z8_src.get(int(e["node"]["ci"]), []))
                            if e.get("behind_wall"):
                                self.z8_info["behind_wall_views"] += 1
                        got += len(chosen)
                        if not chosen:
                            break
                r1 = dict(self.emit_refused, **self.share_refused)
                self.z8_info["steps"].append([int(k), t, int(len(new)), got, len(vst),
                                              np.round(C["pos"][new[0], :2], 1).tolist(),
                                              {x: r1[x] - r0[x] for x in r1 if r1[x] > r0[x]}])
                if got:
                    break
            if not got:
                break
            total += got
        self.z8_info["views"] += total
        return total

    # ---------------------------------------------------------------- S21 Z13a goal-driven chains
    def chain_free(self):
        """Z13a: the free-space grid of the chain paths: viewer-zone cells coarsened to >= CHAIN_CELL_M; a cell is
        free when a tier-0 station at cam_height over its centre is valid and passes ``node_ok`` (never in a wall).
        -> {"F", "x0", "y0", "h", "f"}"""
        if self._cfree is not None:
            return self._cfree
        g = self.g
        f = max(1, int(round(CHAIN_CELL_M / g.vox)))
        h = f * g.vox
        ii, jj = self.zone_ij
        ci, cj = ii // f, jj // f
        i0, j0 = int(ci.min()), int(cj.min())
        F = np.zeros((int(ci.max()) - i0 + 1, int(cj.max()) - j0 + 1), bool)
        x0, y0 = g.origin[0] + i0 * h, g.origin[1] + j0 * h
        Q = np.c_[self.zone_xy, np.zeros(len(ii))]     # every zone cell is tried: a narrow door stays open
        Q[:, 2] = g.walk_at(Q) + self.S["cam_height"]
        ok = np.isfinite(Q[:, 2])
        ok[ok] = self.valid(Q[ok]) & self.node_ok(Q[ok], np.zeros(int(ok.sum()), np.int64))
        ok0 = ok.copy()
        I, J = ci[ok] - i0, cj[ok] - j0
        F[I, J] = True
        rep = np.full(F.shape + (2,), np.nan)         # a cell's point: its free zone cell nearest the cell centre
        d = np.hypot(Q[ok, 0] - (x0 + (I + 0.5) * h), Q[ok, 1] - (y0 + (J + 0.5) * h))
        for k in np.argsort(-d):
            rep[I[k], J[k]] = Q[ok][k, :2]
        rep3 = np.concatenate([rep, np.full(F.shape + (1,), np.nan)], axis=2)
        fi, fj = np.nonzero(F)
        rep3[fi, fj, 2] = g.walk_at(np.c_[rep[fi, fj], np.zeros(len(fi))]) + self.S["cam_height"]
        nx, ny = F.shape
        E = {}                                        # edge cell -> cell + (di, dj): both free, a free line of sight
        for di, dj in _OFF8:                          # between their points (a coarse cell may straddle a wall)
            ok = np.zeros(F.shape, bool)
            a, b = slice(max(-di, 0), nx + min(-di, 0)), slice(max(-dj, 0), ny + min(-dj, 0))
            a1, b1 = slice(max(di, 0), nx + min(di, 0)), slice(max(dj, 0), ny + min(dj, 0))
            I2, J2 = np.nonzero(F[a, b] & F[a1, b1])
            if len(I2):
                ok[a, b][I2, J2] = los_free(self.g0, rep3[a, b][I2, J2], rep3[a1, b1][I2, J2])
            E[(di, dj)] = ok
        self._cfree = {"F": F, "x0": x0, "y0": y0, "h": h, "f": f, "rep": rep, "E": E, "ok": ok0}
        return self._cfree

    def zone_reach(self, src):
        """S21 Z13c: the viewer zone keeps only what a camera station can reach from the source. The stations' free
        space (``chain_free``: zone cells where a tier-0 station at cam_height passes ``valid`` + ``node_ok``,
        0.5 m cells joined by a free line of sight) is split into parts connected to the source's cell and the rest;
        every zone cell goes with its nearest free cell; cells whose nearest free cell is not connected are dropped
        (kitchen2: a passage narrower than the station envelope, open only at clearance 0.3 m with the enclosed check
        off, and the room behind it). -> report (kept in ``viewer.zone.z13c``; ``drop_ij`` for s19_y7pics)"""
        if not self.S.get("zone_reach", True):
            return {"on": False}
        fr = self.chain_free()
        F, ok = fr["F"], fr["ok"]
        if not ok.any():
            return {"on": True, "dropped": 0, "why": "no free cell"}
        fxy = self.zone_xy[ok]
        c = self.chain_cell(np.asarray(src, np.float64)[:2])[0]
        if not F[c[0], c[1]]:
            c = self.chain_cell(fxy[int(_nearest(np.asarray(src, np.float64)[None, :2], fxy)[1][0])])[0]
        M = np.zeros(F.shape, bool)
        M[c[0], c[1]] = True
        D = geodist(F, M, fr["h"], fr["E"])
        fc = self.chain_cell(fxy)
        reach = np.isfinite(D[fc[:, 0], fc[:, 1]])
        keep = reach[_nearest(self.zone_xy, fxy)[1]]
        ii, jj = self.zone_ij
        rep = {"on": True, "cells": int(len(keep)), "dropped": int((~keep).sum()),
               "dropped_m2": round(float((~keep).sum()) * self.g.vox ** 2, 2),
               "drop_ij": np.c_[ii[~keep], jj[~keep]].tolist()}
        if (~keep).any():
            self.zone_xy, self.zone_ij = self.zone_xy[keep], (ii[keep], jj[keep])
        return rep

    def chain_cell(self, XY):
        """Z13a: coarse cell indices (n, 2) of XY points, clipped to the grid."""
        fr = self.chain_free()
        XY = np.atleast_2d(np.asarray(XY, np.float64))[:, :2]
        c = np.floor((XY - [fr["x0"], fr["y0"]]) / fr["h"]).astype(np.int64)
        return np.clip(c, 0, np.array(fr["F"].shape) - 1)

    def chain_xy(self, cells):
        fr = self.chain_free()
        c = np.asarray(cells, np.int64).reshape(-1, 2)
        return fr["rep"][c[:, 0], c[:, 1]]

    def chain_goals(self):
        """Z13a: every 8-connected cluster of far zone cells (``far_cells``: farther than b from every station with a
        view) whose area exceeds b_eff^2, b_eff = max(the median own b, Z7a's b_cap). -> goals, b_eff"""
        nd, cells = self.far_cells(None)
        if not nd:
            return [], 0.0
        b_eff = max(float(np.median([n["b"] for n in nd])), float(self.b_cap))
        if not len(cells):
            return [], b_eff
        fr = self.chain_free()
        ij = self.chain_cell(cells)
        M = np.zeros(fr["F"].shape, bool)
        M[ij[:, 0], ij[:, 1]] = True
        lab = label8(M)
        L = lab[ij[:, 0], ij[:, 1]]
        goals = []
        for k in range(1, int(lab.max()) + 1):
            area = float((L == k).sum()) * self.g.vox ** 2
            if area > b_eff ** 2:
                goals.append({"mask": lab == k, "area": area, "xy": cells[L == k].mean(0)})
        return goals, b_eff

    def goal_left(self, G):
        """Z13a: the goal's zone cells that are still far. -> (area m2, their XY, the deep ones: XY at >= 0.8 of the
        largest distance to a station; the far cells also run as thin strips along walls beside the stations, so the
        chain heads for the deep part)"""
        nd, cells = self.far_cells(None)
        if not len(cells):
            return 0.0, cells, cells
        ij = self.chain_cell(cells)
        lc = cells[G["mask"][ij[:, 0], ij[:, 1]]]
        if not len(lc):
            return 0.0, lc, lc
        d, _ = _nearest(lc, np.array([np.asarray(n["pos"], np.float64)[:2] for n in nd]))
        G["deep_m"] = float(d.max())
        return float(len(lc)) * self.g.vox ** 2, lc, lc[d >= 0.8 * d.max()]

    def chain_start(self, G, D):
        """Z13a: the station with a view nearest the goal along the free-space path. -> (node, path length) or None"""
        best = None
        for n in self.nodes:
            if not n["views"] or int(n.get("tier", 0)) != 0:    # the chains walk at cam_height (tier 0)
                continue
            c = tuple(self.chain_cell(np.asarray(n["pos"])[:2])[0])
            if np.isfinite(D[c]) and (best is None or D[c] < best[1]):
                best = (n, float(D[c]))
        return best

    def chains(self, C):
        """S21 Z13a: after the wave, a chain of rungs toward each goal (an empty-zone cluster larger than b_eff^2),
        ranked by needed coverage per paid view (goal area / estimated rungs). Each rung is its own generation (one
        view, its own request at export, ``check_gate``). -> rungs added"""
        if not self.chain_on or self.zone_ij is None or "pos" not in C or not len(C["pos"]):
            return 0
        info = self.chain_info
        goals, b_eff = self.chain_goals()
        info.update(b_eff_m=round(b_eff, 3), goals=len(goals))
        self.chain_ring = 1 + max((int(n["ring"]) for n in self.nodes if n["views"] and not n.get("behind_wall")),
                                  default=0)
        info["ring"] = self.chain_ring
        fr = self.chain_free()
        for G in goals:
            M = np.zeros(fr["F"].shape, bool)
            dij = self.chain_cell(self.goal_left(G)[2])
            M[dij[:, 0], dij[:, 1]] = True
            G["D"] = geodist(fr["F"], M, fr["h"], fr["E"])
            G["start"] = self.chain_start(G, G["D"])
            G["est"] = 1 + int(math.ceil(G["start"][1] / max(1e-6, self.chain_step_m(G["start"][0])))) \
                if G["start"] else 0
            G["rank"] = G["area"] / G["est"] if G["est"] else 0.0
        goals.sort(key=lambda G: -G["rank"])
        total = 0
        for cid, G in enumerate(goals, 1):
            if self.n_gen >= mp.MAX_GROWN:
                break
            total += self.run_chain(C, G, cid, b_eff)
        info["rungs"] = total
        return total

    def chain_step_m(self, node, view=None):
        """Z13a: one third of the typical depth (the parent view's median hit depth; else the station depth)."""
        vs = [view] if view is not None else list(node["views"])
        d = [float(e["depth_median_m"]) for e in vs if e.get("depth_median_m")]
        if d:
            return float(np.median(d)) / 3.0
        P = np.asarray(node["pos"], np.float64)[None]
        hag = P[:, 2] - self.g.walk_at(P)
        return float(np.atleast_1d(self.station_depth(P, hag))[0]) / 3.0

    def run_chain(self, C, G, cid, b_eff):
        """Z13a: one chain. Each rung either turns <= 1/2 FOV at its parent's station or moves <= 1/3 of the parent's
        typical depth along the shortest free-space path (only over cells the committed views show empty), never
        both; turns first when the path leaves the parent's yaw by more than 1/4 FOV. Stops when the goal is covered
        (far area <= b_eff^2), at chain_rungs_max, or when no rung passes."""
        S = self.S
        rec = {"chain": cid, "goal_xy": np.round(G["xy"], 2).tolist(), "goal_m2": round(G["area"], 1),
               "rank": round(G["rank"], 3), "est_rungs": G["est"], "rungs": 0, "moves": 0, "turns": 0,
               "stop": None, "refused": {}, "path": []}
        self.chain_info["chains"].append(rec)
        if G["start"] is None:
            rec["stop"] = "no station reaches the goal"
            return 0
        node, par, D = G["start"][0], None, G["D"]
        fst = self.chain_first(G, D, b_eff)            # S21c (lead): the first parent within 2 b_eff of the start
        if fst is not None:
            node, par = fst[1], fst[2]
            rec["first"] = {"path_start": np.round(np.asarray(G["start"][0]["pos"], np.float64)[:2], 2).tolist(),
                            "yaw": round(float(par["yaw"]), 1), "off_deg": round(fst[0][0], 1),
                            "stations": fst[3]}
        rec["start"] = np.round(np.asarray(node["pos"], np.float64), 2).tolist()
        fr = self.chain_free()
        fov = float(S["fov_deg"])
        for i in range(1, int(S.get("chain_rungs_max") or 24) + 1):
            left, gc, lc = self.goal_left(G)
            if left <= b_eff ** 2 or G["deep_m"] <= 1.5 * b_eff:   # covered (what is left are strips)
                rec["stop"] = "covered"
                break
            if self.n_gen >= mp.MAX_GROWN:
                rec["stop"] = "view cap"
                break
            pos = np.asarray(node["pos"], np.float64)
            c = tuple(self.chain_cell(pos[:2])[0])
            lij = self.chain_cell(lc)
            if not np.isfinite(D[c]) or D[c] <= 0 or not (lij == descend(D, c, fr["E"])[-1]).all(1).any():
                M = np.zeros(fr["F"].shape, bool)        # toward the goal cells still far
                M[lij[:, 0], lij[:, 1]] = True
                M[c] = False
                D = geodist(fr["F"], M, fr["h"], fr["E"])
                if not np.isfinite(D[c]):
                    rec["stop"] = "goal not reachable"
                    break
            cells = descend(D, c, fr["E"])
            path = np.r_[pos[None, :2], self.chain_xy(cells[1:])]
            # Z13b: per goal cell, all of them (S21c: not the deep ones only); Z13d 1: seen only from within b_eff
            unseen = gc[~self.cells_seen(gc, near_m=b_eff if S.get("chain_seen_near", True) else None)]
            seg =np.linalg.norm(np.diff(path, axis=0), axis=1)
            arc = np.r_[0.0, np.cumsum(seg)]

            def at(s):
                k = int(np.clip(np.searchsorted(arc, s) - 1, 0, max(len(seg) - 1, 0)))
                if not len(seg):
                    return path[0]
                t = np.clip((s - arc[k]) / max(seg[k], 1e-9), 0.0, 1.0)
                return path[k] + t * (path[k + 1] - path[k])

            if par is None:                               # the start station's view nearest the path direction
                ay0 = math.degrees(math.atan2(*(at(arc[-1] if arc[-1] < 1.0 else 1.0) - pos[:2])[::-1]))
                par = min(node["views"], key=lambda e: abs(_wrap(ay0 - e["yaw"])) + abs(float(e["pitch"])))
            step = self.chain_step_m(node, par)
            half = 0.5 * min(fov, float(par["fov"]))
            y0 = float(par["yaw"])
            cands = []                                    # Z13b: always a move to a new station (<= 1/3 depth);
            for fct in (1.0, 0.8, 0.6):                   # the new station may turn toward the path (<= FOV / 2)
                s = min(fct * step, arc[-1])
                if s < 0.25 * step:
                    continue
                n_in = int(np.searchsorted(arc, s))
                pre = np.r_[path[1:max(n_in, 1)], at(s)[None]]
                P3 = np.c_[pre, self.g.walk_at(np.c_[pre, np.zeros(len(pre))]) + S["cam_height"]]
                if not (np.isfinite(P3[:, 2]).all() and self.shown_empty(P3).all()):
                    rec["refused"]["not_shown_empty"] = rec["refused"].get("not_shown_empty", 0) + 1
                    continue
                q = at(s)
                ahead = at(min(s + step, arc[-1])) if arc[-1] - s > 0.25 * step else lc.mean(0)
                dy = _wrap(math.degrees(math.atan2(ahead[1] - q[1], ahead[0] - q[0])) - y0)
                turned = [] if abs(dy) < 1.0 else [y0 + math.copysign(min(abs(dy), x), dy) for x in (half, 0.5 * half)]
                yaws = turned + [y0] if abs(dy) > 0.5 * half else [y0] + turned[::-1]
                cands += [(q, y % 360.0) for k, y in enumerate(yaws) if all(abs(_wrap(y - z)) > 0.5 for z in yaws[:k])]
            e = None
            for v in cands:
                e = self.try_rung(C, node, par, v, unseen, cid, i, rec, goal=gc)
                if e is not None:
                    break
            if e is None:
                rec["stop"] = "no rung passed"
                break
            rec["moves"] += 1
            rec["turns"] += int(abs(_wrap(float(e["yaw"]) - y0)) > 0.5)
            rec["rungs"] += 1
            rec["path"].append(["move", np.round(np.asarray(e["node"]["pos"], np.float64), 2).tolist(),
                                round(float(e["yaw"]), 1), bool(e.get("behind_wall"))])
            node, par = e["node"], e
        else:
            rec["stop"] = "rung cap"
        rec["left_m2"] = round(self.goal_left(G)[0], 1)
        rec["deep_m"] = round(G.get("deep_m", 0.0), 2)
        return rec["rungs"]

    def chain_first(self, G, D, b_eff):
        """S21c (lead decision on Z13b): the chain's first rung may start from any tier-0 station with a view within
        2 b_eff of the path start (``chain_start``: the station nearest the goal along the free-space path). Each view
        is scored by how far its yaw (plus its pitch) is from the path direction at its own station (toward the path
        point one rung step ahead); the closest wins (a view within 1/2 FOV of it lets the first rung face the path,
        as the new station may turn <= FOV / 2), ties by path length. -> ((off deg, path m), node, view, n stations)
        or None"""
        fr = self.chain_free()
        p0 = np.asarray(G["start"][0]["pos"], np.float64)
        best, k = None, 0
        for n in self.nodes:
            if not n["views"] or int(n.get("tier", 0)) != 0:
                continue
            pos = np.asarray(n["pos"], np.float64)
            if math.hypot(*(pos[:2] - p0[:2])) > 2.0 * b_eff:
                continue
            c = tuple(self.chain_cell(pos[:2])[0])
            if not np.isfinite(D[c]):
                continue
            k += 1
            path = np.r_[pos[None, :2], self.chain_xy(descend(D, c, fr["E"])[1:])]
            for e in n["views"]:
                a = _path_at(path, self.chain_step_m(n, e))
                if np.hypot(*(a - pos[:2])) < 1e-6:
                    continue
                ay = math.degrees(math.atan2(a[1] - pos[1], a[0] - pos[0]))
                key = (abs(_wrap(ay - float(e["yaw"]))) + abs(float(e["pitch"])), float(D[c]))
                if best is None or key < best[0]:
                    best = (key, n, e)
        return None if best is None else best + (k,)

    def faces(self, q, yaw, U, fov):
        """S21 Z13b: a view at q with this yaw faces at least one of the cells U (XY): inside its half FOV and within
        max_dist. No line-of-sight test: as in Z8b the cell is the view's target, and a rung on the way round a wall
        does not see its target yet."""
        if not len(U):
            return False
        d = U - np.asarray(q, np.float64)[:2]
        r = np.hypot(d[:, 0], d[:, 1])
        a = (np.degrees(np.arctan2(d[:, 1], d[:, 0])) - yaw + 180.0) % 360.0 - 180.0
        return bool(((np.abs(a) <= 0.5 * fov) & (r <= float(self.S["max_dist"]))).any())

    def try_rung(self, C, node, par, v, unseen, cid, i, rec, goal=None, pitch=None, z=None):
        """Z13a / Z13b: one rung candidate, a move to a new station at the XY ``v[0]`` with the yaw ``v[1]`` (a rung
        never adds a view to an existing station), through the tests every view takes (try_emit: Z4, Z5, gain floor,
        known >= 0.30; the 0.85 upper bound and the second look do not apply to rungs; a new station: valid, node_ok,
        field, Y2 + Z1a spacing). Facing at least one goal cell no earlier view saw (``unseen``) it is
        ``behind_wall`` (Z8b: out of the order law (b) / (c)); otherwise the order law holds as a station rule.
        Success closes its own generation. -> the view or None"""
        S, ref = self.S, rec["refused"]

        def no(k):
            ref[k] = ref.get(k, 0) + 1
            return None

        fov = float(S["fov_deg"])
        pitch = float(par["pitch"]) if pitch is None else float(pitch)
        live = [n for n in self.nodes if n["views"]]
        yaw = float(v[1])
        q = np.array([v[0][0], v[0][1], 0.0])
        q[2] = self.g.walk_at(q[None])[0] + (S["cam_height"] if z is None else float(z))   # z: the ring climb's hag
        if not np.isfinite(q[2]) or not (self.valid(q[None]) & self.node_ok(q[None], np.zeros(1, np.int64)))[0]:
            return no("invalid")
        geo = float(self.field.at(q[None])[0])
        if not np.isfinite(geo) and z is not None and node.get("ci") is not None:
            geo = float(C["geo"][node["ci"]])          # the ring climb: a station in the air keeps its parent's geo
        if not np.isfinite(geo):
            return no("field")
        r_new = self.chain_ring                        # Z13b: one outer ring after the wave, so (b) holds
        wall = self.faces(q, yaw, unseen, fov)
        if not wall and not self.order_station_ok(q, r_new, live, b_rule=False):
            return no("order")
        band = int(C["band"][node["ci"]]) if node.get("ci") is not None else 1
        s = self.chain_station(C, q, band, geo)
        self.z8_ring[s], self.z8_wall[s] = r_new, wall
        if not self.spacing_ok(C, s, self.real_st):
            self.dead_st[s] = True
            return no("spacing")
        R = mp._rot(yaw, pitch)
        O = q + tp.OFFSET * (-R[:, 2])
        g_r = self.req_open()["g"]
        r0 = dict(self.emit_refused, **self.share_refused)
        e = self.try_emit(C, s, O, R, yaw, pitch, fov, band, 1, g_r, rung=True)
        if e is None:
            r1 = dict(self.emit_refused, **self.share_refused)
            for k in r1:
                if r1[k] > r0[k]:
                    no(k)
            self.dead_st[s] = True
            return None
        e.update(anchor=False, round_pick=1, chain=cid, rung=i, rung_kind="move",
                 goal_view=bool(goal is not None and self.faces(q, yaw, goal, fov)))   # Z13d 2: it sees its goal
        if wall:
            e["behind_wall"] = True
        self.number_band([e])
        self.req_close()
        return e

    def chain_station(self, C, q, band, geo):
        """Z13a: a new tier-0 station at q joins C (as Z8a's fallback stations do). -> its index"""
        fov = float(self.S["fov_deg"])
        hag = float(q[2] - self.g.walk_at(q[None])[0])
        new = {"pos": q[None], "tier": np.zeros(1, np.int64), "geo": np.array([geo]), "band": np.array([band]),
               "b": np.atleast_1d(self.spacing_b(q[None], None, fov)).astype(np.float64), "fov": np.array([fov]),
               "hag": np.array([hag]),
               "D": np.atleast_1d(self.station_depth(q[None], np.array([hag]))).astype(np.float64)}
        s = len(C["pos"])
        for k in C:
            C[k] = np.concatenate([C[k], new[k].astype(C[k].dtype)])
        self.real_st, self.dead_st = np.r_[self.real_st, False], np.r_[self.dead_st, False]
        return s

    # ---------------------------------------------------------------- S21d Z13a goal ring
    def ring_goals(self):
        """Z13a ring: goal_ring_n (4..8) stations goal_ring_h m over the zone ground around the zone centroid, at the
        p75 zone-cell distance from it (each snapped to its nearest zone cell, so it stands over the zone), yaw to the
        centre, pitch down to the centre's ground (median zone ground). -> ([(pos, yaw, pitch)], info)"""
        S, g, Z = self.S, self.g, self.zone_xy
        n = int(np.clip(int(S.get("goal_ring_n") or 6), 4, 8))
        h = float(S.get("goal_ring_h") or 12.0)
        c = Z.mean(0)
        r = float(np.percentile(np.hypot(*(Z - c).T), 75))
        zc = float(np.nanmedian(g.walk_at(np.c_[Z, np.zeros(len(Z))])))
        out = []
        for k in range(n):
            a = 2.0 * math.pi * k / n
            ang = np.abs((np.degrees(np.arctan2(Z[:, 1] - c[1], Z[:, 0] - c[0])) - math.degrees(a) + 180.0) % 360.0
                         - 180.0)
            sec = ang <= 180.0 / n                    # the zone cells of this station's sector: its radius is their
            rk = float(np.median(np.hypot(*(Z[sec] - c).T))) if sec.any() else r   # median distance (stays inside)
            p = c + min(r, rk) * np.array([math.cos(a), math.sin(a)])
            near = np.argsort(np.hypot(*(Z - p).T))[:400]     # the nearest zone cell where a station at h passes
            Q = np.c_[Z[near], np.zeros(len(near))]
            Q[:, 2] = g.walk_at(Q) + h
            ok = np.isfinite(Q[:, 2])
            ok[ok] = self.valid(Q[ok]) & self.node_ok(Q[ok], np.zeros(int(ok.sum()), np.int64))
            if not ok.any():                          # no station can stand at h near this ring point
                continue
            k0 = int(np.flatnonzero(ok)[0])
            xy, z = Q[k0, :2], float(Q[k0, 2])
            d = c - xy
            out.append((np.r_[xy, z], math.degrees(math.atan2(d[1], d[0])) % 360.0,
                        -math.degrees(math.atan2(z - zc, max(float(np.hypot(*d)), 1e-6)))))
        return out, {"centre": np.round(c, 2).tolist(), "radius_m": round(r, 2), "h_m": h, "n": n,
                     "centre_ground_z": round(zc, 2)}

    def ring_start(self, P, Y, Pi, half):
        """Z13a ring: the start view of a climb to the ring pose (P, Y, Pi): the view whose estimated rungs (moves of
        1/3 of its depth plus turns of 1/2 FOV) are fewest along an air path (straight, else straight up then across;
        every leg a free line of sight). -> (estimate, node, view, waypoints) or None"""
        best = None
        for n in self.nodes:
            q = np.asarray(n["pos"], np.float64)
            for e in n["views"]:
                if e.get("ring_goal") or e.get("photo"):
                    continue
                for W in ([q, P], [q, np.r_[q[:2], P[2]], P]):
                    W = np.array(W)
                    if los_free(self.g0, W[:-1], W[1:]).all():
                        break
                else:
                    continue
                L = float(np.linalg.norm(np.diff(W, axis=0), axis=1).sum())
                est = math.ceil(L / max(self.chain_step_m(n, e), 1e-3)) + \
                    math.ceil(max(_ang(e["yaw"], e["pitch"], Y, Pi) - 0.5, 0.0) / half)
                if best is None or est < best[0]:
                    best = (est, n, e, W)
        return best

    def goal_ring(self, C):
        """S21d Z13a ring (``goal_ring``): a climbing chain to each ring station through the air, then all ring views
        in one final generation (one request, no check gate). Each rung is a new station (``try_rung``; node_views_max
        is 1 for the viewer, so no turn in place) with one step budget: move / (1/3 of the parent's median depth) +
        turn / (1/2 FOV) <= 1, split so the move and the turn end together; never a full move and a full turn. Each
        rung is its own generation (check_gate). Rungs
        facing a zone cell no view saw within b_eff are out of the order law (Z13d 1 with the whole far zone as the
        ring's goal cells); the ring view is reached by one last move or turn. -> views added"""
        if not self.ring_on or self.zone_xy is None or "pos" not in C or not len(C["pos"]):
            return 0
        S = self.S
        half = 0.5 * float(S["fov_deg"])
        goals, rinfo = self.ring_goals()
        if getattr(self, "chain_ring", None) is None:
            self.chain_ring = 1 + max((int(n["ring"]) for n in self.nodes if n["views"] and not n.get("behind_wall")),
                                      default=0)
        rinfo.update(stations=[[*np.round(P, 2).tolist(), round(Y, 1), round(Pi, 1)] for P, Y, Pi in goals],
                     chains=[], views=0, refused={})
        self.chain_info["ring"] = rinfo
        if not self.S.get("goal_ring_climb", False):   # S22 Z14 4 (Z13e 2): no climb, the ring views placed directly
            return self.ring_direct(C, goals, rinfo)
        _, b_eff = self.chain_goals()
        ends, total = [], 0
        for P, Y, Pi in goals:
            if self.n_gen >= mp.MAX_GROWN:
                break
            cid = len(self.chain_info["chains"]) + 1
            rec = {"chain": cid, "ring_goal": [*np.round(P, 2).tolist(), round(Y, 1), round(Pi, 1)], "rungs": 0,
                   "moves": 0, "turns": 0, "stop": None, "refused": {}, "path": []}
            self.chain_info["chains"].append(rec)
            rinfo["chains"].append(cid)
            st = self.ring_start(P, Y, Pi, half)
            if st is None:
                rec["stop"] = "no air path"
                continue
            rec["est_rungs"], node, par, W = st[0], st[1], st[2], st[3]
            rec["start"] = np.round(np.asarray(node["pos"], np.float64), 2).tolist()
            cum = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(W, axis=0), axis=1))]

            def at(s):
                k = int(np.clip(np.searchsorted(cum, s) - 1, 0, len(W) - 2))
                t = np.clip((s - cum[k]) / max(cum[k + 1] - cum[k], 1e-9), 0.0, 1.0)
                return W[k] + t * (W[k + 1] - W[k])

            s_done, end = 0.0, None
            for i in range(1, int(S.get("chain_rungs_max") or 24) + 1):
                if self.n_gen >= mp.MAX_GROWN:
                    rec["stop"] = "view cap"
                    break
                step, left = self.chain_step_m(node, par), cum[-1] - s_done
                ang = _ang(par["yaw"], par["pitch"], Y, Pi)
                Mb, Tb = left / max(step, 1e-3), ang / half   # the move and turn budgets still needed
                if Mb + Tb <= 1.0 + 1e-9:
                    end = ("move", node, par)                 # the ring view is the last step
                    break
                if left <= 0.05:
                    rec["stop"] = "at the station, turn left"   # node_views_max 1: no turn without a move
                    break
                far = self.far_cells(None)[1]
                U = far[~self.cells_seen(far, near_m=b_eff)] if len(far) else far
                ft = Tb / (Mb + Tb)                           # one step budget split so both end together
                e = None
                for fct in (1.0, 0.8, 0.6):
                    s = min(fct * (1.0 - ft) * step, left)
                    y1, p1 = _turn(par["yaw"], par["pitch"], Y, Pi, fct * ft * half)
                    q = at(s_done + s)
                    hag = float(q[2] - self.g.walk_at(q[None])[0])
                    if not np.isfinite(hag):
                        rec["refused"]["no_ground"] = rec["refused"].get("no_ground", 0) + 1
                        continue
                    e = self.try_rung(C, node, par, (q[:2], y1), U, cid, i, rec, pitch=p1, z=hag)
                    if e is not None:
                        s_done += s
                        break
                if e is None:
                    rec["stop"] = "no rung passed"
                    break
                kind = "move" if ft < 1e-9 else "move+turn"
                e.update(rung_kind=kind, goal_view=False, budget=round(fct, 3))
                rec["moves"] += 1
                rec["turns"] += int(ft >= 1e-9)
                rec["rungs"] += 1
                total += 1
                rec["path"].append([kind, np.round(np.asarray(e["node"]["pos"], np.float64), 2).tolist(),
                                    round(float(e["yaw"]), 1), round(float(e["pitch"]), 1)])
                node, par = e["node"], e
            else:
                rec["stop"] = "rung cap"
            if end is not None:
                rec["stop"] = "ring view"
                ends.append((end, P, Y, Pi, cid, rec))
        g_r = self.req_open()["g"]                     # Z13a: all ring views in one final request
        for (kind, node, par), P, Y, Pi, cid, rec in ends:
            e = self.ring_view(C, kind, node, P, Y, Pi, g_r, rec)
            if e is not None:
                e.update(anchor=False, round_pick=1, chain=cid, rung=rec["rungs"] + 1, rung_kind=kind,
                         goal_view=True, ring_goal=True)
                rinfo["views"] += 1
                total += 1
        got = [e for e in (self.req or {}).get("views", []) if e.get("ring_goal")]
        if got:
            self.number_band(got)
        self.req_close()
        return total

    def ring_direct(self, C, goals, rinfo):
        """S22 Z14 4 (Z13e 2): each ring view placed at its ring station directly (no climb, no rungs; band and
        distance of the nearest station), all in one final generation. They are placed last, so export packing puts
        them in the request with the most context; pruning and the budget cut keep them (they count against the cap).
        -> views added"""
        g_r = self.req_open()["g"]
        XY = np.asarray(C["pos"], np.float64)[:, :2]
        rinfo["direct"] = []
        for P, Y, Pi in goals:
            if self.n_gen >= mp.MAX_GROWN:
                break
            rec = {"ring_goal": [*np.round(P, 2).tolist(), round(Y, 1), round(Pi, 1)], "stop": None, "refused": {}}
            rinfo["direct"].append(rec)
            ci = int(np.argmin(np.hypot(*(XY - np.asarray(P[:2], np.float64)).T)))
            e = self.ring_view(C, "move", {"ci": ci}, P, Y, Pi, g_r, rec)
            rec["stop"] = "ring view" if e is not None else "refused"
            if e is not None:
                e.update(anchor=False, round_pick=1, rung_kind="direct", goal_view=True, ring_goal=True)
                rinfo["views"] += 1
        got = [e for e in (self.req or {}).get("views", []) if e.get("ring_goal")]
        if got:
            self.number_band(got)
        self.req_close()
        return rinfo["views"]

    def ring_view(self, C, kind, node, P, Y, Pi, g_r, rec):
        """Z13a ring: the ring view itself, inside the open final request: a turn at the last rung station, or a move
        to the ring station P (a new station, valid + node_ok, spacing). -> view or None"""
        fov = float(self.S["fov_deg"])
        R = mp._rot(Y, Pi)
        if kind == "turn":
            s, q = int(node["ci"]), np.asarray(node["pos"], np.float64)
        else:
            q = np.asarray(P, np.float64)
            if not (self.valid(q[None]) & self.node_ok(q[None], np.zeros(1, np.int64)))[0]:
                rec["refused"]["ring_invalid"] = 1
                return None
            s = self.chain_station(C, q, int(C["band"][node["ci"]]), float(C["geo"][node["ci"]]))
            self.z8_ring[s], self.z8_wall[s] = self.chain_ring, True
            if not self.spacing_ok(C, s, self.real_st):
                self.dead_st[s] = True
                rec["refused"]["ring_spacing"] = 1
                return None
        r0 = dict(self.emit_refused, **self.share_refused)
        e = self.try_emit(C, s, q + tp.OFFSET * (-R[:, 2]), R, Y, Pi, fov, int(C["band"][s]), 1, g_r, rung=True)
        if e is None:
            r1 = dict(self.emit_refused, **self.share_refused)
            rec["refused"].update({"ring_" + k: r1[k] - r0[k] for k in r1 if r1[k] > r0[k]})
            if kind != "turn":
                self.dead_st[s] = True
            return None
        e["behind_wall"] = True                        # the ring sees the scene from a height no earlier view had
        return e

    def peek_live(self, C, k):
        """S20 Z3: how many candidate views of band k could join the open request now (coarse known >= self.known_lo or
        coarse overlap >= self.known_lo with its window views; gain floor; a live, shown-empty station)."""
        sts, B = self.band_B(C, k)
        self._band_B[k] = (sts, B)
        if B is None:
            return 0
        vst, A = B["st"], B["A"]
        allv = np.arange(len(vst))
        kf, _ = self.known_frac(A, allv)
        ok = (self.gains(A, allv) >= self.S["min_new_cells"]) & ~self.dead_st[vst]
        if self.one_hop and self.req and self.req["anchors"]:
            U = np.unique(np.concatenate(self.req["anchors"]))
            h = A["c"] >= 0
            ov = (np.isin(A["c"], U) & h).sum(1) / np.maximum(h.sum(1), 1)
            ok &= (kf >= self.known_lo) | (ov >= self.known_lo)
        else:
            ok &= kf >= self.known_lo
        if ok.any() and self.st_empty:
            ok[ok] = self.empty_ok(C, vst[ok])
        return int(ok.sum())

    def try_emit(self, C, s, O, R, y, p, f, band, r, g_r, look_back=False, hop_ok=False, rung=False):
        """The exact test of one candidate view (full cast): gain floor and the Y3 window (second look above it);
        makes the station real and emits the view. -> the view or None."""
        need = self.S["min_new_cells"]
        # S19c (splats-1 b120 profile: the ray marcher is 65 of 173 s): a candidate refused in one round is tried
        # again in later rounds with the same pose; its full cast is geometry only (rays, R4's cast, the targets in
        # its frame), so it is kept and reused. Exact keys, FIFO beyond FULL_CACHE_MAX.
        key = (np.asarray(O, np.float64).tobytes(), np.asarray(R, np.float64).tobytes(), float(f))
        F = self.full_cache.get(key)
        if F is None:
            F = self.cast_rays([O], [R], [f], tp.RAYS_W, tp.RAYS_H)
            self.full_cache[key] = F
            if len(self.full_cache) > FULL_CACHE_MAX:
                del self.full_cache[next(iter(self.full_cache))]
        else:
            self.full_cache_hits += 1
        self.n_marched += 1
        if not self.view_ok(F, [0])[0]:               # S20 Z4 / Z5
            self.emit_refused["shares"] += 1
            return None
        kfi, hits = self.known_frac(F, [0])
        k = float(kfi[0])
        gf = float(self.gains(F, [0])[0])
        hop = None
        if gf >= need and k < self.known_lo - 1e-12 and hop_ok and self.one_hop:   # S20 Z11: one hop in the request
            hop = self.hop_overlap(F["c4"][0])
            if hop < self.known_lo - 1e-12:
                self.req_info["hop_refused"] += 1
                return None
        elif gf < need or k < self.known_lo - 1e-12:
            self.emit_refused["gain" if gf < need else "known_lo"] += 1
            return None
        second = k > KNOWN_HI + 1e-12 and not rung        # S21 Z13b: a rung's job is to be anchored
        if second and self.near_pair_gain(F) < need:
            self.emit_refused["second"] += 1
            return None
        if not self.real_st[s]:
            self.real_st[s] = True
            self.nodes_of[s] = self.new_node(C["pos"][s], y, f, C["hag"][s], C["tier"][s],
                                             self.z8_ring.get(int(s), band), C["geo"][s], C["b"][s], ci=s, g0=g_r)
            if self.z8_wall.get(int(s)):              # S20 Z8b: its target was unseen when it became real
                self.nodes_of[s]["behind_wall"] = True
                self.z8_info["behind_wall_stations"] += 1
        e = self.emit(self.nodes_of[s], y, p, f, F, 0, gf, k, float(hits[0]), self.n_gen)
        e.update(round=r, g0=g_r, second_look=bool(second), look_back=bool(look_back), one_hop=hop is not None)
        if self.nodes_of[s].get("behind_wall"):
            e["behind_wall"] = True
        if hop is not None:
            e["hop_overlap"] = round(hop, 4)
            self.req_info["one_hop"].append([round(k, 4), round(hop, 4)])
        self.req_add(e)
        return e

    def grow_round(self, C, B, band, r, info):
        """Y4: one round of a band = one request: anchors farthest-first, then by gain, at most round_views_max."""
        S = self.S
        need = S["min_new_cells"]
        vst, A, used, closed = B["st"], B["A"], B["used"], B["closed"]
        real, dead = self.real_st, self.dead_st
        Q = self.req_open()                           # S20 Z3: the round fills the open request
        g_r = Q["g"]
        allv = np.arange(len(vst))
        for s in np.unique(vst[~used & ~dead[vst] & ~closed[vst]]):
            if not real[s] and not self.spacing_ok(C, int(s), real, g_r):
                dead[s] = True
                info["spacing_killed"] += 1
        kf, _ = self.known_frac(A, allv)              # coarse: pre-filter and rank; try_emit decides on the full cast
        gn = self.gains(A, allv)
        open_ = ~used & ~dead[vst] & ~closed[vst] & (gn >= need)
        if self.st_empty and open_.any():             # S20 Z11: new stations only where shown empty
            emp = np.ones(len(vst), bool)
            emp[open_] = self.empty_ok(C, vst[open_])
            self.req_info["empty_refused"] += int(len(np.unique(vst[open_ & ~emp])))
            open_ &= emp
        live = (kf >= self.known_lo) & open_
        n_live = int(live.sum())
        pref = prefer(kf)
        chosen = []
        cap = min(int(S["round_views_max"]), self.req_max) - len(Q["views"])
        n_anchor = min(cap, int(S["round_anchors"]))

        def take(i, anchor, hop=False):
            live[i] = False
            s = int(vst[i])
            nd = self.nodes_of.get(s)
            if dead[s] or (nd is not None and len(nd["views"]) >= self.vmax):
                return False
            if not real[s]:
                if not self.spacing_ok(C, s, real, g_r):
                    dead[s] = True
                    info["spacing_killed"] += 1
                    return False
            elif not self.yaw_ok(nd, B["y"][i], B["f"][i]):
                return False
            e = self.try_emit(C, s, B["O"][i], B["R"][i], B["y"][i], B["p"][i], B["f"][i], band, r, g_r, hop_ok=hop)
            if e is None:
                return False
            e.update(anchor=bool(anchor), round_pick=len(chosen) + 1)
            chosen.append(e)
            used[i] = True
            if len(self.nodes_of[s]["views"]) >= self.vmax:
                live[vst == s] = False
            return True

        while len(chosen) < n_anchor and live.any():   # anchors: the largest minimum distance to every station so far
            idx = np.flatnonzero(live)
            sts = np.unique(vst[idx])
            ref = np.array([n["pos"] for n in self.nodes], np.float64)
            mind = np.linalg.norm(C["pos"][sts][:, None] - ref[None], axis=2).min(1)
            picked = False
            for s in sts[np.argsort(-mind, kind="stable")]:
                vi = idx[vst[idx] == s]
                g = self.gains(A, vi)
                for j in np.argsort(-(g * pref[vi]), kind="stable"):
                    if g[j] < need:
                        live[vi[j]] = False
                    elif live[vi[j]] and take(int(vi[j]), True):
                        picked = True
                        break
                if picked:
                    break
            if not picked:
                break
        heap = [(-float(gn[i] * pref[i]), int(i)) for i in np.flatnonzero(live)]
        heapq.heapify(heap)
        while heap and len(chosen) < cap:              # then by gain (lazy greedy)
            _, i = heapq.heappop(heap)
            if not live[i]:
                continue
            gi = float(self.gains(A, [i])[0])
            if gi < need:
                live[i] = False
                continue
            key = gi * float(pref[i])
            if heap and key < -heap[0][0]:
                heapq.heappush(heap, (-key, i))
                continue
            take(i, False)
        n_hop = 0
        if self.one_hop and Q["anchors"] and len(chosen) < cap:
            # S20 Z11: views under KNOWN_LO that overlap a window view of this request (coarse: its union; exact:
            # one view, in try_emit); one hop only, the anchors are never hop views
            U = np.unique(np.concatenate(Q["anchors"]))
            c = A["c"]
            h = c >= 0
            ov = (np.isin(c, U) & h).sum(1) / np.maximum(h.sum(1), 1)
            hl = (kf < self.known_lo) & (ov >= self.known_lo) & open_ & ~used
            heap = [(-float(gn[i] * prefer(ov[i])), int(i)) for i in np.flatnonzero(hl)]
            heapq.heapify(heap)
            live[:] = False
            live[hl] = True
            while heap and len(chosen) < cap:
                _, i = heapq.heappop(heap)
                if not live[i] or float(self.gains(A, [i])[0]) < need:
                    continue
                n_hop += int(take(i, False, hop=True))
        self.number_band(chosen)
        for e in chosen:
            closed[e["node"]["ci"]] = True
        if len(Q["views"]) >= self.req_min:          # S20 Z3: a full enough request closes; else it stays open
            self.req_close()
        info["rounds"].append([n_live, len(chosen), n_hop])
        return chosen

    def look_back(self, C):
        """Y5: the closing round (see the module notes). The view aims at the trunk (pitch clamped to -45..+30)."""
        S = self.S
        need = S["min_new_cells"]
        t = np.asarray(self.nodes[0]["pos"], np.float64)
        band_nodes = [n for n in self.nodes if n.get("ci") is not None and n["views"]]
        self.look_info = {"far_ends": 0, "candidates": 0, "views": 0}
        if not band_nodes or not len(C["pos"]):
            return 0
        g_r = self.req_open()["g"]                    # S20 Z3: the look-back views join the open request
        part = []
        ends = {}
        for n in band_nodes:
            az = math.degrees(math.atan2(n["pos"][1] - t[1], n["pos"][0] - t[0])) % 360.0
            sec = int(az // (360.0 / LOOK_SECTORS))
            if sec not in ends or n["geo"] > ends[sec]["geo"]:
                ends[sec] = n
        self.look_info["far_ends"] = len(ends)
        chosen = []
        for sec in sorted(ends):
            n = ends[sec]
            d = np.linalg.norm(C["pos"] - n["pos"], axis=1)
            cand = np.flatnonzero((d <= LOOK_REACH_B * n["b"]) & (C["geo"] >= n["geo"] - n["b"]) & ~self.dead_st
                                  & ~self.real_st)
            cand = [int(s) for s in cand if self.spacing_ok(C, int(s), self.real_st, g_r)]
            if cand and self.st_empty:                # S20 Z11: new stations only where shown empty
                cand = [s for s, ok in zip(cand, self.empty_ok(C, cand)) if ok]
            if self.vmax > 1 and len(n["views"]) < self.vmax:
                cand.append(int(n["ci"]))
            if not cand:
                continue
            self.look_info["candidates"] += len(cand)
            yp = []
            for s in cand:
                v = t - C["pos"][s]
                yp.append((math.degrees(math.atan2(v[1], v[0])),
                           float(np.clip(math.degrees(math.atan2(v[2], math.hypot(v[0], v[1]))), -45.0, 30.0))))
            Rs = [mp._rot(y, p) for y, p in yp]
            O = [C["pos"][s] + tp.OFFSET * (-R[:, 2]) for s, R in zip(cand, Rs)]
            fv = [float(C["fov"][s]) for s in cand]
            A = self.cast_rays(O, Rs, fv, mp.LO_W, mp.LO_H)
            kf, _ = self.known_frac(A, np.arange(len(cand)))
            gn = self.gains(A, np.arange(len(cand)))
            for j in np.argsort(-self.score(gn, np.minimum(kf, 1.0)), kind="stable"):
                s = cand[j]
                if gn[j] < need or kf[j] < self.known_lo:     # S19b: why candidates fail, for the Y7 verdict
                    k = "below_floor" if gn[j] < need else "known_below"
                    self.look_info[k] = self.look_info.get(k, 0) + 1
                    continue
                if kf[j] > KNOWN_HI:
                    self.look_info["known_above"] = self.look_info.get("known_above", 0) + 1
                if self.real_st[s] and not self.yaw_ok(self.nodes_of[s], yp[j][0], fv[j]):
                    continue
                e = self.try_emit(C, s, O[j], Rs[j], yp[j][0], yp[j][1], fv[j], int(C["band"][s]), 1, g_r,
                                  look_back=True)
                if e is not None:
                    e.update(anchor=False, round_pick=len(chosen) + 1)
                    chosen.append(e)
                    part.append(e)
                    if self.req_mode and len(self.req["views"]) >= self.req_max:   # S20 Z3: a full request closes, the rest
                        self.number_band(part)                      # opens the next one
                        part = []
                        self.req_close()
                        g_r = self.req_open()["g"]
                    break
                self.look_info["refused_exact"] = self.look_info.get("refused_exact", 0) + 1
        self.number_band(part)
        self.look_info["views"] = len(chosen)
        return len(chosen)

    def make_generations(self, kgen):
        """Y4: one request per generation (a round is one request). S22 Z14 3: the copy check runs first."""
        if self.packing and not self.req_mode:
            kgen = self.copy_check(kgen)
        super().make_generations(kgen)
        for G in self.generations:
            vs = [e for e in kgen if e["gen"] == G["gen"]]
            for e in vs:
                e["request"] = 1
            G["requests"] = [[f"{e['node']['id']}-{e['dir']}" for e in vs]]
        self.export_requests(kgen)

    def pack(self, kgen):
        """S22 Z14 1: ``pack_requests`` on the kept targets (the photo is every request's context, not a target)."""
        S = self.S
        vs = [e for e in kgen if not e["photo"]]
        if str(S.get("request_cut") or "patch").strip().lower() == "plain":
            return pack_requests(vs, S.get("request_targets_max") or 32, S.get("request_context_max", 10))
        ph = [e for e in kgen if e["photo"] and "hu4" in e]       # N1c W7: patches next to generated space
        return pack_patches(vs, S.get("request_targets_max") or 32, S.get("request_context_max", 10),
                            float(S.get("request_overlap", 0.3)), ph[0] if ph else None,
                            stack=bool(S.get("request_stack", True)), by_node=bool(getattr(self, "stack_by_node", False)))

    def copy_check(self, kgen):
        """S22 Z14 3 (T2b): pack, flag every target against its context frames (the photo and its request's earlier
        views, ``copy_flags``), drop the flagged views (``copy_drop``: ``order`` None, reason "copy"), renumber and
        pack again until none is flagged (at most 5 rounds). -> the kept views"""
        S = self.S
        k1, deg = float(S.get("copy_known1", 0.5)), float(S.get("copy_heading_deg", 5.0))

        def short(c):
            return self.chain_step_m(c["node"], c)

        def vid(c):
            return "photo" if c["photo"] else f"{c['node']['id']}-{c['dir']}"

        info = {"known1": k1, "heading_deg": deg, "flagged": [], "dropped": 0, "rounds": 0}
        for rnd in range(1, 6):
            photo = [e for e in kgen if e["photo"]]
            reqs, ctx = self.pack(kgen)
            bad = []
            for q, (vs, cx) in enumerate(zip(reqs, ctx), 1):
                for e in vs:
                    f = copy_flags(e, photo + cx, k1, deg, short)
                    if f:
                        bad.append(e)
                        info["flagged"].append({"view": vid(e), "request": q, "round": rnd, "ring": bool(
                            e.get("ring_goal")), "flags": [[k, vid(c), v] for k, c, v in f]})
            info["rounds"] = rnd
            if not bad or not S.get("copy_drop", True):
                break
            ids = {id(e) for e in bad}
            for e in bad:
                e["copy_from"], e["order"], e["reason"] = e["order"], None, "copy"
            kgen = [e for e in kgen if id(e) not in ids]
            info["dropped"] += len(bad)
            for o, e in enumerate(kgen, 1):
                e["order"] = o
        self.copy_info = info
        return kgen

    # ---------------------------------------------------------------- S20 Z12 requests at export, Z2b
    def fusion_extra(self):
        """N1c W5: ids of frames that exist already and go into the fusion only (none here; walk plans: his frames)."""
        return []

    def form_requests(self, kgen):
        """Z12: the requests sent to Atlas, formed at export. Generation mode: consecutive generations merged in
        generation order into requests of <= req_max views (a generation that does not fit starts the next request;
        one larger than req_max is split). Z2b: a request holding photo-station views takes views of the next
        generation until it also holds >= 2 other positions. Request mode: one request per generation (S20c). The
        photo (order 1) is the input of every request, not a target. S22 Z14 1 (``request_packing`` "z14", the
        default in generation mode): replaced by ``pack`` (contexts kept in ``_ctx``). -> lists of views."""
        if self.packing and not self.req_mode:
            reqs, self._ctx = self.pack(kgen)
            return reqs
        t0 = self.nodes[0] if self.nodes else None
        gens = {}
        for e in kgen:
            if not e["photo"]:
                gens.setdefault(int(e["gen"]), []).append(e)
        if self.req_mode:
            return list(gens.values())

        def z2b_short(q):
            return any(e["node"] is t0 for e in q) and len({id(e["node"]) for e in q if e["node"] is not t0}) < 2

        reqs, cur, cap = [], [], max(1, self.req_max)
        for vs in gens.values():
            vs = list(vs)
            if any(e.get("chain") or e.get("ring_goal") for e in vs):   # S21 Z13a: a rung generation (and a goal
                if cur:                                                 # ring) is its own request, in chain order
                    reqs.append(cur)
                    cur = []
                reqs.append(vs)
                continue
            while vs:
                room = cap - len(cur)
                if len(vs) <= room:
                    cur, vs = cur + vs, []
                elif cur and not z2b_short(cur):
                    reqs.append(cur)
                    cur = []
                else:                                 # over the cap, or Z2b still short: split this generation
                    cur, vs = cur + vs[:room], vs[room:]
                    reqs.append(cur)
                    cur = []
        if cur:
            reqs.append(cur)
        return reqs

    def export_requests(self, kgen):
        """Z12: number the export requests (view ``req``, 1..), and report per view whether its station was shown
        empty by the photo and the views of earlier requests (``shown_empty`` on their rays; the photo station and a
        station that an earlier request already used count as shown). Reported only, not a gate. Z2b: whether each
        request with photo-station views holds >= 2 other positions."""
        reqs = self.form_requests(kgen)
        t0 = self.nodes[0] if self.nodes else None
        free = [(np.asarray(e["o"], np.float64), e["_fd"], e["_ft"],
                 math.cos(math.radians(float(e["fov"]) / tp.RAYS_W))) for e in kgen if e["photo"] and "_fd" in e]
        used, out, n_not, z2b = set(), [], 0, []
        for q, vs in enumerate(reqs, 1):
            P = np.array([np.asarray(e["node"]["pos"], np.float64) for e in vs])
            se = self.shown_empty(P, free) if free else np.zeros(len(vs), bool)
            for e, s in zip(vs, se):
                ok = bool(s) or e["node"] is t0 or id(e["node"]) in used
                e["req"], e["station_shown_empty"] = q, ok
                n_not += int(not ok)
            used |= {id(e["node"]) for e in vs}
            free += [(np.asarray(e["o"], np.float64), e["_fd"], e["_ft"],
                      math.cos(math.radians(float(e["fov"]) / tp.RAYS_W))) for e in vs if "_fd" in e]
            at0 = [e for e in vs if e["node"] is t0]
            others = len({id(e["node"]) for e in vs if e["node"] is not t0})
            if at0:
                z2b.append({"request": q, "photo_station_views": len(at0), "other_positions": others,
                            "ok": others >= 2})
            ch = sorted({int(e["chain"]) for e in vs if e.get("chain")})
            out.append({"request": q, "gens": sorted({int(e["gen"]) for e in vs}),
                        "views": [f"{e['node']['id']}-{e['dir']}" for e in vs],
                        # S21 Z13a: a rung's output passes the check gate before it becomes context
                        "check_gate": bool(ch) and not any(e.get("ring_goal") for e in vs), "chain": ch,
                        "goal_ring": any(e.get("ring_goal") for e in vs)})
            if self.packing and not self.req_mode:        # S22 Z14 1: the context frames sent with this request
                out[-1]["context"] = ["photo"] + [f"{c['node']['id']}-{c['dir']}" for c in self._ctx[q - 1]]
        nv = sum(len(vs) for vs in reqs)
        self.requests_out = out
        # N1c W5: the refined fusion gets every frame there is: the photo, fusion-only frames (``fusion_extra``: frames
        # that exist already and are never context) and every new view; one recon takes <= FUSION_MAX posed frames
        ex = list(self.fusion_extra())
        self.fusion_out = {"frames": ["photo"] + ex + [v for q in out for v in q["views"]], "fusion_only": ex,
                           "max": FUSION_MAX}
        nf = len(self.fusion_out["frames"])
        if nf > FUSION_MAX:
            raise ValueError(f"fusion export: {nf} frames > {FUSION_MAX} (api.models posedFrames max_length)")
        self.export_info = {"anchor_mode": "request" if self.req_mode else "generation", "requests": len(out),
                            "views_per_request": [len(q["views"]) for q in out], "size_max": self.req_max,
                            "not_shown_empty_views": n_not,
                            "not_shown_empty_share": round(n_not / nv, 4) if nv else 0.0, "z2b": z2b,
                            "check_gate_requests": int(sum(q["check_gate"] for q in out)),
                            "chain_requests": int(sum(bool(q["chain"]) for q in out))}
        self.export_info["fusion"] = {"frames": nf, "fusion_only": len(ex), "new_views": nv, "max": FUSION_MAX,
                                      "ok": nf <= FUSION_MAX}
        if self.packing and not self.req_mode:            # S22 Z14 1 / 3
            ci = self.copy_info or {}
            ph = [e for e in kgen if e["photo"] and "hu4" in e]
            vids = [e for e in kgen if not e["photo"] and "tc" in e]
            self.export_info.update(packing="z14", targets_max=int(self.S.get("request_targets_max") or 32),
                                    cut=str(self.S.get("request_cut") or "patch"),
                                    per_request=request_report(reqs, self._ctx, ph[0] if ph else None),
                                    cross_pair_share=cross_pair_share(
                                        [e["tc"] for e in kgen if "tc" in e], [e["o"] for e in kgen if "tc" in e],
                                        [0 if e["photo"] else int(e["req"]) for e in kgen if "tc" in e],
                                        self.tpos, self.tW) if vids and len(self.tW) else None,
                                    context_frames=[len(q["context"]) for q in out],
                                    copy={k: ci.get(k) for k in ("known1", "heading_deg", "dropped", "rounds")},
                                    copy_flagged=len(ci.get("flagged") or []), copy_flags=(ci.get("flagged") or [])[:60])

    # ---------------------------------------------------------------- Y1 one FOV per station
    def band_views(self, C, sts):
        vst, vy, vp, vf = [], [], [], []
        sts = np.asarray(sts, np.int64)
        if len(sts) and len(self.tW) and "pos" in C:     # S18b: a station whose visible unpaired weight is under the floor gets none
            need = float(self.S["min_new_cells"]) / GAIN_UNITS                # (exact: a view's gain is at most it)
            bound = np.array([self.tW[ids[~self.tpair[ids]]].sum() for ids, _, _ in self.station_vis(C["pos"][sts])])
            self.skipped_stations = getattr(self, "skipped_stations", 0) + int((bound < need).sum())
            sts = sts[bound >= need]
        for s in sts:
            for y, p in self.layout(int(C["tier"][s])):
                vst.append(s)
                vy.append(y)
                vp.append(p)
                vf.append(float(C["fov"][s]))
        return vst, vy, vp, vf

    # ---------------------------------------------------------------- V4 pruning, output
    def prune_mould(self, gen):
        S = self.S
        self.prune_info = {"views_before": len(gen), "mode": "viewer weight (S18 V4)",
                           "prune_min_weight": S["prune_min_weight"], "coverage_before": round(self.coverage(), 4)}
        if not S["prune"] or not gen:
            return np.ones(len(gen), bool)
        t0 = time.perf_counter()
        # S19b: the in-order cell model of the old gate counted views of the same generation as known, so pruning kept
        # views that Y4's per-generation known (R4) then dropped in a cascade (splats-1: 449 -> 10 views, coverage
        # 0.92 -> 0.20). The gate is now the exact per-generation known of the kept set.
        base = self.exact_gate_pass(gen, np.ones(len(gen), bool))

        def gate_fn(k):                                # no kept view newly fails the gate (S20 Z11: or one hop)
            ok = self.exact_gate_pass(gen, k)
            return all(ok[j] or not base[j] for j in ok)

        # Z13d decision 2: rung views are never pruned one by one; a chain is kept or dropped as a whole
        cj = [j for j, e in enumerate(gen) if e.get("chain")] if S.get("chain_prune_whole", True) else []
        kept, info = prune_viewer([e["tc"] for e in gen], [e["o"] for e in gen], self.tpos, self.tW,
                                  S["prune_min_weight"],   # S22 Z14 4: the goal ring is kept whole
                                  fixed=[j for j, e in enumerate(gen) if e["photo"] or e.get("sphere") or
                                         (e.get("ring_goal") and not e.get("chain"))] + cj,   # N1h W15: sphere kept
                                  min_overlap=self.known_lo, gate_fn=gate_fn)
        if cj:
            info["chains"] = self.prune_chains(gen, kept)
        kept = self.exact_gate(gen, kept)
        self.prune_info.update(info, views_pruned=int((~kept).sum()), exact_gate_dropped=self.exact_gate_dropped,
                               seconds=round(time.perf_counter() - t0, 1))
        return kept

    def prune_chains(self, gen, kept):
        """Z13d decision 2 (lead): a chain (its rungs plus its goal views) is kept when its goal views add more needed
        coverage per paid view than the worst kept non-chain view adds (its unique target weight among the kept
        non-chain views, photo out); otherwise all its views are dropped (``kept`` is changed in place). Needed
        coverage = target weight (``tW``) the goal views cover and no kept non-chain view covers. -> report"""
        W = self.tW
        ch = {}
        for j, e in enumerate(gen):
            if e.get("chain"):
                ch.setdefault(int(e["chain"]), []).append(j)
        base = [j for j in range(len(gen)) if kept[j] and not gen[j].get("chain")]
        cnt = np.zeros(len(W), np.int64)
        for j in base:
            cnt[np.unique(gen[j]["tc"])] += 1
        worst, wj = None, None
        for j in base:
            if gen[j]["photo"]:
                continue
            t = np.unique(gen[j]["tc"])
            w = float(W[t[cnt[t] == 1]].sum())
            if worst is None or w < worst:
                worst, wj = w, j
        worst = 0.0 if worst is None else worst
        out = {"worst_view_w": round(worst, 6),
               "worst_view": f"{gen[wj]['node']['id']}-{gen[wj]['dir']}" if wj is not None else None, "chains": []}
        for cid, J in sorted(ch.items()):
            gv = [j for j in J if gen[j].get("goal_view")]
            T = np.unique(np.concatenate([np.asarray(gen[j]["tc"], np.int64) for j in gv])) if gv \
                else np.zeros(0, np.int64)
            add = float(W[T[cnt[T] == 0]].sum())
            keep = add / len(J) > worst
            if not keep:
                kept[J] = False
            out["chains"].append({"chain": cid, "views": len(J), "goal_views": len(gv), "added_w": round(add, 6),
                                  "per_view_w": round(add / len(J), 6), "kept": bool(keep)})
        return out

    def finalize_mould(self):
        super().finalize_mould()
        kgen = sorted((e for nd in self.nodes for e in nd["views"] if e["order"]), key=lambda e: e["order"])
        self.tcov[:] = False
        self.tpair[:] = False
        self.tnobs[:] = 0
        self.curve = []
        for e in kgen:
            self.observe_targets(e["tc"], e["o"])
            self.curve.append([e["order"], round(self.coverage(), 5)])
        self.prune_info["coverage_after"] = round(self.coverage(), 4)

    def viewer_info(self):
        c = np.array([x for _, x in self.curve]) if self.curve else np.zeros(0)

        def first(q):
            k = np.flatnonzero(c >= q)
            return int(k[0]) + 1 if len(k) else None

        return dict(self.vinfo, coverage_plan=round(self.coverage(), 4),
                    pair_share_plan=round(float(self.tW[self.tpair].sum()), 4) if len(self.tW) else 0.0,
                    views_for_plan={"0.5": first(0.5), "0.6": first(0.6)}, gain_units=GAIN_UNITS,
                    stations_skipped_by_bound=int(getattr(self, "skipped_stations", 0)),
                    coarse_casts_shared=int(getattr(self, "coarse_shared", 0)),
                    trunk_phase_generations=self.trunk_T, exact_gate_dropped=self.exact_gate_dropped,
                    full_cast_cache_hits=self.full_cache_hits, full_casts=self.n_marched,
                    round_sizes=list(self.round_sizes), look_back=dict(self.look_info), fov_deg=self.S.get("fov_deg"),
                    share_refused=dict(self.share_refused), z_refused=dict(self.z_refused),
                    emit_refused=dict(self.emit_refused), export=dict(getattr(self, "export_info", {})),
                    chains=dict(self.chain_info),
                    frontier=dict(self.z8_info, on=self.z8, steps=self.z8_info["steps"][-80:],
                                  steps_total=len(self.z8_info["steps"])),
                    requests={"size_min": self.req_min, "size_max": self.req_max, "sizes_grown": list(self.round_sizes),
                              "one_hop_grown": len(self.req_info["one_hop"]),
                              "one_hop_known_overlap": self.req_info["one_hop"][:60],
                              "hop_refused": self.req_info["hop_refused"],
                              "empty_refused_station_rounds": self.req_info["empty_refused"],
                              "free_views": len(self.free_views),
                              "empty_stations_judged": len(self._eok),
                              "empty_stations_shown": int(sum(self._eok.values())),
                              "stall_closed": int(sum(b.get("stall_closed", 0) for b in self.bands))},
                    measure="planning approximation (station cube visibility, target sample); R5 / R8 / R9 use "
                            "viewer_cover.tree_measure")
