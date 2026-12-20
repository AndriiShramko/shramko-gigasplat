"""S2 SPZ: v2 round trip within quantisation, v3 and v4 (zstd) readers, header checks, splat-transform cross-check
(skips without the tool)."""
import gzip
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

from gigasplat.geometry import spz
from gigasplat.geometry.ply import read_ply, write_ply
from gigasplat.geometry.splats import Splats

ROOT = Path(__file__).resolve().parents[1]


def _cloud(n=5000, degree=2, seed=3):
    rng = np.random.default_rng(seed)
    q = rng.normal(size=(n, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    k = 3 * ((degree + 1) ** 2 - 1)
    return Splats(rng.uniform(-100, 100, (n, 3)), rng.uniform(-6, 1, (n, 3)), q,
                  np.log(1 / rng.uniform(0.05, 0.95, n) - 1) * -1, rng.uniform(-1.5, 1.5, (n, 3)),
                  rng.uniform(-0.9, 0.9, (n, k)), degree)


def assert_within_quantisation(a: Splats, b: Splats, rot_tol=0.01):
    assert len(a) == len(b) and a.sh_degree == b.sh_degree
    assert np.abs(a.pos - b.pos).max() <= 0.5 / 4096 + 1e-6
    assert np.abs(a.log_scale - b.log_scale).max() <= 0.5 / 16 + 1e-6
    assert np.abs(a.opacity_lin() - b.opacity_lin()).max() <= 0.5 / 255 + 1e-6
    assert np.abs(a.f_dc - b.f_dc).max() <= 0.5 / (0.15 * 255) + 1e-5
    dot = np.abs(np.sum(a.quat.astype(float) * b.quat, axis=1))
    assert dot.min() >= 1 - rot_tol and np.median(dot) >= 1 - 1e-4
    if a.sh_degree:
        assert np.abs(a.f_rest - b.f_rest).max() <= 8.5 / 128 + 1e-6  # round to 1/128, then 4-bit buckets of 16/128


def test_round_trip_v2(tmp_path):
    s = _cloud()
    path = tmp_path / "a.spz"
    spz.write_spz(path, s)
    raw = gzip.decompress(path.read_bytes())
    assert struct.unpack_from("<IIIBBBB", raw) == (0x5053474E, 2, len(s), 2, 12, 0, 0)
    assert_within_quantisation(s, spz.read_spz(path), rot_tol=0.01)  # v2: w from 8-bit xyz


def test_sh_order_is_inria_channel_major():
    s = _cloud(n=4, degree=1)
    s.f_rest[:] = 0
    s.f_rest[:, 0] = 0.5  # R, coefficient 0
    s.f_rest[:, 3] = -0.5  # G, coefficient 0
    back = spz.decode(spz.encode(s))
    assert np.allclose(back.f_rest[:, [0, 3]], [[0.5, -0.5]] * 4, atol=1 / 16)
    raw = gzip.decompress(spz.encode(s))
    sh = np.frombuffer(raw[-4 * 9:], np.uint8).reshape(4, 3, 3)  # spz: coefficient-major, RGB inner
    assert (sh[:, 0, 0] > 128).all() and (sh[:, 0, 1] < 128).all() and (sh[:, 0, 2] == 128).all()


def test_v3_reader_smallest_three():
    s = _cloud(degree=0)
    back = spz.decode(spz.encode(s, version=3))
    assert_within_quantisation(s, back, rot_tol=1e-4)


@pytest.mark.parametrize("degree", [0, 2])
def test_v4_reader_zstd_streams(degree):
    s = _cloud(n=3000, degree=degree)
    data = spz.encode(s, version=4)
    assert data[:4] == b"NGSP" and data[4:8] == struct.pack("<I", 4)  # plaintext header, not gzip
    streams, toc = data[15], struct.unpack_from("<I", data, 16)[0]
    assert streams == (6 if degree else 5) and toc == 32
    sizes = [struct.unpack_from("<QQ", data, toc + 16 * i)[1] for i in range(streams)]
    assert sizes[:5] == [len(s) * 9, len(s), len(s) * 3, len(s) * 3, len(s) * 4]
    assert data[toc + 16 * streams:toc + 16 * streams + 4] == b"\x28\xb5\x2f\xfd"  # zstd frame magic
    assert_within_quantisation(s, spz.decode(data), rot_tol=1e-4)
    with pytest.raises(ValueError, match="stream"):
        spz.decode(data[:-10])


def test_refuses_other_versions_and_bad_magic():
    s = _cloud(n=3, degree=0)
    raw = bytearray(gzip.decompress(spz.encode(s)))
    for version in (1, 4, 5):  # v4 is never gzip-wrapped
        struct.pack_into("<I", raw, 4, version)
        with pytest.raises(ValueError, match="not supported"):
            spz.decode(gzip.compress(bytes(raw)))
    plain = bytearray(spz.encode(s, version=4))
    for version in (3, 5):
        struct.pack_into("<I", plain, 4, version)
        with pytest.raises(ValueError, match="not supported"):
            spz.decode(bytes(plain))
    struct.pack_into("<I", raw, 0, 0x12345678)
    with pytest.raises(ValueError, match="magic"):
        spz.decode(gzip.compress(bytes(raw)))
    with pytest.raises(ValueError, match="range"):
        spz.encode(Splats.concat([s, Splats(np.full((1, 3), 3000.0), s.log_scale[:1], s.quat[:1],
                                            s.logit_opacity[:1], s.f_dc[:1], s.f_rest[:1], 0)]))


def _splat_transform():
    for name in ("splat-transform.cmd", "splat-transform"):
        p = ROOT / "node_modules" / ".bin" / name
        if p.exists() and shutil.which("node"):
            return str(p)
    return None


def test_splat_transform_cross_check(tmp_path):
    tool = _splat_transform()
    if tool is None:
        pytest.skip("splat-transform not installed: run `npm ci` in the repo root (needs Node.js)")
    s = _cloud(n=2000, degree=1)
    ours = tmp_path / "ours.spz"
    spz.write_spz(ours, s)
    out = tmp_path / "from_ours.ply"
    subprocess.run([tool, "-q", "-w", str(ours), str(out)], check=True, capture_output=True, timeout=120)
    theirs = read_ply(out)  # their SPZ reader on our file
    ref = spz.read_spz(ours)
    assert len(theirs) == len(ref)
    assert np.abs(theirs.pos - ref.pos).max() < 1e-5
    assert np.abs(theirs.log_scale - ref.log_scale).max() < 1e-5
    assert np.abs(theirs.f_dc - ref.f_dc).max() < 1e-4
    assert np.abs(np.sum(theirs.quat * ref.quat, axis=1)).min() > 1 - 1e-5
    assert np.abs(theirs.opacity_lin() - ref.opacity_lin()).max() < 1e-4
    assert np.abs(theirs.f_rest - ref.f_rest).max() < 1e-4  # same SH order after both readers


def test_splat_transform_writes_a_version_we_read(tmp_path):
    tool = _splat_transform()
    if tool is None:
        pytest.skip("splat-transform not installed: run `npm ci` in the repo root (needs Node.js)")
    s = _cloud(n=2000, degree=1)
    src = tmp_path / "src.ply"
    write_ply(src, s)
    back = tmp_path / "theirs.spz"
    subprocess.run([tool, "-q", "-w", str(src), str(back)], check=True, capture_output=True, timeout=120)
    version = spz.header_version(back.read_bytes())
    assert version in spz.READ_VERSIONS  # 3.13.1 writes v4 (zstd)
    assert_within_quantisation(s, spz.read_spz(back), rot_tol=0.01)
