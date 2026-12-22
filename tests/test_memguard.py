"""Memory guard: limit, preflight, free-RAM check, and a real child that hits the limit (Windows)."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from gigasplat import memguard

GB = memguard.GB
ALLOC = "import sys; b = bytearray(int(sys.argv[1]) * 1024 * 1024); b[::4096] = b'x' * len(b[::4096]); print('ok')"


def test_default_limit_is_min_of_6_gb_and_40_percent(monkeypatch):
    monkeypatch.delenv(memguard.ENV_LIMIT, raising=False)
    assert memguard.default_limit_bytes(total=16 * GB) == 6 * GB
    assert memguard.default_limit_bytes(total=8 * GB) == int(0.4 * 8 * GB)
    monkeypatch.setenv(memguard.ENV_LIMIT, "3")
    assert memguard.default_limit_bytes(total=64 * GB) == 3 * GB


def test_preflight_refuses_over_display_budget_and_limit():
    ok = memguard.preflight(65 * 22_000, 500_000, limit_bytes=6 * GB)
    assert ok["points"] == 1_430_000 and ok["estimate_bytes"] < 6 * GB
    with pytest.raises(memguard.MemoryBudgetError, match="display budget"):
        memguard.preflight(65 * 921_600, 2_000_000, limit_bytes=6 * GB)  # the walk that froze the laptop
    with pytest.raises(memguard.MemoryBudgetError, match="limit"):
        memguard.preflight(1_900_000, 0, limit_bytes=100 * 1024 ** 2)


def test_require_free_stops_with_a_clear_message(monkeypatch):
    monkeypatch.setattr(memguard, "memory_status", lambda: {"total": 16 * GB, "available": int(1.2 * GB)})
    with pytest.raises(memguard.MemoryBudgetError, match="only 1.2 GB of RAM free, need 2.0 GB"):
        memguard.require_free("import web walk")
    monkeypatch.setattr(memguard, "memory_status", lambda: {"total": 16 * GB, "available": 5 * GB})
    assert memguard.require_free("import web walk") == 5 * GB


@pytest.mark.skipif(os.name != "nt", reason="job objects are Windows")
def test_child_past_the_limit_gets_memory_error_and_returns_fast():
    t0 = time.perf_counter()
    res = memguard.run_limited([sys.executable, "-c", ALLOC, "400"], limit_bytes=150 * 1024 ** 2,
                               capture_output=True, text=True, timeout=60)
    took = time.perf_counter() - t0
    assert res.returncode != 0 and "MemoryError" in res.stderr, res.stderr[-400:]
    assert took < 20, f"the limited child took {took:.1f} s"
    assert res.peak_bytes is not None and res.peak_bytes <= 150 * 1024 ** 2
    # control: the same child under a limit it fits in succeeds
    ok = memguard.run_limited([sys.executable, "-c", ALLOC, "400"], limit_bytes=1 * GB, capture_output=True,
                              text=True, timeout=60)
    assert ok.returncode == 0 and "ok" in ok.stdout
    assert ok.peak_bytes >= 400 * 1024 ** 2


@pytest.mark.skipif(os.name != "nt", reason="job objects are Windows")
def test_job_is_not_kill_on_close():
    job = memguard.Job(512 * 1024 ** 2)
    flags = job.limit_flags()
    assert flags & memguard.LIMIT_PROCESS_MEMORY and not flags & 0x2000  # 0x2000 would kill a detached studio
    assert flags & memguard.LIMIT_BREAKAWAY_OK  # a Studio window may leave a tight parent job (see launch.py)


def test_studio_launch_and_background_runs_go_through_the_guard(monkeypatch, tmp_path):
    from gigasplat.blender import run as brun
    from gigasplat.studio import launch

    seen = {}

    def fake_popen(cmd, limit_bytes=None, **kw):
        seen["studio"] = (cmd, limit_bytes)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(memguard, "popen_limited", fake_popen)
    monkeypatch.setattr(memguard, "require_free", lambda what, min_bytes=None: 8 * GB)
    launch.launch(["blender.exe"], {}, tmp_path, limit_bytes=3 * GB)
    assert seen["studio"] == (["blender.exe"], 3 * GB)

    class Called(Exception):
        pass

    def fake_run(cmd, limit_bytes=None, **kw):
        seen["background"] = cmd
        raise Called

    monkeypatch.setattr(memguard, "run_limited", fake_run)
    exe = tmp_path / "blender.exe"
    exe.write_bytes(b"")
    with pytest.raises(Called):
        brun.run_script(tmp_path / "s.py", {}, tmp_path, blender=exe)
    assert seen["background"][0] == str(exe) and "-b" in seen["background"]


def test_studio_command_opens_one_blend_alone(tmp_path):
    from gigasplat.studio import launch

    blend = tmp_path / "web.blend"
    blend.write_bytes(b"BLENDER")
    exe = tmp_path / "blender.exe"
    exe.write_bytes(b"")
    cmd, _ = launch.studio_command(None, tmp_path / "work", blender=exe, blend=blend)
    assert cmd[1] == str(blend.resolve()) and cmd[2] == "--python"
