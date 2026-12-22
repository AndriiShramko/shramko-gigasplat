"""S4b estimate (spec §4.5, §6): single-request prices, the table identities, a generate scene without L0, and a
snapshot of the three Egypt scenes (each also checked against its §4.2 hand value).

Refresh the snapshots after an intended change with ``GIGASPLAT_UPDATE_SNAPSHOTS=1``."""
import math
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from gigasplat.detail.field import DetailField
from gigasplat.examples.synthetic_canal import reduced_canal
from gigasplat.jobs.prices import quote
from gigasplat.plan.batching import Request, price_request
from gigasplat.plan.chunks import split_threshold
from gigasplat.plan.estimate import estimate_scene, format_estimate, usd
from gigasplat.scene import load_scene, scene_from_dict

ROOT = Path(__file__).resolve().parents[1]
SNAP = Path(__file__).parent / "snapshots"
HAND = {"hero-boat": ((24.0, 0.6, -1.0), 2.000), "canal-ride": ((150.0, 2.0, 10.0), 12.035),
        "drone": ((100.0, 4.0, 20.0), 13.500)}
SMALL_X = 40.0  # the default-run snapshots plan the canal cut to x < 40 m; the full canal is marked slow
CONTEXT = {"anchored-batches": (1, 11), "long-rollout": (1, 9), "chisel-depth": (4, 8)}  # slots per target, context


def targets(n, level=1):
    return [{"camera_id": f"L{level}-{i:05d}"} for i in range(n)]


def test_request_prices():
    r = price_request(Request("L1-R0000", "posedImages2Splats", 1, targets=targets(40)))
    assert (r.credits_est, r.price_known, r.slots) == (5000.0, True, 0)
    r = price_request(Request("L0-R0000", "posedImages2Splats", 0, targets=targets(20, 0)), refine=False)
    assert r.credits_est == 500.0
    g = price_request(Request("L1-G0000", "atlasGenerate", 1, targets=targets(10)))
    assert (g.credits_est, g.price_known, g.slots) == (112.0, True, 10)  # 40 + 8·9
    g = price_request(Request("L1-G0001", "atlasGenerate", 1, targets=targets(32), context=["L0-00000"],
                              return_depth=True))
    assert (g.slots, g.credits_est, g.price_known, g.slots_unverified) == (33, 1320.0, False, True)
    assert quote("atlasGenerate", backend="atlas", targets=32, slots=33, return_depth=True).display() == "≥ 1320"
    c = price_request(Request("L1-G0002", "atlasChisel", 1, targets=targets(30), context=["a"] * 8, return_depth=True))
    assert (c.slots, c.credits_est, c.price_known) == (128, 5120.0, False)
    assert usd(1000.0) == 1.0 and usd(221_380.0) == pytest.approx(221.38)


def test_generate_without_l0(tmp_path):
    Image.new("RGB", (16, 9)).save(tmp_path / "in.png")
    scene = scene_from_dict({"name": "t", "project": "p", "preset": "hero-object", "inputs": {"image": "in.png"}},
                            base_dir=tmp_path)
    est = estimate_scene(scene)
    assert est["levels_need_l0"]
    rows = est["blocks"][0]["rows"]
    assert [r["level"] for r in rows] == [0] and rows[0]["cameras"] == 39  # upper bound: every L0 camera
    assert "levels need L0" in format_estimate(est)


def egypt_scene(name):
    return load_scene(ROOT / "examples" / "egypt-canal" / f"{name}.yaml")


@pytest.fixture(scope="module", params=sorted(HAND))
def egypt(request):
    """Full canal (slow: 13–45 s per scene)."""
    scene = egypt_scene(request.param)
    return scene, estimate_scene(scene, "all"), f"estimate_{scene.name}.txt"


@pytest.fixture(scope="module", params=[n if n == "hero-boat" else pytest.param(n, marks=pytest.mark.slow)
                                        for n in sorted(HAND)])  # S7b 3: hero-boat in the default run
def egypt_small(request):
    """The canal cut to x < 40 m (default run): same scenes, same code paths, a few seconds each."""
    scene = egypt_scene(request.param)
    return scene, estimate_scene(scene, "all", splats=reduced_canal(SMALL_X)), f"estimate_{scene.name}_x40.txt"


@pytest.mark.parametrize("name", sorted(HAND))
def test_hand_value(name):
    point, gsd = HAND[name]
    assert DetailField.from_scene(egypt_scene(name)).eval(np.array([point]))[0] == pytest.approx(gsd, abs=0.001)


def test_identities_small(egypt_small):
    check_identities(*egypt_small[:2])


@pytest.mark.slow
def test_identities(egypt):
    check_identities(*egypt[:2])


def check_identities(scene, est):
    assert [b["strategy"] for b in est["blocks"]] == ["anchored-batches", "long-rollout", "chisel-depth"]
    for b in est["blocks"]:
        per_target, ctx = CONTEXT[b["strategy"]]
        rows, tot = b["rows"], b["total"]
        assert rows[0]["level"] == 0 and len(rows) >= 2
        for r in rows + [tot]:
            assert r["usd"] == pytest.approx(r["credits"] / 1000.0)
        for r in rows[1:]:
            gen = r["requests"] - r["chunks"]
            assert r["slots"] == per_target * r["cameras"] + ctx * gen
            assert r["credits"] == pytest.approx(40 * r["slots"] + 5000 * r["chunks"])  # unknown 40/slot, refined
            assert r["cloud_ceiling"] == 2_000_000 * r["chunks"] and not r["price_known"]
            # lead S4c: kd chunks: at most ceil(E / (0.8 · cap · roi_share)) × 1.3, frames within the refined limit
            assert r["chunks"] <= math.ceil(r["splats"] / split_threshold()) * 1.3 and r["max_frames"] <= 512
        assert tot["credits"] == pytest.approx(sum(r["credits"] for r in rows))
        assert tot["cameras"] == sum(r["cameras"] for r in rows)
    assert est["blocks"][0]["rows"][1]["cameras"] == est["blocks"][2]["rows"][1]["cameras"]  # one cover


def test_snapshot_small(egypt_small):
    check_snapshot(*egypt_small)


@pytest.mark.slow
def test_snapshot(egypt):
    check_snapshot(*egypt)


def check_snapshot(scene, est, name):
    text = format_estimate(est) + "\n"
    path = SNAP / name
    if os.environ.get("GIGASPLAT_UPDATE_SNAPSHOTS") == "1":
        SNAP.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        pytest.skip(f"snapshot written: {path.name}")
    assert text == path.read_text(encoding="utf-8")


def test_generate_requests_listed_and_limit_flagged(tmp_path):
    """E1: the L0 block of a generate scene request by request, in sending order; the upper-bound draft recon (40
    frames) breaks the documented 2-32 frame limit and is flagged before anything is paid; refined is within 2-512."""
    Image.new("RGB", (16, 9)).save(tmp_path / "in.png")
    base = {"name": "t", "project": "p", "preset": "hero-object", "inputs": {"image": "in.png"}}
    draft = estimate_scene(scene_from_dict(dict(base, l0={"source": "generate", "quality": "draft"}),
                                           base_dir=tmp_path))
    reqs = draft["blocks"][0]["requests"]
    assert [(r["id"], r["task"]) for r in reqs] == [
        ("L0-I0000", "images2PosedRGBD"), ("L0-P0000", "atlasComposePrompt"), ("L0-G0000", "atlasGenerate"),
        ("L0-G0001", "atlasGenerate"), ("L0-R0000", "posedImages2Splats")]
    assert [r["targets"] for r in reqs] == [1, 1, 20, 19, 40] and [r["context"] for r in reqs[2:4]] == [1, 11]
    assert sum(r["credits"] for r in reqs) == pytest.approx(draft["blocks"][0]["total"]["credits"]) == 2620.0
    assert [r["limit"] for r in reqs[:4]] == ["", "", "", ""]
    assert reqs[4]["quality"] == "draft" and reqs[4]["limit"] == "draft takes 2-32 frames, this has 40"
    text = format_estimate(draft, requests=True)
    assert "OVER: draft takes 2-32 frames" in text and "LIMIT L0-R0000" in text and "L0-G0001" in text
    assert "LIMIT L0-R0000" in format_estimate(draft)  # the warning prints without --requests too
    refined = estimate_scene(scene_from_dict(dict(base, l0={"source": "generate", "quality": "refined"}),
                                             base_dir=tmp_path))
    r = refined["blocks"][0]["requests"][-1]
    assert (r["quality"], r["limit"], r["credits"]) == ("refined", "", 5000.0)
    assert "LIMIT" not in format_estimate(refined, requests=True)


def test_cli_estimate_requests(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from gigasplat.cli import app
    Image.new("RGB", (16, 9)).save(tmp_path / "in.png")
    monkeypatch.setenv("GIGASPLAT_E1_IMAGE", str(tmp_path / "in.png"))
    res = CliRunner().invoke(app, ["estimate", str(ROOT / "examples" / "egypt-real" / "hero-boat.yaml"),
                                   "--requests"])
    assert res.exit_code == 0, res.output
    assert "Requests in sending order (5):" in res.output and "L0-I0000  images2PosedRGBD" in res.output
