import asyncio
import os
import socket
from pathlib import Path

import httpx
import pytest

from conftest import NetworkBlocked
from gigasplat.jobs.profiles import load_profiles


# Loopback discard port: even without the guard (negative control) nothing leaves the machine.
TARGET = ("127.0.0.1", 9)


def test_socket_blocked():
    with pytest.raises(NetworkBlocked):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with pytest.raises(NetworkBlocked):
        socket.create_connection(TARGET, timeout=1)


def test_httpx_blocked():
    with pytest.raises(NetworkBlocked):
        httpx.get(f"http://{TARGET[0]}:{TARGET[1]}/health", timeout=1)


def test_event_loop_still_works():
    # asyncio's self-pipe uses socketpair; MCP tests (S8) need an event loop
    assert asyncio.run(asyncio.sleep(0, result=7)) == 7


def test_profiles_empty():
    path = Path(os.environ["GIGASPLAT_PROFILES"])
    assert path.exists() and path.read_text(encoding="utf-8") == ""
    assert path.resolve() != (Path.home() / ".gigasplat" / "profiles.toml").resolve()
    assert load_profiles() == {}
    assert "GIGASPLAT_LIVE" not in os.environ


@pytest.mark.live
def test_live_marker_is_skipped_offline():
    pytest.fail("a live test ran without GIGASPLAT_LIVE=1 and --budget")
