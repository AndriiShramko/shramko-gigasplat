"""SPZ codec (D22, spec §3) written from the public format of github.com/nianticlabs/spz (MIT, Niantic).

File = gzip of: 16-byte header (magic ``NGSP`` 0x5053474e, version u32, count u32, sh_degree u8, fractional_bits u8,
flags u8, reserved u8), then per-attribute arrays: positions (3 × 24-bit signed fixed point), alphas (u8 sigmoid),
colours (3 × u8, DC scaled by 0.15), scales (3 × u8, log scale (b/16) − 10), rotations (v2: 3 × u8 xyz with w >= 0;
v3: u32 "smallest three", 2-bit index + 3 × (9-bit magnitude, sign bit)), SH (coefficient-major, RGB inner,
(b − 128)/128).

Version 4 (current Niantic spz, written by splat-transform 3.13 and World Labs) is not gzipped: a 32-byte plaintext
header (the 16 bytes above with byte 15 = stream count, then u32 TOC offset, 12 reserved bytes), optional extensions,
a TOC at that offset (per stream u64 compressed size, u64 uncompressed size), then one zstd frame per attribute array in
the order above (SH stream only when sh_degree > 0); rotations as in v3. Extensions are skipped via the TOC offset.
We read versions 2, 3 and 4 (D22, v4 added by the lead) and write version 2. Axes are kept as stored, no flip (U8).
"""
from __future__ import annotations

import gzip
import struct

import numpy as np
import zstandard

from gigasplat.geometry.splats import Splats, sh_rest_count, sigmoid

MAGIC = 0x5053474E
READ_VERSIONS = (2, 3, 4)
GZIP_VERSIONS = (2, 3)
ZSTD_VERSION = 4
WRITE_VERSION = 2
COLOR_SCALE = 0.15
FLAG_ANTIALIASED = 0x1
_SQRT1_2 = 0.7071067811865476
_HEADER = struct.Struct("<IIIBBBB")
_HEADER_V4 = struct.Struct("<IIIBBBBI12x")
_TOC = struct.Struct("<QQ")


def _u8(x) -> np.ndarray:
    """spz ``toUint8``: round half away from zero (x >= 0 after clamping), clamp to 0..255."""
    return np.floor(np.clip(np.asarray(x, dtype=np.float64), 0.0, 255.0) + 0.5).astype(np.uint8)


def _sh_dim(degree: int) -> int:
    return sh_rest_count(degree) // 3


def _encode_rot_v3(q_xyzw: np.ndarray) -> np.ndarray:
    """Smallest-three packing (spz version 3); used by the tests to exercise the v3 reader."""
    q = q_xyzw / np.linalg.norm(q_xyzw, axis=1, keepdims=True)
    il = np.argmax(np.abs(q), axis=1)
    negate = q[np.arange(len(q)), il] < 0
    comp = il.astype(np.uint64)
    mask = 511.0
    for i in range(4):
        sel = il != i
        negbit = ((q[:, i] < 0) ^ negate).astype(np.uint64)
        mag = np.floor(mask * (np.abs(q[:, i]) / _SQRT1_2) + 0.5).astype(np.uint64)
        comp = np.where(sel, (comp << np.uint64(10)) | (negbit << np.uint64(9)) | mag, comp)
    comp = comp.astype(np.uint32)
    return np.stack([(comp >> s) & 0xFF for s in (0, 8, 16, 24)], axis=1).astype(np.uint8)


def _decode_rot_v3(r: np.ndarray) -> np.ndarray:
    comp = (r[:, 0].astype(np.uint32) | (r[:, 1].astype(np.uint32) << 8) | (r[:, 2].astype(np.uint32) << 16)
            | (r[:, 3].astype(np.uint32) << 24))
    il = comp >> 30
    q = np.zeros((len(r), 4))
    for i in (3, 2, 1, 0):
        sel = il != i
        mag = (comp & 511).astype(np.float64)
        sign = np.where((comp >> 9) & 1, -1.0, 1.0)
        q[:, i] = np.where(sel, sign * _SQRT1_2 * mag / 511.0, 0.0)
        comp = np.where(sel, comp >> 10, comp)
    q[np.arange(len(r)), il] = np.sqrt(np.maximum(0.0, 1.0 - np.sum(q * q, axis=1)))
    return q


def encode(s: Splats, fractional_bits: int = 12, antialiased: bool = False, version: int = WRITE_VERSION) -> bytes:
    """Splats -> SPZ bytes (gzip). Positions must fit the 24-bit fixed-point range."""
    if version not in READ_VERSIONS:
        raise ValueError(f"cannot write SPZ version {version}")
    n = len(s)
    scale = float(1 << fractional_bits)
    pos = np.asarray(s.pos, dtype=np.float64) * scale
    fixed = np.trunc(pos + np.copysign(0.5, pos)).astype(np.int64)
    if np.any(np.abs(fixed) >= (1 << 23)):
        raise ValueError(f"positions exceed the SPZ range ±{(1 << 23) / scale:g} at {fractional_bits} fractional bits")
    f24 = (fixed & 0xFFFFFF).astype(np.uint32)
    positions = np.stack([(f24 >> sh) & 0xFF for sh in (0, 8, 16)], axis=2).astype(np.uint8)  # N×3×3
    alphas = _u8(sigmoid(s.logit_opacity) * 255.0)
    colors = _u8(np.asarray(s.f_dc, np.float64) * (COLOR_SCALE * 255.0) + 0.5 * 255.0)
    scales = _u8((np.asarray(s.log_scale, np.float64) + 10.0) * 16.0)
    q = np.asarray(s.quat, np.float64)[:, [1, 2, 3, 0]]  # wxyz -> spz xyzw
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    if version == 2:
        q = np.where(q[:, 3:4] < 0, -q, q)
        rotations = _u8((q[:, :3] + 1.0) * 127.5)
    else:
        rotations = _encode_rot_v3(q)
    dim = _sh_dim(s.sh_degree)
    sh = np.asarray(s.f_rest, np.float64).reshape(n, 3, dim).transpose(0, 2, 1)  # INRIA channel-major -> spz
    bucket = np.full(dim, 16.0)
    bucket[:min(dim, 3)] = 8.0  # degree-1 coefficients keep 5 bits, the rest 4 bits
    qsh = np.round(sh * 128.0) + 128.0
    qsh = np.floor((qsh + bucket[None, :, None] / 2) / bucket[None, :, None]) * bucket[None, :, None]
    shb = np.clip(qsh, 0, 255).astype(np.uint8)
    flags = FLAG_ANTIALIASED if antialiased else 0
    arrays = [a.tobytes() for a in (positions, alphas, colors, scales, rotations, shb)]
    if version == ZSTD_VERSION:  # tests only: write_spz always writes WRITE_VERSION
        arrays = arrays if s.sh_degree else arrays[:5]
        zc = zstandard.ZstdCompressor(level=3)
        frames = [zc.compress(a) for a in arrays]
        header = _HEADER_V4.pack(MAGIC, version, n, s.sh_degree, fractional_bits, flags, len(frames), _HEADER_V4.size)
        toc = b"".join(_TOC.pack(len(f), len(a)) for f, a in zip(frames, arrays))
        return header + toc + b"".join(frames)
    header = _HEADER.pack(MAGIC, version, n, s.sh_degree, fractional_bits, flags, 0)
    return gzip.compress(header + b"".join(arrays), compresslevel=6, mtime=0)


def header_version(data: bytes) -> int:
    """SPZ version from a file's bytes (v2/v3 are gzip streams; v4 starts with the raw header)."""
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    if len(raw) < 8:
        raise ValueError("SPZ: truncated header")
    magic, version = struct.unpack_from("<II", raw)
    if magic != MAGIC:
        raise ValueError(f"SPZ: bad magic {magic:#x}")
    return version


def _unsupported(version: int, container: str) -> ValueError:
    return ValueError(f"SPZ version {version} is not supported in a {container} container "
                      f"(read {GZIP_VERSIONS} gzip, {ZSTD_VERSION} zstd)")


def _zstd_body(data: bytes, n: int, degree: int, num_streams: int, toc_offset: int, sizes: list[int]) -> bytes:
    """Concatenate the decompressed v4 attribute streams in the v2/v3 body order."""
    expected = sizes if degree else sizes[:5]
    if num_streams != len(expected) or toc_offset < _HEADER_V4.size:
        raise ValueError(f"SPZ v4: {num_streams} streams at TOC offset {toc_offset}, expected {len(expected)}")
    off = toc_offset + num_streams * _TOC.size
    if off > len(data):
        raise ValueError("SPZ v4: truncated TOC")
    dz = zstandard.ZstdDecompressor()
    out = []
    for i, want in enumerate(expected):
        csize, usize = _TOC.unpack_from(data, toc_offset + i * _TOC.size)
        if usize != want or off + csize > len(data):
            raise ValueError(f"SPZ v4: stream {i} is {usize} bytes ({csize} packed), header implies {want}")
        chunk = dz.decompress(data[off:off + csize], max_output_size=max(usize, 1)) if usize else b""
        if len(chunk) != usize:
            raise ValueError(f"SPZ v4: stream {i} inflates to {len(chunk)} bytes, TOC says {usize}")
        out.append(chunk)
        off += csize
    return b"".join(out)


def decode(data: bytes) -> Splats:
    if data[:2] == b"\x1f\x8b":
        raw = gzip.decompress(data)
        if len(raw) < _HEADER.size:
            raise ValueError("SPZ: truncated header")
        magic, version, n, degree, fb, _flags, _res = _HEADER.unpack_from(raw)
        if magic != MAGIC:
            raise ValueError(f"SPZ: bad magic {magic:#x}")
        if version not in GZIP_VERSIONS:
            raise _unsupported(version, "gzip")
        body = raw[_HEADER.size:]
    else:
        version = header_version(data)
        if version != ZSTD_VERSION:
            raise _unsupported(version, "plain")
        if len(data) < _HEADER_V4.size:
            raise ValueError("SPZ: truncated header")
        magic, version, n, degree, fb, _flags, num_streams, toc_offset = _HEADER_V4.unpack_from(data)
        body = None
    dim = _sh_dim(degree)
    rot_bytes = 3 if version == 2 else 4
    sizes = [n * 9, n, n * 3, n * 3, n * rot_bytes, n * dim * 3]
    if body is None:
        body = _zstd_body(data, n, degree, num_streams, toc_offset, sizes)
    if len(body) != sum(sizes):
        raise ValueError(f"SPZ: body is {len(body)} bytes, header implies {sum(sizes)}")
    off, parts = 0, []
    for size in sizes:
        parts.append(np.frombuffer(body, dtype=np.uint8, count=size, offset=off))
        off += size
    p = parts[0].reshape(n, 3, 3).astype(np.int64)
    fixed = p[:, :, 0] | (p[:, :, 1] << 8) | (p[:, :, 2] << 16)
    fixed = np.where(fixed & 0x800000, fixed - (1 << 24), fixed)
    pos = fixed / float(1 << fb)
    a = np.clip(parts[1] / 255.0, 0.5 / 255.0, 254.5 / 255.0)  # avoid infinite logits for bytes 0 and 255
    logit_op = np.log(a / (1.0 - a))
    f_dc = (parts[2].reshape(n, 3) / 255.0 - 0.5) / COLOR_SCALE
    log_scale = parts[3].reshape(n, 3) / 16.0 - 10.0
    r = parts[4].reshape(n, rot_bytes)
    if version == 2:
        xyz = r / 127.5 - 1.0
        q = np.concatenate([xyz, np.sqrt(np.maximum(0.0, 1.0 - np.sum(xyz * xyz, axis=1)))[:, None]], axis=1)
    else:
        q = _decode_rot_v3(r)
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    sh = (parts[5].reshape(n, dim, 3) - 128.0) / 128.0
    f_rest = sh.transpose(0, 2, 1).reshape(n, 3 * dim)
    return Splats(pos, log_scale, q[:, [3, 0, 1, 2]], logit_op, f_dc, f_rest, degree)


def read_spz(path) -> Splats:
    with open(path, "rb") as f:
        return decode(f.read())


def write_spz(path, s: Splats, fractional_bits: int = 12, antialiased: bool = False) -> None:
    data = encode(s, fractional_bits, antialiased, WRITE_VERSION)
    with open(path, "wb") as f:
        f.write(data)
