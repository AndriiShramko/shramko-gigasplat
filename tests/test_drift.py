"""gigasplat.qa.drift: the per-view colour gain and depth scale are recovered when planted on real World Labs frames
(«тест 2», web-import work/web_t2, frames 000-005) and the correction undoes them. Skips without the frames. The
synthetic solver test needs no data."""
from __future__ import annotations

import math
import os
import pathlib

import numpy as np
import pytest

from gigasplat.qa import drift, gen_checks as g

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _t2():
    for p in (os.environ.get("GIGASPLAT_T2_DIR"), ROOT / "work" / "web_t2",
              ROOT.parent / "web-import" / "work" / "web_t2"):
        if p and (pathlib.Path(p) / "cameras.json").exists():
            return pathlib.Path(p)
    return None


T2 = _t2()
needs_t2 = pytest.mark.skipif(T2 is None, reason="t2 frames (web-import work/web_t2) not on this machine")


@pytest.fixture(scope="module")
def walk():
    fr = g.load_frames(f"{T2}@0-5", 320)
    photo = fr[0].name
    return fr, photo, drift.estimate(fr, [photo])[0]


def _replant(fr, i, gain=(1.0, 1.0, 1.0), scale=1.0):
    x = fr[i].clone()
    x.rgb = np.clip(x.rgb * np.array(gain, np.float32), 0, 1)
    x.depth = x.depth * np.float32(scale)
    x.derive()
    return fr[:i] + [x] + fr[i + 1:]


@needs_t2
@pytest.mark.parametrize("gain", [(1.25, 1.25, 1.25), (0.8, 0.8, 0.8), (1.2, 1.0, 0.9)])
def test_planted_gain_is_recovered(walk, gain):
    fr, photo, base = walk
    i = 3
    est, _, _ = drift.estimate(_replant(fr, i, gain=gain), [photo])
    n = fr[i].name
    got = np.array(est[n]["gain_rgb"]) / np.array(base[n]["gain_rgb"])
    assert np.abs(got / np.array(gain) - 1).max() < 0.05, got
    assert abs(est[n]["scale"] / base[n]["scale"] - 1) < 0.02               # colour does not leak into the scale
    others = [abs(math.log(est[f.name]["gain"] / base[f.name]["gain"])) for f in fr if f.name != n]
    assert max(others) < 0.05, others                                       # and stays on the planted view


@needs_t2
@pytest.mark.parametrize("scale", [1.12, 0.88])
def test_planted_scale_is_recovered(walk, scale):
    fr, photo, base = walk
    i = 3
    est, _, _ = drift.estimate(_replant(fr, i, scale=scale), [photo])
    n = fr[i].name
    got = est[n]["scale"] / base[n]["scale"]
    assert abs(got / scale - 1) < 0.03, got
    others = [abs(math.log(est[f.name]["scale"] / base[f.name]["scale"])) for f in fr if f.name != n]
    assert max(others) < 0.03, others


@needs_t2
def test_apply_undoes_the_plant(walk):
    """A view with a planted gain and scale fails or worsens against its neighbour; corrected against the untouched
    rest it reads like the untouched view again."""
    fr, _, _ = walk
    i = 4
    bad = _replant(fr, i, gain=(1.5, 1.5, 1.5), scale=1.25)
    n = fr[i].name
    rest = [f.name for f in fr if f.name != n]
    clean0, _, _ = drift.estimate(fr, rest)
    est, _, _ = drift.estimate(bad, rest)
    fixed = drift.apply(bad[i], est[n])
    ref = drift.apply(fr[i], clean0[n])
    s = [g.check_pair(fr[3], x)[0]["scores"] for x in (ref, bad[i], fixed)]
    assert s[1]["depth_med_rel"] > s[0]["depth_med_rel"] + 0.05             # the plant is visible to the checks
    assert abs(s[2]["depth_med_rel"] - s[0]["depth_med_rel"]) < 0.02
    m = np.abs(bad[i].rgb).max(axis=2) < 0.98                               # clipped pixels cannot come back
    assert np.abs(fixed.rgb - ref.rgb)[m].mean() < 0.01
    assert bad[i].rgb.max() <= 1.0 and fixed.name == n
    assert np.allclose(fixed.R, fr[i].R) and np.allclose(fixed.p, fr[i].p)


def test_solver_ignores_a_lying_pair_and_keeps_the_photo_fixed():
    """Synthetic chain photo - v1 .. v5 with true log gains 0.1 k; one pair in ten lies by 1.0."""
    names = ["photo"] + [f"v{k}" for k in range(1, 6)]
    true = {n: 0.1 * k for k, n in enumerate(names)}
    obs = [{"a": a, "b": b, "n": 3000, "n_col": 3000, "lum": true[b] - true[a]}
           for a in names for b in names if a != b]
    for o in obs[::10]:
        o["lum"] += 1.0
    x, _, count = drift.solve(obs, names, ["photo"], "lum")
    assert x["photo"] == 0.0 and count["v1"] == 10
    assert max(abs(x[n] - true[n]) for n in names) < 0.02, x


def test_apply_rejects_a_bad_correction():
    k = {"fx": 4.0, "fy": 4.0, "cx": 4.0, "cy": 2.0, "width": 8, "height": 4}
    f = g.Frame("x", np.full((4, 8, 3), 0.5, np.float32), np.ones((4, 8), np.float32), np.ones((4, 8), np.float32), k,
                np.eye(3), np.zeros(3))
    y = drift.apply(f, {"gain_rgb": (2.0, 1.0, 0.25), "scale": 2.0})
    assert np.allclose(y.rgb[0, 0], (0.25, 0.5, 1.0)) and np.allclose(y.depth, 0.5) and np.allclose(f.depth, 1.0)
    for bad in ({"scale": 0.0}, {"gain_rgb": (1.0, float("nan"), 1.0)}):
        with pytest.raises(ValueError):
            drift.apply(f, bad)
