"""S20 Z1a: one heap rule for the planner (``viewer_plan.ViewerMould.z_ok``) and the picture check
(``scripts/proto/s19_y7pics.py``).

Two stations are close when their XY distance is below 0.5 max(b_i, b_j), b_i and b_j the stations' own spacings
(local b follows the depth, so a dense spot near close geometry is not a heap). A heap is 3 stations that are
pairwise close. The planner refuses a station only when it would complete such a triple."""
import numpy as np

HEAP_K = 0.5     # close: XY distance < HEAP_K x max(b_i, b_j)


def close_matrix(P, b):
    """(n, n) bool: stations i != j close in XY."""
    P = np.asarray(P, np.float64)[:, :2]
    b = np.asarray(b, np.float64)
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    M = d < HEAP_K * np.maximum(b[:, None], b[None])
    np.fill_diagonal(M, False)
    return M


def close_to(P, b, p, bp):
    """bool per station: close in XY to a new station at ``p`` with spacing ``bp``."""
    P = np.asarray(P, np.float64)
    if not P.size:
        return np.zeros(0, bool)
    P, p = np.atleast_2d(P), np.asarray(p, np.float64)
    return np.linalg.norm(P[:, :2] - p[:2], axis=1) < HEAP_K * np.maximum(np.asarray(b, np.float64), float(bp))


def completes_heap(P, b, p, bp, M=None):
    """True when a new station (``p``, ``bp``) would make 3 pairwise close stations with two of ``P``.
    ``M`` = close_matrix(P, b) if the caller keeps it."""
    nb = np.flatnonzero(close_to(P, b, p, bp))
    if len(nb) < 2:
        return False
    if M is None:
        M = close_matrix(np.asarray(P)[nb], np.asarray(b)[nb])
        return bool(M.any())
    return bool(M[np.ix_(nb, nb)].any())


def heap_triples(P, b):
    """All triples (i < j < k) of pairwise close stations."""
    M = close_matrix(P, b)
    out = []
    for i in range(len(M)):
        js = np.flatnonzero(M[i, i + 1:]) + i + 1
        for a, j in enumerate(js):
            for k in js[a + 1:]:
                if M[j, k]:
                    out.append((i, int(j), int(k)))
    return out


def heap_groups(P, b):
    """Heaps as groups: the triples joined where they share a station. -> (triples, groups as sorted index lists)."""
    T = heap_triples(P, b)
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for t in T:
        for x in t[1:]:
            parent[find(x)] = find(t[0])
    groups = {}
    for t in T:
        for x in t:
            groups.setdefault(find(x), set()).add(x)
    return T, sorted((sorted(g) for g in groups.values()), key=len)
