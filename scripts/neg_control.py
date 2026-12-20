#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Andrii Shramko. Copy of the limit-safe-work skill script, kept verbatim below this header.
"""Negative control in one command: put the OLD version of the named files in place,
run the test, expect it to FAIL, then put the current files back, always.

    python -X utf8 neg_control.py --repo <repo> --ref <old ref> --files a.ts b.ts -- <test command>

- A file that does not exist at --ref is moved away for the run (the old code did not have it).
- The current content is kept in memory and on disk (<file>.negctl-keep) and restored in a
  finally block; after the run the script checks byte equality with what it saved.
- Exit 0: the test failed on the old code (the control is valid). Exit 1: the test PASSED on
  the old code (the test does not prove the change). Exit 2: the script could not run or restore.
- Prints at most --tail lines of the test output (default 15); the whole output goes to --log.
- Windows: a bare `bash`/`sh` from Python resolves to WSL's System32 bash.exe, which fails and still exits non-zero
  (a FALSE "NEG OK", 10.12.2026). The script swaps it for Git Bash and treats "the test never ran" output (WSL relay
  error, exit 126/127, command not found) as NEG ERROR. --expect REGEX: NEG OK only if the old-code output matches
  it (e.g. the test's own FAIL summary line), so a crash before the test is not taken for a failing test.
- Do not run the same test from another shell while the control runs: the old files are in the working tree.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path


def sha(b: bytes | None) -> str:
    return "absent" if b is None else hashlib.sha256(b).hexdigest()[:12]


def old_bytes(repo: Path, ref: str, rel: str) -> bytes | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{rel}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--ref", required=True, help="commit or branch that holds the old code, e.g. origin/main or HEAD~1")
    ap.add_argument("--files", nargs="+", required=True, help="paths relative to the repo root")
    ap.add_argument("--cwd", help="where to run the test command (default: the repo root)")
    ap.add_argument("--tail", type=int, default=15)
    ap.add_argument("--log", help="file for the whole test output")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--expect", help="regex the old-code output must contain for NEG OK (the test's own FAIL line)")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()

    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        print("NEG ERROR: no test command after --")
        return 2
    if os.name == "nt" and cmd[0].lower() in ("bash", "bash.exe", "sh", "sh.exe"):
        for gb in (r"C:\Program Files\Git\usr\bin\bash.exe", r"C:\Program Files\Git\bin\bash.exe"):
            if os.path.exists(gb):
                print(f"note: '{cmd[0]}' -> {gb} (a bare bash from Python is WSL's System32 bash.exe)")
                cmd = [gb] + cmd[1:]
                break
    repo = Path(a.repo).resolve()
    if subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", a.ref + "^{commit}"],
                      capture_output=True).returncode != 0:
        print(f"NEG ERROR: unknown ref {a.ref}")
        return 2

    rels = [f.replace("\\", "/") for f in a.files]
    saved: dict[str, bytes | None] = {}
    olds: dict[str, bytes | None] = {}
    for rel in rels:
        p = repo / rel
        saved[rel] = p.read_bytes() if p.exists() else None
        olds[rel] = old_bytes(repo, a.ref, rel)
    same = [rel for rel in rels if saved[rel] == olds[rel]]
    if len(same) == len(rels):
        print(f"NEG ERROR: every named file equals its version at {a.ref}: nothing to control")
        return 2

    code: int | None = None
    out = ""
    try:
        for rel in rels:
            p = repo / rel
            if saved[rel] is not None:
                (p.parent / (p.name + ".negctl-keep")).write_bytes(saved[rel])
            if olds[rel] is None:
                if p.exists():
                    p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(olds[rel])
        try:
            r = subprocess.run(" ".join(cmd) if len(cmd) == 1 else cmd, cwd=a.cwd or str(repo),
                               capture_output=True, timeout=a.timeout, shell=(len(cmd) == 1))
            code = r.returncode
            out = (r.stdout + r.stderr).decode("utf-8", "replace")
        except subprocess.TimeoutExpired as e:
            out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace") + "\nTIMEOUT"
            code = None
    finally:
        bad = []
        for rel in rels:
            p = repo / rel
            keep = p.parent / (p.name + ".negctl-keep")
            if saved[rel] is None:
                if p.exists():
                    p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(saved[rel])
            now = p.read_bytes() if p.exists() else None
            if now != saved[rel]:
                bad.append(rel)
            elif keep.exists():
                keep.unlink()
        if bad:
            print("NEG ERROR: NOT RESTORED (copies kept as *.negctl-keep): " + ", ".join(bad))

    if a.log:
        Path(a.log).parent.mkdir(parents=True, exist_ok=True)
        Path(a.log).write_text(out, encoding="utf-8")
    lines = [ln for ln in out.splitlines() if ln.strip()]
    for ln in lines[-a.tail:]:
        print("  | " + ln[:220])
    swapped = ", ".join(f"{rel} ({sha(olds[rel])} for {sha(saved[rel])})" for rel in rels if rel not in same)
    if bad:
        return 2
    if code is None:
        print("NEG ERROR: the test command timed out on the old code; files restored")
        return 2
    never_ran = (code in (126, 127) or re.search(r"WSL \(\d+ - Relay\) ERROR|execvpe\(.*\) failed|command not found",
                                                  out) is not None)
    if code != 0 and never_ran:
        print(f"NEG ERROR: the test command did not run (exit {code}; see the lines above); files restored. Fix the command")
        return 2
    if code != 0 and a.expect and not re.search(a.expect, out, re.M):
        print(f"NEG ERROR: exit {code} but the output lacks --expect {a.expect!r}: the test may not have run; files restored")
        return 2
    if code == 0:
        print(f"NEG BAD: the test PASSED on the old code of {a.ref}; it does not prove the change. Swapped: {swapped}")
        return 1
    print(f"NEG OK: the test failed on the old code (exit {code}); files restored. Swapped: {swapped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
