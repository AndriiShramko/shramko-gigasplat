"""INRIA 3DGS PLY reader and writer (spec §3 Splats), streamed in blocks.

Binary little-endian ``vertex`` element. Properties are matched by name, in any order, so World Labs files
(x y z scale rot opacity f_dc, no normals) and INRIA files (with nx ny nz and f_rest) both load. ``rot_0..3`` is the
quaternion **w x y z**. We write float32 in the World Labs order: x y z, scale_0..2, rot_0..3, opacity, f_dc_0..2,
f_rest_* (INRIA order).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

import numpy as np

from gigasplat.geometry.splats import Splats, sh_degree_from_rest, sh_rest_count

_PLY_TYPES = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2",
              "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
              "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}
_REQUIRED = ["x", "y", "z", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3", "opacity",
             "f_dc_0", "f_dc_1", "f_dc_2"]


class PlyHeader:
    def __init__(self, count: int, dtype: np.dtype, offset: int, n_rest: int):
        self.count, self.dtype, self.offset, self.n_rest = count, dtype, offset, n_rest
        self.sh_degree = sh_degree_from_rest(n_rest)


def read_header(path) -> PlyHeader:
    with open(path, "rb") as f:
        head = f.read(65536)
    end = head.find(b"end_header")
    if not head.startswith(b"ply") or end < 0:
        raise ValueError(f"{path}: not a PLY file")
    offset = head.index(b"\n", end) + 1
    lines = head[:end].decode("ascii").splitlines()
    fmt, count, props, element = None, None, [], None
    for line in lines[1:]:
        parts = line.split()
        if not parts or parts[0] in ("comment", "obj_info"):
            continue
        if parts[0] == "format":
            fmt = parts[1]
        elif parts[0] == "element":
            element = parts[1]
            if element == "vertex":
                count = int(parts[2])
            elif count is None:
                raise ValueError(f"{path}: element {element!r} before vertex is not supported")
        elif parts[0] == "property" and element == "vertex":
            if parts[1] == "list":
                raise ValueError(f"{path}: list property in vertex element")
            props.append((parts[2], "<" + _PLY_TYPES[parts[1]]))
    if fmt != "binary_little_endian":
        raise ValueError(f"{path}: format {fmt!r}; only binary_little_endian is supported")
    names = [n for n, _ in props]
    missing = [n for n in _REQUIRED if n not in names]
    if count is None or missing:
        raise ValueError(f"{path}: not a 3DGS PLY (missing {missing or 'vertex element'})")
    rest = sorted((n for n in names if n.startswith("f_rest_")), key=lambda n: int(n[7:]))
    if rest != [f"f_rest_{i}" for i in range(len(rest))]:
        raise ValueError(f"{path}: f_rest properties are not contiguous")
    return PlyHeader(count, np.dtype(props), offset, len(rest))


def _to_splats(rec: np.ndarray, n_rest: int) -> Splats:
    col = lambda *names: np.stack([rec[n] for n in names], axis=1).astype(np.float32)  # noqa: E731
    f_rest = col(*[f"f_rest_{i}" for i in range(n_rest)]) if n_rest else np.zeros((len(rec), 0), np.float32)
    return Splats(col("x", "y", "z"), col("scale_0", "scale_1", "scale_2"), col("rot_0", "rot_1", "rot_2", "rot_3"),
                  rec["opacity"].astype(np.float32), col("f_dc_0", "f_dc_1", "f_dc_2"), f_rest,
                  sh_degree_from_rest(n_rest))


def raw_records(path) -> np.ndarray:
    """The vertex records as a read-only structured memmap (tests use it to check the on-disk layout)."""
    h = read_header(path)
    return np.memmap(path, dtype=h.dtype, mode="r", offset=h.offset, shape=(h.count,))


def iter_ply(path, block: int = 1_000_000) -> Iterator[Splats]:
    """Yield the splats of ``path`` in blocks of at most ``block`` rows (memory stays O(block))."""
    h = read_header(path)
    if Path(path).stat().st_size < h.offset + h.count * h.dtype.itemsize:
        raise ValueError(f"{path}: file shorter than its header says ({h.count} vertices)")
    with open(path, "rb") as f:
        f.seek(h.offset)
        left = h.count
        while left:
            n = min(block, left)
            rec = np.frombuffer(f.read(n * h.dtype.itemsize), dtype=h.dtype)
            yield _to_splats(rec, h.n_rest)
            left -= n


def read_ply(path) -> Splats:
    parts = list(iter_ply(path, block=1 << 62))
    return parts[0] if parts else Splats.empty(read_header(path).sh_degree)


def _dtype(n_rest: int) -> np.dtype:
    names = ["x", "y", "z", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3", "opacity",
             "f_dc_0", "f_dc_1", "f_dc_2"] + [f"f_rest_{i}" for i in range(n_rest)]
    return np.dtype([(n, "<f4") for n in names])


class PlyWriter:
    """Write ``count`` splats in blocks: ``with PlyWriter(path, count, sh_degree) as w: w.write(block)``."""

    def __init__(self, path, count: int, sh_degree: int = 0):
        self.path, self.count, self.sh_degree = Path(path), int(count), sh_degree
        self.dtype = _dtype(sh_rest_count(sh_degree))
        self.written = 0
        self._f = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.path, "wb")
        props = "".join(f"property float {n}\n" for n in self.dtype.names)
        self._f.write(f"ply\nformat binary_little_endian 1.0\nelement vertex {self.count}\n{props}end_header\n"
                      .encode("ascii"))
        return self

    def write(self, s: Splats) -> None:
        if s.sh_degree != self.sh_degree:
            raise ValueError(f"block has SH degree {s.sh_degree}, writer {self.sh_degree}")
        if self.written + len(s) > self.count:
            raise ValueError("more splats than the header count")
        rec = np.empty(len(s), dtype=self.dtype)
        for i, n in enumerate(("x", "y", "z")):
            rec[n] = s.pos[:, i]
        for i in range(3):
            rec[f"scale_{i}"] = s.log_scale[:, i]
            rec[f"f_dc_{i}"] = s.f_dc[:, i]
        for i in range(4):
            rec[f"rot_{i}"] = s.quat[:, i]  # rot_0 = w
        rec["opacity"] = s.logit_opacity
        for i in range(s.f_rest.shape[1]):
            rec[f"f_rest_{i}"] = s.f_rest[:, i]
        self._f.write(rec.tobytes())
        self.written += len(s)

    def __exit__(self, exc_type, exc, tb):
        self._f.close()
        if exc_type is None and self.written != self.count:
            self.path.unlink(missing_ok=True)
            raise ValueError(f"wrote {self.written} splats, header says {self.count}")


def write_ply(path, s: Splats, block: int = 1_000_000) -> None:
    with PlyWriter(path, len(s), s.sh_degree) as w:
        for i in range(0, len(s), block):
            w.write(s.take(slice(i, i + block)))
