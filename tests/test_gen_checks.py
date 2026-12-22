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


# --- noise filters (P0c): far / sky layer, angle cap; the report page -------------------------------------------------
def _med(f):
    return float(np.median(f.depth[f.valid]))


def _sky(f, depth, q=90):
    """f with its far pixels (deeper than its own p``q`` depth: background, haze) moved to one far layer at ``depth``
    (generated sky depth follows the camera). A band of image rows does not work: content crosses the band's edge
    between frames and reads as a real free-space violation."""
    x = f.clone()
    m = x.valid & (x.depth > np.percentile(x.depth[x.valid], q))
    x.depth[m] = depth
    x.derive()
    return x, m


def test_far_layer_is_left_out_of_free_space(env, monkeypatch):
    """Sky that follows the camera: the far 10 % of 004 at 20 x 004's median depth, of 005 at 40 x. 004's far layer
    lies in front of 005's (rel -0.5): free space and doubled fail without the far limit, pass with it."""
    g, (f4, f5, _), th = env
    (a, _), (b, _) = _sky(f4, 20.0 * _med(f4)), _sky(f5, 40.0 * _med(f4))
    on, _ = g.check_pair(a, b)                                  # default: far_k on
    assert on["checked"], on
    for det in ("free_space", "doubled", "new_object"):
        assert _verdict(g, th, on, det) == "pass", (det, on["scores"])
    monkeypatch.setitem(g.PIX, "far_k", None)
    off, _ = g.check_pair(a, b)
    assert _verdict(g, th, off, "free_space") == "fail", off["scores"]
    assert _verdict(g, th, off, "doubled") == "fail", off["scores"]


def test_far_limit_keeps_a_near_object_in_front_of_the_sky(env):
    """The limit is on the source pixel's depth: an object pasted at 2 x the median depth over 005's far layer (where
    004 sees its own far layer) is still tested and flagged as a region in front of what 004 sees (a guard against a
    limit on the other frame's depth; passes on the code before the filter too). Its kind is doubled here: the paste's
    colours differ from 004's haze by less than col_thr."""
    from gigasplat.qa import plant
    g, (f4, f5, _), th = env
    (a, _), (b, far) = _sky(f4, 20.0 * _med(f4)), _sky(f5, 40.0 * _med(f4))
    boxes = [(x0, y0, x0 + 0.16, y0 + 0.25) for x0 in np.arange(0.2, 0.66, 0.04) for y0 in np.arange(0.02, 0.5, 0.04)]
    box = max(boxes, key=lambda bx: (plant._ellipse(b, bx) & far).mean() / plant._ellipse(b, bx).mean())
    e = plant._ellipse(b, box)
    assert (e & far).sum() > 0.5 * e.sum(), box                # the paste goes mostly over the far layer
    m = plant.paste_object(b, box, depth_factor=2.0 * _med(f4) / float(np.median(b.depth[e & b.valid])))
    rec, _ = g.check_pair(a, b)
    hits = [r for r in rec["regions"] if r["frame"] == b.name and m.ravel()[r["_idx"]].mean() > 0.5]
    assert hits and hits[0]["median_rel_depth"] < -0.5, [(r["frame"], r["kind"], r["px"]) for r in rec["regions"]]
    assert sum(r["px"] for r in hits) > 0.5 * m.sum(), (hits[0]["px"], int(m.sum()))


def test_in_cone_on_a_144_degree_frame(monkeypatch):
    import types
    from gigasplat.qa import gen_checks as g
    fx = 160 / math.tan(math.radians(72))                      # 320 px wide, HFOV 144 deg
    f = types.SimpleNamespace(k={"fx": fx, "fy": fx, "cx": 160.0, "cy": 90.0})
    xs, ys = np.array([159, 249, 250, 319]), np.full(4, 89)      # 60 deg off-axis at x + 0.5 = 160 + fx tan 60 = 250.05
    monkeypatch.setitem(g.PIX, "max_axis_deg", 60.0)
    assert g.in_cone(f, xs, ys).tolist() == [True, True, False, False]
    monkeypatch.setitem(g.PIX, "max_axis_deg", None)
    assert g.in_cone(f, xs, ys).all()


def test_angle_cap_leaves_off_axis_pixels_untested(env, monkeypatch):
    """With a cap every tested pixel lies inside the cone of both frames (20 deg here: t2's 68 deg frames reach only
    38 deg in the corners, so the wide-frame cap never bites on them)."""
    g, (f4, f5, _), _ = env
    monkeypatch.setitem(g.PIX, "max_axis_deg", 20.0)
    res, _, maps = g.check_direction(f4, f5, keep_maps=True)
    ys, xs = np.nonzero(np.isfinite(maps["rel"]))
    assert len(xs) > 500 and g.in_cone(f4, xs, ys).all()
    monkeypatch.setitem(g.PIX, "max_axis_deg", None)
    res0, _, maps0 = g.check_direction(f4, f5, keep_maps=True)
    ys0, xs0 = np.nonzero(np.isfinite(maps0["rel"]))
    monkeypatch.setitem(g.PIX, "max_axis_deg", 20.0)
    assert not g.in_cone(f4, xs0, ys0).all() and res0["n"] > res["n"]


MX = ROOT.parent / "web-import" / "work" / "web"


@pytest.mark.skipif(not (MX / "cameras.json").exists(), reason="mexica frames (web-import work/web) not here")
def test_wide_border_noise_pair_is_not_doubled_fail(monkeypatch):
    """Mexica 008 x 051 (144 deg): the review found its doubled 7.4 % mostly noise on the frame border. With the
    angle cap the pair no longer fails doubled; without it the doubled share is larger."""
    from gigasplat.qa import gen_checks as g
    a, b = g.load_frames(f"{MX}@8,51", 320)
    th = g.load_thresholds(None, "wide")
    on, _ = g.check_pair(a, b)
    assert _verdict(g, th, on, "doubled") != "fail", on["scores"]
    monkeypatch.setitem(g.PIX, "max_axis_deg", None)
    off, _ = g.check_pair(a, b)
    assert off["scores"]["doubled_share"] > on["scores"]["doubled_share"], (off["scores"], on["scores"])


def test_report_page_is_self_contained(env, tmp_path):
    """report.html opens from disk and travels alone: pictures inlined as data URIs, no external URL, no path."""
    import importlib.util
    import re
    spec = importlib.util.spec_from_file_location("request_report", ROOT / "scripts" / "qa" / "request_report.py")
    rr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rr)
    g, (f4, f5, f6), _ = env
    rr.build([f5, f6], [f4], f4, tmp_path, pics=2, log=lambda *a: None)
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    srcs = re.findall(r"""src=['"]([^'"]*)['"]""", page)
    assert srcs and all(s.startswith("data:image/png;base64,") for s in srcs), [s[:40] for s in srcs]
    assert not re.search(r"https?://|file:|[A-Za-z]:[\\/]", re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "",
                                                                    page)), "external URL or absolute path in page"


def test_regions_are_connected_components():
    from gigasplat.qa import gen_checks as g
    m = np.zeros((10, 12), bool)
    m[1:4, 1:4] = True
    m[6:9, 7:11] = True
    m[0, 11] = True
    regs = g.regions(m, 2)
    assert sorted(len(r) for r in regs) == [9, 12]
