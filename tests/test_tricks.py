"""The door for small contributions: tricks are checked, a bad one is refused with a sentence that helps, and the pages name only what exists."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_gate  # noqa: E402
import trick  # noqa: E402

TRICKS = [f.name for f in trick.folders(ROOT)]
GOOD = "sharp-frames"


@pytest.mark.parametrize("name", TRICKS)
def test_every_trick_is_in_order(name):
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    assert trick.problems(ROOT, name) == []


def test_every_trick_is_in_the_table_and_no_wanted_one_is_done():
    table = re.findall(r"^\| \[([a-z0-9-]+)\]\(\1/README\.md\)", (ROOT / "tricks/README.md").read_text(encoding="utf-8"), re.M)
    assert table == TRICKS
    wanted = re.findall(r"(?m)^### (\S+)$", (ROOT / "tricks/WANTED.md").read_text(encoding="utf-8"))
    assert wanted and all(trick.NAME.fullmatch(w) for w in wanted) and not set(wanted) & set(TRICKS)


def anchors(path):
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ +(.+)$", path.read_text(encoding="utf-8"), re.M)}


def test_links_of_the_pages_exist():
    pages = [*(ROOT / "tricks").rglob("*.md"), ROOT / "CONTRIBUTING.md", ROOT / "AGENTS.md", ROOT / "docs/first-contribution.md", ROOT / "skills/recipes/give-back.md"]
    for f in pages:
        for target in re.findall(r"\]\(([^)\s]+)\)", f.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:", target):
                continue
            name, _, anchor = target.partition("#")
            there = (f.parent / name).resolve() if name else f
            assert there.exists(), f"{f.name}: {target}"
            assert not anchor or anchor in anchors(there), f"{f.name}: no heading for {target}"


@pytest.fixture
def root(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copytree(ROOT / "tricks", tmp_path / "tricks", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def change(root, file, old, new):
    p = root / "tricks" / GOOD / file
    s = p.read_text(encoding="utf-8")
    assert old in s
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    return "\n".join(trick.problems(root, GOOD))


def test_a_new_trick_is_refused_until_it_is_filled_in(root):
    assert trick.cmd_new(root, "my-idea") == 0
    assert trick.cmd_new(root, "my-idea") == 1          # never overwrites
    assert all("FILL IN" in b for b in trick.problems(root, "my-idea"))
    for f in (root / "tricks/my-idea").iterdir():
        text = f.read_text(encoding="utf-8")
        assert "TRICK-NAME" not in text
        f.write_text(text.replace("FILL IN", "something is written here"), encoding="utf-8")
    assert trick.problems(root, "my-idea") == [], "the filled template must pass"


@pytest.mark.parametrize("old, new, says", [
    ("import shutil", "import shutil\nimport socket", "socket"),
    ("import shutil", "import shutil\nimport torch", "installed"),
    ("import shutil", "import shutil\nshutil.rmtree('x')", "rmtree"),
    ("import shutil", "import shutil, os\nos.remove('x')", "remove"),
    ("import shutil", "import shutil, os\nx = os.environ", "environment"),
    ("import shutil", "import shutil\neval('1')", "eval"),
    ("import shutil", "import shutil\nx = 'D:/anna/scene'", "folder"),
    ("import shutil", "import shutil\u200b", "invisible"),
    ("import shutil", "import (shutil", "cannot read"),
    ("def main(", "def start(", "main()"),
])
def test_what_a_trick_may_not_do(root, old, new, says):
    assert says in change(root, "trick.py", old, new)


def test_a_wrong_trick_and_an_empty_test_are_noticed(root):
    assert "does not pass" in change(root, "trick.py", "return [max(", "return [min(")
    (root / "tricks" / GOOD / "test_trick.py").write_text("import trick\n\n\ndef test_nothing():\n    assert trick\n", encoding="utf-8")
    shutil.copy(ROOT / "tricks" / GOOD / "trick.py", root / "tricks" / GOOD / "trick.py")
    assert "does nothing" in "\n".join(trick.problems(root, GOOD))


def test_every_function_must_be_looked_at_by_a_test(root):
    """Emptied all together, one good test would hide that nothing looks at the others."""
    test = root / "tricks" / GOOD / "test_trick.py"
    whole = test.read_text(encoding="utf-8")
    test.write_text(whole[:whole.index("def test_the_chosen_files")], encoding="utf-8")
    bad = trick.problems(root, GOOD)
    assert len(bad) == 1 and "`main` in trick.py does nothing" in bad[0]
    test.write_text(whole, encoding="utf-8")
    assert "does not pass" in change(root, "trick.py", "shutil.copy2(files[i]", "shutil.copy2(files[0]"), "one picture under all names"


def check(root, *names):
    """The command as people and the server call it."""
    r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts/trick.py"), "--root", str(root), "check", *names], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def test_the_command_says_ok_and_ends_with_0(root):
    code, said = check(root, GOOD)
    assert code == 0 and f"{GOOD}: OK" in said and "Ready to send" in said
    assert check(root, f"tricks/{GOOD}/") == (code, said)


def test_the_command_ends_with_1_for_a_bad_trick_and_for_a_name_that_is_not_there(root):
    code, said = check(root, "no-such-trick")
    assert code == 1 and "no-such-trick: 1 to fix" in said and "there is no folder" in said and "Ready" not in said
    assert trick.cmd_new(root, "my-idea") == 0
    code, said = check(root)          # no names: all of them, as the server does it
    assert code == 1 and f"{GOOD}: OK" in said and re.search(r"my-idea: \d+ to fix", said) and "FILL IN" in said


def test_other_files_are_refused(root):
    (root / "tricks" / GOOD / "photo.jpg").write_bytes(b"x")
    assert "photo.jpg" in "\n".join(trick.problems(root, GOOD))


def test_find_knows_what_is_there(capsys):
    assert trick.main(["find", "sharpest", "frames"]) == 0
    assert "tricks/sharp-frames/" in capsys.readouterr().out.splitlines()[0]


# --- the gate for pull requests ----------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)

    git("init", "-b", "main")
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "start")
    git("switch", "-c", "topic")

    def commit(files: dict, sign=True):
        for name, content in files.items():
            p = tmp_path / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content if isinstance(content, bytes) else content.encode())
        git("add", "-A")
        git("commit", "-m", "change", *(["-s"] if sign else []))
        return ci_gate.look(tmp_path, "main", "topic")
    return commit


def test_gate_lets_a_signed_trick_through(repo):
    assert repo({"tricks/good-one/trick.py": "x = 1\n", "tricks/README.md": "table\n"}) == ([], [])


@pytest.mark.parametrize("files, says", [
    ({"scene.ply": "x"}, "binary"),
    ({"big.txt": "x\n" * 600_000}, "1 MB"),
    ({"b.py": "k = 'gh" + "p_" + "a1" * 15 + "'\n"}, "key"),
    ({"b.md": "a\u202eb\n"}, "invisible"),
    ({"tricks/good-one/README.md": "write to anna@example.com\n"}, "e-mail"),
    ({"skills/splat-scene/SKILL.md": "x\n", "b.py": "x = 1\n"}, "of their own"),
])
def test_gate_stops(repo, files, says):
    stop, _ = repo(files)
    assert says in "\n".join(stop)


def test_gate_asks_for_the_sign_off_and_marks_steering_files(repo):
    stop, note = repo({"AGENTS.md": "x\n"}, sign=False)
    assert len(stop) == 1 and "Signed-off-by" in stop[0] and "a person reads" in note[0]


def test_the_server_gives_a_change_nothing():
    w = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
    assert "pull_request_target" not in w and "secrets." not in w and "write" not in w
    assert w.count("persist-credentials: false") == w.count("actions/checkout@")
    assert all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in re.findall(r"uses: \S+@(\S+)", w))
