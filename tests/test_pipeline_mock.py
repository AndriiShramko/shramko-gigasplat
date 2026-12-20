"""S7 driver on the in-process mock (spec §1, §2, §6): hero-boat at mock density 2 writes master tiles, manifest,
report and the project journal; a second ``run`` makes no call at all; ``--budget 0`` is refused at the first task
POST; two scenes of one project with the same input and L0 rig share one L0 (one directory, one POST set).

Default run: the hero-boat on the reduced canal (x < 40 m) with the inscription at 20 mm (one level, ~3 s);
``-m slow``: the full hero-boat at density 2 (spec §10 S7)."""
import hashlib
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from gigasplat.api.mock import MockAtlas
from gigasplat.cli import app
from gigasplat.examples.synthetic_canal import make_canal, reduced_canal
from gigasplat.jobs.journal import Journal
from gigasplat.merge.manifest import check_tiles, read_manifest, validate
from gigasplat.pipeline import RunError, l0_key, run_scene
from gigasplat.plan import pipeline as plan_pipeline
from gigasplat.scene import scene_from_dict

ROOT = Path(__file__).resolve().parents[1]
HERO = ROOT / "examples" / "egypt-canal" / "hero-boat.yaml"
PER_RUN = 3000
DOWNSCALE = 16
SECTIONS = ["## Scene", "## Estimate vs journal", "## Relaxations", "## Levels", "## Chunks", "## Merge stats",
            "## UNVERIFIED used", "## Licence"]


def hero(name="hero-boat", gsd=None, file=HERO):
    data = yaml.safe_load(file.read_text(encoding="utf-8"))
    data["name"] = name
    data["mock"] = {"density_per_m2": 2.0, "splats_per_run": PER_RUN}
    if gsd is not None:
        data["detail"]["primitives"][0]["gsd_min_mm"] = gsd
    return scene_from_dict(data, base_dir=HERO.parent)


def new_mock(splats):
    return MockAtlas(splats, splats_per_run=PER_RUN, render_downscale=DOWNSCALE)


@pytest.fixture(scope="module", params=[pytest.param(("x40", 20.0), id="x40"),
                                        pytest.param(("full", None), id="full", marks=pytest.mark.slow)])
def runs(request, tmp_path_factory):
    kind, gsd = request.param
    splats = reduced_canal(40.0, 2.0) if kind == "x40" else make_canal(2.0)
    work = tmp_path_factory.mktemp("work")
    mock = new_mock(splats)
    a = run_scene(hero(gsd=gsd), work=work, mock=mock, splats=splats)
    posts_a = dict(mock.posts_by_task)
    b = run_scene(hero("hero-boat-b", gsd), work=work, mock=mock, splats=splats)
    return {"work": work, "splats": splats, "gsd": gsd, "mock": mock, "a": a, "b": b, "posts_a": posts_a}


def test_tiles_manifest_report_journal(runs):
    a, mock = runs["a"], runs["mock"]
    wd = a.workdir
    assert a.stopped is None and not a.skipped and a.notes == []
    assert a.state["levels"] and set(a.state["levels"].values()) == {"merged"}
    man = read_manifest(wd / "master")
    validate(man)
    assert check_tiles(wd / "master", man) == []
    assert sum(t["count"] for t in man["tiles"]) == a.master_splats > 0
    assert {t["level"] for t in man["tiles"]} >= {0, 1} and man["licence"]["outputs"] == "synthetic test data"
    n_chunks = sum(1 for p in (wd / "chunks").glob("*.spz"))
    assert n_chunks >= 1 and len(man["tiles"]) <= n_chunks + 1
    report = (wd / "report.md").read_text(encoding="utf-8")
    at = [report.index(s) for s in SECTIONS]
    assert at == sorted(at) and "Σ tiles = Σ inputs − removed: True" in report
    last = Journal(runs["work"] / "egypt-canal" / "journal.jsonl").last_by_key()
    assert {line["state"] for line in last.values()} == {"succeeded"}
    assert len(last) == sum(mock.posts_by_key.values())  # one POST per journal key
    p = runs["posts_a"]
    assert p["images2PosedRGBD"] == p["atlasComposePrompt"] == 1 and p["posedImages2Splats"] == 1 + n_chunks
    assert (wd / "plan" / "level_1.json").is_file() and (wd / "frames.json").is_file()


def test_second_run_makes_no_call(runs):
    mock2 = new_mock(runs["splats"])
    res = run_scene(hero(gsd=runs["gsd"]), work=runs["work"], mock=mock2, splats=runs["splats"])
    assert res.skipped and mock2.requests == [] and res.master_splats == runs["a"].master_splats
    r = CliRunner().invoke(app, ["status", str(runs["a"].workdir)])
    assert r.exit_code == 0 and "L1 merged" in r.output and "tiles" in r.output, r.output
    r = CliRunner().invoke(app, ["journal", "--work", str(runs["work"])])
    assert r.exit_code == 0 and "images2PosedRGBD" in r.output and "succeeded" in r.output, r.output


def test_two_scenes_share_one_l0(runs):
    a, b, mock = runs["a"], runs["b"], runs["mock"]
    assert b.stopped is None and set(b.state["levels"].values()) == {"merged"}
    assert a.state["l0_hash"] and a.state["l0_hash"] == b.state["l0_hash"]
    assert [p.name for p in (runs["work"] / "egypt-canal" / "L0").iterdir()] == [a.state["l0_hash"]]
    assert dict(mock.posts_by_task) == runs["posts_a"]  # scene b POSTed no task: same L0, same bodies
    assert set(mock.posts_by_key.values()) == {1}
    assert b.master_splats == a.master_splats


def test_one_l0_per_input_image(runs, tmp_path):
    """D21 (lead, S7b): the L0 key and rig depend on the input, prompt, l0.quality, scale hint and L0 extent only: the
    three Egypt scenes (finest GSD 2, 5 and 12 mm, different level counts) get one key and one rig, and a second
    scene run in a fresh process (new mock) POSTs no L0 task."""
    splats, keys, rigs = runs["splats"], set(), set()
    for name in ("hero-boat", "canal-ride", "drone"):
        scene = hero(name, file=HERO.parent / f"{name}.yaml")
        prep = plan_pipeline.prepare(scene, splats)
        keys.add(l0_key(scene, prep, splats, "mock", "mock")[0])
        rigs.add(prep.l0.canonical())
    assert len(rigs) == 1 and keys == {runs["a"].state["l0_hash"]}
    mock = new_mock(splats)
    res = run_scene(hero("canal-ride", file=HERO.parent / "canal-ride.yaml"), work=runs["work"], mock=mock,
                    splats=splats, until="L0")
    assert res.stopped is None and res.state["l0_hash"] == runs["a"].state["l0_hash"] and res.master_splats > 0
    assert sum(mock.posts_by_task.values()) == 0
    assert [p.name for p in (runs["work"] / "egypt-canal" / "L0").iterdir()] == [runs["a"].state["l0_hash"]]


class ProcessKilled(BaseException):
    """The client process dies: not an ``Exception``, so no retry or error handler of the run catches it."""


class KillingMock(MockAtlas):
    """The server lives on (as the real one does); the client dies while waiting on the ``kill_at``-th accepted
    task operation (accepted and journaled ``submitted``, not finished)."""

    def __init__(self, *args, kill_at: int, **kw):
        super().__init__(*args, **kw)
        self.kill_at = kill_at

    def handle(self, request):
        if self.kill_at and request.url.path.endswith(":wait") and sum(self.posts_by_task.values()) >= self.kill_at:
            self.kill_at = 0
            raise ProcessKilled(request.url.path)
        return super().handle(request)


def tile_hashes(workdir):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((workdir / "master" / "tiles").iterdir())}


def test_resume_half_done_level_after_kill(runs, tmp_path):
    """Lead (S7b 2): the run dies inside level 1 with one operation submitted; a fresh run (new client, session and
    journal objects, state read from disk) POSTs every idempotency key once, waits on the submitted operation instead
    of re-sending it, and writes the master of the uninterrupted run (same splat count, same tile bytes)."""
    lines = Journal(runs["work"] / "egypt-canal" / "journal.jsonl").last_by_key().values()
    levels = [x["level"] for x in lines if x["scene"] == "hero-boat"]
    n_l0 = levels.count(0)
    assert levels.count(1) >= 2, levels  # level 1 has a second request to die in (x40: generate, then chunk recon)
    mock = KillingMock(runs["splats"], splats_per_run=PER_RUN, render_downscale=DOWNSCALE, kill_at=n_l0 + 2)
    with pytest.raises(ProcessKilled):
        run_scene(hero(gsd=runs["gsd"]), work=tmp_path, mock=mock, splats=runs["splats"])
    journal = Journal(tmp_path / "egypt-canal" / "journal.jsonl")
    open_ops = [x for x in journal.last_by_key().values() if x["state"] != "succeeded"]
    assert [(x["state"], x["level"]) for x in open_ops] == [("submitted", 1)]
    seen = len(mock.requests)
    res = run_scene(hero(gsd=runs["gsd"]), work=tmp_path, mock=mock, splats=runs["splats"])
    assert res.stopped is None and set(res.state["levels"].values()) == {"merged"}
    assert set(mock.posts_by_key.values()) == {1}  # no idempotency key POSTed twice
    path = f"/operations/{open_ops[0]['op_id']}:wait"
    assert any(r["path"].endswith(path) for r in mock.requests[seen:])
    assert {x["state"] for x in journal.last_by_key().values()} == {"succeeded"}
    assert res.master_splats == runs["a"].master_splats
    assert tile_hashes(res.workdir) == tile_hashes(runs["a"].workdir)


def test_budget_zero_refused_at_first_task(runs, tmp_path):
    mock = new_mock(runs["splats"])
    with pytest.raises(RunError, match="finite number > 0"):  # S10, review m2: 0 is refused before any task
        run_scene(hero(gsd=runs["gsd"]), work=tmp_path, budget=0, mock=mock, splats=runs["splats"])
    assert not (tmp_path / "egypt-canal" / "journal.jsonl").exists()
    res = run_scene(hero(gsd=runs["gsd"]), work=tmp_path, budget=1, mock=mock, splats=runs["splats"])
    assert res.stopped and ("refused" in res.stopped.lower() or "budget" in res.stopped.lower())
    assert sum(mock.posts_by_task.values()) == 0
    lines = Journal(tmp_path / "egypt-canal" / "journal.jsonl").lines()
    assert [(x["task"], x["state"]) for x in lines] == [("images2PosedRGBD", "refused")]
    assert (tmp_path / "egypt-canal" / "hero-boat" / "report.md").is_file()


def test_cli_backend_flags(tmp_path):
    r = CliRunner().invoke(app, ["run", str(HERO), "--backend", "atlas", "--work", str(tmp_path)])
    assert r.exit_code == 2 and "--profile and --budget" in r.output
    r = CliRunner().invoke(app, ["run", str(HERO), "--backend", "local", "--work", str(tmp_path)])
    assert r.exit_code == 1 and "local backend not built" in r.output
    for bad in ("nan", "inf", "0", "-5"):  # S10, review m2
        r = CliRunner().invoke(app, ["run", str(HERO), "--backend", "atlas", "--profile", "main", "--budget", bad,
                                     "--work", str(tmp_path)])
        assert r.exit_code == 2 and "finite number > 0" in r.output, bad
