"""S18d X1 (docs/wip/growth-tree-s16.md, "Decision S18d"): R7's evenness is the CV of min(NN / b, 2) per layer,
weighted by station count, against CV_MAX 0.35 (X2 as amended). A heap (stations in close pairs at 0.55 b, the rest
spread) fails; an even lattice with one far outlier passes (the old all-station CV of NN / b failed it); two even
layers at different spacing do not mix. The brief's Status names the negative control against 65dbca5."""
import numpy as np

from gigasplat.plan import tree_requirements as tr


def _old_cv(P, b):
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    np.fill_diagonal(d, np.inf)
    x = d.min(1) / b
    return float(x.std() / x.mean())


def test_x1_a_heap_is_uneven_and_an_even_lattice_with_one_far_outlier_is_even():
    b = 10.0
    lat = np.array([[i * b, j * b, 2.0] for i in range(5) for j in range(5)])
    P = np.r_[lat, [[200.0, 200.0, 2.0]]]                              # 18 b from the lattice
    cv, per = tr.evenness_cv(P, np.full(len(P), b), np.zeros(len(P), int))
    assert tr.CV_MAX == 0.35 and tr.r7_cv_ok(cv), cv
    assert per[0]["n"] == 26 and per[0]["median"] == 1.0
    assert _old_cv(P, b) > tr.CV_MAX                                   # the old measure called it uneven

    pairs = [[x, 0.0, 2.0] for k in range(3) for x in (100.0 * k, 100.0 * k + 0.55 * b)]
    spread = [[50.0 + 100.0 * k, 60.0, 2.0] for k in range(6)]         # >= 2 b from anyone
    H = np.array(pairs + spread)
    cv_h, per_h = tr.evenness_cv(H, np.full(len(H), b), np.zeros(len(H), int))
    assert not tr.r7_cv_ok(cv_h), cv_h
    assert cv_h > 2 * cv

    up = lat * [0.7, 0.7, 1.0] + [0.0, 0.0, 20.0]                      # an even upper tier at 0.7 b
    L = np.r_[lat * [1.2, 1.2, 1.0], up]
    lay = np.r_[np.zeros(25, int), np.full(25, 3)]
    cv_l, per_l = tr.evenness_cv(L, np.full(len(L), b), lay)
    assert cv_l < 1e-9 and per_l[3]["median"] == 0.7 and per_l[0]["median"] == 1.2
    assert tr.r7_cv_ok(cv_l)
