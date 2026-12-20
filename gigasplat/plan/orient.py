"""Normal sign of the proxy samples (lead decision S4c 4).

The proxy averages splat normals signed towards the nearest L0 camera centre (spec §4.2), which points the canal bank
tops (y = 4 m) down when every L0 centre is at y = 3 m. Here each normal is re-signed:

1. Empty side: probe the plain occupancy at ``x ± 2·v·n``; one side occupied and the other empty → n points to the
   empty side.
2. Both sides empty or both occupied → the nearest L0 camera that sees x (image with border, ≤ 85° to the signed
   normal, free march on the visibility grid, tried with +n and −n; a camera can only face one of them).
3. No camera sees x → a mostly horizontal normal (|n_y| ≥ 0.5) points up (+Y); any other keeps the build-time sign.
"""
from __future__ import annotations

import numpy as np

from gigasplat.plan.visibility import Occupancy, visibility_occupancy, visible_pairs

PROBE_VOXELS = 2.0
UP_MIN_Y = 0.5


def orient_normals(proxy, occ: Occupancy, c2w=None, hfov_deg: float = 60.0, width: int = 1280,
                   height: int = 720) -> dict:
    """Re-sign ``proxy.normal`` in place; ``occ`` = plain occupancy of the proxy (voxel v), ``c2w`` = L0 cameras
    (input included) or None. Returns counts per rule: ``empty_side``, ``camera``, ``up``, ``kept``, ``flipped``."""
    pos, n = proxy.pos, np.asarray(proxy.normal, np.float64)
    step = PROBE_VOXELS * proxy.v
    plus, minus = occ.at(pos + step * n), occ.at(pos - step * n)
    sign = np.ones(len(n))
    sign[plus & ~minus] = -1.0
    amb = np.nonzero(plus == minus)[0]
    stats = {"empty_side": int(len(n) - len(amb)), "camera": 0, "up": 0, "kept": 0}
    rest = amb
    if len(amb) and c2w is not None and len(c2w):
        c2w = np.asarray(c2w, np.float64).reshape(-1, 4, 4)
        vis = visibility_occupancy(proxy)
        best, best_sign = np.full(len(amb), np.inf), np.zeros(len(amb))
        for s in (1.0, -1.0):
            ci, si = visible_pairs(c2w, hfov_deg, width, height, vis, pos[amb], s * n[amb])
            if not len(ci):
                continue
            d = np.linalg.norm(c2w[ci, :3, 3] - pos[amb][si], axis=1)
            dmin = np.full(len(amb), np.inf)
            np.minimum.at(dmin, si, d)
            better = dmin < best
            best[better], best_sign[better] = dmin[better], s
        seen = np.isfinite(best)
        sign[amb[seen]] = best_sign[seen]
        stats["camera"] = int(seen.sum())
        rest = amb[~seen]
    ny = n[rest, 1]
    up = rest[np.abs(ny) >= UP_MIN_Y]
    sign[up] = np.where(n[up, 1] < 0, -1.0, 1.0)
    stats["up"], stats["kept"] = int(len(up)), int(len(rest) - len(up))
    stats["flipped"] = int((sign < 0).sum())
    proxy.normal = n * sign[:, None]
    return stats
