"""N1c W4 (docs/wip/walk-plan.md, "## N1c"): the number of new views is chosen per scene by a local sweep.

32 is one request's limit (targets with depth), not the plan's: the refined fusion costs the same for 2-512 frames.
The sweep plans the scene at caps 32, 64, 96, 128 new views (``max_views`` = cap + 1, the photo counts) and takes the
smallest cap after which the next +32 views add less than ``ELBOW_GAIN`` coverage (the elbow). Plans over 32 targets
go out in several requests (``viewer_plan.pack_patches``, W7); every row reports the cross-request pair share."""
from __future__ import annotations

SWEEP_CAPS = (32, 64, 96, 128)
SWEEP_STEP = 32
ELBOW_GAIN = 0.02


def elbow_cap(cov, step=SWEEP_STEP, gain=ELBOW_GAIN):
    """``cov`` {cap: coverage} -> (cap, why). The smallest cap c with cov[c + step] - cov[c] < gain; when every step
    still gains, the largest cap (why says so)."""
    caps = sorted(int(c) for c in cov)
    if not caps:
        raise ValueError("elbow_cap: no rows")
    for c in caps:
        if c + step in cov and float(cov[c + step]) - float(cov[c]) < gain - 1e-12:
            return c, f"+{step} views after {c} add {float(cov[c + step]) - float(cov[c]):.4f} < {gain}"
    return caps[-1], f"every +{step} step still adds >= {gain}: the largest cap swept"


def sweep(run, caps=SWEEP_CAPS, step=SWEEP_STEP, gain=ELBOW_GAIN):
    """``run(cap) -> row`` (a dict with "coverage") for every cap -> {"rows": {cap: row}, "cap": picked, "why"}."""
    rows = {int(c): run(int(c)) for c in caps}
    cap, why = elbow_cap({c: r["coverage"] for c, r in rows.items()}, step, gain)
    return {"rows": rows, "cap": cap, "why": why}
