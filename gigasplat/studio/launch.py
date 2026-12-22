"""``gigasplat studio``: Blender with the Gigasplat add-on registered by ``startup.py`` (nothing installed), and
``--install-addon`` for people who want the tab in every Blender session."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STUDIO = Path(__file__).resolve().parent
ADDON_NAME = "gigasplat_studio"


def host_env() -> dict:
    """What the add-on needs to call Gigasplat: this Python (the venv) and the repository."""
    return {"GIGASPLAT_PYTHON": sys.executable, "GIGASPLAT_REPO": str(REPO)}


def studio_command(scene=None, work=Path("work"), blender=None, bridge: bool = True,
                   blend=None, event_simulate: bool = False, pre_python=()) -> tuple[list[str], dict]:
    """Blender command and environment; the startup JSON also carries this Python, the repository and the agent
    bridge switch, so ``blender --python startup.py -- <json>`` started by hand works the same.

    ``event_simulate`` (test windows only, S16 C6): ``--enable-event-simulate``, so ``window.event_simulate`` can
    press keys; such a Blender ignores live keyboard and mouse input, so it is refused for a maintainer's work dir.
    ``pre_python``: scripts run before ``startup.py`` (a test window's key driver)."""
    from gigasplat.blender.run import blender_or_raise

    work = Path(work).resolve()
    if event_simulate and any("maintainer" in p.lower() for p in work.parts):
        raise OSError(f"--event-simulate is for test windows only; {work} is a maintainer's work dir")
    exe = blender_or_raise(blender)
    args = {"scene": str(Path(scene).resolve()) if scene else None, "work": str(work), "bridge": bool(bridge),
            "python": host_env()["GIGASPLAT_PYTHON"], "repo": host_env()["GIGASPLAT_REPO"]}
    if scene and not Path(scene).is_file():
        raise OSError(f"no scene file {scene}")
    work.mkdir(parents=True, exist_ok=True)
    args_path = work / "studio_startup.json"
    args_path.write_text(json.dumps(args), encoding="utf-8")
    if blend and not Path(blend).is_file():
        raise OSError(f"no .blend file {blend}")
    # one heavy world per window: a .blend given here is the only file this window opens
    sim = ["--enable-event-simulate"] if event_simulate else []
    pre = [a for p in pre_python for a in ("--python", str(Path(p).resolve()))]
    cmd = [str(exe), *([str(Path(blend).resolve())] if blend else []), *sim, *pre, "--python",
           str(STUDIO / "startup.py"), "--", str(args_path)]
    return cmd, dict(os.environ, **host_env())


def launch(cmd: list[str], env: dict, work=Path("work"), limit_bytes: int | None = None, blend=None,
           watchdog: bool = True) -> subprocess.Popen:
    """Start Blender and return at once; its console output goes to ``<work>/studio.log``. It refuses to start with
    less than 2 GB of RAM free. The window leaves the job of the command that started it and gets only a backstop
    hard limit (default ``memguard.STUDIO_BACKSTOP_BYTES``, 8 GB): a tight hard limit crashed Blender inside the
    graphics driver (21.12.2026). The soft guard is ``gigasplat.studio.watchdog`` (save, quit below 2 GB available),
    started detached next to the window; both write studio.log."""
    from gigasplat import memguard

    memguard.require_free("gigasplat studio")
    path = Path(work).resolve() / "studio.log"
    path.write_text("", encoding="utf-8")
    log = memguard.append_open(path)  # Blender and the watchdog both append, neither overwrites the other
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    limit = memguard.STUDIO_BACKSTOP_BYTES if limit_bytes is None else limit_bytes
    proc = memguard.popen_limited(cmd, limit, breakaway=True, env=env, stdout=log, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, creationflags=flags)
    if watchdog and getattr(proc, "pid", None):
        log.write(f"[studio] pid {proc.pid}: hard backstop {limit / memguard.GB:.1f} GB, left the parent job: "
                  f"{getattr(proc, 'gigasplat_breakaway', False)}\n")
        log.flush()
        start_watchdog(proc.pid, work, blend)
    return proc


def start_watchdog(pid: int, work, blend=None) -> subprocess.Popen:
    """``python -m gigasplat.studio.watchdog`` detached: it outlives the command and ends with the window."""
    cmd = [sys.executable, "-m", "gigasplat.studio.watchdog", "--pid", str(pid), "--work", str(Path(work).resolve())]
    if blend:
        cmd += ["--blend", str(Path(blend).resolve())]
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(cmd, cwd=str(REPO), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def install_addon(blender=None, env: dict | None = None, timeout_s: float = 110.0) -> dict:
    """Copy ``addon.py`` as ``gigasplat_studio.py`` (plus a JSON with this Python and the repo) into the user's
    Blender add-ons folder, enable it and save the preferences. ``env`` lets tests point Blender at a temp user folder
    (``BLENDER_USER_RESOURCES``)."""
    from gigasplat.blender.run import BlenderError, blender_or_raise

    exe = blender_or_raise(blender)
    script = STUDIO / "install_addon.py"
    args = {"src": str(STUDIO / "addon.py"), "name": ADDON_NAME, "config": host_env()}
    run_env = dict(os.environ if env is None else env)
    from gigasplat import memguard

    proc = memguard.run_limited([str(exe), "-b", "--python-exit-code", "1", "--python", str(script), "--",
                                 json.dumps(args)], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout_s, env=run_env)
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("GIGASPLAT_INSTALL ")), None)
    if proc.returncode != 0 or line is None:
        raise BlenderError(f"add-on install failed (exit {proc.returncode}): {(proc.stdout + proc.stderr)[-800:]}")
    return json.loads(line.split(" ", 1)[1])
