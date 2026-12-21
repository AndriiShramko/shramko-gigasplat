"""Soft memory watchdog of one Studio window (started detached by ``gigasplat.studio.launch``).

Why: a tight hard job limit (3 GB, earlier 1.6 GB) crashed the Studio window inside the graphics driver: the NVIDIA
OpenGL driver commits a lot while the viewport loads image textures, the commit hit the job limit, and Blender died
with a bad_alloc in ``draw::Manager::load_deferred_textures`` (21.12.2026), each time with a crash dialog for the
maintainer. Now a Studio window has only a backstop hard limit (``memguard.STUDIO_BACKSTOP_BYTES``, 8 GB, a runaway)
and this watchdog:

- once a second it reads the system's available memory and the window's private bytes;
- below 1 GB available (or above 6 GB private, before the backstop) it asks Blender through the agent bridge to save
  a copy to ``<blend>.autosave.blend`` and quit;
- it kills the window only if that has not finished within 20 s;
- every action, and the peak private bytes and minimum available memory, go to ``<work>/studio.log``.

    python -m gigasplat.studio.watchdog --pid N --work DIR [--blend FILE]
"""
from __future__ import annotations

import argparse
import os
import signal
import threading
import time
from pathlib import Path

from gigasplat import memguard

GB = memguard.GB
LOW_AVAILABLE = 1 * GB   # below this the window saves and quits (the laptop idles near 2 GB: the window must survive that)
WARN_AVAILABLE = 2 * GB  # logged, nothing done
SOFT_PRIVATE = 6 * GB    # the window alone: save and quit before the 8 GB backstop crashes it
GRACE_S = 20.0           # kill only when save-and-quit has not finished by then


def decide(available: int | None, private: int | None, asked_s: float | None = None, low: int = LOW_AVAILABLE,
           warn: int = WARN_AVAILABLE, soft_private: int = SOFT_PRIVATE, grace_s: float = GRACE_S) -> str:
    """What to do now: ``ok``, ``warn``, ``save_quit``, ``wait`` or ``kill``.

    ``available``: system available memory, ``private``: the window's private bytes (None: unknown), ``asked_s``:
    seconds since save-and-quit was asked (None: not asked yet)."""
    if asked_s is not None:
        return "kill" if asked_s >= grace_s else "wait"
    if available is not None and available < low:
        return "save_quit"
    if private is not None and private >= soft_private:
        return "save_quit"
    if available is not None and available < warn:
        return "warn"
    return "ok"


def autosave_path(blend, work) -> Path:
    if blend:
        b = Path(blend)
        return b.with_name(b.stem + ".autosave.blend")
    return Path(work) / "studio.autosave.blend"


SAVE_QUIT = """import bpy
bpy.ops.wm.save_as_mainfile(filepath={path!r}, copy=True)
print("saved", {path!r})
bpy.ops.wm.quit_blender()
"""


def _gb(x):
    return "n/a" if x is None else f"{x / GB:.2f} GB"


def watch(pid: int, work, blend=None, interval_s: float = 1.0, log=None) -> dict:
    """Watch the window until it ends; return the numbers it saw."""
    from gigasplat.studio import client

    work = Path(work)
    out = log or memguard.append_open(work / "studio.log")

    def say(msg):
        out.write(f"[watchdog {time.strftime('%H:%M:%S')}] {msg}\n")
        out.flush()

    target = autosave_path(blend, work)
    say(f"start: window pid {pid}; save to {target.name} and quit below {_gb(LOW_AVAILABLE)} available or above "
        f"{_gb(SOFT_PRIVATE)} private, kill {GRACE_S:.0f} s later if still open; hard backstop "
        f"{_gb(memguard.STUDIO_BACKSTOP_BYTES)}")
    peak, low_seen, last, asked, t_status, act = 0, None, "ok", None, time.monotonic(), "ok"
    t_said = 0.0

    def save_quit():
        try:
            r = client.send(SAVE_QUIT.format(path=str(target)), work, limit_s=15, wait_s=GRACE_S)
            say(f"bridge answered: {r.get('status')} {r.get('output', '').strip()[-160:]}")
        except Exception as e:  # noqa: BLE001 - the window may be gone or busy; the grace timer decides
            say(f"bridge: {e}")

    while memguard.process_alive(pid):
        avail = memguard.memory_status()["available"]
        priv = memguard.process_private_bytes(pid)
        peak = max(peak, priv or 0)
        low_seen = avail if low_seen is None else min(low_seen, avail)
        now = time.monotonic()
        act = decide(avail, priv, None if asked is None else now - asked)
        if act != last and (act not in ("ok", "warn") or now - t_said >= 30):  # ok/warn flapping: once in 30 s
            t_said = now
            say(f"{act}: available {_gb(avail)}, window private {_gb(priv)}")
        if act == "save_quit" and asked is None:
            asked = now
            say(f"asking the window to save a copy to {target} and quit")
            threading.Thread(target=save_quit, daemon=True).start()
        elif act == "kill":
            say(f"the window did not close within {GRACE_S:.0f} s: killing pid {pid}")
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError as e:
                say(f"kill failed: {e}")
            break
        if now - t_status >= 60:
            t_status = now
            say(f"status: available {_gb(avail)}, window private {_gb(priv)}; peak private {_gb(peak)}, "
                f"minimum available {_gb(low_seen)}")
        last = act
        time.sleep(interval_s)
    say(f"window pid {pid} ended ({'after save-and-quit' if asked else 'closed normally'}): peak private "
        f"{_gb(peak)}, minimum available {_gb(low_seen)}")
    return {"peak_private": peak, "min_available": low_seen, "asked": asked is not None, "last": act}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Soft memory watchdog of one Studio window.")
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--blend", default=None)
    ap.add_argument("--interval", type=float, default=1.0)
    a = ap.parse_args(argv)
    watch(a.pid, a.work, a.blend, a.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
