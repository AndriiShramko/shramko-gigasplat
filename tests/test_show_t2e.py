"""SH-T2e: the paid draft splat (World Labs, rub world of his walk) lands in the t2 window frame like his own world.

The window draws his web_t2 points in the planner frame (identity matrix); the pilot sent the planner's cameras to
World Labs through plan_to_rub = inverse(frame_fix @ ply_to_tree_frame). ``t2_draft.rub_to_window`` must be that 3 x 3:
then the draft rendered through his camera 000 lines up with his 000.jpg (gradient NCC at shift 0, the SH-T2d measure),
and the request-1 cameras turned by it are his tree_his cameras. ``ewa_render`` must alpha-blend front to back.
Old code (c3c4a96): no draft import at all.
"""
import math
import pathlib
import sys

import numpy as np
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_draft  # noqa: E402

need = pytest.mark.skipif(not (t2_draft.SPZ.is_file() and (t2_draft.WEB_T2 / "tree_his.json").is_file()),
                          reason="paid draft or web_t2 not on this machine")


def _rz(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


@need
def test_draft_lines_up_with_his_000(tmp_path):
    G = t2_draft.load_draft()
    good = t2_draft.ncc_000(G, tmp_path, k=4, name="good")
    assert good["shift_px"] == [0, 0]
    assert good["grad_ncc_at_0"] >= 0.45, good
    # the same draft 4 deg off about the vertical through his 000 (a frame slip much smaller than the 36 deg of SH-T3w)
    c = np.asarray(t2_draft.his_cameras()[0]["c2w"])[:3, 3]
    Rz = _rz(4.0)
    bad = dict(G, pos=(G["pos"] - c) @ Rz.T + c, rot=Rz @ G["rot"])
    off = t2_draft.ncc_000(bad, tmp_path, k=4, name="off")
    print("NCC", good["grad_ncc_at_0"], "4deg", off["grad_ncc_at_0"])
    assert off["grad_ncc_at_0"] < 0.6 * good["grad_ncc_at_0"], (good, off)


@need
def test_rub_cameras_turned_into_the_window_are_his_cameras():
    import json

    M = t2_draft.rub_to_window()
    assert abs(np.linalg.det(M) - 1.0) < 1e-6
    cams = json.loads((t2_draft.WEB_T2 / "cameras.json").read_text(encoding="utf-8"))["frames"]
    his = t2_draft.his_cameras()
    for i in range(len(his)):
        a = t2_draft.rub_c2w(cams[i]["camera"]["extrinsics"], M)
        assert np.abs(a - np.asarray(his[i]["c2w"])).max() < 1e-3


def test_ewa_blends_front_to_back():
    intr = dict(fx=100.0, fy=100.0, cx=32.5, cy=32.5, width=64, height=64)   # pixel (32, 32) centre on the axis
    c2w = np.eye(4)                                     # rub camera at the origin looking down -Z

    def scene(z_red, z_blue):
        return dict(pos=np.array([[0.0, 0.0, -z_red], [0.0, 0.0, -z_blue]]), rot=np.stack([np.eye(3)] * 2),
                    scale=np.full((2, 3), 0.05), rgb=np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]),
                    opacity=np.array([0.9, 0.9]))

    rgb, acc, depth = t2_draft.ewa_render(scene(2.0, 3.0), c2w, intr)
    px = rgb[32, 32]
    assert px[0] == pytest.approx(0.9, abs=0.02) and px[2] == pytest.approx(0.1 * 0.9, abs=0.02)
    assert acc[32, 32] == pytest.approx(0.99, abs=0.01)
    assert depth[32, 32] == pytest.approx((0.9 * 2.0 + 0.09 * 3.0) / 0.99, abs=0.02)
    rgb, _, _ = t2_draft.ewa_render(scene(3.0, 2.0), c2w, intr)
    assert rgb[32, 32, 2] == pytest.approx(0.9, abs=0.02) and rgb[32, 32, 0] < 0.1
    assert acc[0, 0] < 0.01                              # the footprint ends: no splat covers the corner
