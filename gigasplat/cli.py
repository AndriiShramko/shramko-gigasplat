"""Command line (spec §8). S1: every command is a stub that exits 2 with the stage that builds it."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

app = typer.Typer(
    name="gigasplat",
    help="Shramko Gigasplat: plan, estimate and build detail-controlled Gaussian-splat worlds (Atlas API + Blender).",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)


def _not_built(command: str, stage: str) -> None:
    typer.echo(f"gigasplat {command}: built in {stage}", err=True)
    raise typer.Exit(code=2)


def _load(scene: Path, command: str):
    from gigasplat.scene import load_scene

    try:
        return load_scene(scene)
    except (ValueError, OSError) as e:  # pydantic ValidationError is a ValueError
        typer.echo(f"gigasplat {command}: {scene}: {e}", err=True)
        raise typer.Exit(code=1)


@app.command()
def estimate(
    scene: Path = typer.Argument(..., help="Scene YAML."),
    strategy: Optional[str] = typer.Option(None, help="anchored-batches | long-rollout | chisel-depth | all"),
    field_only: bool = typer.Option(False, "--field-only", help="Detail field only: area, GSD, splats per tier."),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output."),
) -> None:
    """Free estimate: table per level (cameras, requests, slots, chunks, splats, credits, USD)."""
    import json

    from gigasplat.detail.field import field_only_estimate, format_field_only
    from gigasplat.scene import load_l0_splats, load_scene

    spec = _load(scene, "estimate")
    if not field_only:
        from gigasplat.plan.estimate import estimate_scene, format_estimate
        try:
            est = estimate_scene(spec, strategy)
        except ValueError as e:
            typer.echo(f"gigasplat estimate: {e}", err=True)
            raise typer.Exit(code=1)
        typer.echo(json.dumps(est, indent=2, default=str) if as_json else format_estimate(est))
        if est["refused"]:
            raise typer.Exit(code=1)
        return
    splats = load_l0_splats(spec)
    if splats is None:
        typer.echo("gigasplat estimate --field-only: no L0 splats yet (l0.source generate needs the API first; "
                   "use l0.source synthetic or ply, or inputs.scan)", err=True)
        raise typer.Exit(code=1)
    est = field_only_estimate(spec, splats)
    typer.echo(json.dumps(est, indent=2) if as_json else format_field_only(est))


@app.command()
def plan(
    scene: Path = typer.Argument(..., help="Scene YAML."),
    level: Optional[int] = typer.Option(None, help="Plan one level only."),
    work: Path = typer.Option(Path("work"), help="Work root."),
) -> None:
    """Write plan/level_<l>.json (cameras, batches, chunks)."""
    import json

    from gigasplat.plan import pipeline
    from gigasplat.plan.estimate import l0_json, level_json, plan_with_caps
    from gigasplat.plan.relax import CapsRefused

    spec = _load(scene, "plan")
    from gigasplat.scene import load_l0_splats

    splats = load_l0_splats(spec)
    prep = pipeline.prepare(spec, splats)
    if not prep.has_l0:
        typer.echo("gigasplat plan: levels need L0 (l0.source generate needs the API first)", err=True)
        raise typer.Exit(code=1)
    strategy = "chisel-depth" if spec.mode == "restyle" else spec.strategy
    l0reqs = pipeline.l0_requests(prep)
    try:
        levels, rounds, binding = plan_with_caps(prep, strategy, l0reqs)
    except CapsRefused as e:
        typer.echo(f"gigasplat plan: refused: {e.reason}", err=True)
        raise typer.Exit(code=1)
    out = work / spec.project / spec.name / "plan"
    out.mkdir(parents=True, exist_ok=True)
    docs = {0: l0_json(prep, l0reqs)} | {lr.level: level_json(lr, strategy) for lr in levels}
    if level is not None and level not in docs:
        typer.echo(f"gigasplat plan: level {level} not planned (levels 0…{max(docs)})", err=True)
        raise typer.Exit(code=1)
    _write_plan_inputs(spec, prep, splats, out.parent)
    for lv, doc in docs.items():
        if level is None or lv == level:
            doc["relaxations"], doc["binding_cap"] = rounds, binding
            path = out / f"level_{lv}.json"
            path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
            typer.echo(f"{path}: {len(doc.get('cameras', []))} cameras, {len(doc['requests'])} requests")


def _write_plan_inputs(spec, prep, splats, workdir: Path) -> None:
    """What ``preview`` and ``depth`` read: plan/samples.npz and the L0 (plan/l0.ply, or plan/l0_source.json for a
    PLY input, which is not copied)."""
    import json

    from gigasplat.geometry.ply import write_ply
    from gigasplat.workdir import plan_dir, write_samples

    f = prep.params.factor
    write_samples(workdir, prep.proxy.id, prep.proxy.pos, prep.g_mm, prep.s_m / f)
    src = None if spec.l0.source == "synthetic" else (spec.l0.ply if spec.l0.source == "ply" else spec.inputs.scan)
    (plan_dir(workdir) / "l0_source.json").unlink(missing_ok=True)
    if src is not None and Path(src).suffix.lower() == ".ply":
        (plan_dir(workdir) / "l0_source.json").write_text(json.dumps({"ply": str(Path(src).resolve())}), encoding="utf-8")
    else:
        write_ply(plan_dir(workdir) / "l0.ply", splats)


@app.command()
def run(
    scene: Path = typer.Argument(..., help="Scene YAML."),
    backend: Optional[str] = typer.Option(None, help="mock | local | atlas (atlas needs --profile and --budget)."),
    profile: Optional[str] = typer.Option(None, help="Profile name in ~/.gigasplat/profiles.toml (atlas only)."),
    budget: Optional[float] = typer.Option(None, help="Hard credit cap for this run."),
    strategy: Optional[str] = typer.Option(None, help="Generation strategy override."),
    until: Optional[str] = typer.Option(None, help="Stop after L0 or L<n>."),
    retry_failed: bool = typer.Option(False, "--retry-failed", help="Retry failed requests with a new key and budget check."),
) -> None:
    """Run the pipeline (mock by default)."""
    _not_built("run", "S7")


@app.command()
def status(workdir: Path = typer.Argument(..., help="Scene work directory.")) -> None:
    """Show scene state and level progress."""
    _not_built("status", "S7")


@app.command()
def journal(
    profile: Optional[str] = typer.Option(None, help="Only this profile."),
    work: Path = typer.Option(Path("work"), help="Work root to scan."),
) -> None:
    """Ledger: credits_est summed by profile, task and state over work/**/journal.jsonl."""
    _not_built("journal", "S7")


@app.command()
def preview(workdir: Path = typer.Argument(..., help="Scene work directory.")) -> None:
    """Build preview.blend: L0, cameras, GSD heat map (needs `gigasplat plan` and Blender)."""
    from gigasplat.blender.build_preview import build_preview
    from gigasplat.blender.run import BlenderError, BlenderNotFound
    from gigasplat.workdir import WorkdirError

    try:
        res = build_preview(workdir)
    except (BlenderNotFound, BlenderError, WorkdirError) as e:
        typer.echo(f"gigasplat preview: {e}", err=True)
        raise typer.Exit(code=1)
    cams = ", ".join(f"{k} {v}" for k, v in res["levels"].items())
    typer.echo(f"{res['blend']}: L0 {res['l0_splats']:,} splats, {res['samples']:,} samples (target GSD "
               f"{res['gsd_mm'][0]:.1f}-{res['gsd_mm'][1]:.1f} mm, {res['uncovered']:,} uncovered), cameras {cams}; "
               f"Blender {res['blender']} {res['wall_seconds']:.1f} s")
    for p in res["thumbs"]:
        typer.echo(p)


@app.command()
def depth(
    workdir: Path = typer.Argument(..., help="Scene work directory."),
    level: int = typer.Option(..., help="Level whose cameras are rendered."),
    engine: str = typer.Option("numpy", help="numpy | blender"),
    rgb: bool = typer.Option(False, "--rgb", help="Also render RGB."),
) -> None:
    """Render depth EXR (and RGB) at a level's cameras into <workdir>/depth and <workdir>/rgb."""
    import time

    from gigasplat.blender.run import BlenderError, BlenderNotFound
    from gigasplat.workdir import WorkdirError, level_cameras, world_plys

    if engine not in ("numpy", "blender"):
        typer.echo("gigasplat depth: --engine must be numpy or blender", err=True)
        raise typer.Exit(code=2)
    t0 = time.perf_counter()
    try:
        cams, plys = level_cameras(workdir, level), world_plys(workdir, level)
        if engine == "numpy":
            from gigasplat.geometry.ply import read_ply
            from gigasplat.geometry.render import render, write_frame
            from gigasplat.geometry.splats import Splats

            splats = Splats.concat([read_ply(p) for p in plys])
            for c in cams:
                rgb_img, z = render(splats, c)
                write_frame(rgb_img if rgb else None, z, workdir, c.id, "numpy")
            methods = {"numpy": len(cams)}
        else:
            from gigasplat.blender.render_depth import BATCH, depth_log, render_depth

            for k in range(0, len(cams), BATCH):
                render_depth(plys, cams[k:k + BATCH], workdir, rgb=rgb)
            log = depth_log(workdir)["cameras"]
            methods = {}
            for c in cams:
                methods[log[c.id]["method"]] = methods.get(log[c.id]["method"], 0) + 1
    except (BlenderNotFound, BlenderError, WorkdirError) as e:
        typer.echo(f"gigasplat depth: {e}", err=True)
        raise typer.Exit(code=1)
    how = ", ".join(f"{k} {v}" for k, v in methods.items())
    typer.echo(f"{workdir / 'depth'}: {len(cams)} cameras of level {level} ({how}) from {len(plys)} PLY in "
               f"{time.perf_counter() - t0:.1f} s")


@app.command()
def export(
    workdir: Path = typer.Argument(..., help="Scene work directory."),
    to: str = typer.Option(..., help="spz | sog | rad"),
    frame: str = typer.Option("atlas", help="atlas | blender"),
) -> None:
    """Export the master tiles."""
    _not_built("export", "S7")


@app.command()
def doctor(profile: Optional[str] = typer.Option(None, help="Profile for the authenticated read.")) -> None:
    """GET /health, then with a profile GET /operations?pageSize=1 (never a paid call)."""
    _not_built("doctor", "S9")


@app.command()
def mcp() -> None:
    """Start the stdio MCP server."""
    _not_built("mcp", "S8")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
