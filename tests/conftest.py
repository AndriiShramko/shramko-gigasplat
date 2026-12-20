"""Test guards (spec §0, D6, D19): no network, no money, no real profiles.

Every test and every fixture of any scope runs with ``socket.socket`` and ``socket.create_connection`` raising
``NetworkBlocked`` and with ``GIGASPLAT_PROFILES`` pointing at an empty temp file (installed in ``pytest_configure``). ``socket.socketpair`` (the in-process pipe asyncio
event loops create; Windows builds it from ``socket.socket``) stays allowed. Live tests
(``@pytest.mark.live``) run only with ``GIGASPLAT_LIVE=1`` and ``--budget``.
"""
from __future__ import annotations

import os
import shutil
import socket
import tempfile
import threading
from pathlib import Path

import pytest

_ORIG_SOCKET = socket.socket
_ORIG_SOCKETPAIR = socket.socketpair
_local = threading.local()


class NetworkBlocked(RuntimeError):
    pass


class _GuardedSocket(_ORIG_SOCKET):
    def __init__(self, *args, **kwargs):
        if not getattr(_local, "socketpair", False):
            raise NetworkBlocked("network is blocked in tests (socket.socket)")
        super().__init__(*args, **kwargs)


def _blocked_create_connection(*args, **kwargs):
    raise NetworkBlocked("network is blocked in tests (socket.create_connection)")


def _socketpair(*args, **kwargs):
    _local.socketpair = True
    try:
        return _ORIG_SOCKETPAIR(*args, **kwargs)
    finally:
        _local.socketpair = False


def pytest_addoption(parser):
    parser.addoption("--budget", type=float, default=None, help="credit cap for live tests (GIGASPLAT_LIVE=1)")


_GUARDED = {"socket": _GuardedSocket, "create_connection": _blocked_create_connection, "socketpair": _socketpair}
_SAVED: dict = {}


def _live_enabled(config) -> bool:
    return bool(getattr(config, "_gigasplat_live", False))


def pytest_configure(config):
    """Review M4: the socket block and the empty profiles file are installed once per session, before any fixture of
    any scope (module and session fixtures included); only ``live`` tests with GIGASPLAT_LIVE=1 and --budget opt out,
    in their own function-scoped fixture."""
    config._gigasplat_live = os.environ.get("GIGASPLAT_LIVE") == "1" and config.getoption("--budget") is not None
    _SAVED["env"] = {k: os.environ.get(k) for k in ("GIGASPLAT_PROFILES", "GIGASPLAT_LIVE")}
    _SAVED["socket"] = {name: getattr(socket, name) for name in _GUARDED}
    _SAVED["dir"] = tempfile.mkdtemp(prefix="gigasplat-profiles-")
    empty = Path(_SAVED["dir"]) / "profiles.toml"
    empty.write_text("", encoding="utf-8")
    _SAVED["empty"] = str(empty)
    os.environ["GIGASPLAT_PROFILES"] = str(empty)
    os.environ.pop("GIGASPLAT_LIVE", None)
    for name, value in _GUARDED.items():
        setattr(socket, name, value)


def pytest_unconfigure(config):
    if "socket" not in _SAVED:
        return
    for name, value in _SAVED.pop("socket").items():
        setattr(socket, name, value)
    for k, v in _SAVED.pop("env").items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(_SAVED.pop("dir"), ignore_errors=True)


def pytest_collection_modifyitems(config, items):
    if _live_enabled(config):
        return
    skip = pytest.mark.skip(reason="live test: needs GIGASPLAT_LIVE=1 and --budget")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _guards(request, monkeypatch):
    if request.node.get_closest_marker("live") and _live_enabled(request.config):
        # live: real profiles file, real sockets; the test itself enforces --budget
        for name, value in _SAVED["socket"].items():
            monkeypatch.setattr(socket, name, value)
        env = _SAVED["env"]
        if env["GIGASPLAT_PROFILES"] is None:
            monkeypatch.delenv("GIGASPLAT_PROFILES", raising=False)
        else:
            monkeypatch.setenv("GIGASPLAT_PROFILES", env["GIGASPLAT_PROFILES"])
        monkeypatch.setenv("GIGASPLAT_LIVE", "1")
        yield
        return
    # a check, not the install: put the session guards back if a test or fixture moved them
    for name, value in _GUARDED.items():
        monkeypatch.setattr(socket, name, value)
    monkeypatch.setenv("GIGASPLAT_PROFILES", _SAVED["empty"])
    monkeypatch.delenv("GIGASPLAT_LIVE", raising=False)
    yield
