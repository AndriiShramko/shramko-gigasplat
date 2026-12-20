"""S4b batching (spec §2 Strategies): Morton order, near-equal consecutive batches, no strategy limit exceeded,
context = posed input + nearest accepted frames, renders of level l−1 when too few were accepted."""
import numpy as np
import pytest

from gigasplat.geometry.camera import Camera, camera_id, look_at
from gigasplat.plan.batching import (INPUT_FRAME, STRATEGIES, check_strategy, make_requests, morton_codes,
                                     morton_order, split_even)


def cams(n, seed=0, level=1):
    rng = np.random.default_rng(seed)
    pos = rng.uniform(-50.0, 50.0, (n, 3))
    return [Camera.from_hfov(camera_id(level, i), level, look_at(p, p + [1.0, -0.2, 0.3]), 60.0, 1280, 720)
            for i, p in enumerate(pos)]


def accepted(n):
    ids = [INPUT_FRAME] + [camera_id(0, i) for i in range(1, n + 1)]
    centres = [np.array([-5.0, 3.0, 0.0])] + [np.array([float(i), 3.0, 0.0]) for i in range(1, n + 1)]
    return ids, centres


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("n", [1, 2, 31, 33, 65, 100, 250])
def test_limits(strategy, n):
    c = cams(n)
    ids, centres = accepted(39)
    reqs = make_requests(strategy, 1, c, ids, centres)
    sizes = [len(r.targets) for r in reqs]
    assert max(sizes) - min(sizes) <= 1  # near-equal
    got = [t["camera_id"] for r in reqs for t in r.targets]
    order = morton_order(np.stack([x.centre for x in c]), *(np.stack([x.centre for x in c]).min(0),
                                                            np.stack([x.centre for x in c]).max(0)))
    assert got == [c[i].id for i in order]  # every camera once, in Morton order, cut consecutively
    for r in reqs:
        t, k = len(r.targets), len(r.context)
        assert r.return_depth and r.level == 1
        if strategy == "anchored-batches":
            assert r.task == "atlasGenerate" and t <= 32 and k <= 11 and r.slots == t + k
            assert r.context[0] == INPUT_FRAME
        elif strategy == "long-rollout":
            assert r.task == "atlasGenerate" and t + k <= 128 and k <= 9 and r.context[0] == INPUT_FRAME
        else:
            assert r.task == "atlasChisel" and t <= 30 and k <= 8 and r.slots == 4 * t + k <= 128
            assert all(x["depth_ref"] == f"render:{x['camera_id']}" for x in r.targets)
        assert not r.price_known and r.credits_est == 40 * r.slots
        if t >= 2:
            assert len({tuple(np.round(next(x.centre for x in c if x.id == q["camera_id"]), 9))
                        for q in r.targets}) >= 2


def test_context_nearest_and_renders():
    c = cams(40, seed=1)
    ids, centres = accepted(3)  # input + 3 accepted frames: anchored needs 10 -> 7 renders in the first batch
    reqs = make_requests("anchored-batches", 2, c, ids, centres)
    first = reqs[0].context
    assert first[0] == INPUT_FRAME and set(first[1:4]) == set(ids[1:])
    assert [x for x in first if x.startswith("render:")] and len(first) == 11
    # the second batch can use frames of the first batch (accepted before it)
    second = reqs[1].context
    firsts = {t["camera_id"] for t in reqs[0].targets}
    assert sum(x in firsts for x in second) >= 7
    assert [r.id for r in reqs] == ["L2-G0000", "L2-G0001"]


def test_morton_and_split():
    assert split_even(65, 32) == [range(0, 22), range(22, 44), range(44, 65)]
    assert split_even(0, 32) == []
    codes = morton_codes([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]], [0, 0, 0], [1, 1, 1])
    top = (1 << 21) - 1
    assert codes[1] < codes[2] < codes[3] < codes[4] and codes[0] == 0
    assert int(codes[4]) == sum(1 << (3 * b + a) for b in range(21) for a in range(3)) and top > 0


def test_strategy_preflight():
    check_strategy("anchored-batches", 1280, 720)
    with pytest.raises(ValueError):
        check_strategy("anchored-batches", 720, 1280)
    with pytest.raises(ValueError):
        check_strategy("chisel-depth", 960, 720)
    with pytest.raises(ValueError):
        check_strategy("long-rollout", 960, 720)
    with pytest.raises(ValueError):
        check_strategy("fast-and-loose", 1280, 720)
