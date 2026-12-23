"""SH-T2i: request 3 part 1 by verdict in the t2 window.

«запрос 3 · часть 1» has the 21 cameras of verdict.json by the frame colour the viewer sees, points only from the 11
views that go to fusion (a sample of the mesh lies on the depth map of the view it names), one line per failed view to
the frame of its first failing pair (orange: that frame was not in the request's context, grey: it was, a third colour:
the pair is inside the request). Built twice in background Blender on a copy of the window file before SH-T2i, with a
build that fails half-way in between, and dumped from the window's saved t2.blend.
"""
import copy
import json
import math
import pathlib
import shutil
import subprocess
import sys

import numpy as np
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_req2 as r2  # noqa: E402
import t2_req3 as r3  # noqa: E402
from gigasplat.blender.run import find_blender  # noqa: E402

SCRIPT = HERE / "t2_req3_blend.py"
BEFORE = r3.OUT / "old_world" / "t2_before_t2i.blend"
WINDOW = r3.ROOT / "work" / "show" / "t2" / "old_world" / "t2_before_l2.blend"      # the window as T2f-T2i left it; L2 shows one batch only
need = pytest.mark.skipif(not (r3.P3 / "verdict.json").exists() or not BEFORE.exists() or not r3.NPZ.exists()
                          or find_blender() is None, reason="request 3, its prep, the window copy or Blender missing")
LINES = {"04": ("orange", "real/05_N1-Y90P0"), "09": ("orange", "web_t2/006"), "13": ("orange", "web_t2/006"),
         "14": ("orange", "real/19_N21-Y135P-45"), "15": ("orange", "real/19_N21-Y135P-45"),
         "02": ("grey", "real/23_N7-Y135P30"), "19": ("grey", "real/23_N7-Y135P30"),
         "07": ("own", "real/18_K53-Y45P-45"), "18": ("own", "real/06_K26-Y90P0")}      # read by eye in verdict.json


def run(blend, tmp_path, steps):
    """The builder once per dict of ``steps`` in one Blender on a copy of ``blend``; the dump of each step (or None)."""
    work = tmp_path / "t2.blend"
    shutil.copy2(blend, work)
    outs = [tmp_path / f"dump{k}.json" for k in range(len(steps))]
    code = ["import runpy"]
    for out, g in zip(outs, steps):
        out.unlink(missing_ok=True)
        code += ["try:", f"    runpy.run_path({str(SCRIPT)!r}, init_globals=dict(SAVE=False, OUT_JSON={str(out)!r}, **{g!r}))",
                 "except RuntimeError as e:", "    print('CAUGHT', e)"]
    py = tmp_path / "steps.py"
    py.write_text("\n".join(code), encoding="utf-8")
    r = subprocess.run([str(find_blender()), "-b", str(work), "--python", str(py)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=400)
    assert "Traceback" not in r.stdout + r.stderr, (r.stdout[-1500:], r.stderr[-1500:])
    return [json.loads(o.read_text(encoding="utf-8")) if o.exists() else None for o in outs]


def off_depth(sample):
    views = {v["name"]: v for v in r3.views()}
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
    raw = json.loads((r3.P3 / "verdict.json").read_text(encoding="utf-8"))["views"]
    assert {k: len(v) for k, v in d["views"].items()} == {"pass": 1, "warn": 11, "fail": 9}
    for k, names in d["views"].items():
        assert sorted(names) == sorted(v["name"] for v in raw if v["verdict"] == k)
    assert set(d["points_per_view"]) == {v["name"] for v in raw if v["use_for_fusion"]} and len(d["points_per_view"]) == 11
    assert {x["view"][:2]: (x["kind"], x["partner"]) for x in d["lines"]} == LINES
    assert d["window_points"] < 2_000_000 and d["leftovers"] == []
    assert off_depth(d["sample"]) < 0.01
    assert r3.problems(d) == []


@need
def test_built_twice_with_a_failed_build_between(tmp_path):
    first, failed, after_fail, again = run(BEFORE, tmp_path, [{}, dict(FAIL_AFTER="lines"), dict(BUILD=False), {}])
    check(first)
    assert failed is None
    assert after_fail["leftovers"] == [] and not after_fail["cameras"] and not after_fail["lines"] and not after_fail["shown"]
    check(again)
    assert again["clouds"] == first["clouds"]


@need
def test_window_file_has_part_1(tmp_path):
    d = run(WINDOW, tmp_path, [dict(BUILD=False)])[0]
    check(d)
    bad = copy.deepcopy(d)                                  # a camera turned by 4 degrees is refused
    a, name = math.radians(4.0), "09_K33-Y135P30"
    R = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    M = np.asarray(bad["cameras"][name]["c2w"])
    M[:3, :3] = R @ M[:3, :3]
    bad["cameras"][name]["c2w"] = M.tolist()
    assert [p.split(":")[0] for p in r3.problems(bad)] == [f"camera {name}"]
    bad = copy.deepcopy(d)                                  # a line in the wrong colour, or to the wrong frame
    bad["lines"][0]["kind"] = "grey" if bad["lines"][0]["kind"] != "grey" else "orange"
    bad["lines"][1]["end"] = bad["lines"][1]["start"]
    assert sum(p.startswith("line ") for p in r3.problems(bad)) == 2


@need
def test_old_window_and_points_of_failed_views_are_refused(tmp_path):
    vs = r3.views()
    p = r2.make_points([dict(v, fusion=True) for v in vs], n=20_000)              # the mistake: all 21 views give points
    np.savez(tmp_path / "all.npz", names=np.array([v["name"] for v in vs]), **{k: p[k] for k in "PCVS"})
    old, mixed = run(BEFORE, tmp_path, [dict(BUILD=False), dict(POINTS_NPZ=str(tmp_path / "all.npz"))])
    assert any(x.startswith("verdict fail: 0 cameras") for x in r3.problems(old))
    bad = r3.problems(mixed)
    assert len(bad) == 1 and bad[0].startswith("points from views that give none") and bad[0].count("Y") == 10, bad
