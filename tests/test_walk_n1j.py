"""N1j W17: in a path scene (the grid carries ``known_occ``; unknown space stored blocked) every depth / wall rule
counts seen-occupied hits only. R14 (``tree_requirements.view_shares``): a view under an unknown roof 0.6 m over the
camera is no wall view (it flagged the «тест 2» sphere on the W10 tube wall, depth 0.83 m), the roof is still no sky
(R13), and a seen wall 0.4 m ahead is still a wall."""
import copy

import numpy as np
import pytest
from test_walk_n1f import DECK_Z, holed  # noqa: F401 (fixture)
from test_walk_n1e import LINE

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr

ROOF_Z = DECK_Z + 4.0          # holed: unknown space above DECK_Z + 4 is stored blocked, known_occ False
UP = np.array([[1.0, 0, 0], [0, -1.0, 0], [0, 0, -1.0]])       # c2w rotation, forward (-z column) = world +z
EAST = np.array([[0, 0, -1.0], [-1.0, 0, 0], [0, 1.0, 0]])     # forward = world +x, up = world +z


@pytest.fixture(scope="module")
def grid(holed):  # noqa: F811
    g = copy.copy(holed)
    assert g.known_occ is not None
    return g


def test_r14_counts_seen_hits_only_in_a_path_scene(grid):
    under_roof = np.array([LINE[0][0] + 6.0, LINE[0][1], ROOF_Z - 0.6])
    O = np.array([under_roof])
    k = grid.ijk(O[None, 0] + [0, 0, 0.8])
    assert grid.dist[grid.flat(k)][0] == 0 and not grid.known_occ[grid.flat(k)][0]   # the roof: blocked, unknown
    sky, near, med = tr.view_shares(grid, O, [UP], [68.0])
    assert sky[0] <= tr.SKY_MAX, sky                                   # unknown is not open sky (R13)
    assert med[0] >= tr.DEPTH_MIN_M and near[0] <= tr.NEAR_MAX, (near, med)   # W17: the unknown roof is no wall


def test_a_seen_wall_still_counts(grid):
    occ = grid.known_occ.reshape(grid.shape)
    i = np.argwhere(occ.any(axis=(1, 2)))[:, 0].max()                 # the last seen-occupied x slab (the end wall)
    x = grid.origin[0] + (i + 0.5) * grid.vox - 0.45
    O = np.array([[x, 10.0, DECK_Z + 1.0]])
    assert grid.dist[grid.flat(grid.ijk(O))][0] > 0
    _, near, med = tr.view_shares(grid, O, [EAST], [68.0])
    assert med[0] < tr.DEPTH_MIN_M, med
