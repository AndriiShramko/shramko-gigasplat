"""Studio window memory: the soft watchdog's decision (gigasplat/studio/watchdog.py) and the window leaving a tight
parent job (memguard.popen_limited(breakaway=True)), so a Studio window started under
``python -m gigasplat.memguard --limit-gb 3`` gets the 8 GB backstop instead of the limit that crashed Blender."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from gigasplat import memguard
from gigasplat.studio import watchdog

GB = memguard.GB


@pytest.mark.parametrize("available, private, asked_s, action", [
    (8 * GB, 1 * GB, None, "ok"),
    (2.5 * GB, 1 * GB, None, "ok"),
    (1.9 * GB, 1 * GB, None, "warn"),                 # the laptop idles near 2 GB: logged only, the window stays
    (0.9 * GB, 1 * GB, None, "save_quit"),            # below 1 GB available: save a copy and quit
    (0.9 * GB, None, None, "save_quit"),              # private unknown: the machine still comes first
    (6 * GB, 6.5 * GB, None, "save_quit"),            # the window alone runs away, before the 8 GB backstop
    (1.0 * GB, 3 * GB, 5.0, "wait"),                  # asked 5 s ago: give it time to save
    (1.0 * GB, 3 * GB, 20.0, "kill"),                 # still open 20 s after the request
    (9 * GB, 1 * GB, 25.0, "kill"),                   # once asked, memory coming back does not cancel the kill
    (None, None, None, "ok"),
])
def test_watchdog_decision(available, private, asked_s, action):
    assert watchdog.decide(available, private, asked_s) == action


def test_autosave_next_to_the_blend(tmp_path):
    assert watchdog.autosave_path(tmp_path / "tree.blend", tmp_path) == tmp_path / "tree.autosave.blend"
    assert watchdog.autosave_path(None, tmp_path) == tmp_path / "studio.autosave.blend"


@pytest.mark.skipif(os.name != "nt", reason="elsewhere the ended child of this test stays a zombie and the watch goes on for ever")
def test_watch_logs_numbers_and_ends_with_the_window(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    log = tmp_path / "studio.log"
    with memguard.append_open(log) as f:
        res = watchdog.watch(proc.pid, tmp_path, tmp_path / "tree.blend", interval_s=0.2, log=f)
    text = log.read_text(encoding="utf-8")
    assert "start: window pid" in text and "ended (closed normally): peak private" in text
    assert res["peak_private"] > 0 and res["min_available"] > 0 and not res["asked"]


CHILD = textwrap.dedent("""
    import subprocess, sys
    from gigasplat import memguard
    p = memguard.popen_limited([sys.executable, "-c", "b = bytearray(500 * 1024 ** 2); print('allocated')"],
                               2 * memguard.GB, breakaway={breakaway}, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
    out, _ = p.communicate(timeout=60)
    print("left-parent-job", p.gigasplat_breakaway, "rc", p.returncode, out.strip()[-80:])
""")


@pytest.mark.skipif(os.name != "nt", reason="job objects are Windows")
@pytest.mark.parametrize("breakaway", [True, False])
def test_window_leaves_a_tight_parent_job(breakaway):
    """Parent under a 250 MB job; its child asks for 500 MB. With breakaway the child has only its own 2 GB limit;
    without it the parent's 250 MB limit still applies (the control: that is what crashed the Studio window)."""
    res = memguard.run_limited([sys.executable, "-c", CHILD.format(breakaway=breakaway)], 250 * 1024 ** 2,
                               capture_output=True, text=True, timeout=90,
                               cwd=str(memguard.__file__).rsplit(os.sep, 2)[0])
    out = res.stdout + res.stderr
    if breakaway:
        assert "left-parent-job True rc 0" in out and "allocated" in out, out
    else:
        assert "left-parent-job False" in out and "MemoryError" in out, out
