import pytest

from gigasplat.jobs import journal as J
from gigasplat.jobs.budget import BudgetGuard, BudgetRefused, default_budget, spent_credits
from gigasplat.jobs.prices import is_free, quote


@pytest.mark.parametrize("backend", ["mock", "atlas"])
def test_quotes(backend):
    assert quote("posedImages2Splats", backend=backend, refine=True).credits == 5000
    assert quote("posedImages2Splats", backend=backend, refine=False).credits == 500
    gen = quote("atlasGenerate", backend=backend, targets=10)
    assert gen.credits == 112 and gen.known  # 40 + 8 * 9
    deep = quote("atlasGenerate", backend=backend, targets=32, slots=33, return_depth=True)
    assert deep.credits == 1320 and not deep.known and deep.display() == "≥ 1320"
    chisel = quote("atlasChisel", backend=backend, slots=128)
    assert chisel.credits == 5120 and not chisel.known
    assert quote("atlasComposePrompt", backend=backend, slots=1).credits == 40
    assert quote("images2PosedRGBD", backend=backend, slots=1).credits == 40


def test_unknown_price_is_never_zero():
    for task in ("atlasChisel", "images2PosedRGBD", "atlasComposePrompt"):
        assert quote(task, slots=1).credits >= 40
        with pytest.raises(ValueError):
            quote(task, slots=0)


def test_free_calls():
    assert is_free("health") and is_free("assets.create") and is_free("operations.wait")
    assert not is_free("atlasGenerate")
    assert quote("operations.get").credits == 0


def test_default_budgets():
    assert default_budget("mock", None) == 1e9
    for bad in (0, -1, float("nan"), float("inf")):  # S10, review m2: finite and > 0
        with pytest.raises(ValueError, match="finite number > 0"):
            default_budget("mock", bad)
    with pytest.raises(ValueError, match="--budget"):
        default_budget("atlas", None)
    assert default_budget("atlas", 100) == 100


class Rec:
    def __init__(self):
        self.posts = []

    def post(self, key):
        self.posts.append(key)
        return f"op-{len(self.posts)}"


def req(n, est):
    return J.TaskRequest(project="p", scene="s", level=1, request_id=f"R{n}", task="atlasChisel",
                         body={"n": n}, credits_est=est, price_known=False, profile=None, backend="mock")


def test_crossing_request_refused(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    guard, rec = BudgetGuard(100), Rec()
    J.execute(jr, req(1, 60), post=rec.post, wait=lambda op: None, guard=guard)
    with pytest.raises(BudgetRefused) as exc:
        J.execute(jr, req(2, 60), post=rec.post, wait=lambda op: None, guard=guard)
    assert exc.value.cap == "budget"
    assert len(rec.posts) == 1
    assert jr.lines()[-1]["state"] == "refused"
    J.execute(jr, req(3, 40), post=rec.post, wait=lambda op: None, guard=guard)  # 60 + 40 = 100, allowed
    assert len(rec.posts) == 2


def test_budget_zero_refuses_first_task(tmp_path):
    with pytest.raises(ValueError, match="finite number > 0"):  # S10, review m2: 0 is refused before any task
        BudgetGuard.for_backend("mock", 0)
    jr = J.Journal(tmp_path / "journal.jsonl")
    rec = Rec()
    est = quote("atlasComposePrompt", backend="mock", slots=1).credits
    with pytest.raises(BudgetRefused):
        J.execute(jr, req(1, est), post=rec.post, wait=lambda op: None,
                  guard=BudgetGuard.for_backend("mock", 1))
    assert rec.posts == [] and [l["state"] for l in jr.lines()] == ["refused"]


def test_scene_cap_counts_previous_runs(tmp_path):
    jr = J.Journal(tmp_path / "journal.jsonl")
    rec = Rec()
    J.execute(jr, req(1, 30), post=rec.post, wait=lambda op: None, guard=BudgetGuard(1e9, max_credits=50))
    with pytest.raises(BudgetRefused) as exc:  # a new run: run budget fine, scene cap 30 + 30 > 50
        J.execute(jr, req(2, 30), post=rec.post, wait=lambda op: None, guard=BudgetGuard(1e9, max_credits=50))
    assert exc.value.cap == "caps.max_credits"


def test_spent_by_last_state_per_key():
    lines = [{"idem_key": "a", "state": "succeeded", "credits_est": 10, "scene": "s"},
             {"idem_key": "b", "state": "refused", "credits_est": 99, "scene": "s"},
             {"idem_key": "c", "state": "failed", "credits_est": 5, "scene": "t", "op_id": "op-c"},
             {"idem_key": "d", "state": "submitting", "credits_est": 7, "scene": "s"},
             # the first POST answered 4xx: no operation, nothing charged, not counted
             {"idem_key": "e", "state": "failed", "credits_est": 40, "scene": "s", "op_id": None}]
    assert spent_credits(lines) == 22
    assert spent_credits(lines, scene="s") == 17
    assert spent_credits(lines, keys={"a"}) == 10
