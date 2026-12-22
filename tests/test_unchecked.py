"""P0e: a view without a full pair is not accepted, and a one-sided pair can fail a view but not accept it.

A synthetic floor (no data needed): WIDE looks at it from 4 units up, CLOSE from 1 unit up, turned 90 degrees, at the
middle of WIDE's picture. Nearly all of CLOSE lies in WIDE, a few percent of WIDE in CLOSE: the full check (0.2 both
ways) never looked at such a pair. AWAY and PHOTO see other parts of the floor."""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "qa"))
from gigasplat.qa import gen_checks as g, plant  # noqa: E402
import request_report as rr  # noqa: E402

BOX = (0.05, 0.05, 0.95, 0.95)


def floor_view(name, pos, yaw, pitch, w=320, h=180, hfov=68.0):
    """RGBD frame of the floor y = 0 (yaw left about y from -z, pitch up; rub camera)."""
    y, p = math.radians(yaw), math.radians(pitch)
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    R, f = ry @ rx, w / 2 / math.tan(math.radians(hfov / 2))
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.stack(((xx + 0.5 - w / 2) / f, -(yy + 0.5 - h / 2) / f, -np.ones((h, w))), -1) @ R.T
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(d[..., 1] < -1e-3, -pos[1] / d[..., 1], np.nan)
    X = np.asarray(pos, float) + d * t[..., None]
    a, b = np.nan_to_num(X[..., 0]), np.nan_to_num(X[..., 2])
    rgb = np.stack([0.5 + 0.2 * np.sin(k * a + 1.7 * k * b + c) + 0.2 * np.sin(0.37 * k * b - 0.61 * k * a + 2 * c)
                    for k, c in ((0.9, 0.3), (1.3, 1.1), (0.7, 2.3))], -1)
    return g.Frame(name, rgb.astype(np.float32), t.astype(np.float32), np.isfinite(t).astype(np.float32),
                   {"fx": f, "fy": f, "cx": w / 2, "cy": h / 2, "width": w, "height": h}, R, pos)


@pytest.fixture(scope="module")
def views():
    return {"wide": floor_view("s/wide", (0, 4, 0), 0, -45), "close": floor_view("s/close", (1, 1, -4), 90, -45),
            "away": floor_view("s/away", (200, 3, 31), 200, -35), "photo": floor_view("s/photo", (-90, 5, 77), 140, -50)}


def too_far(f):
    """P0c's pushed surface: the middle of the frame farther away; the partner's points stand in front of it."""
    x = f.clone()
    plant.push_depth(x, (0.3, 0.3, 0.7, 0.7), 1.8)
    return x


def too_near(f):
    x = f.clone()
    plant.push_depth(x, BOX, 0.6)
    return x


def report(frames, earlier, photo, out, **kw):
    v = rr.build(frames, earlier, photo, out, pics=0, log=lambda *a: None, **kw)
    return v, {r["frame"].split("/")[-1]: r for r in v["frames"]}


def test_the_pair_is_one_sided_and_turned(views):
    rec, _ = g.check_pair(views["close"], views["wide"])
    assert rec["overlap_ab"] > 0.8 and rec["overlap_ba"] < 0.2 and not rec["checked"] and rec["rot_deg"] > 85, rec


def test_a_view_without_a_partner_is_unchecked(views, tmp_path):
    v, by = report([views["away"]], [views["photo"], views["wide"]], views["photo"], tmp_path)
    r = by["away"]
    assert r["checked_pairs"] == 0 and r["verdict"] == "unchecked", r
    assert not r["use_for_context"] and not r["use_for_fusion"], r
    assert v["summary"]["verdict_counts"] == {"pass": 0, "warn": 0, "unchecked": 1, "fail": 0}
    assert v["summary"]["verdict"] != "fail"                         # not a failure
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "unchecked 1" in page and "not accepted" in page
    doc = json.loads((tmp_path / "gen_checks.json").read_text(encoding="utf-8"))
    assert doc["unchecked"] == ["s/away"] and doc["frames"][0]["verdict"] == "unchecked"


def test_a_found_defect_beats_unchecked():
    assert g.frame_verdict(["n/a", "fail"], 0) == "fail"
    assert g.frame_verdict(["pass", "warn"], 0) == "unchecked"
    assert g.frame_verdict(["n/a"], 0) == "unchecked" and g.frame_verdict(["n/a"], 1) == "pass"
    assert g.frame_verdict(["pass", "warn"], 2) == "warn"


def test_one_sided_pair_does_not_accept(views, tmp_path):
    """Why: CLOSE's floor at 0.6 of its depth (40 % off) is 10 % off seen from WIDE, and no detector sees it."""
    P = views["photo"]
    for i, x in enumerate((views["close"], too_near(views["close"]))):
        _, by = report([x], [P, views["wide"]], P, tmp_path / str(i))
        r = by["close"]
        assert r["verdict"] == "unchecked" and r["checked_pairs"] == 0 and r["geometry_pairs"] == 1, r
        assert "1 one-sided without a conflict" in r["reasons"][0] and not r["use_for_context"], r


def test_defect_in_a_one_sided_pair_fails(views, tmp_path):
    P = views["photo"]
    v, by = report([too_far(views["wide"])], [P, views["close"]], P, tmp_path / "a")
    r = by["wide"]
    assert r["verdict"] == "fail" and not r["use_for_fusion"], r
    assert r["detectors"]["free_space"] == "fail" and r["detectors"]["doubled"] == "fail", r["detectors"]
    assert r["detectors"]["colour"] == "n/a" and r["detectors"]["geometry"] == "n/a", r["detectors"]
    assert "one-sided pair, turn 90 deg" in " ".join(r["reasons"]) and v["summary"]["geometry_verdict_counts"]["fail"] == 1
    # negative control: without the geometry check the same view is not failed (and still not accepted)
    _, by = report([too_far(views["wide"])], [P, views["close"]], P, tmp_path / "off", geometry=False)
    assert by["wide"]["verdict"] == "unchecked", by["wide"]


def test_turn_limit_and_overlap_floor(views):
    geo = g.load_geometry("narrow")
    assert geo and set(geo["metrics"]) == {"freespace_share", "front_share"}, geo      # no colour test
    rec, _ = g.check_pair(views["close"], too_far(views["wide"]))
    assert g.geometry_scores(rec, geo)[1] == ["s/close"]
    low = {"min_overlap": geo["min_overlap"], "metrics": {m: dict(t, max_turn_deg=60) for m, t in geo["metrics"].items()}}
    assert g.geometry_scores(rec, low) is None                       # turned 90 deg
    assert g.geometry_scores(rec, dict(geo, min_overlap=1.01)) is None
    assert g.geometry_scores(dict(rec, checked=True), geo) is None   # a full pair keeps the full check


def test_full_pairs_keep_their_verdicts(views):
    """Rule D31: the thresholds and verdicts of the pairs the full check covers do not change."""
    near = floor_view("s/near", (0.4, 3.8, 0.3), 8, -47)
    for x in (near, too_near(near)):
        on = g.run([views["wide"], x], pics=0, log=lambda *a: None)["pairs"][0]
        off = g.run([views["wide"], x], pics=0, log=lambda *a: None, geometry=False)["pairs"][0]
        assert on["checked"] and on["verdicts"] == off["verdicts"] and "geometry" not in on
    assert on["verdict"] == "fail", on["scores"]


def test_a_far_photo_does_not_judge_a_tied_view(views, tmp_path, monkeypatch):
    """Three real views agreed with 5 to 8 neighbours within 4 % and failed on the photo's reading of 0.78 from metres away."""
    monkeypatch.setattr(rr.g, "depth_scale", lambda f, photo: {"shared": 0.2, "scale": 1.28, "median_ratio": 1.28, "p95_abs_log": 0.3})
    near = floor_view("s/near", (0.3, 4, 0.2), 4, -45)
    _, by = report([near], [views["photo"], views["wide"]], views["photo"], tmp_path / "tied")
    assert by["near"]["detectors"]["scale"] == "n/a" and by["near"]["use_for_fusion"], by["near"]
    other = floor_view("s/other", (0.5, 4, 0.1), 2, -45)                       # agree only with each other: still judged
    _, by = report([near, other], [views["photo"]], views["photo"], tmp_path / "group")
    assert by["near"]["detectors"]["scale"] == by["other"]["detectors"]["scale"] == "fail", by
    _, by = report([near], [views["wide"]], views["wide"], tmp_path / "close")  # the photo sees the view well: judged
    assert by["near"]["detectors"]["scale"] == "fail", by["near"]


def test_frames_that_look_at_each_other_do_not_accept(views):
    """Above 90 deg the colour test fails 37 % of the pairs of a world without contradictions: geometry only, no acceptance."""
    a = floor_view("s/a", (0, 4, 3), 0, -60)
    for yaw, full in ((60, True), (180, False)):
        b = floor_view("s/b", (3.2, 4, 0.5) if yaw == 60 else (0, 4, -5), yaw, -60)
        rec, _ = g.check_pair(a, b)
        assert min(rec["overlap_ab"], rec["overlap_ba"]) >= 0.2 and rec["checked"] == full, (yaw, rec)
    x = b.clone()
    x.rgb = 1 - x.rgb                                           # the other side of everything has another colour
    rec = g.judge_pair(g.check_pair(a, x)[0], g.load_thresholds(), g.load_geometry())
    assert rec["verdicts"]["colour"] == "n/a" and rec["verdict"] != "fail", rec
