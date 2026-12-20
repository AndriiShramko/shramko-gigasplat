"""Find Blender and run one bridge script headless (spec §7).

``blender -b --factory-startup --python-exit-code 1 --python <script> -- <args.json>``; the script writes its result
JSON to ``args["result_path"]``. Every run has a timeout (default 110 s, under the 2-minute rule) and keeps its full
log next to the args file.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

DEFAULT_TIMEOUT_S = 110.0


class BlenderNotFound(RuntimeError):
    pass


class BlenderError(RuntimeError):
    pass


KNOWN_PATHS = ("U:/tools/blender-5.3.1-windows-x64/blender.exe",)  # the maintainer's laptop (spec §7)


def find_blender() -> Path | None:
    """``GIGASPLAT_BLENDER`` when set (None if that file does not exist), else ``blender`` on ``PATH``, else a known
    install path."""
    env = os.environ.get("GIGASPLAT_BLENDER")
    if env:
        return Path(env) if Path(env).is_file() else None
    found = shutil.which("blender")
    if found:
        return Path(found)
    return next((Path(p) for p in KNOWN_PATHS if Path(p).is_file()), None)


def blender_or_raise(blender=None) -> Path:
    exe = Path(blender) if blender else find_blender()
    if exe is None or not exe.is_file():
        raise BlenderNotFound("no Blender found: set GIGASPLAT_BLENDER to blender.exe or put blender on PATH")
    return exe


def run_script(script, args: dict, log_dir, timeout_s: float = DEFAULT_TIMEOUT_S, blender=None, tag: str | None = None) -> dict:
    """Run ``script`` inside Blender with ``args``; return its result dict. Raises ``BlenderError`` on a non-zero exit,
    a timeout or a missing result (the message carries the log path and its tail)."""
    from gigasplat import memguard

    exe = blender_or_raise(blender)
    memguard.require_free(f"Blender run {Path(script).stem}")
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    stem = tag or Path(script).stem
    args_path, result_path, log_path = (log_dir / f"{stem}.args.json", log_dir / f"{stem}.result.json",
                                        log_dir / f"{stem}.log")
    result_path.unlink(missing_ok=True)
    args_path.write_text(json.dumps(dict(args, result_path=str(result_path))), encoding="utf-8")
    cmd = [str(exe), "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(Path(script).resolve()),
           "--", str(args_path)]
    t0 = time.perf_counter()
    try:
        proc = memguard.run_limited(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=timeout_s)
    except subprocess.TimeoutExpired as e:
        log_path.write_text(f"{e.stdout or ''}\n--- stderr ---\n{e.stderr or ''}", encoding="utf-8")
        raise BlenderError(f"Blender run over {timeout_s:.0f} s (log {log_path}); split the work into smaller runs") from None
    log_path.write_text(f"{proc.stdout}\n--- stderr ---\n{proc.stderr}", encoding="utf-8")
    if proc.returncode != 0 or not result_path.is_file():
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
        raise BlenderError(f"Blender exit {proc.returncode} (log {log_path}):\n{tail}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["wall_seconds"] = round(time.perf_counter() - t0, 2)
    result["log"] = str(log_path)
    return result
