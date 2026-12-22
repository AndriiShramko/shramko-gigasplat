"""N1p (lane walk-plan, docs/wip/walk-plan.md "## N1p"): the context of a paid request is checked per TARGET, not per
request: every target's best-seeing accepted frame (or one within COVER_TOL of it) must be in the context of its own
operation. When CTX_MAX frames cannot do that for all targets of a request, the targets split by area into operations,
each with its own context (rate card: an extra operation costs 40 credits more).

"Seen" is the overlap of ``scripts/qa`` gen_checks (``check_direction``: the share of the source's valid pixels inside
its 60 deg cone that land in the reference image, inside its cone, on valid depth and not more than 20 % behind it).
A bought or his frame has real depth; a planned target has none yet: its depth is the nearest point of the accepted
frames in each pixel (``splat_frame``); a pixel without one is unknown (counts as not seen by anyone) unless the known
grid says sky. Checked on request 2 of «тест 2» (28 targets, what was known before it against its real depth,
``work/t2/n1p/calib2.log``): the predicted best frame is within COVER_TOL of the measured best for 21 of 28 targets, one
of the two / three best predicted for 26 / 28; the depth ray cast in the grid gave 15 / 23 / 23. Hence ``deep_needs``:
the two best predicted frames of every target. Backtest on request 2 (``work/t2/n1p/backtest.log``, judged by the
measured overlaps): the context it was sent with misses the rule for 6 of 28 targets, one operation built on the best
predicted frame only for 8, two operations with the two best predicted frames for none.
"""
import math

import numpy as np

CONF_MIN, HIDDEN_REL, CONE_DEG = 0.3, 0.2, 60.0      # gen_checks PIX: conf_min, hidden_rel, max_axis_deg
WORK_W = 320                 # gen_checks working width
PRED_W = 160                 # rays across a planned target
PRED_FAR_M = 60.0            # rays end here (walk_bought.DEPTH_CAP_M)
COVER_TOL = 0.05             # a context frame this close to the best counts as the best
SEEN_MIN = 0.10              # gen_checks min_overlap: under it a pair does not overlap; best < this = new territory
CTX_MAX = 11                 # context frames per operation (the photo is one of them)


class Frame:
    """One posed depth image: ``depth`` (h, w) z-depth, NaN where invalid; ``unknown`` (h, w) bool: a ray into unknown
    space (predicted targets only). c2w: OpenGL axes (x right, y up, looking along -z), planner frame."""

    def __init__(self, fid, c2w, fov_h, depth, unknown=None):
        self.id = str(fid)
        M = np.asarray(c2w, np.float64)
        self.R, self.p, self.fov = M[:3, :3], M[:3, 3], float(fov_h)
        self.depth = np.asarray(depth, np.float64)
        h, w = self.depth.shape
        self.f = (w / 2.0) / math.tan(math.radians(self.fov) / 2.0)
        self.cx, self.cy = w / 2.0, h / 2.0
        self.unknown = np.zeros((h, w), bool) if unknown is None else unknown
        ys, xs = np.mgrid[0:h, 0:w]
        self.cone = _cone(self, xs, ys)
        self.valid = np.isfinite(self.depth) & (self.depth > 0)
        ys, xs = np.nonzero(self.valid & self.cone)
        d = self.depth[ys, xs]
        self.n = int(len(d) + (self.unknown & self.cone).sum())     # the pixels an overlap is a share of
        self.X = np.stack(((xs + 0.5 - self.cx) / self.f * d, -(ys + 0.5 - self.cy) / self.f * d, -d),
                          1) @ self.R.T + self.p

    @property
    def axis(self):
        return -self.R[:, 2]


def _cone(f, x, y):
    t2 = ((np.asarray(x) + 0.5 - f.cx) / f.f) ** 2 + ((np.asarray(y) + 0.5 - f.cy) / f.f) ** 2
    return t2 <= math.tan(math.radians(CONE_DEG)) ** 2


def real_frame(fid, c2w, fov_h, depth, conf=None, width=WORK_W):
    """A frame with real depth at gen_checks' working width (block-centre samples, confidence 0..1 >= CONF_MIN)."""
    s = max(1, int(round(depth.shape[1] / width)))
    h, w = depth.shape[0] // s, depth.shape[1] // s
    d = np.asarray(depth[s // 2::s, s // 2::s][:h, :w], np.float64).copy()
    if conf is not None:
        c = np.asarray(conf, np.float64)
        c = c / (65535.0 if c.max() > 255 else 255.0)
        d[~(c[s // 2::s, s // 2::s][:h, :w] >= CONF_MIN)] = np.nan
    return Frame(fid, c2w, fov_h, d)


def seen_mask(src, ref):
    """Which of ``src``'s valid in-cone pixels (rows of ``src.X``) ``ref`` sees."""
    xc = (src.X - ref.p) @ ref.R
    z = -xc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = xc[:, 0] / z * ref.f + ref.cx - 0.5
        v = -xc[:, 1] / z * ref.f + ref.cy - 0.5
    h, w = ref.depth.shape
    ui, vi = np.rint(u), np.rint(v)
    ins = (z > 1e-6) & (ui >= 0) & (vi >= 0) & (ui < w) & (vi < h)
    ui, vi = np.where(ins, ui, 0).astype(np.int64), np.where(ins, vi, 0).astype(np.int64)
    ov = ins & ref.valid[vi, ui]
    with np.errstate(divide="ignore", invalid="ignore"):
        ov &= (z - ref.depth[vi, ui]) / ref.depth[vi, ui] <= HIDDEN_REL
    return ov & _cone(ref, np.where(ins, u, 0.0), np.where(ins, v, 0.0))


def overlap(src, ref):
    """gen_checks' ``overlap`` of src in ref: the share of src's pixels that ref sees."""
    return float(seen_mask(src, ref).sum() / max(src.n, 1))


def predicted_frame(g, known_occ, fid, c2w, fov_h, w=PRED_W, aspect=9 / 16, far=PRED_FAR_M):
    """The depth a planned view would see in the known grid: the first blocked voxel along each pixel's ray. A
    seen-occupied voxel gives its depth; unknown space (blocked, not seen-occupied), the grid's sides and bottom and
    rays longer than ``far`` are ``unknown``; a ray out through the top is sky (invalid, not counted)."""
    M = np.asarray(c2w, np.float64)
    h = int(round(w * aspect))
    f = (w / 2.0) / math.tan(math.radians(float(fov_h)) / 2.0)
    ys, xs = np.mgrid[0:h, 0:w]
    D = np.stack(((xs + 0.5 - w / 2.0) / f, -(ys + 0.5 - h / 2.0) / f, -np.ones((h, w))), -1).reshape(-1, 3)
    ln = np.linalg.norm(D, axis=1)
    Dw = (D @ M[:3, :3].T) / ln[:, None]
    o, vox = M[:3, 3], float(g.vox)
    top = g.origin[2] + g.shape[2] * vox
    n = len(Dw)
    depth, unk, live = np.full(n, np.nan), np.zeros(n, bool), np.arange(n)
    wall = np.full(n, np.nan)                          # where a ray meets unknown space (``solid_frame``)
    for k in range(1, int(far / (0.5 * vox)) + 1):
        t = 0.5 * vox * k
        P = o + Dw[live] * t
        q = g.ijk(P)
        inb = g.inb(q)
        out = ~inb
        unk[live[out & (P[:, 2] < top)]] = True
        fl = g.flat(q[inb])
        hit = np.asarray(g.dist[fl]) == 0
        kn = np.asarray(known_occ[fl])
        ii = live[inb]
        depth[ii[hit & kn]] = t / ln[ii[hit & kn]]
        unk[ii[hit & ~kn]] = True
        wall[ii[hit & ~kn]] = t / ln[ii[hit & ~kn]]
        stay = np.zeros(len(live), bool)
        stay[np.flatnonzero(inb)[~hit]] = True
        live = live[stay]
        if not len(live):
            break
    unk[live] = True
    fr = Frame(fid, c2w, fov_h, depth.reshape(h, w), unk.reshape(h, w))
    fr.wall = wall.reshape(h, w)
    return fr


def solid_frame(fr):
    """A ``predicted_frame`` with the edge of unknown space taken as a surface: two planned views that will paint the
    same unseen place overlap there. ``new``: which rows of ``X`` lie on that edge (no accepted frame saw them). Used
    only for requests after the next one (provisional contexts of views that are not bought yet)."""
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = fr.R, fr.p
    w = ~fr.valid & np.isfinite(fr.wall)
    out = Frame(fr.id, M, fr.fov, np.where(w, fr.wall, fr.depth), fr.unknown & ~w)
    ys, xs = np.nonzero(out.valid & out.cone)
    out.new = w[ys, xs]
    return out


def splat_frame(target, frames):
    """``target`` (a ``predicted_frame``) with the depth the accepted ``frames`` give it: the nearest of their points per
    pixel (no splat radius); a pixel without a point is unknown, or sky where the grid says so."""
    h, w = target.depth.shape
    z = np.full(h * w, np.inf)
    for f in frames:
        xc = (f.X - target.p) @ target.R
        d = -xc[:, 2]
        ok = d > 0.05
        u = np.floor(xc[ok, 0] / d[ok] * target.f + target.cx)
        v = np.floor(-xc[ok, 1] / d[ok] * target.f + target.cy)
        i = (u >= 0) & (v >= 0) & (u < w) & (v < h)
        np.minimum.at(z, (v[i] * w + u[i]).astype(np.int64), d[ok][i])
    z = z.reshape(h, w)
    got = np.isfinite(z)
    sky = ~target.valid & ~target.unknown
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = target.R, target.p
    return Frame(target.id, M, target.fov, np.where(got, z, np.nan), ~got & ~sky)


def unknown_cells(g, fr, cell=8):
    """The coarse cells (``cell`` voxels a side) where ``fr``'s rays meet unknown space: a crude, view-independent
    sample of what the target would paint new (its far end is not known): directions x 2 / 4 / 8 m from the camera."""
    ys, xs = np.nonzero(fr.unknown & fr.cone)
    if not len(ys):
        return np.zeros(0, np.int64)
    d = np.stack(((xs + 0.5 - fr.cx) / fr.f, -(ys + 0.5 - fr.cy) / fr.f, -np.ones(len(xs))), 1) @ fr.R.T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    P = np.concatenate([fr.p + d * r for r in (2.0, 4.0, 8.0)])
    q = np.floor((P - g.origin) / (g.vox * cell)).astype(np.int64)
    return np.unique((q[:, 0] + 4096) * 2 ** 40 + (q[:, 1] + 4096) * 2 ** 20 + (q[:, 2] + 4096))


# ---------------------------------------------------------------------------------------------- the rule
def cover_table(targets, frames):
    """(overlap (targets x frames), masks: per target a (frames x pixels) bool array)."""
    OV, MK = np.zeros((len(targets), len(frames))), []
    for i, t in enumerate(targets):
        m = np.array([seen_mask(t, r) for r in frames]).reshape(len(frames), -1)
        MK.append(m)
        OV[i] = m.sum(1) / max(t.n, 1)
    return OV, MK


def good_frames(OV, tol=COVER_TOL, allowed=None):
    """Per target the frames that satisfy the rule: overlap within ``tol`` of the best allowed one. A target nobody
    sees (best <= tol) is satisfied by any frame: None. ``allowed`` (targets x frames bool): frames that may stand in
    the target's context at all (Atlas 422: not within HIS_MIN_M of its camera)."""
    A = np.where(np.ones_like(OV, bool) if allowed is None else allowed, OV, -1.0)
    best = A.max(1)
    return [None if b <= tol else np.flatnonzero(A[i] >= b - tol - 1e-9) for i, b in enumerate(best)], best


def deep_needs(OV, m, allowed=None, good=None):
    """The rule made safe against a wrong prediction: per target the rule's set (``good_frames``) and, one set each, its
    second .. ``m``-th best allowed frame that overlaps (>= SEEN_MIN). All sets must be hit."""
    good = good_frames(OV, allowed=allowed)[0] if good is None else good
    A = np.where(np.ones_like(OV, bool) if allowed is None else allowed, OV, -1.0)
    out = []
    for i, g in enumerate(good):
        o = [j for j in np.argsort(-A[i], kind="stable")[:m] if A[i, j] >= SEEN_MIN]
        out.append(([] if g is None else [g]) + [np.array([j]) for j in o])
    return out


def _sets(g):
    return [] if g is None else g if isinstance(g, list) else [g]


def hit_context(rows, good, OV, cmax, first=(), prefer=None, usable=None, partial=False):
    """A context for the targets ``rows``: ``first`` (always in: the photo), then the frames that satisfy the most
    unsatisfied needs (ties: ``prefer`` weight, then the summed overlap). ``good``: per target a frame set, None, or a
    list of sets (``deep_needs``). -> frame list, or None when ``cmax`` frames do not satisfy every need (``partial``:
    the frames taken until then)."""
    ctx = list(first)
    nf = OV.shape[1]
    pref = np.zeros(nf) if prefer is None else np.asarray(prefer, float)
    use = np.ones(nf, bool) if usable is None else usable
    left = [(i, g) for i in rows for g in _sets(good[i]) if not np.isin(g, ctx).any()]
    while left:
        if len(ctx) >= cmax:
            return ctx if partial else None
        n = np.zeros(nf)
        for _, g in left:
            n[g] += 1
        n[ctx] = 0
        n[~use] = 0
        if n.max() <= 0:
            return ctx if partial else None
        s = OV[[i for i, _ in left]].sum(0)
        j = max(range(nf), key=lambda j: (n[j], pref[j], s[j]))
        ctx.append(j)
        left = [(i, g) for i, g in left if j not in g]
    return ctx


def fill_context(rows, ctx, OV, MK, cmax, usable=None):
    """Free slots: first the frames that are second, then third best for the most targets (the prediction may be wrong
    about the best one; only frames that overlap, >= SEEN_MIN), then the frame that adds the most newly seen pixel share
    summed over the targets, while it adds >= 1 % of one target."""
    ctx = list(ctx)
    for m in (2, 3):
        while len(ctx) < cmax:
            n = np.zeros(OV.shape[1])
            for i in rows:
                o = [j for j in np.argsort(-OV[i], kind="stable")[:m] if OV[i, j] >= SEEN_MIN
                     and (usable is None or usable[j])]
                if len(np.intersect1d(o, ctx)) < len(o):
                    n[[j for j in o if j not in ctx]] += 1
            if n.max() <= 0:
                break
            ctx.append(max(range(len(n)), key=lambda j: (n[j], OV[list(rows), j].sum())))
    U = {i: MK[i][ctx].any(0) if ctx else np.zeros(MK[i].shape[1], bool) for i in rows}
    tot = {i: (OV[i].max() / max(MK[i].sum(1).max(), 1)) if OV[i].max() > 0 else 0.0 for i in rows}   # 1 / n
    use = np.ones(OV.shape[1], bool) if usable is None else usable
    while len(ctx) < cmax:
        add = np.zeros(OV.shape[1])
        for i in rows:
            add += (MK[i] & ~U[i][None]).sum(1) * tot[i]
        add[ctx] = 0
        add[~use] = 0
        j = int(np.argmax(add))
        if add[j] < 0.01:
            break
        ctx.append(j)
        for i in rows:
            U[i] |= MK[i][j]
    return ctx


def fixed_context(OV, MK, allowed, good=None, cmax=CTX_MAX, first=(0,), prefer=None, deep=2):
    """The context of one operation whose targets (the rows of ``OV``) are fixed: the rule of ``split_operations`` +
    ``fill_context`` without the split (P3-R: an operation planned again after a larger one of its request was checked).
    When ``cmax`` frames do not satisfy it: first the best frame of every target, then the second best ones while there
    are slots. ``good``: per target the rule's set (default ``good_frames``).
    -> (context, frames taken for the rule, {row: what it misses} (``need_misses``; empty = satisfied))."""
    rows = list(range(len(OV)))
    use = np.asarray(allowed)[rows].all(0)
    good = good_frames(OV, allowed=allowed)[0] if good is None else good
    needs = deep_needs(OV, deep, allowed, good)
    ctx = hit_context(rows, needs, OV, cmax, first, prefer, use)
    if ctx is None:
        ctx = hit_context(rows, good, OV, cmax, first, prefer, use, partial=True)
        ctx = hit_context(rows, needs, OV, cmax, ctx, prefer, use, partial=True)
    n = len(ctx)
    ctx = fill_context(rows, ctx, OV, MK, cmax, use)
    return ctx, n, need_misses(OV, ctx, allowed, needs, use)


def need_misses(OV, ctx, allowed, needs, usable=None):
    """Which targets a context leaves without a frame they need, and by how much: per row {"best": overlap of its best
    allowed frame, "got": the best one in ``ctx``, "short": best - got, "rule": no frame within COVER_TOL of the best is
    in ``ctx``, "frames": [(frame, its overlap, it may not stand here: too close to another target's camera)]}."""
    out = {}
    use = np.ones(OV.shape[1], bool) if usable is None else usable
    A = np.where(np.asarray(allowed), OV, -1.0)
    for i, g in enumerate(needs):
        gone = [s for s in _sets(g) if not np.isin(s, ctx).any()]
        if gone:
            best, got = float(A[i].max()), float(OV[i, list(ctx)].max())
            js = dict.fromkeys(int(s[np.argmax(A[i, s])]) for s in gone)
            out[i] = {"best": best, "got": got, "short": max(0.0, best - got), "rule": got < best - COVER_TOL - 1e-9,
                      "frames": [(j, float(OV[i, j]), not bool(use[j])) for j in js]}
    return out


def split_operations(points, good, OV, cmax=CTX_MAX, first=(), prefer=None, new_cells=None, usable=None, kmax=6,
                     nmin=3):
    """The fewest operations (contiguous areas of ``points``, the targets' look points) whose contexts satisfy every
    target. Two operations do not see each other's output, so among equal counts the split whose parts share the least
    unknown space (``new_cells``: per target the cells it would paint new) wins, then the more even one.
    ``usable(rows)`` -> bool per frame (frames allowed for a whole operation). -> [(rows, context)]"""
    n = len(points)
    P = np.asarray(points, np.float64).reshape(n, -1)[:, :2]
    us = usable or (lambda rows: np.ones(OV.shape[1], bool))
    fit = lambda rows: hit_context(rows, good, OV, cmax, first, prefer, us(rows))
    ctx = fit(range(n))
    if ctx is not None:
        return [(list(range(n)), ctx)]
    dirs = [np.array([math.cos(a), math.sin(a)]) for a in np.arange(12) * math.pi / 12]

    def shared(parts):
        if new_cells is None:
            return 0.0
        U = [np.unique(np.concatenate([new_cells[i] for i in p])) for p in parts]
        return float(sum(len(np.intersect1d(a, b)) for x, a in enumerate(U) for b in U[x + 1:]))

    for k in range(2, kmax + 1):
        best = None
        for d in dirs:
            o = np.argsort(P @ d, kind="stable")
            for cuts in _cuts(n, k, nmin):
                parts = [sorted(o[a:b].tolist()) for a, b in zip((0,) + cuts, cuts + (n,))]
                cs = []
                for p in parts:
                    c = fit(p)
                    if c is None:
                        break
                    cs.append(c)
                if len(cs) < k:
                    continue
                key = (shared(parts), max(map(len, parts)) - min(map(len, parts)))
                if best is None or key < best[0]:
                    best = (key, list(zip(parts, cs)))
        if best is not None:
            return best[1]
    raise ValueError(f"no split into {kmax} operations satisfies the context rule")


def _cuts(n, k, nmin):
    if k == 2:
        for a in range(nmin, n - nmin + 1):
            yield (a,)
        return
    step = max(1, n // 16)                             # three or more parts: a coarser lattice of cuts
    pos = range(nmin, n - nmin + 1, step)

    def rec(start, left):
        if not left:
            yield ()
            return
        for a in pos:
            if a >= start + nmin and a <= n - nmin * left:
                for r in rec(a, left - 1):
                    yield (a,) + r
    yield from rec(0, k - 1)


def best_in_context(rows, ctx, OV):
    """Per target the best overlap any frame of its context has."""
    return [float(OV[i, list(ctx)].max()) if len(ctx) else 0.0 for i in rows]


def rule_misses(rows, ctx, OV, tol=COVER_TOL, allowed=None):
    """Targets whose context holds no frame within ``tol`` of the best (the rule's negative)."""
    good, best = good_frames(OV, tol, allowed)
    return [i for i in rows if good[i] is not None and not np.isin(good[i], ctx).any()]
