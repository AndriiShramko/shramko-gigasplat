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


@needs_t2
def test_blind_estimator_and_idle_correction_are_noticed(walk, monkeypatch):
    """Negative control: with a solver that always answers 0 and with an apply that changes nothing, the cases above fail."""
    with monkeypatch.context() as m:
        m.setattr(drift, "solve", lambda obs, names, fixed, *a, **k: ({n: 0.0 for n in names}, 0.05, {n: 9 for n in names}))
        with pytest.raises(AssertionError):
            test_planted_gain_is_recovered(walk, (1.25, 1.25, 1.25))
        with pytest.raises(AssertionError):
            test_planted_scale_is_recovered(walk, 1.12)
    with monkeypatch.context() as m:
        m.setattr(drift, "apply", lambda f, est: f.clone())
        with pytest.raises(AssertionError):
            test_apply_undoes_the_plant(walk)


# --- synthetic scene with occlusions: the ABSOLUTE scale (common to all generated views) must be right too -------------
POSTS = [(1.1 * i - 6.0 + 0.4 * (j % 2), -3.6 - 0.8 * j, 0.18) for i in range(12) for j in range(9)]


def _render(name, p, yaw_deg, w=160, h=90, f=110.0):
    """Ground, back wall and a forest of posts, textured by world position; z-depth, rub camera (looks along -z)."""
    t = math.radians(yaw_deg)
    R = np.array([[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]])
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.stack(((xx + 0.5 - w / 2) / f, -(yy + 0.5 - h / 2) / f, -np.ones((h, w))), -1) @ R.T
    p = np.asarray(p, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(d[..., 1] < 0, -p[1] / d[..., 1], np.inf)                     # ground y = 0
        wall = (-14.0 - p[2]) / d[..., 2]
        z = np.minimum(z, np.where(wall > 0, wall, np.inf))
        for cx, cz, r in POSTS:
            a = d[..., 0] ** 2 + d[..., 2] ** 2
            b = (p[0] - cx) * d[..., 0] + (p[2] - cz) * d[..., 2]
            disc = b * b - a * ((p[0] - cx) ** 2 + (p[2] - cz) ** 2 - r * r)
            hit = (-b - np.sqrt(np.maximum(disc, 0))) / a
            z = np.where((disc > 0) & (hit > 0) & (hit < z), hit, z)
    z = np.minimum(z, 60.0)
    X = p + d * z[..., None]
    # every generated view misplaces its surfaces a little, in its own smooth pattern (photo: exact)
    s = sum(map(ord, name))
    if name != "photo":
        z = z * np.exp(0.04 * np.sin(xx / 11.0 + s) * np.cos(yy / 9.0 + 2.0 * s))
    rgb = np.stack([0.45 + 0.25 * np.sin(1.7 * X[..., 0] + k) * np.cos(1.3 * X[..., 2] - k + X[..., 1]) for k in range(3)], -1)
    k = {"fx": f, "fy": f, "cx": w / 2, "cy": h / 2, "width": w, "height": h}
    return g.Frame(name, rgb.astype(np.float32), z.astype(np.float32), np.ones((h, w), np.float32), k, R, p)


SYN = [("photo", (0, 1.6, 0), 0), ("v1", (0.4, 1.6, -0.8), 8), ("v2", (-0.5, 1.5, -1.6), -10), ("v3", (0.9, 1.7, -2.2), 15),
       ("v4", (-1.0, 1.4, -0.6), -20), ("v5", (0.0, 1.8, -3.0), 0)]


def _common_scale(planted):
    fr = [_render(*s) for s in SYN]
    fr = [f if f.name == "photo" else drift.apply(f, {"scale": 1 / planted, "gain_rgb": (1 / 1.1,) * 3}) for f in fr]
    est, _, _ = drift.estimate(fr, ["photo"])
    return [est[f.name]["scale"] / planted for f in fr[1:]], [est[f.name]["gain"] / 1.1 for f in fr[1:]]


@pytest.mark.parametrize("planted", [1.0, 1.06])
def test_common_scale_of_all_views_is_recovered_among_occlusions(planted):
    s, gain = _common_scale(planted)
    assert max(abs(x - 1) for x in s) < 0.015, s
    assert max(abs(x - 1) for x in gain) < 0.03, gain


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


def test_tied_keeps_only_well_seen_corrections():
    e = {"gain": 1.9, "gain_rgb": [1.9] * 3, "scale": 1.1, "pairs": 20, "pairs_colour": 20, "sd_log_gain": 0.02, "sd_log_scale": 0.01}
    got = drift.tied({"good": e, "few": dict(e, pairs_colour=3), "loose": dict(e, sd_log_gain=0.3, sd_log_scale=0.2)})
    assert got["good"] == e
    assert got["few"]["gain_rgb"] == [1.0] * 3 and got["few"]["scale"] == 1.1
    assert got["loose"]["gain"] == 1.0 and got["loose"]["scale"] == 1.0 and e["gain"] == 1.9


def test_apply_rejects_a_bad_correction():
    k = {"fx": 4.0, "fy": 4.0, "cx": 4.0, "cy": 2.0, "width": 8, "height": 4}
    f = g.Frame("x", np.full((4, 8, 3), 0.5, np.float32), np.ones((4, 8), np.float32), np.ones((4, 8), np.float32), k,
                np.eye(3), np.zeros(3))
    y = drift.apply(f, {"gain_rgb": (2.0, 1.0, 0.25), "scale": 2.0})
    assert np.allclose(y.rgb[0, 0], (0.25, 0.5, 1.0)) and np.allclose(y.depth, 0.5) and np.allclose(f.depth, 1.0)
    for bad in ({"scale": 0.0}, {"gain_rgb": (1.0, float("nan"), 1.0)}):
        with pytest.raises(ValueError):
            drift.apply(f, bad)
