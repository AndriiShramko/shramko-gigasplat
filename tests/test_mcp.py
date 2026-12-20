"""S8 MCP server (spec §8, D10, D19): in-process client against `gigasplat.mcp_server.server`.

Tool list = the §8 commands with an MCP tool; `estimate` returns what the estimate function returns; `run` refuses
the paid backend before it loads anything (mutant: accept atlas)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import yaml
from mcp import Client

from gigasplat.mcp_server import server

ROOT = Path(__file__).resolve().parents[1]
DRONE = ROOT / "examples" / "egypt-canal" / "drone.yaml"
SECTION8_TOOLS = {"estimate", "plan", "run", "status", "journal", "preview", "depth", "export"}


def calls(*steps):
    """Run (tool, args) steps on one in-process client; return list_tools() and the call results."""
    async def go():
        async with Client(server) as c:
            tools = (await c.list_tools()).tools
            return tools, [await c.call_tool(name, args) for name, args in steps]
    return asyncio.run(go())


def text(result) -> str:
    return "\n".join(b.text for b in result.content if getattr(b, "type", "") == "text")


def small_scene(tmp_path: Path) -> Path:
    data = yaml.safe_load(DRONE.read_text(encoding="utf-8"))
    data["mock"] = {"density_per_m2": 2.0}
    path = tmp_path / "drone.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_tools_estimate_and_atlas_refused(tmp_path):
    scene = small_scene(tmp_path)
    work = tmp_path / "work"
    tools, (est, refused, missing) = calls(
        ("estimate", {"scene": str(scene), "field_only": True, "as_json": True}),
        ("run", {"scene": str(scene), "backend": "atlas", "budget": 1, "work": str(work)}),
        ("status", {"workdir": str(work / "nope")}),
    )
    # tool list = spec §8 (doctor and mcp are CLI only); run has no profile argument
    assert {t.name for t in tools} == SECTION8_TOOLS | {"blender_state", "blender_screenshot", "blender_exec"}
    run_tool = next(t for t in tools if t.name == "run")
    assert "profile" not in run_tool.input_schema["properties"]

    # one estimate call: the same numbers as the estimate function on the same scene
    from gigasplat.detail.field import field_only_estimate
    from gigasplat.scene import load_l0_splats, load_scene

    assert not est.is_error, text(est)
    spec = load_scene(scene)
    expected = json.loads(json.dumps(field_only_estimate(spec, load_l0_splats(spec))))
    assert json.loads(text(est)) == expected

    # run with atlas: refused by the MCP layer, nothing written
    assert refused.is_error
    assert "MCP refuses backend 'atlas'" in text(refused)
    assert not work.exists()

    # a failing command comes back as an error result with its exit code and message
    assert missing.is_error and "exit 1" in text(missing)
