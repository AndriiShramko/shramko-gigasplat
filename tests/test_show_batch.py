"""L2: ``t2_show_batch.py``, one batch of «тест 2» in the window before and after it is bought.

The numbers of the caption are compared with requests.json and verdict_v2.json read here on their own (``raw_*``), for
the plan that waits (plan_l) and for the bought request 3 part 1. Negative controls: the old verdict rule, a plan with one
view less and a flipped verdict must break the same comparison. The Blender half is built twice in background Blender on a
light copy of the window file (first a plan, then a result over it) and its dump must equal the files; a dump of the
other batch is refused.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(HERE))
import t2_show_batch as sb  # noqa: E402

PLANS = pathlib.Path("C:/dev/gigasplat-wt/walk-plan/work/t2")
PLAN_L, PLAN_K = PLANS / "plan_l", PLANS / "plan_k"
P3 = sb.FIRST_BOUGHT[2]
OLD = "verdict_v2_before_turn90.json"   # the verdicts the numbers below were read from, kept when the batches were judged again
LIGHT = sb.ROOT / "work" / "show" / "t2" / "old_world" / "t2_before_t2e.blend"      # his path, no bought batch yet
need = pytest.mark.skipif(not (PLAN_L / "tree.json").exists() or not (PLAN_K / "tree.json").exists()
                          or not all((p / OLD).exists() for p in sb.FIRST_BOUGHT),
                          reason="the plans or the bought batches are not on this machine")


def read(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def judged(folder) -> pathlib.Path:
    """The verdict file the test holds a batch to: the kept one of a bought batch, verdict_v2.json of a folder made here."""
    f = pathlib.Path(folder) / OLD
    return f if f.exists() else pathlib.Path(folder) / "verdict_v2.json"


def raw_accepted(folders) -> int:
    return sum(v["verdict"] in ("pass", "warn") for f in folders for v in read(judged(f))["views"])


def raw_plan(plan, ops=None) -> list:
    """[views, operations, credits, then views and credits of every operation in sending order]."""
    q = next(q for q in read(plan / "requests.json") if not q.get("provisional"))
    ops = ops or [q["operations"][i - 1] for i in q["order"]]
    return [sum(len(o["views"]) for o in ops), len(ops), sum(o["credits"] for o in ops)] + \
           [x for o in ops for x in (len(o["views"]), o["credits"])]


def ints(text) -> list:
    return [int(x) for x in re.findall(r"\d+", text)]


def plan_numbers(rows) -> list:
    """The same list out of the caption's title and its swatches «1-я: 11 видов, 150»."""
    sw = [ints(t) for row in rows if isinstance(row, list) for t, _ in row if re.match(r"\d+-я: ", t)]
    assert [x[0] for x in sw] == sorted(x[0] for x in sw)
    return ints(rows[0]) + [y for x in sw for y in x[1:]]


def text(rows) -> str:
    return "\n".join(r if isinstance(r, str) else "  ".join(t for t, _ in r) for r in rows)


def result_numbers(rows) -> list:
    return ints(rows[0])


def raw_result(folder) -> list:
    v = [x["verdict"] for x in read(judged(folder))["views"]]
    return [len(v), v.count("pass") + v.count("warn"), v.count("fail"), v.count("unchecked")]


@pytest.fixture(autouse=True)
def only_the_first_batches(monkeypatch):
    monkeypatch.setattr(sb, "STATE", pathlib.Path("no/such/state.json"))
    monkeypatch.setattr(sb.bought_folders, "__defaults__", (pathlib.Path("no/such/state.json"),))
    now = sb.verdict_file
    monkeypatch.setattr(sb, "verdict_file", lambda f: judged(f) if (pathlib.Path(f) / OLD).exists() else now(f))


@need
def test_caption_of_the_next_batch_equals_the_plan():
    s = sb.spec(PLAN_L)
    for kind in ("top", "start"):
        rows = sb.caption_rows(s, kind)
        assert plan_numbers(rows) == raw_plan(PLAN_L) == [27, 5, 470, 11, 150, 7, 110, 4, 80, 3, 70, 2, 60]
        n = raw_accepted(sb.FIRST_BOUGHT)
        assert f"принято раньше: {n}" in text(rows) and f"из {n} принятых видов" in text(rows) and n == 48


@need
def test_a_changed_plan_changes_the_caption(tmp_path):
    p = tmp_path / "plan"
    p.mkdir()
    shutil.copy2(PLAN_L / "tree.json", p)
    q = read(PLAN_L / "requests.json")
    q[0]["operations"][1]["views"].pop()
    q[0]["operations"][1]["credits"] -= 10
    q[0]["order"] = [2, 1, 3, 4, 5]
    (p / "requests.json").write_text(json.dumps(q), encoding="utf-8")
    got = plan_numbers(sb.caption_rows(sb.spec(p), "top"))
    assert got == raw_plan(p) == [26, 5, 460, 6, 100, 11, 150, 4, 80, 3, 70, 2, 60]
    assert got != raw_plan(PLAN_L)                                    # the control: the other plan is noticed


@need
def test_caption_of_a_result_equals_the_verdicts(tmp_path, monkeypatch):
    s = sb.spec(PLAN_K, [P3])
    rows = sb.caption_rows(s, "top")
    assert result_numbers(rows) == raw_result(P3) == [21, 8, 10, 3]
    assert "принято: 8  не прошло: 10  без проверки: 3" in text(rows)
    q = read(PLAN_K / "requests.json")[0]                             # what is left of the plan: operations 1 and 3
    left = raw_plan(PLAN_K, [q["operations"][0], q["operations"][2]])
    assert "Ещё не отправлено: 10 видов, 180 кредитов" in text(rows) and left[0] == 10 and left[2] == 180
    before, after = raw_accepted(sb.FIRST_BOUGHT[:2]), raw_accepted(sb.FIRST_BOUGHT)
    assert f"принято раньше: {before}" in text(rows) and f"из {after} принятых видов" in text(rows)
    # controls: a view that nobody could check is not «принято», and the rule before v2 gives other numbers
    monkeypatch.setitem(sb.STATE_OF, "unchecked", "accepted")
    assert result_numbers(sb.caption_rows(sb.spec(PLAN_K, [P3]), "top")) != raw_result(P3)


@need
def test_a_flipped_verdict_changes_the_caption(tmp_path):
    f = tmp_path / "p3_o2"
    (f / "real").mkdir(parents=True)
    for x in ("plan.json", "real/frames.json"):
        shutil.copy2(P3 / x, f / x)
    v = read(judged(P3))
    next(x for x in v["views"] if x["verdict"] == "fail")["verdict"] = "pass"
    (f / "verdict_v2.json").write_text(json.dumps(v), encoding="utf-8")
    known = list(sb.FIRST_BOUGHT[:2])
    got = result_numbers(sb.caption_rows(sb.spec(PLAN_K, [f], known), "top"))
    assert got == raw_result(f) == [21, 9, 9, 3] and got != raw_result(P3)
    (f / "verdict_v2.json").unlink()                                  # not checked yet: never shown as a result
    with pytest.raises(sb.BadInput, match="not checked"):
        sb.spec(PLAN_K, [f], known)
    (f / "verdict.json").write_text(json.dumps({k: x for k, x in v.items() if k != "unchecked"}), encoding="utf-8")
    with pytest.raises(sb.BadInput, match="not checked"):             # an old verdict.json does not count
        sb.spec(PLAN_K, [f], known)
    (f / "verdict.json").write_text(json.dumps(v), encoding="utf-8")  # written under the v2 rule from the start: it does
    assert result_numbers(sb.caption_rows(sb.spec(PLAN_K, [f], known), "top")) == got


@need
def test_a_batch_of_another_plan_is_refused():
    with pytest.raises(sb.BadInput, match="was not bought from"):
        sb.spec(PLAN_L, [P3])


@pytest.mark.skipif(sys.platform != "win32", reason="paths of the pilot computer")
def test_bought_batches_of_the_loop_are_added_once(tmp_path):
    st = tmp_path / "state.json"
    st.write_text(json.dumps(dict(bought=[str(P3), str(tmp_path / "op1")])), encoding="utf-8")
    assert sb.bought_folders(st) == [*sb.FIRST_BOUGHT, tmp_path / "op1"]


def test_a_window_that_went_away_is_opened_again_once(monkeypatch):
    from gigasplat.studio.client import BridgeError

    calls = []

    def in_window(work, **g):
        calls.append(g)
        if len(calls) == 1:
            raise BridgeError("no answer")

    monkeypatch.setattr(sb, "in_window", in_window)
    monkeypatch.setattr(sb, "window", lambda work, blend: (dict(pid=2), True))
    monkeypatch.setattr(sb, "alive", lambda pid: False)
    assert sb.draw(dict(pid=1), False, "w", "b", SPEC="s") == (dict(pid=2), True) and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(sb, "alive", lambda pid: True)                # busy, not gone: no second window
    with pytest.raises(sb.BadInput, match="did not finish"):
        sb.draw(dict(pid=1), False, "w", "b", SPEC="s")
    assert len(calls) == 1


@pytest.mark.parametrize("n, want", [(1, "1 вид"), (3, "3 вида"), (11, "11 видов"), (21, "21 вид"), (27, "27 видов"), (62, "62 вида")])
def test_russian_plural(n, want):
    assert sb.n_views(n) == want


@need
def test_the_window_holds_the_plan_then_the_result(tmp_path, monkeypatch):
    from gigasplat.blender.run import find_blender

    if find_blender() is None or not LIGHT.exists():
        pytest.skip("no Blender or no light window file")
    monkeypatch.setattr(sb, "PER_VIEW", 150)
    monkeypatch.setattr(sb, "OUT", tmp_path)
    blend = tmp_path / "t2.blend"
    shutil.copy2(LIGHT, blend)
    specs, code = [], ["import runpy"]
    for k, (plan, bought) in enumerate(((PLAN_L, []), (PLAN_K, [P3]))):
        s = sb.spec(plan, bought)
        sb.points(s, tmp_path / f"points{k}.npz")
        light = {a: b for a, b in s.items() if a != "_batches"}
        light.update(state_rgb=sb.STATE_RGB, old_rgb=sb.OLD_RGB, npz=str(tmp_path / f"points{k}.npz"))
        (tmp_path / f"spec{k}.json").write_text(json.dumps(light), encoding="utf-8")
        g = dict(SPEC=str(tmp_path / f"spec{k}.json"), OUT_JSON=str(tmp_path / f"dump{k}.json"), SAVE=False, BLEND=str(blend))
        code.append(f"runpy.run_path({str(sb.SCRIPT)!r}, init_globals={g!r})")
        specs.append(s)
    (tmp_path / "steps.py").write_text("\n".join(code), encoding="utf-8")
    r = subprocess.run([str(find_blender()), "-b", str(blend), "--python", str(tmp_path / "steps.py")], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=300)
    assert "Traceback" not in r.stdout + r.stderr, (r.stdout + r.stderr)[-1500:]
    dumps = [read(tmp_path / f"dump{k}.json") for k in (0, 1)]
    assert [sb.problems(d, s) for d, s in zip(dumps, specs)] == [[], []]
    assert len(dumps[0]["cameras"]) == 27 and len(dumps[1]["cameras"]) == 31      # 21 bought and 10 still planned
    assert len(dumps[0]["points_per_view"]) == raw_accepted(sb.FIRST_BOUGHT)
    # controls: the other batch, a camera in another place, points of a failed view
    assert len(sb.problems(dumps[0], specs[1])) >= 3
    dumps[0]["cameras"][0]["c2w"][0][3] += 0.5
    dumps[0]["points_per_view"]["t2_p3/02_K22-Y90P30"] = 5
    assert len(sb.problems(dumps[0], specs[0])) == 2
