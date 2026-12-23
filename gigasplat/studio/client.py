"""Agent side of the Blender bridge (``bridge.py``): run Python inside the open Blender window through files, no mouse.

Standard library only, so Blender's own Python can import it too (the bridge shares the names below). Protocol:

- ``<work>/bridge/current.json`` points at the live session: ``{"pid", "folder", "token", "started", ...}``; the
  folder is ``<work>/bridge/<pid>/`` with ``in/``, ``out/`` and a ``heartbeat`` file (time.time() as text, rewritten
  about once a second by the bridge timer).
- A request is ``in/<token>-<id>.py`` (written as ``.tmp``, then renamed); the answer is ``out/<token>-<id>.json``:
  ``{"status": "ok" | "error" | "timeout" | "refused", "output": str, "seconds": float, "truncated": int}``.
- A request named with another session's token is refused without running, so a client holding a stale pointer
  cannot talk to a new window that got the same pid.
- The first line ``# limit_s: <seconds>`` of a request sets its time limit (bridge default 60 s, at most 600 s).
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

POINTER, HEARTBEAT = "current.json", "heartbeat"
NAME_RE = re.compile(r"^([0-9a-f]{16})-([0-9a-f]{8,32})$")
LIMIT_RE = re.compile(r"^#\s*limit_s:\s*([0-9.]+)\s*$")
STALE_S = 10.0  # a heartbeat older than this: no live Blender behind the pointer
JSON_MARK = "GIGASPLAT_JSON "


class BridgeError(RuntimeError):
    """No live bridge, no answer in time, or a bad request (exit 2 of ``gigasplat blender``)."""


def bridge_root(work="work") -> Path:
    return Path(work).resolve() / "bridge"


def check_view(view: str | None) -> str | None:
    """Named views of ``shot``: overview (all objects), focus (the detail objects), camera:<object name>."""
    if view is None or view in ("overview", "focus") or (view.startswith("camera:") and view[7:].strip()):
        return view
    raise BridgeError(f"unknown view {view!r}: use overview, focus or camera:<camera name>")


def find_session(work="work", stale_s: float | None = STALE_S) -> dict:
    """The live session behind ``<work>/bridge/current.json``; BridgeError if there is none or it stopped beating."""
    ptr = bridge_root(work) / POINTER
    if not ptr.is_file():
        raise BridgeError(f"no Blender bridge: {ptr} is missing. Start Blender with `gigasplat studio` (or click "
                          "'Start agent bridge' in the Gigasplat tab of an installed add-on)")
    s = json.loads(ptr.read_text(encoding="utf-8"))
    if stale_s is not None:
        hb = Path(s["folder"]) / HEARTBEAT
        try:
            age = time.time() - float(hb.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            age = None
        if age is None or age > stale_s:
            seen = "never" if age is None else f"{age:.0f} s ago"
            raise BridgeError(f"the Blender bridge of pid {s['pid']} is not answering (last heartbeat {seen}): "
                              f"Blender was closed or is busy; start it again with `gigasplat studio`")
    return s


def awake_session(work="work", patience_s: float = 90.0) -> dict:
    """``find_session``, but a window whose process still runs may be loading or drawing: it gets time to beat again. A closed one fails at once."""
    from gigasplat.jobs.lock import pid_alive      # agent side only: Blender's own Python never comes here

    t0 = time.monotonic()
    while True:
        try:
            return find_session(work)
        except BridgeError:
            ptr = bridge_root(work) / POINTER
            if not ptr.is_file() or not pid_alive(int(json.loads(ptr.read_text(encoding="utf-8"))["pid"])) or time.monotonic() - t0 > patience_s:
                raise
        time.sleep(0.5)


def submit(session: dict, code: str, limit_s: float | None = None) -> str:
    """Put one request into the session's inbox; return its name (answer: ``result(session, name)``)."""
    name = f"{session['token']}-{uuid.uuid4().hex[:12]}"
    inbox = Path(session["folder"]) / "in"
    head = f"# limit_s: {float(limit_s):g}\n" if limit_s is not None else ""
    tmp = inbox / (name + ".tmp")
    tmp.write_text(head + code, encoding="utf-8")
    os.replace(tmp, inbox / (name + ".py"))
    return name


def result(session: dict, name: str) -> dict | None:
    p = Path(session["folder"]) / "out" / (name + ".json")
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    p.unlink()
    return data


def send(code: str, work="work", limit_s: float | None = None, wait_s: float | None = None,
         poll_s: float = 0.1) -> dict:
    """Run ``code`` in the live Blender and wait for its answer (default wait: the time limit + 30 s)."""
    s = awake_session(work)
    name = submit(s, code, limit_s)
    wait_s = wait_s if wait_s is not None else (limit_s or s.get("limit_s", 60.0)) + 30.0
    t0 = time.monotonic()
    while (r := result(s, name)) is None:
        if time.monotonic() - t0 > wait_s:
            req = Path(s["folder"]) / "in" / (name + ".py")
            req.unlink(missing_ok=True)
            raise BridgeError(f"Blender (pid {s['pid']}) did not answer within {wait_s:.0f} s")
        time.sleep(poll_s)
    return r


def json_of(r: dict) -> dict:
    """The value a bridge helper printed as ``GIGASPLAT_JSON {...}`` (BridgeError with the output otherwise)."""
    if r["status"] != "ok":
        raise BridgeError(f"{r['status']}: {r['output'].strip()[-2000:]}")
    line = next((ln for ln in reversed(r["output"].splitlines()) if ln.startswith(JSON_MARK)), None)
    if line is None:
        raise BridgeError(f"no answer line in the output: {r['output'][-1000:]}")
    return json.loads(line[len(JSON_MARK):])


def exec_code(code: str, work="work", limit_s: float | None = None) -> dict:
    return send(code, work, limit_s)


def screenshot(png, view: str | None = None, area: bool = False, work="work") -> dict:
    """Save a PNG of the Blender window (``area``: only the 3D view) after applying a named view."""
    view = check_view(view)
    code = (f"import json\nprint({JSON_MARK!r} + json.dumps(bridge.shot({str(Path(png).resolve())!r}, "
            f"view={view!r}, area={bool(area)!r})))\n")
    return json_of(send(code, work))


def state(work="work") -> dict:
    """Scene, message, estimate lines, plan summary, collections and the viewport of the open Blender."""
    return json_of(send(f"import json\nprint({JSON_MARK!r} + json.dumps(bridge.state(), default=str))\n", work))
