"""S11b agent bridge: `gigasplat blender exec|shot|state` and the MCP tools `blender_*` against a real Blender.

Background Blender has no timers, so the end-to-end test starts `startup.py` (the `gigasplat studio` script) and then
`bridge.serve()`, which runs the same tick in the foreground. The startup JSON carries the venv Python; the Blender
process gets an environment without GIGASPLAT_PYTHON, as when Blender is started by hand. The tick-level checks
(time limit, output cap, stale token, views, splash) are in `tests/test_studio.py` (one session for the module).
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from mcp import Client
from typer.testing import CliRunner

from gigasplat import mcp_server
from gigasplat.blender.run import find_blender
from gigasplat.cli import app
from gigasplat.studio import client

REPO = Path(__file__).resolve().parents[1]
BLENDER = find_blender()


def mcp_calls(*steps):
    async def go():
        async with Client(mcp_server.server) as c:
            return [await c.call_tool(name, args) for name, args in steps]
    return asyncio.run(go())


def text(result) -> str:
    return "\n".join(b.text for b in result.content if getattr(b, "type", "") == "text")


def test_no_live_bridge_is_a_clear_error_and_exec_needs_allow_exec(tmp_path, monkeypatch):
    work = tmp_path / "work"
    r = CliRunner().invoke(app, ["blender", "state", "--work", str(work)])
    assert r.exit_code == 2 and "no Blender bridge" in r.output, r.output
    closed = subprocess.Popen([sys.executable, "-c", ""])      # a number made up here may belong to a living program, and that one is waited for
    closed.wait()
    folder = work / "bridge" / str(closed.pid)
    (folder / "in").mkdir(parents=True)
    (folder / client.HEARTBEAT).write_text(f"{time.time() - 60:.3f}", encoding="utf-8")
    (work / "bridge" / client.POINTER).write_text(json.dumps({"pid": closed.pid, "folder": str(folder),
                                                              "token": "0" * 16}), encoding="utf-8")
    t0 = time.monotonic()
    r = CliRunner().invoke(app, ["blender", "exec", "-", "--work", str(work)], input="print(1)")
    assert r.exit_code == 2 and "not answering" in r.output and time.monotonic() - t0 < 2, r.output
    assert not list((folder / "in").iterdir())  # nothing queued for a dead window
    r = CliRunner().invoke(app, ["blender", "shot", str(tmp_path / "x.png"), "--view", "side", "--work", str(work)])
    assert r.exit_code == 2 and "unknown view" in r.output
    monkeypatch.setattr(mcp_server, "ALLOW_EXEC", False)
    (refused,) = mcp_calls(("blender_exec", {"code": "print(1)", "work": str(work)}))
    assert refused.is_error and "--allow-exec" in text(refused)


def test_a_busy_window_gets_time_and_a_closed_one_does_not(tmp_path):
    folder = tmp_path / "bridge" / "1"
    folder.mkdir(parents=True)
    beat = folder / client.HEARTBEAT
    beat.write_text(f"{time.time() - 60:.3f}", encoding="utf-8")
    pointer = tmp_path / "bridge" / client.POINTER
    pointer.write_text(json.dumps({"pid": os.getpid(), "folder": str(folder), "token": "0" * 16}), encoding="utf-8")
    threading.Timer(1.0, lambda: beat.write_text(f"{time.time():.3f}", encoding="utf-8")).start()
    assert client.awake_session(tmp_path)["pid"] == os.getpid()
    beat.write_text(f"{time.time() - 60:.3f}", encoding="utf-8")
    with pytest.raises(client.BridgeError):
        client.awake_session(tmp_path, patience_s=0.2)
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    pointer.write_text(json.dumps({"pid": done.pid, "folder": str(folder), "token": "0" * 16}), encoding="utf-8")
    t0 = time.monotonic()
    with pytest.raises(client.BridgeError):
        client.awake_session(tmp_path)
    assert time.monotonic() - t0 < 2


@pytest.mark.blender
def test_bridge_end_to_end_cli_and_mcp(tmp_path, monkeypatch):
    if BLENDER is None:
        pytest.skip("no Blender: set GIGASPLAT_BLENDER or put blender on PATH")
    work = tmp_path / "work"
    args = tmp_path / "studio_startup.json"
    args.write_text(json.dumps({"scene": None, "work": str(work), "bridge": True, "python": sys.executable,
                                "repo": str(REPO)}), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("GIGASPLAT_PYTHON", "GIGASPLAT_REPO")}
    proc = subprocess.Popen([str(BLENDER), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                             str(REPO / "gigasplat" / "studio" / "startup.py"), "--python-expr",
                             "from gigasplat.studio import bridge; bridge.serve(90)", "--", str(args)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", env=env)
    try:
        t0 = time.monotonic()
        while True:
            try:
                client.find_session(work)
                break
            except client.BridgeError:
                assert time.monotonic() - t0 < 60 and proc.poll() is None, "bridge did not come up"
                time.sleep(0.1)
        cli = CliRunner()
        r = cli.invoke(app, ["blender", "state", "--work", str(work)])
        assert r.exit_code == 0, r.output
        st = json.loads(r.output)
        assert st["bridge"]["pid"] == proc.pid and st["config"]["python"] == sys.executable, st
        r = cli.invoke(app, ["blender", "exec", "-", "--work", str(work)],
                       input="import os\nprint(os.environ.get('GIGASPLAT_PYTHON'))\n")
        assert r.exit_code == 0 and r.output.strip() == sys.executable, r.output  # from the JSON, not inherited
        bad = tmp_path / "bad.py"
        bad.write_text("raise SystemExit(3)\n", encoding="utf-8")
        r = cli.invoke(app, ["blender", "exec", str(bad), "--work", str(work)])
        assert r.exit_code == 1 and "SystemExit" in r.output, r.output
        r = cli.invoke(app, ["blender", "shot", str(tmp_path / "w.png"), "--work", str(work)])
        assert r.exit_code == 2 and "background" in r.output, r.output  # still alive after SystemExit
        monkeypatch.setattr(mcp_server, "ALLOW_EXEC", True)
        state, ran = mcp_calls(("blender_state", {"work": str(work)}),
                               ("blender_exec", {"code": "print(len(bpy.data.objects))", "work": str(work)}))
        assert not state.is_error and json.loads(text(state))["bridge"]["pid"] == proc.pid
        assert not ran.is_error and text(ran).strip() == "0", text(ran)  # startup removed the default objects
        r = cli.invoke(app, ["blender", "exec", "-", "--work", str(work)], input="bridge.stop()\nprint('bye')\n")
        assert r.exit_code == 0 and r.output.strip() == "bye"
        out, _ = proc.communicate(timeout=30)
        assert proc.returncode == 0, out[-2000:]
        assert not (work / "bridge" / client.POINTER).exists()
    finally:
        if proc.poll() is None:
            proc.kill()
