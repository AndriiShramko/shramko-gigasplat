"""Lead decision S4c 2: ``recon.quality: refined | draft | auto``; auto drafts a chunk with ≤ 32 frames whose level is
not the finest of its region (some of its samples are in the next level). Draft vs refined output quality is
UNVERIFIED until E2; here only the plan and the prices."""
from pathlib import Path

import numpy as np
import pytest
import yaml

from gigasplat import units
from gigasplat.examples.synthetic_canal import reduced_canal
from gigasplat.plan import pipeline
from gigasplat.plan.estimate import estimate_scene, format_estimate
from gigasplat.plan.levels import in_level
from gigasplat.scene import scene_from_dict

HERO = Path(__file__).resolve().parents[1] / "examples" / "egypt-canal" / "hero-boat.yaml"


def hero(**recon):
    d = yaml.safe_load(HERO.read_text(encoding="utf-8"))
    if recon:
        d["recon"] = recon
    return scene_from_dict(d)


@pytest.fixture(scope="module")
def auto():
    scene = hero(quality="auto")
    prep = pipeline.prepare(scene, reduced_canal(40.0))
    return scene, prep, pipeline.plan_levels(prep, prep.g_mm)


def test_quality_key():
    assert hero().recon.quality == "refined"
    assert hero(chunk_quality="draft").recon.quality == "draft"  # the spec key still works
    with pytest.raises(ValueError):
        hero(quality="best")


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_auto_drafts_small_chunks_that_a_finer_level_refines(auto):
    scene, prep, levels = auto
    g_m = units.mm_to_m(prep.g_mm)
    n_draft = 0
    for lr in levels:
        nxt = in_level(g_m, prep.g_ach_l0_m, lr.level + 1) if lr.level < len(levels) else np.zeros(len(g_m), bool)
        for ch, rq in zip(lr.chunks, lr.recon):
            want = bool(nxt[lr.cover.samples[ch.samples]].any()) and len(ch.frame_ids) <= 32
            assert (ch.quality, rq.credits_est, ch.draftable) == (("draft", 500.0, True) if want
                                                                  else ("refined", 5000.0, False))
            n_draft += want
    assert n_draft >= 1 and any(ch.quality == "refined" for lr in levels for ch in lr.chunks)
    assert all(ch.quality == "refined" for ch in levels[-1].chunks)  # the finest level is never drafted


@pytest.mark.slow  # S7b 3: default run <= 45 s
def test_estimate_prints_refined_and_auto(auto):
    scene, prep, levels = auto
    est = estimate_scene(scene, prep=prep)
    tot = est["blocks"][0]["total"]
    n_draft = sum(ch.draftable for lr in levels for ch in lr.chunks)
    assert tot["draft_auto"] == n_draft
    assert tot["credits"] == pytest.approx(tot["credits_auto"])  # the scene runs auto
    assert tot["credits_refined"] - tot["credits_auto"] == pytest.approx(4500.0 * n_draft)
    assert "Recon quality (scene: auto): refined ≥ " in format_estimate(est)
