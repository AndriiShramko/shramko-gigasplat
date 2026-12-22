"""SH-T2h: plan_k requests 3-5 by operation in the t2 window.

«план k · запросы 3–5» has exactly the cameras of requests.json per request and operation (same ids, poses, probes and
holdout outlines; request 3 in three colours), «план j · запросы 2–5» and its 11 context frames are still there, only
hidden, the 56 bought cameras stay shown with thinner frames. Built twice in background Blender on a copy of the
window file before SH-T2h (that file itself must fail the check), and dumped from the window's saved t2.blend.
"""
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_window_k as pk  # noqa: E402
from gigasplat.blender.run import find_blender  # noqa: E402

SCRIPT = HERE / "t2_plan_k_blend.py"
BEFORE = pk.OUT / "old_world" / "t2_before_t2h.blend"
WINDOW = pk.ROOT / "work" / "show" / "t2" / "old_world" / "t2_before_l2.blend"      # the window as T2f-T2i left it; L2 shows one batch only
need = pytest.mark.skipif(not (pk.PLAN_K / "requests.json").exists() or not BEFORE.exists() or find_blender() is None,
                          reason="plan_k, the pre-SH-T2h window copy or Blender missing")


def raw():
    """requests.json as it is, without t2_window_k: {request: [operation's view ids]}."""
    q = json.loads((pk.PLAN_K / "requests.json").read_text(encoding="utf-8"))
    return {r["request"]: [o["views"] for o in r["operations"]] for r in q}


def blender_dump(blend, tmp_path, build, runs=1, plan=pk.PLAN_K):
    out, work = tmp_path / "dump.json", tmp_path / "t2.blend"
    shutil.copy2(blend, work)
    out.unlink(missing_ok=True)
    expr = (f"import runpy; [runpy.run_path({str(SCRIPT)!r}, init_globals=dict(SAVE=False, BUILD={build}, "
            f"OUT_JSON={str(out)!r}, PLAN={str(plan)!r})) for _ in range({runs})]")
    r = subprocess.run([str(find_blender()), "-b", str(work), "--python-expr", expr], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=400)
    assert out.exists() and "Traceback" not in r.stdout + r.stderr, (r.stdout[-1500:], r.stderr[-1500:])
    return json.loads(out.read_text(encoding="utf-8"))


def check(d):
    for r, ops in raw().items():
        got = sorted((v["ids"] for k, v in d["parts"].items() if k[0] == str(r)), key=str)
        assert got == sorted((sorted(o) for o in ops), key=str), r
    assert {k: v["cameras"] for k, v in d["parts"].items() if k[0] == "3"} == {"3A": 21, "3B": 5, "3C": 5}
    assert d["plan_j"]["hidden"] and sum(d["plan_j"]["cameras"].values()) == 105 and d["plan_j"]["context"] == 11
    assert pk.problems(d) == []


@need
def test_built_twice_matches_requests_json(tmp_path):
    check(blender_dump(BEFORE, tmp_path, True, runs=2))


@need
def test_window_file_has_plan_k(tmp_path):
    check(blender_dump(WINDOW, tmp_path, False))


@need
def test_old_window_and_wrong_split_are_refused(tmp_path):
    old = pk.problems(blender_dump(BEFORE, tmp_path, False))
    assert "3A: no collection" in old and any(p.startswith("plan j (kept, hidden)") for p in old)
    plan = tmp_path / "plan"                     # the mistake: one view of part A drawn in another part
    plan.mkdir()
    q = json.loads((pk.PLAN_K / "requests.json").read_text(encoding="utf-8"))
    ops = next(r for r in q if r["request"] == 3)["operations"]
    big = max(ops, key=lambda o: len(o["views"]))
    next(o for o in ops if o is not big)["views"].append(big["views"].pop())
    (plan / "requests.json").write_text(json.dumps(q), encoding="utf-8")
    shutil.copy2(pk.PLAN_K / "tree.json", plan / "tree.json")
    bad = pk.problems(blender_dump(BEFORE, tmp_path, True, plan=plan))
    assert any(p.startswith("3A cameras: 20") for p in bad) and any(p.startswith("3B cameras: 6") for p in bad), bad
