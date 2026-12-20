"""S4b caps loop (spec §4.5): relax the coarsest tier with level work first (G × 2), every round listed; at most
20 rounds, then refuse."""
import numpy as np
import pytest

from gigasplat.plan.relax import MAX_ROUNDS, CapsRefused, relax_caps

G_ACH = 16.0  # mm: level work while G_ach > 1.001·G


def setup():
    g = np.array([2.0] * 10 + [4.0] * 10 + [8.0] * 10)  # tiers 0, 1, 2 (G_min 2 mm)
    calls = []

    def evaluate(gm):
        calls.append(gm.copy())
        work = G_ACH > 1.001 * gm
        return gm.copy(), float(np.sum(work / gm ** 2) * 1000.0), float(np.sum(work) * 100.0)

    return g, evaluate, (lambda gm: G_ACH > 1.001 * gm), calls


def test_coarsest_tier_first():
    g, evaluate, work, calls = setup()
    # 2.5 + 0.625 + 0.156 = 3.281 k splats; relaxing tier 2 (8 -> 16 mm, no work left) gives 3.125 k
    rel = relax_caps(g, 2.0, work, evaluate, max_splats=3200)
    assert len(rel.rounds) == 1
    r = rel.rounds[0]
    assert (r["round"], r["tier"], r["samples"], r["binding"]) == (1, 2, 10, "max_splats")
    assert r["splats"] == pytest.approx(3281.25)
    np.testing.assert_array_equal(rel.g_mm, [2.0] * 10 + [4.0] * 10 + [16.0] * 10)
    assert rel.splats == pytest.approx(3125.0) and rel.binding == "max_splats"
    # next: tier 1 (4 -> 8 -> 16) before tier 0 is touched
    rel = relax_caps(g, 2.0, work, evaluate, max_splats=2600)
    assert [(r["tier"], r["samples"]) for r in rel.rounds] == [(2, 10), (1, 10), (2, 10)]
    np.testing.assert_array_equal(rel.g_mm[:10], 2.0)


def test_credits_cap_and_no_relax():
    g, evaluate, work, _ = setup()
    rel = relax_caps(g, 2.0, work, evaluate, max_credits=2000)
    assert rel.rounds[0]["binding"] == "max_credits" and rel.credits <= 2000
    rel = relax_caps(g, 2.0, work, evaluate)
    assert rel.rounds == [] and rel.binding == "none"


def test_refuse():
    g, evaluate, work, _ = setup()
    with pytest.raises(CapsRefused) as e:
        relax_caps(g, 2.0, work, lambda gm: (None, 1e9, 0.0), max_splats=1)  # work runs out first
    assert "no level work" in e.value.reason and len(e.value.rounds) == 6
    always = lambda gm: np.ones(len(gm), bool)  # noqa: E731
    with pytest.raises(CapsRefused) as e:
        relax_caps(g, 2.0, always, lambda gm: (None, 1e9, 0.0), max_splats=1)
    assert len(e.value.rounds) == MAX_ROUNDS == 20 and "after 20 rounds" in e.value.reason
