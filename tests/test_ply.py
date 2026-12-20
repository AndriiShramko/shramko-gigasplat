"""S2 PLY: streamed round trip, INRIA layout on disk (rot_0 = w), World Labs header order, bad input refused."""
import numpy as np
import pytest

from gigasplat.geometry.ply import PlyWriter, iter_ply, raw_records, read_header, read_ply, write_ply
from gigasplat.geometry.splats import Splats


def _random_splats(n, degree, seed=1):
    rng = np.random.default_rng(seed)
    q = rng.normal(size=(n, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    k = 3 * ((degree + 1) ** 2 - 1)
    return Splats(rng.normal(size=(n, 3)) * 50, rng.normal(-3, 1, (n, 3)), q, rng.normal(size=n),
                  rng.normal(size=(n, 3)), rng.normal(size=(n, k)) * 0.1, degree)


FIELDS = ("pos", "log_scale", "quat", "logit_opacity", "f_dc", "f_rest")


def test_streamed_round_trip_in_10k_blocks(tmp_path):
    s = _random_splats(100_000, degree=1)
    path = tmp_path / "a.ply"
    with PlyWriter(path, len(s), s.sh_degree) as w:
        for i in range(0, len(s), 25_000):
            w.write(s.take(slice(i, i + 25_000)))
    blocks = list(iter_ply(path, block=10_000))
    assert [len(b) for b in blocks] == [10_000] * 10
    back = Splats.concat(blocks)
    assert back.sh_degree == 1
    for name in FIELDS:
        assert np.array_equal(getattr(back, name), getattr(s, name)), name
    rec = raw_records(path)
    assert np.array_equal(rec["rot_0"], s.quat[:, 0])  # INRIA: rot_0 is w
    assert np.array_equal(rec["rot_3"], s.quat[:, 3])
    assert rec.dtype.names[:14] == ("x", "y", "z", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2",
                                    "rot_3", "opacity", "f_dc_0", "f_dc_1", "f_dc_2")
    assert rec.dtype.names[14:] == tuple(f"f_rest_{i}" for i in range(9))


def test_any_property_order_and_extra_properties(tmp_path):
    s = _random_splats(50, degree=0, seed=2)
    names = ["nx", "ny", "nz", "f_dc_0", "f_dc_1", "f_dc_2", "opacity", "x", "y", "z", "rot_0", "rot_1", "rot_2",
             "rot_3", "scale_0", "scale_1", "scale_2"]
    rec = np.zeros(len(s), dtype=[(n, "<f4") for n in names])
    cols = {"x": s.pos[:, 0], "y": s.pos[:, 1], "z": s.pos[:, 2], "opacity": s.logit_opacity}
    cols.update({f"scale_{i}": s.log_scale[:, i] for i in range(3)})
    cols.update({f"rot_{i}": s.quat[:, i] for i in range(4)})
    cols.update({f"f_dc_{i}": s.f_dc[:, i] for i in range(3)})
    for n, c in cols.items():
        rec[n] = c
    head = "ply\nformat binary_little_endian 1.0\ncomment test\nelement vertex 50\n"
    head += "".join(f"property float {n}\n" for n in names) + "end_header\n"
    path = tmp_path / "b.ply"
    path.write_bytes(head.encode() + rec.tobytes())
    back = read_ply(path)
    assert back.sh_degree == 0 and len(back) == 50
    for name in FIELDS[:5]:
        assert np.array_equal(getattr(back, name), getattr(s, name)), name


def test_refuses_ascii_short_and_miscounted(tmp_path):
    p = tmp_path / "c.ply"
    p.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 0\nproperty float x\nend_header\n")
    with pytest.raises(ValueError, match="binary_little_endian"):
        read_header(p)
    s = _random_splats(10, 0)
    write_ply(p, s)
    p.write_bytes(p.read_bytes()[:-8])
    with pytest.raises(ValueError, match="shorter"):
        list(iter_ply(p))
    with pytest.raises(ValueError, match="header says"):
        with PlyWriter(tmp_path / "d.ply", 11) as w:
            w.write(s)
    assert not (tmp_path / "d.ply").exists()
