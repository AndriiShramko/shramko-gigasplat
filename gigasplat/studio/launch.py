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
                   blend=None) -> tuple[list[str], dict]:
    """Blender command and environment; the startup JSON also carries this Python, the repository and the agent
    bridge switch, so ``blender --python startup.py -- <json>`` started by hand works the same."""
    from gigasplat.blender.run import blender_or_raise

    exe = blender_or_raise(blender)
    work = Path(work).resolve()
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
    cmd = [str(exe), *([str(Path(blend).resolve())] if blend else []), "--python", str(STUDIO / "startup.py"), "--",
           str(args_path)]
    return cmd, dict(os.environ, **host_env())


def launch(cmd: list[str], env: dict, work=Path("work"), limit_bytes: int | None = None) -> subprocess.Popen:
    """Start Blender and return at once; its console output goes to ``<work>/studio.log``. Blender runs under the
    memory guard (``gigasplat.memguard``: committed-memory limit, default min(6 GB, 40 % of RAM)); it refuses to
    start with less than 2 GB of RAM free."""
    from gigasplat import memguard

    memguard.require_free("gigasplat studio")
    log = open(Path(work).resolve() / "studio.log", "w", encoding="utf-8")  # noqa: SIM115 - Blender keeps writing
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    return memguard.popen_limited(cmd, limit_bytes, env=env, stdout=log, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, creationflags=flags)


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
