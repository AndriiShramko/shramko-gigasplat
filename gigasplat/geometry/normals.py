"""Splat normals (spec §4.2): the smallest-scale axis; PCA of centres when the three scales are within 10 %."""
from __future__ import annotations

import numpy as np

ISO_TOL = 0.10  # three scales "within 10 %": max <= 1.1 · min


def quat_wxyz_to_matrix(q) -> np.ndarray:
    """N×4 quaternions (w x y z, any norm) -> N×3×3 rotation matrices (columns = local axes in world)."""
    q = np.asarray(q, dtype=np.float64).reshape(-1, 4)
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    w, x, y, z = q.T
    return np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], axis=1),
        np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], axis=1),
        np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], axis=1),
    ], axis=1)


def matrix_to_quat_wxyz(m) -> np.ndarray:
    """N×3×3 rotation matrices -> N×4 unit quaternions w x y z with w >= 0."""
    m = np.asarray(m, dtype=np.float64).reshape(-1, 3, 3)
    tr = np.trace(m, axis1=1, axis2=2)
    cand = np.stack([
        np.stack([1 + tr, m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]], axis=1),
        np.stack([m[:, 2, 1] - m[:, 1, 2], 1 + m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], m[:, 0, 1] + m[:, 1, 0],
                  m[:, 0, 2] + m[:, 2, 0]], axis=1),
        np.stack([m[:, 0, 2] - m[:, 2, 0], m[:, 0, 1] + m[:, 1, 0], 1 - m[:, 0, 0] + m[:, 1, 1] - m[:, 2, 2],
                  m[:, 1, 2] + m[:, 2, 1]], axis=1),
        np.stack([m[:, 1, 0] - m[:, 0, 1], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1],
                  1 - m[:, 0, 0] - m[:, 1, 1] + m[:, 2, 2]], axis=1),
    ], axis=1)  # 4 candidate (unnormalised) quaternions; the one with the largest norm is the stable one
    norms = np.linalg.norm(cand, axis=2)
    q = cand[np.arange(len(m)), np.argmax(norms, axis=1)]
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    return np.where(q[:, :1] < 0, -q, q)


def splat_normals(quat_wxyz, log_scale, iso_tol: float = ISO_TOL):
    """Per-splat normal = world direction of the smallest-scale local axis (sign arbitrary).

    Returns ``(normals N×3, isotropic N bool)``; ``isotropic`` splats need ``pca_normal`` of their neighbours.
    """
    rot = quat_wxyz_to_matrix(quat_wxyz)
    ls = np.asarray(log_scale, dtype=np.float64).reshape(-1, 3)
    axis = np.argmin(ls, axis=1)
    normals = rot[np.arange(len(rot)), :, axis]
    isotropic = (ls.max(axis=1) - ls.min(axis=1)) <= np.log1p(iso_tol)
    return normals, isotropic


def pca_normals(cov) -> np.ndarray:
    """M×3×3 covariance matrices -> M×3 eigenvectors of the smallest eigenvalue (sign arbitrary)."""
    _w, vec = np.linalg.eigh(np.asarray(cov, dtype=np.float64).reshape(-1, 3, 3))
    return vec[:, :, 0]


def pca_normal(points) -> np.ndarray:
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(p) < 3:
        raise ValueError("PCA normal needs at least 3 points")
    d = p - p.mean(axis=0)
    return pca_normals(d.T @ d / len(p))[0]


def orient_towards(normals, points, targets) -> np.ndarray:
    """Flip each normal so that it points towards its target (n·(target − point) >= 0)."""
    n = np.asarray(normals, dtype=np.float64)
    s = np.einsum("ij,ij->i", n, np.asarray(targets, float) - np.asarray(points, float))
    return np.where(s[:, None] < 0, -n, n)
