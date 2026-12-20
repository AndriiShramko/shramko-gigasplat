"""Test guards (spec §0, D6, D19): no network, no money, no real profiles.

Every test runs with ``socket.socket`` and ``socket.create_connection`` raising ``NetworkBlocked`` and with
``GIGASPLAT_PROFILES`` pointing at an empty temp file. ``socket.socketpair`` (the in-process pipe asyncio
event loops create; Windows builds it from ``socket.socket``) stays allowed. Live tests
(``@pytest.mark.live``) run only with ``GIGASPLAT_LIVE=1`` and ``--budget``.
"""
from __future__ import annotations

import os
import socket
import threading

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


def _live_enabled(config) -> bool:
    return os.environ.get("GIGASPLAT_LIVE") == "1" and config.getoption("--budget") is not None


def pytest_collection_modifyitems(config, items):
    if _live_enabled(config):
        return
    skip = pytest.mark.skip(reason="live test: needs GIGASPLAT_LIVE=1 and --budget")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip)


def _patch_sockets(monkeypatch) -> None:
    monkeypatch.setattr(socket, "socket", _GuardedSocket)
    monkeypatch.setattr(socket, "create_connection", _blocked_create_connection)
    monkeypatch.setattr(socket, "socketpair", _socketpair)


@pytest.fixture(autouse=True)
def _guards(request, monkeypatch, tmp_path_factory):
    if request.node.get_closest_marker("live") and _live_enabled(request.config):
        yield  # live: real profiles file, real sockets; the test itself enforces --budget
        return
    empty = tmp_path_factory.mktemp("profiles") / "profiles.toml"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIGASPLAT_PROFILES", str(empty))
    monkeypatch.delenv("GIGASPLAT_LIVE", raising=False)
    _patch_sockets(monkeypatch)
    yield
