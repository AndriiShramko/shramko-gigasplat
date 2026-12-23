"""SH-T2f: plan_j (P_full) requests 2-5 in the t2 window.

The window collection «план j · запросы 2–5» has exactly the plan's cameras per request (28 / 25 / 26 / 26, probes
3 / 0 / 3 / 0, holdout 1 / 0 / 2 / 0, the same view ids), the 11 context frames of request 2 sit on window cameras, and
plan_i's view collections of requests 2-4 are still there, only hidden (request 1 and the photo untouched). Built in
background Blender on a copy of the window file before SH-T2f, and dumped from the window's saved t2.blend.
Old code (8211c3e): no t2_window_j / t2_plan_j_blend, nothing is built.
"""
import copy
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_window_j as pj  # noqa: E402
from gigasplat.blender.run import find_blender  # noqa: E402

SCRIPT = HERE / "t2_plan_j_blend.py"
BEFORE = pj.OUT / "old_world" / "t2_before_t2f.blend"
WINDOW = pj.ROOT / "work" / "show" / "t2" / "old_world" / "t2_before_l2.blend"      # the window as T2f-T2i left it; L2 shows one batch only
need = pytest.mark.skipif(not (pj.PLAN_J / "requests.json").exists() or not BEFORE.exists() or find_blender() is None,
                          reason="plan_j, the pre-SH-T2f window copy or Blender missing")


def plan_i_counts():
    t = json.loads((pj.OUT / "walk" / "tree.json").read_text(encoding="utf-8"))
    c = {}
    for v in t["views"]:
        if not v.get("skipped"):
            k = int(v.get("request") or 0)
            c[k] = c.get(k, 0) + 1
    return c


def blender_dump(blend, tmp_path, build):
    out, work = tmp_path / f"dump_{build}.json", tmp_path / f"t2_{build}.blend"
    shutil.copy2(blend, work)
    expr = (f"import runpy; runpy.run_path({str(SCRIPT)!r}, init_globals=dict(SAVE=False, BUILD={build}, "
            f"OUT_JSON={str(out)!r}))")
    r = subprocess.run([str(find_blender()), "-b", str(work), "--python-expr", expr], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=400)
    assert out.exists(), (r.stdout[-1500:], r.stderr[-1500:])
    return json.loads(out.read_text(encoding="utf-8"))


@need
def test_plan_spec_and_quote():
    sp = pj.spec()
    q = {x["request"]: x for x in sp["requests"]}
    assert {r: len(x["views"]) for r, x in q.items()} == {2: 28, 3: 25, 4: 26, 5: 26}
    assert {r: (x["probes"], x["holdout"]) for r, x in q.items()} == {2: (3, 1), 3: (0, 0), 4: (3, 2), 5: (0, 0)}
    assert pj.quote(28) == 320 == q[2]["quote"]
    kinds = [pj.context_target(c)[0] for c in q[2]["context"]]
    assert len(kinds) == 11 and kinds.count("photo") == 1 and kinds.count("his") == 2 and kinds.count("bought") == 8
    assert all(pj.context_target(c)[1] in sp["bought"] for c in q[2]["context"] if pj.context_target(c)[0] == "bought")


@need
def test_built_collection_matches_plan(tmp_path):
    sp, pi = pj.spec(), plan_i_counts()
    d = blender_dump(BEFORE, tmp_path, True)
    assert pj.problems(d, sp, pi) == []
    assert d["bought_matched"] == len(sp["bought"]) == 27 and d["bought_pose_diff_m"] < 0.05  # frame of request 1
    assert d["parent_shown"] and all(v["shown"] for v in d["requests"].values())
    bad = copy.deepcopy(d)                     # the check sees a lost camera and a deleted plan_i collection
    bad["requests"]["3"]["cameras"] -= 1
    bad["plan_i"]["2"]["present"] -= 1
    assert len(pj.problems(bad, sp, pi)) == 2


@need
def test_window_file_has_plan_j(tmp_path):
    d = blender_dump(WINDOW, tmp_path, False)
    assert pj.problems(d, pj.spec(), plan_i_counts()) == []
