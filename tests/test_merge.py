"""S7 merge (spec §5.3): Σ tiles = Σ inputs − removed, every kept splat inside its own chunk box, no duplicate row
(a splat on a face shared by two chunks goes to one tile), coarse splats inside a finer core removed, the margin ramp
0 at the core edge, 1 at the box edge and monotone in between."""
import numpy as np
import pytest

from gigasplat.geometry.ply import read_ply, write_ply
from gigasplat.geometry.splats import Splats
from gigasplat.geometry.spz import write_spz
from gigasplat.merge.master import L0_CHUNK, ChunkInput, merge_master, scene_region, totals
from gigasplat.merge.ownership import Region, finer_weight
from gigasplat.plan.chunks import Box

OPACITY = 0.8


def cloud(lo, hi, n, first_id, seed):
    """Unique rows: the id is in f_dc[:, 0] (exact in PLY; SPZ inputs carry it in the position grid)."""
    rng = np.random.default_rng(seed)
    pos = rng.uniform(lo, hi, (n, 3))
    s = Splats.from_linear(pos, np.full((n, 3), 0.01), np.tile([1.0, 0, 0, 0], (n, 1)), OPACITY,
                           np.full((n, 3), 0.5))
    s.f_dc[:, 0] = np.arange(first_id, first_id + n, dtype=np.float32)
    return s


def region(lo, hi, m):
    box = Box.from_minmax(lo, hi)
    return Region.from_chunk_boxes(box, box.shrink(m), m)


@pytest.fixture(scope="module")
def merged(tmp_path_factory):
    d = tmp_path_factory.mktemp("merge")
    l0 = cloud([0, 0, 0], [10, 10, 10], 20_000, 0, 1)
    write_ply(d / "l0.ply", l0)
    # two level-1 chunks sharing the face x = 5; their recon returns splats beyond the box (ROI > box)
    a, b = cloud([1, 0, 0], [7, 10, 10], 6_000, 100_000, 2), cloud([3, 0, 0], [9, 10, 10], 6_000, 200_000, 3)
    face = cloud([5, 4, 4], [5, 6, 6], 50, 300_000, 4)  # the same 50 rows on the shared face in both inputs
    a, b = Splats.concat([a, face]), Splats.concat([b, face])
    write_ply(d / "a.ply", a)
    write_ply(d / "b.ply", b)
    fine = cloud([3, 3, 3], [4.5, 4.5, 4.5], 3_000, 400_000, 5)
    write_ply(d / "fine.ply", fine)
    inputs = [ChunkInput(L0_CHUNK, 0, scene_region(d / "l0.ply"), d / "l0.ply"),
              ChunkInput("L1-C0000", 1, region([2, 0, 0], [5, 10, 10], 0.5), d / "a.ply"),
              ChunkInput("L1-C0001", 1, region([5, 0, 0], [8, 10, 10], 0.5), d / "b.ply"),
              ChunkInput("L2-C0000", 2, region([3.2, 3.2, 3.2], [4.2, 4.2, 4.2], 0.25), d / "fine.ply")]
    stats = merge_master(inputs, d / "master", block=4_096)
    tiles = {s.chunk_id: read_ply(d / "master" / s.file) for s in stats if s.file}
    return d, inputs, stats, tiles, l0


def test_counts_add_up(merged):
    _, _, stats, tiles, _ = merged
    t = totals(stats)
    assert sum(len(s) for s in tiles.values()) == t["kept"] == t["input"] - t["removed"]
    for s in stats:
        assert s.input == s.kept + s.removed and len(tiles.get(s.chunk_id, [])) == s.kept
    assert stats[0].input == 20_000 and stats[0].removed > 0 and stats[0].ramped > 0


def test_every_splat_inside_its_own_box(merged):
    _, inputs, _, tiles, _ = merged
    for inp in inputs:
        p = tiles[inp.chunk_id].pos.astype(np.float64)
        assert np.all((p >= inp.region.lo) & (p < inp.region.hi))


def test_no_duplicate_row(merged):
    _, _, _, tiles, _ = merged
    ids = np.concatenate([s.f_dc[:, 0] for s in tiles.values()])
    assert len(np.unique(ids)) == len(ids)
    face = ids[(ids >= 300_000) & (ids < 300_050)]
    assert len(face) == 50  # on the shared face: kept once, by the chunk whose box starts there


def test_coarse_removed_in_finer_core_and_ramped_in_margin(merged):
    _, inputs, _, tiles, l0 = merged
    finer = [i.region for i in inputs[1:]]
    for cid, coarser_than in ((L0_CHUNK, finer), ("L1-C0000", finer[2:]), ("L1-C0001", finer[2:])):
        p = tiles[cid].pos.astype(np.float64)
        for r in coarser_than:
            assert not np.any(np.all((p >= r.core_lo) & (p <= r.core_hi), axis=1)), (cid, r.lo)
    # L0 opacity factor = the ramp of the finer chunks, monotone in the distance outside the core
    s0 = tiles[L0_CHUNK]
    ids = s0.f_dc[:, 0].astype(np.int64)
    factor = s0.opacity_lin() / OPACITY
    expect = finer_weight(l0.pos[ids], finer)
    assert np.allclose(factor, expect, atol=1e-5)
    ramped = factor < 1 - 1e-6
    assert ramped.sum() > 100 and factor.min() > 0


def test_ramp_edges_and_monotone():
    r = region([0, 0, 0], [2, 2, 2], 0.5)  # core [0.5, 1.5]^3
    x = np.linspace(0.0, 0.5, 11)
    pts = np.stack([1.5 + x, np.ones_like(x), np.ones_like(x)], 1)
    w = finer_weight(pts, [r])
    assert w[0] == 0.0 and w[-1] == pytest.approx(1.0)
    assert np.all(np.diff(w) > 0) and np.allclose(w, x / 0.5)
    assert finer_weight([[1.0, 1.0, 1.0], [3.0, 1.0, 1.0]], [r]).tolist() == [0.0, 1.0]
    corner = finer_weight([[1.9, 1.9, 1.9]], [r])[0]  # Chebyshev: 0.4 / 0.5, not the Euclidean 0.69 / 0.5
    assert corner == pytest.approx(0.8)


def test_spz_input_and_l0_box_keeps_every_l0_splat(tmp_path):
    l0 = cloud([0, 0, 0], [1, 1, 1], 500, 0, 7)
    write_ply(tmp_path / "l0.ply", l0)
    write_spz(tmp_path / "c.spz", cloud([0.2, 0.2, 0.2], [0.8, 0.8, 0.8], 300, 0, 8))
    stats = merge_master([ChunkInput(L0_CHUNK, 0, scene_region(tmp_path / "l0.ply"), tmp_path / "l0.ply"),
                          ChunkInput("L1-C0000", 1, region([0.3] * 3, [0.7] * 3, 0.1), tmp_path / "c.spz")],
                         tmp_path / "master")
    only = merge_master([ChunkInput(L0_CHUNK, 0, scene_region(tmp_path / "l0.ply"), tmp_path / "l0.ply")],
                        tmp_path / "m2")
    assert only[0].kept == 500 and stats[1].input == 300 and 0 < stats[1].kept < 300
    assert stats[0].removed > 0 and not (tmp_path / "master" / "tiles" / "L1-C0001.ply").exists()
