"""One lock file per project (review m4): ``work/<project>/run.lock`` holds pid, host and start time, so two processes
never run one project at once (each would get the whole budget, a stale journal snapshot and its own uploads).

A lock whose pid is no longer alive on this host is stale and taken over (printed). A lock of another host, or of a
live pid, refuses the run; the message names the file to delete when no run is active.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path

LOCK_NAME = "run.lock"
UNREADABLE_STALE_S = 30.0  # a lock file nobody finished writing (crash between create and write)


class ProjectLocked(RuntimeError):
    pass


def pid_alive(pid: int) -> bool:
    """True when ``pid`` runs on this machine. Windows: OpenProcess + GetExitCodeProcess (never ``os.kill``, which
    terminates the process there)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: it exists, it is not ours
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class ProjectLock:
    def __init__(self, project_dir):
        self.path = Path(project_dir) / LOCK_NAME
        self.held = False

    def _read(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _stale(self, other: dict | None) -> bool:
        if other is None:
            try:
                return time.time() - self.path.stat().st_mtime > UNREADABLE_STALE_S
            except OSError:
                return True
        return other.get("host") == platform.node() and not pid_alive(int(other.get("pid") or -1))

    def acquire(self, log=None) -> "ProjectLock":
        log = log or (lambda msg: None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        info = {"pid": os.getpid(), "host": platform.node(), "started": time.time()}
        for _ in range(3):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                other = self._read()
                if self._stale(other):
                    log(f"stale lock of pid {(other or {}).get('pid', '?')} removed ({self.path})")
                    self.path.unlink(missing_ok=True)
                    continue
                o = other or {}
                raise ProjectLocked(f"project locked by pid {o.get('pid', '?')} on {o.get('host', '?')} ({self.path}): "
                                    "another gigasplat run is active; delete the file only if no run is") from None
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(info, f)
                f.flush()
                os.fsync(f.fileno())
            self.held = True
            return self
        raise ProjectLocked(f"{self.path}: could not take the project lock")

    def release(self) -> None:
        if not self.held:
            return
        self.held = False
        other = self._read()
        if other is not None and other.get("pid") == os.getpid() and other.get("host") == platform.node():
            self.path.unlink(missing_ok=True)
