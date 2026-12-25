#!/usr/bin/env python3
"""What a machine can say about a pull request before a person reads it. Reads git only, runs nothing of the change.

  python scripts/ci_gate.py origin/main HEAD          (the same command that our server runs)

Stops at: a commit without sign-off, a large or binary file, something that looks like a key, an invisible character, private things in a trick or a
recipe, and files that steer agents mixed with others. The server runs the copy of this file from `main`, so a pull request cannot soften its own check.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipes  # noqa: E402
from trick import INVISIBLE  # noqa: E402

MAX_BYTES = 1_000_000
BINARY = (".ply", ".spz", ".sog", ".rad", ".exr", ".exe", ".dll", ".so", ".dylib", ".bin", ".zip", ".7z", ".gz", ".whl", ".pyd", ".jar", ".blend", ".pt", ".pth", ".onnx")
RECIPE = re.compile(r"skills/recipes/[a-z]+-[a-z]+-[0-9]{2}\.yaml")
STEERS = re.compile(r"(?:AGENTS\.md|AGENT_SETUP\.md|llms\.txt|\.mcp\.json|server\.json|CLAUDE\.md|scripts/(?:recipes\.py|trick\.py|ci_gate\.py|ci_say\.sh)|(?:\.claude|\.claude-plugin|\.github|skills)/.*)")
KEYS = re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|wlt_[\w-]{16,}|AIza[\w-]{30,}|AKIA[A-Z0-9]{16}|xox[abpr]-[\w-]{10,})"
                  r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:[a-z]:[\\/]+users[\\/]+(?!you\b|name\b|public\b)\w)")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def steers(path: str) -> bool:
    return bool(STEERS.fullmatch(path)) and not RECIPE.fullmatch(path)


def added(repo: Path, base: str, head: str) -> list[tuple[str, int, str]]:
    """Every added line: file, number, text."""
    out, file, n, inside = [], "", 0, False
    for line in git(repo, "diff", "--no-color", "--no-ext-diff", "--unified=0", "--no-renames", f"{base}...{head}").split("\n"):
        if line.startswith("diff --git "):
            inside = False
        elif not inside and line.startswith("+++ "):
            file = line[4:].strip().strip('"').removeprefix("b/")
        elif m := re.match(r"@@ -\S+ \+(\d+)", line):
            n, inside = int(m[1]), True
        elif inside and line.startswith("+"):
            out.append((file, n, line[1:]))
            n += 1
    return out


def look(repo: Path, base: str, head: str) -> tuple[list[str], list[str]]:
    stop, note = [], []
    for sha in git(repo, "rev-list", "--no-merges", f"{base}..{head}").split():
        body = git(repo, "log", "-1", "--format=%B", sha)
        if not re.search(r"(?m)^Signed-off-by: \S.* <[^<>\s]+@[^<>\s]+>\s*$", body):
            stop.append(f"commit {sha[:7]} has no line `Signed-off-by: NAME <E-MAIL>`. It says that you may send this. For the last commit: "
                        "git commit --amend -s --no-edit; for several: git rebase --signoff main; then push with --force-with-lease")
    files = [f for f in git(repo, "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}").split("\0") if f]
    for line in git(repo, "ls-tree", "-r", "-l", "-z", head).split("\0"):
        head_, _, path = line.partition("\t")
        if path in files:
            size = head_.split()[3]
            if path.lower().endswith(BINARY) or (size.isdigit() and int(size) > MAX_BYTES):
                stop.append(f"{path}: binary files and files over 1 MB do not go into the project, put a link into the text")
            if head_.startswith(("120000", "160000")):
                stop.append(f"{path}: a link to another place or another repository, please send the file itself")
    for file, n, text in added(repo, base, head):
        if KEYS.search(text):
            stop.append(f"{file} line {n}: looks like a key or a folder with a user name. A key that was public once must be deleted at its service, too")
        if INVISIBLE.search(text):
            stop.append(f"{file} line {n}: has an invisible character")
        if re.match(r"tricks/[a-z]", file) or RECIPE.fullmatch(file):
            stop += [f"{file} line {n}: {what}" for what, rx in recipes.PRIVATE if re.search(rx, recipes.OUR_NAME.sub(" ", text))]
    steering = [f for f in files if steers(f)]
    if steering and len(steering) < len(files):
        stop.append(f"files that steer other people's agents go in a pull request of their own: {', '.join(steering[:5])}")
    elif steering:
        note.append("changes files that steer other people's agents: a person reads every line")
    if len({f.split("/")[1] for f in files if re.match(r"tricks/[a-z][^/]*/", f)}) > 1:
        note.append("more than one trick: one pull request for each is read sooner")
    return stop, note


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("base")
    p.add_argument("head")
    p.add_argument("--repo", type=Path, default=Path("."))
    a = p.parse_args()
    stop, note = look(a.repo, a.base, a.head)
    for n in note:
        print(f"note: {n}")
    for s in stop:
        print(f"to fix: {s}")
    print("Give this text to your agent, it can repair it." if stop else "OK: a person reads it next.")
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
