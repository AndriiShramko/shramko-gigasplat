"""S16 stage 8 (docs/wip/growth-tree-s16.md): wave candidates over the walkable ground. Synthetic scenes only; the
negative control (stage-7 tree_wave.py) is recorded in the brief's Status."""
import copy

import numpy as np
from test_tree_plan_s16 import hall_points, make_grid
from test_tree_wave_s16d import HALL_PHOTO, WROOM

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_wave as tw


def test_candidates_stand_on_the_walk_map_over_empty_voxel_columns():
    """On sparse far terrain the exact 0.15 m voxel column under a candidate is often empty although the walkable
    ground (0.6 m cells) is there. Such a candidate must stay a candidate (the real scene lost 640 of 672 valid
    lattice spots beyond ring 6 to this, and the wave ended at ring 8)."""
    g = make_grid(hall_points(L=20.0, W=12.0, H=5.0))
    S = tp.normalize_settings(dict(WROOM, ring_m=4.0, node_gap=4.0))
    p0 = tw.WavePlanner(g, S).run(HALL_PHOTO)
    c0 = p0.C["pos"][p0.C["tier"] == 0]
    assert len(c0) >= 10
    g2 = copy.copy(g)
    g2.dist = g.dist.copy()
    d3 = g2.dist.reshape(g2.shape)
    for i, j, k in g2.ijk(c0):                         # empty the floor voxels in the column under each candidate
        col = d3[i, j, :k]
        col[col == 0] = 1
    assert np.isnan(g2.ground_below(c0)).all()          # scene check: no occupied voxel under any of them
    assert np.isfinite(g2.walk_at(c0)).all()            # the walk map still has the floor
    p1 = tw.WavePlanner(g2, S).run(HALL_PHOTO)
    c1 = p1.C["pos"][p1.C["tier"] == 0]
    assert len(c1) == len(c0)
    assert np.allclose(np.sort(c1, axis=0), np.sort(c0, axis=0))
    assert len(p1.nodes) > 1
