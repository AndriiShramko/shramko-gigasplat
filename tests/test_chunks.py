"""S4b chunks (spec §4.5): octree split at 0.8 × roi_share × splats_per_run, recon frame limits, frames shared
between chunks, core = box − m, ROI = AABB of box and frame centres."""
import numpy as np

from gigasplat.plan.chunks import (Box, make_chunks, margin_world, recon_frame_limit, split_threshold)

M = 0.25


def plane(edge=40.0, step=0.5):
    g = np.arange(0.0, edge, step) + step / 2
    x, z = np.meshgrid(g, g, indexing="ij")
    return np.stack([x.ravel(), np.zeros(x.size), z.ravel()], 1)


def test_split_threshold_from_data():
    assert split_threshold() == 0.8 * 0.5 * 2_000_000
    pos = plane()
    total = 1.2e6  # above 0.8 · 0.5 · 2 M = 800 k, below 0.8 · 2 M
    expected = np.full(len(pos), total / len(pos))
    chunks = make_chunks(1, pos, expected, [], [], [], np.zeros((0, 3)), M, 512)
    assert len(chunks) == 2  # lead S4c: one kd cut at the weighted median, 600 k each
    assert all(c.expected_splats <= split_threshold() for c in chunks)
    assert abs(sum(c.expected_splats for c in chunks) - total) < 1e-6 * total
    assert [c.id for c in chunks] == ["L1-C0000", "L1-C0001"]
    assert chunks[0].box.hi[0] == chunks[1].box.lo[0] == 20.0  # cut across x (longest, ties to the lower axis)
    small = make_chunks(1, pos, expected * 0.6, [], [], [], np.zeros((0, 3)), M, 512)
    assert len(small) == 1  # 720 k: no split


def test_kd_fills_chunks():
    """Lead S4c: fewer, fuller chunks: E = 2.1·T gives 3 leaves (median cuts would give 4); a long strip with a dense
    end stays within ceil(E/T) × 1.3 leaves."""
    t = split_threshold()
    pos = plane()
    for ratio, want in ((2.1, 3), (2.9, 3), (5.5, 6), (7.6, 8)):  # cuts fall between columns of 80 samples
        ch = make_chunks(1, pos, np.full(len(pos), ratio * t / len(pos)), [], [], [], np.zeros((0, 3)), M, 512)
        assert len(ch) == want and all(c.expected_splats <= t for c in ch)
    strip = np.stack([np.arange(0.0, 200.0, 0.5) + 0.25, np.zeros(400), np.zeros(400)], 1)
    w = np.where(strip[:, 0] < 40.0, 10.0, 1.0)
    w *= 7.3 * t / w.sum()
    ch = make_chunks(1, strip, w, [], [], [], np.zeros((0, 3)), M, 512)
    assert len(ch) <= np.ceil(7.3) * 1.3 and all(c.expected_splats <= t for c in ch)


def test_boxes_core_and_roi():
    pos = plane()
    expected = np.full(len(pos), 3.0e6 / len(pos))
    cam_c = np.array([[5.0, 10.0, 5.0], [35.0, 10.0, 35.0]])
    # camera 0 sees two samples in different octants, camera 1 one sample
    a, b, c = 0, int(np.argmin(np.linalg.norm(pos - [30.0, 0, 5.0], axis=1))), len(pos) - 1
    chunks = make_chunks(2, pos, expected, [0, 0, 1], [a, b, c], ["L2-00000", "L2-00001"], cam_c, M, 512)
    seen = {}
    for ch in chunks:
        assert np.all(ch.box.contains(pos[ch.samples]))
        np.testing.assert_allclose(ch.core_box.half_extents, np.maximum(ch.box.half_extents - M, 0.0))
        np.testing.assert_allclose(ch.core_box.center, ch.box.center)
        roi = ch.roi
        assert roi["frame"]["quaternion"] == [0.0, 0.0, 0.0, 1.0] and roi["frame"]["coordinateSystem"] == "rub"
        lo = np.array(roi["frame"]["position"]) - roi["halfExtents"]
        hi = np.array(roi["frame"]["position"]) + roi["halfExtents"]
        assert np.all(lo <= ch.box.lo + 1e-9) and np.all(hi >= ch.box.hi - 1e-9)
        for f in ch.frame_ids:
            assert np.all(cam_c[int(f[-1])] >= lo - 1e-9) and np.all(cam_c[int(f[-1])] <= hi + 1e-9)
            seen.setdefault(f, []).append(ch.id)
    assert len(seen["L2-00000"]) == 2 and len(seen["L2-00001"]) == 1  # a frame feeds every chunk it sees
    # leaves tile the grown AABB: volumes add up, samples counted once
    assert sum(len(ch.samples) for ch in chunks) == len(pos)
    vol = sum(np.prod(2 * ch.box.half_extents) for ch in chunks)
    np.testing.assert_allclose(vol, (40.0 + 2 * M - 0.5) ** 2 * 2 * M)
    assert margin_world(0.1) == 0.25 and margin_world(0.25) == 0.5 and margin_world(0.1, factor=0.5) == 0.5


def test_frame_limit_and_min_edge():
    pos = plane()
    n_cam = 40
    # camera j sees the samples of stripe j (x in [j, j+1)): 40 frames over the plane
    cam = np.floor(pos[:, 0]).astype(int)
    ids = [f"L1-{j:05d}" for j in range(n_cam)]
    cc = np.stack([np.arange(n_cam) + 0.5, np.full(n_cam, 5.0), np.full(n_cam, 20.0)], 1)
    limit = recon_frame_limit("draft")
    assert limit == 32 and recon_frame_limit("refined") == 512
    chunks = make_chunks(1, pos, np.ones(len(pos)), cam, np.arange(len(pos)), ids, cc, M, limit)
    assert len(chunks) > 1 and all(len(c.frame_ids) <= limit for c in chunks)
    # a limit below what the minimum edge (4·m = 1 m) allows: leaves stop at 1 m and say why
    tiny = make_chunks(1, pos[:64], np.ones(64), cam[:64], np.arange(64), ids, cc, M, 0)
    assert all(c.over_limit == "frames" for c in tiny)
    assert min(2 * c.box.half_extents.max() for c in tiny) >= 4 * M - 1e-9


def test_box_roi_shape():
    b = Box.from_minmax([0, 0, 0], [2, 4, 6])
    roi = b.to_roi()
    assert roi == {"frame": {"position": [1.0, 2.0, 3.0], "quaternion": [0.0, 0.0, 0.0, 1.0],
                             "coordinateSystem": "rub"}, "halfExtents": [1.0, 2.0, 3.0]}
