"""Command line (spec §8). Commands not built yet exit 2 with the stage that builds them."""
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
    requests: bool = typer.Option(False, "--requests", help="Also list every request in sending order, with its "
                                  "targets, context, slots, credits and documented limits."),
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
        typer.echo(json.dumps(est, indent=2, default=str) if as_json else format_estimate(est, requests=requests))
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
    from gigasplat.pipeline import write_plan_inputs

    write_plan_inputs(spec, prep, splats, out.parent)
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
    budget: Optional[float] = typer.Option(None, help="Hard credit cap of the project and profile, over every run "
                                                       "(spent in the journal + next estimate)."),
    strategy: Optional[str] = typer.Option(None, help="Generation strategy override."),
    until: Optional[str] = typer.Option(None, help="Stop after L0 or L<n>."),
    retry_failed: bool = typer.Option(False, "--retry-failed", help="Retry failed requests with a new key and budget check."),
    accept_unknown_prices: bool = typer.Option(
        False, "--accept-unknown-prices",
        help="atlas: run although some tasks have no published price (guard bound 40 credits per slot)."),
    work: Path = typer.Option(Path("work"), help="Work root."),
) -> None:
    """Run the pipeline (mock by default)."""
    from gigasplat.pipeline import RunError, run_scene

    if backend == "atlas" and (profile is None or budget is None):
        typer.echo("gigasplat run: --backend atlas needs --profile and --budget", err=True)
        raise typer.Exit(code=2)
    if budget is not None:
        from gigasplat.jobs.budget import check_budget

        try:
            check_budget(budget)
        except ValueError as e:
            typer.echo(f"gigasplat run: {e}", err=True)
            raise typer.Exit(code=2)
    spec = _load(scene, "run")
    try:
        res = run_scene(spec, work=work, backend=backend, profile=profile, budget=budget, strategy=strategy,
                        until=until, retry_failed=retry_failed, accept_unknown_prices=accept_unknown_prices,
                        log=lambda m: typer.echo(m, err=True))
    except RunError as e:
        typer.echo(f"gigasplat run: {e}", err=True)
        raise typer.Exit(code=1)
    if res.skipped:
        typer.echo(f"{res.workdir}: nothing to do (every level merged); 0 requests")
    levels = ", ".join(f"L{k} {v}" for k, v in sorted(res.state["levels"].items(), key=lambda x: int(x[0])))
    typer.echo(f"{res.workdir}: levels {levels or '-'}; master {res.master_splats:,} splats in "
               f"{sum(1 for s in res.stats if s.file)} tiles, {res.master_bytes / 1e6:.1f} MB; {res.seconds:.1f} s")
    for n in res.notes:
        typer.echo(f"note: {n}", err=True)
    if res.stopped:
        typer.echo(f"gigasplat run: {res.stopped}", err=True)
        raise typer.Exit(code=1)


@app.command()
def status(workdir: Path = typer.Argument(..., help="Scene work directory.")) -> None:
    """Show scene state and level progress."""
    from gigasplat.pipeline import RunError, status_text

    try:
        typer.echo(status_text(workdir))
    except RunError as e:
        typer.echo(f"gigasplat status: {e}", err=True)
        raise typer.Exit(code=1)


@app.command()
def journal(
    profile: Optional[str] = typer.Option(None, help="Only this profile."),
    work: Path = typer.Option(Path("work"), help="Work root to scan."),
) -> None:
    """Ledger: credits_est summed by profile, task and state over work/**/journal.jsonl."""
    from gigasplat.jobs.ledger import format_ledger, ledger

    typer.echo(format_ledger(ledger(work, profile)))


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
               f"master {res['master_splats']:,} splats in {res['master_tiles']} tiles; "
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
    to: str = typer.Option(..., help="ply | spz | sog | rad"),
    frame: str = typer.Option("atlas", help="atlas | blender"),
) -> None:
    """Export the master tiles."""
    import subprocess

    from gigasplat.export import ExportToolMissing

    if to not in ("ply", "spz", "sog", "rad") or frame not in ("atlas", "blender"):
        typer.echo("gigasplat export: --to ply|spz|sog|rad, --frame atlas|blender", err=True)
        raise typer.Exit(code=2)
    if to == "ply":
        from gigasplat.export import merged_ply as fn
    elif to == "spz":
        from gigasplat.export.spz import export_spz as fn
    elif to == "sog":
        from gigasplat.export.sog import export_sog as fn
    else:
        from gigasplat.export.rad import export_rad as fn
    try:
        out = fn(workdir, frame)
    except ExportToolMissing as e:
        typer.echo(f"gigasplat export: skipped: {e}", err=True)
        raise typer.Exit(code=3)
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as e:
        typer.echo(f"gigasplat export: {e}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"{out}: {out.stat().st_size / 1e6:.1f} MB")


@app.command()
def doctor(profile: Optional[str] = typer.Option(None, help="Profile for the authenticated read.")) -> None:
    """GET /health, then with a profile GET /operations?pageSize=1 (E0; GET only, never a paid call).

    Exit 0 ok, 3 no key (auth skipped; the output names the next step), 1 otherwise."""
    from gigasplat.doctor import run_doctor

    result = run_doctor(profile)
    for line in result.lines:
        typer.echo(line)
    raise typer.Exit(code=result.exit_code)


@app.command()
def studio(
    scene: Optional[Path] = typer.Argument(None, help="Scene YAML to open (optional)."),
    work: Path = typer.Option(Path("work"), help="Work root."),
    install_addon: bool = typer.Option(False, "--install-addon",
                                       help="Install the add-on into your Blender for good, then exit."),
    print_command: bool = typer.Option(False, "--print-command", help="Print the Blender command, start nothing."),
    bridge: bool = typer.Option(True, "--bridge/--no-bridge",
                                help="Agent bridge: lets `gigasplat blender exec|shot|state` drive this window."),
    blend: Optional[Path] = typer.Option(None, "--blend", help="Open this .blend (alone) in the window."),
    mem_limit_gb: Optional[float] = typer.Option(None, "--mem-limit-gb",
                                                 help="Blender's hard committed-memory backstop (default 8 GB); the soft "
                                                      "watchdog saves and quits below 2 GB available."),
    event_simulate: bool = typer.Option(False, "--event-simulate",
                                        help="Test windows only: Blender with --enable-event-simulate (scripts press "
                                             "keys; live input is ignored). Refused for a maintainer's work dir."),
) -> None:
    """Open Blender with the Gigasplat sidebar tab (key N): scene, world, detail, plan, run, export by clicking."""
    from gigasplat import memguard
    from gigasplat.blender.run import BlenderError, BlenderNotFound
    from gigasplat.studio import launch

    try:
        if install_addon:
            res = launch.install_addon()
            typer.echo(f"installed {res['file']} and enabled it in Blender {res['blender']}; "
                       f"open Blender, press N, tab Gigasplat")
            return
        cmd, env = launch.studio_command(scene, work, bridge=bridge, blend=blend, event_simulate=event_simulate)
        if print_command:
            typer.echo(" ".join(f'"{c}"' if " " in c else c for c in cmd))
            return
        limit = int(mem_limit_gb * memguard.GB) if mem_limit_gb else memguard.STUDIO_BACKSTOP_BYTES
        proc = launch.launch(cmd, env, work, limit_bytes=limit, blend=blend)
    except (BlenderNotFound, BlenderError, OSError, memguard.MemoryBudgetError) as e:
        typer.echo(f"gigasplat studio: {e}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Blender started (pid {proc.pid}, memory backstop {limit / memguard.GB:.1f} GB, watchdog on); press N in the 3D view "
               f"and click the Gigasplat tab")


@app.command()
def mcp(
    allow_exec: bool = typer.Option(False, "--allow-exec",
                                    help="Let the blender_exec tool run Python in the open Blender window."),
) -> None:
    """Start the stdio MCP server (tools: estimate, plan, run on mock/local, status, journal, preview, depth,
    export, blender_state, blender_screenshot, blender_exec with --allow-exec)."""
    from gigasplat import mcp_server

    mcp_server.ALLOW_EXEC = allow_exec
    mcp_server.main()


blender_app = typer.Typer(no_args_is_help=True, help=(
    "Drive the open Blender window of `gigasplat studio` through its agent bridge (Python, never the mouse)."))
app.add_typer(blender_app, name="blender")
_WORK_HELP = "Work root of the Blender session (its bridge pointer is <work>/bridge/current.json)."


def _bridge_call(fn, *args, **kw):
    from gigasplat.studio.client import BridgeError

    try:
        return fn(*args, **kw)
    except BridgeError as e:
        typer.echo(f"gigasplat blender: {e}", err=True)
        raise typer.Exit(code=2)


@blender_app.command("exec")
def blender_exec(
    script: str = typer.Argument(..., help="Python file to run inside Blender, or - to read it from stdin."),
    work: Path = typer.Option(Path("work"), help=_WORK_HELP),
    limit: Optional[float] = typer.Option(None, help="Seconds before the bridge stops the script (default 60, "
                                                     "at most 600)."),
) -> None:
    """Run Python inside the open Blender (bpy, bridge, shot, view, state, area, region, rv3d are defined); print
    its output. Exit 1 when the script failed or hit the time limit, 2 when no Blender answers."""
    import sys

    from gigasplat.studio import client

    code = sys.stdin.read() if script == "-" else Path(script).read_text(encoding="utf-8")
    r = _bridge_call(client.exec_code, code, work, limit)
    if r["output"]:
        typer.echo(r["output"].rstrip("\n"))
    if r["status"] != "ok":
        typer.echo(f"[{r['status']}] after {r['seconds']} s", err=True)
        raise typer.Exit(code=1)


@blender_app.command("shot")
def blender_shot(
    png: Path = typer.Argument(..., help="PNG file to write."),
    view: Optional[str] = typer.Option(None, help="overview (all objects) | focus (detail objects) | "
                                                  "camera:<name> (through a planned camera)."),
    area: bool = typer.Option(False, "--area", help="Only the 3D view, not the whole window."),
    work: Path = typer.Option(Path("work"), help=_WORK_HELP),
) -> None:
    """Screenshot of the open Blender window after setting a named view."""
    import json

    from gigasplat.studio import client

    typer.echo(json.dumps(_bridge_call(client.screenshot, png, view, area, work)))


@blender_app.command("state")
def blender_state(work: Path = typer.Option(Path("work"), help=_WORK_HELP)) -> None:
    """JSON: scene, panel message, estimate lines, plan summary, collections and the 3D view of the open Blender."""
    import json

    from gigasplat.studio import client

    typer.echo(json.dumps(_bridge_call(client.state, work), indent=1, ensure_ascii=False))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
