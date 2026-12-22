"""P3-R (docs/wip/walk-plan.md "## N1p"): the contexts of the operations not sent yet, rebuilt from the verdicts
(``scripts/proto/t2_ops_context.py``, ``walk_context.fixed_context``). The rule on small synthetic frames; then request 3
of plan_k with a made-up check of its big operation (its depths are the planner's predicted ones; skipped when plan_k or
the bought requests are absent)."""
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from gigasplat.plan import walk_context as wc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
PK = ROOT / "work" / "t2" / "plan_k"
PILOT = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot")
real_plan = pytest.mark.skipif(not (PK / "requests.json").exists() or not (PILOT / "t2_p2" / "p2" / "verdict.json").exists(),
                               reason="plan_k or the bought requests are not here")
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
dump = lambda p, x: Path(p).write_text(json.dumps(x), encoding="utf-8")


def _wall(fid, x):
    """A frame at (x, 0) that looks along +y at a wall 5 m away."""
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], (x, 0.0, 0.0)
    return wc.Frame(fid, M, 68.0, np.full((45, 80), 5.0))


def _table(n):
    """``n`` targets 12 m apart, each with two frames of its own (1 m and 2 m beside it); frame 0 = the photo."""
    F = [_wall("photo", -100.0)] + [_wall(f"f{i}{s}", 12.0 * i + d) for i in range(n) for s, d in (("a", 1.0), ("b", 2.0))]
    OV, MK = wc.cover_table([_wall(f"t{i}", 12.0 * i) for i in range(n)], F)
    return OV, MK, np.ones(OV.shape, bool)


def test_two_best_frames_and_the_photo_when_they_fit():
    ctx, need, miss = wc.fixed_context(*_table(5))
    assert ctx[0] == 0 and sorted(ctx) == list(range(11)) and need == 11 and miss == {}


def test_eleven_frames_that_cannot_do_it_name_the_targets_and_the_shortfall():
    OV, MK, ok = _table(7)
    ctx, need, miss = wc.fixed_context(OV, MK, ok)
    assert ctx[0] == 0 and len(ctx) == wc.CTX_MAX
    assert not wc.rule_misses(range(7), ctx, OV), "the best frame of every target comes before any second best one"
    assert len(miss) == 4 and all(not m["rule"] and [f for f, _, _ in m["frames"]] == [2 * i + 2] for i, m in miss.items())
    OV, MK, ok = _table(12)
    ctx, _, miss = wc.fixed_context(OV, MK, ok)
    lost = {i: m for i, m in miss.items() if m["rule"]}
    assert len(ctx) == 11 and len(lost) == 2 and sorted(lost) == wc.rule_misses(range(12), ctx, OV)
    assert all(m["got"] == 0.0 and abs(m["short"] - OV[i].max()) < 1e-9 for i, m in lost.items())


def test_a_frame_too_close_to_another_target_is_named_not_used():
    OV, MK, ok = _table(3)
    ok[2, 1] = False                                          # f0a stands on target 2's camera
    ctx, _, miss = wc.fixed_context(OV, MK, ok)
    assert 1 not in ctx and list(miss) == [0] and miss[0]["frames"] == [(1, pytest.approx(OV[0, 1]), True)]
    assert miss[0]["short"] == pytest.approx(OV[0, 1] - OV[0, 2])


# ---------------------------------------------------------------------------------------------- request 3 of plan_k
def _verdict(views, failed=(), holdout=()):
    row = lambda i, x: dict(name=f"{i + 1:02d}_{x}", view=x, verdict="fail" if x in failed else "pass", reasons=[],
                            holdout=x in holdout, use_for_context=x not in failed and x not in holdout,
                            use_for_fusion=x not in failed and x not in holdout)
    return {"views": [row(i, x) for i, x in enumerate(views)]}


@pytest.fixture(scope="module")
def lane(tmp_path_factory):
    """A copy of the plan and a made-up operation 2 of request 3: what the planner predicts its views to see, the edge
    of unknown space painted as a surface. The grid is read once."""
    import t2_ops_context as oc
    import t2_run
    from PIL import Image

    from gigasplat.geometry.exr import write_depth
    tmp = tmp_path_factory.mktemp("ops")
    plan, ops = tmp / "plan", tmp / "ops"
    plan.mkdir()
    for f in ("requests.json", "tree.json"):
        shutil.copyfile(PK / f, plan / f)
    q = next(r for r in load(plan / "requests.json") if r["request"] == 3)
    tree = load(plan / "tree.json")
    V = {v["id"]: v for v in tree["views"] if v.get("c2w")}
    grid, his, _, fr = t2_run.load()
    d = ops / "p3_o2"
    (d / "real").mkdir(parents=True)
    views, frames = q["operations"][1]["views"], []
    M = np.linalg.inv(np.asarray(tree["frame_fix"], np.float64))
    for i, x in enumerate(views):
        p = wc.predicted_frame(grid, grid.known_occ, x, V[x]["c2w"], V[x]["fov_h_deg"], w=320)
        z = np.where(p.valid, p.depth, p.wall)
        s = f"{i + 1:02d}_{x}"
        write_depth(d / "real" / f"{s}-depth.exr", np.nan_to_num(z, nan=0.0).astype(np.float32))
        Image.new("L", (320, 180), 255).save(d / "real" / f"{s}-confidence.png")
        frames.append(dict(name=s, view=x, image=f"{s}.jpg", depth=f"{s}-depth.exr", confidence=f"{s}-confidence.png",
                           camera={"extrinsics": {"position": (M @ np.r_[np.asarray(V[x]["c2w"])[:3, 3], 1.0])[:3].tolist()}}))
    dump(d / "real" / "frames.json", {"frames": frames})
    dump(d / "plan.json", {"request": 3, "operation": 2, "views": [{"view": x} for x in views]})
    dist, known = grid.dist.copy(), grid.known_occ.copy()

    def cached():                                             # load_bought_n writes into the grid: a clean one per run
        grid.dist[:], grid.known_occ[:] = dist, known
        return grid, his, None, fr
    old, t2_run.load = t2_run.load, cached
    yield oc, plan, ops, q, d
    t2_run.load = old


@real_plan
def test_a_failed_or_holdout_view_is_in_no_context(lane):
    oc, plan, ops, q, d = lane
    views, hold = q["operations"][1]["views"], q["holdout"]
    before = (plan / "requests.json").read_bytes()
    dump(d / "verdict.json", _verdict(views, holdout=hold))
    a = load(oc.main(["--plan", str(plan), "--request", "3", "--ops", str(ops)]))
    assert [o["operation"] for o in a["operations"]] == [1, 3] and a["after"] == [2] and a["order"] == [2, 1, 3]
    used = [x for o in a["operations"] for x in o["context"] if x in views]
    assert used, "the accepted views of the big operation serve the small ones"
    x = used[0]
    dump(d / "verdict.json", _verdict(views, failed=[x], holdout=hold))
    b = load(oc.main(["--plan", str(plan), "--request", "3", "--ops", str(ops)]))
    ok = {"photo"} | {f"his-{i:03d}" for i in range(1, 11)} | {y for u in b["bought"] for y in u["accepted"]}
    assert b["bought"][-1]["failed"] == [x] and b["bought"][-1]["holdout"] == hold and not {x, *hold} & ok
    for r in (a, b):
        for o in r["operations"]:
            p = q["operations"][o["operation"] - 1]
            assert o["views"] == p["views"] and o["old_context"] == p["context"], "targets and the old context as planned"
            assert o["context"][0] == "photo" and len(set(o["context"])) == len(o["context"]) <= 11
            assert o["satisfied"] and o["misses"] == [] and not set(hold) & set(o["context"])
            assert set(o["added"]) == set(o["context"]) - set(o["old_context"])
    for o in b["operations"]:
        assert set(o["context"]) <= ok and x not in o["context"], (x, "failed its check")
    assert a["bought"][-1]["verdict_sha1"] != b["bought"][-1]["verdict_sha1"] == oc.sha12(d / "verdict.json")
    assert (plan / "requests.json").read_bytes() == before
    assert sorted(f.name for f in plan.glob("context*")) == ["context_r3_after_o2.json", "context_r3_after_o2_2.json"]


@real_plan
def test_refusals_and_no_overwrite(lane, tmp_path):
    oc, plan, _, q, d = lane
    e = tmp_path / "p3_o2"
    e.mkdir()
    shutil.copyfile(d / "plan.json", e / "plan.json")
    (e / "journal.jsonl").write_text(json.dumps({"state": "succeeded", "op_id": "op_9"}) + "\n", encoding="utf-8")
    run = lambda *x: oc.main(["--plan", str(plan), "--request", "3", "--ops", str(tmp_path), *x])
    with pytest.raises(SystemExit, match="operation 2 of request 3 is sent \\(succeeded\\) but not checked"):
        run()
    dump(e / "verdict.json", _verdict(q["operations"][1]["views"]))
    dump(e / "plan.json", {"request": 3, "operation": 2, "views": [{"view": "K11-Y0P0"}]})
    with pytest.raises(SystemExit, match="other targets than operation 2"):
        run()
    with pytest.raises(SystemExit, match="exists: not overwritten"):
        run("--out", str(plan / "requests.json"))
    assert oc.free_name(plan, 9, [2, 1]).name == "context_r9_after_o2_o1.json"


@real_plan
def test_without_a_checked_operation_the_contexts_are_the_plans(lane, tmp_path):
    oc, plan, _, q, _ = lane
    r = oc.rebuild(plan, 3, tmp_path)
    assert r["after"] == [] and [o["operation"] for o in r["operations"]] == [2, 1, 3]
    for o in r["operations"]:
        assert o["context"] == q["operations"][o["operation"] - 1]["context"], "the same rule, frame by frame"
        assert o["context_for_rule"] == q["operations"][o["operation"] - 1]["context_for_rule"]
