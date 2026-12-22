"""N2 (docs/wip/walk-plan.md "## N2"): every frame that will judge a target stands in its context, every planned view has a
judge, and a bought view compared with nothing is neither known nor failed. The rule on small made-up tables, the verdict
states on made-up files, then plan_l against the bought files (skipped when they are absent), with plan_k as the plan that
breaks both rules."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from gigasplat.plan import walk_bought as wb
from gigasplat.plan import walk_context as wc
from gigasplat.plan import walk_judges as wj

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
T2 = ROOT / "work" / "t2"
OLD = "_before_turn90.json"   # the verdicts plan_l was made from, kept next to the ones judged again under the turn limit
PL, PK = T2 / "plan_l", T2 / "plan_k"
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
real_plan = pytest.mark.skipif(not (PL / "requests.json").exists() or not (PK / "requests.json").exists() or
                               not Path(f"C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p3/p3_o2/verdict_v2{OLD}").exists(),
                               reason="plan_l or the bought requests are not here")


# ------------------------------------------------------------------------------------------------ the two rules
def broken_contexts(ops, JD, left=()):
    """[(target, judge)] of judges that stand in no context of their target."""
    return [(t, j[0]) for o in ops for t in o["views"] for j in JD[t]
            if j[1] >= wj.CTX_LIMIT and j[0] != "photo" and j[0] not in o["context"] and (t, j[0]) not in left]


def uncheckable(views, JD, may_judge):
    """The views no frame of ``may_judge`` will be able to judge."""
    return [t for t in views if not wj.checkable([j for j in JD[t] if j[0] in may_judge])]


J = lambda **k: sorted(((f.replace("_", "-"), x, 30.0, x) for f, x in k.items()), key=lambda r: -r[1])


def test_every_judge_of_a_target_stands_in_its_context():
    JD = {"a": J(photo=0.5, f1=0.4, f2=0.19, f3=0.10), "b": J(his_001=0.2, f4=0.3), "c": J(f1=0.6)}
    ctx, n, left = wj.context(["a", "b", "c"], JD, {}, his=["his-001"], cmax=5)
    assert ctx[:2] == ["photo", "his-001"], "his frames come first"
    assert set(ctx) == {"photo", "his-001", "f1", "f2", "f4"} and n == 5 and left == {}
    assert broken_contexts([{"views": list(JD), "context": ctx}], JD) == []
    ctx, n, left = wj.context(["a", "b", "c"], JD, {}, his=["his-001"], cmax=6)
    assert ctx[-1] == "f3" and n == 5, "a free slot goes to the next weaker judge"
    ctx, n, left = wj.context(["a", "b", "c"], JD, {}, his=["his-001"], cmax=4)
    assert left == {"a": [("f2", 0.19)]}, "what does not fit is named"
    assert broken_contexts([{"views": list(JD), "context": ctx}], JD) == [("a", "f2")]


def test_targets_split_when_their_judges_do_not_fit():
    JD = {t: J(**{f"{t}{i}": 0.3 for i in range(3)}) for t in "abcd"}
    needs = {t: wj.need(JD[t])[0] for t in JD}
    parts = wj.pack(needs, {}, {("a", "d"): 1.0}, slots=6)
    assert len(parts) == 2 and sorted(map(len, parts)) == [2, 2] and any(set(p) == {"a", "d"} for p in parts), \
        "targets that see the same new place stay together"
    ops = [{"views": p, "context": wj.context(p, JD, {}, cmax=7)[0]} for p in parts]
    assert broken_contexts(ops, JD) == [] and all(len(o["context"]) == 7 for o in ops)
    one = [{"views": list(JD), "context": wj.context(list(JD), JD, {}, cmax=7)[0]}]
    assert len(broken_contexts(one, JD)) == 6, "one operation cannot hold them: the check sees it"
    assert [len(p) for p in wj.pack(needs, {}, slots=12)] == [4]
    blocked = wj.pack({"a": ["x"], "b": ["y"]}, {"a": [], "b": ["x"]})
    assert len(blocked) == 2, "x stands on b's camera (Atlas 422): not in one context with b"


def test_a_target_with_more_judges_than_slots_keeps_the_best_and_says_so():
    got, out = wj.need(J(photo=0.9, **{f"f{i:02d}": 0.2 + i / 100 for i in range(12)}), slots=10)
    assert len(got) == 10 and out == ["f01", "f00"] and "photo" not in got
    assert wj.need(J(f1=0.4, f2=0.3), blocked=["f1"]) == (["f2"], [])


def test_who_can_judge():
    far, near = ("f", 0.4, 120.0, 0.5), ("n", 0.26, 20.0, 0.5)
    assert wj.best_judge([far, near]) == near, "a judge turned little is preferred"
    assert wj.best_judge([far, ("n", 0.24, 20.0, 0.5)]) == far and wj.checkable([far]), "any turn that ``judges`` lets through can judge"
    assert not wj.checkable([("n", 0.24, 20.0, 0.9)]) and not wj.checkable([])
    M = np.eye(4)
    wall = wc.Frame("w", M, 68.0, np.full((45, 80), 5.0))
    close = M.copy()
    close[2, 3] = -4.0                                    # 1 m before the same wall: sees a small part of what w sees
    small = wc.Frame("s", close, 68.0, np.full((45, 80), 1.0))
    assert wc.overlap(small, wall) > 0.95 and wj.both_ways(small, wall) == wj.both_ways(wall, small) < wj.CHECK_OVERLAP
    # two cameras that look at each other at one thin wall: they share all of it and neither can accept the other
    back = np.diag([-1.0, 1.0, -1.0, 1.0])
    back[2, 3] = -10.0
    other = wc.Frame("o", back, 68.0, np.full((45, 80), 5.0))
    assert min(wc.overlap(other, wall), wc.overlap(wall, other)) > 0.9 and wj.turn_deg(other.R, wall.R) > 179
    assert wj.both_ways(other, wall) == 0 and wj.judges(other, [wall])[0][1] == 0 and not wj.checkable(wj.judges(other, [wall]))


# ------------------------------------------------------------------------------------------------ the states of a view
def _bought(d, rows):
    """A bought folder: rows (view, verdict, checked pairs, holdout)."""
    (d / "report").mkdir(parents=True)
    use = lambda v, h: dict(use_for_context=v != "fail" and not h, use_for_fusion=v != "fail" and not h)
    put = lambda p, x: p.write_text(json.dumps(x), encoding="utf-8")
    put(d / "verdict.json", {"views": [dict(name=f"01_{x}", view=x, verdict=v, holdout=h, **use(v, h)) for x, v, _, h in rows]})
    put(d / "report" / "verdict.json", {"frames": [dict(frame=f"real/01_{x}", verdict=v, checked_pairs=n, **use(v, False))
                                                   for x, v, n, _ in rows]})
    (d / "real").mkdir()
    put(d / "real" / "frames.json", {"frames": [dict(name=f"01_{x}", view=x, image="i", depth="d", confidence="c") for x, *_ in rows]})


def test_a_view_compared_with_nothing_is_neither_known_nor_failed(tmp_path):
    d = tmp_path / "p"
    _bought(d, [("A", "pass", 2, False), ("B", "warn", 0, False), ("C", "fail", 0, False), ("D", "pass", 1, True), ("E", "warn", 1, False)])
    tree = [{"id": x, "c2w": np.eye(4).tolist(), "fov_h_deg": 68.0} for x in "ABCDE"]
    v = wb.read_verdict(d, compared=True)
    assert wb.verdict_parts(v) == (["A", "E"], ["C"], ["D"]) and wb.unchecked_views(v) == ["B"]
    assert [x["id"] for x in wb.accepted_views(d, tree, compared=True)[0]] == ["A", "E"], "B is no known ground"
    assert [(x["id"], x["why"]) for x in wb.refused_views(d, tree, compared=True)] == [("C", "failed"), ("D", "holdout")], \
        "B's direction may be planned again"
    assert wb.verdict_parts(wb.read_verdict(d))[0] == ["A", "B", "E"], "as delivered: B passed"
    rows = [dict(x, verdict="fail") if x["view"] == "E" else x for x in load(d / "verdict.json")["views"]]
    (d / "verdict_v2.json").write_text(json.dumps({"views": rows}), encoding="utf-8")      # scored again: B settled, E fails
    v = wb.read_verdict(d, compared=True)
    assert wb.verdict_parts(v) == (["A", "B"], ["C", "E"], ["D"]) and wb.unchecked_views(v) == []
    assert wb.verdict_parts(wb.read_verdict(d))[1] == ["C"], "as delivered"


# ------------------------------------------------------------------------------------------------ plan_l itself
def as_planned(m):
    """The state plan_l was made from, whatever was bought or judged since: the batches of t2_run.BOUGHT_ALL only, their
    kept verdicts, no turn limit."""
    import t2_state as ts
    read = wb.read_verdict

    def kept(p_dir, compared=False):
        f = Path(p_dir) / (("verdict_v2" if compared else "verdict") + OLD)
        return load(f) if f.exists() else read(p_dir, compared)
    m.setattr(wb, "read_verdict", kept)
    m.setattr(wj, "TURN_MAX_DEG", 180.0)
    m.setattr(ts, "LOOP_STATE", T2 / "no_loop_state.json")


@pytest.fixture(scope="module")
def world():
    """Judges computed again from the bought depth for plan_l's views and for the 10 views of plan_k it stands for."""
    with pytest.MonkeyPatch.context() as m:
        as_planned(m)
        return _world()


def _world():
    import t2_plan_l as pl
    w = pl.World()
    pick = lambda d, n: next(r for r in load(d / "requests.json") if r["request"] == n)
    ql, qk = pick(PL, pl.REQUEST), pick(PK, 3)
    ops_k = [qk["operations"][0], qk["operations"][2]]
    V = {v["id"]: v for d in (PK, PL) for v in load(d / "tree.json")["views"] if v.get("c2w")}
    JD = {}
    for x in ql["views"] + [x for o in ops_k for x in o["views"]]:
        T = wc.splat_frame(wc.predicted_frame(w.grid, w.grid.known_occ, x, V[x]["c2w"], V[x]["fov_h_deg"]), w.real)
        JD[x] = wj.judges(T, w.real)
    ok = {f.id for f in w.real}
    return dict(ok=ok, ref={b["id"] for b in w.ref} | set(w.rep["unchecked"]), JD=JD, ql=ql, ops_k=ops_k, V=V, pos={f.id: f.p for f in w.real})


@real_plan
def test_plan_l_contexts_hold_every_judge(world):
    ql, JD = world["ql"], world["JD"]
    left = {(t, f) for o in ql["operations"] for t, x in o["judges_left_out"].items() for f, _ in x}
    assert broken_contexts(ql["operations"], JD, left) == []
    assert sorted(x for o in ql["operations"] for x in o["views"]) == sorted(ql["views"])
    for o in ql["operations"]:
        assert o["context"][0] == "photo" and len(set(o["context"])) == len(o["context"]) <= wc.CTX_MAX
        assert set(o["context"]) <= world["ok"] and not set(o["context"]) & world["ref"], "accepted and compared frames only"
        for t in o["views"]:
            p = np.asarray(world["V"][t]["c2w"])[:3, 3]
            assert min(np.linalg.norm(world["pos"][f] - p) for f in o["context"]) >= 0.5 - 1e-6, "Atlas 422"
    old = broken_contexts(world["ops_k"], JD)
    assert len(old) >= 5, ("negative control: plan_k's contexts leave judges out", old)


@real_plan
def test_plan_l_views_can_all_be_judged(world):
    ql, JD = world["ql"], world["JD"]
    assert uncheckable(ql["views"], JD, world["ok"]) == [], "a judge among the accepted frames, never one of the same batch"
    assert 20 <= len(ql["views"]) <= 28 and 2 <= len(ql["probes"]) <= 3 and len(ql["holdout"]) == 1 and ql["holdout"][0] in ql["probes"]
    old = uncheckable([x for o in world["ops_k"] for x in o["views"]], JD, world["ok"])
    assert {"K40-Y180P-45", "K46-Y180P30", "K20-Y315P30"} <= set(old), ("negative control: plan_k planned views nobody can judge", old)


@real_plan
def test_later_operations_get_the_judges_the_first_one_made(tmp_path, monkeypatch):
    """plan_l's first operation with a made-up check in a batch folder of its own (its depth is the predicted one): plan_k's
    operation 2 counts as bought, the new accepted views judge the later targets, an unchecked one is no candidate."""
    import t2_ops_context as oc
    from PIL import Image

    from gigasplat.geometry.exr import write_depth
    as_planned(monkeypatch)
    q, tree = load(PL / "requests.json")[0], load(PL / "tree.json")
    k = q["order"][0]
    d, views = tmp_path / f"p3_o{k}", q["operations"][k - 1]["views"]
    (d / "real").mkdir(parents=True)
    V = {v["id"]: v for v in tree["views"]}
    M = np.linalg.inv(np.asarray(tree["frame_fix"], np.float64))
    grid, _, _, _ = oc.t2_run.load()
    frames = []
    for i, x in enumerate(views):
        p = wc.predicted_frame(grid, grid.known_occ, x, V[x]["c2w"], V[x]["fov_h_deg"], w=320)
        n = f"{i + 1:02d}_{x}"
        write_depth(d / "real" / f"{n}-depth.exr", np.nan_to_num(np.where(p.valid, p.depth, p.wall), nan=0.0).astype(np.float32))
        Image.new("L", (320, 180), 255).save(d / "real" / f"{n}-confidence.png")
        frames.append(dict(name=n, view=x, image=f"{n}.jpg", depth=f"{n}-depth.exr", confidence=f"{n}-confidence.png",
                           camera={"extrinsics": {"position": (M @ np.r_[np.asarray(V[x]["c2w"])[:3, 3], 1.0])[:3].tolist()}}))
    del grid
    put = lambda f, x: (d / f).write_text(json.dumps(x), encoding="utf-8")
    put("real/frames.json", {"frames": frames})
    put("plan.json", {"request": 3, "operation": k, "views": [{"view": x} for x in views]})

    def run(**state):
        row = lambda x, v: dict(view=x, verdict=v, holdout=False, use_for_context=v == "pass", use_for_fusion=v == "pass", reasons=[])
        put("verdict.json", {"views": [row(x, state.get(x.replace("-", "_"), "pass")) for x in views]})
        return oc.rebuild(PL, 3, tmp_path)
    a = run()
    assert oc.default_ops(PL, 3).name == "t2_p3_l" and oc.default_ops(PK, 3).name == "t2_p3"
    assert [(u["request"], u["operation"]) for u in a["bought"]] == [(1, None), (2, None), (3, 2), (3, k)]
    assert [len(u["unchecked"]) for u in a["bought"]] == [6, 3, 3, 0] and [len(u["failed"]) for u in a["bought"]] == [1, 6, 10, 0]
    assert [o["operation"] for o in a["operations"]] == q["order"][1:]
    ok = {"photo"} | {f"his-{i:03d}" for i in range(1, 11)} | {x for u in a["bought"] for x in u["accepted"]}
    judge = {}
    for o in a["operations"]:
        gone = {(m["view"], f["frame"]) for m in o["misses"] for f in m["frames"]}
        assert broken_contexts([o], o["judges"], gone) == [] and set(o["context"]) <= ok and len(o["context"]) <= wc.CTX_MAX
        judge.update({j[0]: o["operation"] for x in o["judges"].values() for j in x if j[0] in views})
    assert judge, "accepted views of the first operation judge later targets"
    x = sorted(judge)[0]
    b = run(**{x.replace("-", "_"): "unchecked"})
    assert b["bought"][-1]["unchecked"] == [x] and x not in b["bought"][-1]["failed"]
    assert all(x not in o["context"] and all(j[0] != x for v in o["judges"].values() for j in v) for o in b["operations"])


# ---------------------------------------------------------------------------------------- N3: t2_plan_next.py
def _view(i, x=0.0, yaw=0.0, **kw):
    import t2_plan_l as pl
    return dict(id=i, c2w=pl.pose(np.array([x, 0.0, 1.0]), yaw, 0.0).tolist(), fov_h_deg=90.0, **kw)


def test_a_direction_that_failed_twice_is_dropped():
    import t2_plan_next as pn
    planned = [(_view("K1", 0), 4), (_view("K2", 50), 4), (_view("K3", 100), 4), (_view("K4", 102, 5), 5), (_view("K5", 102, 90), 5)]
    a, b = _view("K1", 0), _view("B1", 20, stands_for="K1")            # bought again 20 m on, for the same direction
    left = lambda bought: {v["id"]: g for v, g in pn.directions(planned, bought)[0]}
    once = left([(a, "failed", 4)])
    assert once["K1"] == "failed 4" and once["K2"] == "held 4"
    twice, drop = pn.directions(planned, [(a, "failed", 4), (b, "failed", 5)])
    assert "K1" not in {v["id"] for v, _ in twice} and "K1" in drop
    assert left([(a, "failed", 4), (b, "unchecked", 5)])["K1"] == "unchecked"          # an unchecked view is no failure
    # two others failed next to K3 the same way: K3 and K4 (never bought) go, K5 looks elsewhere and stays
    near = [(_view("C1", 101), "failed", 4), (_view("C2", 99, 10), "failed", 5)]
    x = left(near)
    assert not {"K3", "K4"} & set(x) and x["K5"] == "held 5" and "K3" in left(near[:1])


def test_exit_3_when_nothing_is_worth_a_view(tmp_path, monkeypatch, capsys):
    import t2_plan_next as pn
    v = _view("K1")
    opt = dict(v, item="K1", group="held 4", moved_m=0.0, turned=[0, 0], judges=[("his-001", 0.4, 10.0, 0.5)], best=("his-001", 0.4, 10.0, 0.5),
               frees=[], shares=[0, 0, 5], gain_now=0.0, arc_m=1.0)
    worth, made = [0.0], []

    class G:
        fit = staticmethod(lambda M: (lambda ids: 0.0, lambda i, ids: worth[0]))
        full = staticmethod(lambda M: None)
    monkeypatch.setattr(pn.ts, "bought_now", lambda state=None: [("d", "t")])
    monkeypatch.setattr(pn.ts, "request_of", lambda d: (3, "x"))
    monkeypatch.setattr(pn.ts, "load", lambda pairs, cache=None: None)
    monkeypatch.setattr(pn, "pool", lambda pairs: ([(v, "held 4")], {}))
    monkeypatch.setattr(pn, "world", lambda s: SimpleNamespace(hits=[], S={"min_gain_weight": 0.001}))
    monkeypatch.setattr(pn, "evaluate", lambda *a: ([dict(id="K1", group="held 4", gain_now=worth[0])], [opt], [None], G, {}))
    monkeypatch.setattr(pn.pl, "assemble", lambda out, *a, **k: made.append(a[1]) or (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(SystemExit) as e:
        pn.main(["--out", str(tmp_path / "p")])
    assert e.value.code == 3 and "0.0000" in capsys.readouterr().out and not made and not (tmp_path / "p").exists()
    worth[0] = 0.01                                                     # the same direction, worth a view: a batch is written
    with pytest.raises(KeyboardInterrupt):
        pn.main(["--out", str(tmp_path / "p")])
    assert made == [[(0, 0.01)]]


def test_a_changed_batch_does_not_hit_the_cache(tmp_path):
    import t2_state as ts
    real = tmp_path / "real"
    real.mkdir()
    (real / "a.exr").write_bytes(b"depth"), (real / "a.png").write_bytes(b"conf")
    a = dict(id="K1", c2w=np.eye(4).tolist(), fov=90.0, depth="a.exr", confidence="a.png")
    k = ts.folder_key("base", [a], tmp_path)
    assert k == ts.folder_key("base", [dict(a)], tmp_path)                                    # nothing changed: a hit
    assert len({k, ts.folder_key("other", [a], tmp_path), ts.folder_key("base", [], tmp_path),    # an earlier batch, the verdict,
                ts.folder_key("base", [dict(a, fov=80.0)], tmp_path)}) == 4                       # the camera
    (real / "a.exr").write_bytes(b"depth2")
    assert ts.folder_key("base", [a], tmp_path) != k                                          # the depth itself
