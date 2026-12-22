"""N2 (lane walk-plan, docs/wip/walk-plan.md "## N2"): which accepted frames will judge a planned view, and contexts that
hold them.

A bought view is judged against every earlier frame it overlaps: gen_checks gives a pair a verdict when each frame sees
>= CHECK_OVERLAP of the other. On requests 1-3 of «тест 2» such a pair contradicts in 7 of 104 cases when the earlier
frame stood in the operation's context and in 16 of 63 when it did not. So:

1. context rule: every accepted, checked frame that will probably judge a target (``predict``: ``CTX_MEASURE`` >=
   CTX_LIMIT, turn <= TURN_MAX_DEG) stands in the context of its operation, his frames first; at most
   ``walk_context.CTX_MAX`` frames; targets whose judges do not fit together go into other operations (``pack``);
2. checkability: a planned view needs at least one accepted, checked frame that will judge it with a margin
   (``JUDGE_MIN``: both ways, predicted), else nobody can say whether it is right.

THE PLACE TO CHANGE: what counts as compared. ``TURN_MAX_DEG`` and ``UNCHECKED`` stand only here (the lane pilot-checks
tests whether the geometric checks hold at larger turns).
"""
import math

import numpy as np

from gigasplat.plan import walk_context as wc

TURN_MAX_DEG = 60.0          # a pair turned further than this is not compared
CHECK_OVERLAP = 0.20         # gen_checks PIX verdict_overlap: both frames see this share of each other
CTX_LIMIT = 0.12             # predicted overlap both ways from here: the frame goes into the context (finds 161 of 163 judges)
JUDGE_MIN = 0.20             # predicted overlap both ways a target's best judge needs (35 of 35 such views had one)
# accepted views no checked pair ever tested: never in a context, not known ground, no judges
UNCHECKED = (
    "N0-S120P50", "N0-S180P25", "N0-S240P50", "N0-S270P25", "N0-S0P90", "N11-Y90P-45",       # request 1
    "N3-Y270P30", "N10-Y315P30", "N22-Y315P30",                                              # request 2
    "K32-Y315P30", "K38-Y270P30", "K36-Y180P-45", "K46-Y315P30",                             # request 3, operation 2
)
# accepted views whose only checked pairs are turned over TURN_MAX_DEG or are with UNCHECKED ones: they may stand in a
# context and are known ground, but a planned view needs another judge than these
WEAK = ("N0-S30P50", "N0-S0P-90", "N7-Y225P30", "N7-Y135P-45")


def turn_deg(Ra, Rb):
    """The full rotation between two cameras (gen_checks' ``rot_deg``)."""
    return math.degrees(math.acos(float(np.clip((np.trace(np.asarray(Ra).T @ np.asarray(Rb)) - 1) / 2, -1, 1))))


def fill_holes(z, sky, times=1):
    """A splatted depth image with its empty pixels (no point; not sky) taken from the nearest of their 8 neighbours:
    a camera closer to the surface than the frame that saw it gets points with gaps between them."""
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


def best_judge(J):
    """The frame that will say whether a planned view is right, from ``J`` [(frame id, overlap both ways, turn, ..)]: the
    largest overlap at <= TURN_MAX_DEG among frames that were compared themselves; None without one."""
    ok = [j for j in J if j[2] <= TURN_MAX_DEG and j[0] not in WEAK and j[0] not in UNCHECKED]
    return max(ok, key=lambda j: j[1], default=None)
