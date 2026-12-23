"""SH-T2g: the bought request 2 in the t2 window.

«запрос 2 · виды» has the cameras of verdict.json per verdict (read from the frame colour the viewer sees), «запрос 2 ·
точки» has points only from accepted views: the per-point view tags name no failed view, and a sample of the mesh lies
on the depth map of the view it names (so the tags are true). Built in background Blender on a copy of the window file
before SH-T2g, and dumped from the window's saved t2.blend. A point file made from all 28 views must be refused.
"""
import json
import pathlib
import shutil
import subprocess
import sys

import numpy as np
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_req2 as r2  # noqa: E402
from gigasplat.blender.run import find_blender  # noqa: E402

SCRIPT = HERE / "t2_req2_blend.py"
BEFORE = r2.OUT / "old_world" / "t2_before_t2g.blend"
WINDOW = r2.ROOT / "work" / "show" / "t2" / "old_world" / "t2_before_l2.blend"      # the window as T2f-T2i left it; L2 shows one batch only
need = pytest.mark.skipif(not (r2.P2 / "verdict.json").exists() or not BEFORE.exists() or not r2.NPZ.exists()
                          or find_blender() is None, reason="request 2, its prep, the window copy or Blender missing")


def raw_verdicts():
    return {v["name"]: v["verdict"] for v in json.loads((r2.P2 / "verdict.json").read_text(encoding="utf-8"))["views"]}


def blender_dump(blend, tmp_path, build, npz=r2.NPZ, runs=1):
    out, work = tmp_path / "dump.json", tmp_path / "t2.blend"
    shutil.copy2(blend, work)
    expr = (f"import runpy; [runpy.run_path({str(SCRIPT)!r}, init_globals=dict(SAVE=False, BUILD={build}, "
            f"OUT_JSON={str(out)!r}, POINTS_NPZ={str(npz)!r})) for _ in range({runs})]")
    out.unlink(missing_ok=True)
    r = subprocess.run([str(find_blender()), "-b", str(work), "--python-expr", expr], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=400)
    assert out.exists() and "Traceback" not in r.stdout + r.stderr, (r.stdout[-1500:], r.stderr[-1500:])
    return json.loads(out.read_text(encoding="utf-8"))


def off_depth(sample):
    """Share of sampled mesh points that are NOT on the depth map of the view they name."""
    views = {v["name"]: v for v in r2.bought_views()}
    bad = 0
    for name in {s[0] for s in sample}:
        v = views[name]
        z, ok = r2.confident_depth(v)
        i, M = v["intr"], np.asarray(v["c2w"])
        q = (np.asarray([s[1:] for s in sample if s[0] == name]) - M[:3, 3]) @ M[:3, :3]
        d = -q[:, 2]
        c = np.floor(q[:, 0] / d * i["fx"] + i["cx"]).astype(int).clip(0, i["width"] - 1)
        r = np.floor(-q[:, 1] / d * i["fy"] + i["cy"]).astype(int).clip(0, i["height"] - 1)
        bad += int((~(ok[r, c] & (np.abs(z[r, c] - d) < 1e-3 * d + 1e-3))).sum())
    return bad / len(sample)


def check(d):
    ver = raw_verdicts()
    assert {k: len(v) for k, v in d["views"].items()} == {"pass": 8, "warn": 14, "fail": 6}
    assert r2.problems(d, ver) == []
    assert set(d["points_per_view"]) == {n for n, v in ver.items() if v != "fail"} and len(d["points_per_view"]) == 22
    assert abs(d["points"] - 300_000) < 100
    assert off_depth(d["sample"]) < 0.01


@need
def test_built_from_verdict(tmp_path):
    check(blender_dump(BEFORE, tmp_path, True, runs=2))       # the second run replaces the first copy


@need
def test_points_of_failed_views_are_refused(tmp_path):
    views = r2.bought_views()
    p = r2.make_points(views, skip=(), n=20_000)          # the mistake: all 28 views give points
    np.savez(tmp_path / "all.npz", **{k: p[k] for k in "PCVS"})
    d = blender_dump(BEFORE, tmp_path, True, tmp_path / "all.npz")
    bad = r2.problems(d, raw_verdicts())
    assert len(bad) == 1 and bad[0].startswith("points from failed views") and bad[0].count("': ") == 6, bad


@need
@pytest.mark.skipif(not WINDOW.exists(), reason="the window file is a work file of the lane that built it")
def test_window_file_has_request_2(tmp_path):
    check(blender_dump(WINDOW, tmp_path, False))
