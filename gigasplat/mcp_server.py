"""MCP server (spec §8, D10, D19): the CLI commands as MCP tools over stdio.

Each tool runs the same Typer command in-process (one code path: same validation, same messages, same exit codes).
The command output (stdout and stderr) becomes the tool's text; a non-zero exit becomes an error result that starts
with "exit <code>". `run` takes only the mock and local backends: Atlas is paid and is selected only by CLI flags
(D19), so the tool has no profile argument and refuses `backend="atlas"` before anything is loaded.

Tools run one at a time (a lock): the command output is captured by swapping `sys.stdout` and `sys.stderr`, which are
process-wide. The protocol stream itself is the real stdout, opened by the SDK before any tool runs, and every child
process (Blender, splat-transform, build-lod) is started with captured output, so nothing reaches the protocol stream.
"""
from __future__ import annotations

import threading
from typing import Optional

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

TOOLS = ("estimate", "plan", "run", "status", "journal", "preview", "depth", "export", "blender_state",
         "blender_screenshot", "blender_exec")
MCP_BACKENDS = ("mock", "local")

server = MCPServer(
    name="gigasplat",
    instructions=(
        "Shramko Gigasplat: plan, estimate and build detail-controlled Gaussian-splat worlds. Start with `estimate` "
        "(free) on a scene YAML, then `run` on the mock backend, `status`, `preview` (needs Blender) and `export`. "
        "Paths are relative to the server's working directory. Paid Atlas runs are CLI-only (`gigasplat run "
        "--backend atlas --profile <name> --budget <credits>`): this server never calls a paid API. With Blender "
        "open by `gigasplat studio`: `blender_state`, `blender_screenshot` (views overview, focus, camera:<name>) and "
        "`blender_exec` (only with `gigasplat mcp --allow-exec`) drive the window through Python; never use mouse "
        "clicks on Blender. A scene from someone's photo or video is made by skills/splat-scene/SKILL.md, with the programs named there."
    ),
)
_lock = threading.Lock()
_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_LOCAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def invoke(args: list[str]) -> tuple[int, str]:
    """Run `gigasplat <args>` in-process; return (exit code, stdout + stderr in the order written)."""
    from typer.testing import CliRunner

    from gigasplat.cli import app

    with _lock:
        res = CliRunner().invoke(app, args)
    text = res.output
    if res.exception is not None and not isinstance(res.exception, SystemExit):
        text += f"{type(res.exception).__name__}: {res.exception}\n"
    return res.exit_code, text.rstrip("\n")


def _call(args: list[str]) -> str:
    code, text = invoke(args)
    if code != 0:
        raise ToolError(f"exit {code}: gigasplat {' '.join(args)}\n{text}")
    return text


def _opt(args: list[str], flag: str, value) -> list[str]:
    return args if value is None else [*args, flag, str(value)]


@server.tool(annotations=_READ_ONLY)
def estimate(scene: str, strategy: Optional[str] = None, field_only: bool = False, as_json: bool = False) -> str:
    """Free estimate of a scene YAML: per level cameras, requests, slots, chunks, splats, credits, USD (no API call).

    strategy: anchored-batches | long-rollout | chisel-depth | all. field_only: detail field only (area, GSD and
    splats per tier). as_json: machine-readable output."""
    args = _opt(["estimate", scene], "--strategy", strategy)
    return _call(args + ["--field-only"] * field_only + ["--json"] * as_json)


@server.tool(annotations=_LOCAL)
def plan(scene: str, level: Optional[int] = None, work: str = "work") -> str:
    """Write <work>/<project>/<scene>/plan/level_<l>.json (cameras, batches, chunks) and the plan inputs (no API
    call)."""
    return _call(_opt(["plan", scene, "--work", work], "--level", level))


@server.tool(annotations=_LOCAL)
def run(scene: str, backend: Optional[str] = None, budget: Optional[float] = None, strategy: Optional[str] = None,
        until: Optional[str] = None, retry_failed: bool = False, work: str = "work") -> str:
    """Run the pipeline on the mock (default) or local backend: L0, levels, chunk reconstruction, master tiles,
    manifest, report.md. Resumes from the journal; a finished work dir makes no call.

    backend: mock | local (Atlas is refused here: paid runs are CLI-only). budget: hard cap in mock credits
    (default 10^9). until: L0 or L<n>."""
    if backend is not None and backend not in MCP_BACKENDS:
        raise ToolError(f"MCP refuses backend {backend!r}: only mock or local here. Paid Atlas runs are CLI-only: "
                        "gigasplat run <scene> --backend atlas --profile <name> --budget <credits> (D19)")
    args = ["run", scene, "--work", work]
    for flag, value in (("--backend", backend), ("--budget", budget), ("--strategy", strategy), ("--until", until)):
        args = _opt(args, flag, value)
    return _call(args + ["--retry-failed"] * retry_failed)


@server.tool(annotations=_READ_ONLY)
def status(workdir: str) -> str:
    """Scene state and level progress of a scene work directory (work/<project>/<scene>)."""
    return _call(["status", workdir])


@server.tool(annotations=_READ_ONLY)
def journal(profile: Optional[str] = None, work: str = "work") -> str:
    """Ledger: estimated credits summed by profile, task and state over work/**/journal.jsonl."""
    return _call(_opt(["journal", "--work", work], "--profile", profile))


@server.tool(annotations=_LOCAL)
def preview(workdir: str) -> str:
    """Build <workdir>/preview.blend and thumbs/*.png in headless Blender: L0, cameras per level, GSD heat map,
    master tiles (needs `plan` or `run` first and Blender 5.x)."""
    return _call(["preview", workdir])


@server.tool(annotations=_LOCAL)
def depth(workdir: str, level: int, engine: str = "numpy", rgb: bool = False) -> str:
    """Render depth EXR (and RGB with rgb=true) at a level's cameras into <workdir>/depth and <workdir>/rgb.

    engine: numpy | blender."""
    return _call(["depth", workdir, "--level", str(level), "--engine", engine] + ["--rgb"] * rgb)


@server.tool(annotations=_LOCAL)
def export(workdir: str, to: str, frame: str = "atlas") -> str:
    """Export the master tiles to <workdir>/export/: to = spz | sog | rad, frame = atlas | blender. SOG needs
    splat-transform (npm ci), RAD needs Spark build-lod; a missing tool gives exit 3 "skipped"."""
    return _call(["export", workdir, "--to", to, "--frame", frame])


# ------------------------------------------------------------------ the open Blender window (agent bridge, D27)
ALLOW_EXEC = False  # `gigasplat mcp --allow-exec`


def _bridge(fn, *args):
    from gigasplat.studio.client import BridgeError

    try:
        return fn(*args)
    except BridgeError as e:
        raise ToolError(str(e)) from None


@server.tool(annotations=_READ_ONLY)
def blender_state(work: str = "work") -> str:
    """JSON state of the open Blender of `gigasplat studio`: scene file, panel message, estimate lines, plan summary,
    collections, 3D view (camera, sidebar tab). Needs the agent bridge (on by default in `gigasplat studio`)."""
    import json

    from gigasplat.studio import client

    return json.dumps(_bridge(client.state, work), indent=1, ensure_ascii=False)


@server.tool(annotations=_LOCAL, structured_output=False)
def blender_screenshot(path: str, view: Optional[str] = None, area: bool = False, work: str = "work"):
    """Save a PNG of the open Blender window and return it as an image. view: overview (all objects) | focus (the
    detail objects) | camera:<name> (through a planned camera). area: only the 3D view, not the whole window."""
    import json

    from mcp.server.mcpserver import Image

    from gigasplat.studio import client

    res = _bridge(client.screenshot, path, view, area, work)
    return [json.dumps(res), Image(path=res["path"])]


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False))
def blender_exec(code: str, limit_s: Optional[float] = None, work: str = "work") -> str:
    """Run Python inside the open Blender window (bpy, bridge, shot, view, state, area, region, rv3d defined) and
    return its output. Refused unless the server was started with `gigasplat mcp --allow-exec`. limit_s: time limit
    (default 60, at most 600)."""
    if not ALLOW_EXEC:
        raise ToolError("blender_exec is off: this MCP server was started without --allow-exec (restart it with "
                        "`gigasplat mcp --allow-exec`); blender_state and blender_screenshot work without it")
    from gigasplat.studio import client

    r = _bridge(client.exec_code, code, work, limit_s)
    if r["status"] != "ok":
        raise ToolError(f"{r['status']} after {r['seconds']} s:\n{r['output']}")
    return r["output"]


def main() -> None:
    """Serve over stdio (`gigasplat mcp`)."""
    server.run("stdio")
