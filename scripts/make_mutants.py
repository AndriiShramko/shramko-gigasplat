"""Create a local mutant branch for negative controls (spec §9) without touching the worktree.

    python -X utf8 scripts/make_mutants.py <repo> <branch> <mutants.json>

mutants.json: [{"file": "rel/path.py", "old": "exact text", "new": "replacement", "test": "tests/test_x.py"}, ...]
Each "old" must occur exactly once in the file at HEAD; one mutant per file. A temporary index is used, so HEAD,
the index and the worktree stay as they are. Then, per mutant:

    python -X utf8 scripts/neg_control.py --repo . --ref <branch> --files <file> --expect "[0-9]+ failed" \
        -- <absolute repo path>/.venv/Scripts/python.exe -X utf8 -m pytest -q <test>

must print NEG OK. Delete the branch afterwards (`git branch -D <branch>`); it is never pushed.
"""
import json
import os
import subprocess
import sys
import tempfile


def git(repo, *args, env=None, data=None):
    r = subprocess.run(["git", "-C", repo, *args], input=data, capture_output=True, env=env)
    if r.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
    return r.stdout


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    repo, branch, spec = sys.argv[1:4]
    with open(spec, encoding="utf-8") as f:
        mutants = json.load(f)
    files = [m["file"] for m in mutants]
    if len(files) != len(set(files)):
        sys.exit("one mutant per file: each negative control swaps a whole file")
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(td, "index"))
        git(repo, "read-tree", head, env=env)
        for m in mutants:
            text = git(repo, "show", f"{head}:{m['file']}").decode("utf-8")
            n = text.count(m["old"])
            if n != 1:
                sys.exit(f"{m['file']}: old text found {n} times")
            blob = git(repo, "hash-object", "-w", "--stdin", data=text.replace(m["old"], m["new"]).encode("utf-8"))
            mode = git(repo, "ls-tree", head, "--", m["file"]).decode().split()[0]
            git(repo, "update-index", "--cacheinfo", f"{mode},{blob.decode().strip()},{m['file']}", env=env)
            print(f"mutant: {m['file']} -> {m.get('test', '?')}")
        tree = git(repo, "write-tree", env=env).decode().strip()
        commit = git(repo, "commit-tree", tree, "-p", head, "-m", f"mutants for {branch} (never pushed)").decode().strip()
        git(repo, "branch", "-f", branch, commit)
        print(f"{branch} -> {commit[:10]}")


if __name__ == "__main__":
    main()
