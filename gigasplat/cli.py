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
    prep = pipeline.prepare(spec)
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
    for lv, doc in docs.items():
        if level is None or lv == level:
            doc["relaxations"], doc["binding_cap"] = rounds, binding
            path = out / f"level_{lv}.json"
            path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
            typer.echo(f"{path}: {len(doc.get('cameras', []))} cameras, {len(doc['requests'])} requests")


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
    """Build preview.blend: L0, cameras, GSD heat map."""
    _not_built("preview", "S6")


@app.command()
def depth(
    workdir: Path = typer.Argument(..., help="Scene work directory."),
    level: int = typer.Option(..., help="Level whose cameras are rendered."),
    engine: str = typer.Option("numpy", help="numpy | blender"),
    rgb: bool = typer.Option(False, "--rgb", help="Also render RGB."),
) -> None:
    """Render depth EXR (and RGB) at a level's cameras."""
    _not_built("depth", "S6")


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
