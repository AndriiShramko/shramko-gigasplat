#!/usr/bin/env python3
"""A trick is one small script that helps with splat scenes, with one example and one test. This program finds, starts and checks tricks.

  python scripts/trick.py find blurry frames     is there something like it already?
  python scripts/trick.py new sharp-frames       a folder tricks/sharp-frames/ to fill in
  python scripts/trick.py check sharp-frames     is it ready to send? says what to fix
  python scripts/trick.py list                   all tricks, one line each

Needs Python 3.10 or newer; a trick may also use numpy and Pillow. Nothing here goes to the network. `check` runs the trick and its test: read a
stranger's trick before you check it.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import re
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipes  # noqa: E402  (its list of private things)

ROOT = Path(__file__).resolve().parents[1]
REPO = "AndriiShramko/shramko-gigasplat"
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+){0,4}")
MUST = ("trick.py", "test_trick.py", "README.md")
DATA = (".json", ".csv", ".txt")
MAX_BYTES = 60_000
MAX_LINES = 300
SECONDS = 60
HEADINGS = ("When you need it", "How to run it", "Checked on")
BLANK = "FILL IN"
OUTSIDE = {"numpy", "PIL"}
# Not a wall against bad intent (a person reads every trick), only the things a small trick has no reason to do.
NO_IMPORT = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "telnetlib", "asyncio", "subprocess", "multiprocessing", "ctypes", "pickle", "marshal",
             "importlib", "runpy", "webbrowser", "winreg", "code", "pty"}
NO_CALL = {"eval", "exec", "compile", "__import__", "system", "popen", "rmtree", "remove", "unlink", "rmdir", "startfile", "execv", "spawnl", "getenv"}
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def folders(root: Path) -> list[Path]:
    return sorted(p for p in (root / "tricks").iterdir() if p.is_dir() and NAME.fullmatch(p.name))


def headline(folder: Path) -> str:
    readme = folder / "README.md"
    first = readme.read_text(encoding="utf-8").strip().splitlines()[:1] if readme.exists() else []
    return first[0].lstrip("# ").strip() if first else folder.name


# --- find ------------------------------------------------------------------------------------------------------------------------------------------

def cmd_find(root: Path, words: list[str]) -> int:
    stems = [w.lower()[:5] for w in re.findall(r"\w+", " ".join(words)) if len(w) > 2]
    if not stems:
        print("Say in two or three English words what it does: python scripts/trick.py find blurry frames")
        return 1
    places: list[tuple[str, str, str]] = [(f"tricks/{f.name}/", headline(f), (f / "README.md").read_text(encoding="utf-8")) for f in folders(root)
                                          if (f / "README.md").exists()]
    for f in sorted((root / "scripts").rglob("*.py")):
        if "proto" in f.parts or "pilot" in f.parts:
            continue
        try:
            doc = ast.get_docstring(ast.parse(f.read_text(encoding="utf-8"))) or ""
        except SyntaxError:
            continue
        if doc:
            places.append((f.relative_to(root).as_posix(), doc.splitlines()[0], doc))
    texts = [*(root / "skills").rglob("*.md"), root / "tricks" / "WANTED.md"]
    for f in (t for t in texts if t.exists()):
        for part in re.split(r"(?m)^(?=#+ )", f.read_text(encoding="utf-8")):
            title = part.strip().splitlines()[0].lstrip("# ") if part.strip() else ""
            places.append((f.relative_to(root).as_posix(), title, part))
    hits = []
    for where, title, body in places:
        n = sum(bool(re.search(rf"\b{re.escape(s)}", body.lower())) for s in stems)
        m = sum(bool(re.search(rf"\b{re.escape(s)}", f"{where} {title}".lower())) for s in stems)
        if n == len(stems) or m:
            hits.append((-m, -n, where, title))
    for _, _, where, title in sorted(hits)[:10]:
        print(f"{where}: {title[:150]}")
    print(f"{len(hits)} places in this copy speak about it. Open the ones that sound like yours. The same thing: do not send it twice, make that one better.")
    print(f'Also look at what others have sent: gh pr list --repo {REPO} --state all --search "{" ".join(words)}"')
    print(f"or, without gh: https://github.com/{REPO}/pulls?q=is%3Apr")
    return 0


# --- new -------------------------------------------------------------------------------------------------------------------------------------------

def cmd_new(root: Path, name: str) -> int:
    if not NAME.fullmatch(name):
        print(f"{name}: a name is one to five small English words with hyphens, for example sharp-frames")
        return 1
    folder = root / "tricks" / name
    if folder.exists():
        print(f"tricks/{name}/ is there already. Take another name, or make that one better.")
        return 1
    folder.mkdir()
    for f in sorted((root / "tricks" / "TEMPLATE").iterdir()):
        if f.is_file():
            (folder / f.name).write_text(f.read_text(encoding="utf-8").replace("TRICK-NAME", name), encoding="utf-8", newline="\n")
    print(f"tricks/{name}/ is ready. Fill in every place that says {BLANK} in trick.py, test_trick.py and README.md, then: python scripts/trick.py check {name}")
    return 0


# --- check -----------------------------------------------------------------------------------------------------------------------------------------

def look_at_code(file: Path) -> list[str]:
    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
    except SyntaxError as e:
        return [f"{file.name} line {e.lineno}: Python cannot read this line: {e.msg}"]
    bad = []
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        for top in (n.split(".")[0] for n in names):
            if top in NO_IMPORT:
                bad.append(f"{file.name} line {node.lineno}: `{top}` is not for tricks: no network, no other programs, nothing hidden")
            elif top not in sys.stdlib_module_names and top not in OUTSIDE and top != "trick":
                bad.append(f"{file.name} line {node.lineno}: `{top}` would have to be installed. Use Python itself, numpy or Pillow; if it cannot be done without, "
                           "send it as an idea in an issue")
        if isinstance(node, ast.Call):
            called = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            plain = isinstance(node.func, ast.Attribute) and called in ("compile", "remove")          # re.compile, list.remove
            of_os = plain and isinstance(node.func.value, ast.Name) and node.func.value.id == "os"
            if called in NO_CALL and (not plain or of_os):
                bad.append(f"{file.name} line {node.lineno}: `{called}` is not for tricks: a trick deletes nothing, starts nothing and reads no keys. Write results to a new folder")
        if isinstance(node, ast.Attribute) and node.attr == "environ":
            bad.append(f"{file.name} line {node.lineno}: a trick does not read the environment, keys live there")
    if file.name == "trick.py":
        if not ast.get_docstring(tree):
            bad.append('trick.py: the first lines say in """...""" what it does and how to call it')
        if not any(isinstance(n, ast.FunctionDef) and n.name == "main" for n in tree.body):
            bad.append("trick.py: it needs a function main(), as in tricks/TEMPLATE/trick.py")
    elif not any(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in tree.body):
        bad.append("test_trick.py: it needs at least one function whose name starts with test_")
    return bad


def look_at_text(folder: Path) -> list[str]:
    bad = []
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        name = f.relative_to(folder).as_posix()
        if name not in MUST and f.suffix not in DATA:
            bad.append(f"{name}: only trick.py, test_trick.py, README.md and small {', '.join(DATA)} files. Let the test draw its own pictures")
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            bad.append(f"{name}: save it as UTF-8 text")
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if BLANK in line:
                bad.append(f"{name} line {n}: still says {BLANK}")
            if INVISIBLE.search(line):
                bad.append(f"{name} line {n}: has an invisible character, delete it and type the line again")
            bad += [f"{name} line {n}: {what}. Take it out" for what, rx in recipes.PRIVATE if re.search(rx, line)]
    if sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and "__pycache__" not in f.parts) > MAX_BYTES:
        bad.append(f"the folder is larger than {MAX_BYTES // 1000} kB: a trick is small")
    return bad


def look_at_readme(file: Path) -> list[str]:
    text = file.read_text(encoding="utf-8")
    bad = [f'README.md: the heading "## {h}" is missing' for h in HEADINGS if not re.search(rf"(?m)^## {h}\s*$", text)]
    if not re.match(rf"# {re.escape(file.parent.name)}: \S.{{15,}}", text):
        bad.append(f'README.md: the first line is "# {file.parent.name}: " and one sentence that says what it does')
    return bad


def run(folder: Path, hollow: str = "", seconds: float = SECONDS) -> tuple[bool, str]:
    """The tests in a process of their own and in an empty folder. `hollow` is the name of one function of the trick that does nothing this time."""
    with tempfile.TemporaryDirectory() as empty:
        call = [sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()), "_run", str(folder.resolve()), *([hollow] if hollow else [])]
        try:
            r = subprocess.run(call, cwd=empty, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds)
        except subprocess.TimeoutExpired:
            return False, f"it took longer than {seconds:.0f} seconds: use smaller data in the test"
        return r.returncode == 0, "\n".join((r.stdout + r.stderr * bool(r.returncode)).strip().splitlines()[-12:])


def cmd_run(folder: Path, hollow: str) -> int:
    def load(name: str):
        spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    trick = load("trick")
    own = [k for k, v in vars(trick).items() if callable(v) and getattr(v, "__module__", "") == "trick"]
    if hollow:
        setattr(trick, hollow, lambda *a, **k: None)
    tests = [(k, v) for k, v in vars(load("test_trick")).items() if k.startswith("test_") and callable(v)]
    for name, test in tests:
        print(f"running {name}", flush=True)
        try:
            test()
        except BaseException as e:          # also SystemExit: a test that ends the program has not passed
            traceback.print_exception(e.with_traceback(e.__traceback__.tb_next))
            return 1
    if not hollow:
        try:
            sys.argv = ["trick.py", "--help"]
            trick.main()
        except SystemExit as e:
            if e.code:
                raise
        print("\nfunctions:", *own)          # the last line: what can be emptied
    return 0


def problems(root: Path, name: str) -> list[str]:
    folder = root / "tricks" / name
    if not NAME.fullmatch(name) or not folder.is_dir():
        return [f"there is no folder tricks/{name}/. Start one with: python scripts/trick.py new {name}"]
    bad = [f"{f} is missing: copy it from tricks/TEMPLATE/" for f in MUST if not (folder / f).is_file()]
    if bad:
        return bad
    bad = look_at_text(folder) + look_at_readme(folder / "README.md") + look_at_code(folder / "trick.py") + look_at_code(folder / "test_trick.py")
    if len((folder / "trick.py").read_text(encoding="utf-8").splitlines()) > MAX_LINES:
        bad.append(f"trick.py is longer than {MAX_LINES} lines: keep the one thing that helped")
    if bad:
        return bad          # nothing is run before the text is in order
    start = time.monotonic()
    good, said = run(folder)
    if not good:
        return ["the test does not pass:\n      " + said.replace("\n", "\n      ")]
    seconds = min(SECONDS, 10 + 3 * (time.monotonic() - start))          # an emptied function can make the trick run for ever
    # one at a time: emptied all together, one good test would hide that nothing looks at the others
    return [f"the test still passes when `{name}` in trick.py does nothing. Let it compare a result of `{name}` with a known answer"
            + ("" if name == "main" else f", or take `{name}` out") for name in said.splitlines()[-1].split()[1:] if run(folder, name, seconds)[0]]


def cmd_check(root: Path, names: list[str]) -> int:
    failed = 0
    for name in names or [f.name for f in folders(root)]:
        name = Path(name).name          # tricks/NAME/ works too
        bad = problems(root, name)
        failed += bool(bad)
        print(f"{name}: {'OK' if not bad else f'{len(bad)} to fix'}")
        for b in bad:
            print(f"  - {b}")
    if not failed and names:
        print("Ready to send. Read the text once more for names, faces and places. The way to send it: skills/recipes/give-back.md, section 3.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="do", required=True)
    sub.add_parser("find").add_argument("words", nargs="+")
    sub.add_parser("new").add_argument("name")
    sub.add_parser("check").add_argument("names", nargs="*")
    sub.add_parser("list")
    inner = sub.add_parser("_run")
    inner.add_argument("folder", type=Path)
    inner.add_argument("hollow", nargs="?", default="")
    a = p.parse_args(argv)
    if a.do == "find":
        return cmd_find(a.root, a.words)
    if a.do == "new":
        return cmd_new(a.root, a.name)
    if a.do == "check":
        return cmd_check(a.root, a.names)
    if a.do == "_run":
        return cmd_run(a.folder, a.hollow)
    for f in folders(a.root):
        print(headline(f))
    return 0


if __name__ == "__main__":
    sys.exit(main())
