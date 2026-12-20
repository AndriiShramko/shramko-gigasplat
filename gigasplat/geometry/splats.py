"""In-memory splats (spec §3 Splats, §5 `Splats`).

float32 arrays: ``pos`` N×3, ``log_scale`` N×3 (natural log), ``quat`` N×4 **w x y z** (normalised), ``logit_opacity`` N,
``f_dc`` N×3, ``f_rest`` N×K in INRIA order (channel-major: all R coefficients, then G, then B). Arrays may be
memmap views (``ply.read_ply``). Only ``api/`` converts XYZW <-> WXYZ.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SH_C0 = 0.28209479177387814  # degree-0 SH basis constant


def sh_rest_count(degree: int) -> int:
    """Number of f_rest values for an SH degree (3 channels × ((d+1)² − 1))."""
    if degree not in (0, 1, 2, 3):
        raise ValueError(f"sh_degree must be 0..3, got {degree}")
    return 3 * ((degree + 1) ** 2 - 1)


def sh_degree_from_rest(k: int) -> int:
    for d in (0, 1, 2, 3):
        if sh_rest_count(d) == k:
            return d
    raise ValueError(f"{k} f_rest values match no SH degree 0..3")


def logit(p):
    p = np.asarray(p, dtype=np.float64)
    return np.log(p / (1.0 - p))


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.asarray(x, dtype=np.float64)))


def rgb_to_f_dc(rgb):
    """Linear colour in [0, 1] -> SH DC coefficient (inverse of the oracle colour rule)."""
    return (np.asarray(rgb, dtype=np.float64) - 0.5) / SH_C0


def f_dc_to_rgb(f_dc):
    """Spec §7 oracle colour: clip(0.5 + 0.28209479·f_dc, 0, 1)."""
    return np.clip(0.5 + SH_C0 * np.asarray(f_dc, dtype=np.float64), 0.0, 1.0)


@dataclass
class Splats:
    pos: np.ndarray
    log_scale: np.ndarray
    quat: np.ndarray  # w x y z
    logit_opacity: np.ndarray
    f_dc: np.ndarray
    f_rest: np.ndarray
    sh_degree: int = 0

    def __post_init__(self):
        n = len(self.pos)
        shapes = {"pos": (n, 3), "log_scale": (n, 3), "quat": (n, 4), "logit_opacity": (n,), "f_dc": (n, 3),
                  "f_rest": (n, sh_rest_count(self.sh_degree))}
        for name, shape in shapes.items():
            arr = getattr(self, name)
            if not isinstance(arr, np.ndarray) or arr.dtype != np.float32:
                arr = np.asarray(arr, dtype=np.float32)
                setattr(self, name, arr)
            if arr.shape != shape:
                raise ValueError(f"Splats.{name}: shape {arr.shape}, expected {shape}")

    def __len__(self) -> int:
        return len(self.pos)

    @classmethod
    def empty(cls, sh_degree: int = 0) -> "Splats":
        k = sh_rest_count(sh_degree)
        z = lambda *s: np.zeros(s, np.float32)  # noqa: E731
        return cls(z(0, 3), z(0, 3), z(0, 4), z(0), z(0, 3), z(0, k), sh_degree)

    @classmethod
    def from_linear(cls, pos, scale_lin, quat_wxyz, opacity_lin, rgb, sh_degree: int = 0) -> "Splats":
        """Build from linear scale, linear opacity and colour in [0, 1]; quaternions are normalised."""
        q = np.asarray(quat_wxyz, dtype=np.float64)
        q = q / np.linalg.norm(q, axis=1, keepdims=True)
        n = len(q)
        return cls(pos, np.log(scale_lin), q, np.broadcast_to(logit(opacity_lin), (n,)),
                   np.broadcast_to(rgb_to_f_dc(rgb), (n, 3)), np.zeros((n, sh_rest_count(sh_degree))), sh_degree)

    def scale_lin(self) -> np.ndarray:
        return np.exp(self.log_scale.astype(np.float64))

    def opacity_lin(self) -> np.ndarray:
        return sigmoid(self.logit_opacity)

    def take(self, idx) -> "Splats":
        return Splats(self.pos[idx], self.log_scale[idx], self.quat[idx], self.logit_opacity[idx], self.f_dc[idx],
                      self.f_rest[idx], self.sh_degree)

    @staticmethod
    def concat(parts) -> "Splats":
        parts = list(parts)
        if not parts:
            return Splats.empty()
        deg = {p.sh_degree for p in parts}
        if len(deg) != 1:
            raise ValueError(f"cannot concat splats of SH degrees {sorted(deg)}")
        cat = lambda name: np.concatenate([getattr(p, name) for p in parts])  # noqa: E731
        return Splats(cat("pos"), cat("log_scale"), cat("quat"), cat("logit_opacity"), cat("f_dc"), cat("f_rest"),
                      parts[0].sh_degree)
