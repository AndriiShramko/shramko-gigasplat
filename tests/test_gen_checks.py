"""gen_checks on real World Labs frames («тест 2», web-import work/web_t2, frames 004-006) with planted defects:
each detector fires (fail) on its defect and stays quiet (pass) on the untouched pair. Thresholds: the calibrated
narrow profile in gigasplat/qa/gen_thresholds.json. Skips when the frames are not on this machine."""
from __future__ import annotations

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


def test_untouched_pairs_pass(env):
    g, (f4, f5, f6), th = env
    rec, _ = g.check_pair(f4, f5)
    assert rec["checked"]
    v = g.verdicts(rec["scores"], th, True)
    assert all(x == "pass" for x in v.values()), (v, rec["scores"])
    rec46, _ = g.check_pair(f4, f6)
    assert _verdict(g, th, rec46, "copy") == "pass"


def test_pasted_object_is_a_new_object(env):
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    m = plant.paste_object(x, (0.42, 0.35, 0.58, 0.6), depth_factor=0.5)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "new_object") == "fail", rec["scores"]
    hits = [r for r in rec["regions"] if r["kind"] == "new_object" and r["frame"] == x.name
            and m.ravel()[r["_idx"]].mean() > 0.5]
    assert hits, [(r["kind"], r["frame"], r["px"]) for r in rec["regions"]]


def test_pushed_surface_is_doubled(env):
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    plant.push_depth(x, (0.3, 0.3, 0.7, 0.7), 1.5)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "doubled") == "fail", rec["scores"]
    # the raw free-space share is noisier than its regions on t2 (17 clean pairs: warn 0.124, fail 0.137)
    assert _verdict(g, th, rec, "free_space") in ("warn", "fail"), rec["scores"]
    # frame 004 sees the surface where 005 now puts it 1.5 x farther: 004's pixels are in front (rel < 0)
    assert any(r["kind"] == "doubled" and r["frame"] == f4.name and r["median_rel_depth"] < 0 for r in rec["regions"])


def test_copy_of_context_frame_at_another_pose(env):
    from gigasplat.qa import plant
    g, (f4, _, f6), th = env
    x = f6.clone()
    plant.copy_content(x, f4)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "copy") == "fail", (rec["scores"], rec["ncc_direct"], rec["ncc_warp"])


def test_turned_camera_breaks_geometry_and_colour(env):
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    x = f5.clone()
    plant.turn(x, 30.0)
    rec, _ = g.check_pair(f4, x)
    assert _verdict(g, th, rec, "geometry") == "fail", rec["scores"]
    assert _verdict(g, th, rec, "colour") == "fail", rec["scores"]


def test_regions_are_connected_components():
    from gigasplat.qa import gen_checks as g
    m = np.zeros((10, 12), bool)
    m[1:4, 1:4] = True
    m[6:9, 7:11] = True
    m[0, 11] = True
    regs = g.regions(m, 2)
    assert sorted(len(r) for r in regs) == [9, 12]
