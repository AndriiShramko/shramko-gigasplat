"""Scene driver (spec §1, §2, §5.3, §6): plan → L0 (a project artifact) → levels → merge → manifest and report.

``run_scene`` is what ``gigasplat run`` and the MCP ``run`` tool call. Work tree (spec §1):
``work/<project>/journal.jsonl`` (one journal per project), ``work/<project>/assets.jsonl`` (upload cache, atlas only:
mock asset ids live in the mock's process), ``work/<project>/L0/<l0_hash>/`` (input.png, l0.spz, l0.ply,
cameras.json, frames.json, frames/, state.json) and ``work/<project>/<scene>/`` (state.json, plan/, frames/,
frames.json, chunks/<chunk_id>.spz, master/{tiles/, manifest.json, stats.json}, report.md).

Resume: a level marked ``merged`` in ``state.json`` is not run again; a request whose target frames are all on disk
(``frames.json``) is skipped; a chunk whose SPZ is on disk is not reconstructed again; everything else goes through
the journal (succeeded → reuse, submitted → wait, submitting → same key). Frames read back from disk get their
asset ids by upload (an asset-cache hit on atlas: accepted frames are put into the cache; a fresh upload on a new
mock). A work dir is bound to its scene hash, profile and backend; another one is refused.

``l0_hash = sha256(input bytes + canonical L0 plan + prompt + l0.quality + scale hint + L0 extent)[:16]``: every
scene of one project with the same input shares it (D21; lead, S7b): the rig is planned on a voxel of the L0 extent
(``plan.pipeline.l0_voxel_m``), never on the scene's finest GSD or level count.
A synthetic L0 without ``inputs.image`` uses the numpy render of the canal at the input camera as its input.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

LEVEL_STATES = ("planned", "generating", "reconstructing", "merged")
GENERATE_NOT_BUILT = ("l0.source generate: planning the L0 rig from the posed input depth is not built in v0.2 "
                      "(spec Appendix D, E1); use l0.source synthetic or ply, or inputs.scan")


class RunError(RuntimeError):
    """Refused before any task (bad flags, bound work dir, caps) or a step that cannot go on."""


@dataclass
class RunResult:
    workdir: Path
    state: dict
    stats: list = field(default_factory=list)  # merge.master.TileStats of the last merge
    seconds: float = 0.0
    skipped: bool = False  # nothing left to do: no call made
    stopped: str | None = None  # budget refusal or a 401/402/403 stop
    notes: list = field(default_factory=list)

    @property
    def master_splats(self) -> int:
        return int(sum(s.kept for s in self.stats))

    @property
    def master_bytes(self) -> int:
        d = self.workdir / "master"
        return int(sum(d.joinpath(s.file).stat().st_size for s in self.stats if s.file))


# ---------------------------------------------------------------- small helpers

def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def scene_hash(scene, strategy: str) -> str:
    return hashlib.sha256((canonical(scene.model_dump(mode="json")) + "\n" + strategy).encode()).hexdigest()[:16]


def l0_hash(input_bytes: bytes, plan_canonical: str, prompt: str, quality: str, metres_per_unit: float,
            extent_m: float, backend: str, profile: str | None) -> str:
    h = hashlib.sha256(input_bytes)
    h.update(("\n" + canonical({"plan": plan_canonical, "prompt": prompt, "quality": quality,
                                "metres_per_unit": metres_per_unit, "extent_m": extent_m, "backend": backend,
                                "profile": profile or ""})).encode())
    return h.hexdigest()[:16]


def l0_key(scene, prep, splats, backend: str, profile: str | None) -> tuple[str, bytes]:
    """(l0_hash, input bytes) of a scene with an L0 rig: input image, prompt, l0.quality, scale hint and L0 extent
    (the rig is planned on the extent's voxel, never on the finest GSD or the level count: lead, S7b), backend id and
    profile name (review B1: a mock L0 never feeds a paid run)."""
    img = input_bytes(scene, prep, splats)
    return l0_hash(img, prep.l0.canonical(), scene.prompt, scene.l0.quality, prep.params.factor,
                   prep.l0_extent_m, backend, profile), img


def check_artifact_backend(path, backend: str) -> None:
    """A paid run refuses an input made by another backend: a ``manifest.json`` beside the file or one folder up
    (``master/tiles/x.ply`` → ``master/manifest.json``) must name ``backend`` (review B1)."""
    if backend != "atlas":
        return
    p = Path(path).resolve()
    for d in (p.parent, p.parent.parent):
        m = read_json(d / "manifest.json")
        if m is not None and m.get("backend") != backend:
            raise RunError(f"{path}: its manifest ({d / 'manifest.json'}) names backend {m.get('backend')!r}; "
                           f"a {backend} run refuses another backend's output")


def read_json(path) -> dict | None:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def write_json(path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def parse_until(until: str | None) -> int | None:
    if until is None:
        return None
    u = until.strip().upper()
    if u.startswith("L") and u[1:].isdigit():
        return int(u[1:])
    raise RunError(f"--until must be L0 or L<n>, got {until!r}")


def camera_json(c) -> dict:
    return {"id": c.id, "level": c.level, "c2w": np.asarray(c.c2w).tolist(), "fx": c.fx, "fy": c.fy, "cx": c.cx,
            "cy": c.cy, "width": c.width, "height": c.height}


def read_splats(path):
    path = Path(path)
    if path.suffix.lower() == ".spz":
        from gigasplat.geometry.spz import read_spz
        return read_spz(path)
    from gigasplat.geometry.ply import read_ply
    return read_ply(path)


def read_master(workdir):
    from gigasplat.geometry.ply import read_ply
    from gigasplat.geometry.splats import Splats

    return Splats.concat([read_ply(p) for p in sorted((Path(workdir) / "master" / "tiles").glob("*.ply"))])


# ---------------------------------------------------------------- frames on disk

def save_frames(path, frames) -> None:
    base = Path(path).parent
    rel = lambda p: os.path.relpath(p, base) if p else None  # noqa: E731
    write_json(path, [{"id": f.id, "camera": camera_json(f.camera), "rgb_path": rel(f.rgb_path),
                       "depth_path": rel(f.depth_path), "source": f.source, "depth_source": f.depth_source}
                      for f in frames])


def load_frames(path, session) -> int:
    """Frames of an earlier run → the session's store; asset ids by upload (cache hit on atlas)."""
    from gigasplat.gen import Frame
    from gigasplat.workdir import cameras_from_json

    items = read_json(path) or []
    base = Path(path).parent
    for d in items:
        if d["id"] in session.frames:
            continue
        rgb = base / d["rgb_path"]
        depth = base / d["depth_path"] if d.get("depth_path") else None
        cam = cameras_from_json([d["camera"]])[0]
        session.frames.add(Frame(d["id"], cam, session.upload(rgb), session.upload(depth) if depth else None, rgb,
                                 depth, source=d["source"], depth_source=d.get("depth_source")))
    return len(items)


def cache_frames(session, frames) -> None:
    """Accepted (downloaded) assets into the upload cache, so a resumed run reuses their ids without a call."""
    cache = session.client.asset_cache
    if cache is None:
        return
    from gigasplat.api.assets import CONTENT_TYPES

    for f in frames:
        for aid, p in ((f.image_asset, f.rgb_path), (f.depth_asset, f.depth_path)):
            sha = session.client.asset_hashes.get(aid) if aid else None
            if sha and p is not None:
                cache.put(session.client.profile, sha, aid, CONTENT_TYPES.get(Path(p).suffix.lower(),
                                                                              "application/octet-stream"),
                          backend=session.client.backend)


# ---------------------------------------------------------------- plan files

def write_plan_inputs(spec, prep, splats, workdir: Path) -> None:
    """What ``preview`` and ``depth`` read: plan/samples.npz and the L0 (plan/l0.ply, or plan/l0_source.json for a
    PLY input, which is not copied)."""
    from gigasplat.geometry.ply import write_ply
    from gigasplat.workdir import plan_dir, write_samples

    f = prep.params.factor
    write_samples(workdir, prep.proxy.id, prep.proxy.pos, prep.g_mm, prep.s_m / f)
    src = None if spec.l0.source == "synthetic" else (spec.l0.ply if spec.l0.source == "ply" else spec.inputs.scan)
    (plan_dir(workdir) / "l0_source.json").unlink(missing_ok=True)
    if src is not None and Path(src).suffix.lower() == ".ply":
        (plan_dir(workdir) / "l0_source.json").write_text(json.dumps({"ply": str(Path(src).resolve())}),
                                                          encoding="utf-8")
    else:
        write_ply(plan_dir(workdir) / "l0.ply", splats)


def write_plan(workdir: Path, spec, prep, splats, l0reqs, levels, strategy: str, rounds, binding) -> None:
    from gigasplat.plan.estimate import l0_json, level_json

    out = Path(workdir) / "plan"
    out.mkdir(parents=True, exist_ok=True)
    docs = {0: l0_json(prep, l0reqs)} | {lr.level: level_json(lr, strategy) for lr in levels}
    write_plan_inputs(spec, prep, splats, Path(workdir))
    for lv, doc in docs.items():
        doc["relaxations"], doc["binding_cap"] = rounds, binding
        (out / f"level_{lv}.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- client

def make_client(backend: str, profile: str | None, scene, project_dir: Path, mock=None, splats=None):
    """-> (client, mock or None, profile name, access tier or None)."""
    from gigasplat.api.client import AtlasClient

    if backend == "mock":
        if mock is None:
            from gigasplat.api.mock import MockAtlas
            mock = MockAtlas(splats, density_per_m2=scene.mock.density_per_m2, splats_per_run=scene.mock.splats_per_run,
                             polls_until_done=scene.mock.polls_until_done)
        return AtlasClient.for_mock(mock, sleep=lambda s: None), mock, "mock", None
    from gigasplat.api.assets import AssetCache
    from gigasplat.jobs.profiles import ProfileError, get_profile

    try:
        prof = get_profile(profile)
        key = prof.api_key()
    except ProfileError as e:
        raise RunError(str(e)) from None
    client = AtlasClient(key, profile=prof.name, backend="atlas", asset_cache=AssetCache(project_dir / "assets.jsonl"))
    return client, None, prof.name, prof.access_tier


# ---------------------------------------------------------------- L0

def input_bytes(scene, prep, splats) -> bytes:
    if scene.inputs.image is not None:
        return Path(scene.inputs.image).read_bytes()
    from PIL import Image

    from gigasplat.geometry.render import render_scaled

    rgb, _ = render_scaled(splats, prep.l0.input_camera, 8)
    buf = io.BytesIO()
    Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8), "RGB").save(buf, format="PNG")
    return buf.getvalue()


def run_l0(session, scene, prep, splats, l0reqs, project_dir: Path, log) -> tuple[str, Path, dict]:
    """L0 steps 1–4 (spec §2) into ``L0/<l0_hash>/``, or the finished L0 read back → (l0_hash, l0.ply, cameras)."""
    from gigasplat.gen import AnchoredBatches
    from gigasplat.geometry.ply import write_ply
    from gigasplat.geometry.spz import read_spz
    from gigasplat.plan.batching import INPUT_FRAME

    backend, profile = session.client.backend, session.client.profile
    h, img = l0_key(scene, prep, splats, backend, profile)
    d = project_dir / "L0" / h
    session.work = d
    session.step_scope = f"L0@{h}"  # L0 steps are shared by every scene with this L0 (review M1)
    cams = {INPUT_FRAME: prep.l0.input_camera} | dict(prep.l0.cameras)
    st = read_json(d / "state.json")
    if st and (st.get("backend"), st.get("profile")) != (backend, profile):
        raise RunError(f"{d}: L0 made by backend {st.get('backend')!r} profile {st.get('profile')!r}; a {backend} run "
                       f"with profile {profile!r} refuses it")
    if st and st.get("state") == "done":
        load_frames(d / "frames.json", session)
        session.prompt = st["prompt"]
        cams[INPUT_FRAME] = session.frames.get(INPUT_FRAME).camera
        log(f"L0 {h}: reused ({len(session.frames)} frames)")
        return h, d / "l0.ply", cams
    d.mkdir(parents=True, exist_ok=True)
    (d / "input.png").write_bytes(img)
    write_json(d / "state.json", {"state": "running", "l0_hash": h, "backend": backend, "profile": profile})
    inp = session.pose_input(d / "input.png")
    cache_frames(session, [inp])  # the input depth too: a resumed run re-uses its asset id (review m3)
    cams[INPUT_FRAME] = inp.camera
    session.compose(inp.image_asset, scene.prompt)
    strat = AnchoredBatches()
    for req in (r for r in l0reqs if r.task == "atlasGenerate"):
        cache_frames(session, strat.run_request(session, req, cams))
    rq = next(r for r in l0reqs if r.task == "posedImages2Splats")
    spz = session.recon(rq.id, 0, [t["camera_id"] for t in rq.targets], roi=None,
                        refine=scene.l0.quality == "refined")
    if spz is None:
        raise RunError(f"L0 reconstruction {rq.id} failed (see journal.jsonl)")
    os.replace(spz, d / "l0.spz")
    write_ply(d / "l0.ply", read_spz(d / "l0.spz"))
    frames = [session.frames.get(i) for i in session.frames.ids()]
    save_frames(d / "frames.json", frames)
    write_json(d / "cameras.json", [camera_json(c) for c in cams.values()])
    write_json(d / "state.json", {"state": "done", "l0_hash": h, "backend": backend, "profile": profile,
                                  "prompt": session.prompt, "frames": len(frames)})
    log(f"L0 {h}: {len(frames)} frames, l0.ply")
    return h, d / "l0.ply", cams


# ---------------------------------------------------------------- run

def check_unknown_prices(l0reqs, levels, strategy: str, until_level: int | None, accept: bool, log) -> None:
    """Review M3: World Labs publishes no price for some tasks; the guard prices them at the unknown rule (40 credits
    per slot), which the real price may exceed. Refused unless accepted; when accepted, say how to measure it."""
    from gigasplat.jobs.prices import api_data

    reqs = list(l0reqs) + [r for lr in levels if until_level is None or lr.level <= until_level
                           for r in list(lr.requests[strategy]) + list(lr.recon)]
    unknown = [r for r in reqs if not r.price_known]
    if not unknown:
        return
    per_slot = api_data()["unknown_price_rule"]["credits_per_slot"]
    tasks = ", ".join(sorted({r.task for r in unknown}))
    what = (f"{len(unknown)} of {len(reqs)} planned requests ({tasks}) have no published price; the budget guard "
            f"prices them at {per_slot:g} credits per slot")
    if not accept:
        raise RunError(f"{what}, and the real price may be higher. Add --accept-unknown-prices to run with that bound "
                       "and read your World Labs balance before and after the run.")
    log(f"unknown prices: {what} (the upper bound used; real prices UNVERIFIED, U2)")
    log("read your World Labs credit balance (dashboard) now and again after this run: the API reports no credits "
        "used, the balance difference is the real cost")


def _finished(state: dict, until: int | None) -> bool:
    n = state.get("n_levels")
    if n is None or not state.get("master"):
        return False
    last = n if until is None else min(n, until)
    return all(state["levels"].get(str(lv)) == "merged" for lv in range(1, last + 1))


def run_scene(scene, *, work=Path("work"), backend: str | None = None, profile: str | None = None,
              budget: float | None = None, strategy: str | None = None, until: str | None = None,
              retry_failed: bool = False, accept_unknown_prices: bool = False, mock=None, splats=None,
              log=None) -> RunResult:
    """Run (or resume) one scene. ``mock``: an ``api.mock.MockAtlas`` to use (tests); ``splats``: the L0 splats
    instead of ``load_l0_splats(scene)`` (tests use the reduced canal). ``accept_unknown_prices``: an atlas run whose
    plan has tasks without a published price is refused without it (review M3). The whole run holds the project
    lock ``work/<project>/run.lock`` (review m4)."""
    from gigasplat.jobs.lock import ProjectLock, ProjectLocked

    lock = ProjectLock(Path(work) / scene.project)
    try:
        lock.acquire(log)
    except ProjectLocked as e:
        raise RunError(str(e)) from None
    try:
        return _run_scene(scene, work=work, backend=backend, profile=profile, budget=budget, strategy=strategy,
                          until=until, retry_failed=retry_failed, accept_unknown_prices=accept_unknown_prices,
                          mock=mock, splats=splats, log=log)
    finally:
        lock.release()


def _run_scene(scene, *, work, backend, profile, budget, strategy, until, retry_failed, accept_unknown_prices, mock,
               splats, log) -> RunResult:
    from gigasplat.api.client import RunStopped
    from gigasplat.gen import STRATEGY_CLASSES, LimitError, PreflightError, Session, for_scene
    from gigasplat.jobs.budget import BudgetGuard, BudgetRefused, spent_by
    from gigasplat.jobs.journal import Journal
    from gigasplat.merge.manifest import build_manifest, write_manifest
    from gigasplat.merge.master import L0_CHUNK, ChunkInput, merge_master, scene_region
    from gigasplat.merge.ownership import Region
    from gigasplat.plan import pipeline as plan_pipeline
    from gigasplat.plan.estimate import plan_with_caps
    from gigasplat.plan.relax import CapsRefused
    from gigasplat.scene import load_l0_splats

    t0 = time.perf_counter()
    log = log or (lambda msg: None)
    backend = backend or scene.backend
    if backend == "local":
        raise RunError("local backend not built (spec §6: stub)")
    if backend not in ("mock", "atlas"):
        raise RunError(f"backend must be mock, local or atlas, got {backend!r}")
    if backend == "atlas" and (profile is None or budget is None):
        raise RunError("--backend atlas needs --profile and --budget")
    if budget is not None:
        from gigasplat.jobs.budget import check_budget

        try:
            check_budget(budget)
        except ValueError as e:
            raise RunError(str(e)) from None
    if scene.mode != "restyle" and scene.l0.source == "generate":
        raise RunError(GENERATE_NOT_BUILT)
    strategy = "chisel-depth" if scene.mode == "restyle" else (strategy or scene.strategy)
    until_level = parse_until(until)
    project_dir = Path(work) / scene.project
    wd = project_dir / scene.name
    shash = scene_hash(scene, strategy)
    state = read_json(wd / "state.json")
    if state:
        bound = (state["profile"], state["backend"])
        if bound != ((profile if backend == "atlas" else "mock"), backend):
            raise RunError(f"{wd} is bound to profile {bound[0]!r} ({bound[1]}); resume with another one is refused")
        if state["scene_hash"] != shash:
            raise RunError(f"{wd}: the scene or strategy changed since its last run (scene_hash {state['scene_hash']}"
                           f" → {shash}); use another scene name or delete the work dir")
        if _finished(state, until_level):
            stats = _read_stats(wd)
            return RunResult(wd, state, stats, time.perf_counter() - t0, skipped=True)

    splats = load_l0_splats(scene) if splats is None else splats
    prep = plan_pipeline.prepare(scene, splats)
    if not prep.has_l0:
        raise RunError("no L0 splats to plan on")
    l0reqs = plan_pipeline.l0_requests(prep, backend)
    try:
        levels, rounds, binding = plan_with_caps(prep, strategy, l0reqs)
    except CapsRefused as e:
        raise RunError(f"refused by the caps: {e.reason}") from None
    write_plan(wd, scene, prep, splats, l0reqs, levels, strategy, rounds, binding)
    log(f"plan: {len(levels)} levels, {sum(len(lr.cover.cameras) for lr in levels)} cameras, "
        f"{sum(len(lr.chunks) for lr in levels)} chunks ({time.perf_counter() - t0:.1f} s)")
    if backend == "atlas":
        check_unknown_prices(l0reqs, levels, strategy, until_level, accept_unknown_prices, log)

    client, mock, prof_name, tier = make_client(backend, profile, scene, project_dir, mock, splats)
    if state is None:
        state = {"scene_hash": shash, "l0_hash": None, "profile": prof_name, "backend": backend, "strategy": strategy,
                 "levels": {}}
    state["n_levels"] = len(levels)
    for lr in levels:
        state["levels"].setdefault(str(lr.level), "planned")
    write_json(wd / "state.json", state)
    journal = Journal(project_dir / "journal.jsonl")
    guard = BudgetGuard.for_backend(backend, budget, scene.caps.max_credits, profile=prof_name)
    state["budget"] = guard.budget
    write_json(wd / "state.json", state)
    if guard.budget is not None:
        log(f"credits: spent {spent_by(journal.last_by_key().values(), backend, prof_name):,.0f} of --budget "
            f"{guard.budget:,.0f} (project {scene.project}, profile {prof_name}, every run counts)")
    session = Session(client, journal, guard, scene.project, scene.name, wd, seed=scene.seed, prompt=scene.prompt,
                      render_downscale=mock.render_downscale if mock is not None else 1, retry_failed=retry_failed)
    strat = for_scene(scene) if strategy == scene.strategy or scene.mode == "restyle" else STRATEGY_CLASSES[strategy]()
    notes, stats, stopped = [], _read_stats(wd), None
    in_master = scene.mode != "restyle"
    try:
        for line in client.settle_submitted(journal):  # review m1: before any budget check
            log(f"{line['request_id']} ({line['scene']}): submitted earlier, now {line['state']}")
        if prep.l0 is not None:
            h, l0_path, cams = run_l0(session, scene, prep, splats, l0reqs, project_dir, log)
            state["l0_hash"] = h
        else:
            l0_path = Path(scene.l0.ply if scene.l0.source == "ply" else scene.inputs.scan)
            check_artifact_backend(l0_path, backend)
            state["l0_hash"] = ""
            cams = {}
        write_json(wd / "state.json", state)
        session.work = wd
        session.step_scope = f"{scene.name}@{shash}"
        load_frames(wd / "frames.json", session)
        inputs = [ChunkInput(L0_CHUNK, 0, scene_region(l0_path), l0_path)] if in_master else []
        for lr in levels:
            lv, key = lr.level, str(lr.level)
            cams.update({c.id: c for c in lr.cover.cameras})
            if until_level is not None and lv > until_level:
                break
            if state["levels"][key] != "merged":
                session.previous = read_splats(l0_path) if lv == 1 or not in_master else read_master(wd)
                state["levels"][key] = "generating"
                write_json(wd / "state.json", state)
                for req in lr.requests[strategy]:
                    if all(t["camera_id"] in session.frames for t in req.targets):
                        continue
                    try:
                        cache_frames(session, strat.run_request(session, req, cams))
                    except (LimitError, PreflightError) as e:
                        notes.append(f"{req.id}: refused locally: {e}")
                    save_frames(wd / "frames.json", [session.frames.get(i) for i in session.frames.ids()
                                                     if session.frames.get(i).camera.level > 0])
                state["levels"][key] = "reconstructing"
                write_json(wd / "state.json", state)
            for ch, rq in zip(lr.chunks, lr.recon):
                dest = wd / "chunks" / f"{ch.id}.spz"
                if not dest.is_file() and state["levels"][key] != "merged":
                    try:
                        p = session.recon(rq.id, lv, ch.frame_ids, roi=ch.roi, refine=ch.quality == "refined")
                    except LimitError as e:
                        notes.append(f"{ch.id}: not reconstructed: {e}")
                        continue
                    if p is None:
                        notes.append(f"{ch.id}: reconstruction {rq.id} failed")
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(p, dest)
                if dest.is_file():
                    inputs.append(ChunkInput(ch.id, lv, Region.from_chunk_boxes(ch.box, ch.core_box, ch.margin), dest))
            if state["levels"][key] != "merged":
                stats = _merge(inputs, wd, scene, backend, tier, merge_master, build_manifest, write_manifest)
                state["levels"][key] = "merged"
                state["master"] = True
                write_json(wd / "state.json", state)
                log(f"L{lv}: merged, {sum(s.kept for s in stats):,} splats in {sum(1 for s in stats if s.file)} tiles")
        if in_master and not state.get("master") and (until_level == 0 or not levels):
            stats = _merge(inputs, wd, scene, backend, tier, merge_master, build_manifest, write_manifest)
            state["master"] = True
            write_json(wd / "state.json", state)
    except (BudgetRefused, RunStopped) as e:
        stopped = f"stopped: {e}"
        notes.append(stopped)
        write_json(wd / "state.json", state)
    finally:
        client.close()
    write_report(wd, scene, strategy, backend, prof_name, tier, state, prep, l0reqs, levels, rounds, binding, stats,
                 notes, journal)
    return RunResult(wd, state, stats, time.perf_counter() - t0, stopped=stopped, notes=notes)


def _merge(inputs, wd, scene, backend, tier, merge_master, build_manifest, write_manifest) -> list:
    stats = merge_master(inputs, wd / "master")
    write_json(wd / "master" / "stats.json", [s.to_json() for s in stats])
    write_manifest(wd / "master", build_manifest(scene, stats, backend, tier))
    return stats


def _read_stats(wd) -> list:
    from gigasplat.merge.master import TileStats

    return [TileStats(**d) for d in (read_json(Path(wd) / "master" / "stats.json") or [])]


# ---------------------------------------------------------------- report

def journal_by_level(journal, scene_name: str) -> dict:
    """Last line per key of this scene → {level: {requests, credits_est, states}} (spending states only count)."""
    from gigasplat.jobs.budget import SPENDING_STATES

    out = {}
    for line in journal.last_by_key().values():
        if line.get("scene") != scene_name:
            continue
        d = out.setdefault(int(line["level"]), {"requests": 0, "credits": 0.0, "states": {}})
        d["states"][line["state"]] = d["states"].get(line["state"], 0) + 1
        if line["state"] in SPENDING_STATES:
            d["requests"] += 1
            d["credits"] += float(line.get("credits_est") or 0.0)
    return out


def write_report(wd, scene, strategy, backend, profile, tier, state, prep, l0reqs, levels, rounds, binding, stats,
                 notes, journal) -> Path:
    from gigasplat.merge.manifest import output_licence
    from gigasplat.merge.master import totals
    from gigasplat.plan.estimate import _block, _unverified

    block = _block(prep, strategy, levels, l0reqs, rounds, binding)
    jl = journal_by_level(journal, scene.name)
    kept = {}
    for s in stats:
        kept[s.level] = kept.get(s.level, 0) + s.kept
    lines = [f"# {scene.project} / {scene.name}", "", "## Scene", "",
             f"- mode {scene.mode}, preset {scene.preset}, strategy {strategy}, backend {backend}, profile {profile}",
             f"- scene_hash {state['scene_hash']}, l0_hash {state.get('l0_hash') or '-'}",
             "- levels: " + ", ".join(f"L{k} {v}" for k, v in sorted(state["levels"].items(), key=lambda x: int(x[0]))),
             "", "## Estimate vs journal", "",
             "| level | est. requests | est. credits | journal requests | journal credits | journal states | "
             "est. splats | master splats |", "|---|---|---|---|---|---|---|---|"]
    for r in block["rows"]:
        j = jl.get(r["level"], {"requests": 0, "credits": 0.0, "states": {}})
        st = ", ".join(f"{k} {v}" for k, v in sorted(j["states"].items())) or "-"
        sp = f"{r['splats']:,.0f}" if r["splats"] is not None else "-"
        mark = "" if r["price_known"] else "≥ "
        lines.append(f"| L{r['level']} | {r['requests']} | {mark}{r['credits']:,.0f} | {j['requests']} | "
                     f"{j['credits']:,.0f} | {st} | {sp} | {kept.get(r['level'], 0):,} |")
    lines += ["", "## Relaxations", ""]
    lines += [f"- round {i + 1}: {canonical(r)}" for i, r in enumerate(rounds)] or ["- none"]
    lines += [f"- binding cap: {binding}", "", "## Levels", "", "| level | samples | covered | uncovered | cameras |",
              "|---|---|---|---|---|"]
    for lr in levels:
        n, u = len(lr.cover.samples), len(lr.cover.uncovered_ids)
        lines.append(f"| L{lr.level} | {n:,} | {n - u:,} | {u:,} | {len(lr.cover.cameras)} |")
    lines += ["", "## Chunks", "", "| chunk | level | frames | quality | expected splats | status |",
              "|---|---|---|---|---|---|"]
    merged_ids = {s.chunk_id for s in stats}
    for lr in levels:
        for ch in lr.chunks:
            note = next((n for n in notes if n.startswith(ch.id + ":")), None)
            status = "merged" if ch.id in merged_ids else (note.split(": ", 1)[1] if note else "pending")
            lines.append(f"| {ch.id} | {ch.level} | {len(ch.frame_ids)} | {ch.quality} | {ch.expected_splats:,.0f} | "
                         f"{status} |")
    lines += ["", "## Merge stats", "", "| chunk | level | input | kept | removed | ramped | tile |",
              "|---|---|---|---|---|---|---|"]
    for s in stats:
        lines.append(f"| {s.chunk_id} | {s.level} | {s.input:,} | {s.kept:,} | {s.removed:,} | {s.ramped:,} | "
                     f"{s.file or '-'} |")
    if stats:
        t = totals(stats)
        lines.append(f"| total | | {t['input']:,} | {t['kept']:,} | {t['removed']:,} | {t['ramped']:,} | "
                     f"Σ tiles = Σ inputs − removed: {t['kept'] == t['input'] - t['removed']} |")
    lines += ["", "## UNVERIFIED used", ""]
    lines += [f"- {u['id']}: {u['what']}" for u in _unverified([block], prep)] or ["- none"]
    if notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in notes]
    lines += ["", "## Licence", "", "- code: MIT", f"- outputs: {output_licence(backend, tier)}", ""]
    path = Path(wd) / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------- status

def status_text(workdir) -> str:
    wd = Path(workdir)
    state = read_json(wd / "state.json")
    if state is None:
        raise RunError(f"{wd}/state.json missing: run `gigasplat run <scene.yaml>` first")
    stats = _read_stats(wd)
    levels = ", ".join(f"L{k} {v}" for k, v in sorted(state["levels"].items(), key=lambda x: int(x[0])))
    out = [f"{wd}: backend {state['backend']}, profile {state['profile']}, strategy {state.get('strategy')}",
           f"scene_hash {state['scene_hash']}, l0_hash {state.get('l0_hash') or '-'}", f"levels: {levels or '-'}"]
    from gigasplat.jobs.budget import spent_by
    from gigasplat.jobs.journal import Journal

    spent = spent_by(Journal(wd.parent / "journal.jsonl").last_by_key().values(), state["backend"], state["profile"])
    budget = state.get("budget")
    out.append(f"credits: spent {spent:,.0f} / budget {'-' if budget is None else format(budget, ',.0f')} "
               f"(project {wd.parent.name}, profile {state['profile']}, every run counts)")
    if stats:
        n_tiles = sum(1 for s in stats if s.file)
        size = sum((wd / "master" / s.file).stat().st_size for s in stats if s.file and (wd / "master" / s.file).is_file())
        out.append(f"master: {sum(s.kept for s in stats):,} splats in {n_tiles} tiles, {size / 1e6:.1f} MB")
    return "\n".join(out)
