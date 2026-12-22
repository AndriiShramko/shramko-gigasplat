"""gen_checks on real World Labs frames («тест 2», web-import work/web_t2, frames 004-006) with planted defects:
each detector fires (fail) on its defect and stays quiet (pass) on the untouched pair. Thresholds: the calibrated
narrow profile in gigasplat/qa/gen_thresholds.json. Skips when the frames are not on this machine.

Negative control inside the suite: with one detector disabled (monkeypatched to report nothing), the case of its
planted defect must fail. L1 (multi-view support) and L2 (depth scale vs the photo) are checked on planted frames."""
from __future__ import annotations

import math
import os
import pathlib

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _t2():
    for p in (os.environ.get("GIGASPLAT_T2_DIR"), ROOT / "work" / "web_t2",
              ROOT.parent / "web-import" / "work" / "web_t2"):
        if p and (pathlib.Path(p) / "cameras.json").exists():
            return pathlib.Path(p)
    return None


T2 = _t2()
pytestmark = pytest.mark.skipif(T2 is None, reason="t2 frames (web-import work/web_t2) not on this machine")


@pytest.fixture(scope="module")
def env():
    from gigasplat.qa import gen_checks as g
    fr = g.load_frames(f"{T2}@4,5,6", 320)
    return g, fr, g.load_thresholds(None, "narrow")


def _verdict(g, th, rec, det):
    return g.verdicts(rec["scores"], th, rec["checked"])[det]


# --- planted cases (each asserts that its detector fails) ----------------------------------------------------------
def case_pasted_object(env):
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    m = plant.paste_object(x, (0.42, 0.35, 0.58, 0.6), depth_factor=0.5)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "new_object") == "fail", rec["scores"]
    hits = [r for r in rec["regions"] if r["kind"] == "new_object" and r["frame"] == x.name
            and m.ravel()[r["_idx"]].mean() > 0.5]
    assert hits, [(r["kind"], r["frame"], r["px"]) for r in rec["regions"]]


def case_pushed_surface(env):
    """A surface ellipse over the centre half of 005 (box 0.25..0.75) put 1.5 x farther. The first case (box 0.3..0.7,
    ~12.6 % of the frame) reached free-space warn only (0.1265 < fail 0.1369); this size reads 0.195 -> fail with the
    thresholds unchanged, so the clean pairs gain no fail."""
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    plant.push_depth(x, (0.25, 0.25, 0.75, 0.75), 1.5)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "doubled") == "fail", rec["scores"]
    assert _verdict(g, th, rec, "free_space") == "fail", rec["scores"]
    # frame 004 sees the surface where 005 now puts it 1.5 x farther: 004's pixels are in front (rel < 0)
    assert any(r["kind"] == "doubled" and r["frame"] == f4.name and r["median_rel_depth"] < 0 for r in rec["regions"])


def case_copy(env):
    from gigasplat.qa import plant
    g, (f4, _, f6), th = env
    x = f6.clone()
    plant.copy_content(x, f4)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "copy") == "fail", (rec["scores"], rec["ncc_direct"], rec["ncc_warp"])


def case_turned(env):
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    plant.turn(x, 30.0)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "geometry") == "fail", rec["scores"]
    assert _verdict(g, th, rec, "colour") == "fail", rec["scores"]


def test_untouched_pairs_pass(env):
    g, (f4, f5, f6), th = env
    rec, _ = g.check_pair(f4, f5)
    assert rec["checked"]
    v = g.verdicts(rec["scores"], th, True)
    assert all(x == "pass" for x in v.values()), (v, rec["scores"])
    rec46, _ = g.check_pair(f4, f6)
    assert _verdict(g, th, rec46, "copy") == "pass"


def test_pasted_object_is_a_new_object(env):
    case_pasted_object(env)


def test_pushed_surface_is_doubled(env):
    case_pushed_surface(env)


def test_copy_of_context_frame_at_another_pose(env):
    case_copy(env)


def test_turned_camera_breaks_geometry_and_colour(env):
    case_turned(env)


# --- negative control: a disabled detector misses its planted defect ----------------------------------------------
def _disable(monkeypatch, g, det):
    if det == "copy":
        monkeypatch.setattr(g, "_ncc", lambda a, b: 0.0)
        return
    orig = g.check_direction

    def blind(src, ref, keep_maps=False):
        res, regs, maps = orig(src, ref, keep_maps)
        for m in g.DETECTORS[det]:
            if res.get(m) is not None:
                res[m] = 1.0 if m == "ssim" else 0.0
        return res, [r for r in regs if r["kind"] != det], maps

    monkeypatch.setattr(g, "check_direction", blind)


@pytest.mark.parametrize("det,case", [("new_object", case_pasted_object), ("doubled", case_pushed_surface),
                                      ("free_space", case_pushed_surface), ("copy", case_copy),
                                      ("geometry", case_turned), ("colour", case_turned)])
def test_disabled_detector_misses_its_defect(env, monkeypatch, det, case):
    _disable(monkeypatch, env[0], det)
    with pytest.raises(AssertionError):
        case(env)


# --- L2 depth scale, L1 multi-view support ---------------------------------------------------------------------------
def test_depth_scale_finds_a_scaled_frame(env):
    g, (f4, f5, _), _ = env
    clean = g.depth_scale(f5, f4)
    assert abs(math.log(clean["scale"])) < 0.05, clean
    x = f5.clone()
    x.depth *= 1.5
    x.derive()
    sc = g.depth_scale(x, f4)
    assert sc["shared"] > 0.5 and abs(math.log(sc["scale"])) > 0.22, sc   # request_report's fail level


def test_multiview_support_drops_for_a_turned_frame(env):
    from gigasplat.qa import plant
    g, (f4, f5, f6), _ = env
    x = f5.clone("web_t2/005_turned")
    plant.turn(x, 30.0)
    res = g.run([f4, f5, f6, x], pics=0, log=lambda *a: None)
    sup = {r["frame"]: r["multiview"]["16px_10pct"]["ge2"] for r in res["frames"]}
    assert sup[x.name] < 0.15 < sup[f5.name], sup
    assert res["frames"][1]["multiview"]["ref_1px_1pct"]["ge2"] < sup[f5.name]


def test_regions_are_connected_components():
    from gigasplat.qa import gen_checks as g
    m = np.zeros((10, 12), bool)
    m[1:4, 1:4] = True
    m[6:9, 7:11] = True
    m[0, 11] = True
    regs = g.regions(m, 2)
    assert sorted(len(r) for r in regs) == [9, 12]
