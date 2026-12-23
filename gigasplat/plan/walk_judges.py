"""N2 (lane walk-plan, docs/wip/walk-plan.md "## N2"): which accepted frames will judge a planned view, and contexts that
hold them.

A bought view is judged against every earlier frame it overlaps: gen_checks gives a pair the full check when EACH frame sees
>= CHECK_OVERLAP of the other, at any turn. On requests 1-3 of «тест 2» such a pair contradicts in 7 of 104 cases when the
earlier frame stood in the operation's context and in 16 of 63 when it did not. So:

1. context rule: every accepted, checked frame whose predicted overlap both ways with a target is >= CTX_LIMIT stands in
   the context of its operation, his frames first; at most ``walk_context.CTX_MAX`` frames; targets whose judges do not
   fit together go into other operations (``pack``);
2. checkability: a planned view and at least one accepted, fully checked frame each see >= JUDGE_MIN of the other
   (predicted from the real depth of the accepted frames), at any turn, else nobody can say whether it is right. A judge
   turned <= TURN_PREFER_DEG is preferred: above it the colour test alone gives false alarms.

"Accepted and checked" is the verdict's business (``walk_bought.read_verdict(compared=True)``), no list stands here. The
frames that may judge are the ones the caller passes.
"""
import math

import numpy as np

from gigasplat.plan import walk_context as wc

CHECK_OVERLAP = 0.20         # gen_checks PIX verdict_overlap: a full check needs this share both ways
CTX_LIMIT = 0.18             # predicted overlap both ways from here: the frame must stand in the context (135 named, 122 judge);
#                              weaker ones take the free slots, best first. Requests 2 + 3 (139 judging pairs, 76 inside as
#                              sent for 570 credits): 127 inside for 690; 0.15: 135 for 930; 0.12: 136 for 1050
FILL_MIN = 0.05              # a free slot goes to a weaker judge down to here, then to who sees most of the targets
JUDGE_MIN = 0.25             # predicted overlap both ways a target needs with its best judge (0.20 is the check's limit)
TURN_PREFER_DEG = 60.0       # a judge turned further is second choice (colour false alarms, pilot-checks P0e)
TURN_MAX_DEG = 90.0          # gen_checks PIX verdict_turn: a frame turned further cannot accept a view (it sees the other side)


def turn_deg(Ra, Rb):
    """The full rotation between two cameras (gen_checks' ``rot_deg``)."""
    return math.degrees(math.acos(float(np.clip((np.trace(np.asarray(Ra).T @ np.asarray(Rb)) - 1) / 2, -1, 1))))


def fill_holes(z, sky, times=1):
    """A splatted depth image with its empty pixels (no point; not sky) taken from the nearest of their 8 neighbours:
    a camera closer to the surface than the frame that saw it gets points with gaps between them. Only for the
    calibration (``t2_judges.py``): it does not predict judges better."""
    z = z.copy()
    for _ in range(times):
        p = np.pad(z, 1, constant_values=np.inf)
        n = np.min([p[1 + a:p.shape[0] - 1 + a, 1 + b:p.shape[1] - 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)
        z = np.where(np.isfinite(z) | sky, z, n)
    return z


def filled_frame(target, frames, times=1):
    """``walk_context.splat_frame`` with ``fill_holes``."""
    s = wc.splat_frame(target, frames)
    sky = ~target.valid & ~target.unknown
    z = fill_holes(np.where(s.valid, s.depth, np.inf), sky, times)
    got = np.isfinite(z)
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = target.R, target.p
    return wc.Frame(target.id, M, target.fov, np.where(got, z, np.nan), ~got & ~sky)


def both_ways(T, f):
    """The share each of two frames sees of the other: the smaller one decides whether the pair gets a full check."""
    if turn_deg(T.R, f.R) > TURN_MAX_DEG:
        return 0.0
    a = wc.overlap(T, f)
    return min(a, wc.overlap(f, T)) if a > 0 else 0.0


def judges(T, frames):
    """[(frame id, overlap both ways, turn in deg, the share of the target it sees)] of a target whose depth is predicted
    from the accepted frames (``walk_context.splat_frame``), best first."""
    out = []
    for f in frames:
        a, turn = wc.overlap(T, f), turn_deg(T.R, f.R)
        judge = a >= 0.02 and turn <= TURN_MAX_DEG
        out.append((f.id, round(min(a, wc.overlap(f, T)) if judge else 0.0, 4), round(turn, 1), round(a, 4)))
    return sorted(out, key=lambda r: -r[1])


def best_judge(J, turn=None):
    """The entry of ``J`` (``judges``) that will say whether the view is right: the largest overlap both ways among judges
    turned <= TURN_PREFER_DEG when one of them reaches JUDGE_MIN, else the largest at any turn up to TURN_MAX_DEG (``turn``: only up to it).
    None without one."""
    J = [j for j in J if turn is None or j[2] <= turn]
    near = [j for j in J if j[2] <= TURN_PREFER_DEG and j[1] >= JUDGE_MIN]
    return max(near or J, key=lambda j: j[1], default=None)


def checkable(J):
    """Point 2: somebody accepted and checked will be able to judge the view."""
    b = best_judge(J)
    return b is not None and b[1] >= JUDGE_MIN


def need(J, his=(), blocked=(), limit=CTX_LIMIT, slots=wc.CTX_MAX - 1):
    """Point 1 for one target: (the judges that must stand in its context, the ones that found no slot), his frames
    first, then by overlap. ``blocked``: frames too close to the target's camera (Atlas 422). The photo is always in
    and takes no slot here."""
    j = [r for r in J if r[1] >= limit and r[0] != "photo" and r[0] not in blocked]
    j = [r[0] for r in sorted(j, key=lambda r: (r[0] not in his, -r[1]))]
    return j[:slots], j[slots:]


def pack(needs, blocked, links=None, slots=wc.CTX_MAX - 1, tries=4000, seed=0):
    """The fewest operations found whose contexts (the photo + ``slots`` frames) hold every needed judge of their targets.
    ``needs`` {target: frames}, ``blocked`` {target: frames that may not stand in a context with it}; ``links`` {(a, b):
    weight}: targets that will see the same new place; among equally few operations the split with the least weight
    between operations wins, then the larger largest one (it goes first and is judged for the rest). -> [[target ids]]"""
    ids = list(needs)
    num = {f: 1 << i for i, f in enumerate(sorted({f for t in ids for f in (*needs[t], *blocked.get(t, ()))}))}
    bits = lambda fs: sum(num[f] for f in set(fs))
    N, B = {t: bits(needs[t]) for t in ids}, {t: bits(blocked.get(t, ())) for t in ids}
    if any(N[t].bit_count() > slots or N[t] & B[t] for t in ids):
        raise ValueError("a target needs more frames than a context holds, or one it may not have: call need() first")
    links = links or {}
    near = {t: {} for t in ids}
    for (a, b), x in links.items():
        if a in near and b in near:
            near[a][b] = near[b][a] = x
    rng, best = np.random.default_rng(seed), None
    for k in range(tries):
        o = sorted(ids, key=lambda t: -N[t].bit_count()) if k == 0 else [ids[i] for i in rng.permutation(len(ids))]
        G = []                                            # [union, blocked, targets]
        for t in o:
            fit = [g for g in G if (g[0] | N[t]).bit_count() <= slots and not (g[0] | N[t]) & (g[1] | B[t])]
            if not fit:
                G.append([N[t], B[t], [t]])
                continue
            g = max(fit, key=lambda g: (sum(near[t].get(x, 0.0) for x in g[2]) if k % 2 else 0.0,
                                        -(g[0] | N[t]).bit_count() + g[0].bit_count(), len(g[2])))
            g[0], g[1] = g[0] | N[t], g[1] | B[t]
            g[2].append(t)
        at = {t: i for i, g in enumerate(G) for t in g[2]}
        cut = sum(x for (a, b), x in links.items() if a in at and b in at and at[a] != at[b])
        key = (len(G), round(cut, 6), -max(len(g[2]) for g in G))
        if best is None or key < best[0]:
            best = (key, [sorted(g[2], key=ids.index) for g in G])
    return sorted(best[1], key=len, reverse=True)


def pack_few(JD, his, blocked, links=None, most=3, slots=wc.CTX_MAX - 1):
    """N3: at most ``most`` operations when that can be had: one more operation costs as much as four more views. First every
    judge from CTX_LIMIT stands in the context; when that takes more operations, only the stronger ones must (CHECK_OVERLAP,
    JUDGE_MIN, at last the best judge of each target alone); the weaker ones take the slots left (``context``). ->
    (operations, the limit used, "best" for the last step)"""
    out = None
    for lim in (CTX_LIMIT, CHECK_OVERLAP, JUDGE_MIN, "best"):
        if lim == "best":
            needs = {t: [b[0]] if (b := best_judge([j for j in J if j[0] not in blocked[t]])) and b[0] != "photo" else []
                     for t, J in JD.items()}
        else:
            needs = {t: need(J, his, blocked[t], lim, slots)[0] for t, J in JD.items()}
        p = pack(needs, blocked, links, slots)
        if out is None or len(p) < len(out[0]):
            out = (p, lim)
        if len(p) <= most:
            break
    return out


def context(targets, JD, blocked, his=(), limit=CTX_LIMIT, cmax=wc.CTX_MAX):
    """The context of one operation: the photo, the judges of every target (his first), then the free slots: the frames
    with the most predicted overlap left (both ways, then the share of the target they see: a one-sided pair can still
    fail a view). When the judges are more than the slots, the best judge of every target stays in. ``JD`` {target: ``judges``}. -> (frame ids, how many the rule took, {target: judges left out})."""
    bad = {f for t in targets for f in blocked.get(t, ())}
    sc, one = {}, {}
    for t in targets:
        for r in JD[t]:
            if r[0] != "photo" and r[0] not in bad:
                sc[r[0]] = max(sc.get(r[0], 0.0), r[1])
                one[r[0]] = one.get(r[0], 0.0) + r[3]
    must = {r[0] for t in targets for r in JD[t] if r[1] >= limit and r[0] in sc}
    rank = sorted(must, key=lambda f: (f not in his, -sc[f]))
    if len(rank) > cmax - 1:
        top = [best_judge([r for r in JD[t] if r[0] in must]) for t in targets]
        top = {r[0] for r in top if r}
        keep = set(sorted(rank, key=lambda f: f not in top)[:cmax - 1])
        rank = [f for f in rank if f in keep]
    ctx = ["photo"] + rank[:cmax - 1]
    n = len(ctx)
    for f in sorted((f for f in sc if f not in ctx), key=lambda f: (sc[f] < FILL_MIN, -sc[f] if sc[f] >= FILL_MIN else -one[f])):
        if len(ctx) < cmax and one[f] >= 0.01:
            ctx.append(f)
    out = {t: [(r[0], r[1]) for r in JD[t] if r[1] >= limit and r[0] != "photo" and r[0] not in ctx] for t in targets}
    return ctx, n, {t: x for t, x in out.items() if x}
